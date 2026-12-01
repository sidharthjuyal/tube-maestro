"""OAuth login, OS keyring storage and channel verification.

Read and write tokens are separate keyring entries. Nothing secret is written to disk.
"""

from __future__ import annotations

import json
from pathlib import Path

import keyring
from google.oauth2.credentials import Credentials
from google_auth_oauthlib.flow import InstalledAppFlow

from .config import Profile, load_config
from .errors import AuthError
from .google_api import AUTH_URI, TOKEN_URI, build_service, execute
from .quota import QuotaLedger

SERVICE = "yt-hands"
CLIENT_ENTRY = "oauth-client"
READ_SCOPES = (
    "https://www.googleapis.com/auth/youtube.readonly",
    "https://www.googleapis.com/auth/yt-analytics.readonly",
)
# One scope covers every supported write. Google offers none that edits without also
# permitting deletion, so "no delete" is enforced by the network layer.
WRITE_SCOPES = ("https://www.googleapis.com/auth/youtube",)
# Windows Credential Manager rejects large entries, so stay well below its limit.
MAX_ENTRY_CHARS = 1200
SECURE_BACKENDS = (
    "keyring.backends.Windows",
    "keyring.backends.macOS",
    "keyring.backends.SecretService",
    "keyring.backends.libsecret",
    "keyring.backends.kwallet",
)


def _is_secure(backend) -> bool:
    module = type(backend).__module__
    if module == "keyring.backends.chainer":
        chained = list(backend.backends)
        return bool(chained) and all(_is_secure(item) for item in chained)
    return module in SECURE_BACKENDS


def require_secure_keyring() -> str:
    backend = keyring.get_keyring()
    if not _is_secure(backend):
        raise AuthError(
            f"Refusing to use keyring backend {type(backend).__module__}: "
            "only the operating system's credential store is allowed"
        )
    return type(backend).__name__


def _save(entry: str, payload: dict) -> None:
    require_secure_keyring()
    text = json.dumps(payload, separators=(",", ":"))
    if len(text) > MAX_ENTRY_CHARS:
        raise AuthError("Credential is too large for the OS credential store")
    keyring.set_password(SERVICE, entry, text)


def _load(entry: str) -> dict | None:
    require_secure_keyring()
    text = keyring.get_password(SERVICE, entry)
    if text is None:
        return None
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        raise AuthError(f"Keyring entry {entry!r} is corrupt. Remove it and set it up again.") from None


def _entry(profile: Profile, access: str) -> str:
    return f"token:{profile.token_name}:{access}"


def import_client(path: Path) -> None:
    """Move the desktop client's ID and secret into the keyring.

    Endpoint URLs in the file are ignored so a tampered file cannot redirect credentials.
    """
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        installed = data["installed"]
        client_id = installed["client_id"]
        client_secret = installed["client_secret"]
    except (OSError, ValueError, KeyError, TypeError):
        # The cause is dropped on purpose: it can quote the file's contents.
        raise AuthError("Not a readable 'Desktop app' OAuth client JSON file") from None
    if not (
        isinstance(client_id, str)
        and client_id.endswith(".apps.googleusercontent.com")
        and isinstance(client_secret, str)
        and client_secret
    ):
        raise AuthError("The client file has an unexpected client_id or client_secret")
    _save(CLIENT_ENTRY, {"client_id": client_id, "client_secret": client_secret})


def _client() -> dict:
    client = _load(CLIENT_ENTRY)
    if client is None:
        raise AuthError("No OAuth client stored. Run: yt-hands client import <downloaded.json>")
    return client


def has_client() -> bool:
    return _load(CLIENT_ENTRY) is not None


def has_token(profile: Profile, access: str = "read") -> bool:
    return _load(_entry(profile, access)) is not None


