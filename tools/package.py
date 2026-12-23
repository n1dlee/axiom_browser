"""Pack dist/ONCA into one setup program for a GitHub release.

Run after tools/build.py:

    .venv\\Scripts\\python.exe tools\\package.py
"""

import hashlib
import sys
import zipfile
from pathlib import Path

from PIL import Image

import build
from install import APP_VER

_WORK = build.ROOT / "build" / "setup"
_NAME = f"ONCA-Setup-{APP_VER}"
_LOGO_SIZE = 88


def pack_browser(target: Path) -> None:
    files = sorted(file for file in build.DIST.rglob("*") if file.is_file())
    with zipfile.ZipFile(target, "w", zipfile.ZIP_LZMA) as archive:
        for file in files:
            archive.write(file, file.relative_to(build.DIST))


def make_logo(target: Path) -> None:
    logo = Image.open(build.PNG).convert("RGBA")
    logo = logo.crop(logo.getchannel("A").getbbox())
    logo.thumbnail((_LOGO_SIZE, _LOGO_SIZE), Image.LANCZOS)
    logo.save(target)


def main() -> None:
    if not build.HOST_EXE.exists():
        sys.exit("[ERROR] Run tools\\build.py first.")
    _WORK.mkdir(parents=True, exist_ok=True)
    build.step("Compressing the browser (a few minutes)")
    payload, logo = _WORK / "ONCA.zip", _WORK / "logo.png"
    pack_browser(payload)
    make_logo(logo)
    build.step("Building the setup program")
    build.run(
        str(build.PYI), "--onefile", "--windowed", "--name", _NAME, "--noconfirm",
        "--icon", str(build.ICO), "--paths", str(build.ROOT / "tools"),
        "--add-data", f"{payload}:.", "--add-data", f"{logo}:.", "--add-data", f"{build.ICO}:.",
        "--distpath", str(build.ROOT / "dist"), "--workpath", str(_WORK / "work"),
        "--specpath", str(_WORK), str(build.ROOT / "tools" / "setup_window.py"),
    )
    setup = build.ROOT / "dist" / f"{_NAME}.exe"
    digest = hashlib.sha256(setup.read_bytes()).hexdigest()
    print(f"\n  {setup}  ({setup.stat().st_size / 1024 / 1024:.0f} MB)\n  SHA-256  {digest}")


if __name__ == "__main__":
    main()
