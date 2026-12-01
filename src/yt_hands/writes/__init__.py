"""The kinds of write a plan item can be."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Callable

from . import channel, common, playlists, videos

WRITE_COST = 50  # every supported write costs 50 units


@dataclass(frozen=True)
class Kind:
    validate: Callable[[dict], dict]
    # current(session, target, before) -> state now, compared with the plan's "before"
    current: Callable
    # build(session, target, before, changes) -> API request
    build: Callable
    from_response: Callable[[dict], dict]
    check: Callable = lambda before, changes: []
    read_cost: int = 1


def _item_state(session, target, before):
    playlists.snapshot(session, before["playlist_id"])  # ownership
    for entry in playlists.entries(session, before["playlist_id"], before["video_id"]):
        if entry["item_id"] == target:
            return entry["state"]
    return None


KINDS: dict[str, Kind] = {
    "video": Kind(
        videos.validate,
        lambda s, target, before: videos.snapshot(s, target),
        videos.build,
        videos.from_resource,
        videos.check,
    ),
    "playlist": Kind(
        playlists.validate,
        lambda s, target, before: playlists.snapshot(s, target),
        playlists.build_update,
        playlists.from_resource,
        playlists.check,
    ),
    "channel": Kind(
        channel.validate,
        lambda s, target, before: channel.snapshot(s, target),
        channel.build,
        channel.from_resource,
        channel.check,
    ),
    "playlist_create": Kind(
        playlists.validate_create,
        lambda s, target, before: before,
        lambda s, target, before, changes: playlists.build_create(s, changes),
        playlists.from_resource,
        playlists.check,
        read_cost=0,
    ),
    "playlist_add": Kind(
        playlists.validate_add,
        lambda s, target, before: _add_state(s, target, before),
        lambda s, target, before, changes: playlists.build_add(s, target, changes),
        lambda response: {},
        read_cost=2,
    ),
    "playlist_remove": Kind(
        playlists.validate_remove,
        _item_state,
        lambda s, target, before, changes: playlists.build_remove(s, target),
        lambda response: {},
        lambda before, changes: [
            "Removes the playlist entry only; the video is not deleted. "
            "Undo adds it back, possibly in a different position."
        ],
        read_cost=2,
    ),
}


def _add_state(session, target, before):
    playlists.snapshot(session, target)  # ownership
    return {
        "playlist_id": target,
        "video_id": before["video_id"],
        "present": bool(playlists.entries(session, target, before["video_id"])),
    }


__all__ = ["KINDS", "WRITE_COST", "Kind", "channel", "common", "playlists", "videos"]
