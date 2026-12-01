import json
from types import SimpleNamespace

import keyring
import pytest

from conftest import CHANNEL, OTHER_CHANNEL
from yt_hands import auth
from yt_hands.config import Profile
from yt_hands.errors import AuthError
from yt_hands.google_api import AUTH_URI, TOKEN_URI

# Captured before the autouse fixture replaces it.
REAL_KEYRING_CHECK = auth.require_secure_keyring


def fake_login(monkeypatch, *, channels=(CHANNEL,), scopes=auth.READ_SCOPES, refresh="r-token"):
    """Replace the browser flow and the channel lookup. Returns what the flow received."""
    seen = {}

    class Flow:
        def run_local_server(self, **kwargs):
            seen["server"] = kwargs
            return SimpleNamespace(
                refresh_token=refresh, token="access-value", granted_scopes=list(scopes)
            )

    def from_client_config(config, scopes):
        seen["config"], seen["scopes"] = config, scopes
        return Flow()

    monkeypatch.setattr(auth.InstalledAppFlow, "from_client_config", from_client_config)
    monkeypatch.setattr(
        auth,
        "fetch_authorized_channels",
        lambda credentials: [{"id": c, "snippet": {"title": "T"}} for c in channels],
    )
    return seen


def token_entries(store):
    return [key for key in store if key[1].startswith("token:")]


def test_import_ignores_endpoints_from_the_file(store, client_file, profile, monkeypatch):
    auth.import_client(client_file)
    assert "attacker" not in json.dumps(list(store.values()))

    seen = fake_login(monkeypatch)
    auth.login_read(profile)
    assert seen["config"]["installed"]["token_uri"] == TOKEN_URI
    assert seen["config"]["installed"]["auth_uri"] == AUTH_URI


@pytest.mark.parametrize("content", ["not json", "{}", '{"web": {}}', "[]"])
def test_import_rejects_other_files(tmp_path, content):
    path = tmp_path / "x.json"
    path.write_text(content, encoding="utf-8")
    with pytest.raises(AuthError):
        auth.import_client(path)


def test_login_requests_read_only_and_stores_the_minimum(
    store, client_file, profile, monkeypatch
):
    auth.import_client(client_file)
    seen = fake_login(monkeypatch)

    assert auth.login_read(profile) == "T"

    assert seen["scopes"] == list(auth.READ_SCOPES)
    assert all(scope.endswith(".readonly") for scope in seen["scopes"])
    assert seen["server"]["host"] == "127.0.0.1"
    assert seen["server"]["port"] == 0
    assert "include_granted_scopes" not in seen["server"]
    saved = json.loads(store[("yt-hands", "token:main:read")])
    assert saved == {"refresh_token": "r-token", "channel_id": CHANNEL}


@pytest.mark.parametrize(
    "options,message",
    [
        ({"channels": (OTHER_CHANNEL,)}, "Channel mismatch"),
        ({"channels": ()}, "Channel mismatch"),
        ({"channels": (CHANNEL, OTHER_CHANNEL)}, "Channel mismatch"),
        (
            {"scopes": (*auth.READ_SCOPES, "https://www.googleapis.com/auth/youtube")},
            "exactly the read set",
        ),
        ({"scopes": auth.READ_SCOPES[:1]}, "exactly the read set"),
        ({"refresh": None}, "no refresh token"),
    ],
)
def test_login_stores_nothing_when_refused(
    store, client_file, profile, monkeypatch, options, message
):
    auth.import_client(client_file)
    fake_login(monkeypatch, **options)
    with pytest.raises(AuthError, match=message):
        auth.login_read(profile)
    assert token_entries(store) == []


def test_login_needs_a_client(profile):
    with pytest.raises(AuthError, match="client import"):
        auth.login_read(profile)


def test_token_is_refused_if_the_profile_channel_changes(client_file, profile, monkeypatch):
    auth.import_client(client_file)
    fake_login(monkeypatch)
    auth.login_read(profile)

    assert auth.load_read_credentials(profile).refresh_token == "r-token"
    with pytest.raises(AuthError, match="different channel"):
        auth.load_read_credentials(Profile("main", OTHER_CHANNEL, "main"))


def test_logout(store, client_file, profile, monkeypatch):
    auth.import_client(client_file)
    fake_login(monkeypatch)
    auth.login_read(profile)

    assert auth.logout(profile) is True
    assert token_entries(store) == []
    assert auth.logout(profile) is False


def test_write_token_is_separate(store, client_file, profile, monkeypatch):
    auth.import_client(client_file)
    fake_login(monkeypatch)
    auth.login_read(profile)
    with pytest.raises(AuthError, match="not enabled"):
        auth.load_write_credentials(profile)

    seen = fake_login(monkeypatch, scopes=auth.WRITE_SCOPES, refresh="w-token")
    auth.enable_write(profile)
    assert seen["scopes"] == list(auth.WRITE_SCOPES)
    assert auth.load_write_credentials(profile).refresh_token == "w-token"
    assert auth.load_read_credentials(profile).refresh_token == "r-token"

    assert auth.logout(profile, "write")
    assert auth.has_token(profile) and not auth.has_token(profile, "write")


def test_enable_write_refuses_a_different_channel(store, client_file, profile, monkeypatch):
    auth.import_client(client_file)
    fake_login(monkeypatch, scopes=auth.WRITE_SCOPES, channels=(OTHER_CHANNEL,))
    with pytest.raises(AuthError, match="Channel mismatch"):
        auth.enable_write(profile)
    assert token_entries(store) == []


def test_oversized_entry_is_refused(store):
    with pytest.raises(AuthError, match="too large"):
        auth._save("x", {"v": "a" * auth.MAX_ENTRY_CHARS})
    assert store == {}


def backend(module, **attributes):
    kind = type("Backend", (), {"__module__": module})
    instance = kind()
    instance.__dict__.update(attributes)
    return instance


@pytest.mark.parametrize(
    "candidate",
    [
        backend("keyrings.alt.file"),
        backend("keyring.backends.fail"),
        backend("keyring.backends.null"),
        backend("keyring.backends.chainer", backends=[backend("keyrings.alt.file")]),
        backend("keyring.backends.chainer", backends=[]),
    ],
)
def test_insecure_keyrings_are_refused(monkeypatch, candidate):
    monkeypatch.setattr(keyring, "get_keyring", lambda: candidate)
    with pytest.raises(AuthError, match="Refusing"):
        REAL_KEYRING_CHECK()


def test_windows_credential_manager_is_accepted(monkeypatch):
    monkeypatch.setattr(keyring, "get_keyring", lambda: backend("keyring.backends.Windows"))
    assert REAL_KEYRING_CHECK() == "Backend"
