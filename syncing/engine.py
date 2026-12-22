"""Deterministic, testable merge engine for ONCA Sync documents."""

from __future__ import annotations

from copy import deepcopy
from dataclasses import dataclass
import json
import os
from pathlib import Path
import tempfile
import time
from typing import Any
from urllib.parse import urlsplit
import uuid

from storage.history_manager import SYNC_WINDOW
from syncing.drive import DriveConflictError, DriveSnapshot, GoogleDriveTransport


SCHEMA_VERSION = 1
SECTIONS = frozenset({"bookmarks", "settings", "devices", "history", "extensions"})
_SAFE_URL_SCHEMES = frozenset({"http", "https", "ftp", "file"})


class SyncFormatError(RuntimeError):
    pass


@dataclass(frozen=True)
class MergeResult:
    document: dict[str, Any]
    conflict_count: int


@dataclass(frozen=True)
class SyncOutcome:
    document: dict[str, Any]
    conflict_count: int
    file_id: str
    completed_at: float
    previous_base: dict[str, Any]
    sections: frozenset[str] = SECTIONS


def empty_document() -> dict[str, Any]:
    return {
        "schema": SCHEMA_VERSION,
        "updated_at": 0.0,
        "bookmarks": [],
        "settings": {},
        "devices": {},
        "history": [],
        "extensions": {},
    }


def validate_document(value: object) -> dict[str, Any]:
    if value is None:
        return empty_document()
    if not isinstance(value, dict):
        raise SyncFormatError("Sync document must be an object")
    if value.get("schema") != SCHEMA_VERSION:
        raise SyncFormatError("Unsupported ONCA Sync document version")
    result = empty_document()
    result["updated_at"] = _number(value.get("updated_at"))
    for key, expected in (
        ("bookmarks", list),
        ("settings", dict),
        ("devices", dict),
        ("history", list),
        ("extensions", dict),
    ):
        section = value.get(key, expected())
        if not isinstance(section, expected):
            raise SyncFormatError(f"Sync section {key!r} has the wrong type")
        result[key] = deepcopy(section)
    return result


def merge_documents(
    base_value: object,
    local_value: object,
    remote_value: object,
    device_id: str,
    now: float | None = None,
) -> MergeResult:
    base = validate_document(base_value)
    local = validate_document(local_value)
    remote = validate_document(remote_value)
    conflicts = [0]
    settings = _three_way(
        base.get("settings", {}),
        local.get("settings", {}),
        remote.get("settings", {}),
        conflicts,
    )

    devices = _clean_devices(remote.get("devices", {}))
    local_devices = _clean_devices(local.get("devices", {}))
    if device_id in local_devices:
        devices[device_id] = local_devices[device_id]

    extensions = _clean_extensions(remote.get("extensions", {}))
    local_extensions = _clean_extensions(local.get("extensions", {}))
    if device_id in local_extensions:
        extensions[device_id] = local_extensions[device_id]

    document = {
        "schema": SCHEMA_VERSION,
        "updated_at": float(now if now is not None else time.time()),
        "bookmarks": _merge_bookmarks(
            base.get("bookmarks", []),
            local.get("bookmarks", []),
            remote.get("bookmarks", []),
            conflicts,
        ),
        "settings": settings if isinstance(settings, dict) else {},
        "devices": devices,
        "history": _merge_history(
            base.get("history", []),
            local.get("history", []),
            remote.get("history", []),
            conflicts,
        ),
        "extensions": extensions,
    }
    return MergeResult(document, conflicts[0])


def _three_way(base: Any, local: Any, remote: Any, conflicts: list[int]) -> Any:
    if local == remote:
        return deepcopy(local)
    if local == base:
        return deepcopy(remote)
    if remote == base:
        return deepcopy(local)
    if isinstance(base, dict) and isinstance(local, dict) and isinstance(remote, dict):
        result = {}
        for key in sorted(set(base) | set(local) | set(remote)):
            result[key] = _three_way(
                base.get(key), local.get(key), remote.get(key), conflicts,
            )
        return result
    conflicts[0] += 1
    # A simultaneous scalar edit is resolved in favour of the device that
    # initiated this sync.  It is deterministic and never silently deletes a
    # locally changed preference.
    return deepcopy(local)


