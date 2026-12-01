"""Read tools: channel, videos, per-video stats and public search."""

from __future__ import annotations

import re

from . import untrusted
from .auth import require_channel
from .errors import ApiError, InputError
from .google_api import execute
from .session import Session

VIDEO_ID = re.compile(r"[0-9A-Za-z_-]{11}")
CHANNEL_ID = re.compile(r"UC[0-9A-Za-z_-]{22}")
PLAYLIST_ID = re.compile(r"[0-9A-Za-z_-]{12,64}")
PAGE_TOKEN = re.compile(r"[0-9A-Za-z_=-]{1,200}")
MAX_IDS = 50
SEARCH_TYPES = ("video", "channel")
SEARCH_ORDERS = ("relevance", "date", "viewCount")


def check_video_ids(video_ids: list[str]) -> list[str]:
    if not 1 <= len(video_ids) <= MAX_IDS:
        raise InputError(f"Give 1 to {MAX_IDS} video IDs")
    for video_id in video_ids:
        if not VIDEO_ID.fullmatch(video_id):
            raise InputError(f"Not a video ID: {video_id[:40]!r} (11 characters, not a URL)")
    return list(dict.fromkeys(video_ids))


def _check_range(value: int, low: int, high: int, name: str) -> None:
    if not low <= value <= high:
        raise InputError(f"{name} must be between {low} and {high}")


def _count(statistics: dict, name: str) -> int | None:
    return int(statistics[name]) if name in statistics else None


def _own_channel(session: Session, part: str) -> dict:
    items = execute(session.youtube.channels().list(part=part, mine=True)).get("items", [])
    require_channel(session.profile, items)
    return items[0]


def channel_overview(session: Session) -> dict:
    channel = _own_channel(session, "id,snippet,statistics,brandingSettings,status")
    snippet = channel.get("snippet", {})
    statistics = channel.get("statistics", {})
    branding = channel.get("brandingSettings", {}).get("channel", {})
    return untrusted.envelope(
        channel={
            "id": channel["id"],
            "created": snippet.get("publishedAt"),
            "country": branding.get("country"),
            "default_language": branding.get("defaultLanguage"),
            "made_for_kids": channel.get("status", {}).get("madeForKids"),
            "subscribers": _count(statistics, "subscriberCount"),
            "views": _count(statistics, "viewCount"),
            "videos": _count(statistics, "videoCount"),
            untrusted.KEY: {
                **untrusted.fields({"title": 100, "customUrl": 100}, snippet),
                **untrusted.fields({"description": 1000, "keywords": 500}, branding),
            },
        }
    )


def _video(item: dict, details: bool) -> dict:
    snippet = item.get("snippet", {})
    status = item.get("status", {})
    statistics = item.get("statistics", {})
    result = {
        "id": item["id"],
        "privacy": status.get("privacyStatus"),
        "publish_at": status.get("publishAt"),
        "published": snippet.get("publishedAt"),
        "duration": item.get("contentDetails", {}).get("duration"),
        "views": _count(statistics, "viewCount"),
        "likes": _count(statistics, "likeCount"),
        "comments": _count(statistics, "commentCount"),
    }
    text = {"title": 100}
    if details:
        result.update(
            channel_id=snippet.get("channelId"),
            category_id=snippet.get("categoryId"),
            language=snippet.get("defaultLanguage"),
            audio_language=snippet.get("defaultAudioLanguage"),
            made_for_kids=status.get("madeForKids"),
        )
        text.update(channelTitle=100, description=1000, tags=100)
    result = {key: value for key, value in result.items() if value is not None}
    result[untrusted.KEY] = untrusted.fields(text, snippet)
    return result


def _fetch_videos(session: Session, video_ids: list[str], details: bool) -> list[dict]:
    response = execute(
        session.youtube.videos().list(
            part="snippet,status,statistics,contentDetails", id=",".join(video_ids)
        )
    )
    found = {item["id"]: item for item in response.get("items", [])}
    return [_video(found[i], details) for i in video_ids if i in found]


def list_videos(session: Session, limit: int = 20, page_token: str | None = None) -> dict:
    """The channel's uploads, newest first (up to 3 quota units)."""
    _check_range(limit, 1, MAX_IDS, "limit")
    if page_token is not None and not PAGE_TOKEN.fullmatch(page_token):
        raise InputError("Invalid page token")
    channel = _own_channel(session, "id,snippet,contentDetails")
    uploads = channel.get("contentDetails", {}).get("relatedPlaylists", {}).get("uploads")
    if not uploads:
        raise ApiError("The channel has no uploads playlist")
    request = {"part": "contentDetails", "playlistId": uploads, "maxResults": limit}
    if page_token:
        request["pageToken"] = page_token
    try:
        page = execute(session.youtube.playlistItems().list(**request))
    except ApiError as exc:
        # A channel that never uploaded can report its uploads playlist as missing.
        if "error 404" not in str(exc):
            raise
        page = {}
    ids = [item["contentDetails"]["videoId"] for item in page.get("items", [])]
    return untrusted.envelope(
        videos=_fetch_videos(session, ids, details=False) if ids else [],
        total=page.get("pageInfo", {}).get("totalResults", 0),
        next_page_token=page.get("nextPageToken"),
    )


