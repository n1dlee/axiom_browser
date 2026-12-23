"""Navigation toolbar with the omnibox and the browser actions."""

from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import QObject, Qt, pyqtSignal
from PyQt6.QtGui import QAction
from PyQt6.QtWidgets import QHBoxLayout, QLineEdit, QPushButton, QSizePolicy, QWidget

from core.adblock import AdBlockInterceptor
from core.suggestions import OmniboxSuggestion
from ui.controls import IconButton, repolish, retint
from ui.icons import shell_icon
from ui.omnibox import OmniboxInput
from ui.profile_menu import AxiomMoreMenu
from ui.shield_menu import ShieldMenu
from ui.theme import _DEFAULT_CHROME_THEME, theme_tokens

TOOLBAR_HEIGHT = 50


class AxiomAddressBar(QWidget):
    navigate_requested = pyqtSignal(str)
    back_requested = pyqtSignal()
    forward_requested = pyqtSignal()
    reload_requested = pyqtSignal()
    bookmark_requested = pyqtSignal()
    adblock_toggled = pyqtSignal(bool)
    privacy_settings_requested = pyqtSignal()
    extensions_requested = pyqtSignal()
    extensions_menu_requested = pyqtSignal(QWidget)  # the button to open below
    new_tab_requested = pyqtSignal()
    new_tab_url_requested = pyqtSignal(str)
    history_requested = pyqtSignal()
    downloads_requested = pyqtSignal()
    bookmarks_requested = pyqtSignal()
    bookmarks_bar_toggled = pyqtSignal(bool)
    print_requested = pyqtSignal()
    settings_requested = pyqtSignal()
    about_requested = pyqtSignal()
    sync_connect_requested = pyqtSignal()
    sync_now_requested = pyqtSignal()
    sync_disconnect_requested = pyqtSignal()
    sync_settings_requested = pyqtSignal()
    suggestions_requested = pyqtSignal(str)
    suggestion_activated = pyqtSignal(object)
    zoom_reset_requested = pyqtSignal()

    def __init__(
        self, interceptor: AdBlockInterceptor, parent: Optional[QObject] = None
    ) -> None:
        super().__init__(parent)
        self.setObjectName("toolbar")
        self.setAttribute(Qt.WidgetAttribute.WA_StyledBackground)
        self.setFixedHeight(TOOLBAR_HEIGHT)
        self._interceptor = interceptor
        self._theme_name = _DEFAULT_CHROME_THEME
        self._committed_url = ""
        self._page_icon = "search"
        self._setup_ui()
        self._connect_signals()
        self.refresh_shield()

    def _setup_ui(self) -> None:
        self._back_btn = self._nav_button("back", "Go back", "Alt+Left")
        self._forward_btn = self._nav_button("forward", "Go forward", "Alt+Right")
        self._reload_btn = self._nav_button("reload", "Reload", "F5")
        self._back_btn.setEnabled(False)
        self._forward_btn.setEnabled(False)

        self._url_input = OmniboxInput()
        self._url_input.setObjectName("omnibox")
        self._url_input.setPlaceholderText("Search or enter address")
        self._url_input.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._url_input.setFixedHeight(36)
        self._leading_icon = QAction(self._url_input)
        self._url_input.addAction(self._leading_icon, QLineEdit.ActionPosition.LeadingPosition)

        self._zoom_btn = QPushButton("100%")
        self._zoom_btn.setObjectName("zoom-indicator")
        self._zoom_btn.setAccessibleName("Reset page zoom")
        self._zoom_btn.setToolTip("Reset page zoom  (Ctrl+0)")
        self._zoom_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._zoom_btn.hide()

        self._bookmark_btn = self._action_button("star", "Save this page", "Ctrl+D")
        self._shield_btn = self._action_button("shield", "Privacy shield")
        self._downloads_btn = self._action_button("download", "Downloads", "Ctrl+J")
        self._extensions_btn = self._action_button("extensions", "Extensions")
        self._more_btn = self._action_button("menu", "Menu")
        self._shield_menu = ShieldMenu(self._interceptor, self)
        self._more_menu = AxiomMoreMenu(self)
        self._profile_menu = self._more_menu.profile

        layout = QHBoxLayout(self)
        layout.setContentsMargins(15, 0, 15, 0)
        layout.setSpacing(7)
        for button in (self._back_btn, self._forward_btn, self._reload_btn):
            layout.addWidget(button)
        layout.addSpacing(5)
        layout.addWidget(self._url_input, 1)
        layout.addWidget(self._zoom_btn)
        for button in (
            self._bookmark_btn, self._shield_btn, self._downloads_btn,
            self._extensions_btn, self._more_btn,
        ):
            layout.addWidget(button)

    @staticmethod
    def _nav_button(icon: str, label: str, shortcut: str) -> IconButton:
        return IconButton(icon, label, shortcut, object_name="nav-btn")

    @staticmethod
    def _action_button(icon: str, label: str, shortcut: str = "") -> IconButton:
        return IconButton(icon, label, shortcut, object_name="toolbar-action")

    def _connect_signals(self) -> None:
        self._back_btn.clicked.connect(self.back_requested)
        self._forward_btn.clicked.connect(self.forward_requested)
        self._reload_btn.clicked.connect(self.reload_requested)
        self._url_input.navigate_requested.connect(self.navigate_requested)
        self._url_input.escape_pressed.connect(self._restore_committed_url)
        self._url_input.suggestions_requested.connect(self.suggestions_requested)
        self._url_input.suggestion_activated.connect(self.suggestion_activated)
        self._zoom_btn.clicked.connect(self.zoom_reset_requested)
        self._bookmark_btn.clicked.connect(self.bookmark_requested)
        self._downloads_btn.clicked.connect(self.downloads_requested)
        self._extensions_btn.clicked.connect(
            lambda: self.extensions_menu_requested.emit(self._extensions_btn)
        )
        self._leading_icon.triggered.connect(lambda _checked=False: self.focus_input())
        self._shield_btn.clicked.connect(
            lambda: self._shield_menu.open_below(self._shield_btn)
        )
        self._more_btn.clicked.connect(lambda: self._more_menu.open_below(self._more_btn))
        self._shield_menu.adblock_toggled.connect(self.adblock_toggled)
        self._shield_menu.settings_requested.connect(self.privacy_settings_requested)

        menu = self._more_menu
        menu.new_tab_requested.connect(self.new_tab_requested)
        menu.history_requested.connect(self.history_requested)
        menu.downloads_requested.connect(self.downloads_requested)
        menu.bookmarks_requested.connect(self.bookmarks_requested)
        menu.bookmarks_bar_toggled.connect(self.bookmarks_bar_toggled)
        menu.print_requested.connect(self.print_requested)
        menu.extensions_requested.connect(self.extensions_requested)
        menu.settings_requested.connect(self.settings_requested)
        menu.about_requested.connect(self.about_requested)

        profile = self._profile_menu
        profile.navigate_requested.connect(self.new_tab_url_requested)
        profile.connect_requested.connect(self.sync_connect_requested)
        profile.sync_requested.connect(self.sync_now_requested)
        profile.disconnect_requested.connect(self.sync_disconnect_requested)
        profile.sync_settings_requested.connect(self.sync_settings_requested)

    def _restore_committed_url(self) -> None:
        self._url_input.setText(self._committed_url)
        self._url_input.selectAll()

    def update_url(self, url: str, icon: str = "") -> None:
        """Show the address of the active page and an icon for its kind."""
        self._committed_url = url
        self._page_icon = icon or ("globe" if url else "search")
        self._refresh_leading_icon()
        if not self._url_input.hasFocus():
            self._url_input.setText(url)
            self._url_input.setCursorPosition(0)

    def set_suggestions(self, suggestions: list[OmniboxSuggestion]) -> None:
        self._url_input.set_suggestions(suggestions)

    def set_loading(self, loading: bool) -> None:
        self._reload_btn.set_icon("stop" if loading else "reload")
        self._reload_btn.set_label("Stop loading" if loading else "Reload", "F5")

    def set_back_enabled(self, enabled: bool) -> None:
        self._back_btn.setEnabled(enabled)

    def set_forward_enabled(self, enabled: bool) -> None:
        self._forward_btn.setEnabled(enabled)

    def set_bookmarked(self, bookmarked: bool) -> None:
        self._bookmark_btn.set_icon(
            "star-filled" if bookmarked else "star",
            "accent" if bookmarked else "text_secondary",
        )
        self._bookmark_btn.set_label(
            "Remove bookmark" if bookmarked else "Save this page", "" if bookmarked else "Ctrl+D"
        )
        self._bookmark_btn.setProperty("active", "true" if bookmarked else "false")
        repolish(self._bookmark_btn)

    def set_web_page(self, is_web_page: bool) -> None:
        """Offer page actions only where there is a page to act on."""
        self._bookmark_btn.setEnabled(is_web_page)
        self._more_menu.set_print_enabled(is_web_page)

    def set_bookmarks_bar_visible(self, visible: bool) -> None:
        self._more_menu.set_bookmarks_bar_visible(visible)

    def refresh_shield(self) -> None:
        """Reflect whether ad blocking is on."""
        enabled = self._interceptor.enabled
        self._shield_btn.set_icon("shield" if enabled else "shield-off",
                                  "text_secondary" if enabled else "danger")
        self._shield_btn.set_label(f"Privacy shield: {'on' if enabled else 'off'}")

    def set_zoom_factor(self, factor: float) -> None:
        percent = round(factor * 100)
        self._zoom_btn.setText(f"{percent}%")
        self._zoom_btn.setVisible(abs(factor - 1.0) > 0.001)
        self._zoom_btn.setAccessibleDescription(f"Current page zoom is {percent} percent")

    def set_sync_account(self, account, avatar_bytes: bytes = b"") -> None:
        self._profile_menu.set_account(account, avatar_bytes)

    def set_sync_status(self, status) -> None:
        self._profile_menu.set_sync_status(status)

    def apply_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name
        retint(self, theme_name)
        self._more_menu.apply_theme(theme_name)
        self._refresh_leading_icon()

    def _refresh_leading_icon(self) -> None:
        accent = theme_tokens(self._theme_name)["accent"]
        self._leading_icon.setIcon(shell_icon(self._page_icon, accent, 17))

    def focus_input(self) -> None:
        """Focus and select the omnibox for the Ctrl+L and Ctrl+K workflows."""
        self._url_input.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self._url_input.selectAll()
