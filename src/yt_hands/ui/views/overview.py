import streamlit as st

from ...errors import YtHandsError
from .. import common


def render(ctx: common.Context) -> None:
    if ctx.channel is None:
        st.info("Log in again (python -m yt_hands login) or check the profile's channel ID.")
        return
    data, age = ctx.fetch("channel")
    channel = data["channel"]
    st.success(
        "Channel verified: your login matches the selected profile.", icon=":material/verified:"
    )
    with st.container(border=True):
        st.caption("Authorized channel")
        names = (channel[common.KEY].get(key, "") for key in ("title", "customUrl"))
        st.text("\n".join(filter(None, names)))
        st.caption(f"Channel ID {channel['id']}")

    columns = st.columns(3)
    for column, label, key, icon in zip(
        columns,
        ("Subscribers", "Total views", "Public videos"),
        ("subscribers", "views", "videos"),
        ("group", "visibility", "movie"),
    ):
        value = channel.get(key)
        column.metric(
            f":material/{icon}: {label}",
            f"{value:,}" if value is not None else "hidden",
            border=True,
        )

    recent(ctx)
    st.subheader("Today's allowance", anchor=False)
    with st.container(border=True):
        common.allowance_bars()
        st.caption("Counts only what this tool sends. The sidebar timer shows when it resets.")
    common.freshness(age, "overview")


def recent(ctx: common.Context) -> None:
    """The last 28 days with a small trend line each."""
    st.subheader("Last 28 days", anchor=False)
    try:
        report, _ = ctx.fetch("report", "daily", None, None, 28)
        totals, _ = ctx.fetch("report", "totals", None, None, 28)
    except YtHandsError as exc:
        common.error("Recent figures are unavailable.", exc)
        return
    if not report["rows"] or not totals["rows"]:
        st.info("No recent data yet. YouTube figures arrive 2-3 days late.")
        return
    days = [dict(zip(report["columns"], row)) for row in report["rows"]]
    # Figures come from the totals report; daily values are rounded and only draw the trend.
    total = dict(zip(totals["columns"], totals["rows"][0]))
    views, watched, subscribers = st.columns(3)
    for column, label, key in (
        (views, "Views", "views"),
        (watched, "Watch time (minutes)", "estimatedMinutesWatched"),
    ):
        column.metric(
            label, f"{total[key]:,}", border=True, height="stretch",
            chart_data=[day[key] for day in days], chart_type="area",
        )
    subscribers.metric(
        "Net subscribers",
        f"{total['subscribersGained'] - total['subscribersLost']:+,}",
        border=True,
        height="stretch",
        help=f"{total['subscribersGained']} gained, {total['subscribersLost']} lost",
    )
