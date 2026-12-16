"""Portable paths and validated preferences. No text or clipboard persistence."""
from dataclasses import asdict, dataclass, field
import json
import logging
import os
import sys
from pathlib import Path
from hotkeys import DEFAULT_HOTKEYS, validate_bindings
from ui_themes import PALETTE_LABELS
from symbol_filter import DEFAULT_IGNORED_SYMBOLS
from version import APP_SLUG, MODEL_FILENAME


def _project_root() -> Path:
    if getattr(sys, "frozen", False):
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent.parent


def _resource_root() -> Path:
    if getattr(sys, "frozen", False) and hasattr(sys, "_MEIPASS"):
        return Path(sys._MEIPASS)
    return _project_root()


PROJECT = _project_root()
RESOURCES = _resource_root()
LOCAL = PROJECT / ".local"
_APPDATA = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
USER_SETTINGS = _APPDATA / APP_SLUG
LEGACY_USER_SETTINGS = _APPDATA / "QwenOfflineReader"
DEFAULT_VOICE = "default"
DEFAULT_STYLE = ""

ALL_VOICES = {
    "默认声音 · Audio8 原生": "default",
    "温和女声 · 轻松自然": "zh_casual_gentle",
    "沉稳男声 · 旁白叙述": "zh_narrator_calm",
}
VALID_VOICES = set(ALL_VOICES.values())
VALID_BACKENDS = {"cuda", "cpu"}


def asset_path(*parts: str) -> Path:
    candidate = RESOURCES.joinpath("assets", *parts)
    if candidate.exists():
        return candidate
    return PROJECT.joinpath("assets", *parts)


def write_json(path, value):
    path.parent.mkdir(parents=True, exist_ok=True)
    encoded = json.dumps(value, ensure_ascii=False, indent=2)
    if path.is_file() and path.read_text(encoding="utf-8") == encoded:
        return
    temp = path.with_suffix(path.suffix + ".tmp")
    temp.write_text(encoded, encoding="utf-8")
    os.replace(temp, path)


def resolve_install_path(value, project=PROJECT):
    if not isinstance(value, str) or not value.strip() or "\0" in value:
        raise ValueError("安装路径无效，请重新配置本地安装位置。")
    path = Path(value)
    resolved = (path if path.is_absolute() else Path(project) / path).resolve()
    root = Path(project).resolve()
    if not resolved.is_relative_to(root):
        raise ValueError("安全限制：本地模型与运行组件路径必须在软件目录内。")
    return resolved


def stored_install_path(path, project=PROJECT):
    path, project = Path(path).resolve(), Path(project).resolve()
    return path.relative_to(project).as_posix() if path.is_relative_to(project) else str(path)


def _shared_search_roots() -> list[Path]:
    """Only allow frozen dist/ReadSkiff builds to reuse the parent dev repo's models/runtime."""
    roots = [PROJECT]
    if getattr(sys, "frozen", False):
        if PROJECT.parent.name.lower() == "dist":
            dev_root = PROJECT.parent.parent
            if (dev_root / "main.py").is_file() and (dev_root / "app" / "reader_app.py").is_file():
                roots.append(dev_root)
    return roots


def _is_safe_file(path: Path) -> bool:
    return path.is_file() and not path.is_symlink()


def model_file_path() -> Path:
    install = LOCAL / "install.json"
    if install.exists():
        try:
            data = json.loads(install.read_text(encoding="utf-8-sig"))
            if data.get("model_path"):
                candidate = resolve_install_path(data["model_path"])
                if _is_safe_file(candidate):
                    return candidate
                if candidate.is_dir() and _is_safe_file(candidate / MODEL_FILENAME):
                    return candidate / MODEL_FILENAME
        except (OSError, ValueError, TypeError):
            pass
    for root in _shared_search_roots():
        candidate = root / "models" / "audio8" / MODEL_FILENAME
        if _is_safe_file(candidate):
            return candidate
    return PROJECT / "models" / "audio8" / MODEL_FILENAME


def model_directory() -> Path:
    return model_file_path().parent


def runtime_directory(backend: str = "cuda") -> Path:
    subdir = "audio_cpp_cpu" if backend == "cpu" else "audio_cpp"
    install = LOCAL / "install.json"
    if install.exists() and backend != "cpu":
        try:
            data = json.loads(install.read_text(encoding="utf-8-sig"))
            if data.get("runtime_path"):
                candidate = resolve_install_path(data["runtime_path"])
                if _is_safe_file(candidate / "audiocpp_server.exe"):
                    return candidate
        except (OSError, ValueError, TypeError):
            pass
    for root in _shared_search_roots():
        candidate = root / "runtime" / subdir
        if _is_safe_file(candidate / "audiocpp_server.exe"):
            return candidate
    return PROJECT / "runtime" / subdir


