"""Install into and uninstall from throwaway folders."""

import importlib.util
import os
from pathlib import Path
import shutil
import subprocess
import sys
import time
import zipfile

import pytest

from system.version import ONCA_VERSION

INSTALLER = Path(__file__).resolve().parents[1] / "tools" / "install.py"


pytestmark = pytest.mark.skipif(
    sys.platform != "win32", reason="the installer is Windows-only"
)


@pytest.fixture
def installer(tmp_path):
    spec = importlib.util.spec_from_file_location("onca_installer", INSTALLER)
    installer = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(installer)
    installer.INSTALL_DIR = tmp_path / "Мои программы" / "ONCA"
    installer.START_MENU = tmp_path / "menu"
    installer.DESKTOP = tmp_path / "desktop"
    installer.EXE_PATH = installer.INSTALL_DIR / "ONCA.exe"
    installer.UNINSTALL_KEY = r"Software\OncaUninstallerTest"
    return installer


def _archive(folder: Path, version: str) -> Path:
    path = folder / f"{version}.zip"
    with zipfile.ZipFile(path, "w") as archive:
        archive.writestr("ONCA.exe", version)
        archive.writestr("_internal/data.txt", version)
    return path


def test_setup_replaces_the_old_version_completely(installer, tmp_path) -> None:
    seen = []
    installer.place_files(_archive(tmp_path, "one"), seen.append)
    (installer.INSTALL_DIR / "stale.dll").write_bytes(b"")
    installer.place_files(_archive(tmp_path, "two"), seen.append)

    assert installer.EXE_PATH.read_text() == "two"
    assert (installer.INSTALL_DIR / "_internal" / "data.txt").read_text() == "two"
    assert not (installer.INSTALL_DIR / "stale.dll").exists()
    assert [path.name for path in installer.INSTALL_DIR.parent.iterdir()] == ["ONCA"]
    assert seen[-1] == 1.0


def test_running_browser_is_not_touched(installer, tmp_path) -> None:
    installer.INSTALL_DIR.mkdir(parents=True)
    shutil.copy(Path(os.environ["SystemRoot"]) / "System32" / "ping.exe", installer.EXE_PATH)
    running = subprocess.Popen(
        [str(installer.EXE_PATH), "-n", "30", "127.0.0.1"], stdout=subprocess.DEVNULL
    )
    try:
        with pytest.raises(installer.InstallError, match="Close it"):
            installer.place_files(_archive(tmp_path, "new"), lambda _done: None)
    finally:
        running.kill()
        running.wait()
    assert [path.name for path in installer.INSTALL_DIR.iterdir()] == ["ONCA.exe"]


def test_damaged_download_keeps_the_installed_version(installer, tmp_path) -> None:
    installer.place_files(_archive(tmp_path, "good"), lambda _done: None)
    broken = _archive(tmp_path, "broken")
    broken.write_bytes(broken.read_bytes().replace(b"broken", b"brokem", 1))
    with pytest.raises(installer.InstallError):
        installer.place_files(broken, lambda _done: None)
    assert installer.EXE_PATH.read_text() == "good"
    assert [path.name for path in installer.INSTALL_DIR.parent.iterdir()] == ["ONCA"]


def test_shortcuts_are_created_and_the_desktop_one_is_optional(installer, tmp_path) -> None:
    installer.DESKTOP.mkdir()
    installer.register_app = lambda: None
    name = f"{installer.APP_NAME}.lnk"
    installer.install(_archive(tmp_path, "one"), desktop_shortcut=False)
    assert (installer.START_MENU / name).exists()
    assert not (installer.DESKTOP / name).exists()
    installer.install(_archive(tmp_path, "one"))
    assert (installer.DESKTOP / name).exists()


def test_installer_and_browser_agree_on_the_version(installer) -> None:
    assert installer.APP_VER == ONCA_VERSION


def test_uninstaller_removes_its_own_folder_and_shortcuts(installer) -> None:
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
