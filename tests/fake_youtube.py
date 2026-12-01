"""A stateful in-memory YouTube behind the real client library. Replaces the transport only."""

import copy
import json
from urllib.parse import parse_qs, urlsplit

import httplib2
from google.oauth2.credentials import Credentials

from conftest import CHANNEL, OTHER_CHANNEL
from yt_hands.config import Limits, Profile
from yt_hands.google_api import build_service
from yt_hands.quota import QuotaLedger
from yt_hands.session import Session

VIDEO, SECOND, FOREIGN = "videoAAAAA1", "videoBBBBB2", "foreignVid3"
PLAYLIST = "PLaaaaaaaaaaaaaa"
UPLOADS = "UUuploadsuploads"


def video(video_id, channel=CHANNEL, privacy="public", title="Old title"):
    return {
        "id": video_id,
        "snippet": {
            "channelId": channel,
            "title": title,
            "description": "Old description",
            "tags": ["one"],
            "categoryId": "10",
            "defaultAudioLanguage": "hi",
        },
        "status": {
            "privacyStatus": privacy,
            "embeddable": True,
            "license": "youtube",
            "publicStatsViewable": False,
        },
    }


class FakeYouTube:
    def __init__(self, monkeypatch):
        self.videos = {
            VIDEO: video(VIDEO),
            SECOND: video(SECOND, privacy="unlisted"),
            FOREIGN: video(FOREIGN, channel=OTHER_CHANNEL),
        }
        self.playlists = {
            PLAYLIST: {
                "id": PLAYLIST,
                "snippet": {"channelId": CHANNEL, "title": "Mix", "description": "d"},
                "status": {"privacyStatus": "public"},
            }
        }
        self.items: dict[str, dict] = {}
        self.channel = {
            "id": CHANNEL,
            "snippet": {"title": "Name"},
            "statistics": {"subscriberCount": "1340", "viewCount": "9", "videoCount": "2"},
            "contentDetails": {"relatedPlaylists": {"uploads": UPLOADS}},
            "brandingSettings": {
                "channel": {"title": "Name", "description": "About", "country": "IN"},
                "image": {"bannerExternalUrl": "banner"},
            },
        }
        self.writes: list[tuple[str, str, dict]] = []
        self.fail_write_number: int | None = None
        fake = self

        def request(self, uri, method="GET", body=None, headers=None, *args, **kwargs):
            parts = urlsplit(uri)
            name = parts.path.rsplit("/", 1)[-1]
            query = {k: v[0] for k, v in parse_qs(parts.query).items()}
            data = json.loads(body) if body else {}
            status, answer = fake.handle(method, name, query, data)
            response = httplib2.Response(
                {"status": str(status), "content-type": "application/json"}
            )
            return response, b"" if status == 204 else json.dumps(answer).encode()

        monkeypatch.setattr(httplib2.Http, "request", request)

    def handle(self, method, name, query, data):
        if method != "GET":
            self.writes.append((method, name, data or query))
            if len(self.writes) == self.fail_write_number:
                return 400, {"error": {"message": "refused by test"}}
        if name == "reports":
            return 200, self.report(query)
        if method == "GET":
            return 200, {"items": copy.deepcopy(self.find(name, query))}
        if method == "DELETE":
            assert name == "playlistItems"
            del self.items[query["id"]]
            return 204, None
        if name == "channels":
            self.channel["brandingSettings"] = data["brandingSettings"]
            return 200, copy.deepcopy(self.channel)
        if method == "POST" and name == "playlists":
            new_id = f"PLnew{len(self.playlists):012d}"
            data["snippet"]["channelId"] = CHANNEL
            self.playlists[new_id] = {"id": new_id, **data}
            return 200, copy.deepcopy(self.playlists[new_id])
        if method == "POST" and name == "playlistItems":
            new_id = f"item{len(self.writes)}"
            self.items[new_id] = {"id": new_id, **data}
            return 200, copy.deepcopy(self.items[new_id])
        store = self.videos if name == "videos" else self.playlists
        resource = store[data["id"]]
        # Like YouTube: each part sent replaces that part, so omitted fields are erased.
        for part in query["part"].split(","):
            keep = {k: v for k, v in resource[part].items() if k == "channelId"}
            resource[part] = {**keep, **data[part]}
        return 200, copy.deepcopy(resource)

    def find(self, name, query):
        if name == "channels":
            return [self.channel]
        if name == "videoCategories":
            return [
                {"id": i, "snippet": {"title": t, "assignable": True}}
                for i, t in (("10", "Music"), ("22", "People"))
            ]
        if name == "playlistItems":
            if query["playlistId"] == UPLOADS:
                return [
                    {"contentDetails": {"videoId": v["id"]}}
                    for v in self.videos.values()
                    if v["snippet"]["channelId"] == CHANNEL
                ]
            return [
                i for i in self.items.values()
                if i["snippet"]["playlistId"] == query["playlistId"]
                and query.get("videoId") in (None, i["snippet"]["resourceId"]["videoId"])
            ]
        store = self.videos if name == "videos" else self.playlists
        if query.get("mine"):
            return list(store.values())
        return [store[i] for i in query["id"].split(",") if i in store]

    def report(self, query):
        metrics = query["metrics"].split(",")
        dimension = query.get("dimensions")
        value = {"video": VIDEO, "day": "2026-11-01", "country": "IN"}.get(dimension, "YT_SEARCH")
        names = ([dimension] if dimension else []) + metrics
        row = ([value] if dimension else []) + [120] * len(metrics)
        return {"columnHeaders": [{"name": n} for n in names], "rows": [row]}

    def add_item(self, video_id, item_id="item0", position=0):
        self.items[item_id] = {
            "id": item_id,
            "snippet": {
                "playlistId": PLAYLIST,
                "resourceId": {"videoId": video_id},
                "position": position,
            },
        }

    def session(self, limits=Limits(), writes=False):
        ledger = QuotaLedger(limits)
        credentials = Credentials(token="t")
        youtube = build_service("youtube", "v3", credentials, ledger, writes=writes)
        analytics = build_service("youtubeAnalytics", "v2", credentials, ledger)
        return Session(Profile("main", CHANNEL, "main"), ledger, youtube, analytics)