def server_executable(backend: str = "cuda") -> Path:
    exe = runtime_directory(backend) / "audiocpp_server.exe"
    if _is_safe_file(exe):
        return exe
    # If CPU backend is selected on a machine that already has the CUDA runtime, it can run --backend cpu too.
    if backend == "cpu":
        fallback = runtime_directory("cuda") / "audiocpp_server.exe"
        if _is_safe_file(fallback):
            return fallback
    return exe


def voices_directory() -> Path:
    for root in _shared_search_roots():
        candidate = root / "models" / "voices"
        if candidate.is_dir() and not candidate.is_symlink():
            return candidate
    return PROJECT / "models" / "voices"


def available_voices() -> dict[str, str]:
    vdir = voices_directory()
    result = {"默认声音 · Audio8 原生": DEFAULT_VOICE}
    for label, vid in ALL_VOICES.items():
        if vid == DEFAULT_VOICE:
            continue
        if (vdir / f"{vid}.wav").is_file() and (vdir / f"{vid}.txt").is_file():
            result[label] = vid
    return result


VOICES = available_voices()


@dataclass
class Preferences:
    voice: str = DEFAULT_VOICE
    theme: str = "system"
    speed: float = 1.0
    volume: float = 0.85
    hotkeys: dict = field(default_factory=lambda: dict(DEFAULT_HOTKEYS))
    priority_hotkeys: bool = False
    export_directory: str = ""
    chaptered_export: bool = False
    close_to_tray: bool = True
    color_theme: str = "lavender"
    symbol_filter_enabled: bool = False
    ignored_symbols: str = DEFAULT_IGNORED_SYMBOLS
    model_enabled: bool = True
    compute_backend: str = "cuda"

    def validate(self):
        if not isinstance(self.model_enabled, bool):
            raise ValueError("语音模型开关无效。")
        if self.voice not in VALID_VOICES:
            self.voice = DEFAULT_VOICE
        if not isinstance(self.compute_backend, str) or self.compute_backend not in VALID_BACKENDS:
            self.compute_backend = "cuda"
        if not isinstance(self.theme, str) or self.theme not in {"light", "dark", "system"}:
            raise ValueError("请选择有效的界面主题。")
        if not isinstance(self.color_theme, str) or self.color_theme not in PALETTE_LABELS:
            raise ValueError("请选择有效的主题配色。")
        if not isinstance(self.speed, (float, int)) or not .75 <= self.speed <= 1.5:
            raise ValueError("语速范围为 0.75–1.50 倍。")
        if not isinstance(self.volume, (float, int)) or not 0 <= self.volume <= 1.5:
            raise ValueError("音量范围为 0–150%。")
        self.hotkeys = validate_bindings(self.hotkeys)
        if not isinstance(self.priority_hotkeys, bool):
            raise ValueError("快捷键优先接管设置无效。")
        if not isinstance(self.export_directory, str) or "\0" in self.export_directory:
            raise ValueError("保存目录无效。")
        if not isinstance(self.chaptered_export, bool):
            raise ValueError("分章导出设置无效。")
        if not isinstance(self.close_to_tray, bool):
            raise ValueError("关闭窗口后进入托盘设置无效。")
        if not isinstance(self.symbol_filter_enabled, bool):
            raise ValueError("符号屏蔽开关无效。")
        if not isinstance(self.ignored_symbols, str) or len(self.ignored_symbols) > 500:
            raise ValueError("屏蔽符号最多 500 个字符。")
        return self

    @classmethod
    def _from_dict(cls, data: dict, *, migrating_legacy: bool = False):
        if not isinstance(data, dict):
            raise ValueError("Invalid settings object")
        allowed = set(cls.__dataclass_fields__)
        filtered = {k: v for k, v in data.items() if k in allowed}
        if migrating_legacy:
            # Drop legacy Qwen3-TTS specific voice/style values during migration.
            filtered.pop("voice", None)
            filtered.pop("style", None)
        return cls(**filtered).validate()

    @classmethod
    def load(cls, path=None):
        migrate = path is None
        path = path or USER_SETTINGS / "settings.json"
        legacy_appdata = LEGACY_USER_SETTINGS / "settings.json"
        legacy_local = LOCAL / "settings.json"
        try:
            if migrate and not path.exists():
                for candidate in (legacy_appdata, legacy_local):
                    if candidate.is_file():
                        data = json.loads(candidate.read_text(encoding="utf-8"))
                        prefs = cls._from_dict(data, migrating_legacy=True)
                        prefs.save(path)
                        if candidate == legacy_local:
                            try:
                                candidate.unlink()
                            except OSError:
                                pass
                        return prefs
            data = json.loads(path.read_text(encoding="utf-8"))
            return cls._from_dict(data)
        except FileNotFoundError:
            return cls()
        except (OSError, ValueError, TypeError, AttributeError):
            logging.exception("Preferences unavailable; using defaults without overwriting the file")
            return cls()

    def save(self, path=None):
        self.validate()
        write_json(path or USER_SETTINGS / "settings.json", asdict(self))
