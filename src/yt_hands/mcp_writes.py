"""MCP planning tools. They prepare changes with read access; none can apply one."""

from __future__ import annotations

import json
from typing import Literal

from mcp.server.mcpserver.exceptions import ToolError
from mcp_types import ToolAnnotations

from . import plans, undo, untrusted
from .errors import YtHandsError
from .session import Session

# Writes a local plan file only; nothing on YouTube changes.
PLAN = ToolAnnotations(read_only_hint=False, destructive_hint=False, open_world_hint=True)
Privacy = Literal["public", "unlisted", "private"]


def summary(plan: dict) -> dict:
    return {
        "notice": untrusted.NOTICE,
        "plan_id": plan["plan_id"],
        "quota": plans.cost(plan),
        "applied": False,
        "next": (
            "Show the diff to the user. Only they can apply it, in their own terminal: "
            f"python -m yt_hands execute {plan['plan_id']} "
            f"(or: approve {plan['plan_id']} --at TIME)"
        ),
        untrusted.KEY: {"diff": plans.render(plan)},
    }


def register(server, connect) -> None:
    def run(profile: str | None, function) -> str:
        try:
            session: Session = connect(profile)
            result = function(session)
        except YtHandsError as exc:
            raise ToolError(str(exc)) from None
        return json.dumps(summary(result), ensure_ascii=False, separators=(",", ":"))

    @server.tool(annotations=PLAN, structured_output=False)
    def plan_video_update(
        video_id: str,
        title: str | None = None,
        description: str | None = None,
        tags: list[str] | None = None,
        category_id: str | None = None,
        language: str | None = None,
        profile: str | None = None,
    ) -> str:
        """Plan new metadata for one video (not privacy)."""
        return run(profile, lambda s: plans.video_update(
            s, video_id, title=title, description=description, tags=tags,
            category_id=category_id, language=language))

    @server.tool(annotations=PLAN, structured_output=False)
    def plan_privacy(
        video_ids: list[str],
        privacy: Privacy = "private",
        soft_delete: bool = False,
        profile: str | None = None,
    ) -> str:
        """Plan a privacy change. soft_delete=true means 'delete' (set private)."""
        def build(s):
            if soft_delete:
                return plans.soft_delete(s, video_ids)
            return plans.privacy(s, video_ids, privacy)

        return run(profile, build)

    @server.tool(annotations=PLAN, structured_output=False)
    def plan_publish_at(video_id: str, publish_at: str, profile: str | None = None) -> str:
        """Plan YouTube-side scheduled publishing. Time is ISO 8601 with offset."""
        return run(profile, lambda s: plans.publish_at(s, video_id, publish_at))

    @server.tool(annotations=PLAN, structured_output=False)
    def plan_playlist(
        action: Literal["create", "update", "add", "remove"],
        playlist_id: str | None = None,
        video_ids: list[str] | None = None,
        title: str | None = None,
        description: str | None = None,
        privacy: Privacy | None = None,
        profile: str | None = None,
    ) -> str:
        """Plan a playlist change. create needs title; add/remove need video_ids."""
        def build(s):
            if action == "create":
                return plans.playlist_create(
                    s, title or "", description or "", privacy or "private")
            if not playlist_id:
                raise ToolError("playlist_id is required")
            if action == "update":
                return plans.playlist_update(
                    s, playlist_id, title=title, description=description, privacy=privacy)
            function = plans.playlist_add if action == "add" else plans.playlist_remove
            return function(s, playlist_id, video_ids or [])

        return run(profile, build)

    @server.tool(annotations=PLAN, structured_output=False)
    def plan_channel_update(
        description: str | None = None,
        keywords: list[str] | None = None,
        language: str | None = None,
        profile: str | None = None,
    ) -> str:
        """Plan channel description, keywords or default language."""
        return run(profile, lambda s: plans.channel_update(
            s, description=description, keywords=keywords, language=language))

    @server.tool(annotations=PLAN, structured_output=False)
    def plan_upload(
        file: str,
        title: str,
        made_for_kids: bool,
        description: str | None = None,
        tags: list[str] | None = None,
        category_id: str | None = None,
        language: str | None = None,
        publish_at: str | None = None,
        notify_subscribers: bool = False,
        profile: str | None = None,
    ) -> str:
        """Plan a private upload of a local video (absolute path). Ask the user about kids."""
        return run(profile, lambda s: plans.upload(
            s, file, title, made_for_kids, description=description, tags=tags,
            category_id=category_id, language=language, publish_at=publish_at,
            notify_subscribers=notify_subscribers))

    @server.tool(annotations=PLAN, structured_output=False)
    def plan_thumbnail(video_id: str, file: str, profile: str | None = None) -> str:
        """Plan a thumbnail from a local JPEG or PNG (absolute path)."""
        return run(profile, lambda s: plans.thumbnail(s, video_id, file))

    @server.tool(annotations=PLAN, structured_output=False)
    def plan_undo(plan_id: str, profile: str | None = None) -> str:
        """Plan the reverse of an executed plan."""
        return run(profile, lambda s: undo.plan_undo(s, plan_id))
