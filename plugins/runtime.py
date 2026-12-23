"""Process boundary and request deadlines for plugin code."""

from collections import deque
from concurrent.futures import ThreadPoolExecutor, TimeoutError as FutureTimeout
import json
import logging
from pathlib import Path
import subprocess
import sys
import threading


from system.brand import PLUGIN_HOST_EXECUTABLE

MAX_MESSAGE_BYTES = 1_000_000

_log = logging.getLogger(__name__)


class PluginRuntimeError(RuntimeError):
    pass


class PluginRuntime:
    def __init__(
        self, plugin_dir: str | Path, entrypoint: str,
        data_dir: str | Path | None = None,
    ) -> None:
        self._plugin_dir = Path(plugin_dir).resolve()
        self._entrypoint = entrypoint
        self._data_dir = Path(data_dir).resolve() if data_dir else self._plugin_dir
        self._process: subprocess.Popen[str] | None = None
        self._stderr_tail: deque[str] = deque(maxlen=40)
        self._stderr_reader: threading.Thread | None = None
        self._request_id = 0
        self._lock = threading.Lock()

    @property
    def running(self) -> bool:
        return self._process is not None and self._process.poll() is None

    def start(self) -> None:
        if self.running:
            return
        runner = Path(__file__).with_name("runner.py").resolve()
        self._data_dir.mkdir(parents=True, exist_ok=True)
        if getattr(sys, "frozen", False):
            folder = Path(PLUGIN_HOST_EXECUTABLE).stem
            host = Path(sys.executable).parent / folder / PLUGIN_HOST_EXECUTABLE
            if not host.is_file():
                raise PluginRuntimeError(f"{host.name} is missing from the installation")
            command = [str(host), str(self._plugin_dir), self._entrypoint]
        else:
            command = [
                sys.executable, "-I", str(runner), str(self._plugin_dir),
                self._entrypoint,
            ]
        try:
            self._process = subprocess.Popen(
                command,
                stdin=subprocess.PIPE,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                text=True,
                encoding="utf-8",
                errors="replace",
                bufsize=1,
                cwd=str(self._data_dir),
                creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0),
            )
        except OSError as exc:
            raise PluginRuntimeError(f"Plugin process could not start: {exc}") from exc
        self._stderr_tail.clear()
        # An unread pipe fills up and would freeze a plugin that logs a lot.
        self._stderr_reader = threading.Thread(
            target=self._drain_stderr, args=(self._process.stderr,), daemon=True,
        )
        self._stderr_reader.start()

    def _drain_stderr(self, stream) -> None:
        with stream:
            while chunk := stream.readline(4000):
                self._stderr_tail.append(chunk)

    def _recent_stderr(self) -> str:
        if self._stderr_reader is not None:
            self._stderr_reader.join(timeout=0.5)
        return "".join(self._stderr_tail)[-4000:]

    def call(self, event: str, payload: dict | None = None, timeout: float = 2.0):
        with self._lock:
            self.start()
            assert self._process and self._process.stdin and self._process.stdout
            self._request_id += 1
            request = {"id": self._request_id, "event": event, "payload": payload or {}}
            encoded = json.dumps(request, ensure_ascii=False)
            if len(encoded.encode("utf-8")) > MAX_MESSAGE_BYTES:
                raise PluginRuntimeError("Plugin message exceeds size limit")
            try:
                self._process.stdin.write(encoded + "\n")
                self._process.stdin.flush()
            except OSError as exc:
                self.stop()
                raise PluginRuntimeError("Plugin process stopped unexpectedly") from exc
            with ThreadPoolExecutor(max_workers=1) as executor:
                future = executor.submit(self._process.stdout.readline)
                try:
                    line = future.result(timeout=timeout)
                except FutureTimeout as exc:
                    self.stop()
                    raise PluginRuntimeError("Plugin call timed out") from exc
            if not line:
                output = self._recent_stderr().strip()
                self.stop()
                _log.warning("Plugin process stopped: %s", output)
                # The last line of a traceback names the error.
                reason = output.splitlines()[-1] if output else "no error output"
                raise PluginRuntimeError(f"Plugin process stopped unexpectedly: {reason}")
            try:
                response = json.loads(line)
            except json.JSONDecodeError as exc:
                self.stop()
                raise PluginRuntimeError("Plugin sent an invalid response") from exc
            if not isinstance(response, dict) or response.get("id") != self._request_id:
                self.stop()
                raise PluginRuntimeError("Plugin response id mismatch")
            if not response.get("ok"):
                raise PluginRuntimeError(response.get("error", "Plugin call failed"))
            return response.get("result")

    def stop(self) -> None:
        process, self._process = self._process, None
        if process is None:
            return
        if process.stdin:
            try:
                process.stdin.close()
            except OSError:
                # Closing flushes buffered text, which fails once the worker is gone.
                pass
        try:
            process.wait(timeout=0.5)
        except subprocess.TimeoutExpired:
            process.terminate()
            try:
                process.wait(timeout=1.0)
            except subprocess.TimeoutExpired:
                process.kill()
