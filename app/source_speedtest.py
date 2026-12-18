"""Real-download speedtest and weighted recommendation for JianVox download sources.

Measures actual download throughput using bounded HTTP Range requests (with strict
read-byte caps if a server ignores Range), deduplicates identical URLs across the
6 source profiles, enforces responsive socket timeouts for cancellation and hard
time limits, never disables TLS verification, and never writes to disk.
"""
from __future__ import annotations

from dataclasses import dataclass
import http.client
import math
from pathlib import Path
import re
import select
import socket
import ssl
import threading
import time
import urllib.error
import urllib.request

from model_registry import get_model
from resource_manager import (
    SOURCE_PROFILES,
    estimate_install_plan,
    load_model_manifest,
    load_runtime_manifest,
    resolve_manifest_for_source,
)

DEFAULT_SAMPLE_BYTES = 2 * 1024 * 1024  # 2 MiB per unique endpoint
DEFAULT_CHUNK_BYTES = 64 * 1024         # 64 KiB read chunks
DEFAULT_CONNECT_TIMEOUT = 6.0
DEFAULT_MAX_SAMPLE_SECONDS = 10.0
SELECT_POLL_INTERVAL = 0.05             # Non-poisoning select poll interval
MIN_PARTIAL_SAMPLE_BYTES = 64 * 1024    # Minimum bytes for a partial sample at deadline
DEADLINE_GRACE_SECONDS = 0.15           # Reject samples that clearly overshoot deadline

PROFILE_ORDER: tuple[str, ...] = (
    "cn_aliyun",
    "cn_huawei",
    "cn_edu",
    "official_modelscope",
    "official_hf",
    "official_auto",
)

TIE_BREAK_PRIORITY: dict[str, int] = {k: i for i, k in enumerate(PROFILE_ORDER)}


@dataclass(frozen=True)
class EndpointSample:
    url: str
    ok: bool
    bytes_read: int = 0
    elapsed: float = 0.0
    bps: float = 0.0
    status: int = 0
    error: str = ""
    cancelled: bool = False


@dataclass(frozen=True)
class ProfileSpeedResult:
    source_key: str
    label: str
    model_url: str
    env_url: str
    model_bps: float | None
    env_bps: float | None
    model_error: str
    env_error: str
    eta_seconds: float | None
    note: str = ""


@dataclass(frozen=True)
class SpeedTestReport:
    model_id: str
    model_name: str
    model_bytes: int
    runtime_bytes: int
    using_reference_sizes: bool
    results: tuple[ProfileSpeedResult, ...]
    recommended_key: str | None
    cancelled: bool = False
    summary: str = ""


def format_speed(bps: float | None, error: str = "") -> str:
    if bps is None or bps <= 0:
        return error or "连接失败"
    mb_s = bps / (1024 * 1024)
    if mb_s >= 1.0:
        return f"{mb_s:.1f} MB/s"
    kb_s = bps / 1024
    return f"{kb_s:.0f} KB/s"


def format_eta(seconds: float | None) -> str:
    if seconds is None or not math.isfinite(seconds) or seconds <= 0:
        return "—"
    sec = max(1, math.ceil(seconds))
    if sec >= 3600:
        return f"{sec // 3600} 小时 {(sec % 3600) // 60} 分"
    if sec >= 60:
        return f"{sec // 60} 分 {sec % 60} 秒"
    return f"{sec} 秒"


def describe_endpoint(url: str, kind: str) -> str:
    low = url.lower()
    if "modelscope.cn" in low:
        return "ModelScope 模型源"
    if "huggingface.co" in low:
        return "Hugging Face 模型源"
    if "mirrors.aliyun.com" in low:
        return "阿里云 PyTorch 源"
    if "mirrors.nju.edu.cn" in low:
        return "南京大学 PyTorch 源"
    if "download.pytorch.org" in low:
        return "PyTorch 官方源"
    return "模型源" if kind == "model" else "运行环境源"


def _friendly_http_error(exc: Exception) -> str:
    if isinstance(exc, http.client.IncompleteRead):
        return "连接提前断开"
    if isinstance(exc, urllib.error.HTTPError):
        if exc.code == 403:
            return "访问受限 (403)"
        if exc.code == 404:
            return "资源不存在 (404)"
        if exc.code == 429:
            return "请求限流 (429)"
        return f"HTTP {exc.code}"
    if isinstance(exc, (TimeoutError, socket.timeout)):
        return "连接超时"
    if isinstance(exc, urllib.error.URLError):
        reason = str(exc.reason).lower()
        if "timed out" in reason:
            return "连接超时"
        if "ssl" in reason or "certificate" in reason:
            return "TLS 校验失败"
        return "连接失败"
    return "连接失败"


