"""Command-line front-end. Keep logic in the library; this only parses and prints."""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from . import auth, config
from .errors import YtHandsError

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
    print(f"read token:   {'stored' if auth.has_read_token(profile) else 'missing'}")
    print(
        f"limits:       batch {limits.batch_cap}; per day {limits.general_units} units, "
        f"{limits.search_calls} searches, {limits.upload_calls} uploads (enforced from P1)"
    )
    if args.verify:
        title = auth.verify_channel(profile)
        print(f"verified:     token matches the channel (title, untrusted: {title!r})")


def _logout(args) -> None:
    profile = config.load_config().profile(args.profile)
    removed = auth.logout(profile)
    print("Local read token removed." if removed else "No local read token to remove.")
    print(f"To revoke access at Google as well: {REVOKE_URL}")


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
    return parser


def main(argv: list[str] | None = None) -> int:
    for stream in (sys.stdout, sys.stderr):
        if hasattr(stream, "reconfigure"):
            stream.reconfigure(errors="replace")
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
