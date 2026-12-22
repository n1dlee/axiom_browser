# ONCA Design System — graphite browser shell with restrained oxblood detail
# Semantic values follow docs/DESIGN_SYSTEM.md. Legacy names remain as aliases
# while existing components migrate away from raw visual-role names.

# ---------------------------------------------------------------------------
# Color tokens — OLED-optimised, high contrast
# ---------------------------------------------------------------------------

COLOR_CANVAS          = "#0C0C0E"
COLOR_SURFACE         = "#121214"
COLOR_SURFACE_RAISED  = "#19191C"
COLOR_SURFACE_HOVER   = "#222226"
COLOR_SURFACE_ACTIVE  = "#29171A"
COLOR_BORDER          = "#303035"
COLOR_BORDER_SUBTLE   = "#242428"
COLOR_TEXT_PRIMARY    = "#F4F1EE"
COLOR_TEXT_SECONDARY  = "#B8B3AF"
COLOR_TEXT_MUTED      = "#85807D"
COLOR_ACCENT          = "#8F2029"
COLOR_ACCENT_HOVER    = "#B53A43"
COLOR_SUCCESS         = "#43C59E"
COLOR_WARNING         = "#D5B16B"
COLOR_DANGER          = "#E0636C"
COLOR_DANGER_SUBTLE   = "rgba(224,99,108,0.18)"

BG              = COLOR_CANVAS
SURFACE_0       = COLOR_SURFACE
SURFACE_1       = COLOR_SURFACE
SURFACE_2       = COLOR_SURFACE_RAISED
SURFACE_3       = COLOR_SURFACE_HOVER
SURFACE_ACTIVE  = COLOR_SURFACE_ACTIVE
SURFACE_GLASS   = "rgba(18,18,20,0.94)"

BORDER_FAINT    = COLOR_BORDER_SUBTLE
BORDER_MED      = COLOR_BORDER
BORDER_STRONG   = "#4A4546"
SEPARATOR       = COLOR_BORDER_SUBTLE

TEXT_PRIMARY    = COLOR_TEXT_PRIMARY
TEXT_SECONDARY  = COLOR_TEXT_SECONDARY
TEXT_TERTIARY   = COLOR_TEXT_MUTED

ACCENT          = COLOR_ACCENT
ACCENT_BRIGHT   = COLOR_ACCENT_HOVER
ACCENT_DIM      = "rgba(143,32,41,0.16)"
ACCENT_GLOW     = "rgba(143,32,41,0.28)"

# Kept for compatibility with components that previously used a second accent.
CYAN            = COLOR_ACCENT
CYAN_DIM        = ACCENT_DIM
CYAN_GLOW       = ACCENT_GLOW

SUCCESS         = COLOR_SUCCESS
DANGER          = COLOR_DANGER
DANGER_DIM      = COLOR_DANGER_SUBTLE
WARNING         = COLOR_WARNING

# ---------------------------------------------------------------------------
# Typography
# ---------------------------------------------------------------------------

FONT_FAMILY = "'Segoe UI'"
FONT_MONO   = "'Cascadia Code', 'Consolas', monospace"


# ---------------------------------------------------------------------------
# Chrome colour themes — change the accent highlights of the browser shell
# ---------------------------------------------------------------------------