def _merge_bookmarks(
    base: object, local: object, remote: object, conflicts: list[int],
) -> list[dict]:
    """Three-way merge bookmark leaves so deletions propagate safely."""
    base_items = _clean_bookmarks(base)
    local_items = _clean_bookmarks(local)
    remote_items = _clean_bookmarks(remote)
    base_map = _bookmark_map(base_items)
    local_map = _bookmark_map(local_items)
    remote_map = _bookmark_map(remote_items)
    selected: dict[str, dict] = {}
    all_urls = set(base_map) | set(local_map) | set(remote_map)
    for url in all_urls:
        base_item = base_map.get(url)
        local_item = local_map.get(url)
        remote_item = remote_map.get(url)
        if local_item == remote_item:
            chosen = local_item
        elif local_item == base_item:
            chosen = remote_item
        elif remote_item == base_item:
            chosen = local_item
        else:
            conflicts[0] += 1
            chosen = local_item
        if chosen is not None:
            selected[url] = chosen

    kept_folders = _merge_folder_keys(base_items, local_items, remote_items)
    return _build_bookmark_tree(
        selected, kept_folders, local_items + remote_items + base_items,
    )


def _merge_folder_keys(
    base: list[dict], local: list[dict], remote: list[dict],
) -> set[str]:
    """Decide which folders exist independently of the bookmarks inside them."""
    base_keys, local_keys, remote_keys = (
        {item["title"].casefold() for item in items if item["type"] == "folder"}
        for items in (base, local, remote)
    )
    added = (local_keys | remote_keys) - base_keys
    return added | (base_keys & local_keys & remote_keys)


def _build_bookmark_tree(
    selected: dict[str, dict], kept_folders: set[str], ordered_items: list[dict],
) -> list[dict]:
    """Lay merged leaves out in the order in which *ordered_items* names them."""
    result: list[dict] = []
    folders: dict[str, dict] = {}
    placed: set[str] = set()

    def folder_node(title: str) -> dict:
        key = title.casefold()
        if key not in folders:
            folders[key] = {"type": "folder", "title": title, "children": []}
            result.append(folders[key])
        return folders[key]

    for item in ordered_items:
        is_folder = item["type"] == "folder"
        if is_folder and item["title"].casefold() in kept_folders:
            folder_node(item["title"])
        for candidate in item["children"] if is_folder else [item]:
            url = candidate["url"]
            if url in placed or url not in selected:
                continue
            placed.add(url)
            leaf = selected[url]
            entry = {"url": url, "title": leaf["title"]}
            if leaf["folder"]:
                folder_node(leaf["folder"])["children"].append(entry)
            else:
                result.append({"type": "url", **entry})
    return result


def _bookmark_map(items: list[dict]) -> dict[str, dict]:
    mapped: dict[str, dict] = {}
    for item in items:
        is_folder = item["type"] == "folder"
        for leaf in item["children"] if is_folder else [item]:
            mapped.setdefault(leaf["url"], {
                "url": leaf["url"],
                "title": leaf["title"],
                "folder": item["title"] if is_folder else "",
            })
    return mapped


def _clean_bookmarks(value: object) -> list[dict]:
    if not isinstance(value, list):
        return []
    result: list[dict] = []
    for item in value:
        if not isinstance(item, dict):
            continue
        kind = item.get("type", "url")
        if kind == "url":
            url = item.get("url", "")
            title = item.get("title", "")
            if _safe_url(url):
                result.append({
                    "type": "url",
                    "url": url.strip(),
                    "title": title if isinstance(title, str) else "",
                })
        elif kind == "folder":
            title = item.get("title", "Folder")
            children = []
            raw_children = item.get("children", [])
            if isinstance(raw_children, list):
                for child in raw_children:
                    if not isinstance(child, dict):
                        continue
                    url = child.get("url", "")
                    child_title = child.get("title", "")
                    if _safe_url(url):
                        children.append({
                            "url": url.strip(),
                            "title": child_title if isinstance(child_title, str) else "",
                        })
            result.append({
                "type": "folder",
                "title": title if isinstance(title, str) and title.strip() else "Folder",
                "children": children,
            })
    return result


