"""The only network layer for API calls and token refresh. Deny by default.

The one request that does not pass through here is the code exchange during login,
which google-auth-oauthlib sends to the fixed TOKEN_URI.
"""

from __future__ import annotations

from urllib.parse import unquote, urlsplit

import google_auth_httplib2
import httplib2
from google.auth.exceptions import GoogleAuthError, RefreshError
from googleapiclient.discovery import build
from googleapiclient.errors import HttpError

from .errors import ApiError, AuthError, BlockedRequestError
from .quota import QuotaLedger

AUTH_URI = "https://accounts.google.com/o/oauth2/auth"
TOKEN_URI = "https://oauth2.googleapis.com/token"

# (method, host, path, exact)
ALLOWED: tuple[tuple[str, str, str, bool], ...] = (
    ("GET", "youtube.googleapis.com", "/youtube/v3/", False),
    ("GET", "www.googleapis.com", "/youtube/v3/", False),
    ("GET", "youtubeanalytics.googleapis.com", "/v2/", False),
    ("POST", "oauth2.googleapis.com", "/token", True),
)


# Allowed only on a write connection. The single DELETE removes a playlist entry.
ALLOWED_WRITES: tuple[tuple[str, str, str, bool], ...] = tuple(
    (method, "youtube.googleapis.com", f"/youtube/v3/{resource}", True)
    for method, resource in (
        ("PUT", "videos"),
        ("PUT", "channels"),
        ("POST", "playlists"),
        ("PUT", "playlists"),
        ("POST", "playlistItems"),
        ("DELETE", "playlistItems"),
    )
) + (
    ("POST", "youtube.googleapis.com", "/upload/youtube/v3/videos", True),
    ("POST", "youtube.googleapis.com", "/upload/youtube/v3/thumbnails/set", True),
    # Chunks go to the session address Google returns, on either API host.
    ("PUT", "youtube.googleapis.com", "/upload/youtube/v3/videos", True),
    ("PUT", "www.googleapis.com", "/upload/youtube/v3/videos", True),
)


def check_request(
    method: str, url: str, headers: dict | None = None, writes: bool = False
) -> None:
    """Raise BlockedRequestError unless the request is explicitly allowed."""
    if any(str(key).lower().startswith("x-http-method") for key in headers or {}):
        raise BlockedRequestError("Blocked: HTTP method override headers are not allowed")

    parts = urlsplit(url)
    # Only the host is echoed: query strings can carry sensitive values.
    refused = BlockedRequestError(f"Blocked request: {method} to host {parts.hostname!r}")

    if parts.scheme != "https" or parts.netloc.lower() not in (
        parts.hostname,
        f"{parts.hostname}:443",
    ):
        raise refused
    if any(segment in (".", "..") for segment in unquote(parts.path).split("/")):
        raise refused

    if method == "PUT" and parts.path.startswith("/upload/") and "upload_id=" not in parts.query:
        raise refused

    for allowed_method, host, path, exact in ALLOWED + (ALLOWED_WRITES if writes else ()):
        if method == allowed_method and parts.hostname == host:
            if parts.path == path if exact else parts.path.startswith(path):
                return
    raise refused


def quota_cost(method: str, url: str) -> tuple[str, int] | None:
    """(bucket, cost) of an allowed request. Token requests are free."""
    parts = urlsplit(url)
    if parts.hostname == "oauth2.googleapis.com":
        return None
    if parts.path == "/youtube/v3/search":
        return ("search_calls", 1)
    if parts.path == "/upload/youtube/v3/videos":
        # Starting a session is the upload call; sending its chunks is free.
        return ("upload_calls", 1) if method == "POST" else None
    # Reads cost 1, writes 50. Analytics has its own Google quota; counting it is strict.
    return ("general_units", 1 if method == "GET" else 50)


class GuardedHttp(httplib2.Http):
    """httplib2 client that checks and charges every request and never follows redirects."""

    def __init__(self, ledger: QuotaLedger, writes: bool = False) -> None:
        super().__init__(timeout=120 if writes else 30)
        self.writes = writes
        self.follow_redirects = False
        self.ledger = ledger

    def request(self, uri, method="GET", body=None, headers=None, *args, **kwargs):
        check_request(method, uri, headers, self.writes)
        cost = quota_cost(method, uri)
        if cost:
            self.ledger.charge(*cost)
        return super().request(uri, method, body, headers, *args, **kwargs)

    def _conn_request(self, conn, request_uri, method, body, headers):
        """httplib2 resends after some dropped connections; a write must go only once."""
        if method == "GET" or not self.writes or not request_uri.startswith(
            ("/youtube/", "/upload/youtube/")
        ):
            return super()._conn_request(conn, request_uri, method, body, headers)
        conn.close()  # start fresh rather than on a possibly stale connection
        send, sent = conn.request, []

        def send_once(*args, **kwargs):
            if sent:
                raise ConnectionError("Connection lost; the write is not resent")
            sent.append(True)
            return send(*args, **kwargs)

        conn.request = send_once
        try:
            return super()._conn_request(conn, request_uri, method, body, headers)
        finally:
            del conn.request


def build_service(
    api: str, version: str, credentials, ledger: QuotaLedger, writes: bool = False
):
    """Build a Google API client whose traffic goes through GuardedHttp."""
    http = google_auth_httplib2.AuthorizedHttp(credentials, http=GuardedHttp(ledger, writes))
    # static_discovery uses the API description shipped with the library: no fetch.
    return build(api, version, http=http, static_discovery=True, cache_discovery=False)


def execute(request) -> dict:
    """Run an API request, turning failures into short messages without credentials."""
    try:
        return request.execute()
    except RefreshError:
        raise AuthError(
            "The token has expired or was revoked. Run: yt-hands login "
            "(apps in Testing mode expire after 7 days)"
        ) from None
    except HttpError as exc:
        raise ApiError(f"Google API error {exc.resp.status}: {exc.reason}") from None
    except (GoogleAuthError, httplib2.HttpLib2Error, OSError) as exc:
        raise ApiError(f"Could not reach Google: {type(exc).__name__}") from None
