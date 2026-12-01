"""Step two of every write. Called only after a person confirmed or pre-approved the plan."""

from __future__ import annotations

from . import audit, plans
from .auth import require_channel
from .config import Limits
from .errors import ApiError, PlanError, QuotaError, YtHandsError
from .google_api import execute as send
from .session import Session
from .writes import KINDS


def load_ready(plan_id: str, limits: Limits) -> dict:
    """A pending plan that is intact and still fresh enough to confirm."""
    plan = plans.load(plan_id)
    plans.validate(plan, limits)
    if plans.expired(plan):
        raise PlanError("The plan is more than 24 hours old. Make a new one.")
    return plan


def preflight(plan: dict, session: Session) -> None:
    """Every check that can fail before anything is sent."""
    plans.validate(plan, session.ledger.limits)
    if (plan.get("profile"), plan.get("channel_id")) != (
        session.profile.name,
        session.profile.channel_id,
    ):
        raise PlanError("The plan belongs to a different profile or channel")
    cost, status = plans.cost(plan), session.ledger.status()
    for bucket, needed in (
        ("general_units", cost["total_units"]),
        ("upload_calls", cost["upload_calls"]),
    ):
        left = status[bucket]["limit"] - status[bucket]["used"]
        if needed > left:
            # Better to refuse now than to stop halfway through a batch.
            raise QuotaError(f"The plan needs {needed} {bucket}; {max(left, 0)} remain today")
    channels = send(session.youtube.channels().list(part="id,snippet", mine=True))
    require_channel(session.profile, channels.get("items", []))
    for item in plan["items"]:
        kind = KINDS[item["kind"]]
        if kind.current(session, item["target"], item["before"]) != item["before"]:
            raise PlanError(
                f"{item['target']} changed since the plan was made. Make a new plan."
            )
        kind.check(item["before"], item["changes"])  # e.g. a publish time now in the past


def run(plan: dict, session: Session, source: str, approval: str) -> dict:
    """Claim the plan from `source` ('pending' or 'scheduled') and execute it once."""
    plan_id = plan["plan_id"]
    plans.move(plan_id, source, "used")
    done: list[dict] = []
    try:
        preflight(plan, session)
    except YtHandsError as exc:
        audit.record("refused", plan_id, approval=approval, error=str(exc))
        raise

    for number, item in enumerate(plan["items"], 1):
        kind = KINDS[item["kind"]]
        before, changes = item["before"], item["changes"]
        entry = {
            "profile": plan["profile"],
            "channel_id": plan["channel_id"],
            "approval": approval,
            "item": number,
            "kind": item["kind"],
            "target": item["target"],
            "before": before,
            "changes": changes,
        }
        # Logged before sending: if the log cannot be written, nothing is sent.
        audit.record("attempt", plan_id, **entry)
        try:
            response = kind.send(kind.build(session, item["target"], before, changes)) or {}
        except YtHandsError as exc:
            # A refusal is certain; a lost connection may hide a write that happened.
            unknown = isinstance(exc, ApiError) and "Could not reach" in str(exc)
            audit.record("unknown" if unknown else "failed", plan_id, error=str(exc), **entry)
            raise PlanError(
                f"Item {number} of {len(plan['items'])} "
                f"{'has an unknown result' if unknown else 'failed'}: {exc}\n"
                f"{len(done)} item(s) succeeded. Nothing is retried; check YouTube, then "
                f"use 'undo {plan_id}' or make a new plan."
            ) from None
        observed = kind.from_response(response)
        after = {**before, **changes}
        ignored = [
            name
            for name in changes
            if name != "publish_at" and name in observed
            and _differs(observed[name], changes[name])
        ]
        result = {"item": number, "target": item["target"], "result_id": response.get("id")}
        warnings = [kind.warn(response, changes)]
        if ignored:
            warnings.append(f"YouTube returned different values for: {', '.join(ignored)}")
        if any(warnings):
            result["warning"] = " ".join(filter(None, warnings))
        audit.record("success", plan_id, after=after, result=result, **entry)
        done.append(result)
    return {"plan_id": plan_id, "succeeded": done}


def _differs(observed, wanted) -> bool:
    # Responses omit parts that were not sent, which reads back as empty.
    return observed not in (None, "", []) and observed != wanted