def fetch_authorized_channels(credentials) -> list[dict]:
    """Channels the credentials are bound to (costs 1 quota unit)."""
    ledger = QuotaLedger(load_config().limits)
    youtube = build_service("youtube", "v3", credentials, ledger)
    response = execute(youtube.channels().list(part="id,snippet", mine=True))
    return response.get("items", [])


def require_channel(profile: Profile, channels: list[dict]) -> str:
    """Return the channel title, or refuse if the token is not for this profile."""
    if len(channels) == 1 and channels[0].get("id") == profile.channel_id:
        return channels[0].get("snippet", {}).get("title", "")
    found = ", ".join(
        f"{c.get('id')} (title, untrusted: {c.get('snippet', {}).get('title', '')!r})"
        for c in channels
    )
    raise AuthError(
        f"Channel mismatch for profile {profile.name!r}.\n"
        f"  expected: {profile.channel_id}\n"
        f"  authorized: {found or 'no channel'}\n"
        "Log in again and pick the Brand Account channel in Google's chooser."
    )


def _login(profile: Profile, access: str, scopes: tuple[str, ...]) -> str:
    client = _client()
    flow = InstalledAppFlow.from_client_config(
        {"installed": {**client, "auth_uri": AUTH_URI, "token_uri": TOKEN_URI}},
        scopes=list(scopes),
    )
    try:
        credentials = flow.run_local_server(
            host="127.0.0.1",
            port=0,
            timeout_seconds=300,
            prompt="consent select_account",
            success_message="Login received. Return to the terminal to see the result.",
        )
    except Warning:
        raise AuthError(
            "Google granted different permissions than requested. "
            "Log in again and allow exactly the permissions shown."
        ) from None
    except Exception as exc:
        raise AuthError(f"Login failed: {type(exc).__name__}") from None

    if set(credentials.granted_scopes or ()) != set(scopes):
        raise AuthError(f"The granted permissions are not exactly the {access} set. Nothing stored.")
    if not credentials.refresh_token:
        raise AuthError("Google returned no refresh token. Nothing stored.")

    title = require_channel(profile, fetch_authorized_channels(credentials))
    _save(
        _entry(profile, access),
        {"refresh_token": credentials.refresh_token, "channel_id": profile.channel_id},
    )
    return title


def login_read(profile: Profile) -> str:
    """Browser login for the read-only token. Returns the channel title."""
    return _login(profile, "read", READ_SCOPES)


def enable_write(profile: Profile) -> str:
    """Browser login for the separate write token. Returns the channel title."""
    return _login(profile, "write", WRITE_SCOPES)


def _credentials(profile: Profile, access: str, scopes: tuple[str, ...], missing: str):
    token = _load(_entry(profile, access))
    if token is None:
        raise AuthError(missing)
    if token.get("channel_id") != profile.channel_id:
        raise AuthError("The stored token belongs to a different channel ID. Log in again.")
    client = _client()
    return Credentials(
        token=None,
        refresh_token=token["refresh_token"],
        token_uri=TOKEN_URI,
        client_id=client["client_id"],
        client_secret=client["client_secret"],
        scopes=list(scopes),
    )


def load_read_credentials(profile: Profile) -> Credentials:
    return _credentials(
        profile, "read", READ_SCOPES,
        f"Not logged in. Run: yt-hands login --profile {profile.name}",
    )


def load_write_credentials(profile: Profile) -> Credentials:
    return _credentials(
        profile, "write", WRITE_SCOPES,
        f"Write access is not enabled. Run: yt-hands enable-write --profile {profile.name}",
    )


def verify_channel(profile: Profile) -> str:
    """Live check that the stored token still matches the profile's channel."""
    return require_channel(profile, fetch_authorized_channels(load_read_credentials(profile)))


def logout(profile: Profile, access: str = "read") -> bool:
    """Remove a local token. Does not revoke access at Google."""
    if not has_token(profile, access):
        return False
    keyring.delete_password(SERVICE, _entry(profile, access))
    return True
