"""The sections of the settings page, one class each."""

from __future__ import annotations

from collections.abc import Callable

from PyQt6.QtCore import Qt, pyqtSignal
from PyQt6.QtWidgets import QFileDialog, QGridLayout, QLabel, QLineEdit, QVBoxLayout, QWidget

from core.adblock import AdBlockInterceptor
from storage.bookmarks_manager import BookmarksManager
from storage.history_manager import HistoryManager
from system.settings_manager import DEFAULT_SETTINGS, SettingsManager
from system.version import ONCA_VERSION
from ui.controls import SelectBox, Swatch, confirm
from ui.rows import SettingRow
from ui.settings_section import (
    SettingsSection, action_button, button_group, button_row, toggle_row,
)
from ui.theme import CHROME_THEMES, _DEFAULT_CHROME_THEME

_SEARCH_ENGINES = {
    "Google": "https://www.google.com/search?q={}",
    "DuckDuckGo": "https://duckduckgo.com/?q={}",
    "Bing": "https://www.bing.com/search?q={}",
    "Yandex": "https://yandex.ru/search/?text={}",
}
_DEFAULT_HOME = DEFAULT_SETTINGS["startup"]["home_url"]
_NO_IMAGE = "No image selected"
_SWATCH_COLUMNS = 6
_SHORTCUTS = (
    ("Tabs", "layers", (
        ("Open a new tab", "Ctrl+T"),
        ("Close the current tab", "Ctrl+W"),
        ("Reopen the last closed tab", "Ctrl+Shift+T"),
        ("Next or previous tab", "Ctrl+Tab / Ctrl+Shift+Tab"),
        ("Search open tabs", "Ctrl+Shift+A"),
    )),
    ("Pages", "browser", (
        ("Search or enter an address", "Ctrl+L / Ctrl+K / F6"),
        ("Go back or forward", "Alt+Left / Alt+Right"),
        ("Reload or stop loading", "F5"),
        ("Find on the page", "Ctrl+F"),
        ("Zoom in, out or reset", "Ctrl++ / Ctrl+- / Ctrl+0"),
        ("Print the page", "Ctrl+P"),
    )),
    ("Browser", "keyboard", (
        ("Bookmark the current page", "Ctrl+D"),
        ("Show or hide the bookmarks bar", "Ctrl+Shift+B"),
        ("Open bookmarks", "Ctrl+Shift+O"),
        ("Open history", "Ctrl+H"),
        ("Open downloads", "Ctrl+J"),
        ("Open the command palette", "Ctrl+Shift+P"),
        ("Open developer tools", "F12"),
    )),
)


class PrivacySection(SettingsSection):
    adblock_toggled = pyqtSignal(bool)
    history_cleared = pyqtSignal()

    def __init__(self, interceptor: AdBlockInterceptor, history: HistoryManager | None) -> None:
        super().__init__("Privacy and security", "Control what sites load and what ONCA remembers.")
        self._interceptor = interceptor
        self._history = history
        adblock_row, self._adblock = toggle_row(
            "shield", "Block ads and trackers",
            "Requests to known advertising and tracking hosts are stopped.",
            interceptor.enabled, self.adblock_toggled.emit,
        )
        self._count_row = button_row(
            "layers", "Blocked requests", "", "Reset counter", self._reset_count,
        )
        self.add_group("Protection", (adblock_row, self._count_row))
        if history is not None:
            self._history_row = button_row(
                "history", "Clear browsing history",
                "Removes every visited page saved by ONCA on this computer.",
                "Clear history", self._clear_history, "danger-btn",
            )
            self.add_group("Browsing data", (self._history_row,))
        self.refresh()

    def refresh(self) -> None:
        self._adblock.set_checked_silently(self._interceptor.enabled)
        self._count_row.set_description(
            f"{self._interceptor.blocked_count:,} blocked since the counter was last reset."
        )

    def _reset_count(self) -> None:
        self._interceptor.reset_count()
        self.refresh()

    def _clear_history(self) -> None:
        if confirm(self, "Clear history?", "Every visited page will be removed from ONCA."):
            self._history.clear()
            self._history_row.set_description("Browsing history is empty.", "success")
            self.history_cleared.emit()


