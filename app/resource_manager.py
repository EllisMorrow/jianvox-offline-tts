"""Built-in resource manager for JianVox v1.1.0: shared Python 3.12 runtime,
multi-model manifest/verification/repair/deletion, 6 download source profiles,
legacy resource auto-reuse, and dynamic disk-space estimation.
"""
from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
import subprocess
import threading
import time

from model_registry import DEFAULT_MODEL_ID, MODEL_ORDER, get_model, list_models
from settings import (
    LOCAL,
    PROJECT,
    get_data_root,
    model_directory,
    runtime_python,
    script_path,
    write_json,
)

SOURCE_PROFILES = {
    "official_modelscope": {
        "label": "官方①：ModelScope 优先",
        "desc": "模型走 ModelScope 官方；Python / PyPI / PyTorch 走官方源",
        "model": "modelscope",
        "pypi": "https://pypi.org/simple/",
        "torch": "https://download.pytorch.org/whl/cu128/",
        "python": "https://www.python.org/ftp/python/",
    },
    "official_hf": {
        "label": "官方②：Hugging Face 优先",
        "desc": "模型走 Hugging Face 官方；Python / PyPI / PyTorch 走官方源",
        "model": "huggingface",
        "pypi": "https://pypi.org/simple/",
        "torch": "https://download.pytorch.org/whl/cu128/",
        "python": "https://www.python.org/ftp/python/",
    },
    "official_auto": {
        "label": "官方③：官方自动回退",
        "desc": "模型优先 ModelScope，失败自动回退 Hugging Face；依赖走官方 PyPI / PyTorch 源",
        "model": "auto",
        "pypi": "https://pypi.org/simple/",
        "torch": "https://download.pytorch.org/whl/cu128/",
        "python": "https://www.python.org/ftp/python/",
    },
    "cn_aliyun": {
        "label": "国内①：阿里云方案（推荐）",
        "desc": "模型 ModelScope · 依赖阿里云 PyPI · Torch 阿里云 cu128 · Python 华为云",
        "model": "modelscope",
        "pypi": "https://mirrors.aliyun.com/pypi/simple/",
        "torch": "https://mirrors.aliyun.com/pytorch-wheels/cu128/",
        "python": "https://mirrors.huaweicloud.com/python/",
    },
    "cn_huawei": {
        "label": "国内②：华为云方案",
        "desc": "模型 ModelScope · 依赖华为云 PyPI · Torch 南京大学 cu128 · Python 华为云",
        "model": "modelscope",
        "pypi": "https://repo.huaweicloud.com/repository/pypi/simple/",
        "torch": "https://mirrors.nju.edu.cn/pytorch/whl/cu128/",
        "python": "https://mirrors.huaweicloud.com/python/",
    },
    "cn_edu": {
        "label": "国内③：高校镜像方案",
        "desc": "模型 ModelScope · 依赖南京大学 PyPI · Torch 南京大学 cu128 · Python 华为云",
        "model": "modelscope",
        "pypi": "https://mirrors.nju.edu.cn/pypi/web/simple/",
        "torch": "https://mirrors.nju.edu.cn/pytorch/whl/cu128/",
        "python": "https://mirrors.huaweicloud.com/python/",
    },
}

SOURCE_LABELS = {k: v["label"] for k, v in SOURCE_PROFILES.items()}
SOURCE_CHOICES = {v["label"]: k for k, v in SOURCE_PROFILES.items()}


def format_size(num_bytes: float) -> str:
    value = float(max(0, num_bytes))
    for unit in ("B", "KiB", "MiB", "GiB", "TiB"):
        if value < 1024 or unit == "TiB":
            return f"{value:.2f} {unit}" if unit in ("GiB", "TiB") else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.2f} TiB"


def detect_gpu_summary() -> tuple[bool, str]:
    smi = shutil.which("nvidia-smi")
    if not smi:
        return False, "未检测到 NVIDIA 驱动（nvidia-smi 不可用）。"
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
        parts = [p.strip() for p in out.splitlines()[0].split(",")]
        if len(parts) >= 3:
            return True, f"已检测到 {parts[0]}（显存 {parts[2]}，驱动 {parts[1]}）"
        return True, f"已检测到显卡：{out.splitlines()[0]}"
    except Exception:
        return False, "无法读取 NVIDIA 显卡状态，请检查驱动。"


