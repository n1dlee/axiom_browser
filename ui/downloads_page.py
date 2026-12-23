"""ONCA Downloads page — a full browser tab at axiom://downloads."""

from __future__ import annotations

import os
from datetime import datetime
from typing import Optional

from PyQt6.QtCore import QObject

from storage.downloads_manager import DownloadEntry, DownloadsManager, DownloadStatus
from system.file_opener import open_file, show_in_folder
from ui.controls import IconButton, TextIconButton
from ui.rows import LinkRow
from ui.download_bar import format_bytes
from ui.library_page import LibraryPage, leading_icon

_STATUS = {
    DownloadStatus.COMPLETED: ("Completed", "success"),
    DownloadStatus.IN_PROGRESS: ("In progress", "accent"),
    DownloadStatus.PENDING: ("Pending", "text_muted"),
    DownloadStatus.FAILED: ("Failed", "danger"),
    DownloadStatus.CANCELLED: ("Cancelled", "text_muted"),
}


class AxiomDownloadsPage(LibraryPage):
    def __init__(self, downloads_mgr: DownloadsManager, parent: Optional[QObject] = None) -> None:
        super().__init__("Downloads", parent)
        self._downloads = downloads_mgr
        clear = TextIconButton("trash", "Clear list", "danger-btn", role="danger")
        clear.setToolTip("Forget these downloads; the files stay on this computer")
        clear.clicked.connect(self._on_clear)
        self.add_header_widget(clear)

    def refresh(self) -> None:
        rows = [self._row(entry) for entry in self._downloads.get_all()]
        self.show_groups([("", rows)], "No downloads yet.")

    def _row(self, entry: DownloadEntry) -> LinkRow:
        status, role = _STATUS[entry.status]
        details = [status, datetime.fromtimestamp(entry.timestamp).strftime("%d %b %Y, %H:%M")]
        if entry.size_bytes > 0:
            details.insert(1, format_bytes(entry.size_bytes))
        row = LinkRow(
            entry.filename, "  ·  ".join(details),
            leading_icon("download", self._theme_name, role=role),
        )
        row.setToolTip(entry.source_url)
        folder = IconButton("folder", "Show in folder", theme_name=self._theme_name)
        folder.setEnabled(os.path.isdir(os.path.dirname(entry.save_path)))
        folder.clicked.connect(lambda: show_in_folder(entry.save_path))
        row.add_control(folder)
        finished = entry.status == DownloadStatus.COMPLETED and os.path.exists(entry.save_path)
        row.activated.connect(
            lambda: open_file(entry.save_path) if finished else show_in_folder(entry.save_path)
        )
        return row

    def _on_clear(self) -> None:
        self._downloads.clear()
        self.refresh()
