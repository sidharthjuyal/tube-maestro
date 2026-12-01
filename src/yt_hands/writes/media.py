"""Video upload (always private) and thumbnails.

File paths can come from a tool argument, so only local files that look like video or
image data are accepted, and the file must be unchanged between planning and execution.
"""

from __future__ import annotations

import hashlib
import os
import sys
import time
from datetime import datetime, timedelta, timezone
from io import BytesIO
from pathlib import Path

import httplib2
from googleapiclient.errors import HttpError
from googleapiclient.http import MediaIoBaseUpload

from ..errors import InputError, PlanError
from ..google_api import execute
from . import common, videos

CHUNK = 8 * 1024 * 1024  # must be a multiple of 256 KB
CHUNK_RETRIES = 5
# An upload takes a while; a publish time that passes meanwhile would publish at once.
UPLOAD_LEAD = timedelta(minutes=15)

VIDEO_TYPES = {
    ".mp4": "video/mp4", ".m4v": "video/mp4", ".mov": "video/quicktime",
    ".mkv": "video/x-matroska", ".webm": "video/webm", ".avi": "video/x-msvideo",
}
IMAGE_TYPES = {".jpg": "image/jpeg", ".jpeg": "image/jpeg", ".png": "image/png"}
LIMITS = {"video": 256 * 1024**3, "image": 50 * 1024**2}


def _looks_like(kind: str, suffix: str, head: bytes) -> bool:
    if kind == "image":
        if suffix == ".png":
            return head.startswith(b"\x89PNG\r\n\x1a\n")
        return head.startswith(b"\xff\xd8\xff")
    if suffix in (".mkv", ".webm"):
        return head.startswith(b"\x1a\x45\xdf\xa3")
    if suffix == ".avi":
        return head.startswith(b"RIFF") and head[8:12] == b"AVI "
    return head[4:8] in (b"ftyp", b"moov", b"mdat", b"wide", b"free")


def local_path(value: object, kind: str) -> str:
    """Absolute local path with an accepted extension. Does not touch the file."""
    types = VIDEO_TYPES if kind == "video" else IMAGE_TYPES
    if not isinstance(value, str) or not value or any(common.is_hidden(c) for c in value):
        raise InputError("file must be a path")
    # Network paths would make Windows contact whatever server the argument names.
    if value.startswith(("\\\\", "//")) or "://" in value:
        raise InputError("Only local files are accepted, not network paths or URLs")
    path = os.path.abspath(value)
    if path.startswith(("\\\\", "//")):
        raise InputError("Only local files are accepted, not network paths or URLs")
    if Path(path).suffix.lower() not in types:
        raise InputError(f"{kind} files must end in: {', '.join(types)}")
    return path


def read_fingerprint(handle, path: str, kind: str) -> dict:
    """Size and SHA-256 of an open file, after checking its content type."""
    handle.seek(0)
    head = handle.read(16)
    if not _looks_like(kind, Path(path).suffix.lower(), head):
        raise InputError(f"The file content is not a {Path(path).suffix.lower()} {kind}")
    digest, size = hashlib.sha256(head), len(head)
    while block := handle.read(1024 * 1024):
        digest.update(block)
        size += len(block)
    if size > LIMITS[kind]:
        raise InputError(f"The {kind} is larger than {LIMITS[kind] // 1024**2} MB")
    handle.seek(0)
    return {"size": size, "sha256": digest.hexdigest()}


def _open(path: str):
    if os.path.islink(path) or not os.path.isfile(path):
        raise InputError(f"No such file (links are not followed): {path}")
    return open(path, "rb")


def fingerprint(path: str, kind: str) -> dict:
    try:
        with _open(local_path(path, kind)) as handle:
            return read_fingerprint(handle, path, kind)
    except OSError:
        raise InputError(f"Cannot read the file: {path}") from None


# --- upload

UPLOAD_FIELDS = {
    "file", "title", "description", "tags", "category_id", "language", "made_for_kids",
    "publish_at", "notify_subscribers", "synthetic_media",
}


def validate_upload(changes: dict) -> dict:
    common.only_fields(changes, UPLOAD_FIELDS)
    result = {
        "description": "", "tags": [], "category_id": "22", "notify_subscribers": False,
        "synthetic_media": False, **changes,
    }
    for name in ("file", "title", "made_for_kids"):
        if result.get(name) is None:
            raise InputError(f"{name} is required")
    for name in ("made_for_kids", "notify_subscribers", "synthetic_media"):
        if not isinstance(result[name], bool):
            raise InputError(f"{name} must be true or false")
    result["file"] = local_path(result["file"], "video")
    shared = {
        name: result[name]
        for name in ("title", "description", "tags", "category_id", "language", "publish_at")
        if name in result
    }
    result.update(videos.validate(shared))
    return result


