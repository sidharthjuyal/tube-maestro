"""Dashboard tests: the core runs against a fake YouTube. No real writes, no network."""

import re
from datetime import date, datetime, time, timedelta, timezone
from pathlib import Path

import pytest
import streamlit as st
from streamlit import config as streamlit_config
from streamlit.testing.v1 import AppTest

from conftest import CHANNEL, OTHER_CHANNEL
from fake_youtube import PLAYLIST, VIDEO, FakeYouTube
from yt_hands import audit, auth, monetization, plans, quota, reads, session
from yt_hands.config import create_config
from yt_hands.errors import ConfigError, InputError, PlanError
from yt_hands.ui import guard, launch, logic

UI = Path(__file__).parent.parent / "src" / "yt_hands" / "ui"
EVIL = "![x](https://attacker.example/steal) **bold** <img src=x onerror=alert(1)>"
VIEWS = ["overview", "monetization", "videos", "analytics", "actions", "audit", "checklist"]


@pytest.fixture
def youtube(monkeypatch):
    fake = FakeYouTube(monkeypatch)
    fake.videos[VIDEO]["snippet"]["title"] = EVIL
    create_config(CHANNEL)
    monkeypatch.setattr(session, "connect", lambda profile=None: fake.session())
    monkeypatch.setattr(session, "connect_write", lambda profile=None: fake.session(writes=True))
    monkeypatch.setattr(auth, "has_token", lambda profile, access="read": True)
    st.cache_data.clear()
    yield fake
    st.cache_data.clear()


def page(view, **state):
    script = (
        "from yt_hands.ui import common\n"
        f"from yt_hands.ui.views import {view} as view\n"
        "ctx = common.context()\n"
        "view.render(ctx) if ctx else None\n"
    )
    at = AppTest.from_string(script, default_timeout=60)
    for key, value in state.items():
        at.session_state[key] = value
    return at.run()


def button(at, label):
    return next(b for b in at.button if b.label == label)


def markdown_like(at):
    """Everything on the page that Streamlit would interpret as Markdown."""
    found = []
    for kind in ("markdown", "caption", "title", "header", "subheader", "success", "error",
                 "warning", "info"):
        found += [str(e.value) for e in getattr(at, kind)]
    for kind in ("button", "checkbox", "radio", "selectbox", "text_input", "text_area"):
        found += [str(e.label) for e in getattr(at, kind)]
    return "\n".join(found)


@pytest.mark.parametrize("view", VIEWS)
def test_every_page_renders_without_writing(youtube, view):
    at = page(view)
    assert not at.exception, at.exception[0].message if at.exception else ""
    assert not at.error, [e.value for e in at.error]
    assert "Channel verified" in markdown_like(at)
    assert youtube.writes == []
    assert "attacker.example" not in markdown_like(at)


def test_channel_mismatch_shows_red_and_blocks_writes(youtube):
    plan = plans.video_update(youtube.session(), VIDEO, title="New")
    youtube.channel["id"] = OTHER_CHANNEL
    at = page("actions", review=plan["plan_id"])
    assert "blocked" in at.error[0].value
    assert button(at, "Confirm and apply").disabled
    assert youtube.writes == []


def test_without_write_access_confirm_is_disabled(youtube, monkeypatch):
    monkeypatch.setattr(auth, "has_token", lambda profile, access="read": access == "read")
    plan = plans.video_update(youtube.session(), VIDEO, title="New")
    at = page("actions", review=plan["plan_id"])
    assert button(at, "Confirm and apply").disabled
    assert button(at, "Enable writes").disabled  # until the box is ticked
    at.checkbox(key="agree").check().run()
    assert not button(at, "Enable writes").disabled


def test_confirm_applies_once_and_reruns_never_repeat(youtube):
    plan = plans.video_update(youtube.session(), VIDEO, title="New")
    at = page("actions", review=plan["plan_id"])
    assert youtube.writes == []  # showing the diff changes nothing
    button(at, "Confirm and apply").click().run()
    assert len(youtube.writes) == 1
    at.run()
    at.run()
    assert len(youtube.writes) == 1
    assert not [b for b in at.button if b.label == "Confirm and apply"]


def test_repeated_execute_on_the_same_plan_is_rejected(youtube):
    plan = plans.video_update(youtube.session(), VIDEO, title="New")
    logic.apply_plan(plan["plan_id"], "main")
    with pytest.raises(PlanError):
        logic.apply_plan(plan["plan_id"], "main")
    assert len(youtube.writes) == 1
    assert audit.entries(plan["plan_id"])[-1]["approval"] == "dashboard-button"


