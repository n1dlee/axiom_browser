"""Native, instant New Tab surface.

The page deliberately does not use QWebEngineView.  A burst of hidden
WebEngine views can finish their DOM while Chromium has no native frame sink,
leaving an indefinitely blank surface when the tab is revisited.  This widget
keeps New Tab lightweight and deterministic; a real WebEngine view is created
only when the user navigates.
"""

from __future__ import annotations

from pathlib import Path

from PyQt6.QtCore import QEvent, QRect, QRectF, QSize, QSizeF, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QFont, QPainter, QPixmap, QResizeEvent
from PyQt6.QtWidgets import (
    QBoxLayout, QFrame, QHBoxLayout, QLabel, QScrollArea, QSizePolicy, QVBoxLayout, QWidget,
)

from ui.brand_surface import paint_launchpad
from ui.controls import ClickableFrame, IconLabel, TextIconButton, repolish, retint
from ui.newtab_panels import CustomizePanel, RecentPage, RecentPanel
from ui.omnibox import OmniboxInput
from ui.theme import _DEFAULT_CHROME_THEME, theme_tokens

_CONTENT_WIDTH = 1090
_HERO_WIDTH = 950
_SIDE_MARGIN = 40
_NARROW = 860
_IMAGE_SHADE = QColor(11, 13, 20, 168)
_QUICK_LINKS = (
    ("bookmark", "Bookmarks", "axiom://bookmarks"),
    ("history", "History", "axiom://history"),
    ("download", "Downloads", "axiom://downloads"),
    ("extensions", "Extensions", "axiom://extensions"),
    ("settings", "Settings", "axiom://settings"),
)


