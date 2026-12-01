"""Channel description, keywords and default language.

Name, handle and profile picture cannot be changed through the API and are never touched.
"""

from __future__ import annotations

from ..auth import require_channel
from ..errors import InputError
from ..google_api import execute
from . import common

# state name -> brandingSettings.channel property. All are resent so none gets erased.
FIELDS = {
    "title": "title",
    "description": "description",
    "keywords": "keywords",
    "language": "defaultLanguage",
    "country": "country",
    "tracking_id": "trackingAnalyticsAccountId",
    "trailer": "unsubscribedTrailer",
}
CHANGEABLE = {"description", "keywords", "language"}


def keyword_string(keywords: list[str]) -> str:
    """YouTube wants a space-separated string with multi-word keywords quoted."""
    cleaned = []
    for keyword in keywords:
        keyword = common.text(keyword, "keyword", 500, required=True).strip()
        if '"' in keyword:
            raise InputError('keywords must not contain "')
        cleaned.append(f'"{keyword}"' if " " in keyword else keyword)
    return " ".join(cleaned)


def validate(changes: dict) -> dict:
    common.only_fields(changes, CHANGEABLE)
    result = dict(changes)
    if result.get("description") is not None:
        result["description"] = common.text(result["description"], "description", 1000)
    if result.get("keywords") is not None:
        value = result["keywords"]
        if isinstance(value, list):
            value = keyword_string(value)
        result["keywords"] = common.text(value, "keywords", 500)
    if result.get("language") is not None:
        result["language"] = common.language(result["language"])
    return result


def snapshot(session, channel_id: str) -> dict:
    items = execute(
        session.youtube.channels().list(part="id,snippet,brandingSettings", mine=True)
    ).get("items", [])
    require_channel(session.profile, items)
    if channel_id != session.profile.channel_id:
        raise InputError("The plan is for a different channel")
    return from_resource(items[0])


def from_resource(resource: dict) -> dict:
    branding = resource.get("brandingSettings", {})
    state = {name: branding.get("channel", {}).get(key) for name, key in FIELDS.items()}
    # The banner setting is resent unchanged for the same reason.
    state["image"] = branding.get("image")
    return state


def check(before: dict, changes: dict) -> list[str]:
    return ["Channel settings are visible to everyone."]


def build(session, channel_id: str, before: dict, changes: dict):
    after = {**before, **changes}
    channel = {key: after[name] for name, key in FIELDS.items() if after.get(name) is not None}
    branding: dict = {"channel": channel}
    if after.get("image"):
        branding["image"] = after["image"]
    return session.youtube.channels().update(
        part="brandingSettings", body={"id": channel_id, "brandingSettings": branding}
    )