def detect_runtime_details(data_root: Path | None = None) -> dict:
    """Collect lightweight runtime/GPU details for the '详细信息' view."""
    st = get_resource_status(data_root)
    gpu_ok, gpu_text = detect_gpu_summary()
    rt_py = st["runtime_python"]
    py_ver = "未安装"
    torch_ver = "未安装"
    engine_ver = "未安装"
    if rt_py and rt_py.is_file():
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        try:
            out = subprocess.check_output(
                [
                    str(rt_py), "-c",
                    "import sys, importlib.metadata as m; "
                    "print(sys.version.split()[0]); "
                    "print(m.version('torch')); "
                    "print(m.version('faster-qwen3-tts'))",
                ],
                stderr=subprocess.DEVNULL,
                timeout=8,
                creationflags=creationflags,
                text=True,
            ).strip().splitlines()
            if len(out) >= 3:
                py_ver, torch_ver, engine_ver = out[0], out[1], out[2]
        except Exception:
            py_ver = "3.12（已检测到）"
    return {
        "gpu_ok": gpu_ok,
        "gpu_text": gpu_text,
        "python_version": py_ver,
        "torch_version": torch_ver,
        "engine_version": engine_ver,
        "runtime_path": str(rt_py.parent.parent) if rt_py else "未安装",
        "runtime_ready": st["runtime_ready"],
    }


def load_manifest_summary() -> tuple[int, int]:
    """Return (file_count, total_bytes) from original download_manifest.json."""
    mpath = script_path("download_manifest.json")
    if not mpath.is_file():
        return 0, 0
    data = json.loads(mpath.read_text(encoding="utf-8"))
    files = data.get("files", [])
    return len(files), sum(int(f.get("size", 0)) for f in files)


def load_runtime_manifest() -> dict:
    """Return shared runtime (Python + wheels) items from download_manifest.json."""
    mpath = script_path("download_manifest.json")
    if not mpath.is_file():
        return {"schema": 1, "files": []}
    data = json.loads(mpath.read_text(encoding="utf-8"))
    files = [i for i in data.get("files", []) if not i.get("path", "").startswith("模型/")]
    return {**data, "files": files}


def load_model_manifest(model_id: str | None = None) -> dict:
    """Return manifest dict containing only the files for the specified model_id."""
    spec = get_model(model_id)
    mpath = script_path(spec.manifest_file)
    if not mpath.is_file():
        return {"schema": 1, "model_id": spec.model_id, "model": spec.repo_id, "files": []}
    data = json.loads(mpath.read_text(encoding="utf-8"))
    prefix = f"{spec.dir_name}/"
    files = [i for i in data.get("files", []) if prefix in i.get("path", "")]
    return {**data, "model_id": spec.model_id, "model": spec.repo_id, "files": files}


def resolve_manifest_for_source(manifest: dict, source_key: str) -> dict:
    """Rewrite/reorder manifest items' URLs according to source_key
    while strictly preserving pinned sizes, paths, and SHA-256 hashes."""
    profile = SOURCE_PROFILES.get(source_key, SOURCE_PROFILES["cn_aliyun"])
    model_specs = list_models()
    resolved_files = []
    for item in manifest.get("files", []):
        new_item = dict(item)
        orig_urls = list(item.get("urls", []))
        path = item["path"]
        urls: list[str] = []

        matched_spec = next((s for s in model_specs if f"{s.dir_name}/" in path), None)
        if matched_spec is not None:
            rel = path.split(f"{matched_spec.dir_name}/", 1)[1]
            ms_url = orig_urls[0] if orig_urls else f"https://modelscope.cn/models/{matched_spec.repo_id}/resolve/master/{rel}"
            hf_url = f"https://huggingface.co/{matched_spec.repo_id}/resolve/main/{rel}"
            if profile["model"] == "huggingface":
                urls = [hf_url, ms_url]
            elif profile["model"] == "auto":
                urls = [ms_url, hf_url]
            else:
                urls = [ms_url]
        elif path.endswith("python-3.12.10-amd64.exe"):
            py_official = "https://www.python.org/ftp/python/3.12.10/python-3.12.10-amd64.exe"
            py_huawei = "https://mirrors.huaweicloud.com/python/3.12.10/python-3.12.10-amd64.exe"
            urls = [py_official, py_huawei] if "python.org" in profile["python"] else [py_huawei, py_official]
        elif "torch-2.7.1+cu128" in path or "torchaudio-2.7.1+cu128" in path:
            fname = Path(path).name
            fname_enc = fname.replace("+", "%2B")
            official = f"https://download.pytorch.org/whl/cu128/{fname_enc}"
            aliyun = f"https://mirrors.aliyun.com/pytorch-wheels/cu128/{fname}"
            nju = f"https://mirrors.nju.edu.cn/pytorch/whl/cu128/{fname_enc}"
            if "download.pytorch.org" in profile["torch"]:
                urls = [official, aliyun, nju]
            elif "mirrors.nju.edu.cn" in profile["torch"]:
                urls = [nju, aliyun, official]
            else:
                urls = [aliyun, nju, official]
        else:
            pkg_suffix = next((u.split("/packages/", 1)[1] for u in orig_urls if "/packages/" in u), None)
            if "pypi.org" in profile["pypi"]:
                urls = ([f"https://files.pythonhosted.org/packages/{pkg_suffix}"] if pkg_suffix else []) + list(orig_urls)
            elif "huaweicloud.com" in profile["pypi"]:
                urls = sorted(orig_urls, key=lambda u: 0 if "huaweicloud" in u else 1)
            elif "mirrors.nju.edu.cn" in profile["pypi"]:
                urls = ([f"https://mirrors.nju.edu.cn/pypi/web/packages/{pkg_suffix}"] if pkg_suffix else []) + sorted(
                    orig_urls, key=lambda u: 0 if "nju.edu.cn" in u else 1
                )
            else:
                urls = sorted(orig_urls, key=lambda u: 0 if "aliyun" in u else 1)

        seen = set()
        deduped = []
        for u in urls + orig_urls:
            if u not in seen:
                seen.add(u)
                deduped.append(u)
        new_item["urls"] = deduped
        resolved_files.append(new_item)
    return {**manifest, "files": resolved_files}


