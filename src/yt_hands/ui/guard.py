"""Refuse to serve unless the dashboard is private to this computer."""

from __future__ import annotations

LOCAL_NAMES = ("127.0.0.1", "localhost")


def problem(address: str | None, usage_stats: bool, host: str | None) -> str | None:
    if address != "127.0.0.1":
        return "Refusing to run: the server must listen on 127.0.0.1. Use: python -m yt_hands ui"
    if usage_stats:
        return "Refusing to run: usage statistics must be off. Use: python -m yt_hands ui"
    # A web page can point its own domain name at 127.0.0.1; the Host header exposes that.
    if host is not None and host.rsplit(":", 1)[0].lower() not in LOCAL_NAMES:
        return "Refusing to run: open the dashboard at http://127.0.0.1, not another name."
    return None
