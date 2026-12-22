"""ONCA History page — a full browser tab at axiom://history."""

from __future__ import annotations

from datetime import datetime
from itertools import groupby
from typing import Optional
from urllib.parse import urlsplit

from PyQt6.QtCore import QObject, Qt, QTimer, pyqtSignal
from PyQt6.QtWidgets import QLabel, QPushButton

from storage.history_manager import HistoryEntry, HistoryManager
from ui.controls import ShellMenu, TextIconButton, confirm
from ui.rows import LinkRow
from ui.library_page import LibraryPage, leading_icon

# Enough for a fast first paint; search reaches the older entries.
_RECENT_LIMIT = 100
_SEARCH_DELAY_MS = 250


def host_of(url: str) -> str:
    """Return the lower-case host of a URL, or '' when it has none."""
    try:
        return (urlsplit(url).hostname or "").lower()
    except ValueError:
        return ""


def _date_heading(timestamp: float) -> str:
    day = datetime.fromtimestamp(timestamp).date()
    age = (datetime.now().date() - day).days
    if age <= 0:
        return "Today"
    if age == 1:
        return "Yesterday"
    return day.strftime("%A" if age < 7 else "%d %B %Y")


class AxiomHistoryPage(LibraryPage):
    navigate_requested = pyqtSignal(str)

    def __init__(self, history_mgr: HistoryManager, parent: Optional[QObject] = None) -> None:
        super().__init__("History", parent)
        self._history = history_mgr
        self._domain_filter = ""

        self._domain_chip = QPushButton()
        self._domain_chip.setObjectName("domain-chip")
        self._domain_chip.setToolTip("Show every site again")
        self._domain_chip.setCursor(Qt.CursorShape.PointingHandCursor)
        self._domain_chip.clicked.connect(self._clear_domain_filter)
        self._domain_chip.hide()
        self.add_header_widget(self._domain_chip)
        self._search = self.add_search("Search history")
        clear = TextIconButton("trash", "Clear all", "danger-btn", role="danger")
        clear.clicked.connect(self._on_clear)
        self.add_header_widget(clear)

        # Wait for a pause in typing so the list is not rebuilt per keystroke.
        self._search_timer = QTimer(self)
        self._search_timer.setSingleShot(True)
        self._search_timer.setInterval(_SEARCH_DELAY_MS)
        self._search_timer.timeout.connect(self.refresh)
        self._search.textChanged.connect(lambda _text: self._search_timer.start())

    def refresh(self) -> None:
        entries = self._load_entries(self._search.text().strip())
        groups = [
            (heading, [self._row(entry) for entry in items])
            for heading, items in groupby(entries, lambda e: _date_heading(e.timestamp))
        ]
        filtered = bool(self._search.text().strip() or self._domain_filter)
        self.show_groups(groups, "No matching pages." if filtered else "No history yet.")

    def _load_entries(self, query: str) -> list[HistoryEntry]:
        if query:
            entries = self._history.search(query)
        else:
            entries = self._history.get_recent(limit=_RECENT_LIMIT)
        if self._domain_filter:
            entries = [e for e in entries if self._domain_filter in host_of(e.url)]
        return entries

    def _row(self, entry: HistoryEntry) -> LinkRow:
        row = LinkRow(
            entry.title or entry.url, host_of(entry.url) or entry.url,
            leading_icon("globe", self._theme_name),
        )
        row.setToolTip(entry.url)
        time_label = QLabel(datetime.fromtimestamp(entry.timestamp).strftime("%H:%M"))
        time_label.setObjectName("row-value")
        row.add_control(time_label)
        row.add_control(leading_icon("open", self._theme_name))
        row.activated.connect(lambda: self.navigate_requested.emit(entry.url))
        row.setContextMenuPolicy(Qt.ContextMenuPolicy.CustomContextMenu)
        row.customContextMenuRequested.connect(
            lambda pos: self._show_menu(entry, row.mapToGlobal(pos))
        )
        return row

    def _show_menu(self, entry: HistoryEntry, position) -> None:
        domain = host_of(entry.url)
        menu = ShellMenu(self)
        actions = {
            menu.addAction("Open"): lambda: self.navigate_requested.emit(entry.url),
        }
        menu.addSeparator()
        actions[menu.addAction("Delete this entry")] = lambda: self._delete_entry(entry.id)
        if domain:
            actions[menu.addAction(f"Delete all from {domain}")] = (
                lambda: self._delete_domain(domain)
            )
            actions[menu.addAction(f"Show only {domain}")] = (
                lambda: self._filter_domain(domain)
            )
        chosen = menu.exec(position)
        if chosen is not None:
            actions[chosen]()

    def _on_clear(self) -> None:
        if not confirm(self, "Clear history?", "Every visited page will be removed from ONCA."):
            return
        self._history.clear()
        self._clear_domain_filter()

    def _delete_entry(self, entry_id: int) -> None:
        self._history.delete_entry(entry_id)
        self.refresh()

    def _delete_domain(self, domain: str) -> None:
        self._history.delete_by_domain(domain)
        if self._domain_filter == domain:
            self._clear_domain_filter()
        else:
            self.refresh()

    def _filter_domain(self, domain: str) -> None:
        self._domain_filter = domain
        self._domain_chip.setText(f"Only {domain}")
        self._domain_chip.show()
        self.refresh()

    def _clear_domain_filter(self) -> None:
        self._domain_filter = ""
        self._domain_chip.hide()
        self.refresh()