def _is_model_dir_complete(model_dir: Path) -> bool:
    return (
        (model_dir / "config.json").is_file()
        and (model_dir / "model.safetensors").is_file()
        and (model_dir / "speech_tokenizer" / "model.safetensors").is_file()
    )


def _dir_size(path: Path) -> int:
    if not path.is_dir():
        return 0
    total = 0
    for f in path.rglob("*"):
        if f.is_file() and not f.is_symlink():
            try:
                total += f.stat().st_size
            except OSError:
                pass
    return total


def get_model_status(model_id: str | None = None, data_root: Path | None = None) -> dict:
    spec = get_model(model_id)
    root = Path(data_root).resolve() if data_root is not None else get_data_root()
    mdir = model_directory(spec.model_id, data_root=data_root)
    installed = _is_model_dir_complete(mdir)
    managed_root = (root / "models" / spec.dir_name).resolve()
    try:
        managed = mdir.resolve() == managed_root
    except OSError:
        managed = False
    legacy_reused = installed and not managed
    return {
        "model_id": spec.model_id,
        "name": spec.name,
        "dir": mdir,
        "installed": installed,
        "managed": managed,
        "legacy_reused": legacy_reused,
    }


def get_resource_status(data_root: Path | None = None, model_id: str | None = None) -> dict:
    """Fast status check across specified or active unified data root."""
    root = Path(data_root).resolve() if data_root is not None else get_data_root()
    active_spec = get_model(model_id)
    if data_root is not None:
        rt_py = root / "runtime" / "environment" / "Scripts" / "python.exe"
        if not rt_py.is_file():
            rt_py = None
    else:
        rt_py = runtime_python()
    runtime_ok = rt_py is not None and rt_py.is_file()
    deps_ok = False
    if runtime_ok:
        sp = rt_py.parent.parent / "Lib" / "site-packages"
        deps_ok = (sp / "torch").is_dir() and (sp / "faster_qwen3_tts").is_dir()
    runtime_ready = runtime_ok and deps_ok

    models = {mid: get_model_status(mid, data_root=data_root) for mid in MODEL_ORDER}
    active_model = models[active_spec.model_id]
    installed_count = sum(1 for m in models.values() if m["installed"])
    return {
        "data_root": root,
        "active_model_id": active_spec.model_id,
        "model_dir": active_model["dir"],
        "model_ok": active_model["installed"],
        "runtime_python": rt_py,
        "runtime_ok": runtime_ok,
        "deps_ok": deps_ok,
        "runtime_ready": runtime_ready,
        "ready": active_model["installed"] and runtime_ready,
        "legacy_reused": active_model["legacy_reused"],
        "models": models,
        "installed_count": installed_count,
        "total_models": len(MODEL_ORDER),
    }


def sha256_file(path: Path, cancel: threading.Event | None = None) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(8 * 1024 * 1024):
            if cancel is not None and cancel.is_set():
                raise InterruptedError("校验已暂停。")
            h.update(chunk)
    return h.hexdigest().lower()


