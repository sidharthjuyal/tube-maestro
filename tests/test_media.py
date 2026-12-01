"""Upload and thumbnail. Fakes sit below httplib2, so its status handling runs for real."""

import json
from datetime import datetime, timedelta, timezone
from urllib.parse import parse_qs, urlsplit

import httplib2
import pytest
from google.oauth2.credentials import Credentials

from conftest import CHANNEL
from fake_youtube import FOREIGN, VIDEO, FakeYouTube
from yt_hands import audit, execute, plans, undo
from yt_hands.config import Limits, Profile
from yt_hands.errors import BlockedRequestError, InputError, PlanError, QuotaError
from yt_hands.google_api import build_service, check_request
from yt_hands.quota import QuotaLedger
from yt_hands.session import Session
from yt_hands.writes import common, media

MP4 = b"\x00\x00\x00\x18ftypmp42" + b"v" * (600 * 1024)
PNG = b"\x89PNG\r\n\x1a\n" + b"p" * 100
SESSION_URL = "https://www.googleapis.com/upload/youtube/v3/videos?uploadType=resumable&upload_id=abc"


class FakeUpload:
    """A resumable upload server that also answers the channel check."""

    def __init__(self, monkeypatch):
        self.log, self.received, self.metadata = [], b"", None
        self.query, self.location = {}, SESSION_URL
        self.drop: set[int] = set()  # PUT numbers whose response is lost
        self.start_fails = False
        self.privacy = "private"
        self.puts = 0
        fake = self

        def conn_request(http, conn, request_uri, method, body, headers):
            return fake.handle(request_uri, method, body, headers)

        monkeypatch.setattr(httplib2.Http, "_conn_request", conn_request)
        monkeypatch.setattr(media.time, "sleep", lambda seconds: None)
        monkeypatch.setattr(media, "CHUNK", 256 * 1024)

    def reply(self, status, body=None, **headers):
        response = httplib2.Response(
            {"status": str(status), "content-type": "application/json", **headers}
        )
        response.status = status
        return response, json.dumps(body or {}).encode()

    def handle(self, uri, method, body, headers):
        parts = urlsplit(uri)
        self.log.append((method, parts.path))
        if method == "GET":
            return self.reply(200, {"items": [{"id": CHANNEL, "snippet": {}}]})
        if method == "POST":
            if self.start_fails:
                raise ConnectionError("lost")
            self.query = {k: v[0] for k, v in parse_qs(parts.query).items()}
            self.metadata = json.loads(body)
            return self.reply(200, location=self.location)
        self.puts += 1
        content_range = {k.lower(): v for k, v in headers.items()}["content-range"]
        total = int(content_range.split("/")[1])
        if not content_range.startswith("bytes */"):
            start = int(content_range.split()[1].split("-")[0])
            data = body if isinstance(body, bytes) else body.read()
            self.received = self.received[:start] + data
        if self.puts in self.drop:
            raise ConnectionError("lost")
        if len(self.received) < total:
            return self.reply(308, range=f"bytes=0-{len(self.received) - 1}")
        status = {**self.metadata["status"], "privacyStatus": self.privacy}
        return self.reply(201, {"id": "newVideo001", "snippet": self.metadata["snippet"],
                                "status": status})

    def session(self, limits=Limits()):
        ledger = QuotaLedger(limits)
        youtube = build_service("youtube", "v3", Credentials(token="t"), ledger, writes=True)
        return Session(Profile("main", CHANNEL, "main"), ledger, youtube, None)


@pytest.fixture
def server(monkeypatch):
    return FakeUpload(monkeypatch)


@pytest.fixture
def clip(tmp_path):
    path = tmp_path / "clip.mp4"
    path.write_bytes(MP4)
    return path


def planned(server, clip, **options):
    return plans.upload(server.session(), str(clip), "My clip", False, **options)


