"""Small, themeable vector icon set for the ONCA browser shell.

Icons are rendered from declarative SVG geometry at the requested size.  Keeping
the paths local avoids font-dependent Unicode symbols and gives every shell
control the same stroke, cap, and corner language.
"""

from functools import lru_cache

from PyQt6.QtCore import QByteArray, QRectF, QSize, Qt
from PyQt6.QtGui import QColor, QIcon, QPainter, QPixmap
from PyQt6.QtSvg import QSvgRenderer


_ICON_BODIES: dict[str, str] = {
    "back": '<path d="M15 18l-6-6 6-6"/>',
    "forward": '<path d="M9 18l6-6-6-6"/>',
    "reload": (
        '<path d="M20 11a8 8 0 1 0-2.35 5.65"/>'
        '<path d="M20 5v6h-6"/>'
    ),
    "stop": '<path d="M7 7l10 10M17 7L7 17"/>',
    "plus": '<path d="M12 5v14M5 12h14"/>',
    "bookmark": '<path d="M6.5 4.5h11v15l-5.5-3.6-5.5 3.6z"/>',
    "history": (
        '<path d="M4 12a8 8 0 1 0 2.35-5.65L4 8.7"/>'
        '<path d="M4 4v4.7h4.7M12 8v4l2.7 1.7"/>'
    ),
    "download": (
        '<path d="M12 4v10M8 10l4 4 4-4"/>'
        '<path d="M5 19h14"/>'
    ),
    "settings": (
        '<circle cx="12" cy="12" r="3"/>'
        '<path d="M12 3v3M12 18v3M3 12h3M18 12h3"/>'
        '<path d="M5.6 5.6l2.1 2.1M16.3 16.3l2.1 2.1"/>'
        '<path d="M18.4 5.6l-2.1 2.1M7.7 16.3l-2.1 2.1"/>'
    ),
    "extensions": (
        '<path d="M8.5 4.5h3a2.5 2.5 0 1 1 5 0h3v5a2.5 2.5 0 1 0 0 5v5h-5a2.5 2.5 0 1 1-5 0h-5v-5a2.5 2.5 0 1 0 0-5v-5z"/>'
    ),
    "shield": '<path d="M12 3.5l7 2.7v5.4c0 4.2-2.8 7.2-7 9-4.2-1.8-7-4.8-7-9V6.2z"/><path d="M9 12l2 2 4-4"/>',
    "home": '<path d="M4 11.5L12 5l8 6.5V20h-5v-5H9v5H4z"/>',
    "more": '<circle cx="5" cy="12" r="1" fill="currentColor" stroke="none"/><circle cx="12" cy="12" r="1" fill="currentColor" stroke="none"/><circle cx="19" cy="12" r="1" fill="currentColor" stroke="none"/>',
    "up": '<path d="M6 15l6-6 6 6"/>',
    "down": '<path d="M6 9l6 6 6-6"/>',
    "search": '<circle cx="11" cy="11" r="6.5"/><path d="M16 16l4 4"/>',
    "folder": '<path d="M3.5 6.5h6l2 2h9v10h-17z"/>',
    "collapse-left": '<path d="M14 6l-6 6 6 6"/><path d="M19 4v16"/>',
    "expand-right": '<path d="M10 6l6 6-6 6"/><path d="M5 4v16"/>',
    "key": '<circle cx="8" cy="12" r="4"/><path d="M12 12h9M17 12v3M20 12v2"/>',
    "user": '<circle cx="12" cy="8" r="3.5"/><path d="M5 20c.7-4 3-6 7-6s6.3 2 7 6"/>',
    "switch": '<path d="M7 7h10M14 4l3 3-3 3M17 17H7M10 14l-3 3 3 3"/>',
    "print": '<path d="M7 8V4h10v4M7 17H5a2 2 0 0 1-2-2v-5h18v5a2 2 0 0 1-2 2h-2"/><path d="M7 14h10v6H7z"/>',
    "sync": '<path d="M20 7v5h-5"/><path d="M4 17v-5h5"/><path d="M6.1 8.5A7 7 0 0 1 18.5 7L20 12M4 12l1.5 5a7 7 0 0 0 12.4-1.5"/>',
    "cloud": '<path d="M6.5 19h11a4 4 0 0 0 .5-8 6.5 6.5 0 0 0-12.4-1.8A5 5 0 0 0 6.5 19z"/>',
    "signout": '<path d="M10 5H5v14h5M14 8l4 4-4 4M9 12h9"/>',
    "import": '<path d="M12 3v11M8 10l4 4 4-4"/><path d="M5 17v3h14v-3"/>',
}


def available_icons() -> frozenset[str]:
    """Return the immutable set of icon identifiers."""
    return frozenset(_ICON_BODIES)


@lru_cache(maxsize=192)
def shell_icon(name: str, color: str = "#AAB4C5", size: int = 18) -> QIcon:
    """Render a shell icon.

    Raises ``KeyError`` for unknown names so misspelled production icons fail
    during development rather than becoming unlabeled blank controls.
    """
    body = _ICON_BODIES[name]
    safe_size = max(12, min(int(size), 64))
    qcolor = QColor(color)
    if not qcolor.isValid():
        qcolor = QColor("#AAB4C5")
    stroke = qcolor.name(QColor.NameFormat.HexRgb)
    svg = (
        '<svg xmlns="http://www.w3.org/2000/svg" width="24" height="24" '
        'viewBox="0 0 24 24" fill="none" '
        f'stroke="{stroke}" stroke-width="1.75" stroke-linecap="round" '
        f'stroke-linejoin="round" color="{stroke}">{body}</svg>'
    )

    renderer = QSvgRenderer(QByteArray(svg.encode("utf-8")))
    pixmap = QPixmap(QSize(safe_size, safe_size))
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    renderer.render(painter, QRectF(0, 0, safe_size, safe_size))
    painter.end()
    return QIcon(pixmap)
