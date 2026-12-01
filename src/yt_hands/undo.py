"""Plan the reverse of an executed plan, from the audit log. Undo is confirmed like any write."""

from __future__ import annotations

from datetime import datetime, timezone

from . import audit, plans
from .errors import InputError, PlanError
from .session import Session
from .writes import KINDS, common, playlists


def _restore(session: Session, entry: dict) -> tuple[dict | None, list[str]]:
    """The item that reverses one logged success, plus notes for the person."""
    kind, before, changes = entry["kind"], entry["before"], entry["changes"]
    result = entry.get("result", {})

    if kind == "playlist_add":
        playlist, video = before["playlist_id"], before["video_id"]
        for found in playlists.entries(session, playlist, video):
            if found["item_id"] == result.get("result_id"):
                item = {"kind": "playlist_remove", "target": found["item_id"],
                        "before": found["state"], "changes": {}}
                return item, []
        return None, [f"{video} is no longer in the playlist."]

    if kind == "playlist_remove":
        playlist, video = before["playlist_id"], before["video_id"]
        if playlists.entries(session, playlist, video):
            return None, [f"{video} is already back in the playlist."]
        changes = {"video_id": video}
        if before.get("note"):
            changes["note"] = before["note"]
        item = {"kind": "playlist_add", "target": playlist,
                "before": {"playlist_id": playlist, "video_id": video, "present": False},
                "changes": changes}
        return item, ["The video is added back at the default position."]

    if kind == "thumbnail":
        return None, ["A thumbnail cannot be restored here; set it in YouTube Studio."]

    if kind == "upload":
        # Nothing is deleted: an upload is kept private and any schedule is cancelled.
        target, kind = result.get("result_id"), "video"
        restore = {"privacy": "private", "publish_at": None}
        notes = ["An uploaded video cannot be removed here; it is kept private."]
    elif kind == "playlist_create":
        # Nothing is ever deleted, so a created playlist is hidden instead.
        target = result.get("result_id")
        restore = {"privacy": "private"}
        notes = ["A new playlist cannot be removed here; it is set to private."]
        kind = "playlist"
    else:
        target = entry["target"]
        # A field that was unset is cleared: None where the API allows it, else empty text.
        restore = {
            name: "" if before.get(name) is None and name not in ("publish_at", "language")
            else before.get(name)
            for name in changes
        }
        notes = []
        when = restore.get("publish_at")
        if when and common.parse_time(when) <= datetime.now(timezone.utc):
            restore["publish_at"] = None
            notes.append(
                f"The old schedule ({when}) has passed, so it is not restored: "
                "restoring it would publish at once."
            )

    current = KINDS[kind].current(session, target, None)
    differing = {name: value for name, value in restore.items() if current.get(name) != value}
    differing = {k: v for k, v in differing.items() if not (v == "" and current.get(k) is None)}
    if not differing:
        return None, notes + [f"{target} already has the old values."]
    expected = entry.get("after", {})
    edited = [n for n in differing if n in expected and current.get(n) != expected[n]
              and n != "publish_at"]
    if edited:
        notes.append(
            f"{target}: {', '.join(edited)} changed again after that plan; undo overwrites it."
        )
    return {"kind": kind, "target": target, "before": current, "changes": differing}, notes


def plan_undo(session: Session, plan_id: str) -> dict:
    plans.file_for(plan_id, "used")  # validates the ID
    done = audit.entries(plan_id)
    successes = [entry for entry in done if entry["event"] == "success"]
    if not successes:
        raise PlanError(f"The audit log has no successful change for plan {plan_id}")
    if successes[0].get("channel_id") != session.profile.channel_id:
        raise InputError("That plan was for a different channel")
    items, notes = [], []
    if any(entry["event"] == "unknown" for entry in done):
        notes.append("One change of that plan had an unknown result and is not undone here.")
    for entry in reversed(successes):
        item, more = _restore(session, entry)
        notes += more
        if item:
            items.append(item)
    if not items:
        raise PlanError("Nothing to undo. " + " ".join(notes))
    note = f"Undo of {plan_id}. " + " ".join(notes)
    return plans._create(session, "undo", items, note.strip())
