import base64
import logging
import os
from pathlib import Path
from typing import Optional
from urllib.parse import urlsplit

from PyQt6.QtCore import QBuffer, QIODeviceBase, QTimer, QUrl, Qt
from PyQt6.QtGui import QCloseEvent, QKeySequence, QShortcut, QIcon, QPixmap
from PyQt6.QtWebEngineCore import QWebEngineDownloadRequest, QWebEnginePage
from PyQt6.QtPrintSupport import QPrintDialog, QPrinter
from PyQt6.QtWidgets import (
    QInputDialog, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QStackedWidget, QSplitter, QDialog, QMessageBox,
)

from core.engine import BrowserEngine
from core.tab_manager import TabManager
from core.navigation import NavigationManager
from core.commands import Command, CommandRegistry
from core.suggestions import (
    OmniboxCandidate, OmniboxSuggestion, rank_omnibox_suggestions,
)
from core.adblock import AdBlockInterceptor
from syncing.controller import SyncController
from storage.cache_manager import CacheManager
from storage.history_manager import HistoryManager
from storage.downloads_manager import (
    DownloadsManager, DownloadStatus, unique_download_name,
)
from storage.session_manager import SessionManager, TabSession
from storage.visit_recorder import VisitRecorder
from storage.bookmarks_manager import BookmarksManager
from system.settings_manager import SettingsManager
from system.window_chrome import apply_native_window_chrome
from system.resource_manager import ResourceManager
from system.favicon_manager import FaviconManager
from system.brand import BRAND_NAME, LEGACY_DATA_DIR
from ui.tab_bar import AxiomTabBar
from ui.address_bar import AxiomAddressBar
from ui.find_bar import AxiomFindBar
from ui.content_view import AxiomContentView
from ui.bookmarks_bar import AxiomBookmarksBar
from ui.devtools_panel import AxiomDevToolsPanel
from ui.settings_page import AxiomSettingsPage
from ui.history_page import AxiomHistoryPage
from ui.downloads_page import AxiomDownloadsPage
from ui.download_bar import AxiomDownloadBar
from ui.sidebar import AxiomSidebar
from ui.theme import build_global_qss, _DEFAULT_CHROME_THEME, theme_tokens
from ui.newtab_widget import AxiomNewTabPage
from ui.command_palette import AxiomCommandPalette, TabPaletteEntry
from ui.panel_host import AxiomPanelHost, PanelContribution
from ui.plugin_center import AxiomPluginCenter
from ui.plugin_panel import AxiomPluginPanel
from plugins.manager import PluginManager
from plugins.runtime import PluginRuntimeError

_log = logging.getLogger(__name__)
_ICON_PATH = Path(__file__).parent.parent / "assets" / "onca.png"

_SPECIAL_URLS = frozenset({
    "axiom://settings", "axiom://history", "axiom://downloads",
    "axiom://extensions",
})


def _downloads_dir() -> str:
    return os.path.join(os.path.expanduser("~"), "Downloads")


def _data_path(filename: str) -> str:
    if os.name == "nt":
        base = os.environ.get("APPDATA", os.path.expanduser("~"))
    else:
        base = os.path.join(os.path.expanduser("~"), ".local", "share")
    data_dir = os.path.join(base, LEGACY_DATA_DIR)
    os.makedirs(data_dir, exist_ok=True)
    return os.path.join(data_dir, filename)


