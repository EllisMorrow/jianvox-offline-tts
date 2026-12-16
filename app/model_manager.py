"""Built-in Audio8 model & audio.cpp runtime manager with resumable HTTPS downloads."""
from __future__ import annotations

from dataclasses import dataclass
import hashlib
import json
import os
from pathlib import Path
import shutil
import stat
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


MODEL_ITEM = DownloadItem(
    key="audio8_model",
    label=MODEL_DISPLAY_NAME,
    url=f"https://huggingface.co/audio-cpp/Audio8-TTS-Realistic-0.6b-GGUF/resolve/main/{MODEL_FILENAME}",
    size=1429460800,
    sha256="e8a2402b50341b12316f94e78afd8b69d38010c5d3ba3878d64ca8f9ea90a930",
    kind="model",
)

CUDA_RUNTIME_ITEMS: tuple[DownloadItem, ...] = (
    DownloadItem(
        key="audio_cpp_bin_cuda",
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
)

CPU_RUNTIME_ITEMS: tuple[DownloadItem, ...] = (
    DownloadItem(
        key="audio_cpp_bin_cpu",
        label=f"audio.cpp {AUDIO_CPP_VERSION} 推理引擎 (CPU 便携版)",
        url=f"https://github.com/0xShug0/audio.cpp/releases/download/{AUDIO_CPP_VERSION}/audio-{AUDIO_CPP_VERSION}-bin-windows-x64-cpu-portable.zip",
        size=41084349,
        sha256="a124ca7aa72a06384d69088bd8473320f45f787d2446cc34e975db6d57b49786",
        kind="runtime_zip",
    ),
)

MANIFEST: tuple[DownloadItem, ...] = CUDA_RUNTIME_ITEMS + CPU_RUNTIME_ITEMS + (MODEL_ITEM,)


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
        return False, "未检测到 NVIDIA 驱动（nvidia-smi 不可用），可切换 CPU 后端独立运行。"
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


CORE_RUNTIME_FILES = {
    "cuda": ("audiocpp_server.exe", "ggml.dll", "ggml-base.dll", "ggml-cuda.dll", "cudart64_13.dll", "cublas64_13.dll"),
    "cpu": ("audiocpp_server.exe", "ggml.dll", "ggml-base.dll"),
}


def _is_reparse_or_symlink(path: Path) -> bool:
    try:
        if path.is_symlink():
            return True
        st = os.lstat(path)
        attrs = getattr(st, "st_file_attributes", 0)
        return bool(attrs & 0x0400)  # FILE_ATTRIBUTE_REPARSE_POINT
    except OSError:
        return True


def _runtime_ready_for(backend: str) -> bool:
    rt_dir = runtime_directory(backend)
    if not rt_dir.is_dir() or _is_reparse_or_symlink(rt_dir):
        return False
    marker = rt_dir / ".verified.json"
    if not marker.is_file() or _is_reparse_or_symlink(marker):
        return False
    try:
        meta = json.loads(marker.read_text(encoding="utf-8"))
        if meta.get("version") != AUDIO_CPP_VERSION or meta.get("backend") != backend:
            return False
        files = meta.get("files")
        if not isinstance(files, dict):
            return False
        required = CORE_RUNTIME_FILES.get(backend, ("audiocpp_server.exe",))
        for fname in required:
            if fname not in files:
                return False
            fpath = rt_dir / fname
            if not fpath.is_file() or _is_reparse_or_symlink(fpath):
                return False
        return True
    except (OSError, ValueError):
        return False


def get_status(backend: str = "cuda") -> dict:
    """Fast status check without hashing multi-GB files on every launch."""
    model_path = model_file_path()
    rt_dir = runtime_directory(backend)
    model_ok = model_path.is_file() and not model_path.is_symlink() and model_path.stat().st_size == MODEL_ITEM.size
    runtime_ok = _runtime_ready_for(backend)
    return {
        "backend": backend,
        "model_name": MODEL_DISPLAY_NAME,
        "model_size": MODEL_ITEM.size,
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


def verify_integrity(backend: str = "cuda", emit=None, cancel: threading.Event | None = None) -> tuple[bool, str]:
    """Perform real SHA-256 verification on local model and runtime executable."""
    model_path = model_file_path()
    if not model_path.is_file() or model_path.is_symlink():
        return False, "缺少本地 Audio8 模型文件。"
    if emit:
        emit("prepare_status", "正在校验 Audio8 模型 SHA-256 完整性…")
    actual_model = sha256_file(model_path, cancel=cancel)
    if actual_model != MODEL_ITEM.sha256:
        return False, "Audio8 模型 SHA-256 校验不匹配，文件可能已损坏，请删除后重新下载。"

    exe_path = server_executable(backend)
    if not exe_path.is_file() or _is_reparse_or_symlink(exe_path):
        return False, f"缺少 {backend.upper()} 后端对应的 audio.cpp 推理程序。"
    rt_dir = exe_path.parent
    marker = rt_dir / ".verified.json"
    if not marker.is_file() or _is_reparse_or_symlink(marker):
        return False, f"缺少 {backend.upper()} 后端的可信校验记录，请点击一键准备以完成完整校验。"
    if emit:
        emit("prepare_status", "正在校验 audio.cpp 核心 EXE 与 DLL 完整性…")
    try:
        meta = json.loads(marker.read_text(encoding="utf-8"))
        files = meta.get("files", {})
        for fname in CORE_RUNTIME_FILES.get(backend, ("audiocpp_server.exe",)):
            expected = files.get(fname)
            fpath = rt_dir / fname
            if not expected or not fpath.is_file() or _is_reparse_or_symlink(fpath):
                return False, f"运行组件缺失关键文件或校验记录：{fname}，请重新准备。"
            if sha256_file(fpath, cancel=cancel) != expected:
                return False, f"运行组件文件校验失败：{fname}，请重新准备。"
    except (OSError, ValueError):
        return False, "推理组件校验清单损坏，请重新准备。"
    return True, f"SHA-256 完整性校验通过（Audio8 模型与 {backend.upper()} 核心 EXE/DLL 均完整可用）。"


def safe_extract_zip(zip_path: Path, dest_dir: Path, cancel: threading.Event | None = None) -> None:
    MAX_TOTAL_BYTES = 2_600_000_000  # 2.6 GB guard against zip bombs
    MAX_FILE_BYTES = 1_100_000_000   # 1.1 GB per single extracted file
    dest_root = dest_dir.resolve()
    dest_root.mkdir(parents=True, exist_ok=True)
    extracted_total = 0
    with zipfile.ZipFile(zip_path, "r") as zf:
        for info in zf.infolist():
            if cancel is not None and cancel.is_set():
                raise ManagerPaused("解压已暂停。")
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
        if p.is_file() and not p.is_symlink():
            p.unlink()
            removed = True
    return removed


class ModelPreparer:
    """Resumable, cancellable downloader & verifier for Audio8 and audio.cpp."""

    def __init__(self, emit, cancel: threading.Event | None = None, *, base_dir: Path | None = None, backend: str = "cuda"):
        self.emit = emit
        self.cancel = cancel or threading.Event()
        self.base_dir = Path(base_dir).resolve() if base_dir else PROJECT
        self.backend = backend if backend in {"cuda", "cpu"} else "cuda"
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
            "--proto", "=https",
            "--proto-redir", "=https",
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

        self.emit("prepare_status", f"正在校验 {item.label} SHA-256 完整性…")
        actual = sha256_file(part, cancel=self.cancel)
        if actual != item.sha256:
            part.unlink(missing_ok=True)
            raise ManagerError(f"{item.label} SHA-256 校验失败，已清理损坏文件，请重新下载。")
        os.replace(part, dest)

    def run(self) -> None:
        status = get_status(self.backend)
        needed: list[DownloadItem] = []
        runtime_items = CPU_RUNTIME_ITEMS if self.backend == "cpu" else CUDA_RUNTIME_ITEMS
        if not status["runtime_ok"]:
            needed.extend(runtime_items)
        if not status["model_ok"]:
            needed.append(MODEL_ITEM)

        if not needed:
            ok, msg = verify_integrity(self.backend, emit=self.emit, cancel=self.cancel)
            if not ok:
                raise ManagerError(msg)
            self.emit("prepare_done", msg)
            return

        total_bytes = sum(item.size for item in needed)
        free_bytes = shutil.disk_usage(self.base_dir).free
        extra = (1536 if self.backend == "cuda" else 256) * 1024 * 1024
        required_bytes = total_bytes + extra
        if free_bytes < required_bytes:
            raise ManagerError(
                f"磁盘空间不足：需要至少 {format_size(required_bytes)}，当前仅剩 {format_size(free_bytes)}。"
            )

        downloads_dir = self.base_dir / "runtime" / "_downloads"
        rt_dir = runtime_directory(self.backend)
        staging_dir = self.base_dir / "runtime" / f"_staging_{self.backend}"
        model_path = model_file_path()
        already_done = 0
        extracted_runtime = False

        if any(i.kind == "runtime_zip" for i in needed):
            shutil.rmtree(staging_dir, ignore_errors=True)
            staging_dir.mkdir(parents=True, exist_ok=True)

        try:
            for item in needed:
                if self.cancel.is_set():
                    raise ManagerPaused("准备已暂停。")
                if item.kind == "model":
                    dest = model_path
                    if dest.is_file() and dest.stat().st_size == item.size:
                        self.emit("prepare_status", f"正在校验已有 {item.label} SHA-256…")
                        if sha256_file(dest, cancel=self.cancel) == item.sha256:
                            already_done += item.size
                            continue
                        dest.unlink(missing_ok=True)
                    self._download_with_resume(item, dest, already_done, total_bytes)
                    already_done += item.size
                else:
                    zip_dest = downloads_dir / f"{item.key}.zip"
                    need_dl = True
                    if zip_dest.is_file() and zip_dest.stat().st_size == item.size:
                        self.emit("prepare_status", f"正在校验缓存 {item.label} SHA-256…")
                        if sha256_file(zip_dest, cancel=self.cancel) == item.sha256:
                            need_dl = False
                        else:
                            zip_dest.unlink(missing_ok=True)
                    if need_dl:
                        self._download_with_resume(item, zip_dest, already_done, total_bytes)
                    already_done += item.size
                    self.emit("prepare_status", f"正在安全解压 {item.label} 到临时目录…")
                    safe_extract_zip(zip_dest, staging_dir, cancel=self.cancel)
                    zip_dest.unlink(missing_ok=True)
                    extracted_runtime = True

            if extracted_runtime:
                self.emit("prepare_status", "正在校验解压后的核心 EXE 与 DLL…")
                verified_files = {}
                for fname in CORE_RUNTIME_FILES.get(self.backend, ("audiocpp_server.exe",)):
                    fpath = staging_dir / fname
                    if not fpath.is_file() or _is_reparse_or_symlink(fpath):
                        raise ManagerError(f"解压后缺少核心运行文件：{fname}，已中止。")
                    verified_files[fname] = sha256_file(fpath, cancel=self.cancel)
                (staging_dir / ".verified.json").write_text(json.dumps({
                    "version": AUDIO_CPP_VERSION,
                    "backend": self.backend,
                    "files": verified_files,
                }, indent=2), encoding="utf-8")
                if rt_dir.exists():
                    shutil.rmtree(rt_dir)
                os.replace(staging_dir, rt_dir)
        finally:
            if staging_dir.exists():
                shutil.rmtree(staging_dir, ignore_errors=True)

        self.emit("prepare_done", f"Audio8 模型与 {self.backend.upper()} 推理组件准备并校验完成，正在加载声音…")
