import json
import os
import time
from urllib.parse import parse_qs, urlparse

import pytest

from core.tab_manager import TabManager
from plugins.manager import PluginManager
from storage.bookmarks_manager import BookmarksManager
from storage.history_manager import SYNC_WINDOW, HistoryManager
from syncing.controller import LocalSyncAdapter, SyncController
from syncing.engine import (
    SyncEngine, SyncStateStore, empty_document, merge_documents,
)
from syncing.drive import GoogleDriveTransport
from syncing.models import GoogleAccount, OAuthClientConfig, OAuthTokens
from syncing.oauth import GoogleOAuthClient, OAuthError, OAuthVault, load_desktop_client_config
from system.secure_store import SecureJsonStore
from system.settings_manager import SettingsManager


def test_secure_store_roundtrip_does_not_leave_token_in_plaintext(tmp_path) -> None:
    path = tmp_path / "credentials.bin"
    store = SecureJsonStore(path)
    store.save({"refresh_token": "top-secret-refresh-token"})

    assert store.load() == {"refresh_token": "top-secret-refresh-token"}
    if os.name == "nt":
        assert b"top-secret-refresh-token" not in path.read_bytes()


def test_oauth_vault_keeps_client_when_account_is_disconnected(tmp_path) -> None:
    vault = OAuthVault(SecureJsonStore(tmp_path / "oauth.bin"))
    client = OAuthClientConfig("client.apps.googleusercontent.com", "desktop-secret")
    tokens = OAuthTokens("access", "refresh", time.time() + 3600)
    account = GoogleAccount("123", "user@example.com", "AXIOM User")

    vault.save_client(client)
    vault.save_session(tokens, account)
    vault.clear_session()

    assert vault.client() == client
    assert vault.tokens() is None
    assert vault.account() is None


def test_google_desktop_client_config_and_pkce_authorization_url(tmp_path) -> None:
    path = tmp_path / "client.json"
    path.write_text(json.dumps({
        "installed": {
            "client_id": "client.apps.googleusercontent.com",
            "client_secret": "secret",
            "auth_uri": "https://malicious.invalid/ignored",
        }
    }), encoding="utf-8")
    config = load_desktop_client_config(path)
    url = GoogleOAuthClient.authorization_url(
        config, "http://127.0.0.1:8123/oauth2/callback", "state-token", "challenge",
    )
    parsed = urlparse(url)
    params = parse_qs(parsed.query)

    assert parsed.hostname == "accounts.google.com"
    assert params["state"] == ["state-token"]
    assert params["code_challenge_method"] == ["S256"]
    assert "https://www.googleapis.com/auth/drive.appdata" in params["scope"][0]


def test_google_client_rejects_non_desktop_credentials(tmp_path) -> None:
    path = tmp_path / "client.json"
    path.write_text(json.dumps({"web": {"client_id": "web-id"}}), encoding="utf-8")
    with pytest.raises(OAuthError, match="Desktop app"):
        load_desktop_client_config(path)


def _document(**sections):
    value = empty_document()
    value.update(sections)
    return value


def test_sync_merge_unions_bookmarks_and_three_way_merges_settings() -> None:
    base = _document(settings={"theme": {"preset": "Old"}, "search": "Google"})
    local = _document(
        bookmarks=[{"type": "url", "url": "https://local.example", "title": "Local"}],
        settings={"theme": {"preset": "Local"}, "search": "Google"},
        devices={"device-a": {"name": "PC", "last_seen": 10, "tabs": []}},
    )
    remote = _document(
        bookmarks=[
            {"type": "url", "url": "javascript:alert(1)", "title": "Unsafe"},
            {"type": "url", "url": "https://remote.example", "title": "Remote"},
        ],
        settings={"theme": {"preset": "Old"}, "search": "DuckDuckGo"},
        devices={"device-b": {"name": "Laptop", "last_seen": 12, "tabs": []}},
    )

    result = merge_documents(base, local, remote, "device-a", now=123)

    assert [item["url"] for item in result.document["bookmarks"]] == [
        "https://local.example", "https://remote.example",
    ]
    assert result.document["settings"] == {
        "search": "DuckDuckGo", "theme": {"preset": "Local"},
    }
    assert set(result.document["devices"]) == {"device-a", "device-b"}
    assert result.conflict_count == 0


