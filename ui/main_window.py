import base64
import logging
import os
from pathlib import Path
from typing import Optional
from urllib.parse import urlsplit

from PyQt6.QtCore import QBuffer, QEvent, QIODeviceBase, QPoint, QTimer, QUrl, Qt
from PyQt6.QtGui import QCloseEvent, QKeySequence, QShortcut, QIcon, QPixmap
from PyQt6.QtWebEngineCore import QWebEngineDownloadRequest, QWebEnginePage
from PyQt6.QtPrintSupport import QPrintDialog, QPrinter
from PyQt6.QtQuickWidgets import QQuickWidget
from PyQt6.QtWidgets import (
    QApplication,
    QInputDialog, QMainWindow, QWidget, QVBoxLayout, QHBoxLayout,
    QStackedWidget, QSplitter, QDialog,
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
from system.window_frame import FrameZone, WindowFrame, custom_frame_supported
from system.resource_manager import ResourceManager
from system.favicon_manager import FaviconManager
from system.brand import BRAND_NAME, LEGACY_DATA_DIR
from ui.tab_bar import AxiomTabBar
from ui.address_bar import AxiomAddressBar
from ui.find_bar import AxiomFindBar
from ui.content_view import AxiomContentView
from ui.bookmarks_bar import AxiomBookmarksBar
from ui.bookmarks_page import AxiomBookmarksPage
from ui.devtools_panel import AxiomDevToolsPanel
from ui.settings_page import AxiomSettingsPage
from ui.history_page import AxiomHistoryPage, host_of
from ui.downloads_page import AxiomDownloadsPage
from ui.download_bar import AxiomDownloadBar
from ui.controls import confirm
from ui.library_page import LibraryPage, favicon_pixmap
from ui.newtab_widget import AxiomNewTabPage
from ui.newtab_panels import RecentPage
from ui.stylesheet import build_global_qss
from ui.theme import _DEFAULT_CHROME_THEME, theme_tokens
from ui.command_palette import AxiomCommandPalette, TabPaletteEntry
from ui.panel_host import AxiomPanelHost, PanelContribution
from ui.plugin_center import AxiomPluginCenter
from ui.plugin_panel import AxiomPluginPanel
from plugins.manager import PluginManager
from plugins.runtime import PluginRuntimeError

_log = logging.getLogger(__name__)
_ICON_PATH = Path(__file__).parent.parent / "assets" / "onca.png"

# Internal pages keep the axiom:// scheme; the address bar shows onca://.
_INTERNAL_SCHEME = "axiom://"
_PUBLIC_SCHEME = "onca://"
_SPECIAL_PAGES = {
    "axiom://settings": ("Settings", "settings"),
    "axiom://history": ("History", "history"),
    "axiom://downloads": ("Downloads", "download"),
    "axiom://bookmarks": ("Bookmarks", "bookmark"),
    "axiom://extensions": ("Extensions", "extensions"),
}
_RECENT_PAGES = 3
_RECENT_LOOKBACK = 60


def _internal_url(text: str) -> str:
    """Return the internal page an address names, or ''."""
    clean = text.strip().lower().rstrip("/")
    if clean.startswith(_PUBLIC_SCHEME):
        clean = _INTERNAL_SCHEME + clean.removeprefix(_PUBLIC_SCHEME)
    return clean if clean in _SPECIAL_PAGES else ""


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
    # Set on Windows only; Qt delivers native events before __init__ is done.
    _frame: Optional[WindowFrame] = None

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

    # Setup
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
        self._apply_ui_theme(self._chrome_theme())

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
        self.setMinimumSize(
            self._settings.get("window.min_width", 960),
            self._settings.get("window.min_height", 640),
        )
        self._restore_window_size()
        # Without this the first web page would make Qt recreate the native
        # window, which flickers and loses the custom frame.
        QQuickWidget(self).hide()

        root = QWidget()
        root.setObjectName("root")
        self.setCentralWidget(root)

        h_layout = QHBoxLayout(root)
        h_layout.setContentsMargins(0, 0, 0, 0)
        h_layout.setSpacing(0)

        right = QWidget()
        right.setObjectName("browser-area")
        v_layout = QVBoxLayout(right)
        v_layout.setContentsMargins(0, 0, 0, 0)
        v_layout.setSpacing(0)

        self._tab_bar = AxiomTabBar()
        v_layout.addWidget(self._tab_bar)

        self._address_bar = AxiomAddressBar(self._adblock)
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

        self._address_bar.set_bookmarks_bar_visible(bar_visible)
        self._setup_window_frame()

    def _restore_window_size(self) -> None:
        width = self._settings.get("window.width", 1280)
        height = self._settings.get("window.height", 820)
        screen = self.screen().availableGeometry()
        if width >= screen.width() or height >= screen.height():
            # Earlier versions saved the maximized size, which left nothing
            # to restore to.
            width, height = round(screen.width() * 0.8), round(screen.height() * 0.85)
        self.resize(width, height)
        self.move(screen.center() - self.rect().center())

    # Window frame
    def _setup_window_frame(self) -> None:
        """Put the window buttons into the tab strip where that is supported."""
        if not custom_frame_supported():
            return
        controls = self._tab_bar.window_controls
        controls.minimize_requested.connect(self.showMinimized)
        controls.maximize_requested.connect(self._toggle_maximized)
        controls.close_requested.connect(self.close)
        controls.show()
        self._frame = WindowFrame(
            self, self._frame_zone, controls.show_maximize_hover, self._toggle_maximized
        )
        self._frame.refresh()

    def _frame_zone(self, pos: QPoint) -> FrameZone:
        strip = self._tab_bar
        local = strip.mapFrom(self, pos)
        if strip.isHidden() or not strip.rect().contains(local):
            return FrameZone.CONTENT
        return strip.frame_zone(local)

    def _toggle_maximized(self) -> None:
        if self.isMaximized():
            self.showNormal()
        else:
            self.showMaximized()

    def nativeEvent(self, event_type, message):
        result = self._frame.handle(event_type, message) if self._frame else None
        return result if result is not None else (False, 0)

    def changeEvent(self, event: QEvent) -> None:
        super().changeEvent(event)
        if event.type() == QEvent.Type.WindowStateChange:
            self._tab_bar.window_controls.set_maximized(self.isMaximized())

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
            Command("view.bookmarks_page", "Open bookmarks", self._on_bookmarks_requested,
                    "Browse saved pages", ("favorites", "saved"), "Ctrl+Shift+O"),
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
        self._address_bar.bookmarks_requested.connect(self._on_bookmarks_requested)
        self._address_bar.bookmarks_bar_toggled.connect(self._on_bookmarks_bar_toggled)
        self._address_bar.adblock_toggled.connect(self._on_adblock_toggled)
        self._address_bar.privacy_settings_requested.connect(
            lambda: self._open_settings_section("Privacy")
        )
        self._address_bar.about_requested.connect(
            lambda: self._open_settings_section("About")
        )
        self._address_bar.sync_connect_requested.connect(self._sync.connect_account)
        self._address_bar.sync_now_requested.connect(self._sync.sync_now)
        self._address_bar.sync_disconnect_requested.connect(
            self._on_sync_disconnect_requested
        )
        self._address_bar.sync_settings_requested.connect(
            lambda: self._open_settings_section("Sync")
        )
        self._address_bar.suggestions_requested.connect(
            lambda query: self._address_bar.set_suggestions(self._suggestions_for(query))
        )
        self._address_bar.suggestion_activated.connect(self._on_suggestion_activated)
        self._address_bar.zoom_reset_requested.connect(self._reset_zoom)

        # Find in page
        self._find_bar.find_requested.connect(self._on_find_requested)
        self._find_bar.closed.connect(self._on_find_closed)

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
        QShortcut(QKeySequence("Ctrl+Shift+O"),       self).activated.connect(self._on_bookmarks_requested)
        QShortcut(QKeySequence("Ctrl+L"),             self).activated.connect(self._address_bar.focus_input)
        QShortcut(QKeySequence("Ctrl+K"),             self).activated.connect(self._focus_search)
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

    def _focus_search(self) -> None:
        """Focus the big search field on a new tab, the address bar elsewhere."""
        view = self._active_view()
        if isinstance(view, AxiomNewTabPage):
            view.focus_search()
        else:
            self._address_bar.focus_input()

    def _suggestions_for(self, query: str) -> list[OmniboxSuggestion]:
        clean = query.strip()
        if not clean:
            return []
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
        return rank_omnibox_suggestions(clean, candidates, limit=8)

    def _on_suggestion_activated(self, suggestion: OmniboxSuggestion) -> None:
        if suggestion.tab_id is not None:
            self._tab_mgr.switch_to(suggestion.tab_id)
            return
        self._on_navigate(suggestion.value)

    def _on_panel_changed(self, _panel_id: str | None) -> None:
        QTimer.singleShot(0, self._refresh_active_web_surface)

    def _handle_escape(self) -> None:
        if self._find_bar.isVisible():
            self._find_bar.close_find()
            return
        if self._panel_host.isVisible():
            self._panel_host.close_panel()
            return
        self._exit_fullscreen()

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

    def _active_view(self) -> Optional[QWidget]:
        active_id = self._tab_mgr.get_active_tab_id()
        return self._views.get(active_id) if active_id is not None else None

    def _active_content_view(self) -> Optional[AxiomContentView]:
        view = self._active_view()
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
                url = ts.url if ts.url not in _SPECIAL_PAGES else self._settings.get("startup.home_url", "https://www.google.com")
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
        page = AxiomNewTabPage(self._chrome_theme(), parent=self._stack)
        page.navigate_requested.connect(self._on_navigate)
        page.suggestions_requested.connect(
            lambda query: page.search.set_suggestions(self._suggestions_for(query))
        )
        page.suggestion_activated.connect(self._on_suggestion_activated)
        page.theme_chosen.connect(self._on_chrome_theme_changed)
        page.recent_toggled.connect(self._on_recent_toggled)
        page.appearance_requested.connect(
            lambda: self._open_settings_section("Appearance")
        )
        self._refresh_new_tab(page)
        self._stack.addWidget(page)
        self._views[tab_id] = page
        self._newtab_tab_ids.add(tab_id)
        return page

    def _create_special_view(self, tab_id: int, url: str) -> QWidget:
        """Create the appropriate widget for an axiom:// URL."""
        factories = {
            "axiom://settings": self._create_settings_page,
            "axiom://history": self._create_history_page,
            "axiom://downloads": lambda: AxiomDownloadsPage(self._downloads, parent=self._stack),
            "axiom://bookmarks": self._create_bookmarks_page,
            "axiom://extensions": self._create_plugin_center,
        }
        page = factories[url]()
        page.apply_theme(self._chrome_theme())
        self._stack.addWidget(page)
        self._views[tab_id] = page
        self._special_tabs[url] = tab_id
        title, icon = _SPECIAL_PAGES[url]
        self._tab_bar.update_tab_title(tab_id, title)
        self._tab_bar.set_shell_icon(tab_id, icon)
        return page

    def _create_settings_page(self) -> AxiomSettingsPage:
        page = AxiomSettingsPage(
            self._adblock,
            self._settings,
            self._bookmarks,
            self._history,
            self._sync,
            parent=self._stack,
        )
        page.home_url_changed.connect(self._on_home_url_changed)
        page.search_engine_changed.connect(self._on_search_engine_changed)
        page.adblock_toggled.connect(self._on_adblock_toggled)
        page.restore_session_toggled.connect(self._on_restore_session_toggled)
        page.bookmarks_bar_toggled.connect(self._on_bookmarks_bar_toggled)
        page.bookmarks_imported.connect(self._on_bookmarks_imported)
        page.background_path_changed.connect(self._on_background_path_changed)
        page.recent_toggled.connect(self._on_recent_toggled)
        page.chrome_theme_changed.connect(self._on_chrome_theme_changed)
        page.chrome_imported.connect(self._on_chrome_profile_imported)
        page.history_cleared.connect(self._sync.schedule_sync)
        self._settings_page = page
        return page

    def _create_history_page(self) -> AxiomHistoryPage:
        page = AxiomHistoryPage(self._history, parent=self._stack)
        page.navigate_requested.connect(self._on_navigate)
        return page

    def _create_bookmarks_page(self) -> AxiomBookmarksPage:
        page = AxiomBookmarksPage(self._bookmarks, parent=self._stack)
        page.navigate_requested.connect(self._on_navigate)
        page.bookmark_removed.connect(self._on_bookmark_removed)
        page.transfer_requested.connect(lambda: self._open_settings_section("Bookmarks"))
        return page

    def _create_plugin_center(self) -> AxiomPluginCenter:
        page = AxiomPluginCenter(self._plugin_mgr, parent=self._stack)
        page.contributions_changed.connect(self._sync_plugin_contributions)
        self._plugin_center = page
        return page

    # Special tab helpers
    def _open_special_tab(self, url: str) -> None:
        """Switch to an existing axiom:// tab or create a new one."""
        self._panel_host.close_panel()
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

    def _open_settings_section(self, name: str) -> None:
        self._on_settings_requested()
        if self._settings_page is not None:
            self._settings_page.show_section(name)

    def _refresh_page(self, url: str) -> None:
        """Reload an internal page that is on screen; others reload when shown."""
        view = self._views.get(self._special_tabs.get(url, -1))
        if isinstance(view, LibraryPage) and view is self._active_view():
            view.refresh()

    # TabManager slots
    def _on_tab_created(self, tab_id: int, url: str) -> None:
        self._tab_bar.add_tab(tab_id, "New tab")
        if url in _SPECIAL_PAGES:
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
            # Special page: show its URL, disable nav buttons, refresh content
            self._address_bar.update_url(
                special_url.replace(_INTERNAL_SCHEME, _PUBLIC_SCHEME, 1),
                _SPECIAL_PAGES[special_url][1],
            )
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
            elif isinstance(view, LibraryPage):
                view.refresh()
        else:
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
            if isinstance(view, AxiomNewTabPage):
                self._refresh_new_tab(view)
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

    # Tab bar slots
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
        QTimer.singleShot(0, self._focus_search)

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

    # Fullscreen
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

    # Address bar slots
    def _on_navigate(self, text: str) -> None:
        # Special internal URLs
        internal = _internal_url(text)
        if internal:
            self._open_special_tab(internal)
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
            self._refresh_new_tab(view)

    # Content view slots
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

    # Bookmarks
    def _refresh_new_tab(self, page: AxiomNewTabPage) -> None:
        page.refresh(
            self._recent_pages(),
            self._settings.get("theme.background_path", ""),
            self._settings.get("newtab.show_recent", True),
        )

    def _refresh_new_tabs(self) -> None:
        for tab_id in tuple(self._newtab_tab_ids):
            view = self._views.get(tab_id)
            if isinstance(view, AxiomNewTabPage):
                self._refresh_new_tab(view)

    def _recent_pages(self) -> list[RecentPage]:
        """The latest distinct pages from history, with icons ONCA already has."""
        icons = {
            host_of(bookmark.url): bookmark.favicon_b64
            for bookmark in self._bookmarks.get_flat() if bookmark.favicon_b64
        }
        pages: dict[str, RecentPage] = {}
        for entry in self._history.get_recent(limit=_RECENT_LOOKBACK):
            if entry.url in pages:
                continue
            host = host_of(entry.url)
            icon = QIcon(favicon_pixmap(icons[host])) if host in icons else QIcon()
            pages[entry.url] = RecentPage(
                entry.url, entry.title or entry.url, host.removeprefix("www."),
                entry.timestamp, icon,
            )
            if len(pages) == _RECENT_PAGES:
                break
        return list(pages.values())

    def _refresh_bookmark_surfaces(self) -> None:
        self._bookmarks_bar.load_bookmarks(self._bookmarks.get_all())
        self._refresh_page("axiom://bookmarks")

    def _on_recent_toggled(self, visible: bool) -> None:
        self._settings.set("newtab.show_recent", visible)
        self._refresh_new_tabs()
        self._refresh_settings_page()
        self._sync.schedule_sync()

    def _refresh_settings_page(self) -> None:
        if self._settings_page is not None:
            self._settings_page.refresh(self._settings.get("bookmarks_bar_visible", False))

    def _on_background_path_changed(self, path: str) -> None:
        self._settings.set("theme.background_path", path)
        self._refresh_new_tabs()

    def _on_chrome_theme_changed(self, theme_name: str) -> None:
        """Apply a new browser chrome colour theme instantly, no restart needed."""
        self._settings.set("ui.chrome_theme", theme_name)
        self._apply_ui_theme(theme_name)
        self._sync.schedule_sync()

    def _chrome_theme(self) -> str:
        return self._settings.get("ui.chrome_theme", _DEFAULT_CHROME_THEME)

    def _apply_ui_theme(self, theme_name: str) -> None:
        # On the application, because suggestion popups have no parent window.
        QApplication.instance().setStyleSheet(build_global_qss(theme_name))
        self._tab_bar.apply_theme(theme_name)
        self._address_bar.apply_theme(theme_name)
        themed_pages = list(self._views.values())
        themed_pages.extend((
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
        tokens = theme_tokens(self._chrome_theme())
        apply_native_window_chrome(
            self,
            caption=tokens["chrome"],
            border=tokens["border"],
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
            self._sync.schedule_sync()

    def _on_chrome_profile_imported(self, result) -> None:
        if getattr(result, "bookmarks_added", 0):
            self._bookmarks_bar.load_bookmarks(self._bookmarks.get_all())
            self._queue_missing_favicons()
        self._sync.schedule_sync()

    def _on_bookmark_removed(self, url: str) -> None:
        self._bookmarks.remove(url)
        self._refresh_bookmark_surfaces()
        active_url, _, _ = self._active_page_info()
        if active_url == url:
            self._address_bar.set_bookmarked(False)
        self._sync.schedule_sync()

    def _on_folder_created(self, title: str) -> None:
        self._bookmarks.add_folder(title)
        self._refresh_bookmark_surfaces()
        self._sync.schedule_sync()

    def _on_folder_deleted(self, title: str) -> None:
        self._bookmarks.remove_folder(title)
        self._refresh_bookmark_surfaces()
        self._sync.schedule_sync()

    def _on_folder_renamed(self, old_title: str, new_title: str) -> None:
        self._bookmarks.rename_folder(old_title, new_title)
        self._refresh_bookmark_surfaces()
        self._sync.schedule_sync()

    def _on_add_to_folder_requested(self, folder_title: str) -> None:
        """Add the currently active page as a bookmark inside the named folder."""
        url, title, view = self._active_page_info()
        if not url:
            return
        favicon = self._capture_favicon(view)
        self._bookmarks.add(url, title, favicon, folder_title=folder_title)
        self._refresh_bookmark_surfaces()
        if not favicon:
            self._favicon_mgr.request_missing([url])
        self._sync.schedule_sync()

    def _add_current_bookmark(self) -> None:
        url, title, view = self._active_page_info()
        if not url:
            return
        favicon = self._capture_favicon(view)
        self._bookmarks.add(url, title, favicon)
        self._refresh_bookmark_surfaces()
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
        self._refresh_bookmark_surfaces()
        self._sync.schedule_sync()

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
            self._favicon_refresh_timer.start()

    def _refresh_favicon_surfaces(self) -> None:
        """Show newly fetched site icons."""
        self._refresh_bookmark_surfaces()
        self._refresh_new_tabs()

    def _toggle_bookmarks_bar(self) -> None:
        self._on_bookmarks_bar_toggled(not self._bookmarks_bar.isVisible())

    def _on_bookmarks_bar_toggled(self, visible: bool) -> None:
        self._bookmarks_bar.setVisible(visible)
        self._address_bar.set_bookmarks_bar_visible(visible)
        self._settings.set("bookmarks_bar_visible", visible)
        self._refresh_settings_page()
        self._sync.schedule_sync()

    # DevTools
    def _toggle_devtools(self) -> None:
        if self._devtools_panel.is_open():
            self._devtools_panel.close_panel()
        else:
            active_id = self._tab_mgr.get_active_tab_id()
            view = self._views.get(active_id) if active_id is not None else None
            if isinstance(view, AxiomContentView):
                self._devtools_panel.open_for(self._engine.profile, view.page())

    # Adblock
    def _on_adblock_toggled(self, enabled: bool) -> None:
        self._adblock.enabled = enabled
        self._settings.set("adblock_enabled", enabled)
        self._address_bar.refresh_shield()
        self._refresh_settings_page()
        self._sync.schedule_sync()

    # Settings handlers (from AxiomSettingsPage signals)
    def _on_settings_requested(self) -> None:
        self._open_special_tab("axiom://settings")

    def _on_sync_disconnect_requested(self) -> None:
        if confirm(
            self,
            "Disconnect ONCA Sync?",
            "Local data stays on this computer. ONCA will revoke its Google token "
            "and stop syncing until you reconnect.",
        ):
            self._sync.disconnect_account()

    def _on_sync_data_applied(self, changed: dict) -> None:
        if changed.get("bookmarks"):
            self._refresh_bookmark_surfaces()
            self._queue_missing_favicons()
        if changed.get("history"):
            self._refresh_page("axiom://history")
        if changed.get("settings"):
            self._nav_mgr.set_search_url(self._settings.get(
                "search.engine_url", "https://www.google.com/search?q={}"
            ))
            self._adblock.enabled = self._settings.get("adblock_enabled", True)
            visible = self._settings.get("bookmarks_bar_visible", False)
            self._bookmarks_bar.setVisible(visible)
            self._address_bar.set_bookmarks_bar_visible(visible)
            self._address_bar.refresh_shield()
            self._apply_ui_theme(self._chrome_theme())
        self._refresh_new_tabs()
        self._refresh_settings_page()

    def _on_history_requested(self) -> None:
        self._open_special_tab("axiom://history")

    def _on_downloads_requested(self) -> None:
        self._open_special_tab("axiom://downloads")

    def _on_bookmarks_requested(self) -> None:
        self._open_special_tab("axiom://bookmarks")

    def _on_extensions_requested(self) -> None:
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
        self._refresh_new_tabs()
        self._sync.schedule_sync()

    def _on_restore_session_toggled(self, enabled: bool) -> None:
        self._settings.set("startup.restore_session", enabled)
        self._sync.schedule_sync()

    # Downloads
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
                self._refresh_page("axiom://downloads")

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

    # Memory management
    def _check_memory_pressure(self) -> None:
        if self._resource_mgr.should_suspend_tabs():
            for tab_id in self._resource_mgr.get_suspension_candidates()[:2]:
                self._tab_mgr.suspend_tab(tab_id)

    # Window lifecycle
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
            if t.url not in _SPECIAL_PAGES   # don't persist internal pages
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

        size = self.size()
        if self.isMaximized() or self.isFullScreen():
            size = self.normalGeometry().size()
        self._settings.set("window.width", size.width())
        self._settings.set("window.height", size.height())
        try:
            self._settings.save()
        except OSError as exc:
            _log.error("Failed to save settings to disk: %s", exc)

        self._plugin_mgr.shutdown()
        event.accept()
