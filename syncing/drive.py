"""Minimal Google Drive appDataFolder transport for one ONCA sync document."""

from __future__ import annotations

from dataclasses import dataclass
import json
import secrets
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from syncing.oauth import GoogleOAuthClient, OAuthError


API_ROOT = "https://www.googleapis.com/drive/v3"
UPLOAD_ROOT = "https://www.googleapis.com/upload/drive/v3"
SYNC_FILENAME = "axiom-sync-v1.json"
MAX_DOCUMENT_BYTES = 8 * 1024 * 1024


class DriveError(RuntimeError):
    pass


class DriveConflictError(DriveError):
    pass


@dataclass(frozen=True)
class DriveSnapshot:
    file_id: str
    document: dict[str, Any]
    etag: str = ""
    modified_time: str = ""


class GoogleDriveTransport:
    def __init__(self, oauth: GoogleOAuthClient, opener=urlopen) -> None:
        self.oauth = oauth
        self._opener = opener

    def load(self) -> DriveSnapshot | None:
        query = urlencode({
            "spaces": "appDataFolder",
            "q": f"name = '{SYNC_FILENAME}' and trashed = false",
            "fields": "files(id,name,modifiedTime)",
            "orderBy": "modifiedTime desc",
            "pageSize": "10",
        })
        listing, _headers = self._json_request("GET", f"{API_ROOT}/files?{query}")
        files = listing.get("files", [])
        if not isinstance(files, list):
            raise DriveError("Google Drive returned a malformed file list")
        candidate = next(
            (item for item in files if isinstance(item, dict) and isinstance(item.get("id"), str)),
            None,
        )
        if candidate is None:
            return None
        file_id = candidate["id"]
        request = Request(f"{API_ROOT}/files/{file_id}?alt=media", method="GET")
        body, headers = self._raw_request(request)
        if len(body) > MAX_DOCUMENT_BYTES:
            raise DriveError("Remote ONCA Sync document is too large")
        try:
            document = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise DriveError("Remote ONCA Sync document is corrupted") from exc
        if not isinstance(document, dict):
            raise DriveError("Remote ONCA Sync document must be an object")
        return DriveSnapshot(
            file_id=file_id,
            document=document,
            etag=headers.get("ETag", headers.get("Etag", "")),
            modified_time=str(candidate.get("modifiedTime", "")),
        )

    def save(
        self,
        document: dict[str, Any],
        file_id: str = "",
        etag: str = "",
    ) -> str:
        payload = json.dumps(
            document, ensure_ascii=False, separators=(",", ":"), sort_keys=True,
        ).encode("utf-8")
        if len(payload) > MAX_DOCUMENT_BYTES:
            raise DriveError("ONCA Sync data exceeds the 8 MB safety limit")
        if file_id:
            headers = {"Content-Type": "application/json; charset=utf-8"}
            if etag:
                headers["If-Match"] = etag
            value, _ = self._json_request(
                "PATCH",
                f"{UPLOAD_ROOT}/files/{file_id}?uploadType=media&fields=id",
                payload,
                headers,
            )
            returned_id = value.get("id", file_id)
            return returned_id if isinstance(returned_id, str) else file_id

        boundary = "axiom_" + secrets.token_hex(16)
        metadata = json.dumps({
            "name": SYNC_FILENAME,
            "parents": ["appDataFolder"],
            "mimeType": "application/json",
        }, separators=(",", ":")).encode("utf-8")
        body = (
            f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n".encode()
            + metadata
            + f"\r\n--{boundary}\r\nContent-Type: application/json\r\n\r\n".encode()
            + payload
            + f"\r\n--{boundary}--\r\n".encode()
        )
        value, _ = self._json_request(
            "POST",
            f"{UPLOAD_ROOT}/files?uploadType=multipart&fields=id",
            body,
            {"Content-Type": f"multipart/related; boundary={boundary}"},
        )
        returned_id = value.get("id")
        if not isinstance(returned_id, str) or not returned_id:
            raise DriveError("Google Drive did not return a file id")
        return returned_id

    def delete(self, file_id: str) -> None:
        if not file_id:
            return
        request = Request(f"{API_ROOT}/files/{file_id}", method="DELETE")
        self._raw_request(request)

    def _json_request(
        self,
        method: str,
        url: str,
        data: bytes | None = None,
        headers: dict[str, str] | None = None,
    ) -> tuple[dict, Any]:
        request = Request(url, data=data, headers=headers or {}, method=method)
        body, response_headers = self._raw_request(request)
        if not body:
            return {}, response_headers
        if len(body) > MAX_DOCUMENT_BYTES:
            raise DriveError("Google Drive response was unexpectedly large")
        try:
            value = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise DriveError("Google Drive returned invalid JSON") from exc
        if not isinstance(value, dict):
            raise DriveError("Google Drive response must be an object")
        return value, response_headers

    def _raw_request(self, request: Request) -> tuple[bytes, Any]:
        token = self.oauth.access_token()
        request.add_header("Authorization", f"Bearer {token}")
        request.add_header("Accept", "application/json")
        try:
            return self._open(request)
        except HTTPError as exc:
            if exc.code == 401:
                token = self.oauth.force_refresh()
                retry = Request(
                    request.full_url,
                    data=request.data,
                    headers=dict(request.header_items()),
                    method=request.get_method(),
                )
                retry.add_header("Authorization", f"Bearer {token}")
                try:
                    return self._open(retry)
                except HTTPError as retry_exc:
                    self._raise_http(retry_exc)
            self._raise_http(exc)
        except (URLError, OSError, OAuthError) as exc:
            raise DriveError(f"Could not reach Google Drive: {exc}") from exc
        raise DriveError("Google Drive request failed")

    def _open(self, request: Request) -> tuple[bytes, Any]:
        with self._opener(request, timeout=30) as response:
            body = response.read(MAX_DOCUMENT_BYTES + 1)
            return body, response.headers

    @staticmethod
    def _raise_http(exc: HTTPError) -> None:
        if exc.code == 412:
            raise DriveConflictError("Remote sync data changed during this sync") from exc
        detail = ""
        try:
            body = exc.read(4096)
            value = json.loads(body.decode("utf-8", "replace"))
            error = value.get("error", {}) if isinstance(value, dict) else {}
            detail = error.get("message", "") if isinstance(error, dict) else ""
        except (OSError, json.JSONDecodeError):
            pass
        raise DriveError(
            f"Google Drive request failed ({exc.code})" + (f": {detail}" if detail else "")
        ) from exc
