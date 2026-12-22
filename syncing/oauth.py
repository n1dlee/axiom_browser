"""Google OAuth 2.0 Authorization Code + PKCE flow for desktop ONCA."""

from __future__ import annotations

import base64
import hashlib
from http.server import BaseHTTPRequestHandler, HTTPServer
import json
from pathlib import Path
import secrets
import threading
import time
from typing import Callable
from urllib.error import HTTPError, URLError
from urllib.parse import parse_qs, urlencode, urlparse
from urllib.request import Request, urlopen
import webbrowser

from syncing.models import GoogleAccount, OAuthClientConfig, OAuthTokens
from system.secure_store import SecureJsonStore


AUTH_ENDPOINT = "https://accounts.google.com/o/oauth2/v2/auth"
TOKEN_ENDPOINT = "https://oauth2.googleapis.com/token"
USERINFO_ENDPOINT = "https://openidconnect.googleapis.com/v1/userinfo"
REVOKE_ENDPOINT = "https://oauth2.googleapis.com/revoke"
SCOPES = (
    "openid",
    "email",
    "profile",
    "https://www.googleapis.com/auth/drive.appdata",
)
_MAX_RESPONSE_BYTES = 2 * 1024 * 1024


class OAuthError(RuntimeError):
    pass


def load_desktop_client_config(path: str | Path) -> OAuthClientConfig:
    """Read a Google Cloud ``Desktop app`` OAuth JSON file."""
    try:
        raw = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise OAuthError(f"Could not read OAuth client file: {exc}") from exc
    installed = raw.get("installed") if isinstance(raw, dict) else None
    if not isinstance(installed, dict):
        raise OAuthError("Choose OAuth credentials whose application type is Desktop app")
    config = OAuthClientConfig.from_dict(installed)
    if config is None:
        raise OAuthError("OAuth client file does not contain a valid client_id")
    return config


class OAuthVault:
    """DPAPI-backed client, token, and public account metadata storage."""

    def __init__(self, store: SecureJsonStore) -> None:
        self._store = store
        self._lock = threading.RLock()

    @property
    def is_os_protected(self) -> bool:
        return self._store.is_os_protected

    def _load(self) -> dict:
        return self._store.load() or {}

    def client(self) -> OAuthClientConfig | None:
        with self._lock:
            return OAuthClientConfig.from_dict(self._load().get("client"))

    def tokens(self) -> OAuthTokens | None:
        with self._lock:
            return OAuthTokens.from_dict(self._load().get("tokens"))

    def account(self) -> GoogleAccount | None:
        with self._lock:
            return GoogleAccount.from_dict(self._load().get("account"))

    def save_client(self, config: OAuthClientConfig) -> None:
        with self._lock:
            data = self._load()
            previous = OAuthClientConfig.from_dict(data.get("client"))
            data["client"] = config.to_dict()
            if previous is not None and previous.client_id != config.client_id:
                data.pop("tokens", None)
                data.pop("account", None)
            self._store.save(data)

    def replace_client(self, config: OAuthClientConfig) -> None:
        """Replace an unreadable/obsolete vault after explicit user reconfiguration."""
        with self._lock:
            self._store.save({"client": config.to_dict()})

    def save_session(self, tokens: OAuthTokens, account: GoogleAccount) -> None:
        with self._lock:
            data = self._load()
            data["tokens"] = tokens.to_dict()
            data["account"] = account.to_dict()
            self._store.save(data)

    def save_tokens(self, tokens: OAuthTokens) -> None:
        with self._lock:
            data = self._load()
            data["tokens"] = tokens.to_dict()
            self._store.save(data)

    def clear_session(self) -> None:
        with self._lock:
            data = self._load()
            data.pop("tokens", None)
            data.pop("account", None)
            if data:
                self._store.save(data)
            else:
                self._store.clear()


class _OAuthCallback:
    def __init__(self) -> None:
        self.code = ""
        self.state = ""
        self.error = ""


def _callback_handler(result: _OAuthCallback):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:  # noqa: N802 - stdlib callback name
            parsed = urlparse(self.path)
            if parsed.path != "/oauth2/callback":
                self.send_error(404)
                return
            params = parse_qs(parsed.query)
            result.code = params.get("code", [""])[0]
            result.state = params.get("state", [""])[0]
            result.error = params.get("error", [""])[0]
            ok = bool(result.code) and not result.error
            title = "ONCA connected" if ok else "ONCA could not connect"
            message = (
                "You can close this tab and return to ONCA."
                if ok else "Return to ONCA to see the error and try again."
            )
            body = (
                "<!doctype html><meta charset='utf-8'><title>" + title + "</title>"
                "<style>body{background:#0b0f17;color:#f1f5ff;font:16px Segoe UI;"
                "display:grid;place-items:center;height:100vh;margin:0}main{max-width:520px;"
                "padding:32px;border:1px solid #33405a;border-radius:16px;background:#151b27}"
                "h1{font-size:24px}</style><main><h1>" + title + "</h1><p>" + message
                + "</p></main>"
            ).encode("utf-8")
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, _format: str, *_args) -> None:
            return

    return Handler


