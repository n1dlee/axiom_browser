"""Minimal Google Drive appDataFolder transport for ONCA sync versions."""

from __future__ import annotations

from datetime import datetime
import json
import secrets
from typing import Any
from urllib.error import HTTPError, URLError
from urllib.parse import urlencode
from urllib.request import Request, urlopen

from syncing.oauth import GoogleOAuthClient, OAuthError
from syncing.versions import Version


API_ROOT = "https://www.googleapis.com/drive/v3"
UPLOAD_ROOT = "https://www.googleapis.com/upload/drive/v3"
SYNC_FILENAME = "axiom-sync-v2.json"
# The single file earlier builds overwrote in place; it is read as a first version.
LEGACY_FILENAME = "axiom-sync-v1.json"
_PARENT_PROPERTY = "parent"
MAX_DOCUMENT_BYTES = 8 * 1024 * 1024


class DriveError(RuntimeError):
    pass


class DriveNotFoundError(DriveError):
    pass


def _parse_version(item: object) -> Version:
    try:
        properties = item.get("appProperties", {})
        return Version(
            file_id=item["id"],
            created_at=datetime.fromisoformat(item["createdTime"]).timestamp(),
            parents=tuple(
                value for name, value in sorted(properties.items())
                if name.startswith(_PARENT_PROPERTY)
            ),
        )
    except (AttributeError, KeyError, TypeError, ValueError) as exc:
        raise DriveError("Google Drive returned a malformed file entry") from exc


class GoogleDriveTransport:
    def __init__(self, oauth: GoogleOAuthClient, opener=urlopen) -> None:
        self.oauth = oauth
        self._opener = opener

    def list_versions(self) -> list[Version]:
        versions: list[Version] = []
        page_token = ""
        while True:
            parameters = {
                "spaces": "appDataFolder",
                "q": (
                    f"(name = '{SYNC_FILENAME}' or name = '{LEGACY_FILENAME}')"
                    " and trashed = false"
                ),
                "fields": "nextPageToken,files(id,createdTime,appProperties)",
                "pageSize": "1000",
            }
            if page_token:
                parameters["pageToken"] = page_token
            listing, _headers = self._json_request(
                "GET", f"{API_ROOT}/files?{urlencode(parameters)}",
            )
            files = listing.get("files", [])
            if not isinstance(files, list):
                raise DriveError("Google Drive returned a malformed file list")
            versions.extend(_parse_version(item) for item in files)
            page_token = listing.get("nextPageToken", "")
            if not page_token:
                return versions

    def read(self, file_id: str) -> dict[str, Any]:
        request = Request(f"{API_ROOT}/files/{file_id}?alt=media", method="GET")
        body, _headers = self._raw_request(request)
        if len(body) > MAX_DOCUMENT_BYTES:
            raise DriveError("Remote ONCA Sync document is too large")
        try:
            document = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise DriveError("Remote ONCA Sync document is corrupted") from exc
        if not isinstance(document, dict):
            raise DriveError("Remote ONCA Sync document must be an object")
        return document

    def create(self, document: dict[str, Any], parents: tuple[str, ...] = ()) -> str:
        """Store *document* as a new version; existing files are never changed."""
        payload = json.dumps(
            document, ensure_ascii=False, separators=(",", ":"), sort_keys=True,
        ).encode("utf-8")
        if len(payload) > MAX_DOCUMENT_BYTES:
            raise DriveError("ONCA Sync data exceeds the 8 MB safety limit")
        boundary = "axiom_" + secrets.token_hex(16)
        metadata = json.dumps({
            "name": SYNC_FILENAME,
            "parents": ["appDataFolder"],
            "mimeType": "application/json",
            "appProperties": {
                f"{_PARENT_PROPERTY}{index}": parent
                for index, parent in enumerate(parents)
            },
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
        if exc.code == 404:
            raise DriveNotFoundError("The Google Drive sync file no longer exists") from exc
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
