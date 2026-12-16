"""Small Windows-only boundary: hotkeys, tray, single instance, clipboard."""
import ctypes as C
from ctypes import wintypes as W
import threading
import time
import queue
from hotkeys import DEFAULT_HOTKEYS, ACTION_NAMES, parse_hotkey, validate_bindings
from priority_hotkeys import PriorityHotkeys
from version import APP_NAME
from selection_uia import get_selected_text, SelectionUnavailable, SelectionCancelled

U = C.WinDLL("user32", use_last_error=True)
K = C.WinDLL("kernel32", use_last_error=True)
S = C.WinDLL("shell32", use_last_error=True)
LRESULT = C.c_ssize_t
WNDPROC = C.WINFUNCTYPE(LRESULT, W.HWND, W.UINT, W.WPARAM, W.LPARAM)


class WNDCLASS(C.Structure):
    _fields_ = [("style", W.UINT), ("lpfnWndProc", WNDPROC), ("cbClsExtra", C.c_int),
                ("cbWndExtra", C.c_int), ("hInstance", W.HINSTANCE), ("hIcon", W.HICON),
                ("hCursor", W.HANDLE), ("hbrBackground", W.HBRUSH),
                ("lpszMenuName", W.LPCWSTR), ("lpszClassName", W.LPCWSTR)]


class GUID(C.Structure):
    _fields_ = [("Data1", W.DWORD), ("Data2", W.WORD), ("Data3", W.WORD), ("Data4", C.c_byte * 8)]


class NOTIFYICONDATA(C.Structure):
    _fields_ = [("cbSize", W.DWORD), ("hWnd", W.HWND), ("uID", W.UINT), ("uFlags", W.UINT),
                ("uCallbackMessage", W.UINT), ("hIcon", W.HICON), ("szTip", W.WCHAR * 128),
                ("dwState", W.DWORD), ("dwStateMask", W.DWORD), ("szInfo", W.WCHAR * 256),
                ("uVersion", W.UINT), ("szInfoTitle", W.WCHAR * 64), ("dwInfoFlags", W.DWORD),
                ("guidItem", GUID), ("hBalloonIcon", W.HICON)]


class KEYBDINPUT(C.Structure):
    _fields_ = [("wVk", W.WORD), ("wScan", W.WORD), ("dwFlags", W.DWORD),
                ("time", W.DWORD), ("dwExtraInfo", C.c_size_t)]


class MOUSEINPUT(C.Structure):
    _fields_ = [("dx", W.LONG), ("dy", W.LONG), ("mouseData", W.DWORD),
                ("dwFlags", W.DWORD), ("time", W.DWORD), ("dwExtraInfo", C.c_size_t)]


class INPUTUNION(C.Union):
    _fields_ = [("ki", KEYBDINPUT), ("mi", MOUSEINPUT)]


class INPUT(C.Structure):
    _anonymous_ = ("data",)
    _fields_ = [("type", W.DWORD), ("data", INPUTUNION)]


class DROPFILES(C.Structure):
    _fields_ = [("pFiles", W.DWORD), ("pt", W.POINT), ("fNC", W.BOOL), ("fWide", W.BOOL)]


def api(dll, name, result, *args):
    fn = getattr(dll, name)
    fn.restype = result
    fn.argtypes = list(args)
    return fn


api(K, "GetModuleHandleW", W.HMODULE, W.LPCWSTR)
api(K, "CreateMutexW", W.HANDLE, C.c_void_p, W.BOOL, W.LPCWSTR)
api(K, "CloseHandle", W.BOOL, W.HANDLE)
api(K, "GlobalAlloc", W.HGLOBAL, W.UINT, C.c_size_t)
api(K, "GlobalFree", W.HGLOBAL, W.HGLOBAL)
api(K, "GlobalLock", C.c_void_p, W.HGLOBAL)
api(K, "GlobalUnlock", W.BOOL, W.HGLOBAL)
api(U, "RegisterClassW", W.ATOM, C.POINTER(WNDCLASS))
api(U, "CreateWindowExW", W.HWND, W.DWORD, W.LPCWSTR, W.LPCWSTR, W.DWORD,
    C.c_int, C.c_int, C.c_int, C.c_int, W.HWND, W.HMENU, W.HINSTANCE, C.c_void_p)
