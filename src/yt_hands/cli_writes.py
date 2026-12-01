"""Write commands. Execution and approval need a person typing in a real terminal."""

from __future__ import annotations

import sys
from pathlib import Path

from . import audit, auth, config, execute, plans, runner, schedule, undo
from .errors import InputError, PlanError
from .session import connect, connect_write


def confirm(plan_id: str, action: str) -> None:
    """Typed confirmation. Refuses piped input, so a script cannot answer for the person."""
    if not (sys.stdin and sys.stdin.isatty()):
        raise PlanError(f"'{action}' must be run by you in an interactive terminal")
    try:
        answer = input(f"Type the plan ID ({plan_id}) to {action}, anything else to stop: ")
    except EOFError:
        answer = ""
    if answer.strip() != plan_id:
        raise PlanError("Not confirmed. Nothing was changed.")


def _show(plan: dict) -> None:
    print(plans.render(plan))
    print(f"\nNothing has changed yet. To apply it: yt-hands execute {plan['plan_id']}")
    print(f"To apply it later:     yt-hands approve {plan['plan_id']} --at 2026-12-05T18:00")


def _planned(function):
    def handler(args) -> None:
        _show(function(connect(args.profile), args))

    return handler


def _list(value: str | None) -> list[str] | None:
    if value is None:
        return None
    return [part.strip() for part in value.split(",") if part.strip()]


def _description(args) -> str | None:
    if args.description_file:
        try:
            return Path(args.description_file).read_text(encoding="utf-8-sig").rstrip("\n")
        except (OSError, UnicodeError):
            raise InputError("Cannot read the description file as UTF-8 text") from None
    return args.description


def _enable_write(args) -> None:
    profile = config.load_config().profile(args.profile)
    print("This adds a second token that can CHANGE the channel. Pick the same Brand Account.")
    title = auth.enable_write(profile)
    print(f"Write access enabled for {profile.channel_id} (title, untrusted: {title!r}).")


def _disable_write(args) -> None:
    profile = config.load_config().profile(args.profile)
    removed = auth.logout(profile, "write")
    print("Local write token removed." if removed else "No local write token to remove.")
    print("Revoking at https://myaccount.google.com/permissions ends all tokens, read too.")


def _execute(args) -> None:
    plan = plans.load(args.plan_id)
    session = connect_write(plan.get("profile"))
    plans.validate(plan, session.ledger.limits)
    if plans.expired(plan):
        raise PlanError("The plan is more than 24 hours old. Make a new one.")
    print(plans.render(plan))
    confirm(plan["plan_id"], "execute")
    result = execute.run(plan, session, source="pending", approval="typed")
    for item in result["succeeded"]:
        extra = f" (new ID {item['result_id']})" if item.get("result_id") else ""
        print(f"done: item {item['item']}{extra}")
        if item.get("warning"):
            print(f"  WARNING: {item['warning']}")
    print(f"To reverse it: yt-hands undo {plan['plan_id']}")


def _approve(args) -> None:
    plan = plans.load(args.plan_id)
    cfg = config.load_config()
    plans.validate(plan, cfg.limits)
    if plans.expired(plan):
        raise PlanError("The plan is more than 24 hours old. Make a new one.")
    auth.load_write_credentials(cfg.profile(plan.get("profile")))  # fail now, not at run time
    moment = schedule.run_time(args.at, args.window)
    print(plans.render(plan))
    local = moment.astimezone().strftime("%Y-%m-%d %H:%M %Z")
    print(f"\nRuns once, without asking again, at {local} (window {args.window} minutes).")
    confirm(plan["plan_id"], "approve")
    schedule.approve(plan, moment, args.window)
    print("Approved. The computer must be awake and signed in, with the runner installed:")
    print("  yt-hands runner install")


def _scheduled_list(args) -> None:
    waiting = plans.listing("scheduled")
    if not waiting:
        print("Nothing scheduled.")
    for plan in waiting:
        print(f"{plans.render(plan)}\nRuns at {plan.get('run_at')} UTC\n")


def _scheduled_cancel(args) -> None:
    schedule.cancel(args.plan_id)
    print(f"Cancelled {args.plan_id}.")


def _run_due(args) -> None:
    for result in schedule.run_due(connect_write):
        print(f"{result['plan_id']}: {result['result']} {result.get('detail', '')}".rstrip())


def _plans(args) -> None:
    waiting = [plan for plan in plans.listing() if not plans.expired(plan)]
    if not waiting:
        print("No pending plans.")
    for plan in waiting:
        print(f"{plan['plan_id']}  {plan['action']}  {len(plan['items'])} item(s)  "
              f"expires {plan['expires']}")


def _show_plan(args) -> None:
    _show(plans.load(args.plan_id))


def _audit(args) -> None:
    for entry in audit.entries(args.plan_id)[-args.limit:]:
        print(f"{entry['time']}  {entry['plan_id']}  {entry['event']:9}  "
              f"{entry.get('kind', '')} {entry.get('target') or ''}  {entry.get('error', '')}")
    print(f"Full snapshots: {audit.path()}")


