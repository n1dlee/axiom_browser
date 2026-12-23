"""Window of ONCA-Setup.exe. tools/package.py puts the built browser next to it.

``--silent`` installs without a window; ``--no-desktop-shortcut`` leaves the desktop alone.
"""

import argparse
import ctypes
import queue
import subprocess
import sys
import threading
import tkinter as tk
from pathlib import Path
from tkinter import ttk

import install

_RESOURCES = Path(__file__).resolve().parent
_PAYLOAD = _RESOURCES / "ONCA.zip"
_BACKGROUND, _TEXT, _MUTED, _ACCENT = "#14161f", "#e8e9f3", "#9a9db3", "#a5a8f5"
_POLL_MS = 50


class SetupWindow:
    def __init__(self) -> None:
        self._events: queue.SimpleQueue[tuple[str, object]] = queue.SimpleQueue()
        self._root = root = tk.Tk()
        root.title(f"{install.APP_NAME} Setup")
        root.iconbitmap(_RESOURCES / "onca.ico")
        root.configure(bg=_BACKGROUND, padx=32, pady=26)
        root.resizable(False, False)
        self._logo = tk.PhotoImage(file=_RESOURCES / "logo.png")
        tk.Label(root, image=self._logo, bg=_BACKGROUND).pack()
        self._label(f"{install.APP_NAME} {install.APP_VER}", _TEXT, 15).pack(pady=(10, 2))
        self._status = self._label("Installs for your Windows account only.", _MUTED, 10)
        self._status.pack(pady=(0, 14))
        self._shortcut = tk.BooleanVar(value=True)
        self._choice = tk.Checkbutton(
            root, text="Create a desktop shortcut", variable=self._shortcut, bg=_BACKGROUND,
            fg=_TEXT, selectcolor=_BACKGROUND, activebackground=_BACKGROUND,
            activeforeground=_TEXT, font=("Segoe UI", 10),
        )
        self._choice.pack()
        ttk.Style(root).theme_use("clam")
        ttk.Style(root).configure(
            "Onca.Horizontal.TProgressbar", background=_ACCENT, troughcolor="#262938",
            bordercolor=_BACKGROUND, lightcolor=_ACCENT, darkcolor=_ACCENT,
        )
        self._bar = ttk.Progressbar(
            root, length=340, maximum=1.0, style="Onca.Horizontal.TProgressbar"
        )
        self._bar.pack(pady=16)
        self._button = tk.Button(
            root, text="Install", command=self._start, bg=_ACCENT, fg=_BACKGROUND, bd=0,
            padx=30, pady=7, font=("Segoe UI Semibold", 10), disabledforeground="#55586b",
        )
        self._button.pack()

    def _label(self, text: str, color: str, size: int) -> tk.Label:
        return tk.Label(
            self._root, text=text, bg=_BACKGROUND, fg=color, font=("Segoe UI", size),
            wraplength=360,
        )

    def run(self) -> None:
        self._root.mainloop()

    def _start(self) -> None:
        self._button.configure(state="disabled")
        self._choice.configure(state="disabled")
        self._status.configure(text="Installing…", fg=_MUTED)
        # Closing halfway would leave unfinished files behind.
        self._root.protocol("WM_DELETE_WINDOW", lambda: None)
        threading.Thread(target=self._work, args=(self._shortcut.get(),), daemon=True).start()
        self._poll()

    def _work(self, shortcut: bool) -> None:
        try:
            install.install(
                _PAYLOAD, shortcut, lambda done: self._events.put(("progress", done))
            )
        except (install.InstallError, OSError, subprocess.SubprocessError) as problem:
            self._events.put(("failed", str(problem)))
        else:
            self._events.put(("done", None))

    def _poll(self) -> None:
        while not self._events.empty():
            kind, value = self._events.get()
            if kind == "progress":
                self._bar["value"] = value
                continue
            self._root.protocol("WM_DELETE_WINDOW", self._root.destroy)
            self._button.configure(state="normal")
            if kind == "done":
                self._status.configure(text="ONCA is installed.", fg=_TEXT)
                self._button.configure(text="Open ONCA", command=self._open)
            else:
                self._status.configure(text=value, fg="#ff9aa8")
                self._choice.configure(state="normal")
                self._button.configure(text="Try again")
            return
        self._root.after(_POLL_MS, self._poll)

    def _open(self) -> None:
        # Explorer starts it, so ONCA does not inherit the setup's temporary DLL folder.
        subprocess.Popen(["explorer.exe", str(install.EXE_PATH)])
        self._root.destroy()


def main() -> int:
    parser = argparse.ArgumentParser(description="ONCA Browser setup")
    parser.add_argument("--silent", action="store_true")
    parser.add_argument("--no-desktop-shortcut", action="store_true")
    options = parser.parse_args()
    if options.silent:
        try:
            install.install(_PAYLOAD, not options.no_desktop_shortcut)
        except install.InstallError:
            return 1
        return 0
    ctypes.windll.shcore.SetProcessDpiAwareness(1)
    SetupWindow().run()
    return 0


if __name__ == "__main__":
    sys.exit(main())
