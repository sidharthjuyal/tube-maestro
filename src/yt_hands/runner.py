"""Install or remove the operating system task that calls `run-due`."""

from __future__ import annotations

import os
import shlex
import subprocess
import sys
from pathlib import Path

from .errors import YtHandsError

TASK = "yt-hands run-due"

# Paths reach PowerShell through environment variables, never through the script text.
INSTALL = """
$ErrorActionPreference = 'Stop'
$action = New-ScheduledTaskAction -Execute $env:YTH_PYTHON -Argument '-m yt_hands run-due'
$trigger = New-ScheduledTaskTrigger -Once -At (Get-Date) `
    -RepetitionInterval (New-TimeSpan -Minutes 5)
$settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
    -StartWhenAvailable -MultipleInstances IgnoreNew
Register-ScheduledTask -TaskName $env:YTH_TASK -Action $action -Trigger $trigger `
    -Settings $settings -Force | Out-Null
"""
REMOVE = "$ErrorActionPreference = 'Stop'; " \
    "Unregister-ScheduledTask -TaskName $env:YTH_TASK -Confirm:$false"


def _powershell(script: str, **variables: str) -> None:
    result = subprocess.run(
        ["powershell", "-NoProfile", "-NonInteractive", "-Command", script],
        env={**os.environ, **variables},
        capture_output=True,
        text=True,
    )
    if result.returncode:
        raise YtHandsError(f"Task Scheduler refused:\n{result.stderr.strip()}")


def install() -> str:
    if sys.platform != "win32":
        command = f"{shlex.quote(sys.executable)} -m yt_hands run-due"
        return f"Add this line with 'crontab -e':\n*/5 * * * * {command}"
    # pythonw runs without opening a console window every five minutes.
    quiet = Path(sys.executable).with_name("pythonw.exe")
    python = str(quiet if quiet.exists() else sys.executable)
    _powershell(INSTALL, YTH_PYTHON=python, YTH_TASK=TASK)
    return f"Installed '{TASK}': runs every 5 minutes while you are signed in."


def remove() -> str:
    if sys.platform != "win32":
        return "Remove the 'yt_hands run-due' line with 'crontab -e'."
    _powershell(REMOVE, YTH_TASK=TASK)
    return f"Removed '{TASK}'."
