"""Only the application's own per-user startup value is managed."""
from pathlib import Path
import subprocess
import sys
import winreg

KEY = r"Software\Microsoft\Windows\CurrentVersion\Run"
NAME = "ReadSkiff"
LEGACY_NAME = "QwenOfflineReader"


def is_enabled():
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY) as key:
            value, _ = winreg.QueryValueEx(key, NAME)
            return bool(value)
    except FileNotFoundError:
        return False


def _startup_command() -> str:
    if getattr(sys, "frozen", False):
        executable = Path(sys.executable).resolve()
        if not executable.is_file():
            raise ValueError("找不到客户端主程序，请重新打开程序后再设置。")
        return subprocess.list2cmdline([str(executable), "--tray"])
    executable = Path(sys.executable).with_name("pythonw.exe")
    app = Path(__file__).resolve().parent / "reader_app.py"
    if not executable.is_file() or not app.is_file():
        raise ValueError("找不到启动文件，请重新打开程序后再设置。")
    return subprocess.list2cmdline([str(executable), str(app), "--tray"])


def set_enabled(enabled):
    if enabled:
        command = _startup_command()
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY) as key:
                existing, _ = winreg.QueryValueEx(key, NAME)
                if existing == command:
                    return
        except FileNotFoundError:
            pass
        with winreg.CreateKey(winreg.HKEY_CURRENT_USER, KEY) as key:
            winreg.SetValueEx(key, NAME, 0, winreg.REG_SZ, command)
        # Clean up legacy startup entry if present
        try:
            with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY, 0, winreg.KEY_SET_VALUE) as key:
                winreg.DeleteValue(key, LEGACY_NAME)
        except FileNotFoundError:
            pass
    else:
        for entry in (NAME, LEGACY_NAME):
            try:
                with winreg.OpenKey(winreg.HKEY_CURRENT_USER, KEY, 0, winreg.KEY_SET_VALUE) as key:
                    winreg.DeleteValue(key, entry)
            except FileNotFoundError:
                pass
