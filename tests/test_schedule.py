from datetime import datetime, timedelta, timezone

import pytest

from fake_youtube import VIDEO, FakeYouTube
from yt_hands import audit, auth, plans, runner, schedule
from yt_hands.cli import main
from yt_hands.errors import InputError, PlanError
from yt_hands.writes import common


@pytest.fixture
def youtube(monkeypatch):
    return FakeYouTube(monkeypatch)


def approved(youtube, minutes_ahead=30, window=60):
    plan = plans.video_update(youtube.session(), VIDEO, title="Later")
    moment = datetime.now(timezone.utc) + timedelta(minutes=minutes_ahead)
    schedule.approve(plan, moment, window)
    return plan["plan_id"]


def clock(monkeypatch, minutes):
    """Move 'now' forward for the scheduler."""
    later = datetime.now(timezone.utc) + timedelta(minutes=minutes)

    class Later(datetime):
        @classmethod
        def now(cls, tz=None):
            return later

    monkeypatch.setattr(schedule, "datetime", Later)


def run(youtube):
    return schedule.run_due(lambda profile: youtube.session(writes=True))


def test_runs_once_at_the_time_and_not_before(youtube, monkeypatch):
    plan_id = approved(youtube)
    assert run(youtube) == [] and youtube.writes == []
    clock(monkeypatch, 31)
    assert run(youtube) == [{"plan_id": plan_id, "result": "success"}]
    assert run(youtube) == []
    assert len(youtube.writes) == 1
    success = [e for e in audit.entries(plan_id) if e["event"] == "success"]
    assert success[0]["approval"] == "scheduled"


def test_approval_cannot_also_be_executed_now(youtube):
    plan_id = approved(youtube)
    with pytest.raises(PlanError):
        plans.load(plan_id)


def test_missed_window_expires(youtube, monkeypatch):
    approved(youtube)
    clock(monkeypatch, 30 + 61)
    assert run(youtube)[0]["result"] == "expired"
    assert youtube.writes == []


@pytest.mark.parametrize(
    "edit",
    [
        lambda p: p["items"][0]["changes"].update(title="Tampered"),
        lambda p: p.update(run_at="2020-01-01T00:00:00Z"),
        lambda p: p.update(window_minutes=100000),
        lambda p: p.pop("signature"),
    ],
)
def test_edited_approval_is_void(youtube, monkeypatch, edit):
    plan_id = approved(youtube)
    stored = plans.load(plan_id, "scheduled")
    edit(stored)
    plans.save(stored, "scheduled")
    clock(monkeypatch, 31)
    assert run(youtube)[0]["result"] == "refused"
    assert youtube.writes == []


def test_forged_approval_without_the_key_is_refused(youtube, store):
    plan = plans.video_update(youtube.session(), VIDEO, title="Forged")
    approved_id = approved(youtube)  # creates a key
    forged = {**plan, "run_at": common.utc_text(datetime.now(timezone.utc)),
              "window_minutes": 60, "signature": "0" * 64}
    plans.save(forged, "scheduled")
    results = {r["plan_id"]: r["result"] for r in run(youtube)}
    assert results == {plan["plan_id"]: "refused"} and approved_id not in results
    assert youtube.writes == []


def test_stale_state_at_run_time(youtube, monkeypatch):
    plan_id = approved(youtube)
    youtube.videos[VIDEO]["snippet"]["title"] = "Edited in Studio"
    clock(monkeypatch, 31)
    assert "changed since" in run(youtube)[0]["detail"]
    assert youtube.writes == [] and run(youtube) == []
    assert plans.load(plan_id, "used")


def test_failed_write_is_not_retried(youtube, monkeypatch):
    approved(youtube)
    youtube.fail_write_number = 1
    clock(monkeypatch, 31)
    assert run(youtube)[0]["result"] == "failed"
    assert run(youtube) == [] and len(youtube.writes) == 1


def test_cancel(youtube, monkeypatch):
    plan_id = approved(youtube)
    schedule.cancel(plan_id)
    clock(monkeypatch, 31)
    assert run(youtube) == [] and youtube.writes == []


@pytest.mark.parametrize(
    "when,window",
    [("2020-01-01T00:00:00Z", 60), ("2099-01-01T00:00:00Z", 60), (None, 5), (None, 2000)],
)
def test_time_limits(when, window):
    when = when or common.utc_text(datetime.now(timezone.utc) + timedelta(hours=1))
    with pytest.raises(InputError):
        schedule.run_time(when, window)


@pytest.mark.parametrize("command", ["execute", "approve"])
def test_confirmation_needs_a_terminal(youtube, monkeypatch, store, capsys, command):
    """Piped input, which is how a script or an agent would answer, is refused."""
    from conftest import CHANNEL
    from yt_hands import cli_writes

    main(["init", "--channel-id", CHANNEL])
    plan = plans.video_update(youtube.session(), VIDEO, title="New")
    monkeypatch.setattr(auth, "load_write_credentials", lambda profile: None)
    monkeypatch.setattr(cli_writes, "connect_write", lambda p: youtube.session(writes=True))
    monkeypatch.setattr("builtins.input", lambda prompt: plan["plan_id"])
    args = [command, plan["plan_id"]]
    if command == "approve":
        args += ["--at", common.utc_text(datetime.now(timezone.utc) + timedelta(hours=1))]
    assert main(args) == 1
    assert "interactive terminal" in capsys.readouterr().err
    assert youtube.writes == [] and plans.load(plan["plan_id"])


@pytest.mark.parametrize("answer,written", [("wrong", 0), ("yes", 0), (None, 1)])
def test_typed_confirmation(youtube, monkeypatch, answer, written):
    from conftest import CHANNEL
    from yt_hands import cli_writes

    main(["init", "--channel-id", CHANNEL])
    plan = plans.video_update(youtube.session(), VIDEO, title="New")
    monkeypatch.setattr(cli_writes, "connect_write", lambda p: youtube.session(writes=True))
    monkeypatch.setattr(cli_writes.sys.stdin, "isatty", lambda: True, raising=False)
    monkeypatch.setattr("builtins.input", lambda prompt: answer or plan["plan_id"])
    assert main(["execute", plan["plan_id"]]) == (0 if written else 1)
    assert len(youtube.writes) == written


def test_runner_passes_paths_outside_the_script(monkeypatch):
    seen = {}
    monkeypatch.setattr(runner.sys, "platform", "win32")
    monkeypatch.setattr(runner, "_powershell", lambda script, **env: seen.update(env, s=script))
    runner.install()
    assert seen["YTH_PYTHON"] not in seen["s"]
    assert "AllowStartIfOnBatteries" in seen["s"]