def apply(server, plan, limits=Limits()):
    return execute.run(plans.load(plan["plan_id"]), server.session(limits), "pending", "typed")


def later(hours=2):
    return common.utc_text(datetime.now(timezone.utc) + timedelta(hours=hours))


def test_plan_sends_nothing_and_shows_private(server, clip):
    plan = planned(server, clip)
    text = plans.render(plan)
    assert server.log == []
    assert 'privacy: "private"' in text and "plus 1 upload" in text
    assert str(len(MP4)) in text


def test_upload_is_private_without_notifications(server, clip):
    plan = planned(server, clip)
    result = apply(server, plan)
    assert server.received == MP4
    assert server.metadata["status"] == {
        "privacyStatus": "private",
        "selfDeclaredMadeForKids": False,
    }
    assert server.query["notifySubscribers"] == "false"
    assert result["succeeded"][0] == {"item": 1, "target": None, "result_id": "newVideo001"}
    ledger = server.session().ledger.status()
    assert ledger["upload_calls"]["used"] == 1
    assert ledger["general_units"]["used"] == 1  # only the channel check
    assert [m for m, _ in server.log] == ["GET", "POST", "PUT", "PUT", "PUT"]


def test_scheduled_publish(server, clip):
    when = later()
    apply(server, planned(server, clip, publish_at=when))
    assert server.metadata["status"]["publishAt"] == when
    assert server.metadata["status"]["privacyStatus"] == "private"


@pytest.mark.parametrize("minutes", [-60, 5])
def test_publish_time_needs_room_for_the_upload(server, clip, minutes):
    when = common.utc_text(datetime.now(timezone.utc) + timedelta(minutes=minutes))
    with pytest.raises(InputError, match="15 minutes"):
        planned(server, clip, publish_at=when)


def test_there_is_no_way_to_upload_as_public(server, clip):
    with pytest.raises(InputError, match="cannot be changed"):
        planned(server, clip, privacy="public")
    plan = planned(server, clip)
    plan["items"][0]["changes"]["privacy"] = "public"
    plans.save(plan)
    with pytest.raises(PlanError):
        apply(server, plan)
    assert server.log == []


def test_a_public_result_is_flagged(server, clip):
    server.privacy = "public"
    result = apply(server, planned(server, clip))
    assert "NOT PRIVATE" in result["succeeded"][0]["warning"]


def test_dropped_chunk_resumes_the_same_upload(server, clip):
    server.drop = {2}
    apply(server, planned(server, clip))
    assert server.received == MP4
    assert [m for m, _ in server.log].count("POST") == 1


def test_lost_final_response_is_recovered(server, clip):
    server.drop = {3}
    result = apply(server, planned(server, clip))
    assert result["succeeded"][0]["result_id"] == "newVideo001"
    assert [m for m, _ in server.log].count("POST") == 1


def test_starting_an_upload_is_never_retried(server, clip):
    server.start_fails = True
    plan = planned(server, clip)
    with pytest.raises(PlanError, match="unknown result"):
        apply(server, plan)
    assert [m for m, _ in server.log].count("POST") == 1
    assert audit.entries(plan["plan_id"])[-1]["event"] == "unknown"


def test_upload_that_keeps_failing_is_unknown(server, clip):
    server.drop = set(range(1, 100))
    with pytest.raises(PlanError, match="unknown result"):
        apply(server, planned(server, clip))
    assert [m for m, _ in server.log].count("POST") == 1


def test_token_is_not_sent_to_a_foreign_session_address(server, clip):
    server.location = "https://attacker.example/upload/youtube/v3/videos?upload_id=abc"
    with pytest.raises(PlanError):
        apply(server, planned(server, clip))
    assert [m for m, _ in server.log] == ["GET", "POST"]


def test_changed_file_is_refused(server, clip):
    plan = planned(server, clip)
    clip.write_bytes(MP4 + b"x")
    with pytest.raises(PlanError, match="changed since"):
        apply(server, plan)
    assert [m for m, _ in server.log] == ["GET"]


