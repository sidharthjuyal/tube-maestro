"""Step one of every write: build a plan, store it and show it. Needs read access only.

A plan stores each target's state before and the requested changes. Execution builds the
request from those two, so what is shown for confirmation is what gets sent.
"""

from __future__ import annotations

import json
import os
import re
import secrets
from datetime import datetime, timedelta, timezone
from pathlib import Path

from .config import Limits, home_dir
from .errors import InputError, PlanError
from .reads import check_video_ids
from .session import Session
from .writes import KINDS, common, media, playlists

PLAN_ID = re.compile(r"[0-9a-f]{12}")
LIFETIME = timedelta(hours=24)
STATES = ("pending", "scheduled", "used")


def folder(state: str) -> Path:
    return home_dir() / "plans" / state


def file_for(plan_id: str, state: str) -> Path:
    if not PLAN_ID.fullmatch(plan_id):
        raise InputError("A plan ID is 12 characters of 0-9 and a-f")
    return folder(state) / f"{plan_id}.json"


def save(plan: dict, state: str = "pending") -> None:
    target = file_for(plan["plan_id"], state)
    target.parent.mkdir(parents=True, exist_ok=True)
    temporary = target.with_suffix(".tmp")
    temporary.write_text(json.dumps(plan, ensure_ascii=False, indent=1), encoding="utf-8")
    os.replace(temporary, target)


def validate(plan: dict, limits: Limits) -> None:
    """Re-check a stored plan, which may have been edited since it was written."""
    try:
        items = plan["items"]
        if not PLAN_ID.fullmatch(plan["plan_id"]) or not items:
            raise ValueError
        for name in ("action", "profile", "channel_id", "expires"):
            if not isinstance(plan[name], str):
                raise ValueError
        common.parse_time(plan["expires"])
        if len(items) > limits.batch_cap:
            raise PlanError(
                f"{len(items)} changes exceed the batch cap of {limits.batch_cap}. Split them up."
            )
        for item in items:
            kind = KINDS[item["kind"]]
            if kind.validate(item["changes"]) != item["changes"]:
                raise ValueError
            before, target = item["before"], item["target"]
            if not isinstance(before, dict) or not (target is None or isinstance(target, str)):
                raise ValueError
            # What is shown for a playlist change must be what gets sent.
            if item["kind"] in ("upload", "thumbnail") and before["file"] != item["changes"]["file"]:
                raise ValueError
            if item["kind"] == "playlist_add" and (before["playlist_id"], before["video_id"]) != (
                target,
                item["changes"]["video_id"],
            ):
                raise ValueError
    except (KeyError, TypeError, ValueError, AttributeError, InputError):
        raise PlanError("The stored plan is damaged or was edited. Make a new one.") from None


def load(plan_id: str, state: str = "pending") -> dict:
    target = file_for(plan_id, state)
    try:
        return json.loads(target.read_text(encoding="utf-8"))
    except FileNotFoundError:
        raise PlanError(
            f"No {state} plan {plan_id}. Plans run once; make a new one if needed."
        ) from None
    except ValueError:
        raise PlanError("The stored plan is damaged. Make a new one.") from None


def move(plan_id: str, source: str, destination: str) -> None:
    """Atomically claim a plan, so that it can be used only once."""
    target = file_for(plan_id, destination)
    target.parent.mkdir(parents=True, exist_ok=True)
    try:
        os.rename(file_for(plan_id, source), target)
    except OSError:
        raise PlanError(f"Plan {plan_id} was already used or cancelled") from None


def expired(plan: dict) -> bool:
    return datetime.now(timezone.utc) > common.parse_time(plan["expires"])


def listing(state: str = "pending") -> list[dict]:
    result = []
    for path in sorted(folder(state).glob("*.json")):
        try:
            result.append(json.loads(path.read_text(encoding="utf-8")))
        except (OSError, ValueError):
            continue
    return result


