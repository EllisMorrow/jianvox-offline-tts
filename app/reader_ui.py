"""View construction only. Task state and actions remain in reader_app.App."""
import ctypes as C
import webbrowser
import re
from tkinter.font import Font
from ctypes import wintypes as W
import customtkinter as ctk
from tkinter import TclError
from hotkeys import ACTION_NAMES
from reader_core import VOICES
from version import APP_CN, APP_EN, APP_NAME, APP_SLOGAN, MODEL_DISPLAY_NAME, VERSION
from ui_tooltip import Tooltip
from ui_artwork import icon
from ui_themes import ThemeColor, get_palette, PALETTE_CHOICES

BG, PANEL, INK, MUTED, ACCENT, HOVER, BORDER, SIDEBAR, SELECTED, FIELD, CONTROL, \
    CONTROL_BUTTON, CONTROL_HOVER, QUIET_HOVER, SECONDARY_HOVER, DISABLED, TRACK, \
    SCROLLBAR, SCROLLBAR_HOVER, PRIMARY_FILL, PRIMARY_HOVER, SUCCESS = (
        ThemeColor(role) for role in (
            "BG", "PANEL", "INK", "MUTED", "ACCENT", "HOVER", "BORDER", "SIDEBAR", "SELECTED",
            "FIELD", "CONTROL", "CONTROL_BUTTON", "CONTROL_HOVER", "QUIET_HOVER", "SECONDARY_HOVER",
            "DISABLED", "TRACK", "SCROLLBAR", "SCROLLBAR_HOVER", "PRIMARY_FILL", "PRIMARY_HOVER", "SUCCESS"))


def window_dimensions(root):
    """Fit logical dimensions to the current monitor's usable area, including DPI."""
    class MonitorInfo(C.Structure):
        _fields_ = [("cbSize", W.DWORD), ("monitor", W.RECT), ("work", W.RECT), ("flags", W.DWORD)]
    user = C.WinDLL("user32")
    user.MonitorFromWindow.argtypes = [W.HWND, W.DWORD]
    user.MonitorFromWindow.restype = W.HANDLE
    user.GetMonitorInfoW.argtypes = [W.HANDLE, C.POINTER(MonitorInfo)]
    user.GetMonitorInfoW.restype = W.BOOL
    user.GetDpiForWindow.argtypes = [W.HWND]
    user.GetDpiForWindow.restype = W.UINT
    hwnd = root.winfo_id()
    info = MonitorInfo(cbSize=C.sizeof(MonitorInfo))
    monitor = user.MonitorFromWindow(hwnd, 2)
    if not user.GetMonitorInfoW(monitor, C.byref(info)):
        raise C.WinError()
    scale = (user.GetDpiForWindow(hwnd) or 96) / 96
    available_w = int((info.work.right - info.work.left - 64) / scale)
    available_h = int((info.work.bottom - info.work.top - 80) / scale)
    return min(1040, available_w), min(700, available_h), min(800, available_w), min(480, available_h)


