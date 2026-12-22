"""
Bookmarks storage — supports root-level bookmarks and one-level folders.

JSON format (v2)
----------------
[
  {"type": "url",    "url": "...", "title": "...", "favicon_b64": ""},
  {"type": "folder", "title": "Work", "children": [
      {"url": "...", "title": "...", "favicon_b64": ""},
      ...
  ]}
]

Backward-compat: items without a "type" key are treated as "url".
"""

import json
import logging
import os
import base64
import binascii
import shutil
import time
from dataclasses import dataclass, asdict, field
from html import escape as html_escape
from html.parser import HTMLParser
from pathlib import Path
from typing import Union
from urllib.parse import urlsplit

_log = logging.getLogger(__name__)
_ALLOWED_BOOKMARK_SCHEMES = frozenset({"http", "https", "ftp", "file"})
_MAX_FAVICON_BYTES = 512 * 1024


def _is_safe_bookmark_url(url: str) -> bool:
    """Return whether *url* is safe to expose as a clickable browser link."""
    if not isinstance(url, str):
        return False
    try:
        return urlsplit(url.strip()).scheme.lower() in _ALLOWED_BOOKMARK_SCHEMES
    except (TypeError, ValueError):
        return False


def _text(value: object, default: str = "") -> str:
    """Return user-facing text only when the persisted value is a string."""
    return value if isinstance(value, str) else default


def _favicon_from_data_uri(value: object) -> str:
    """Extract a bounded base64 payload from an imported ICON data URI."""
    if not isinstance(value, str) or not value.lower().startswith("data:image/"):
        return ""
    marker = ";base64,"
    if marker not in value.lower():
        return ""
    payload = value.split(",", 1)[1].strip()
    try:
        raw = base64.b64decode(payload, validate=True)
    except (binascii.Error, ValueError):
        return ""
    return payload if 0 < len(raw) <= _MAX_FAVICON_BYTES else ""


def _children(node: dict) -> list[dict]:
    """Return only dictionary children from an untrusted bookmarks node."""
    value = node.get("children", [])
    if not isinstance(value, list):
        return []
    return [child for child in value if isinstance(child, dict)]


def _bookmarks_path() -> str:
    if os.name == "nt":
        base = os.environ.get("APPDATA", os.path.expanduser("~"))
    else:
        base = os.path.join(os.path.expanduser("~"), ".config")
    data_dir = os.path.join(base, "Axiom")
    os.makedirs(data_dir, exist_ok=True)
    return os.path.join(data_dir, "bookmarks.json")


def _chrome_bookmarks_path() -> str:
    if os.name == "nt":
        local = os.environ.get("LOCALAPPDATA", os.path.expanduser("~"))
        return os.path.join(local, "Google", "Chrome", "User Data", "Default", "Bookmarks")
    if hasattr(os, "uname") and os.uname().sysname == "Darwin":
        return os.path.expanduser(
            "~/Library/Application Support/Google/Chrome/Default/Bookmarks"
        )
    return os.path.expanduser("~/.config/google-chrome/Default/Bookmarks")


# ---------------------------------------------------------------------------
# Data model
# ---------------------------------------------------------------------------

@dataclass
class Bookmark:
    url: str
    title: str
    favicon_b64: str = field(default="")


@dataclass
class BookmarkFolder:
    title: str
    children: list[Bookmark] = field(default_factory=list)


# Top-level item is either a Bookmark or a BookmarkFolder.
BookmarkItem = Union[Bookmark, BookmarkFolder]


# ---------------------------------------------------------------------------
# Serialisation helpers
# ---------------------------------------------------------------------------

def _item_to_dict(item: BookmarkItem) -> dict:
    if isinstance(item, BookmarkFolder):
        return {
            "type": "folder",
            "title": item.title,
            "children": [asdict(c) for c in item.children],
        }
    return {"type": "url", **asdict(item)}


def _item_from_dict(d: dict) -> BookmarkItem:
    kind = d.get("type", "url")
    if kind == "folder":
        children = [
            Bookmark(
                url=_text(c.get("url")).strip(),
                title=_text(c.get("title")),
                favicon_b64=_text(c.get("favicon_b64")),
            )
            for c in _children(d)
            if _is_safe_bookmark_url(c.get("url", ""))
        ]
        return BookmarkFolder(title=_text(d.get("title"), "Folder"), children=children)
    return Bookmark(
        url=_text(d.get("url")).strip(),
        title=_text(d.get("title")),
        favicon_b64=_text(d.get("favicon_b64")),
    )