def cost(plan: dict) -> dict:
    kinds = [KINDS[item["kind"]] for item in plan["items"]]
    writes = sum(kind.write_units for kind in kinds)
    checks = 1 + sum(kind.read_cost for kind in kinds)
    return {
        "write_units": writes,
        "check_units": checks,
        "total_units": writes + checks,
        "upload_calls": sum(kind.upload_calls for kind in kinds),
    }


def _create(session: Session, action: str, items: list[dict], note: str | None = None) -> dict:
    now = datetime.now(timezone.utc)
    for item in items:
        kind = KINDS[item["kind"]]
        item["changes"] = kind.validate(item["changes"])
        kind.check(item["before"], item["changes"])  # refuse impossible plans early
    plan = {
        "plan_id": secrets.token_hex(6),
        "action": action,
        "profile": session.profile.name,
        "channel_id": session.profile.channel_id,
        "created": common.utc_text(now),
        "expires": common.utc_text(now + LIFETIME),
        "items": items,
    }
    if note:
        plan["note"] = note
    validate(plan, session.ledger.limits)
    save(plan)
    return plan


def _check_batch(session: Session, count: int) -> None:
    # Checked before any API call so an oversized request costs nothing.
    cap = session.ledger.limits.batch_cap
    if not 1 <= count <= cap:
        raise PlanError(f"A plan can hold 1 to {cap} changes (batch cap); got {count}")


def _update_item(session: Session, kind: str, target: str, changes: dict) -> dict:
    changes = KINDS[kind].validate(changes)
    before = KINDS[kind].current(session, target, None)
    changed = {name: value for name, value in changes.items() if before.get(name) != value}
    if not changed:
        raise InputError(f"Nothing to change on {target}: it already has these values")
    return {"kind": kind, "target": target, "before": before, "changes": changed}


def video_update(session: Session, video_id: str, **changes) -> dict:
    """Title, description, tags, category or language. Never privacy."""
    changes = {name: value for name, value in changes.items() if value is not None}
    common.only_fields(changes, {"title", "description", "tags", "category_id", "language"})
    return _create(session, "video_update", [_update_item(session, "video", video_id, changes)])


def privacy(session: Session, video_ids: list[str], value: str) -> dict:
    """Change privacy. Setting private also cancels any scheduled publish time."""
    common.privacy(value)
    ids = check_video_ids(video_ids)
    _check_batch(session, len(ids))
    changes = {"privacy": value, "publish_at": None}
    items = [_update_item(session, "video", video_id, changes) for video_id in ids]
    return _create(session, "privacy", items)


def soft_delete(session: Session, video_ids: list[str]) -> dict:
    """'Delete' means set private. Nothing is removed and undo restores the old state."""
    plan = privacy(session, video_ids, "private")
    plan["action"] = "soft_delete"
    save(plan)
    return plan


def publish_at(session: Session, video_id: str, when: str) -> dict:
    """Let YouTube publish a private video at a time. This computer can be off then."""
    moment = common.utc_text(common.parse_time(when, "publish_at"))
    common.require_future(moment)
    item = _update_item(
        session, "video", video_id, {"privacy": "private", "publish_at": moment}
    )
    return _create(session, "publish_at", [item])


def playlist_create(
    session: Session, title: str, description: str = "", privacy: str = "private"
) -> dict:
    item = {
        "kind": "playlist_create",
        "target": None,
        "before": {},
        "changes": {"title": title, "description": description, "privacy": privacy},
    }
    return _create(session, "playlist_create", [item])


def playlist_update(session: Session, playlist: str, **changes) -> dict:
    changes = {name: value for name, value in changes.items() if value is not None}
    item = _update_item(session, "playlist", playlist, changes)
    return _create(session, "playlist_update", [item])


def playlist_add(session: Session, playlist: str, video_ids: list[str]) -> dict:
    ids = check_video_ids(video_ids)
    _check_batch(session, len(ids))
    playlists.snapshot(session, playlist)
    items = []
    for video_id in ids:
        if playlists.entries(session, playlist, video_id):
            raise InputError(f"Video {video_id} is already in the playlist")
        before = {"playlist_id": playlist, "video_id": video_id, "present": False}
        changes = {"video_id": video_id}
        items.append(
            {"kind": "playlist_add", "target": playlist, "before": before, "changes": changes}
        )
    return _create(session, "playlist_add", items)