CHROME_THEMES: dict[str, dict[str, str]] = {
    "ONCA Oxblood": {
        "accent":        COLOR_ACCENT,
        "accent_bright": COLOR_ACCENT_HOVER,
        "accent_dim":    ACCENT_DIM,
        "accent_glow":   ACCENT_GLOW,
        "cyan":          COLOR_ACCENT_HOVER,
        "cyan_dim":      "rgba(181,58,67,0.14)",
        "cyan_glow":     "rgba(181,58,67,0.24)",
    },
    "Indigo Blue": {
        "accent":        "#7C9CFF",
        "accent_bright": "#91ACFF",
        "accent_dim":    "rgba(124,156,255,0.14)",
        "accent_glow":   "rgba(124,156,255,0.24)",
        "cyan":          "#7C9CFF",
        "cyan_dim":      "rgba(124,156,255,0.14)",
        "cyan_glow":     "rgba(124,156,255,0.24)",
    },
    "Crimson Red": {
        "accent":        "#FF4466",
        "accent_bright": "#FF7799",
        "accent_dim":    "rgba(255,68,102,0.12)",
        "accent_glow":   "rgba(255,68,102,0.24)",
        "cyan":          "#FF8040",
        "cyan_dim":      "rgba(255,128,64,0.10)",
        "cyan_glow":     "rgba(255,128,64,0.22)",
    },
    "Cherry Pink": {
        "accent":        "#FF55AA",
        "accent_bright": "#FF88CC",
        "accent_dim":    "rgba(255,85,170,0.12)",
        "accent_glow":   "rgba(255,85,170,0.24)",
        "cyan":          "#FF99DD",
        "cyan_dim":      "rgba(255,153,221,0.10)",
        "cyan_glow":     "rgba(255,153,221,0.22)",
    },
    "Violet Storm": {
        "accent":        "#A855F7",
        "accent_bright": "#C480FF",
        "accent_dim":    "rgba(168,85,247,0.12)",
        "accent_glow":   "rgba(168,85,247,0.24)",
        "cyan":          "#DA70FF",
        "cyan_dim":      "rgba(218,112,255,0.10)",
        "cyan_glow":     "rgba(218,112,255,0.22)",
    },
    "Emerald": {
        "accent":        "#10D9A8",
        "accent_bright": "#4FEFCC",
        "accent_dim":    "rgba(16,217,168,0.12)",
        "accent_glow":   "rgba(16,217,168,0.24)",
        "cyan":          "#00FFC8",
        "cyan_dim":      "rgba(0,255,200,0.10)",
        "cyan_glow":     "rgba(0,255,200,0.22)",
    },
    "Solar Orange": {
        "accent":        "#FF9500",
        "accent_bright": "#FFB84D",
        "accent_dim":    "rgba(255,149,0,0.12)",
        "accent_glow":   "rgba(255,149,0,0.24)",
        "cyan":          "#FFD700",
        "cyan_dim":      "rgba(255,215,0,0.10)",
        "cyan_glow":     "rgba(255,215,0,0.22)",
    },
    "Teal Neon": {
        "accent":        "#00B4D8",
        "accent_bright": "#48CAE4",
        "accent_dim":    "rgba(0,180,216,0.12)",
        "accent_glow":   "rgba(0,180,216,0.24)",
        "cyan":          "#00FFCC",
        "cyan_dim":      "rgba(0,255,204,0.10)",
        "cyan_glow":     "rgba(0,255,204,0.22)",
    },
    "Graphite Light": {
        "mode":          "light",
        "accent":        "#496FC7",
        "accent_bright": "#365EBA",
        "accent_dim":    "rgba(73,111,199,0.14)",
        "accent_glow":   "rgba(73,111,199,0.22)",
        "cyan":          "#287F77",
        "cyan_dim":      "rgba(40,127,119,0.12)",
        "cyan_glow":     "rgba(40,127,119,0.20)",
    },
}

_DEFAULT_CHROME_THEME = "ONCA Oxblood"


_DARK_BASE = {
    "bg": BG,
    "surface_0": SURFACE_0,
    "surface_1": SURFACE_1,
    "surface_2": SURFACE_2,
    "surface_3": SURFACE_3,
    "surface_active": SURFACE_ACTIVE,
    "surface_glass": SURFACE_GLASS,
    "border_faint": BORDER_FAINT,
    "border_med": BORDER_MED,
    "border_strong": BORDER_STRONG,
    "separator": SEPARATOR,
    "text_primary": TEXT_PRIMARY,
    "text_secondary": TEXT_SECONDARY,
    "text_tertiary": TEXT_TERTIARY,
    "danger_dim": DANGER_DIM,
    "brand_line": "#7A1820",
    "brand_line_soft": "#4D1117",
}

_LIGHT_BASE = {
    "bg": "#F4F6FA",
    "surface_0": "#EDF1F6",
    "surface_1": "#F8FAFC",
    "surface_2": "#FFFFFF",
    "surface_3": "#E7ECF4",
    "surface_active": "#DCE6FA",
    "surface_glass": "rgba(248,250,252,0.94)",
    "border_faint": "#E1E6EE",
    "border_med": "#CCD4E0",
    "border_strong": "#AEBACB",
    "separator": "#DCE2EB",
    "text_primary": "#172033",
    "text_secondary": "#4F5D73",
    "text_tertiary": "#77849A",
    "danger_dim": "rgba(190,55,73,0.12)",
    "brand_line": "#7A1820",
    "brand_line_soft": "#A86B70",
}


