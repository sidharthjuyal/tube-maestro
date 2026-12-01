"""Dashboard logic without Streamlit, so it can be tested directly.

Everything that changes YouTube goes through the core library.
"""

from __future__ import annotations

from datetime import date, datetime, time

from .. import audit, auth, config, execute, plans, schedule, session
from ..errors import InputError, YtHandsError
from ..untrusted import KEY
from ..writes import common

APPROVAL = "dashboard-button"


def apply_plan(plan_id: str, profile_name: str) -> dict:
    """Execute a confirmed plan once. A second call for the same plan is refused."""
    limits = config.load_config().limits
    plan = execute.load_ready(plan_id, limits)
    if plan["profile"] != profile_name:
        raise InputError("This plan belongs to another profile. Switch profiles to apply it.")
    return execute.run(plan, session.connect_write(profile_name), "pending", APPROVAL)


def approve_later(plan_id: str, profile_name: str, moment: datetime, window: int) -> str:
    plan = execute.load_ready(plan_id, config.load_config().limits)
    if plan["profile"] != profile_name:
        raise InputError("This plan belongs to another profile.")
    auth.load_write_credentials(config.load_config().profile(profile_name))
    run_at = schedule.run_time(moment.isoformat(), window)
    return schedule.approve(plan, run_at, window)["run_at"]


def local_moment(day: date, clock: time) -> datetime:
    """A date and time picked on this computer, with its time zone attached."""
    return datetime.combine(day, clock).astimezone()


def utc_for(moment: datetime) -> str:
    return common.utc_text(moment)


def goes_public(plan: dict) -> bool:
    return any(
        item["changes"].get("privacy") == "public" or item["changes"].get("publish_at")
        for item in plan["items"]
    )


def diff_rows(plan: dict) -> list[dict]:
    """Before and after, with hidden characters spelled out."""
    rows = []
    for number, item in enumerate(plan["items"], 1):
        kind, before, changes = item["kind"], item["before"], item["changes"]
        base = {"#": number, "Change": kind, "Target": item["target"] or "(new)"}
        if kind == "playlist_remove":
            rows.append(
                base
                | {"Field": "video", "Before": plans.visible(before.get("video_id")),
                   "After": "removed from playlist (video kept)"}
            )
            continue
        fields = dict(changes)
        if kind == "upload":
            fields["privacy"] = "private"
        for name, value in fields.items():
            old = None if kind in ("upload", "playlist_add", "thumbnail") else before.get(name)
            rows.append(
                base | {"Field": name, "Before": plans.visible(old), "After": plans.visible(value)}
            )
    return rows


def warnings_for(plan: dict) -> list[str]:
    found: list[str] = []
    for item in plan["items"]:
        try:
            found += plans.KINDS[item["kind"]].check(item["before"], item["changes"])
        except YtHandsError as exc:
            found.append(str(exc))
    return list(dict.fromkeys(found))


def video_rows(videos: list[dict], report: dict | None) -> list[dict]:
    """Join the video list with the per-video analytics report."""
    watched = {}
    if report:
        for row in report["rows"]:
            record = dict(zip(report["columns"], row))
            watched[record["video"]] = record
    rows = []
    for video in videos:
        stats = watched.get(video["id"], {})
        rows.append(
            {
                "Title": video[KEY].get("title", ""),
                "Privacy": video.get("privacy"),
                "Published": (video.get("published") or "")[:10],
                "Views": video.get("views"),
                "Watch time (min)": stats.get("estimatedMinutesWatched"),
                "Avg view (s)": stats.get("averageViewDuration"),
                "ID": video["id"],
            }
        )
    return rows


def audit_rows(entries: list[dict]) -> list[dict]:
    rows = []
    for entry in reversed(entries):
        changes = entry.get("changes") or {}
        before = entry.get("before") or {}
        rows.append(
            {
                "Time (UTC)": entry.get("time", "")[:19].replace("T", " "),
                "Event": entry.get("event"),
                "Plan": entry.get("plan_id"),
                "Change": entry.get("kind", ""),
                "Target": entry.get("target") or "",
                "Before": plans.visible({k: before.get(k) for k in changes}) if changes else "",
                "After": plans.visible(changes) if changes else "",
                "Detail": plans.visible(entry["error"]) if entry.get("error") else "",
            }
        )
    return rows


def undoable_plans(entries: list[dict] | None = None) -> list[str]:
    """Plan IDs with at least one successful change, newest first."""
    entries = audit.entries() if entries is None else entries
    found = [e["plan_id"] for e in reversed(entries) if e.get("event") == "success"]
    return list(dict.fromkeys(found))


def split_list(text: str) -> list[str]:
    return [part.strip() for part in text.split(",") if part.strip()]


def changed_fields(current: dict, entered: dict) -> dict:
    """Only what the person actually edited, so untouched text is never rewritten."""
    result = {}
    for name, value in entered.items():
        old = current.get(name)
        if isinstance(value, str):
            value = value.replace("\r\n", "\n")
            if value == (old or "").replace("\r\n", "\n"):
                continue
        elif value == old:
            continue
        result[name] = value
    return result
