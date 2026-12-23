"""
ONCA Browser — build script
=============================
Run from the project root:

    .venv\\Scripts\\python.exe tools\\build.py

What it does
------------
1. Verifies dependencies (PyInstaller, Pillow).
2. Regenerates assets/onca.ico from assets/onca.png.
3. Runs PyInstaller with axiom.spec.
4. Builds the isolated OncaPluginHost helper into the application folder.
5. Prints the final dist/ path.

The output is dist\\ONCA\\ — a self-contained folder with ONCA.exe.
Run tools\\install.py afterwards to install it system-wide.
"""

import importlib.util
import io
import subprocess
import sys
from pathlib import Path

# Force UTF-8 output regardless of terminal codepage
if sys.stdout.encoding and sys.stdout.encoding.lower() not in ("utf-8", "utf8"):
    sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
    sys.stderr = io.TextIOWrapper(sys.stderr.buffer, encoding="utf-8", errors="replace")

ROOT   = Path(__file__).resolve().parent.parent
VENV   = ROOT / ".venv" / "Scripts"
PYTHON = VENV / "python.exe"
PYI    = VENV / "pyinstaller.exe"
SPEC   = ROOT / "axiom.spec"
PNG    = ROOT / "assets" / "onca.png"
ICO    = ROOT / "assets" / "onca.ico"
DIST   = ROOT / "dist" / "ONCA"
HOST_NAME = "OncaPluginHost"
HOST_EXE  = DIST / HOST_NAME / f"{HOST_NAME}.exe"

# PyInstaller only packs what the host itself imports, while extensions may use
# the whole standard library.  These parts make no sense in a worker process.
_NOT_FOR_EXTENSIONS = {
    "antigravity", "ensurepip", "idlelib", "lib2to3", "pydoc_data", "test", "this", "tkinter",
    "turtle", "turtledemo", "venv",
}


def step(msg: str) -> None:
    print(f"\n{'-' * 60}")
    print(f"  {msg}")
    print(f"{'-' * 60}")


def run(*cmd, cwd=ROOT) -> None:
    result = subprocess.run(list(cmd), cwd=cwd)
    if result.returncode != 0:
        sys.exit(f"\n[ERROR] Command failed: {' '.join(str(c) for c in cmd)}")


def check_deps() -> None:
    step("Checking dependencies")
    missing = []
    if not PYI.exists():
        missing.append("pyinstaller  →  pip install pyinstaller")
    try:
        from PIL import Image  # noqa: F401
    except ImportError:
        missing.append("pillow  →  pip install pillow")
    if missing:
        sys.exit("Missing packages:\n  " + "\n  ".join(missing))
    print("  PyInstaller ✓   Pillow ✓")


def make_icon() -> None:
    step("Generating onca.ico")
    if not PNG.exists():
        sys.exit(f"[ERROR] Icon source not found: {PNG}")
    from PIL import Image
    img = Image.open(PNG).convert("RGBA")
    alpha_box = img.getchannel("A").getbbox()
    if alpha_box:
        img = img.crop(alpha_box)
    sizes = [16, 24, 32, 48, 64, 128, 256]
    canvas_size = max(sizes)
    inset = round(canvas_size * 0.06)
    mark = img.copy()
    mark.thumbnail(
        (canvas_size - 2 * inset, canvas_size - 2 * inset), Image.LANCZOS
    )
    master = Image.new("RGBA", (canvas_size, canvas_size), (0, 0, 0, 0))
    master.alpha_composite(
        mark,
        ((canvas_size - mark.width) // 2, (canvas_size - mark.height) // 2),
    )
    requested = {(size, size) for size in sizes}
    master.save(ICO, format="ICO", sizes=sorted(requested))
    with Image.open(ICO) as generated:
        embedded = set(generated.ico.sizes())
    if not requested.issubset(embedded):
        missing = ", ".join(f"{w}x{h}" for w, h in sorted(requested - embedded))
        sys.exit(f"[ERROR] Generated icon is missing sizes: {missing}")
    print(f"  Written: {ICO.relative_to(ROOT)}")


def host_module_options() -> list[str]:
    options = []
    for name in sorted(sys.stdlib_module_names - _NOT_FOR_EXTENSIONS):
        spec = None if name.startswith("_") else importlib.util.find_spec(name)
        if spec is not None:
            is_package = spec.submodule_search_locations is not None
            options += ["--collect-submodules" if is_package else "--hidden-import", name]
    return options


def build() -> None:
    step("Running PyInstaller")
    run(str(PYI), str(SPEC), "--noconfirm", "--clean")
    step("Building isolated plugin host")
    (ROOT / "build" / "plugin-host-spec").mkdir(parents=True, exist_ok=True)
    run(
        str(PYI),
        "--onedir",   # a one-file host would unpack itself on every start
        "--name", HOST_NAME,
        "--distpath", str(DIST),
        "--workpath", str(ROOT / "build" / "plugin-host"),
        "--specpath", str(ROOT / "build" / "plugin-host-spec"),
        "--noconfirm",
        *host_module_options(),
        str(ROOT / "plugin_host_main.py"),
    )


def report() -> None:
    step("Build complete")
    exe = DIST / "ONCA.exe"
    if exe.exists():
        size_mb = exe.stat().st_size / 1024 / 1024
        print(f"  ONCA.exe  ({size_mb:.1f} MB)")
        total = sum(f.stat().st_size for f in DIST.rglob("*") if f.is_file())
        print(f"  Bundle total: {total / 1024 / 1024:.0f} MB  →  {DIST}")
        if not HOST_EXE.exists():
            sys.exit(f"[ERROR] Expected plugin host not found: {HOST_EXE}")
        print(f"  Plugin host: {HOST_EXE.relative_to(DIST)}")
        print()
        print("  Next step:")
        print(f"    {PYTHON} tools\\install.py")
    else:
        sys.exit(f"[ERROR] Expected executable not found: {exe}")


if __name__ == "__main__":
    check_deps()
    make_icon()
    build()
    report()
