"""Small, themeable vector icon set for the ONCA browser shell.

Icons are rendered from declarative SVG geometry at the requested size.  Keeping
the paths local avoids font-dependent Unicode symbols and gives every shell
control the same stroke, cap, and corner language.
"""

from functools import lru_cache

from PyQt6.QtCore import QByteArray, QRectF, Qt
from PyQt6.QtGui import QColor, QIcon, QPainter, QPixmap
from PyQt6.QtSvg import QSvgRenderer

_FALLBACK_COLOR = "#b0b4c5"
# Common Windows display scales; QIcon picks the closest one when painting.
_PIXEL_RATIOS = (1.0, 1.25, 1.5, 2.0, 3.0)

_ICON_BODIES: dict[str, str] = {
    "search": '<circle cx="10.8" cy="10.8" r="6.5"/><path d="m16 16 4 4"/>',
    "back": '<path d="m14 6-6 6 6 6M8 12h13"/>',
    "forward": '<path d="m10 6 6 6-6 6M16 12H3"/>',
    "reload": '<path d="M20 10a8 8 0 1 0-2 8M20 3v7h-7"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "stop": '<path d="m6 6 12 12M18 6 6 18"/>',
    "globe": '<circle cx="12" cy="12" r="9"/><path d="M3 12h18M12 3c5 5 5 13 0 18-5-5-5-13 0-18Z"/>',
    "star": '<path d="m12 3 2.8 5.9 6.5.9-4.6 4.6 1.1 6.5-5.8-3.1-5.8 3.1 1.1-6.5-4.6-4.6 6.5-.9Z"/>',
    "star-filled": '<path fill="currentColor" d="m12 3 2.8 5.9 6.5.9-4.6 4.6 1.1 6.5-5.8-3.1-5.8 3.1 1.1-6.5-4.6-4.6 6.5-.9Z"/>',
    "bookmark": '<path d="M6 4h12v17l-6-4-6 4Z"/>',
    "shield": '<path d="M12 3 4 6v6c0 4 3.5 7.5 8 9 4.5-1.5 8-5 8-9V6Z"/><path d="m9 12 2 2 4-4"/>',
    "shield-off": '<path d="M12 3 4 6v6c0 4 3.5 7.5 8 9 4.5-1.5 8-5 8-9V6Z"/><path d="m9.5 9.5 5 5m0-5-5 5"/>',
    "menu": '<path d="M4 6h16M4 12h16M4 18h16"/>',
    "more": (
        '<g fill="currentColor"><circle cx="5" cy="12" r="1"/>'
        '<circle cx="12" cy="12" r="1"/><circle cx="19" cy="12" r="1"/></g>'
    ),
    "sliders": (
        '<path d="M4 6h9m4 0h3M4 12h3m4 0h9M4 18h12"/><circle cx="15" cy="6" r="2"/>'
        '<circle cx="9" cy="12" r="2"/><circle cx="18" cy="18" r="2"/>'
    ),
    "minimize": '<path d="M5 12h14"/>',
    "maximize": '<rect x="6" y="6" width="12" height="12" rx="1"/>',
    "restore": '<rect x="5" y="8" width="11" height="11" rx="1"/><path d="M8 8V5h11v11h-3"/>',
    "history": '<circle cx="12" cy="12" r="9"/><path d="M12 7v5l3 2"/>',
    "settings": (
        '<path d="M12 3l2 3 3-.2 1 3 3 2v2l-3 2-1 3-3-.2-2 3-2-3-3 .2-1-3-3-2v-2l3-2 1-3 3 .2Z"/>'
        '<circle cx="12" cy="12" r="3"/>'
    ),
    "download": '<path d="M12 3v12m-5-5 5 5 5-5M4 15v5h16v-5"/>',
    "extensions": (
        '<path d="M4 5h5V3a2 2 0 0 1 4 0v2h5v5h2a2 2 0 0 1 0 4h-2v5h-5v-2a2 2 0 0 0-4 0v2H4'
        'v-5h2a2 2 0 0 0 0-4H4Z"/>'
    ),
    "user": '<circle cx="12" cy="8" r="4"/><path d="M4 21v-2a8 8 0 0 1 16 0v2"/>',
    "palette": (
        '<path d="M12 3a9 9 0 0 0 0 18h1a2 2 0 0 0 1.4-3.4 1.7 1.7 0 0 1 1.2-2.9H18a3 3 0 0 0 3-3'
        'C21 6.9 17 3 12 3Z"/><circle cx="7.3" cy="10" r=".8"/><circle cx="11" cy="6.8" r=".8"/>'
        '<circle cx="16" cy="8" r=".8"/>'
    ),
    "key": '<circle cx="7.5" cy="8" r="4.5"/><path d="m11 11 9 9m-4-4 3-3m-5 1 3-3"/>',
    "browser": '<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 9h18"/>',
    "power": '<path d="M12 3v8M6.3 6.3a8 8 0 1 0 11.4 0"/>',
    "chip": (
        '<rect x="6" y="6" width="12" height="12" rx="2"/><rect x="9" y="9" width="6" height="6"/>'
        '<path d="M9 2v4m6-4v4M9 18v4m6-4v4M2 9h4m-4 6h4m12-6h4m-4 6h4"/>'
    ),
    "info": '<circle cx="12" cy="12" r="9"/><path d="M12 11v6m0-11v1"/>',
    "trash": '<path d="M4 6h16m-14 0 1 15h10l1-15M9 6V3h6v3m-5 4v7m4-7v7"/>',
    "chevron": '<path d="m9 6 6 6-6 6"/>',
    "up": '<path d="M6 15l6-6 6 6"/>',
    "down": '<path d="M6 9l6 6 6-6"/>',
    "layers": '<path d="m12 3 9 5-9 5-9-5Zm-9 9 9 5 9-5M3 16l9 5 9-5"/>',
    "folder": '<path d="M3 6h7l2 3h9v11H3Z"/>',
    "check": '<path d="m5 12 4 4 10-10"/>',
    "open": '<path d="M7 17 17 7M7 7h10v10"/>',
    "image": (
        '<rect x="3" y="4" width="18" height="16" rx="2"/><circle cx="8.5" cy="9.5" r="1.5"/>'
        '<path d="m4 18 5-5 3 3 4-4 4 4"/>'
    ),
    "keyboard": (
        '<rect x="2" y="6" width="20" height="12" rx="2"/>'
        '<path d="M6 10h.1M10 10h.1M14 10h.1M18 10h.1M7 14h10"/>'
    ),
    "print": (
        '<path d="M7 8V4h10v4M7 17H5a2 2 0 0 1-2-2v-5h18v5a2 2 0 0 1-2 2h-2"/>'
        '<path d="M7 14h10v6H7z"/>'
    ),
    "sync": (
        '<path d="M20 7v5h-5"/><path d="M4 17v-5h5"/>'
        '<path d="M6.1 8.5A7 7 0 0 1 18.5 7L20 12M4 12l1.5 5a7 7 0 0 0 12.4-1.5"/>'
    ),
    "cloud": '<path d="M6.5 19h11a4 4 0 0 0 .5-8 6.5 6.5 0 0 0-12.4-1.8A5 5 0 0 0 6.5 19z"/>',
    "signout": '<path d="M10 5H5v14h5M14 8l4 4-4 4M9 12h9"/>',
}


