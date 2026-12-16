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
from export_estimate import analyze_text, select_export_sample, Calibration, estimate_export
from reader_ui import ReaderUI
from ui_themes import get_palette, PALETTE_LABELS, PALETTE_CHOICES
from runtime_errors import RuntimeIssue
from win_native import (Native, CopyCancelled, CopyUnavailable, clipboard_text, copy_selection,
                        clear_clipboard_if_unchanged, copy_file_to_clipboard, clipboard_files, U)

from symbol_filter import filter_symbols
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
        self.res_summary = tk.StringVar(value="正在检测本地模型与推理环境…")
        self.res_gpu_info = tk.StringVar(value="正在检测本机 NVIDIA 显卡…")
        self.res_detail = tk.StringVar(value="")
        self.res_preparing = False
        self.res_cancel = None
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
        self.refresh_resource_status()
        threading.Thread(target=self._detect_gpu_async, daemon=True, name="gpu-detect").start()
        if demo:
            self.text.insert("1.0", "让文字，自然地成为声音。\n\n选中一段文字，按下快捷键，即可开始离线朗读。\n\n你也可以将文章粘贴在这里，选择喜欢的声音，调整语速，然后导出为 MP3。所有示例内容仅用于展示界面。")
            self.update_counter()
        res_st = resource_manager.get_resource_status()
        auto_load = self.preferences.model_enabled and res_st["ready"]
        if not preview and self.preferences.model_enabled and not res_st["ready"]:
            self.status.set("首次使用需要下载模型与运行环境，请打开左侧“模型与资源”一键准备。")
        self.reader = None if preview else Reader(self.events, model_enabled=auto_load)
        if self.reader:
            self.reader.audio.set_volume(self.preferences.volume)
        self.root.after(60, self.poll)
        if not start_hidden:
            self.root.after(100, self.show)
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
        self.counter.configure(text=f"{len(self.text.get('1.0', 'end').strip())} 字")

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
        filter_enabled = getattr(self.preferences, "symbol_filter_enabled", False)
        ignored_symbols = getattr(self.preferences, "ignored_symbols", "")
        def prepare():
            try:
                filtered = filter_symbols(text, filter_enabled, ignored_symbols)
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
        try:
            self.reader.restart()
            self.status.set("正在重新加载本地声音，请稍候…")
        except ValueError as exc:
            self.show_error(str(exc))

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
        _, summary = resource_manager.detect_gpu_summary()
        self.events.put(("res_gpu", summary))

    def refresh_resource_status(self):
        st = resource_manager.get_resource_status()
        self.data_root_var.set(str(st["data_root"]))
        if st["ready"]:
            reused = "（已自动复用原版完整资源，无需重复下载）" if st["legacy_reused"] else ""
            self.res_summary.set(f"状态：Python 3.12 私有环境、AI 推理依赖与 Qwen3-TTS 1.7B 模型均已就绪{reused}。")
            if not self.res_preparing and hasattr(self, "res_prepare_btn"):
                self.res_prepare_btn.configure(text="校验模型完整性")
                self.res_progress.set(1.0)
                self.res_detail.set("本地资源已完整就绪，离线朗读与 MP3 导出无需联网。")
        else:
            missing = []
            if not st["runtime_ok"]:
                missing.append("Python 3.12 私有环境")
            if not st["deps_ok"]:
                missing.append("PyTorch / faster-qwen3-tts 推理依赖")
            if not st["model_ok"]:
                missing.append("Qwen3-TTS 1.7B 模型")
            self.res_summary.set("状态：尚未就绪（缺少 " + "、".join(missing) + "）。")
            if not self.res_preparing and hasattr(self, "res_prepare_btn"):
                self.res_prepare_btn.configure(text="一键准备全部资源")
                self.res_progress.set(0.0)
                self.res_detail.set("可先选择数据目录与下载源方案，再点击“一键准备全部资源”（支持断点续传）。")

    def change_download_source(self, label):
        key = resource_manager.SOURCE_CHOICES.get(label, "cn_aliyun")
        self.preferences.download_source = key
        self.download_source_desc.set(resource_manager.SOURCE_PROFILES[key]["desc"])
        self.persist()

    def open_data_root(self):
        root = get_data_root()
        root.mkdir(parents=True, exist_ok=True)
        os.startfile(str(root))

    def choose_data_root(self):
        if self.res_preparing:
            self.show_error("正在下载或校验资源，请先暂停后再更改数据目录。")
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
            self.refresh_resource_status()
            self.status.set(f"已切换统一数据目录至：{new_root}")
        except OSError as exc:
            self.show_error(f"更改数据目录失败：{exc}")

    def start_prepare_resources(self):
        if self.res_preparing:
            return
        self.res_preparing = True
        self.res_cancel = threading.Event()
        self.res_prepare_btn.configure(state="disabled", text="正在处理…")
        self.res_pause_btn.configure(state="normal")
        self.res_progress.set(0.0)
        self.res_detail.set("正在检查磁盘空间与已有资源…")
        src = self.preferences.download_source

        def work():
            preparer = resource_manager.ResourcePreparer(
                lambda k, d: self.events.put((k, d)),
                cancel=self.res_cancel,
                source_key=src,
            )
            try:
                preparer.run()
            except Exception as exc:
                self.events.put(("res_error", str(exc)))

        threading.Thread(target=work, daemon=True, name="resource-prepare").start()

    def pause_prepare_resources(self):
        if self.res_cancel is not None:
            self.res_cancel.set()
            self.res_pause_btn.configure(state="disabled")
            self.res_detail.set("正在暂停并保留断点…")

    def clean_cache_action(self):
        if self.res_preparing:
            self.show_error("请先完成或暂停当前资源任务。")
            return
        if not messagebox.askyesno("清理下载缓存", "确定要清理已安装完成的 wheel/安装包下载缓存吗？\n不会删除模型、私有运行环境或用户设置。", parent=self.root):
            return
        try:
            freed = resource_manager.clean_download_cache()
            self.status.set(f"已清理下载缓存，释放 {resource_manager.format_size(freed)}。")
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
        return filter_symbols(text, getattr(self.preferences, "symbol_filter_enabled", False),
                              getattr(self.preferences, "ignored_symbols", ""))

    def save_symbol_filter(self):
        value = self.symbol_filter_box.get("1.0", "end-1c")
        if len(value) > 500:
            if self.preferences.symbol_filter_enabled:
                self.symbol_filter_switch.select()
            else:
                self.symbol_filter_switch.deselect()
            self.show_error("屏蔽符号最多 500 个字符。")
            return
        self.preferences.ignored_symbols = value
        self.preferences.symbol_filter_enabled = bool(self.symbol_filter_switch.get())
        self.persist()
        self.status.set("符号屏蔽设置已保存，下次朗读或导出生效。")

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
            self.show_error("声音仍在准备中，请等待“已就绪”。")
            return
        try:
            text, sequence = clipboard_text(with_sequence=True)
            self.accept_clipboard(text, sequence)
        except (ValueError, OSError) as exc:
            self.show_error(str(exc))

    def selection(self, started):
        if not self.reader or not self.reader.ready:
            self.show_error("声音仍在准备中，请等待“已就绪”。")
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
        self.background_start = False
        self.root.deiconify()
        self.root.lift()
        U.SetForegroundWindow(self.root.winfo_id())

    def hide(self):
        if self.tray_ok and self.native:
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
                    self.show()
                elif kind == "status":
                    self.status.set(data)
                elif kind == "ready":
                    output = getattr(self.reader, "output", None)
                    self.status.set("已就绪，随时可以开始朗读。" if output is None or output.available else
                                    "声音已就绪，正在连接播放设备；MP3 导出可用。")
                    self.dot.configure(text_color=SUCCESS_COLOR)
                elif kind == "model_disabled":
                    self.status.set("语音模型已关闭，可在设置中开启。")
                elif kind == "engine_loading":
                    self.status.set("正在准备本地声音，请稍候…")
                elif kind == "audio_unavailable":
                    self.report_issue(RuntimeIssue("audio_unavailable", data))
                elif kind == "audio_reconnected":
                    if self.reader and self.reader.ready and not self.exporting and not self.estimating:
                        self.set_read_status("播放设备已连接，可继续朗读。")
                        self.dot.configure(text_color=SUCCESS_COLOR)
                elif kind == "issue":
                    self.report_issue(data)
                elif kind == "estimate_error" and data[0] is self.estimate_token:
                    self.finish_estimate()
                    self.show_error(data[1])
                elif kind == "estimate_prepared" and data[0] is self.estimate_token:
                    token, analysis, sample, voice, style, speed = data
                    # Reuse a short probe only for identical sampled text and settings.
                    key = (voice, style, speed, hashlib.sha256(sample.text.encode("utf-8")).digest())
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
                elif kind == "res_gpu":
                    self.res_gpu_info.set(data)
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
                elif kind == "res_done":
                    self.res_preparing = False
                    self.res_cancel = None
                    self.res_prepare_btn.configure(state="normal")
                    self.res_pause_btn.configure(state="disabled")
                    self.refresh_resource_status()
                    self.status.set(data)
                    if self.reader and not self.reader.ready and not self.reader.loading and resource_manager.get_resource_status()["ready"]:
                        try:
                            self.reader.set_model_enabled(True)
                        except ValueError:
                            pass
                elif kind == "res_error":
                    self.res_preparing = False
                    self.res_cancel = None
                    self.res_prepare_btn.configure(state="normal", text="重试准备")
                    self.res_pause_btn.configure(state="disabled")
                    self.res_detail.set(f"处理未完成：{data}")
                    self.show_error(data)
                elif kind == "audio_warning":
                    logging.warning(data)
        except queue.Empty:
            pass
        if not self.closed:
            self.root.after(60, self.poll)

    def exit(self):
        self.closed = True
        if getattr(self, "res_cancel", None) is not None:
            self.res_cancel.set()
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
