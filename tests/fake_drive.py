"""In-memory Google Drive that answers the requests ONCA Sync sends."""

from datetime import datetime, timezone
from email import message_from_bytes
import io
import json
from urllib.error import HTTPError
from urllib.parse import parse_qs, urlsplit

from syncing.drive import SYNC_FILENAME, GoogleDriveTransport
from syncing.versions import find_heads


_PAGE_SIZE = 4


class _Response(io.BytesIO):
    headers: dict = {}


class StaticOAuth:
    def access_token(self) -> str:
        return "access-token"

    def force_refresh(self) -> str:
        return "refreshed-token"


class FakeDrive:
    """Callable replacement for ``urlopen``."""

    def __init__(self) -> None:
        self.files: dict[str, dict] = {}
        self.unlisted: set[str] = set()
        self.requests: list = []
        self.now = 1_790_000_000.0
        self.before_create = None
        self._created = 0

    def __call__(self, request, timeout=0):
        self.requests.append(request)
        method = request.get_method()
        file_id = urlsplit(request.full_url).path.rpartition("/files")[2].strip("/")
        if method == "POST":
            return self._answer(self._create(request))
        if not file_id:
            return self._answer(self._list(request))
        if file_id not in self.files:
            raise HTTPError(request.full_url, 404, "Not found", {}, io.BytesIO(b"{}"))
        if method == "DELETE":
            del self.files[file_id]
            return _Response()
        assert method == "GET", "a sync file must never be changed in place"
        return _Response(self.files[file_id]["body"])

    @staticmethod
    def _answer(value: dict) -> _Response:
        return _Response(json.dumps(value).encode())

    def _create(self, request) -> dict:
        if self.before_create is not None:
            interrupt, self.before_create = self.before_create, None
            interrupt()
        header = f"Content-Type: {request.get_header('Content-type')}\r\n\r\n"
        metadata, content = message_from_bytes(
            header.encode() + request.data
        ).get_payload()
        return {"id": self.add(
            content.get_payload(decode=True), **json.loads(metadata.get_payload()),
        )}

    def add(self, body: bytes, name=SYNC_FILENAME, appProperties=None, **_ignored) -> str:
        self._created += 1
        self.now += 1
        file_id = f"file-{self._created}"
        self.files[file_id] = {
            "body": body, "name": name, "created": self.now,
            "appProperties": appProperties or {},
        }
        return file_id

    def _list(self, request) -> dict:
        """Answer in small pages, newest first, to exercise paging."""
        query = parse_qs(urlsplit(request.full_url).query)
        assert query["spaces"] == ["appDataFolder"]
        listed = [
            file_id for file_id, item in reversed(self.files.items())
            if file_id not in self.unlisted and f"'{item['name']}'" in query["q"][0]
        ]
        page = int(query.get("pageToken", ["0"])[0])
        answer: dict = {"files": [
            {
                "id": file_id,
                "createdTime": datetime.fromtimestamp(
                    self.files[file_id]["created"], timezone.utc,
                ).isoformat().replace("+00:00", "Z"),
                **({"appProperties": properties} if (
                    properties := self.files[file_id]["appProperties"]
                ) else {}),
            }
            for file_id in listed[page:page + _PAGE_SIZE]
        ]}
        if page + _PAGE_SIZE < len(listed):
            answer["nextPageToken"] = str(page + _PAGE_SIZE)
        return answer


class FakeTransport(GoogleDriveTransport):
    """Real transport connected to its own fake Drive account."""

    def __init__(self) -> None:
        self.drive = FakeDrive()
        super().__init__(StaticOAuth(), opener=self.drive)

    @property
    def document(self) -> dict | None:
        """The newest document, whoever wrote it."""
        if not self.drive.files:
            return None
        return json.loads(list(self.drive.files.values())[-1]["body"])

    def write_from_other_device(self, document: dict) -> None:
        heads = find_heads(self.list_versions())
        clock = {**document.get("clock", {}), "other-device": int(self.drive.now)}
        self.create(
            {**document, "clock": clock}, tuple(head.file_id for head in heads),
        )
