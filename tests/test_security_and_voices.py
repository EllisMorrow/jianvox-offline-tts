"""Security and multi-voice regression tests for ReadSkiff."""
import sys
import zipfile
from pathlib import Path
import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT / "app"))

import model_manager
import settings


def test_voices_catalog_and_assets():
    assert len(settings.VOICES) == 3
    assert "default" in settings.VALID_VOICES
    vdir = settings.voices_directory()
    for vid in settings.VALID_VOICES:
        if vid == "default":
            continue
        assert (vdir / f"{vid}.wav").is_file(), f"Missing voice wav: {vid}"
        assert (vdir / f"{vid}.txt").is_file(), f"Missing voice transcript: {vid}"


def test_install_path_blocks_escape(tmp_path):
    with pytest.raises(ValueError):
        settings.resolve_install_path(r"C:\Windows\System32\cmd.exe", project=tmp_path)


def test_safe_extract_zip_blocks_path_traversal(tmp_path):
    bad_zip = tmp_path / "evil.zip"
    with zipfile.ZipFile(bad_zip, "w") as zf:
        zf.writestr("../escape.txt", "pwned")
    with pytest.raises(model_manager.ManagerError):
        model_manager.safe_extract_zip(bad_zip, tmp_path / "out")


def test_safe_extract_zip_blocks_symlink(tmp_path):
    sym_zip = tmp_path / "sym.zip"
    with zipfile.ZipFile(sym_zip, "w") as zf:
        info = zipfile.ZipInfo("link.txt")
        info.external_attr = (0o120777 << 16)
        zf.writestr(info, "/etc/passwd")
    with pytest.raises(model_manager.ManagerError):
        model_manager.safe_extract_zip(sym_zip, tmp_path / "out")


def test_manifest_urls_https_and_whitelisted():
    for item in model_manager.MANIFEST:
        model_manager._validate_url(item.url)
        assert len(item.sha256) == 64
        assert item.size > 0


def test_cpu_backend_manifest_is_cuda_free():
    for item in model_manager.CPU_RUNTIME_ITEMS:
        assert "cuda" not in item.url.lower()
        assert "cpu" in item.url.lower()
    assert len(model_manager.CPU_RUNTIME_ITEMS) == 1
    assert model_manager.CPU_RUNTIME_ITEMS[0].size < 50_000_000

