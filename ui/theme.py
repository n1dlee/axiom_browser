"""ONCA Midnight colour tokens.

Every colour in the interface comes from ``theme_tokens``.  Themes share one
surface scale and differ in their accent; Graphite Light swaps the whole scale.
See docs/DESIGN_SYSTEM.md for the meaning of each token.
"""

from __future__ import annotations

from PyQt6.QtGui import QColor

FONT_FAMILY = "'Inter', 'Segoe UI'"
FONT_MONO = "'Cascadia Code', 'Consolas', monospace"

_MIDNIGHT = {
    "mode": "dark",
    "bg": "#141620",
    "chrome": "#11131c",
    "toolbar": "#181b26",
    "sidebar": "#151720",
    "surface": "#1b1d29",
    "surface_raised": "#222534",
    "surface_hover": "#282b3b",
    "input": "#12151e",
    "control": "#161923",
    "tab_top": "#262a39",
    "tab_bottom": "#202330",
    "tab_hover": "#1c1f2b",
    "tile_top": "#242838",
    "tile_bottom": "#1b1e2b",
    "hero": "rgba(39,43,62,224)",
    "panel": "rgba(32,35,50,190)",
    "hover": "rgba(255,255,255,12)",
    "border": "#303342",
    "border_strong": "#3b4053",
    "border_soft": "rgba(255,255,255,13)",
    "text_primary": "#e8eaf3",
    "text_secondary": "#b0b4c5",
    "text_muted": "#8a90a3",
    "text_title": "#cdd1e9",
    "switch_off": "#454958",
    "switch_knob": "#b9becd",
    "on_accent": "#12141f",
    "success": "#8fd0b0",
    "warning": "#e0c07a",
    "danger": "#ee8a96",
    "danger_dim": "rgba(238,138,150,36)",
    "window_close": "#c42b3d",
    "launch_base": "#11131d",
    "launch_glow": "#24283f",
    "launch_shade": "#181f31",
}

_LIGHT = {
    "mode": "light",
    "bg": "#f4f5fa",
    "chrome": "#e6e9f2",
    "toolbar": "#f1f3f9",
    "sidebar": "#edeff6",
    "surface": "#ffffff",
    "surface_raised": "#ffffff",
    "surface_hover": "#e9ecf6",
    "input": "#ffffff",
    "control": "#f6f7fb",
    "tab_top": "#ffffff",
    "tab_bottom": "#f1f3f9",
    "tab_hover": "#dde1ee",
    "tile_top": "#ffffff",
    "tile_bottom": "#f3f5fb",
    "hero": "rgba(255,255,255,235)",
    "panel": "rgba(255,255,255,205)",
    "hover": "rgba(23,32,51,16)",
    "border": "#cfd4e2",
    "border_strong": "#b4bbce",
    "border_soft": "rgba(23,32,51,20)",
    "text_primary": "#172033",
    "text_secondary": "#465066",
    "text_muted": "#5f697f",
    "text_title": "#2c3650",
    "switch_off": "#b4bbce",
    "switch_knob": "#ffffff",
    "on_accent": "#ffffff",
    "success": "#1d7a55",
    "warning": "#8a6100",
    "danger": "#b3324a",
    "danger_dim": "rgba(179,50,74,28)",
    "window_close": "#f0a3ae",
    "launch_base": "#eef0f8",
    "launch_glow": "#dfe4f7",
    "launch_shade": "#e6eaf6",
}


def _rgba(color: str, alpha: int) -> str:
    value = QColor(color)
    return f"rgba({value.red()},{value.green()},{value.blue()},{alpha})"


def _accent(color: str, bright: str, base: dict[str, str] = _MIDNIGHT) -> dict[str, str]:
    return {
        **base,
        "accent": color,
        "accent_bright": bright,
        "accent_dim": _rgba(color, 26),
        "accent_glow": _rgba(color, 92),
        "focus": _rgba(color, 178),
    }


_DEFAULT_CHROME_THEME = "Periwinkle"

CHROME_THEMES: dict[str, dict[str, str]] = {
    "Periwinkle": _accent("#a2a9f1", "#b9bfff"),
    "Glacier": _accent("#90bddd", "#acd2ee"),
    "Mint": _accent("#a5c8b8", "#bfddcf"),
    "Silver": _accent("#bbc0cc", "#d3d7e0"),
    "Crimson Red": _accent("#ff6b84", "#ff91a4"),
    "Cherry Pink": _accent("#ff7dbd", "#ff9fce"),
    "Violet Storm": _accent("#bb84f9", "#cda5ff"),
    "Emerald": _accent("#3fdcb3", "#74ebcd"),
    "Solar Orange": _accent("#ffab3d", "#ffc274"),
    "Teal Neon": _accent("#3fc3e0", "#74d7ec"),
    "Graphite Light": _accent("#4a5fc4", "#3b4fb0", _LIGHT),
}

# The accents offered on the new-tab page; Settings lists every theme.
FEATURED_THEMES = ("Periwinkle", "Glacier", "Mint", "Silver")


def theme_tokens(theme_name: str = _DEFAULT_CHROME_THEME) -> dict[str, str]:
    """Return the tokens of a theme, or of the default for unknown names."""
    theme = CHROME_THEMES.get(theme_name, CHROME_THEMES[_DEFAULT_CHROME_THEME])
    return dict(theme)


def token_color(value: str) -> QColor:
    """Parse a token, including the ``rgba()`` form QColor cannot read."""
    if value.startswith("rgba("):
        return QColor(*(int(part) for part in value[5:-1].split(",")))
    return QColor(value)