class _QuickLink(ClickableFrame):
    _TILE = QSize(69, 65)

    def __init__(self, icon: str, label: str) -> None:
        super().__init__(label)
        self.setObjectName("quick-link")
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 0)
        layout.setSpacing(12)
        tile = QLabel()
        tile.setObjectName("quick-tile")
        tile.setFixedSize(self._TILE)
        inner = QHBoxLayout(tile)
        inner.setContentsMargins(0, 0, 0, 0)
        inner.addWidget(IconLabel(icon, 28, "accent"), 0, Qt.AlignmentFlag.AlignCenter)
        name = QLabel(label)
        name.setObjectName("quick-name")
        layout.addStretch(1)
        layout.addWidget(tile, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addWidget(name, 0, Qt.AlignmentFlag.AlignHCenter)
        layout.addStretch(1)

    def event(self, event: QEvent) -> bool:
        if event.type() in (
            QEvent.Type.Enter, QEvent.Type.Leave, QEvent.Type.FocusIn, QEvent.Type.FocusOut,
        ):
            focused = event.type() == QEvent.Type.FocusIn or (
                event.type() == QEvent.Type.Leave and self.hasFocus()
            )
            hot = focused or event.type() == QEvent.Type.Enter
            self.setProperty("hot", "true" if hot else "false")
            for widget in (self, *self.findChildren(QLabel)):
                repolish(widget)
        return super().event(event)


class _Backdrop(QWidget):
    def __init__(self) -> None:
        super().__init__()
        self._theme_name = _DEFAULT_CHROME_THEME
        self._image = QPixmap()
        self._image_path = ""
        self._scaled = QPixmap()
        self._scaled_for = QSize()
        self.setAttribute(Qt.WidgetAttribute.WA_OpaquePaintEvent)

    def set_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name
        self._scaled_for = QSize()
        self.update()

    def set_image(self, path: str) -> None:
        if path == self._image_path:
            return
        self._image_path = path
        self._image = QPixmap(path) if path and Path(path).is_file() else QPixmap()
        self._scaled_for = QSize()
        self.update()

    def paintEvent(self, _event) -> None:
        painter = QPainter(self)
        bounds = self.rect()
        ratio = self.devicePixelRatioF()
        target = (QSizeF(bounds.size()) * ratio).toSize()
        # Hover effects repaint often, so the finished picture is kept.
        stale = self._scaled_for != target
        self._scaled_for = target
        if self._image.isNull():
            if stale:
                self._scaled = QPixmap(target)
                canvas = QPainter(self._scaled)
                paint_launchpad(canvas, QRectF(self._scaled.rect()), self._theme_name)
                canvas.end()
            painter.drawPixmap(bounds, self._scaled)
            return
        if stale:
            self._scaled = self._image.scaled(
                target, Qt.AspectRatioMode.KeepAspectRatioByExpanding,
                Qt.TransformationMode.SmoothTransformation,
            )
        source = QRect(
            (self._scaled.width() - target.width()) // 2,
            (self._scaled.height() - target.height()) // 2,
            target.width(), target.height(),
        )
        painter.drawPixmap(bounds, self._scaled, source)
        shade = QColor(_IMAGE_SHADE)
        if theme_tokens(self._theme_name)["mode"] == "light":
            shade = QColor(244, 245, 250, 190)
        painter.fillRect(bounds, shade)


class AxiomNewTabPage(QScrollArea):
    """Launch page used until a tab navigates to web content."""

    navigate_requested = pyqtSignal(str)
    suggestions_requested = pyqtSignal(str)
    suggestion_activated = pyqtSignal(object)
    theme_chosen = pyqtSignal(str)
    recent_toggled = pyqtSignal(bool)
    appearance_requested = pyqtSignal()

    def __init__(self, theme_name: str = _DEFAULT_CHROME_THEME, parent=None) -> None:
        super().__init__(parent)
        self.setObjectName("newtab-page")
        self.setFrameShape(QFrame.Shape.NoFrame)
        self.setWidgetResizable(True)
        self.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        self._theme_name = theme_name
        self._show_recent = True
        self._has_recent = False
        self._backdrop = _Backdrop()
        self._build()
        self.setWidget(self._backdrop)
        self.apply_theme(theme_name)

    def _build(self) -> None:
        outer = QVBoxLayout(self._backdrop)
        outer.setContentsMargins(_SIDE_MARGIN, 34, _SIDE_MARGIN, 72)
        outer.setSpacing(0)
        brand = QLabel("ONCA")
        brand.setObjectName("home-brand")
        brand_font = QFont(brand.font())
        brand_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 7)
        brand.setFont(brand_font)
        brand.setContentsMargins(7, 0, 0, 0)
        self._title = QLabel("Where to?")
        self._title.setObjectName("home-title")
        title_font = QFont(self._title.font())
        title_font.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, -2.4)
        self._title.setFont(title_font)
        self._brand_gap = QWidget()
        self._title_gap = QWidget()
        self._hero_gap = QWidget()

        outer.addStretch(5)
        outer.addWidget(brand, 0, Qt.AlignmentFlag.AlignHCenter)
        outer.addWidget(self._brand_gap)
        outer.addWidget(self._title, 0, Qt.AlignmentFlag.AlignHCenter)
        outer.addWidget(self._title_gap)
        outer.addWidget(self._build_hero(), 0, Qt.AlignmentFlag.AlignHCenter)
        outer.addWidget(self._hero_gap)
        outer.addWidget(self._build_bottom(), 0, Qt.AlignmentFlag.AlignHCenter)
        outer.addStretch(4)

        self._customize_btn = TextIconButton("sliders", "Customize")
        self._customize_btn.setParent(self._backdrop)
        self._customize_panel = CustomizePanel(self._backdrop)
        self._customize_btn.clicked.connect(self._toggle_customize)
        self._customize_panel.theme_chosen.connect(self.theme_chosen)
        self._customize_panel.recent_toggled.connect(self.recent_toggled)
        self._customize_panel.background_requested.connect(self.appearance_requested)

    def _build_hero(self) -> QFrame:
        self._hero = QFrame()
        self._hero.setObjectName("hero")
        self._hero.setFixedHeight(67)
        row = QHBoxLayout(self._hero)
        row.setContentsMargins(26, 0, 24, 0)
        row.setSpacing(17)
        self.search = OmniboxInput()
        self.search.setObjectName("hero-input")
        self.search.setPlaceholderText("Search the web or enter a URL")
        self.search.setFixedHeight(48)
        self.search.installEventFilter(self)
        row.addWidget(IconLabel("search", 25, "accent"))
        row.addWidget(self.search, 1)
        keys = QHBoxLayout()
        keys.setSpacing(4)
        for key in ("Ctrl", "K"):
            hint = QLabel(key)
            hint.setObjectName("key-hint")
            keys.addWidget(hint, 0, Qt.AlignmentFlag.AlignVCenter)
        row.addLayout(keys)
        self.search.navigate_requested.connect(self.navigate_requested)
        self.search.suggestions_requested.connect(self.suggestions_requested)
        self.search.suggestion_activated.connect(self.suggestion_activated)
        self.search.escape_pressed.connect(self.search.clear)
        return self._hero

    def _build_bottom(self) -> QWidget:
        self._bottom = QWidget()
        self._bottom_layout = QBoxLayout(QBoxLayout.Direction.LeftToRight, self._bottom)
        self._bottom_layout.setContentsMargins(0, 0, 0, 0)
        self._bottom_layout.setSpacing(38)
        quick = QWidget()
        links = QHBoxLayout(quick)
        links.setContentsMargins(0, 0, 0, 0)
        links.setSpacing(14)
        for icon, label, url in _QUICK_LINKS:
            link = _QuickLink(icon, label)
            link.activated.connect(lambda target=url: self.navigate_requested.emit(target))
            links.addWidget(link, 1)
        self._divider = QFrame()
        self._divider.setObjectName("quick-divider")
        self._divider.setFixedWidth(1)
        self._divider.setMinimumHeight(200)
        self._recent = RecentPanel()
        self._recent.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Maximum)
        self._recent.page_requested.connect(self.navigate_requested)
        self._recent.history_requested.connect(
            lambda: self.navigate_requested.emit("axiom://history")
        )
        self._recent.hide_requested.connect(lambda: self.recent_toggled.emit(False))
        self._bottom_layout.addWidget(quick, 13)
        self._bottom_layout.addWidget(self._divider)
        self._bottom_layout.addWidget(self._recent, 11)
        return self._bottom

    def refresh(
        self, recent: list[RecentPage], background_path: str = "", show_recent: bool = True,
    ) -> None:
        self._show_recent = show_recent
        self._has_recent = bool(recent) and show_recent
        self._backdrop.set_image(background_path)
        self._recent.set_pages(recent if show_recent else [], self._theme_name)
        self._customize_panel.show_state(self._theme_name, show_recent)
        self._arrange()

    def apply_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name
        self._backdrop.set_theme(theme_name)
        retint(self, theme_name)
        self._customize_panel.show_state(theme_name, self._show_recent)

    def focus_search(self) -> None:
        self.search.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self.search.selectAll()

    def eventFilter(self, watched, event) -> bool:
        if watched is self.search and event.type() in (
            QEvent.Type.FocusIn, QEvent.Type.FocusOut,
        ):
            focused = event.type() == QEvent.Type.FocusIn
            self._hero.setProperty("focused", "true" if focused else "false")
            repolish(self._hero)
        return super().eventFilter(watched, event)

    def resizeEvent(self, event: QResizeEvent) -> None:
        super().resizeEvent(event)
        self._arrange()

    def _arrange(self) -> None:
        """Fit type, spacing and the bottom row to the viewport."""
        view = self.viewport().size()
        available = max(280, view.width() - 2 * _SIDE_MARGIN)
        self._hero.setFixedWidth(min(available, _HERO_WIDTH))
        narrow = available < _NARROW
        self._recent.setVisible(self._has_recent)
        self._divider.setVisible(self._has_recent and not narrow)
        self._bottom_layout.setDirection(
            QBoxLayout.Direction.TopToBottom if narrow else QBoxLayout.Direction.LeftToRight
        )
        wide = _CONTENT_WIDTH if self._has_recent and not narrow else 560
        self._bottom.setFixedWidth(min(available, wide))

        # The global stylesheet sets every font size, so this one must be a rule too.
        size = max(42, min(round(view.width() * 0.043), 66))
        self._title.setStyleSheet(f"font-size: {size}px;")
        # Short windows give up air before they need a scroll bar.
        air = max(0.35, min((view.height() - 420) / 440, 1.0))
        for gap, size in ((self._brand_gap, 48), (self._title_gap, 42), (self._hero_gap, 50)):
            gap.setFixedHeight(round(size * air))
        self._place_corner_widgets()

    def _place_corner_widgets(self) -> None:
        width = max(self.viewport().width(), self._backdrop.width())
        height = max(self.viewport().height(), self._backdrop.minimumSizeHint().height())
        button = self._customize_btn
        button.adjustSize()
        button.move(width - button.width() - 27, height - button.height() - 23)
        panel = self._customize_panel
        panel.adjustSize()
        panel.move(width - panel.width() - 27, button.y() - panel.height() - 10)

    def _toggle_customize(self) -> None:
        panel = self._customize_panel
        panel.setVisible(panel.isHidden())
        self._place_corner_widgets()
        panel.raise_()
