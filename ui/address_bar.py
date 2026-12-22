from typing import Optional

from PyQt6.QtCore import QObject, pyqtSignal, QSize, Qt, QStringListModel, QRectF
from PyQt6.QtGui import QContextMenuEvent, QKeyEvent, QPainter
from PyQt6.QtWidgets import (
    QApplication, QCompleter, QWidget, QHBoxLayout, QPushButton, QLineEdit,
    QSizePolicy, QFrame,
)

from core.suggestions import OmniboxSuggestion
from ui.brand_surface import paint_onca_contours
from ui.icons import shell_icon
from ui.profile_menu import (
    AxiomMoreMenu, AxiomProfileMenu, account_avatar_icon, google_account_icon,
)
from ui.theme import (
    ACCENT, BORDER_MED, TEXT_PRIMARY, TEXT_SECONDARY, theme_tokens,
    _DEFAULT_CHROME_THEME,
)


class _OmniboxLineEdit(QLineEdit):
    escape_pressed = pyqtSignal()
    paste_and_go_requested = pyqtSignal(str)

    def keyPressEvent(self, event: QKeyEvent) -> None:
        if event.key() == Qt.Key.Key_Escape:
            completer = self.completer()
            if completer is not None and completer.popup().isVisible():
                completer.popup().hide()
                event.accept()
                return
            self.escape_pressed.emit()
            event.accept()
            return
        super().keyPressEvent(event)

    def contextMenuEvent(self, event: QContextMenuEvent) -> None:
        menu = self.createStandardContextMenu()
        clipboard_text = QApplication.clipboard().text().strip()
        if clipboard_text:
            menu.addSeparator()
            action = menu.addAction("Paste and go")
            action.triggered.connect(
                lambda _checked=False, value=clipboard_text:
                    self.paste_and_go_requested.emit(value)
            )
        menu.exec(event.globalPos())


