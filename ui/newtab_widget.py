"""Native, instant New Tab surface.

The dashboard deliberately does not use QWebEngineView.  A burst of hidden
WebEngine views can finish their DOM while Chromium has no native frame sink,
leaving an indefinitely blank surface when the tab is revisited.  This widget
keeps New Tab lightweight and deterministic; a real WebEngine view is created
only when the user navigates.
"""

from __future__ import annotations

import base64
import binascii
from datetime import datetime
from pathlib import Path

from PyQt6.QtCore import QPointF, QRect, Qt, QTimer, pyqtSignal
from PyQt6.QtGui import (
    QColor,
    QKeyEvent,
    QLinearGradient,
    QMouseEvent,
    QPainter,
    QPainterPath,
    QPen,
    QPixmap,
    QRadialGradient,
    QResizeEvent,
)
from PyQt6.QtWidgets import (
    QFrame,
    QGridLayout,
    QHBoxLayout,
    QLabel,
    QScrollArea,
    QSizePolicy,
    QVBoxLayout,
    QWidget,
)

from storage.bookmarks_manager import Bookmark
from ui.newtab_page import PRESET_THEMES


_DEFAULT_PRESET = "Quiet Graphite"
_MAX_QUICK_ACCESS = 10


def _favicon_pixmap(value: str) -> QPixmap:
    pixmap = QPixmap()
    if not value:
        return pixmap
    try:
        payload = base64.b64decode(value, validate=True)
    except (binascii.Error, ValueError):
        return pixmap
    pixmap.loadFromData(payload)
    return pixmap


