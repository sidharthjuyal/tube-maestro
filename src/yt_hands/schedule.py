"""Pre-approved writes: confirm one exact plan now, run it once at a chosen time.

The approval is signed with a key held in the OS keyring, so editing the stored file
voids it. There are no standing approvals and nothing is retried.
"""

from __future__ import annotations

import hashlib
import hmac
import json
import secrets
from datetime import datetime, timedelta, timezone
from typing import Callable

import keyring

from . import audit, auth, execute, plans
from .errors import InputError, PlanError, YtHandsError
from .session import Session
from .writes import common

KEY_ENTRY = "approval-key"
DEFAULT_WINDOW_MINUTES = 60
MAX_AHEAD = timedelta(days=90)


def _key(create: bool = False) -> bytes:
    auth.require_secure_keyring()
    value = keyring.get_password(auth.SERVICE, KEY_ENTRY)
    if value is None:
        if not create:
            raise PlanError("The approval key is missing. Approve the plan again.")
        value = secrets.token_hex(32)
        keyring.set_password(auth.SERVICE, KEY_ENTRY, value)
    return value.encode()


def _signature(plan: dict, key: bytes) -> str:
    body = {k: v for k, v in plan.items() if k != "signature"}
    canonical = json.dumps(body, sort_keys=True, ensure_ascii=False, separators=(",", ":"))
    return hmac.new(key, canonical.encode("utf-8"), hashlib.sha256).hexdigest()


def run_time(when: str, window_minutes: int) -> datetime:
    moment = common.parse_time(when, "--at")
    now = datetime.now(timezone.utc)
    if not now + common.MIN_LEAD <= moment <= now + MAX_AHEAD:
        raise InputError("--at must be between 2 minutes and 90 days from now")
    if not 10 <= window_minutes <= 24 * 60:
        raise InputError("--window must be between 10 and 1440 minutes")
    return moment


def approve(plan: dict, moment: datetime, window_minutes: int) -> dict:
    """Record a confirmed approval. The caller must already have asked the person."""
    for item in plan["items"]:
        when = item["changes"].get("publish_at")
        if when and common.parse_time(when) < moment + timedelta(minutes=window_minutes):
            raise InputError(
                "The video's publish time is before the end of the run window. "
                "Run 'execute' now instead: YouTube handles the timing."
            )
    signed = {
        **plan,
        "run_at": common.utc_text(moment),
        "window_minutes": window_minutes,
        "approved": common.utc_text(datetime.now(timezone.utc)),
    }
    signed["signature"] = _signature(signed, _key(create=True))
    audit.record("approved", plan["plan_id"], run_at=signed["run_at"], items=plan["items"])
    plans.move(plan["plan_id"], "pending", "scheduled")
    plans.save(signed, "scheduled")
    return signed


def cancel(plan_id: str) -> None:
    plans.move(plan_id, "scheduled", "used")
    audit.record("cancelled", plan_id)


def _drop(plan_id: str, event: str, reason: str) -> dict:
    plans.move(plan_id, "scheduled", "used")
    audit.record(event, plan_id, approval="scheduled", error=reason)
    return {"plan_id": plan_id, "result": event, "detail": reason}


def run_due(connect: Callable[[str], Session]) -> list[dict]:
    """Execute every approval whose time has come. Safe to call often."""
    results = []
    for stored in plans.listing("scheduled"):
        plan_id = str(stored.get("plan_id"))
        try:
            plans.file_for(plan_id, "scheduled")
            signature = str(stored.get("signature"))
            if not hmac.compare_digest(signature, _signature(stored, _key())):
                results.append(_drop(plan_id, "refused", "Signature mismatch: file was edited"))
                continue
            start = common.parse_time(stored["run_at"])
            now = datetime.now(timezone.utc)
            if now < start:
                continue
            if now > start + timedelta(minutes=stored["window_minutes"]):
                results.append(_drop(plan_id, "expired", "The run window was missed"))
                continue
            try:
                session = connect(stored["profile"])
            except YtHandsError as exc:
                results.append(_drop(plan_id, "refused", str(exc)))
                continue
            execute.run(stored, session, source="scheduled", approval="scheduled")
            results.append({"plan_id": plan_id, "result": "success"})
        except (YtHandsError, KeyError, TypeError) as exc:
            results.append({"plan_id": plan_id, "result": "failed", "detail": str(exc)})
    return results