class GoogleOAuthClient:
    def __init__(
        self,
        vault: OAuthVault,
        opener: Callable[..., object] = urlopen,
        browser_open: Callable[[str], object] = webbrowser.open,
    ) -> None:
        self.vault = vault
        self._opener = opener
        self._browser_open = browser_open
        self._refresh_lock = threading.Lock()

    @staticmethod
    def authorization_url(
        config: OAuthClientConfig, redirect_uri: str, state: str, challenge: str,
    ) -> str:
        return AUTH_ENDPOINT + "?" + urlencode({
            "client_id": config.client_id,
            "redirect_uri": redirect_uri,
            "response_type": "code",
            "scope": " ".join(SCOPES),
            "state": state,
            "code_challenge": challenge,
            "code_challenge_method": "S256",
            "access_type": "offline",
            "prompt": "consent select_account",
            "include_granted_scopes": "true",
        })

    def authorize_interactive(
        self,
        timeout_seconds: int = 300,
        cancel_event: threading.Event | None = None,
    ) -> GoogleAccount:
        config = self.vault.client()
        if config is None:
            raise OAuthError("Configure a Google Desktop OAuth client before connecting")
        result = _OAuthCallback()
        server = HTTPServer(("127.0.0.1", 0), _callback_handler(result))
        server.timeout = 0.75
        redirect_uri = f"http://127.0.0.1:{server.server_port}/oauth2/callback"
        state = secrets.token_urlsafe(32)
        verifier = secrets.token_urlsafe(64)
        digest = hashlib.sha256(verifier.encode("ascii")).digest()
        challenge = base64.urlsafe_b64encode(digest).rstrip(b"=").decode("ascii")
        url = self.authorization_url(config, redirect_uri, state, challenge)
        try:
            opened = self._browser_open(url)
            if opened is False:
                raise OAuthError("The system browser could not be opened")
            deadline = time.monotonic() + max(30, timeout_seconds)
            while time.monotonic() < deadline and not (result.code or result.error):
                if cancel_event is not None and cancel_event.is_set():
                    raise OAuthError("Google connection was cancelled")
                server.handle_request()
        finally:
            server.server_close()
        if result.error:
            raise OAuthError(f"Google authorization was declined: {result.error}")
        if not result.code:
            raise OAuthError("Google authorization timed out")
        if not secrets.compare_digest(result.state, state):
            raise OAuthError("Google authorization state did not match")
        tokens = self._exchange_code(config, result.code, verifier, redirect_uri)
        account = self.fetch_userinfo(tokens.access_token)
        self.vault.save_session(tokens, account)
        return account

    def access_token(self) -> str:
        with self._refresh_lock:
            tokens = self.vault.tokens()
            if tokens is None:
                raise OAuthError("ONCA Sync is not connected")
            if not tokens.needs_refresh:
                return tokens.access_token
            config = self.vault.client()
            if config is None or not tokens.refresh_token:
                raise OAuthError("Google session expired; connect the account again")
            refreshed = self._refresh(config, tokens)
            self.vault.save_tokens(refreshed)
            return refreshed.access_token

    def force_refresh(self) -> str:
        """Refresh even when the local expiry says the token is still valid."""
        with self._refresh_lock:
            current = self.vault.tokens()
            config = self.vault.client()
            if current is None or config is None or not current.refresh_token:
                raise OAuthError("Google session expired; connect the account again")
            refreshed = self._refresh(config, current)
            self.vault.save_tokens(refreshed)
            return refreshed.access_token

    def fetch_userinfo(self, access_token: str | None = None) -> GoogleAccount:
        token = access_token or self.access_token()
        value = self._request_json(
            Request(USERINFO_ENDPOINT, headers={"Authorization": f"Bearer {token}"})
        )
        subject = value.get("sub", "")
        email = value.get("email", "")
        name = value.get("name", "")
        picture = value.get("picture", "")
        if not all(isinstance(item, str) for item in (subject, email, name, picture)):
            raise OAuthError("Google returned malformed account information")
        if not subject or not email:
            raise OAuthError("Google account response is missing identity fields")
        return GoogleAccount(subject, email, name, picture)

    def fetch_avatar(self, account: GoogleAccount, max_bytes: int = 512 * 1024) -> bytes:
        if not account.picture_url:
            return b""
        parsed = urlparse(account.picture_url)
        host = (parsed.hostname or "").lower()
        if parsed.scheme != "https" or not (
            host.endswith(".googleusercontent.com") or host.endswith(".ggpht.com")
        ):
            return b""
        request = Request(account.picture_url, headers={"User-Agent": "ONCA/1.0"})
        try:
            with self._opener(request, timeout=15) as response:
                data = response.read(max_bytes + 1)
        except (HTTPError, URLError, OSError):
            return b""
        return data if 0 < len(data) <= max_bytes else b""

    def revoke(self) -> None:
        tokens = self.vault.tokens()
        token = tokens.refresh_token if tokens and tokens.refresh_token else (
            tokens.access_token if tokens else ""
        )
        if token:
            request = Request(
                REVOKE_ENDPOINT,
                data=urlencode({"token": token}).encode("ascii"),
                headers={"Content-Type": "application/x-www-form-urlencoded"},
                method="POST",
            )
            try:
                with self._opener(request, timeout=15):
                    pass
            except (HTTPError, URLError, OSError):
                pass
        self.vault.clear_session()

    def _exchange_code(
        self,
        config: OAuthClientConfig,
        code: str,
        verifier: str,
        redirect_uri: str,
    ) -> OAuthTokens:
        fields = {
            "client_id": config.client_id,
            "code": code,
            "code_verifier": verifier,
            "redirect_uri": redirect_uri,
            "grant_type": "authorization_code",
        }
        if config.client_secret:
            fields["client_secret"] = config.client_secret
        value = self._post_form(TOKEN_ENDPOINT, fields)
        return self._tokens_from_response(value)

    def _refresh(self, config: OAuthClientConfig, current: OAuthTokens) -> OAuthTokens:
        fields = {
            "client_id": config.client_id,
            "refresh_token": current.refresh_token,
            "grant_type": "refresh_token",
        }
        if config.client_secret:
            fields["client_secret"] = config.client_secret
        value = self._post_form(TOKEN_ENDPOINT, fields)
        refreshed = self._tokens_from_response(value, current.refresh_token)
        return refreshed

    def _post_form(self, url: str, fields: dict[str, str]) -> dict:
        request = Request(
            url,
            data=urlencode(fields).encode("utf-8"),
            headers={"Content-Type": "application/x-www-form-urlencoded"},
            method="POST",
        )
        return self._request_json(request)

    def _request_json(self, request: Request) -> dict:
        try:
            with self._opener(request, timeout=30) as response:
                body = response.read(_MAX_RESPONSE_BYTES + 1)
        except HTTPError as exc:
            detail = ""
            try:
                detail = exc.read(4096).decode("utf-8", "replace")
            except OSError:
                pass
            raise OAuthError(f"Google OAuth request failed ({exc.code}): {detail}") from exc
        except (URLError, OSError) as exc:
            raise OAuthError(f"Could not reach Google: {exc}") from exc
        if len(body) > _MAX_RESPONSE_BYTES:
            raise OAuthError("Google OAuth response was unexpectedly large")
        try:
            value = json.loads(body.decode("utf-8"))
        except (UnicodeDecodeError, json.JSONDecodeError) as exc:
            raise OAuthError("Google OAuth returned an invalid response") from exc
        if not isinstance(value, dict):
            raise OAuthError("Google OAuth response must be an object")
        return value

    @staticmethod
    def _tokens_from_response(value: dict, refresh_fallback: str = "") -> OAuthTokens:
        access = value.get("access_token", "")
        refresh = value.get("refresh_token", refresh_fallback)
        scope = value.get("scope", "")
        token_type = value.get("token_type", "Bearer")
        try:
            expires_in = max(30.0, float(value.get("expires_in", 3600)))
        except (TypeError, ValueError):
            expires_in = 3600.0
        if not isinstance(access, str) or not access:
            error = value.get("error_description") or value.get("error") or "missing access token"
            raise OAuthError(f"Google OAuth failed: {error}")
        if not all(isinstance(item, str) for item in (refresh, scope, token_type)):
            raise OAuthError("Google OAuth returned malformed tokens")
        return OAuthTokens(access, refresh, time.time() + expires_in, scope, token_type)
