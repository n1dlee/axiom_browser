"""Qt coordinator that keeps network work off ONCA's UI thread."""

from __future__ import annotations

from concurrent.futures import ThreadPoolExecutor
import os
from pathlib import Path
import platform
import threading
import time
from typing import Any

from PyQt6.QtCore import QObject, QTimer, pyqtSignal

from plugins.manager import PluginManager
from storage.bookmarks_manager import BookmarksManager
from storage.history_manager import SYNC_WINDOW, HistoryManager
from syncing.drive import GoogleDriveTransport
from syncing.engine import (
    SyncEngine, SyncOutcome, SyncStateStore, empty_document, merge_documents,
)
from syncing.models import GoogleAccount, SyncStatus
from system.brand import LEGACY_DATA_DIR
from syncing.oauth import GoogleOAuthClient, OAuthError, OAuthVault, load_desktop_client_config
from system.secure_store import SecureJsonStore, SecureStoreError
from system.settings_manager import SettingsManager
from core.tab_manager import TabManager


def _axiom_data_dir() -> Path:
    if os.name == "nt":
        base = Path(os.environ.get("APPDATA", Path.home()))
    else:
        base = Path.home() / ".config"
    return base / LEGACY_DATA_DIR


class LocalSyncAdapter:
    def __init__(
        self,
        settings: SettingsManager,
        bookmarks: BookmarksManager,
        history: HistoryManager,
        tabs: TabManager,
        plugins: PluginManager,
        state: SyncStateStore,
    ) -> None:
        self.settings = settings
        self.bookmarks = bookmarks
        self.history = history
        self.tabs = tabs
        self.plugins = plugins
        self.state = state

    def capture(self, sections: frozenset[str]) -> dict[str, Any]:
        document = empty_document()
        document["updated_at"] = time.time()
        device_id = self.state.device_id()
        if "bookmarks" in sections:
            document["bookmarks"] = self.bookmarks.export_sync_data()
        if "settings" in sections:
            document["settings"] = self.settings.export_sync_data()
        if "history" in sections:
            document["history"] = self.history.export_sync_data(SYNC_WINDOW)
        if "devices" in sections:
            document["devices"] = {
                device_id: {
                    "name": platform.node() or "Windows PC",
                    "last_seen": time.time(),
                    "tabs": [
                        {"url": tab.url, "title": tab.title}
                        for tab in self.tabs.get_all_tabs()
                        if isinstance(tab.url, str)
                        and tab.url.startswith(("http://", "https://", "ftp://", "file://"))
                    ][:200],
                }
            }
        if "extensions" in sections:
            document["extensions"] = {
                device_id: self.plugins.export_sync_data(),
            }
        return document

    def apply(self, outcome: SyncOutcome, captured: dict[str, Any]) -> dict[str, int]:
        """Apply a finished sync, keeping edits made since *captured* was taken."""
        sections = outcome.sections
        document = merge_documents(
            captured, self.capture(sections), outcome.document, self.state.device_id(),
        ).document
        changed = {"bookmarks": 0, "settings": 0, "history": 0}
        if "bookmarks" in sections:
            changed["bookmarks"] = self.bookmarks.replace_from_sync_data(
                document["bookmarks"]
            )
        if "settings" in sections:
            changed["settings"] = self.settings.apply_sync_data(document["settings"])
        if "history" in sections:
            changed["history"] = self.history.reconcile_sync_data(
                document["history"], outcome.previous_base["history"],
            )
        if any(changed.values()):
            self.settings.save()
        return changed

    def sections(self) -> frozenset[str]:
        """Return the document sections the user currently allows to sync."""
        return frozenset(
            "devices" if option == "tabs" else option
            for option, enabled in self.options().items() if enabled
        )

    def options(self) -> dict[str, bool]:
        return {
            "bookmarks": bool(self.settings.get("sync.include_bookmarks", True)),
            "settings": bool(self.settings.get("sync.include_settings", True)),
            "tabs": bool(self.settings.get("sync.include_tabs", True)),
            "history": bool(self.settings.get("sync.include_history", False)),
            "extensions": bool(self.settings.get("sync.include_extensions", True)),
        }


