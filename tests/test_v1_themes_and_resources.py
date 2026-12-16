"""Tests for JianVox v1.0.0: 14 classic palettes (28 modes), 6 source profiles, and resource reuse."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
if str(ROOT / "app") not in sys.path:
    sys.path.insert(0, str(ROOT / "app"))

import resource_manager
import settings
import ui_themes


def _luminance(hex_color: str) -> float:
    h = hex_color.lstrip("#")
    rgb = [int(h[i:i+2], 16) / 255.0 for i in (0, 2, 4)]
    lin = [c / 12.92 if c <= 0.03928 else ((c + 0.055) / 1.055) ** 2.4 for c in rgb]
    return 0.2126 * lin[0] + 0.7152 * lin[1] + 0.0722 * lin[2]


def _contrast(c1: str, c2: str) -> float:
    l1, l2 = _luminance(c1), _luminance(c2)
    hi, lo = max(l1, l2), min(l1, l2)
    return (hi + 0.05) / (lo + 0.05)


def test_14_classic_palettes_contrast():
    assert len(ui_themes.PALETTES) == 14
    assert len(ui_themes.PALETTE_LABELS) == 14
    for name, pal in ui_themes.PALETTES.items():
        for mode in (0, 1):
            assert _contrast(pal["INK"][mode], pal["BG"][mode]) >= 4.5, f"{name} mode={mode} INK/BG"
            assert _contrast(pal["INK"][mode], pal["PANEL"][mode]) >= 4.5, f"{name} mode={mode} INK/PANEL"
            assert _contrast(pal["MUTED"][mode], pal["BG"][mode]) >= 4.0, f"{name} mode={mode} MUTED/BG"


def test_six_download_source_profiles():
    assert len(resource_manager.SOURCE_PROFILES) == 6
    official = [k for k in resource_manager.SOURCE_PROFILES if k.startswith("official_")]
    cn = [k for k in resource_manager.SOURCE_PROFILES if k.startswith("cn_")]
    assert len(official) == 3
    assert len(cn) == 3


def test_preferences_theme_backward_compat():
    p = settings.Preferences._from_dict({"theme": "dark", "color_theme": "ocean"})
    assert p.follow_system is False
    assert p.manual_appearance == "dark"
    assert p.effective_appearance() == "dark"


def test_worker_entry_is_self_contained():
    """Guard against PyInstaller _internal/app/worker_entry.py importing local app modules."""
    import ast
    src = (ROOT / "app" / "worker_entry.py").read_text(encoding="utf-8")
    tree = ast.parse(src)
    forbidden = {"model_worker", "privacy", "settings", "reader_core", "reader_app", "reader_ui"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                assert alias.name.split(".")[0] not in forbidden, f"Forbidden import in worker_entry: {alias.name}"
        elif isinstance(node, ast.ImportFrom) and node.module:
            assert node.module.split(".")[0] not in forbidden, f"Forbidden import in worker_entry: {node.module}"

