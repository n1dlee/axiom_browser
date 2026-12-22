"""Account, sync, and Chrome-import controls for ONCA Settings."""

from __future__ import annotations

from datetime import datetime

from PyQt6.QtCore import QUrl, pyqtSignal
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (
    QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel, QVBoxLayout, QWidget,
)

from storage.bookmarks_manager import BookmarksManager
from storage.chrome_importer import ChromeImportError, ChromeProfileImporter
from storage.history_manager import HistoryManager
from syncing.controller import SyncController
from syncing.models import SyncStatus
from ui.controls import CheckBox, SelectBox, ToggleSwitch, confirm, repolish
from ui.rows import SettingRow
from ui.settings_section import (
    SettingsSection, action_button, button_group, button_row, toggle_row,
)

_CREDENTIALS_URL = "https://console.cloud.google.com/apis/credentials"
_SYNCED_DATA = (
    ("bookmarks", "bookmark", "Bookmarks", "Saved pages and folders."),
    ("settings", "sliders", "Settings and theme", "Browser preferences and colors."),
    ("tabs", "layers", "Open tabs", "Listed separately for each device."),
    ("history", "history", "Browsing history", "Off by default."),
    ("extensions", "extensions", "Extensions",
     "Names and enabled state. Their code is never uploaded."),
)


