"""Task coordination without constructing windows or loading a model."""
from collections import OrderedDict
from types import SimpleNamespace
from unittest.mock import Mock, patch
import hashlib
import queue
import threading
import unittest
import tempfile
from pathlib import Path

from reader_app import App
from reader_core import Reader, AudioBuffer
from export_estimate import analyze_text, select_sample, Calibration
from runtime_errors import RuntimeIssue
from ui_themes import get_palette


class WorkflowTests(unittest.TestCase):
    def test_filter_applies_to_editor_and_both_selection_sources(self):
        for source in ('editor', 'clipboard', 'uia'):
            app = self.app()
            reader = self.reader_without_worker(app)
            app.preferences.symbol_filter_enabled = True
            app.preferences.ignored_symbols = '*#'
            app.read('**你好** # Hello', source=source)
            self.assertEqual(reader.pending.parts, ['你好 Hello'])
            app.text.delete.assert_not_called()
            reader.stop()
            app.preferences.symbol_filter_enabled = False
            app.read('**你好** # Hello', source=source)
            self.assertEqual(reader.pending.parts, ['**你好** # Hello'])

    def test_export_filters_the_model_input_without_changing_editor(self):
        app = self.app()
        reader = self.reader_without_worker(app)
        app.preferences.symbol_filter_enabled = True
        app.preferences.ignored_symbols = '*#'
        app.preferences.export_directory = ''
        app.text.get.return_value = '**你好** # Hello'
        app.export_mode = Mock()
        app.export_mode.get.return_value = '单个 MP3'
        app.export_directory = Mock()
        app.export_progress = Mock()
        app.persist = Mock()
        with tempfile.TemporaryDirectory() as folder:
            with patch('reader_app.filedialog.asksaveasfilename', return_value=str(Path(folder)/'test.mp3')):
                app.export_mp3()
            self.assertEqual(reader.pending.parts, ['你好 Hello'])
            self.assertTrue(app.exporting)
            app.text.delete.assert_not_called()

    def app(self):
        app = App.__new__(App)
        app.reader = SimpleNamespace(ready=True, number=1, stop=Mock(),
                                     audio=SimpleNamespace(active=False))
        app.exporting = app.estimating = app.closed = False
        app.estimate_id = app.estimate_job = app.estimate_token = None
        app.events = queue.Queue()
        app.metrics = {}
        app.calibrations = OrderedDict()
        app.root = Mock()
        app.status = Mock()
        app.status_value = ""
        app.status.set.side_effect = lambda value: setattr(app, "status_value", value)
        app.status.get.side_effect = lambda: app.status_value
        app.export_button = Mock()
        app.estimate_button = Mock()
        app.pause_button = Mock()
        app.export_mode_menu = Mock()
        app.export_id = None
        app.export_chapters_saved = 0
        app.export_chaptered = False
        app.export_error = None
        app.text = Mock()
        app.ui = Mock()
        app.ui.colors = get_palette("lavender")
        app.dot = Mock()
        app.diagnostic_text = Mock()
        app.last_issue = None
        app.show = Mock()
        app.show_error = Mock()
        return app

    def reader_without_worker(self, app):
        reader = Reader.__new__(Reader)
        reader.events = app.events
        reader.lock = threading.Lock()
        reader.condition = threading.Condition(reader.lock)
        reader.number, reader.pending = 1, None
        reader.closed, reader.ready = False, True
        reader.export_number = reader.probe_number = None
        reader.audio = AudioBuffer(app.events)
        app.reader = reader
        app.preferences = SimpleNamespace(voice="serena", style="", speed=1.0)
        app.text = Mock()
        app.text.get.return_value = ""
        app.save_playback = Mock()
        return reader

    def test_unready_clipboard_read_does_not_access_or_clear_content(self):
        app = self.app()
        app.reader.ready = False
        with patch("reader_app.clipboard_text") as clipboard, \
             patch("reader_app.clear_clipboard_if_unchanged") as clear:
            app.read_clipboard()
        clipboard.assert_not_called()
        clear.assert_not_called()
        app.show_error.assert_called_once()

    def test_oversize_submission_leaves_clipboard_untouched(self):
        app = self.app()
        reader = self.reader_without_worker(app)
        with patch("reader_app.clipboard_text", return_value=("字" * 20001, 17)) as clipboard, \
             patch("reader_app.clear_clipboard_if_unchanged") as clear:
            app.read_clipboard()
        clipboard.assert_called_once_with(with_sequence=True)
        clear.assert_not_called()
        self.assertIsNone(reader.pending)
        self.assertEqual(reader.number, 1)
        self.assertIn("20000", app.show_error.call_args.args[0])

    def test_clipboard_is_cleared_only_after_submission_accepts_snapshot(self):
        app = self.app()
        reader = self.reader_without_worker(app)
        def check_accepted(sequence):
            self.assertEqual(sequence, 42)
            self.assertIsNotNone(reader.pending)
            self.assertEqual(reader.pending.parts, ["公开的测试文字。"])
            self.assertEqual(reader.pending.number, 2)
            return True
        with patch("reader_app.clipboard_text", return_value=("公开的测试文字。", 42)), \
             patch("reader_app.clear_clipboard_if_unchanged", side_effect=check_accepted) as clear:
            app.read_clipboard()
        clear.assert_called_once_with(42)
        app.show_error.assert_not_called()

    def test_new_clipboard_after_acceptance_is_left_to_native_sequence_guard(self):
        app = self.app()
        reader = self.reader_without_worker(app)
        with patch("reader_app.clipboard_text", return_value=("原选中文字。", 23)), \
             patch("reader_app.clear_clipboard_if_unchanged", return_value=False) as clear:
            app.read_clipboard()
        clear.assert_called_once_with(23)
        self.assertEqual(reader.pending.parts, ["原选中文字。"])
        app.show_error.assert_not_called()

    def test_clear_failure_preserves_accepted_read_and_reports_safe_warning(self):
        app = self.app()
        reader = self.reader_without_worker(app)
        with patch("reader_app.clipboard_text", return_value=("公开测试。", 9)), \
             patch("reader_app.clear_clipboard_if_unchanged", side_effect=OSError("private path")):
            app.read_clipboard()
        self.assertEqual(reader.pending.parts, ["公开测试。"])
        self.assertIn("朗读已接受", app.show_error.call_args.args[0])
        self.assertNotIn("private path", app.show_error.call_args.args[0])

    def test_selected_text_also_clears_only_after_acceptance(self):
        app = self.app()
        reader = self.reader_without_worker(app)
        app.events.put(("selection_copied", ("选中文字。", 10.0, 1, 71)))
        with patch("reader_app.clear_clipboard_if_unchanged") as clear:
            app.poll()
        self.assertEqual(reader.pending.parts, ["选中文字。"])
        self.assertEqual(reader.pending.started, 10.0)
        clear.assert_called_once_with(71)
        app.show.assert_not_called()

    def test_direct_selection_submits_once_without_accessing_clipboard(self):
        app = self.app()
        reader = self.reader_without_worker(app)
        app.events.put(("selection_copied", ("直接取得的选中文字。", 10.0, 1, None)))
        # A late result for the same request must not replay after acceptance.
        app.events.put(("selection_copied", ("迟到的旧结果。", 10.0, 1, 71)))
        with patch("reader_app.clear_clipboard_if_unchanged") as clear:
            app.poll()
        self.assertEqual(reader.pending.parts, ["直接取得的选中文字。"])
        self.assertEqual(reader.number, 2)
        clear.assert_not_called()
        app.show.assert_not_called()
        app.show_error.assert_not_called()

    def test_stopped_selection_drops_late_direct_result(self):
        app = self.app()
        reader = self.reader_without_worker(app)
        reader.stop()
        app.events.put(("selection_copied", ("迟到的选中文字。", 10.0, 1, None)))
        with patch("reader_app.clear_clipboard_if_unchanged") as clear:
            app.poll()
        self.assertIsNone(reader.pending)
        clear.assert_not_called()
        app.show.assert_not_called()

    def test_successful_source_stays_visible_through_reading_pause_and_completion(self):
        for sequence, label in [(42, "剪贴板（主通道）"), (None, "直接取字（备用）")]:
            with self.subTest(sequence=sequence):
                app = self.app()
                reader = self.reader_without_worker(app)
                with patch("reader_app.clear_clipboard_if_unchanged"):
                    app.accept_clipboard("公开的朗读测试文字。", sequence)
                self.assertTrue(app.status_value.startswith(label))
                for kind, payload, state in [
                    ("first_audio", .5, "正在朗读"),
                    ("paused", True, "已暂停"),
                    ("paused", False, "正在继续"),
                    ("played", 0, "朗读完成"),
                ]:
                    app.events.put((kind, (reader.number, payload)))
                    app.poll()
                    self.assertTrue(app.status_value.startswith(label), app.status_value)
                    self.assertIn(state, app.status_value)
                app.show.assert_not_called()

    def test_new_editor_read_replaces_previous_fallback_label_and_ignores_late_events(self):
        app = self.app()
        reader = self.reader_without_worker(app)
        app.accept_clipboard("先由备用通道取得的文字。", None)
        previous = reader.number
        app.read("现在朗读窗口文字。")
        self.assertTrue(app.status_value.startswith("窗口文字"))
        app.events.put(("first_audio", (previous, .1)))
        app.events.put(("played", (previous, 0)))
        app.poll()
        self.assertTrue(app.status_value.startswith("窗口文字"))
        self.assertNotIn("备用", app.status_value)

    def test_failed_or_unaccepted_copy_never_claims_a_successful_channel(self):
        app = self.app()
        self.reader_without_worker(app)
        del app.show_error
        app.events.put(("copy_error", ("自动复制失败，直接取字也未成功。", app.reader.number)))
        app.poll()
        self.assertEqual(app.status_value, "自动复制失败，直接取字也未成功。")
        with patch.object(app.reader, "submit", side_effect=ValueError("没有可朗读的文字。")):
            app.accept_clipboard("", None)
        self.assertEqual(app.status_value, "没有可朗读的文字。")
        self.assertFalse(app.metrics)

    def test_source_label_is_not_reused_for_another_request(self):
        app = self.app()
        reader = self.reader_without_worker(app)
        app.accept_clipboard("本次备用取字。", None)
        reader.stop()
        app.set_read_status("准备新的任务。")
        self.assertEqual(app.status_value, "准备新的任务。")

    def test_selection_and_clipboard_do_not_interrupt_export(self):
        app = self.app()
        app.exporting = True
        with patch("reader_app.copy_selection") as copy, patch("reader_app.clipboard_text") as clipboard:
            app.selection(1)
            app.read_clipboard()
        app.reader.stop.assert_not_called()
        copy.assert_not_called()
        clipboard.assert_not_called()

    def test_estimation_refuses_playback_before_reading_editor(self):
        app = self.app()
        app.reader.audio.active = True
        app.text = Mock()
        app.estimate_export_time()
        app.text.get.assert_not_called()
        app.show_error.assert_called_once()

    def test_analysis_cancellation_ignores_stale_result(self):
        app = self.app()
        token = object()
        app.estimating, app.estimate_token = True, token
        app.stop()
        self.assertFalse(app.estimating)
        app.events.put(("estimate_prepared", (token, None, None, None, None, None)))
        app.poll()
        self.assertIsNone(app.estimate_id)

    def test_probe_completion_only_caches_numerical_analysis(self):
        app = self.app()
        sample = analyze_text("这是公开的校准样本文字。")
        whole = analyze_text("这是一段公开的较长测试文字。" * 10)
        key = ("serena", "", "zh")
        app.estimating, app.estimate_id = True, 5
        app.reader.number = 5
        app.estimate_job = (whole, sample, key, 1.1)
        app.show_estimate = Mock()
        app.events.put(("probe_done", (5, 3.0, 4.0)))
        app.poll()
        self.assertIsInstance(app.calibrations[key], Calibration)
        app.show_estimate.assert_called_once_with(whole, app.calibrations[key], 1.1)
        self.assertFalse(hasattr(app.calibrations[key], "text"))

    def test_stop_invalidates_probe_done_already_in_event_queue(self):
        app = self.app()
        app.estimating, app.estimate_id = True, 5
        app.reader.number = 5
        app.events.put(("probe_done", (5, 3.0, 4.0)))
        app.show_estimate = Mock()
        app.stop()
        app.poll()
        app.show_estimate.assert_not_called()
        self.assertFalse(app.calibrations)

    def test_cache_keys_include_sample_content_and_speed(self):
        app = self.app()
        token = object()
        text = "中文介绍。" * 20 + "English reading words. " * 200
        analysis, sample = analyze_text(text), select_sample(text)
        self.assertEqual(analysis.language_category, "en")
        self.assertEqual(sample.analysis.language_category, "zh")
        app.estimating, app.estimate_token = True, token
        app.reader.probe = Mock(return_value=9)
        app.events.put(("estimate_prepared", (token, analysis, sample, "serena", "", 1.0)))
        app.poll()
        self.assertEqual(app.estimate_job[2], ("customvoice_1_7b", "serena", "", 1.0, hashlib.sha256(sample.text.encode()).digest()))

    def test_event_burst_yields_to_gui(self):
        app = self.app()
        for _ in range(300):
            app.events.put(("generating", None))
        app.poll()
        self.assertEqual(app.events.qsize(), 200)
        app.root.after.assert_called_once()

    def test_background_error_reports_status_without_revealing_window(self):
        app = self.app()
        del app.show_error
        app.dot = Mock()
        app.show = Mock()
        app.background_start = False  # Includes a window hidden after ordinary launch.
        app.show_error("本次复制未完成。")
        app.status.set.assert_called_once_with("本次复制未完成。")
        app.show.assert_not_called()

    def test_issue_and_device_events_keep_background_window_hidden(self):
        app = self.app()
        del app.show_error
        app.events.put(("issue", RuntimeIssue("worker_timeout", "声音生成超时。")))
        app.events.put(("audio_unavailable", "正在重新连接播放设备。"))
        app.events.put(("audio_reconnected", None))
        app.poll()
        app.show.assert_not_called()
        self.assertEqual(app.last_issue, "audio_unavailable")
        self.assertIn("播放设备已连接", app.status.get())
        self.assertIn("audio_unavailable", app.diagnostic_text.set.call_args.args[0])

    def test_chapter_saved_updates_count_without_marking_export_complete(self):
        app = self.app()
        app.exporting, app.export_chaptered, app.export_id = True, True, 8
        app.events.put(("chapter_saved", (8, 2, 5)))
        app.poll()
        self.assertEqual(app.export_chapters_saved, 2)
        self.assertTrue(app.exporting)
        self.assertEqual(app.export_id, 8)
        app.text.delete.assert_not_called()
        app.export_button.configure.assert_not_called()

    def test_cancel_after_saved_chapter_stops_continuing_message_and_preserves_input(self):
        app = self.app()
        app.exporting, app.export_chaptered, app.export_id = True, True, 8
        app.events.put(("chapter_saved", (8, 1, 3)))
        app.events.put(("export_cancelled", 8))
        app.poll()
        self.assertFalse(app.exporting)
        self.assertIsNone(app.export_id)
        self.assertIn("已取消", app.status.get())
        self.assertIn("1", app.status.get())
        self.assertIn("已保留", app.status.get())
        self.assertNotIn("正在继续", app.status.get())
        app.text.delete.assert_not_called()

    def test_export_failure_retains_error_and_completed_chapter_count(self):
        app = self.app()
        del app.show_error
        app.exporting, app.export_chaptered, app.export_id = True, True, 8
        app.events.put(("chapter_saved", (8, 1, 3)))
        app.events.put(("issue", RuntimeIssue("disk_full", "磁盘空间不足。已完成的 1 个分章文件已保留。")))
        app.events.put(("export_cancelled", 8))
        app.poll()
        self.assertFalse(app.exporting)
        self.assertIn("磁盘空间不足", app.status.get())
        self.assertIn("已保留", app.status.get())
        app.text.delete.assert_not_called()

    def test_old_error_does_not_override_a_later_normal_export_cancel(self):
        app = self.app()
        app.exporting, app.export_chaptered, app.export_id = True, True, 8
        app.last_issue = "disk_full"
        app.events.put(("chapter_saved", (8, 1, 3)))
        app.events.put(("export_cancelled", 8))
        app.poll()
        self.assertIn("已取消", app.status.get())
        self.assertIn("已保留", app.status.get())
        self.assertNotIn("空间不足", app.status.get())

    def test_chapter_export_done_reports_final_count_and_preserves_input(self):
        app = self.app()
        app.exporting, app.export_chaptered, app.export_id = True, True, 8
        app.events.put(("chapter_saved", (8, 3, 3)))
        app.events.put(("export_done", (8, "not-read-by-ui.mp3")))
        app.poll()
        self.assertFalse(app.exporting)
        self.assertIn("3 个分章 MP3", app.status.get())
        app.text.delete.assert_not_called()

    def test_stale_chapter_events_do_not_finish_a_new_export(self):
        app = self.app()
        app.exporting, app.export_chaptered, app.export_id = True, True, 9
        app.events.put(("chapter_saved", (8, 3, 3)))
        app.events.put(("export_cancelled", 8))
        app.events.put(("export_done", (8, "not-read-by-ui.mp3")))
        app.poll()
        self.assertTrue(app.exporting)
        self.assertEqual(app.export_id, 9)
        self.assertEqual(app.export_chapters_saved, 0)
        app.text.delete.assert_not_called()


if __name__ == "__main__":
    unittest.main()
