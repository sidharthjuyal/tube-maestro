from pathlib import Path

import pytest
import yaml

from conftest import CHANNEL, OTHER_CHANNEL
from yt_hands.config import Limits, create_config, load_config, parse_config
from yt_hands.errors import ConfigError


def valid():
    return {"default_profile": "main", "profiles": {"main": {"channel_id": CHANNEL}}}


def test_defaults_match_the_approved_limits():
    config = parse_config(valid())
    assert config.limits == Limits(10, 2000, 20, 5)
    assert config.profile().token_name == "main"


def test_create_then_load(home):
    path = create_config(CHANNEL)
    assert path == home / "profiles.yaml"
    assert load_config().profile().channel_id == CHANNEL


def test_create_never_overwrites():
    create_config(CHANNEL)
    with pytest.raises(ConfigError, match="already exists"):
        create_config(OTHER_CHANNEL)
    assert load_config().profile().channel_id == CHANNEL


def test_create_rejects_bad_channel_id_without_writing(home):
    with pytest.raises(ConfigError):
        create_config("@myhandle")
    assert not (home / "profiles.yaml").exists()


@pytest.mark.parametrize(
    "change",
    [
        {"default_profile": "missing"},
        {"profiles": {}},
        {"profiles": {"main": {"channel_id": "UCshort"}}},
        {"profiles": {"main": {"channel_id": CHANNEL, "token": "x"}}},
        {"limits": {"batchcap": 1}},
        {"limits": {"batch_cap": -1}},
        {"limits": {"daily_quota": {"general_units": "lots"}}},
        {"limits": {"daily_quota": {"search_calls": True}}},
        {
            "profiles": {
                "main": {"channel_id": CHANNEL, "token_name": "same"},
                "two": {"channel_id": OTHER_CHANNEL, "token_name": "same"},
            }
        },
    ],
)
def test_invalid_config_is_rejected(change):
    with pytest.raises(ConfigError):
        parse_config(valid() | change)


def test_unknown_profile():
    with pytest.raises(ConfigError, match="Unknown profile"):
        parse_config(valid()).profile("nope")


def test_yaml_tags_cannot_run_code(tmp_path):
    path = tmp_path / "bad.yaml"
    path.write_text("!!python/object/apply:os.system ['echo no']", encoding="utf-8")
    with pytest.raises(ConfigError, match="not valid YAML"):
        load_config(path)


def test_example_file_is_valid():
    example = Path(__file__).parent.parent / "profiles.example.yaml"
    data = yaml.safe_load(example.read_text(encoding="utf-8"))
    data["profiles"]["main"]["channel_id"] = CHANNEL
    assert parse_config(data).limits == Limits()
