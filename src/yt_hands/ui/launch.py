"""Start the dashboard with local-only settings, whatever folder it is run from."""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from ..errors import InputError, YtHandsError

ADDRESS = "127.0.0.1"
APP = Path(__file__).with_name("app.py")
PROJECT = APP.parents[3]  # holds .streamlit/config.toml, which carries the colours
# XSRF and CORS protection are deliberately left at Streamlit's defaults (on).
SETTINGS = {
    "server.address": ADDRESS,
    "server.showEmailPrompt": "false",
    "browser.gatherUsageStats": "false",
    "browser.serverAddress": ADDRESS,
    # Also suppresses the prompt that offers to install files for AI coding agents.
    "logger.hideWelcomeMessage": "true",
    "client.showErrorDetails": "none",
    "client.showErrorLinks": "false",
    "client.toolbarMode": "minimal",
    "client.disableDataExport": "true",
}


def command(port: int) -> list[str]:
    if not 1024 <= port <= 65535:
        raise InputError("port must be between 1024 and 65535")
    options = [f"--{name}={value}" for name, value in SETTINGS.items()]
    return [sys.executable, "-m", "streamlit", "run", str(APP), f"--server.port={port}", *options]


def run(port: int = 8501) -> None:
    print(f"Dashboard: http://{ADDRESS}:{port}  (this computer only; press Ctrl+C to stop)")
    folder = PROJECT if (PROJECT / ".streamlit" / "config.toml").exists() else None
    code = subprocess.call(command(port), cwd=folder)
    if code:
        raise YtHandsError(f"The dashboard stopped with exit code {code}")
