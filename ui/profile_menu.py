"""Chrome-like account and overflow menus for the ONCA toolbar."""

from __future__ import annotations

from PyQt6.QtCore import QPoint, Qt, pyqtSignal
from PyQt6.QtGui import QAction, QColor, QFont, QIcon, QPainter, QPainterPath, QPixmap
from PyQt6.QtWidgets import (
    QHBoxLayout, QLabel, QMenu, QPushButton, QVBoxLayout, QWidget, QWidgetAction,
)

from ui.icons import shell_icon
from ui.theme import theme_tokens, _DEFAULT_CHROME_THEME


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


class AxiomProfileMenu(QMenu):
    navigate_requested = pyqtSignal(str)
    settings_requested = pyqtSignal()
    extensions_requested = pyqtSignal()
    connect_requested = pyqtSignal()
    sync_requested = pyqtSignal()
    disconnect_requested = pyqtSignal()
    sync_settings_requested = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("profile-menu")
        self.setAccessibleName("Google account menu")
        self.setMinimumWidth(326)
        self._theme_name = _DEFAULT_CHROME_THEME

        header_action = QWidgetAction(self)
        header = QWidget()
        header.setObjectName("profile-menu-header")
        header.setMinimumHeight(116)
        row = QHBoxLayout(header)
        row.setContentsMargins(16, 14, 16, 14)
        row.setSpacing(12)
        self._avatar = QLabel()
        self._avatar.setObjectName("profile-menu-avatar")
        self._avatar.setFixedSize(46, 46)
        self._avatar.setPixmap(google_account_icon(42).pixmap(42, 42))
        self._avatar.setAccessibleName("Google account")
        copy = QVBoxLayout()
        copy.setSpacing(3)
        self._title = QLabel("ONCA Sync")
        self._title.setObjectName("profile-menu-title")
        self._subtitle = QLabel("Not connected")
        self._subtitle.setObjectName("profile-menu-subtitle")
        self._subtitle.setWordWrap(True)
        self._status_label = QLabel("Not connected")
        self._status_label.setObjectName("profile-menu-status")
        self._status_label.setWordWrap(True)
        copy.addWidget(self._title)
        copy.addWidget(self._subtitle)
        copy.addWidget(self._status_label)
        row.addWidget(self._avatar)
        row.addLayout(copy, 1)
        header_action.setDefaultWidget(header)
        self.addAction(header_action)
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
        self.addSeparator()
        self._sync_settings_action = self._add_action(
            "sync", "ONCA Sync settings", self.sync_settings_requested.emit,
        )
        self._settings_action = self._add_action(
            "settings", "ONCA settings", self.settings_requested.emit,
        )
        self._extensions_action = self._add_action(
            "extensions", "Extensions", self.extensions_requested.emit,
        )
        self.addSeparator()
        self._disconnect_action = self._add_action(
            "signout", "Disconnect ONCA Sync", self.disconnect_requested.emit,
        )
        self._connected = False
        self._busy = False
        self.set_account(None, b"")
        self.apply_theme(self._theme_name)

    def _add_action(self, icon_name: str, label: str, callback) -> QAction:
        action = QAction(label, self)
        action.setData(icon_name)
        action.triggered.connect(callback)
        self.addAction(action)
        return action

    def open_for(self, button: QPushButton) -> None:
        point = button.mapToGlobal(button.rect().bottomRight())
        self.popup(point - QPoint(self.sizeHint().width(), 0))

    def set_account(self, account, avatar_bytes: bytes = b"") -> None:
        self._connected = account is not None
        if account is None:
            self._title.setText("ONCA Sync")
            self._subtitle.setText("Not connected")
            icon = google_account_icon(42)
            self._avatar.setAccessibleName("Google account not connected")
        else:
            self._title.setText(getattr(account, "display_name", "Google Account"))
            self._subtitle.setText(getattr(account, "email", "Connected"))
            icon = account_avatar_icon(avatar_bytes, 42)
            self._avatar.setAccessibleName(
                f"Google account {getattr(account, 'email', '')}".strip()
            )
        self._avatar.setPixmap(icon.pixmap(42, 42))
        self._account_action.setVisible(self._connected)
        self._disconnect_action.setVisible(self._connected)
        self._sync_action.setText("Sync now" if self._connected else "Connect Google account")
        self._sync_action.setData("sync" if self._connected else "cloud")
        self.apply_theme(self._theme_name)

    def set_sync_status(self, status) -> None:
        self._busy = bool(getattr(status, "busy", False))
        message = getattr(status, "message", "")
        if self._connected and message:
            self._status_label.setText(message)
        elif message:
            self._status_label.setText(message)
        self._sync_action.setEnabled(not self._busy)
        if self._busy:
            self._sync_action.setText(
                "Connecting…" if getattr(status, "state", "") == "connecting" else "Syncing…"
            )
        else:
            self._sync_action.setText("Sync now" if self._connected else "Connect Google account")

    def _on_sync_action(self) -> None:
        if self._connected:
            self.sync_requested.emit()
        else:
            self.connect_requested.emit()

    def apply_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name
        tokens = theme_tokens(theme_name)
        for action in self.actions():
            icon_name = action.data()
            if isinstance(icon_name, str):
                action.setIcon(shell_icon(icon_name, tokens["text_secondary"], 17))
        self.setStyleSheet(f"""
            QMenu#profile-menu {{
                background: {tokens['surface_1']};
                color: {tokens['text_primary']};
                border: 1px solid {tokens['border_strong']};
                border-radius: 12px;
                padding: 8px;
                font-size: 12px;
            }}
            QMenu#profile-menu::item {{
                min-height: 34px; padding: 4px 14px 4px 10px;
                margin: 1px 0; border-radius: 7px;
            }}
            QMenu#profile-menu::item:selected {{
                background: {tokens['surface_3']};
                color: {tokens['text_primary']};
            }}
            QMenu#profile-menu::separator {{
                height: 1px; background: {tokens['border_med']}; margin: 6px 4px;
            }}
            QWidget#profile-menu-header {{
                background: {tokens['surface_2']};
                border: 1px solid {tokens['border_med']};
                border-radius: 10px;
            }}
            QLabel#profile-menu-title {{
                color: {tokens['text_primary']}; font-size: 14px; font-weight: 600;
            }}
            QLabel#profile-menu-subtitle {{
                color: {tokens['text_secondary']}; font-size: 11px;
            }}
            QLabel#profile-menu-status {{
                color: {tokens['text_tertiary']}; font-size: 10px;
            }}
        """)


