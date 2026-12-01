import json

import pytest

from conftest import CHANNEL
from fake_youtube import FOREIGN, PLAYLIST, SECOND, VIDEO, FakeYouTube
from yt_hands import audit, execute, plans, undo
from yt_hands.config import Limits
from yt_hands.errors import InputError, PlanError, QuotaError, YtHandsError

FUTURE = "2099-01-01T10:00:00+05:30"


@pytest.fixture
def youtube(monkeypatch):
    return FakeYouTube(monkeypatch)


def apply(youtube, plan, limits=Limits()):
    session = youtube.session(limits, writes=True)
    return execute.run(plans.load(plan["plan_id"]), session, "pending", "typed")


def test_planning_changes_nothing(youtube):
    session = youtube.session()  # a read connection is enough to plan
    plans.video_update(session, VIDEO, title="New")
    plans.soft_delete(session, [VIDEO])
    plans.playlist_create(session, "P")
    plans.channel_update(session, description="x")
    assert youtube.writes == []


def test_update_preserves_every_other_field(youtube):
    plan = plans.video_update(youtube.session(), VIDEO, title="New title")
    apply(youtube, plan)
    resource = youtube.videos[VIDEO]
    assert resource["snippet"]["title"] == "New title"
    assert resource["snippet"]["description"] == "Old description"
    assert resource["snippet"]["tags"] == ["one"]
    assert resource["snippet"]["defaultAudioLanguage"] == "hi"
    method, name, body = youtube.writes[0]
    assert (method, name) == ("PUT", "videos")
    assert "status" not in body  # privacy is untouched by a metadata update


def test_metadata_update_cannot_change_privacy(youtube):
    with pytest.raises(InputError, match="cannot be changed here"):
        plans.video_update(youtube.session(), VIDEO, privacy="public")


def test_diff_shows_before_after_cost_and_id(youtube):
    plan = plans.video_update(youtube.session(), VIDEO, title="New title")
    text = plans.render(plan)
    assert plan["plan_id"] in text
    assert 'title: "Old title" -> "New title"' in text
    assert "50 writes" in text


def test_diff_exposes_hidden_characters(youtube):
    youtube.videos[VIDEO]["snippet"]["title"] = "safe‮evil\x1b[2J"
    plan = plans.video_update(youtube.session(), VIDEO, title="New")
    text = plans.render(plan)
    assert "‮" not in text and "\x1b" not in text
    assert "\\u{202e}" in text


def test_a_plan_runs_only_once(youtube):
    plan = plans.video_update(youtube.session(), VIDEO, title="New")
    apply(youtube, plan)
    with pytest.raises(PlanError):
        apply(youtube, plan)
    with pytest.raises(PlanError):
        execute.run(plan, youtube.session(writes=True), "pending", "typed")
    assert len(youtube.writes) == 1


def test_stale_plan_is_refused_before_any_write(youtube):
    plan = plans.privacy(youtube.session(), [VIDEO, SECOND], "private")
    youtube.videos[SECOND]["snippet"]["title"] = "x"
    youtube.videos[SECOND]["status"]["privacyStatus"] = "public"
    with pytest.raises(PlanError, match="changed since"):
        apply(youtube, plan)
    assert youtube.writes == []
    assert audit.entries(plan["plan_id"])[-1]["event"] == "refused"


@pytest.mark.parametrize("field,value", [("channel_id", "UC" + "z" * 22), ("profile", "x")])
def test_plan_for_another_channel_is_refused(youtube, field, value):
    plan = plans.video_update(youtube.session(), VIDEO, title="New")
    plan[field] = value
    plans.save(plan)
    with pytest.raises(PlanError, match="different profile"):
        apply(youtube, plan)
    assert youtube.writes == []


def test_wrong_authorized_channel_is_refused(youtube):
    plan = plans.video_update(youtube.session(), VIDEO, title="New")
    youtube.channel["id"] = "UC" + "z" * 22
    with pytest.raises(YtHandsError, match="Channel mismatch"):
        apply(youtube, plan)
    assert youtube.writes == []


def test_other_peoples_videos_cannot_be_planned(youtube):
    with pytest.raises(InputError, match="not on this profile"):
        plans.video_update(youtube.session(), FOREIGN, title="New")


def test_batch_cap(youtube):
    session = youtube.session(Limits(batch_cap=1))
    with pytest.raises(PlanError, match="batch cap"):
        plans.privacy(session, [VIDEO, SECOND], "private")
    assert session.ledger.status()["general_units"]["used"] == 0
    plan = plans.privacy(youtube.session(), [VIDEO, SECOND], "private")
    with pytest.raises(PlanError, match="batch cap"):
        apply(youtube, plan, Limits(batch_cap=1))
    assert youtube.writes == []


