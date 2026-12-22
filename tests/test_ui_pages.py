"""Internal pages, the new tab page and the window shell around them."""

from PyQt6.QtCore import QPoint, Qt
import pytest

from system.window_frame import FrameZone
from ui.bookmarks_page import AxiomBookmarksPage
from ui.rows import LinkRow
from ui.download_bar import AxiomDownloadBar, format_bytes
from ui.downloads_page import AxiomDownloadsPage
from ui.history_page import AxiomHistoryPage
from ui.main_window import AxiomMainWindow, _internal_url
from ui.newtab_widget import AxiomNewTabPage
from ui.newtab_panels import time_ago
from ui.settings_page import AxiomSettingsPage
from ui.tab_bar import AxiomTabBar


@pytest.fixture
def window(qtbot):
    shell = AxiomMainWindow()
    qtbot.addWidget(shell)
    shell.show()
    yield shell
    shell.close()


def _rows(page) -> list[str]:
    return [row.accessibleName() for row in page.findChildren(LinkRow) if not row.isHidden()]


@pytest.mark.parametrize("typed", ["onca://history", "ONCA://History/", "axiom://history"])
def test_both_internal_schemes_name_the_same_page(typed) -> None:
    assert _internal_url(typed) == "axiom://history"


@pytest.mark.parametrize("typed", ["onca://nothing", "history", "https://onca/"])
def test_other_addresses_are_not_internal(typed) -> None:
    assert _internal_url(typed) == ""


@pytest.mark.parametrize(("name", "page_type"), [
    ("settings", AxiomSettingsPage),
    ("history", AxiomHistoryPage),
    ("downloads", AxiomDownloadsPage),
    ("bookmarks", AxiomBookmarksPage),
])
def test_internal_pages_open_once_as_tabs(window, name, page_type) -> None:
    window._on_navigate(f"onca://{name}")
    count = window._tab_mgr.get_tab_count()
    assert isinstance(window._stack.currentWidget(), page_type)
    assert window._address_bar._url_input.text() == f"onca://{name}"

    window._on_new_tab_requested()
    window._on_navigate(f"onca://{name}")

    assert isinstance(window._stack.currentWidget(), page_type)
    assert window._tab_mgr.get_tab_count() == count + 1


def test_new_tab_puts_the_cursor_into_its_search_field(qtbot, window) -> None:
    window.activateWindow()
    window._on_new_tab_requested()
    page = window._stack.currentWidget()
    assert isinstance(page, AxiomNewTabPage)
    qtbot.waitUntil(page.search.hasFocus)

    opened = []
    page.search.navigate_requested.connect(opened.append)
    page.search.setText("onca browser")
    qtbot.keyClick(page.search, Qt.Key.Key_Return)
    assert opened == ["onca browser"]


def test_new_tab_offers_recent_pages_until_it_is_told_not_to(window) -> None:
    window._history.add_entry("https://jaguar.example/", "Jaguar facts")
    assert [page.title for page in window._recent_pages()] == ["Jaguar facts"]

    window._settings.set("newtab.show_recent", False)
    window._refresh_new_tabs()
    page = window._views[next(iter(window._newtab_tab_ids))]
    assert page._recent.isHidden()


@pytest.mark.parametrize(("age", "text"), [
    (-5, "Just now"), (59, "Just now"), (60, "1 min ago"), (3600, "1 hr ago"),
    (86400, "Yesterday"), (3 * 86400, "3 days ago"),
])
def test_time_ago(age, text) -> None:
    assert time_ago(1_000_000 - age, 1_000_000) == text


def test_settings_search_opens_the_section_of_a_match(window) -> None:
    window._on_navigate("onca://settings")
    page = window._stack.currentWidget()
    page._search.setText("block trackers")
    results = page._results.findChildren(LinkRow)
    assert [row.accessibleName() for row in results] == ["Block ads and trackers"]

    results[0].activated.emit()

    assert page.active_section() == "Privacy"
    assert page._search.text() == ""


def test_bookmarks_page_lists_folders_filters_and_removes(window) -> None:
    window._bookmarks.add("https://a.example/", "Alpha")
    window._bookmarks.add("https://b.example/", "Beta", folder_title="Work")
    window._on_navigate("onca://bookmarks")
    page = window._stack.currentWidget()
    assert _rows(page) == ["Alpha", "Beta"]

    page._search.setText("work")
    assert _rows(page) == ["Beta"]
    page._search.clear()

    page.bookmark_removed.emit("https://a.example/")
    assert not window._bookmarks.contains("https://a.example/")
    assert _rows(page) == ["Beta"]


def test_download_shelf_keeps_running_downloads_when_hidden(qtbot) -> None:
    class Item:
        def __init__(self, running):
            self.running = running

        def is_running(self):
            return self.running

    shelf = AxiomDownloadBar()
    qtbot.addWidget(shelf)
    removed = []
    shelf._remove_item = removed.append
    running, finished = Item(True), Item(False)
    shelf._items = [running, finished]
    shelf.show()

    shelf._hide_shelf()

    assert shelf.isHidden()
    assert removed == [finished]


@pytest.mark.parametrize(("size", "text"), [(0, "0 B"), (2048, "2 KB")])
def test_format_bytes(size, text) -> None:
    assert format_bytes(size) == text


def test_only_empty_strip_space_moves_the_window(qtbot) -> None:
    strip = AxiomTabBar()
    qtbot.addWidget(strip)
    strip.resize(1000, strip.height())
    strip.show()
    strip.add_tab(1, "First")
    qtbot.wait(1)

    def zone(widget):
        return strip.frame_zone(widget.mapTo(strip, widget.rect().center()))

    tab = strip._tab_bar.mapTo(strip, strip._tab_bar.tabRect(0).center())
    assert strip.frame_zone(tab) is FrameZone.CONTENT
    assert zone(strip._new_btn) is FrameZone.CONTENT
    assert strip.frame_zone(QPoint(strip.width() // 2, strip.height() // 2)) is FrameZone.CAPTION


def test_turning_the_blocker_off_shows_on_the_shield_button(window) -> None:
    bar = window._address_bar
    bar._interceptor.enabled = False
    bar.refresh_shield()
    assert bar._shield_btn.accessibleName() == "Privacy shield: off"
