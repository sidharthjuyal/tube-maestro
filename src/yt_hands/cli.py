"""Command-line front-end. Keep logic in the library; this only parses and prints."""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from . import analytics, auth, cli_writes, config, reads
from .errors import YtHandsError
from .session import connect, quota_status

REVOKE_URL = "https://myaccount.google.com/permissions"


def _init(args) -> None:
    path = config.create_config(args.channel_id, args.name)
    print(f"Created {path}")


def _client_import(args) -> None:
    auth.import_client(Path(args.path))
    print("OAuth client stored in the OS keyring.")
    print(f"Now delete the downloaded file: {args.path}")


def _login(args) -> None:
    profile = config.load_config().profile(args.profile)
    print("In Google's chooser, pick the channel (Brand Account), not just your personal account.")
    title = auth.login_read(profile)
    print(f"Logged in read-only to {profile.channel_id} (title, untrusted: {title!r}).")


def _status(args) -> None:
    cfg = config.load_config()
    profile = cfg.profile(args.profile)
    limits = cfg.limits
    print(f"config:       {config.config_path()}")
    print(f"profile:      {profile.name} -> {profile.channel_id}")
    print(f"keyring:      {auth.require_secure_keyring()}")
    print(f"oauth client: {'stored' if auth.has_client() else 'missing'}")
    print(f"read token:   {'stored' if auth.has_token(profile) else 'missing'}")
    write = "stored (changes possible)" if auth.has_token(profile, "write") else "not enabled"
    print(f"write token:  {write}")
    print(
        f"limits:       batch {limits.batch_cap}; per day {limits.general_units} units, "
        f"{limits.search_calls} searches, {limits.upload_calls} uploads"
    )
    if args.verify:
        title = auth.verify_channel(profile)
        print(f"verified:     token matches the channel (title, untrusted: {title!r})")


def _logout(args) -> None:
    profile = config.load_config().profile(args.profile)
    removed = auth.logout(profile)
    print("Local read token removed." if removed else "No local read token to remove.")
    print(f"To revoke access at Google as well: {REVOKE_URL}")


def _print_json(data: dict) -> None:
    print(json.dumps(data, indent=2, ensure_ascii=False))


def _channel(args) -> None:
    _print_json(reads.channel_overview(connect(args.profile)))


def _videos(args) -> None:
    _print_json(reads.list_videos(connect(args.profile), args.limit, args.page_token))


def _video(args) -> None:
    _print_json(reads.video_stats(connect(args.profile), args.video_ids, args.details))


def _analytics(args) -> None:
    session = connect(args.profile)
    _print_json(
        analytics.report(session, args.report, args.start, args.end, args.days, args.video)
    )


def _search(args) -> None:
    session = connect(args.profile)
    _print_json(
        reads.search(session, args.query, args.type, args.limit, args.order, args.channel_id)
    )


def _playlists(args) -> None:
    _print_json(reads.list_playlists(connect(args.profile), args.limit, args.page_token))


def _ui(args) -> None:
    from .ui import launch  # imported only when needed: Streamlit is large

    launch.run(args.port)


def _quota(args) -> None:
    _print_json(quota_status())


def _add_read_commands(commands) -> None:
    def add(name, handler, text):
        command = commands.add_parser(name, help=text)
        command.add_argument("--profile")
        command.set_defaults(run=handler)
        return command

    add("channel", _channel, "channel overview")

    videos = add("videos", _videos, "list your videos with privacy status")
    videos.add_argument("--limit", type=int, default=20)
    videos.add_argument("--page-token")

    own = add("playlists", _playlists, "list your playlists")
    own.add_argument("--limit", type=int, default=25)
    own.add_argument("--page-token")

    video = add("video", _video, "stats for specific videos")
    video.add_argument("video_ids", nargs="+", metavar="VIDEO_ID")
    video.add_argument("--details", action="store_true")

    report = add("analytics", _analytics, "views, watch time, traffic, countries")
    report.add_argument("report", nargs="?", default="totals", choices=list(analytics.REPORTS))
    report.add_argument("--start", help="YYYY-MM-DD")
    report.add_argument("--end", help="YYYY-MM-DD")
    report.add_argument("--days", type=int, default=28)
    report.add_argument("--video", action="append", metavar="VIDEO_ID")

    search = add("search", _search, "search public videos or channels")
    search.add_argument("query")
    search.add_argument("--type", default="video", choices=reads.SEARCH_TYPES)
    search.add_argument("--limit", type=int, default=10)
    search.add_argument("--order", default="relevance", choices=reads.SEARCH_ORDERS)
    search.add_argument("--channel-id")

    quota = commands.add_parser("quota", help="today's quota use")
    quota.set_defaults(run=_quota)


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="yt-hands", description="Tube Maestro's YouTube tools")
    commands = parser.add_subparsers(required=True, metavar="command")

    init = commands.add_parser("init", help="create profiles.yaml")
    init.add_argument("--channel-id", required=True)
    init.add_argument("--name", default="main")
    init.set_defaults(run=_init)

    client = commands.add_parser("client", help="manage the OAuth client")
    client_commands = client.add_subparsers(required=True, metavar="action")
    importer = client_commands.add_parser("import", help="store a downloaded client JSON")
    importer.add_argument("path")
    importer.set_defaults(run=_client_import)

    for name, handler, text in (
        ("login", _login, "log in with read-only access"),
        ("status", _status, "show setup state"),
        ("logout", _logout, "remove the local token"),
    ):
        command = commands.add_parser(name, help=text)
        command.add_argument("--profile")
        command.set_defaults(run=handler)
        if name == "status":
            command.add_argument(
                "--verify", action="store_true", help="check the channel live (1 quota unit)"
            )
    _add_read_commands(commands)
    cli_writes.add_commands(commands)
    ui = commands.add_parser("ui", help="open the local dashboard")
    ui.add_argument("--port", type=int, default=8501)
    ui.set_defaults(run=_ui)
    return parser


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            # UTF-8 keeps non-Latin titles intact when output is piped on Windows.
            stream.reconfigure(encoding="utf-8", errors="replace")
    args = build_parser().parse_args(argv)
    try:
        args.run(args)
    except YtHandsError as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    except KeyboardInterrupt:
        print("cancelled", file=sys.stderr)
        return 130
    return 0


if __name__ == "__main__":
    sys.exit(main())
