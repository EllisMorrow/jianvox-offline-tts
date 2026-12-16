"""Built-in resource manager for JianVox v1.0.0: 6 download source profiles,
legacy resource auto-reuse, resumable HTTPS downloads, SHA-256 verification,
and offline private Python 3.12 runtime setup.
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
from urllib.parse import urlsplit

from settings import (
    PROJECT,
    get_data_root,
    model_directory,
    runtime_python,
    script_path,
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
        "label": "官方③：官方自动选择",
        "desc": "在 ModelScope 与 Hugging Face 间自动择优；依赖走官方源",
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
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if value < 1024 or unit == "TB":
            return f"{value:.2f} {unit}" if unit in ("GB", "TB") else f"{value:.1f} {unit}"
        value /= 1024
    return f"{value:.2f} TB"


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


def load_manifest_summary() -> tuple[int, int]:
    """Return (file_count, total_bytes) from original download_manifest.json."""
    mpath = script_path("download_manifest.json")
    if not mpath.is_file():
        return 0, 0
    data = json.loads(mpath.read_text(encoding="utf-8"))
    files = data.get("files", [])
    return len(files), sum(int(f.get("size", 0)) for f in files)


def resolve_manifest_for_source(manifest: dict, source_key: str) -> dict:
    """Rewrite/reorder each of the 117 manifest items' URLs according to source_key
    while strictly preserving pinned sizes, paths, and SHA-256 hashes."""
    profile = SOURCE_PROFILES.get(source_key, SOURCE_PROFILES["cn_aliyun"])
    resolved_files = []
    for item in manifest.get("files", []):
        new_item = dict(item)
        orig_urls = list(item.get("urls", []))
        path = item["path"]
        urls: list[str] = []

        if "Qwen3-TTS-12Hz-1.7B-CustomVoice/" in path:
            rel = path.split("Qwen3-TTS-12Hz-1.7B-CustomVoice/", 1)[1]
            ms_url = orig_urls[0] if orig_urls else f"https://modelscope.cn/models/Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice/resolve/master/{rel}"
            hf_url = f"https://huggingface.co/Qwen/Qwen3-TTS-12Hz-1.7B-CustomVoice/resolve/main/{rel}"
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
            # Ordinary PyPI wheels/sdists: prioritize chosen mirror/official, keep verified originals as fallback
            if "pypi.org" in profile["pypi"]:
                # Keep original verified URLs as fallback after official PyPI if present
                urls = list(orig_urls)
            elif "huaweicloud.com" in profile["pypi"]:
                urls = sorted(orig_urls, key=lambda u: 0 if "huaweicloud" in u else 1)
            elif "mirrors.nju.edu.cn" in profile["pypi"]:
                urls = sorted(orig_urls, key=lambda u: 0 if "nju.edu.cn" in u else 1)
            else:
                urls = sorted(orig_urls, key=lambda u: 0 if "aliyun" in u else 1)

        # Deduplicate while preserving order
        seen = set()
        deduped = []
        for u in urls + orig_urls:
            if u not in seen:
                seen.add(u)
                deduped.append(u)
        new_item["urls"] = deduped
        resolved_files.append(new_item)
    return {**manifest, "files": resolved_files}


def get_resource_status(data_root: Path | None = None) -> dict:
    """Fast status check across specified or active unified data root."""
    root = Path(data_root).resolve() if data_root else get_data_root()
    if data_root is not None:
        model_dir = root / "models" / "Qwen3-TTS-12Hz-1.7B-CustomVoice"
        rt_py = root / "runtime" / "environment" / "Scripts" / "python.exe"
        if not rt_py.is_file():
            rt_py = None
    else:
        model_dir = model_directory()
        rt_py = runtime_python()
    model_ok = (
        (model_dir / "config.json").is_file()
        and (model_dir / "model.safetensors").is_file()
        and (model_dir / "speech_tokenizer" / "model.safetensors").is_file()
    )
    runtime_ok = rt_py is not None and rt_py.is_file()
    deps_ok = False
    if runtime_ok:
        sp = rt_py.parent.parent / "Lib" / "site-packages"
        deps_ok = (sp / "torch").is_dir() and (sp / "faster_qwen3_tts").is_dir()
    legacy_reused = model_ok and not str(model_dir).startswith(str(root))
    return {
        "data_root": root,
        "model_dir": model_dir,
        "model_ok": model_ok,
        "runtime_python": rt_py,
        "runtime_ok": runtime_ok,
        "deps_ok": deps_ok,
        "ready": model_ok and runtime_ok and deps_ok,
        "legacy_reused": legacy_reused,
    }


def sha256_file(path: Path, cancel: threading.Event | None = None) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while chunk := f.read(8 * 1024 * 1024):
            if cancel is not None and cancel.is_set():
                raise InterruptedError("校验已暂停。")
            h.update(chunk)
    return h.hexdigest().lower()


def verify_model_integrity(cancel: threading.Event | None = None) -> tuple[bool, str]:
    """Verify Qwen3-TTS model files against original download_manifest.json SHA-256."""
    mpath = script_path("download_manifest.json")
    if not mpath.is_file():
        return False, "缺少原始下载清单 download_manifest.json。"
    model_dir = model_directory()
    if not model_dir.is_dir():
        return False, "尚未准备 Qwen3-TTS 1.7B 模型。"
    manifest = json.loads(mpath.read_text(encoding="utf-8"))
    model_items = [i for i in manifest.get("files", []) if "Qwen3-TTS-12Hz-1.7B-CustomVoice/" in i["path"]]
    for item in model_items:
        rel = item["path"].split("Qwen3-TTS-12Hz-1.7B-CustomVoice/", 1)[1]
        fpath = model_dir / rel
        if not fpath.is_file() or fpath.stat().st_size != item["size"]:
            return False, f"模型文件缺失或大小不匹配：{rel}"
        if sha256_file(fpath, cancel=cancel) != item["sha256"].lower():
            return False, f"模型文件 SHA-256 校验失败：{rel}"
    return True, f"模型完整性校验通过（共 {len(model_items)} 个核心文件全部匹配原版 SHA-256）。"


def clean_download_cache() -> int:
    """Remove redundant wheel/installer archives after offline setup is verified."""
    st = get_resource_status()
    if not st["ready"]:
        raise RuntimeError("请先确保模型与运行环境已就绪，再清理下载缓存。")
    freed = 0
    for base in (get_data_root() / "downloads", PROJECT / ".downloads"):
        pkg_dir = base / "安装包"
        if pkg_dir.is_dir():
            for f in pkg_dir.rglob("*"):
                if f.is_file():
                    freed += f.stat().st_size
            shutil.rmtree(pkg_dir, ignore_errors=True)
    return freed


class ResourcePreparer:
    """Background orchestrator: download -> SHA-256 verify -> private Python 3.12
    install -> isolated venv -> offline hash-verified wheel install -> GPU check
    -> unified install.json commit.
    """

    def __init__(self, emit, cancel: threading.Event | None = None, *, source_key: str = "cn_aliyun",
                 data_root: Path | None = None, runner=None):
        self.emit = emit
        self.cancel = cancel or threading.Event()
        self.source_key = source_key if source_key in SOURCE_PROFILES else "cn_aliyun"
        self.data_root = Path(data_root).resolve() if data_root else get_data_root()
        self._runner = runner or self._run_subprocess

    @staticmethod
    def _clean_env() -> dict[str, str]:
        return {k: v for k, v in os.environ.items()
                if k.upper() not in {"PYTHONHOME", "PYTHONPATH", "_MEIPASS", "_MEIPASS2"}}

    def _run_subprocess(self, cmd: list[str], *, timeout: int = 1800) -> subprocess.CompletedProcess:
        creationflags = getattr(subprocess, "CREATE_NO_WINDOW", 0) if os.name == "nt" else 0
        # Use DEVNULL for stdout/stderr to guarantee zero pipe-buffer deadlock on verbose pip installs.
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

    def _stage_model(self, downloads_root: Path) -> Path:
        dst_model = self.data_root / "models" / "Qwen3-TTS-12Hz-1.7B-CustomVoice"
        if (dst_model / "config.json").is_file() and (dst_model / "model.safetensors").is_file():
            return dst_model
        src_model = downloads_root / "模型" / "Qwen3-TTS-12Hz-1.7B-CustomVoice"
        if not (src_model / "config.json").is_file():
            raise RuntimeError("未找到已下载的 Qwen3-TTS 模型文件。")
        self.emit("res_status", "正在整理模型至统一数据目录…")
        dst_model.parent.mkdir(parents=True, exist_ok=True)
        shutil.copytree(src_model, dst_model, dirs_exist_ok=True)
        return dst_model

    def run(self) -> None:
        st = get_resource_status(self.data_root)
        if st["ready"]:
            self.emit("res_status", "正在校验已有 Qwen3-TTS 模型完整性…")
            ok, msg = verify_model_integrity(cancel=self.cancel)
            if ok:
                self.emit("res_done", msg)
                return
            self.emit("res_status", f"检测到模型文件异常（{msg}），正在自动进入修复流程…")

        downloads_root = self.data_root / "downloads"
        downloads_root.mkdir(parents=True, exist_ok=True)

        # Disk space guard (at least 18 GB free when starting from scratch)
        free_bytes = shutil.disk_usage(downloads_root).free
        if not st["model_ok"] and free_bytes < 18 * 1024**3:
            raise RuntimeError(
                f"磁盘空间不足：首次完整准备与安装建议预留至少 18 GB，当前可用 {format_size(free_bytes)}。"
            )

        scripts_dir = str(script_path().resolve())
        import sys
        if scripts_dir not in sys.path:
            sys.path.insert(0, scripts_dir)
        import download_tts as dt

        raw_manifest = dt.load_manifest(script_path("download_manifest.json"))
        manifest = resolve_manifest_for_source(raw_manifest, self.source_key)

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

        self.emit("res_status", f"使用来源方案：{SOURCE_LABELS[self.source_key]}，正在校验并下载缺失资源…")
        downloader = dt.Downloader(downloads_root, manifest, _forward, cancel=self.cancel)
        downloader.run()

        # Post-download automated installation pipeline
        base_py = self._ensure_private_python(downloads_root, manifest)
        env_py = self._ensure_venv_and_deps(base_py, downloads_root)
        model_dir = self._stage_model(downloads_root)

        from settings import write_json
        write_json(self.data_root / "config" / "install.json", {
            "model_path": str(model_dir),
            "runtime_python": str(env_py),
        })
        self.emit("res_done", "私有 Python、离线推理依赖与 Qwen3-TTS 模型已全部安装并验证通过，正在加载声音…")
