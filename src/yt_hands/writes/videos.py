"""Video metadata, privacy and scheduled publishing."""

from __future__ import annotations

import re

from ..errors import InputError
from ..google_api import execute
from ..reads import check_video_ids
from . import common

SNIPPET = {
    "title": "title",
    "description": "description",
    "tags": "tags",
    "category_id": "categoryId",
    "language": "defaultLanguage",
    # Not changeable, but resent so that updating the snippet does not erase it.
    "audio_language": "defaultAudioLanguage",
}
STATUS = {
    "privacy": "privacyStatus",
    "publish_at": "publishAt",
    "embeddable": "embeddable",
    "license": "license",
    "public_stats": "publicStatsViewable",
}
CHANGEABLE = {"title", "description", "tags", "category_id", "language", "privacy", "publish_at"}


def validate(changes: dict) -> dict:
    common.only_fields(changes, CHANGEABLE)
    result = dict(changes)
    if "title" in result:
        result["title"] = common.text(result["title"], "title", 100, required=True)
    if "description" in result:
        value = common.text(result["description"], "description", 5000)
        if len(value.encode("utf-8")) > 5000:
            raise InputError("description is over 5000 bytes")
        result["description"] = value
    if "tags" in result:
        tags = result["tags"]
        if not isinstance(tags, list):
            raise InputError("tags must be a list")
        tags = [common.text(tag, "tag", 100, required=True) for tag in tags]
        # YouTube counts separating commas, and quotes around tags containing spaces.
        length = sum(len(t) + (2 if " " in t else 0) for t in tags) + max(len(tags) - 1, 0)
        if length > 500 or any("," in tag for tag in tags):
            raise InputError("tags must not contain commas and are limited to 500 characters")
        result["tags"] = tags
    if "category_id" in result and not re.fullmatch(r"\d{1,3}", str(result["category_id"])):
        raise InputError("category_id must be a number")
    # None restores "not set" during undo.
    if result.get("language") is not None:
        result["language"] = common.language(result["language"])
    if "privacy" in result:
        result["privacy"] = common.privacy(result["privacy"])
    if result.get("publish_at") is not None:
        result["publish_at"] = common.utc_text(
            common.parse_time(result["publish_at"], "publish_at")
        )
    return result


def snapshot(session, video_id: str) -> dict:
    """Current writable state. Refuses videos that are not on the profile's channel."""
    check_video_ids([video_id])
    items = execute(session.youtube.videos().list(part="snippet,status", id=video_id)).get(
        "items", []
    )
    if not items:
        raise InputError(f"Video {video_id} was not found")
    if items[0].get("snippet", {}).get("channelId") != session.profile.channel_id:
        raise InputError(f"Video {video_id} is not on this profile's channel")
    return from_resource(items[0])


def from_resource(resource: dict) -> dict:
    snippet, status = resource.get("snippet", {}), resource.get("status", {})
    state = {name: snippet.get(key) for name, key in SNIPPET.items()}
    state.update({name: status.get(key) for name, key in STATUS.items()})
    state["description"] = state["description"] or ""
    state["tags"] = state["tags"] or []
    return state


def check(before: dict, changes: dict) -> list[str]:
    """Rules that depend on current state. Returns warnings for the person confirming."""
    after = {**before, **changes}
    warnings = []
    if changes.get("publish_at"):
        if after["privacy"] != "private":
            raise InputError("A scheduled video must be private")
        common.require_future(changes["publish_at"])
        warnings.append(
            f"YouTube will make this video PUBLIC at {changes['publish_at']}. "
            "This works only for a video that was never published."
        )
    elif after["privacy"] != "private" and after.get("publish_at"):
        raise InputError("Remove the schedule when making the video public or unlisted")
    if changes.get("privacy") == "public":
        warnings.append("This makes the video PUBLIC.")
    if before.get("publish_at") and "publish_at" in changes and not changes["publish_at"]:
        warnings.append("This cancels the scheduled publish time.")
    return warnings


def build(session, video_id: str, before: dict, changes: dict):
    after = {**before, **changes}
    body: dict = {"id": video_id}
    for part, mapping in (("snippet", SNIPPET), ("status", STATUS)):
        if any(name in changes for name in mapping):
            body[part] = {
                key: after[name] for name, key in mapping.items() if after.get(name) is not None
            }
    parts = ",".join(key for key in body if key != "id")
    return session.youtube.videos().update(part=parts, body=body)