class ReaderUI:
    def __init__(self, app):
        self.app = app
        self.fonts = {}
        self.pages = {}
        self.nav = {}
        self.current_page = None
        self.page_focus = {}
        self.sidebar_collapsed = False
        self._header_mode = None
        self._header_layout_key = None
        self._toolbar_mode = None
        self._empty_visible = False
        self.palette_name = app.preferences.color_theme
        self.colors = get_palette(self.palette_name)
        self.color_bindings = []

    def themed(self, factory, *args, **kwargs):
        roles = {option: value.role for option, value in kwargs.items() if isinstance(value, ThemeColor)}
        kwargs.update({option: self.colors[role] for option, role in roles.items()})
        widget = factory(*args, **kwargs)
        if roles:
            self.color_bindings.append((widget, roles))
        return widget

    def apply_palette(self, name):
        colors = get_palette(name)
        previous = self.colors
        self.palette_name, self.colors = name, colors
        self.app.root.configure(fg_color=colors["BG"])
        for widget, roles in self.color_bindings:
            # Runtime error/success indicators may override their initial role.
            # Preserve those states instead of painting them as normal controls.
            updates = {option: colors[role] for option, role in roles.items()
                       if option != "text_color" or widget.cget(option) == previous[role]}
            if updates:
                widget.configure(**updates)
        self.brand_mark.configure(image=icon("headphones", colors["ACCENT"], 25))
        self.app.clipboard_button.configure(image=icon("clipboard", colors["MUTED"], 16))
        self.app.export_button.configure(image=icon("export", colors["ACCENT"], 16))
        self.empty_art.configure(image=icon("read", colors["ACCENT"], 40))
        self.update_navigation()

    def font(self, size=13, bold=False):
        key = (size, bold)
        if key not in self.fonts:
            self.fonts[key] = ctk.CTkFont(family="Microsoft YaHei UI", size=size, weight="bold" if bold else "normal")
        return self.fonts[key]

    def label(self, parent, text=None, size=13, bold=False, color=INK, **kwargs):
        return self.themed(ctk.CTkLabel, parent, text=text, height=kwargs.pop("height", size+8),
                            font=self.font(size, bold), text_color=color, anchor="w", **kwargs)

    def button(self, parent, text, command, role="secondary", **kwargs):
        colors = {"primary": (PRIMARY_FILL, PRIMARY_HOVER, ("#FFFFFF", "#FFFFFF"), 0),
                  "secondary": (PANEL, SECONDARY_HOVER, INK, 1),
                  "quiet": ("transparent", QUIET_HOVER, MUTED, 0)}
        fill, hover, ink, border = colors[role]
        return self.themed(ctk.CTkButton, parent, text=text, command=command, height=kwargs.pop("height", 38),
                            corner_radius=kwargs.pop("corner_radius", 12), font=self.font(), fg_color=fill, hover_color=hover,
                            text_color=ink, text_color_disabled=DISABLED,
                            border_width=border, border_color=BORDER, **kwargs)

    def card(self, parent, **kwargs):
        return self.themed(ctk.CTkFrame, parent, fg_color=PANEL, corner_radius=18, border_width=1, border_color=BORDER, **kwargs)

    def build(self):
        app, root = self.app, self.app.root
        root.configure(fg_color=self.colors["BG"])
        width, height, minimum_w, minimum_h = window_dimensions(root)
        root.geometry(f"{width}x{height}")
        root.minsize(minimum_w, minimum_h)
        root.grid_columnconfigure(2, weight=1)
        root.grid_rowconfigure(0, weight=1)
        self.sidebar = self.themed(ctk.CTkFrame, root, width=128, fg_color=SIDEBAR, corner_radius=0)
        self.sidebar.grid(row=0, column=0, sticky="nsew")
        self.sidebar.grid_propagate(False)
        self.sidebar.grid_columnconfigure(0, weight=1)
        self.sidebar.grid_rowconfigure(4, weight=1)
        self.brand = self.themed(ctk.CTkFrame, self.sidebar, fg_color="transparent")
        self.brand.grid(row=0, column=0, padx=16, pady=(22, 18), sticky="ew")
        self.brand_mark = self.themed(ctk.CTkLabel, self.brand, text="", image=icon("headphones", self.colors["ACCENT"], 25),
                                      width=42, height=42, fg_color=SELECTED, corner_radius=14)
        self.brand_mark.pack(anchor="w", pady=(0, 10))
        self.brand_title = self.label(self.brand, APP_CN, 21, True)
        self.brand_title.pack(anchor="w")
        self.brand_name = self.label(self.brand, APP_EN, 12, color=MUTED)
        self.brand_name.pack(anchor="w", pady=(2, 0))
        for row, (name, symbol) in enumerate([("朗读", "read"), ("快捷键", "keys"), ("设置", "settings")], 1):
            button = self.button(self.sidebar, name, lambda n=name: self.show_page(n), role="quiet", anchor="w",
                                 image=icon(symbol, self.colors["MUTED"]), width=108, height=40)
            button.grid(row=row, column=0, sticky="ew", padx=10, pady=4)
            self.nav[name] = button
        # Keep the handle outside the navigation so hiding the entire sidebar
        # returns its full width to the editor and cannot overlap a menu item.
        self.sidebar_handle = self.themed(ctk.CTkFrame, root, width=20, fg_color=BG, corner_radius=0)
        self.sidebar_handle.grid(row=0, column=1, sticky="nsew")
        self.sidebar_handle.grid_propagate(False)
        self.sidebar_toggle = self.button(self.sidebar_handle, "‹", self.toggle_sidebar, role="quiet",
                                           width=20, height=48, corner_radius=8)
        self.sidebar_toggle.place(relx=.5, rely=.5, anchor="center")
        self.sidebar_tooltip = Tooltip(self.sidebar_toggle, "收起或展开左侧导航。")
        app.update_button = self.button(self.sidebar, "检查更新", app.check_updates, role="quiet", width=108, height=34)
        app.update_button.grid(row=5, column=0, padx=10, pady=3, sticky="ew")
        app.hide_button = self.button(self.sidebar, "隐藏到托盘", app.hide, role="quiet", width=108, height=34)
        app.hide_button.grid(row=6, column=0, padx=10, pady=3, sticky="ew")
        app.exit_button = self.button(self.sidebar, "退出程序", app.exit, role="quiet", width=108, height=34)
        app.exit_button.grid(row=7, column=0, padx=10, pady=(3, 16), sticky="ew")

        self.workspace = self.themed(ctk.CTkFrame, root, fg_color="transparent", corner_radius=0)
        self.workspace.grid(row=0, column=2, sticky="nsew", padx=(12, 24), pady=(18, 12))
        self.workspace.grid_columnconfigure(0, weight=1)
        self.workspace.grid_rowconfigure(1, weight=1)
        self.header = self.themed(ctk.CTkFrame, self.workspace, fg_color="transparent")
        self.header.grid(row=0, column=0, sticky="ew", pady=(0, 10))
        self.header.grid_columnconfigure(0, weight=1)
        self.title = self.label(self.header, "朗读", 22, True)
        self.title.grid(row=0, column=0, sticky="nw", pady=(2, 0))
        self.subtitle = self.label(self.header, APP_SLOGAN, 11, color=MUTED)
        self.subtitle.grid(row=1, column=0, sticky="w", pady=(2, 0))
        self.hint_label = self.label(self.header, textvariable=app.hint, size=11, color=MUTED)
        self.hint_label.grid(row=2, column=0, columnspan=2, sticky="ew", pady=(5, 0))
        self.build_voice_controls(self.header)
        self.header.bind("<Configure>", self.layout_header)
        self.page_host = self.themed(ctk.CTkFrame, self.workspace, fg_color="transparent")
        self.page_host.grid(row=1, column=0, sticky="nsew")
        self.page_host.grid_columnconfigure(0, weight=1)
        self.page_host.grid_rowconfigure(0, weight=1)
        for name in self.nav:
            # Keep opaque pages mounted at the same size. Raising one avoids
            # unmapping the entire workspace and repainting it from blank.
            page = self.themed(ctk.CTkFrame, self.page_host, fg_color=BG)
            page.grid(row=0, column=0, sticky="nsew")
            page.grid_columnconfigure(0, weight=1)
            self.pages[name] = page
        self.build_reader(self.pages["朗读"])
        self.build_hotkeys(self.pages["快捷键"])
        self.build_settings(self.pages["设置"])
        for name, page in self.pages.items():
            focus_options = []
            children = [page]
            while children:
                widget = children.pop()
                children.extend(widget.winfo_children())
                try:
                    value = str(widget.tk.call(widget._w, "cget", "-takefocus"))
                except TclError:
                    continue  # Some native widgets have no traversal option.
                if value != "0":
                    focus_options.append((widget, value))
                    widget.tk.call(widget._w, "configure", "-takefocus", 0)
            self.page_focus[name] = focus_options

        self.status_area = self.themed(ctk.CTkFrame, self.workspace, fg_color="transparent")
        self.status_area.grid(row=2, column=0, sticky="ew", pady=(12, 0))
        self.status_area.grid_columnconfigure(1, weight=1)
        app.export_progress = self.themed(ctk.CTkProgressBar, self.status_area, height=4, fg_color=TRACK, progress_color=ACCENT)
        app.export_progress.set(0)
        app.dot = self.label(self.status_area, "●", 12, color=ACCENT)
        app.dot.grid(row=1, column=0, sticky="nw", padx=(0, 8))
        self.status_label = self.label(self.status_area, textvariable=app.status, size=11, color=MUTED, wraplength=560)
        self.status_label.grid(row=1, column=1, sticky="ew")
        self.offline_label = self.label(self.status_area, f"● 完全离线  ·  v{VERSION}", 11, color=SUCCESS)
        self.offline_label.grid(row=1, column=2, sticky="ne", padx=(12, 0))
        self.status_area.bind("<Configure>", self.layout_status)
        self.show_page("朗读")

    def toggle_sidebar(self):
        self.sidebar_collapsed = not self.sidebar_collapsed
        collapsed = self.sidebar_collapsed
        if collapsed:
            self.sidebar.grid_remove()
        else:
            self.sidebar.grid()
        self.sidebar_toggle.configure(text="›" if collapsed else "‹")

    def layout_status(self, _event=None):
        available = self.status_area._reverse_widget_scaling(self.status_area.winfo_width())
        offline_width = self.offline_label._reverse_widget_scaling(self.offline_label.winfo_reqwidth())
        self.status_label.configure(wraplength=max(100, available-offline_width-34))

    def layout_header(self, _event=None):
        width = self.header._reverse_widget_scaling(self.header.winfo_width())
        key = (self.current_page == "朗读", width)
        if key == self._header_layout_key:
            return
        self._header_layout_key = key
        self.hint_label.configure(wraplength=max(100, width))
        if self.current_page != "朗读":
            self.voice_controls.grid_remove()
            self.subtitle.grid()
            self._header_mode = None
            return
        mode = "wide" if width >= 690 else "stacked"
        if mode == self._header_mode:
            return
        self._header_mode = mode
        if mode == "wide":
            self.subtitle.grid()
        else:
            self.subtitle.grid_remove()
        for group in self.voice_controls.winfo_children():
            group.grid_configure(pady=9 if mode == "wide" else 5)
        self.voice_controls.grid(row=0 if mode == "wide" else 1, column=1 if mode == "wide" else 0,
                                 rowspan=2 if mode == "wide" else 1,
                                 columnspan=1 if mode == "wide" else 2, sticky="e" if mode == "wide" else "ew",
                                 padx=(12, 0) if mode == "wide" else 0, pady=0 if mode == "wide" else (6, 0))
        self.hint_label.grid(row=2)

    def show_page(self, name):
        if name == self.current_page:
            return
        previous = self.current_page
        page = self.pages[name]
        page.tkraise()
        # Occluded pages stay mapped for painting, but must not receive Tab
        # focus. Do not rebuild inputs, scroll views or their undo histories.
        if previous is not None:
            for widget, _ in self.page_focus[previous]:
                widget.tk.call(widget._w, "configure", "-takefocus", 0)
            focused = self.app.root.focus_get()
            if focused and str(focused).startswith(str(self.pages[previous]) + "."):
                page.focus_set()
        for widget, value in self.page_focus[name]:
            widget.tk.call(widget._w, "configure", "-takefocus", value)
        self.current_page = name
        self.update_navigation((previous, name))
        self.title.configure(text={"朗读":"文字朗读", "快捷键":"键盘快捷键", "设置":"偏好设置"}[name])
        self.subtitle.configure(text={"朗读": APP_SLOGAN, "快捷键": "一个按键，随时开始倾听。",
                                      "设置": "把朗文舟调成你喜欢的样子。"}[name])
        if name != "朗读":
            self.hint_label.grid(row=2)
        self.layout_header()

    def update_navigation(self, names=None):
        for label in self.nav if names is None else names:
            if label is None:
                continue
            button = self.nav[label]
            selected = label == self.current_page
            ink = self.colors["ACCENT" if selected else "MUTED"]
            button.configure(fg_color=self.colors["SELECTED"] if selected else "transparent", text_color=ink,
                             image=icon({"朗读": "read", "快捷键": "keys", "设置": "settings"}[label], ink))

    def show_export_progress(self):
        self.app.export_progress.grid(row=0, column=0, columnspan=3, sticky="ew", pady=(0, 8))

    def hide_export_progress(self):
        self.app.export_progress.grid_remove()

    def format_editor_lists(self):
        """Apply hanging indents without changing clipboard or editor text."""
        text = self.app.text._textbox
        font = Font(root=text, font=text.cget("font"))
        space = max(1, font.measure(" "))
        tags = getattr(self, "_list_tags", set())
        for tag in tags:
            text.tag_remove(tag, "1.0", "end")
        text.configure(tabs=(space * 4,), tabstyle="wordprocessor")
        marker = re.compile(r"^([ \t]*)([-+*•])(?:[ \t]+|$)")
        prefixes = {}
        lines = text.get("1.0", "end-1c").split("\n")
        for line in lines:
            match = marker.match(line)
            if match:
                prefixes[match[1]] = len(match[1].expandtabs(4))
        levels = {n: i for i, n in enumerate(sorted(set(prefixes.values()) | {0}))}
        continuation = None
        marker_only = False
        source_indent = 0
        for index, line in enumerate(lines, 1):
            match = marker.match(line)
            if match:
                indent = min(8, levels[prefixes[match[1]]]) * space * 3
                body = indent + font.measure(match[2]) + space
                hidden = len(match[1])
                continuation = body
                source_indent = prefixes[match[1]]
                marker_only = not line[match.end():].strip()
            elif (continuation is not None and line.strip()
                  and (marker_only or len(line.expandtabs(4)) - len(line.expandtabs(4).lstrip()) > source_indent)):
                indent = body = continuation
                hidden = len(line) - len(line.lstrip(" \t"))
                marker_only = False
            else:
                continuation = None
                continue
            tag = f"list-margin-{indent}-{body}"
            if tag not in tags:
                text.tag_configure(tag, lmargin1=indent, lmargin2=body, wrap="char")
                tags.add(tag)
            text.tag_add(tag, f"{index}.0", f"{index+1}.0")
            if hidden:
                text.tag_configure("list-prefix", elide=True)
                text.tag_add("list-prefix", f"{index}.0", f"{index}.{hidden}")
                tags.add("list-prefix")
        self._list_tags = tags

    def build_reader(self, parent):
        app = self.app
        parent.grid_columnconfigure(0, weight=1)
        parent.grid_rowconfigure(0, weight=1)
        editor = self.card(parent)
        editor.grid(row=0, column=0, sticky="nsew")
        self.editor = editor
        editor.grid_columnconfigure(0, weight=1)
        editor.grid_rowconfigure(1, weight=1)
        tools = self.themed(ctk.CTkFrame, editor, fg_color="transparent")
        tools.grid(row=0, column=0, sticky="ew", padx=18, pady=(10, 4))
        self.label(tools, "朗读文字", 14, bold=True).pack(side="left")
        app.clear_button = self.button(tools, "清空", app.clear_text, role="quiet", width=50, height=28)
        app.clear_button.pack(side="right")
        app.counter = self.label(tools, "0 字", 11, color=MUTED, fg_color=CONTROL, corner_radius=9, width=60, height=26)
        app.counter.pack(side="right", padx=(8, 6))
        app.text = self.themed(ctk.CTkTextbox, editor, fg_color=PANEL, text_color=INK, corner_radius=0, border_width=0,
                                 wrap="word", undo=True, font=self.font(16), spacing1=3, spacing3=5,
                                 scrollbar_button_color=SCROLLBAR, scrollbar_button_hover_color=SCROLLBAR_HOVER)
        app.text.grid(row=1, column=0, sticky="nsew", padx=14, pady=(0, 8))
        self.label(editor, "在此粘贴文字，或使用选字朗读快捷键。", 11, color=MUTED).grid(row=2, column=0, sticky="w", padx=16, pady=(0, 6))
        def changed(_):
            if app.text.edit_modified():
                app.update_counter()
                self.format_editor_lists()
                app.text.edit_modified(False)
            self.refresh_empty_state()
        app.text.bind("<<Modified>>", changed)
        def refresh_scaled_lists(_):
            font = app.text._textbox.cget("font")
            if font != getattr(self, "_editor_font", None):
                self._editor_font = font
                self.format_editor_lists()
        app.text.bind("<Configure>", refresh_scaled_lists, add="+")
        self.empty_state = self.themed(ctk.CTkFrame, app.text, fg_color=PANEL, corner_radius=0)
        self.empty_art = self.themed(ctk.CTkLabel, self.empty_state, text="", image=icon("read", self.colors["ACCENT"], 40), height=52)
        self.empty_art.pack()
        self.empty_title = self.label(self.empty_state, "从一段文字开始", 17, True)
        self.empty_title.pack(pady=(6, 4))
        self.empty_hint = self.label(self.empty_state, "粘贴文章，或选中文字后按朗读快捷键。", 11, color=MUTED)
        self.empty_hint.pack()
        for widget in (self.empty_state, self.empty_art, self.empty_title, self.empty_hint):
            widget.bind("<Button-1>", self.focus_editor, add="+")
        for event in ("<FocusIn>", "<FocusOut>", "<Configure>"):
            app.text.bind(event, self.refresh_empty_state, add="+")
        app.update_counter()

        app.action_bar = self.themed(ctk.CTkFrame, parent, fg_color="transparent")
        app.action_bar.grid(row=1, column=0, sticky="ew", pady=(12, 0))
        app.action_bar.grid_columnconfigure(0, weight=1)
        self.playback_actions = self.themed(ctk.CTkFrame, app.action_bar, fg_color="transparent")
        self.export_actions = self.themed(ctk.CTkFrame, app.action_bar, fg_color="transparent")
        app.read_button = self.button(self.playback_actions, "朗读文字", lambda: app.read(app.text.get("1.0", "end")), "primary",
                                      image=icon("play", ("#FFFFFF", "#FFFFFF"), 15), width=116)
        app.read_button.pack(side="left", padx=(0, 8))
        app.pause_button = self.button(self.playback_actions, "暂停", app.pause, width=56)
        app.pause_button.pack(side="left", padx=(0, 8))
        app.stop_button = self.button(self.playback_actions, "停止", app.stop, width=56)
        app.stop_button.pack(side="left", padx=(0, 8))
        app.clipboard_button = self.button(self.playback_actions, "朗读剪贴板", app.read_clipboard,
                                           image=icon("clipboard", self.colors["MUTED"], 16), width=126)
        app.clipboard_button.pack(side="left")
        app.export_mode_menu = self.themed(ctk.CTkOptionMenu, self.export_actions, variable=app.export_mode,
            values=["单个 MP3", "分章 MP3"], command=app.change_export_mode, width=104, height=36, corner_radius=10,
            fg_color=CONTROL, button_color=CONTROL_BUTTON, button_hover_color=CONTROL_HOVER,
            text_color=INK, text_color_disabled=DISABLED, dropdown_fg_color=PANEL,
            dropdown_text_color=INK, dropdown_hover_color=SELECTED,
            font=self.font(11), dropdown_font=self.font(12))
        app.export_mode_menu.pack(side="left", padx=(0, 8))
        app.export_button = self.button(self.export_actions, "导出 MP3", app.export_mp3,
                                        image=icon("export", self.colors["ACCENT"], 16), width=114)
        app.export_button.pack(side="left", padx=(0, 8))
        app.estimate_button = self.button(self.export_actions, "导出MP3时间预估", app.estimate_export_time, width=150)
        app.estimate_button.pack(side="left")
        self.export_tooltip = Tooltip(app.export_button,
            "普通朗读最多 20000 字，MP3 导出最多 100 万字。\n单个 MP3：全部完成后保存，取消或失败需重来。\n分章 MP3：约 3000 字/文件，按顺序编号；已完成的文件保留。\n分章不自动识别文章标题，不保存正文或断点记录。")
        app.action_bar.bind("<Configure>", self.layout_toolbar)
        self.layout_toolbar()

    def focus_editor(self, _event=None):
        self.empty_state.place_forget()
        self._empty_visible = False
        self.app.text.focus_set()

    def refresh_empty_state(self, _event=None):
        # The vignette takes no layout space and never intercepts editing.
        # Omit it in short windows rather than shrinking the writing area.
        text = self.app.text
        show = (text._textbox.compare("end-1c", "==", "1.0")
                and text.focus_get() is not text._textbox
                and text._reverse_widget_scaling(text.winfo_height()) >= 235
                and text._reverse_widget_scaling(text.winfo_width()) >= 340)
        if show == self._empty_visible:
            return
        self._empty_visible = show
        if show:
            self.empty_state.place(relx=.5, rely=.46, anchor="center")
        else:
            self.empty_state.place_forget()

    def layout_toolbar(self, _event=None):
        width = self.app.action_bar._reverse_widget_scaling(self.app.action_bar.winfo_width())
        mode = "wide" if width >= 830 else "stacked"
        if mode == self._toolbar_mode:
            return
        self._toolbar_mode = mode
        self.playback_actions.grid(row=0, column=0, sticky="w")
        self.export_actions.grid(row=0 if mode == "wide" else 1, column=1 if mode == "wide" else 0,
                                 sticky="e" if mode == "wide" else "w",
                                 padx=(12, 0) if mode == "wide" else 0, pady=0 if mode == "wide" else (8, 0))

    def build_voice_controls(self, parent):
        app = self.app
        self.voice_controls = self.themed(ctk.CTkFrame, parent, fg_color=CONTROL, corner_radius=15,
                                           border_width=1, border_color=BORDER)
        self.voice_controls.grid_columnconfigure(0, weight=1)
        voice = self.themed(ctk.CTkFrame, self.voice_controls, fg_color="transparent")
        voice.grid(row=0, column=0, sticky="ew", padx=(12, 14), pady=9)
        voice_header = self.themed(ctk.CTkFrame, voice, fg_color="transparent")
        voice_header.pack(fill="x", pady=(0, 3))
        self.label(voice_header, "声音", 11, color=MUTED, height=17).pack(side="left")
        app.preview_voice_button = self.button(voice_header, "试听", app.preview_voice, role="quiet", height=20, width=36)
        app.preview_voice_button.pack(side="right")
        self.preview_voice_tooltip = Tooltip(app.preview_voice_button, "使用当前选择的音色试听一段中文。")
        app.voice_menu = self.themed(ctk.CTkOptionMenu, voice, variable=app.voice, values=list(VOICES), width=184, height=30, corner_radius=10,
            fg_color=CONTROL, button_color=CONTROL_BUTTON, button_hover_color=CONTROL_HOVER, text_color=INK,
            text_color_disabled=DISABLED, dropdown_fg_color=PANEL, dropdown_text_color=INK, dropdown_hover_color=SELECTED,
            font=self.font(11), dropdown_font=self.font(12), command=lambda _: app.defer_save())
        app.voice_menu.pack(fill="x")
        for column, (title, variable, value, minimum, maximum, steps, attribute) in enumerate([
            ("语速", app.speed, app.speed_text, .75, 1.5, 15, "speed_slider"),
            ("音量", app.volume, app.volume_text, 0, 1.5, 150, "volume_slider")], 1):
            group = self.themed(ctk.CTkFrame, self.voice_controls, fg_color="transparent", width=140 if column == 1 else 124)
            group.grid(row=0, column=column, sticky="ew", padx=(0, 14) if column == 1 else (0, 12), pady=9)
            row = self.themed(ctk.CTkFrame, group, fg_color="transparent")
            row.pack(fill="x", pady=(0, 6))
            self.label(row, title, 11, color=MUTED).pack(side="left")
            if column == 1:
                self.reset_speed_button = self.button(row, "复位", app.reset_speed, role="quiet", height=20, width=32)
                self.reset_speed_button.pack(side="right", padx=(4, 0))
                self.speed_tooltip = Tooltip(self.reset_speed_button, "恢复标准语速（1.00×）。")
            self.label(row, textvariable=value, size=11, bold=True, color=ACCENT).pack(side="right")
            slider = self.themed(ctk.CTkSlider, group, width=140 if column == 1 else 124, height=20, from_=minimum, to=maximum, number_of_steps=steps, variable=variable,
                fg_color=TRACK, progress_color=ACCENT, button_color=ACCENT, button_hover_color=HOVER,
                command=lambda _: app.playback_changed())
            slider.pack(fill="x", pady=(1, 3))
            setattr(app, attribute, slider)
        self.volume_tooltip = Tooltip(app.volume_slider,
            "音量 0–150%，朗读和导出后续片段即时生效。\n100% 为原始音量，150% 最高约 +9 dB，并柔和限制高峰。\n导出中调整不会重写之前片段；整份音量一致请在导出前设定。\n声音本来很大时可调低，增益不保证完全无失真。")
        self.voice_tooltip = Tooltip(app.voice_menu, "声音与语速在下次朗读生效；音量可即时调整。")

    def build_hotkeys(self, parent):
        app = self.app
        card = self.card(parent)
        card.grid(row=0, column=0, sticky="new")
        card.grid_columnconfigure(1, weight=1)
        self.label(card, "为常用操作指定快捷键", 14, True).grid(row=0, column=0, columnspan=3, sticky="w", padx=20, pady=(14, 6))
        self.label(card, "例如 F4、Ctrl+Alt+R；留空即可禁用。", 12, color=MUTED).grid(row=1, column=0, columnspan=3, sticky="w", padx=20, pady=(0, 12))
        app.key_entries = {}
        for row, (action, title) in enumerate(ACTION_NAMES.items(), 2):
            self.label(card, title, width=115).grid(row=row, column=0, sticky="w", padx=(20, 14), pady=5)
            entry = self.themed(ctk.CTkEntry, card, height=36, font=self.font(), fg_color=FIELD, border_color=BORDER, corner_radius=10,
                                 text_color=INK, placeholder_text_color=DISABLED)
            entry.insert(0, app.preferences.hotkeys[action])
            entry.grid(row=row, column=1, sticky="ew", pady=5)
            self.button(card, "不设置", lambda e=entry: e.delete(0, "end"), "quiet", width=76, height=34).grid(row=row, column=2, padx=(10, 16), pady=5)
            app.key_entries[action] = entry
        app.key_status = self.label(card, "", 11, color=MUTED, wraplength=480)
        app.key_status.grid(row=5, column=0, columnspan=3, sticky="w", padx=20, pady=(5, 5))
        actions = self.themed(ctk.CTkFrame, card, fg_color="transparent")
        actions.grid(row=6, column=0, columnspan=3, sticky="ew", padx=20, pady=(4, 14))
        app.key_save = self.button(actions, "保存快捷键", app.apply_hotkeys, "primary", width=124)
        app.key_save.pack(side="left")
        self.button(actions, "填入默认值", app.default_keys, "quiet", width=124).pack(side="left", padx=10)
        app.priority_checkbox = self.themed(ctk.CTkCheckBox, actions, text="优先接管已占用快捷键", variable=app.priority_hotkeys,
            checkbox_width=18, checkbox_height=18, width=178, height=28, font=self.font(11),
            fg_color=PRIMARY_FILL, hover_color=PRIMARY_HOVER, border_color=MUTED,
            text_color=INK, checkmark_color="#FFFFFF")
        app.priority_checkbox.pack(side="right", padx=(8, 0))
        self.priority_tooltip = Tooltip(app.priority_checkbox,
            "勾选后点击保存，即可优先处理设定的快捷键。\n其他程序将收不到这些组合；未设置的按键照常使用。\n系统保护界面、权限差异及其他拦截工具可能影响接管。")
        self.label(parent, "优先接管会屏蔽其他程序的同一组合；关闭后恢复普通注册方式。", 11,
                   color=MUTED, wraplength=560, justify="left").grid(row=1, column=0, sticky="nw", pady=14)

    def build_settings(self, parent):
        app = self.app
        parent.grid_rowconfigure(0, weight=1)
        panel = self.themed(ctk.CTkScrollableFrame, parent, fg_color="transparent", corner_radius=0,
                                      scrollbar_button_color=SCROLLBAR, scrollbar_button_hover_color=SCROLLBAR_HOVER)
        panel.grid(row=0, column=0, sticky="nsew")
        panel.grid_columnconfigure(0, weight=1)
        self.settings_panel = panel
        appearance = self.card(panel)
        appearance.grid(row=0, column=0, sticky="ew", pady=(0, 14))
        appearance.grid_columnconfigure(0, weight=1)
        self.label(appearance, "外观主题", 14, True).grid(row=0, column=0, sticky="w", padx=18, pady=(15, 3))
        self.label(appearance, "每套配色均支持明暗，跟随系统会自动切换。", 11, color=MUTED).grid(
            row=1, column=0, sticky="w", padx=18, pady=(0, 15))
        app.theme_menu = self.themed(ctk.CTkOptionMenu, appearance, variable=app.theme,
            values=["白天", "夜晚", "跟随系统"], command=app.change_theme, width=132, height=32, corner_radius=10,
            fg_color=CONTROL, button_color=CONTROL_BUTTON, button_hover_color=CONTROL_HOVER,
            text_color=INK, text_color_disabled=DISABLED, dropdown_fg_color=PANEL,
            dropdown_text_color=INK, dropdown_hover_color=SELECTED,
            font=self.font(12), dropdown_font=self.font(12))
        app.theme_menu.grid(row=0, column=1, rowspan=2, sticky="e", padx=18, pady=14)
        self.label(appearance, "主题配色", 12).grid(row=2, column=0, sticky="w", padx=18, pady=(0, 15))
        app.palette_menu = self.themed(ctk.CTkOptionMenu, appearance, variable=app.color_theme,
            values=list(PALETTE_CHOICES), command=app.change_palette, width=132, height=32, corner_radius=10,
            fg_color=CONTROL, button_color=CONTROL_BUTTON, button_hover_color=CONTROL_HOVER,
            text_color=INK, text_color_disabled=DISABLED, dropdown_fg_color=PANEL,
            dropdown_text_color=INK, dropdown_hover_color=SELECTED,
            font=self.font(12), dropdown_font=self.font(12))
        app.palette_menu.grid(row=2, column=1, sticky="e", padx=18, pady=(0, 15))
        model_card = self.card(panel)
        model_card.grid(row=1, column=0, sticky="ew", pady=(0, 14))
        self.label(model_card, "模型管理 · Audio8 本地语音", 14, True).pack(anchor="w", padx=18, pady=(16, 4))
        self.label(model_card, f"目标模型：{MODEL_DISPLAY_NAME} · 约 1.33 GiB（44.1 kHz 离线合成）",
                   11, color=MUTED, wraplength=520, justify="left").pack(anchor="w", padx=18, pady=(0, 4))
        self.label(model_card, textvariable=app.model_mgmt_status, size=12, bold=True, color=INK,
                   wraplength=520, justify="left").pack(anchor="w", padx=18, pady=(2, 2))
        self.label(model_card, textvariable=app.gpu_status, size=11, color=MUTED,
                   wraplength=520, justify="left").pack(anchor="w", padx=18, pady=(0, 8))
        backend_row = self.themed(ctk.CTkFrame, model_card, fg_color="transparent")
        backend_row.pack(fill="x", padx=18, pady=(0, 10))
        self.label(backend_row, "推理计算后端", 12).pack(side="left")
        app.backend_menu = self.themed(ctk.CTkOptionMenu, backend_row, variable=app.compute_backend,
            values=["NVIDIA CUDA（推荐）", "CPU"], command=app.change_compute_backend, width=172, height=30,
            corner_radius=10, fg_color=CONTROL, button_color=CONTROL_BUTTON, button_hover_color=CONTROL_HOVER,
            text_color=INK, text_color_disabled=DISABLED, dropdown_fg_color=PANEL,
            dropdown_text_color=INK, dropdown_hover_color=SELECTED,
            font=self.font(11), dropdown_font=self.font(12))
        app.backend_menu.pack(side="right")
        app.prepare_progress = self.themed(ctk.CTkProgressBar, model_card, height=6, fg_color=TRACK, progress_color=ACCENT)
        app.prepare_progress.set(0)
        app.prepare_progress.pack(fill="x", padx=18, pady=(0, 6))
        self.label(model_card, textvariable=app.prepare_detail, size=11, color=MUTED,
                   wraplength=520, justify="left").pack(anchor="w", padx=18, pady=(0, 10))
        mgmt_row1 = self.themed(ctk.CTkFrame, model_card, fg_color="transparent")
        mgmt_row1.pack(anchor="w", padx=18, pady=(0, 8))
        app.prepare_button = self.button(mgmt_row1, "一键准备模型", app.start_prepare_model, role="primary", width=132, height=34)
        app.prepare_button.pack(side="left")
        app.prepare_pause_button = self.button(mgmt_row1, "暂停下载", app.pause_prepare_model, width=100, height=34)
        app.prepare_pause_button.pack(side="left", padx=(8, 0))
        app.prepare_pause_button.configure(state="disabled")
        app.refresh_model_button = self.button(mgmt_row1, "重新检测", app.refresh_model_status, role="quiet", width=88, height=34)
        app.refresh_model_button.pack(side="left", padx=(8, 0))
        mgmt_row2 = self.themed(ctk.CTkFrame, model_card, fg_color="transparent")
        mgmt_row2.pack(anchor="w", padx=18, pady=(0, 16))
        app.unload_model_button = self.button(mgmt_row2, "卸载显存（释放资源）", app.unload_model, width=164, height=34)
        app.unload_model_button.pack(side="left")
        app.delete_model_button = self.button(mgmt_row2, "删除模型文件", app.delete_model_files_action, role="quiet", width=116, height=34)
        app.delete_model_button.pack(side="left", padx=(8, 0))
        symbols = self.card(panel)
        symbols.grid(row=2, column=0, sticky="ew", pady=(0, 14))
        self.label(symbols, "符号屏蔽", 14, True).pack(anchor="w", padx=18, pady=(16, 8))
        app.symbol_filter_switch = self.themed(ctk.CTkSwitch, symbols, text="忽略指定符号",
            command=app.save_symbol_filter, fg_color=TRACK, progress_color=PRIMARY_FILL,
            text_color=INK, font=self.font())
        app.symbol_filter_switch.pack(anchor="w", padx=18, pady=(0, 10))
        if app.preferences.symbol_filter_enabled:
            app.symbol_filter_switch.select()
        self.label(symbols, "每个非空白字符单独屏蔽，无需逗号分隔。例如：*#_~\n空格和换行仅用于分隔；请勿填写说明文字。原文保持不变。",
                   11, color=MUTED, justify="left", wraplength=520).pack(anchor="w", padx=18, pady=(0, 10))
        app.symbol_filter_box = self.themed(ctk.CTkTextbox, symbols, height=68,
            fg_color=FIELD, text_color=INK, border_width=1, border_color=BORDER,
            font=self.font(), wrap="word", corner_radius=12)
        app.symbol_filter_box.pack(fill="x", padx=18)
        app.symbol_filter_box.insert("1.0", app.preferences.ignored_symbols)
        self.button(symbols, "保存屏蔽符号", app.save_symbol_filter, width=130, height=34).pack(anchor="w", padx=18, pady=13)
        general = self.card(panel)
        general.grid(row=3, column=0, sticky="ew", pady=(0, 14))
        self.label(general, "保存与启动", 14, True).pack(anchor="w", padx=18, pady=(16, 12))
        self.label(general, "MP3 默认保存目录", 12).pack(anchor="w", padx=18, pady=(0, 6))
        row = self.themed(ctk.CTkFrame, general, fg_color="transparent")
        row.pack(fill="x", padx=18, pady=(0, 16))
        self.themed(ctk.CTkEntry, row, textvariable=app.export_directory, state="readonly", height=36, font=self.font(12),
                     fg_color=FIELD, border_color=BORDER, text_color=INK, corner_radius=10,
                     placeholder_text_color=DISABLED).pack(side="left", fill="x", expand=True)
        self.button(row, "选择目录", app.choose_directory, width=100, height=36).pack(side="right", padx=(10, 0))
        self.themed(ctk.CTkSwitch, general, text="开机启动后进入托盘", variable=app.startup_enabled,
                      command=app.change_startup, fg_color=TRACK, progress_color=PRIMARY_FILL,
                      button_color=("#FFFFFF", "#ECECF4"), button_hover_color=("#F5F5FB", "#FFFFFF"),
                      text_color=INK, text_color_disabled=DISABLED, font=self.font()).pack(anchor="w", padx=18, pady=(0, 17))
        app.close_to_tray_switch = self.themed(ctk.CTkSwitch,
            general, text="点击关闭按钮后进入系统托盘", variable=app.close_to_tray,
            command=app.change_close_to_tray, fg_color=TRACK, progress_color=PRIMARY_FILL,
            button_color=("#FFFFFF", "#ECECF4"), button_hover_color=("#F5F5FB", "#FFFFFF"),
            text_color=INK, text_color_disabled=DISABLED, font=self.font())
        app.close_to_tray_switch.pack(anchor="w", padx=18, pady=(0, 7))
        self.label(general, "开启后在后台继续运行；关闭此项后，点击 × 将退出程序、停止任务并清空窗口文字。",
                   11, color=MUTED, justify="left", wraplength=520).pack(anchor="w", padx=18, pady=(0, 17))
        privacy = self.card(panel)
        privacy.grid(row=4, column=0, sticky="ew", pady=(0, 5))
        self.label(privacy, "隐私与设置文件", 14, True).pack(anchor="w", padx=18, pady=(16, 8))
        self.label(privacy, "正文仅在内存中保留，手动清空或退出时删除。\n不保存正文、朗读历史或使用统计到磁盘。\nWindows 剪贴板历史及其他软件记录不在清理范围内。",
                   11, color=MUTED, justify="left", wraplength=520).pack(anchor="w", padx=18, pady=(0, 12))
        self.button(privacy, "打开设置文件夹", app.open_settings_folder, width=150, height=34).pack(anchor="w", padx=18, pady=(0, 16))
        recovery = self.card(panel)
        recovery.grid(row=5, column=0, sticky="ew", pady=(10, 5))
        self.label(recovery, "恢复与诊断", 14, True).pack(anchor="w", padx=18, pady=(16, 8))
        app.model_switch = self.themed(ctk.CTkSwitch, recovery, text="启用语音模型",
            command=app.change_model_enabled, fg_color=TRACK, progress_color=PRIMARY_FILL,
            text_color=INK, font=self.font())
        app.model_switch.pack(anchor="w", padx=18, pady=(0, 8))
        if app.preferences.model_enabled:
            app.model_switch.select()
        self.label(recovery, "关闭后释放模型显存，下次启动沿用此设置。", 11,
                   color=MUTED).pack(anchor="w", padx=18, pady=(0, 10))
        self.label(recovery, "声音异常时可重新加载模型；请先停止当前任务。\n默认播放设备切换后自动重新连接，无设备时仍可导出 MP3。",
                   11, color=MUTED, justify="left", wraplength=520).pack(anchor="w", padx=18, pady=(0, 10))
        self.label(recovery, textvariable=app.diagnostic_text, size=11, color=MUTED,
                   justify="left", wraplength=520).pack(anchor="w", padx=18, pady=(0, 12))
        actions = self.themed(ctk.CTkFrame, recovery, fg_color="transparent")
        actions.pack(anchor="w", padx=18, pady=(0, 16))
        app.recovery_button = self.button(actions, "重新加载声音", app.reload_model, width=125, height=34)
        app.recovery_button.pack(side="left")
        app.diagnostic_button = self.button(actions, "复制诊断摘要", app.copy_diagnostics, width=125, height=34)
        app.diagnostic_button.pack(side="left", padx=(10, 0))

        about = self.card(panel)
        about.grid(row=6, column=0, sticky="ew", pady=(10, 5))
        self.label(about, f"关于 · {APP_NAME} v{VERSION}", 14, True).pack(anchor="w", padx=18, pady=(16, 8))
        self.label(about, f"{APP_SLOGAN} Windows 离线语音朗读客户端（Audio8 TTS + audio.cpp），支持全局划词朗读与 MP3 导出。",
                   11, color=MUTED, wraplength=520, justify="left").pack(anchor="w", padx=18, pady=(0, 10))
        app.about_link = self.button(about, "原项目仓库参考", lambda: webbrowser.open(
            "https://github.com/EllisMorrow/jianvox-offline-tts"), width=155, height=34
        )
        app.about_link.pack(anchor="w", padx=18, pady=(0, 16))
