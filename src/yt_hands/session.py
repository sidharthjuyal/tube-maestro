"""A connection for one profile. Read-only unless connect_write is used."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from . import auth, config
from .google_api import build_service
from .quota import QuotaLedger


@dataclass
class Session:
    profile: config.Profile
    ledger: QuotaLedger
    youtube: Any
    analytics: Any


def connect(profile_name: str | None = None) -> Session:
    cfg = config.load_config()
    profile = cfg.profile(profile_name)
    ledger = QuotaLedger(cfg.limits)
    credentials = auth.load_read_credentials(profile)
    return Session(
        profile,
        ledger,
        build_service("youtube", "v3", credentials, ledger),
        build_service("youtubeAnalytics", "v2", credentials, ledger),
    )


def connect_write(profile_name: str | None = None) -> Session:
    """Used only to execute a confirmed or pre-approved plan, from the command line."""
    cfg = config.load_config()
    profile = cfg.profile(profile_name)
    ledger = QuotaLedger(cfg.limits)
    credentials = auth.load_write_credentials(profile)
    youtube = build_service("youtube", "v3", credentials, ledger, writes=True)
    return Session(profile, ledger, youtube, analytics=None)


def quota_status() -> dict:
    """Today's usage. Makes no API call."""
    return QuotaLedger(config.load_config().limits).status()
