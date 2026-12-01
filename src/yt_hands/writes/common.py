"""Shared validation for write inputs.

A "state" is a flat dict of one resource's writable fields. A plan item stores the
state before, plus the changes; request bodies are built from those at execution time.
"""

from __future__ import annotations

import re
import unicodedata
from datetime import datetime, timedelta, timezone

from ..errors import InputError
from ..untrusted import KEEP

PRIVACY = ("public", "unlisted", "private")
LANGUAGE = re.compile(r"[A-Za-z]{2,3}(-[A-Za-z0-9]{2,8}){0,3}")
PLAYLIST_ID = re.compile(r"[0-9A-Za-z_-]{12,64}")
MIN_LEAD = timedelta(minutes=2)


def is_hidden(char: str) -> bool:
    return char not in KEEP and unicodedata.category(char) in ("Cc", "Cf", "Cs", "Co", "Cn")


def text(value: object, name: str, limit: int, *, required: bool = False, brackets=False) -> str:
    if not isinstance(value, str):
        raise InputError(f"{name} must be text")
    value = value.replace("\r\n", "\n")
    if required and not value.strip():
        raise InputError(f"{name} must not be empty")
    if len(value) > limit:
        raise InputError(f"{name} is {len(value)} characters; the limit is {limit}")
    if any(is_hidden(char) for char in value):
        raise InputError(f"{name} contains invisible or control characters")
    if not brackets and ("<" in value or ">" in value):
        raise InputError(f"{name} must not contain < or >")
    return value


def language(value: object) -> str:
    if not isinstance(value, str) or not LANGUAGE.fullmatch(value):
        raise InputError("language must be a code such as en, hi or en-IN")
    return value


def privacy(value: object) -> str:
    if value not in PRIVACY:
        raise InputError(f"privacy must be one of: {', '.join(PRIVACY)}")
    return value


def playlist_id(value: object) -> str:
    if not isinstance(value, str) or not PLAYLIST_ID.fullmatch(value):
        raise InputError("Not a playlist ID")
    return value


def parse_time(value: object, name: str = "time") -> datetime:
    """ISO 8601. Without an offset it means this computer's local time."""
    try:
        parsed = datetime.fromisoformat(str(value).strip())
        if len(str(value).strip()) < 16:
            raise ValueError
    except ValueError:
        raise InputError(f"{name} must look like 2026-12-05T18:00 or add +05:30") from None
    return parsed.astimezone(timezone.utc)


def utc_text(moment: datetime) -> str:
    return moment.astimezone(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def require_future(value: str, name: str = "publish_at") -> None:
    """A past publishAt makes YouTube publish immediately, so refuse it."""
    if parse_time(value, name) < datetime.now(timezone.utc) + MIN_LEAD:
        raise InputError(f"{name} must be at least 2 minutes in the future")


def only_fields(changes: dict, allowed: set[str]) -> None:
    unknown = sorted(set(changes) - allowed)
    if unknown:
        raise InputError(f"These fields cannot be changed here: {', '.join(unknown)}")