def _get_raw_socket(resp):
    """Best-effort extraction of underlying socket for bounded per-chunk timeouts."""
    try:
        fp = getattr(resp, "fp", None)
        raw = getattr(fp, "raw", None)
        sock = getattr(raw, "_sock", None)
        if sock is not None and hasattr(sock, "settimeout"):
            return sock
    except Exception:
        pass
    return None


def _has_buffered_data(resp, sock) -> bool:
    """Check if SSLSocket or BufferedReader already holds unread bytes without poisoning SocketIO."""
    if sock is not None and hasattr(sock, "pending"):
        try:
            if sock.pending() > 0:
                return True
        except OSError:
            pass
    fp = getattr(resp, "fp", None)
    if fp is None or not hasattr(fp, "peek") or sock is None:
        return False
    prev_timeout = sock.gettimeout()
    try:
        sock.setblocking(False)
        try:
            return bool(fp.peek(1))
        except (BlockingIOError, ssl.SSLWantReadError, OSError):
            return False
    finally:
        try:
            sock.settimeout(prev_timeout)
        except OSError:
            pass


_CONTENT_RANGE_RE = re.compile(r"^\s*bytes\s+(\d+)-(\d+)/(\d+|\*)\s*$", re.IGNORECASE)


def _expected_response_bytes(status: int, headers, sample_bytes: int) -> tuple[int | None, str]:
    """Determine expected bytes to read from Content-Length / Content-Range headers.

    Returns (expected_bytes, error_message). expected_bytes is None when neither
    Content-Length nor Content-Range specifies a byte count (e.g. chunked transfer).
    """
    raw_cl = headers.get("Content-Length")
    declared_len: int | None = None
    if raw_cl is not None:
        try:
            declared_len = int(raw_cl.strip())
            if declared_len < 0:
                return None, "响应头异常"
        except (ValueError, AttributeError):
            return None, "响应头异常"

    if status == 206:
        raw_cr = headers.get("Content-Range")
        if raw_cr:
            m = _CONTENT_RANGE_RE.match(raw_cr)
            if not m:
                return None, "响应头异常"
            start, end = int(m.group(1)), int(m.group(2))
            total_s = m.group(3)
            if start != 0 or end < start:
                return None, "响应头异常"
            if total_s != "*" and end >= int(total_s):
                return None, "响应头异常"
            range_len = end - start + 1
            if declared_len is not None and declared_len != range_len:
                return None, "响应头异常"
            return min(sample_bytes, range_len), ""

    if declared_len is not None:
        return min(sample_bytes, declared_len), ""
    return None, ""


