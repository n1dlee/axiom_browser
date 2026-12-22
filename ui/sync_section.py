"""Account, sync, and Chrome-import controls for ONCA Settings."""

from __future__ import annotations

from datetime import datetime

from PyQt6.QtCore import QUrl, Qt, pyqtSignal
from PyQt6.QtGui import QDesktopServices
from PyQt6.QtWidgets import (
    QCheckBox, QComboBox, QDialog, QFileDialog, QFrame, QHBoxLayout, QLabel,
    QMessageBox, QPushButton, QVBoxLayout, QWidget,
)

from storage.bookmarks_manager import BookmarksManager
from storage.chrome_importer import ChromeImportError, ChromeProfileImporter
from storage.history_manager import HistoryManager
from syncing.controller import SyncController
from syncing.models import SyncStatus
from ui.theme import DANGER, SUCCESS, theme_tokens, _DEFAULT_CHROME_THEME


def _line() -> QFrame:
    line = QFrame()
    line.setObjectName("card-divider")
    line.setFrameShape(QFrame.Shape.HLine)
    line.setFixedHeight(1)
    return line


def _heading(text: str, object_name: str = "subsection-heading") -> QLabel:
    label = QLabel(text)
    label.setObjectName(object_name)
    return label


def _description(text: str) -> QLabel:
    label = QLabel(text)
    label.setObjectName("row-desc")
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

        title = _heading("Bring your Chrome data to ONCA", "section-heading")
        layout.addWidget(title)
        layout.addWidget(_description(
            "Choose exactly what ONCA may read. The import is one-time and read-only; "
            "it never modifies Chrome."
        ))

        layout.addWidget(_heading("CHROME PROFILE"))
        self._profiles = QComboBox()
        self._profiles.setObjectName("setting-combo")
        self._profiles.setAccessibleName("Chrome profile to import")
        for profile in self.profiles:
            self._profiles.addItem(profile.label)
        self._profiles.currentIndexChanged.connect(self._refresh_preview)
        layout.addWidget(self._profiles)

        card = QWidget()
        card.setObjectName("card")
        card_layout = QVBoxLayout(card)
        card_layout.setContentsMargins(18, 14, 18, 14)
        card_layout.setSpacing(10)
        self._bookmarks = QCheckBox("Bookmarks and folders")
        self._bookmarks.setChecked(True)
        self._history = QCheckBox("Browsing history — up to 5,000 recent entries")
        self._history.setChecked(True)
        self._preview = _description("")
        card_layout.addWidget(self._bookmarks)
        card_layout.addWidget(self._history)
        card_layout.addWidget(_line())
        card_layout.addWidget(self._preview)
        layout.addWidget(card)

        warning = _description(
            "Protected data is excluded: passwords, cookies, payment methods, "
            "authentication tokens, and active website sessions are never opened."
        )
        warning.setObjectName("privacy-note")
        layout.addWidget(warning)

        self._status = _description("")
        self._status.setAccessibleName("Chrome import status")
        layout.addWidget(self._status)

        actions = QHBoxLayout()
        actions.addStretch(1)
        cancel = QPushButton("Cancel")
        cancel.setObjectName("action-btn")
        cancel.clicked.connect(self.reject)
        self._import = QPushButton("Import selected data")
        self._import.setObjectName("primary-btn")
        self._import.setEnabled(bool(self.profiles))
        self._import.clicked.connect(self._run_import)
        actions.addWidget(cancel)
        actions.addWidget(self._import)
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


