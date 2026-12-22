# ONCA Plugin API v1

Plugin API v1 is a local developer-mode extension system. Packages are ordinary
folders containing `manifest.json` and a Python entrypoint. ONCA validates and
copies the package transactionally before it can be enabled.

## Runtime contract

The entrypoint exports one function:

```python
def handle(event: str, payload: dict, state: dict):
    return {"message": "Done"}
```

The function and its `state` dictionary live only inside the plugin worker.
Requests and responses must be JSON serializable and are limited to 1 MB. Calls
have deadlines; repeated failures disable only the offending plugin.

Supported host events are:

- `activate` and `deactivate` for lifecycle changes;
- `command` for a declared command contribution;
- `command.submit` after a host-rendered text prompt;
- `panel.open` when a declared side panel is opened or refreshed.

Panels return data, not Qt widgets or executable HTML. ONCA renders the returned
JSON in a constrained native container. This keeps plugin code outside the UI
process.

## Manifest

```json
{
  "manifest_version": 1,
  "id": "com.example.extension",
  "name": "Example",
  "version": "1.0.0",
  "description": "Example extension",
  "entrypoint": "background.py",
  "minimum_axiom_version": "0.2.0",
  "permissions": ["tabs.read", "storage.local"],
  "optional_permissions": [],
  "contributes": {
    "commands": [{"id": "run", "title": "Run example"}],
    "side_panels": [{"id": "example", "title": "Example"}]
  }
}
```

IDs and semantic versions are validated. Entrypoints must be relative `.py`
files inside the package. Symlinks, unknown permissions, duplicate contribution
IDs, oversized manifests, and extensions requiring a newer ONCA are rejected.

## Permissions

Available permissions are `tabs.read`, `tabs.write`, `history.read`,
`history.write`, `bookmarks.read`, `bookmarks.write`, `downloads.read`,
`downloads.start`, `storage.local`, `network.hosts`, and `page.content`.

Required permissions are displayed before installation and stored as revocable
grants. The host omits active-tab data unless `tabs.read` is granted. API v1 does
not expose raw database connections, the WebEngine profile, or main-window
objects.

## Isolation boundary

Desktop Python processes are an availability boundary, not an operating-system
sandbox. The helper keeps crashes and hangs out of the browser UI, but a local
developer-mode package can still use Python's filesystem and network modules.
Only install trusted packages. A future signed marketplace should add OS-level
sandboxing and publisher verification before accepting untrusted extensions.
