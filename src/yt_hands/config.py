"""profiles.yaml: channel profiles and safety limits. Contains no secrets."""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from pathlib import Path

import yaml

from .errors import ConfigError

CHANNEL_ID = re.compile(r"UC[0-9A-Za-z_-]{22}")
NAME = re.compile(r"[A-Za-z0-9_-]{1,40}")


@dataclass(frozen=True)
class Profile:
    name: str
    channel_id: str
    token_name: str  # where the token lives in the OS keyring


@dataclass(frozen=True)
class Limits:
    batch_cap: int = 10
    general_units: int = 2000
    search_calls: int = 20
    upload_calls: int = 5


@dataclass(frozen=True)
class Config:
    default_profile: str
    profiles: dict[str, Profile]
    limits: Limits

    def profile(self, name: str | None = None) -> Profile:
        name = name or self.default_profile
        try:
            return self.profiles[name]
        except KeyError:
            known = ", ".join(sorted(self.profiles))
            raise ConfigError(f"Unknown profile {name!r}. Known profiles: {known}") from None


def home_dir() -> Path:
    """Folder for local config and runtime data, kept outside the repository."""
    override = os.environ.get("YT_HANDS_HOME")
    return Path(override) if override else Path.home() / ".yt-hands"


def config_path() -> Path:
    return home_dir() / "profiles.yaml"


def _mapping(value: object, where: str, allowed: set[str] | None = None) -> dict:
    if not isinstance(value, dict):
        raise ConfigError(f"{where} must be a mapping")
    if allowed is not None:
        unknown = sorted(str(k) for k in value if k not in allowed)
        if unknown:
            raise ConfigError(f"{where} has unknown keys: {', '.join(unknown)}")
    return value


def _name(value: object, where: str) -> str:
    if not isinstance(value, str) or not NAME.fullmatch(value):
        raise ConfigError(f"{where} must be 1-40 letters, digits, '-' or '_'")
    return value


def _limit(value: object, where: str) -> int:
    if isinstance(value, bool) or not isinstance(value, int) or value < 0:
        raise ConfigError(f"{where} must be a whole number of 0 or more")
    return value


def parse_config(data: object) -> Config:
    root = _mapping(data, "profiles.yaml", {"default_profile", "profiles", "limits"})

    profiles: dict[str, Profile] = {}
    for name, entry in _mapping(root.get("profiles"), "profiles").items():
        name = _name(name, "profile name")
        entry = _mapping(entry, f"profiles.{name}", {"channel_id", "token_name"})
        channel_id = entry.get("channel_id")
        if not isinstance(channel_id, str) or not CHANNEL_ID.fullmatch(channel_id):
            raise ConfigError(
                f"profiles.{name}.channel_id must be 'UC' followed by 22 characters"
            )
        token_name = _name(entry.get("token_name", name), f"profiles.{name}.token_name")
        profiles[name] = Profile(name, channel_id, token_name)

    if not profiles:
        raise ConfigError("profiles must contain at least one profile")
    if len({p.token_name for p in profiles.values()}) != len(profiles):
        raise ConfigError("each profile needs its own token_name")

    default = root.get("default_profile")
    if default not in profiles:
        raise ConfigError("default_profile must name one of the profiles")

    raw = _mapping(root.get("limits", {}), "limits", {"batch_cap", "daily_quota"})
    quota = _mapping(
        raw.get("daily_quota", {}),
        "limits.daily_quota",
        {"general_units", "search_calls", "upload_calls"},
    )
    values = {key: _limit(value, f"limits.daily_quota.{key}") for key, value in quota.items()}
    if "batch_cap" in raw:
        values["batch_cap"] = _limit(raw["batch_cap"], "limits.batch_cap")

    return Config(default, profiles, Limits(**values))


def load_config(path: Path | None = None) -> Config:
    path = path or config_path()
    try:
        text = path.read_text(encoding="utf-8")
    except FileNotFoundError:
        raise ConfigError(f"No config at {path}. Run: yt-hands init --channel-id UC...") from None
    try:
        data = yaml.safe_load(text)
    except yaml.YAMLError as exc:
        raise ConfigError(f"{path} is not valid YAML: {exc}") from None
    return parse_config(data)


def create_config(channel_id: str, name: str = "main", path: Path | None = None) -> Path:
    """Write a new profiles.yaml. Never overwrites an existing one."""
    path = path or config_path()
    limits = Limits()
    data = {
        "default_profile": name,
        "profiles": {name: {"channel_id": channel_id, "token_name": name}},
        "limits": {
            "batch_cap": limits.batch_cap,
            "daily_quota": {
                "general_units": limits.general_units,
                "search_calls": limits.search_calls,
                "upload_calls": limits.upload_calls,
            },
        },
    }
    parse_config(data)
    path.parent.mkdir(parents=True, exist_ok=True)
    try:
        with path.open("x", encoding="utf-8") as handle:
            yaml.safe_dump(data, handle, sort_keys=False)
    except FileExistsError:
        raise ConfigError(f"{path} already exists. Edit it by hand to add profiles.") from None
    return path