def _min_valid_partial_bytes(sample_bytes: int) -> int:
    """Minimum bytes required to treat a deadline-truncated or unknown-length sample as valid."""
    return min(sample_bytes, max(MIN_PARTIAL_SAMPLE_BYTES, sample_bytes // 4))


def sample_url_speed(
    url: str,
    *,
    sample_bytes: int = DEFAULT_SAMPLE_BYTES,
    chunk_bytes: int = DEFAULT_CHUNK_BYTES,
    connect_timeout: float = DEFAULT_CONNECT_TIMEOUT,
    max_seconds: float = DEFAULT_MAX_SAMPLE_SECONDS,
    cancel: threading.Event | None = None,
) -> EndpointSample:
    """Download up to sample_bytes from url using HTTP Range and measure real throughput.

    Uses select() + read1() so that:
    - Cancellation and max_seconds are enforced even during continuous low-speed trickle.
    - SocketIO is never poisoned by short read timeouts during normal network pauses.
    - Bytes read are strictly capped at sample_bytes even if the server ignores Range (200).
    - Default TLS certificate verification is strictly preserved.
    """
    if cancel is not None and cancel.is_set():
        return EndpointSample(url=url, ok=False, error="已取消", cancelled=True)

    sample_bytes = max(1, int(sample_bytes))
    headers = {
        "User-Agent": "JianVox-SpeedTest/1.1.1",
        "Range": f"bytes=0-{sample_bytes - 1}",
        "Accept-Encoding": "identity",
    }
    req = urllib.request.Request(url, headers=headers, method="GET")
    started = time.monotonic()
    deadline = started + max(0.05, float(max_seconds))
    effective_connect = max(0.05, min(float(connect_timeout), float(max_seconds)))
    read_total = 0
    status = 0
    try:
        with urllib.request.urlopen(req, timeout=effective_connect) as resp:
            if cancel is not None and cancel.is_set():
                return EndpointSample(url=url, ok=False, status=status, error="已取消", cancelled=True)
            status = int(getattr(resp, "status", 200) or 200)
            if status not in (200, 206):
                return EndpointSample(url=url, ok=False, status=status, error=f"HTTP {status}")
            ctype = (resp.headers.get("Content-Type") or "").lower()
            if "text/html" in ctype or "application/xhtml" in ctype:
                return EndpointSample(url=url, ok=False, status=status, error="返回异常页面")

            expected_bytes, hdr_err = _expected_response_bytes(status, resp.headers, sample_bytes)
            if hdr_err:
                return EndpointSample(url=url, ok=False, status=status, error=hdr_err)
            if expected_bytes == 0:
                return EndpointSample(url=url, ok=False, status=status, error="空响应")
            if expected_bytes is not None and expected_bytes < _min_valid_partial_bytes(sample_bytes):
                return EndpointSample(url=url, ok=False, status=status, error="测速样本过小")

            sock = _get_raw_socket(resp)
            read_fn = getattr(resp, "read1", resp.read)
            read_start = time.monotonic()
            hit_deadline = False
            eof_reached = False

            while read_total < sample_bytes:
                if cancel is not None and cancel.is_set():
                    return EndpointSample(url=url, ok=False, bytes_read=read_total, status=status,
                                          error="已取消", cancelled=True)
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    hit_deadline = True
                    break

                if sock is not None and not _has_buffered_data(resp, sock):
                    ready, _, _ = select.select([sock], [], [], min(SELECT_POLL_INTERVAL, remaining))
                    if not ready:
                        continue

                if cancel is not None and cancel.is_set():
                    return EndpointSample(url=url, ok=False, bytes_read=read_total, status=status,
                                          error="已取消", cancelled=True)
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    hit_deadline = True
                    break

                if sock is not None:
                    try:
                        sock.settimeout(max(0.05, remaining))
                    except OSError:
                        pass

                want = min(chunk_bytes, sample_bytes - read_total)
                chunk = read_fn(want)
                if cancel is not None and cancel.is_set():
                    return EndpointSample(url=url, ok=False, bytes_read=read_total, status=status,
                                          error="已取消", cancelled=True)
                if not chunk:
                    eof_reached = True
                    break
                read_total += len(chunk)

            now = time.monotonic()
            if cancel is not None and cancel.is_set():
                return EndpointSample(url=url, ok=False, bytes_read=read_total, status=status,
                                      error="已取消", cancelled=True)
            if now > deadline + DEADLINE_GRACE_SECONDS:
                return EndpointSample(url=url, ok=False, bytes_read=read_total, status=status, error="测速超时")
            if hit_deadline and read_total < _min_valid_partial_bytes(sample_bytes):
                return EndpointSample(url=url, ok=False, bytes_read=read_total, status=status, error="测速超时")
            if eof_reached and read_total < sample_bytes:
                if expected_bytes is not None and read_total < expected_bytes:
                    return EndpointSample(url=url, ok=False, bytes_read=read_total, status=status, error="连接提前断开")
                if expected_bytes is None and read_total < _min_valid_partial_bytes(sample_bytes):
                    return EndpointSample(url=url, ok=False, bytes_read=read_total, status=status, error="连接提前断开")
            if read_total <= 0:
                return EndpointSample(
                    url=url,
                    ok=False,
                    status=status,
                    error="测速超时" if hit_deadline else "空响应",
                )
            elapsed = max(1e-3, now - read_start)
            return EndpointSample(
                url=url,
                ok=True,
                bytes_read=read_total,
                elapsed=elapsed,
                bps=read_total / elapsed,
                status=status,
            )
    except Exception as exc:
        if cancel is not None and cancel.is_set():
            return EndpointSample(url=url, ok=False, bytes_read=read_total, status=status,
                                  error="已取消", cancelled=True)
        return EndpointSample(url=url, ok=False, bytes_read=read_total, status=status,
                              error=_friendly_http_error(exc))


def pick_probe_items(model_id: str | None = None) -> tuple[dict | None, dict | None]:
    """Select the largest model file and largest runtime file as representative probes."""
    model_manifest = load_model_manifest(model_id)
    rt_manifest = load_runtime_manifest()
    model_files = model_manifest.get("files", [])
    rt_files = rt_manifest.get("files", [])
    model_item = max(model_files, key=lambda i: int(i.get("size", 0)), default=None)
    rt_item = max(rt_files, key=lambda i: int(i.get("size", 0)), default=None)
    return model_item, rt_item


def build_profile_probe_urls(model_id: str | None = None) -> dict[str, dict[str, str]]:
    """Resolve primary model & runtime probe URLs for each of the 6 source profiles."""
    model_item, rt_item = pick_probe_items(model_id)
    probe_files = [item for item in (model_item, rt_item) if item is not None]
    out: dict[str, dict[str, str]] = {}
    for key in PROFILE_ORDER:
        resolved = resolve_manifest_for_source({"schema": 1, "files": probe_files}, key)
        files = resolved.get("files", [])
        m_url = ""
        e_url = ""
        for item in files:
            urls = item.get("urls", [])
            if not urls:
                continue
            if model_item is not None and item["path"] == model_item["path"]:
                m_url = urls[0]
            elif rt_item is not None and item["path"] == rt_item["path"]:
                e_url = urls[0]
        out[key] = {"model_url": m_url, "env_url": e_url}
    return out


def compute_recommendation(
    results: list[ProfileSpeedResult],
) -> str | None:
    """Pick the fastest valid profile with deterministic tie-breaking (5% tolerance)."""
    valid = [r for r in results if r.eta_seconds is not None and math.isfinite(r.eta_seconds)]
    if not valid:
        return None
    best_eta = min(r.eta_seconds for r in valid)
    threshold = best_eta * 1.05
    near_best = [r for r in valid if r.eta_seconds <= threshold]
    near_best.sort(key=lambda r: (TIE_BREAK_PRIORITY.get(r.source_key, 99), r.eta_seconds))
    return near_best[0].source_key


def _assemble_profile_results(
    probe_urls: dict[str, dict[str, str]],
    samples: dict[str, EndpointSample],
    model_bytes: int,
    runtime_bytes: int,
    *,
    partial: bool = False,
) -> list[ProfileSpeedResult]:
    hf_url = probe_urls["official_hf"]["model_url"]
    profile_results: list[ProfileSpeedResult] = []
    for key in PROFILE_ORDER:
        m_url = probe_urls[key]["model_url"]
        e_url = probe_urls[key]["env_url"]
        m_sample = samples.get(m_url)
        e_sample = samples.get(e_url)
        note = ""

        # For official_auto: ModelScope primary, fallback to HF if ModelScope failed.
        if key == "official_auto" and m_sample is not None and not m_sample.ok:
            hf_sample = samples.get(hf_url)
            if hf_sample is not None and hf_sample.ok:
                m_sample = hf_sample
                m_url = hf_url
                note = "已回退 Hugging Face"

        m_bps = m_sample.bps if (m_sample and m_sample.ok) else None
        e_bps = e_sample.bps if (e_sample and e_sample.ok) else None
        pending_text = "等待测速…" if partial else "无测速地址"
        m_err = "" if m_bps else (m_sample.error if m_sample is not None else pending_text)
        e_err = "" if e_bps else (e_sample.error if e_sample is not None else pending_text)

        eta: float | None = 0.0
        if model_bytes > 0:
            if m_bps and m_bps > 0:
                eta += model_bytes / m_bps
            else:
                eta = None
        if eta is not None and runtime_bytes > 0:
            if e_bps and e_bps > 0:
                eta += runtime_bytes / e_bps
            else:
                eta = None

        profile_results.append(ProfileSpeedResult(
            source_key=key,
            label=SOURCE_PROFILES[key]["label"],
            model_url=m_url,
            env_url=e_url,
            model_bps=m_bps,
            env_bps=e_bps,
            model_error=m_err,
            env_error=e_err,
            eta_seconds=eta,
            note=note,
        ))
    return profile_results


def run_source_speedtest(
    model_id: str | None = None,
    *,
    data_root: Path | None = None,
    cancel: threading.Event | None = None,
    on_progress=None,
    sampler=None,
    sample_bytes: int = DEFAULT_SAMPLE_BYTES,
    connect_timeout: float = DEFAULT_CONNECT_TIMEOUT,
    max_seconds: float = DEFAULT_MAX_SAMPLE_SECONDS,
) -> SpeedTestReport:
    """Sequentially probe unique model & runtime URLs and compute weighted ETAs."""
    spec = get_model(model_id)
    plan = estimate_install_plan(spec.model_id, include_runtime=True, data_root=data_root)
    model_bytes = int(plan["model_download_bytes"])
    runtime_bytes = int(plan["runtime_download_bytes"])
    using_reference = False
    if model_bytes <= 0 and runtime_bytes <= 0:
        # Everything already installed: use full sizes as reference for comparing sources.
        using_reference = True
        model_bytes = int(plan["model_install_bytes"])
        rt_manifest = load_runtime_manifest()
        runtime_bytes = sum(int(i.get("size", 0)) for i in rt_manifest.get("files", []))

    probe_urls = build_profile_probe_urls(spec.model_id)
    unique_jobs: list[tuple[str, str]] = []  # (kind, url)
    seen_urls: set[str] = set()
    for key in PROFILE_ORDER:
        for kind, field in (("model", "model_url"), ("env", "env_url")):
            u = probe_urls[key][field]
            if u and u not in seen_urls:
                seen_urls.add(u)
                unique_jobs.append((kind, u))

    probe_fn = sampler or sample_url_speed
    samples: dict[str, EndpointSample] = {}
    total_jobs = max(1, len(unique_jobs))

    for idx, (kind, url) in enumerate(unique_jobs):
        if cancel is not None and cancel.is_set():
            return SpeedTestReport(
                model_id=spec.model_id,
                model_name=spec.name,
                model_bytes=model_bytes,
                runtime_bytes=runtime_bytes,
                using_reference_sizes=using_reference,
                results=tuple(_assemble_profile_results(probe_urls, samples, model_bytes, runtime_bytes, partial=True)),
                recommended_key=None,
                cancelled=True,
                summary="测速已取消。",
            )
        ep_name = describe_endpoint(url, kind)
        if on_progress is not None:
            on_progress({
                "done": idx,
                "total": total_jobs,
                "kind": kind,
                "url": url,
                "endpoint": ep_name,
                "results": tuple(_assemble_profile_results(probe_urls, samples, model_bytes, runtime_bytes, partial=True)),
            })
        res = probe_fn(
            url,
            sample_bytes=sample_bytes,
            connect_timeout=connect_timeout,
            max_seconds=max_seconds,
            cancel=cancel,
        )
        samples[url] = res
        if res.cancelled or (cancel is not None and cancel.is_set()):
            return SpeedTestReport(
                model_id=spec.model_id,
                model_name=spec.name,
                model_bytes=model_bytes,
                runtime_bytes=runtime_bytes,
                using_reference_sizes=using_reference,
                results=tuple(_assemble_profile_results(probe_urls, samples, model_bytes, runtime_bytes, partial=True)),
                recommended_key=None,
                cancelled=True,
                summary="测速已取消。",
            )
        if on_progress is not None:
            on_progress({
                "done": idx + 1,
                "total": total_jobs,
                "kind": kind,
                "url": url,
                "endpoint": ep_name,
                "results": tuple(_assemble_profile_results(probe_urls, samples, model_bytes, runtime_bytes, partial=True)),
            })

    profile_results = _assemble_profile_results(probe_urls, samples, model_bytes, runtime_bytes, partial=False)
    rec_key = compute_recommendation(profile_results)
    if rec_key is None:
        summary = "所有下载源均测速失败，请检查网络连接或代理设置。"
    else:
        rec_item = next(r for r in profile_results if r.source_key == rec_key)
        scope = "参考完整下载" if using_reference else "按当前剩余下载量估算"
        summary = (
            f"推荐方案：{rec_item.label}（{scope}，预计纯下载耗时 {format_eta(rec_item.eta_seconds)}，仅供参考）。"
        )

    return SpeedTestReport(
        model_id=spec.model_id,
        model_name=spec.name,
        model_bytes=model_bytes,
        runtime_bytes=runtime_bytes,
        using_reference_sizes=using_reference,
        results=tuple(profile_results),
        recommended_key=rec_key,
        cancelled=False,
        summary=summary,
    )
