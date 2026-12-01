"""Daily quota ledger with a hard stop. Shared by every process and profile.

Quota belongs to the Google Cloud project, so there is one ledger, not one per profile.
Counts are what this tool sent; the Cloud console is the authority.
"""

from __future__ import annotations

import json
import os
import sys
import time
from contextlib import contextmanager
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

from .config import Limits, home_dir
from .errors import QuotaError

PACIFIC = ZoneInfo("America/Los_Angeles")  # Google resets quota at midnight Pacific
BUCKETS = ("general_units", "search_calls", "upload_calls")
LOCK_TIMEOUT_SECONDS = 10


def today() -> str:
    return datetime.now(PACIFIC).date().isoformat()


def next_reset(now: datetime | None = None) -> datetime:
    """The next midnight in Pacific time, as UTC."""
    local = (now or datetime.now(timezone.utc)).astimezone(PACIFIC)
    midnight = datetime.combine(local.date() + timedelta(days=1), datetime.min.time(), PACIFIC)
    return midnight.astimezone(timezone.utc)


def seconds_until_reset(now: datetime | None = None) -> int:
    now = now or datetime.now(timezone.utc)
    # Subtract in UTC so that daylight-saving days of 23 or 25 hours come out right.
    return max(int((next_reset(now) - now.astimezone(timezone.utc)).total_seconds()), 0)


@contextmanager
def _locked(path: Path):
    """Exclusive lock between processes. The OS releases it if a process dies."""
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a+b") as handle:
        handle.seek(0)
        deadline = time.monotonic() + LOCK_TIMEOUT_SECONDS
        while True:
            try:
                if sys.platform == "win32":
                    import msvcrt

                    msvcrt.locking(handle.fileno(), msvcrt.LK_NBLCK, 1)
                else:
                    import fcntl

                    fcntl.flock(handle.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
                break
            except OSError:
                if time.monotonic() > deadline:
                    raise QuotaError("The quota ledger is locked by another process") from None
                time.sleep(0.05)
        try:
            yield
        finally:
            handle.seek(0)
            if sys.platform == "win32":
                msvcrt.locking(handle.fileno(), msvcrt.LK_UNLCK, 1)
            else:
                fcntl.flock(handle.fileno(), fcntl.LOCK_UN)


class QuotaLedger:
    def __init__(self, limits: Limits, path: Path | None = None) -> None:
        self.limits = limits
        self.path = path or home_dir() / "quota.json"

    def _used(self) -> dict[str, int]:
        empty = dict.fromkeys(BUCKETS, 0)
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            if data["date"] != today():
                return empty
            used = {bucket: data["used"][bucket] for bucket in BUCKETS}
            if not all(isinstance(value, int) and value >= 0 for value in used.values()):
                raise ValueError
        except FileNotFoundError:
            return empty
        except (OSError, ValueError, KeyError, TypeError):
            # Fail closed: guessing zero would defeat the hard stop.
            raise QuotaError(
                f"Cannot read the quota ledger at {self.path}. Fix or delete it by hand."
            ) from None
        return used

    def charge(self, bucket: str, cost: int) -> None:
        """Record a cost before the request is sent, or refuse it."""
        with _locked(self.path.with_suffix(".lock")):
            used = self._used()
            limit = getattr(self.limits, bucket)
            if used[bucket] + cost > limit:
                raise QuotaError(
                    f"Daily budget reached: {bucket} {used[bucket]}/{limit}, request needs {cost}. "
                    "Resets at midnight Pacific. Limits are in profiles.yaml."
                )
            used[bucket] += cost
            temporary = self.path.with_suffix(".tmp")
            temporary.write_text(json.dumps({"date": today(), "used": used}), encoding="utf-8")
            os.replace(temporary, self.path)

    def status(self) -> dict:
        used = self._used()
        return {
            "date_pacific": today(),
            **{b: {"used": used[b], "limit": getattr(self.limits, b)} for b in BUCKETS},
        }
