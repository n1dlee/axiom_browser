"""The toolbar menu and its ONCA Sync submenu."""

from __future__ import annotations

from PyQt6.QtCore import QSize, Qt, pyqtSignal
from PyQt6.QtGui import QAction, QColor, QFont, QIcon, QPainter, QPainterPath, QPixmap
from PyQt6.QtWidgets import QHBoxLayout, QLabel, QVBoxLayout, QWidget, QWidgetAction

from ui.controls import ShellMenu
from ui.icons import shell_icon
from ui.theme import _DEFAULT_CHROME_THEME, theme_tokens

_AVATAR = 42
_MENU_ICON = 16
_SUBMENU_TITLE = "ONCA Sync"


def google_account_icon(size: int = 26) -> QIcon:
    """Draw a crisp brand-coloured Google account placeholder locally."""
    logical_size = max(20, min(int(size), 48))
    pixmap = QPixmap(logical_size, logical_size)
    pixmap.fill(Qt.GlobalColor.transparent)
    painter = QPainter(pixmap)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    painter.setPen(Qt.PenStyle.NoPen)
    painter.setBrush(QColor("#FFFFFF"))
    painter.drawEllipse(1, 1, logical_size - 2, logical_size - 2)

    font = QFont("Segoe UI", max(10, round(logical_size * 0.48)))
    font.setWeight(QFont.Weight.Bold)
    painter.setFont(font)
    painter.setPen(QColor("#4285F4"))
    painter.drawText(pixmap.rect(), Qt.AlignmentFlag.AlignCenter, "G")

    dot = max(2, logical_size // 8)
    for color, x, y in (
        ("#EA4335", logical_size - dot - 2, 3),
        ("#FBBC05", logical_size - dot - 2, logical_size - dot - 3),
        ("#34A853", 3, logical_size - dot - 3),
    ):
        painter.setBrush(QColor(color))
        painter.setPen(Qt.PenStyle.NoPen)
        painter.drawEllipse(x, y, dot, dot)
    painter.end()
    return QIcon(pixmap)


def account_avatar_icon(image_bytes: bytes, size: int = 26) -> QIcon:
    source = QPixmap()
    if not image_bytes or not source.loadFromData(image_bytes):
        return google_account_icon(size)
    logical_size = max(20, min(int(size), 64))
    scaled = source.scaled(
        logical_size, logical_size,
        Qt.AspectRatioMode.KeepAspectRatioByExpanding,
        Qt.TransformationMode.SmoothTransformation,
    )
    output = QPixmap(logical_size, logical_size)
    output.fill(Qt.GlobalColor.transparent)
    painter = QPainter(output)
    painter.setRenderHint(QPainter.RenderHint.Antialiasing)
    path = QPainterPath()
    path.addEllipse(0, 0, logical_size, logical_size)
    painter.setClipPath(path)
    x = (scaled.width() - logical_size) // 2
    y = (scaled.height() - logical_size) // 2
    painter.drawPixmap(0, 0, scaled, x, y, logical_size, logical_size)
    painter.end()
    return QIcon(output)


class _IconMenu(ShellMenu):
    """A menu whose actions name the shell icon they show."""

    def __init__(self, object_name: str, label: str, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName(object_name)
        self.setAccessibleName(label)
        self._theme_name = _DEFAULT_CHROME_THEME

    def _add_action(self, icon: str, label: str, callback, shortcut: str = "") -> QAction:
        action = QAction(f"{label}\t{shortcut}" if shortcut else label, self)
        action.setData(icon)
        action.triggered.connect(lambda _checked=False: callback())
        self.addAction(action)
        return action

    def apply_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name
        color = theme_tokens(theme_name)["text_secondary"]
        for action in self.actions():
            name = action.data()
            if isinstance(name, str):
                action.setIcon(shell_icon(name, color, _MENU_ICON))


class AxiomProfileMenu(_IconMenu):
    navigate_requested = pyqtSignal(str)
    connect_requested = pyqtSignal()
    sync_requested = pyqtSignal()
    disconnect_requested = pyqtSignal()
    sync_settings_requested = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("profile-menu", "ONCA Sync account menu", parent)
        self.setTitle(_SUBMENU_TITLE)
        self.setMinimumWidth(290)
        self._connected = False
        self._busy = False
        self.addAction(self._build_header())
        self.addSeparator()
        self._sync_action = self._add_action(
            "cloud", "Connect Google account", self._on_sync_action,
        )
        self._account_action = self._add_action(
            "user", "Open Google Account",
            lambda: self.navigate_requested.emit("https://myaccount.google.com/"),
        )
        self._passwords_action = self._add_action(
            "key", "Passwords and autofill",
            lambda: self.navigate_requested.emit("https://passwords.google.com/"),
        )
        self._sync_settings_action = self._add_action(
            "sliders", "ONCA Sync settings", self.sync_settings_requested.emit,
        )
        self._disconnect_action = self._add_action(
            "signout", "Disconnect ONCA Sync", self.disconnect_requested.emit,
        )
        self.set_account(None, b"")

    def _build_header(self) -> QWidgetAction:
        header = QWidget()
        header.setObjectName("menu-header")
        row = QHBoxLayout(header)
        row.setContentsMargins(11, 9, 11, 9)
        row.setSpacing(12)
        self._avatar = QLabel()
        self._avatar.setFixedSize(_AVATAR, _AVATAR)
        self._title = QLabel(_SUBMENU_TITLE)
        self._title.setObjectName("menu-title")
        self._subtitle = QLabel()
        self._subtitle.setObjectName("menu-text")
        self._status_label = QLabel()
        self._status_label.setObjectName("menu-note")
        self._status_label.setWordWrap(True)
        copy = QVBoxLayout()
        copy.setSpacing(3)
        for label in (self._title, self._subtitle, self._status_label):
            copy.addWidget(label)
        row.addWidget(self._avatar, 0, Qt.AlignmentFlag.AlignTop)
        row.addLayout(copy, 1)
        action = QWidgetAction(self)
        action.setDefaultWidget(header)
        return action

    def set_account(self, account, avatar_bytes: bytes = b"") -> None:
        self._connected = account is not None
        if account is None:
            self._title.setText(_SUBMENU_TITLE)
            self._subtitle.setText("Not connected")
            icon = google_account_icon(_AVATAR)
            self._avatar.setAccessibleName("Google account not connected")
        else:
            email = getattr(account, "email", "")
            self._title.setText(getattr(account, "display_name", "Google Account"))
            self._subtitle.setText(email or "Connected")
            icon = account_avatar_icon(avatar_bytes, _AVATAR)
            self._avatar.setAccessibleName(f"Google account {email}".strip())
        self._avatar.setPixmap(icon.pixmap(QSize(_AVATAR, _AVATAR)))
        self._account_action.setVisible(self._connected)
        self._disconnect_action.setVisible(self._connected)
        self._sync_action.setData("sync" if self._connected else "cloud")
        self._update_sync_action()
        self.apply_theme(self._theme_name)

    def set_sync_status(self, status) -> None:
        self._busy = bool(getattr(status, "busy", False))
        message = getattr(status, "message", "")
        if message:
            self._status_label.setText(message)
            # Without an account the line above already says "Not connected".
            self._status_label.setHidden(message == self._subtitle.text())
        self._update_sync_action(connecting=getattr(status, "state", "") == "connecting")

    def _update_sync_action(self, connecting: bool = False) -> None:
        if self._busy:
            text = "Connecting…" if connecting else "Syncing…"
        else:
            text = "Sync now" if self._connected else "Connect Google account"
        self._sync_action.setText(text)
        self._sync_action.setEnabled(not self._busy)
        self.setTitle(f"{_SUBMENU_TITLE} — {text}" if self._busy else _SUBMENU_TITLE)

    def _on_sync_action(self) -> None:
        if self._connected:
            self.sync_requested.emit()
        else:
            self.connect_requested.emit()


class AxiomMoreMenu(_IconMenu):
    new_tab_requested = pyqtSignal()
    history_requested = pyqtSignal()
    downloads_requested = pyqtSignal()
    bookmarks_requested = pyqtSignal()
    bookmarks_bar_toggled = pyqtSignal(bool)
    print_requested = pyqtSignal()
    extensions_requested = pyqtSignal()
    settings_requested = pyqtSignal()
    about_requested = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__("more-menu", "ONCA menu", parent)
        self.setMinimumWidth(248)
        self.profile = AxiomProfileMenu(self)
        self._new_tab_action = self._add_action(
            "plus", "New tab", self.new_tab_requested.emit, "Ctrl+T",
        )
        self._history_action = self._add_action(
            "history", "History", self.history_requested.emit, "Ctrl+H",
        )
        self._downloads_action = self._add_action(
            "download", "Downloads", self.downloads_requested.emit, "Ctrl+J",
        )
        self._bookmarks_action = self._add_action(
            "bookmark", "Bookmarks", self.bookmarks_requested.emit, "Ctrl+Shift+O",
        )
        self._extensions_action = self._add_action(
            "extensions", "Extensions", self.extensions_requested.emit,
        )
        self.addSeparator()
        self._bookmarks_bar_visible = False
        self._bookmarks_bar_action = self._add_action(
            "browser", "", self._toggle_bookmarks_bar, "Ctrl+Shift+B",
        )
        self.set_bookmarks_bar_visible(False)
        self._print_action = self._add_action(
            "print", "Print", self.print_requested.emit, "Ctrl+P",
        )
        self.addMenu(self.profile).setData("user")
        self.addSeparator()
        self._settings_action = self._add_action(
            "settings", "Settings", self.settings_requested.emit,
        )
        self._about_action = self._add_action(
            "info", "About ONCA", self.about_requested.emit,
        )
        self.apply_theme(self._theme_name)

    def set_bookmarks_bar_visible(self, visible: bool) -> None:
        self._bookmarks_bar_visible = visible
        verb = "Hide" if visible else "Show"
        self._bookmarks_bar_action.setText(f"{verb} bookmarks bar\tCtrl+Shift+B")

    def set_print_enabled(self, enabled: bool) -> None:
        self._print_action.setEnabled(enabled)

    def _toggle_bookmarks_bar(self) -> None:
        self.bookmarks_bar_toggled.emit(not self._bookmarks_bar_visible)

    def apply_theme(self, theme_name: str) -> None:
        super().apply_theme(theme_name)
        self.profile.apply_theme(theme_name)
