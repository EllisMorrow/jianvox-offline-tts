"""Focused Windows desktop reader; text stays in memory only."""
import hashlib
import logging
import os
import queue
import sys
sys.dont_write_bytecode = True
import threading
import time
import math
import platform
from collections import OrderedDict
import tkinter as tk
from tkinter import messagebox, filedialog
from pathlib import Path
import customtkinter as ctk
from settings import PROJECT, USER_SETTINGS, Preferences, asset_path, get_data_root, set_data_root
from privacy import clear_legacy_artifacts, quiet_runtime
import startup
import resource_manager
from hotkeys import ACTION_NAMES, DEFAULT_HOTKEYS, validate_bindings
from reader_core import Reader, VOICES, split_text
from model_registry import DEFAULT_MODEL_ID, MODEL_ORDER, get_model, list_models
from export_estimate import analyze_text, select_export_sample, Calibration, estimate_export
from reader_ui import ReaderUI
from ui_themes import get_palette, PALETTE_LABELS, PALETTE_CHOICES
from runtime_errors import RuntimeIssue
from win_native import (Native, CopyCancelled, CopyUnavailable, clipboard_text, copy_selection,
                        clear_clipboard_if_unchanged, copy_file_to_clipboard, clipboard_files, U)

from symbol_filter import filter_symbols, DEFAULT_IGNORED_SYMBOLS
from text_stats import count_text_stats, format_text_stats_tooltip
from version import APP_NAME, VERSION

THEME_CHOICES = {"白天": "light", "夜晚": "dark", "跟随系统": "system"}
THEME_LABELS = {value: label for label, value in THEME_CHOICES.items()}
ERROR_COLOR = ("#B24B55", "#F397A1")
SUCCESS_COLOR = ("#329678", "#69CBA9")
READ_SOURCE_LABELS = {"clipboard": "剪贴板（主通道）", "uia": "直接取字（备用）", "editor": "窗口文字"}


