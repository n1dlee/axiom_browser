import sqlite3
import time
from dataclasses import dataclass
from typing import Optional
from urllib.parse import urlsplit

# Newest visits exchanged by one sync; older ones stay on this device only.
SYNC_WINDOW = 5_000


@dataclass
class HistoryEntry:
    id: int
    url: str
    title: str
    timestamp: float


class HistoryManager:
    _CREATE_SQL = """
        CREATE TABLE IF NOT EXISTS history (
            id        INTEGER PRIMARY KEY AUTOINCREMENT,
            url       TEXT NOT NULL,
            title     TEXT NOT NULL DEFAULT '',
            timestamp REAL NOT NULL
        )
    """
    # Indices created separately so they are idempotent on re-connect.
    _INDEX_SQL = [
        "CREATE INDEX IF NOT EXISTS idx_history_timestamp ON history(timestamp)",
        "CREATE INDEX IF NOT EXISTS idx_history_url       ON history(url)",
        "CREATE INDEX IF NOT EXISTS idx_history_title     ON history(title)",
    ]

    # Soft cap on stored rows; prune() enforces this on demand.
    DEFAULT_MAX_ENTRIES = 50_000

    def __init__(self, db_path: str = ":memory:") -> None:
        self._db_path = db_path
        self._conn: Optional[sqlite3.Connection] = None

    def connect(self) -> None:
        self._conn = sqlite3.connect(self._db_path)
        # WAL mode: readers don't block writers; safer for concurrent access.
        self._conn.execute("PRAGMA journal_mode=WAL")
        # Retry for up to 5 s before raising OperationalError on lock contention.
        self._conn.execute("PRAGMA busy_timeout=5000")
        self._conn.execute(self._CREATE_SQL)
        for idx_sql in self._INDEX_SQL:
            self._conn.execute(idx_sql)
        self._conn.commit()

    def add_entry(self, url: str, title: str = "") -> int:
        assert self._conn is not None
        cur = self._conn.execute(
            "INSERT INTO history (url, title, timestamp) VALUES (?, ?, ?)",
            (url, title, time.time()),
        )
        self._conn.commit()
        return cur.lastrowid  # type: ignore[return-value]

    def update_title(self, entry_id: int, title: str) -> None:
        assert self._conn is not None
        cur = self._conn.execute(
            "UPDATE history SET title = ? WHERE id = ? AND title <> ?",
            (title, entry_id, title),
        )
        if cur.rowcount:
            self._conn.commit()

    def get_recent(self, limit: int = 100) -> list[HistoryEntry]:
        assert self._conn is not None
        cur = self._conn.execute(
            "SELECT id, url, title, timestamp FROM history ORDER BY timestamp DESC LIMIT ?",
            (limit,),
        )
        return [HistoryEntry(id=r[0], url=r[1], title=r[2], timestamp=r[3]) for r in cur]

    def export_sync_data(self, limit: int = 1000) -> list[dict]:
        return [
            {"url": entry.url, "title": entry.title, "timestamp": entry.timestamp}
            for entry in self.get_recent(max(0, min(limit, SYNC_WINDOW)))
        ]

    def import_sync_data(self, value: object) -> int:
        """Merge safe remote history entries without duplicating visits."""
        assert self._conn is not None
        desired = self._validated_sync_rows(value)
        existing = {
            (row[0], int(row[1]))
            for row in self._conn.execute("SELECT url, timestamp FROM history")
        }
        rows = []
        for key, (url, title, timestamp) in desired.items():
            if key in existing:
                continue
            existing.add(key)
            rows.append((url, title, timestamp))
        if rows:
            self._conn.executemany(
                "INSERT INTO history (url, title, timestamp) VALUES (?, ?, ?)", rows,
            )
            self._conn.commit()
        return len(rows)

    def reconcile_sync_data(self, value: object, previous_value: object) -> int:
        """Apply a merged sync window, including deletions from another device.

        Only visits present in the previous sync base are eligible for deletion.
        Once the merged window is full, visits older than it merely slid out and
        are retained.
        """
        assert self._conn is not None
        desired = self._validated_sync_rows(value)
        oldest_synced = (
            min(row[2] for row in desired.values())
            if len(desired) >= SYNC_WINDOW else 0.0
        )
        previous_keys = {
            key for key, row in self._validated_sync_rows(previous_value).items()
            if row[2] > oldest_synced
        }
        existing_rows = self._conn.execute(
            "SELECT id, url, title, timestamp FROM history"
        ).fetchall()
        existing: dict[tuple[str, int], list[tuple[int, str]]] = {}
        for entry_id, url, title, timestamp in existing_rows:
            existing.setdefault((url, int(timestamp)), []).append((entry_id, title))

        changed = 0
        deletions = previous_keys - set(desired)
        ids_to_delete = [
            (entry_id,)
            for key in deletions
            for entry_id, _title in existing.get(key, [])
        ]
        if ids_to_delete:
            self._conn.executemany("DELETE FROM history WHERE id = ?", ids_to_delete)
            changed += len(ids_to_delete)

        inserts = []
        updates = []
        for key, (url, title, timestamp) in desired.items():
            matches = existing.get(key, [])
            if not matches:
                inserts.append((url, title, timestamp))
            elif matches[0][1] != title:
                updates.append((title, matches[0][0]))
        if inserts:
            self._conn.executemany(
                "INSERT INTO history (url, title, timestamp) VALUES (?, ?, ?)", inserts,
            )
            changed += len(inserts)
        if updates:
            self._conn.executemany(
                "UPDATE history SET title = ? WHERE id = ?", updates,
            )
            changed += len(updates)
        if changed:
            self._conn.commit()
        return changed

    @staticmethod
    def _validated_sync_rows(value: object) -> dict[tuple[str, int], tuple[str, str, float]]:
        result: dict[tuple[str, int], tuple[str, str, float]] = {}
        if not isinstance(value, list):
            return result
        for item in value[:SYNC_WINDOW]:
            if not isinstance(item, dict):
                continue
            url = item.get("url", "")
            title = item.get("title", "")
            timestamp = item.get("timestamp", 0)
            if not isinstance(url, str) or not isinstance(title, str):
                continue
            try:
                timestamp = float(timestamp)
            except (TypeError, ValueError):
                continue
            url = url.strip()
            try:
                scheme = urlsplit(url).scheme.lower()
            except ValueError:
                continue
            if scheme not in {"http", "https", "ftp", "file"} or timestamp <= 0:
                continue
            result[(url, int(timestamp))] = (url, title, timestamp)
        return result

    def search(self, query: str) -> list[HistoryEntry]:
        assert self._conn is not None
        pattern = f"%{query}%"
        cur = self._conn.execute(
            "SELECT id, url, title, timestamp FROM history "
            "WHERE url LIKE ? OR title LIKE ? ORDER BY timestamp DESC",
            (pattern, pattern),
        )
        return [HistoryEntry(id=r[0], url=r[1], title=r[2], timestamp=r[3]) for r in cur]

    def suggest(self, query: str, limit: int = 50) -> list[HistoryEntry]:
        """Return a bounded recent match set for latency-sensitive omnibox use."""
        assert self._conn is not None
        if limit <= 0:
            return []
        pattern = f"%{query.strip()}%"
        cur = self._conn.execute(
            "SELECT id, url, title, timestamp FROM history "
            "WHERE url LIKE ? OR title LIKE ? "
            "ORDER BY timestamp DESC LIMIT ?",
            (pattern, pattern, limit),
        )
        return [HistoryEntry(id=r[0], url=r[1], title=r[2], timestamp=r[3]) for r in cur]

    def delete_entry(self, entry_id: int) -> None:
        """Delete a single history entry by its primary-key ID."""
        assert self._conn is not None
        self._conn.execute("DELETE FROM history WHERE id = ?", (entry_id,))
        self._conn.commit()

    def delete_by_domain(self, domain: str) -> int:
        """Delete entries whose hostname is *domain* or one of its subdomains.

        URL paths and query strings are intentionally ignored, so deleting
        ``github.com`` cannot remove an unrelated URL that merely mentions it.
        """
        assert self._conn is not None
        normalized = (urlsplit("//" + domain.strip()).hostname or "").lower().rstrip(".")
        if not normalized:
            return 0

        rows = self._conn.execute("SELECT id, url FROM history").fetchall()
        matching_ids = []
        for entry_id, url in rows:
            host = (urlsplit(url).hostname or "").lower().rstrip(".")
            if host == normalized or host.endswith("." + normalized):
                matching_ids.append((entry_id,))

        if not matching_ids:
            return 0
        self._conn.executemany("DELETE FROM history WHERE id = ?", matching_ids)
        self._conn.commit()
        return len(matching_ids)

    def clear(self) -> None:
        assert self._conn is not None
        self._conn.execute("DELETE FROM history")
        self._conn.commit()

    def prune_old_entries(self, max_entries: int = DEFAULT_MAX_ENTRIES) -> int:
        """Delete the oldest rows beyond *max_entries*.

        Returns the number of rows deleted.  Call this periodically (e.g. on
        startup or after long sessions) to keep the database from growing
        without bound.
        """
        assert self._conn is not None
        cur = self._conn.execute(
            "DELETE FROM history WHERE id NOT IN "
            "(SELECT id FROM history ORDER BY timestamp DESC LIMIT ?)",
            (max_entries,),
        )
        self._conn.commit()
        return cur.rowcount

    def close(self) -> None:
        if self._conn:
            self._conn.commit()
            self._conn.close()
            self._conn = None
