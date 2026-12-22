"""Value objects shared by ONCA Sync without any Qt dependencies."""

from __future__ import annotations

from dataclasses import asdict, dataclass
import time
from typing import Any


@dataclass(frozen=True)
class OAuthClientConfig:
    client_id: str
    client_secret: str = ""

    def to_dict(self) -> dict[str, str]:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: object) -> "OAuthClientConfig | None":
        if not isinstance(value, dict):
            return None
        client_id = value.get("client_id")
        client_secret = value.get("client_secret", "")
        if not isinstance(client_id, str) or not client_id.strip():
            return None
        if not isinstance(client_secret, str):
            client_secret = ""
        return cls(client_id.strip(), client_secret.strip())


@dataclass(frozen=True)
class OAuthTokens:
    access_token: str
    refresh_token: str
    expires_at: float
    scope: str = ""
    token_type: str = "Bearer"

    @property
    def needs_refresh(self) -> bool:
        return not self.access_token or time.time() >= self.expires_at - 90

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: object) -> "OAuthTokens | None":
        if not isinstance(value, dict):
            return None
        try:
            access = value.get("access_token", "")
            refresh = value.get("refresh_token", "")
            expires = float(value.get("expires_at", 0))
            scope = value.get("scope", "")
            token_type = value.get("token_type", "Bearer")
        except (TypeError, ValueError):
            return None
        if not all(isinstance(item, str) for item in (access, refresh, scope, token_type)):
            return None
        if not access and not refresh:
            return None
        return cls(access, refresh, expires, scope, token_type)


@dataclass(frozen=True)
class GoogleAccount:
    subject: str
    email: str
    name: str
    picture_url: str = ""

    @property
    def display_name(self) -> str:
        return self.name.strip() or self.email.strip() or "Google Account"

    def to_dict(self) -> dict[str, str]:
        return asdict(self)

    @classmethod
    def from_dict(cls, value: object) -> "GoogleAccount | None":
        if not isinstance(value, dict):
            return None
        subject = value.get("subject", "")
        email = value.get("email", "")
        name = value.get("name", "")
        picture = value.get("picture_url", "")
        if not all(isinstance(item, str) for item in (subject, email, name, picture)):
            return None
        if not subject or not email:
            return None
        return cls(subject, email, name, picture)


@dataclass(frozen=True)
class SyncStatus:
    state: str
    message: str
    last_sync_at: float = 0.0

    @property
    def busy(self) -> bool:
        return self.state in {"connecting", "syncing"}

    @property
    def connected(self) -> bool:
        return self.state in {"connected", "syncing", "success", "error"}