def test_sync_merge_keeps_local_value_on_simultaneous_conflict() -> None:
    base = _document(settings={"theme": "Base"})
    local = _document(settings={"theme": "Local"})
    remote = _document(settings={"theme": "Remote"})

    result = merge_documents(base, local, remote, "device")

    assert result.document["settings"]["theme"] == "Local"
    assert result.conflict_count == 1


def test_sync_merge_propagates_bookmark_deletion_from_one_device() -> None:
    bookmark = {"type": "url", "url": "https://delete.example", "title": "Delete"}
    base = _document(bookmarks=[bookmark])
    local = _document(bookmarks=[])
    remote = _document(bookmarks=[bookmark])

    result = merge_documents(base, local, remote, "device")

    assert result.document["bookmarks"] == []


def test_sync_merge_propagates_history_deletion_from_one_device() -> None:
    visit = {"url": "https://delete.example", "title": "Delete", "timestamp": 123.0}
    base = _document(history=[visit])
    local = _document(history=[])
    remote = _document(history=[visit])

    result = merge_documents(base, local, remote, "device")

    assert result.document["history"] == []


class _FakeTransport:
    def __init__(self, file_id="created-id"):
        self.file_id = file_id
        self.document = None
        self.saved = []

    def load(self):
        if self.document is None:
            return None
        from syncing.drive import DriveSnapshot
        return DriveSnapshot(self.file_id, self.document, "etag")

    def save(self, document, file_id="", etag=""):
        self.saved.append((document, file_id, etag))
        self.document = document
        return file_id or self.file_id


def test_sync_engine_persists_base_and_device_identity(tmp_path) -> None:
    state = SyncStateStore(tmp_path / "sync-state.json")
    transport = _FakeTransport()
    engine = SyncEngine(state, transport)
    local = _document(
        bookmarks=[{"type": "url", "url": "https://example.com", "title": "Example"}]
    )

    outcome = engine.sync(local)
    assert "base" not in state.load()
    engine.commit(outcome)

    saved = state.load()
    assert outcome.file_id == "created-id"
    assert saved["device_id"] == state.device_id()
    assert saved["base"]["bookmarks"][0]["url"] == "https://example.com"


def _bookmark(name):
    return {"type": "url", "url": f"https://{name}.example", "title": name}


def _urls(document):
    return {item["url"] for item in document["bookmarks"]}


class _Device:
    """One browser profile that syncs through a shared fake transport."""

    def __init__(self, root, transport, **options):
        root.mkdir()
        self.settings = SettingsManager(str(root / "settings.json"))
        for option, enabled in options.items():
            self.settings.set(f"sync.include_{option}", enabled)
        self.bookmarks = BookmarksManager(str(root / "bookmarks.json"))
        self.history = HistoryManager()
        self.history.connect()
        state = SyncStateStore(root / "sync-state.json")
        self.engine = SyncEngine(state, transport)
        self.adapter = LocalSyncAdapter(
            self.settings, self.bookmarks, self.history, TabManager(),
            PluginManager(root / "plugins"), state,
        )

    def exchange(self):
        sections = self.adapter.sections()
        captured = self.adapter.capture(sections)
        return self.engine.sync(captured, sections=sections), captured

    def sync(self):
        outcome, captured = self.exchange()
        self.adapter.apply(outcome, captured)
        self.engine.commit(outcome)
        return outcome

    def urls(self):
        return {bookmark.url for bookmark in self.bookmarks.get_flat()}

    def visit(self, first, last):
        self.history.import_sync_data([
            {"url": f"https://visit.example/{i}", "title": "", "timestamp": 1000.0 + i}
            for i in range(first, last)
        ])

    def visit_count(self):
        return len(self.history.get_recent(100_000))