def playlist_remove(session: Session, playlist: str, video_ids: list[str]) -> dict:
    ids = check_video_ids(video_ids)
    _check_batch(session, len(ids))
    playlists.snapshot(session, playlist)
    items = []
    for video_id in ids:
        found = playlists.entries(session, playlist, video_id)
        if not found:
            raise InputError(f"Video {video_id} is not in the playlist")
        items += [
            {
                "kind": "playlist_remove",
                "target": entry["item_id"],
                "before": entry["state"],
                "changes": {},
            }
            for entry in found
        ]
    return _create(session, "playlist_remove", items)


def channel_update(session: Session, **changes) -> dict:
    changes = {name: value for name, value in changes.items() if value is not None}
    item = _update_item(session, "channel", session.profile.channel_id, changes)
    return _create(session, "channel_update", [item])


def upload(session: Session, file: str, title: str, made_for_kids: bool, **options) -> dict:
    """A new video. It is always uploaded as private."""
    changes = {"file": file, "title": title, "made_for_kids": made_for_kids}
    changes.update({name: value for name, value in options.items() if value is not None})
    changes = KINDS["upload"].validate(changes)
    before = {"file": changes["file"], **media.fingerprint(changes["file"], "video")}
    item = {"kind": "upload", "target": None, "before": before, "changes": changes}
    return _create(session, "upload", [item])


def thumbnail(session: Session, video_id: str, file: str) -> dict:
    changes = KINDS["thumbnail"].validate({"file": file})
    check_video_ids([video_id])
    before = media.current_thumbnail(session, video_id, changes["file"])
    item = {"kind": "thumbnail", "target": video_id, "before": before, "changes": changes}
    return _create(session, "thumbnail", [item])


def visible(value: object) -> str:
    """Render a value for review, spelling out characters that could hide text."""
    text = json.dumps(value, ensure_ascii=False)
    return "".join(
        f"\\u{{{ord(char):04x}}}" if common.is_hidden(char) else char for char in text
    )


def render(plan: dict) -> str:
    units = cost(plan)
    lines = [
        f"Plan {plan['plan_id']}  {plan['action']}  profile {plan['profile']} "
        f"({plan['channel_id']})",
        f"Quota: {units['total_units']} units "
        f"({units['write_units']} writes, {units['check_units']} checks)"
        + (f" plus {units['upload_calls']} upload" if units["upload_calls"] else ""),
    ]
    if plan.get("note"):
        lines.append(f"Note: {plan['note']}")
    for number, item in enumerate(plan["items"], 1):
        before, changes = item["before"], item["changes"]
        label = before.get("title") or before.get("video_id")
        lines.append(
            f"{number}. {item['kind']} {item['target'] or '(new)'}"
            + (f"  {visible(label)}" if label else "")
        )
        if item["kind"] == "playlist_add":
            lines.append(f"   add video {visible(changes['video_id'])}")
        elif item["kind"] == "playlist_remove":
            lines.append(
                f"   remove video {visible(before['video_id'])} from playlist "
                f"{visible(before['playlist_id'])} (position {visible(before.get('position'))})"
            )
        elif item["kind"] in ("upload", "thumbnail"):
            for name, value in changes.items():
                lines.append(f"   {name}: {visible(value)}")
            if item["kind"] == "upload":
                lines.append('   privacy: "private"')
            lines.append(
                f"   file size {before.get('size')} bytes, "
                f"sha256 {str(before.get('sha256'))[:16]}"
            )
        else:
            for name, value in changes.items():
                lines.append(f"   {name}: {visible(before.get(name))} -> {visible(value)}")
        # Recomputed here, so editing the stored file cannot hide a warning.
        try:
            warnings = KINDS[item["kind"]].check(before, changes)
        except InputError as exc:
            warnings = [str(exc)]
        lines += [f"   WARNING: {warning}" for warning in warnings]
    return "\n".join(lines)