# ---------------------------------------------------------------------------
# Chrome JSON parser
# ---------------------------------------------------------------------------

def _extract_chrome_folder(node: dict) -> BookmarkFolder | None:
    """Return a BookmarkFolder for a Chrome folder node, or None for a URL node."""
    if node.get("type") == "folder":
        children: list[Bookmark] = []
        for child in _children(node):
            if child.get("type") == "url":
                url = _text(child.get("url")).strip()
                if _is_safe_bookmark_url(url):
                    children.append(
                        Bookmark(url=url, title=_text(child.get("name"), url))
                    )
            # Folders hold one level here, so deeper ones flatten into this one.
            elif (nested := _extract_chrome_folder(child)) is not None:
                children.extend(nested.children)
        if children:
            return BookmarkFolder(
                title=_text(node.get("name"), "Folder"), children=children
            )
    return None


def _extract_chrome_root_urls(node: dict) -> list[Bookmark]:
    """Return top-level URL bookmarks in a Chrome root (bookmark_bar / other)."""
    results: list[Bookmark] = []
    for child in _children(node):
        if child.get("type") == "url":
            url = _text(child.get("url")).strip()
            if _is_safe_bookmark_url(url):
                results.append(
                    Bookmark(url=url, title=_text(child.get("name"), url))
                )
    return results


def _extract_chrome_root_folders(node: dict) -> list[BookmarkFolder]:
    """Return folder nodes directly inside a Chrome root."""
    results: list[BookmarkFolder] = []
    for child in _children(node):
        if child.get("type") == "folder":
            folder = _extract_chrome_folder(child)
            if folder:
                results.append(folder)
    return results


# ---------------------------------------------------------------------------
# Netscape HTML parser
# ---------------------------------------------------------------------------

class _NetscapeParser(HTMLParser):
    """Parses Netscape Bookmark File Format (Chrome/Firefox HTML export).

    Handles both top-level <A> tags and <A> tags nested inside <DL> sections
    introduced by <H3> folder headings.
    """

    def __init__(self):
        super().__init__()
        self._items: list[BookmarkItem] = []
        self._current_folder: BookmarkFolder | None = None
        self._enclosing_folders: list[BookmarkFolder | None] = []
        self._announced_folder: BookmarkFolder | None = None
        self._in_h3 = False
        self._in_a = False
        self._current_url = ""
        self._current_title = ""
        self._current_favicon = ""

    def handle_starttag(self, tag: str, attrs):
        tag = tag.lower()
        if tag == "h3":
            self._announced_folder = BookmarkFolder(title="")
            self._items.append(self._announced_folder)
            self._in_h3 = True
        elif tag == "dl":
            self._enclosing_folders.append(self._current_folder)
            if self._announced_folder is not None:
                self._current_folder = self._announced_folder
                self._announced_folder = None
        elif tag == "a":
            attr_dict = dict(attrs)
            self._current_url = (attr_dict.get("href") or "").strip()
            self._in_a = bool(self._current_url)
            self._current_title = ""
            self._current_favicon = _favicon_from_data_uri(attr_dict.get("icon", ""))

    def handle_endtag(self, tag: str):
        tag = tag.lower()
        if tag == "h3":
            self._in_h3 = False
        elif tag == "dl":
            if self._enclosing_folders:
                self._current_folder = self._enclosing_folders.pop()
        elif tag == "a" and self._in_a:
            url   = self._current_url
            title = self._current_title.strip() or url
            if _is_safe_bookmark_url(url):
                bm = Bookmark(url=url, title=title, favicon_b64=self._current_favicon)
                if self._current_folder is not None:
                    self._current_folder.children.append(bm)
                else:
                    self._items.append(bm)
            self._in_a = False
            self._current_url = ""
            self._current_favicon = ""

    def handle_data(self, data: str):
        if self._in_a:
            self._current_title += data
        elif self._in_h3 and self._announced_folder is not None:
            self._announced_folder.title += data

    @property
    def items(self) -> list[BookmarkItem]:
        """Imported items in document order, without folders that hold no links."""
        result: list[BookmarkItem] = []
        for item in self._items:
            if isinstance(item, BookmarkFolder):
                if not item.children:
                    continue
                item.title = item.title.strip() or "Folder"
            result.append(item)
        return result


# ---------------------------------------------------------------------------
# BookmarksManager
# ---------------------------------------------------------------------------