def test_two_tabs_cannot_apply_one_plan_twice(youtube):
    plan = plans.video_update(youtube.session(), VIDEO, title="New")
    first = page("actions", review=plan["plan_id"])
    second = page("actions", review=plan["plan_id"])
    button(first, "Confirm and apply").click().run()
    button(second, "Confirm and apply").click().run()
    assert len(youtube.writes) == 1


def test_going_public_needs_an_extra_tick(youtube):
    youtube.videos[VIDEO]["status"]["privacyStatus"] = "private"
    plan = plans.privacy(youtube.session(), [VIDEO], "public")
    at = page("actions", review=plan["plan_id"])
    assert button(at, "Confirm and apply").disabled
    at.checkbox(key=f"public-{plan['plan_id']}").check().run()
    assert not button(at, "Confirm and apply").disabled


def test_plan_for_another_profile_is_not_applied(youtube):
    plan = plans.video_update(youtube.session(), VIDEO, title="New")
    with pytest.raises(InputError, match="another profile"):
        logic.apply_plan(plan["plan_id"], "second")
    assert youtube.writes == []


def test_youtube_text_never_reaches_markdown(youtube):
    plan = plans.video_update(youtube.session(), VIDEO, description="x")
    youtube.channel["snippet"]["title"] = EVIL
    for at in (page("overview"), page("actions", review=plan["plan_id"])):
        assert not at.exception
        assert "attacker.example" not in markdown_like(at)
    assert any(EVIL[:20] in t.value for t in page("overview").text)


def test_undo_goes_through_review(youtube):
    plan = plans.soft_delete(youtube.session(), [VIDEO])
    logic.apply_plan(plan["plan_id"], "main")
    at = page("audit")
    button(at, "Undo (preview first)").click().run()
    assert len(youtube.writes) == 1
    assert at.session_state["review"] != plan["plan_id"]
    assert button(at, "Confirm and apply").disabled  # it would make the video public again


def test_privacy_page_builds_a_plan_without_writing(youtube):
    at = page("actions")
    at.segmented_control(key="section").set_value("Playlists").run()
    at.text_input(key="new-title").input("Covers")  # form values are sent with the button
    button(at, "Preview new playlist").click().run()
    assert "review" in at.session_state and youtube.writes == []


def test_videos_table_joins_watch_time(youtube):
    videos = reads.all_videos(youtube.session())["videos"]
    from yt_hands import analytics

    rows = logic.video_rows(videos, analytics.report(youtube.session(), "videos"))
    row = next(r for r in rows if r["ID"] == VIDEO)
    assert row["Watch time (min)"] == 120 and row["Avg view (s)"] == 120


def test_videos_report_takes_no_filter(youtube):
    from yt_hands import analytics

    with pytest.raises(InputError):
        analytics.report(youtube.session(), "videos", video_ids=[VIDEO])


def test_playlist_contents_and_categories(youtube):
    youtube.add_item(VIDEO)
    assert reads.playlist_videos(youtube.session(), PLAYLIST)["items"][0]["video_id"] == VIDEO
    assert reads.categories(youtube.session(), "IN")["10"] == "Music"


def test_only_edited_fields_are_planned():
    current = {"title": "a", "description": "line\r\nline", "category_id": "10"}
    entered = {"title": "b", "description": "line\nline", "category_id": "10"}
    assert logic.changed_fields(current, entered) == {"title": "b"}


def test_local_time_becomes_utc():
    moment = logic.local_moment(date(2026, 12, 10), time(18, 0))
    expected = datetime(2026, 12, 10, 18, 0).astimezone().astimezone(timezone.utc)
    assert logic.utc_for(moment) == expected.strftime("%Y-%m-%dT%H:%M:%SZ")


def test_thresholds_change_by_date():
    data = monetization.load_thresholds()
    have = {"subscribers": 1340, "watch_hours": 2000, "public_uploads_90_days": 0}
    early, ads = monetization.progress(data, have, date(2026, 12, 1))
    assert [r["need"] for r in ads["requirements"]] == [1000, 4000]
    assert [r["need"] for r in early["requirements"]] == [500, 3000, 3]
    assert ads["upcoming"][0]["watch_hours"] == 8000 and not ads["met"]
    later = monetization.progress(data, have, date(2027, 2, 1))[1]
    assert later["requirements"][1]["need"] == 8000 and later["upcoming"] == []


def test_public_uploads_in_90_days():
    recent = (datetime.now(timezone.utc) - timedelta(days=5)).strftime("%Y-%m-%dT%H:%M:%SZ")
    videos = [
        {"privacy": "public", "published": recent},
        {"privacy": "private", "published": recent},
        {"privacy": "public", "published": "2020-01-01T00:00:00Z"},
    ]
    assert monetization.public_uploads_since(videos) == 1


