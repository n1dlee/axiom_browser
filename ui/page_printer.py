"""Print dialog and the way of a page from the browser to paper or PDF."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path
import re

from PyQt6.QtCore import QLocale, QMarginsF, QObject, QStandardPaths, Qt, QTimer
from PyQt6.QtGui import QPageLayout, QPageSize
from PyQt6.QtPrintSupport import QPrinterInfo
from PyQt6.QtWebEngineWidgets import QWebEngineView
from PyQt6.QtWidgets import QDialog, QFileDialog, QHBoxLayout, QLabel, QVBoxLayout, QWidget

from system.print_job import PrintJob
from ui.controls import SelectBox
from ui.settings_section import action_button

_SAVE_AS_PDF = "Save as PDF"
_MARGIN_MM = 10
_MAX_COPIES = 20
_SLOW_PRINTER_MS = 20_000
_UNSAFE_IN_NAME = re.compile(r'[<>:"/\\|?*\x00-\x1f]+')


class PrintDialog(QDialog):
    def __init__(self, parent: QWidget | None = None) -> None:
        super().__init__(parent)
        self.setWindowTitle("Print page")
        self.setMinimumWidth(400)
        layout = QVBoxLayout(self)
        layout.setContentsMargins(20, 18, 20, 18)
        layout.setSpacing(12)
        # Only names: asking a printer for more can take minutes when it is off.
        self._destination = self._add_choice(
            layout, "Printer", [_SAVE_AS_PDF, *QPrinterInfo.availablePrinterNames()]
        )
        self._destination.setCurrentText(QPrinterInfo.defaultPrinterName() or _SAVE_AS_PDF)
        self._orientation = self._add_choice(layout, "Layout", ["Portrait", "Landscape"])
        self._copies = self._add_choice(
            layout, "Copies", [str(number) for number in range(1, _MAX_COPIES + 1)]
        )
        buttons = QHBoxLayout()
        buttons.setSpacing(8)
        buttons.addStretch(1)
        buttons.addWidget(action_button("Cancel", self.reject))
        self._accept = action_button("Print", self.accept, "primary-btn")
        self._accept.setDefault(True)
        buttons.addWidget(self._accept)
        layout.addSpacing(6)
        layout.addLayout(buttons)
        self._destination.currentTextChanged.connect(self._show_destination)
        self._show_destination()

    @staticmethod
    def _add_choice(layout: QVBoxLayout, label: str, options: list[str]) -> SelectBox:
        row = QHBoxLayout()
        name = QLabel(label)
        name.setObjectName("row-title")
        box = SelectBox(label)
        box.addItems(options)
        row.addWidget(name, 1)
        row.addWidget(box, 2)
        layout.addLayout(row)
        return box

    def _show_destination(self) -> None:
        to_pdf = not self.printer_name()
        self._copies.setEnabled(not to_pdf)
        self._accept.setText("Save…" if to_pdf else "Print")

    def printer_name(self) -> str:
        """The chosen printer, or '' for a PDF file."""
        name = self._destination.currentText()
        return "" if name == _SAVE_AS_PDF else name

    def copies(self) -> int:
        return int(self._copies.currentText())

    def page_layout(self) -> QPageLayout:
        metric = QLocale.system().measurementSystem() == QLocale.MeasurementSystem.MetricSystem
        size = QPageSize.PageSizeId.A4 if metric else QPageSize.PageSizeId.Letter
        landscape = self._orientation.currentText() == "Landscape"
        return QPageLayout(
            QPageSize(size),
            QPageLayout.Orientation.Landscape if landscape else QPageLayout.Orientation.Portrait,
            QMarginsF(_MARGIN_MM, _MARGIN_MM, _MARGIN_MM, _MARGIN_MM),
            QPageLayout.Unit.Millimeter,
        )


class PagePrinter(QObject):
    def __init__(self, notify: Callable[..., None], window: QWidget) -> None:
        super().__init__(window)
        self._window = window
        self._notify = notify
        self._dialog: PrintDialog | None = None

    def print_view(self, view: QWebEngineView) -> None:
        if self._dialog is not None:
            # A page may call window.print() again while the dialog is open.
            return
        dialog = PrintDialog(self._window)
        dialog.setAttribute(Qt.WidgetAttribute.WA_DeleteOnClose)
        dialog.finished.connect(lambda result: self._on_answer(view, dialog, result))
        self._dialog = dialog
        dialog.open()

    def _on_answer(self, view: QWebEngineView, dialog: PrintDialog, result: int) -> None:
        self._dialog = None
        if result != QDialog.DialogCode.Accepted:
            return
        printer = dialog.printer_name()
        if printer:
            self._send(view, printer, dialog.page_layout(), dialog.copies())
        else:
            self._save_pdf(view, dialog.page_layout())

    def _save_pdf(self, view: QWebEngineView, layout: QPageLayout) -> None:
        name = _UNSAFE_IN_NAME.sub(" ", view.title()).strip(" .")[:80] or "page"
        folder = QStandardPaths.writableLocation(QStandardPaths.StandardLocation.DownloadLocation)
        path, _ = QFileDialog.getSaveFileName(
            self._window, "Save as PDF", str(Path(folder) / f"{name}.pdf"), "PDF files (*.pdf)",
        )
        if path:
            view.page().printToPdf(lambda data: self._write_pdf(path, bytes(data)), layout)

    def _write_pdf(self, path: str, data: bytes) -> None:
        if not data:
            self._notify("The page could not be saved as PDF.")
            return
        try:
            Path(path).write_bytes(data)
        except OSError as exc:
            self._notify(f"The PDF could not be saved: {exc.strerror or exc}")
            return
        self._notify(f"Saved {Path(path).name}")

    def _send(
        self, view: QWebEngineView, printer: str, layout: QPageLayout, copies: int
    ) -> None:
        self._notify(f"Sending the page to {printer}…", _SLOW_PRINTER_MS)
        view.page().printToPdf(
            lambda data: self._start_job(bytes(data), printer, layout, copies), layout
        )

    def _start_job(self, data: bytes, printer: str, layout: QPageLayout, copies: int) -> None:
        job = PrintJob(data, printer, layout, copies, self)
        slow = QTimer(job)
        slow.setSingleShot(True)
        slow.timeout.connect(lambda: self._notify(
            f"{printer} does not answer. Check that it is on and connected.", 10_000
        ))

        def finish(error: str) -> None:
            slow.stop()
            self._notify(f"{printer}: {error}" if error else f"Sent to {printer}")
            job.deleteLater()

        job.finished.connect(finish)
        slow.start(_SLOW_PRINTER_MS)
        job.start()
