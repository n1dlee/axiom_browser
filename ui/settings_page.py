"""ONCA Settings — a full browser tab at the stable axiom://settings URL."""

from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import QObject, QSize, Qt, pyqtSignal
from PyQt6.QtGui import QColor, QPainter
from PyQt6.QtWidgets import (
    QFrame, QHBoxLayout, QLabel, QPushButton, QScrollArea, QStackedWidget, QVBoxLayout,
    QWidget,
)

from core.adblock import AdBlockInterceptor
from storage.bookmarks_manager import BookmarksManager
from storage.history_manager import HistoryManager
from syncing.controller import SyncController
from system.settings_manager import SettingsManager
from ui.controls import IconLabel, SearchField, repolish, retint
from ui.icons import shell_icon
from ui.rows import Card, LinkRow, SettingRow
from ui.settings_section import SettingsSection
from ui.settings_sections import (
    AboutSection, AppearanceSection, BookmarksSection, PrivacySection, SearchSection,
    ShortcutsSection, StartupSection,
)
from ui.sync_section import AxiomSyncSection
from ui.theme import _DEFAULT_CHROME_THEME, theme_tokens

_NAV_WIDTH = 284
_CONTENT_WIDTH = 1000


class _SearchResults(QWidget):
    """Settings rows matching the search, each leading to its section."""

    result_chosen = pyqtSignal(str, object)  # section key, SettingRow

    def __init__(self) -> None:
        super().__init__()
        self._layout = QVBoxLayout(self)
        self._layout.setContentsMargins(0, 0, 0, 0)
        self._layout.setSpacing(24)
        heading = QLabel("Search results")
        heading.setObjectName("page-title")
        self._layout.addWidget(heading)
        self._card: QWidget | None = None

    def show_matches(
        self, matches: list[tuple[str, str, SettingRow]], query: str, theme_name: str,
    ) -> None:
        if self._card is not None:
            self._layout.removeWidget(self._card)
            self._card.hide()
            self._card.deleteLater()
        card = Card()
        for key, section_title, row in matches:
            link = LinkRow(row.title, section_title, IconLabel("chevron", 18, "accent", theme_name))
            link.activated.connect(lambda k=key, r=row: self.result_chosen.emit(k, r))
            card.add_row(link)
        if not matches:
            empty = QLabel(f"No settings match “{query}”.")
            empty.setObjectName("empty-state")
            empty.setTextFormat(Qt.TextFormat.PlainText)
            empty.setAlignment(Qt.AlignmentFlag.AlignCenter)
            card.add_row(empty)
        self._card = card
        self._layout.addWidget(card)