class BookmarksManager:
    def __init__(self, path: str | None = None) -> None:
        self._path = path or _bookmarks_path()
        self._items: list[BookmarkItem] = []
        self._original_unreadable = False

    # ── Persistence ───────────────────────────────────────────────────

    @property
    def original_unreadable(self) -> bool:
        """Whether the list may lack bookmarks because its file was damaged."""
        return self._original_unreadable

    def load(self) -> None:
        self._original_unreadable = False
        try:
            self._items = self._read(self._path)
        except FileNotFoundError:
            self._items = []
        except (OSError, ValueError) as exc:
            _log.error("Bookmarks file is unreadable, trying the backup: %s", exc)
            self._original_unreadable = True
            self._items = self._read_backup()

    @staticmethod
    def _read(path: str) -> list[BookmarkItem]:
        with open(path, "r", encoding="utf-8") as f:
            raw = json.load(f)
        if not isinstance(raw, list):
            raise ValueError("bookmarks root must be a JSON array")
        items: list[BookmarkItem] = []
        for data in raw:
            if not isinstance(data, dict):
                continue
            item = _item_from_dict(data)
            if isinstance(item, Bookmark) and not _is_safe_bookmark_url(item.url):
                continue
            items.append(item)
        return items

    def _read_backup(self) -> list[BookmarkItem]:
        try:
            return self._read(self._path + ".bak")
        except (OSError, ValueError) as exc:
            _log.error("No usable bookmarks backup: %s", exc)
            return []

    def save(self) -> None:
        try:
            parent = os.path.dirname(self._path)
            if parent:
                os.makedirs(parent, exist_ok=True)
            tmp_path = self._path + ".tmp"
            with open(tmp_path, "w", encoding="utf-8") as f:
                json.dump([_item_to_dict(i) for i in self._items], f, indent=2)
            self._keep_previous_file()
            os.replace(tmp_path, self._path)
        except OSError as exc:
            _log.error("Failed to save bookmarks: %s", exc)

    def _keep_previous_file(self) -> None:
        """Back up a good file; set a damaged one aside for manual recovery."""
        if not os.path.exists(self._path):
            return
        if self._original_unreadable:
            stamp = time.strftime("%Y%m%d-%H%M%S")
            os.replace(self._path, f"{self._path}.damaged-{stamp}")
            self._original_unreadable = False
        else:
            shutil.copy2(self._path, self._path + ".bak")

    # ── Root-level queries ────────────────────────────────────────────

    def get_all(self) -> list[BookmarkItem]:
        """All top-level items (bookmarks and folders)."""
        return list(self._items)

    def get_flat(self) -> list[Bookmark]:
        """All URL bookmarks, folders flattened."""
        out: list[Bookmark] = []
        for item in self._items:
            if isinstance(item, Bookmark):
                out.append(item)
            else:
                out.extend(item.children)
        return out

    def contains(self, url: str) -> bool:
        for item in self._items:
            if isinstance(item, Bookmark) and item.url == url:
                return True
            if isinstance(item, BookmarkFolder):
                if any(c.url == url for c in item.children):
                    return True
        return False

    # ── Bookmark CRUD ─────────────────────────────────────────────────

    def add(self, url: str, title: str, favicon_b64: str = "",
            folder_title: str = "") -> None:
        """Add or update a URL bookmark, optionally inside a named folder."""
        url = url.strip()
        if not _is_safe_bookmark_url(url):
            _log.warning("Refusing unsafe bookmark URL: %r", url)
            return
        if folder_title:
            folder = self._find_folder(folder_title)
            if folder is None:
                folder = BookmarkFolder(title=folder_title)
                self._items.append(folder)
            for bm in folder.children:
                if bm.url == url:
                    bm.title = title
                    if favicon_b64:
                        bm.favicon_b64 = favicon_b64
                    self.save()
                    return
            folder.children.append(Bookmark(url=url, title=title, favicon_b64=favicon_b64))
        else:
            for item in self._items:
                if isinstance(item, Bookmark) and item.url == url:
                    item.title = title
                    if favicon_b64:
                        item.favicon_b64 = favicon_b64
                    self.save()
                    return
            self._items.append(Bookmark(url=url, title=title, favicon_b64=favicon_b64))
        self.save()

    def update_favicon(self, url: str, favicon_b64: str) -> bool:
        """Persist an icon for an existing bookmark without changing its title."""
        if not favicon_b64:
            return False
        for bookmark in self.get_flat():
            if bookmark.url == url:
                if bookmark.favicon_b64 == favicon_b64:
                    return False
                bookmark.favicon_b64 = favicon_b64
                self.save()
                return True
        return False

    def remove(self, url: str) -> None:
        """Remove a URL bookmark from root or any folder."""
        self._items = [
            i for i in self._items
            if not (isinstance(i, Bookmark) and i.url == url)
        ]
        for item in self._items:
            if isinstance(item, BookmarkFolder):
                item.children = [c for c in item.children if c.url != url]
        self.save()

    # ── Folder CRUD ───────────────────────────────────────────────────

    def add_folder(self, title: str) -> BookmarkFolder:
        """Create and return a new empty folder (no-op if already exists)."""
        existing = self._find_folder(title)
        if existing:
            return existing
        folder = BookmarkFolder(title=title)
        self._items.append(folder)
        self.save()
        return folder

    def remove_folder(self, title: str) -> None:
        """Delete a folder and all its contents."""
        self._items = [
            i for i in self._items
            if not (isinstance(i, BookmarkFolder) and i.title == title)
        ]
        self.save()

    def rename_folder(self, old_title: str, new_title: str) -> bool:
        """Rename a folder. Returns True on success."""
        folder = self._find_folder(old_title)
        if folder is None:
            return False
        folder.title = new_title
        self.save()
        return True

    def get_folder(self, title: str) -> BookmarkFolder | None:
        return self._find_folder(title)

    def get_folder_names(self) -> list[str]:
        return [i.title for i in self._items if isinstance(i, BookmarkFolder)]

    # ── Import / Export ───────────────────────────────────────────────

    def import_from_chrome(self) -> list[BookmarkItem]:
        """Import Chrome bookmarks preserving folder structure.

        Returns the list of newly-added items (skips duplicates).
        """
        return self.import_from_chrome_path(_chrome_bookmarks_path())

    def import_from_chrome_path(self, chrome_path: str) -> list[BookmarkItem]:
        """Import bookmarks from one explicitly selected Chrome profile."""
        if not os.path.exists(chrome_path):
            raise FileNotFoundError(
                f"Chrome Bookmarks file not found:\n{chrome_path}\n\n"
                "Make sure Google Chrome is installed and opened at least once."
            )

        with open(chrome_path, "r", encoding="utf-8") as f:
            data = json.load(f)

        roots = data.get("roots")
        if not isinstance(roots, dict):
            raise ValueError("Unexpected Chrome Bookmarks format.")

        added: list[BookmarkItem] = []
        existing_urls = self._all_urls()
        existing_folders = {i.title for i in self._items if isinstance(i, BookmarkFolder)}

        for root_key in ("bookmark_bar", "other", "synced"):
            root_node = roots.get(root_key, {})

            # Top-level URL bookmarks
            for bm in _extract_chrome_root_urls(root_node):
                if bm.url not in existing_urls:
                    self._items.append(bm)
                    existing_urls.add(bm.url)
                    added.append(bm)

            # Folders
            for folder in _extract_chrome_root_folders(root_node):
                if folder.title not in existing_folders:
                    self._items.append(folder)
                    existing_folders.add(folder.title)
                    added.append(folder)
                else:
                    # Merge new URLs into existing folder
                    target = self._find_folder(folder.title)
                    if target:
                        for child in folder.children:
                            if child.url not in existing_urls:
                                target.children.append(child)
                                existing_urls.add(child.url)
                                added.append(child)

        if added:
            self.save()
        _log.info("Chrome import: %d new items added.", len(added))
        return added

    def export_sync_data(self) -> list[dict]:
        """Return bounded bookmark metadata without large device-local favicons."""
        payload: list[dict] = []
        for item in self._items:
            if isinstance(item, Bookmark):
                payload.append({
                    "type": "url", "url": item.url, "title": item.title,
                })
            else:
                payload.append({
                    "type": "folder",
                    "title": item.title,
                    "children": [
                        {"url": child.url, "title": child.title}
                        for child in item.children
                    ],
                })
        return payload

    def replace_from_sync_data(self, value: object) -> int:
        """Apply a validated sync list while retaining locally cached favicons."""
        if not isinstance(value, list):
            return 0
        icon_by_url = {
            bookmark.url: bookmark.favicon_b64
            for bookmark in self.get_flat()
            if bookmark.favicon_b64
        }
        items: list[BookmarkItem] = []
        seen: set[str] = set()
        for raw in value:
            if not isinstance(raw, dict):
                continue
            item = _item_from_dict(raw)
            if isinstance(item, Bookmark):
                if not _is_safe_bookmark_url(item.url) or item.url in seen:
                    continue
                item.favicon_b64 = icon_by_url.get(item.url, "")
                seen.add(item.url)
                items.append(item)
                continue
            children = []
            for child in item.children:
                if child.url in seen:
                    continue
                child.favicon_b64 = icon_by_url.get(child.url, "")
                seen.add(child.url)
                children.append(child)
            item.children = children
            items.append(item)
        # Compare a favicon-free representation to avoid writing on every sync.
        incoming = []
        for item in items:
            if isinstance(item, Bookmark):
                incoming.append({"type": "url", "url": item.url, "title": item.title})
            else:
                incoming.append({
                    "type": "folder", "title": item.title,
                    "children": [
                        {"url": child.url, "title": child.title}
                        for child in item.children
                    ],
                })
        changed = self.export_sync_data() != incoming
        if changed:
            self._items = items
            self.save()
        return max(1, len(seen)) if changed else 0

    def import_from_html(self, html_path: str) -> list[BookmarkItem]:
        """Parse a Netscape Bookmark HTML file.

        Returns newly-added items (skips duplicates).
        """
        with open(html_path, "r", encoding="utf-8", errors="replace") as f:
            html = f.read()

        parser = _NetscapeParser()
        parser.feed(html)

        added: list[BookmarkItem] = []
        existing_urls = self._all_urls()
        existing_folders = {i.title for i in self._items if isinstance(i, BookmarkFolder)}

        for item in parser.items:
            if isinstance(item, Bookmark):
                if item.url not in existing_urls:
                    self._items.append(item)
                    existing_urls.add(item.url)
                    added.append(item)
            elif isinstance(item, BookmarkFolder):
                new_children: list[Bookmark] = []
                for child in item.children:
                    if child.url not in existing_urls:
                        new_children.append(child)
                        existing_urls.add(child.url)
                if item.title not in existing_folders:
                    folder = BookmarkFolder(title=item.title, children=new_children)
                    self._items.append(folder)
                    existing_folders.add(item.title)
                    added.append(folder)
                else:
                    target = self._find_folder(item.title)
                    if target:
                        target.children.extend(new_children)
                        added.extend(new_children)

        if added:
            self.save()
        _log.info("HTML import: %d new items added.", len(added))
        return added

    def export_to_html(self, html_path: str) -> int:
        """Export as Netscape Bookmark HTML (readable by all browsers)."""
        lines = [
            "<!DOCTYPE NETSCAPE-Bookmark-file-1>",
            "<!-- This is an automatically generated file. DO NOT EDIT! -->",
            '<META HTTP-EQUIV="Content-Type" CONTENT="text/html; charset=UTF-8">',
            "<TITLE>Bookmarks</TITLE>",
            "<H1>Bookmarks</H1>",
            "<DL><p>",
        ]
        count = 0
        for item in self._items:
            if isinstance(item, Bookmark):
                lines.append(self._bm_to_html(item, indent=4))
                count += 1
            elif isinstance(item, BookmarkFolder):
                folder_title = item.title.replace("&", "&amp;").replace("<", "&lt;")
                lines.append(f"    <DT><H3>{folder_title}</H3>")
                lines.append("    <DL><p>")
                for child in item.children:
                    lines.append(self._bm_to_html(child, indent=8))
                    count += 1
                lines.append("    </DL><p>")
        lines.append("</DL><p>")

        with open(html_path, "w", encoding="utf-8") as f:
            f.write("\n".join(lines))

        _log.info("Exported %d bookmarks to %s", count, html_path)
        return count

    # ── Internal ──────────────────────────────────────────────────────

    def _find_folder(self, title: str) -> BookmarkFolder | None:
        for item in self._items:
            if isinstance(item, BookmarkFolder) and item.title == title:
                return item
        return None

    def _all_urls(self) -> set[str]:
        urls: set[str] = set()
        for item in self._items:
            if isinstance(item, Bookmark):
                urls.add(item.url)
            elif isinstance(item, BookmarkFolder):
                urls.update(c.url for c in item.children)
        return urls

    @staticmethod
    def _bm_to_html(bm: Bookmark, indent: int = 4) -> str:
        title = html_escape(bm.title, quote=True)
        url = html_escape(bm.url, quote=True)
        return " " * indent + f'<DT><A HREF="{url}">{title}</A>'
