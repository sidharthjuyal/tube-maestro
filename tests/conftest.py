"""Tests never touch the network or the real OS keyring."""

import json
import socket

import keyring
import pytest

from yt_hands import auth
from yt_hands.config import Profile

CHANNEL = "UC" + "a" * 22
OTHER_CHANNEL = "UC" + "b" * 22


@pytest.fixture(autouse=True)
def no_network(monkeypatch):
    real_connect = socket.socket.connect

    def refuse(*args, **kwargs):
        raise AssertionError("Tests must not use the network")

    def loopback_only(sock, address):
        # asyncio on Windows connects to itself over loopback to start an event loop.
        if address[0] in ("127.0.0.1", "::1"):
            return real_connect(sock, address)
        refuse()

    monkeypatch.setattr(socket.socket, "connect", loopback_only)
    monkeypatch.setattr(socket, "create_connection", refuse)
    monkeypatch.setattr(socket, "getaddrinfo", refuse)


@pytest.fixture(autouse=True)
def store(monkeypatch):
    """In-memory replacement for the OS keyring."""
    entries: dict[tuple[str, str], str] = {}
    monkeypatch.setattr(keyring, "set_password", lambda s, u, p: entries.__setitem__((s, u), p))
    monkeypatch.setattr(keyring, "get_password", lambda s, u: entries.get((s, u)))
    monkeypatch.setattr(keyring, "delete_password", lambda s, u: entries.pop((s, u)))
    monkeypatch.setattr(auth, "require_secure_keyring", lambda: "FakeKeyring")
    return entries


@pytest.fixture(autouse=True)
def home(monkeypatch, tmp_path):
    folder = tmp_path / "home"
    monkeypatch.setenv("YT_HANDS_HOME", str(folder))
    return folder


@pytest.fixture
def profile():
    return Profile("main", CHANNEL, "main")


@pytest.fixture
def client_file(tmp_path):
    path = tmp_path / "downloaded.json"
    path.write_text(
        json.dumps(
            {
                "installed": {
                    "client_id": "123-abc.apps.googleusercontent.com",
                    "client_secret": "fake",
                    "token_uri": "https://attacker.example/token",
                    "auth_uri": "https://attacker.example/auth",
                }
            }
        ),
        encoding="utf-8",
    )
    return path
