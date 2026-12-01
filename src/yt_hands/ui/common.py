"""Shared Streamlit helpers: safe display, cached reads, channel banner and confirm step.

Text from YouTube is only ever shown with st.text or in table cells. Most other Streamlit
elements and labels interpret Markdown, which could load images or build links.
Credentials are never cached or put in session state: a connection is made per call.
"""

from __future__ import annotations

import time
from dataclasses import dataclass
from datetime import datetime, timedelta

import pandas as pd
import streamlit as st

from .. import analytics, auth, config, monetization, plans, quota, reads, session
from ..errors import YtHandsError
from ..untrusted import KEY
from ..writes import playlists as playlist_writes
from ..writes import videos as video_writes
from . import logic

CACHE_SECONDS = 600


def _video_state(connection, video_id):
    return video_writes.snapshot(connection, video_id)


def _playlist_state(connection, playlist_id):
    return playlist_writes.snapshot(connection, playlist_id)


READS = {
    "channel": reads.channel_overview,
    "videos": reads.all_videos,
    "video": reads.video_stats,
    "video_state": _video_state,
    "playlists": reads.list_playlists,
    "playlist_state": _playlist_state,
    "playlist_videos": reads.playlist_videos,
    "categories": reads.categories,
    "report": analytics.report,
}


@st.cache_data(ttl=CACHE_SECONDS, show_spinner="Reading from YouTube…")
def _fetch(name: str, profile: str, channel_id: str, args: tuple):
    # channel_id is part of the cache key, so editing a profile invalidates its data.
    return READS[name](session.connect(profile), *args), time.time()


@dataclass
class Context:
    config: config.Config
    profile: config.Profile
    channel: dict | None  # None when it could not be verified
    write_enabled: bool

    @property
    def writes_allowed(self) -> bool:
        return self.channel is not None and self.write_enabled

    def fetch(self, name: str, *args):
        """Cached read. Returns (result, seconds since it was fetched)."""
        result, fetched = _fetch(name, self.profile.name, self.profile.channel_id, args)
        return result, time.time() - fetched


def error(summary: str, detail: object = "") -> None:
    """`summary` must be our own text. `detail` may contain anything and stays plain."""
    st.error(summary)
    if detail:
        st.text(str(detail))


def table(rows: list[dict], columns: dict | None = None, **options):
    """A table whose text cells are shown literally."""
    frame = pd.DataFrame(rows)
    text_columns = {
        name: st.column_config.TextColumn(name)
        for name in frame.columns
        if frame[name].map(lambda v: isinstance(v, str)).any()
    }
    return st.dataframe(
        frame, hide_index=True, width="stretch",
        column_config=text_columns | (columns or {}), **options,
    )


def pick(rows: list[dict], key: str, many: bool = False, **options) -> list[dict]:
    """Let the person select rows by clicking. Returns the selected rows."""
    if not rows:
        st.info("Nothing to show yet.")
        return []
    event = table(
        rows, key=key, on_select="rerun",
        selection_mode="multi-row" if many else "single-row", **options,
    )
    return [rows[i] for i in event.selection.rows if i < len(rows)]