def theme_tokens(theme_name: str = _DEFAULT_CHROME_THEME) -> dict[str, str]:
    theme = CHROME_THEMES.get(theme_name, CHROME_THEMES[_DEFAULT_CHROME_THEME])
    tokens = dict(_LIGHT_BASE if theme.get("mode") == "light" else _DARK_BASE)
    tokens.update(theme)
    tokens["mode"] = theme.get("mode", "dark")
    return tokens


def adapt_qss(qss: str, theme_name: str = _DEFAULT_CHROME_THEME) -> str:
    """Translate a component's default semantic QSS into the active palette."""
    target = theme_tokens(theme_name)
    source = theme_tokens(_DEFAULT_CHROME_THEME)
    for key in sorted(source, key=lambda item: len(source[item]), reverse=True):
        if key in target and source[key] != target[key]:
            qss = qss.replace(source[key], target[key])
    return qss


# ---------------------------------------------------------------------------
# Global QSS — ONCA graphite/oxblood shell
# ---------------------------------------------------------------------------

def build_global_qss(theme_name: str = _DEFAULT_CHROME_THEME) -> str:
    # Resolve the requested chrome theme, fall back to the default.
    # Assign theme colors as local variables so the f-string below picks them
    # up automatically (Python resolves f-string names in the local scope first).
    t = theme_tokens(theme_name)
    BG             = t["bg"]             # noqa: F841
    SURFACE_0      = t["surface_0"]      # noqa: F841
    SURFACE_1      = t["surface_1"]      # noqa: F841
    SURFACE_2      = t["surface_2"]      # noqa: F841
    SURFACE_3      = t["surface_3"]      # noqa: F841
    SURFACE_ACTIVE = t["surface_active"] # noqa: F841
    SURFACE_GLASS  = t["surface_glass"]  # noqa: F841
    BORDER_FAINT   = t["border_faint"]   # noqa: F841
    BORDER_MED     = t["border_med"]     # noqa: F841
    BORDER_STRONG  = t["border_strong"]  # noqa: F841
    SEPARATOR      = t["separator"]      # noqa: F841
    TEXT_PRIMARY   = t["text_primary"]   # noqa: F841
    TEXT_SECONDARY = t["text_secondary"] # noqa: F841
    TEXT_TERTIARY  = t["text_tertiary"]  # noqa: F841
    DANGER_DIM     = t["danger_dim"]      # noqa: F841
    ACCENT        = t["accent"]        # noqa: F841
    ACCENT_BRIGHT = t["accent_bright"] # noqa: F841
    ACCENT_DIM    = t["accent_dim"]    # noqa: F841
    ACCENT_GLOW   = t["accent_glow"]   # noqa: F841
    CYAN          = t["cyan"]          # noqa: F841
    CYAN_DIM      = t["cyan_dim"]      # noqa: F841
    CYAN_GLOW     = t["cyan_glow"]     # noqa: F841
    return f"""
/* ── Root ──────────────────────────────────────────────────────────────── */
QMainWindow {{
    background: {BG};
}}
QWidget#root, QWidget#browser-area {{
    background: {BG};
}}
QWidget {{
    font-family: {FONT_FAMILY};
    color: {TEXT_PRIMARY};
    background: transparent;
    border: none;
    outline: none;
}}

/* ── Sidebar ────────────────────────────────────────────────────────────── */
QWidget#sidebar {{
    background: {SURFACE_0};
    border-right: 1px solid {BORDER_MED};
    min-width: 184px;
    max-width: 184px;
}}
QWidget#sidebar[compact=true] {{
    min-width: 56px;
    max-width: 56px;
}}

QPushButton#sidebar-collapse {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 8px;
    min-width: 40px; max-width: 40px;
    min-height: 40px; max-height: 40px;
}}
QPushButton#sidebar-collapse:hover {{
    background: {SURFACE_3};
    border-color: {BORDER_MED};
}}
QPushButton#sidebar-collapse:focus {{ border: 2px solid {CYAN}; }}

QLabel#sidebar-section {{
    color: {TEXT_TERTIARY};
    font-size: 9px;
    font-weight: 600;
    letter-spacing: 1px;
    padding: 12px 16px 6px 16px;
}}

QFrame#sidebar-sep {{
    background: {BORDER_MED};
    max-height: 1px;
    border: none;
}}

QPushButton#sidebar-btn {{
    background: transparent;
    border: none;
    border-left: 2px solid transparent;
    border-radius: 8px;
    color: {TEXT_SECONDARY};
    font-size: 12px;
    text-align: left;
    min-width: 168px;
    max-width: 168px;
    min-height: 38px;
    max-height: 38px;
    padding: 0px 12px;
    margin: 2px 8px;
}}
QPushButton#sidebar-btn:hover {{
    background: {SURFACE_3};
    color: {TEXT_PRIMARY};
    border-left: 2px solid {ACCENT_GLOW};
}}
QPushButton#sidebar-btn:pressed {{
    background: {SURFACE_ACTIVE};
    color: {TEXT_PRIMARY};
    border-left: 2px solid {CYAN};
}}
QPushButton#sidebar-btn[active=true] {{
    background: {SURFACE_ACTIVE};
    color: {TEXT_PRIMARY};
    border-left: 2px solid {CYAN};
}}
QPushButton#sidebar-btn:focus {{
    border: 1px solid {CYAN};
    border-left: 2px solid {CYAN};
}}
QPushButton#sidebar-btn[compact=true] {{
    min-width: 40px;
    max-width: 40px;
    padding: 0px;
    margin: 2px 8px;
    text-align: center;
}}
QPushButton#sidebar-btn[compact=true][active=true] {{
    border: 1px solid {CYAN_DIM};
    border-left: 1px solid {CYAN};
}}

/* ── Tab strip ──────────────────────────────────────────────────────────── */
QWidget#tab-strip {{
    background: {SURFACE_0};
    min-height: 44px;
    max-height: 44px;
    border-bottom: 1px solid {BORDER_MED};
}}
QTabBar {{
    background: transparent;
    border: none;
}}
QTabBar::tab {{
    background: transparent;
    color: {TEXT_SECONDARY};
    padding: 0px 18px;
    min-width: 110px;
    max-width: 230px;
    min-height: 38px;
    max-height: 38px;
    font-size: 12px;
    font-family: {FONT_FAMILY};
    font-weight: 400;
    border: none;
    border-bottom: 2px solid transparent;
    margin: 0px;
}}
QTabBar::tab:selected {{
    background: {SURFACE_ACTIVE};
    color: {TEXT_PRIMARY};
    border-bottom: 2px solid {CYAN};
    font-weight: 500;
}}
QTabBar::tab:hover:!selected {{
    background: {SURFACE_3};
    color: {TEXT_PRIMARY};
    border-bottom: 2px solid {BORDER_STRONG};
}}
QTabBar::close-button {{
    subcontrol-position: right;
    width: 13px;
    height: 13px;
    margin-right: 3px;
    border-radius: 6px;
}}
QTabBar::close-button:hover {{
    background: {DANGER_DIM};
}}

/* ── New-tab button ─────────────────────────────────────────────────────── */
QPushButton#new-tab-btn {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 8px;
    color: {TEXT_SECONDARY};
    font-size: 18px;
    font-weight: 300;
    min-width: 30px;
    max-width: 30px;
    min-height: 30px;
    max-height: 30px;
}}
QPushButton#new-tab-btn:hover {{
    background: {SURFACE_3};
    border: 1px solid {BORDER_MED};
    color: {TEXT_PRIMARY};
}}
QPushButton#new-tab-btn:pressed {{
    background: {SURFACE_ACTIVE};
}}
QPushButton#new-tab-btn:focus {{
    border: 2px solid {CYAN};
}}

/* ── Toolbar ────────────────────────────────────────────────────────────── */
QWidget#toolbar {{
    background: {SURFACE_1};
    min-height: 54px;
    max-height: 54px;
    border-bottom: 1px solid {BORDER_MED};
}}

/* Nav buttons — circular */
QPushButton#nav-btn {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 16px;
    color: {TEXT_SECONDARY};
    font-size: 15px;
    min-width: 32px;
    max-width: 32px;
    min-height: 32px;
    max-height: 32px;
}}
QPushButton#nav-btn:hover {{
    background: {SURFACE_3};
    border: 1px solid {BORDER_MED};
    color: {TEXT_PRIMARY};
}}
QPushButton#nav-btn:pressed {{
    background: {SURFACE_ACTIVE};
    border: 1px solid {ACCENT};
    color: {TEXT_PRIMARY};
}}
QPushButton#nav-btn:focus {{
    border: 2px solid {CYAN};
}}
QPushButton#nav-btn:disabled {{
    color: {TEXT_TERTIARY};
    border: 1px solid transparent;
}}

QPushButton#toolbar-action {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 8px;
    min-width: 32px;
    max-width: 32px;
    min-height: 32px;
    max-height: 32px;
}}
QPushButton#toolbar-action:hover {{
    background: {SURFACE_3};
    border-color: {BORDER_MED};
}}
QPushButton#toolbar-action:focus {{ border: 1px solid {CYAN}; }}
QPushButton#toolbar-action[active=true] {{ background: {ACCENT_DIM}; }}
QPushButton#profile-action {{
    background: {SURFACE_2};
    border: 1px solid {BORDER_MED};
    border-radius: 16px;
    min-width: 32px; max-width: 32px;
    min-height: 32px; max-height: 32px;
}}
QPushButton#profile-action:hover {{
    background: {SURFACE_3};
    border-color: {ACCENT};
}}
QPushButton#profile-action:focus {{ border: 2px solid {CYAN}; }}
QPushButton#profile-action[busy=true] {{
    background: {ACCENT_DIM};
    border: 2px solid {CYAN};
}}
QPushButton#zoom-indicator {{
    background: {ACCENT_DIM};
    border: 1px solid {ACCENT_GLOW};
    border-radius: 8px;
    color: {ACCENT_BRIGHT};
    min-height: 28px;
    padding: 0 9px;
    font-size: 11px;
    font-weight: 600;
}}
QPushButton#zoom-indicator:hover {{ border-color: {ACCENT}; }}

/* Omnibox — primary command surface */
QLineEdit#omnibox {{
    background: {SURFACE_2};
    border: 1px solid {BORDER_MED};
    border-radius: 10px;
    color: {TEXT_PRIMARY};
    padding: 0px 18px;
    font-size: 13px;
    font-family: {FONT_FAMILY};
    min-height: 38px;
    max-height: 38px;
    selection-background-color: {ACCENT_DIM};
    selection-color: {TEXT_PRIMARY};
}}
QLineEdit#omnibox:focus {{
    border: 1px solid {CYAN};
    background: {SURFACE_3};
}}
QAbstractItemView#omnibox-suggestions {{
    background: {SURFACE_1};
    border: 1px solid {BORDER_STRONG};
    border-radius: 10px;
    color: {TEXT_SECONDARY};
    padding: 6px;
    outline: none;
    font-size: 12px;
    selection-background-color: {SURFACE_ACTIVE};
    selection-color: {TEXT_PRIMARY};
}}
QAbstractItemView#omnibox-suggestions::item {{
    min-height: 34px;
    padding: 4px 10px;
    border-radius: 6px;
}}

QWidget#find-bar {{
    background: {SURFACE_1};
    border-bottom: 1px solid {BORDER_MED};
}}
QLineEdit#find-input {{
    background: {SURFACE_2};
    border: 1px solid {BORDER_MED};
    border-radius: 8px;
    color: {TEXT_PRIMARY};
    min-height: 30px;
    padding: 0 10px;
}}
QLineEdit#find-input:focus {{ border-color: {ACCENT}; }}
QLabel#find-count {{ color: {TEXT_TERTIARY}; font-size: 11px; }}
QPushButton#find-action {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 7px;
}}
QPushButton#find-action:hover {{
    background: {SURFACE_3};
    border-color: {BORDER_MED};
}}

/* ── Command palette ──────────────────────────────────────────────────── */
QDialog#command-palette {{
    background: {SURFACE_1};
    border: 1px solid {BORDER_STRONG};
    border-radius: 12px;
}}
QLineEdit#palette-input {{
    background: {SURFACE_2};
    color: {TEXT_PRIMARY};
    border: 1px solid {BORDER_MED};
    border-radius: 8px;
    min-height: 38px;
    padding: 0px 12px;
    font-size: 14px;
}}
QLineEdit#palette-input:focus {{
    border: 2px solid {CYAN};
}}
QListWidget#palette-results {{
    background: transparent;
    border: none;
    color: {TEXT_PRIMARY};
    outline: none;
}}
QListWidget#palette-results::item {{
    min-height: 46px;
    padding: 6px 10px;
    border-radius: 7px;
    color: {TEXT_SECONDARY};
}}
QListWidget#palette-results::item:selected {{
    background: {SURFACE_ACTIVE};
    color: {TEXT_PRIMARY};
    border-left: 2px solid {CYAN};
}}

/* ── Context panel host ───────────────────────────────────────────────── */
QFrame#panel-host {{
    background: {SURFACE_1};
    border-left: 1px solid {BORDER_MED};
}}
QWidget#panel-header {{
    background: {SURFACE_1};
    border-bottom: 1px solid {BORDER_MED};
    min-height: 48px;
    max-height: 48px;
}}
QLabel#panel-title {{
    color: {TEXT_PRIMARY};
    font-size: 14px;
    font-weight: 600;
}}
QPushButton#panel-close-btn {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 8px;
}}
QPushButton#panel-close-btn:hover {{
    background: {SURFACE_3};
    border-color: {BORDER_MED};
}}
QPushButton#panel-close-btn:focus {{
    border: 2px solid {CYAN};
}}

/* ── Plugin Center ─────────────────────────────────────────────────────── */
QWidget#extensions-page {{
    background: {BG};
}}
QLabel#page-title {{
    color: {TEXT_PRIMARY};
    font-size: 22px;
    font-weight: 650;
}}
QLabel#page-subtitle {{
    color: {TEXT_SECONDARY};
    font-size: 12px;
}}
QFrame#extension-card {{
    background: {SURFACE_2};
    border: 1px solid {BORDER_MED};
    border-radius: 10px;
}}
QLabel#extension-name {{
    color: {TEXT_PRIMARY};
    font-size: 14px;
    font-weight: 600;
}}
QLabel#extension-description, QLabel#extension-permissions {{
    color: {TEXT_SECONDARY};
    font-size: 12px;
}}
QLabel#extension-error {{
    color: {DANGER};
    font-size: 12px;
}}
QLabel#extension-status-on, QLabel#extension-status-off {{
    max-width: 72px;
    padding: 3px 8px;
    border-radius: 8px;
    font-size: 10px;
    font-weight: 600;
}}
QLabel#extension-status-on {{ color: {SUCCESS}; background: rgba(67,197,158,0.12); }}
QLabel#extension-status-off {{ color: {TEXT_TERTIARY}; background: {SURFACE_3}; }}
QLabel#empty-state {{
    color: {TEXT_SECONDARY};
    font-size: 14px;
    padding: 48px;
}}
QPushButton#action-btn {{
    background: {SURFACE_2};
    border: 1px solid {BORDER_MED};
    border-radius: 7px;
    color: {TEXT_PRIMARY};
    padding: 5px 14px;
    min-height: 28px;
}}
QPushButton#action-btn:hover {{ background: {SURFACE_3}; border-color: {ACCENT}; }}
QPushButton#primary-btn {{
    background: {ACCENT};
    border: 1px solid {ACCENT};
    border-radius: 7px;
    color: #FFFFFF;
    padding: 6px 15px;
    min-height: 28px;
    font-weight: 600;
}}
QPushButton#primary-btn:hover {{ background: {ACCENT_BRIGHT}; }}
QPushButton#danger-btn {{
    background: transparent;
    border: 1px solid {DANGER};
    border-radius: 7px;
    color: {DANGER};
    padding: 5px 14px;
    min-height: 28px;
}}
QPushButton#danger-btn:hover {{ background: {DANGER_DIM}; }}

/* ── Bookmarks bar ──────────────────────────────────────────────────────── */
QWidget#bookmarks-bar {{
    background: {SURFACE_0};
    min-height: 32px;
    max-height: 32px;
    border-bottom: 1px solid {BORDER_FAINT};
}}
QPushButton#bookmark-chip {{
    background: transparent;
    border: 1px solid transparent;
    border-radius: 6px;
    color: {TEXT_SECONDARY};
    font-size: 11px;
    padding: 2px 10px;
    text-align: left;
    min-height: 24px;
}}
QPushButton#bookmark-chip:hover {{
    background: {SURFACE_3};
    border: 1px solid {BORDER_MED};
    color: {TEXT_PRIMARY};
}}
QPushButton#bookmark-chip:pressed {{
    color: {TEXT_PRIMARY};
    border: 1px solid {CYAN_DIM};
}}
QPushButton#bookmarks-overflow {{
    background: transparent;
    border: none;
    border-radius: 5px;
    color: {TEXT_TERTIARY};
    font-size: 12px;
    padding: 2px 6px;
    min-width: 24px;
    max-width: 24px;
}}
QPushButton#bookmarks-overflow:hover {{
    background: {SURFACE_2};
    color: {ACCENT_BRIGHT};
}}

/* ── Adblock button ─────────────────────────────────────────────────────── */
QPushButton#adblock-btn {{
    background: transparent;
    border: none;
    border-left: 2px solid transparent;
    border-radius: 8px;
    color: {TEXT_SECONDARY};
    text-align: left;
    font-size: 12px;
    min-width: 168px;
    max-width: 168px;
    min-height: 38px;
    max-height: 38px;
    padding: 0px 12px;
    margin: 2px 8px;
}}
QPushButton#adblock-btn:hover {{
    background: {SURFACE_3};
    border-left: 2px solid {ACCENT_GLOW};
}}
QPushButton#adblock-btn:pressed {{
    background: {SURFACE_ACTIVE};
    border-left: 2px solid {CYAN};
}}
QPushButton#adblock-btn[compact=true] {{
    min-width: 40px;
    max-width: 40px;
    padding: 0px;
    margin: 2px 8px;
    text-align: center;
}}

/* ── Context menus ──────────────────────────────────────────────────────── */
QMenu {{
    background: {SURFACE_1};
    border: 1px solid {BORDER_STRONG};
    border-radius: 10px;
    padding: 5px 0px;
    color: {TEXT_PRIMARY};
    font-size: 12px;
    font-family: {FONT_FAMILY};
}}
QMenu::item {{
    padding: 7px 20px;
    border-radius: 5px;
    margin: 1px 4px;
}}
QMenu::item:selected {{
    background: {SURFACE_3};
    color: {TEXT_PRIMARY};
}}
QMenu::item:disabled {{
    color: {TEXT_TERTIARY};
}}
QMenu::separator {{
    height: 1px;
    background: {BORDER_FAINT};
    margin: 4px 8px;
}}

/* ── DevTools splitter ──────────────────────────────────────────────────── */
QSplitter::handle {{
    background: {BORDER_MED};
}}
QSplitter::handle:hover {{
    background: {CYAN};
}}
QSplitter::handle:vertical {{
    height: 3px;
}}

/* ── Scrollbars — quiet and unobtrusive ─────────────────────────────────── */
QScrollBar:horizontal {{
    height: 3px;
    background: transparent;
    border: none;
    margin: 0px;
}}
QScrollBar::handle:horizontal {{
    background: {ACCENT_GLOW};
    border-radius: 2px;
    min-width: 24px;
}}
QScrollBar::handle:horizontal:hover {{
    background: {CYAN};
}}
QScrollBar::add-line:horizontal, QScrollBar::sub-line:horizontal {{ width: 0px; }}
QScrollBar:vertical {{
    width: 3px;
    background: transparent;
    border: none;
    margin: 0px;
}}
QScrollBar::handle:vertical {{
    background: {ACCENT_GLOW};
    border-radius: 2px;
    min-height: 24px;
}}
QScrollBar::handle:vertical:hover {{
    background: {CYAN};
}}
QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0px; }}

/* ── General labels ─────────────────────────────────────────────────────── */
QLabel {{
    background: transparent;
}}

/* ── Checkboxes ─────────────────────────────────────────────────────────── */
QCheckBox {{
    color: {TEXT_SECONDARY};
    font-size: 12px;
    spacing: 8px;
    background: transparent;
}}
QCheckBox::indicator {{
    width: 16px;
    height: 16px;
    border-radius: 5px;
    border: 1px solid {BORDER_STRONG};
    background: {SURFACE_2};
}}
QCheckBox::indicator:checked {{
    background: {CYAN};
    border: 1px solid {CYAN};
}}

/* ── Line edits (generic) ───────────────────────────────────────────────── */
QLineEdit#settings-input, QLineEdit#setting-input {{
    background: {SURFACE_2};
    border: 1px solid {BORDER_MED};
    border-radius: 8px;
    color: {TEXT_PRIMARY};
    padding: 4px 12px;
    font-size: 12px;
    min-height: 28px;
}}
QLineEdit#settings-input:focus, QLineEdit#setting-input:focus {{
    border: 1px solid {CYAN};
    background: {SURFACE_3};
}}

/* ── Settings apply button ──────────────────────────────────────────────── */
QPushButton#settings-apply {{
    background: {ACCENT};
    border: none;
    border-radius: 8px;
    color: #fff;
    font-size: 12px;
    font-weight: 600;
    padding: 5px 16px;
    min-height: 28px;
}}
QPushButton#settings-apply:hover {{
    background: {ACCENT_BRIGHT};
}}
"""
