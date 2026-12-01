import importlib.util
import subprocess
from pathlib import Path

import pytest

SCRIPT = Path(__file__).parent.parent / "scripts" / "secret_scan.py"
spec = importlib.util.spec_from_file_location("secret_scan", SCRIPT)
scan = importlib.util.module_from_spec(spec)
spec.loader.exec_module(scan)

# Fake values are assembled at run time so this file passes the scan itself.
FAKES = {
    "google-client-secret": "GOC" + "SPX-" + "a" * 24,
    "google-access-token": "ya" + "29." + "b" * 40,
    "google-refresh-token": "1/" + "/0" + "c" * 40,
    "google-api-key": "AI" + "za" + "d" * 35,
    "github-token": "gh" + "p_" + "e" * 36,
    "private-key": "-----BEGIN " + "PRIVATE KEY-----",
    "assigned-secret": '"client_' + 'secret": "' + "f" * 12 + '"',
}


@pytest.mark.parametrize("rule", FAKES)
def test_detects_secret_without_printing_it(rule):
    findings = scan.scan_content("a.txt", f"x\nvalue = {FAKES[rule]}\n".encode())
    assert f"a.txt:2: {rule}" in findings
    assert all(FAKES[rule] not in finding for finding in findings)


def test_detects_utf16():
    content = FAKES["google-client-secret"].encode("utf-16")
    assert scan.scan_content("a.txt", content)


def test_ignores_ordinary_text():
    text = b'refresh_token = token["refresh_token"]\nhttps://example.com/a/1//b\n'
    assert scan.scan_content("a.py", text) == []


@pytest.mark.parametrize(
    "name", ["client_secret_123.json", "x/token.json", "profiles.yaml", ".env", "audit.jsonl"]
)
def test_forbidden_files(name):
    assert scan.scan_name(name)


def test_example_profiles_are_allowed():
    assert scan.scan_name("profiles.example.yaml") == []


def test_staged_scan_reads_what_would_be_committed(tmp_path, monkeypatch, capsys):
    monkeypatch.chdir(tmp_path)
    subprocess.run(["git", "init", "-q"], check=True)
    note = tmp_path / "note.txt"
    note.write_text(FAKES["google-client-secret"], encoding="utf-8")
    subprocess.run(["git", "add", "note.txt"], check=True)
    note.write_text("cleaned up but not re-staged", encoding="utf-8")

    assert scan.main(["--staged"]) == 1
    assert FAKES["google-client-secret"] not in capsys.readouterr().err

    subprocess.run(["git", "add", "note.txt"], check=True)
    assert scan.main(["--staged"]) == 0
