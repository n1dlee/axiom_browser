"""Buttons, shortcuts and page requests in the assembled main window."""

import json
from pathlib import Path

import pytest
from PyQt6.QtCore import QPoint, Qt, QUrl
from PyQt6.QtGui import QKeySequence, QPdfWriter, QShortcut
from PyQt6.QtPdf import QPdfDocument
from PyQt6.QtTest import QTest
from PyQt6.QtWebEngineCore import QWebEnginePage
from PyQt6.QtWidgets import QApplication, QMessageBox, QPushButton

from core.commands import Command, CommandRegistry
from plugins.manager import PluginManager
from plugins.runtime import PluginRuntimeError
from system.print_job import send_pages
from system.settings_manager import SettingsManager
from ui.command_palette import AxiomCommandPalette
from ui.main_window import AxiomMainWindow
from ui.page_printer import PrintDialog
from ui.plugin_panel import render_panel

_READING_LIST = "com.axiom.reading-list"
_FIRST = "data:text/html,<title>First</title>first"


@pytest.fixture
def window(qtbot):
    win = AxiomMainWindow()
    qtbot.addWidget(win)
    yield win
    win.close()


@pytest.fixture
def agree(monkeypatch):
    monkeypatch.setattr(
        QMessageBox, "question", lambda *_args, **_kwargs: QMessageBox.StandardButton.Yes
    )


def _package(folder: Path, name: str, code: str, version: str = "1.0.0", **fields) -> Path:
    path = folder / f"{name}-{version}"
    path.mkdir()
    manifest = {
        "manifest_version": 1, "id": f"com.example.{name}", "name": name, "version": version,
        "entrypoint": "main.py", "permissions": [],
        "contributes": {"commands": [{"id": "run", "title": f"Run {name}"}]},
    }
    (path / "manifest.json").write_text(json.dumps({**manifest, **fields}), encoding="utf-8")
    (path / "main.py").write_text(code, encoding="utf-8")
    return path


def _button(page, name: str) -> QPushButton:
    return next(b for b in page.findChildren(QPushButton) if b.accessibleName() == name)


def _open_page(window, qtbot, url: str = _FIRST):
    window._open_url_in_new_tab(url)
    view = window._active_view()
    qtbot.waitUntil(lambda: view.title() == "First" and not view.page().isLoading(), timeout=8000)
    return view


# Tabs
def test_link_to_a_new_window_opens_in_front_and_ctrl_click_behind(window, qtbot) -> None:
    view = _open_page(window, qtbot)
    opener = view.tab_id
    kinds = QWebEnginePage.WebWindowType

    view.page().createWindow(kinds.WebBrowserBackgroundTab)
    assert window._tab_mgr.get_active_tab_id() == opener
    view.page().createWindow(kinds.WebBrowserTab)
    popup = window._tab_mgr.get_active_tab_id()
    assert popup != opener

    window._views[popup].page().windowCloseRequested.emit()
    qtbot.waitUntil(lambda: popup not in window._views)
    assert window._tab_mgr.get_active_tab_id() == opener


def test_middle_click_closes_a_tab(window) -> None:
    window._on_new_tab_requested()
    strip = window._tab_bar._tab_bar
    count = strip.count()
    QTest.mouseClick(strip, Qt.MouseButton.MiddleButton, pos=strip.tabRect(0).center())
    assert strip.count() == count - 1


def test_tabs_closed_together_can_be_reopened(window) -> None:
    window._on_new_tab_requested()
    keep = window._tab_mgr.get_active_tab_id()
    other = window._tab_mgr.create_tab("")
    window._nav_mgr.set_current_url(other, "http://localhost:9/one")
    window._on_tab_close_others(keep)
    assert window._closed_tabs_stack == ["http://localhost:9/one"]


def test_duplicating_a_new_tab_gives_a_new_tab(window) -> None:
    window._on_new_tab_requested()
    window._on_tab_duplicate(window._tab_mgr.get_active_tab_id())
    assert window._tab_mgr.get_active_tab_id() in window._newtab_tab_ids


# Page actions
def test_page_actions_explain_themselves_without_a_web_page(window) -> None:
    window._on_history_requested()
    assert not window._address_bar._bookmark_btn.isEnabled()
    for action in (window._open_find, window._print_page, window._reset_zoom,
                   window._toggle_devtools, window._add_current_bookmark):
        window._toast.hide()
        action()
        assert not window._toast.isHidden()


def test_escape_is_left_to_sites_until_the_shell_needs_it(window, qtbot) -> None:
    _open_page(window, qtbot)
    assert not window._escape_shortcut.isEnabled()
    window._open_find()
    assert window._escape_shortcut.isEnabled()
    window._handle_escape()
    assert not window._escape_shortcut.isEnabled()


