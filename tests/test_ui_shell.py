from PyQt6.QtGui import QColor
from PyQt6.QtCore import Qt
from pytestqt.qtbot import QtBot

from core.adblock import AdBlockInterceptor
from core.commands import Command, CommandRegistry
from core.suggestions import OmniboxSuggestion
from core.tab_manager import TabManager
from plugins.manager import PluginManager
from storage.bookmarks_manager import BookmarksManager
from storage.history_manager import HistoryManager
from syncing.controller import SyncController
from syncing.models import GoogleAccount, SyncStatus
from system.settings_manager import SettingsManager
from ui.address_bar import AxiomAddressBar
from ui.find_bar import AxiomFindBar
from ui.icons import available_icons, shell_icon
from ui.command_palette import AxiomCommandPalette, TabPaletteEntry
from ui.panel_host import AxiomPanelHost, PanelContribution
from ui.profile_menu import AxiomMoreMenu, AxiomProfileMenu, google_account_icon
from ui.sidebar import AxiomSidebar
from ui.sync_section import AxiomSyncSection
from ui.tab_bar import AxiomTabBar
from ui.theme import (
    COLOR_CANVAS,
    _DEFAULT_CHROME_THEME,
    COLOR_TEXT_PRIMARY,
    COLOR_TEXT_SECONDARY,
    build_global_qss,
    theme_tokens,
)


def _relative_luminance(value: str) -> float:
    color = QColor(value)
    channels = (color.redF(), color.greenF(), color.blueF())

    def linear(channel: float) -> float:
        return channel / 12.92 if channel <= 0.04045 else ((channel + 0.055) / 1.055) ** 2.4

    red, green, blue = (linear(channel) for channel in channels)
    return 0.2126 * red + 0.7152 * green + 0.0722 * blue


def _contrast(foreground: str, background: str) -> float:
    first = _relative_luminance(foreground)
    second = _relative_luminance(background)
    lighter, darker = max(first, second), min(first, second)
    return (lighter + 0.05) / (darker + 0.05)


def test_shell_text_tokens_meet_normal_text_contrast() -> None:
    assert _contrast(COLOR_TEXT_PRIMARY, COLOR_CANVAS) >= 4.5
    assert _contrast(COLOR_TEXT_SECONDARY, COLOR_CANVAS) >= 4.5


def test_onca_oxblood_is_the_default_neutral_shell_palette() -> None:
    tokens = theme_tokens()
    accent = QColor(tokens["accent"])
    surface = QColor(tokens["surface_1"])

    assert _DEFAULT_CHROME_THEME == "ONCA Oxblood"
    assert accent.red() > accent.green() * 2
    assert abs(surface.red() - surface.green()) <= 3
    assert abs(surface.green() - surface.blue()) <= 3
    assert _contrast(tokens["text_primary"], tokens["bg"]) >= 4.5


def test_graphite_light_is_a_complete_high_contrast_shell_palette() -> None:
    tokens = theme_tokens("Graphite Light")
    assert tokens["mode"] == "light"
    assert _contrast(tokens["text_primary"], tokens["bg"]) >= 4.5
    qss = build_global_qss("Graphite Light")
    assert tokens["bg"] in qss
    assert tokens["surface_1"] in qss


def test_vector_icon_registry_renders_every_icon(qtbot: QtBot) -> None:
    assert {"back", "forward", "reload", "stop", "plus"} <= available_icons()
    for name in available_icons():
        assert not shell_icon(name).isNull()


def test_omnibox_escape_restores_committed_url(qtbot: QtBot) -> None:
    bar = AxiomAddressBar()
    qtbot.addWidget(bar)
    bar.show()
    bar.update_url("https://example.com")
    bar.focus_input()
    bar._url_input.setText("unfinished search")

    qtbot.keyClick(bar._url_input, Qt.Key.Key_Escape)

    assert bar._url_input.text() == "https://example.com"
    assert bar._url_input.accessibleName() == "Address and search bar"


def test_loading_state_updates_reload_button_semantics(qtbot: QtBot) -> None:
    bar = AxiomAddressBar()
    qtbot.addWidget(bar)

    bar.set_loading(True)
    assert bar._reload_btn.accessibleName() == "Stop loading"
    assert not bar._reload_btn.icon().isNull()

    bar.set_loading(False)
    assert bar._reload_btn.accessibleName() == "Reload"


def test_omnibox_exposes_bookmark_and_extension_actions(qtbot: QtBot) -> None:
    bar = AxiomAddressBar()
    qtbot.addWidget(bar)
    assert bar._bookmark_btn.accessibleName() == "Save this page"
    assert bar._extensions_btn.accessibleName() == "Extensions"

    bar.set_bookmarked(True)
    assert bar._bookmark_btn.accessibleName() == "Remove bookmark"
    assert bar._bookmark_btn.property("active") == "true"


