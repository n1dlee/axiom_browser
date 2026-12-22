from typing import Optional, Callable

from PyQt6.QtCore import QObject, pyqtSignal, QTimer, QUrl
from PyQt6.QtGui import QColor
from PyQt6.QtWebEngineCore import QWebEngineProfile, QWebEnginePage
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWidgets import QWidget


class _AxiomPage(QWebEnginePage):
    """
    Custom QWebEnginePage that routes new-window / new-tab requests
    (middle-click, Ctrl+click, target="_blank", window.open()) back to
    the owning view via a factory callback so the main window can open
    a proper background tab.
    """

    def __init__(self, profile: QWebEngineProfile, parent=None) -> None:
        super().__init__(profile, parent)
        self._factory: Optional[Callable[[], Optional[QWebEnginePage]]] = None

    def set_factory(self, factory: Callable[[], Optional[QWebEnginePage]]) -> None:
        self._factory = factory

    def createWindow(
        self, win_type: "QWebEnginePage.WebWindowType"
    ) -> Optional[QWebEnginePage]:
        if self._factory is not None:
            return self._factory()
        return None


class AxiomContentView(QWebEngineView):
    page_title_changed = pyqtSignal(int, str)   # tab_id, title
    page_url_changed   = pyqtSignal(int, QUrl)  # tab_id, url
    page_load_finished = pyqtSignal(int, bool)  # tab_id, ok
    page_icon_changed  = pyqtSignal(int)         # tab_id
    newtab_ready       = pyqtSignal(bool)

    # Emitted when the page requests a new tab (middle / Ctrl+click, _blank).
    # The main window must respond synchronously by calling accept_new_page().
    new_window_needed = pyqtSignal()

    def __init__(
        self,
        tab_id: int,
        profile: QWebEngineProfile,
        parent: Optional[QObject] = None,
    ) -> None:
        super().__init__(parent)
        self._tab_id = tab_id
        self._profile = profile
        self._pending_new_page: Optional[QWebEnginePage] = None
        self._newtab_pending = False
        self._newtab_ready = False
        # A hidden QWebEngineView can finish rendering before Chromium has a
        # native surface to present into.  Re-activate that surface only after
        # the view becomes current in the stack.  A view-owned timer makes the
        # refresh safe when tabs are opened/switched in a tight burst.
        self._surface_refresh_pass = 0
        self._surface_refresh_timer = QTimer(self)
        self._surface_refresh_timer.setSingleShot(True)
        self._surface_refresh_timer.timeout.connect(self._refresh_surface)
        self._setup_page(profile)
        self._connect_signals()

    # ── Setup ─────────────────────────────────────────────────────────

    def _setup_page(self, profile: QWebEngineProfile) -> None:
        page = _AxiomPage(profile, self)
        page.setBackgroundColor(QColor("#0C0C0E"))
        page.set_factory(self._on_new_page_requested)
        self.setPage(page)

    def _connect_signals(self) -> None:
        self.titleChanged.connect(self._on_title_changed)
        self.urlChanged.connect(self._on_url_changed)
        self.loadFinished.connect(self._on_load_finished)
        self.iconChanged.connect(self._on_icon_changed)

    # ── New-window plumbing ───────────────────────────────────────────

    def _on_new_page_requested(self) -> Optional[QWebEnginePage]:
        """
        Called synchronously by _AxiomPage.createWindow().
        Emits new_window_needed — the connected slot in main_window is
        also called synchronously (Qt direct connection) and must call
        accept_new_page() before returning so we can hand the page back
        to Chromium.
        """
        self._pending_new_page = None
        self.new_window_needed.emit()
        return self._pending_new_page

    def accept_new_page(self, page: QWebEnginePage) -> None:
        """Called by main_window in response to new_window_needed."""
        self._pending_new_page = page

    # ── Signal forwarders ─────────────────────────────────────────────

    def _on_title_changed(self, title: str) -> None:
        self.page_title_changed.emit(self._tab_id, title)

    def _on_url_changed(self, url: QUrl) -> None:
        self.page_url_changed.emit(self._tab_id, url)

    def _on_load_finished(self, ok: bool) -> None:
        if self._newtab_pending:
            self._newtab_pending = False
            self._newtab_ready = ok
            self.newtab_ready.emit(ok)
            if ok and self.isVisible():
                self.activate_for_display()
        self.page_load_finished.emit(self._tab_id, ok)

    def _on_icon_changed(self) -> None:
        self.page_icon_changed.emit(self._tab_id)

    # ── Public API ────────────────────────────────────────────────────

    def navigate(self, url: str) -> None:
        self._newtab_pending = False
        self._newtab_ready = False
        self.load(QUrl(url))

    def show_new_tab(self, html: str, base_url: QUrl, base_color: str) -> None:
        """Load the dashboard against a theme-matched compositor background.

        The main window may call this while the view is hidden.  Once loading
        finishes the complete WebEngine view can be moved into a real tab,
        avoiding a visible intermediate/skeleton page.
        """
        self.page().setBackgroundColor(QColor(base_color))
        self._newtab_ready = False
        self._newtab_pending = True
        self.setHtml(html, base_url)

    def rebind_tab_id(self, tab_id: int) -> None:
        """Assign a prewarmed view to the tab that is about to display it."""
        self._tab_id = tab_id

    def activate_for_display(self) -> None:
        """Make a hidden or resized WebEngine surface present its latest frame.

        Qt can report a hidden page as fully loaded while its renderer has not
        yet attached a frame sink to the visible widget.  This is most likely
        during rapid Ctrl+T or panel resizing.  Keep prepared pages Active and
        perform two compositor passes after the widget is actually visible.
        """
        self.resume()
        self.page().setVisible(True)
        self.setUpdatesEnabled(True)
        self.update()
        self._surface_refresh_pass = 0
        self._surface_refresh_timer.start(0)

    def _refresh_surface(self) -> None:
        if not self.isVisible():
            return

        page = self.page()
        page.setVisible(True)
        self.update()

        if self._newtab_ready:
            # Toggling a no-op compositing layer asks Chromium for a fresh
            # frame without reloading the dashboard or changing its layout.
            page.runJavaScript(
                "(() => {"
                "const root = document.documentElement;"
                "if (!root) return;"
                "root.style.transform = 'translateZ(0)';"
                "requestAnimationFrame(() => root.style.removeProperty('transform'));"
                "})();"
            )

        self._surface_refresh_pass += 1
        if self._surface_refresh_pass < 2:
            self._surface_refresh_timer.start(48)

    def suspend(self) -> None:
        self.page().setLifecycleState(QWebEnginePage.LifecycleState.Discarded)

    def resume(self) -> None:
        self.page().setLifecycleState(QWebEnginePage.LifecycleState.Active)

    @property
    def newtab_is_ready(self) -> bool:
        return self._newtab_ready

    @property
    def tab_id(self) -> int:
        return self._tab_id
