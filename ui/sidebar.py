"""
ONCA workspace navigation — a legible, plugin-ready destination rail.

Layout (top → bottom):
  ┌──────┐
  │  ◆   │  Brand mark (non-interactive)
  │ ─── │  Separator
  │  ⊡   │  Bookmarks toggle
  │  ◷   │  History  (stub — ready for future)
  │  ↓   │  Downloads (stub — ready for future)
  │      │  ← flexible spacer
  │ [⬡]  │  Adblock indicator (live)
  │  ≡   │  Settings
  └──────┘
"""
from pathlib import Path

from PyQt6.QtCore import pyqtSignal, Qt, QSize, QRect, QRectF
from PyQt6.QtGui import (
    QPainter, QColor, QFont, QPixmap,
)
from PyQt6.QtWidgets import (
    QWidget, QVBoxLayout, QFrame, QPushButton, QSizePolicy, QLabel,
)

from core.adblock import AdBlockInterceptor
from ui.brand_surface import paint_onca_contours
from ui.icons import shell_icon
from ui.theme import (
    BORDER_MED, ACCENT, ACCENT_BRIGHT, TEXT_SECONDARY,
    TEXT_PRIMARY, SUCCESS, DANGER, FONT_FAMILY, theme_tokens,
    _DEFAULT_CHROME_THEME,
)

SIDEBAR_W = 184


# ---------------------------------------------------------------------------
# Brand mark widget
# ---------------------------------------------------------------------------