def _label(text: str, object_name: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName(object_name)
    label.setWordWrap(True)
    return label


class ChromeImportDialog(QDialog):
    import_completed = pyqtSignal(object)

    def __init__(
        self,
        importer: ChromeProfileImporter,
        bookmarks: BookmarksManager,
        history: HistoryManager,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.importer = importer
        self.bookmarks = bookmarks
        self.history = history
        self.profiles = importer.discover()
        self.setObjectName("chrome-import-dialog")
        self.setWindowTitle("Import from Chrome")
        self.setMinimumWidth(560)
        self.setModal(True)
        self._build()
        self._refresh_preview()

    def _build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(24, 22, 24, 22)
        layout.setSpacing(14)

        layout.addWidget(_label("Bring your Chrome data to ONCA", "settings-title"))
        layout.addWidget(_label(
            "Choose exactly what ONCA may read. The import is one-time and read-only; "
            "it never modifies Chrome.",
            "page-subtitle",
        ))
        layout.addWidget(_label("Chrome profile", "section-heading"))
        self._profiles = SelectBox("Chrome profile to import")
        for profile in self.profiles:
            self._profiles.addItem(profile.label)
        self._profiles.currentIndexChanged.connect(self._refresh_preview)
        layout.addWidget(self._profiles)

        card = QFrame()
        card.setObjectName("card")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(18, 16, 18, 16)
        card_layout.setSpacing(12)
        self._bookmarks = CheckBox("Bookmarks and folders")
        self._bookmarks.setChecked(True)
        self._history = CheckBox("Browsing history — up to 5,000 recent entries")
        self._history.setChecked(True)
        self._preview = _label("", "row-desc")
        card_layout.addWidget(self._bookmarks)
        card_layout.addWidget(self._history)
        card_layout.addWidget(self._preview)
        layout.addWidget(card)

        layout.addWidget(_label(
            "Protected data is excluded: passwords, cookies, payment methods, "
            "authentication tokens, and active website sessions are never opened.",
            "row-desc",
        ))
        self._status = _label("", "row-value")
        self._status.setAccessibleName("Chrome import status")
        layout.addWidget(self._status)

        self._import = action_button("Import selected data", self._run_import, "primary-btn")
        self._import.setEnabled(bool(self.profiles))
        actions = QHBoxLayout()
        actions.addStretch(1)
        actions.addWidget(button_group(action_button("Cancel", self.reject), self._import))
        layout.addLayout(actions)

    def _refresh_preview(self) -> None:
        index = self._profiles.currentIndex()
        if index < 0 or index >= len(self.profiles):
            self._preview.setText("No Chrome profiles with bookmarks or history were found.")
            self._import.setEnabled(False)
            return
        preview = self.importer.preview(self.profiles[index])
        self._preview.setText(
            f"Found {preview.bookmarks:,} bookmarks and {preview.history:,} history entries."
        )

    def _run_import(self) -> None:
        index = self._profiles.currentIndex()
        if index < 0 or index >= len(self.profiles):
            return
        if not self._bookmarks.isChecked() and not self._history.isChecked():
            self._status.setText("Select at least one data category.")
            return
        self._import.setEnabled(False)
        self._status.setText("Importing selected data…")
        try:
            result = self.importer.import_profile(
                self.profiles[index],
                self.bookmarks,
                self.history,
                include_bookmarks=self._bookmarks.isChecked(),
                include_history=self._history.isChecked(),
            )
        except (ChromeImportError, OSError, ValueError) as exc:
            self._status.setText(f"Import failed: {exc}")
            self._import.setEnabled(True)
            return
        self._status.setText(
            f"Imported {result.bookmarks_added:,} bookmarks and "
            f"{result.history_added:,} history entries."
        )
        self.import_completed.emit(result)
        self.accept()


class AxiomSyncSection(SettingsSection):
    chrome_imported = pyqtSignal(object)

    def __init__(
        self,
        controller: SyncController,
        bookmarks: BookmarksManager,
        history: HistoryManager,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(
            "You and ONCA",
            "Keep ONCA data available on your other devices through your Google account.",
            parent,
        )
        self.controller = controller
        self.bookmarks = bookmarks
        self.history = history
        self._data_toggles: dict[str, ToggleSwitch] = {}
        self._build()
        controller.account_changed.connect(lambda *_: self.refresh())
        controller.status_changed.connect(self._on_status)
        controller.configuration_changed.connect(lambda *_: self.refresh())
        self.refresh()

    def _build(self) -> None:
        self._account_row = SettingRow("user", "Google account", "Not connected")
        self._connect = action_button("Connect", self.controller.connect_account, "primary-btn")
        self._connect.setAccessibleName("Connect Google account to ONCA Sync")
        self._disconnect = action_button("Disconnect", self._confirm_disconnect, "danger-btn")
        self._account_row.add_control(button_group(self._connect, self._disconnect))

        self._status_row = SettingRow("sync", "Sync status", "Never synced")
        self._status = QLabel()
        self._status.setObjectName("badge")
        self._status.setAccessibleName("ONCA Sync status")
        self._sync = action_button("Sync now", self.controller.sync_now)
        self._status_row.add_control(self._status)
        self._status_row.add_control(self._sync)

        auto_row, self._auto_sync = toggle_row(
            "reload", "Sync automatically", "Start a sync shortly after something changes.",
            True, self.controller.set_auto_sync,
        )
        self.add_group("ONCA Sync", (self._account_row, self._status_row, auto_row))

        data_rows = []
        for key, icon, title, description in _SYNCED_DATA:
            row, toggle = toggle_row(
                icon, title, description, False,
                lambda enabled, section=key: self.controller.set_section_enabled(section, enabled),
            )
            toggle.setAccessibleName(f"Sync {key}")
            self._data_toggles[key] = toggle
            data_rows.append(row)
        self.add_group("What to sync", data_rows)

        setup_row = SettingRow(
            "key", "Google connection file",
            "Needed once. In Google Cloud, enable the Drive API, create an OAuth client of the "
            "type Desktop app and download its JSON file.",
        )
        self._configure = action_button("Choose JSON…", self._choose_oauth_json)
        setup_row.add_control(button_group(
            action_button("Open Google Cloud", self._open_credentials), self._configure,
        ))
        self.add_group("Setup", (setup_row,))

        self.add_group("Move from Chrome", (button_row(
            "browser", "Import a Chrome profile",
            "Bookmarks and history only. Passwords and cookies are never read.",
            "Choose profile…", self._open_chrome_import,
        ),))

    def refresh(self) -> None:
        account = self.controller.account
        if account is not None:
            self._account_row.set_title(account.display_name)
            self._account_row.set_description(account.email)
        else:
            self._account_row.set_title("Google account")
            self._account_row.set_description(
                "Ready to connect." if self.controller.configured
                else "Choose the Google connection file below, then connect."
            )
        self._connect.setVisible(account is None)
        self._disconnect.setVisible(account is not None)
        self._sync.setVisible(account is not None)
        options = self.controller.adapter.options()
        for key, toggle in self._data_toggles.items():
            toggle.set_checked_silently(options[key])
        self._auto_sync.set_checked_silently(
            bool(self.controller.settings.get("sync.auto_sync", True))
        )
        self._on_status(self.controller.status)

    def _on_status(self, status: SyncStatus) -> None:
        tone = "accent" if status.busy else {"success": "success", "error": "danger"}.get(
            status.state, ""
        )
        # A long error would squeeze the row, so it goes to the wrapping line.
        failed = status.state == "error"
        self._status.setText("Failed" if failed else status.message)
        self._status.setProperty("tone", tone)
        repolish(self._status)
        if failed:
            self._status_row.set_description(status.message, "danger")
        elif status.last_sync_at:
            stamp = datetime.fromtimestamp(status.last_sync_at).strftime("%Y-%m-%d %H:%M")
            self._status_row.set_description(f"Last successful sync: {stamp}")
        else:
            self._status_row.set_description("Never synced")
        self._connect.setEnabled(self.controller.configured and not status.busy)
        for button in (self._sync, self._disconnect, self._configure):
            button.setEnabled(not status.busy)

    @staticmethod
    def _open_credentials() -> None:
        QDesktopServices.openUrl(QUrl(_CREDENTIALS_URL))

    def _choose_oauth_json(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self, "Choose Google Desktop OAuth credentials", "",
            "Google OAuth JSON (*.json);;JSON files (*.json)",
        )
        if path:
            self.controller.configure_oauth(path)

    def _confirm_disconnect(self) -> None:
        if confirm(
            self, "Disconnect ONCA Sync?",
            "Local browser data stays on this computer. ONCA will revoke its Google "
            "token and stop syncing until you connect again.",
        ):
            self.controller.disconnect_account()

    def _open_chrome_import(self) -> None:
        dialog = ChromeImportDialog(
            ChromeProfileImporter(), self.bookmarks, self.history, self,
        )
        dialog.import_completed.connect(self._on_chrome_imported)
        dialog.exec()

    def _on_chrome_imported(self, result) -> None:
        self.chrome_imported.emit(result)
        self.controller.schedule_sync()