class AxiomAddressBar(QWidget):
    navigate_requested = pyqtSignal(str)
    back_requested = pyqtSignal()
    forward_requested = pyqtSignal()
    reload_requested = pyqtSignal()
    bookmark_requested = pyqtSignal()
    extensions_requested = pyqtSignal()
    new_tab_requested = pyqtSignal()
    new_tab_url_requested = pyqtSignal(str)
    history_requested = pyqtSignal()
    downloads_requested = pyqtSignal()
    print_requested = pyqtSignal()
    settings_requested = pyqtSignal()
    sync_connect_requested = pyqtSignal()
    sync_now_requested = pyqtSignal()
    sync_disconnect_requested = pyqtSignal()
    sync_settings_requested = pyqtSignal()
    suggestions_requested = pyqtSignal(str)
    suggestion_activated = pyqtSignal(object)
    zoom_reset_requested = pyqtSignal()

    def __init__(self, parent: Optional[QObject] = None) -> None:
        super().__init__(parent)
        self.setObjectName("toolbar")
        self._is_loading = False
        self._bookmarked = False
        self._theme_name = _DEFAULT_CHROME_THEME
        self._committed_url = ""
        self._suggestions_by_label: dict[str, OmniboxSuggestion] = {}
        self.setFixedHeight(54)
        self._setup_ui()
        self._connect_signals()

    def _setup_ui(self) -> None:
        layout = QHBoxLayout(self)
        layout.setContentsMargins(14, 7, 14, 7)
        layout.setSpacing(5)

        self._back_btn = self._nav_btn("back", "Go back", "Alt+Left")
        self._forward_btn = self._nav_btn("forward", "Go forward", "Alt+Right")
        self._reload_btn = self._nav_btn("reload", "Reload", "F5")
        self._back_btn.setEnabled(False)
        self._forward_btn.setEnabled(False)

        # Thin vertical divider
        sep = QFrame()
        sep.setFrameShape(QFrame.Shape.VLine)
        sep.setFixedSize(1, 18)
        sep.setStyleSheet(f"background: {BORDER_MED};")

        self._url_input = _OmniboxLineEdit()
        self._url_input.setObjectName("omnibox")
        self._url_input.setPlaceholderText("Search or enter an address")
        self._url_input.setAccessibleName("Address and search bar")
        self._url_input.setAccessibleDescription(
            "Enter a web address, search query, or browser command"
        )
        self._url_input.setSizePolicy(QSizePolicy.Policy.Expanding, QSizePolicy.Policy.Fixed)
        self._url_input.setFixedHeight(38)
        self._completion_model = QStringListModel(self)
        self._completer = QCompleter(self._completion_model, self)
        self._completer.setCaseSensitivity(Qt.CaseSensitivity.CaseInsensitive)
        self._completer.setCompletionMode(QCompleter.CompletionMode.UnfilteredPopupCompletion)
        self._completer.setMaxVisibleItems(8)
        self._completer.popup().setObjectName("omnibox-suggestions")
        self._completer.popup().setAccessibleName("Address suggestions")
        self._url_input.setCompleter(self._completer)

        layout.addWidget(self._back_btn)
        layout.addWidget(self._forward_btn)
        layout.addSpacing(2)
        layout.addWidget(self._reload_btn)
        layout.addSpacing(6)
        layout.addWidget(sep)
        layout.addSpacing(8)
        layout.addWidget(self._url_input)

        self._bookmark_btn = self._tool_btn(
            "bookmark", "Save this page", "Ctrl+D"
        )
        self._extensions_btn = self._tool_btn(
            "extensions", "Extensions", ""
        )
        self._profile_btn = QPushButton()
        self._profile_btn.setObjectName("profile-action")
        self._profile_btn.setFixedSize(32, 32)
        self._profile_btn.setIcon(google_account_icon(24))
        self._profile_btn.setIconSize(QSize(24, 24))
        self._profile_btn.setAccessibleName("Google account")
        self._profile_btn.setAccessibleDescription(
            "Open Google account links using the current ONCA web session"
        )
        self._profile_btn.setToolTip("Google account")
        self._profile_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._more_btn = self._tool_btn(
            "more", "Customize and control ONCA", ""
        )
        self._profile_menu = AxiomProfileMenu(self)
        self._more_menu = AxiomMoreMenu(self)
        self._zoom_btn = QPushButton("100%")
        self._zoom_btn.setObjectName("zoom-indicator")
        self._zoom_btn.setAccessibleName("Reset page zoom")
        self._zoom_btn.setToolTip("Reset page zoom  (Ctrl+0)")
        self._zoom_btn.setCursor(Qt.CursorShape.PointingHandCursor)
        self._zoom_btn.hide()
        layout.addSpacing(5)
        layout.addWidget(self._zoom_btn)
        layout.addWidget(self._bookmark_btn)
        layout.addWidget(self._extensions_btn)
        layout.addSpacing(3)
        layout.addWidget(self._profile_btn)
        layout.addWidget(self._more_btn)

    def paintEvent(self, event) -> None:
        super().paintEvent(event)
        painter = QPainter(self)
        paint_onca_contours(
            painter, QRectF(self.rect()), self._theme_name, variant="strip"
        )

    def _nav_btn(self, icon_name: str, label: str, shortcut: str) -> QPushButton:
        btn = QPushButton()
        btn.setObjectName("nav-btn")
        btn.setFixedSize(32, 32)
        btn.setIcon(shell_icon(icon_name, TEXT_SECONDARY))
        btn.setIconSize(QSize(18, 18))
        btn.setAccessibleName(label)
        btn.setToolTip(f"{label}  ({shortcut})")
        btn.setCursor(Qt.CursorShape.PointingHandCursor)
        return btn

    def _tool_btn(self, icon_name: str, label: str, shortcut: str) -> QPushButton:
        btn = self._nav_btn(icon_name, label, shortcut)
        btn.setObjectName("toolbar-action")
        return btn

    def _connect_signals(self) -> None:
        self._back_btn.clicked.connect(self.back_requested)
        self._forward_btn.clicked.connect(self.forward_requested)
        self._reload_btn.clicked.connect(self._on_reload_clicked)
        self._url_input.returnPressed.connect(self._on_return_pressed)
        self._url_input.escape_pressed.connect(self._restore_committed_url)
        self._url_input.textEdited.connect(self.suggestions_requested)
        self._url_input.paste_and_go_requested.connect(self.navigate_requested)
        self._completer.activated.connect(self._on_suggestion_activated)
        self._bookmark_btn.clicked.connect(self.bookmark_requested)
        self._extensions_btn.clicked.connect(self.extensions_requested)
        self._profile_btn.clicked.connect(
            lambda: self._profile_menu.open_for(self._profile_btn)
        )
        self._more_btn.clicked.connect(
            lambda: self._more_menu.open_for(self._more_btn)
        )
        self._profile_menu.navigate_requested.connect(self.new_tab_url_requested.emit)
        self._profile_menu.settings_requested.connect(self.settings_requested.emit)
        self._profile_menu.extensions_requested.connect(self.extensions_requested.emit)
        self._profile_menu.connect_requested.connect(self.sync_connect_requested.emit)
        self._profile_menu.sync_requested.connect(self.sync_now_requested.emit)
        self._profile_menu.disconnect_requested.connect(self.sync_disconnect_requested.emit)
        self._profile_menu.sync_settings_requested.connect(self.sync_settings_requested.emit)
        self._more_menu.new_tab_requested.connect(self.new_tab_requested.emit)
        self._more_menu.history_requested.connect(self.history_requested.emit)
        self._more_menu.downloads_requested.connect(self.downloads_requested.emit)
        self._more_menu.print_requested.connect(self.print_requested.emit)
        self._more_menu.extensions_requested.connect(self.extensions_requested.emit)
        self._more_menu.settings_requested.connect(self.settings_requested.emit)
        self._zoom_btn.clicked.connect(self.zoom_reset_requested)

    def _on_return_pressed(self) -> None:
        popup = self._completer.popup()
        if popup.isVisible() and popup.currentIndex().isValid():
            # The completer reports the highlighted suggestion itself.
            return
        text = self._url_input.text().strip()
        if text in self._suggestions_by_label:
            self._on_suggestion_activated(text)
        elif text:
            self.navigate_requested.emit(text)

    def _on_reload_clicked(self) -> None:
        self.reload_requested.emit()

    def _on_suggestion_activated(self, label: str) -> None:
        suggestion = self._suggestions_by_label.get(label)
        if suggestion is None:
            return
        self._url_input.setText(suggestion.value)
        self._completer.popup().hide()
        self.suggestion_activated.emit(suggestion)

    def _restore_committed_url(self) -> None:
        self._url_input.setText(self._committed_url)
        self._url_input.selectAll()

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def update_url(self, url: str) -> None:
        self._committed_url = url
        if not self._url_input.hasFocus():
            self._url_input.setText(url)

    def set_suggestions(self, suggestions: list[OmniboxSuggestion]) -> None:
        labels: list[str] = []
        self._suggestions_by_label.clear()
        for index, suggestion in enumerate(suggestions):
            label = suggestion.display_text
            if label in self._suggestions_by_label:
                label = f"{label}  ({index + 1})"
            labels.append(label)
            self._suggestions_by_label[label] = suggestion
        self._completion_model.setStringList(labels)
        if labels and self._url_input.hasFocus() and self._url_input.text().strip():
            self._completer.setCompletionPrefix(self._url_input.text())
            self._completer.complete()
        else:
            self._completer.popup().hide()

    def set_loading(self, loading: bool) -> None:
        self._is_loading = loading
        name = "stop" if loading else "reload"
        label = "Stop loading" if loading else "Reload"
        tokens = theme_tokens(self._theme_name)
        color = tokens["text_primary"] if loading else tokens["text_secondary"]
        self._reload_btn.setIcon(shell_icon(name, color))
        self._reload_btn.setAccessibleName(label)
        self._reload_btn.setToolTip(f"{label}  (F5)")

    def set_back_enabled(self, enabled: bool) -> None:
        self._back_btn.setEnabled(enabled)

    def set_forward_enabled(self, enabled: bool) -> None:
        self._forward_btn.setEnabled(enabled)

    def set_bookmarked(self, bookmarked: bool) -> None:
        self._bookmarked = bookmarked
        tokens = theme_tokens(self._theme_name)
        self._bookmark_btn.setProperty("active", "true" if bookmarked else "false")
        self._bookmark_btn.setIcon(shell_icon(
            "bookmark", tokens["accent"] if bookmarked else tokens["text_secondary"]
        ))
        label = "Remove bookmark" if bookmarked else "Save this page"
        self._bookmark_btn.setAccessibleName(label)
        self._bookmark_btn.setToolTip(f"{label}  (Ctrl+D)")
        self._bookmark_btn.style().unpolish(self._bookmark_btn)
        self._bookmark_btn.style().polish(self._bookmark_btn)

    def set_zoom_factor(self, factor: float) -> None:
        percent = round(factor * 100)
        self._zoom_btn.setText(f"{percent}%")
        self._zoom_btn.setVisible(abs(factor - 1.0) > 0.001)
        self._zoom_btn.setAccessibleDescription(f"Current page zoom is {percent} percent")

    def set_sync_account(self, account, avatar_bytes: bytes = b"") -> None:
        self._profile_menu.set_account(account, avatar_bytes)
        if account is None:
            icon = google_account_icon(24)
            label = "Connect Google account for ONCA Sync"
        else:
            icon = account_avatar_icon(avatar_bytes, 24)
            label = f"ONCA Sync: {getattr(account, 'email', 'Google account')}"
        self._profile_btn.setIcon(icon)
        self._profile_btn.setAccessibleName(label)
        self._profile_btn.setToolTip(label)

    def set_sync_status(self, status) -> None:
        self._profile_menu.set_sync_status(status)
        busy = bool(getattr(status, "busy", False))
        self._profile_btn.setProperty("busy", "true" if busy else "false")
        message = getattr(status, "message", "")
        if message:
            self._profile_btn.setToolTip(message)
        self._profile_btn.style().unpolish(self._profile_btn)
        self._profile_btn.style().polish(self._profile_btn)

    def apply_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name
        tokens = theme_tokens(theme_name)
        inactive = tokens["text_secondary"]
        self._back_btn.setIcon(shell_icon("back", inactive))
        self._forward_btn.setIcon(shell_icon("forward", inactive))
        self._reload_btn.setIcon(shell_icon(
            "stop" if self._is_loading else "reload",
            tokens["text_primary"] if self._is_loading else inactive,
        ))
        self._extensions_btn.setIcon(shell_icon("extensions", inactive))
        self._more_btn.setIcon(shell_icon("more", inactive))
        self._profile_menu.apply_theme(theme_name)
        self._more_menu.apply_theme(theme_name)
        self.set_bookmarked(self._bookmarked)
        self.update()

    def focus_input(self) -> None:
        """Focus and select the omnibox for Ctrl+L/Ctrl+K workflows."""
        self._url_input.setFocus(Qt.FocusReason.ShortcutFocusReason)
        self._url_input.selectAll()
