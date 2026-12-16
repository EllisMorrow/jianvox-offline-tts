"""Built-in Audio8 model & audio.cpp runtime manager with resumable HTTPS downloads."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import os
from pathlib import Path
import shutil
import subprocess
import threading
import time
from urllib.parse import urlsplit
import zipfile

from settings import PROJECT, model_file_path, runtime_directory, server_executable
from version import MODEL_DISPLAY_NAME, MODEL_FILENAME

ALLOWED_HOSTS = {
    "huggingface.co",
    "github.com",
    "objects.githubusercontent.com",
    "release-assets.githubusercontent.com",
}

AUDIO_CPP_VERSION = "v0.9.8-mr3-acemusic"


@dataclass(frozen=True)
class DownloadItem:
    key: str
    label: str
    url: str
    size: int
    sha256: str
    kind: str  # "model" or "runtime_zip"


MANIFEST: tuple[DownloadItem, ...] = (
    DownloadItem(
        key="audio_cpp_bin",
        label=f"audio.cpp {AUDIO_CPP_VERSION} 推理引擎 (CUDA 13.3)",
        url=f"https://github.com/0xShug0/audio.cpp/releases/download/{AUDIO_CPP_VERSION}/audio-{AUDIO_CPP_VERSION}-bin-windows-x64-cuda13.3.zip",
        size=287408835,
        sha256="4483603b89947f53c26b85a94a23dd4281ded7e20a105741b98bdef5760920e9",
        kind="runtime_zip",
    ),
    DownloadItem(
        key="audio_cpp_cudart",
        label=f"audio.cpp {AUDIO_CPP_VERSION} CUDA 运行库",
        url=f"https://github.com/0xShug0/audio.cpp/releases/download/{AUDIO_CPP_VERSION}/audio-{AUDIO_CPP_VERSION}-cudart-windows-x64-cuda13.3.zip",
        size=575457454,
        sha256="995d2dc2525d7672cb3b763efa6448939a5a0ad9bd23b8ddf977f03a0a993472",
        kind="runtime_zip",
    ),
    DownloadItem(
        key="audio8_model",
        label=MODEL_DISPLAY_NAME,
        url=f"https://huggingface.co/audio-cpp/Audio8-TTS-Realistic-0.6b-GGUF/resolve/main/{MODEL_FILENAME}",
        size=1429460800,
        sha256="e8a2402b50341b12316f94e78afd8b69d38010c5d3ba3878d64ca8f9ea90a930",
        kind="model",
    ),
)


class ManagerError(RuntimeError):
    pass


class ManagerPaused(ManagerError):
    pass


def format_size(num_bytes: float) -> str:
    value = float(max(0, num_bytes))
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{value:.2f} {unit}" if unit in ("GB", "TB") else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.2f} TB"


def format_eta(seconds: float | None) -> str:
    if seconds is None or seconds < 0:
        return "估算中…"
    secs = int(seconds)
    hours, rem = divmod(secs, 3600)
    mins, s = divmod(rem, 60)
    if hours:
        return f"{hours}小时{mins:02d}分"
    if mins:
        return f"{mins}分{s:02d}秒"
    return f"{s}秒"


def detect_gpu_summary() -> tuple[bool, str]:
    """Quick, non-intrusive NVIDIA GPU detection via nvidia-smi."""
    smi = shutil.which("nvidia-smi")
    if not smi:
        return False, "未检测到 NVIDIA 驱动（nvidia-smi 不可用），可尝试切换 CPU 后端。"
    creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
    try:
        out = subprocess.check_output(
            [smi, "--query-gpu=name,driver_version,memory.total", "--format=csv,noheader"],
            stderr=subprocess.DEVNULL,
            timeout=5,
            creationflags=creationflags,
            text=True,
        ).strip()
        if not out:
            return False, "未检测到可用的 NVIDIA 显卡。"
        first = out.splitlines()[0]
        parts = [p.strip() for p in first.split(",")]
        if len(parts) >= 3:
            return True, f"已检测到 {parts[0]}（显存 {parts[2]}，驱动 {parts[1]}）"
        return True, f"已检测到显卡：{first}"
    except Exception:
        return False, "无法读取 NVIDIA 显卡状态，请检查驱动是否正常。"


def get_status() -> dict:
    """Fast status check without hashing multi-GB files on every launch."""
    model_path = model_file_path()
    rt_dir = runtime_directory()
    exe_path = server_executable()
    model_ok = model_path.is_file() and model_path.stat().st_size == MANIFEST[2].size
    runtime_ok = exe_path.is_file() and (rt_dir / "ggml-cuda.dll").is_file() and (rt_dir / "cudart64_13.dll").is_file()
    return {
        "model_name": MODEL_DISPLAY_NAME,
        "model_size": MANIFEST[2].size,
        "model_path": model_path,
        "model_ok": model_ok,
        "runtime_dir": rt_dir,
        "runtime_ok": runtime_ok,
        "ready": model_ok and runtime_ok,
    }


def _validate_url(url: str) -> None:
    parts = urlsplit(url)
    if parts.scheme != "https" or parts.hostname not in ALLOWED_HOSTS or parts.username:
        raise ManagerError(f"下载来源不在受信任白名单内：{parts.hostname}")


def sha256_file(path: Path, cancel: threading.Event | None = None) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(8 * 1024 * 1024):
            if cancel is not None and cancel.is_set():
                raise ManagerPaused("操作已暂停。")
            h.update(chunk)
    return h.hexdigest().lower()


def safe_extract_zip(zip_path: Path, dest_dir: Path, cancel: threading.Event | None = None) -> None:
    import stat
    MAX_TOTAL_BYTES = 2_600_000_000  # 2.6 GB guard against zip bombs
    MAX_FILE_BYTES = 1_100_000_000   # 1.1 GB per single extracted file
    dest_root = dest_dir.resolve()
    dest_root.mkdir(parents=True, exist_ok=True)
    extracted_total = 0
    with zipfile.ZipFile(zip_path, "r") as zf:
        for info in zf.infolist():
            if cancel is not None and cancel.is_set():
                raise ManagerPaused("解压已暂停。")
            # Reject Unix symlinks inside ZIP archives
            unix_mode = info.external_attr >> 16
            if stat.S_ISLNK(unix_mode):
                raise ManagerError(f"压缩包包含不允许的符号链接：{info.filename}")
            if info.file_size > MAX_FILE_BYTES:
                raise ManagerError(f"压缩包单文件体积超出安全上限：{info.filename}")
            extracted_total += info.file_size
            if extracted_total > MAX_TOTAL_BYTES:
                raise ManagerError("压缩包解压总体积超出安全上限，已中止。")
            member = Path(info.filename)
            if member.is_absolute() or ".." in member.parts:
                raise ManagerError(f"压缩包包含不安全路径：{info.filename}")
            target = (dest_root / member).resolve()
            if not target.is_relative_to(dest_root):
                raise ManagerError(f"压缩包路径越界：{info.filename}")
            if info.is_dir():
                target.mkdir(parents=True, exist_ok=True)
            else:
                target.parent.mkdir(parents=True, exist_ok=True)
                if target.is_symlink():
                    raise ManagerError(f"目标路径为符号链接，已拒绝覆盖：{info.filename}")
                with zf.open(info, "r") as src, open(target, "wb") as dst:
                    shutil.copyfileobj(src, dst, length=1024 * 1024)


def delete_model_files() -> bool:
    """Permanently delete the Audio8 GGUF model file from disk."""
    model_path = model_file_path()
    part_path = model_path.with_name(model_path.name + ".part")
    removed = False
    for p in (model_path, part_path):
        if p.is_file():
            p.unlink()
            removed = True
    return removed


class ModelPreparer:
    """Resumable, cancellable downloader & verifier for Audio8 and audio.cpp."""

    def __init__(self, emit, cancel: threading.Event | None = None, *, base_dir: Path | None = None):
        self.emit = emit
        self.cancel = cancel or threading.Event()
        self.base_dir = Path(base_dir).resolve() if base_dir else PROJECT
        self.curl = shutil.which("curl.exe") or shutil.which("curl")
        self._proc = None

    def _download_with_resume(self, item: DownloadItem, dest: Path, already_done: int, total_all: int) -> None:
        _validate_url(item.url)
        if not self.curl:
            raise ManagerError("未找到系统 curl.exe，无法下载组件。")
        dest.parent.mkdir(parents=True, exist_ok=True)
        part = dest.with_name(dest.name + ".part")
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0

        cmd = [
            self.curl,
            "-fSL",
            "-C", "-",
            "--connect-timeout", "20",
            "--retry", "3",
            "--retry-delay", "2",
            "--output", str(part),
            item.url,
        ]
        self._proc = subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            creationflags=creationflags,
        )
        t_last = time.monotonic()
        b_last = part.stat().st_size if part.is_file() else 0
        speed_ema = 0.0
        try:
            while self._proc.poll() is None:
                if self.cancel.is_set():
                    self._proc.terminate()
                    try:
                        self._proc.wait(timeout=3)
                    except subprocess.TimeoutExpired:
                        self._proc.kill()
                    raise ManagerPaused("下载已暂停，已下载片段已保留，可随时继续。")
                now = time.monotonic()
                dt = now - t_last
                if dt >= 0.4:
                    cur = part.stat().st_size if part.is_file() else 0
                    inst_speed = max(0.0, (cur - b_last) / dt)
                    speed_ema = inst_speed if speed_ema == 0 else (0.35 * inst_speed + 0.65 * speed_ema)
                    done_all = already_done + cur
                    rem_bytes = max(0, total_all - done_all)
                    eta = rem_bytes / speed_ema if speed_ema > 1024 else None
                    self.emit("prepare_progress", {
                        "label": item.label,
                        "done": done_all,
                        "total": total_all,
                        "speed": speed_ema,
                        "eta": eta,
                    })
                    t_last, b_last = now, cur
                time.sleep(0.2)
            if self._proc.returncode != 0:
                raise ManagerError(f"下载失败（curl 退出码 {self._proc.returncode}），请检查网络连接后重试。")
        finally:
            self._proc = None

        if not part.is_file() or part.stat().st_size != item.size:
            raise ManagerError(f"{item.label} 文件大小不匹配，可能下载不完整，请重试。")

        self.emit("prepare_status", f"正在校验 {item.label} 完整性…")
        actual = sha256_file(part, cancel=self.cancel)
        if actual != item.sha256:
            part.unlink(missing_ok=True)
            raise ManagerError(f"{item.label} SHA-256 校验失败，已清理损坏文件，请重新下载。")
        os.replace(part, dest)

    def run(self) -> None:
        status = get_status()
        needed: list[DownloadItem] = []
        if not status["runtime_ok"]:
            needed.extend([MANIFEST[0], MANIFEST[1]])
        if not status["model_ok"]:
            needed.append(MANIFEST[2])

        if not needed:
            self.emit("prepare_done", "模型与推理组件均已完整就绪。")
            return

        total_bytes = sum(item.size for item in needed)
        free_bytes = shutil.disk_usage(self.base_dir).free
        required_bytes = total_bytes + (1536 * 1024 * 1024 if any(i.kind == "runtime_zip" for i in needed) else 256 * 1024 * 1024)
        if free_bytes < required_bytes:
            raise ManagerError(
                f"磁盘空间不足：需要至少 {format_size(required_bytes)}，当前仅剩 {format_size(free_bytes)}。"
            )

        downloads_dir = self.base_dir / "runtime" / "_downloads"
        rt_dir = runtime_directory()
        model_path = model_file_path()
        already_done = 0

        for item in needed:
            if self.cancel.is_set():
                raise ManagerPaused("准备已暂停。")
            if item.kind == "model":
                dest = model_path
                if dest.is_file() and dest.stat().st_size == item.size:
                    already_done += item.size
                    continue
                self._download_with_resume(item, dest, already_done, total_bytes)
                already_done += item.size
            else:
                zip_dest = downloads_dir / f"{item.key}.zip"
                if not (zip_dest.is_file() and zip_dest.stat().st_size == item.size):
                    self._download_with_resume(item, zip_dest, already_done, total_bytes)
                already_done += item.size
                self.emit("prepare_status", f"正在解压 {item.label}…")
                safe_extract_zip(zip_dest, rt_dir, cancel=self.cancel)
                zip_dest.unlink(missing_ok=True)

        self.emit("prepare_done", "Audio8 模型与推理组件准备完成，正在加载声音…")