def test_toolbar_exposes_profile_and_overflow_actions(qtbot: QtBot) -> None:
    bar = AxiomAddressBar()
    qtbot.addWidget(bar)

    assert bar._profile_btn.accessibleName() == "Google account"
    assert not bar._profile_btn.icon().isNull()
    assert bar._more_btn.accessibleName() == "Customize and control ONCA"

    destinations: list[str] = []
    settings_requests: list[bool] = []
    bar.new_tab_url_requested.connect(destinations.append)
    bar.settings_requested.connect(lambda: settings_requests.append(True))
    bar._profile_menu._account_action.trigger()
    bar._more_menu._settings_action.trigger()

    assert destinations == ["https://myaccount.google.com/"]
    assert settings_requests == [True]


def test_profile_and_more_menus_are_themed_and_emit_browser_commands(qtbot: QtBot) -> None:
    profile = AxiomProfileMenu()
    more = AxiomMoreMenu()
    qtbot.addWidget(profile)
    qtbot.addWidget(more)
    assert not google_account_icon().isNull()

    password_destinations: list[str] = []
    new_tabs: list[bool] = []
    profile.navigate_requested.connect(password_destinations.append)
    more.new_tab_requested.connect(lambda: new_tabs.append(True))
    profile._passwords_action.trigger()
    more._new_tab_action.trigger()
    profile.apply_theme("Graphite Light")
    more.apply_theme("Graphite Light")

    assert password_destinations == ["https://passwords.google.com/"]
    assert new_tabs == [True]
    assert not profile._settings_action.icon().isNull()
    assert not more._history_action.icon().isNull()


def test_profile_menu_switches_from_connect_to_real_account_state(qtbot: QtBot) -> None:
    profile = AxiomProfileMenu()
    qtbot.addWidget(profile)
    connect_requests: list[bool] = []
    sync_requests: list[bool] = []
    profile.connect_requested.connect(lambda: connect_requests.append(True))
    profile.sync_requested.connect(lambda: sync_requests.append(True))

    profile._sync_action.trigger()
    profile.set_account(
        GoogleAccount("subject", "person@example.com", "Person"), b""
    )
    profile.set_sync_status(SyncStatus("connected", "Ready to sync"))
    profile._sync_action.trigger()

    assert connect_requests == [True]
    assert sync_requests == [True]
    assert profile._title.text() == "Person"
    assert profile._subtitle.text() == "person@example.com"
    assert profile._account_action.isVisible()


def test_sync_settings_renders_success_and_error_states(qtbot: QtBot, tmp_path) -> None:
    settings = SettingsManager(str(tmp_path / "settings.json"))
    bookmarks = BookmarksManager(str(tmp_path / "bookmarks.json"))
    history = HistoryManager(str(tmp_path / "history.db"))
    history.connect()
    controller = SyncController(
        settings,
        bookmarks,
        history,
        TabManager(),
        PluginManager(tmp_path / "plugins"),
        data_dir=tmp_path / "sync",
    )
    section = AxiomSyncSection(controller, bookmarks, history)
    qtbot.addWidget(section)

    controller._set_status("success", "Sync complete", 123.0)
    section.apply_theme("Graphite Light")
    assert section._status.text() == "Sync complete"
    assert "Last successful sync" in section._last_sync.text()

    controller._set_status("error", "Network unavailable")
    assert section._status.text() == "Network unavailable"

    controller.shutdown()
    history.close()


def test_omnibox_populates_and_activates_ranked_suggestion(qtbot: QtBot) -> None:
    bar = AxiomAddressBar()
    qtbot.addWidget(bar)
    suggestion = OmniboxSuggestion(
        "tab", "Python docs", "https://docs.python.org", "docs.python.org", 12
    )
    activated: list[OmniboxSuggestion] = []
    bar.suggestion_activated.connect(activated.append)

    bar.set_suggestions([suggestion])
    label = suggestion.display_text
    bar._on_suggestion_activated(label)

    assert bar._completion_model.stringList() == [label]
    assert bar._url_input.text() == "https://docs.python.org"
    assert activated == [suggestion]


def test_zoom_indicator_only_appears_away_from_default(qtbot: QtBot) -> None:
    bar = AxiomAddressBar()
    qtbot.addWidget(bar)

    bar.set_zoom_factor(1.25)
    assert not bar._zoom_btn.isHidden()
    assert bar._zoom_btn.text() == "125%"
    assert "125 percent" in bar._zoom_btn.accessibleDescription()

    bar.set_zoom_factor(1.0)
    assert bar._zoom_btn.isHidden()