class AppearanceSection(SettingsSection):
    chrome_theme_changed = pyqtSignal(str)
    bookmarks_bar_toggled = pyqtSignal(bool)
    recent_toggled = pyqtSignal(bool)
    background_path_changed = pyqtSignal(str)

    def __init__(self, settings: SettingsManager) -> None:
        super().__init__("Appearance", "Make ONCA look the way you like.")
        self._settings = settings
        theme_row = SettingRow("palette", "Color theme", "Applied right away to the whole browser.")
        self._swatches = {name: Swatch(name) for name in CHROME_THEMES}
        theme_row.add_content(self._build_swatches())
        bar_row, self._bar = toggle_row(
            "bookmark", "Show bookmarks bar", "Keep saved pages under the address bar.",
            False, self.bookmarks_bar_toggled.emit,
        )
        self.add_group("Browser", (theme_row, bar_row))

        recent_row, self._recent = toggle_row(
            "history", "Show recently visited pages", "Continue browsing from a new tab.",
            True, self.recent_toggled.emit,
        )
        self._image_row = SettingRow("image", "Background image", _NO_IMAGE)
        self._clear_image = action_button("Remove", self._remove_image, "danger-btn")
        self._image_row.add_control(button_group(
            action_button("Choose image…", self._pick_image), self._clear_image,
        ))
        self.add_group("New tab", (recent_row, self._image_row))

    def _build_swatches(self) -> QWidget:
        grid_widget = QWidget()
        grid = QGridLayout(grid_widget)
        grid.setContentsMargins(0, 0, 0, 0)
        grid.setHorizontalSpacing(6)
        grid.setVerticalSpacing(10)
        for index, (name, swatch) in enumerate(self._swatches.items()):
            swatch.clicked.connect(lambda _checked=False, n=name: self.chrome_theme_changed.emit(n))
            caption = QLabel(name)
            caption.setObjectName("row-desc")
            cell = QVBoxLayout()
            cell.setSpacing(3)
            cell.addWidget(swatch, 0, Qt.AlignmentFlag.AlignHCenter)
            cell.addWidget(caption, 0, Qt.AlignmentFlag.AlignHCenter)
            grid.addLayout(cell, index // _SWATCH_COLUMNS, index % _SWATCH_COLUMNS)
        grid.setColumnStretch(_SWATCH_COLUMNS, 1)
        return grid_widget

    def refresh(self, bookmarks_visible: bool) -> None:
        self._bar.set_checked_silently(bookmarks_visible)
        self._recent.set_checked_silently(self._settings.get("newtab.show_recent", True))
        self._show_image(self._settings.get("theme.background_path", ""))
        self.show_theme(self._settings.get("ui.chrome_theme", _DEFAULT_CHROME_THEME))

    def show_theme(self, theme_name: str) -> None:
        for name, swatch in self._swatches.items():
            swatch.set_selected(name == theme_name)

    def _show_image(self, path: str) -> None:
        self._image_row.set_description(path or _NO_IMAGE)
        self._clear_image.setEnabled(bool(path))

    def _pick_image(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Choose background image", "",
            "Images (*.png *.jpg *.jpeg *.webp *.gif);;All files (*)",
        )
        if path:
            self._show_image(path)
            self.background_path_changed.emit(path)

    def _remove_image(self) -> None:
        self._show_image("")
        self.background_path_changed.emit("")


class SearchSection(SettingsSection):
    search_engine_changed = pyqtSignal(str)

    def __init__(self, settings: SettingsManager) -> None:
        super().__init__("Search engine", "Choose where searches from the address bar go.")
        self._settings = settings
        self._engines = SelectBox("Search engine")
        self._engines.addItems(_SEARCH_ENGINES)
        row = SettingRow(
            "search", "Default search engine", "Used by the address bar and the new tab page.",
        )
        row.add_control(self._engines)
        self.add_group("", (row,))
        self.refresh()
        self._engines.currentTextChanged.connect(
            lambda name: self.search_engine_changed.emit(_SEARCH_ENGINES[name])
        )

    def refresh(self) -> None:
        current = self._settings.get("search.engine_url", "")
        for name, url in _SEARCH_ENGINES.items():
            if url == current:
                self._engines.blockSignals(True)
                self._engines.setCurrentText(name)
                self._engines.blockSignals(False)


class StartupSection(SettingsSection):
    restore_session_toggled = pyqtSignal(bool)
    home_url_changed = pyqtSignal(str)

    def __init__(self, settings: SettingsManager) -> None:
        super().__init__("On startup", "Choose what opens when ONCA starts.")
        self._settings = settings
        restore_row, self._restore = toggle_row(
            "power", "Restore previous tabs", "Continue where you left off.",
            True, self.restore_session_toggled.emit,
        )
        self._home_row = SettingRow(
            "globe", "Home page", "Opens in place of ONCA pages when tabs are restored.",
        )
        self._home = QLineEdit()
        self._home.setObjectName("setting-input")
        self._home.setAccessibleName("Home page address")
        self._home.setPlaceholderText(_DEFAULT_HOME)
        self._home.setFixedWidth(230)
        self._home.returnPressed.connect(self._save_home)
        self._home_row.add_control(self._home)
        self._home_row.add_control(action_button("Save", self._save_home))
        self.add_group("", (restore_row, self._home_row))
        self.refresh()

    def refresh(self) -> None:
        self._restore.set_checked_silently(self._settings.get("startup.restore_session", True))
        if not self._home.hasFocus():
            self._home.setText(self._settings.get("startup.home_url", _DEFAULT_HOME))

    def _save_home(self) -> None:
        url = self._home.text().strip()
        if url:
            self.home_url_changed.emit(url)
            self._home_row.set_description("Home page saved.", "success")


class BookmarksSection(SettingsSection):
    bookmarks_imported = pyqtSignal(list)

    def __init__(self, bookmarks: BookmarksManager) -> None:
        super().__init__("Bookmarks", "Bring saved pages in or take them with you.")
        self._bookmarks = bookmarks
        self._chrome_row = button_row(
            "browser", "Import from Chrome",
            "Reads the bookmarks file on this computer. Duplicates are skipped.",
            "Import", self._import_chrome,
        )
        self._html_row = button_row(
            "folder", "Import from an HTML file",
            "Works with files exported by Chrome, Firefox, Edge and Safari.",
            "Choose file…", self._import_html,
        )
        self._export_row = button_row(
            "download", "Export bookmarks", "Saves an HTML file that any browser can import.",
            "Export…", self._export_html,
        )
        self.add_group("Import", (self._chrome_row, self._html_row))
        self.add_group("Export", (self._export_row,))

    def _import_chrome(self) -> None:
        self._import(self._chrome_row, self._bookmarks.import_from_chrome)

    def _import_html(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Open bookmarks file", "", "HTML bookmark files (*.html *.htm);;All files (*)",
        )
        if path:
            self._import(self._html_row, lambda: self._bookmarks.import_from_html(path))

    def _import(self, row: SettingRow, load: Callable[[], list]) -> None:
        try:
            added = load()
        except (OSError, ValueError) as exc:
            row.set_description(f"Import failed: {exc}", "danger")
            return
        if not added:
            row.set_description("Nothing new: every bookmark is already in ONCA.")
            return
        noun = "item" if len(added) == 1 else "items"
        row.set_description(f"Imported {len(added)} new {noun}.", "success")
        self.bookmarks_imported.emit(added)

    def _export_html(self) -> None:
        path, _ = QFileDialog.getSaveFileName(
            self, "Export bookmarks", "onca_bookmarks.html", "HTML files (*.html);;All files (*)",
        )
        if not path:
            return
        try:
            count = self._bookmarks.export_to_html(path)
        except OSError as exc:
            self._export_row.set_description(f"Export failed: {exc}", "danger")
            return
        self._export_row.set_description(f"Exported {count} bookmarks to {path}", "success")


class ShortcutsSection(SettingsSection):
    def __init__(self) -> None:
        super().__init__("Shortcuts", "Every keyboard shortcut in ONCA.")
        for heading, icon, shortcuts in _SHORTCUTS:
            rows = []
            for title, keys in shortcuts:
                row = SettingRow(icon, title)
                label = QLabel(keys)
                label.setObjectName("shortcut-key")
                row.add_control(label)
                rows.append(row)
            self.add_group(heading, rows)


class AboutSection(SettingsSection):
    def __init__(self) -> None:
        super().__init__("About ONCA", "The browser and the technology behind it.")
        rows = []
        for icon, title, value in (
            ("info", "Version", ONCA_VERSION),
            ("globe", "Engine", "Chromium via Qt WebEngine"),
            ("chip", "Interface", "PyQt6"),
        ):
            row = SettingRow(icon, title)
            label = QLabel(value)
            label.setObjectName("row-value")
            row.add_control(label)
            rows.append(row)
        self.add_group("", rows)
