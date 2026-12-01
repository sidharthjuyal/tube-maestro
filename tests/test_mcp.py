import json

import anyio
import pytest
from mcp import Client

from conftest import CHANNEL
from fake_youtube import VIDEO, FakeYouTube
from fakes import FakeGoogle
from yt_hands import auth, mcp_server
from yt_hands.config import create_config
from yt_hands.errors import AuthError

PLAN_TOOLS = {
    "plan_video_update",
    "plan_privacy",
    "plan_publish_at",
    "plan_playlist",
    "plan_channel_update",
    "plan_undo",
    "plan_upload",
    "plan_thumbnail",
}
READ_TOOLS = {
    "channel_overview",
    "list_videos",
    "list_playlists",
    "video_stats",
    "analytics_report",
    "search_youtube",
    "quota_used",
}


def with_client(action):
    async def run():
        async with Client(mcp_server.server) as client:
            return await action(client)

    return anyio.run(run)


def test_tools_are_read_or_plan_only():
    tools = with_client(lambda c: c.list_tools()).tools
    assert {tool.name for tool in tools} == READ_TOOLS | PLAN_TOOLS
    read_only = {tool.name for tool in tools if tool.annotations.read_only_hint}
    assert read_only == READ_TOOLS
    # No tool can apply or approve a change.
    assert not any(w in t.name for t in tools for w in ("execute", "approve", "run", "delete"))
    # A guard against context bloat.
    assert len(json.dumps([t.model_dump(exclude_none=True) for t in tools])) < 14000


def test_planning_over_mcp_never_uses_the_write_token(monkeypatch):
    youtube = FakeYouTube(monkeypatch)

    def forbidden(*args, **kwargs):
        raise AssertionError("the MCP server must not load write access")

    monkeypatch.setattr(auth, "load_write_credentials", forbidden)
    monkeypatch.setattr(mcp_server, "connect", lambda profile: youtube.session())
    result = with_client(
        lambda c: c.call_tool("plan_privacy", {"video_ids": [VIDEO], "soft_delete": True})
    )
    assert not result.is_error, result.content[0].text
    data = json.loads(result.content[0].text)
    assert data["applied"] is False and data["plan_id"] in data["next"]
    assert '"public" -> "private"' in data["untrusted_text"]["diff"]
    assert youtube.writes == []


def test_call_returns_compact_json(monkeypatch):
    google = FakeGoogle(monkeypatch)
    monkeypatch.setattr(mcp_server, "connect", lambda profile: google.session())
    result = with_client(lambda c: c.call_tool("list_videos", {"limit": 2}))
    assert not result.is_error
    assert len(json.loads(result.content[0].text)["videos"]) == 2


def test_expected_errors_reach_the_caller(monkeypatch):
    def fail(profile):
        raise AuthError("Not logged in.")

    monkeypatch.setattr(mcp_server, "connect", fail)
    result = with_client(lambda c: c.call_tool("channel_overview", {}))
    assert result.is_error and "Not logged in." in result.content[0].text


def test_unexpected_errors_hide_details(monkeypatch):
    def fail(profile):
        raise RuntimeError("sensitive-value")

    monkeypatch.setattr(mcp_server, "connect", fail)
    result = with_client(lambda c: c.call_tool("channel_overview", {}))
    assert result.is_error and "sensitive-value" not in result.content[0].text


def test_quota_tool():
    create_config(CHANNEL)
    result = with_client(lambda c: c.call_tool("quota_used", {}))
    assert json.loads(result.content[0].text)["general_units"]["limit"] == 2000