def test_find_bar_supports_keyboard_direction_and_match_status(qtbot: QtBot) -> None:
    find_bar = AxiomFindBar()
    qtbot.addWidget(find_bar)
    requested: list[tuple[str, bool]] = []
    find_bar.find_requested.connect(lambda text, backward: requested.append((text, backward)))
    find_bar.open_find("axiom")

    qtbot.keyClick(find_bar._input, Qt.Key.Key_Return)
    qtbot.keyClick(
        find_bar._input,
        Qt.Key.Key_Return,
        modifier=Qt.KeyboardModifier.ShiftModifier,
    )
    find_bar.set_result(2, 5)

    assert requested[-2:] == [("axiom", False), ("axiom", True)]
    assert find_bar._count.text() == "2 / 5"
    assert find_bar._count.accessibleName() == "Match 2 of 5"


def test_workspace_rail_uses_labeled_icon_buttons(qtbot: QtBot) -> None:
    rail = AxiomSidebar(AdBlockInterceptor())
    qtbot.addWidget(rail)

    buttons = (rail._bookmarks_btn, rail._history_btn, rail._downloads_btn, rail._settings_btn)
    assert [button.text() for button in buttons] == [
        "Bookmarks bar", "History", "Downloads", "Settings"
    ]
    assert all(button.accessibleName() for button in buttons)
    assert all(not button.icon().isNull() for button in buttons)

    rail.set_active_section("history")
    assert rail._history_btn.property("active") == "true"
    assert rail._settings_btn.property("active") == "false"

    rail.apply_theme("Graphite Light")
    assert not rail._history_btn.icon().isNull()


def test_workspace_rail_collapses_to_accessible_icon_strip(qtbot: QtBot) -> None:
    rail = AxiomSidebar(AdBlockInterceptor())
    qtbot.addWidget(rail)
    states: list[bool] = []
    rail.collapsed_changed.connect(states.append)

    rail.set_collapsed(True)

    assert rail.is_collapsed() is True
    assert rail.width() == 56
    assert rail._history_btn.text() == ""
    assert rail._history_btn.property("compact") == "true"
    assert rail._history_btn.accessibleName() == "History"
    assert rail._collapse_btn.accessibleName() == "Expand sidebar"
    assert states == [True]

    rail.toggle_collapsed()
    assert rail.width() == 184
    assert rail._history_btn.text() == "History"


def test_tab_strip_keeps_full_title_as_tooltip(qtbot: QtBot) -> None:
    tabs = AxiomTabBar()
    qtbot.addWidget(tabs)
    title = "A very long page title that must be visually truncated"

    tabs.add_tab(7, title)

    assert tabs._tab_bar.tabText(0).endswith("…")
    assert tabs._tab_bar.tabToolTip(0) == title
    assert tabs._new_btn.accessibleName() == "New tab"
    assert not tabs._new_btn.icon().isNull()


def test_new_tab_button_follows_last_open_tab(qtbot: QtBot) -> None:
    tabs = AxiomTabBar()
    tabs.resize(1000, tabs.height())
    qtbot.addWidget(tabs)
    tabs.show()
    tabs.add_tab(1, "First")
    tabs.add_tab(2, "Second")
    qtbot.wait(1)

    last_rect = tabs._tab_bar.tabRect(tabs._tab_bar.count() - 1)
    last_right = tabs._tab_bar.mapTo(tabs, last_rect.topRight()).x()
    gap = tabs._new_btn.x() - last_right

    assert 4 <= gap <= 12
    assert tabs._new_btn.x() < tabs.width() // 2


def test_command_palette_filters_commands_and_tabs(qtbot: QtBot) -> None:
    registry = CommandRegistry()
    registry.register(Command("tabs.new", "New tab", lambda: None))
    registry.register(Command("view.history", "Open history", lambda: None))
    palette = AxiomCommandPalette(registry)
    qtbot.addWidget(palette)

    palette.open_commands()
    palette._input.setText("history")
    assert palette._results.count() == 1
    assert palette._results.currentItem().data(Qt.ItemDataRole.UserRole) == "view.history"

    palette.open_tabs([TabPaletteEntry(5, "Python docs", "https://docs.python.org")])
    palette._input.setText("python")
    assert palette._results.count() == 1
    assert palette._results.currentItem().data(Qt.ItemDataRole.UserRole) == 5


def test_panel_host_register_show_toggle_and_remove(qtbot: QtBot) -> None:
    host = AxiomPanelHost()
    qtbot.addWidget(host)
    panel = AxiomAddressBar()
    host.register_panel(PanelContribution("demo", "Demo", panel, "plugin.demo"))

    assert host.show_panel("demo") is True
    assert host.active_panel_id == "demo"
    assert host.isVisible()
    assert host.show_panel("demo") is True
    assert host.active_panel_id is None

    assert host.unregister_source("plugin.demo") == 1
    assert host.show_panel("demo") is False
