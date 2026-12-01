import streamlit as st

from ... import audit, plans, schedule, undo
from ...errors import YtHandsError
from .. import common, logic


def render(ctx: common.Context) -> None:
    common.confirm_panel(ctx)

    pending_tab, scheduled_tab, history_tab = st.tabs(
        [":material/hourglass_top: Waiting", ":material/schedule: Scheduled",
         ":material/history: History"]
    )
    with pending_tab:
        pending()
    with scheduled_tab:
        upcoming()
    with history_tab:
        history(ctx)


def pending() -> None:
    waiting = [p for p in plans.listing() if not plans.expired(p)]
    st.caption("Includes plans made from the command line or by Claude.")
    chosen = common.pick(
        [
            {"Plan": p.get("plan_id"), "Action": p.get("action"), "Profile": p.get("profile"),
             "Items": len(p.get("items", [])), "Expires": p.get("expires")}
            for p in waiting
        ],
        key="pending-table",
    )
    if chosen and st.button("Review this plan"):
        common.review({"plan_id": chosen[0]["Plan"]})
        st.rerun()



def upcoming() -> None:
    scheduled = plans.listing("scheduled")
    picked = common.pick(
        [
            {"Plan": p.get("plan_id"), "Action": p.get("action"), "Runs at (UTC)": p.get("run_at")}
            for p in scheduled
        ],
        key="scheduled-table",
    )
    if picked and st.button("Cancel this scheduled change"):
        try:
            schedule.cancel(picked[0]["Plan"])
            st.rerun()
        except YtHandsError as exc:
            common.error("Could not cancel.", exc)



def history(ctx: common.Context) -> None:
    entries = audit.entries()
    if not entries:
        st.info("Nothing has been changed yet.")
        return
    common.table(logic.audit_rows(entries))

    done = logic.undoable_plans(entries)
    if done:
        target = st.selectbox("Plan to undo", done)
        if st.button("Undo (preview first)", disabled=ctx.channel is None):
            common.prepare(ctx, undo.plan_undo, target)
    st.caption(f"Full snapshots: {audit.path()}")
