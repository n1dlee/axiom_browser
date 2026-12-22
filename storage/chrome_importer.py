"""Consent-driven, read-only Chrome profile discovery and safe data import."""

from __future__ import annotations

from dataclasses import dataclass
import json
import os
from pathlib import Path
import shutil
import sqlite3
import tempfile
from typing import Any
from urllib.parse import urlsplit

from storage.bookmarks_manager import BookmarksManager
from storage.history_manager import HistoryManager


_CHROME_EPOCH_OFFSET_SECONDS = 11_644_473_600
_SAFE_SCHEMES = frozenset({"http", "https", "ftp", "file"})


def default_chrome_user_data_dir() -> Path:
    if os.name == "nt":
        base = Path(os.environ.get("LOCALAPPDATA", Path.home()))
        return base / "Google" / "Chrome" / "User Data"
    if hasattr(os, "uname") and os.uname().sysname == "Darwin":
        return Path.home() / "Library" / "Application Support" / "Google" / "Chrome"
    return Path.home() / ".config" / "google-chrome"


@dataclass(frozen=True)
class ChromeProfile:
    directory_name: str
    display_name: str
    account_email: str
    path: Path

    @property
    def label(self) -> str:
        detail = self.account_email or self.directory_name
        return f"{self.display_name} · {detail}" if detail else self.display_name


@dataclass(frozen=True)
class ChromeImportPreview:
    bookmarks: int
    history: int
    warning: str = "Passwords, cookies, payment data, and active sessions are never read."


@dataclass(frozen=True)
class ChromeImportResult:
    bookmarks_added: int
    history_added: int


class ChromeImportError(RuntimeError):
    pass


