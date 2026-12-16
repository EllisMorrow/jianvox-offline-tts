"""Regression tests for Clipboard -> MP3 feature and Win32 CF_HDROP file clipboard."""
import queue
import sys
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import Mock, patch
import pytest

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "app") not in sys.path:
    sys.path.insert(0, str(ROOT / "app"))

import reader_app
import win_native


def _make_stub_app(tmp_path):
    app = reader_app.App.__new__(reader_app.App)
    app.events = queue.Queue()
    app.closed = False
    app.exporting = False
    app.estimating = False
    app.export_id = None
    app.export_summary = ""
    app.export_chapters_saved = 0
    app.export_chaptered = False
    app.export_error = None
    app.export_to_clipboard = False
    app.export_clipboard_path = None
    app.export_clipboard_sequence = None
    app.last_clipboard_mp3 = None
    app.preferences = SimpleNamespace(
        voice="Serena",
        style="温和自然",
        speed=1.1,
        export_directory="D:/ExistingExports",
        model_enabled=True,
        symbol_filter_enabled=False,
        ignored_symbols="",
    )
    app.reader = SimpleNamespace(ready=True, number=7, submit=Mock(return_value=7))
    app.status = SimpleNamespace(value="", set=lambda v: setattr(app.status, "value", v), get=lambda: app.status.value)
    app.dot = SimpleNamespace(configure=Mock())
    app.export_button = SimpleNamespace(configure=Mock())
    app.clipboard_mp3_button = SimpleNamespace(configure=Mock())
    app.estimate_button = SimpleNamespace(configure=Mock())
    app.pause_button = SimpleNamespace(configure=Mock())
    app.export_mode_menu = SimpleNamespace(configure=Mock())
    app.retry_copy_mp3_button = SimpleNamespace(grid=Mock(), grid_remove=Mock())
    app.export_progress = SimpleNamespace(set=Mock())
    app.ui = SimpleNamespace(show_export_progress=Mock(), hide_export_progress=Mock())
    app.save_playback = Mock()
    app.root = SimpleNamespace(winfo_id=lambda: 0, after=Mock())
    return app


def test_next_clipboard_mp3_path_is_unique_and_private(tmp_path):
    p1 = reader_app.App.next_clipboard_mp3_path(tmp_path)
    p1.write_bytes(b"mp3")
    p2 = reader_app.App.next_clipboard_mp3_path(tmp_path)
    assert p1 != p2
    assert p1.name.startswith("JianVox_") and p1.suffix == ".mp3"
    assert p2.name.startswith("JianVox_") and p2.suffix == ".mp3"


@pytest.mark.skipif(sys.platform != "win32", reason="Win32 clipboard test")
def test_win32_cf_hdrop_unicode_chinese_space_and_sequence_protection(tmp_path):
    sub = tmp_path / "中文 目录 空格"
    sub.mkdir()
    mp3 = sub / "JianVox_测试 音频.mp3"
    mp3.write_bytes(b"ID3fake-mp3-data")

    # 1. Copy real file with Unicode/Chinese/space path to Windows clipboard
    assert win_native.copy_file_to_clipboard(mp3) is True
    files = win_native.clipboard_files()
    assert len(files) == 1
    assert Path(files[0]).resolve() == mp3.resolve()

    # 2. Sequence mismatch must NOT overwrite clipboard
    wrong_seq = (win_native.U.GetClipboardSequenceNumber() + 999) & 0xFFFFFFFF
    mp3_other = sub / "other.mp3"
    mp3_other.write_bytes(b"ID3other")
    assert win_native.copy_file_to_clipboard(mp3_other, expected_sequence=wrong_seq) is False
    assert Path(win_native.clipboard_files()[0]).resolve() == mp3.resolve()

    # 3. Missing file raises FileNotFoundError before touching clipboard
    with pytest.raises(FileNotFoundError):
        win_native.copy_file_to_clipboard(sub / "missing.mp3")
    assert Path(win_native.clipboard_files()[0]).resolve() == mp3.resolve()


def test_clipboard_to_mp3_submits_single_mp3_without_mutating_prefs(tmp_path):
    app = _make_stub_app(tmp_path)
    with patch("reader_app.get_data_root", return_value=tmp_path), \
         patch("reader_app.clipboard_text", return_value=("你好世界", 42)) as mock_clip:
        app.clipboard_to_mp3()
    mock_clip.assert_called_once_with(with_sequence=True)
    app.reader.submit.assert_called_once()
    args, kwargs = app.reader.submit.call_args
    assert args[0] == "你好世界"
    assert args[1] == "Serena"
    assert kwargs["chaptered"] is False
    assert Path(kwargs["output"]).parent == tmp_path / "exports" / "clipboard"
    assert app.preferences.export_directory == "D:/ExistingExports"
    assert app.export_to_clipboard is True
    assert app.export_clipboard_sequence == 42


def test_clipboard_to_mp3_rejects_empty_or_nontext_clipboard(tmp_path):
    app = _make_stub_app(tmp_path)
    with patch("reader_app.clipboard_text", side_effect=win_native.CopyUnavailable("no text", code="no_text")):
        app.clipboard_to_mp3()
    assert app.status.value == "剪贴板中没有可生成音频的文字。"
    app.reader.submit.assert_not_called()


def test_clipboard_to_mp3_poll_done_changed_and_retry(tmp_path):
    app = _make_stub_app(tmp_path)
    mp3 = tmp_path / "JianVox_test.mp3"
    mp3.write_bytes(b"ID3")
    app.exporting = True
    app.export_id = 7
    app.export_to_clipboard = True
    app.export_clipboard_path = mp3
    app.export_clipboard_sequence = 42

    # Case 1: Clipboard changed during generation -> do not overwrite, show retry button
    app.events.put(("export_done", (7,)))
    with patch("reader_app.copy_file_to_clipboard", return_value=False) as mock_copy:
        app.poll()
    mock_copy.assert_called_once_with(mp3, expected_sequence=42, hwnd=0)
    assert "未自动覆盖" in app.status.value
    app.retry_copy_mp3_button.grid.assert_called_once()

    # Explicit user retry copies with expected_sequence=None and hides retry button
    with patch("reader_app.copy_file_to_clipboard", return_value=True) as mock_retry:
        app.retry_copy_clipboard_mp3()
    mock_retry.assert_called_once_with(mp3, expected_sequence=None, hwnd=0)
    app.retry_copy_mp3_button.grid_remove.assert_called_once()
    assert "Ctrl+V" in app.status.value


def test_clipboard_to_mp3_cancelled_or_stale_never_touches_clipboard(tmp_path):
    app = _make_stub_app(tmp_path)
    app.exporting = True
    app.export_id = 7
    app.export_to_clipboard = True
    app.export_clipboard_path = tmp_path / "cancelled.mp3"
    app.export_clipboard_sequence = 42

    # Stale event for job 6 is ignored
    app.events.put(("export_done", (6,)))
    # Cancel event for job 7 cleans up without touching clipboard
    app.events.put(("export_cancelled", 7))
    with patch("reader_app.copy_file_to_clipboard") as mock_copy:
        app.poll()
    mock_copy.assert_not_called()
    assert app.exporting is False
