import json
import sqlite3

from storage.bookmarks_manager import BookmarksManager
from storage.chrome_importer import ChromeProfileImporter
from storage.history_manager import HistoryManager


def _create_chrome_profile(root) -> None:
    profile = root / "Default"
    profile.mkdir(parents=True)
    (root / "Local State").write_text(json.dumps({
        "profile": {"info_cache": {
            "Default": {"name": "Personal", "user_name": "user@gmail.com"}
        }}
    }), encoding="utf-8")
    (profile / "Bookmarks").write_text(json.dumps({
        "roots": {
            "bookmark_bar": {"children": [
                {"type": "url", "name": "Example", "url": "https://example.com"},
                {"type": "url", "name": "Bad", "url": "javascript:alert(1)"},
            ]}
        }
    }), encoding="utf-8")
    connection = sqlite3.connect(profile / "History")
    connection.execute(
        "CREATE TABLE urls (url TEXT, title TEXT, last_visit_time INTEGER)"
    )
    chrome_timestamp = int((1_700_000_000 + 11_644_473_600) * 1_000_000)
    connection.executemany(
        "INSERT INTO urls VALUES (?, ?, ?)",
        [
            ("https://history.example", "History", chrome_timestamp),
            ("data:text/html,bad", "Unsafe", chrome_timestamp),
        ],
    )
    connection.commit()
    connection.close()


def test_chrome_profile_preview_and_safe_import(tmp_path) -> None:
    chrome_root = tmp_path / "Chrome" / "User Data"
    _create_chrome_profile(chrome_root)
    importer = ChromeProfileImporter(chrome_root)
    profiles = importer.discover()

    assert len(profiles) == 1
    assert profiles[0].label == "Personal · user@gmail.com"
    preview = importer.preview(profiles[0])
    assert preview.bookmarks == 1
    assert preview.history == 2

    bookmarks = BookmarksManager(str(tmp_path / "axiom-bookmarks.json"))
    history = HistoryManager(str(tmp_path / "axiom-history.db"))
    history.connect()
    result = importer.import_profile(profiles[0], bookmarks, history)

    assert result.bookmarks_added == 1
    assert result.history_added == 1
    assert [item.url for item in bookmarks.get_flat()] == ["https://example.com"]
    assert [item.url for item in history.get_recent()] == ["https://history.example"]
    history.close()
