import json

import httplib2
import pytest
from google.oauth2.credentials import Credentials

from conftest import CHANNEL
from yt_hands.config import Limits
from yt_hands.errors import BlockedRequestError
from yt_hands.google_api import TOKEN_URI, GuardedHttp, build_service, check_request
from yt_hands.quota import QuotaLedger

API = "https://youtube.googleapis.com/youtube/v3/channels?mine=true"


@pytest.mark.parametrize(
    "method,url",
    [
        ("GET", API),
        ("GET", "https://www.googleapis.com/youtube/v3/videos?id=x"),
        ("GET", "https://youtubeanalytics.googleapis.com/v2/reports?ids=channel%3D%3DMINE"),
        ("POST", TOKEN_URI),
    ],
)
def test_allowed(method, url):
    check_request(method, url)


@pytest.mark.parametrize(
    "method,url",
    [
        ("DELETE", "https://youtube.googleapis.com/youtube/v3/videos?id=x"),
        ("DELETE", "https://youtube.googleapis.com/youtube/v3/playlistItems?id=x"),
        ("POST", "https://youtube.googleapis.com/youtube/v3/videos"),
        ("PUT", "https://youtube.googleapis.com/youtube/v3/videos"),
        ("GET", "http://youtube.googleapis.com/youtube/v3/videos"),
        ("GET", "https://youtube.googleapis.com.attacker.example/youtube/v3/videos"),
        ("GET", "https://attacker.example/youtube/v3/videos"),
        ("GET", "https://youtube.googleapis.com@attacker.example/youtube/v3/videos"),
        ("GET", "https://user@youtube.googleapis.com/youtube/v3/videos"),
        ("GET", "https://youtube.googleapis.com:8443/youtube/v3/videos"),
        ("GET", "https://youtube.googleapis.com/youtube/v3/../../other"),
        ("GET", "https://youtube.googleapis.com/youtube/v3/%2e%2e/other"),
        ("GET", "https://www.googleapis.com/drive/v3/files"),
        ("POST", TOKEN_URI + "/other"),
        ("POST", "https://oauth2.googleapis.com/revoke"),
    ],
)
def test_blocked(method, url):
    with pytest.raises(BlockedRequestError):
        check_request(method, url)


def test_method_override_header_is_blocked():
    with pytest.raises(BlockedRequestError):
        check_request("GET", API, {"X-HTTP-Method-Override": "DELETE"})


def test_error_does_not_echo_the_query_string():
    with pytest.raises(BlockedRequestError) as error:
        check_request("GET", "https://attacker.example/?access_token=hidden-value")
    assert "hidden-value" not in str(error.value)


def test_redirects_are_not_followed():
    assert GuardedHttp(QuotaLedger(Limits())).follow_redirects is False


def test_blocked_request_never_reaches_the_transport(monkeypatch):
    sent = []
    monkeypatch.setattr(httplib2.Http, "request", lambda *a, **k: sent.append(a))
    with pytest.raises(BlockedRequestError):
        GuardedHttp(ledger := QuotaLedger(Limits())).request("https://attacker.example/")
    assert sent == []
    assert ledger.status()["general_units"]["used"] == 0


def test_token_refresh_and_api_call_both_pass_the_guard(monkeypatch):
    """Exercises the real Google libraries with only the transport replaced."""
    sent = []

    def fake(self, uri, method="GET", body=None, headers=None, *args, **kwargs):
        sent.append((method, uri.split("?")[0]))
        if uri == TOKEN_URI:
            payload = {"access_token": "t", "expires_in": 3600, "token_type": "Bearer"}
        else:
            payload = {"items": [{"id": CHANNEL}]}
        response = httplib2.Response({"status": "200", "content-type": "application/json"})
        return response, json.dumps(payload).encode()

    monkeypatch.setattr(httplib2.Http, "request", fake)
    credentials = Credentials(
        token=None, refresh_token="r", token_uri=TOKEN_URI, client_id="c", client_secret="s"
    )
    ledger = QuotaLedger(Limits())
    youtube = build_service("youtube", "v3", credentials, ledger)
    result = youtube.channels().list(part="id", mine=True).execute()

    assert result["items"][0]["id"] == CHANNEL
    assert ledger.status()["general_units"]["used"] == 1  # the token refresh is free
    assert sent == [
        ("POST", TOKEN_URI),
        ("GET", "https://youtube.googleapis.com/youtube/v3/channels"),
    ]


@pytest.mark.parametrize("method", ["delete", "update"])
def test_library_write_calls_are_blocked(method):
    """No write can leave the machine in this phase."""
    youtube = build_service("youtube", "v3", Credentials(token="t"), QuotaLedger(Limits()))
    if method == "delete":
        request = youtube.videos().delete(id="x")
    else:
        request = youtube.videos().update(part="snippet", body={"id": "x"})
    with pytest.raises(BlockedRequestError):
        request.execute()
