import json

import anyio
import pytest
from mcp import Client

from conftest import CHANNEL
from fakes import FakeGoogle
from yt_hands import mcp_server
from yt_hands.config import create_config
from yt_hands.errors import AuthError

TOOLS = {
    "channel_overview",
    "list_videos",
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


def test_exactly_the_read_tools_and_all_marked_read_only():
    tools = with_client(lambda c: c.list_tools()).tools
    assert {tool.name for tool in tools} == TOOLS
    assert all(tool.annotations.read_only_hint for tool in tools)
    # A guard against context bloat.
    assert len(json.dumps([t.model_dump(exclude_none=True) for t in tools])) < 5000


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
