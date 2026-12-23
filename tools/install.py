"""
ONCA Browser — Windows installer
===================================
Run from the project root AFTER tools\\build.py succeeds:

    .venv\\Scripts\\python.exe tools\\install.py

What it does
------------
1. Copies dist\\ONCA\\ → %LOCALAPPDATA%\\Programs\\ONCA\\
2. Creates a Start Menu shortcut  (makes it findable via Windows search)
3. Creates a Desktop shortcut
4. Registers ONCA in Add / Remove Programs (HKCU — no admin needed)
5. Writes an uninstaller batch file

No administrator rights required — everything goes under HKCU / LOCALAPPDATA.

To uninstall
------------
    .venv\\Scripts\\python.exe tools\\install.py --uninstall
OR  Settings → Apps → ONCA Browser → Uninstall
OR  run %LOCALAPPDATA%\\Programs\\ONCA\\uninstall.bat
"""

import argparse
import contextlib
import io
import lzma
import os
import shutil
import subprocess
import sys
import time
import winreg
import zipfile
from collections.abc import Callable
from pathlib import Path

# Force UTF-8 output so cp1251 terminals don't choke on non-ASCII chars.
# The setup program has no console, so there sys.stdout is None.
if sys.stdout and sys.stdout.encoding and sys.stdout.encoding.lower() not in ("utf-8", "utf8"):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

ROOT    = Path(__file__).resolve().parent.parent
DIST    = ROOT / "dist" / "ONCA"
APP_ID  = "Onca.Browser.1"
APP_NAME = "ONCA Browser"
APP_VER  = "0.8.0"
APP_PUB  = "ONCA Project"


class InstallError(Exception):
    """A problem the user can solve; the text is shown as it is."""


def _desktop() -> Path:
    """The real desktop folder, which OneDrive often moves."""
    folders = r"Software\Microsoft\Windows\CurrentVersion\Explorer\User Shell Folders"
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER, folders) as key:
            return Path(os.path.expandvars(winreg.QueryValueEx(key, "Desktop")[0]))
    except OSError:
        return Path.home() / "Desktop"


# Installation targets
LOCAL = Path(os.environ.get("LOCALAPPDATA", Path.home() / "AppData" / "Local"))
INSTALL_DIR = LOCAL / "Programs" / "ONCA"
START_MENU  = Path(os.environ.get("APPDATA", Path.home() / "AppData" / "Roaming")) \
              / "Microsoft" / "Windows" / "Start Menu" / "Programs"
DESKTOP     = _desktop()
EXE_PATH    = INSTALL_DIR / "ONCA.exe"

# Registry key (HKCU — no admin required)
UNINSTALL_KEY = r"Software\Microsoft\Windows\CurrentVersion\Uninstall\OncaBrowser"


def step(msg: str) -> None:
    print(f"\n{'-' * 60}")
    print(f"  {msg}")
    print(f"{'-' * 60}")


def make_shortcut(target: Path, shortcut_path: Path, description: str = "") -> None:
    """Create a Windows .lnk shortcut via PowerShell (no pywin32 needed)."""
    ps = (
        f'$ws = New-Object -ComObject WScript.Shell; '
        f'$s  = $ws.CreateShortcut("{shortcut_path}"); '
        f'$s.TargetPath      = "{target}"; '
        f'$s.IconLocation    = "{target}, 0"; '
        f'$s.Description     = "{description}"; '
        f'$s.WorkingDirectory = "{target.parent}"; '
        f'$s.Save()'
    )
    subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", ps],
        check=True, capture_output=True, creationflags=subprocess.CREATE_NO_WINDOW,
    )