def verify_model_integrity(
    cancel: threading.Event | None = None,
    *,
    model_id: str | None = None,
    data_root: Path | None = None,
) -> tuple[bool, str]:
    """Verify specified model files against its pinned manifest SHA-256."""
    spec = get_model(model_id)
    manifest = load_model_manifest(spec.model_id)
    model_items = manifest.get("files", [])
    if not model_items:
        return False, f"缺少 {spec.name} 的下载清单 {spec.manifest_file}。"
    model_dir = model_directory(spec.model_id, data_root=data_root)
    if not model_dir.is_dir():
        return False, f"尚未准备 {spec.name} 模型。"
    prefix = f"{spec.dir_name}/"
    for item in model_items:
        rel = item["path"].split(prefix, 1)[1]
        fpath = model_dir / rel
        if not fpath.is_file() or fpath.stat().st_size != item["size"]:
            return False, f"模型文件缺失或大小不匹配：{rel}"
        if sha256_file(fpath, cancel=cancel) != item["sha256"].lower():
            return False, f"模型文件 SHA-256 校验失败：{rel}"
    return True, f"{spec.name} 完整性校验通过（共 {len(model_items)} 个核心文件全部匹配官方 SHA-256）。"


def _find_reusable_model_file(
    target_model_id: str,
    rel: str,
    expected_size: int,
    expected_sha: str,
    data_root: Path | None = None,
) -> Path | None:
    """Look for an already-installed sibling model file with identical size and SHA-256."""
    for other_id in MODEL_ORDER:
        if other_id == target_model_id:
            continue
        other_dir = model_directory(other_id, data_root=data_root)
        cand = other_dir / rel
        if cand.is_file() and not cand.is_symlink():
            try:
                if cand.stat().st_size == expected_size and sha256_file(cand) == expected_sha.lower():
                    return cand
            except OSError:
                pass
    return None


def estimate_install_plan(
    model_id: str | None = None,
    *,
    include_runtime: bool = True,
    data_root: Path | None = None,
) -> dict:
    """Dynamically calculate download bytes, install bytes, and required free space."""
    spec = get_model(model_id)
    root = Path(data_root).resolve() if data_root is not None else get_data_root()
    st = get_resource_status(data_root=data_root, model_id=spec.model_id)
    downloads_root = root / "downloads"

    need_runtime = include_runtime and not st["runtime_ready"]
    runtime_dl = 0
    runtime_install = 0
    if need_runtime:
        rt_manifest = load_runtime_manifest()
        for item in rt_manifest.get("files", []):
            sz = int(item.get("size", 0))
            dst = downloads_root / Path(item["path"])
            if not (dst.is_file() and dst.stat().st_size == sz):
                runtime_dl += sz
        # Installed Python 3.12 + PyTorch CUDA venv typically occupies ~7.5 GB
        runtime_install = int(7.5 * 1024**3)

    model_manifest = load_model_manifest(spec.model_id)
    model_dir = st["models"][spec.model_id]["dir"]
    prefix = f"{spec.dir_name}/"
    model_dl = 0
    model_install = 0
    reusable_bytes = 0
    for item in model_manifest.get("files", []):
        sz = int(item.get("size", 0))
        rel = item["path"].split(prefix, 1)[1]
        model_install += sz
        if (model_dir / rel).is_file() and (model_dir / rel).stat().st_size == sz:
            continue
        dl_cand = downloads_root / Path(item["path"])
        if dl_cand.is_file() and dl_cand.stat().st_size == sz:
            continue
        # Fast size-based check for sibling reuse (exact SHA-256 verified during actual copy)
        reused = False
        for other_id in MODEL_ORDER:
            if other_id == spec.model_id:
                continue
            other_cand = st["models"][other_id]["dir"] / rel
            if other_cand.is_file():
                try:
                    if other_cand.stat().st_size == sz:
                        reused = True
                        break
                except OSError:
                    pass
        if reused:
            reusable_bytes += sz
        else:
            model_dl += sz

    download_bytes = runtime_dl + model_dl
    # Required free space: downloads + staging/install + 1 GB safety margin
    safety_margin = 1 * 1024**3
    required_free = download_bytes + (runtime_install if need_runtime else 0) + (
        0 if st["models"][spec.model_id]["installed"] else model_install
    ) + safety_margin

    return {
        "model_id": spec.model_id,
        "need_runtime": need_runtime,
        "download_bytes": download_bytes,
        "runtime_download_bytes": runtime_dl,
        "model_download_bytes": model_dl,
        "reusable_bytes": reusable_bytes,
        "install_bytes": (runtime_install if need_runtime else 0) + model_install,
        "model_install_bytes": model_install,
        "required_free_bytes": required_free,
    }


