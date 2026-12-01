"""Progress towards YouTube Partner Program thresholds, read from monetization.yaml."""

from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from pathlib import Path

import yaml

from .config import home_dir
from .errors import ConfigError
from .quota import PACIFIC

PACKAGED = Path(__file__).with_name("monetization.yaml")
REQUIREMENTS = {
    "subscribers": "Subscribers",
    "watch_hours": "Watch hours (upper-bound estimate)",
    "public_uploads_90_days": "Public uploads in the last 90 days",
}


def today() -> date:
    return datetime.now(PACIFIC).date()


def load_thresholds(path: Path | None = None) -> dict:
    if path is None:
        override = home_dir() / "monetization.yaml"
        path = override if override.exists() else PACKAGED
    try:
        data = yaml.safe_load(path.read_text(encoding="utf-8"))
        date.fromisoformat(data["last_verified"])
        int(data["watch_hours_window_days"])
        for tier in data["tiers"].values():
            tier["name"]
            for version in tier["versions"]:
                date.fromisoformat(version["from"])
                for key in REQUIREMENTS:
                    if key in version and not (
                        isinstance(version[key], int) and version[key] > 0
                    ):
                        raise ValueError(key)
    except (OSError, yaml.YAMLError, KeyError, TypeError, ValueError, AttributeError):
        raise ConfigError(f"Invalid monetization thresholds file: {path}") from None
    return data


def public_uploads_since(videos: list[dict], days: int = 90) -> int:
    since = datetime.now(timezone.utc) - timedelta(days=days)
    return sum(
        1
        for video in videos
        if video.get("privacy") == "public"
        and video.get("published")
        and datetime.fromisoformat(video["published"].replace("Z", "+00:00")) >= since
    )


def progress(thresholds: dict, have: dict, on: date | None = None) -> list[dict]:
    """For each tier: current requirements, how far along, and any upcoming change."""
    on = on or today()
    result = []
    for tier in thresholds["tiers"].values():
        versions = sorted(tier["versions"], key=lambda v: v["from"])
        started = [v for v in versions if date.fromisoformat(v["from"]) <= on]
        if not started:
            continue
        current = started[-1]
        rows = [
            {
                "requirement": label,
                "have": have.get(key, 0),
                "need": current[key],
                "fraction": min(have.get(key, 0) / current[key], 1.0),
            }
            for key, label in REQUIREMENTS.items()
            if key in current
        ]
        result.append(
            {
                "name": tier["name"],
                "requirements": rows,
                "met": all(row["fraction"] >= 1 for row in rows),
                "shorts_alternative": current.get("shorts_views_alternative"),
                "upcoming": [v for v in versions if date.fromisoformat(v["from"]) > on],
                "notes": tier.get("notes", []),
            }
        )
    return result