class ChromeProfileImporter:
    def __init__(self, user_data_dir: str | Path | None = None) -> None:
        self.root = Path(user_data_dir) if user_data_dir else default_chrome_user_data_dir()

    def discover(self) -> list[ChromeProfile]:
        if not self.root.is_dir():
            return []
        info_cache = self._profile_info_cache()
        profiles = []
        candidates = {
            path.name: path
            for path in self.root.iterdir()
            if path.is_dir()
            and (path.name == "Default" or path.name.startswith("Profile "))
            and ((path / "Bookmarks").is_file() or (path / "History").is_file())
        }
        for directory_name, path in sorted(
            candidates.items(), key=lambda pair: (pair[0] != "Default", pair[0].casefold())
        ):
            metadata = info_cache.get(directory_name, {})
            name = metadata.get("name", directory_name)
            email = metadata.get("user_name", "")
            if not isinstance(name, str) or not name.strip():
                name = directory_name
            if not isinstance(email, str):
                email = ""
            profiles.append(ChromeProfile(directory_name, name, email, path.resolve()))
        return profiles

    def preview(self, profile: ChromeProfile) -> ChromeImportPreview:
        path = self._checked_profile_path(profile)
        return ChromeImportPreview(
            bookmarks=self._bookmark_count(path / "Bookmarks"),
            history=self._history_count(path / "History"),
        )

    def import_profile(
        self,
        profile: ChromeProfile,
        bookmarks: BookmarksManager,
        history: HistoryManager,
        include_bookmarks: bool = True,
        include_history: bool = True,
        history_limit: int = 5000,
    ) -> ChromeImportResult:
        path = self._checked_profile_path(profile)
        bookmark_count = 0
        history_count = 0
        if include_bookmarks and (path / "Bookmarks").is_file():
            before = len(bookmarks.get_flat())
            bookmarks.import_from_chrome_path(str(path / "Bookmarks"))
            bookmark_count = max(0, len(bookmarks.get_flat()) - before)
        if include_history and (path / "History").is_file():
            entries = self._read_history(path / "History", history_limit)
            history_count = history.import_sync_data(entries)
        return ChromeImportResult(bookmark_count, history_count)

    def _checked_profile_path(self, profile: ChromeProfile) -> Path:
        root = self.root.resolve()
        candidate = profile.path.resolve()
        if candidate.parent != root or candidate.name != profile.directory_name:
            raise ChromeImportError("Chrome profile path is outside the discovered user-data folder")
        if not candidate.is_dir():
            raise ChromeImportError("Chrome profile is no longer available")
        return candidate

    def _profile_info_cache(self) -> dict[str, dict[str, Any]]:
        local_state = self.root / "Local State"
        try:
            value = json.loads(local_state.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            return {}
        profile = value.get("profile", {}) if isinstance(value, dict) else {}
        cache = profile.get("info_cache", {}) if isinstance(profile, dict) else {}
        return {
            key: item
            for key, item in cache.items()
            if isinstance(key, str) and isinstance(item, dict)
        } if isinstance(cache, dict) else {}

    @classmethod
    def _bookmark_count(cls, path: Path) -> int:
        try:
            value = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            return 0
        roots = value.get("roots", {}) if isinstance(value, dict) else {}
        if not isinstance(roots, dict):
            return 0

        def count(node: object) -> int:
            if not isinstance(node, dict):
                return 0
            if node.get("type") == "url":
                url = node.get("url", "")
                return int(cls._safe_url(url))
            children = node.get("children", [])
            return sum(count(child) for child in children) if isinstance(children, list) else 0

        return sum(count(root) for root in roots.values())

    @classmethod
    def _history_count(cls, path: Path) -> int:
        try:
            with cls._history_copy(path) as copied:
                connection = sqlite3.connect(f"file:{copied.as_posix()}?mode=ro", uri=True)
                try:
                    row = connection.execute("SELECT COUNT(*) FROM urls").fetchone()
                    return int(row[0]) if row else 0
                finally:
                    connection.close()
        except (OSError, sqlite3.Error, ValueError):
            return 0

    @classmethod
    def _read_history(cls, path: Path, limit: int) -> list[dict]:
        safe_limit = max(0, min(int(limit), 5000))
        if not safe_limit:
            return []
        try:
            with cls._history_copy(path) as copied:
                connection = sqlite3.connect(f"file:{copied.as_posix()}?mode=ro", uri=True)
                try:
                    rows = connection.execute(
                        "SELECT url, title, last_visit_time FROM urls "
                        "ORDER BY last_visit_time DESC LIMIT ?",
                        (safe_limit,),
                    ).fetchall()
                finally:
                    connection.close()
        except (OSError, sqlite3.Error) as exc:
            raise ChromeImportError(f"Could not read Chrome history: {exc}") from exc
        entries = []
        for url, title, chrome_time in rows:
            if not cls._safe_url(url):
                continue
            try:
                timestamp = float(chrome_time) / 1_000_000 - _CHROME_EPOCH_OFFSET_SECONDS
            except (TypeError, ValueError):
                continue
            if timestamp <= 0:
                continue
            entries.append({
                "url": url,
                "title": title if isinstance(title, str) else "",
                "timestamp": timestamp,
            })
        return entries

    @staticmethod
    def _safe_url(value: object) -> bool:
        if not isinstance(value, str):
            return False
        try:
            return urlsplit(value.strip()).scheme.lower() in _SAFE_SCHEMES
        except ValueError:
            return False

    @staticmethod
    def _history_copy(path: Path):
        class _CopiedHistory:
            def __init__(self, source: Path) -> None:
                self.source = source
                self.temp: tempfile.TemporaryDirectory | None = None
                self.target: Path | None = None

            def __enter__(self) -> Path:
                self.temp = tempfile.TemporaryDirectory(prefix="axiom-chrome-history-")
                directory = Path(self.temp.name)
                self.target = directory / "History"
                shutil.copy2(self.source, self.target)
                for suffix in ("-wal", "-shm"):
                    companion = Path(str(self.source) + suffix)
                    if companion.is_file():
                        shutil.copy2(companion, Path(str(self.target) + suffix))
                return self.target

            def __exit__(self, *_args) -> None:
                if self.temp is not None:
                    self.temp.cleanup()

        return _CopiedHistory(path)
