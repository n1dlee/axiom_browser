"""Open downloaded files and their folders with the system's own programs."""

from __future__ import annotations

import os
import subprocess
import sys


def open_file(path: str) -> bool:
    """Open a file, or its folder when the file is gone."""
    target = path if os.path.exists(path) else os.path.dirname(path)
    if not target or not os.path.exists(target):
        return False
    if sys.platform == "win32":
        os.startfile(target)
    else:
        subprocess.Popen(["open" if sys.platform == "darwin" else "xdg-open", target])
    return True


def show_in_folder(path: str) -> bool:
    """Open the folder of a file with the file selected where possible."""
    folder = os.path.dirname(path)
    if not os.path.isdir(folder):
        return False
    if not os.path.exists(path):
        return open_file(folder)
    if sys.platform == "win32":
        subprocess.Popen(["explorer", "/select,", os.path.normpath(path)])
    elif sys.platform == "darwin":
        subprocess.Popen(["open", "-R", path])
    else:
        subprocess.Popen(["xdg-open", folder])
    return True
