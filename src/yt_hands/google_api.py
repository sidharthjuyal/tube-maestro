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

# (method, host, path, exact). Later phases add write rules one method and path at a time.
ALLOWED: tuple[tuple[str, str, str, bool], ...] = (
    ("GET", "youtube.googleapis.com", "/youtube/v3/", False),
    ("GET", "www.googleapis.com", "/youtube/v3/", False),
    ("GET", "youtubeanalytics.googleapis.com", "/v2/", False),
    ("POST", "oauth2.googleapis.com", "/token", True),
)


def check_request(method: str, url: str, headers: dict | None = None) -> None:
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

    for allowed_method, host, path, exact in ALLOWED:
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
    # Reads cost 1. Analytics has its own Google quota; counting it here is deliberately strict.
    return ("general_units", 1)


class GuardedHttp(httplib2.Http):
    """httplib2 client that checks and charges every request and never follows redirects."""

    def __init__(self, ledger: QuotaLedger) -> None:
        super().__init__(timeout=30)
        self.follow_redirects = False
        self.ledger = ledger

    def request(self, uri, method="GET", body=None, headers=None, *args, **kwargs):
        check_request(method, uri, headers)
        cost = quota_cost(method, uri)
        if cost:
            self.ledger.charge(*cost)
        return super().request(uri, method, body, headers, *args, **kwargs)


def build_service(api: str, version: str, credentials, ledger: QuotaLedger):
    """Build a Google API client whose traffic goes through GuardedHttp."""
    http = google_auth_httplib2.AuthorizedHttp(credentials, http=GuardedHttp(ledger))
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
