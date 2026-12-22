# ONCA product blueprint

Status: implementation reference for the browser-shell and plugin-platform work.

## Product direction

ONCA is a fast, keyboard-friendly desktop browser with a calm workspace shell.
The browser stays familiar for ordinary navigation, while advanced features are
discoverable through a command surface and optional side panels. Extensibility is
designed in from the start instead of being coupled directly to the main window.

The product should feel:

- focused, not visually noisy;
- fast before it feels animated;
- powerful without hiding basic browser conventions;
- safe by default, especially around extension permissions and persisted data;
- usable with a mouse, keyboard, touchpad, screen magnifier, or screen reader.

## Information architecture

```text
Application window
├── Workspace rail
│   ├── Home / new tab
│   ├── Bookmarks
│   ├── History
│   ├── Downloads
│   ├── Extensions
│   └── Settings
├── Browser shell
│   ├── Tab strip
│   ├── Navigation and command bar
│   ├── Optional bookmarks bar
│   └── Web content
└── Context panel (optional)
    ├── Native browser panel
    └── Extension-contributed panel
```

The rail switches product surfaces. It must not navigate the active web page.
The context panel complements the active page and can be closed without losing
the tab. Special ONCA pages still use stable `axiom://` addresses internally.

## Browser-shell contract

### Tab strip

- Single click activates; middle click closes; double click on empty space opens
  a new tab.
- Dragging reorders tabs. Context actions cover duplicate, close other tabs,
  close tabs to the right, and reopen closed tab.
- Pinned, playing, muted, loading, crashed, and suspended are explicit states.
- Suspended tabs resume on activation and keep title, favicon, and last URL.
- Overflow uses horizontal scrolling first and a searchable tab switcher second.
- Closing the final ordinary tab opens a new tab instead of leaving an empty shell.

### Command bar

One control owns URLs, search, history suggestions, and commands. Modes are
explicit rather than inferred from fragile string matching:

- normal input: URL or search query;
- `>`: browser and extension commands;
- `@tabs`: open-tab search;
- `@history`: history search;
- `@bookmarks`: bookmark search.

The result list must support arrow navigation, Enter to commit, Escape to restore
the current URL, and visible keyboard hints. Unsupported or active URL schemes are
never rendered as clickable bookmark or new-tab links.

### Workspace rail and context panel

- Rail width: 48 px compact, 56 px comfortable.
- Every icon has an accessible name and tooltip; no feature relies on a Unicode
  symbol whose appearance changes with the system font.
- Selecting a panel a second time closes it.
- Panel width defaults to 320 px and is resizable from 280 to 520 px.
- Only one context panel is visible at a time in v1.
- Panel state is restored per window, not per tab, unless the panel declares
  tab-scoped state.

### New tab

The default new tab contains a primary search/command entry, a compact grid of
user shortcuts, and an optional recent-work section. Widgets are individually
hideable. Extension widgets use the same card and focus contracts as native ones.

## Plugin Platform v1

ONCA v1 plugins are local, signed-or-developer-mode packages. They are not given
direct references to `AxiomMainWindow`, storage connections, or the WebEngine
profile. All access goes through a versioned host API.

### Package manifest

```json
{
  "manifest_version": 1,
  "id": "com.example.reading-list",
  "name": "Reading List",
  "version": "1.0.0",
  "description": "Save pages for later",
  "entrypoint": "background.py",
  "minimum_axiom_version": "0.2.0",
  "permissions": ["tabs.read", "storage.local"],
  "optional_permissions": ["history.read"],
  "contributes": {
    "commands": [{"id": "save-page", "title": "Save current page"}],
    "toolbar_actions": [{"id": "save", "title": "Save page"}],
    "side_panels": [{"id": "reading-list", "title": "Reading List"}]
  }
}
```

Unknown manifest keys are ignored with diagnostics. Unknown permissions and
duplicate contribution IDs reject installation. Plugin IDs, versions, and paths
are validated before any code is loaded.

### Contribution points

The first supported contribution points are:

1. commands in the command bar and command palette;
2. toolbar actions with enabled/disabled and badge state;
3. side panels rendered in a constrained host container;
4. context-menu actions for page, link, image, and selection contexts;
5. new-tab widgets using a fixed card API;
6. background tasks scheduled through the host.

Contributions are declarative. Runtime callbacks receive serializable data and
return serializable results, which keeps the UI and plugin process boundary clear.

### Permission model

Permissions are narrow and user-readable:

- `tabs.read`, `tabs.write`;
- `history.read`, `history.write`;
- `bookmarks.read`, `bookmarks.write`;
- `downloads.read`, `downloads.start`;
- `storage.local`;
- `network.hosts`, paired with an explicit host allow-list;
- `page.content`, granted per origin or for the active tab once.

Required permissions are shown before installation. Optional permissions are
requested at the moment of use. Revocation takes effect without restarting the
browser. Incognito access is off by default and controlled separately.

### Runtime isolation

```text
ONCA UI process
    │ typed IPC messages
    ▼
Plugin host process
    ├── manifest registry
    ├── permission broker
    ├── event dispatcher
    └── one isolated plugin runtime per package
```

The initial host may use one subprocess per enabled plugin. The UI remains usable
when a plugin hangs or crashes. Calls have deadlines, payload limits, structured
errors, and cancellation. Crash loops disable only the offending plugin and show
recovery controls in Plugin Center.

### Lifecycle

`discover → validate → install → enable → activate → suspend → deactivate → remove`

Install and remove operations are transactional. Enabling a plugin registers all
contributions as one unit; partial registration is rolled back. Plugin data lives
under a package-specific directory and is not deleted during disable.

## Native service boundaries

Before plugins are enabled, the main window must stop owning every integration.
Native features and plugins consume the same service interfaces:

- `NavigationService` for resolving and opening destinations;
- `TabsService` for tab snapshots and actions;
- `BookmarksService`, `HistoryService`, and `DownloadsService`;
- `CommandRegistry`, `ToolbarRegistry`, and `PanelRegistry`;
- `PermissionBroker` and `PluginEventBus`.

UI widgets emit intents. Services perform mutations and publish immutable state
updates. SQLite connections and file paths remain private implementation details.

## Delivery slices

1. Stabilized core and reproducible tests.
2. Semantic tokens, vector icon contract, and redesigned browser shell.
3. Registries and native features migrated to contribution APIs.
4. Manifest validation, permission broker, and isolated plugin host.
5. Plugin Center plus two reference plugins: Reading List and Page Notes.
6. Accessibility, crash-recovery, performance, packaging, and upgrade tests.

## Definition of done

- The core unit/integration suite passes from a clean virtual environment.
- Primary navigation and tab workflows pass end-to-end without console errors.
- All interactive shell controls are keyboard reachable with visible focus.
- Text and state indicators meet WCAG 2.2 AA contrast requirements.
- The shell remains responsive when an extension sleeps, crashes, or returns bad
  data.
- Disabling or uninstalling one plugin removes all of its contributions without
  restarting ONCA.
- Session recovery preserves the last real URL and safely skips malformed data.