class _ElidedLabel(QLabel):
    def __init__(self, text: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self._full_text = text
        self.setToolTip(text)
        self.setSizePolicy(QSizePolicy.Policy.Ignored, QSizePolicy.Policy.Preferred)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        available = max(1, event.size().width())
        self.setText(
            self.fontMetrics().elidedText(
                self._full_text, Qt.TextElideMode.ElideRight, available
            )
        )


class _QuickAccessCard(QFrame):
    activated = pyqtSignal(str)

    def __init__(self, bookmark: Bookmark, accent: str, parent=None) -> None:
        super().__init__(parent)
        self._url = bookmark.url
        title = (bookmark.title or bookmark.url).strip() or "Untitled"
        self.setObjectName("quick-access-card")
        self.setFocusPolicy(Qt.FocusPolicy.StrongFocus)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self.setAccessibleName(title)
        self.setToolTip(f"{title}\n{bookmark.url}")
        self.setMinimumHeight(116)

        layout = QVBoxLayout(self)
        layout.setContentsMargins(16, 15, 14, 14)
        layout.setSpacing(8)
        top = QHBoxLayout()
        top.setContentsMargins(0, 0, 0, 0)
        mark = QLabel()
        mark.setObjectName("quick-access-mark")
        mark.setFixedSize(34, 34)
        mark.setAlignment(Qt.AlignmentFlag.AlignCenter)
        pixmap = _favicon_pixmap(bookmark.favicon_b64)
        if pixmap.isNull():
            mark.setText(title[:1].upper())
            mark.setStyleSheet(
                "QLabel {"
                f"color: {accent}; background: {QColor(accent).lighter(120).name()};"
                f"border: 1px solid {accent}; border-radius: 9px;"
                "font-size: 14px; font-weight: 700;"
                "}"
            )
        else:
            mark.setPixmap(
                pixmap.scaled(
                    34,
                    34,
                    Qt.AspectRatioMode.KeepAspectRatio,
                    Qt.TransformationMode.SmoothTransformation,
                )
            )
        arrow = QLabel("↗")
        arrow.setObjectName("quick-access-arrow")
        arrow.setAlignment(Qt.AlignmentFlag.AlignTop | Qt.AlignmentFlag.AlignRight)
        top.addWidget(mark)
        top.addStretch(1)
        top.addWidget(arrow)
        layout.addLayout(top)
        layout.addStretch(1)
        name = _ElidedLabel(title)
        name.setObjectName("quick-access-name")
        layout.addWidget(name)

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        if event.button() == Qt.MouseButton.LeftButton and self.rect().contains(
            event.position().toPoint()
        ):
            self.activated.emit(self._url)
        super().mouseReleaseEvent(event)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() in (Qt.Key.Key_Return, Qt.Key.Key_Enter, Qt.Key.Key_Space):
            self.activated.emit(self._url)
            event.accept()
            return
        super().keyPressEvent(event)


class _NewTabCanvas(QWidget):
    def __init__(self, parent=None) -> None:
        super().__init__(parent)
        self._preset = _DEFAULT_PRESET
        self._background = QPixmap()
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)

    def set_appearance(self, preset: str, background_path: str) -> None:
        self._preset = preset if preset in PRESET_THEMES else _DEFAULT_PRESET
        self._background = QPixmap()
        if background_path:
            try:
                path = Path(background_path)
                if path.is_file():
                    self._background.load(str(path))
            except OSError:
                pass
        self.update()

    def paintEvent(self, event) -> None:
        painter = QPainter(self)
        painter.setRenderHint(QPainter.RenderHint.Antialiasing)
        bounds = self.rect()
        width = max(1, bounds.width())
        height = max(1, bounds.height())

        if not self._background.isNull():
            scaled = self._background.scaled(
                bounds.size(),
                Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
            source = QRect(
                max(0, (scaled.width() - width) // 2),
                max(0, (scaled.height() - height) // 2),
                width,
                height,
            )
            painter.drawPixmap(bounds, scaled, source)
            painter.fillRect(bounds, QColor(7, 9, 14, 138))
        else:
            palette = {
                "Quiet Graphite": ("#0c0c0e", "#171719", "#101012", "#331317"),
                "Midnight": ("#0c111a", "#111a29", "#0b1018", "#17345b"),
                "Warm Stone": ("#171513", "#24201d", "#151311", "#493b35"),
                "Soft Light": ("#f7f8fb", "#eef1f7", "#f8f9fb", "#dfe7ff"),
            }[self._preset]
            linear = QLinearGradient(0, 0, width, height)
            linear.setColorAt(0.0, QColor(palette[0]))
            linear.setColorAt(0.54, QColor(palette[1]))
            linear.setColorAt(1.0, QColor(palette[2]))
            painter.fillRect(bounds, linear)
            radial = QRadialGradient(
                QPointF(width * 0.84, -height * 0.10), max(width, height) * 0.58
            )
            radial.setColorAt(0.0, QColor(palette[3]))
            transparent = QColor(palette[3])
            transparent.setAlpha(0)
            radial.setColorAt(1.0, transparent)
            painter.fillRect(bounds, radial)

        accent = QColor(PRESET_THEMES[self._preset]["accent"])
        accent.setAlpha(34 if self._preset != "Soft Light" else 24)
        painter.setBrush(Qt.BrushStyle.NoBrush)
        painter.setPen(QPen(accent, 1.0))

        upper = QPainterPath(QPointF(width * 0.67, -12))
        upper.cubicTo(
            QPointF(width * 0.76, height * 0.03),
            QPointF(width * 0.91, height * 0.01),
            QPointF(width + 20, height * 0.10),
        )
        painter.drawPath(upper)
        right = QPainterPath(QPointF(width + 12, height * 0.43))
        right.cubicTo(
            QPointF(width * 0.86, height * 0.34),
            QPointF(width * 0.64, height * 0.20),
            QPointF(width * 0.70, -12),
        )
        painter.drawPath(right)
        lower = QPainterPath(QPointF(-10, height * 0.73))
        lower.cubicTo(
            QPointF(width * 0.13, height * 0.81),
            QPointF(width * 0.24, height * 0.88),
            QPointF(width * 0.40, height + 10),
        )
        painter.drawPath(lower)


class AxiomNewTabPage(QScrollArea):
    """Fast native dashboard used until a tab navigates to web content."""

    navigate_requested = pyqtSignal(str)

    def __init__(
        self,
        bookmarks: list[Bookmark],
        background_path: str = "",
        preset: str = _DEFAULT_PRESET,
        parent=None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("newtab-page")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)

        self._preset = preset if preset in PRESET_THEMES else _DEFAULT_PRESET
        self._background_path = background_path
        self._columns = 0
        self._cards: list[_QuickAccessCard] = []

        self._canvas = _NewTabCanvas()
        self._canvas.setObjectName("newtab-canvas")
        self._canvas.setMinimumHeight(650)
        outer = QHBoxLayout(self._canvas)
        outer.setContentsMargins(32, 0, 32, 0)
        outer.addStretch(1)
        self._shell = QWidget()
        self._shell.setObjectName("newtab-shell")
        self._shell.setMaximumWidth(960)
        self._shell.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Preferred)
        outer.addWidget(self._shell)
        outer.addStretch(1)

        shell_layout = QVBoxLayout(self._shell)
        shell_layout.setContentsMargins(0, 56, 0, 28)
        shell_layout.setSpacing(0)

        eyebrow_row = QHBoxLayout()
        eyebrow_row.setSpacing(10)
        accent_line = QFrame()
        accent_line.setObjectName("newtab-accent-line")
        accent_line.setFixedSize(20, 2)
        eyebrow_row.addWidget(accent_line)
        eyebrow = QLabel("ONCA WORKSPACE")
        eyebrow.setObjectName("newtab-eyebrow")
        eyebrow_row.addWidget(eyebrow)
        eyebrow_row.addStretch(1)
        shell_layout.addLayout(eyebrow_row)

        self._greeting = QLabel()
        self._greeting.setObjectName("newtab-greeting")
        shell_layout.addSpacing(16)
        shell_layout.addWidget(self._greeting)
        intro = QLabel("Where would you like to go next? Start typing in the address bar.")
        intro.setObjectName("newtab-intro")
        shell_layout.addSpacing(8)
        shell_layout.addWidget(intro)

        meta = QHBoxLayout()
        meta.setSpacing(14)
        self._clock = QLabel()
        self._clock.setObjectName("newtab-clock")
        self._date = QLabel()
        self._date.setObjectName("newtab-date")
        meta.addWidget(self._clock)
        meta.addWidget(self._date)
        meta.addStretch(1)
        shell_layout.addSpacing(24)
        shell_layout.addLayout(meta)

        shell_layout.addSpacing(62)
        section = QHBoxLayout()
        title = QLabel("Quick access")
        title.setObjectName("newtab-section-title")
        saved = QLabel("your saved places")
        saved.setObjectName("newtab-saved")
        section.addWidget(title)
        section.addStretch(1)
        section.addWidget(saved)
        shell_layout.addLayout(section)
        shell_layout.addSpacing(14)

        self._grid = QGridLayout()
        self._grid.setContentsMargins(0, 0, 0, 0)
        self._grid.setHorizontalSpacing(10)
        self._grid.setVerticalSpacing(10)
        shell_layout.addLayout(self._grid)
        shell_layout.addStretch(1)

        footer = QHBoxLayout()
        brand = QLabel("ONCA")
        brand.setObjectName("newtab-footer")
        shortcuts = QLabel(
            "Ctrl + L   Address        Ctrl + K   Commands        Ctrl + T   New tab"
        )
        shortcuts.setObjectName("newtab-footer")
        footer.addWidget(brand)
        footer.addStretch(1)
        footer.addWidget(shortcuts)
        shell_layout.addSpacing(36)
        shell_layout.addLayout(footer)

        self.setWidget(self._canvas)
        self._clock_timer = QTimer(self)
        self._clock_timer.setInterval(30_000)
        self._clock_timer.timeout.connect(self._update_clock)
        self._clock_timer.start()
        self._update_clock()
        self.refresh(bookmarks, background_path, self._preset)

    def _update_clock(self) -> None:
        now = datetime.now()
        if now.hour < 12:
            greeting = "Good morning."
        elif now.hour < 18:
            greeting = "Good afternoon."
        else:
            greeting = "Good evening."
        self._greeting.setText(greeting)
        self._clock.setText(now.strftime("%I:%M %p").lstrip("0"))
        self._date.setText(now.strftime("%A, %B %d").replace(" 0", " "))

    def refresh(
        self,
        bookmarks: list[Bookmark],
        background_path: str | None = None,
        preset: str | None = None,
    ) -> None:
        if background_path is not None:
            self._background_path = background_path
        if preset in PRESET_THEMES:
            self._preset = preset
        self._canvas.set_appearance(self._preset, self._background_path)

        while self._grid.count():
            item = self._grid.takeAt(0)
            widget = item.widget()
            if widget is not None:
                widget.deleteLater()
        self._cards = []
        accent = PRESET_THEMES[self._preset]["accent"]
        for bookmark in bookmarks[:_MAX_QUICK_ACCESS]:
            card = _QuickAccessCard(bookmark, accent, self._shell)
            card.activated.connect(self.navigate_requested)
            self._cards.append(card)
        if not self._cards:
            empty = QLabel("Save a page with Ctrl + D to see it here.")
            empty.setObjectName("newtab-empty")
            empty.setMinimumHeight(72)
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            self._cards.append(empty)  # type: ignore[arg-type]

        self._apply_style()
        self._columns = 0
        self._reflow_cards()

    def _apply_style(self) -> None:
        theme = PRESET_THEMES[self._preset]
        light = theme.get("light") == "true"
        text = "#172033" if light else "#f2f4f8"
        muted = "rgba(23,32,51,158)" if light else "rgba(235,239,247,148)"
        surface = "rgba(255,255,255,164)" if light else "rgba(255,255,255,14)"
        surface_hover = "rgba(255,255,255,224)" if light else "rgba(255,255,255,25)"
        border = "rgba(32,47,76,31)" if light else "rgba(255,255,255,23)"
        accent = theme["accent"]
        self.setStyleSheet(
            f"""
            QScrollArea#newtab-page, QWidget#newtab-canvas, QWidget#newtab-shell {{
                border: none; background: transparent; color: {text};
                font-family: "Segoe UI Variable Text", "Segoe UI";
            }}
            QFrame#newtab-accent-line {{ background: {accent}; border-radius: 1px; }}
            QLabel#newtab-eyebrow {{ color: {muted}; font-size: 12px; font-weight: 650; letter-spacing: 2px; }}
            QLabel#newtab-greeting {{ color: {text}; font-size: 64px; font-weight: 600; letter-spacing: -2px; }}
            QLabel#newtab-intro {{ color: {muted}; font-size: 15px; }}
            QLabel#newtab-clock {{ color: {text}; font-size: 22px; font-weight: 600; }}
            QLabel#newtab-date, QLabel#newtab-saved {{ color: {muted}; font-size: 13px; }}
            QLabel#newtab-section-title {{ color: {text}; font-size: 13px; font-weight: 650; }}
            QLabel#newtab-footer {{ color: {muted}; font-size: 11px; }}
            QFrame#quick-access-card {{
                color: {text}; background: {surface}; border: 1px solid {border};
                border-radius: 14px;
            }}
            QFrame#quick-access-card:hover, QFrame#quick-access-card:focus {{
                background: {surface_hover}; border: 1px solid {accent};
            }}
            QLabel#quick-access-name {{ color: {text}; font-size: 12px; border: none; background: transparent; }}
            QLabel#quick-access-arrow {{ color: {muted}; font-size: 12px; border: none; background: transparent; }}
            QLabel#newtab-empty {{ color: {muted}; background: {surface}; border: 1px dashed {border}; border-radius: 14px; }}
            QScrollBar:vertical {{ width: 8px; background: transparent; margin: 2px; }}
            QScrollBar::handle:vertical {{ background: {border}; border-radius: 4px; min-height: 36px; }}
            QScrollBar::add-line:vertical, QScrollBar::sub-line:vertical {{ height: 0; }}
            """
        )

    def _reflow_cards(self) -> None:
        width = max(1, self._shell.width())
        columns = 5 if width >= 860 else 3 if width >= 560 else 2
        if columns == self._columns and self._grid.count() == len(self._cards):
            return
        self._columns = columns
        while self._grid.count():
            self._grid.takeAt(0)
        for index, card in enumerate(self._cards):
            self._grid.addWidget(card, index // columns, index % columns)
        for column in range(columns):
            self._grid.setColumnStretch(column, 1)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._shell.setFixedWidth(max(280, min(960, self.viewport().width() - 64)))
        self._reflow_cards()