class AxiomSyncSection(QWidget):
    chrome_imported = pyqtSignal(object)

    def __init__(
        self,
        controller: SyncController,
        bookmarks: BookmarksManager,
        history: HistoryManager,
        parent: QWidget | None = None,
    ) -> None:
        super().__init__(parent)
        self.controller = controller
        self.bookmarks = bookmarks
        self.history = history
        self._theme_name = _DEFAULT_CHROME_THEME
        self._section_checks: dict[str, QCheckBox] = {}
        self._build()
        controller.account_changed.connect(lambda *_: self.refresh())
        controller.status_changed.connect(self._on_status)
        controller.configuration_changed.connect(lambda *_: self.refresh())
        self.refresh()

    def _build(self) -> None:
        layout = QVBoxLayout(self)
        layout.setContentsMargins(32, 28, 32, 28)
        layout.setSpacing(16)
        layout.setAlignment(Qt.AlignmentFlag.AlignTop)
        layout.addWidget(_heading("ONCA Sync", "section-heading"))
        layout.addWidget(_description(
            "Use your Google account to keep ONCA data available on your other devices. "
            "ONCA uses its own private Drive app-data file; it does not copy Chrome cookies."
        ))

        layout.addWidget(_heading("GOOGLE ACCOUNT"))
        account_card = QWidget()
        account_card.setObjectName("card")
        account_layout = QVBoxLayout(account_card)
        account_layout.setContentsMargins(20, 16, 20, 16)
        account_layout.setSpacing(10)
        self._account_title = _heading("Not connected", "row-title")
        self._account_detail = _description(
            "Configure a Google Desktop OAuth client, then connect your account."
        )
        self._status = QLabel("Not connected")
        self._status.setObjectName("sync-status")
        self._status.setAccessibleName("ONCA Sync status")
        self._last_sync = _description("Never synced")
        account_layout.addWidget(self._account_title)
        account_layout.addWidget(self._account_detail)
        account_layout.addWidget(self._status)
        account_layout.addWidget(self._last_sync)
        account_layout.addWidget(_line())

        account_actions = QHBoxLayout()
        account_actions.setSpacing(8)
        self._connect = QPushButton("Connect Google account")
        self._connect.setObjectName("primary-btn")
        self._connect.setAccessibleName("Connect Google account to ONCA Sync")
        self._connect.clicked.connect(self.controller.connect_account)
        self._sync = QPushButton("Sync now")
        self._sync.setObjectName("primary-btn")
        self._sync.clicked.connect(self.controller.sync_now)
        self._disconnect = QPushButton("Disconnect")
        self._disconnect.setObjectName("danger-btn")
        self._disconnect.clicked.connect(self._confirm_disconnect)
        self._configure = QPushButton("Import OAuth JSON…")
        self._configure.setObjectName("action-btn")
        self._configure.clicked.connect(self._choose_oauth_json)
        account_actions.addWidget(self._connect)
        account_actions.addWidget(self._sync)
        account_actions.addWidget(self._configure)
        account_actions.addWidget(self._disconnect)
        account_actions.addStretch(1)
        account_layout.addLayout(account_actions)
        layout.addWidget(account_card)

        setup_card = QWidget()
        setup_card.setObjectName("card")
        setup_layout = QVBoxLayout(setup_card)
        setup_layout.setContentsMargins(20, 14, 20, 14)
        setup_layout.setSpacing(8)
        setup_layout.addWidget(_heading("ONE-TIME GOOGLE CLOUD SETUP", "row-title"))
        setup_layout.addWidget(_description(
            "Create a project, enable Google Drive API, configure the OAuth consent screen, "
            "then create a Desktop app OAuth client and download its JSON file."
        ))
        open_console = QPushButton("Open Google Cloud credentials")
        open_console.setObjectName("action-btn")
        open_console.setAccessibleName("Open Google Cloud credentials in browser")
        open_console.clicked.connect(lambda: QDesktopServices.openUrl(QUrl(
            "https://console.cloud.google.com/apis/credentials"
        )))
        setup_layout.addWidget(open_console, alignment=Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(setup_card)

        layout.addWidget(_heading("WHAT TO SYNC"))
        data_card = QWidget()
        data_card.setObjectName("card")
        data_layout = QVBoxLayout(data_card)
        data_layout.setContentsMargins(20, 14, 20, 14)
        data_layout.setSpacing(10)
        labels = {
            "bookmarks": "Bookmarks and Quick Access",
            "settings": "Browser settings and themes",
            "tabs": "Open tabs by device",
            "history": "Browsing history — off by default",
            "extensions": "Extension names and enabled state — code is never uploaded",
        }
        for key, label in labels.items():
            checkbox = QCheckBox(label)
            checkbox.setAccessibleName(f"Sync {key}")
            checkbox.toggled.connect(
                lambda enabled, section=key: self.controller.set_section_enabled(
                    section, enabled
                )
            )
            self._section_checks[key] = checkbox
            data_layout.addWidget(checkbox)
        data_layout.addWidget(_line())
        self._auto_sync = QCheckBox("Sync automatically after changes")
        self._auto_sync.toggled.connect(self.controller.set_auto_sync)
        data_layout.addWidget(self._auto_sync)
        layout.addWidget(data_card)

        layout.addWidget(_heading("MOVE FROM CHROME"))
        import_card = QWidget()
        import_card.setObjectName("card")
        import_layout = QVBoxLayout(import_card)
        import_layout.setContentsMargins(20, 14, 20, 14)
        import_layout.setSpacing(8)
        import_layout.addWidget(_description(
            "Preview and import bookmarks or history from a specific Chrome profile. "
            "Sensitive Chrome credentials are deliberately excluded."
        ))
        import_button = QPushButton("Choose Chrome profile…")
        import_button.setObjectName("action-btn")
        import_button.clicked.connect(self._open_chrome_import)
        import_layout.addWidget(import_button, alignment=Qt.AlignmentFlag.AlignLeft)
        layout.addWidget(import_card)
        layout.addStretch(1)

    def refresh(self) -> None:
        account = self.controller.account
        configured = self.controller.configured
        busy = self.controller.status.busy
        if account is None:
            self._account_title.setText("Not connected")
            self._account_detail.setText(
                "OAuth client configured — connect your Google account."
                if configured else
                "Import a Google Desktop OAuth JSON file, then connect your account."
            )
        else:
            self._account_title.setText(account.display_name)
            self._account_detail.setText(account.email)
        self._connect.setVisible(account is None)
        self._connect.setEnabled(configured and not busy)
        self._sync.setVisible(account is not None)
        self._sync.setEnabled(not busy)
        self._disconnect.setVisible(account is not None)
        self._disconnect.setEnabled(not busy)
        self._configure.setEnabled(not busy)

        options = self.controller.adapter.options()
        for key, checkbox in self._section_checks.items():
            checkbox.blockSignals(True)
            checkbox.setChecked(options[key])
            checkbox.blockSignals(False)
        self._auto_sync.blockSignals(True)
        self._auto_sync.setChecked(
            bool(self.controller.settings.get("sync.auto_sync", True))
        )
        self._auto_sync.blockSignals(False)
        self._on_status(self.controller.status)

    def apply_theme(self, theme_name: str) -> None:
        self._theme_name = theme_name
        self._on_status(self.controller.status)

    def _on_status(self, status: SyncStatus) -> None:
        self._status.setText(status.message)
        tokens = theme_tokens(self._theme_name)
        color = tokens["text_secondary"]
        background = tokens["surface_2"]
        if status.state == "success":
            color = tokens.get("success", SUCCESS)
        elif status.state == "error":
            color = tokens.get("danger", DANGER)
        elif status.busy:
            color = tokens["cyan"]
            background = tokens["accent_dim"]
        self._status.setStyleSheet(
            f"color:{color};background:{background};border-radius:7px;"
            "padding:6px 10px;font-size:11px;font-weight:600;"
        )
        if status.last_sync_at:
            stamp = datetime.fromtimestamp(status.last_sync_at).strftime("%Y-%m-%d %H:%M")
            self._last_sync.setText(f"Last successful sync: {stamp}")
        else:
            self._last_sync.setText("Never synced")
        self.refresh_controls_only(status.busy)

    def refresh_controls_only(self, busy: bool) -> None:
        self._connect.setEnabled(self.controller.configured and not busy)
        self._sync.setEnabled(not busy)
        self._disconnect.setEnabled(not busy)
        self._configure.setEnabled(not busy)

    def _choose_oauth_json(self) -> None:
        path, _ = QFileDialog.getOpenFileName(
            self,
            "Choose Google Desktop OAuth credentials",
            "",
            "Google OAuth JSON (*.json);;JSON files (*.json)",
        )
        if path:
            self.controller.configure_oauth(path)

    def _confirm_disconnect(self) -> None:
        answer = QMessageBox.question(
            self,
            "Disconnect ONCA Sync?",
            "Local browser data stays on this computer. ONCA will revoke its Google "
            "token and stop syncing until you connect again.",
            QMessageBox.StandardButton.Yes | QMessageBox.StandardButton.Cancel,
            QMessageBox.StandardButton.Cancel,
        )
        if answer == QMessageBox.StandardButton.Yes:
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