def freshness(age: float, key: str) -> None:
    minutes = int(age // 60)
    when = "just now" if minutes == 0 else f"{minutes} min ago"
    with st.container(horizontal=True, vertical_alignment="center"):
        if st.button("Refresh", key=f"refresh-{key}", icon=":material/refresh:"):
            st.cache_data.clear()
            st.rerun()
        st.caption(f"Updated {when}. Kept for {CACHE_SECONDS // 60} minutes to save quota.")


ALLOWANCE = (
    ("general_units", "API units"),
    ("search_calls", "Searches"),
    ("upload_calls", "Uploads"),
)


def countdown(seconds: int) -> str:
    hours, rest = divmod(seconds, 3600)
    minutes, seconds = divmod(rest, 60)
    return f"{hours:02d}h {minutes:02d}m {seconds:02d}s"


def allowance_bars() -> None:
    try:
        status = session.quota_status()
    except YtHandsError as exc:
        error("Quota use is unavailable.", exc)
        return
    for bucket, label in ALLOWANCE:
        used, limit = status[bucket]["used"], status[bucket]["limit"]
        st.progress(
            min(used / limit, 1.0) if limit else 1.0,
            text=f"{label}: {used:,} of {limit:,} used",
        )


def reset_timer(live: bool) -> None:
    """Time until YouTube's daily quota resets. Redraws itself; makes no API call."""

    @st.fragment(run_every=1 if live else None)
    def panel() -> None:
        with st.container(border=True):
            st.metric(
                ":material/timer: YouTube quota resets in",
                countdown(quota.seconds_until_reset()),
            )
            at = quota.next_reset().astimezone()
            st.caption(f"at {at:%H:%M} on {at:%a %d %b}, your time")
            allowance_bars()

    panel()


def context() -> Context | None:
    """Channel check and sidebar, shown on every page."""
    try:
        cfg = config.load_config()
        names = list(cfg.profiles)
        name = cfg.default_profile
        if len(names) > 1:
            name = st.sidebar.selectbox(
                "Channel profile", names, index=names.index(name), key="profile"
            )
        profile = cfg.profile(name)
        write_enabled = auth.has_token(profile, "write")
    except YtHandsError as exc:
        error("The dashboard is not set up yet. See docs/SETUP_GOOGLE.md.", exc)
        return None

    channel = None
    try:
        data, _ = _fetch("channel", profile.name, profile.channel_id, ())
        channel = data["channel"]
    except YtHandsError as exc:
        error("Channel could not be verified. All changes are blocked.", exc)

    with st.sidebar:
        with st.container(horizontal=True):
            if channel:
                st.badge("Channel verified", icon=":material/verified:", color="green")
            else:
                st.badge("Not verified", icon=":material/error:", color="red")
            if write_enabled:
                st.badge("Editing on", icon=":material/lock_open:", color="orange")
            else:
                st.badge("Read-only", icon=":material/lock:", color="gray")
        # Paused while a change is under review, so a redraw never overlaps applying it.
        reset_timer(live="review" not in st.session_state)
    return Context(cfg, profile, channel, write_enabled)


def review(plan: dict) -> None:
    """Remember which plan is waiting for confirmation."""
    st.session_state["review"] = plan["plan_id"]


def prepare(ctx: Context, function, *args, **kwargs) -> None:
    """Build a plan (nothing is changed), then redraw the page with it open for review."""
    if ctx.channel is None:
        error("Changes are blocked until the channel is verified.")
        return
    try:
        review(function(session.connect(ctx.profile.name), *args, **kwargs))
        st.session_state.pop("outcome", None)
    except YtHandsError as exc:
        error("The change could not be prepared.", exc)
    else:
        st.rerun()


def _confirm(plan_id: str, profile: str) -> None:
    # Runs once per click, before the page redraws. Forget the plan first; the core
    # also claims it atomically, so a repeat can never send the write again.
    st.session_state.pop("review", None)
    try:
        result = logic.apply_plan(plan_id, profile)
        st.session_state["outcome"] = ("done", plan_id, result)
    except YtHandsError as exc:
        st.session_state["outcome"] = ("failed", plan_id, str(exc))
    st.cache_data.clear()


def _discard() -> None:
    st.session_state.pop("review", None)


def outcome() -> None:
    if "outcome" not in st.session_state:
        return
    state, plan_id, detail = st.session_state["outcome"]
    if state == "failed":
        error(f"Plan {plan_id} was not applied completely.", detail)
        return
    st.success(f"Plan {plan_id} applied. You can reverse it on the Audit and undo page.")
    for item in detail["succeeded"]:
        if item.get("result_id"):
            st.text(f"Item {item['item']}: new ID {item['result_id']}")
        if item.get("warning"):
            error("Check this result.", item["warning"])


def confirm_panel(ctx: Context) -> None:
    """Step two: the diff, quota cost and a separate Confirm button."""
    outcome()
    plan_id = st.session_state.get("review")
    if not plan_id:
        return
    try:
        plan = plans.load(plan_id)
        plans.validate(plan, ctx.config.limits)
    except YtHandsError as exc:
        st.session_state.pop("review", None)
        error("That plan is no longer available.", exc)
        return

    with st.container(border=True):
        st.subheader(":material/fact_check: Check before applying", anchor=False)
        cost = plans.cost(plan)
        uploads = f" plus {cost['upload_calls']} upload" if cost["upload_calls"] else ""
        st.caption(
            f"Plan {plan_id}. Quota: {cost['total_units']} units{uploads}. Nothing has changed yet."
        )
        table(logic.diff_rows(plan))
        for warning in logic.warnings_for(plan):
            st.warning("Check before confirming:")
            st.text(warning)
        if plan.get("note"):
            st.text(plan["note"])

        understood = True
        if logic.goes_public(plan):
            understood = st.checkbox(
                "I understand this makes content public", key=f"public-{plan_id}"
            )
        wrong_profile = plan.get("profile") != ctx.profile.name
        if wrong_profile:
            st.warning("This plan belongs to another profile.")
        elif not ctx.writes_allowed:
            st.warning("Applying needs a verified channel and write access (Actions page).")
        blocked = not (ctx.writes_allowed and understood) or wrong_profile

        left, right = st.columns(2)
        left.button(
            "Confirm and apply",
            type="primary",
            disabled=blocked,
            on_click=_confirm,
            args=(plan_id, ctx.profile.name),
            key=f"confirm-{plan_id}",
        )
        right.button("Close without applying", on_click=_discard, key=f"close-{plan_id}")

        with st.expander("Run later instead"):
            soon = datetime.now() + timedelta(hours=1)
            day = st.date_input("Date", soon.date(), key=f"day-{plan_id}")
            clock = st.time_input(
                "Time (this computer)", soon.time().replace(second=0, microsecond=0),
                key=f"clock-{plan_id}",
            )
            window = st.number_input(
                "May start late by (minutes)", 10, 1440, 60, key=f"window-{plan_id}"
            )
            if st.button("Approve for later", disabled=blocked, key=f"later-{plan_id}"):
                try:
                    run_at = logic.approve_later(
                        plan_id, ctx.profile.name, logic.local_moment(day, clock), int(window)
                    )
                    st.session_state.pop("review", None)
                    st.success(f"Approved. Runs once at {run_at} (UTC).")
                    st.caption(
                        "The computer must be awake and signed in, with the runner installed: "
                        "python -m yt_hands runner install"
                    )
                except YtHandsError as exc:
                    error("Could not approve.", exc)


def monetization_data(ctx: Context) -> tuple[dict, dict, float]:
    """Thresholds, current numbers and the age of the oldest figure used."""
    thresholds = monetization.load_thresholds()
    days = thresholds["watch_hours_window_days"]
    report, age_report = ctx.fetch("report", "totals", None, None, days)
    videos, age_videos = ctx.fetch("videos")
    minutes = 0
    if report["rows"]:
        minutes = dict(zip(report["columns"], report["rows"][0])).get("estimatedMinutesWatched", 0)
    have = {
        "subscribers": ctx.channel.get("subscribers") or 0,
        "watch_hours": round(minutes / 60, 1),
        "public_uploads_90_days": monetization.public_uploads_since(videos["videos"]),
    }
    return thresholds, have, max(age_report, age_videos)

