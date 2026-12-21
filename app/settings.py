"""Portable paths, unified data root, legacy reuse, and validated preferences."""
from dataclasses import asdict, dataclass, field
import json
import logging
import os
import sys
from pathlib import Path
from hotkeys import DEFAULT_HOTKEYS, validate_bindings
from model_registry import DEFAULT_MODEL_ID, get_model, is_valid_model_id
from ui_themes import PALETTE_LABELS
from symbol_filter import DEFAULT_IGNORED_SYMBOLS, OLD_DEFAULT_IGNORED_SYMBOLS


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
_LOCALAPPDATA = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
_APPDATA = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming"))
DEFAULT_DATA_ROOT = _LOCALAPPDATA / "JianVox"
DATA_ROOT_POINTER = DEFAULT_DATA_ROOT / "data_root.json"
LEGACY_USER_SETTINGS = _APPDATA / "QwenOfflineReader"
DEFAULT_STYLE = "像与朋友交流那样自然地朗读，语速适中，停顿自然，语气温和。"


def asset_path(*parts: str) -> Path:
    candidate = RESOURCES.joinpath("assets", *parts)
    if candidate.exists():
        return candidate
    return PROJECT.joinpath("assets", *parts)


def script_path(*parts: str) -> Path:
    candidate = RESOURCES.joinpath("scripts", *parts)
    if candidate.exists():
        return candidate
    return PROJECT.joinpath("scripts", *parts)


def app_file_path(filename: str) -> Path:
    candidate = RESOURCES.joinpath("app", filename)
    if candidate.exists():
        return candidate
    return Path(__file__).resolve().parent / filename


def get_data_root() -> Path:
    if DATA_ROOT_POINTER.is_file():
        try:
            data = json.loads(DATA_ROOT_POINTER.read_text(encoding="utf-8"))
            val = data.get("data_root")
            if isinstance(val, str) and val.strip() and "\0" not in val:
                return Path(val).resolve()
        except (OSError, ValueError, TypeError):
            pass
    return DEFAULT_DATA_ROOT


def set_data_root(new_root: Path) -> Path:
    resolved = Path(new_root).resolve()
    resolved.mkdir(parents=True, exist_ok=True)
    write_json(DATA_ROOT_POINTER, {"data_root": str(resolved)})
    return resolved


USER_SETTINGS = get_data_root() / "config"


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
    return (path if path.is_absolute() else Path(project) / path).resolve()


def stored_install_path(path, project=PROJECT):
    path, project = Path(path).resolve(), Path(project).resolve()
    return path.relative_to(project).as_posix() if path.is_relative_to(project) else str(path)


def _legacy_search_roots() -> list[Path]:
    roots = [get_data_root(), PROJECT]
    if getattr(sys, "frozen", False) and PROJECT.parent.name.lower() == "dist":
        dev_root = PROJECT.parent.parent
        if (dev_root / "app" / "reader_app.py").is_file():
            roots.append(dev_root)
    return roots


def model_directory(model_id: str | None = None, *, data_root: Path | None = None) -> Path:
    spec = get_model(model_id)
    root = Path(data_root).resolve() if data_root is not None else get_data_root()
    # 1. Unified data root
    unified = root / "models" / spec.dir_name
    if (unified / "config.json").is_file():
        return unified
    if data_root is not None:
        return unified
    # 2. Check install.json in unified config or legacy .local
    for cfg in (root / "config" / "install.json", LOCAL / "install.json"):
        if cfg.is_file():
            try:
                data = json.loads(cfg.read_text(encoding="utf-8-sig"))
                models_map = data.get("models")
                if isinstance(models_map, dict) and models_map.get(spec.model_id):
                    cand = resolve_install_path(models_map[spec.model_id], project=cfg.parent.parent)
                    if (cand / "config.json").is_file():
                        return cand
                if spec.model_id == DEFAULT_MODEL_ID and data.get("model_path"):
                    cand = resolve_install_path(data["model_path"], project=cfg.parent.parent)
                    if (cand / "config.json").is_file():
                        return cand
            except (OSError, ValueError, TypeError):
                pass
    # 3. Auto-reuse existing legacy .downloads model
    for base in _legacy_search_roots():
        for rel in (
            Path("models") / spec.dir_name,
            Path(".downloads") / "模型" / spec.dir_name,
            Path("downloads") / "模型" / spec.dir_name,
        ):
            cand = base / rel
            if (cand / "config.json").is_file():
                return cand
    return unified


def runtime_python() -> Path | None:
    """Locate the private Python 3.12 interpreter containing PyTorch & faster-qwen3-tts."""
    root = get_data_root()
    candidates = [
        root / "runtime" / "environment" / "Scripts" / "python.exe",
        root / ".runtime" / "Scripts" / "python.exe",
    ]
    for cfg in (root / "config" / "install.json", LOCAL / "install.json"):
        if cfg.is_file():
            try:
                data = json.loads(cfg.read_text(encoding="utf-8-sig"))
                if data.get("runtime_python"):
                    candidates.insert(0, resolve_install_path(data["runtime_python"], project=cfg.parent.parent))
            except (OSError, ValueError, TypeError):
                pass
    for base in _legacy_search_roots():
        candidates.append(base / ".runtime" / "Scripts" / "python.exe")
        candidates.append(base / "runtime" / "environment" / "Scripts" / "python.exe")
    for cand in candidates:
        if cand.is_file() and not cand.is_symlink():
            return cand
    return None