class SyncController(QObject):
    account_changed = pyqtSignal(object, object)  # GoogleAccount | None, avatar bytes
    status_changed = pyqtSignal(object)           # SyncStatus
    configuration_changed = pyqtSignal(bool)
    data_applied = pyqtSignal(object)             # section -> changed count
    sync_finished = pyqtSignal(object)            # SyncOutcome
    _worker_finished = pyqtSignal(str, object)

    def __init__(
        self,
        settings: SettingsManager,
        bookmarks: BookmarksManager,
        history: HistoryManager,
        tabs: TabManager,
        plugins: PluginManager,
        data_dir: str | Path | None = None,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        root = Path(data_dir) if data_dir else _axiom_data_dir()
        self.settings = settings
        self.vault = OAuthVault(SecureJsonStore(root / "google_oauth.dpapi"))
        self.oauth = GoogleOAuthClient(self.vault)
        self.state = SyncStateStore(root / "sync_state.json")
        if bookmarks.original_unreadable:
            # Bookmarks lost with a damaged file must not count as deletions.
            self.state.forget_section("bookmarks")
        self.transport = GoogleDriveTransport(self.oauth)
        self.engine = SyncEngine(self.state, self.transport)
        self.adapter = LocalSyncAdapter(
            settings, bookmarks, history, tabs, plugins, self.state,
        )
        self._executor = ThreadPoolExecutor(max_workers=1, thread_name_prefix="axiom-sync")
        self._cancel_event = threading.Event()
        self._captured = empty_document()
        self._busy = False
        self._closed = False
        self._credential_error = ""
        try:
            self._account = self.vault.account()
            has_tokens = self.vault.tokens() is not None
        except SecureStoreError as exc:
            self._account = None
            has_tokens = False
            self._credential_error = str(exc)
        last_sync = self.state.load().get("last_sync_at", 0.0)
        if not isinstance(last_sync, (int, float)):
            last_sync = 0.0
        connected = bool(self._account and has_tokens)
        self._status = SyncStatus(
            "error" if self._credential_error else (
                "connected" if connected else "disconnected"
            ),
            (
                "Stored Google credentials could not be read. Import OAuth JSON to reset them."
                if self._credential_error else
                ("Ready to sync" if connected else "Not connected")
            ),
            float(last_sync),
        )
        self._worker_finished.connect(self._on_worker_finished)
        self._debounce = QTimer(self)
        self._debounce.setSingleShot(True)
        self._debounce.setInterval(20_000)
        self._debounce.timeout.connect(self.sync_now)
        self._periodic = QTimer(self)
        self._periodic.setInterval(15 * 60 * 1000)
        self._periodic.timeout.connect(self.sync_now)
        self._periodic.start()
        QTimer.singleShot(0, self._publish_initial_state)

    @property
    def account(self) -> GoogleAccount | None:
        return self._account

    @property
    def status(self) -> SyncStatus:
        return self._status

    @property
    def configured(self) -> bool:
        try:
            return self.vault.client() is not None
        except SecureStoreError:
            return False

    def configure_oauth(self, json_path: str) -> None:
        try:
            config = load_desktop_client_config(json_path)
            if self._credential_error:
                self.vault.replace_client(config)
            else:
                self.vault.save_client(config)
        except (OAuthError, SecureStoreError) as exc:
            self._set_status("error", str(exc))
            return
        self._credential_error = ""
        stored_account = self.vault.account()
        if stored_account != self._account:
            self._account = stored_account
            self.account_changed.emit(self._account, b"")
        self.configuration_changed.emit(True)
        self._set_status(
            "connected" if self._account else "disconnected",
            "OAuth client configured. You can connect your Google account.",
        )

    def connect_account(self) -> None:
        if self._busy or self._closed:
            return
        if not self.configured:
            self._set_status(
                "error", "Import a Google Desktop OAuth JSON file before connecting.",
            )
            return
        self._cancel_event.clear()
        self._busy = True
        self._set_status("connecting", "Waiting for Google authorization in your system browser…")
        self._submit("connect", lambda: self._connect_worker())

    def disconnect_account(self) -> None:
        if self._busy or self._closed:
            return
        self._busy = True
        self._set_status("connecting", "Disconnecting Google account…")
        self._submit("disconnect", self._disconnect_worker)

    def sync_now(self) -> None:
        if self._busy or self._closed:
            return
        if not self._account or not self.vault.tokens():
            return
        sections = self.adapter.sections()
        captured = self.adapter.capture(sections)
        self._captured = captured
        self._busy = True
        self._set_status(
            "syncing", "Syncing selected data with private Google Drive app storage…"
        )
        self._submit("sync", lambda: self.engine.sync(captured, sections=sections))

    def schedule_sync(self) -> None:
        if (
            not self._closed
            and self._account is not None
            and self.settings.get("sync.auto_sync", True)
        ):
            self._debounce.start()

    def set_auto_sync(self, enabled: bool) -> None:
        self.settings.set("sync.auto_sync", bool(enabled))
        self.settings.save()
        if enabled:
            self.schedule_sync()
        else:
            self._debounce.stop()

    def set_section_enabled(self, section: str, enabled: bool) -> None:
        allowed = {"bookmarks", "settings", "tabs", "history", "extensions"}
        if section not in allowed:
            return
        self.settings.set(f"sync.include_{section}", bool(enabled))
        self.settings.save()
        self.schedule_sync()

    def shutdown(self) -> None:
        self._closed = True
        self._cancel_event.set()
        self._debounce.stop()
        self._periodic.stop()
        self._executor.shutdown(wait=False, cancel_futures=True)

    def _publish_initial_state(self) -> None:
        self.configuration_changed.emit(self.configured)
        self.account_changed.emit(self._account, b"")
        self.status_changed.emit(self._status)
        if self._account:
            self._submit("avatar", lambda: self.oauth.fetch_avatar(self._account))
            if self.settings.get("sync.auto_sync", True):
                QTimer.singleShot(2_000, self.sync_now)

    def _connect_worker(self):
        account = self.oauth.authorize_interactive(cancel_event=self._cancel_event)
        avatar = self.oauth.fetch_avatar(account)
        return account, avatar

    def _disconnect_worker(self):
        self.oauth.revoke()
        return True

    def _submit(self, kind: str, callback) -> None:
        future = self._executor.submit(callback)

        def completed(done) -> None:
            try:
                value = done.result()
            except Exception as exc:  # marshalled to the Qt thread for UI handling
                value = exc
            self._worker_finished.emit(kind, value)

        future.add_done_callback(completed)

    def _on_worker_finished(self, kind: str, result: object) -> None:
        if self._closed:
            return
        if isinstance(result, Exception):
            self._busy = False
            self._set_status("error", self._friendly_error(result))
            return
        if kind == "connect":
            account, avatar = result
            self._account = account
            self.settings.set("sync.enabled", True)
            self.settings.save()
            self._busy = False
            self.account_changed.emit(account, avatar)
            self._set_status("connected", "Connected. Ready to sync.")
            QTimer.singleShot(0, self.sync_now)
            return
        if kind == "disconnect":
            self._account = None
            self.settings.set("sync.enabled", False)
            self.settings.save()
            self._busy = False
            self.account_changed.emit(None, b"")
            self._set_status("disconnected", "Not connected")
            return
        if kind == "avatar":
            self.account_changed.emit(self._account, result)
            return
        if kind == "sync" and isinstance(result, SyncOutcome):
            changed = self.adapter.apply(result, self._captured)
            self.engine.commit(result)
            self._busy = False
            message = "Sync complete"
            if result.conflict_count:
                message += f" · kept {result.conflict_count} local conflicting change(s)"
            self._set_status("success", message, result.completed_at)
            self.data_applied.emit(changed)
            self.sync_finished.emit(result)

    def _set_status(self, state: str, message: str, last_sync: float | None = None) -> None:
        previous = self._status.last_sync_at if hasattr(self, "_status") else 0.0
        self._status = SyncStatus(
            state,
            message,
            previous if last_sync is None else float(last_sync),
        )
        self.status_changed.emit(self._status)

    @staticmethod
    def _friendly_error(error: Exception) -> str:
        text = str(error).strip()
        if isinstance(error, (OAuthError, SecureStoreError)):
            return text or "Google account connection failed"
        return text or "ONCA Sync failed. Check your connection and try again."
