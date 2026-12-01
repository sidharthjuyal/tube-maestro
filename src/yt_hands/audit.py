"""Append-only JSONL log of every write. This module can only append and read."""

from __future__ import annotations

import json
import os
from datetime import datetime, timezone
from pathlib import Path

from .config import home_dir


def path() -> Path:
    return home_dir() / "audit.jsonl"


def record(event: str, plan_id: str, **details) -> None:
    """Append one entry and flush it to disk. Raises if that is not possible."""
    entry = {
        "time": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "event": event,
        "plan_id": plan_id,
        **details,
    }
    line = json.dumps(entry, ensure_ascii=False, separators=(",", ":")) + "\n"
    target = path()
    target.parent.mkdir(parents=True, exist_ok=True)
    with open(target, "a", encoding="utf-8", newline="\n") as handle:
        handle.write(line)
        handle.flush()
        os.fsync(handle.fileno())


def entries(plan_id: str | None = None) -> list[dict]:
    try:
        text = path().read_text(encoding="utf-8")
    except FileNotFoundError:
        return []
    result = []
    for line in text.split("\n"):
        try:
            entry = json.loads(line)
        except ValueError:
            continue  # a partial line from an interrupted write
        if plan_id is None or entry.get("plan_id") == plan_id:
            result.append(entry)
    return result