@dataclass
class Preferences:
    voice: str = "serena"
    style: str = DEFAULT_STYLE
    theme: str = "system"
    follow_system: bool = True
    manual_appearance: str = "light"
    speed: float = 1.0
    volume: float = 0.85
    hotkeys: dict = field(default_factory=lambda: dict(DEFAULT_HOTKEYS))
    priority_hotkeys: bool = False
    export_directory: str = ""
    chaptered_export: bool = False
    close_to_tray: bool = True
    color_theme: str = "lavender"
    markdown_filter_enabled: bool = True
    builtin_symbols_enabled: bool = True
    symbol_filter_enabled: bool = True
    ignored_symbols: str = DEFAULT_IGNORED_SYMBOLS
    model_enabled: bool = True
    model_id: str = DEFAULT_MODEL_ID
    download_source: str = "cn_aliyun"

    def validate(self):
        if not isinstance(self.model_enabled, bool):
            raise ValueError("语音模型开关无效。")
        if not is_valid_model_id(self.model_id):
            raise ValueError("请选择有效的语音模型。")
        if self.voice not in {"serena", "vivian", "uncle_fu", "dylan", "eric", "ryan", "aiden", "ono_anna", "sohee"}:
            raise ValueError("请选择有效的声音。")
        if not isinstance(self.theme, str) or self.theme not in {"light", "dark", "system"}:
            raise ValueError("请选择有效的界面主题。")
        if not isinstance(self.follow_system, bool):
            self.follow_system = self.theme == "system"
        if not isinstance(self.manual_appearance, str) or self.manual_appearance not in {"light", "dark"}:
            self.manual_appearance = "dark" if self.theme == "dark" else "light"
        if not isinstance(self.color_theme, str) or self.color_theme not in PALETTE_LABELS:
            raise ValueError("请选择有效的主题配色。")
        if not isinstance(self.style, str) or len(self.style) > 500:
            raise ValueError("语气说明最多 500 字。")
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
        if not isinstance(self.markdown_filter_enabled, bool):
            raise ValueError("Markdown 自动净化开关无效。")
        if not isinstance(self.builtin_symbols_enabled, bool):
            raise ValueError("内置常用符号开关无效。")
        if not isinstance(self.symbol_filter_enabled, bool):
            raise ValueError("符号屏蔽开关无效。")
        if not isinstance(self.ignored_symbols, str) or len(self.ignored_symbols) > 500:
            raise ValueError("屏蔽符号最多 500 个字符。")
        if not isinstance(self.download_source, str) or not self.download_source:
            self.download_source = "cn_aliyun"
        return self

    def effective_appearance(self) -> str:
        return "system" if self.follow_system else self.manual_appearance

    @classmethod
    def _from_dict(cls, data: dict):
        if not isinstance(data, dict):
            raise ValueError("Invalid settings object")
        known = set(cls.__dataclass_fields__)
        filtered = {k: v for k, v in data.items() if k in known}
        extra = {k: v for k, v in data.items() if k not in known}
        # Backwards compatibility with v0.9.1 theme-only settings
        if "theme" in filtered and "follow_system" not in filtered:
            filtered["follow_system"] = filtered["theme"] == "system"
            if filtered["theme"] in {"light", "dark"}:
                filtered["manual_appearance"] = filtered["theme"]
        # Backwards compatibility: missing or empty model_id defaults to 1.7B
        if not filtered.get("model_id"):
            filtered["model_id"] = DEFAULT_MODEL_ID
        # Backwards compatibility: upgrade unmodified previous symbol filter defaults
        if filtered.get("ignored_symbols") in OLD_DEFAULT_IGNORED_SYMBOLS:
            filtered["ignored_symbols"] = DEFAULT_IGNORED_SYMBOLS
        prefs = cls(**filtered).validate()
        prefs._extra_fields = extra
        return prefs

    @classmethod
    def load(cls, path=None):
        migrate = path is None
        path = path or (USER_SETTINGS / "settings.json")
        legacy_candidates = (
            LEGACY_USER_SETTINGS / "settings.json",
            LOCAL / "settings.json",
        )
        try:
            if migrate and not path.exists():
                for candidate in legacy_candidates:
                    if candidate.is_file():
                        data = json.loads(candidate.read_text(encoding="utf-8"))
                        prefs = cls._from_dict(data)
                        prefs.save(path)
                        if candidate == LOCAL / "settings.json":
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
        self.theme = self.effective_appearance()
        self.validate()
        target = path or (USER_SETTINGS / "settings.json")
        if target.is_file():
            backup = target.with_name(target.stem + ".v1.bak.json")
            if not backup.exists():
                try:
                    raw = json.loads(target.read_text(encoding="utf-8"))
                    if isinstance(raw, dict) and "model_id" not in raw:
                        write_json(backup, raw)
                except (OSError, ValueError, TypeError):
                    pass
        payload = dict(getattr(self, "_extra_fields", {}) or {})
        payload.update(asdict(self))
        write_json(target, payload)
