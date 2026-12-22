from pytestqt.qtbot import QtBot

from ui.content_view import AxiomContentView
from ui.main_window import AxiomMainWindow
from ui.newtab_page import generate_newtab_html
from ui.newtab_widget import AxiomNewTabPage


def test_newtab_html_exposes_clock_refresh_hook() -> None:
    """Keep the standalone HTML renderer valid for compatibility/export."""
    html = generate_newtab_html([])

    assert "window.AXIOM_REFRESH_NEW_TAB = update" in html
    assert "Opening a fresh workspace" not in html
    assert "ONCA workspace" in html


def test_new_tab_uses_native_surface_without_allocating_webengine(
    qtbot: QtBot,
) -> None:
    window = AxiomMainWindow()
    qtbot.addWidget(window)
    window.show()
    webviews_before = len(window.findChildren(AxiomContentView))
    old_count = window._tab_mgr.get_tab_count()

    window._on_new_tab_requested()
    active_id = window._tab_mgr.get_active_tab_id()

    assert active_id is not None
    assert window._tab_mgr.get_tab_count() == old_count + 1
    assert isinstance(window._views[active_id], AxiomNewTabPage)
    assert window._stack.currentWidget() is window._views[active_id]
    assert len(window.findChildren(AxiomContentView)) == webviews_before
    assert active_id in window._newtab_tab_ids

    window.close()


def test_rapid_new_tabs_and_panel_resizes_never_create_hidden_renderers(
    qtbot: QtBot,
) -> None:
    window = AxiomMainWindow()
    qtbot.addWidget(window)
    window.show()
    webviews_before = len(window.findChildren(AxiomContentView))
    created_ids: list[int] = []

    for index in range(20):
        window._on_new_tab_requested()
        active_id = window._tab_mgr.get_active_tab_id()
        assert active_id is not None
        created_ids.append(active_id)
        window._panel_host.show_panel("history" if index % 2 else "downloads")
        window._panel_host.close_panel()

    for tab_id in created_ids:
        window._tab_mgr.switch_to(tab_id)
        assert isinstance(window._views[tab_id], AxiomNewTabPage)
        assert window._stack.currentWidget() is window._views[tab_id]
        assert window._views[tab_id].isVisible()

    assert len(window.findChildren(AxiomContentView)) == webviews_before
    window.close()


def test_navigating_native_new_tab_promotes_it_to_webengine(qtbot: QtBot) -> None:
    window = AxiomMainWindow()
    qtbot.addWidget(window)
    window.show()
    window._on_new_tab_requested()
    tab_id = window._tab_mgr.get_active_tab_id()
    assert tab_id is not None
    native_page = window._views[tab_id]
    assert isinstance(native_page, AxiomNewTabPage)

    window._on_navigate("https://example.invalid/")

    assert isinstance(window._views[tab_id], AxiomContentView)
    assert window._stack.currentWidget() is window._views[tab_id]
    assert tab_id not in window._newtab_tab_ids
    assert window._stack.indexOf(native_page) == -1
    window.close()