class AxiomMoreMenu(QMenu):
    new_tab_requested = pyqtSignal()
    history_requested = pyqtSignal()
    downloads_requested = pyqtSignal()
    print_requested = pyqtSignal()
    extensions_requested = pyqtSignal()
    settings_requested = pyqtSignal()

    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setObjectName("more-menu")
        self.setAccessibleName("Customize and control ONCA")
        self.setMinimumWidth(238)
        self._theme_name = _DEFAULT_CHROME_THEME
        self._new_tab_action = self._add_action(
            "plus", "New tab", "Ctrl+T", self.new_tab_requested.emit,
        )
        self.addSeparator()
        self._history_action = self._add_action(
            "history", "History", "Ctrl+H", self.history_requested.emit,
        )
        self._downloads_action = self._add_action(
            "download", "Downloads", "Ctrl+J", self.downloads_requested.emit,
        )
        self._print_action = self._add_action(
            "print", "Print", "Ctrl+P", self.print_requested.emit,
        )
        self.addSeparator()
        self._extensions_action = self._add_action(
            "extensions", "Extensions", "", self.extensions_requested.emit,
        )
        self._settings_action = self._add_action(
            "settings", "Settings", "", self.settings_requested.emit,
        )
        self.apply_theme(self._theme_name)

    def _add_action(
        self, icon_name: str, label: str, shortcut: str, callback,
    ) -> QAction:
        visible = f"{label}\t{shortcut}" if shortcut else label
        action = QAction(visible, self)
        action.setData(icon_name)
        action.triggered.connect(callback)
        self.addAction(action)
        return action

    def open_for(self, button: QPushButton) -> None:
        point = button.mapToGlobal(button.rect().bottomRight())
        self.popup(point - QPoint(self.sizeHint().width(), 0))

    def apply_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name
        tokens = theme_tokens(theme_name)
        for action in self.actions():
            icon_name = action.data()
            if isinstance(icon_name, str):
                action.setIcon(shell_icon(icon_name, tokens["text_secondary"], 17))
        self.setStyleSheet(f"""
            QMenu#more-menu {{
                background: {tokens['surface_1']}; color: {tokens['text_primary']};
                border: 1px solid {tokens['border_strong']}; border-radius: 10px;
                padding: 6px; font-size: 12px;
            }}
            QMenu#more-menu::item {{
                min-height: 32px; padding: 3px 12px 3px 9px;
                margin: 1px 0; border-radius: 6px;
            }}
            QMenu#more-menu::item:selected {{
                background: {tokens['surface_3']}; color: {tokens['text_primary']};
            }}
            QMenu#more-menu::separator {{
                height: 1px; background: {tokens['border_med']}; margin: 5px 4px;
            }}
        """)
