"""Automated tests for ResourcePreparer's post-download private Python & offline wheel installation."""
import hashlib
import json
import subprocess
import sys
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "app") not in sys.path:
    sys.path.insert(0, str(ROOT / "app"))

import resource_manager


def _make_fake_installer(downloads: Path):
    inst = downloads / "安装包" / "python-3.12.10-amd64.exe"
    inst.parent.mkdir(parents=True, exist_ok=True)
    payload = b"fake-python-installer-bytes"
    inst.write_bytes(payload)
    manifest = {
        "files": [{
            "path": "安装包/python-3.12.10-amd64.exe",
            "size": len(payload),
            "sha256": hashlib.sha256(payload).hexdigest(),
        }]
    }
    return inst, manifest


def test_private_python_and_offline_wheel_pipeline_order(tmp_path):
    data_root = tmp_path / "JianVoxData"
    downloads = data_root / "downloads"
    inst, manifest = _make_fake_installer(downloads)
    (downloads / "安装包" / "wheels").mkdir(parents=True, exist_ok=True)
    model_src = downloads / "模型" / "Qwen3-TTS-12Hz-1.7B-CustomVoice"
    model_src.mkdir(parents=True, exist_ok=True)
    (model_src / "config.json").write_text("{}", encoding="utf-8")
    (model_src / "model.safetensors").write_bytes(b"weights")

    calls = []
    events = []

    def fake_runner(cmd, *, timeout=1800):
        calls.append(cmd)
        if str(inst) in cmd[0]:
            py_exe = data_root / "runtime" / "python" / "python.exe"
            py_exe.parent.mkdir(parents=True, exist_ok=True)
            py_exe.write_bytes(b"py")
        elif len(cmd) >= 3 and cmd[1:3] == ["-m", "venv"]:
            env_py = Path(cmd[3]) / "Scripts" / "python.exe"
            env_py.parent.mkdir(parents=True, exist_ok=True)
            env_py.write_bytes(b"venv_py")
        return subprocess.CompletedProcess(cmd, 0, "OK", "")

    prep = resource_manager.ResourcePreparer(lambda k, d: events.append((k, d)), data_root=data_root, runner=fake_runner)
    base_py = prep._ensure_private_python(downloads, manifest)
    env_py = prep._ensure_venv_and_deps(base_py, downloads)
    model_dir = prep._stage_model(downloads)

    assert base_py == data_root / "runtime" / "python" / "python.exe"
    assert env_py == data_root / "runtime" / "environment" / "Scripts" / "python.exe"
    assert (model_dir / "config.json").is_file()
    # Verify exact security flags: private user install, no PATH modification, --no-index --require-hashes
    assert "InstallAllUsers=0" in calls[0] and "PrependPath=0" in calls[0]
    assert calls[1][1:3] == ["-m", "venv"]
    assert "--no-index" in calls[2] and "--require-hashes" in calls[2]
    assert calls[3][1:3] == ["-m", "pip"] and calls[3][3] == "check"
    assert "torch.cuda.is_available()" in calls[4][2]


def test_private_python_rejects_corrupted_installer_sha256(tmp_path):
    data_root = tmp_path / "JianVoxData"
    downloads = data_root / "downloads"
    inst, manifest = _make_fake_installer(downloads)
    manifest["files"][0]["sha256"] = "0" * 64
    called = []
    prep = resource_manager.ResourcePreparer(lambda *_: None, data_root=data_root, runner=lambda *a, **kw: called.append(a))
    with pytest.raises(RuntimeError, match="SHA-256"):
        prep._ensure_private_python(downloads, manifest)
    assert not called


def test_offline_install_failure_does_not_write_install_json(tmp_path):
    data_root = tmp_path / "JianVoxData"
    downloads = data_root / "downloads"
    (downloads / "安装包" / "wheels").mkdir(parents=True, exist_ok=True)
    base_py = data_root / "runtime" / "python" / "python.exe"
    base_py.parent.mkdir(parents=True, exist_ok=True)
    base_py.write_bytes(b"py")

    def failing_runner(cmd, *, timeout=1800):
        if len(cmd) >= 3 and cmd[1:3] == ["-m", "venv"]:
            env_py = Path(cmd[3]) / "Scripts" / "python.exe"
            env_py.parent.mkdir(parents=True, exist_ok=True)
            env_py.write_bytes(b"venv_py")
            return subprocess.CompletedProcess(cmd, 0, "", "")
        return subprocess.CompletedProcess(cmd, 1, "", "pip failed")

    prep = resource_manager.ResourcePreparer(lambda *_: None, data_root=data_root, runner=failing_runner)
    with pytest.raises(RuntimeError, match="离线依赖安装失败"):
        prep._ensure_venv_and_deps(base_py, downloads)
    assert not (data_root / "config" / "install.json").exists()


def test_resolve_manifest_actually_rewrites_urls_for_all_6_sources():
    mpath = ROOT / "scripts" / "download_manifest.json"
    raw = json.loads(mpath.read_text(encoding="utf-8"))
    assert len(raw["files"]) == 117

    hf_m = resource_manager.resolve_manifest_for_source(raw, "official_hf")
    model_hf = next(f for f in hf_m["files"] if f["path"].endswith("Qwen3-TTS-12Hz-1.7B-CustomVoice/model.safetensors"))
    torch_hf = next(f for f in hf_m["files"] if "torch-2.7.1+cu128" in f["path"])
    py_hf = next(f for f in hf_m["files"] if f["path"].endswith("python-3.12.10-amd64.exe"))
    assert model_hf["urls"][0].startswith("https://huggingface.co/")
    assert torch_hf["urls"][0].startswith("https://download.pytorch.org/")
    assert py_hf["urls"][0].startswith("https://www.python.org/")

    nju_m = resource_manager.resolve_manifest_for_source(raw, "cn_edu")
    model_nju = next(f for f in nju_m["files"] if f["path"].endswith("Qwen3-TTS-12Hz-1.7B-CustomVoice/model.safetensors"))
    torch_nju = next(f for f in nju_m["files"] if "torch-2.7.1+cu128" in f["path"])
    assert model_nju["urls"][0].startswith("https://modelscope.cn/")
    assert torch_nju["urls"][0].startswith("https://mirrors.nju.edu.cn/")

    for key in resource_manager.SOURCE_PROFILES:
        res = resource_manager.resolve_manifest_for_source(raw, key)
        assert len(res["files"]) == 117
        assert all(f["urls"] and f["sha256"] for f in res["files"])


def test_subprocess_heavy_output_does_not_deadlock(tmp_path):
    prep = resource_manager.ResourcePreparer(lambda *_: None, data_root=tmp_path)
    # Emit >256 KB of stdout + stderr to prove zero pipe-buffer deadlock
    res = prep._run_subprocess([sys.executable, "-c", "import sys; print('x'*200000); print('e'*200000, file=sys.stderr)"], timeout=15)
    assert res.returncode == 0


def test_install_path_portability_and_rejection(tmp_path):
    import settings
    original, moved = tmp_path / "original", tmp_path / "moved"
    relative = settings.stored_install_path(original / "runtime" / "python.exe", original)
    assert relative == "runtime/python.exe"
    assert settings.resolve_install_path(relative, moved) == (moved / "runtime" / "python.exe").resolve()

    external = tmp_path / "external" / "python.exe"
    stored = settings.stored_install_path(external, original)
    assert Path(stored).is_absolute()
    assert settings.resolve_install_path(stored, original) == external.resolve()

    for bad in (None, "", "  ", "bad\0path"):
        with pytest.raises(ValueError):
            settings.resolve_install_path(bad)