def test_budget_is_checked_before_a_batch_starts(youtube):
    plan = plans.privacy(youtube.session(Limits(general_units=60)), [VIDEO, SECOND], "private")
    with pytest.raises(QuotaError, match="remain"):
        apply(youtube, plan, Limits(general_units=60))
    assert youtube.writes == []


@pytest.mark.parametrize(
    "changes",
    [
        {"target": "videoAAAAA1", "changes": {"title": "<b>"}},
        {"changes": {"made_up": 1}},
        {"kind": "video_delete"},
        {"before": None},
        {"target": 5},
    ],
)
def test_edited_plan_files_are_rejected(youtube, changes):
    plan = plans.video_update(youtube.session(), VIDEO, title="New")
    plan["items"][0].update(changes)
    plans.save(plan)
    with pytest.raises(PlanError, match="damaged or was edited"):
        apply(youtube, plan)
    assert youtube.writes == []


@pytest.mark.parametrize("plan_id", ["../../x", "ABCDEF123456", "a"])
def test_plan_ids_cannot_traverse_paths(plan_id):
    with pytest.raises(InputError):
        plans.load(plan_id)


def test_playlist_add_cannot_be_redirected_by_editing_the_file(youtube):
    plan = plans.playlist_add(youtube.session(), PLAYLIST, [VIDEO])
    plan["items"][0]["changes"]["video_id"] = SECOND
    plans.save(plan)
    with pytest.raises(PlanError, match="damaged or was edited"):
        apply(youtube, plan)
    assert youtube.writes == []


def test_removing_the_stored_warning_does_not_hide_it(youtube):
    youtube.videos[VIDEO]["status"]["privacyStatus"] = "private"
    plan = plans.privacy(youtube.session(), [VIDEO], "public")
    plan["items"][0].pop("warnings", None)
    assert "PUBLIC" in plans.render(plan)


def test_undo_clears_a_field_that_was_unset(youtube):
    plan = plans.channel_update(youtube.session(), keywords=["a"])
    apply(youtube, plan)
    apply(youtube, undo.plan_undo(youtube.session(), plan["plan_id"]))
    assert youtube.channel["brandingSettings"]["channel"]["keywords"] == ""


def test_soft_delete_and_undo(youtube):
    plan = plans.soft_delete(youtube.session(), [VIDEO])
    apply(youtube, plan)
    assert youtube.videos[VIDEO]["status"]["privacyStatus"] == "private"
    reverse = undo.plan_undo(youtube.session(), plan["plan_id"])
    assert "PUBLIC" in plans.render(reverse)
    assert len(youtube.writes) == 1  # undo is only a plan until confirmed
    apply(youtube, reverse)
    assert youtube.videos[VIDEO]["status"]["privacyStatus"] == "public"
    assert all(method != "DELETE" for method, _, _ in youtube.writes)


def test_schedule_is_cancelled_by_soft_delete_and_past_time_not_restored(youtube):
    status = youtube.videos[VIDEO]["status"]
    status.update(privacyStatus="private", publishAt="2020-01-01T00:00:00Z")
    plan = plans.soft_delete(youtube.session(), [VIDEO])
    apply(youtube, plan)
    assert "publishAt" not in youtube.videos[VIDEO]["status"]
    with pytest.raises(PlanError, match="would publish at once"):
        undo.plan_undo(youtube.session(), plan["plan_id"])


def test_publish_at(youtube):
    youtube.videos[VIDEO]["status"]["privacyStatus"] = "private"
    plan = plans.publish_at(youtube.session(), VIDEO, FUTURE)
    assert "PUBLIC at 2099-01-01T04:30:00Z" in plans.render(plan)
    apply(youtube, plan)
    assert youtube.videos[VIDEO]["status"]["publishAt"] == "2099-01-01T04:30:00Z"
    assert youtube.videos[VIDEO]["status"]["privacyStatus"] == "private"


@pytest.mark.parametrize("when", ["2020-01-01T00:00:00Z", "tomorrow", "2099-01-01"])
def test_publish_at_rejects_past_or_vague_times(youtube, when):
    with pytest.raises(InputError):
        plans.publish_at(youtube.session(), VIDEO, when)


def test_partial_failure_stops_and_logs(youtube):
    youtube.fail_write_number = 2
    youtube.videos[SECOND]["status"]["privacyStatus"] = "public"
    plan = plans.privacy(youtube.session(), [VIDEO, SECOND], "unlisted")
    with pytest.raises(PlanError, match="1 item\\(s\\) succeeded"):
        apply(youtube, plan)
    events = [entry["event"] for entry in audit.entries(plan["plan_id"])]
    assert events == ["attempt", "success", "attempt", "failed"]
    reverse = undo.plan_undo(youtube.session(), plan["plan_id"])
    assert [item["target"] for item in reverse["items"]] == [VIDEO]