def register_app() -> None:
    """Write HKCU uninstall registry entry (visible in Add/Remove Programs)."""
    uninstall_cmd = str(INSTALL_DIR / "uninstall.bat")
    with winreg.CreateKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY) as key:
        winreg.SetValueEx(key, "DisplayName",          0, winreg.REG_SZ, APP_NAME)
        winreg.SetValueEx(key, "DisplayVersion",       0, winreg.REG_SZ, APP_VER)
        winreg.SetValueEx(key, "Publisher",            0, winreg.REG_SZ, APP_PUB)
        winreg.SetValueEx(key, "InstallLocation",      0, winreg.REG_SZ, str(INSTALL_DIR))
        winreg.SetValueEx(key, "DisplayIcon",          0, winreg.REG_SZ, str(EXE_PATH))
        winreg.SetValueEx(key, "UninstallString",      0, winreg.REG_SZ, uninstall_cmd)
        winreg.SetValueEx(key, "NoModify",             0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(key, "NoRepair",             0, winreg.REG_DWORD, 1)
        winreg.SetValueEx(key, "EstimatedSize",        0, winreg.REG_DWORD,
                          sum(f.stat().st_size for f in INSTALL_DIR.rglob("*") if f.is_file()) // 1024)


def write_uninstaller() -> None:
    """Write a simple batch-file uninstaller into the install directory."""
    bat = INSTALL_DIR / "uninstall.bat"
    content = f"""@echo off
chcp 65001 >nul
rem Leave the installation directory, or Windows refuses to remove it
cd /d "%SystemRoot%"
echo Uninstalling {APP_NAME}...

rem Remove Start Menu shortcut
del /f /q "{START_MENU}\\{APP_NAME}.lnk" 2>nul

rem Remove Desktop shortcut
del /f /q "{DESKTOP}\\{APP_NAME}.lnk" 2>nul

rem Remove registry entry
reg delete "HKCU\\{UNINSTALL_KEY}" /f 2>nul

rem Remove installation directory (self-deleting)
start "" /b cmd /c ""%SystemRoot%\\System32\\ping.exe" -n 3 127.0.0.1 >nul & rd /s /q "{INSTALL_DIR}""

echo Done.
"""
    bat.write_text(content, encoding="utf-8")


def _unpack(source: Path, target: Path, progress: Callable[[float], None]) -> None:
    """Fill ``target`` from the built folder or from the archive inside the setup program."""
    if source.is_dir():
        shutil.copytree(source, target)
        return
    with zipfile.ZipFile(source) as archive:
        files = archive.infolist()
        total = sum(file.file_size for file in files) or 1
        done = 0
        for file in files:
            archive.extract(file, target)
            done += file.file_size
            progress(done / total)


def _rename(source: Path, target: Path) -> None:
    # A virus scanner may hold freshly written files for a moment.
    for _attempt in range(20):
        try:
            source.rename(target)
            return
        except PermissionError:
            time.sleep(0.25)
    source.rename(target)


def place_files(source: Path, progress: Callable[[float], None]) -> None:
    """Replace the installed copy; the old one stays usable until the new one is complete."""
    if EXE_PATH.exists():
        try:
            # Windows does not let anyone write to a program that is running.
            with EXE_PATH.open("r+b"):
                pass
        except PermissionError as exc:
            raise InstallError("ONCA is open. Close it and try again.") from exc
    fresh = INSTALL_DIR.with_name(f"{INSTALL_DIR.name}.new")
    previous = INSTALL_DIR.with_name(f"{INSTALL_DIR.name}.old")
    for leftover in (fresh, previous):
        if leftover.exists():
            shutil.rmtree(leftover)
    fresh.parent.mkdir(parents=True, exist_ok=True)
    try:
        _unpack(source, fresh, progress)
        if INSTALL_DIR.exists():
            _rename(INSTALL_DIR, previous)
        try:
            _rename(fresh, INSTALL_DIR)
        except OSError:
            if previous.exists():
                previous.rename(INSTALL_DIR)
            raise
    except (OSError, zipfile.BadZipFile, lzma.LZMAError) as exc:
        shutil.rmtree(fresh, ignore_errors=True)
        reason = getattr(exc, "strerror", None) or exc
        raise InstallError(f"ONCA could not be unpacked: {reason}") from exc
    shutil.rmtree(previous, ignore_errors=True)


def install(
    source: Path = DIST,
    desktop_shortcut: bool = True,
    progress: Callable[[float], None] = lambda _done: None,
) -> None:
    if not source.exists():
        raise InstallError(
            f"Built app not found at {source}\n"
            "Run  .venv\\Scripts\\python.exe tools\\build.py  first."
        )

    # 1. Copy files
    step(f"Copying files → {INSTALL_DIR}")
    place_files(source, progress)
    print(f"  {sum(1 for _ in INSTALL_DIR.rglob('*'))} files copied")

    # 2. Start Menu shortcut
    step("Creating Start Menu shortcut")
    START_MENU.mkdir(parents=True, exist_ok=True)
    lnk_start = START_MENU / f"{APP_NAME}.lnk"
    make_shortcut(EXE_PATH, lnk_start, f"{APP_NAME} — focused, extensible browser")
    print(f"  {lnk_start}")

    # 3. Desktop shortcut
    if desktop_shortcut:
        step("Creating Desktop shortcut")
        lnk_desktop = DESKTOP / f"{APP_NAME}.lnk"
        make_shortcut(EXE_PATH, lnk_desktop, APP_NAME)
        print(f"  {lnk_desktop}")

    # 4. Registry
    step("Registering with Windows (Add/Remove Programs)")
    register_app()
    print("  HKCU\\...\\Uninstall\\OncaBrowser  ✓")

    # 5. Uninstaller
    write_uninstaller()
    print(f"  Uninstaller: {INSTALL_DIR / 'uninstall.bat'}")

    step("Installation complete!")
    print(f"  Installed to : {INSTALL_DIR}")
    print(f"  Launch via   : Windows Search → 'ONCA'")
    print(f"  Or run       : {EXE_PATH}")
    print()
    print("  To uninstall:")
    print("    Settings → Apps → ONCA Browser → Uninstall")
    print(f"    — or — {INSTALL_DIR / 'uninstall.bat'}")


def uninstall() -> None:
    step("Uninstalling ONCA Browser")
    errors = []

    for lnk in [
        START_MENU / f"{APP_NAME}.lnk",
        DESKTOP / f"{APP_NAME}.lnk",
    ]:
        try:
            lnk.unlink(missing_ok=True)
            print(f"  Removed: {lnk}")
        except OSError as e:
            errors.append(str(e))

    try:
        # The entry is absent when ONCA was already unregistered.
        with contextlib.suppress(FileNotFoundError):
            winreg.DeleteKey(winreg.HKEY_CURRENT_USER, UNINSTALL_KEY)
            print("  Registry entry removed")
    except OSError as e:
        errors.append(str(e))

    if INSTALL_DIR.exists():
        try:
            shutil.rmtree(INSTALL_DIR)
            print(f"  Removed: {INSTALL_DIR}")
        except OSError as e:
            errors.append(f"Could not remove {INSTALL_DIR}: {e}")
            print(f"  [WARN] Cannot remove dir while running — delete manually: {INSTALL_DIR}")

    if errors:
        print("\nSome errors occurred:")
        for e in errors:
            print(f"  {e}")
    else:
        step("Uninstall complete.")


if __name__ == "__main__":
    if sys.platform != "win32":
        sys.exit("This installer is Windows-only.")

    parser = argparse.ArgumentParser(description="ONCA Browser installer")
    parser.add_argument("--uninstall", action="store_true", help="Remove ONCA Browser")
    args = parser.parse_args()

    if args.uninstall:
        uninstall()
    else:
        try:
            install()
        except InstallError as problem:
            sys.exit(f"[ERROR] {problem}")
