# ONCA Browser

ONCA is a keyboard-first desktop browser built with Python, PyQt6, and Qt
WebEngine. It includes session recovery, bookmarks, history, downloads, ad
blocking, a command palette, resizable context panels, and an isolated local
extension platform. ONCA Sync can use Google OAuth and a private Drive
`appDataFolder` to synchronize selected browser data between ONCA devices.
The omnibox ranks local open tabs, bookmarks, and browsing
history as you type; the typed query stays on-device until you choose to search.
Saved sites receive cached favicons fetched directly from their own origin and
shown consistently in the bookmarks bar, bookmarks page, and history.

## Development

```powershell
python -m venv .venv
.venv\Scripts\python.exe -m pip install -r requirements.txt
$env:QT_QPA_PLATFORM = "offscreen"
.venv\Scripts\python.exe -m pytest -q
```

Run the browser with:

```powershell
.venv\Scripts\python.exe main.py
```

Useful shortcuts include `Ctrl+L` for the address bar, `Ctrl+F` for Find in
Page, `Ctrl+Tab` for tab cycling, `Ctrl++` / `Ctrl+-` for per-site zoom,
`Ctrl+P` for printing, `Ctrl+Shift+P` for the command palette, and
`Ctrl+Shift+A` for open-tab search. The omnibox context menu also supports
**Paste and go**.

The window has one compact frame: tabs and window buttons on top, the address bar
below. Bookmarks, history, downloads, extensions, and settings open as tabs from
the new tab page, the toolbar, or the menu, and answer to `onca://` addresses such
as `onca://settings`. `Ctrl+K` jumps to the search field. Color themes and the new
tab background are under **Settings > Appearance**.

Google connection setup, synced-data boundaries, conflict handling, and the
preview-first Chrome importer are documented in
[`docs/AXIOM_SYNC.md`](docs/AXIOM_SYNC.md).

## Install

Download `ONCA-Setup-0.8.0.exe` from the
[releases page](https://github.com/n1dlee/axiom_browser/releases) and run it. It needs
64-bit Windows 10 or 11 and no administrator rights. The file is not signed, so
Windows may show a SmartScreen warning. Updating keeps bookmarks, history and settings.

## Extensions

Open **Extensions** from the menu or the toolbar. Two small extensions are included
with ONCA (Reading List and Page Notes, sources in `examples/plugins/`); others are
installed from a local folder. Installed extensions are used from the Extensions
button in the toolbar. Chrome Web Store extensions are not supported. Extension code runs in
a separate helper process and communicates with ONCA through bounded JSON
messages. Local folder installation is developer mode; packages should only be
installed from trusted sources.

The manifest and runtime contract are documented in
[`docs/PLUGIN_API.md`](docs/PLUGIN_API.md).

## Production build

```powershell
.venv\Scripts\python.exe -m pip install -r requirements-build.txt
.venv\Scripts\python.exe tools\build.py
```

The Windows bundle is written to `dist\ONCA\` and includes both `ONCA.exe` and
the isolated `OncaPluginHost` worker with the standard library for extensions.

`tools\install.py` installs that bundle on this computer. `tools\package.py` packs it
into a single `dist\ONCA-Setup-<version>.exe` for a release.