def test_upload_budget(server, clip):
    plan = planned(server, clip)
    with pytest.raises(QuotaError, match="upload_calls"):
        apply(server, plan, Limits(upload_calls=0))
    assert server.log == []


@pytest.mark.parametrize(
    "path",
    [r"\\attacker\share\a.mp4", "//attacker/share/a.mp4", "https://x.example/a.mp4",
     "secrets.txt", "a.mp4\u202e"],
)
def test_unsafe_paths(server, path):
    with pytest.raises(InputError):
        plans.upload(server.session(), path, "t", False)


def test_a_renamed_text_file_is_not_a_video(server, tmp_path):
    fake = tmp_path / "keys.mp4"
    fake.write_text("password=hunter2 and more text here", encoding="utf-8")
    with pytest.raises(InputError, match="content is not"):
        plans.upload(server.session(), str(fake), "t", False)


def test_made_for_kids_must_be_stated(server, clip):
    with pytest.raises(InputError, match="made_for_kids"):
        plans.upload(server.session(), str(clip), "t", None)


def test_undo_keeps_the_upload_private(server, clip, monkeypatch):
    plan = planned(server, clip, publish_at=later())
    apply(server, plan)
    youtube = FakeYouTube(monkeypatch)
    youtube.videos["newVideo001"] = youtube.videos[VIDEO] | {"id": "newVideo001"}
    youtube.videos["newVideo001"]["status"].update(privacyStatus="private", publishAt=later())
    # FakeYouTube replaces the higher-level request, so planning reads come from it.
    reverse = undo.plan_undo(youtube.session(), plan["plan_id"])
    assert reverse["items"][0]["changes"] == {"publish_at": None}


@pytest.fixture
def picture(tmp_path):
    path = tmp_path / "thumb.png"
    path.write_bytes(PNG)
    return path


def test_thumbnail(monkeypatch, picture):
    youtube = FakeYouTube(monkeypatch)
    sent = []
    handle = youtube.handle

    def with_thumbnails(method, name, query, data):
        if name == "set":
            sent.append(query["videoId"])
            return 200, {"items": []}
        return handle(method, name, query, data)

    # The image body is binary, so skip the fake's JSON decoding for it.
    real_loads = json.loads
    monkeypatch.setattr(
        "fake_youtube.json.loads", lambda b: {} if b[:4] == b"\x89PNG" else real_loads(b)
    )
    youtube.handle = with_thumbnails
    plan = plans.thumbnail(youtube.session(), VIDEO, str(picture))
    assert "cannot be undone" in plans.render(plan) and sent == []
    execute.run(plan, youtube.session(writes=True), "pending", "typed")
    assert sent == [VIDEO]
    with pytest.raises(PlanError, match="Nothing to undo"):
        undo.plan_undo(youtube.session(), plan["plan_id"])


def test_thumbnail_needs_own_video_and_an_image(monkeypatch, picture, clip):
    youtube = FakeYouTube(monkeypatch)
    with pytest.raises(InputError, match="not on this profile"):
        plans.thumbnail(youtube.session(), FOREIGN, str(picture))
    with pytest.raises(InputError):
        plans.thumbnail(youtube.session(), VIDEO, str(clip))


@pytest.mark.parametrize(
    "method,url",
    [
        ("PUT", "https://youtube.googleapis.com/upload/youtube/v3/videos"),
        ("POST", "https://youtube.googleapis.com/upload/youtube/v3/captions"),
        ("DELETE", SESSION_URL),
        ("POST", "https://attacker.example/upload/youtube/v3/videos"),
    ],
)
def test_upload_allowlist(method, url):
    with pytest.raises(BlockedRequestError):
        check_request(method, url, writes=True)


def test_uploads_need_a_write_connection():
    with pytest.raises(BlockedRequestError):
        check_request("PUT", SESSION_URL)
