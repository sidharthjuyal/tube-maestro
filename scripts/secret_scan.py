"""Block commits that contain credentials. Standard library only.

Usage: python scripts/secret_scan.py [--staged | --all]
Findings report the file, line and rule, never the matched text.
"""

from __future__ import annotations

import fnmatch
import re
import subprocess
import sys
from pathlib import PurePosixPath

RULES = {
    "google-client-secret": re.compile(r"GOCSPX-[0-9A-Za-z_-]{10,}"),
    "google-access-token": re.compile(r"ya29\.[0-9A-Za-z_-]{20,}"),
    "google-refresh-token": re.compile(r"(?<![0-9A-Za-z])1//[0-9A-Za-z_-]{30,}"),
    "google-api-key": re.compile(r"AIza[0-9A-Za-z_-]{35}"),
    "github-token": re.compile(r"(?:gh[pousr]_[0-9A-Za-z]{36}|github_pat_[0-9A-Za-z_]{40,})"),
    "private-key": re.compile(r"-----BEGIN [A-Z ]*PRIVATE KEY-----"),
    "assigned-secret": re.compile(
        r"""["']?(?:client_secret|refresh_token|access_token)["']?\s*[:=]\s*["'][^"'\s]{8,}["']"""
    ),
}

FORBIDDEN_FILES = (
    "client_secret*.json",
    "credentials*.json",
    "token*.json",
    "*.token",
    "*.pem",
    "*.key",
    "*.jsonl",
    "profiles.yaml",
    ".env",
    ".env.*",
)


def scan_name(path: str) -> list[str]:
    name = PurePosixPath(path).name.lower()
    if any(fnmatch.fnmatch(name, pattern) for pattern in FORBIDDEN_FILES):
        return [f"{path}: forbidden-file"]
    return []


def scan_content(path: str, content: bytes) -> list[str]:
    # Removing NUL bytes keeps UTF-16 files from slipping past the patterns.
    text = content.replace(b"\x00", b"").decode("latin-1")
    return [
        f"{path}:{number}: {rule}"
        for number, line in enumerate(text.splitlines(), 1)
        for rule, pattern in RULES.items()
        if pattern.search(line)
    ]


def _git(*args: str) -> bytes:
    return subprocess.run(["git", *args], check=True, capture_output=True).stdout


def main(argv: list[str]) -> int:
    if argv not in ([], ["--staged"], ["--all"]):
        print(__doc__, file=sys.stderr)
        return 2
    if argv == ["--all"]:
        listing = _git("ls-files", "-z")
    else:
        listing = _git("diff", "--cached", "--name-only", "--diff-filter=ACMRT", "-z")

    findings: list[str] = []
    for path in filter(None, listing.decode("utf-8", "surrogateescape").split("\0")):
        findings += scan_name(path)
        # ":path" is the staged version, which is what would be committed.
        findings += scan_content(path, _git("show", f":{path}"))

    if findings:
        print("Possible secrets found; commit blocked:", file=sys.stderr)
        for finding in findings:
            print(f"  {finding}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