def get_download_cache_size(data_root: Path | None = None) -> int:
    root = Path(data_root).resolve() if data_root is not None else get_data_root()
    total = 0
    bases = [root / "downloads"]
    if data_root is None:
        bases.append(PROJECT / ".downloads")
    for base in bases:
        pkg_dir = base / "安装包"
        if pkg_dir.is_dir():
            total += _dir_size(pkg_dir)
    return total


def compute_storage_usage(data_root: Path | None = None) -> dict:
    """Compute actual disk usage for runtime, each model, and download cache."""
    root = Path(data_root).resolve() if data_root is not None else get_data_root()
    st = get_resource_status(data_root=data_root)
    rt_bytes = _dir_size(root / "runtime")
    model_sizes = {}
    for mid in MODEL_ORDER:
        m = st["models"][mid]
        model_sizes[mid] = _dir_size(m["dir"]) if m["installed"] else 0
    cache_bytes = get_download_cache_size(data_root=data_root)
    return {
        "runtime_bytes": rt_bytes,
        "model_bytes": model_sizes,
        "models_total_bytes": sum(model_sizes.values()),
        "cache_bytes": cache_bytes,
    }


def clean_download_cache(data_root: Path | None = None) -> int:
    """Remove redundant wheel/installer archives after offline setup is verified."""
    st = get_resource_status(data_root=data_root)
    if not (st["runtime_ready"] and st["installed_count"] >= 1):
        raise RuntimeError("请先确保共享运行环境与至少一个语音模型已就绪，再清理下载缓存。")
    root = Path(data_root).resolve() if data_root is not None else get_data_root()
    freed = 0
    bases = [root / "downloads"]
    if data_root is None:
        bases.append(PROJECT / ".downloads")
    for base in bases:
        pkg_dir = base / "安装包"
        if pkg_dir.is_dir():
            freed += _dir_size(pkg_dir)
            shutil.rmtree(pkg_dir, ignore_errors=True)
    return freed


def _is_reparse_point(path: Path) -> bool:
    try:
        if path.is_symlink():
            return True
        st = os.lstat(path)
        return bool(getattr(st, "st_file_attributes", 0) & 0x400)  # FILE_ATTRIBUTE_REPARSE_POINT
    except OSError:
        return False


def delete_model(
    model_id: str,
    *,
    active_model_id: str | None = None,
    model_running: bool = False,
    data_root: Path | None = None,
) -> tuple[int, str]:
    """Safely delete a single managed model directory, or unlink an external legacy reference."""
    spec = get_model(model_id)
    if model_running and active_model_id == spec.model_id:
        raise RuntimeError(f"{spec.name} 正在运行中，请先切换到其他模型或关闭模型后再删除。")

    root = Path(data_root).resolve() if data_root is not None else get_data_root()
    expected_dir = (root / "models" / spec.dir_name).resolve()
    actual_dir = model_directory(spec.model_id, data_root=data_root)

    if not str(actual_dir).strip() or "\0" in str(actual_dir):
        raise RuntimeError("模型路径无效，已拒绝删除。")

    if _is_reparse_point(actual_dir) or _is_reparse_point(root / "models"):
        raise RuntimeError("检测到符号链接或目录联接，为保护数据安全已拒绝递归删除。")

    try:
        resolved_actual = actual_dir.resolve()
    except OSError as exc:
        raise RuntimeError(f"无法解析模型路径：{exc}") from exc

    # External / legacy unmanaged directory: unlink reference only, never delete user files!
    if resolved_actual != expected_dir:
        cfg_path = root / "config" / "install.json"
        if cfg_path.is_file():
            try:
                cfg = json.loads(cfg_path.read_text(encoding="utf-8-sig"))
                if isinstance(cfg, dict):
                    models_map = cfg.get("models")
                    if isinstance(models_map, dict) and spec.model_id in models_map:
                        del models_map[spec.model_id]
                    if spec.model_id == DEFAULT_MODEL_ID and cfg.get("model_path"):
                        del cfg["model_path"]
                    write_json(cfg_path, cfg)
            except (OSError, ValueError, TypeError):
                pass
        return 0, f"已解除外部复用目录的引用（未删除原始目录：{resolved_actual}）。"

    if not expected_dir.is_dir():
        return 0, f"{spec.name} 未安装在当前数据目录。"

    # Extra guard: ensure target is strictly inside root/models and not root itself
    models_parent = (root / "models").resolve()
    if expected_dir.parent != models_parent or expected_dir == root or expected_dir == models_parent:
        raise RuntimeError("模型目录超出受控范围，已拒绝删除。")

    freed = _dir_size(expected_dir)
    shutil.rmtree(expected_dir)

    # Also clean staged download folder for this model if present
    dl_model_dir = root / "downloads" / "模型" / spec.dir_name
    if dl_model_dir.is_dir() and not _is_reparse_point(dl_model_dir):
        freed += _dir_size(dl_model_dir)
        shutil.rmtree(dl_model_dir, ignore_errors=True)

    # Update install.json reference
    cfg_path = root / "config" / "install.json"
    if cfg_path.is_file():
        try:
            cfg = json.loads(cfg_path.read_text(encoding="utf-8-sig"))
            if isinstance(cfg, dict):
                models_map = cfg.get("models")
                if isinstance(models_map, dict) and spec.model_id in models_map:
                    del models_map[spec.model_id]
                if spec.model_id == DEFAULT_MODEL_ID and cfg.get("model_path") == str(expected_dir):
                    del cfg["model_path"]
                write_json(cfg_path, cfg)
        except (OSError, ValueError, TypeError):
            pass

    return freed, f"已删除 {spec.name}，释放 {format_size(freed)}。"