api(U, "DefWindowProcW", LRESULT, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
api(U, "RegisterHotKey", W.BOOL, W.HWND, C.c_int, W.UINT, W.UINT)
api(U, "UnregisterHotKey", W.BOOL, W.HWND, C.c_int)
api(U, "GetMessageW", W.BOOL, C.POINTER(W.MSG), W.HWND, W.UINT, W.UINT)
api(U, "TranslateMessage", W.BOOL, C.POINTER(W.MSG))
api(U, "DispatchMessageW", LRESULT, C.POINTER(W.MSG))
api(U, "PostMessageW", W.BOOL, W.HWND, W.UINT, W.WPARAM, W.LPARAM)
api(U, "DestroyWindow", W.BOOL, W.HWND)
api(U, "PostQuitMessage", None, C.c_int)
api(U, "FindWindowW", W.HWND, W.LPCWSTR, W.LPCWSTR)
api(U, "LoadIconW", W.HICON, W.HINSTANCE, C.c_void_p)
api(U, "RegisterWindowMessageW", W.UINT, W.LPCWSTR)
api(U, "CreatePopupMenu", W.HMENU)
api(U, "AppendMenuW", W.BOOL, W.HMENU, W.UINT, C.c_size_t, W.LPCWSTR)
api(U, "TrackPopupMenu", W.UINT, W.HMENU, W.UINT, C.c_int, C.c_int, C.c_int, W.HWND, C.c_void_p)
api(U, "DestroyMenu", W.BOOL, W.HMENU)
api(U, "GetCursorPos", W.BOOL, C.POINTER(W.POINT))
api(U, "SetForegroundWindow", W.BOOL, W.HWND)
api(U, "GetForegroundWindow", W.HWND)
api(U, "OpenClipboard", W.BOOL, W.HWND)
api(U, "CloseClipboard", W.BOOL)
api(U, "EmptyClipboard", W.BOOL)
api(U, "GetClipboardData", W.HANDLE, W.UINT)
api(U, "SetClipboardData", W.HANDLE, W.UINT, W.HANDLE)
api(U, "RegisterClipboardFormatW", W.UINT, W.LPCWSTR)
api(U, "GetClipboardSequenceNumber", W.DWORD)
api(U, "IsClipboardFormatAvailable", W.BOOL, W.UINT)
api(U, "GetAsyncKeyState", W.SHORT, C.c_int)
api(U, "SendInput", W.UINT, W.UINT, C.POINTER(INPUT), C.c_int)
api(S, "Shell_NotifyIconW", W.BOOL, W.DWORD, C.POINTER(NOTIFYICONDATA))
api(S, "DragQueryFileW", W.UINT, W.HANDLE, W.UINT, W.LPWSTR, W.UINT)
api(U, "LoadImageW", W.HANDLE, W.HINSTANCE, W.LPCWSTR, W.UINT, C.c_int, C.c_int, W.UINT)
api(U, "DestroyIcon", W.BOOL, W.HICON)

CLASS_NAME = "QwenOfflineReaderLocalWindow_v1"
COPY_SETTLE_SECONDS = .3
COPY_RECOVERY_SECONDS = .35


class CopyCancelled(ValueError):
    pass


class CopyUnavailable(ValueError):
    """A copy/read failure may switch to UIA; cancellation and focus changes may not."""

    def __init__(self, message="无法自动复制选中文字。", *, code="unavailable"):
        super().__init__(message)
        self.code = code


_COPY_FAILURES = {
    "busy": "剪贴板被占用",
    "changed": "剪贴板已被更新",
    "no_text": "没有可朗读的文字",
    "no_new_text": "未复制到新文字",
    "injection": "无法向当前程序发送复制操作",
    "keys_held": "快捷键尚未松开",
    "os_error": "剪贴板访问失败",
    "unavailable": "无法读取选中文字",
}


def _copy_failure(error):
    code = error.code if isinstance(error, CopyUnavailable) else "os_error"
    return _COPY_FAILURES.get(code, _COPY_FAILURES["unavailable"])


def clipboard_text(clear_after=False, *, expected_sequence=None, active=None, with_sequence=False, wait=True):
    deadline = time.monotonic() + .6
    while not U.OpenClipboard(None):
        if active is not None and not active():
            raise CopyCancelled()
        if not wait or time.monotonic() >= deadline:
            raise CopyUnavailable("剪贴板暂时被其他程序占用，请重试。", code="busy")
        time.sleep(.015)
    try:
        if active is not None and not active():
            raise CopyCancelled()
        if expected_sequence is not None and U.GetClipboardSequenceNumber() != expected_sequence:
            raise CopyUnavailable("剪贴板在读取前被其他程序更新，请重新选字。", code="changed")
        if not U.IsClipboardFormatAvailable(13):
            raise CopyUnavailable("剪贴板里没有文字。", code="no_text")
        if active is not None and not active():
            raise CopyCancelled()
        handle = U.GetClipboardData(13)
        pointer = K.GlobalLock(handle) if handle else None
        if not pointer:
            raise C.WinError(C.get_last_error())
        try:
            if active is not None and not active():
                raise CopyCancelled()
            text = C.wstring_at(pointer)
        finally:
            K.GlobalUnlock(handle)
        if active is not None and not active():
            raise CopyCancelled()
        sequence = U.GetClipboardSequenceNumber() if with_sequence else None
        if active is not None and not active():
            raise CopyCancelled()
        if clear_after and not U.EmptyClipboard():
            raise ValueError("未能清空本次剪贴板，请稍后重试。")
        return (text, sequence) if with_sequence else text
    finally:
        U.CloseClipboard()


def clear_clipboard_if_unchanged(sequence):
    """Consume only a snapshot accepted by the reader, never a newer copy."""
    deadline = time.monotonic() + .6
    while not U.OpenClipboard(None):
        if time.monotonic() >= deadline:
            raise ValueError("朗读已接受，但剪贴板被占用，未能自动清空。")
        time.sleep(.015)
    try:
        if U.GetClipboardSequenceNumber() != sequence:
            return False
        if not U.EmptyClipboard():
            raise ValueError("朗读已接受，但未能自动清空剪贴板。")
        return True
    finally:
        U.CloseClipboard()


CF_HDROP = 15
GHND = 0x0042
DROPEFFECT_COPY = 1


def _alloc_global(payload: bytes):
    hmem = K.GlobalAlloc(GHND, len(payload))
    if not hmem:
        raise C.WinError(C.get_last_error())
    ptr = K.GlobalLock(hmem)
    if not ptr:
        K.GlobalFree(hmem)
        raise C.WinError(C.get_last_error())
    try:
        C.memmove(ptr, payload, len(payload))
    finally:
        K.GlobalUnlock(hmem)
    return hmem


def copy_file_to_clipboard(file_path, *, expected_sequence=None, hwnd=None, timeout=0.8):
    """Copy a real file (CF_HDROP + Preferred DropEffect=COPY) to the Windows clipboard.

    Returns True if copied, False if expected_sequence no longer matches (user copied something else).
    Raises FileNotFoundError / CopyUnavailable / OSError on failure without leaking HGLOBAL memory.
    """
    from pathlib import Path as _Path
    resolved = _Path(file_path).resolve()
    if not resolved.is_file():
        raise FileNotFoundError(f"音频文件不存在：{resolved}")

    # Prepare both clipboard payloads BEFORE opening/emptying the clipboard.
    header = DROPFILES()
    header.pFiles = C.sizeof(DROPFILES)
    header.fWide = 1
    path_bytes = (str(resolved) + "\0\0").encode("utf-16-le")
    hdrop_payload = bytes(header) + path_bytes
    effect_payload = bytes(W.DWORD(DROPEFFECT_COPY))
    effect_fmt = U.RegisterClipboardFormatW("Preferred DropEffect")

    hdrop = _alloc_global(hdrop_payload)
    heffect = _alloc_global(effect_payload) if effect_fmt else None

    try:
        owner = W.HWND(hwnd) if hwnd else None
        deadline = time.monotonic() + timeout
        while not U.OpenClipboard(owner):
            if time.monotonic() >= deadline:
                raise CopyUnavailable("剪贴板暂时被其他程序占用，请稍后重试。", code="busy")
            time.sleep(0.015)
        try:
            if expected_sequence is not None and U.GetClipboardSequenceNumber() != expected_sequence:
                return False
            if not U.EmptyClipboard():
                raise C.WinError(C.get_last_error())
            if not U.SetClipboardData(CF_HDROP, hdrop):
                raise C.WinError(C.get_last_error())
            hdrop = None  # Ownership transferred to Windows clipboard
            if effect_fmt and heffect:
                if U.SetClipboardData(effect_fmt, heffect):
                    heffect = None  # Ownership transferred to Windows clipboard
            return True
        finally:
            U.CloseClipboard()
    finally:
        if hdrop:
            K.GlobalFree(hdrop)
        if heffect:
            K.GlobalFree(heffect)


def clipboard_files():
    """Return a list of file paths currently on the Windows clipboard (CF_HDROP), or []."""
    if not U.IsClipboardFormatAvailable(CF_HDROP):
        return []
    deadline = time.monotonic() + 0.3
    while not U.OpenClipboard(None):
        if time.monotonic() >= deadline:
            return []
        time.sleep(0.015)
    try:
        handle = U.GetClipboardData(CF_HDROP)
        if not handle:
            return []
        count = S.DragQueryFileW(handle, 0xFFFFFFFF, None, 0)
        paths = []
        for idx in range(count):
            length = S.DragQueryFileW(handle, idx, None, 0)
            buf = C.create_unicode_buffer(length + 1)
            S.DragQueryFileW(handle, idx, buf, length + 1)
            paths.append(buf.value)
        return paths
    finally:
        U.CloseClipboard()


def copy_selection(hotkey="F4", *, active=None, defer_clear=False):
    # Never read the previous clipboard if the target app did not complete Ctrl+C.
    target = U.GetForegroundWindow()
    if not target:
        raise ValueError("当前窗口无法自动复制，请手动复制后使用“朗读剪贴板”。")
    def guard():
        if active is not None and not active():
            raise CopyCancelled()
        if U.GetForegroundWindow() != target:
            raise ValueError("复制期间切换了窗口，请重新选中文字后朗读。")
        return True
    def settle(seconds):
        until = time.monotonic() + seconds
        while time.monotonic() < until:
            guard()
            time.sleep(.01)
    deadline = time.monotonic() + 1.2
    release_keys = [parse_hotkey(hotkey).vk, 0x10, 0x11, 0x12, 0x5B, 0x5C]
    while any(U.GetAsyncKeyState(key) & 0x8000 for key in release_keys):
        guard()
        if time.monotonic() >= deadline:
            raise ValueError(f"请轻按一下 {hotkey}，并松开组合键。")
        time.sleep(.01)
    # Let mouse selection, key-up and the target application's UI settle first.
    settle(COPY_SETTLE_SECONDS)
    inputs = (INPUT * 4)()
    for item, (vk, flags) in zip(inputs, [(0x11, 0), (0x43, 0), (0x43, 2), (0x11, 2)]):
        item.type = 1
        item.ki = KEYBDINPUT(vk, 0, flags, 0, 0)
    def keys_released():
        return not any(U.GetAsyncKeyState(key) & 0x8000 for key in release_keys)

    def probe_clipboard():
        guard()
        if not U.OpenClipboard(None):
            raise CopyUnavailable("剪贴板暂时被其他程序占用。", code="busy")
        try:
            guard()
        finally:
            U.CloseClipboard()

    def copy_once(*, until=None, probe=True):
        guard()
        if not keys_released():
            raise CopyUnavailable(code="keys_held")
        if probe:
            probe_clipboard()
        # Snapshot only immediately before Ctrl+C, not before the settling delay.
        before = U.GetClipboardSequenceNumber()
        guard()
        if not keys_released():
            raise CopyUnavailable(code="keys_held")
        if until is not None and time.monotonic() >= until:
            raise CopyUnavailable(code="busy")
        if U.SendInput(4, inputs, C.sizeof(INPUT)) != 4:
            raise CopyUnavailable("无法复制当前程序的文字。", code="injection")
        deadline = time.monotonic() + 1.5 if until is None else until
        changed = False
        while time.monotonic() < deadline:
            guard()
            sequence = U.GetClipboardSequenceNumber()
            if sequence != before:
                changed = True
                if U.IsClipboardFormatAvailable(13):
                    result = clipboard_text(clear_after=not defer_clear, expected_sequence=sequence,
                                            active=guard, with_sequence=defer_clear, wait=False)
                    text = result[0] if defer_clear else result
                    if not text.strip():
                        raise CopyUnavailable("本次复制没有可朗读的文字。", code="no_text")
                    guard()
                    return result
            time.sleep(min(.015, max(0, deadline - time.monotonic())))
        if changed:
            raise CopyUnavailable("本次复制没有可朗读的文字。", code="no_text")
        raise CopyUnavailable("未复制到新文字。", code="no_new_text")

    try:
        return copy_once()
    except (CopyUnavailable, OSError) as primary_error:
        guard()
        try:
            text = get_selected_text(target, active=guard)
        except SelectionCancelled:
            raise CopyCancelled() from None
        except SelectionUnavailable as exc:
            guard()
            uia_reason = {
                "timeout": "辅助功能读取超时",
                "too_long": "选中文字超过朗读字数上限",
            }.get(exc.code, "辅助功能无法读取选中文字")
            failure = f"自动复制失败（{_copy_failure(primary_error)}），直接取字也未成功（{uia_reason}）。"
            if (not isinstance(primary_error, CopyUnavailable)
                    or primary_error.code != "busy" or exc.code not in {"unavailable", "timeout"}):
                raise ValueError(failure) from None
            # UIA gets the first chance without another clipboard operation. Only
            # confirmed contention allows one compensation, including its lock wait
            # and fresh-sequence wait in a single short budget. Never recurse to UIA.
            until = time.monotonic() + COPY_RECOVERY_SECONDS
            try:
                while True:
                    guard()
                    if time.monotonic() >= until:
                        raise CopyUnavailable(code="busy")
                    if keys_released():
                        try:
                            probe_clipboard()
                            break
                        except CopyUnavailable as busy:
                            if busy.code != "busy":
                                raise
                    time.sleep(min(.015, max(0, until - time.monotonic())))
                return copy_once(until=until, probe=False)
            except (CopyUnavailable, OSError) as recovery_error:
                guard()
                raise ValueError(failure + f"补偿复制未成功（{_copy_failure(recovery_error)}）。") from None
        guard()
        # UIA never owns a clipboard snapshot; callers must not clear it.
        return (text, None) if defer_clear else text


class Native:
    def __init__(self, events, bindings=None, *, priority=False):
        self.events = events
        self.hwnd = None
        self.registered = set()
        self.bindings = {}
        self.priority = False
        self.priority_hook = None
        self.initial_priority = priority
        self.initial_bindings = validate_bindings(bindings or DEFAULT_HOTKEYS)
        self.commands = queue.Queue()
        self.icon = None
        self.mutex = K.CreateMutexW(None, False, "Local\\QwenOfflineReader_Desktop_1")
        self.existing = C.get_last_error() == 183
        if self.existing:
            hwnd = U.FindWindowW(CLASS_NAME, None)
            if hwnd:
                U.PostMessageW(hwnd, 0x8002, 0, 0)
            K.CloseHandle(self.mutex)
            return
        self.thread = threading.Thread(target=self._run, name="windows-hotkeys", daemon=True)
        self.thread.start()

    def _tray(self, action):
        data = NOTIFYICONDATA()
        data.cbSize = C.sizeof(data)
        data.hWnd = self.hwnd
        data.uID = 1
        data.uFlags = 1 | 2 | 4
        data.uCallbackMessage = 0x8001
        data.hIcon = self.icon or U.LoadIconW(None, C.c_void_p(32516))
        data.szTip = APP_NAME + " · " + " / ".join(self.bindings.values())
        return S.Shell_NotifyIconW(action, C.byref(data))

    def _register(self, bindings):
        failures = []
        for identifier, action in enumerate(DEFAULT_HOTKEYS, 1):
            if action not in bindings or not bindings[action]:
                continue
            key = parse_hotkey(bindings[action])
            if U.RegisterHotKey(self.hwnd, identifier, 0x4000 | key.modifiers, key.vk):
                self.registered.add(identifier)
                self.bindings[action] = key.label
            else:
                failures.append(f"{ACTION_NAMES[action]} {key.label}")
        return failures

    def _unregister(self):
        if self.priority_hook:
            self.priority_hook.close()
            self.priority_hook = None
        for key in self.registered:
            U.UnregisterHotKey(self.hwnd, key)
        self.registered.clear()
        self.bindings = {}
        self.priority = False

    def _activate(self, values, priority):
        if not priority:
            return self._register(values)
        if any(values.values()):
            hook = PriorityHotkeys(self.events, values)
            hook.install()
            self.priority_hook = hook
        self.bindings = {key: value for key, value in values.items() if value}
        self.priority = True
        return []

    def _keys(self, values, priority=None):
        previous = {action: self.bindings.get(action, "") for action in DEFAULT_HOTKEYS}
        previous_priority = self.priority
        priority = previous_priority if priority is None else priority
        try:
            values = validate_bindings(values)
            if not isinstance(priority, bool):
                raise ValueError("快捷键优先接管设置无效。")
        except ValueError as exc:
            self.events.put(("hotkeys", {"success": False, "bindings": previous,
                                         "priority": previous_priority, "error": str(exc)}))
            return
        try:
            self._unregister()
        except OSError:
            self.events.put(("hotkeys", {"success": False, "bindings": previous,
                "priority": previous_priority, "error": "原快捷键接管未能解除，请退出并重新打开程序。"}))
            return
        try:
            failures = self._activate(values, priority)
        except OSError as exc:
            failures = [f"优先接管启动失败（Windows 错误 {exc.winerror}）"]
        error = ""
        if failures:
            self._unregister()
            try:
                restore_failures = self._activate(previous, previous_priority)
            except OSError:
                restore_failures = ["原快捷键接管恢复失败"]
            error = ("、".join(failures) + "。" if priority else
                     "以下快捷键被其他程序占用：" + "、".join(failures) + "。可启用优先接管或更换组合。")
            if restore_failures:
                error += "部分原快捷键也未能恢复，请重新设置。"
        self._tray(1)
        effective = {action: self.bindings.get(action, "") for action in DEFAULT_HOTKEYS}
        self.events.put(("hotkeys", {"success": not failures, "bindings": effective,
                                     "priority": self.priority, "error": error}))

    def retry(self, bindings=None, *, priority=None):
        if self.hwnd:
            self.commands.put((dict(bindings or self.initial_bindings), priority))
            U.PostMessageW(self.hwnd, 0x8003, 0, 0)

    def close(self):
        if self.hwnd:
            U.PostMessageW(self.hwnd, 0x10, 0, 0)

    def _run(self):
        self.explorer = U.RegisterWindowMessageW("TaskbarCreated")
        self.proc = WNDPROC(self._wndproc)
        instance = K.GetModuleHandleW(None)
        wc = WNDCLASS(lpfnWndProc=self.proc, hInstance=instance, lpszClassName=CLASS_NAME)
        if not U.RegisterClassW(C.byref(wc)):
            self.events.put(("error", f"无法注册快捷键窗口：{C.get_last_error()}"))
            return
        self.hwnd = U.CreateWindowExW(0x80, CLASS_NAME, APP_NAME, 0,
                                      0, 0, 0, 0, None, None, instance, None)
        if not self.hwnd:
            self.events.put(("error", f"无法创建快捷键窗口：{C.get_last_error()}"))
            return
        from settings import asset_path
        icon_path = asset_path("app.ico")
        self.icon = U.LoadImageW(None, str(icon_path), 1, 32, 32, 0x10) if icon_path.is_file() else None
        self._keys(self.initial_bindings, self.initial_priority)
        if not self._tray(0):
            self.events.put(("tray_error", None))
        message = W.MSG()
        while U.GetMessageW(C.byref(message), None, 0, 0) > 0:
            U.TranslateMessage(C.byref(message))
            U.DispatchMessageW(C.byref(message))
        self._unregister()
        K.CloseHandle(self.mutex)
        if self.icon:
            U.DestroyIcon(self.icon)

    def _wndproc(self, hwnd, msg, wp, lp):
        if msg == 0x312:
            action = {1: "read_selection", 2: "stop", 3: "pause"}.get(wp)
            if action:
                self.events.put((action, time.perf_counter()))
        elif msg == 0x8002:
            self.events.put(("show", None))
        elif msg == 0x8003:
            try:
                self._keys(*self.commands.get_nowait())
            except queue.Empty:
                pass
        elif msg == 0x8004:
            self.events.put(("exit", None))
        elif msg == self.explorer:
            self._tray(0)
        elif msg == 0x8001:
            if lp == 0x203:
                self.events.put(("show", None))
            elif lp == 0x205:
                menu = U.CreatePopupMenu()
                for number, text in [(1, "显示朗读窗口"), (4, "暂停 / 继续"), (2, "停止朗读"), (3, "退出并释放显存")]:
                    U.AppendMenuW(menu, 0, number, text)
                point = W.POINT()
                U.GetCursorPos(C.byref(point))
                U.SetForegroundWindow(hwnd)
                choice = U.TrackPopupMenu(menu, 0x100 | 2, point.x, point.y, 0, hwnd, None)
                U.DestroyMenu(menu)
                U.PostMessageW(hwnd, 0, 0, 0)
                if choice:
                    self.events.put(({1: "show", 2: "stop", 3: "exit", 4: "pause"}[choice], None))
        elif msg == 0x10:
            self._tray(2)
            self._unregister()
            U.DestroyWindow(hwnd)
        elif msg == 2:
            U.PostQuitMessage(0)
        else:
            return U.DefWindowProcW(hwnd, msg, wp, lp)
        return 0