class AxiomMainWindow(QMainWindow):
    def __init__(self) -> None:
        super().__init__()
        self._settings = SettingsManager()
        self._settings.load()           # load early so nav manager gets the right URL

        self._engine = BrowserEngine()
        self._tab_mgr = TabManager(parent=self)
        # Inject the user's preferred search engine URL at construction time
        # so resolve_input() never silently falls back to the hard-coded default.
        _search_url = self._settings.get(
            "search.engine_url", "https://www.google.com/search?q={}"
        )
        self._nav_mgr = NavigationManager(search_url=_search_url)
        self._commands = CommandRegistry()
        self._history = HistoryManager(db_path=_data_path("history.db"))
        self._visits = VisitRecorder(self._history)
        self._active_download_paths: set[str] = set()
        self._downloads = DownloadsManager(db_path=_data_path("downloads.db"))
        self._session = SessionManager()
        self._bookmarks = BookmarksManager()
        self._favicon_mgr = FaviconManager(self)
        self._plugin_mgr = PluginManager(_data_path("plugins"))
        self._adblock: AdBlockInterceptor
        self._sync: SyncController

        self._sidebar: AxiomSidebar
        self._tab_bar: AxiomTabBar
        self._address_bar: AxiomAddressBar
        self._find_bar: AxiomFindBar
        self._bookmarks_bar: AxiomBookmarksBar
        self._devtools_panel: AxiomDevToolsPanel
        self._download_bar: AxiomDownloadBar
        self._stack: QStackedWidget
        self._palette: AxiomCommandPalette
        self._panel_host: AxiomPanelHost

        # _views holds AxiomContentView or any special page widget
        self._views: dict[int, QWidget] = {}

        # Special tab tracking: axiom://xxx → tab_id
        self._special_tabs: dict[str, int] = {}
        # Quick reference to settings page for signal wiring refresh
        self._settings_page: Optional[AxiomSettingsPage] = None
        self._plugin_center: Optional[AxiomPluginCenter] = None
        # Recently-closed URLs for Ctrl+Shift+T (max 25 entries)
        self._closed_tabs_stack: list[str] = []

        self._resource_mgr: ResourceManager
        self._active_printers: list[QPrinter] = []
        self._newtab_tab_ids: set[int] = set()
        self._closing = False
        # A Chromium-initiated popup needs an empty WebEngine view, whereas a
        # user-created blank tab uses the native, zero-latency dashboard.
        self._creating_web_popup = False
        self._favicon_refresh_timer = QTimer(self)
        self._favicon_refresh_timer.setSingleShot(True)
        self._favicon_refresh_timer.setInterval(180)
        self._favicon_refresh_timer.timeout.connect(self._refresh_favicon_surfaces)

        self._initialize()

    # ──────────────────────────────────────────────────────────────────
    # Setup
    # ──────────────────────────────────────────────────────────────────

    def _initialize(self) -> None:
        # settings already loaded in __init__ before NavigationManager construction
        self._bookmarks.load()

        self._adblock = AdBlockInterceptor()
        self._adblock.enabled = self._settings.get("adblock_enabled", True)

        profile = self._engine.initialize(interceptor=self._adblock)

        download_dir = self._settings.get("downloads.save_directory") or _downloads_dir()
        self._engine.set_download_path(download_dir)
        profile.downloadRequested.connect(self._on_download_requested)

        cache_mgr = CacheManager(profile)
        cache_mgr.configure(max_size_mb=self._settings.get("performance.max_cache_mb", 256))

        self._history.connect()
        self._downloads.connect()
        self._sync = SyncController(
            self._settings,
            self._bookmarks,
            self._history,
            self._tab_mgr,
            self._plugin_mgr,
            parent=self,
        )

        self._setup_ui()
        self._wire_signals()
        self._register_native_commands()
        self._plugin_mgr.restore_enabled()
        self._sync_plugin_contributions()
        self._restore_or_new_tab()
        self._register_shortcuts()

        # Apply the saved chrome theme on startup before the window is shown.
        chrome_theme = self._settings.get("ui.chrome_theme", _DEFAULT_CHROME_THEME)
        self._apply_ui_theme(chrome_theme)

        self._resource_mgr = ResourceManager(
            self._tab_mgr,
            threshold=self._settings.get(
                "performance.memory_threshold_percent", 80.0
            ),
            idle_seconds=self._settings.get(
                "performance.suspend_idle_seconds", 300
            ),
        )
        timer = QTimer(self)
        timer.setInterval(30_000)
        timer.timeout.connect(self._check_memory_pressure)
        timer.start()

        # Always start maximized — users can un-maximize if they want.
        self.showMaximized()
        QTimer.singleShot(0, self._apply_native_chrome)
        QTimer.singleShot(0, self._refresh_active_web_surface)
        QTimer.singleShot(250, self._queue_missing_favicons)

    def _setup_ui(self) -> None:
        self.setWindowTitle(BRAND_NAME)
        if _ICON_PATH.exists():
            self.setWindowIcon(QIcon(str(_ICON_PATH)))
        self.resize(
            self._settings.get("window.width", 1280),
            self._settings.get("window.height", 820),
        )
        self.setMinimumSize(
            self._settings.get("window.min_width", 960),
            self._settings.get("window.min_height", 640),
        )
        self.setStyleSheet(build_global_qss())

        # ── Root: horizontal split (sidebar | browser area) ──────────
        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)

        h_layout = QHBoxLayout(root)
        h_layout.setContentsMargins(0, 0, 0, 0)
        h_layout.setSpacing(0)

        # Sidebar
        self._sidebar = AxiomSidebar(self._adblock)
        self._sidebar.set_collapsed(
            self._settings.get("ui.sidebar_collapsed", False), emit=False
        )
        h_layout.addWidget(self._sidebar)

        # ── Right area: vertical stack ───────────────────────────────
        right = QWidget()
        right.setObjectName("browser-area")
        v_layout = QVBoxLayout(right)
        v_layout.setContentsMargins(0, 0, 0, 0)
        v_layout.setSpacing(0)

        self._tab_bar = AxiomTabBar()
        v_layout.addWidget(self._tab_bar)

        self._address_bar = AxiomAddressBar()
        v_layout.addWidget(self._address_bar)

        self._find_bar = AxiomFindBar()
        v_layout.addWidget(self._find_bar)

        bar_visible = self._settings.get("bookmarks_bar_visible", False)
        self._bookmarks_bar = AxiomBookmarksBar()
        self._bookmarks_bar.setVisible(bar_visible)
        self._bookmarks_bar.load_bookmarks(self._bookmarks.get_all())
        v_layout.addWidget(self._bookmarks_bar)

        self._stack = QStackedWidget()
        self._devtools_panel = AxiomDevToolsPanel()
        self._devtools_panel.setMinimumHeight(200)

        splitter = QSplitter(Qt.Orientation.Vertical)
        splitter.addWidget(self._stack)
        splitter.addWidget(self._devtools_panel)
        splitter.setStretchFactor(0, 1)
        splitter.setStretchFactor(1, 0)
        splitter.setSizes([600, 300])
        splitter.setChildrenCollapsible(False)
        self._content_splitter = splitter
        v_layout.addWidget(splitter)

        # Download shelf — sits at the very bottom, hidden until a download starts
        self._download_bar = AxiomDownloadBar()
        v_layout.addWidget(self._download_bar)

        self._panel_host = AxiomPanelHost()
        self._history_panel = AxiomHistoryPage(self._history, parent=self._panel_host)
        self._history_panel.navigate_requested.connect(self._on_navigate)
        self._downloads_panel = AxiomDownloadsPage(
            self._downloads, parent=self._panel_host
        )
        self._panel_host.register_panel(
            PanelContribution("history", "History", self._history_panel)
        )
        self._panel_host.register_panel(
            PanelContribution("downloads", "Downloads", self._downloads_panel)
        )
        self._workspace_splitter = QSplitter(Qt.Orientation.Horizontal)
        self._workspace_splitter.setChildrenCollapsible(False)
        self._workspace_splitter.addWidget(right)
        self._workspace_splitter.addWidget(self._panel_host)
        self._workspace_splitter.setStretchFactor(0, 1)
        self._workspace_splitter.setStretchFactor(1, 0)
        self._workspace_splitter.setSizes([960, 320])
        h_layout.addWidget(self._workspace_splitter, 1)

        self._palette = AxiomCommandPalette(self._commands, self)
        self._palette.command_requested.connect(self._commands.execute)
        self._palette.tab_requested.connect(self._switch_to_palette_tab)
        self._panel_host.panel_changed.connect(self._on_panel_changed)

        # Sync sidebar active states
        self._sidebar.set_bookmarks_active(bar_visible)

    def _register_native_commands(self) -> None:
        self._commands.register_many([
            Command("tabs.new", "New tab", self._on_new_tab_requested,
                    "Open a new browser tab", ("open", "create"), "Ctrl+T"),
            Command("tabs.reopen", "Reopen closed tab", self._reopen_closed_tab,
                    "Restore the most recently closed tab", ("restore",), "Ctrl+Shift+T"),
            Command("tabs.close", "Close current tab", self._close_active_tab,
                    "Close the active browser tab", ("remove",), "Ctrl+W"),
            Command("page.reload", "Reload page", self._on_reload,
                    "Reload or stop the active page", ("refresh", "stop"), "F5"),
            Command("page.find", "Find in page", self._open_find,
                    "Search within the active page", ("text", "match"), "Ctrl+F"),
            Command("page.zoom_in", "Zoom in", lambda: self._adjust_zoom(0.1),
                    "Increase page zoom", ("larger",), "Ctrl++"),
            Command("page.zoom_out", "Zoom out", lambda: self._adjust_zoom(-0.1),
                    "Decrease page zoom", ("smaller",), "Ctrl+-"),
            Command("page.zoom_reset", "Reset zoom", self._reset_zoom,
                    "Restore page zoom to 100 percent", ("actual size",), "Ctrl+0"),
            Command("page.print", "Print page", self._print_page,
                    "Open the system print dialog", ("printer", "pdf"), "Ctrl+P"),
            Command("bookmarks.add", "Bookmark current page", self._add_current_bookmark,
                    "Save the active page to bookmarks", ("favorite", "save"), "Ctrl+D"),
            Command("view.bookmarks", "Toggle bookmarks bar", self._toggle_bookmarks_bar,
                    "Show or hide the bookmarks bar", ("favorites",), "Ctrl+Shift+B"),
            Command("view.sidebar", "Collapse or expand sidebar", self._toggle_sidebar,
                    "Give the active page more horizontal space", ("rail", "compact"), "Ctrl+\\"),
            Command("view.history", "Open history", self._on_history_requested,
                    "Browse visited pages", ("visited",), "Ctrl+H"),
            Command("view.downloads", "Open downloads", self._on_downloads_requested,
                    "Browse downloaded files", ("files",), "Ctrl+J"),
            Command("view.settings", "Open settings", self._on_settings_requested,
                    "Configure ONCA", ("preferences", "options")),
            Command("view.extensions", "Open extensions", self._on_extensions_requested,
                    "Manage installed extensions", ("plugins", "addons")),
            Command("developer.tools", "Toggle developer tools", self._toggle_devtools,
                    "Open or close WebEngine developer tools", ("inspect",), "F12"),
        ])

    def _wire_signals(self) -> None:
        # Tab manager
        self._tab_mgr.tab_created.connect(self._on_tab_created)
        self._tab_mgr.tab_closed.connect(self._on_tab_closed)
        self._tab_mgr.tab_switched.connect(self._on_tab_switched)
        self._tab_mgr.tab_suspended.connect(self._on_tab_suspended)
        self._tab_mgr.tab_resumed.connect(self._on_tab_resumed)
        self._tab_mgr.tab_created.connect(lambda *_: self._sync.schedule_sync())
        self._tab_mgr.tab_closed.connect(lambda *_: self._sync.schedule_sync())
        self._tab_mgr.tab_updated.connect(lambda *_: self._sync.schedule_sync())

        # Keep the saved session current so a crash loses seconds, not all tabs.
        self._autosave_timer = QTimer(self)
        self._autosave_timer.setSingleShot(True)
        self._autosave_timer.setInterval(3_000)
        self._autosave_timer.timeout.connect(self._autosave)
        for tab_signal in (
            self._tab_mgr.tab_created, self._tab_mgr.tab_closed,
            self._tab_mgr.tab_switched, self._tab_mgr.tab_updated,
        ):
            tab_signal.connect(self._schedule_autosave)

        # Tab bar — standard
        self._tab_bar.tab_changed.connect(self._on_tab_bar_changed)
        self._tab_bar.tab_close_requested.connect(self._on_close_requested)
        self._tab_bar.new_tab_requested.connect(self._on_new_tab_requested)

        # Tab bar — context menu actions
        self._tab_bar.tab_duplicate_requested.connect(self._on_tab_duplicate)
        self._tab_bar.tab_close_others_requested.connect(self._on_tab_close_others)
        self._tab_bar.tab_close_right_requested.connect(self._on_tab_close_right)

        # Address bar
        self._address_bar.navigate_requested.connect(self._on_navigate)
        self._address_bar.back_requested.connect(self._on_back)
        self._address_bar.forward_requested.connect(self._on_forward)
        self._address_bar.reload_requested.connect(self._on_reload)
        self._address_bar.bookmark_requested.connect(self._toggle_current_bookmark)
        self._address_bar.extensions_requested.connect(self._on_extensions_requested)
        self._address_bar.new_tab_requested.connect(self._on_new_tab_requested)
        self._address_bar.new_tab_url_requested.connect(self._open_url_in_new_tab)
        self._address_bar.history_requested.connect(self._on_history_requested)
        self._address_bar.downloads_requested.connect(self._on_downloads_requested)
        self._address_bar.print_requested.connect(self._print_page)
        self._address_bar.settings_requested.connect(self._on_settings_requested)
        self._address_bar.sync_connect_requested.connect(self._sync.connect_account)
        self._address_bar.sync_now_requested.connect(self._sync.sync_now)
        self._address_bar.sync_disconnect_requested.connect(
            self._on_sync_disconnect_requested
        )
        self._address_bar.sync_settings_requested.connect(self._on_sync_settings_requested)
        self._address_bar.suggestions_requested.connect(self._on_suggestions_requested)
        self._address_bar.suggestion_activated.connect(self._on_suggestion_activated)
        self._address_bar.zoom_reset_requested.connect(self._reset_zoom)

        # Find in page
        self._find_bar.find_requested.connect(self._on_find_requested)
        self._find_bar.closed.connect(self._on_find_closed)

        # Sidebar
        self._sidebar.bookmarks_toggled.connect(self._on_bookmarks_bar_toggled)
        self._sidebar.settings_requested.connect(self._on_settings_requested)
        self._sidebar.adblock_toggled.connect(self._on_adblock_toggled)
        self._sidebar.history_requested.connect(self._on_history_requested)
        self._sidebar.downloads_requested.connect(self._on_downloads_requested)
        self._sidebar.extensions_requested.connect(self._on_extensions_requested)
        self._sidebar.collapsed_changed.connect(self._on_sidebar_collapsed_changed)

        # Missing bookmark icons are fetched from each site's own origin.
        self._favicon_mgr.favicon_ready.connect(self._on_favicon_ready)

        # Bookmarks bar
        self._bookmarks_bar.navigate_requested.connect(self._on_navigate)
        self._bookmarks_bar.bookmark_removed.connect(self._on_bookmark_removed)
        self._bookmarks_bar.add_bookmark_requested.connect(self._add_current_bookmark)
        self._bookmarks_bar.add_to_folder_requested.connect(self._on_add_to_folder_requested)
        self._bookmarks_bar.folder_created.connect(self._on_folder_created)
        self._bookmarks_bar.folder_deleted.connect(self._on_folder_deleted)
        self._bookmarks_bar.folder_renamed.connect(self._on_folder_renamed)

        # Download bar
        self._download_bar.open_downloads_page.connect(self._on_downloads_requested)

        # ONCA Sync
        self._sync.account_changed.connect(self._address_bar.set_sync_account)
        self._sync.status_changed.connect(self._address_bar.set_sync_status)
        self._sync.data_applied.connect(self._on_sync_data_applied)

    def _register_shortcuts(self) -> None:
        QShortcut(QKeySequence(Qt.Key.Key_F12),       self).activated.connect(self._toggle_devtools)
        QShortcut(QKeySequence("Ctrl+D"),             self).activated.connect(self._add_current_bookmark)
        QShortcut(QKeySequence("Ctrl+Shift+B"),       self).activated.connect(self._toggle_bookmarks_bar)
        QShortcut(QKeySequence("Ctrl+T"),             self).activated.connect(self._on_new_tab_requested)
        QShortcut(QKeySequence("Ctrl+Shift+T"),       self).activated.connect(self._reopen_closed_tab)
        QShortcut(QKeySequence("Ctrl+W"),             self).activated.connect(self._close_active_tab)
        QShortcut(QKeySequence(Qt.Key.Key_F5),        self).activated.connect(self._on_reload)
        QShortcut(QKeySequence("Alt+Left"),           self).activated.connect(self._on_back)
        QShortcut(QKeySequence("Alt+Right"),          self).activated.connect(self._on_forward)
        QShortcut(QKeySequence("Ctrl+H"),             self).activated.connect(self._on_history_requested)
        QShortcut(QKeySequence("Ctrl+J"),             self).activated.connect(self._on_downloads_requested)
        QShortcut(QKeySequence("Ctrl+L"),             self).activated.connect(self._address_bar.focus_input)
        QShortcut(QKeySequence("Ctrl+K"),             self).activated.connect(self._address_bar.focus_input)
        QShortcut(QKeySequence(Qt.Key.Key_F6),         self).activated.connect(self._address_bar.focus_input)
        QShortcut(QKeySequence("Ctrl+Shift+P"),       self).activated.connect(self._open_command_palette)
        QShortcut(QKeySequence("Ctrl+Shift+A"),       self).activated.connect(self._open_tab_palette)
        QShortcut(QKeySequence("Ctrl+F"),             self).activated.connect(self._open_find)
        QShortcut(QKeySequence("Ctrl+Tab"),           self).activated.connect(lambda: self._cycle_tab(1))
        QShortcut(QKeySequence("Ctrl+Shift+Tab"),     self).activated.connect(lambda: self._cycle_tab(-1))
        QShortcut(QKeySequence("Ctrl++"),             self).activated.connect(lambda: self._adjust_zoom(0.1))
        QShortcut(QKeySequence("Ctrl+="),             self).activated.connect(lambda: self._adjust_zoom(0.1))
        QShortcut(QKeySequence("Ctrl+-"),             self).activated.connect(lambda: self._adjust_zoom(-0.1))
        QShortcut(QKeySequence("Ctrl+0"),             self).activated.connect(self._reset_zoom)
        QShortcut(QKeySequence("Ctrl+P"),             self).activated.connect(self._print_page)
        QShortcut(QKeySequence("Ctrl+\\"),           self).activated.connect(self._toggle_sidebar)
        # Escape exits fullscreen (mirrors Chrome/Firefox behaviour)
        QShortcut(QKeySequence(Qt.Key.Key_Escape),    self).activated.connect(self._handle_escape)

    def _open_command_palette(self) -> None:
        self._palette.open_commands()

    def _open_tab_palette(self) -> None:
        entries = [
            TabPaletteEntry(tab.tab_id, tab.title, tab.url)
            for tab in self._tab_mgr.get_all_tabs()
        ]
        self._palette.open_tabs(entries)

    def _switch_to_palette_tab(self, tab_id: int) -> None:
        self._tab_mgr.switch_to(tab_id)

    def _cycle_tab(self, step: int) -> None:
        tab_ids = self._tab_bar.tab_ids()
        active_id = self._tab_mgr.get_active_tab_id()
        if len(tab_ids) < 2 or active_id not in tab_ids:
            return
        index = (tab_ids.index(active_id) + step) % len(tab_ids)
        self._tab_mgr.switch_to(tab_ids[index])

    def _on_suggestions_requested(self, query: str) -> None:
        clean = query.strip()
        if not clean:
            self._address_bar.set_suggestions([])
            return
        candidates: list[OmniboxCandidate] = []
        candidates.extend(
            OmniboxCandidate("bookmark", bookmark.title, bookmark.url)
            for bookmark in self._bookmarks.get_flat()
        )
        candidates.extend(
            OmniboxCandidate(
                "history", entry.title, entry.url, timestamp=entry.timestamp
            )
            for entry in self._history.suggest(clean, limit=48)
        )
        candidates.extend(
            OmniboxCandidate(
                "tab", tab.title, tab.url, timestamp=tab.last_active, tab_id=tab.tab_id
            )
            for tab in self._tab_mgr.get_all_tabs()
            if tab.url and not tab.url.startswith(("data:", "axiom://"))
        )
        self._address_bar.set_suggestions(
            rank_omnibox_suggestions(clean, candidates, limit=8)
        )

    def _on_suggestion_activated(self, suggestion: OmniboxSuggestion) -> None:
        if suggestion.tab_id is not None:
            self._tab_mgr.switch_to(suggestion.tab_id)
            return
        self._on_navigate(suggestion.value)

    def _on_panel_changed(self, panel_id: str | None) -> None:
        if panel_id is not None:
            self._sidebar.set_active_section(panel_id)
            QTimer.singleShot(0, self._refresh_active_web_surface)
            return
        active_id = self._tab_mgr.get_active_tab_id()
        special_url = next(
            (url for url, tab_id in self._special_tabs.items() if tab_id == active_id),
            None,
        )
        section = special_url.removeprefix("axiom://") if special_url else None
        self._sidebar.set_active_section(section)
        QTimer.singleShot(0, self._refresh_active_web_surface)

    def _handle_escape(self) -> None:
        if self._find_bar.isVisible():
            self._find_bar.close_find()
            return
        if self._panel_host.isVisible():
            self._panel_host.close_panel()
            return
        self._exit_fullscreen()

    def _toggle_sidebar(self) -> None:
        self._sidebar.toggle_collapsed()

    def _on_sidebar_collapsed_changed(self, collapsed: bool) -> None:
        self._settings.set("ui.sidebar_collapsed", collapsed)
        QTimer.singleShot(0, self._refresh_active_web_surface)

    def _open_find(self) -> None:
        active_id = self._tab_mgr.get_active_tab_id()
        view = self._views.get(active_id) if active_id is not None else None
        if not isinstance(view, AxiomContentView):
            return
        self._find_bar.open_find(view.selectedText())

    def _on_find_requested(self, query: str, backward: bool) -> None:
        active_id = self._tab_mgr.get_active_tab_id()
        view = self._views.get(active_id) if active_id is not None else None
        if not isinstance(view, AxiomContentView):
            return
        flags = (
            QWebEnginePage.FindFlag.FindBackward
            if backward else QWebEnginePage.FindFlag(0)
        )
        view.findText(query, flags, self._on_find_result)

    def _on_find_result(self, result) -> None:
        self._find_bar.set_result(result.activeMatch(), result.numberOfMatches())

    def _on_find_closed(self) -> None:
        active_id = self._tab_mgr.get_active_tab_id()
        view = self._views.get(active_id) if active_id is not None else None
        if isinstance(view, AxiomContentView):
            view.findText("")
            view.setFocus(Qt.FocusReason.ShortcutFocusReason)

    def _active_content_view(self) -> Optional[AxiomContentView]:
        active_id = self._tab_mgr.get_active_tab_id()
        view = self._views.get(active_id) if active_id is not None else None
        return view if isinstance(view, AxiomContentView) else None

    @staticmethod
    def _zoom_host(url: str) -> str:
        try:
            return (urlsplit(url).hostname or "").casefold()
        except ValueError:
            return ""

    def _saved_zoom_factor(self, url: str) -> float:
        default = float(self._settings.get("zoom.default_factor", 1.0))
        levels = self._settings.get("zoom.per_host", {})
        host = self._zoom_host(url)
        if host and isinstance(levels, dict):
            value = levels.get(host, default)
            if isinstance(value, (int, float)) and not isinstance(value, bool):
                return max(0.25, min(float(value), 5.0))
        return max(0.25, min(default, 5.0))

    def _apply_saved_zoom(self, view: AxiomContentView, url: str) -> None:
        factor = self._saved_zoom_factor(url)
        view.setZoomFactor(factor)
        self._address_bar.set_zoom_factor(factor)

    def _store_zoom(self, url: str, factor: float) -> None:
        host = self._zoom_host(url)
        if not host:
            return
        current = self._settings.get("zoom.per_host", {})
        levels = dict(current) if isinstance(current, dict) else {}
        levels[host] = round(factor, 2)
        self._settings.set("zoom.per_host", levels)

    def _adjust_zoom(self, delta: float) -> None:
        view = self._active_content_view()
        if view is None:
            return
        factor = round(max(0.25, min(view.zoomFactor() + delta, 5.0)), 2)
        view.setZoomFactor(factor)
        self._address_bar.set_zoom_factor(factor)
        url = self._nav_mgr.get_current_url(view.tab_id) or view.url().toString()
        self._store_zoom(url, factor)

    def _reset_zoom(self) -> None:
        view = self._active_content_view()
        if view is None:
            return
        factor = float(self._settings.get("zoom.default_factor", 1.0))
        factor = max(0.25, min(factor, 5.0))
        view.setZoomFactor(factor)
        self._address_bar.set_zoom_factor(factor)
        url = self._nav_mgr.get_current_url(view.tab_id) or view.url().toString()
        host = self._zoom_host(url)
        current = self._settings.get("zoom.per_host", {})
        if host and isinstance(current, dict):
            levels = dict(current)
            levels.pop(host, None)
            self._settings.set("zoom.per_host", levels)

    def _print_page(self) -> None:
        view = self._active_content_view()
        if view is None:
            return
        printer = QPrinter(QPrinter.PrinterMode.HighResolution)
        dialog = QPrintDialog(printer, self)
        dialog.setWindowTitle("Print page")
        if dialog.exec() != QDialog.DialogCode.Accepted:
            return
        self._active_printers.append(printer)

        def finished(_success: bool, active_printer: QPrinter = printer) -> None:
            try:
                view.printFinished.disconnect(finished)
            except (TypeError, RuntimeError):
                pass
            if active_printer in self._active_printers:
                self._active_printers.remove(active_printer)

        view.printFinished.connect(finished)
        view.print(printer)

    def _restore_or_new_tab(self) -> None:
        should_restore = self._settings.get("startup.restore_session", True)
        restored: Optional[list[TabSession]] = None
        if should_restore:
            restored = self._session.restore_session()
        if restored:
            active_id: Optional[int] = None
            for ts in restored:
                # Don't restore special tabs — open home page instead
                url = ts.url if ts.url not in _SPECIAL_URLS else self._settings.get("startup.home_url", "https://www.google.com")
                tab_id = self._tab_mgr.create_tab(url)
                # Restore the saved title immediately so the tab strip is
                # readable before the page finishes loading (async title
                # updates from the engine will overwrite this once loaded).
                if ts.title:
                    self._on_title_changed(tab_id, ts.title)
                self._tab_mgr.switch_to(tab_id)
                self._tab_bar.set_active_tab(tab_id)
                if ts.is_active:
                    active_id = tab_id
            if active_id is not None:
                self._tab_mgr.switch_to(active_id)
                self._tab_bar.set_active_tab(active_id)
        else:
            # No saved session — open the custom workspace dashboard.
            self._on_new_tab_requested()

    def _attach_content_view(
        self, tab_id: int, view: AxiomContentView
    ) -> AxiomContentView:
        """Wire a fresh or prewarmed WebEngine view into the live tab shell."""
        view.rebind_tab_id(tab_id)
        view.page_title_changed.connect(self._on_title_changed)
        view.page_url_changed.connect(self._on_url_changed)
        view.page_load_finished.connect(self._on_load_finished)
        view.page_icon_changed.connect(self._on_icon_changed)
        # Middle-click / Ctrl+click / target=_blank → open in background tab
        view.new_window_needed.connect(lambda v=view: self._on_new_window_needed(v))
        # Fullscreen requests from web pages (YouTube, Netflix, etc.)
        view.page().fullScreenRequested.connect(self._on_fullscreen_requested)
        self._stack.addWidget(view)
        self._views[tab_id] = view
        return view

    def _create_view(self, tab_id: int, url: str) -> AxiomContentView:
        view = AxiomContentView(tab_id, self._engine.profile, parent=self._stack)
        self._attach_content_view(tab_id, view)
        if url:
            view.navigate(url)
        return view

    def _create_newtab_view(self, tab_id: int) -> AxiomNewTabPage:
        """Create a lightweight dashboard without allocating a Chromium page."""
        page = AxiomNewTabPage(
            self._bookmarks.get_flat(),
            background_path=self._settings.get("theme.background_path", ""),
            preset=self._settings.get("theme.preset", "Quiet Graphite"),
            parent=self._stack,
        )
        page.navigate_requested.connect(self._on_navigate)
        self._stack.addWidget(page)
        self._views[tab_id] = page
        self._newtab_tab_ids.add(tab_id)
        return page

    def _create_special_view(self, tab_id: int, url: str) -> QWidget:
        """Create the appropriate widget for an axiom:// URL."""
        if url == "axiom://settings":
            page: QWidget = AxiomSettingsPage(
                self._adblock,
                self._settings,
                self._bookmarks,
                self._history,
                self._sync,
                parent=self._stack,
            )
            assert isinstance(page, AxiomSettingsPage)
            page.home_url_changed.connect(self._on_home_url_changed)
            page.search_engine_changed.connect(self._on_search_engine_changed)
            page.adblock_toggled.connect(self._on_adblock_toggled)
            page.restore_session_toggled.connect(self._on_restore_session_toggled)
            page.bookmarks_bar_toggled.connect(self._on_bookmarks_bar_toggled)
            page.bookmarks_imported.connect(self._on_bookmarks_imported)
            page.background_path_changed.connect(self._on_background_path_changed)
            page.theme_preset_changed.connect(self._on_theme_preset_changed)
            page.chrome_theme_changed.connect(self._on_chrome_theme_changed)
            page.chrome_imported.connect(self._on_chrome_profile_imported)
            self._settings_page = page
            title = "Settings"

        elif url == "axiom://history":
            page = AxiomHistoryPage(self._history, parent=self._stack)
            assert isinstance(page, AxiomHistoryPage)
            page.navigate_requested.connect(self._on_navigate)
            title = "History"

        elif url == "axiom://downloads":
            page = AxiomDownloadsPage(self._downloads, parent=self._stack)
            title = "Downloads"

        elif url == "axiom://extensions":
            page = AxiomPluginCenter(self._plugin_mgr, parent=self._stack)
            assert isinstance(page, AxiomPluginCenter)
            page.contributions_changed.connect(self._sync_plugin_contributions)
            self._plugin_center = page
            title = "Extensions"

        else:
            raise ValueError(f"Unknown special URL: {url}")

        apply_theme = getattr(page, "apply_theme", None)
        if callable(apply_theme):
            apply_theme(self._settings.get("ui.chrome_theme", _DEFAULT_CHROME_THEME))

        self._stack.addWidget(page)
        self._views[tab_id] = page
        self._special_tabs[url] = tab_id
        self._tab_bar.update_tab_title(tab_id, title)
        return page

    # ──────────────────────────────────────────────────────────────────
    # Special tab helpers
    # ──────────────────────────────────────────────────────────────────

    def _open_special_tab(self, url: str) -> None:
        """Switch to an existing axiom:// tab or create a new one."""
        tab_id = self._special_tabs.get(url)
        if tab_id is not None and tab_id in self._views:
            # Already the active tab — skip the switch so we don't trigger a
            # redundant full-page refresh (can cause 7-10 s freeze on large
            # history/downloads lists when the hotkey is pressed repeatedly).
            if tab_id == self._tab_mgr.get_active_tab_id():
                return
            self._tab_mgr.switch_to(tab_id)
            self._tab_bar.set_active_tab(tab_id)
            return
        new_id = self._tab_mgr.create_tab(url)
        self._tab_mgr.switch_to(new_id)
        self._tab_bar.set_active_tab(new_id)

    def _open_settings_tab(self) -> None:
        self._open_special_tab("axiom://settings")

    # ──────────────────────────────────────────────────────────────────
    # TabManager slots
    # ──────────────────────────────────────────────────────────────────

    def _on_tab_created(self, tab_id: int, url: str) -> None:
        self._tab_bar.add_tab(tab_id, "New Tab")
        if url in _SPECIAL_URLS:
            self._create_special_view(tab_id, url)
        elif not url and not self._creating_web_popup:
            self._create_newtab_view(tab_id)
        else:
            self._create_view(tab_id, url)

    def _on_tab_closed(self, tab_id: int) -> None:
        self._newtab_tab_ids.discard(tab_id)
        self._visits.end(tab_id)
        # Clear special tab tracking
        for url, tid in list(self._special_tabs.items()):
            if tid == tab_id:
                del self._special_tabs[url]
                if url == "axiom://settings":
                    self._settings_page = None
                elif url == "axiom://extensions":
                    self._plugin_center = None
                break

        self._tab_bar.remove_tab(tab_id)
        view = self._views.pop(tab_id, None)
        if view:
            self._stack.removeWidget(view)
            view.deleteLater()
        self._nav_mgr.remove_tab(tab_id)
        active_id = self._tab_mgr.get_active_tab_id()
        if active_id is not None and active_id in self._views:
            self._on_tab_switched(active_id)

    def _on_tab_switched(self, tab_id: int) -> None:
        if tab_id not in self._views:
            return
        current_view = self._views[tab_id]
        self._stack.setCurrentWidget(current_view)
        self._tab_bar.set_active_tab(tab_id)
        if isinstance(current_view, AxiomContentView):
            current_view.activate_for_display()

        special_url = next(
            (u for u, tid in self._special_tabs.items() if tid == tab_id), None
        )
        if special_url is not None:
            section = special_url.removeprefix("axiom://")
            self._sidebar.set_active_section(section)
            # Special page: show its URL, disable nav buttons, refresh content
            self._address_bar.update_url(special_url)
            self._address_bar.set_back_enabled(False)
            self._address_bar.set_forward_enabled(False)
            self._address_bar.set_loading(False)
            self._address_bar.set_bookmarked(False)
            self._address_bar.set_zoom_factor(1.0)
            if self._find_bar.isVisible():
                self._find_bar.close_find()
            view = self._views[tab_id]
            if isinstance(view, AxiomSettingsPage):
                view.refresh(self._bookmarks_bar.isVisible())
            elif isinstance(view, AxiomHistoryPage):
                view.refresh()
            elif isinstance(view, AxiomDownloadsPage):
                view.refresh()
        else:
            self._sidebar.set_active_section(self._panel_host.active_panel_id)
            url = self._nav_mgr.get_current_url(tab_id) or ""
            display_url = "" if url.startswith("data:") else url
            self._address_bar.update_url(display_url)
            self._address_bar.set_bookmarked(bool(url) and self._bookmarks.contains(url))
            self._update_nav_buttons(tab_id)
            view = self._views[tab_id]
            if isinstance(view, AxiomContentView):
                self._apply_saved_zoom(view, url)
            else:
                self._address_bar.set_zoom_factor(1.0)
            if self._devtools_panel.is_open() and isinstance(view, AxiomContentView):
                self._devtools_panel.open_for(self._engine.profile, view.page())

    def _refresh_active_web_surface(self) -> None:
        """Re-present the active Chromium surface after shell geometry changes."""
        active_id = self._tab_mgr.get_active_tab_id()
        view = self._views.get(active_id) if active_id is not None else None
        if isinstance(view, AxiomContentView):
            view.activate_for_display()

    def _on_tab_suspended(self, tab_id: int) -> None:
        view = self._views.get(tab_id)
        if isinstance(view, AxiomContentView):
            view.suspend()

    def _on_tab_resumed(self, tab_id: int) -> None:
        view = self._views.get(tab_id)
        if isinstance(view, AxiomContentView):
            view.resume()

    # ──────────────────────────────────────────────────────────────────
    # Tab bar slots
    # ──────────────────────────────────────────────────────────────────

    def _on_tab_bar_changed(self, tab_id: int) -> None:
        self._tab_mgr.switch_to(tab_id)

    def _on_close_requested(self, tab_id: int) -> None:
        if self._tab_mgr.get_tab_count() <= 1:
            self._on_new_tab_requested()
            self._tab_mgr.close_tab(tab_id)
            return
        # Save URL so Ctrl+Shift+T can reopen it (skip special axiom:// pages)
        if tab_id not in self._special_tabs.values():
            url = self._nav_mgr.get_current_url(tab_id) or ""
            if url and url not in ("about:blank", ""):
                self._closed_tabs_stack.append(url)
                if len(self._closed_tabs_stack) > 25:
                    self._closed_tabs_stack.pop(0)
        self._tab_mgr.close_tab(tab_id)

    def _on_new_tab_requested(self) -> None:
        tab_id = self._tab_mgr.create_tab("")
        self._tab_mgr.switch_to(tab_id)
        self._tab_bar.set_active_tab(tab_id)
        QTimer.singleShot(0, self._address_bar.focus_input)

    def _open_url_in_new_tab(self, url: str) -> None:
        """Open toolbar account destinations without replacing the current page."""
        tab_id = self._tab_mgr.create_tab(url)
        self._tab_mgr.switch_to(tab_id)
        self._tab_bar.set_active_tab(tab_id)

    def _close_active_tab(self) -> None:
        active_id = self._tab_mgr.get_active_tab_id()
        if active_id is not None:
            self._on_close_requested(active_id)

    def _reopen_closed_tab(self) -> None:
        """Ctrl+Shift+T — reopen the most recently closed tab."""
        if not self._closed_tabs_stack:
            return
        url = self._closed_tabs_stack.pop()
        tab_id = self._tab_mgr.create_tab(url)
        self._tab_mgr.switch_to(tab_id)
        self._tab_bar.set_active_tab(tab_id)

    def _on_tab_duplicate(self, tab_id: int) -> None:
        view = self._views.get(tab_id)
        if isinstance(view, AxiomContentView):
            url = self._nav_mgr.get_current_url(tab_id) or view.url().toString()
        else:
            url = self._settings.get("startup.home_url", "https://www.google.com")
        if url and url not in ("about:blank", ""):
            new_id = self._tab_mgr.create_tab(url)
            self._tab_mgr.switch_to(new_id)
            self._tab_bar.set_active_tab(new_id)

    def _on_tab_close_others(self, keep_tab_id: int) -> None:
        all_tabs = self._tab_mgr.get_all_tabs()
        for tab in all_tabs:
            if tab.tab_id != keep_tab_id:
                self._tab_mgr.close_tab(tab.tab_id)

    def _on_tab_close_right(self, tab_id: int) -> None:
        for tid in self._tab_bar.get_tab_ids_after(tab_id):
            self._tab_mgr.close_tab(tid)

    def _on_new_window_needed(self, requesting_view: AxiomContentView) -> None:
        """
        Called synchronously when the Chromium engine wants a new tab/window
        (middle-click, Ctrl+click, target="_blank", window.open()).
        Creates a background tab and hands its QWebEnginePage back to Chromium.
        Does NOT switch focus — the tab appears in the strip silently.
        """
        self._creating_web_popup = True
        try:
            tab_id = self._tab_mgr.create_tab("")  # _on_tab_created runs now
        finally:
            self._creating_web_popup = False
        new_view = self._views.get(tab_id)
        if isinstance(new_view, AxiomContentView):
            requesting_view.accept_new_page(new_view.page())

    # ──────────────────────────────────────────────────────────────────
    # Fullscreen
    # ──────────────────────────────────────────────────────────────────

    def _on_fullscreen_requested(self, request) -> None:
        """Handle fullscreen API requests from web pages (YouTube, Netflix…).

        Qt requires us to call request.accept() and then physically make the
        window fullscreen ourselves — the engine does NOT do it automatically.
        We also hide the browser chrome so content fills the whole screen, and
        restore it when the page exits fullscreen.
        """
        request.accept()
        if request.toggleOn():
            # Remember pre-fullscreen state so we can restore it correctly.
            self._fs_was_maximized      = self.isMaximized()
            self._fs_bookmarks_visible  = self._bookmarks_bar.isVisible()
            self._fs_find_visible       = self._find_bar.isVisible()
            self._sidebar.hide()
            self._tab_bar.hide()
            self._address_bar.hide()
            self._find_bar.hide()
            self._bookmarks_bar.hide()
            self.showFullScreen()
        else:
            # Restore the pre-fullscreen window state (maximized → maximized,
            # not maximized → normal).  Using showNormal() always shrinks the
            # window back to its last non-maximized size, which feels broken.
            if getattr(self, "_fs_was_maximized", True):
                self.showMaximized()
            else:
                self.showNormal()
            self._sidebar.show()
            self._tab_bar.show()
            self._address_bar.show()
            if getattr(self, "_fs_find_visible", False):
                self._find_bar.show()
            if getattr(self, "_fs_bookmarks_visible", True):
                self._bookmarks_bar.show()

    def _exit_fullscreen(self) -> None:
        """Called by Escape shortcut — ask the active page to exit fullscreen."""
        if not self.isFullScreen():
            return
        active_id = self._tab_mgr.get_active_tab_id()
        view = self._views.get(active_id) if active_id is not None else None
        if isinstance(view, AxiomContentView):
            # This triggers document.fullscreenchange which causes the page to
            # emit fullScreenRequested(toggleOn=False), which calls showNormal().
            view.page().triggerAction(
                view.page().WebAction.ExitFullScreen
            )

    # ──────────────────────────────────────────────────────────────────
    # Address bar slots
    # ──────────────────────────────────────────────────────────────────

    def _on_navigate(self, text: str) -> None:
        # Special internal URLs
        clean = text.strip().lower()
        if clean in _SPECIAL_URLS:
            self._open_special_tab(clean)
            return

        active_id = self._tab_mgr.get_active_tab_id()
        if active_id is None:
            return

        url = self._nav_mgr.resolve_input(text)

        view = self._views.get(active_id)
        if isinstance(view, AxiomContentView):
            self._address_bar.set_loading(True)
            view.navigate(url)
            view.setFocus()
        elif isinstance(view, AxiomNewTabPage):
            # Promote this tab to a real browser surface only when navigation
            # begins.  Bursts of blank tabs therefore allocate no Chromium
            # renderers and cannot enter the hidden-surface race.
            browser_view = self._create_view(active_id, "")
            self._stack.setCurrentWidget(browser_view)
            self._stack.removeWidget(view)
            view.deleteLater()
            self._newtab_tab_ids.discard(active_id)
            self._address_bar.set_loading(True)
            browser_view.navigate(url)
            browser_view.setFocus()
        else:
            # Can't navigate a special page (e.g. settings) — open new tab
            new_id = self._tab_mgr.create_tab(url)
            self._tab_mgr.switch_to(new_id)
            self._tab_bar.set_active_tab(new_id)

    def _on_back(self) -> None:
        active_id = self._tab_mgr.get_active_tab_id()
        view = self._views.get(active_id) if active_id is not None else None
        if isinstance(view, AxiomContentView):
            view.back()

    def _on_forward(self) -> None:
        active_id = self._tab_mgr.get_active_tab_id()
        view = self._views.get(active_id) if active_id is not None else None
        if isinstance(view, AxiomContentView):
            view.forward()

    def _on_reload(self) -> None:
        active_id = self._tab_mgr.get_active_tab_id()
        view = self._views.get(active_id) if active_id is not None else None
        if isinstance(view, AxiomContentView):
            if view.page().isLoading():
                view.stop()
            else:
                view.reload()
        elif isinstance(view, AxiomNewTabPage):
            view.refresh(
                self._bookmarks.get_flat(),
                self._settings.get("theme.background_path", ""),
                self._settings.get("theme.preset", "Quiet Graphite"),
            )

    # ──────────────────────────────────────────────────────────────────
    # Content view slots
    # ──────────────────────────────────────────────────────────────────

    def _on_title_changed(self, tab_id: int, title: str) -> None:
        if title and not self._closing:
            self._visits.set_title(tab_id, title)
            self._tab_mgr.update_tab(tab_id, title=title)
            self._tab_bar.update_tab_title(tab_id, title)

    def _on_url_changed(self, tab_id: int, url: QUrl) -> None:
        if self._closing:
            return
        url_str = url.toString()
        is_internal = (
            url_str.startswith("data:") or
            (url_str.startswith("file:///") and url_str.endswith("/"))
        )
        state_url = "" if is_internal or url_str == "about:blank" else url_str
        if state_url:
            self._newtab_tab_ids.discard(tab_id)
        self._nav_mgr.set_current_url(tab_id, state_url)
        if state_url:
            # SessionManager persists TabState, so keep it synchronized with
            # redirects and subsequent navigations rather than the initial URL.
            self._tab_mgr.update_tab(tab_id, url=state_url)
        if tab_id == self._tab_mgr.get_active_tab_id():
            # Hide URL for injected pages:
            #   data:   — new-tab HTML injected without a background image
            #   file:// ending with "/" — base URL passed to setHtml() so that
            #             a local background image loads; not a real navigation.
            display_url = "" if is_internal else url_str
            self._address_bar.update_url(display_url)
            self._address_bar.set_bookmarked(
                bool(state_url) and self._bookmarks.contains(state_url)
            )
            view = self._views.get(tab_id)
            if isinstance(view, AxiomContentView):
                self._apply_saved_zoom(view, state_url)
            self._update_nav_buttons(tab_id)
        is_recordable = (
            url_str
            and url_str not in ("about:blank", "")
            and not url_str.startswith("data:")
            and not (url_str.startswith("file:///") and url_str.endswith("/"))
        )
        if is_recordable:
            view = self._views.get(tab_id)
            # While a page loads, the view still carries the previous page's title.
            same_document = (
                isinstance(view, AxiomContentView) and not view.page().isLoading()
            )
            self._visits.begin(tab_id, url_str, view.title() if same_document else "")

    def _on_load_finished(self, tab_id: int, ok: bool) -> None:
        if self._closing:
            return
        if tab_id == self._tab_mgr.get_active_tab_id():
            self._address_bar.set_loading(False)
            self._update_nav_buttons(tab_id)
        view = self._views.get(tab_id)
        if ok and isinstance(view, AxiomContentView):
            self._visits.set_title(tab_id, view.title())
            self._visits.flush(tab_id)
        if ok and tab_id in self._newtab_tab_ids:
            self._favicon_refresh_timer.start()

    def _on_icon_changed(self, tab_id: int) -> None:
        view = self._views.get(tab_id)
        if not isinstance(view, AxiomContentView):
            return
        icon: QIcon = view.icon()
        if not icon.isNull():
            self._tab_bar.update_tab_icon(tab_id, icon)
            url = self._nav_mgr.get_current_url(tab_id) or view.url().toString()
            if self._bookmarks.contains(url):
                favicon_b64 = self._capture_favicon(view)
                if self._bookmarks.update_favicon(url, favicon_b64):
                    self._invalidate_newtab_prewarm()
                    self._favicon_refresh_timer.start()

    def _update_nav_buttons(self, tab_id: int) -> None:
        view = self._views.get(tab_id)
        if isinstance(view, AxiomContentView):
            h = view.page().history()
            self._address_bar.set_back_enabled(h.canGoBack())
            self._address_bar.set_forward_enabled(h.canGoForward())
        else:
            # Special page — no navigation history
            self._address_bar.set_back_enabled(False)
            self._address_bar.set_forward_enabled(False)

    # ──────────────────────────────────────────────────────────────────
    # Bookmarks
    # ──────────────────────────────────────────────────────────────────

    def _invalidate_newtab_prewarm(self) -> None:
        """Refresh every lightweight dashboard after settings/data changes."""
        bookmarks = self._bookmarks.get_flat()
        background = self._settings.get("theme.background_path", "")
        preset = self._settings.get("theme.preset", "Quiet Graphite")
        for tab_id in tuple(self._newtab_tab_ids):
            view = self._views.get(tab_id)
            if isinstance(view, AxiomNewTabPage):
                view.refresh(bookmarks, background, preset)

    def _on_background_path_changed(self, path: str) -> None:
        self._settings.set("theme.background_path", path)
        self._invalidate_newtab_prewarm()

    def _on_theme_preset_changed(self, preset: str) -> None:
        self._settings.set("theme.preset", preset)
        self._invalidate_newtab_prewarm()
        self._sync.schedule_sync()

    def _on_chrome_theme_changed(self, theme_name: str) -> None:
        """Apply a new browser chrome colour theme instantly, no restart needed."""
        self._settings.set("ui.chrome_theme", theme_name)
        self._apply_ui_theme(theme_name)
        self._sync.schedule_sync()

    def _apply_ui_theme(self, theme_name: str) -> None:
        self.setStyleSheet(build_global_qss(theme_name))
        self._sidebar.apply_theme(theme_name)
        self._tab_bar.apply_theme(theme_name)
        self._address_bar.apply_theme(theme_name)
        themed_pages = list(self._views.values())
        themed_pages.extend((
            self._history_panel,
            self._downloads_panel,
            self._bookmarks_bar,
            self._find_bar,
            self._download_bar,
            self._panel_host,
        ))
        for page in themed_pages:
            apply_theme = getattr(page, "apply_theme", None)
            if callable(apply_theme):
                apply_theme(theme_name)
        self._apply_native_chrome()

    def _apply_native_chrome(self) -> None:
        theme_name = self._settings.get("ui.chrome_theme", _DEFAULT_CHROME_THEME)
        tokens = theme_tokens(theme_name)
        apply_native_window_chrome(
            self,
            caption=tokens["surface_1"],
            border=tokens["border_med"],
            text=tokens["text_primary"],
            dark=tokens["mode"] == "dark",
        )

    def _on_bookmarks_imported(self, added: list) -> None:
        """Called after Chrome/HTML import — reload the bar with all items."""
        if added:
            self._bookmarks_bar.load_bookmarks(self._bookmarks.get_all())
            if not self._bookmarks_bar.isVisible():
                self._on_bookmarks_bar_toggled(True)
            self._queue_missing_favicons()
            self._invalidate_newtab_prewarm()
            self._sync.schedule_sync()

    def _on_chrome_profile_imported(self, result) -> None:
        if getattr(result, "bookmarks_added", 0):
            self._bookmarks_bar.load_bookmarks(self._bookmarks.get_all())
            self._queue_missing_favicons()
            self._invalidate_newtab_prewarm()
        if getattr(result, "history_added", 0):
            self._history_panel.refresh()
        self._sync.schedule_sync()

    def _on_bookmark_removed(self, url: str) -> None:
        self._bookmarks.remove(url)
        self._invalidate_newtab_prewarm()
        active_url, _, _ = self._active_page_info()
        if active_url == url:
            self._address_bar.set_bookmarked(False)
        self._sync.schedule_sync()

    # ── Folder handlers ───────────────────────────────────────────────

    def _on_folder_created(self, title: str) -> None:
        self._bookmarks.add_folder(title)
        self._bookmarks_bar.load_bookmarks(self._bookmarks.get_all())
        self._invalidate_newtab_prewarm()
        self._sync.schedule_sync()

    def _on_folder_deleted(self, title: str) -> None:
        self._bookmarks.remove_folder(title)
        self._bookmarks_bar.load_bookmarks(self._bookmarks.get_all())
        self._invalidate_newtab_prewarm()
        self._sync.schedule_sync()

    def _on_folder_renamed(self, old_title: str, new_title: str) -> None:
        self._bookmarks.rename_folder(old_title, new_title)
        self._bookmarks_bar.load_bookmarks(self._bookmarks.get_all())
        self._invalidate_newtab_prewarm()
        self._sync.schedule_sync()

    def _on_add_to_folder_requested(self, folder_title: str) -> None:
        """Add the currently active page as a bookmark inside the named folder."""
        url, title, view = self._active_page_info()
        if not url:
            return
        favicon = self._capture_favicon(view)
        self._bookmarks.add(url, title, favicon, folder_title=folder_title)
        self._bookmarks_bar.load_bookmarks(self._bookmarks.get_all())
        self._invalidate_newtab_prewarm()
        if not favicon:
            self._favicon_mgr.request_missing([url])
        self._sync.schedule_sync()

    def _add_current_bookmark(self) -> None:
        url, title, view = self._active_page_info()
        if not url:
            return
        favicon = self._capture_favicon(view)
        self._bookmarks.add(url, title, favicon)
        self._bookmarks_bar.load_bookmarks(self._bookmarks.get_all())
        self._invalidate_newtab_prewarm()
        self._address_bar.set_bookmarked(True)
        if not favicon:
            self._favicon_mgr.request_missing([url])
        self._sync.schedule_sync()

    def _toggle_current_bookmark(self) -> None:
        url, title, view = self._active_page_info()
        if not url:
            return
        if self._bookmarks.contains(url):
            self._bookmarks.remove(url)
            self._address_bar.set_bookmarked(False)
        else:
            favicon = self._capture_favicon(view)
            self._bookmarks.add(url, title, favicon)
            self._address_bar.set_bookmarked(True)
            if not favicon:
                self._favicon_mgr.request_missing([url])
        self._bookmarks_bar.load_bookmarks(self._bookmarks.get_all())
        self._invalidate_newtab_prewarm()
        self._sync.schedule_sync()

    # ── Bookmark helpers ──────────────────────────────────────────────

    def _active_page_info(self) -> tuple[str, str, Optional["AxiomContentView"]]:
        """Return (url, title, view) for the active tab, or ("", "", None) if unavailable."""
        active_id = self._tab_mgr.get_active_tab_id()
        if active_id is None:
            return "", "", None
        view = self._views.get(active_id)
        if not isinstance(view, AxiomContentView):
            return "", "", None
        url = self._nav_mgr.get_current_url(active_id) or view.url().toString()
        if not url or url in ("about:blank", "") or url.startswith("data:"):
            return "", "", None
        tab = self._tab_mgr.get_tab(active_id)
        title = (tab.title if tab else None) or url
        return url, title, view

    @staticmethod
    def _capture_favicon(view: Optional["AxiomContentView"]) -> str:
        """Return a base64-encoded PNG favicon from the view's current icon, or ''."""
        if view is None:
            return ""
        icon: QIcon = view.icon()
        if icon.isNull():
            return ""
        px: QPixmap = icon.pixmap(32, 32)
        if px.isNull():
            return ""
        buf = QBuffer()
        buf.open(QIODeviceBase.OpenModeFlag.WriteOnly)
        px.save(buf, "PNG")
        return base64.b64encode(bytes(buf.data())).decode("ascii")

    def _queue_missing_favicons(self) -> None:
        self._favicon_mgr.request_missing([
            bookmark.url
            for bookmark in self._bookmarks.get_flat()
            if not bookmark.favicon_b64
        ])

    def _on_favicon_ready(self, url: str, favicon_b64: str) -> None:
        if self._bookmarks.update_favicon(url, favicon_b64):
            self._invalidate_newtab_prewarm()
            self._favicon_refresh_timer.start()

    def _refresh_favicon_surfaces(self) -> None:
        """Update bookmark chips and every live native New Tab dashboard."""
        self._bookmarks_bar.load_bookmarks(self._bookmarks.get_all())
        bookmarks = self._bookmarks.get_flat()
        for tab_id in tuple(self._newtab_tab_ids):
            view = self._views.get(tab_id)
            if isinstance(view, AxiomNewTabPage):
                view.refresh(bookmarks)

    def _toggle_bookmarks_bar(self) -> None:
        self._on_bookmarks_bar_toggled(not self._bookmarks_bar.isVisible())

    def _on_bookmarks_bar_toggled(self, visible: bool) -> None:
        self._bookmarks_bar.setVisible(visible)
        self._sidebar.set_bookmarks_active(visible)
        self._settings.set("bookmarks_bar_visible", visible)
        # Keep settings page in sync if currently open
        settings_id = self._special_tabs.get("axiom://settings")
        if settings_id is not None and self._settings_page is not None:
            self._settings_page.refresh(visible)
        self._sync.schedule_sync()

    # ──────────────────────────────────────────────────────────────────
    # DevTools
    # ──────────────────────────────────────────────────────────────────

    def _toggle_devtools(self) -> None:
        if self._devtools_panel.is_open():
            self._devtools_panel.close_panel()
        else:
            active_id = self._tab_mgr.get_active_tab_id()
            view = self._views.get(active_id) if active_id is not None else None
            if isinstance(view, AxiomContentView):
                self._devtools_panel.open_for(self._engine.profile, view.page())

    # ──────────────────────────────────────────────────────────────────
    # Adblock
    # ──────────────────────────────────────────────────────────────────

    def _on_adblock_toggled(self, enabled: bool) -> None:
        self._adblock.enabled = enabled
        self._settings.set("adblock_enabled", enabled)
        self._sync.schedule_sync()

    # ──────────────────────────────────────────────────────────────────
    # Settings handlers (from AxiomSettingsPage signals)
    # ──────────────────────────────────────────────────────────────────

    def _on_settings_requested(self) -> None:
        self._panel_host.close_panel()
        self._open_special_tab("axiom://settings")

    def _on_sync_settings_requested(self) -> None:
        self._panel_host.close_panel()
        self._open_special_tab("axiom://settings")
        if self._settings_page is not None:
            self._settings_page.show_section("Sync")

    def _on_sync_disconnect_requested(self) -> None:
        answer = QMessageBox.question(
            self,
            "Disconnect ONCA Sync?",
            "Local data stays on this computer. ONCA will revoke its Google token "
            "and stop syncing until you reconnect.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if answer == QMessageBox.StandardButton.Yes:
            self._sync.disconnect_account()

    def _on_sync_data_applied(self, changed: dict) -> None:
        if changed.get("bookmarks"):
            self._bookmarks_bar.load_bookmarks(self._bookmarks.get_all())
            self._queue_missing_favicons()
        if changed.get("history"):
            self._history_panel.refresh()
        if changed.get("settings"):
            self._nav_mgr.set_search_url(self._settings.get(
                "search.engine_url", "https://www.google.com/search?q={}"
            ))
            self._adblock.enabled = self._settings.get("adblock_enabled", True)
            visible = self._settings.get("bookmarks_bar_visible", False)
            self._bookmarks_bar.setVisible(visible)
            self._sidebar.set_bookmarks_active(visible)
            self._apply_ui_theme(self._settings.get(
                "ui.chrome_theme", _DEFAULT_CHROME_THEME
            ))
        if changed.get("bookmarks") or changed.get("settings"):
            self._invalidate_newtab_prewarm()
        if self._settings_page is not None:
            self._settings_page.refresh(self._bookmarks_bar.isVisible())

    def _on_history_requested(self) -> None:
        self._history_panel.refresh()
        self._panel_host.show_panel("history")

    def _on_downloads_requested(self) -> None:
        self._downloads_panel.refresh()
        self._panel_host.show_panel("downloads")

    def _on_extensions_requested(self) -> None:
        self._panel_host.close_panel()
        self._open_special_tab("axiom://extensions")

    def _sync_plugin_contributions(self) -> None:
        for record in self._plugin_mgr.records():
            source = record.manifest.plugin_id
            self._commands.unregister_source(source)
            self._panel_host.unregister_source(source)
        for record in self._plugin_mgr.records():
            if not record.enabled:
                continue
            plugin_id = record.manifest.plugin_id
            commands = []
            for contribution in record.manifest.contributions.commands:
                command_id = f"{plugin_id}.{contribution.contribution_id}"
                commands.append(Command(
                    command_id,
                    contribution.title,
                    lambda pid=plugin_id, cid=contribution.contribution_id: self._invoke_plugin_command(pid, cid),
                    contribution.description,
                    (record.manifest.name, "extension"),
                    contribution.shortcut,
                    plugin_id,
                ))
            if commands:
                self._commands.register_many(commands)
            for contribution in record.manifest.contributions.side_panels:
                panel_id = f"{plugin_id}.{contribution.contribution_id}"
                widget = AxiomPluginPanel(
                    self._plugin_mgr, plugin_id, contribution.contribution_id,
                    parent=self._panel_host,
                )
                self._panel_host.register_panel(PanelContribution(
                    panel_id, contribution.title, widget, plugin_id
                ))
                commands.append(Command(
                    f"{plugin_id}.panel.{contribution.contribution_id}",
                    f"Open {contribution.title}",
                    lambda pid=panel_id: self._panel_host.show_panel(pid),
                    f"Open the {record.manifest.name} side panel",
                    (record.manifest.name, "extension", "panel"),
                    source=plugin_id,
                ))
            # Panel-opening commands are assembled after panel registration.
            panel_commands = [
                command for command in commands
                if command.command_id.startswith(f"{plugin_id}.panel.")
            ]
            if panel_commands:
                self._commands.register_many(panel_commands)
        if self._plugin_center is not None:
            self._plugin_center.refresh()
        self._sync.schedule_sync()

    def _invoke_plugin_command(self, plugin_id: str, command_id: str) -> None:
        url, title, _view = self._active_page_info()
        tab_payload = (
            {"url": url, "title": title}
            if self._plugin_mgr.permissions.allows(plugin_id, "tabs.read")
            else {}
        )
        try:
            result = self._plugin_mgr.invoke(plugin_id, "command", {
                "command_id": command_id,
                "tab": tab_payload,
            })
            if isinstance(result, dict) and isinstance(result.get("prompt"), str):
                text, accepted = QInputDialog.getMultiLineText(
                    self, result["prompt"], result.get("label", "Text"),
                    result.get("default", ""),
                )
                if accepted:
                    result = self._plugin_mgr.invoke(plugin_id, "command.submit", {
                        "command_id": command_id,
                        "tab": tab_payload,
                        "value": text,
                    })
            if isinstance(result, dict) and result.get("message"):
                self.statusBar().showMessage(str(result["message"]), 5000)
        except PluginRuntimeError as exc:
            self.statusBar().showMessage(f"Extension error: {exc}", 7000)
            self._sync_plugin_contributions()

    def _on_home_url_changed(self, url: str) -> None:
        self._settings.set("startup.home_url", url)
        self._sync.schedule_sync()

    def _on_search_engine_changed(self, url: str) -> None:
        self._settings.set("search.engine_url", url)
        # Keep NavigationManager in sync so searches use the new engine immediately.
        self._nav_mgr.set_search_url(url)
        self._invalidate_newtab_prewarm()
        self._sync.schedule_sync()

    def _on_restore_session_toggled(self, enabled: bool) -> None:
        self._settings.set("startup.restore_session", enabled)
        self._sync.schedule_sync()

    # ──────────────────────────────────────────────────────────────────
    # Downloads
    # ──────────────────────────────────────────────────────────────────

    def _on_download_requested(self, download: QWebEngineDownloadRequest) -> None:
        download_dir = self._settings.get("downloads.save_directory") or _downloads_dir()
        filename = unique_download_name(
            download_dir, download.suggestedFileName(), self._active_download_paths,
        )
        save_path = os.path.join(download_dir, filename)
        self._active_download_paths.add(save_path)
        download.setDownloadDirectory(download_dir)
        download.setDownloadFileName(filename)

        # Accept the download — must happen before reading back paths
        download.accept()

        # Record in persistent DB
        dl_id = self._downloads.add_download(
            filename=filename,
            source_url=download.url().toString(),
            save_path=save_path,
        )

        # A download can outlive the window, whose database is closed by then.
        def record_progress() -> None:
            if not self._closing:
                self._downloads.update_progress(dl_id, download.receivedBytes())

        def record_finish() -> None:
            self._active_download_paths.discard(save_path)
            if not self._closing:
                self._downloads.update_status(dl_id, self._dl_status(download))

        download.receivedBytesChanged.connect(record_progress)
        download.isFinishedChanged.connect(record_finish)

        # Show live progress in the download bar
        self._download_bar.add_download(download)

    def _dl_status(self, download: QWebEngineDownloadRequest) -> DownloadStatus:
        state = download.state()
        if state == QWebEngineDownloadRequest.DownloadState.DownloadCompleted:
            return DownloadStatus.COMPLETED
        if state == QWebEngineDownloadRequest.DownloadState.DownloadCancelled:
            return DownloadStatus.CANCELLED
        return DownloadStatus.FAILED

    # ──────────────────────────────────────────────────────────────────
    # Memory management
    # ──────────────────────────────────────────────────────────────────

    def _check_memory_pressure(self) -> None:
        if self._resource_mgr.should_suspend_tabs():
            for tab_id in self._resource_mgr.get_suspension_candidates()[:2]:
                self._tab_mgr.suspend_tab(tab_id)

    # ──────────────────────────────────────────────────────────────────
    # Window lifecycle
    # ──────────────────────────────────────────────────────────────────

    def _schedule_autosave(self, *_args: object) -> None:
        if not self._closing and not self._autosave_timer.isActive():
            self._autosave_timer.start()

    def _autosave(self) -> None:
        self._visits.flush_all()
        self._save_session()

    def _save_session(self) -> None:
        all_tabs = self._tab_mgr.get_all_tabs()
        active_id = self._tab_mgr.get_active_tab_id()
        sessions = [
            TabSession(url=t.url, title=t.title, is_active=(t.tab_id == active_id))
            for t in all_tabs
            if t.url not in _SPECIAL_URLS   # don't persist internal pages
        ]
        try:
            self._session.save_session(sessions)
        except OSError as exc:
            # Non-fatal: log so it shows up in crash reports / log files.
            # Don't block the close — the user expects the window to close.
            _log.error("Failed to save session to disk: %s", exc)

    def closeEvent(self, event: QCloseEvent) -> None:
        self._closing = True
        self._autosave_timer.stop()
        self._autosave()

        self._sync.shutdown()
        self._history.close()
        self._downloads.close()

        self._settings.set("window.width", self.width())
        self._settings.set("window.height", self.height())
        try:
            self._settings.save()
        except OSError as exc:
            _log.error("Failed to save settings to disk: %s", exc)

        self._plugin_mgr.shutdown()
        event.accept()