def test_switching_to_an_account_without_data_keeps_local_bookmarks(tmp_path) -> None:
    device = _Device(tmp_path / "pc", _FakeTransport("first-account"))
    device.bookmarks.add("https://mine.example", "Mine")
    device.sync()

    device.engine.transport = _FakeTransport("second-account")
    outcome = device.sync()

    assert _urls(outcome.document) == {"https://mine.example"}
    assert device.urls() == {"https://mine.example"}


def test_switching_to_an_account_with_other_data_combines_both(tmp_path) -> None:
    device = _Device(tmp_path / "pc", _FakeTransport("first-account"))
    device.bookmarks.add("https://mine.example", "Mine")
    device.sync()

    other = _FakeTransport("second-account")
    other.document = _document(bookmarks=[_bookmark("other")])
    device.engine.transport = other
    device.sync()

    assert device.urls() == {"https://mine.example", "https://other.example"}


def test_enabling_a_section_later_does_not_erase_it_from_the_cloud(tmp_path) -> None:
    transport = _FakeTransport()
    first = _Device(tmp_path / "first", transport)
    first.bookmarks.add("https://mine.example", "Mine")
    first.sync()
    second = _Device(tmp_path / "second", transport, bookmarks=False)
    second.sync()

    assert _urls(transport.document) == {"https://mine.example"}
    assert second.urls() == set()

    second.settings.set("sync.include_bookmarks", True)
    second.sync()

    assert _urls(transport.document) == {"https://mine.example"}
    assert second.urls() == {"https://mine.example"}


def test_disabled_section_is_not_uploaded_to_another_account(tmp_path) -> None:
    device = _Device(tmp_path / "pc", _FakeTransport("first-account"))
    device.bookmarks.add("https://mine.example", "Mine")
    device.sync()

    device.settings.set("sync.include_bookmarks", False)
    device.engine.transport = _FakeTransport("second-account")

    assert device.sync().document["bookmarks"] == []
    assert device.urls() == {"https://mine.example"}


def test_deletion_still_reaches_the_other_device(tmp_path) -> None:
    transport = _FakeTransport()
    first = _Device(tmp_path / "first", transport)
    second = _Device(tmp_path / "second", transport)
    first.bookmarks.add("https://old.example", "Old")
    first.sync()
    second.sync()

    first.bookmarks.remove("https://old.example")
    first.sync()
    second.sync()

    assert second.urls() == set()


def test_sync_that_was_never_applied_does_not_delete_remote_data(tmp_path) -> None:
    transport = _FakeTransport()
    transport.document = _document(bookmarks=[_bookmark("remote")])
    device = _Device(tmp_path / "pc", transport)
    device.exchange()  # the browser is closed before the result is applied

    device.sync()

    assert device.urls() == {"https://remote.example"}


def test_changes_made_while_syncing_survive_the_result(tmp_path) -> None:
    transport = _FakeTransport()
    transport.document = _document(bookmarks=[_bookmark("remote")])
    device = _Device(tmp_path / "pc", transport)
    device.bookmarks.add("https://removed.example", "Removed")

    outcome, captured = device.exchange()
    device.bookmarks.add("https://added.example", "Added")
    device.bookmarks.remove("https://removed.example")
    device.adapter.apply(outcome, captured)
    device.engine.commit(outcome)

    expected = {"https://remote.example", "https://added.example"}
    assert device.urls() == expected
    assert _urls(device.sync().document) == expected


def test_section_enabled_while_syncing_is_not_overwritten(tmp_path) -> None:
    device = _Device(tmp_path / "pc", _FakeTransport(), bookmarks=False)
    device.bookmarks.add("https://mine.example", "Mine")

    outcome, captured = device.exchange()
    device.settings.set("sync.include_bookmarks", True)
    device.adapter.apply(outcome, captured)
    device.engine.commit(outcome)

    assert device.urls() == {"https://mine.example"}
    assert _urls(device.sync().document) == {"https://mine.example"}


