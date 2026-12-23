from typing import Optional, Callable

from PyQt6.QtCore import QObject, Qt, pyqtSignal, QTimer, QUrl
from PyQt6.QtGui import QContextMenuEvent
from PyQt6.QtWebEngineCore import QWebEngineProfile, QWebEnginePage
from PyQt6.QtWebEngineWidgets import QWebEngineView

from ui.controls import round_corners


class _AxiomPage(QWebEnginePage):
    """
    Custom QWebEnginePage that routes new-window / new-tab requests
    (middle-click, Ctrl+click, target="_blank", window.open()) back to
    the owning view via a factory callback so the main window can open
    a proper tab.
    """

    def __init__(self, profile: QWebEngineProfile, parent=None) -> None:
        super().__init__(profile, parent)
        self._factory: Optional[Callable[[bool], Optional[QWebEnginePage]]] = None

    def set_factory(self, factory: Callable[[bool], Optional[QWebEnginePage]]) -> None:
        self._factory = factory

    def createWindow(
        self, win_type: "QWebEnginePage.WebWindowType"
    ) -> Optional[QWebEnginePage]:
        if self._factory is not None:
            background = win_type == QWebEnginePage.WebWindowType.WebBrowserBackgroundTab
            return self._factory(background)
        return None


class AxiomContentView(QWebEngineView):
    page_title_changed = pyqtSignal(int, str)   # tab_id, title
    page_url_changed   = pyqtSignal(int, QUrl)  # tab_id, url
    page_load_started  = pyqtSignal(int)        # tab_id
    page_load_finished = pyqtSignal(int, bool)  # tab_id, ok
    page_icon_changed  = pyqtSignal(int)         # tab_id

    # Emitted when the page requests a new tab (middle / Ctrl+click, _blank).
    # The main window must respond synchronously by calling accept_new_page().
    new_window_needed = pyqtSignal(bool)         # open in the background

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

    def _setup_page(self, profile: QWebEngineProfile) -> None:
        page = _AxiomPage(profile, self)
        # Pages without a background of their own expect white, as in other browsers.
        page.setBackgroundColor(Qt.GlobalColor.white)
        page.set_factory(self._on_new_page_requested)
        self.setPage(page)

    def _connect_signals(self) -> None:
        self.titleChanged.connect(self._on_title_changed)
        self.urlChanged.connect(self._on_url_changed)
        self.loadStarted.connect(lambda: self.page_load_started.emit(self._tab_id))
        self.loadFinished.connect(self._on_load_finished)
        self.iconChanged.connect(self._on_icon_changed)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        menu = self.createStandardContextMenu()
        round_corners(menu)
        menu.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        menu.popup(event.globalPos())

    def _on_new_page_requested(self, background: bool) -> Optional[QWebEnginePage]:
        """
        Called synchronously by _AxiomPage.createWindow().
        Emits new_window_needed — the connected slot in main_window is
        also called synchronously (Qt direct connection) and must call
        accept_new_page() before returning so we can hand the page back
        to Chromium.
        """
        self._pending_new_page = None
        self.new_window_needed.emit(background)
        return self._pending_new_page

    def accept_new_page(self, page: QWebEnginePage) -> None:
        """Called by main_window in response to new_window_needed."""
        self._pending_new_page = page

    def _on_title_changed(self, title: str) -> None:
        self.page_title_changed.emit(self._tab_id, title)

    def _on_url_changed(self, url: QUrl) -> None:
        self.page_url_changed.emit(self._tab_id, url)

    def _on_load_finished(self, ok: bool) -> None:
        self.page_load_finished.emit(self._tab_id, ok)

    def _on_icon_changed(self) -> None:
        self.page_icon_changed.emit(self._tab_id)

    def navigate(self, url: str) -> None:
        self.load(QUrl(url))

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

        self._surface_refresh_pass += 1
        if self._surface_refresh_pass < 2:
            self._surface_refresh_timer.start(48)

    def suspend(self) -> None:
        self.page().setLifecycleState(QWebEnginePage.LifecycleState.Discarded)

    def resume(self) -> None:
        self.page().setLifecycleState(QWebEnginePage.LifecycleState.Active)

    @property
    def tab_id(self) -> int:
        return self._tab_id
