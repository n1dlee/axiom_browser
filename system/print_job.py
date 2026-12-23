"""Sends a finished PDF to a printer without holding up the browser.

Windows can keep any call about an offline network printer waiting for minutes,
so everything that touches the printer happens on a worker thread.
"""

from __future__ import annotations

import threading

from PyQt6.QtCore import QBuffer, QByteArray, QIODevice, QObject, Qt, pyqtSignal
from PyQt6.QtGui import QImage, QPageLayout, QPainter, QPdfWriter
from PyQt6.QtPdf import QPdfDocument
from PyQt6.QtPrintSupport import QPrinter, QPrinterInfo

_MAX_DPI = 300


class PrintJob(QObject):
    finished = pyqtSignal(str)  # error text, or '' once the printer has the pages

    def __init__(
        self, pdf: bytes, printer_name: str, layout: QPageLayout, copies: int = 1,
        parent: QObject | None = None,
    ) -> None:
        super().__init__(parent)
        self._pdf = pdf
        self._printer_name = printer_name
        self._layout = layout
        self._copies = copies

    def start(self) -> None:
        threading.Thread(target=self._run, daemon=True).start()

    def _run(self) -> None:
        printer = QPrinter(
            QPrinterInfo.printerInfo(self._printer_name), QPrinter.PrinterMode.HighResolution
        )
        error = "Windows does not know this printer any more."
        if printer.isValid():
            printer.setPageLayout(self._layout)
            printer.setFullPage(True)
            printer.setDocName("ONCA page")
            error = send_pages(self._pdf, printer, self._copies)
        try:
            self.finished.emit(error)
        except RuntimeError:
            # The browser was closed while the printer was answering.
            return


def send_pages(pdf: bytes, printer: QPrinter | QPdfWriter, copies: int = 1) -> str:
    """Draw every page of ``pdf``; returns the reason when that fails."""
    source = QBuffer()
    source.setData(QByteArray(pdf))
    source.open(QIODevice.OpenModeFlag.ReadOnly)
    document = QPdfDocument(None)
    document.load(source)
    if document.pageCount() < 1:
        return "The page could not be prepared for printing."
    painter = QPainter()
    if not painter.begin(printer):
        return "The printer did not accept the job."
    first = True
    for _copy in range(copies):
        for number in range(document.pageCount()):
            if not first:
                printer.newPage()
            first = False
            area = painter.viewport()
            scale = min(1.0, _MAX_DPI / printer.resolution())
            page = document.render(number, area.size() * scale)
            # Printer drivers handle transparency badly, so put it on white.
            sheet = QImage(page.size(), QImage.Format.Format_RGB32)
            sheet.fill(Qt.GlobalColor.white)
            flatten = QPainter(sheet)
            flatten.drawImage(0, 0, page)
            flatten.end()
            painter.drawImage(area, sheet)
    return "" if painter.end() else "The printer did not finish the job."