class _NavButton(QPushButton):
    def __init__(self, icon: str, label: str) -> None:
        super().__init__(f"  {label}")
        self.setObjectName("nav-item")
        self.setAccessibleName(label)
        self.setFixedHeight(41)
        self.setIconSize(QSize(18, 18))
        self.setCursor(Qt.CursorShape.PointingHandCursor)
        self._icon = icon
        self._active = False
        self._accent = QColor()

    def set_active(self, active: bool, theme_name: str) -> None:
        self._active = active
        self.setProperty("active", "true" if active else "false")
        repolish(self)
        self.apply_theme(theme_name)

    def apply_theme(self, theme_name: str) -> None:
        tokens = theme_tokens(theme_name)
        self._accent = QColor(tokens["accent"])
        role = "accent" if self._active else "text_secondary"
        self.setIcon(shell_icon(self._icon, tokens[role], 18))

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        if self._active:
            painter = QPainter(self)
            painter.setRenderHint(QPainter.RenderHint.Antialiasing)
            painter.setPen(Qt.PenStyle.NoPen)
            painter.setBrush(self._accent)
            painter.drawRoundedRect(0, (self.height() - 23) // 2, 3, 23, 1.5, 1.5)


class AxiomSettingsPage(QWidget):
    home_url_changed = pyqtSignal(str)
    search_engine_changed = pyqtSignal(str)
    adblock_toggled = pyqtSignal(bool)
    restore_session_toggled = pyqtSignal(bool)
    bookmarks_bar_toggled = pyqtSignal(bool)
    bookmarks_imported = pyqtSignal(list)
    background_path_changed = pyqtSignal(str)
    recent_toggled = pyqtSignal(bool)
    chrome_theme_changed = pyqtSignal(str)
    chrome_imported = pyqtSignal(object)
    history_cleared = pyqtSignal()

    def __init__(
        self,
        interceptor: AdBlockInterceptor,
        settings_mgr: SettingsManager,
        bookmarks_mgr: Optional[BookmarksManager] = None,
        history_mgr: Optional[HistoryManager] = None,
        sync_controller: Optional[SyncController] = None,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self.setObjectName("page")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self._theme_name = _DEFAULT_CHROME_THEME
        self._sections: dict[str, SettingsSection] = {}
        self._scrolls: dict[str, QScrollArea] = {}
        self._nav_buttons: dict[str, _NavButton] = {}
        self._active_key = ""

        self._privacy = PrivacySection(interceptor, history_mgr)
        self._appearance = AppearanceSection(settings_mgr)
        self._search_engine = SearchSection(settings_mgr)
        self._startup = StartupSection(settings_mgr)
        self._sync: AxiomSyncSection | None = None
        if sync_controller and bookmarks_mgr and history_mgr:
            self._sync = AxiomSyncSection(sync_controller, bookmarks_mgr, history_mgr)
            self._sync.chrome_imported.connect(self.chrome_imported)

        self._stack = QStackedWidget()
        self._nav_layout = QVBoxLayout()
        self._build_navigation(bookmarks_mgr)
        self._results = _SearchResults()
        self._results.result_chosen.connect(self._open_result)
        self._results_scroll = self._scroll_around(self._results)
        self._stack.addWidget(self._results_scroll)
        self._connect_sections()
        self._switch(next(iter(self._sections)))

    def _build_navigation(self, bookmarks: BookmarksManager | None) -> None:
        nav = QFrame()
        nav.setObjectName("settings-nav")
        nav.setFixedWidth(_NAV_WIDTH)
        layout = QVBoxLayout(nav)
        layout.setContentsMargins(16, 30, 16, 18)
        layout.setSpacing(0)
        title = QLabel("Settings")
        title.setObjectName("settings-title")
        title.setContentsMargins(10, 0, 0, 0)
        self._search = SearchField("Find a setting")
        self._search.textChanged.connect(self._on_search)
        layout.addWidget(title)
        layout.addSpacing(20)
        layout.addWidget(self._search)
        layout.addSpacing(18)
        self._nav_layout.setSpacing(3)
        layout.addLayout(self._nav_layout)
        layout.addStretch(1)

        if self._sync is not None:
            self._add_section("Sync", "user", self._sync)
        self._add_section("Privacy", "shield", self._privacy)
        self._add_section("Appearance", "palette", self._appearance)
        self._add_section("Search", "search", self._search_engine)
        self._add_section("Startup", "power", self._startup)
        self._add_divider()
        if bookmarks is not None:
            section = BookmarksSection(bookmarks)
            section.bookmarks_imported.connect(self.bookmarks_imported)
            self._add_section("Bookmarks", "bookmark", section)
        self._add_section("Shortcuts", "keyboard", ShortcutsSection())
        self._add_divider()
        self._add_section("About", "info", AboutSection())

        root = QHBoxLayout(self)
        root.setContentsMargins(0, 0, 0, 0)
        root.setSpacing(0)
        root.addWidget(nav)
        root.addWidget(self._stack, 1)

    def _add_section(self, key: str, icon: str, section: SettingsSection) -> None:
        button = _NavButton(icon, section.title)
        button.clicked.connect(lambda _checked=False: self.show_section(key))
        self._nav_layout.addWidget(button)
        self._nav_buttons[key] = button
        self._sections[key] = section
        self._scrolls[key] = self._scroll_around(section)
        self._stack.addWidget(self._scrolls[key])

    def _add_divider(self) -> None:
        line = QFrame()
        line.setObjectName("nav-divider")
        line.setFixedHeight(1)
        self._nav_layout.addSpacing(10)
        self._nav_layout.addWidget(line)
        self._nav_layout.addSpacing(10)

    @staticmethod
    def _scroll_around(content: QWidget) -> QScrollArea:
        content.setMaximumWidth(_CONTENT_WIDTH)
        body = QWidget()
        body.setObjectName("page-body")
        row = QHBoxLayout(body)
        row.setContentsMargins(54, 34, 54, 40)
        row.addWidget(content, 1000, Qt.AlignmentFlag.AlignTop)
        row.addStretch(1)
        scroll = QScrollArea()
        scroll.setWidgetResizable(True)
        scroll.setFrameShape(QFrame.Shape.NoFrame)
        scroll.setHorizontalScrollBarPolicy(Qt.ScrollBarPolicy.ScrollBarAlwaysOff)
        scroll.setWidget(body)
        return scroll

    def _connect_sections(self) -> None:
        self._privacy.adblock_toggled.connect(self.adblock_toggled)
        self._privacy.history_cleared.connect(self.history_cleared)
        self._appearance.chrome_theme_changed.connect(self.chrome_theme_changed)
        self._appearance.bookmarks_bar_toggled.connect(self.bookmarks_bar_toggled)
        self._appearance.recent_toggled.connect(self.recent_toggled)
        self._appearance.background_path_changed.connect(self.background_path_changed)
        self._search_engine.search_engine_changed.connect(self.search_engine_changed)
        self._startup.restore_session_toggled.connect(self.restore_session_toggled)
        self._startup.home_url_changed.connect(self.home_url_changed)

    def refresh(self, bookmarks_visible: bool) -> None:
        """Show the live values, for example after a sync or on tab switch."""
        self._privacy.refresh()
        self._appearance.refresh(bookmarks_visible)
        self._search_engine.refresh()
        self._startup.refresh()
        if self._sync is not None:
            self._sync.refresh()

    def show_section(self, name: str) -> bool:
        key = next((k for k in self._sections if k.casefold() == name.casefold()), None)
        if key is None:
            return False
        self._search.blockSignals(True)
        self._search.clear()
        self._search.blockSignals(False)
        self._switch(key)
        return True

    def active_section(self) -> str:
        return self._active_key

    def apply_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name
        retint(self, theme_name)
        for button in self._nav_buttons.values():
            button.apply_theme(theme_name)
        self._appearance.show_theme(theme_name)

    def _switch(self, key: str) -> None:
        self._active_key = key
        self._stack.setCurrentWidget(self._scrolls[key])
        self._mark_active(key)

    def _mark_active(self, active_key: str) -> None:
        for key, button in self._nav_buttons.items():
            button.set_active(key == active_key, self._theme_name)

    def _on_search(self, text: str) -> None:
        query = text.strip()
        if not query:
            self._switch(self._active_key)
            return
        words = query.casefold().split()
        matches = [
            (key, section.title, row)
            for key, section in self._sections.items()
            for row in section.rows
            if all(
                word in f"{section.title} {row.title} {row.description()}".casefold()
                for word in words
            )
        ]
        self._results.show_matches(matches, query, self._theme_name)
        self._stack.setCurrentWidget(self._results_scroll)
        self._mark_active("")

    def _open_result(self, key: str, row: SettingRow) -> None:
        self.show_section(key)
        self._scrolls[key].ensureWidgetVisible(row, 0, 120)
