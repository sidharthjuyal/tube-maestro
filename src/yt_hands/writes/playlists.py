"""Playlists: create, update, add and remove videos.

Removing a video uses playlistItems.delete, the only delete this toolkit allows.
It removes the playlist entry; the video itself is not touched.
"""

from __future__ import annotations

from ..errors import InputError
from ..google_api import execute
from ..reads import check_video_ids
from . import common

CHANGEABLE = {"title", "description", "language", "privacy"}


def validate(changes: dict) -> dict:
    common.only_fields(changes, CHANGEABLE)
    result = dict(changes)
    if "title" in result:
        result["title"] = common.text(result["title"], "title", 150, required=True)
    if "description" in result:
        result["description"] = common.text(result["description"], "description", 5000)
    if result.get("language") is not None:
        result["language"] = common.language(result["language"])
    if "privacy" in result:
        result["privacy"] = common.privacy(result["privacy"])
    return result


def validate_create(changes: dict) -> dict:
    result = validate({"description": "", "privacy": "private", **changes})
    if "title" not in result:
        raise InputError("A new playlist needs a title")
    return result


def validate_add(changes: dict) -> dict:
    common.only_fields(changes, {"video_id", "note", "position"})
    if "video_id" not in changes:
        raise InputError("video_id is required")
    check_video_ids([changes["video_id"]])
    result = dict(changes)
    if "note" in result:
        result["note"] = common.text(result["note"], "note", 280)
    position = result.get("position", 0)
    if isinstance(position, bool) or not isinstance(position, int) or position < 0:
        raise InputError("position must be 0 or more")
    return result


def validate_remove(changes: dict) -> dict:
    common.only_fields(changes, set())
    return {}


def snapshot(session, playlist: str) -> dict:
    """Current writable state. Refuses playlists that are not on the profile's channel."""
    common.playlist_id(playlist)
    items = execute(session.youtube.playlists().list(part="snippet,status", id=playlist)).get(
        "items", []
    )
    if not items:
        raise InputError(f"Playlist {playlist} was not found")
    if items[0].get("snippet", {}).get("channelId") != session.profile.channel_id:
        raise InputError(f"Playlist {playlist} is not on this profile's channel")
    return from_resource(items[0])


def from_resource(resource: dict) -> dict:
    snippet, status = resource.get("snippet", {}), resource.get("status", {})
    return {
        "title": snippet.get("title"),
        "description": snippet.get("description") or "",
        "language": snippet.get("defaultLanguage"),
        "privacy": status.get("privacyStatus"),
        "podcast_status": status.get("podcastStatus"),
    }


def _body(state: dict) -> dict:
    snippet = {"title": state["title"], "description": state["description"]}
    if state.get("language"):
        snippet["defaultLanguage"] = state["language"]
    status = {"privacyStatus": state["privacy"]}
    if state.get("podcast_status"):
        status["podcastStatus"] = state["podcast_status"]
    return {"snippet": snippet, "status": status}


def check(before: dict, changes: dict) -> list[str]:
    return ["This makes the playlist PUBLIC."] if changes.get("privacy") == "public" else []


def build_update(session, playlist: str, before: dict, changes: dict):
    body = {"id": playlist, **_body({**before, **changes})}
    return session.youtube.playlists().update(part="snippet,status", body=body)


def build_create(session, changes: dict):
    return session.youtube.playlists().insert(part="snippet,status", body=_body(changes))


def entries(session, playlist: str, video_id: str) -> list[dict]:
    """This video's entries in the playlist, as {item_id, state}."""
    check_video_ids([video_id])
    response = execute(
        session.youtube.playlistItems().list(
            part="snippet,contentDetails",
            playlistId=common.playlist_id(playlist),
            videoId=video_id,
            maxResults=50,
        )
    )
    return [
        {
            "item_id": item["id"],
            "state": {
                "playlist_id": item["snippet"]["playlistId"],
                "video_id": item["snippet"]["resourceId"]["videoId"],
                "position": item["snippet"].get("position"),
                "note": item.get("contentDetails", {}).get("note"),
            },
        }
        for item in response.get("items", [])
    ]


def build_add(session, playlist: str, changes: dict):
    snippet = {
        "playlistId": playlist,
        "resourceId": {"kind": "youtube#video", "videoId": changes["video_id"]},
    }
    if "position" in changes:
        snippet["position"] = changes["position"]
    body: dict = {"snippet": snippet}
    part = "snippet"
    if changes.get("note"):
        body["contentDetails"] = {"note": changes["note"]}
        part = "snippet,contentDetails"
    return session.youtube.playlistItems().insert(part=part, body=body)


def build_remove(session, item_id: str):
    return session.youtube.playlistItems().delete(id=item_id)
