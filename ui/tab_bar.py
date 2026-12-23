"""Tab strip: brand mark, tabs, new-tab button and window controls."""

from typing import Optional

from PyQt6.QtCore import QObject, QPoint, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QIcon, QMouseEvent
from PyQt6.QtWidgets import (
    QHBoxLayout, QSizePolicy, QStyle, QStyleOptionTab, QTabBar, QWidget,
)

from system.window_frame import FrameZone
from ui.brand_surface import BrandMark
from ui.controls import IconButton, ShellMenu, retint
from ui.icons import shell_icon
from ui.theme import _DEFAULT_CHROME_THEME, theme_tokens
from ui.window_controls import WindowControls

MAX_TITLE_LEN = 28
STRIP_HEIGHT = 46
_MIN_TAB_WIDTH = 96
_MAX_TAB_WIDTH = 240
_TAB_ICON = 15
_TAB_TOP = 6
_NO_BREAK_SPACE = "\u00a0"
_DEFAULT_ICON = "globe"


class _ShellTabBar(QTabBar):
    empty_area_double_clicked = pyqtSignal()
    middle_clicked = pyqtSignal(int)  # tab index

    def __init__(self) -> None:
        super().__init__()
        self._tab_width = _MAX_TAB_WIDTH

    def set_tab_width(self, width: int) -> None:
        if width != self._tab_width:
            self._tab_width = width
            # Setting the icon size is the public way to invalidate tab layout.
            self.setIconSize(self.iconSize())

    def tabSizeHint(self, _index: int) -> QSize:
        return QSize(self._tab_width, STRIP_HEIGHT)

    def minimumTabSizeHint(self, _index: int) -> QSize:
        return QSize(_MIN_TAB_WIDTH, STRIP_HEIGHT)

    def initStyleOption(self, option: QStyleOptionTab, index: int) -> None:
        super().initStyleOption(option, index)
        # Styled tabs always centre their text; padding it on the right with
        # no-break spaces starts every title next to its icon.
        area = self.style().subElementRect(
            QStyle.SubElement.SE_TabBarTabText, option, self
        ).width()
        metrics = option.fontMetrics
        spare = area - metrics.horizontalAdvance(option.text)
        option.text += _NO_BREAK_SPACE * max(
            0, spare // metrics.horizontalAdvance(_NO_BREAK_SPACE)
        )

    def mouseReleaseEvent(self, event: QMouseEvent) -> None:
        index = self.tabAt(event.position().toPoint())
        if event.button() == Qt.MouseButton.MiddleButton and index >= 0:
            self.middle_clicked.emit(index)
            event.accept()
            return
        super().mouseReleaseEvent(event)

    def mouseDoubleClickEvent(self, event: QMouseEvent) -> None:
        if (
            event.button() == Qt.MouseButton.LeftButton
            and self.tabAt(event.position().toPoint()) < 0
        ):
            self.empty_area_double_clicked.emit()
            event.accept()
            return
        super().mouseDoubleClickEvent(event)


