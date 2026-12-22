import json
from pathlib import Path


DATA_PATH = Path("page-notes.json")


def _load():
    try:
        value = json.loads(DATA_PATH.read_text(encoding="utf-8"))
        return value if isinstance(value, dict) else {}
    except (OSError, json.JSONDecodeError):
        return {}


def _save(notes):
    DATA_PATH.write_text(json.dumps(notes, ensure_ascii=False, indent=2), encoding="utf-8")


def handle(event, payload, state):
    if event in ("activate", "deactivate"):
        return {"message": event}
    if event == "command" and payload.get("command_id") == "edit-note":
        tab = payload.get("tab", {})
        url = tab.get("url", "")
        if not url:
            return {"message": "Open a web page before creating a note."}
        return {
            "prompt": "Page Note",
            "label": tab.get("title") or url,
            "default": _load().get(url, {}).get("note", ""),
        }
    if event == "command.submit" and payload.get("command_id") == "edit-note":
        tab = payload.get("tab", {})
        url = tab.get("url", "")
        notes = _load()
        notes[url] = {"title": tab.get("title") or url, "note": payload.get("value", "")}
        _save(notes)
        return {"message": "Page note saved."}
    if event == "panel.open":
        return list(_load().values())
    return {"message": "Unsupported Page Notes event."}