def test_audit_log_has_snapshots_and_only_grows(youtube):
    first = plans.video_update(youtube.session(), VIDEO, title="A")
    apply(youtube, first)
    size = audit.path().stat().st_size
    start = audit.path().read_bytes()
    apply(youtube, plans.video_update(youtube.session(), VIDEO, title="B"))
    assert audit.path().read_bytes()[:size] == start
    success = [e for e in audit.entries(first["plan_id"]) if e["event"] == "success"][0]
    assert success["before"]["title"] == "Old title"
    assert success["after"]["title"] == "A"
    assert success["time"] and success["approval"] == "typed"


def test_nothing_is_sent_if_the_audit_log_cannot_be_written(youtube, monkeypatch):
    plan = plans.video_update(youtube.session(), VIDEO, title="A")

    def fail(*args, **kwargs):
        raise OSError("disk full")

    monkeypatch.setattr(audit, "record", fail)
    with pytest.raises(OSError):
        apply(youtube, plan)
    assert youtube.writes == []


def test_playlist_create_update_and_undo(youtube):
    plan = plans.playlist_create(youtube.session(), "New list", privacy="public")
    result = apply(youtube, plan)
    new_id = result["succeeded"][0]["result_id"]
    reverse = undo.plan_undo(youtube.session(), plan["plan_id"])
    apply(youtube, reverse)
    assert youtube.playlists[new_id]["status"]["privacyStatus"] == "private"

    update = plans.playlist_update(youtube.session(), PLAYLIST, title="Renamed")
    apply(youtube, update)
    assert youtube.playlists[PLAYLIST]["snippet"]["description"] == "d"
    assert youtube.playlists[PLAYLIST]["status"]["privacyStatus"] == "public"


def test_playlist_add_then_undo(youtube):
    plan = plans.playlist_add(youtube.session(), PLAYLIST, [VIDEO, FOREIGN])
    apply(youtube, plan)
    assert len(youtube.items) == 2
    with pytest.raises(InputError, match="already in"):
        plans.playlist_add(youtube.session(), PLAYLIST, [VIDEO])
    apply(youtube, undo.plan_undo(youtube.session(), plan["plan_id"]))
    assert youtube.items == {}


def test_playlist_remove_then_undo(youtube):
    youtube.add_item(VIDEO)
    plan = plans.playlist_remove(youtube.session(), PLAYLIST, [VIDEO])
    assert "video is not deleted" in plans.render(plan)
    apply(youtube, plan)
    assert youtube.items == {} and VIDEO in youtube.videos
    apply(youtube, undo.plan_undo(youtube.session(), plan["plan_id"]))
    assert [i["snippet"]["resourceId"]["videoId"] for i in youtube.items.values()] == [VIDEO]


def test_channel_update_keeps_name_country_and_banner(youtube):
    plan = plans.channel_update(
        youtube.session(), description="New", keywords=["music", "indie rock"]
    )
    apply(youtube, plan)
    branding = youtube.channel["brandingSettings"]
    assert branding["channel"] == {
        "title": "Name",
        "description": "New",
        "country": "IN",
        "keywords": 'music "indie rock"',
    }
    assert branding["image"] == {"bannerExternalUrl": "banner"}
    assert plan["items"][0]["target"] == CHANNEL


def test_channel_name_cannot_be_changed(youtube):
    with pytest.raises(TypeError):
        plans.channel_update(youtube.session(), "New name")
    with pytest.raises(InputError, match="cannot be changed"):
        plans.channel_update(youtube.session(), title="New name")


@pytest.mark.parametrize(
    "changes",
    [
        {"title": ""},
        {"title": "x" * 101},
        {"title": "a<b"},
        {"title": "hidden‮"},
        {"description": "é" * 2600},
        {"tags": ["a,b"]},
        {"tags": ["x" * 100] * 6},
        {"language": "english"},
        {"category_id": "music"},
    ],
)
def test_invalid_values(youtube, changes):
    with pytest.raises(InputError):
        plans.video_update(youtube.session(), VIDEO, **changes)


def test_unchanged_values_make_no_plan(youtube):
    with pytest.raises(InputError, match="Nothing to change"):
        plans.video_update(youtube.session(), VIDEO, title="Old title")
    assert plans.listing() == []


def test_audit_is_json_lines(youtube):
    apply(youtube, plans.video_update(youtube.session(), VIDEO, description="two\nlines"))
    for line in audit.path().read_text(encoding="utf-8").splitlines():
        json.loads(line)
