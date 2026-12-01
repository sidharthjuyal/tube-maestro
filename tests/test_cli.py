from conftest import CHANNEL
from yt_hands.cli import main


def test_setup_commands(capsys, client_file):
    assert main(["init", "--channel-id", CHANNEL]) == 0
    assert main(["client", "import", str(client_file)]) == 0
    assert main(["status"]) == 0
    output = capsys.readouterr().out
    assert "oauth client: stored" in output
    assert "read token:   missing" in output
    assert "fake" not in output.replace("FakeKeyring", "")


def test_expected_errors_are_short(capsys):
    assert main(["status"]) == 1
    error = capsys.readouterr().err
    assert error.startswith("error: No config")
    assert "Traceback" not in error


def test_logout_without_a_token(capsys):
    assert main(["init", "--channel-id", CHANNEL]) == 0
    assert main(["logout"]) == 0
    assert "No local read token" in capsys.readouterr().out