def check_upload(before: dict, changes: dict) -> list[str]:
    warnings = ["Uploads as PRIVATE. Declare any paid promotion in YouTube Studio."]
    when = changes.get("publish_at")
    if when:
        if common.parse_time(when) < datetime.now(timezone.utc) + UPLOAD_LEAD:
            raise InputError("publish_at must be at least 15 minutes ahead for an upload")
        warnings.append(f"YouTube will make this video PUBLIC at {when}.")
    if changes["notify_subscribers"]:
        warnings.append("Subscribers may be NOTIFIED.")
    return warnings


def build_upload(session, target, before: dict, changes: dict):
    path = changes["file"]
    handle = _open(path)
    try:
        # Checked on the same handle that is uploaded.
        found = read_fingerprint(handle, path, "video")
        if (found["size"], found["sha256"]) != (before["size"], before["sha256"]):
            raise PlanError("The video file changed since the plan was made")
        snippet = {
            "title": changes["title"],
            "description": changes["description"],
            "tags": changes["tags"],
            "categoryId": changes["category_id"],
        }
        if changes.get("language"):
            snippet["defaultLanguage"] = changes["language"]
        status = {
            "privacyStatus": "private",  # never anything else; going public is its own plan
            "selfDeclaredMadeForKids": changes["made_for_kids"],
        }
        if changes.get("publish_at"):
            status["publishAt"] = changes["publish_at"]
        if changes["synthetic_media"]:
            status["containsSyntheticMedia"] = True
        media = MediaIoBaseUpload(
            handle, mimetype=VIDEO_TYPES[Path(path).suffix.lower()],
            chunksize=CHUNK, resumable=True,
        )
        return session.youtube.videos().insert(
            part="snippet,status",
            body={"snippet": snippet, "status": status},
            media_body=media,
            notifySubscribers=changes["notify_subscribers"],
        )
    except BaseException:
        handle.close()
        raise


class _Chunks:
    """Lets google_api.execute translate errors raised while sending chunks."""

    def __init__(self, request) -> None:
        self.request = request

    def execute(self) -> dict:
        failures = 0
        while True:
            try:
                progress, response = self.request.next_chunk()
            except (HttpError, httplib2.HttpLib2Error, OSError) as exc:
                temporary = not isinstance(exc, HttpError) or exc.resp.status >= 500
                # Only an open session is resumed: that continues one upload. Starting
                # a session is never retried, as it could create a second video.
                if not (temporary and self.request.resumable_uri) or failures >= CHUNK_RETRIES:
                    if temporary and self.request.resumable_uri:
                        raise OSError("upload interrupted") from None
                    raise
                failures += 1
                time.sleep(2**failures)
                continue
            if response is not None:
                return response
            failures = 0
            if progress and sys.stderr:
                print(f"uploaded {int(progress.progress() * 100)}%", file=sys.stderr)


def send_upload(request) -> dict:
    try:
        return execute(_Chunks(request))
    finally:
        request.resumable.stream().close()


def upload_warning(response: dict, changes: dict) -> str | None:
    if response.get("status", {}).get("privacyStatus") != "private":
        return "THE UPLOADED VIDEO IS NOT PRIVATE. Check it in YouTube Studio now."
    wanted = changes.get("publish_at")
    got = response.get("status", {}).get("publishAt")
    if wanted and (not got or common.parse_time(got) != common.parse_time(wanted)):
        return "YouTube did not confirm the publish time. Check it in YouTube Studio."
    return None


# --- thumbnail


def validate_thumbnail(changes: dict) -> dict:
    common.only_fields(changes, {"file"})
    return {"file": local_path(changes.get("file"), "image")}


def current_thumbnail(session, video_id: str, path: str) -> dict:
    state = videos.snapshot(session, video_id)  # ownership
    return {"title": state["title"], "file": path, **fingerprint(path, "image")}


def check_thumbnail(before: dict, changes: dict) -> list[str]:
    return ["A thumbnail change cannot be undone here. Keep a copy of the current one."]


def build_thumbnail(session, video_id: str, before: dict, changes: dict):
    path = changes["file"]
    with _open(path) as handle:
        found = read_fingerprint(handle, path, "image")
        if (found["size"], found["sha256"]) != (before["size"], before["sha256"]):
            raise PlanError("The image file changed since the plan was made")
        data = handle.read()
    media = MediaIoBaseUpload(
        BytesIO(data), mimetype=IMAGE_TYPES[Path(path).suffix.lower()], resumable=False
    )
    return session.youtube.thumbnails().set(videoId=video_id, media_body=media)