def test_visits_that_slide_out_of_the_window_stay_on_the_device(tmp_path) -> None:
    device = _Device(tmp_path / "pc", _FakeTransport(), history=True)
    device.visit(0, SYNC_WINDOW)
    device.sync()

    device.visit(SYNC_WINDOW, SYNC_WINDOW + 300)
    outcome = device.sync()

    assert device.visit_count() == SYNC_WINDOW + 300
    assert len(outcome.document["history"]) == SYNC_WINDOW


def test_remote_deletion_does_not_drag_older_visits_with_it(tmp_path) -> None:
    transport = _FakeTransport()
    device = _Device(tmp_path / "pc", transport, history=True)
    device.visit(0, SYNC_WINDOW)
    device.sync()

    transport.document = {
        **transport.document, "history": transport.document["history"][100:],
    }
    device.visit(SYNC_WINDOW, SYNC_WINDOW + 50)
    device.sync()

    assert device.visit_count() == SYNC_WINDOW + 50 - 100


def test_empty_bookmark_folder_survives_sync_until_it_is_deleted(tmp_path) -> None:
    transport = _FakeTransport()
    first = _Device(tmp_path / "first", transport)
    second = _Device(tmp_path / "second", transport)
    first.bookmarks.add_folder("Empty")
    first.bookmarks.add("https://mine.example", "Mine")
    first.sync()
    second.sync()

    assert first.bookmarks.get_folder_names() == ["Empty"]
    assert second.bookmarks.get_folder_names() == ["Empty"]

    second.bookmarks.remove_folder("Empty")
    second.sync()
    first.sync()

    assert first.bookmarks.get_folder_names() == []


def test_damaged_bookmarks_file_does_not_erase_the_cloud(tmp_path, qapp) -> None:
    transport = _FakeTransport()
    device = _Device(tmp_path / "pc", transport)
    device.bookmarks.add("https://mine.example", "Mine")
    device.sync()

    (tmp_path / "pc" / "bookmarks.json").write_text("{", encoding="utf-8")
    device.bookmarks.load()
    state = SyncStateStore(tmp_path / "pc" / "sync_state.json")
    state.save(device.engine.state.load())
    controller = SyncController(
        device.settings, device.bookmarks, device.history, device.adapter.tabs,
        device.adapter.plugins, data_dir=tmp_path / "pc",
    )
    controller.shutdown()
    device.engine.state = state
    device.sync()

    assert _urls(transport.document) == {"https://mine.example"}
    assert device.urls() == {"https://mine.example"}


class _HttpResponse:
    def __init__(self, body: bytes, headers: dict | None = None) -> None:
        self._body = body
        self.headers = headers or {}

    def __enter__(self):
        return self

    def __exit__(self, *_args):
        return None

    def read(self, _limit: int = -1) -> bytes:
        return self._body


class _StaticOAuth:
    def access_token(self) -> str:
        return "access-token"

    def force_refresh(self) -> str:
        return "refreshed-token"


def test_drive_transport_uses_private_appdata_and_etag_update() -> None:
    requests = []
    responses = iter([
        _HttpResponse(json.dumps({"files": [{
            "id": "file-id", "name": "axiom-sync-v1.json",
            "modifiedTime": "2026-08-21T00:00:00Z",
        }]}).encode()),
        _HttpResponse(json.dumps(empty_document()).encode(), {"ETag": '"revision"'}),
        _HttpResponse(b'{"id":"file-id"}'),
    ])

    def opener(request, timeout=0):
        requests.append((request, timeout))
        return next(responses)

    transport = GoogleDriveTransport(_StaticOAuth(), opener=opener)
    snapshot = transport.load()
    returned_id = transport.save(snapshot.document, snapshot.file_id, snapshot.etag)

    assert snapshot.file_id == "file-id"
    assert snapshot.etag == '"revision"'
    assert returned_id == "file-id"
    assert "spaces=appDataFolder" in requests[0][0].full_url
    assert requests[2][0].get_method() == "PATCH"
    assert requests[2][0].get_header("If-match") == '"revision"'
    assert all(
        request.get_header("Authorization") == "Bearer access-token"
        for request, _timeout in requests
    )