def test_site_permission_is_answered_after_the_dialog(window, qtbot) -> None:
    view = _open_page(window, qtbot)
    answers = []

    class Request:
        """Stands in for the Qt value, which only a secure page can create."""

        def __init__(self, _source=None) -> None:
            self.origin = lambda: QUrl("https://maps.example")
            self.permissionType = lambda: kind
            self.grant = lambda: answers.append("grant")
            self.deny = lambda: answers.append("deny")

    from ui import page_requests

    kind = page_requests._Type.Geolocation
    original = page_requests.QWebEnginePermission
    page_requests.QWebEnginePermission = Request
    try:
        for label in ("Allow", "Block"):
            window._page_requests._on_permission(view, Request())
            box = window.findChildren(QMessageBox)[-1]
            assert "maps.example wants to know your location" in box.text()
            next(b for b in box.buttons() if b.text() == label).click()
            qtbot.waitUntil(lambda: len(answers) == ("Allow", "Block").index(label) + 1)
    finally:
        page_requests.QWebEnginePermission = original
    assert answers == ["grant", "deny"]


def test_palette_runs_a_command_on_one_click(qtbot) -> None:
    ran = []
    registry = CommandRegistry()
    registry.register(Command("demo.run", "Run demo", lambda: ran.append(True)))
    palette = AxiomCommandPalette(registry)
    qtbot.addWidget(palette)
    palette.command_requested.connect(registry.execute)
    palette.open_commands()
    results = palette._results
    QTest.mouseClick(
        results.viewport(), Qt.MouseButton.LeftButton,
        pos=results.visualItemRect(results.item(0)).center(),
    )
    assert ran == [True]


# Home page
def test_home_page_opens_when_there_is_nothing_to_restore(window, monkeypatch) -> None:
    opened = []
    monkeypatch.setattr(window, "_open_url_in_new_tab", opened.append)
    window._on_home_url_changed("example.com")
    window._open_start_page()
    assert opened == ["https://example.com/"]
    window._on_home_url_changed("")
    window._open_start_page()
    assert len(opened) == 1


def test_old_default_home_page_counts_as_unset() -> None:
    settings = SettingsManager()
    settings.set("startup.home_url", "https://www.google.com")
    assert settings.home_url() == ""


# Printing
def test_print_dialog_never_talks_to_the_printer(qtbot, monkeypatch) -> None:
    def fail(*_args, **_kwargs):
        raise AssertionError("an offline printer would freeze the browser here")

    monkeypatch.setattr("system.print_job.QPrinter", fail)
    dialog = PrintDialog()
    qtbot.addWidget(dialog)
    dialog._destination.setCurrentText("Save as PDF")
    assert dialog.printer_name() == ""
    assert not dialog._copies.isEnabled()
    dialog._orientation.setCurrentText("Landscape")
    assert dialog.page_layout().orientation() == dialog.page_layout().Orientation.Landscape


def test_page_is_printed_once_per_copy(window, qtbot, tmp_path) -> None:
    view = _open_page(window, qtbot)
    pdfs = []
    view.page().printToPdf(lambda data: pdfs.append(bytes(data)))
    qtbot.waitUntil(lambda: bool(pdfs), timeout=8000)

    target = tmp_path / "paper.pdf"
    paper = QPdfWriter(str(target))
    assert send_pages(pdfs[0], paper, copies=2) == ""
    printed = QPdfDocument(None)
    printed.load(str(target))
    assert printed.pageCount() == 2
    printed.close()
    assert send_pages(b"not a pdf", paper) != ""


# Extensions
def test_bundled_extension_works_from_install_to_removal(window, qtbot, agree) -> None:
    window._on_extensions_requested()
    page = window._plugin_center
    _button(page, "Install Reading List").click()
    assert window._plugin_mgr.get(_READING_LIST).enabled
    assert window._commands.get(f"{_READING_LIST}.save-page")

    window._extensions.show_panel(_READING_LIST, "reading-list")
    panel_id = f"{_READING_LIST}.reading-list"
    assert window._panel_host.active_panel_id == panel_id
    _button(page, "Install Page Notes").click()
    assert window._panel_host.active_panel_id == panel_id

    window._nav_mgr.set_current_url(_open_page(window, qtbot).tab_id, "https://example.com/a")
    window._commands.execute(f"{_READING_LIST}.save-page")
    assert window._toast.text() == "Page saved to Reading List."
    panel = window._panel_host._stack.currentWidget()
    assert "First" in panel._content.toPlainText()
    with qtbot.waitSignal(window._extensions.link_requested) as opened:
        panel._on_link(QUrl("https://example.com/a"))
    assert opened.args == ["https://example.com/a"]

    page._remove(_READING_LIST)
    assert window._commands.by_source(_READING_LIST) == []
    assert window._panel_host.active_panel_id is None


