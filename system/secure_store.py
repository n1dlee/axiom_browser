"""Small OS-backed encrypted JSON store used for ONCA account secrets.

Windows builds use DPAPI with UI disabled, binding the ciphertext to the
current Windows user.  Other platforms keep the same API and restrict the
file to the current user; callers can surface ``is_os_protected`` when that
fallback matters.
"""

from __future__ import annotations

import ctypes
from ctypes import wintypes
import json
import os
from pathlib import Path
import tempfile
from typing import Any


_MAGIC_DPAPI = b"AXIOM-DPAPI-1\0"
_MAGIC_PLAIN = b"AXIOM-USER-1\0"
_CRYPTPROTECT_UI_FORBIDDEN = 0x1


class SecureStoreError(RuntimeError):
    """Raised when a protected payload cannot be saved or recovered."""


class _DataBlob(ctypes.Structure):
    _fields_ = [
        ("cbData", wintypes.DWORD),
        ("pbData", ctypes.POINTER(ctypes.c_ubyte)),
    ]


def _blob(data: bytes) -> tuple[_DataBlob, ctypes.Array]:
    buffer = ctypes.create_string_buffer(data)
    pointer = ctypes.cast(buffer, ctypes.POINTER(ctypes.c_ubyte))
    return _DataBlob(len(data), pointer), buffer


def _protect_windows(data: bytes) -> bytes:
    source, source_buffer = _blob(data)
    _ = source_buffer  # keep backing memory alive until CryptProtectData returns
    destination = _DataBlob()
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    crypt32.CryptProtectData.argtypes = [
        ctypes.POINTER(_DataBlob), wintypes.LPCWSTR,
        ctypes.POINTER(_DataBlob), ctypes.c_void_p, ctypes.c_void_p,
        wintypes.DWORD, ctypes.POINTER(_DataBlob),
    ]
    crypt32.CryptProtectData.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [wintypes.HLOCAL]
    kernel32.LocalFree.restype = wintypes.HLOCAL
    ok = crypt32.CryptProtectData(
        ctypes.byref(source),
        "ONCA Sync",
        None,
        None,
        None,
        _CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(destination),
    )
    if not ok:
        raise SecureStoreError(f"DPAPI encryption failed ({ctypes.get_last_error()})")
    try:
        return ctypes.string_at(destination.pbData, destination.cbData)
    finally:
        kernel32.LocalFree(ctypes.cast(destination.pbData, wintypes.HLOCAL))


def _unprotect_windows(data: bytes) -> bytes:
    source, source_buffer = _blob(data)
    _ = source_buffer
    destination = _DataBlob()
    crypt32 = ctypes.windll.crypt32
    kernel32 = ctypes.windll.kernel32
    crypt32.CryptUnprotectData.argtypes = [
        ctypes.POINTER(_DataBlob), ctypes.c_void_p,
        ctypes.POINTER(_DataBlob), ctypes.c_void_p, ctypes.c_void_p,
        wintypes.DWORD, ctypes.POINTER(_DataBlob),
    ]
    crypt32.CryptUnprotectData.restype = wintypes.BOOL
    kernel32.LocalFree.argtypes = [wintypes.HLOCAL]
    kernel32.LocalFree.restype = wintypes.HLOCAL
    ok = crypt32.CryptUnprotectData(
        ctypes.byref(source),
        None,
        None,
        None,
        None,
        _CRYPTPROTECT_UI_FORBIDDEN,
        ctypes.byref(destination),
    )
    if not ok:
        raise SecureStoreError(f"DPAPI decryption failed ({ctypes.get_last_error()})")
    try:
        return ctypes.string_at(destination.pbData, destination.cbData)
    finally:
        kernel32.LocalFree(ctypes.cast(destination.pbData, wintypes.HLOCAL))


class SecureJsonStore:
    """Atomically persist a JSON object with the strongest available OS guard."""

    def __init__(self, path: str | Path) -> None:
        self.path = Path(path)

    @property
    def is_os_protected(self) -> bool:
        return os.name == "nt"

    def exists(self) -> bool:
        return self.path.is_file()

    def load(self) -> dict[str, Any] | None:
        if not self.path.is_file():
            return None
        try:
            payload = self.path.read_bytes()
            if payload.startswith(_MAGIC_DPAPI):
                if os.name != "nt":
                    raise SecureStoreError("This credential store requires Windows DPAPI")
                plain = _unprotect_windows(payload[len(_MAGIC_DPAPI):])
            elif payload.startswith(_MAGIC_PLAIN):
                plain = payload[len(_MAGIC_PLAIN):]
            else:
                raise SecureStoreError("Unknown secure-store format")
            value = json.loads(plain.decode("utf-8"))
            if not isinstance(value, dict):
                raise SecureStoreError("Secure-store root must be a JSON object")
            return value
        except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise SecureStoreError(f"Could not read credentials: {exc}") from exc

    def save(self, value: dict[str, Any]) -> None:
        plain = json.dumps(
            value, ensure_ascii=False, separators=(",", ":"), sort_keys=True,
        ).encode("utf-8")
        if os.name == "nt":
            payload = _MAGIC_DPAPI + _protect_windows(plain)
        else:
            payload = _MAGIC_PLAIN + plain

        self.path.parent.mkdir(parents=True, exist_ok=True)
        fd, temp_name = tempfile.mkstemp(
            prefix=f".{self.path.name}.", dir=str(self.path.parent),
        )
        try:
            if os.name != "nt":
                os.fchmod(fd, 0o600)
            with os.fdopen(fd, "wb") as handle:
                handle.write(payload)
                handle.flush()
                os.fsync(handle.fileno())
            os.replace(temp_name, self.path)
        except OSError as exc:
            try:
                os.close(fd)
            except OSError:
                pass
            try:
                os.unlink(temp_name)
            except OSError:
                pass
            raise SecureStoreError(f"Could not save credentials: {exc}") from exc

    def clear(self) -> None:
        try:
            self.path.unlink(missing_ok=True)
        except OSError as exc:
            raise SecureStoreError(f"Could not remove credentials: {exc}") from exc
