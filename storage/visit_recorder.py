"""Pair each history visit with the title its page reports later."""

from storage.history_manager import HistoryManager


class VisitRecorder:
    """Record visits per tab.

    A page announces its address before its title, so a visit is stored first and
    named once the title arrives.
    """

    def __init__(self, history: HistoryManager) -> None:
        self._history = history
        self._entry_ids: dict[int, int] = {}
        self._pending_titles: dict[int, str] = {}

    def begin(self, tab_id: int, url: str, title: str = "") -> None:
        self.flush(tab_id)
        self._entry_ids[tab_id] = self._history.add_entry(url, title)

    def set_title(self, tab_id: int, title: str) -> None:
        if tab_id in self._entry_ids:
            self._pending_titles[tab_id] = title

    def flush(self, tab_id: int) -> None:
        title = self._pending_titles.pop(tab_id, "")
        if title:
            self._history.update_title(self._entry_ids[tab_id], title)

    def flush_all(self) -> None:
        for tab_id in tuple(self._pending_titles):
            self.flush(tab_id)

    def end(self, tab_id: int) -> None:
        self.flush(tab_id)
        self._entry_ids.pop(tab_id, None)