@pytest.mark.parametrize(
    "now,expected",
    [
        # 2026-12-01 13:00 UTC is 05:00 Pacific: 19 hours to midnight.
        (datetime(2026, 12, 1, 13, 0, tzinfo=timezone.utc), 19 * 3600),
        (datetime(2026, 12, 2, 7, 59, 59, tzinfo=timezone.utc), 1),
        (datetime(2026, 12, 2, 8, 0, 0, tzinfo=timezone.utc), 24 * 3600),
        # Clocks go back on 2026-11-01, so that Pacific day lasts 25 hours.
        (datetime(2026, 11, 1, 7, 0, 0, tzinfo=timezone.utc), 25 * 3600),
        # Clocks go forward on 2026-03-08: 23 hours.
        (datetime(2026, 3, 8, 8, 0, 0, tzinfo=timezone.utc), 23 * 3600),
    ],
)
def test_time_until_quota_reset(now, expected):
    assert quota.seconds_until_reset(now) == expected


def test_timer_is_shown_and_costs_nothing(youtube):
    at = page("checklist")
    used = session.quota_status()["general_units"]["used"]
    (timer,) = at.sidebar.metric
    assert "quota resets in" in timer.label
    assert re.fullmatch(r"\d\dh \d\dm \d\ds", timer.value)
    at.run()
    assert session.quota_status()["general_units"]["used"] == used


def test_bad_thresholds_file(tmp_path):
    path = tmp_path / "m.yaml"
    path.write_text("last_verified: soon", encoding="utf-8")
    with pytest.raises(ConfigError):
        monetization.load_thresholds(path)


@pytest.mark.parametrize(
    "address,stats,host,ok",
    [
        ("127.0.0.1", False, "127.0.0.1:8501", True),
        ("127.0.0.1", False, "localhost:8501", True),
        ("127.0.0.1", False, None, True),
        (None, False, None, False),
        ("0.0.0.0", False, None, False),
        ("127.0.0.1", True, None, False),
        ("127.0.0.1", False, "evil.example:8501", False),
        ("127.0.0.1", False, "127.0.0.1.evil.example", False),
    ],
)
def test_local_only_guard(address, stats, host, ok):
    assert (guard.problem(address, stats, host) is None) is ok


@pytest.mark.parametrize("address", ["0.0.0.0", "192.168.1.5"])
def test_app_refuses_to_serve_the_network(address):
    before = streamlit_config.get_option("server.address")
    streamlit_config.set_option("server.address", address)
    try:
        at = AppTest.from_file(str(UI / "app.py"), default_timeout=60).run()
        assert "Refusing to run" in at.error[0].value
        assert not at.title
    finally:
        streamlit_config.set_option("server.address", before)


def test_app_runs_with_launcher_settings(youtube):
    before = {name: streamlit_config.get_option(name) for name in
              ("server.address", "browser.gatherUsageStats")}
    streamlit_config.set_option("server.address", "127.0.0.1")
    streamlit_config.set_option("browser.gatherUsageStats", False)
    try:
        at = AppTest.from_file(str(UI / "app.py"), default_timeout=60).run()
        assert not at.exception and not at.error
        assert at.title[0].value == "Overview"
    finally:
        for name, value in before.items():
            streamlit_config.set_option(name, value)


def test_launcher_is_local_and_keeps_protections():
    command = launch.command(8501)
    assert "--server.address=127.0.0.1" in command
    assert "--browser.gatherUsageStats=false" in command
    assert "--logger.hideWelcomeMessage=true" in command
    assert "--client.showErrorLinks=false" in command
    text = " ".join(command) + (UI.parent.parent.parent / ".streamlit" / "config.toml").read_text()
    assert "0.0.0.0" not in text
    assert not re.search(r"enable(XsrfProtection|CORS)\s*=", text)
    with pytest.raises(InputError):
        launch.command(80)


def test_source_rules():
    source = "\n".join(p.read_text(encoding="utf-8") for p in UI.rglob("*.py"))
    for banned in ("unsafe_allow_html", "st.html", "st.code", "eval(", "st.secrets",
                   "load_read_credentials", ".delete(", "build_service"):
        assert banned not in source, banned
    # The dashboard never calls the YouTube API itself.
    assert not re.search(r"\.(videos|playlists|channels|playlistItems|thumbnails)\(\)", source)
    # The write credential loader is only used to check that write access exists.
    assert source.count("load_write_credentials") == 1


def test_no_button_deletes_a_video(youtube):
    for view in ("actions", "audit"):
        at = page(view)
        labels = [b.label.lower() for b in at.button]
        assert not [l for l in labels if "delete" in l and "soft" not in l]


def test_session_state_holds_no_secrets(youtube):
    plan = plans.video_update(youtube.session(), VIDEO, title="New")
    at = page("actions", review=plan["plan_id"])
    state = str(at.session_state)
    assert not re.search(r"(?i)token|secret|credential", state)
