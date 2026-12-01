"""YouTube Analytics reports for the profile's own channel (no revenue data)."""

from __future__ import annotations

from datetime import date, datetime, timedelta

from .errors import InputError
from .google_api import execute
from .quota import PACIFIC
from .reads import check_video_ids
from .session import Session

TOTALS = "views,estimatedMinutesWatched,averageViewDuration,subscribersGained,subscribersLost"

# Metric and dimension combinations from the official channel reports page.
REPORTS: dict[str, dict] = {
    "totals": {"metrics": TOTALS},
    "videos": {
        "dimensions": "video",
        "metrics": "views,estimatedMinutesWatched,averageViewDuration",
        "sort": "-estimatedMinutesWatched",
        "maxResults": 200,
    },
    "daily": {"dimensions": "day", "metrics": TOTALS, "sort": "day"},
    "traffic": {
        "dimensions": "insightTrafficSourceType",
        "metrics": "views,estimatedMinutesWatched",
        "sort": "-views",
    },
    "geography": {
        "dimensions": "country",
        "metrics": "views,estimatedMinutesWatched,averageViewDuration,subscribersGained",
        "sort": "-views",
        "maxResults": 25,
    },
}


def _date(value: str, name: str) -> date:
    try:
        if len(value) != 10:
            raise ValueError
        return date.fromisoformat(value)
    except ValueError:
        raise InputError(f"{name} must be a date like 2026-11-30") from None


def date_range(start: str | None, end: str | None, days: int) -> tuple[date, date]:
    if not 1 <= days <= 3650:
        raise InputError("days must be between 1 and 3650")
    last = _date(end, "end") if end else datetime.now(PACIFIC).date() - timedelta(days=1)
    first = _date(start, "start") if start else last - timedelta(days=days - 1)
    if first > last:
        raise InputError("start must not be after end")
    return first, last


def report(
    session: Session,
    kind: str = "totals",
    start: str | None = None,
    end: str | None = None,
    days: int = 28,
    video_ids: list[str] | None = None,
) -> dict:
    """Run one report (1 unit). Defaults to the 28 days ending yesterday."""
    if kind not in REPORTS:
        raise InputError(f"report must be one of: {', '.join(REPORTS)}")
    first, last = date_range(start, end, days)
    request = {
        # Naming the channel makes Google refuse a token that belongs to another one.
        "ids": f"channel=={session.profile.channel_id}",
        "startDate": first.isoformat(),
        "endDate": last.isoformat(),
        **REPORTS[kind],
    }
    if video_ids and kind == "videos":
        raise InputError("The videos report ranks videos and takes no video filter")
    if video_ids:
        request["filters"] = f"video=={','.join(check_video_ids(video_ids))}"
    response = execute(session.analytics.reports().query(**request))
    notes = [
        "Data lags 48-72 hours, so the latest days may be missing.",
        "Google can leave out rows with very low counts.",
    ]
    if video_ids:
        notes.append("With a video filter, subscriber counts cover the watch page only.")
    return {
        "report": kind,
        "start": request["startDate"],
        "end": request["endDate"],
        "videos": video_ids or "all",
        "columns": [column["name"] for column in response.get("columnHeaders", [])],
        "rows": response.get("rows", []),
        "notes": notes,
    }
