"""ONCA Bookmarks page — a full browser tab at axiom://bookmarks."""

from __future__ import annotations

from typing import Optional

from PyQt6.QtCore import QObject, pyqtSignal

from storage.bookmarks_manager import Bookmark, BookmarkFolder, BookmarksManager
from ui.controls import IconButton, TextIconButton
from ui.rows import LinkRow
from ui.library_page import LibraryPage, leading_icon


class AxiomBookmarksPage(LibraryPage):
    navigate_requested = pyqtSignal(str)
    bookmark_removed = pyqtSignal(str)
    transfer_requested = pyqtSignal()

    def __init__(self, bookmarks: BookmarksManager, parent: Optional[QObject] = None) -> None:
        super().__init__("Bookmarks", parent)
        self._bookmarks = bookmarks
        self._search = self.add_search("Search bookmarks")
        self._search.textChanged.connect(lambda _text: self.refresh())
        transfer = TextIconButton("folder", "Import and export")
        transfer.clicked.connect(self.transfer_requested)
        self.add_header_widget(transfer)

    def refresh(self) -> None:
        query = self._search.text().strip().casefold()
        loose: list[Bookmark] = []
        folders: list[tuple[str, list[Bookmark]]] = []
        for item in self._bookmarks.get_all():
            if isinstance(item, BookmarkFolder):
                folders.append((item.title, item.children))
            else:
                loose.append(item)
        groups = [
            (title, [self._row(mark) for mark in marks if self._matches(mark, title, query)])
            for title, marks in [("", loose), *folders]
        ]
        self.show_groups(
            groups,
            "No matching bookmarks." if query else "Save a page with Ctrl+D to see it here.",
        )

    @staticmethod
    def _matches(bookmark: Bookmark, folder: str, query: str) -> bool:
        return query in f"{bookmark.title}\n{bookmark.url}\n{folder}".casefold()

    def _row(self, bookmark: Bookmark) -> LinkRow:
        title = bookmark.title or bookmark.url
        row = LinkRow(
            title, bookmark.url,
            leading_icon("bookmark", self._theme_name, bookmark.favicon_b64),
        )
        remove = IconButton("trash", f"Remove {title}", theme_name=self._theme_name)
        remove.clicked.connect(lambda: self.bookmark_removed.emit(bookmark.url))
        row.add_control(remove)
        row.add_control(leading_icon("open", self._theme_name))
        row.activated.connect(lambda: self.navigate_requested.emit(bookmark.url))
        return row