def video_stats(session: Session, video_ids: list[str], details: bool = False) -> dict:
    """Stats for specific videos, yours or public ones (1 quota unit)."""
    ids = check_video_ids(video_ids)
    videos = _fetch_videos(session, ids, details)
    found = {video["id"] for video in videos}
    return untrusted.envelope(videos=videos, not_found=[i for i in ids if i not in found])


def all_videos(session: Session, maximum: int = 500) -> dict:
    """Every upload, newest first, up to `maximum` (3 units per 50)."""
    videos: list[dict] = []
    token, total = None, 0
    while len(videos) < maximum:
        page = list_videos(session, MAX_IDS, token)
        videos += page["videos"]
        total, token = page["total"], page["next_page_token"]
        if not token:
            break
    return untrusted.envelope(videos=videos[:maximum], total=total, more=bool(token))


def playlist_videos(session: Session, playlist_id: str, maximum: int = 200) -> dict:
    """Videos in one of your playlists (1 unit per 50)."""
    if not PLAYLIST_ID.fullmatch(playlist_id):
        raise InputError("Not a playlist ID")
    items: list[dict] = []
    request = {"part": "snippet", "playlistId": playlist_id, "maxResults": MAX_IDS}
    while len(items) < maximum:
        response = execute(session.youtube.playlistItems().list(**request))
        for item in response.get("items", []):
            snippet = item.get("snippet", {})
            items.append(
                {
                    "video_id": snippet.get("resourceId", {}).get("videoId"),
                    "position": snippet.get("position"),
                    untrusted.KEY: untrusted.fields({"title": 100}, snippet),
                }
            )
        if not response.get("nextPageToken"):
            break
        request["pageToken"] = response["nextPageToken"]
    return untrusted.envelope(items=items[:maximum])


def categories(session: Session, region: str = "US") -> dict[str, str]:
    """Video categories that can be assigned, as {id: name} (1 unit)."""
    if not re.fullmatch(r"[A-Z]{2}", region):
        raise InputError("region must be a two-letter country code")
    response = execute(session.youtube.videoCategories().list(part="snippet", regionCode=region))
    return {
        item["id"]: untrusted.clean(item["snippet"]["title"], 60)
        for item in response.get("items", [])
        if item["snippet"].get("assignable")
    }


def list_playlists(session: Session, limit: int = 25, page_token: str | None = None) -> dict:
    """The channel's playlists (1 quota unit)."""
    _check_range(limit, 1, MAX_IDS, "limit")
    if page_token is not None and not PAGE_TOKEN.fullmatch(page_token):
        raise InputError("Invalid page token")
    request = {"part": "snippet,status,contentDetails", "mine": True, "maxResults": limit}
    if page_token:
        request["pageToken"] = page_token
    response = execute(session.youtube.playlists().list(**request))
    playlists = []
    for item in response.get("items", []):
        if item["snippet"].get("channelId") != session.profile.channel_id:
            raise ApiError("YouTube returned another channel's playlist")
        playlists.append(
            {
                "id": item["id"],
                "privacy": item.get("status", {}).get("privacyStatus"),
                "videos": item.get("contentDetails", {}).get("itemCount"),
                untrusted.KEY: untrusted.fields({"title": 150}, item["snippet"]),
            }
        )
    return untrusted.envelope(
        playlists=playlists, next_page_token=response.get("nextPageToken")
    )


def search(
    session: Session,
    query: str,
    kind: str = "video",
    limit: int = 10,
    order: str = "relevance",
    channel_id: str | None = None,
) -> dict:
    """Public YouTube search (1 call from the daily search budget)."""
    if not 1 <= len(query.strip()) <= 200:
        raise InputError("query must be 1 to 200 characters")
    if kind not in SEARCH_TYPES:
        raise InputError(f"type must be one of: {', '.join(SEARCH_TYPES)}")
    if order not in SEARCH_ORDERS:
        raise InputError(f"order must be one of: {', '.join(SEARCH_ORDERS)}")
    _check_range(limit, 1, 25, "limit")
    request = {
        "part": "snippet",
        "q": query,
        "type": kind,
        "maxResults": limit,
        "order": order,
    }
    if channel_id is not None:
        if not CHANNEL_ID.fullmatch(channel_id):
            raise InputError("channel_id must be 'UC' followed by 22 characters")
        request["channelId"] = channel_id
    results = []
    for item in execute(session.youtube.search().list(**request)).get("items", []):
        snippet = item.get("snippet", {})
        identifier = item.get("id", {})
        results.append(
            {
                "id": identifier.get("videoId") or identifier.get("channelId"),
                "channel_id": snippet.get("channelId"),
                "published": snippet.get("publishedAt"),
                untrusted.KEY: untrusted.fields(
                    {"title": 100, "channelTitle": 100, "description": 200}, snippet
                ),
            }
        )
    return untrusted.envelope(type=kind, results=results)
