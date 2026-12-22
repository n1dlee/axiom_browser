import sys
from pathlib import Path

from PyQt6.QtGui import QFont, QIcon
from PyQt6.QtWidgets import QApplication
from PyQt6.QtCore import Qt

from system.brand import APP_ID, BRAND_NAME, PUBLISHER_NAME
from ui.main_window import AxiomMainWindow

# Resolved relative to this file so it works from any working directory.
_ICON_PATH = Path(__file__).parent / "assets" / "onca.png"


def _set_windows_app_id() -> None:
    """Tell Windows this is a standalone app, not python.exe.

    Without this call the taskbar groups ONCA under the Python launcher icon
    and shows no custom icon. SetCurrentProcessExplicitAppUserModelID() pins
    the taskbar entry to our own AppID so Windows uses our icon.
    """
    try:
        import ctypes
        ctypes.windll.shell32.SetCurrentProcessExplicitAppUserModelID(
            APP_ID
        )
    except (AttributeError, OSError):
        pass   # Non-Windows or older shell32 — silently skip.


def main() -> None:
    _set_windows_app_id()

    QApplication.setHighDpiScaleFactorRoundingPolicy(
        Qt.HighDpiScaleFactorRoundingPolicy.PassThrough
    )
    app = QApplication(sys.argv)
    app.setApplicationName(BRAND_NAME)
    app.setOrganizationName(PUBLISHER_NAME)
    app.setApplicationDisplayName(BRAND_NAME)
    app.setFont(QFont("Segoe UI", 10))

    if _ICON_PATH.exists():
        app.setWindowIcon(QIcon(str(_ICON_PATH)))

    window = AxiomMainWindow()
    _ = window  # keep reference alive

    sys.exit(app.exec())


if __name__ == "__main__":
    main()