class ResourcePreparer:
    """Background orchestrator supporting:
    - mode="full": shared runtime + target model
    - mode="runtime_only": shared runtime only
    - mode="model_only": target model only (with safe sibling-file SHA-256 reuse)
    """

    def __init__(
        self,
        emit,
        cancel: threading.Event | None = None,
        *,
        source_key: str = "cn_aliyun",
        data_root: Path | None = None,
        model_id: str | None = None,
        mode: str = "full",
        runner=None,
    ):
        self.emit = emit
        self.cancel = cancel or threading.Event()
        self.source_key = source_key if source_key in SOURCE_PROFILES else "cn_aliyun"
        self.data_root = Path(data_root).resolve() if data_root else get_data_root()
        self.spec = get_model(model_id)
        if mode not in {"full", "runtime_only", "model_only"}:
            raise ValueError(f"Unsupported prepare mode: {mode}")
        self.mode = mode
        self._runner = runner or self._run_subprocess

    @staticmethod
    def _clean_env() -> dict[str, str]:
        return {k: v for k, v in os.environ.items()
                if k.upper() not in {"PYTHONHOME", "PYTHONPATH", "_MEIPASS", "_MEIPASS2"}}

    def _run_subprocess(self, cmd: list[str], *, timeout: int = 1800) -> subprocess.CompletedProcess:
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        proc = subprocess.Popen(
            cmd,
            stdin=subprocess.DEVNULL,
            stdout=subprocess.DEVNULL,
            stderr=subprocess.DEVNULL,
            env=self._clean_env(),
            creationflags=creationflags,
        )
        deadline = time.monotonic() + timeout
        while proc.poll() is None:
            if self.cancel.is_set():
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                raise InterruptedError("安装已取消，已下载的文件均已保留。")
            if time.monotonic() >= deadline:
                proc.terminate()
                try:
                    proc.wait(timeout=5)
                except subprocess.TimeoutExpired:
                    proc.kill()
                raise RuntimeError(f"安装子进程超时（超过 {timeout} 秒）：{cmd[0]}")
            time.sleep(0.25)
        return subprocess.CompletedProcess(cmd, proc.returncode, "", "")

    def _ensure_private_python(self, downloads_root: Path, manifest: dict) -> Path:
        py_dir = self.data_root / "runtime" / "python"
        py_exe = py_dir / "python.exe"
        if py_exe.is_file() and not py_exe.is_symlink():
            return py_exe

        self.emit("res_status", "正在准备私有 Python 3.12.10 运行环境…")
        py_item = next((i for i in manifest.get("files", []) if i["path"].endswith("python-3.12.10-amd64.exe")), None)
        if not py_item:
            raise RuntimeError("下载清单缺少 Python 3.12.10 安装程序定义。")
        installer = downloads_root / Path(py_item["path"])
        if not installer.is_file() or installer.stat().st_size != py_item["size"]:
            raise RuntimeError("缺少已下载的 Python 3.12.10 安装程序，请重试下载。")
        if sha256_file(installer, cancel=self.cancel) != py_item["sha256"].lower():
            raise RuntimeError("Python 3.12.10 安装程序 SHA-256 校验失败，已拒绝执行。")

        py_dir.mkdir(parents=True, exist_ok=True)
        res = self._runner([
            str(installer), "/quiet", "InstallAllUsers=0", f"TargetDir={py_dir}",
            "PrependPath=0", "AppendPath=0", "Include_launcher=0", "InstallLauncherAllUsers=0",
            "AssociateFiles=0", "Shortcuts=0", "Include_test=0", "Include_doc=0",
            "Include_tools=0", "Include_dev=0", "Include_tcltk=1", "Include_pip=1",
        ], timeout=300)
        if res.returncode not in (0, 3010) or not py_exe.is_file():
            raise RuntimeError(f"私有 Python 3.12.10 安装失败（退出码 {res.returncode}）。")
        return py_exe

    def _ensure_venv_and_deps(self, base_py: Path, downloads_root: Path) -> Path:
        env_dir = self.data_root / "runtime" / "environment"
        env_py = env_dir / "Scripts" / "python.exe"
        if not env_py.is_file():
            self.emit("res_status", "正在创建应用专属推理环境…")
            res = self._runner([str(base_py), "-m", "venv", str(env_dir)], timeout=180)
            if res.returncode != 0 or not env_py.is_file():
                raise RuntimeError(f"创建专属推理环境失败（退出码 {res.returncode}）。")

        sp = env_dir / "Lib" / "site-packages"
        if not ((sp / "torch").is_dir() and (sp / "faster_qwen3_tts").is_dir()):
            wheels_dir = downloads_root / "安装包" / "wheels"
            req_file = script_path("requirements-offline.txt")
            if not wheels_dir.is_dir() or not req_file.is_file():
                raise RuntimeError("缺少离线 wheel 目录或 requirements-offline.txt，无法离线安装依赖。")
            self.emit("res_status", "正在离线安装 PyTorch CUDA 与推理依赖（不联网）…")
            res = self._runner([
                str(env_py), "-m", "pip", "install",
                "--no-index", "--find-links", str(wheels_dir),
                "--require-hashes", "-r", str(req_file), "--no-deps",
            ], timeout=1800)
            if res.returncode != 0:
                raise RuntimeError(f"离线依赖安装失败（退出码 {res.returncode}）。")

        self.emit("res_status", "正在执行 pip check 与 GPU / BF16 兼容性验证…")
        chk = self._runner([str(env_py), "-m", "pip", "check"], timeout=120)
        if chk.returncode != 0:
            raise RuntimeError("依赖一致性检查（pip check）未通过，请重试修复。")
        gpu_chk = self._runner([
            str(env_py), "-c",
            "import torch, faster_qwen3_tts; assert torch.cuda.is_available(), 'no_cuda'; "
            "t = torch.ones((2,2), device='cuda', dtype=torch.bfloat16); print('GPU_OK', t.sum().item())",
        ], timeout=120)
        if gpu_chk.returncode != 0:
            raise RuntimeError("GPU / CUDA / BF16 运行验证未通过，请检查 NVIDIA 显卡驱动。")
        return env_py

    def _reuse_sibling_model_files(self, downloads_root: Path, model_manifest: dict) -> int:
        """Safely copy SHA-256 identical files from already-installed sibling models into downloads_root."""
        prefix = f"{self.spec.dir_name}/"
        reused = 0
        for item in model_manifest.get("files", []):
            if self.cancel.is_set():
                raise InterruptedError("已暂停。")
            dst = downloads_root / Path(item["path"])
            sz = int(item["size"])
            sha = item["sha256"].lower()
            if dst.is_file() and dst.stat().st_size == sz:
                continue
            rel = item["path"].split(prefix, 1)[1]
            cand = _find_reusable_model_file(self.spec.model_id, rel, sz, sha, data_root=self.data_root)
            if cand is not None:
                dst.parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(cand, dst)
                reused += sz
        return reused

    def _stage_model(self, downloads_root: Path) -> Path:
        dst_model = self.data_root / "models" / self.spec.dir_name
        src_model = downloads_root / "模型" / self.spec.dir_name
        if src_model.is_dir() and (src_model / "config.json").is_file():
            self.emit("res_status", f"正在整理 {self.spec.name} 至统一数据目录…")
            dst_model.parent.mkdir(parents=True, exist_ok=True)
            shutil.copytree(src_model, dst_model, dirs_exist_ok=True)
            return dst_model
        if _is_model_dir_complete(dst_model):
            return dst_model
        raise RuntimeError(f"未找到已下载的 {self.spec.name} 模型文件。")

    def _update_install_json(self, *, env_py: Path | None = None, model_dir: Path | None = None) -> None:
        cfg_path = self.data_root / "config" / "install.json"
        existing = {}
        if cfg_path.is_file():
            try:
                loaded = json.loads(cfg_path.read_text(encoding="utf-8-sig"))
                if isinstance(loaded, dict):
                    existing = loaded
            except (OSError, ValueError, TypeError):
                pass
        if env_py is not None:
            existing["runtime_python"] = str(env_py)
        if model_dir is not None:
            models_map = existing.get("models")
            if not isinstance(models_map, dict):
                models_map = {}
            models_map[self.spec.model_id] = str(model_dir)
            existing["models"] = models_map
            if self.spec.model_id == DEFAULT_MODEL_ID or "model_path" not in existing:
                existing["model_path"] = str(model_dir)
        write_json(cfg_path, existing)

    def run(self) -> None:
        st = get_resource_status(self.data_root, model_id=self.spec.model_id)
        need_runtime = self.mode in {"full", "runtime_only"} and not st["runtime_ready"]
        need_model = self.mode in {"full", "model_only"}

        if self.mode == "full" and st["ready"]:
            self.emit("res_status", f"正在校验已有 {self.spec.name} 模型完整性…")
            ok, msg = verify_model_integrity(cancel=self.cancel, model_id=self.spec.model_id, data_root=self.data_root)
            if ok:
                self.emit("res_done", msg)
                return
            self.emit("res_status", f"检测到模型文件异常（{msg}），正在自动进入修复流程…")
        elif self.mode == "model_only" and st["models"][self.spec.model_id]["installed"]:
            self.emit("res_status", f"正在校验已有 {self.spec.name} 模型完整性…")
            ok, msg = verify_model_integrity(cancel=self.cancel, model_id=self.spec.model_id, data_root=self.data_root)
            if ok:
                self.emit("res_done", msg)
                return
            self.emit("res_status", f"检测到 {self.spec.name} 文件异常（{msg}），正在修复…")

        downloads_root = self.data_root / "downloads"
        downloads_root.mkdir(parents=True, exist_ok=True)

        plan = estimate_install_plan(
            self.spec.model_id,
            include_runtime=(self.mode in {"full", "runtime_only"}),
            data_root=self.data_root,
        )
        free_bytes = shutil.disk_usage(downloads_root).free
        if plan["download_bytes"] > 0 and free_bytes < plan["required_free_bytes"]:
            raise RuntimeError(
                f"磁盘空间不足：本次准备预计需下载 {format_size(plan['download_bytes'])}，"
                f"建议预留至少 {format_size(plan['required_free_bytes'])}，当前可用 {format_size(free_bytes)}。"
            )

        scripts_dir = str(script_path().resolve())
        import sys
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)
        import download_tts as dt

        combined_files = []
        rt_manifest = load_runtime_manifest()
        if need_runtime:
            combined_files.extend(rt_manifest.get("files", []))
        if need_model:
            model_manifest = load_model_manifest(self.spec.model_id)
            reused = self._reuse_sibling_model_files(downloads_root, model_manifest)
            if reused > 0:
                self.emit("res_status", f"已自动复用本地一致的公共模型文件（节省 {format_size(reused)} 下载量）…")
            combined_files.extend(model_manifest.get("files", []))

        manifest = resolve_manifest_for_source(
            {"schema": 1, "model": self.spec.repo_id, "files": combined_files}, self.source_key
        )

        def _forward(ev):
            kind = ev.get("kind", "")
            if kind == "progress":
                self.emit("res_progress", {
                    "done": ev.get("done", ev.get("overall_done", 0)),
                    "total": max(1, ev.get("total", ev.get("overall_total", 1))),
                    "speed": ev.get("speed", 0.0),
                    "eta": ev.get("eta"),
                    "file": ev.get("file", ""),
                })
            elif kind == "log":
                self.emit("res_status", ev.get("text", ""))

        if manifest["files"]:
            self.emit("res_status", f"使用来源方案：{SOURCE_LABELS[self.source_key]}，正在校验并下载缺失资源…")
            downloader = dt.Downloader(downloads_root, manifest, _forward, cancel=self.cancel)
            downloader.run()

        env_py = st["runtime_python"]
        if self.mode in {"full", "runtime_only"}:
            base_py = self._ensure_private_python(downloads_root, rt_manifest)
            env_py = self._ensure_venv_and_deps(base_py, downloads_root)
            self._update_install_json(env_py=env_py)

        if need_model:
            model_dir = self._stage_model(downloads_root)
            self._update_install_json(env_py=env_py, model_dir=model_dir)
            ok, msg = verify_model_integrity(cancel=self.cancel, model_id=self.spec.model_id, data_root=self.data_root)
            if not ok:
                raise RuntimeError(f"{self.spec.name} 安装后校验未通过：{msg}")

        if self.mode == "runtime_only":
            self.emit("res_done", "共享离线运行环境已安装并验证通过。")
        elif self.mode == "model_only":
            self.emit("res_done", f"{self.spec.name} 模型已下载并校验通过。")
        else:
            self.emit("res_done", f"私有 Python、离线推理依赖与 {self.spec.name} 模型已全部安装并验证通过，正在加载声音…")
