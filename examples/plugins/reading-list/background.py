import json
from pathlib import Path


DATA_PATH = Path("reading-list.json")


def _load():
    try:
        value = json.loads(DATA_PATH.read_text(encoding="utf-8"))
        return value if isinstance(value, list) else []
    except (OSError, json.JSONDecodeError):
        return []


def _save(items):
    DATA_PATH.write_text(json.dumps(items, ensure_ascii=False, indent=2), encoding="utf-8")


def handle(event, payload, state):
    if event in ("activate", "deactivate"):
        return {"message": event}
    if event == "command" and payload.get("command_id") == "save-page":
        tab = payload.get("tab", {})
        url = tab.get("url", "")
        if not url:
            return {"message": "Open a web page before saving it."}
        items = _load()
        if not any(item.get("url") == url for item in items):
            items.append({"title": tab.get("title") or url, "url": url})
            _save(items)
        return {"message": "Page saved to Reading List."}
    if event == "panel.open":
        return _load()
    return {"message": "Unsupported Reading List event."}

