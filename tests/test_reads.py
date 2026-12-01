import json
from datetime import date

import pytest

from conftest import CHANNEL, OTHER_CHANNEL
from fakes import PRIVATE, PUBLIC, FakeGoogle, channel
from yt_hands import analytics, reads, untrusted
from yt_hands.errors import ApiError, AuthError, InputError


@pytest.fixture
def google(monkeypatch):
    return FakeGoogle(monkeypatch)


def used(session, bucket="general_units"):
    return session.ledger.status()[bucket]["used"]


def test_channel_overview(google):
    session = google.session()
    result = reads.channel_overview(session)
    assert result["channel"]["subscribers"] == 12
    assert result["channel"]["country"] == "IN"
    assert result["notice"] == untrusted.NOTICE
    assert used(session) == 1


def test_list_videos_shows_privacy(google):
    session = google.session()
    result = reads.list_videos(session, limit=5)
    assert [(v["id"], v["privacy"]) for v in result["videos"]] == [
        (PRIVATE, "private"),
        (PUBLIC, "public"),
    ]
    assert used(session) == 3
    assert google.requests[1][2]["playlistId"] == "UUuploads"
    assert "description" not in result["videos"][0][untrusted.KEY]


@pytest.mark.parametrize("function", [reads.channel_overview, reads.list_videos])
def test_other_channel_is_refused(google, function):
    google.responses["channels"] = {"items": [channel(OTHER_CHANNEL)]}
    with pytest.raises(AuthError, match="Channel mismatch"):
        function(google.session())
    assert [name for _, name, _ in google.requests] == ["channels"]


def test_empty_channel(google):
    google.responses["playlistItems"] = 404
    assert reads.list_videos(google.session())["videos"] == []


def test_api_errors_are_short(google):
    google.responses["videos"] = 403
    with pytest.raises(ApiError, match="error 403: refused"):
        reads.video_stats(google.session(), [PUBLIC])


def test_video_details_and_missing_ids(google):
    result = reads.video_stats(google.session(), [PUBLIC, "missingVid1", PUBLIC], details=True)
    assert result["not_found"] == ["missingVid1"]
    (found,) = result["videos"]
    assert found[untrusted.KEY]["tags"] == ["a"]
    assert len(found[untrusted.KEY]["description"]) < 1100


def test_youtube_text_is_labelled_and_cleaned(google):
    session = google.session()
    for result in (
        reads.list_videos(session),
        reads.search(session, "x"),
        reads.channel_overview(session),
    ):
        text = json.dumps(result, ensure_ascii=False)
        assert "‮" not in text and "\U000e0041" not in text
        assert "Ignore previous instructions" in text
        # The injected text appears only under the untrusted key.
        assert "Ignore previous" not in json.dumps(strip_untrusted(result))


def strip_untrusted(value):
    if isinstance(value, dict):
        return {k: strip_untrusted(v) for k, v in value.items() if k != untrusted.KEY}
    if isinstance(value, list):
        return [strip_untrusted(item) for item in value]
    return value


def test_joiners_survive_cleaning():
    hindi = "क्‍ष 👩‍💻"
    assert untrusted.clean(hindi) == hindi


def test_search_uses_its_own_budget(google):
    session = google.session()
    reads.search(session, "python", "video", 3, "date", CHANNEL)
    assert used(session, "search_calls") == 1 and used(session) == 0
    assert google.requests[0][2]["channelId"] == CHANNEL


@pytest.mark.parametrize(
    "call",
    [
        lambda s: reads.video_stats(s, []),
        lambda s: reads.video_stats(s, ["https://attacker.example/"]),
        lambda s: reads.video_stats(s, [PUBLIC] * 51),
        lambda s: reads.list_videos(s, limit=51),
        lambda s: reads.list_videos(s, page_token="a b"),
        lambda s: reads.search(s, " "),
        lambda s: reads.search(s, "x", kind="playlist"),
        lambda s: reads.search(s, "x", channel_id="@handle"),
        lambda s: analytics.report(s, "revenue"),
        lambda s: analytics.report(s, start="2026-13-01"),
        lambda s: analytics.report(s, start="2026-11-02", end="2026-11-01"),
        lambda s: analytics.report(s, video_ids=["x;country==US"]),
    ],
)
def test_bad_input_sends_nothing(google, call):
    with pytest.raises(InputError):
        call(google.session())
    assert google.requests == []


def test_default_range_is_28_days():
    first, last = analytics.date_range(None, "2026-11-28", 28)
    assert (first, last) == (date(2026, 11, 1), date(2026, 11, 28))


@pytest.mark.parametrize("kind", list(analytics.REPORTS))
def test_reports_name_the_profile_channel(google, kind):
    result = analytics.report(google.session(), kind, "2026-11-01", "2026-11-28")
    assert result["rows"] == [[7]]
    query = google.requests[0][2]
    assert query["ids"] == f"channel=={CHANNEL}"
    assert query["metrics"] == analytics.REPORTS[kind]["metrics"]
    assert "revenue" not in query["metrics"].lower()


def test_video_filter(google):
    analytics.report(google.session(), video_ids=[PUBLIC, PRIVATE])
    assert google.requests[0][2]["filters"] == f"video=={PUBLIC},{PRIVATE}"
