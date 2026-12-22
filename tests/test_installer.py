"""Run the generated uninstaller against a throwaway installation."""

import importlib.util
from pathlib import Path
import subprocess
import sys
import time

import pytest

INSTALLER = Path(__file__).resolve().parents[1] / "tools" / "install.py"


@pytest.mark.skipif(sys.platform != "win32", reason="the installer is Windows-only")
def test_uninstaller_removes_its_own_folder_and_shortcuts(tmp_path) -> None:
    spec = importlib.util.spec_from_file_location("onca_installer", INSTALLER)
    installer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(installer)
    installer.INSTALL_DIR = tmp_path / "Мои программы" / "ONCA"
    installer.START_MENU = tmp_path / "menu"
    installer.DESKTOP = tmp_path / "desktop"
    installer.UNINSTALL_KEY = r"Software\OncaUninstallerTest"
    for folder in (installer.INSTALL_DIR, installer.START_MENU, installer.DESKTOP):
        folder.mkdir(parents=True)
    (installer.INSTALL_DIR / "ONCA.exe").write_bytes(b"")
    shortcuts = [
        folder / f"{installer.APP_NAME}.lnk"
        for folder in (installer.START_MENU, installer.DESKTOP)
    ]
    for shortcut in shortcuts:
        shortcut.write_bytes(b"")
    installer.write_uninstaller()

    subprocess.run(
        ["cmd", "/c", str(installer.INSTALL_DIR / "uninstall.bat")],
        cwd=installer.INSTALL_DIR, stdin=subprocess.DEVNULL,
        capture_output=True, timeout=30, check=False,
    )
    deadline = time.monotonic() + 15
    while installer.INSTALL_DIR.exists() and time.monotonic() < deadline:
        time.sleep(0.1)

    assert not installer.INSTALL_DIR.exists()
    assert installer.INSTALL_DIR.parent.exists()
    assert not any(shortcut.exists() for shortcut in shortcuts)