class _BrandMark(QWidget):
    """Compact ONCA mascot and wordmark for the expanded sidebar."""

    def __init__(self, parent=None):
        super().__init__(parent)
        self.setFixedHeight(64)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._accent = ACCENT
        self._primary = TEXT_PRIMARY
        self._secondary = TEXT_SECONDARY
        self._mascot = QPixmap(str(
            Path(__file__).parent.parent / "assets" / "onca.png"
        ))

    def paintEvent(self, _event):
        p = QPainter(self)
        p.setRenderHint(QPainter.RenderHint.Antialiasing)
        if not self._mascot.isNull():
            mark = self._mascot.scaled(
                QSize(38, 36), Qt.AspectRatioMode.KeepAspectRatio,
                Qt.TransformationMode.SmoothTransformation,
            )
            p.drawPixmap(6 + (38 - mark.width()) // 2, 14, mark)

        p.setPen(QColor(self._primary))
        wordmark = QFont(FONT_FAMILY.split(",")[0].strip("'"), 10)
        wordmark.setWeight(QFont.Weight.DemiBold)
        wordmark.setLetterSpacing(QFont.SpacingType.AbsoluteSpacing, 1.2)
        p.setFont(wordmark)
        p.drawText(QRect(49, 16, 82, 20), Qt.AlignmentFlag.AlignLeft, "ONCA")
        p.setPen(QColor(self._secondary))
        meta = QFont(FONT_FAMILY.split(",")[0].strip("'"), 7)
        p.setFont(meta)
        p.drawText(QRect(49, 34, 110, 14), Qt.AlignmentFlag.AlignLeft, "WORKSPACE BROWSER")

        p.end()

    def apply_theme(self, theme_name: str) -> None:
        tokens = theme_tokens(theme_name)
        self._accent = tokens["accent"]
        self._primary = tokens["text_primary"]
        self._secondary = tokens["text_secondary"]
        self.update()

# ---------------------------------------------------------------------------
# Sidebar icon button
# ---------------------------------------------------------------------------

class _SidebarButton(QPushButton):
    def __init__(self, icon_name: str, label: str, shortcut: str = "", parent=None):
        super().__init__(parent)
        self.setObjectName("sidebar-btn")
        self.setFixedSize(SIDEBAR_W, 42)
        self._icon_name = icon_name
        self._label = label
        self.setText(label)
        self.setIconSize(QSize(18, 18))
        self.setAccessibleName(label)
        self.setToolTip(f"{label}  ({shortcut})" if shortcut else label)
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._active = False
        self._active_color = ACCENT_BRIGHT
        self._inactive_color = TEXT_SECONDARY
        self._refresh_icon()

    def set_compact(self, compact: bool) -> None:
        self.setProperty("compact", "true" if compact else "false")
        self.setText("" if compact else self._label)
        self.setFixedSize(56 if compact else SIDEBAR_W, 42)
        self.style().unpolish(self)
        self.style().polish(self)

    def set_active(self, active: bool):
        self._active = active
        self.setProperty("active", "true" if active else "false")
        self.setChecked(active)
        self._refresh_icon()
        # Force style refresh
        self.style().unpolish(self)
        self.style().polish(self)
        self.update()

    def _refresh_icon(self) -> None:
        color = self._active_color if self._active else self._inactive_color
        self.setIcon(shell_icon(self._icon_name, color))

    def set_active_color(self, color: str) -> None:
        self._active_color = color
        self._refresh_icon()

    def set_theme_colors(self, inactive: str, active: str) -> None:
        self._inactive_color = inactive
        self._active_color = active
        self._refresh_icon()


# ---------------------------------------------------------------------------
# Adblock sidebar button (custom-painted)
# ---------------------------------------------------------------------------

class _AdblockSidebarBtn(QPushButton):
    toggled_adblock = pyqtSignal(bool)

    def __init__(self, interceptor: AdBlockInterceptor, parent=None):
        super().__init__(parent)
        self.setObjectName("adblock-btn")
        self.setFixedSize(SIDEBAR_W, 42)
        self.setText("Privacy shield")
        self.setIconSize(QSize(18, 18))
        self.setToolTip("Adblock: ON\nClick to toggle")
        self.setAccessibleName("Ad blocker enabled")
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._interceptor = interceptor
        self.clicked.connect(self._on_click)

        from PyQt6.QtCore import QTimer
        self._timer = QTimer(self)
        self._timer.setInterval(2000)
        self._timer.timeout.connect(self._refresh_state)
        self._timer.start()
        self._refresh_state()

    def set_compact(self, compact: bool) -> None:
        self.setProperty("compact", "true" if compact else "false")
        self.setText("" if compact else "Privacy shield")
        self.setFixedSize(56 if compact else SIDEBAR_W, 42)
        self.style().unpolish(self)
        self.style().polish(self)

    def _on_click(self):
        new_state = not self._interceptor.enabled
        self._interceptor.enabled = new_state
        self.toggled_adblock.emit(new_state)
        self._refresh_state()

    def _refresh_state(self):
        enabled = self._interceptor.enabled
        count = self._interceptor.blocked_count
        self.setIcon(shell_icon("shield", SUCCESS if enabled else DANGER))
        status = "On" if enabled else "Off"
        self.setToolTip(
            f"Privacy shield: {status}"
            + (f" · {count} blocked" if count else "")
            + "\nClick to toggle"
        )
        status = "enabled" if self._interceptor.enabled else "disabled"
        self.setAccessibleName(f"Ad blocker {status}")
        self.setAccessibleDescription(
            f"{self._interceptor.blocked_count} requests blocked in this session"
        )
        self.update()


# ---------------------------------------------------------------------------
# Sidebar separator
# ---------------------------------------------------------------------------

def _make_sep() -> QFrame:
    sep = QFrame()
    sep.setObjectName("sidebar-sep")
    sep.setFrameShape(QFrame.Shape.HLine)
    sep.setFixedHeight(1)
    return sep


# ---------------------------------------------------------------------------
# Main sidebar widget
# ---------------------------------------------------------------------------

class AxiomSidebar(QWidget):
    bookmarks_toggled = pyqtSignal(bool)   # True = show, False = hide
    settings_requested = pyqtSignal()
    adblock_toggled = pyqtSignal(bool)
    # stubs for future
    history_requested = pyqtSignal()
    downloads_requested = pyqtSignal()
    extensions_requested = pyqtSignal()
    collapsed_changed = pyqtSignal(bool)

    def __init__(self, interceptor: AdBlockInterceptor, parent=None):
        super().__init__(parent)
        self.setObjectName("sidebar")
        self.setFixedWidth(SIDEBAR_W)
        self.setSizePolicy(QSizePolicy.Policy.Fixed, QSizePolicy.Policy.Expanding)

        self._interceptor = interceptor
        self._bookmarks_active = False
        self._collapsed = False
        self._theme_name = _DEFAULT_CHROME_THEME
        self._setup_ui()

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        paint_onca_contours(
            painter, QRectF(self.rect()), self._theme_name, variant="rail"
        )

    def _setup_ui(self):
        layout = QVBoxLayout(self)
        layout.setContentsMargins(0, 0, 0, 8)
        layout.setSpacing(0)

        # Brand mark with a persistent collapse/expand affordance.
        self._header = QWidget()
        self._header.setFixedHeight(64)
        self._brand = _BrandMark(self._header)
        self._collapse_btn = QPushButton(self._header)
        self._collapse_btn.setObjectName("sidebar-collapse")
        self._collapse_btn.setFixedSize(40, 40)
        self._collapse_btn.setIcon(shell_icon("collapse-left", TEXT_SECONDARY))
        self._collapse_btn.setIconSize(QSize(17, 17))
        self._collapse_btn.setToolTip("Collapse sidebar  (Ctrl+\\)")
        self._collapse_btn.setAccessibleName("Collapse sidebar")
        self._collapse_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._collapse_btn.clicked.connect(self.toggle_collapsed)
        layout.addWidget(self._header)

        self._section = QLabel("LIBRARY")
        self._section.setObjectName("sidebar-section")
        layout.addWidget(self._section)

        # ── Top section ──────────────────────────────
        self._bookmarks_btn = _SidebarButton(
            "bookmark", "Bookmarks bar", "Ctrl+Shift+B"
        )
        self._bookmarks_btn.set_active(False)

        self._history_btn = _SidebarButton("history", "History", "Ctrl+H")
        self._downloads_btn = _SidebarButton("download", "Downloads", "Ctrl+J")
        self._extensions_btn = _SidebarButton("extensions", "Extensions")

        for btn in (
            self._bookmarks_btn,
            self._history_btn,
            self._downloads_btn,
            self._extensions_btn,
        ):
            layout.addWidget(btn)

        # Spacer
        layout.addStretch(1)

        # ── Bottom section ────────────────────────────
        layout.addWidget(_make_sep())

        self._adblock_btn = _AdblockSidebarBtn(self._interceptor)
        layout.addWidget(self._adblock_btn)

        self._settings_btn = _SidebarButton("settings", "Settings")
        layout.addWidget(self._settings_btn)

        # Connect
        self._bookmarks_btn.clicked.connect(self._on_bookmarks_clicked)
        self._history_btn.clicked.connect(self.history_requested)
        self._downloads_btn.clicked.connect(self.downloads_requested)
        self._extensions_btn.clicked.connect(self.extensions_requested)
        self._adblock_btn.toggled_adblock.connect(self.adblock_toggled)
        self._settings_btn.clicked.connect(self.settings_requested)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def set_bookmarks_active(self, active: bool):
        self._bookmarks_active = active
        self._bookmarks_btn.set_active(active)

    def is_collapsed(self) -> bool:
        return self._collapsed

    def toggle_collapsed(self) -> None:
        self.set_collapsed(not self._collapsed)

    def set_collapsed(self, collapsed: bool, *, emit: bool = True) -> None:
        collapsed = bool(collapsed)
        if collapsed == self._collapsed and self.property("compact") is not None:
            return
        self._collapsed = collapsed
        self.setProperty("compact", "true" if collapsed else "false")
        self.setFixedWidth(56 if collapsed else SIDEBAR_W)
        self._brand.setVisible(not collapsed)
        self._section.setVisible(not collapsed)
        for button in (
            self._bookmarks_btn,
            self._history_btn,
            self._downloads_btn,
            self._extensions_btn,
            self._settings_btn,
        ):
            button.set_compact(collapsed)
        self._adblock_btn.set_compact(collapsed)

        tokens = theme_tokens(self._theme_name)
        icon_name = "expand-right" if collapsed else "collapse-left"
        label = "Expand sidebar" if collapsed else "Collapse sidebar"
        self._collapse_btn.setIcon(shell_icon(icon_name, tokens["text_secondary"]))
        self._collapse_btn.setToolTip(f"{label}  (Ctrl+\\)")
        self._collapse_btn.setAccessibleName(label)
        self.style().unpolish(self)
        self.style().polish(self)
        self._position_header_children()
        if emit:
            self.collapsed_changed.emit(collapsed)

    def set_adblock_enabled(self, enabled: bool):
        self._interceptor.enabled = enabled
        self._adblock_btn._refresh_state()

    def set_active_section(self, section: str | None) -> None:
        """Highlight the active top-level destination in the rail."""
        buttons = {
            "history": self._history_btn,
            "downloads": self._downloads_btn,
            "extensions": self._extensions_btn,
            "settings": self._settings_btn,
        }
        for name, button in buttons.items():
            button.set_active(name == section)

    def apply_icon_theme(self, active_color: str) -> None:
        for button in (
            self._bookmarks_btn,
            self._history_btn,
            self._downloads_btn,
            self._extensions_btn,
            self._settings_btn,
        ):
            button.set_active_color(active_color)

    def apply_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name
        tokens = theme_tokens(theme_name)
        self._brand.apply_theme(theme_name)
        for button in (
            self._bookmarks_btn,
            self._history_btn,
            self._downloads_btn,
            self._extensions_btn,
            self._settings_btn,
        ):
            button.set_theme_colors(tokens["text_secondary"], tokens["accent_bright"])
        icon_name = "expand-right" if self._collapsed else "collapse-left"
        self._collapse_btn.setIcon(shell_icon(icon_name, tokens["text_secondary"]))
        self.update()

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._position_header_children()

    def _position_header_children(self) -> None:
        self._brand.setGeometry(0, 0, self.width(), 64)
        x = 8 if self._collapsed else max(8, self.width() - 48)
        self._collapse_btn.setGeometry(x, 12, 40, 40)

    def settings_btn_widget(self) -> QPushButton:
        return self._settings_btn

    # ------------------------------------------------------------------
    # Slots
    # ------------------------------------------------------------------

    def _on_bookmarks_clicked(self):
        self._bookmarks_active = not self._bookmarks_active
        self._bookmarks_btn.set_active(self._bookmarks_active)
        self.bookmarks_toggled.emit(self._bookmarks_active)