def available_icons() -> frozenset[str]:
    """Return the immutable set of icon identifiers."""
    return frozenset(_ICON_BODIES)


@lru_cache(maxsize=512)
def shell_icon(
    name: str, color: str = _FALLBACK_COLOR, size: int = 18, disabled_color: str = "",
) -> QIcon:
    """Render a shell icon that stays sharp on scaled displays.

    ``disabled_color`` tints the icon of a disabled control.

    Raises ``KeyError`` for unknown names so misspelled production icons fail
    during development rather than becoming unlabeled blank controls.
    """
    body = _ICON_BODIES[name]
    safe_size = max(10, min(int(size), 64))
    icon = QIcon()
    _add_pixmaps(icon, body, color, safe_size, QIcon.Mode.Normal)
    if disabled_color:
        _add_pixmaps(icon, body, disabled_color, safe_size, QIcon.Mode.Disabled)
    return icon


def _add_pixmaps(icon: QIcon, body: str, color: str, size: int, mode: QIcon.Mode) -> None:
    qcolor = QColor(color)
    if not qcolor.isValid():
        qcolor = QColor(_FALLBACK_COLOR)
    stroke = qcolor.name(QColor.NameFormat.HexRgb)
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" '
        'viewBox="0 0 24 24" fill="none" '
        f'stroke="{stroke}" stroke-width="1.7" stroke-linecap="round" '
        f'stroke-linejoin="round" color="{stroke}">{body}</svg>'
    )
    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    for ratio in _PIXEL_RATIOS:
        pixels = round(size * ratio)
        pixmap = QPixmap(pixels, pixels)
        pixmap.fill(Qt.GlobalColor.transparent)
        painter = QPainter(pixmap)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        renderer.render(painter, QRectF(0, 0, pixels, pixels))
        painter.end()
        pixmap.setDevicePixelRatio(ratio)
        icon.addPixmap(pixmap, mode)