class AxiomTabBar(QWidget):
    tab_changed = pyqtSignal(int)
    tab_close_requested = pyqtSignal(int)
    new_tab_requested = pyqtSignal()

    # Context-menu actions
    tab_duplicate_requested    = pyqtSignal(int)   # tab_id
    tab_close_others_requested = pyqtSignal(int)   # tab_id to keep
    tab_close_right_requested  = pyqtSignal(int)   # tab_id (close everything to its right)

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self.setObjectName("tab-strip")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(STRIP_HEIGHT)
        self._theme_name = _DEFAULT_CHROME_THEME
        self._programmatic_change = False
        # Tabs without a site icon, by the name of the shell icon they show.
        self._shell_icons: dict[int, str] = {}
        # Settings, history and the like exist only once.
        self._single_tabs: set[int] = set()
        self._setup_ui()
        self._connect_signals()

    def _setup_ui(self) -> None:
        layout = QHBoxLayout(self)
        layout.setContentsMargins(23, 0, 8, 0)
        layout.setSpacing(0)

        self._brand = BrandMark()

        self._tab_bar = _ShellTabBar()
        self._tab_bar.setAccessibleName("Open tabs")
        self._tab_bar.setMovable(True)
        self._tab_bar.setExpanding(False)
        self._tab_bar.setUsesScrollButtons(True)
        self._tab_bar.setDrawBase(False)
        self._tab_bar.setElideMode(Qt.TextElideMode.ElideRight)
        self._tab_bar.setIconSize(QSize(_TAB_ICON, _TAB_ICON))
        # Keep the strip only as wide as its tabs so the new-tab control
        # follows the last visible tab.  ``Preferred`` still lets Qt shrink
        # the strip and expose its scroll buttons when tabs exceed the window.
        self._tab_bar.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self._tab_bar.setFixedHeight(STRIP_HEIGHT)
        self._tab_bar.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)

        self._new_btn = IconButton(
            "plus", "New tab", "Ctrl+T", object_name="new-tab-btn", role="text_muted"
        )
        self.window_controls = WindowControls()
        self.window_controls.hide()

        layout.addWidget(self._brand)
        layout.addSpacing(25)
        layout.addWidget(self._tab_bar, 0)
        layout.addSpacing(4)
        layout.addWidget(self._new_btn, 0)
        layout.addStretch(1)
        layout.addSpacing(24)
        layout.addWidget(self.window_controls)

    def _connect_signals(self) -> None:
        self._tab_bar.currentChanged.connect(self._on_current_changed)
        self._tab_bar.customContextMenuRequested.connect(self._on_tab_context_menu)
        self._tab_bar.empty_area_double_clicked.connect(self.new_tab_requested)
        self._tab_bar.middle_clicked.connect(
            lambda index: self.tab_close_requested.emit(self._tab_bar.tabData(index))
        )
        self._new_btn.clicked.connect(self.new_tab_requested)

    def _on_current_changed(self, index: int) -> None:
        if self._programmatic_change:
            return
        tab_id = self._tab_bar.tabData(index)
        if tab_id is not None:
            self.tab_changed.emit(tab_id)

    def _on_tab_context_menu(self, pos: QPoint) -> None:
        index = self._tab_bar.tabAt(pos)
        tab_id = self._tab_bar.tabData(index) if index >= 0 else None
        if tab_id is None:
            return
        total_tabs = self._tab_bar.count()

        menu = ShellMenu(self)
        duplicate = menu.addAction("Duplicate tab")
        duplicate.setEnabled(tab_id not in self._single_tabs)
        menu.addSeparator()
        close = menu.addAction("Close tab")
        close_others = menu.addAction("Close other tabs")
        close_right = menu.addAction("Close tabs to the right")
        close_others.setEnabled(total_tabs > 1)
        close_right.setEnabled(index < total_tabs - 1)

        requests = {
            duplicate: self.tab_duplicate_requested,
            close: self.tab_close_requested,
            close_others: self.tab_close_others_requested,
            close_right: self.tab_close_right_requested,
        }
        chosen = menu.exec(self._tab_bar.mapToGlobal(pos))
        if chosen in requests:
            requests[chosen].emit(tab_id)

    def add_tab(self, tab_id: int, title: str) -> None:
        index = self._tab_bar.addTab(self._truncate(title))
        self._tab_bar.setTabData(index, tab_id)
        self._tab_bar.setTabToolTip(index, title)
        close = IconButton(
            "stop", "Close tab", object_name="tab-close", size=QSize(22, 22),
            icon_size=13, theme_name=self._theme_name,
        )
        close.setFocusPolicy(Qt.FocusPolicy.NoFocus)
        close.clicked.connect(lambda: self.tab_close_requested.emit(tab_id))
        # Qt centres the button in the whole strip, while a tab starts lower.
        holder = QWidget()
        holder_layout = QHBoxLayout(holder)
        holder_layout.setContentsMargins(0, _TAB_TOP, 10, 0)
        holder_layout.addWidget(close)
        holder.setFixedSize(32, 22 + _TAB_TOP)
        self._tab_bar.setTabButton(index, QTabBar.ButtonPosition.RightSide, holder)
        self.set_shell_icon(tab_id, _DEFAULT_ICON)
        self._fit_tabs()

    def remove_tab(self, tab_id: int) -> None:
        index = self._find_index(tab_id)
        self._shell_icons.pop(tab_id, None)
        self._single_tabs.discard(tab_id)
        if index >= 0:
            self._tab_bar.removeTab(index)
            self._fit_tabs()

    def update_tab_title(self, tab_id: int, title: str) -> None:
        index = self._find_index(tab_id)
        if index >= 0:
            self._tab_bar.setTabText(index, self._truncate(title))
            self._tab_bar.setTabToolTip(index, title)

    def update_tab_icon(self, tab_id: int, icon: QIcon) -> None:
        """Show a site's own icon."""
        index = self._find_index(tab_id)
        if index >= 0:
            self._shell_icons.pop(tab_id, None)
            self._tab_bar.setTabIcon(index, icon)

    def set_shell_icon(self, tab_id: int, name: str) -> None:
        """Show an ONCA icon in the accent colour."""
        index = self._find_index(tab_id)
        if index >= 0:
            self._shell_icons[tab_id] = name
            accent = theme_tokens(self._theme_name)["accent"]
            self._tab_bar.setTabIcon(index, shell_icon(name, accent, _TAB_ICON))

    def set_single(self, tab_id: int) -> None:
        """Mark a tab that cannot be duplicated."""
        self._single_tabs.add(tab_id)

    def set_active_tab(self, tab_id: int) -> None:
        index = self._find_index(tab_id)
        if index >= 0:
            self._programmatic_change = True
            try:
                self._tab_bar.setCurrentIndex(index)
            finally:
                self._programmatic_change = False

    def apply_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name
        self._brand.apply_theme(theme_name)
        retint(self, theme_name)
        for tab_id, name in tuple(self._shell_icons.items()):
            self.set_shell_icon(tab_id, name)

    def frame_zone(self, pos: QPoint) -> FrameZone:
        """Tell which part of the strip acts as the window's title bar."""
        if self.window_controls.is_maximize_at(self.mapToGlobal(pos)):
            return FrameZone.MAXIMIZE
        target = self.childAt(pos)
        if target is None or target is self._brand or target is self.window_controls:
            return FrameZone.CAPTION
        if target is self._tab_bar:
            on_tab = self._tab_bar.tabAt(self._tab_bar.mapFrom(self, pos)) >= 0
            return FrameZone.CONTENT if on_tab else FrameZone.CAPTION
        return FrameZone.CONTENT

    def get_tab_ids_after(self, tab_id: int) -> list[int]:
        """Return all tab IDs that appear after tab_id in the tab strip."""
        ids = self.tab_ids()
        return ids[ids.index(tab_id) + 1:] if tab_id in ids else []

    def tab_ids(self) -> list[int]:
        """Return all tab IDs in display order."""
        return [
            self._tab_bar.tabData(index)
            for index in range(self._tab_bar.count())
            if self._tab_bar.tabData(index) is not None
        ]

    def resizeEvent(self, event) -> None:
        super().resizeEvent(event)
        self._fit_tabs()

    def _fit_tabs(self) -> None:
        """Shrink tabs together before the strip starts to scroll."""
        count = self._tab_bar.count()
        if not count:
            return
        margins = self.layout().contentsMargins()
        taken = margins.left() + margins.right() + self._brand.sizeHint().width()
        taken += 25 + 4 + self._new_btn.width() + 24
        if not self.window_controls.isHidden():
            taken += self.window_controls.sizeHint().width()
        width = (self.width() - taken) // count
        self._tab_bar.set_tab_width(max(_MIN_TAB_WIDTH, min(width, _MAX_TAB_WIDTH)))

    def _find_index(self, tab_id: int) -> int:
        for index in range(self._tab_bar.count()):
            if self._tab_bar.tabData(index) == tab_id:
                return index
        return -1

    @staticmethod
    def _truncate(title: str) -> str:
        return title[:MAX_TITLE_LEN] + "…" if len(title) > MAX_TITLE_LEN else title
