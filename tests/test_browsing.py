"""Browsing behaviour checked in a real window against a local web server."""

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import threading

from PyQt6.QtCore import Qt
import pytest

from core.adblock import AdBlockInterceptor
from core.suggestions import OmniboxSuggestion
from storage.downloads_manager import unique_download_name
from storage.history_manager import HistoryManager
from storage.session_manager import SessionManager
from storage.visit_recorder import VisitRecorder
from ui.address_bar import AxiomAddressBar
from ui.main_window import AxiomMainWindow


class _Handler(BaseHTTPRequestHandler):
    def do_GET(self) -> None:
        is_file = self.path == "/file.txt"
        body = b"NEW" if is_file else f"<title>Title {self.path}</title>".encode()
        self.send_response(200)
        if is_file:
            self.send_header("Content-Disposition", "attachment; filename=file.txt")
        self.send_header(
            "Content-Type", "application/octet-stream" if is_file else "text/html",
        )
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *_args) -> None:
        """Keep request lines out of the test output."""


@pytest.fixture
def site():
    server = ThreadingHTTPServer(("127.0.0.1", 0), _Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{server.server_port}"
    server.shutdown()
    server.server_close()


@pytest.fixture
def window(qtbot):
    value = AxiomMainWindow()
    qtbot.addWidget(value)
    value.show()
    yield value
    value.close()


def _open(qtbot, window, url) -> None:
    path = "/" + url.rsplit("/", 1)[1]
    window._on_navigate(url)
    qtbot.waitUntil(lambda: any(
        entry.title == f"Title {path}" for entry in window._history.get_recent()
    ), timeout=15_000)


def test_history_stores_each_page_with_its_own_title(qtbot, window, site) -> None:
    _open(qtbot, window, f"{site}/one")
    _open(qtbot, window, f"{site}/two")

    assert [(e.url, e.title) for e in window._history.get_recent()] == [
        (f"{site}/two", "Title /two"), (f"{site}/one", "Title /one"),
    ]


def test_alt_arrows_move_through_page_history(qtbot, window, site) -> None:
    _open(qtbot, window, f"{site}/one")
    _open(qtbot, window, f"{site}/two")
    view = window._active_content_view()

    qtbot.keyClick(window, Qt.Key.Key_Left, Qt.KeyboardModifier.AltModifier)
    qtbot.waitUntil(lambda: view.url().path() == "/one", timeout=15_000)
    qtbot.keyClick(window, Qt.Key.Key_Right, Qt.KeyboardModifier.AltModifier)
    qtbot.waitUntil(lambda: view.url().path() == "/two", timeout=15_000)


def test_session_is_saved_without_closing_the_window(qtbot, window, site) -> None:
    window._autosave_timer.setInterval(10)
    _open(qtbot, window, f"{site}/one")

    def saved_urls():
        return [tab.url for tab in SessionManager().restore_session() or []]

    qtbot.waitUntil(lambda: f"{site}/one" in saved_urls(), timeout=5_000)


def test_download_does_not_replace_an_existing_file(
    qtbot, window, site, tmp_path,
) -> None:
    (tmp_path / "file.txt").write_text("OLD")
    window._settings.set("downloads.save_directory", str(tmp_path))
    window._on_navigate(f"{site}/file.txt")

    numbered = tmp_path / "file (1).txt"
    qtbot.waitUntil(numbered.exists, timeout=15_000)

    assert numbered.read_text() == "NEW"
    assert (tmp_path / "file.txt").read_text() == "OLD"


def test_closing_the_window_during_a_download_is_quiet(
    qtbot, window, site, tmp_path,
) -> None:
    window._settings.set("downloads.save_directory", str(tmp_path))
    window._on_navigate(f"{site}/file.txt")
    qtbot.waitUntil(lambda: bool(window._active_download_paths), timeout=15_000)
    window.close()

    qtbot.waitUntil(lambda: not window._active_download_paths, timeout=15_000)


def test_download_name_avoids_files_still_being_downloaded(tmp_path) -> None:
    busy = {str(tmp_path / "a.txt"), str(tmp_path / "a (1).txt")}

    assert unique_download_name(str(tmp_path), "a.txt", busy) == "a (2).txt"
    assert unique_download_name(str(tmp_path), "b.txt", busy) == "b.txt"


def test_late_title_belongs_to_the_visit_it_arrived_for() -> None:
    history = HistoryManager()
    history.connect()
    visits = VisitRecorder(history)

    visits.begin(1, "https://a.example")
    visits.set_title(1, "A")
    visits.begin(1, "https://b.example")
    visits.end(1)
    visits.set_title(1, "Closed")
    visits.flush_all()

    assert {e.url: e.title for e in history.get_recent()} == {
        "https://a.example": "A", "https://b.example": "",
    }


@pytest.fixture
def omnibox(qtbot):
    bar = AxiomAddressBar(AdBlockInterceptor())
    qtbot.addWidget(bar)
    bar.show()
    bar.activateWindow()
    bar._url_input.setFocus()
    qtbot.waitUntil(bar._url_input.hasFocus)
    bar._url_input.setText("exa")
    bar.set_suggestions([
        OmniboxSuggestion("bookmark", "Example", "https://example.com", "example.com")
    ])
    assert bar._url_input.completer().popup().isVisible()
    events = []
    bar.navigate_requested.connect(events.append)
    bar.suggestion_activated.connect(lambda chosen: events.append(chosen.value))
    return bar, events


def test_choosing_a_suggestion_with_the_keyboard_opens_it_once(qtbot, omnibox) -> None:
    bar, events = omnibox
    popup = bar._url_input.completer().popup()
    qtbot.keyClick(popup, Qt.Key.Key_Down)
    qtbot.keyClick(popup, Qt.Key.Key_Return)

    assert events == ["https://example.com"]


def test_enter_without_a_highlighted_suggestion_uses_typed_text(qtbot, omnibox) -> None:
    bar, events = omnibox
    qtbot.keyClick(bar._url_input.completer().popup(), Qt.Key.Key_Return)

    assert events == ["exa"]
