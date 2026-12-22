from typing import Optional

from PyQt6.QtCore import QObject, pyqtSignal, Qt, QPoint, QSize, QRectF
from PyQt6.QtGui import QIcon, QMouseEvent, QPainter
from PyQt6.QtWidgets import (
    QWidget, QHBoxLayout, QPushButton, QTabBar, QSizePolicy, QMenu,
)

from ui.icons import shell_icon
from ui.brand_surface import paint_onca_contours
from ui.theme import (
    ACCENT, BORDER_MED, SURFACE_1, SURFACE_3,
    TEXT_PRIMARY, TEXT_SECONDARY, TEXT_TERTIARY,
    _DEFAULT_CHROME_THEME,
)

MAX_TITLE_LEN = 28

# Dark context-menu style (matches ONCA theme)
_MENU_QSS = f"""
QMenu {{
    background: {SURFACE_1};
    border: 1px solid {BORDER_MED};
    border-radius: 10px;
    padding: 5px 0px;
    color: {TEXT_PRIMARY};
    font-size: 12px;
}}
QMenu::item {{
    padding: 7px 20px;
    border-radius: 5px;
    margin: 1px 4px;
    background: transparent;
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
    background: {BORDER_MED};
    margin: 4px 8px;
}}
"""


class _ShellTabBar(QTabBar):
    empty_area_double_clicked = pyqtSignal()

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
        self.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self.setFixedHeight(44)
        self._theme_name = _DEFAULT_CHROME_THEME
        self._programmatic_change = False
        self._setup_ui()
        self._connect_signals()

    def _setup_ui(self) -> None:
        layout = QHBoxLayout(self)
        layout.setContentsMargins(8, 0, 8, 0)
        layout.setSpacing(0)

        self._tab_bar = _ShellTabBar()
        self._tab_bar.setAccessibleName("Open tabs")
        self._tab_bar.setTabsClosable(True)
        self._tab_bar.setMovable(True)
        self._tab_bar.setExpanding(False)
        self._tab_bar.setUsesScrollButtons(True)
        self._tab_bar.setDrawBase(False)
        self._tab_bar.setElideMode(Qt.TextElideMode.ElideRight)
        # Keep the strip only as wide as its tabs so the new-tab control
        # follows the last visible tab.  ``Preferred`` still lets Qt shrink
        # the strip and expose its scroll buttons when tabs exceed the window.
        self._tab_bar.setSizePolicy(QSizePolicy.Policy.Preferred, QSizePolicy.Policy.Fixed)
        self._tab_bar.setFixedHeight(44)
        self._tab_bar.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        self._apply_tab_styles()

        self._new_btn = QPushButton()
        self._new_btn.setObjectName("new-tab-btn")
        self._new_btn.setFixedSize(32, 32)
        self._new_btn.setIcon(shell_icon("plus", TEXT_SECONDARY))
        self._new_btn.setIconSize(QSize(18, 18))
        self._new_btn.setAccessibleName("New tab")
        self._new_btn.setToolTip("New tab  (Ctrl+T)")
        self._new_btn.setCursor(Qt.CursorShape.PointingHandCursor)

        layout.addWidget(self._tab_bar, 0)
        layout.addSpacing(4)
        layout.addWidget(self._new_btn, 0)
        layout.addStretch(1)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        paint_onca_contours(
            painter, QRectF(self.rect()), self._theme_name, variant="strip"
        )

    def _apply_tab_styles(self, theme_name: str = _DEFAULT_CHROME_THEME) -> None:
        from ui.theme import (
            SURFACE_2, SURFACE_3, SURFACE_ACTIVE, TEXT_PRIMARY, TEXT_SECONDARY,
            CYAN, BORDER_STRONG, DANGER_DIM, FONT_FAMILY, adapt_qss,
        )
        qss = f"""
QTabBar {{
    background: transparent;
    border: none;
}}
QTabBar::tab {{
    background: transparent;
    color: {TEXT_SECONDARY};
    padding: 0px 18px;
    min-width: 128px;
    max-width: 240px;
    min-height: 32px;
    max-height: 32px;
    font-size: 12px;
    font-family: {FONT_FAMILY};
    font-weight: 400;
    border: 1px solid transparent;
    border-radius: 8px;
    margin: 5px 2px;
}}
QTabBar::tab:selected {{
    background: {SURFACE_2};
    color: {TEXT_PRIMARY};
    border: 1px solid {BORDER_STRONG};
    font-weight: 500;
}}
QTabBar::tab:hover:!selected {{
    background: {SURFACE_3};
    color: {TEXT_PRIMARY};
    border: 1px solid {BORDER_STRONG};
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
"""
        self._tab_bar.setStyleSheet(adapt_qss(qss, theme_name))

    def _connect_signals(self) -> None:
        def _on_current_changed(index: int) -> None:
            if self._programmatic_change:
                return
            tab_id = self._tab_bar.tabData(index)
            if tab_id is not None:
                self.tab_changed.emit(tab_id)

        def _on_close_requested(index: int) -> None:
            tab_id = self._tab_bar.tabData(index)
            if tab_id is not None:
                self.tab_close_requested.emit(tab_id)

        self._tab_bar.currentChanged.connect(_on_current_changed)
        self._tab_bar.tabCloseRequested.connect(_on_close_requested)
        self._tab_bar.customContextMenuRequested.connect(self._on_tab_context_menu)
        self._tab_bar.empty_area_double_clicked.connect(self.new_tab_requested)
        self._new_btn.clicked.connect(self.new_tab_requested)

    # ------------------------------------------------------------------
    # Right-click context menu
    # ------------------------------------------------------------------

    def _on_tab_context_menu(self, pos: QPoint) -> None:
        index = self._tab_bar.tabAt(pos)
        if index < 0:
            return
        tab_id = self._tab_bar.tabData(index)
        if tab_id is None:
            return

        total_tabs = self._tab_bar.count()
        is_last = (index == total_tabs - 1)

        menu = QMenu(self._tab_bar)
        menu.setStyleSheet(_MENU_QSS)

        dup_act = menu.addAction("Duplicate Tab")
        menu.addSeparator()
        close_act = menu.addAction("Close Tab")
        close_others_act = menu.addAction("Close Other Tabs")
        close_right_act  = menu.addAction("Close Tabs to the Right")

        # Disable when not applicable
        if total_tabs <= 1:
            close_others_act.setEnabled(False)
        if is_last:
            close_right_act.setEnabled(False)

        action = menu.exec(self._tab_bar.mapToGlobal(pos))
        if action is None:
            return
        if action == dup_act:
            self.tab_duplicate_requested.emit(tab_id)
        elif action == close_act:
            self.tab_close_requested.emit(tab_id)
        elif action == close_others_act:
            self.tab_close_others_requested.emit(tab_id)
        elif action == close_right_act:
            self.tab_close_right_requested.emit(tab_id)

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def add_tab(self, tab_id: int, title: str) -> None:
        index = self._tab_bar.addTab(self._truncate(title))
        self._tab_bar.setTabData(index, tab_id)
        self._tab_bar.setTabToolTip(index, title)

    def remove_tab(self, tab_id: int) -> None:
        index = self._find_index(tab_id)
        if index >= 0:
            self._tab_bar.removeTab(index)

    def update_tab_title(self, tab_id: int, title: str) -> None:
        index = self._find_index(tab_id)
        if index >= 0:
            self._tab_bar.setTabText(index, self._truncate(title))
            self._tab_bar.setTabToolTip(index, title)

    def update_tab_icon(self, tab_id: int, icon: QIcon) -> None:
        index = self._find_index(tab_id)
        if index >= 0:
            self._tab_bar.setTabIcon(index, icon)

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
        self._apply_tab_styles(theme_name)
        self.update()

    def get_tab_ids_after(self, tab_id: int) -> list[int]:
        """Return all tab IDs that appear after tab_id in the tab strip."""
        index = self._find_index(tab_id)
        if index < 0:
            return []
        result = []
        for i in range(index + 1, self._tab_bar.count()):
            tid = self._tab_bar.tabData(i)
            if tid is not None:
                result.append(tid)
        return result

    def get_all_tab_ids(self) -> list[int]:
        """Return all tab IDs in display order."""
        return [
            self._tab_bar.tabData(i)
            for i in range(self._tab_bar.count())
            if self._tab_bar.tabData(i) is not None
        ]

    def tab_ids(self) -> list[int]:
        return [
            self._tab_bar.tabData(index)
            for index in range(self._tab_bar.count())
            if self._tab_bar.tabData(index) is not None
        ]

    def _find_index(self, tab_id: int) -> int:
        for i in range(self._tab_bar.count()):
            if self._tab_bar.tabData(i) == tab_id:
                return i
        return -1

    def _truncate(self, title: str) -> str:
        return title[:MAX_TITLE_LEN] + "…" if len(title) > MAX_TITLE_LEN else title
