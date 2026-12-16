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
    assert "default" in settings.VALID_VOICES
    assert "默认声音 · Audio8 原生" in settings.available_voices()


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


def test_wav_header_stripper_handles_extended_split_and_raw_pcm():
    from model_worker import _WavHeaderStripper
    pcm_payload = b"\x01\x02\x03\x04\x05\x06\x07\x08"

    # 1. Extended WAV header with LIST chunk split across tiny HTTP chunks
    list_chunk = b"LIST" + (6).to_bytes(4, "little") + b"INFOab"
    fmt_chunk = b"fmt " + (16).to_bytes(4, "little") + (b"\x00" * 16)
    data_hdr = b"data" + len(pcm_payload).to_bytes(4, "little")
    body = b"WAVE" + fmt_chunk + list_chunk + data_hdr + pcm_payload
    wav = b"RIFF" + len(body).to_bytes(4, "little") + body

    s1 = _WavHeaderStripper()
    out = b"".join(s1.feed(wav[i:i+5]) for i in range(0, len(wav), 5))
    assert out == pcm_payload

    # 2. Pure raw PCM passes through untouched
    raw = b"\x11\x22\x33\x44\x55\x66\x77\x88\x99\xaa\xbb\xcc\xdd\xee"
    s2 = _WavHeaderStripper()
    assert s2.feed(raw[:4]) + s2.feed(raw[4:]) == raw