class App:
    def __init__(self, *, preview=False, start_hidden=False, demo=False):
        self.diagnostics = quiet_runtime()
        self.events = queue.Queue()
        self.demo = demo
        preview = preview or demo
        self.preferences = Preferences() if demo else Preferences.load()
        self.preview = preview
        self.native = None if preview else Native(self.events, self.preferences.hotkeys,
                                                  priority=self.preferences.priority_hotkeys)
        if self.native and self.native.existing:
            return
        if not demo:
            clear_legacy_artifacts()
        ctk.set_appearance_mode(self.preferences.theme)
        self.root = ctk.CTk(fg_color=get_palette(self.preferences.color_theme)["BG"])
        self.background_start = start_hidden
        self._hidden_to_tray = False
        self._show_timer = None
        if start_hidden:
            self.root.withdraw()
        ico = asset_path("app.ico")
        if ico.is_file():
            self.root.iconbitmap(str(ico))
        self.root.title(f"{APP_NAME} v{VERSION}" + (" · 界面演示" if demo else ""))
        self.root.protocol("WM_DELETE_WINDOW", self.on_window_close)
        self.closed, self.tray_ok = False, True
        self.copy_lock = threading.Lock()
        self.hotkeys, self.metrics = {}, {}
        self.save_timer = None
        self.exporting = False
        self.export_id = None
        self.export_summary = "正在估算剩余时间"
        self.export_chapters_saved = 0
        self.export_chaptered = False
        self.export_error = None
        self.last_issue = None
        self.estimating = False
        self.estimate_id = self.estimate_token = self.estimate_job = None
        self.calibrations = OrderedDict()  # Session-only numerical measurements; never store source text.
        self.startup_enabled = tk.BooleanVar(value=False if demo else startup.is_enabled())
        if self.startup_enabled.get() and not preview:
            try:
                startup.set_enabled(True)  # Refresh an already authorized startup entry after a move/update.
            except OSError:
                self.events.put(("error", "开机启动路径未能更新，请重新切换自启开关。"))
        self.export_directory = tk.StringVar(value=self.preferences.export_directory)
        self.close_to_tray = tk.BooleanVar(value=self.preferences.close_to_tray)
        self.theme = tk.StringVar(value=THEME_LABELS[self.preferences.effective_appearance()])
        self.follow_system_var = tk.BooleanVar(value=self.preferences.follow_system)
        self.color_theme = tk.StringVar(value=PALETTE_LABELS[self.preferences.color_theme])
        self.data_root_var = tk.StringVar(value=str(get_data_root()))
        self.download_source_label = tk.StringVar(
            value=resource_manager.SOURCE_LABELS.get(self.preferences.download_source, resource_manager.SOURCE_LABELS["cn_aliyun"])
        )
        self.download_source_desc = tk.StringVar(
            value=resource_manager.SOURCE_PROFILES.get(self.preferences.download_source, resource_manager.SOURCE_PROFILES["cn_aliyun"])["desc"]
        )
        self.res_summary = tk.StringVar(value="正在检测本地运行环境…")
        self.res_gpu_info = tk.StringVar(value="正在检测本机 NVIDIA 显卡…")
        self.res_detail = tk.StringVar(value="")
        self.rt_badge_var = tk.StringVar(value="检测中")
        self.rt_details_var = tk.StringVar(value="正在读取运行环境详细信息…")
        self.rt_details_visible = False
        self.models_count_var = tk.StringVar(value=f"已安装 0 / {len(MODEL_ORDER)}")
        self.model_status_vars = {mid: tk.StringVar(value="检测中") for mid in MODEL_ORDER}
        self.model_size_vars = {mid: tk.StringVar(value="") for mid in MODEL_ORDER}
        self.storage_usage_var = tk.StringVar(value="正在统计本地资源占用…")
        self.active_model_short = tk.StringVar(value=get_model(self.preferences.model_id).short_label)
        self.res_preparing = False
        self.res_active_target = None  # ("runtime" | model_id)
        self.res_cancel = None
        self.speedtest_running = False
        self.speedtest_cancel = None
        self.speedtest_token = 0
        self.speedtest_report = None
        self.speedtest_model_id = self.preferences.model_id
        self.speedtest_model_var = tk.StringVar(value=get_model(self.preferences.model_id).short_label)
        self.speedtest_status_var = tk.StringVar(value="")
        self.speedtest_summary_var = tk.StringVar(value="")
        self._gpu_ok = None
        self._last_storage_usage = None
        self._engine_load_started = None
        self._engine_load_last_tick = 0.0
        self._engine_load_estimates = {
            "customvoice_0_6b": 18.0,
            "customvoice_1_7b": 30.0,
        }
        self.export_to_clipboard = False
        self.export_clipboard_path = None
        self.export_clipboard_sequence = None
        self.last_clipboard_mp3 = None
        self.priority_hotkeys = tk.BooleanVar(value=self.preferences.priority_hotkeys)
        self.export_mode = tk.StringVar(value="分章 MP3" if self.preferences.chaptered_export else "单个 MP3")
        self.diagnostic_text = tk.StringVar(value="本次运行暂无错误记录；诊断仅在内存中保留。")
        self.status = tk.StringVar(value="正在准备声音…" if not preview and self.preferences.model_enabled else "语音模型未开启")
        self.hint = tk.StringVar()
        self.voice = tk.StringVar(value=next(k for k, v in VOICES.items() if v == self.preferences.voice))
        self.speed = tk.DoubleVar(value=self.preferences.speed)
        self.volume = tk.DoubleVar(value=self.preferences.volume)
        self.speed_text = tk.StringVar()
        self.volume_text = tk.StringVar()
        self.build()
        self.sync_labels()
        self.sync_quick_theme_button()
        self.sync_model_capabilities_ui()
        self.refresh_resource_status()
        threading.Thread(target=self._detect_gpu_async, daemon=True, name="gpu-detect").start()
        if demo:
            self.text.insert("1.0", "让文字，自然地成为声音。\n\n选中一段文字，按下快捷键，即可开始离线朗读。\n\n你也可以将文章粘贴在这里，选择喜欢的声音，调整语速，然后导出为 MP3。所有示例内容仅用于展示界面。")
            self.update_counter()
        res_st = resource_manager.get_resource_status(model_id=self.preferences.model_id)
        # Local fallback: if configured model is missing/unavailable while another installed model exists,
        # switch to the available local model without downloading or overriding model_enabled=False.
        fallback_notice = None
        if not res_st["model_ok"]:
            other_installed = [m for m in MODEL_ORDER if m != self.preferences.model_id and res_st["models"][m]["installed"]]
            if other_installed:
                fallback_id = other_installed[0]
                self.preferences.model_id = fallback_id
                self.sync_model_capabilities_ui()
                res_st = resource_manager.get_resource_status(model_id=fallback_id)
                fallback_notice = f"原选用模型不可用，已自动切换至本地已安装的 {get_model(fallback_id).name}。"
        auto_load = self.preferences.model_enabled and res_st["ready"]
        if not preview and self.preferences.model_enabled and not res_st["ready"]:
            self.status.set("首次使用需要准备运行环境与语音模型，请打开左侧“模型与资源”一键准备。")
        elif fallback_notice and not preview:
            self.status.set(fallback_notice)
        self.reader = None if preview else Reader(
            self.events, model_enabled=auto_load, model_id=self.preferences.model_id
        )
        if self.reader:
            self.reader.audio.set_volume(self.preferences.volume)
        self.root.after(60, self.poll)
        if not start_hidden:
            self._show_timer = self.root.after(100, self.show)
        self.root.mainloop()

    def check_updates(self):
        if getattr(self, "checking_updates", False):
            return
        self.checking_updates = True
        self.update_button.configure(state="disabled", text="正在检查…")
        def work():
            from update_check import latest_version
            try:
                result = latest_version()
            except (OSError, ValueError, KeyError, TypeError):
                result = None
            self.events.put(("update_checked", result))
        threading.Thread(target=work, daemon=True, name="update-check").start()

    def build(self):
        self.ui = ReaderUI(self)
        self.ui.build()

    def sync_labels(self):
        bindings = self.hotkeys or self.preferences.hotkeys
        enabled = [f"{key} {ACTION_NAMES[action]}" for action, key in bindings.items() if key]
        self.hint.set(" · ".join(enabled) if enabled else "快捷键已停用，可使用窗口按钮朗读。")
        self.speed_text.set(f"{self.speed.get():.2f}×")
        self.volume_text.set(f"{self.volume.get():.0%}")

    def update_counter(self):
        stats = count_text_stats(self.text.get("1.0", "end-1c"))
        self.counter.configure(text=f"{stats.total_words} 字")
        ui = getattr(self, "ui", None)
        tooltip = getattr(ui, "counter_tooltip", None)
        if tooltip is not None:
            tooltip.text = format_text_stats_tooltip(stats)

    def clear_text(self):
        self.text.delete("1.0", "end")
        self.text.edit_reset()
        self.update_counter()

    def choose_directory(self):
        value = filedialog.askdirectory(parent=self.root, title="选择 MP3 保存目录",
                                        initialdir=self.preferences.export_directory or str(Path.home()))
        if value:
            self.preferences.export_directory = value
            self.export_directory.set(value)
            self.persist()

    def open_settings_folder(self):
        USER_SETTINGS.mkdir(parents=True, exist_ok=True)
        os.startfile(str(USER_SETTINGS))

    def change_startup(self):
        if self.demo:
            self.startup_enabled.set(False)
            return
        try:
            startup.set_enabled(self.startup_enabled.get())
            self.status.set("已开启开机启动，下次登录后将进入系统托盘。" if self.startup_enabled.get() else "已关闭开机启动。")
        except (OSError, ValueError) as exc:
            self.startup_enabled.set(startup.is_enabled())
            self.show_error(f"开机启动设置失败：{exc}")

    def change_close_to_tray(self):
        self.preferences.close_to_tray = self.close_to_tray.get()
        self.persist()

    def on_window_close(self):
        if not self.demo and self.preferences.close_to_tray:
            self.hide()
        else:
            self.exit()

    def export_mp3(self):
        if self.exporting or self.estimating:
            self.show_error("请先停止当前导出或预估，再开始新的导出。")
            return
        if not self.reader or not self.reader.ready:
            self.show_error("请等待声音准备完成。" if getattr(self.preferences, "model_enabled", True)
                            else "请先在设置中开启语音模型。")
            return
        text = self.text.get("1.0", "end").strip()
        if not text:
            self.show_error("请先粘贴需要生成音频的文字。")
            return
        target = filedialog.asksaveasfilename(parent=self.root, title="导出 MP3（不会覆盖已有文件）",
            initialdir=self.preferences.export_directory or str(Path.home() / "Music"), initialfile="朗读音频.mp3",
            defaultextension=".mp3", filetypes=[("MP3 音频", "*.mp3")], confirmoverwrite=False)
        if not target:
            return
        if Path(target).exists():
            self.show_error("文件已存在。为保护原文件，请换一个文件名。")
            return
        try:
            self.save_playback()
            number = self.reader.submit(self.prepare_speech_text(text), self.preferences.voice, self.preferences.style,
                                       speed=self.preferences.speed, output=target,
                                       chaptered=self.export_mode.get() == "分章 MP3")
            self.export_id = number
            self.export_summary = "正在估算剩余时间"
            self.exporting = True
            self.export_chapters_saved = 0
            self.export_chaptered = self.export_mode.get() == "分章 MP3"
            self.export_to_clipboard = False
            self.export_clipboard_path = None
            self.export_clipboard_sequence = None
            self.export_error = None
            self.preferences.export_directory = str(Path(target).parent)
            self.export_directory.set(self.preferences.export_directory)
            self.persist()
            self.export_button.configure(state="disabled")
            if hasattr(self, "clipboard_mp3_button"):
                self.clipboard_mp3_button.configure(state="disabled")
            self.estimate_button.configure(state="disabled")
            self.pause_button.configure(state="disabled")
            self.export_mode_menu.configure(state="disabled")
            if hasattr(self, "retry_copy_mp3_button"):
                self.retry_copy_mp3_button.grid_remove()
            self.ui.show_export_progress()
            self.export_progress.set(0)
            self.status.set("正在导出 MP3，准备第一段… 可点击停止取消。")
        except (OSError, ValueError) as exc:
            self.show_error(str(exc))

    @staticmethod
    def clipboard_export_dir():
        folder = get_data_root() / "exports" / "clipboard"
        folder.mkdir(parents=True, exist_ok=True)
        return folder

    @classmethod
    def next_clipboard_mp3_path(cls, directory=None):
        import secrets
        from datetime import datetime
        folder = Path(directory) if directory is not None else cls.clipboard_export_dir()
        folder.mkdir(parents=True, exist_ok=True)
        stamp = datetime.now().strftime("%Y%m%d_%H%M%S")
        for _ in range(16):
            candidate = folder / f"JianVox_{stamp}_{secrets.token_hex(2)}.mp3"
            if not candidate.exists():
                return candidate
        raise OSError("无法生成唯一的剪贴板 MP3 文件名。")

    def clipboard_to_mp3(self):
        if self.exporting or self.estimating:
            self.show_error("请先停止当前导出或预估，再生成剪贴板 MP3。")
            return
        if not self.reader or not self.reader.ready:
            self.show_error("请等待声音准备完成。" if getattr(self.preferences, "model_enabled", True)
                            else "请先在设置中开启语音模型。")
            return
        self.status.set("正在读取剪贴板文字…")
        try:
            text, sequence = clipboard_text(with_sequence=True)
        except CopyUnavailable as exc:
            if exc.code == "no_text":
                self.show_error("剪贴板中没有可生成音频的文字。")
            else:
                self.show_error(str(exc))
            return
        except (ValueError, OSError) as exc:
            self.show_error(str(exc))
            return
        if not text or not text.strip():
            self.show_error("剪贴板中没有可生成音频的文字。")
            return
        try:
            self.save_playback()
            target = self.next_clipboard_mp3_path()
            number = self.reader.submit(
                self.prepare_speech_text(text),
                self.preferences.voice,
                self.preferences.style,
                speed=self.preferences.speed,
                output=str(target),
                chaptered=False,
            )
            self.export_id = number
            self.export_summary = "正在估算剩余时间"
            self.exporting = True
            self.export_chapters_saved = 0
            self.export_chaptered = False
            self.export_to_clipboard = True
            self.export_clipboard_path = target
            self.export_clipboard_sequence = sequence
            self.export_error = None
            self.export_button.configure(state="disabled")
            if hasattr(self, "clipboard_mp3_button"):
                self.clipboard_mp3_button.configure(state="disabled")
            self.estimate_button.configure(state="disabled")
            self.pause_button.configure(state="disabled")
            self.export_mode_menu.configure(state="disabled")
            if hasattr(self, "retry_copy_mp3_button"):
                self.retry_copy_mp3_button.grid_remove()
            self.ui.show_export_progress()
            self.export_progress.set(0)
            self.status.set("正在生成剪贴板 MP3… 可点击停止取消。")
        except (OSError, ValueError) as exc:
            self.show_error(str(exc))

    def retry_copy_clipboard_mp3(self):
        path = getattr(self, "last_clipboard_mp3", None)
        if not path or not Path(path).is_file():
            self.retry_copy_mp3_button.grid_remove()
            self.show_error("找不到此前生成的 MP3 文件。")
            return
        try:
            hwnd = self.root.winfo_id() if getattr(self, "root", None) else None
            copy_file_to_clipboard(path, expected_sequence=None, hwnd=hwnd)
            self.retry_copy_mp3_button.grid_remove()
            self.status.set("MP3 已复制到剪贴板，可按 Ctrl+V 粘贴文件。")
            self.dot.configure(text_color=SUCCESS_COLOR)
        except (CopyUnavailable, OSError, FileNotFoundError) as exc:
            self.show_error(f"复制 MP3 失败：{exc}")

    def estimate_export_time(self):
        if not self.reader or not self.reader.ready:
            self.show_error("请等待声音准备完成。" if getattr(self.preferences, "model_enabled", True)
                            else "请先在设置中开启语音模型。")
            return
        audio = getattr(self.reader, "audio", None)
        if (self.exporting or self.estimating or getattr(audio, "active", False)
                or getattr(self.reader, "running_number", None) is not None
                or getattr(self.reader, "pending", None) is not None):
            self.show_error("请先停止当前朗读或导出，再预估时间。")
            return
        text = self.text.get("1.0", "end").strip()
        if not text:
            self.show_error("请先粘贴需要预估的文字。")
            return
        self.save_playback()
        self.estimating = True
        self.estimate_token = token = object()
        self.export_button.configure(state="disabled")
        self.estimate_button.configure(state="disabled")
        self.pause_button.configure(state="disabled")
        self.status.set("正在分析文字… 可点击停止取消。")
        voice, style, speed = self.preferences.voice, self.preferences.style, self.preferences.speed
        markdown_enabled = getattr(self.preferences, "markdown_filter_enabled", False)
        builtin_enabled = getattr(self.preferences, "builtin_symbols_enabled", False)
        filter_enabled = getattr(self.preferences, "symbol_filter_enabled", False)
        ignored_symbols = getattr(self.preferences, "ignored_symbols", "")
        def prepare():
            try:
                filtered = filter_symbols(text, filter_enabled, ignored_symbols,
                                          markdown_enabled=markdown_enabled,
                                          builtin_enabled=builtin_enabled)
                parts = split_text(filtered, max_chars=1_000_000)
                analysis = analyze_text(filtered, parts=parts)
                sample = select_export_sample(filtered, parts, full_segments=True)
                self.events.put(("estimate_prepared", (token, analysis, sample, voice, style, speed)))
            except ValueError as exc:
                self.events.put(("estimate_error", (token, str(exc))))
        threading.Thread(target=prepare, name="export-analysis", daemon=True).start()

    def finish_estimate(self):
        self.estimating = False
        self.estimate_id = self.estimate_token = self.estimate_job = None
        self.estimate_button.configure(state="normal")
        self.export_button.configure(state="disabled" if self.exporting else "normal")
        self.pause_button.configure(state="disabled" if self.exporting else "normal")

    @staticmethod
    def time_range(value):
        def display(seconds):
            seconds = max(1, math.ceil(seconds))
            if seconds >= 3600:
                return f"{seconds // 3600} 小时 {(seconds % 3600) // 60} 分"
            if seconds >= 60:
                return f"{seconds // 60} 分 {seconds % 60} 秒"
            return f"{seconds} 秒"
        return f"{display(value.lower)} – {display(value.upper)}"

    def show_estimate(self, analysis, calibration, speed):
        result = estimate_export(analysis, calibration=calibration, speed=speed)
        self.finish_estimate()
        self.status.set(f"预计导出用时 {self.time_range(result.total_seconds)}（参考范围）。")
        size = result.file_bytes
        file_size = (f"预计 MP3 总大小：{size.lower / 1048576:.2f} – {size.upper / 1048576:.2f} MiB\n"
                     if size else "")
        messagebox.showinfo("MP3 导出时间预估", (
            f"文字：{analysis.characters:,} 字 · {analysis.segments:,} 段\n"
            f"语速：{speed:.2f}×（按点击时的声音与语气估算）\n"
            f"预计导出用时：{self.time_range(result.total_seconds)}\n"
            f"预计音频时长：{self.time_range(result.audio_seconds)}\n"
            f"{file_size}"
            f"建议磁盘可用空间（含临时文件）：约 {max(1, math.ceil(result.disk_bytes_upper / 1048576)):,} MiB\n\n"
            "基于本机短样本推算，不包含模型启动和本次探测时间。"
            "正文类型、停顿、显卡负载及长时间运行都会影响实际耗时，范围仅供参考。\n\n"
            "样本不播放、不保存；测量数据仅保留到程序退出。"
        ), parent=self.root)

    def defer_save(self):
        if self.save_timer:
            self.root.after_cancel(self.save_timer)
        self.save_timer = self.root.after(450, self.save_playback)

    def save_playback(self):
        if self.save_timer:
            self.root.after_cancel(self.save_timer)
        self.save_timer = None
        self.preferences.voice = VOICES[self.voice.get()]
        self.preferences.speed = round(self.speed.get(), 2)
        self.preferences.volume = round(self.volume.get(), 2)
        self.preferences.chaptered_export = self.export_mode.get() == "分章 MP3"
        self.persist()

    def change_export_mode(self, _choice):
        self.save_playback()

    def change_model_enabled(self):
        enabled = bool(self.model_switch.get())
        try:
            if self.reader is not None:
                self.reader.set_model_enabled(enabled)
        except ValueError as exc:
            if self.preferences.model_enabled:
                self.model_switch.select()
            else:
                self.model_switch.deselect()
            self.show_error(str(exc))
            return
        self.preferences.model_enabled = enabled
        self.persist()
        self.status.set("正在启动语音模型…" if enabled else "正在关闭语音模型…")

    def reload_model(self):
        if not self.reader:
            self.show_error("界面预览模式不加载模型。")
            return
        if not self.preferences.model_enabled:
            self.show_error("请先在设置中开启语音模型。")
            return
        st = resource_manager.get_resource_status(model_id=self.preferences.model_id)
        if not st["ready"]:
            self.show_error("运行环境或当前语音模型尚未安装，请先在“模型与资源”中准备。")
            return
        try:
            if not self.reader.model_enabled:
                self.reader.ensure_loaded(model_id=self.preferences.model_id, model_path=st["model_dir"])
            else:
                self.reader.restart()
            self.status.set("正在重新加载本地声音，请稍候…")
            self.refresh_resource_status()
        except ValueError as exc:
            self.show_error(str(exc))

    def _not_ready_message(self) -> str:
        prefs = getattr(self, "preferences", None)
        if prefs is not None and not prefs.model_enabled:
            return "请先在设置中开启语音模型。"
        if not self.reader:
            return "界面预览模式不加载模型。"
        thread = getattr(self.reader, "thread", None)
        if thread is not None and not thread.is_alive():
            return "声音工作线程已停止，请退出程序后重新打开。"
        if getattr(self.reader, "last_load_error", None) is not None:
            return f"模型加载失败：{self.reader.last_load_error.message}"
        if getattr(self.reader, "switching", False):
            return "正在切换语音模型，请等待切换完成。"
        if getattr(self.reader, "loading", False) or getattr(self.reader, "restart_pending", False):
            return "声音仍在准备中，请等待窗口显示“已就绪”。"
        if prefs is not None:
            st = resource_manager.get_resource_status(model_id=prefs.model_id)
            if not st["ready"]:
                return "尚未安装运行环境或语音模型，请先在左侧“模型与资源”中准备。"
        return "声音仍在准备中，请等待“已就绪”。"

    def report_issue(self, issue):
        self.last_issue = issue.code
        self.diagnostic_text.set(f"本次最近错误：{issue.code}（不含正文、音频或文件路径）。")
        if self.exporting and issue.code != "audio_unavailable":
            self.export_error = issue.message
        self.show_error(issue.message)

    def copy_diagnostics(self):
        # User explicitly copies this fixed-field summary; no traceback, paths,
        # source text, voice instructions or generation history are included.
        ready = bool(self.reader and self.reader.ready)
        self.root.clipboard_clear()
        self.root.clipboard_append(
            f"JianVox {VERSION}\nPython {platform.python_version()}\n"
            f"Platform: {sys.platform}\nModel ready: {ready}\n"
            f"Last error: {self.last_issue or 'none'}")
        self.status.set("已复制诊断摘要；不含正文、路径、语气设置或生成记录。")

    def persist(self):
        if self.demo:
            return
        try:
            self.preferences.save()
        except (OSError, ValueError) as exc:
            logging.exception("Preference save failed")
            self.show_error(f"设置未能保存：{exc}")

    def sync_quick_theme_button(self):
        if not hasattr(self, "quick_theme_button"):
            return
        if self.preferences.follow_system:
            self.quick_theme_button.configure(text="◐")
        elif self.preferences.manual_appearance == "dark":
            self.quick_theme_button.configure(text="☾")
        else:
            self.quick_theme_button.configure(text="☀")

    def toggle_quick_appearance(self):
        if self.preferences.follow_system:
            self.status.set("当前已开启“跟随系统明暗模式”；请先在设置中取消勾选后再手动切换。")
            return
        next_mode = "dark" if self.preferences.manual_appearance == "light" else "light"
        self.preferences.manual_appearance = next_mode
        self.preferences.theme = next_mode
        ctk.set_appearance_mode(next_mode)
        self.theme.set(THEME_LABELS[next_mode])
        self.sync_quick_theme_button()
        self.ui.refresh_palette_cards()
        self.persist()

    def change_follow_system(self):
        follow = bool(self.follow_system_var.get())
        self.preferences.follow_system = follow
        mode = self.preferences.effective_appearance()
        self.preferences.theme = mode
        ctk.set_appearance_mode(mode)
        self.theme.set(THEME_LABELS[mode])
        self.sync_quick_theme_button()
        self.ui.refresh_palette_cards()
        self.persist()

    def change_theme(self, choice):
        theme = THEME_CHOICES.get(choice)
        if theme is None:
            raise ValueError("请选择有效的界面主题。")
        self.preferences.follow_system = (theme == "system")
        if theme in {"light", "dark"}:
            self.preferences.manual_appearance = theme
        if hasattr(self, "follow_system_var"):
            self.follow_system_var.set(self.preferences.follow_system)
        ctk.set_appearance_mode(theme)
        self.theme.set(choice)
        self.preferences.theme = theme
        self.sync_quick_theme_button()
        if hasattr(self, "ui"):
            self.ui.refresh_palette_cards()
        self.persist()

    def select_palette_key(self, palette_key):
        if palette_key not in PALETTE_LABELS:
            return
        self.ui.apply_palette(palette_key)
        self.color_theme.set(PALETTE_LABELS[palette_key])
        self.preferences.color_theme = palette_key
        self.persist()

    def change_palette(self, choice):
        palette = PALETTE_CHOICES.get(choice)
        if palette is None:
            raise ValueError("请选择有效的主题配色。")
        self.select_palette_key(palette)

    def _detect_gpu_async(self):
        ok, summary = resource_manager.detect_gpu_summary()
        self.events.put(("res_gpu", (ok, summary)))

    def _compute_storage_async(self):
        try:
            usage = resource_manager.compute_storage_usage()
            self.events.put(("res_storage", usage))
        except Exception:
            pass

    def toggle_runtime_details(self):
        self.rt_details_visible = not self.rt_details_visible
        if self.rt_details_visible:
            self.rt_details_frame.pack(fill="x", padx=18, pady=(0, 14))
            self.rt_details_btn.configure(text="收起详情")
            self.rt_details_var.set("正在读取运行环境详细信息…")
            def work():
                info = resource_manager.detect_runtime_details()
                text = (
                    f"Python 版本：{info['python_version']}\n"
                    f"AI 推理引擎：faster-qwen3-tts {info['engine_version']}\n"
                    f"PyTorch 版本：{info['torch_version']}\n"
                    f"显卡与驱动：{info['gpu_text']}\n"
                    f"运行环境路径：{info['runtime_path']}"
                )
                self.events.put(("res_rt_details", text))
            threading.Thread(target=work, daemon=True, name="rt-details").start()
        else:
            self.rt_details_frame.pack_forget()
            self.rt_details_btn.configure(text="详细信息")

    def sync_model_capabilities_ui(self):
        spec = get_model(self.preferences.model_id)
        self.active_model_short.set(spec.short_label)
        if hasattr(self, "style_box") and hasattr(self, "style_hint_label"):
            if spec.supports_instruct:
                self.style_box.configure(state="normal")
                if hasattr(self, "style_save_btn"):
                    self.style_save_btn.configure(state="normal")
                self.style_hint_label.configure(text="描述节奏与情绪，保存后在下次朗读生效。")
            else:
                self.style_box.configure(state="disabled")
                if hasattr(self, "style_save_btn"):
                    self.style_save_btn.configure(state="disabled")
                self.style_hint_label.configure(text="轻量模型不支持自定义语气描述（已保留原有设置，切回 1.7B 后自动恢复）。")

    def _sync_header_model_switcher(self, st: dict):
        installed_specs = [s for s in list_models() if st["models"][s.model_id]["installed"]]
        self.active_model_short.set(get_model(self.preferences.model_id).short_label)
        if not hasattr(self, "model_quick_menu") or not hasattr(self, "model_badge"):
            return
        if len(installed_specs) >= 2:
            self.model_badge.pack_forget()
            self.model_quick_menu.configure(values=[s.short_label for s in installed_specs])
            if not self.model_quick_menu.winfo_ismapped():
                self.model_quick_menu.pack(side="right")
        else:
            self.model_quick_menu.pack_forget()
            if not self.model_badge.winfo_ismapped():
                self.model_badge.pack(side="right")

    def refresh_resource_status(self):
        st = resource_manager.get_resource_status(model_id=self.preferences.model_id)
        self.data_root_var.set(str(st["data_root"]))
        self.models_count_var.set(f"已安装 {st['installed_count']} / {st['total_models']}")
        self._sync_header_model_switcher(st)

        # Runtime card status
        if self.res_preparing and self.res_active_target == "runtime":
            self.rt_badge_var.set("准备中")
        elif self._gpu_ok is False:
            self.rt_badge_var.set("设备不兼容")
            self.res_summary.set("未检测到兼容的 NVIDIA GPU，当前版本仅支持 NVIDIA CUDA 推理。")
        elif st["runtime_ready"]:
            self.rt_badge_var.set("已就绪")
            self.res_summary.set("Python 3.12 · AI 推理引擎（faster-qwen3-tts 0.5.4）· CUDA · 所有兼容模型共用")
            if not self.res_preparing and hasattr(self, "res_prepare_btn"):
                self.res_prepare_btn.configure(text="检查与修复")
        else:
            self.rt_badge_var.set("未安装")
            self.res_summary.set("选择下方任一模型即可自动安装所需运行环境，无需单独配置。")
            if not self.res_preparing and hasattr(self, "res_prepare_btn"):
                self.res_prepare_btn.configure(text="单独安装运行环境")

        if not self.res_preparing and hasattr(self, "res_task_frame"):
            self.res_task_frame.pack_forget()
            if hasattr(self, "res_pause_btn"):
                self.res_pause_btn.pack_forget()

        # Model cards
        active_id = self.preferences.model_id
        reader = getattr(self, "reader", None)
        loaded_id = getattr(reader, "loaded_model_id", None) if reader else None
        switching = bool(getattr(reader, "switching", False)) if reader else False
        loading = bool(getattr(reader, "loading", False)) if reader else False
        usage = self._last_storage_usage

        for spec in list_models():
            mid = spec.model_id
            m_st = st["models"][mid]
            installed = m_st["installed"]
            widgets = getattr(self, "model_cards", {}).get(mid)
            is_busy_this = self.res_preparing and self.res_active_target == mid

            if is_busy_this:
                self.model_status_vars[mid].set("下载中…")
            elif switching and mid == active_id:
                self.model_status_vars[mid].set("切换中…")
            elif not installed:
                self.model_status_vars[mid].set("未安装")
            elif mid == active_id:
                if not self.preferences.model_enabled:
                    self.model_status_vars[mid].set("已关闭")
                elif loaded_id == mid and reader and reader.ready:
                    self.model_status_vars[mid].set("使用中")
                elif loading:
                    self.model_status_vars[mid].set("加载中…")
                elif reader and getattr(reader, "last_load_error", None) is not None:
                    self.model_status_vars[mid].set("加载失败")
                else:
                    self.model_status_vars[mid].set("当前选用")
            else:
                self.model_status_vars[mid].set("已安装")

            if installed:
                if usage and mid in usage.get("model_bytes", {}) and usage["model_bytes"][mid] > 0:
                    reused_tag = " · 复用外部目录" if m_st["legacy_reused"] else ""
                    self.model_size_vars[mid].set(f"已安装：{resource_manager.format_size(usage['model_bytes'][mid])}{reused_tag}")
                else:
                    plan = resource_manager.estimate_install_plan(mid, include_runtime=False)
                    reused_tag = " · 复用外部目录" if m_st["legacy_reused"] else ""
                    self.model_size_vars[mid].set(f"已安装：约 {resource_manager.format_size(plan['model_install_bytes'])}{reused_tag}")
            else:
                plan = resource_manager.estimate_install_plan(mid, include_runtime=not st["runtime_ready"])
                if not st["runtime_ready"]:
                    self.model_size_vars[mid].set(
                        f"模型 {resource_manager.format_size(plan['model_install_bytes'])} · 首次预计下载 {resource_manager.format_size(plan['download_bytes'])}"
                    )
                elif plan["reusable_bytes"] > 0:
                    self.model_size_vars[mid].set(
                        f"模型 {resource_manager.format_size(plan['model_install_bytes'])} · 预计增量下载 {resource_manager.format_size(plan['model_download_bytes'])}"
                    )
                else:
                    self.model_size_vars[mid].set(
                        f"预计下载：{resource_manager.format_size(plan['model_download_bytes'])}"
                    )

            if widgets:
                pbtn = widgets["primary_btn"]
                mbtn = widgets["more_btn"]
                if self.res_preparing or switching:
                    if not pbtn.winfo_ismapped():
                        pbtn.pack(side="left", before=mbtn)
                    pbtn.configure(state="disabled")
                    mbtn.configure(state="disabled")
                elif not installed:
                    if not pbtn.winfo_ismapped():
                        pbtn.pack(side="left", before=mbtn)
                    pbtn.configure(
                        state="normal",
                        text="一键准备并使用" if not st["runtime_ready"] else "下载模型",
                    )
                    mbtn.configure(state="disabled")
                elif mid == active_id:
                    # Active model already has status badge at top-right; hide redundant disabled primary button.
                    pbtn.pack_forget()
                    mbtn.configure(state="normal")
                else:
                    if not pbtn.winfo_ismapped():
                        pbtn.pack(side="left", before=mbtn)
                    pbtn.configure(state="normal", text="切换使用")
                    mbtn.configure(state="normal")

        threading.Thread(target=self._compute_storage_async, daemon=True, name="storage-scan").start()

    def quick_switch_model(self, short_label: str):
        target = next((s for s in list_models() if s.short_label == short_label), None)
        if target is None or target.model_id == self.preferences.model_id:
            return
        self.switch_to_model(target.model_id)

    def switch_to_model(self, target_model_id: str):
        spec = get_model(target_model_id)
        if self.res_preparing:
            self.show_error("请先停止当前资源下载或修复任务，再切换语音模型。")
            self.active_model_short.set(get_model(self.preferences.model_id).short_label)
            return
        if self.exporting or self.estimating:
            self.show_error("请先停止当前任务，再切换语音模型。")
            self.active_model_short.set(get_model(self.preferences.model_id).short_label)
            return
        st = resource_manager.get_resource_status(model_id=spec.model_id)
        if not st["models"][spec.model_id]["installed"]:
            self.show_error(f"{spec.name} 尚未安装，请先在“模型与资源”中下载。")
            self.active_model_short.set(get_model(self.preferences.model_id).short_label)
            return
        if not st["runtime_ready"]:
            self.show_error("共享运行环境未就绪，请先修复或安装运行环境。")
            self.active_model_short.set(get_model(self.preferences.model_id).short_label)
            return

        if not self.reader:
            # Preview / demo mode
            self.preferences.model_id = spec.model_id
            self.sync_model_capabilities_ui()
            self.refresh_resource_status()
            self.status.set(f"已切换至 {spec.name}（预览模式）。")
            return

        try:
            self.reader.switch_model(
                spec.model_id,
                st["models"][spec.model_id]["dir"],
                enable_if_disabled=bool(self.preferences.model_enabled),
            )
            if self.preferences.model_enabled:
                self.status.set(f"正在切换至 {spec.name}…")
                self.refresh_resource_status()
        except ValueError as exc:
            self.active_model_short.set(get_model(self.preferences.model_id).short_label)
            self.show_error(str(exc))

    def model_primary_action(self, model_id: str):
        st = resource_manager.get_resource_status(model_id=model_id)
        if st["models"][model_id]["installed"]:
            self.switch_to_model(model_id)
        else:
            mode = "full" if not st["runtime_ready"] else "model_only"
            self.start_prepare_resources(model_id=model_id, mode=mode)

    def show_model_more_menu(self, model_id: str):
        spec = get_model(model_id)
        st = resource_manager.get_resource_status(model_id=model_id)
        m_st = st["models"][model_id]
        installed = m_st["installed"]
        is_running = (
            self.reader is not None
            and self.reader.ready
            and self.reader.loaded_model_id == model_id
        )
        menu = tk.Menu(self.root, tearoff=0)
        menu.add_command(
            label="校验完整性",
            state="normal" if installed and not self.res_preparing else "disabled",
            command=lambda: self.verify_single_model(model_id),
        )
        menu.add_command(
            label="修复模型",
            state="normal" if not self.res_preparing else "disabled",
            command=lambda: self.start_prepare_resources(model_id=model_id, mode="model_only"),
        )
        menu.add_command(
            label="打开模型目录",
            state="normal" if m_st["dir"].is_dir() else "disabled",
            command=lambda: os.startfile(str(m_st["dir"])),
        )
        menu.add_separator()
        menu.add_command(
            label="删除模型" if m_st["managed"] else "解除外部目录引用",
            state="normal" if installed and not is_running and not self.res_preparing else "disabled",
            command=lambda: self.delete_single_model(model_id),
        )
        btn = self.model_cards[model_id]["more_btn"]
        x = btn.winfo_rootx()
        y = btn.winfo_rooty() + btn.winfo_height()
        menu.tk_popup(x, y)

    def verify_single_model(self, model_id: str):
        if self.res_preparing:
            return
        if self.speedtest_running:
            self.show_error("正在进行下载源测速，请先等待完成或取消测速后再校验模型。")
            return
        spec = get_model(model_id)
        self.res_preparing = True
        self.res_active_target = model_id
        self.res_cancel = threading.Event()
        self.res_task_frame.pack(fill="x", padx=18, pady=(0, 8))
        self.res_progress.set(0.0)
        self.res_pause_btn.configure(state="normal")
        self.res_detail.set(f"正在校验 {spec.name} 全部文件 SHA-256…")
        self.refresh_resource_status()

        def work():
            try:
                ok, msg = resource_manager.verify_model_integrity(cancel=self.res_cancel, model_id=model_id)
                if ok:
                    self.events.put(("res_verify_done", msg))
                else:
                    self.events.put(("res_error", msg))
            except Exception as exc:
                self.events.put(("res_error", str(exc)))

        threading.Thread(target=work, daemon=True, name="model-verify").start()

    def delete_single_model(self, model_id: str):
        spec = get_model(model_id)
        st = resource_manager.get_resource_status(model_id=model_id)
        m_st = st["models"][model_id]
        is_running = (
            self.reader is not None
            and self.reader.ready
            and self.reader.loaded_model_id == model_id
        )
        if is_running:
            self.show_error(f"{spec.name} 正在运行中，请先切换到其他模型或关闭模型后再删除。")
            return
        usage = self._last_storage_usage or {}
        size_bytes = usage.get("model_bytes", {}).get(model_id, 0)
        size_hint = resource_manager.format_size(size_bytes) if size_bytes else "约数 GB"
        last_warn = "\n\n注意：这是当前唯一已安装的模型，删除后需重新下载模型才能朗读。" if st["installed_count"] <= 1 else ""
        if m_st["managed"]:
            prompt = (
                f"确定要删除 {spec.name} 吗？\n\n"
                f"预计释放空间：{size_hint}\n"
                f"删除范围：仅删除该模型目录（不删除共享运行环境、其他模型及个人设置）。{last_warn}"
            )
        else:
            prompt = f"确定要解除 {spec.name} 外部复用目录的引用吗？\n不会删除磁盘上的原始文件。{last_warn}"
        if not messagebox.askyesno("删除模型确认", prompt, parent=self.root):
            return
        try:
            _, msg = resource_manager.delete_model(
                model_id,
                active_model_id=self.preferences.model_id,
                model_running=is_running,
            )
            self.status.set(msg)
            self.refresh_resource_status()
        except Exception as exc:
            self.show_error(str(exc))

    def start_prepare_runtime(self):
        self.start_prepare_resources(model_id=self.preferences.model_id, mode="runtime_only")

    def change_download_source(self, label):
        key = resource_manager.SOURCE_CHOICES.get(label, "cn_aliyun")
        self.preferences.download_source = key
        self.download_source_desc.set(resource_manager.SOURCE_PROFILES[key]["desc"])
        self.persist()

    def change_speedtest_model(self, short_label: str):
        target = next((s for s in list_models() if s.short_label == short_label), None)
        if target is None or target.model_id == self.speedtest_model_id:
            return
        self.speedtest_model_id = target.model_id
        if hasattr(self, "speedtest_frame") and self.speedtest_frame.winfo_ismapped():
            self.start_source_speedtest()

    def start_source_speedtest(self):
        if self.res_preparing:
            self.show_error("正在下载或安装资源，请完成后再测速。")
            return
        if self.speedtest_running and self.speedtest_cancel is not None:
            self.speedtest_cancel.set()
        self.speedtest_token += 1
        token = self.speedtest_token
        self.speedtest_running = True
        self.speedtest_cancel = threading.Event()
        self.speedtest_report = None
        model_id = getattr(self, "speedtest_model_id", None) or self.preferences.model_id
        self.speedtest_model_id = model_id
        if hasattr(self, "speedtest_model_var"):
            self.speedtest_model_var.set(get_model(model_id).short_label)
        if hasattr(self, "speedtest_frame") and not self.speedtest_frame.winfo_ismapped():
            self.speedtest_frame.pack(fill="x", padx=18, pady=(0, 10), after=self.source_menu.master)
        if hasattr(self, "speedtest_btn"):
            self.speedtest_btn.configure(state="disabled", text="测速中…")
        if hasattr(self, "speedtest_apply_btn"):
            self.speedtest_apply_btn.configure(state="disabled")
        if hasattr(self, "speedtest_rerun_btn"):
            self.speedtest_rerun_btn.configure(state="disabled")
        if hasattr(self, "speedtest_cancel_btn"):
            self.speedtest_cancel_btn.configure(state="normal")
        if hasattr(self, "speedtest_progress"):
            self.speedtest_progress.set(0.0)
        self.speedtest_status_var.set("准备测速…")
        self.speedtest_summary_var.set(
            f"正在为 {get_model(model_id).name} 执行受限真实下载测速（每个独立源上限 2 MiB）…"
        )
        self._render_speedtest_table(None)
        cancel_ev = self.speedtest_cancel

        def work():
            import source_speedtest as sst
            try:
                report = sst.run_source_speedtest(
                    model_id=model_id,
                    cancel=cancel_ev,
                    on_progress=lambda p: self.events.put(("speedtest_progress", (token, p))),
                )
                self.events.put(("speedtest_done", (token, report)))
            except Exception as exc:
                self.events.put(("speedtest_error", (token, str(exc))))

        threading.Thread(target=work, daemon=True, name="source-speedtest").start()

    def cancel_source_speedtest(self):
        if self.speedtest_cancel is not None:
            self.speedtest_cancel.set()
            self.speedtest_status_var.set("正在取消…")

    def collapse_speedtest_panel(self):
        if self.speedtest_running:
            self.cancel_source_speedtest()
        if hasattr(self, "speedtest_frame"):
            self.speedtest_frame.pack_forget()

    def apply_recommended_source(self):
        report = self.speedtest_report
        if report is None or not report.recommended_key:
            return
        key = report.recommended_key
        label = resource_manager.SOURCE_LABELS.get(key)
        if not label:
            return
        self.download_source_label.set(label)
        self.change_download_source(label)
        self.status.set(f"已切换下载来源为：{label}（下次下载生效）。")

    def _render_speedtest_table(self, report, *, results=None, recommended_key=None):
        if not hasattr(self, "speedtest_table"):
            return
        for child in self.speedtest_table.winfo_children():
            child.destroy()
        rows = results if results is not None else (report.results if report is not None else None)
        rec_key = recommended_key if results is not None else (report.recommended_key if report is not None else None)
        if not rows:
            return
        import source_speedtest as sst
        headers = ("下载方案", "模型速度", "环境速度", "预计纯下载")
        for col, text in enumerate(headers):
            self.ui.label(self.speedtest_table, text, 11, True, color=self.ui.colors["MUTED"]).grid(
                row=0, column=col, sticky="w", padx=(0, 8), pady=(0, 4)
            )
        for row_idx, item in enumerate(rows, start=1):
            is_rec = item.source_key == rec_key
            name_text = f"★ {item.label}" if is_rec else item.label
            if item.note:
                name_text = f"{name_text}（{item.note}）"
            self.ui.label(self.speedtest_table, name_text, 11, is_rec).grid(
                row=row_idx, column=0, sticky="w", padx=(0, 8), pady=2
            )
            self.ui.label(self.speedtest_table, sst.format_speed(item.model_bps, item.model_error), 11).grid(
                row=row_idx, column=1, sticky="w", padx=(0, 8), pady=2
            )
            self.ui.label(self.speedtest_table, sst.format_speed(item.env_bps, item.env_error), 11).grid(
                row=row_idx, column=2, sticky="w", padx=(0, 8), pady=2
            )
            self.ui.label(self.speedtest_table, sst.format_eta(item.eta_seconds), 11, is_rec).grid(
                row=row_idx, column=3, sticky="w", pady=2
            )

    def open_data_root(self):
        root = get_data_root()
        root.mkdir(parents=True, exist_ok=True)
        os.startfile(str(root))

    def choose_data_root(self):
        if self.res_preparing:
            self.show_error("正在下载或校验资源，请先暂停后再更改数据目录。")
            return
        if self.speedtest_running:
            self.show_error("正在进行下载源测速，请先等待完成或取消测速后再更改数据目录。")
            return
        st = resource_manager.get_resource_status()
        if st["ready"]:
            messagebox.showinfo(
                "数据目录保护提示",
                f"当前数据目录（{st['data_root']}）已存在完整可用的模型与私有 Python 推理环境。\n\n"
                "为防止直接切换目录导致原有运行环境失效或触发重新下载 8 GB 资源，软件已保护当前目录。\n"
                "如需迁移到其他磁盘，请在关闭程序后先备份所需数据，或在全新空目录重新执行一键准备。",
                parent=self.root,
            )
            return
        chosen = filedialog.askdirectory(parent=self.root, title="选择聆笺统一数据目录", initialdir=str(get_data_root()))
        if not chosen:
            return
        try:
            new_root = set_data_root(Path(chosen))
            self.data_root_var.set(str(new_root))
            if self.reader is not None:
                self.reader.sync_model_path()
            self.refresh_resource_status()
            self.status.set(f"已切换统一数据目录至：{new_root}")
        except OSError as exc:
            self.show_error(f"更改数据目录失败：{exc}")

    def start_prepare_resources(self, model_id: str | None = None, mode: str = "full"):
        if self.res_preparing:
            return
        if self.speedtest_running:
            self.show_error("正在进行下载源测速，请先等待完成或取消测速后再开始下载资源。")
            return
        target_id = model_id or self.preferences.model_id
        self.res_preparing = True
        self.res_active_target = "runtime" if mode == "runtime_only" else target_id
        self.res_cancel = threading.Event()
        self.res_prepare_btn.configure(state="disabled", text="正在处理…")
        self.res_pause_btn.pack(side="left", padx=(8, 0), after=self.res_prepare_btn)
        self.res_pause_btn.configure(state="normal")
        self.res_task_frame.pack(fill="x", padx=18, pady=(0, 8))
        self.res_progress.set(0.0)
        self.res_detail.set("正在检查磁盘空间与已有资源…")
        self.refresh_resource_status()
        src = self.preferences.download_source

        def work():
            preparer = resource_manager.ResourcePreparer(
                lambda k, d: self.events.put((k, d)),
                cancel=self.res_cancel,
                source_key=src,
                model_id=target_id,
                mode=mode,
            )
            try:
                preparer.run()
            except Exception as exc:
                self.events.put(("res_error", str(exc)))

        threading.Thread(target=work, daemon=True, name="resource-prepare").start()

    def _post_install_auto_load(self, finished_target):
        """Auto-load the prepared model after resource installation if user preference allows."""
        if not self.reader or not self.preferences.model_enabled or self.reader.ready:
            return
        cur_st = resource_manager.get_resource_status(model_id=self.preferences.model_id)
        if not cur_st["runtime_ready"]:
            return
        target_id = None
        target_path = None
        if cur_st["ready"]:
            target_id = self.preferences.model_id
            target_path = cur_st["model_dir"]
        elif finished_target in MODEL_ORDER and cur_st["models"][finished_target]["installed"]:
            target_id = finished_target
            target_path = cur_st["models"][finished_target]["dir"]
        else:
            installed_models = [mid for mid in MODEL_ORDER if cur_st["models"][mid]["installed"]]
            if installed_models:
                target_id = installed_models[0]
                target_path = cur_st["models"][target_id]["dir"]
        if target_id is None:
            return
        if target_id != self.preferences.model_id:
            self.preferences.model_id = target_id
            self.persist()
            self.sync_model_capabilities_ui()
        try:
            state = self.reader.ensure_loaded(model_id=target_id, model_path=target_path)
            if state in {"loading", "switching"}:
                spec = get_model(target_id)
                self.status.set(f"资源已安装，正在加载 {spec.name}，请稍候…")
                self.refresh_resource_status()
        except ValueError as exc:
            logging.warning("Auto-load after resource install failed: %s", exc)
            self.show_error(f"资源已安装，但未能自动加载声音：{exc} 可点击“重新加载声音”重试。")

    def pause_prepare_resources(self):
        if self.res_cancel is not None:
            self.res_cancel.set()
            self.res_pause_btn.configure(state="disabled")
            self.res_detail.set("正在暂停并保留断点…")

    def clean_cache_action(self):
        if self.res_preparing:
            self.show_error("请先完成或暂停当前资源任务。")
            return
        cache_bytes = resource_manager.get_download_cache_size()
        if cache_bytes <= 0:
            messagebox.showinfo("清理下载缓存", "当前没有可清理的下载缓存。", parent=self.root)
            return
        if not messagebox.askyesno(
            "清理下载缓存",
            f"将清理已完成安装的 wheel 与安装包下载缓存，预计释放 {resource_manager.format_size(cache_bytes)}。\n"
            "不会删除已安装模型、共享运行环境或用户设置。",
            parent=self.root,
        ):
            return
        try:
            freed = resource_manager.clean_download_cache()
            self.status.set(f"已清理下载缓存，释放 {resource_manager.format_size(freed)}。")
            self.refresh_resource_status()
        except Exception as exc:
            self.show_error(str(exc))

    def playback_changed(self):
        self.sync_labels()
        if self.reader:
            self.reader.audio.set_volume(self.volume.get())
        self.defer_save()

    def reset_speed(self):
        self.speed.set(1.0)
        self.playback_changed()

    def prepare_speech_text(self, text):
        return filter_symbols(
            text,
            getattr(self.preferences, "symbol_filter_enabled", False),
            getattr(self.preferences, "ignored_symbols", ""),
            markdown_enabled=getattr(self.preferences, "markdown_filter_enabled", False),
            builtin_enabled=getattr(self.preferences, "builtin_symbols_enabled", False),
        )

    @staticmethod
    def format_loading_status(elapsed: float, expected: float) -> str:
        expected = max(8.0, expected)
        if elapsed < expected * 0.92:
            pct = min(92, max(0, int(elapsed / expected * 100)))
            remain = max(1, math.ceil(expected - elapsed))
            return f"正在准备本地声音，请稍候… {pct}%（预计剩余约 {remain} 秒）"
        extra = elapsed - expected * 0.92
        pct = min(99, 92 + int(7 * (1.0 - math.exp(-extra / max(10.0, expected * 0.5)))))
        return f"正在准备本地声音，请稍候… {pct}%（即将完成，已等待 {int(elapsed)} 秒）"

    def save_symbol_filter(self):
        value = self.symbol_filter_box.get("1.0", "end-1c")
        if len(value) > 500:
            if self.preferences.symbol_filter_enabled:
                self.symbol_filter_switch.select()
            else:
                self.symbol_filter_switch.deselect()
            if hasattr(self, "markdown_filter_switch"):
                if self.preferences.markdown_filter_enabled:
                    self.markdown_filter_switch.select()
                else:
                    self.markdown_filter_switch.deselect()
            if hasattr(self, "builtin_symbols_switch"):
                if self.preferences.builtin_symbols_enabled:
                    self.builtin_symbols_switch.select()
                else:
                    self.builtin_symbols_switch.deselect()
            self.show_error("屏蔽符号最多 500 个字符。")
            return
        self.preferences.ignored_symbols = value
        if hasattr(self, "markdown_filter_switch"):
            self.preferences.markdown_filter_enabled = bool(self.markdown_filter_switch.get())
        if hasattr(self, "builtin_symbols_switch"):
            self.preferences.builtin_symbols_enabled = bool(self.builtin_symbols_switch.get())
        self.preferences.symbol_filter_enabled = bool(self.symbol_filter_switch.get())
        self.persist()
        self.status.set("符号屏蔽设置已保存，下次朗读或导出生效。")

    def reset_symbol_filter(self):
        self.symbol_filter_box.delete("1.0", "end")
        self.symbol_filter_box.insert("1.0", DEFAULT_IGNORED_SYMBOLS)
        self.save_symbol_filter()

    def save_style(self):
        value = self.style_box.get("1.0", "end").strip()
        if len(value) > 500:
            self.show_error("语气说明最多 500 字。")
            return
        self.preferences.style = value
        self.persist()
        self.status.set("语气已保存，下次朗读生效。")

    def default_keys(self):
        for action, entry in self.key_entries.items():
            entry.delete(0, "end")
            entry.insert(0, DEFAULT_HOTKEYS[action])

    def apply_hotkeys(self):
        try:
            bindings = validate_bindings({k: v.get() for k, v in self.key_entries.items()})
        except ValueError as exc:
            self.key_status.configure(text=str(exc), text_color=ERROR_COLOR)
            return
        if self.native:
            self.key_save.configure(state="disabled")
            self.native.retry(bindings, priority=self.priority_hotkeys.get())
        else:
            self.key_status.configure(text="预览模式不注册全局快捷键。")

    def set_read_status(self, message):
        # Source belongs to the accepted request, never to an attempted fallback
        # or to the preceding read/export. It is session-only, like metrics.
        source = None
        if self.reader and self.metrics.get("request") == self.reader.number:
            source = self.metrics.get("source")
        label = READ_SOURCE_LABELS.get(source)
        self.status.set(f"{label} · {message}" if label else message)

    def read(self, text, started=None, *, source="editor"):
        if not self.reader:
            return
        if self.estimating:
            self.show_error("请先停止时间预估，再开始朗读。")
            return
        try:
            self.save_playback()
            number = self.reader.submit(self.prepare_speech_text(text), self.preferences.voice, self.preferences.style,
                                        started, self.preferences.speed)
            self.metrics = {"request": number, "characters": len(text.strip()), "speed": self.preferences.speed,
                            "source": source}
            self.pause_button.configure(text="暂停")
            self.set_read_status("正在生成声音…")
            return number
        except ValueError as exc:
            self.show_error(str(exc))

    def accept_clipboard(self, text, sequence, started=None):
        number = self.read(text, started, source="uia" if sequence is None else "clipboard")
        if number is not None and sequence is not None:
            try:
                clear_clipboard_if_unchanged(sequence)
            except (ValueError, OSError):
                self.show_error("朗读已接受，但剪贴板暂时无法清空；请自行清理需要保密的内容。")

    def read_clipboard(self):
        if self.exporting or self.estimating:
            self.show_error("请先停止当前导出或预估，再朗读剪贴板。")
            return
        if not self.reader or not self.reader.ready:
            self.show_error(self._not_ready_message())
            return
        try:
            text, sequence = clipboard_text(with_sequence=True)
            self.accept_clipboard(text, sequence)
        except (ValueError, OSError) as exc:
            self.show_error(str(exc))

    def selection(self, started):
        if not self.reader or not self.reader.ready:
            self.show_error(self._not_ready_message())
            return
        if self.exporting or self.estimating:
            self.show_error("请先停止当前导出或预估，再朗读选中文字。")
            return
        if not self.copy_lock.acquire(blocking=False):
            return
        self.reader.stop()
        token = self.reader.number
        key = self.hotkeys.get("read", self.preferences.hotkeys["read"])
        def task():
            try:
                text, sequence = copy_selection(key, active=lambda: not self.closed and self.reader.number == token,
                                                defer_clear=True)
                self.events.put(("selection_copied", (text, started, token, sequence)))
            except CopyCancelled:
                pass
            except (ValueError, OSError) as exc:
                self.events.put(("copy_error", (str(exc), token)))
            finally:
                self.copy_lock.release()
        threading.Thread(target=task, daemon=True).start()

    def stop(self):
        if self.estimating:
            self.finish_estimate()  # Ignore a late analysis result without retaining its text.
        if self.reader:
            self.reader.stop()

    def pause(self):
        if self.exporting:
            self.status.set("导出音频可用“停止”取消；暂停键仅用于朗读播放。")
        elif self.reader and self.reader.toggle_pause() is None:
            self.status.set("当前没有正在朗读的内容。")

    def show_error(self, text):
        # Hotkey and worker errors must not change visibility or steal focus.
        self.status.set(text)
        self.dot.configure(text_color=ERROR_COLOR)

    def show(self):
        timer = getattr(self, "_show_timer", None)
        if timer is not None:
            try:
                self.root.after_cancel(timer)
            except Exception:
                pass
            self._show_timer = None
        self.background_start = False
        self._hidden_to_tray = False
        self.root.deiconify()
        self.root.lift()
        U.SetForegroundWindow(self.root.winfo_id())

    def hide(self):
        timer = getattr(self, "_show_timer", None)
        if timer is not None:
            try:
                self.root.after_cancel(timer)
            except Exception:
                pass
            self._show_timer = None
        if self.tray_ok and self.native:
            self._hidden_to_tray = True
            self.root.withdraw()
        else:
            self.root.iconify()

    def poll(self):
        changed = False
        try:
            # Yield to native paint/input even if many worker events arrive together.
            for _ in range(100):
                kind, data = self.events.get_nowait()
                changed = True
                if kind == "update_checked":
                    self.checking_updates = False
                    self.update_button.configure(state="normal", text="检查更新")
                    if data is None:
                        messagebox.showwarning("检查更新", "无法检测更新，请检查网络或稍后重试。", parent=self.root)
                    else:
                        from update_check import is_newer, RELEASE_URL
                        if is_newer(data, VERSION):
                            if messagebox.askyesno("发现新版本", f"已有新版本 {data}，请到仓库下载。是否打开下载页？", parent=self.root):
                                import webbrowser
                                webbrowser.open(RELEASE_URL)
                        else:
                            messagebox.showinfo("检查更新", "当前已是最新版本，没有发现新版本。", parent=self.root)
                elif kind == "read_selection":
                    self.selection(data)
                elif kind == "selection_copied" and data[2] == self.reader.number:
                    self.accept_clipboard(data[0], data[3], data[1])
                elif kind == "copy_error" and data[1] == self.reader.number:
                    self.show_error(data[0])
                elif kind == "stop":
                    self.stop()
                elif kind == "pause":
                    self.pause()
                elif kind == "show":
                    self.show()
                elif kind == "exit":
                    self.exit()
                    return
                elif kind == "hotkeys":
                    self.hotkeys = data["bindings"]
                    priority = data.get("priority", self.preferences.priority_hotkeys)
                    self.priority_hotkeys.set(priority)
                    self.key_save.configure(state="normal")
                    self.sync_labels()
                    if data["success"]:
                        self.preferences.hotkeys = dict(self.hotkeys)
                        self.preferences.priority_hotkeys = priority
                        self.persist()
                        self.sync_labels()
                        self.key_status.configure(text="快捷键已生效（优先接管）。" if priority else "快捷键已生效（普通模式）。",
                                                  text_color=SUCCESS_COLOR)
                        for action, entry in self.key_entries.items():
                            entry.delete(0, "end")
                            entry.insert(0, self.hotkeys[action])
                    else:
                        self.key_status.configure(text=data["error"], text_color=ERROR_COLOR)
                        self.show_error(data["error"])
                elif kind == "tray_error":
                    self.tray_ok = False
                    # Do not steal focus / pop up over active reading if the user already hid the window.
                    if not (self.reader and getattr(self.reader.audio, "active", False)):
                        self.show()
                    else:
                        self.status.set("系统托盘暂不可用，可通过任务栏切换窗口。")
                elif kind == "status":
                    self.status.set(data)
                elif kind == "ready":
                    started = getattr(self, "_engine_load_started", None)
                    if started is not None:
                        elapsed = time.monotonic() - started
                        mid = getattr(getattr(self, "preferences", None), "model_id", DEFAULT_MODEL_ID)
                        if hasattr(self, "_engine_load_estimates") and elapsed >= 1.0:
                            self._engine_load_estimates[mid] = elapsed
                        self._engine_load_started = None
                    output = getattr(self.reader, "output", None)
                    self.status.set("已就绪，随时可以开始朗读。" if output is None or output.available else
                                    "声音已就绪，正在连接播放设备；MP3 导出可用。")
                    self.dot.configure(text_color=SUCCESS_COLOR)
                    if hasattr(self, "preferences"):
                        self.refresh_resource_status()
                elif kind == "model_disabled":
                    self._engine_load_started = None
                    self.status.set("语音模型已关闭，可在设置中开启。")
                    if hasattr(self, "preferences"):
                        self.refresh_resource_status()
                elif kind == "engine_loading":
                    self._engine_load_started = time.monotonic()
                    self._engine_load_last_tick = 0.0
                    mid = getattr(getattr(self, "preferences", None), "model_id", DEFAULT_MODEL_ID)
                    expected = getattr(self, "_engine_load_estimates", {}).get(mid, 30.0)
                    self.status.set(self.format_loading_status(0.0, expected))
                    if hasattr(self, "preferences"):
                        self.refresh_resource_status()
                elif kind == "audio_unavailable":
                    self.report_issue(RuntimeIssue("audio_unavailable", data))
                elif kind == "audio_reconnected":
                    if self.reader and self.reader.ready and not self.exporting and not self.estimating:
                        self.set_read_status("播放设备已连接，可继续朗读。")
                        self.dot.configure(text_color=SUCCESS_COLOR)
                elif kind == "issue":
                    self._engine_load_started = None
                    self.report_issue(data)
                    if hasattr(self, "preferences"):
                        self.refresh_resource_status()
                elif kind == "estimate_error" and data[0] is self.estimate_token:
                    self.finish_estimate()
                    self.show_error(data[1])
                elif kind == "estimate_prepared" and data[0] is self.estimate_token:
                    token, analysis, sample, voice, style, speed = data
                    # Reuse a short probe only for identical model, sampled text, and settings.
                    mid = getattr(getattr(self, "preferences", None), "model_id", DEFAULT_MODEL_ID)
                    key = (mid, voice, style, speed, hashlib.sha256(sample.text.encode("utf-8")).digest())
                    calibration = self.calibrations.get(key) if analysis.segments < 3 else None
                    if calibration is not None:
                        self.calibrations.move_to_end(key)
                        self.show_estimate(analysis, calibration, speed)
                    else:
                        try:
                            self.estimate_job = (analysis, sample.analysis, key, speed)
                            options = {"parts": sample.parts, "speed": speed}
                            self.estimate_id = self.reader.probe(sample.text, voice, style, **options)
                            self.status.set("正在生成短样本估时，不播放、不保存… 可点击停止取消。")
                        except ValueError as exc:
                            self.finish_estimate()
                            self.show_error(str(exc))
                elif kind == "probe_done" and data[0] == self.estimate_id and data[0] == self.reader.number:
                    analysis, sample_analysis, key, speed = self.estimate_job
                    try:
                        calibration = Calibration(sample_analysis, *data[1:])
                        self.calibrations[key] = calibration
                        self.calibrations.move_to_end(key)
                        while len(self.calibrations) > 8:
                            self.calibrations.popitem(last=False)
                        self.show_estimate(analysis, calibration, speed)
                    except ValueError as exc:
                        self.finish_estimate()
                        self.show_error(str(exc))
                elif kind == "probe_cancelled" and data == self.estimate_id:
                    self.finish_estimate()
                    if self.status.get().startswith("正在"):
                        self.status.set("时间预估已取消。")
                elif kind == "error":
                    self.show_error(data)
                elif kind == "stopped":
                    self.status.set("正在停止导出并清理临时音频…" if self.exporting else
                                    "正在停止时间预估…" if self.estimating else "已停止，可以开始新的朗读。")
                    self.pause_button.configure(text="暂停")
                elif kind == "paused" and data[0] == self.reader.number:
                    self.set_read_status("已暂停，再按暂停键或点击继续即可接着朗读。" if data[1] else "正在继续朗读…")
                    self.pause_button.configure(text="继续" if data[1] else "暂停")
                elif kind == "first_audio" and data[0] == self.reader.number:
                    self.metrics["first_output_seconds"] = round(data[1], 3)
                    self.set_read_status(f"正在朗读 · {self.metrics.get('characters', '')} 字 · 约 {data[1]:.2f} 秒开始输出")
                    self.dot.configure(text_color=self.ui.colors["ACCENT"])
                elif kind == "played" and data[0] == self.reader.number:
                    self.metrics["buffer_gaps"] = data[1]
                    self.set_read_status("朗读完成，随时可以继续。")
                    self.dot.configure(text_color=SUCCESS_COLOR)
                    self.pause_button.configure(text="暂停")
                elif kind == "export_progress" and data[0] == self.export_id:
                    _, done, total, eta = data
                    self.export_progress.set(done / total)
                    self.export_summary = f"{done / total:.0%} · 预计剩余 {int(eta)//60} 分 {int(eta)%60} 秒"
                    self.status.set(f"正在导出 MP3 · {self.export_summary} · 可停止取消")
                elif kind == "export_retry" and data == self.export_id:
                    self.status.set("正在将异常片段拆短重试… 可点击停止取消。")
                elif kind == "export_activity" and data[0] == self.export_id:
                    self.status.set(f"正在导出 MP3 · {self.export_summary} · 可停止取消")
                elif kind == "chapter_saved" and data[0] == self.export_id:
                    self.export_chapters_saved = data[1]
                    self.status.set(f"已保存 {data[1]}/{data[2]} 个分章文件，正在继续…")
                elif kind in {"export_done", "export_cancelled"}:
                    number = data[0] if kind == "export_done" else data
                    if number == self.export_id:
                        was_clip = getattr(self, "export_to_clipboard", False)
                        clip_path = getattr(self, "export_clipboard_path", None)
                        clip_seq = getattr(self, "export_clipboard_sequence", None)
                        self.exporting = False
                        self.export_id = None
                        self.export_to_clipboard = False
                        self.export_clipboard_path = None
                        self.export_clipboard_sequence = None
                        self.export_button.configure(state="normal")
                        if hasattr(self, "clipboard_mp3_button"):
                            self.clipboard_mp3_button.configure(state="normal")
                        self.estimate_button.configure(state="normal")
                        self.pause_button.configure(state="normal", text="暂停")
                        self.export_mode_menu.configure(state="normal")
                        self.ui.hide_export_progress()
                        if kind == "export_done":
                            if was_clip and clip_path is not None:
                                self.last_clipboard_mp3 = clip_path
                                self.status.set("正在复制 MP3 到剪贴板…")
                                try:
                                    hwnd = self.root.winfo_id() if getattr(self, "root", None) else None
                                    copied = copy_file_to_clipboard(clip_path, expected_sequence=clip_seq, hwnd=hwnd)
                                    if copied:
                                        self.status.set("MP3 已生成并复制到剪贴板，可按 Ctrl+V 粘贴文件。")
                                        self.dot.configure(text_color=SUCCESS_COLOR)
                                    else:
                                        self.status.set("MP3 已生成，但剪贴板内容已更新，未自动覆盖。")
                                        if hasattr(self, "retry_copy_mp3_button"):
                                            self.retry_copy_mp3_button.grid()
                                except (CopyUnavailable, OSError, FileNotFoundError) as exc:
                                    self.show_error(f"MP3 已生成，但复制到剪贴板失败：{exc}")
                                    if hasattr(self, "retry_copy_mp3_button"):
                                        self.retry_copy_mp3_button.grid()
                            else:
                                self.status.set(f"已保存 {self.export_chapters_saved} 个分章 MP3。" if self.export_chaptered else
                                                "MP3 已保存到你选择的位置。")
                        elif self.export_error:
                            self.show_error(self.export_error)
                        else:
                            self.status.set(f"导出已取消，已完成的 {self.export_chapters_saved} 个分章文件已保留。" if self.export_chapters_saved else
                                            "导出已取消，临时音频已清理。")
                elif kind == "model_switching":
                    spec = get_model(data)
                    self.status.set(f"正在切换至 {spec.name}…")
                    self.refresh_resource_status()
                elif kind == "model_switched":
                    new_id, loaded = data
                    self.preferences.model_id = new_id
                    self.persist()
                    self.sync_model_capabilities_ui()
                    self.refresh_resource_status()
                    spec = get_model(new_id)
                    if not loaded:
                        self.status.set(f"已选定 {spec.name}（模型当前未开启，下次开启后生效）。")
                elif kind == "model_switch_failed":
                    failed_id, issue = data
                    self.sync_model_capabilities_ui()
                    self.refresh_resource_status()
                    self.report_issue(issue)
                elif kind == "res_gpu":
                    self._gpu_ok, summary = data
                    self.res_gpu_info.set(summary)
                    self.refresh_resource_status()
                elif kind == "res_rt_details":
                    self.rt_details_var.set(data)
                elif kind == "res_storage":
                    self._last_storage_usage = data
                    self.storage_usage_var.set(
                        f"共享环境 {resource_manager.format_size(data['runtime_bytes'])} · "
                        f"模型 {resource_manager.format_size(data['models_total_bytes'])} · "
                        f"下载缓存 {resource_manager.format_size(data['cache_bytes'])}"
                    )
                    for mid, sz in data.get("model_bytes", {}).items():
                        if sz > 0 and mid in self.model_size_vars:
                            st_m = resource_manager.get_model_status(mid)
                            reused_tag = " · 复用外部目录" if st_m["legacy_reused"] else ""
                            self.model_size_vars[mid].set(f"已安装：{resource_manager.format_size(sz)}{reused_tag}")
                elif kind == "res_progress":
                    ratio = min(1.0, data["done"] / max(1, data["total"]))
                    self.res_progress.set(ratio)
                    spd = resource_manager.format_size(data["speed"]) + "/s"
                    self.res_detail.set(
                        f"正在下载 {data['file']} · {ratio:.1%}（{resource_manager.format_size(data['done'])} / "
                        f"{resource_manager.format_size(data['total'])}）· {spd}"
                    )
                elif kind == "res_status":
                    self.res_detail.set(data)
                elif kind == "res_verify_done":
                    self.res_preparing = False
                    self.res_active_target = None
                    self.res_cancel = None
                    self.res_prepare_btn.configure(state="normal")
                    self.res_pause_btn.configure(state="disabled")
                    self.res_task_frame.pack_forget()
                    self.refresh_resource_status()
                    self.status.set(data)
                elif kind == "res_done":
                    finished_target = self.res_active_target
                    self.res_preparing = False
                    self.res_active_target = None
                    self.res_cancel = None
                    self.res_prepare_btn.configure(state="normal")
                    self.res_pause_btn.configure(state="disabled")
                    self.res_task_frame.pack_forget()
                    self.refresh_resource_status()
                    self.status.set(data)
                    self._post_install_auto_load(finished_target)
                elif kind == "res_error":
                    self.res_preparing = False
                    self.res_active_target = None
                    self.res_cancel = None
                    self.res_prepare_btn.configure(state="normal", text="重试")
                    self.res_pause_btn.configure(state="disabled")
                    self.res_detail.set(f"处理未完成：{data}")
                    self.refresh_resource_status()
                    self.show_error(data)
                elif kind == "speedtest_progress":
                    token, p = data
                    if token == self.speedtest_token:
                        ratio = min(1.0, p["done"] / max(1, p["total"]))
                        if hasattr(self, "speedtest_progress"):
                            self.speedtest_progress.set(ratio)
                        ep = p.get("endpoint") or ("模型源" if p["kind"] == "model" else "环境源")
                        self.speedtest_status_var.set(f"{p['done']}/{p['total']} · {ep}")
                        if p.get("results"):
                            self._render_speedtest_table(None, results=p["results"], recommended_key=None)
                elif kind == "speedtest_done":
                    token, report = data
                    if token == self.speedtest_token:
                        self.speedtest_running = False
                        self.speedtest_cancel = None
                        self.speedtest_report = report
                        if hasattr(self, "speedtest_btn"):
                            self.speedtest_btn.configure(state="normal", text="测试速度")
                        if hasattr(self, "speedtest_rerun_btn"):
                            self.speedtest_rerun_btn.configure(state="normal")
                        if hasattr(self, "speedtest_cancel_btn"):
                            self.speedtest_cancel_btn.configure(state="disabled")
                        if hasattr(self, "speedtest_apply_btn"):
                            self.speedtest_apply_btn.configure(
                                state="normal" if report.recommended_key else "disabled"
                            )
                        if hasattr(self, "speedtest_progress"):
                            self.speedtest_progress.set(0.0 if report.cancelled else 1.0)
                        self.speedtest_status_var.set("已取消" if report.cancelled else f"已完成（{report.model_name}）")
                        self.speedtest_summary_var.set(report.summary)
                        self._render_speedtest_table(report)
                elif kind == "speedtest_error":
                    token, msg = data
                    if token == self.speedtest_token:
                        self.speedtest_running = False
                        self.speedtest_cancel = None
                        if hasattr(self, "speedtest_btn"):
                            self.speedtest_btn.configure(state="normal", text="测试速度")
                        if hasattr(self, "speedtest_rerun_btn"):
                            self.speedtest_rerun_btn.configure(state="normal")
                        if hasattr(self, "speedtest_cancel_btn"):
                            self.speedtest_cancel_btn.configure(state="disabled")
                        self.speedtest_status_var.set("测速失败")
                        self.speedtest_summary_var.set(f"测速出错：{msg}")
                elif kind == "audio_warning":
                    logging.warning(data)
        except queue.Empty:
            pass
        started = getattr(self, "_engine_load_started", None)
        if started is not None and not self.closed:
            now = time.monotonic()
            if now - getattr(self, "_engine_load_last_tick", 0.0) >= 0.5:
                self._engine_load_last_tick = now
                mid = getattr(getattr(self, "preferences", None), "model_id", DEFAULT_MODEL_ID)
                expected = getattr(self, "_engine_load_estimates", {}).get(mid, 30.0)
                self.status.set(self.format_loading_status(now - started, expected))
        if not self.closed:
            self.root.after(60, self.poll)

    def exit(self):
        self.closed = True
        if getattr(self, "res_cancel", None) is not None:
            self.res_cancel.set()
        if getattr(self, "speedtest_cancel", None) is not None:
            self.speedtest_cancel.set()
        self.save_playback()
        if self.reader:
            self.reader.close()
        if self.native:
            self.native.close()
        self.clear_text()
        self.calibrations.clear()
        self.estimate_token = self.estimate_job = None
        self.root.withdraw()
        self.exit_started = time.monotonic()
        self.finish_exit()

    def finish_exit(self):
        if self.reader and self.reader.thread.is_alive() and time.monotonic() - self.exit_started < 10:
            self.root.after(50, self.finish_exit)
            return
        self.root.destroy()


if __name__ == "__main__":
    try:
        App(preview="--preview" in sys.argv, start_hidden="--tray" in sys.argv, demo="--demo" in sys.argv)
    except Exception:
        logging.exception("Desktop application failed")
        messagebox.showerror(APP_NAME, "程序未能启动。请检查运行环境与模型文件；程序未保存错误日志。")