def test_toolbar_lists_what_extensions_can_do(window, agree) -> None:
    button = window._address_bar._extensions_btn
    button.click()
    assert window._plugin_center is not None
    _button(window._plugin_center, "Install Reading List").click()
    button.click()
    menu = QApplication.activePopupWidget()
    labels = [action.text() for action in menu.actions() if action.text()]
    menu.close()
    assert labels == [
        "Reading List", "Save page to Reading List", "Open Reading List", "Manage extensions",
    ]


def test_extension_shortcut_works_unless_the_browser_uses_it(window, agree, tmp_path) -> None:
    code = "def handle(event, payload, state): return {'message': 'pressed'}"
    window._on_extensions_requested()
    for name, keys in (("free", "Ctrl+Alt+Y"), ("taken", "Ctrl+T"), ("typing", "Ctrl+C")):
        window._plugin_center._install_from(_package(tmp_path, name, code, contributes={
            "commands": [{"id": "run", "title": name, "shortcut": keys}],
        }))
    shown = {
        name: window._commands.get(f"com.example.{name}.run").shortcut
        for name in ("free", "taken", "typing")
    }
    assert shown == {"free": "Ctrl+Alt+Y", "taken": "", "typing": ""}
    keys = [s.key() for s in window.findChildren(QShortcut) if s.isEnabled()]
    assert keys.count(QKeySequence("Ctrl+T")) == 1
    next(s for s in window._extensions._shortcuts).activated.emit()
    assert window._toast.text() == "pressed"


def test_update_with_a_new_permission_keeps_the_extension_on(window, agree, tmp_path) -> None:
    code = "def handle(event, payload, state): return None"
    window._on_extensions_requested()
    install = window._plugin_center._install_from
    install(_package(tmp_path, "demo", code))
    install(_package(tmp_path, "demo", code, "1.1.0", permissions=["tabs.read"]))
    record = window._plugin_mgr.get("com.example.demo")
    assert (record.manifest.version, record.enabled) == ("1.1.0", True)


def test_restored_extension_starts_without_holding_up_the_window(qtbot, tmp_path) -> None:
    code = (
        "import time\ntime.sleep(1)\n"
        "def handle(event, payload, state): return {'message': 'ready'}\n"
    )
    first = AxiomMainWindow()
    qtbot.addWidget(first)
    first._plugin_mgr.install(_package(tmp_path, "late", code))
    first._plugin_mgr.enable("com.example.late")
    first.close()

    second = AxiomMainWindow()
    qtbot.addWidget(second)
    assert second._commands.get("com.example.late.run") is None
    # Saved while it is still starting, it must not be forgotten.
    second._plugin_mgr._save_states()
    assert PluginManager(second._plugin_mgr.root).pending_restore() == ("com.example.late",)
    qtbot.waitUntil(
        lambda: second._commands.get("com.example.late.run") is not None, timeout=9000
    )
    second.close()


def test_plugin_may_use_its_own_modules_and_survives_a_crash(tmp_path) -> None:
    source = _package(tmp_path, "crash", (
        "import helper, os\n"
        "def handle(event, payload, state):\n"
        "    if event == 'activate': state['on'] = helper.VALUE\n"
        "    if payload.get('die'): os._exit(3)\n"
        "    return state.get('on')\n"
    ))
    (source / "helper.py").write_text("VALUE = 'active'", encoding="utf-8")
    manager = PluginManager(tmp_path / "host")
    plugin_id = manager.install(source).manifest.plugin_id
    manager.enable(plugin_id)
    for _ in range(4):
        with pytest.raises(PluginRuntimeError):
            manager.invoke(plugin_id, "command", {"die": True})
        assert manager.invoke(plugin_id, "command") == "active"
    assert manager.get(plugin_id).enabled
    manager.shutdown()


def test_panel_data_is_shown_as_text_and_safe_links() -> None:
    shown = render_panel([
        {"title": "<b>Docs</b>", "url": "https://example.com/?a=1&b=2", "note": "one\ntwo"},
        {"title": "Script", "url": "javascript:alert(1)"},
        "plain",
    ])
    assert '<a href="https://example.com/?a=1&amp;b=2">&lt;b&gt;Docs&lt;/b&gt;</a>' in shown
    assert "one<br>two" in shown
    assert "javascript" not in shown
    assert "Nothing here yet" in render_panel([])


def test_toast_stays_inside_the_window(window) -> None:
    window._toast.show_message("word " * 200)
    assert window.rect().contains(window._toast.geometry())
    assert window._toast.geometry().topLeft() != QPoint(0, 0)
