"""Minimal JSON-lines worker executed in an isolated plugin subprocess."""

import json
from pathlib import Path
import runpy
import sys
import traceback


def main() -> int:
    if len(sys.argv) != 3:
        return 2
    plugin_dir = Path(sys.argv[1]).resolve()
    entrypoint = (plugin_dir / sys.argv[2]).resolve()
    if plugin_dir not in entrypoint.parents or not entrypoint.is_file():
        return 3
    # Windows gives pipes the ANSI code page, but the host speaks UTF-8.
    for stream in (sys.stdin, sys.stdout, sys.stderr):
        stream.reconfigure(encoding="utf-8")
    # stdout carries the protocol, so anything a plugin prints goes to stderr.
    protocol = sys.stdout
    sys.stdout = sys.stderr
    # Extensions may consist of several modules.
    sys.dont_write_bytecode = True
    sys.path.insert(0, str(plugin_dir))
    namespace = runpy.run_path(str(entrypoint))
    handler = namespace.get("handle")
    if not callable(handler):
        return 4
    state: dict = {}
    for line in sys.stdin:
        request: object = {}
        try:
            request = json.loads(line)
            if not isinstance(request, dict):
                raise ValueError("Plugin request must be an object")
            result = handler(request["event"], request.get("payload", {}), state)
            response = {"id": request.get("id"), "ok": True, "result": result}
        except Exception as exc:
            response = {
                "id": request.get("id") if isinstance(request, dict) else None,
                "ok": False,
                "error": str(exc),
                "trace": traceback.format_exc(limit=4),
            }
        protocol.write(json.dumps(response, ensure_ascii=False) + "\n")
        protocol.flush()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