def _safe_url(value: object) -> bool:
    if not isinstance(value, str):
        return False
    try:
        return urlsplit(value.strip()).scheme.lower() in _SAFE_URL_SCHEMES
    except ValueError:
        return False


def _merge_history(
    base: object, local: object, remote: object, conflicts: list[int],
) -> list[dict]:
    base_map = _history_map(base)
    local_map = _history_map(local)
    remote_map = _history_map(remote)
    local_floor = _history_floor(local)
    remote_floor = _history_floor(remote)
    selected = []
    for key in set(base_map) | set(local_map) | set(remote_map):
        base_item = base_map.get(key)
        local_item = local_map.get(key)
        remote_item = remote_map.get(key)
        # A visit older than a full window slid out of it; it was not deleted.
        if local_item is None and key[1] <= local_floor:
            chosen = remote_item
        elif remote_item is None and key[1] <= remote_floor:
            chosen = local_item
        elif local_item == remote_item:
            chosen = local_item
        elif local_item == base_item:
            chosen = remote_item
        elif remote_item == base_item:
            chosen = local_item
        else:
            conflicts[0] += 1
            chosen = local_item
        if chosen is not None:
            selected.append(chosen)
    return sorted(
        selected, key=lambda item: item["timestamp"], reverse=True,
    )[:SYNC_WINDOW]


def _history_floor(value: object) -> float:
    """Return the oldest timestamp a full window covers, or 0 if it is not full."""
    if not isinstance(value, list) or len(value) < SYNC_WINDOW:
        return 0.0
    return min(
        _number(item.get("timestamp")) if isinstance(item, dict) else 0.0
        for item in value[:SYNC_WINDOW]
    )


def _history_map(value: object) -> dict[tuple[str, int], dict]:
    result: dict[tuple[str, int], dict] = {}
    if not isinstance(value, list):
        return result
    for item in value[:SYNC_WINDOW]:
        if not isinstance(item, dict) or not _safe_url(item.get("url")):
            continue
        timestamp = _number(item.get("timestamp"))
        if timestamp <= 0:
            continue
        url = item["url"].strip()
        title = item.get("title", "")
        result[(url, int(timestamp))] = {
            "url": url,
            "title": title if isinstance(title, str) else "",
            "timestamp": timestamp,
        }
    return result


def _clean_devices(value: object) -> dict[str, dict]:
    if not isinstance(value, dict):
        return {}
    result = {}
    for key, item in value.items():
        if not isinstance(key, str) or not isinstance(item, dict):
            continue
        name = item.get("name", "ONCA device")
        tabs = []
        raw_tabs = item.get("tabs", [])
        if isinstance(raw_tabs, list):
            for tab in raw_tabs[:200]:
                if not isinstance(tab, dict) or not _safe_url(tab.get("url")):
                    continue
                title = tab.get("title", "")
                tabs.append({
                    "url": tab["url"].strip(),
                    "title": title if isinstance(title, str) else "",
                })
        result[key] = {
            "name": name if isinstance(name, str) else "ONCA device",
            "last_seen": _number(item.get("last_seen")),
            "tabs": tabs,
        }
    return result


def _clean_extensions(value: object) -> dict[str, list[dict]]:
    if not isinstance(value, dict):
        return {}
    result: dict[str, list[dict]] = {}
    for device_id, entries in value.items():
        if not isinstance(device_id, str) or not isinstance(entries, list):
            continue
        cleaned = []
        for item in entries[:250]:
            if not isinstance(item, dict):
                continue
            plugin_id = item.get("id", "")
            name = item.get("name", "")
            version = item.get("version", "")
            enabled = item.get("enabled", False)
            if all(isinstance(v, str) for v in (plugin_id, name, version)) and plugin_id:
                cleaned.append({
                    "id": plugin_id,
                    "name": name,
                    "version": version,
                    "enabled": bool(enabled),
                })
        result[device_id] = cleaned
    return result