def add_commands(commands) -> None:
    def add(parent, name, handler, text, profile=True):
        command = parent.add_parser(name, help=text)
        if profile:
            command.add_argument("--profile")
        command.set_defaults(run=handler)
        return command

    add(commands, "enable-write", _enable_write, "add a separate token that can make changes")
    add(commands, "disable-write", _disable_write, "remove the local write token")

    plan = commands.add_parser("plan", help="prepare a change (nothing is applied)")
    kinds = plan.add_subparsers(required=True, metavar="change")

    def text_options(command, title=True):
        if title:
            command.add_argument("--title")
        command.add_argument("--description")
        command.add_argument("--description-file")
        command.add_argument("--language")

    video = add(kinds, "video", _planned(lambda s, a: plans.video_update(
        s, a.video_id, title=a.title, description=_description(a), tags=_list(a.tags),
        category_id=a.category, language=a.language)), "title, description, tags and so on")
    video.add_argument("video_id")
    text_options(video)
    video.add_argument("--tags", help="comma separated; empty string clears them")
    video.add_argument("--category", help="category number")

    command = add(kinds, "privacy", _planned(
        lambda s, a: plans.privacy(s, a.video_ids, a.value)), "change privacy")
    command.add_argument("value", choices=("public", "unlisted", "private"))
    command.add_argument("video_ids", nargs="+", metavar="VIDEO_ID")

    command = add(kinds, "delete", _planned(
        lambda s, a: plans.soft_delete(s, a.video_ids)), "soft delete: set private")
    command.add_argument("video_ids", nargs="+", metavar="VIDEO_ID")

    command = add(kinds, "publish-at", _planned(
        lambda s, a: plans.publish_at(s, a.video_id, a.when)), "YouTube publishes at a time")
    command.add_argument("video_id")
    command.add_argument("when", help="2026-12-05T18:00 (local) or with +05:30")

    command = add(kinds, "playlist-create", _planned(lambda s, a: plans.playlist_create(
        s, a.title, a.description, a.privacy)), "new playlist")
    command.add_argument("--title", required=True)
    command.add_argument("--description", default="")
    command.add_argument("--privacy", default="private",
                         choices=("public", "unlisted", "private"))

    command = add(kinds, "playlist-update", _planned(lambda s, a: plans.playlist_update(
        s, a.playlist_id, title=a.title, description=_description(a), language=a.language,
        privacy=a.privacy)), "change a playlist")
    command.add_argument("playlist_id")
    text_options(command)
    command.add_argument("--privacy", choices=("public", "unlisted", "private"))

    for name, function, text in (
        ("playlist-add", plans.playlist_add, "add videos to a playlist"),
        ("playlist-remove", plans.playlist_remove, "remove videos from a playlist"),
    ):
        command = add(kinds, name, _planned(
            lambda s, a, f=function: f(s, a.playlist_id, a.video_ids)), text)
        command.add_argument("playlist_id")
        command.add_argument("video_ids", nargs="+", metavar="VIDEO_ID")

    command = add(kinds, "channel", _planned(lambda s, a: plans.channel_update(
        s, description=_description(a), keywords=_list(a.keywords), language=a.language)),
        "channel description, keywords, language")
    text_options(command, title=False)
    command.add_argument("--keywords", help="comma separated")

    command = add(kinds, "upload", _planned(lambda s, a: plans.upload(
        s, a.file, a.title, a.made_for_kids == "yes", description=_description(a),
        tags=_list(a.tags), category_id=a.category, language=a.language,
        publish_at=a.publish_at, notify_subscribers=a.notify_subscribers,
        synthetic_media=a.synthetic_media)), "upload a video as private")
    command.add_argument("file")
    command.add_argument("--title", required=True)
    command.add_argument("--made-for-kids", required=True, choices=("yes", "no"))
    text_options(command, title=False)
    command.add_argument("--tags", help="comma separated")
    command.add_argument("--category", help="category number (default 22; Music is 10)")
    command.add_argument("--publish-at", help="2026-12-05T18:00 (local) or with +05:30")
    command.add_argument("--notify-subscribers", action="store_true")
    command.add_argument("--synthetic-media", action="store_true",
                         help="declare realistic altered or AI-made content")

    command = add(kinds, "thumbnail", _planned(
        lambda s, a: plans.thumbnail(s, a.video_id, a.file)), "set a video's thumbnail")
    command.add_argument("video_id")
    command.add_argument("file", help="JPEG or PNG, up to 50 MB")

    command = add(commands, "undo", _planned(lambda s, a: undo.plan_undo(s, a.plan_id)),
                  "plan the reverse of an executed plan")
    command.add_argument("plan_id")

    add(commands, "plans", _plans, "list pending plans", profile=False)
    command = add(commands, "show", _show_plan, "show a pending plan", profile=False)
    command.add_argument("plan_id")
    command = add(commands, "execute", _execute, "apply a plan after you confirm", profile=False)
    command.add_argument("plan_id")

    command = add(commands, "approve", _approve, "pre-approve a plan to run later",
                  profile=False)
    command.add_argument("plan_id")
    command.add_argument("--at", required=True, help="2026-12-05T18:00 (local time)")
    command.add_argument("--window", type=int, default=schedule.DEFAULT_WINDOW_MINUTES,
                         help="minutes it may start late")

    scheduled = commands.add_parser("scheduled", help="pre-approved writes")
    actions = scheduled.add_subparsers(required=True, metavar="action")
    add(actions, "list", _scheduled_list, "show what is scheduled", profile=False)
    command = add(actions, "cancel", _scheduled_cancel, "cancel one", profile=False)
    command.add_argument("plan_id")

    add(commands, "run-due", _run_due, "run approvals that are due (used by the runner)",
        profile=False)
    task = commands.add_parser("runner", help="the task that calls run-due")
    actions = task.add_subparsers(required=True, metavar="action")
    add(actions, "install", lambda a: print(runner.install()), "install it", profile=False)
    add(actions, "remove", lambda a: print(runner.remove()), "remove it", profile=False)

    command = add(commands, "audit", _audit, "show the write log", profile=False)
    command.add_argument("plan_id", nargs="?")
    command.add_argument("--limit", type=int, default=20)