def _number(value: object) -> float:
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        return max(0.0, float(value))
    return 0.0


class SyncStateStore:
    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    def load(self) -> dict[str, Any]:
        if not self.path.is_file():
            return {}
        try:
            value = json.loads(self.path.read_text(encoding="utf-8"))
            return value if isinstance(value, dict) else {}
        except (OSError, UnicodeDecodeError, json.JSONDecodeError):
            return {}

    def save(self, value: dict[str, Any]) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, temporary = tempfile.mkstemp(
            prefix=f".{self.path.name}.", dir=str(self.path.parent), text=True,
        )
        try:
            with os.fdopen(fd, "w", encoding="utf-8") as handle:
                json.dump(value, handle, ensure_ascii=False, separators=(",", ":"))
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temporary, self.path)
        except OSError:
            try:
                os.unlink(temporary)
            except OSError:
                pass
            raise

    def forget_section(self, section: str) -> None:
        """Drop one section's merge base, so the next sync combines both sides."""
        state = self.load()
        known = state.get("base_sections")
        if isinstance(known, list) and section in known:
            state["base_sections"] = [name for name in known if name != section]
            self.save(state)

    def device_id(self) -> str:
        state = self.load()
        value = state.get("device_id")
        if isinstance(value, str) and value:
            return value
        value = uuid.uuid4().hex
        state["device_id"] = value
        self.save(state)
        return value


class SyncEngine:
    def __init__(self, state: SyncStateStore, transport: GoogleDriveTransport) -> None:
        self.state = state
        self.transport = transport

    def sync(
        self,
        local_document: dict[str, Any],
        retries: int = 2,
        sections: frozenset[str] = SECTIONS,
    ) -> SyncOutcome:
        """Merge *sections* with the remote file; other sections stay untouched.

        The caller must apply the outcome locally and then call :meth:`commit`.
        """
        device_id = self.state.device_id()
        state = self.state.load()

        for attempt in range(max(0, retries) + 1):
            snapshot = self.transport.load()
            remote = validate_document(snapshot.document if snapshot else None)
            base = self._trusted_base(state, snapshot)
            local = dict(local_document)
            for section in SECTIONS - sections:
                local[section] = base[section] = remote[section]
            merged = merge_documents(base, local, remote, device_id)
            try:
                file_id = self.transport.save(
                    merged.document,
                    snapshot.file_id if snapshot else "",
                    snapshot.etag if snapshot else "",
                )
            except DriveConflictError:
                if attempt >= retries:
                    raise
                continue
            return SyncOutcome(
                merged.document, merged.conflict_count, file_id, time.time(),
                base, sections,
            )
        raise DriveConflictError("Remote sync data kept changing")

    def commit(self, outcome: SyncOutcome) -> None:
        """Remember an outcome as the merge base once it is applied locally.

        Saving it any earlier would make remote additions that never reached
        this device look like local deletions during the next sync.
        """
        state = self.state.load()
        base = empty_document()
        for section in outcome.sections:
            base[section] = outcome.document[section]
        state.update({
            "remote_file_id": outcome.file_id,
            "last_sync_at": outcome.completed_at,
            "base": base,
            "base_sections": sorted(outcome.sections),
        })
        self.state.save(state)

    @staticmethod
    def _trusted_base(
        state: dict[str, Any], snapshot: DriveSnapshot | None,
    ) -> dict[str, Any]:
        """Return the stored base only where it describes this remote file.

        Another account, a recreated file or a section that was switched off has
        no common ancestor, so it starts empty and both sides are combined.
        """
        base = empty_document()
        stored = state.get("base")
        sections = state.get("base_sections")
        if (
            snapshot is None
            or snapshot.file_id != state.get("remote_file_id")
            or not isinstance(stored, dict)
            or not isinstance(sections, list)
        ):
            return base
        stored = validate_document(stored)
        for section in SECTIONS.intersection(sections):
            base[section] = stored[section]
        return base
