from datetime import timedelta

import pandas as pd
import streamlit as st

from ... import monetization
from .. import common


def _frame(report: dict) -> pd.DataFrame:
    return pd.DataFrame(report["rows"], columns=report["columns"])


def render(ctx: common.Context) -> None:
    if ctx.channel is None:
        st.info("Verify the channel first.")
        return
    last = monetization.today() - timedelta(days=1)
    chosen = st.date_input(
        "Date range", (last - timedelta(days=27), last), max_value=last, key="range"
    )
    if len(chosen) != 2:
        st.info("Pick both a start and an end date.")
        return
    start, end = (day.isoformat() for day in chosen)
    reports, ages = {}, []
    for kind in ("totals", "daily", "traffic", "geography"):
        reports[kind], age = ctx.fetch("report", kind, start, end)
        ages.append(age)
    st.caption("Data lags 48-72 hours, and YouTube can leave out very small counts.")

    totals = _frame(reports["totals"])
    if not totals.empty:
        row = totals.iloc[0]
        columns = st.columns(4)
        columns[0].metric("Views", int(row["views"]))
        columns[1].metric("Watch time (min)", int(row["estimatedMinutesWatched"]))
        columns[2].metric("Avg view (s)", int(row["averageViewDuration"]))
        columns[3].metric(
            "Net subscribers", int(row["subscribersGained"] - row["subscribersLost"])
        )

    daily = _frame(reports["daily"])
    if daily.empty:
        st.info("No daily data for this range.")
    else:
        daily["day"] = pd.to_datetime(daily["day"])
        st.subheader("Views over time")
        st.line_chart(daily, x="day", y="views")
        st.subheader("Watch time over time (minutes)")
        st.line_chart(daily, x="day", y="estimatedMinutesWatched")

    for kind, title, column in (
        ("traffic", "Traffic sources", "insightTrafficSourceType"),
        ("geography", "Countries (top 25)", "country"),
    ):
        st.subheader(title)
        frame = _frame(reports[kind])
        if frame.empty:
            st.info("No data for this range.")
            continue
        st.bar_chart(frame, x=column, y="views", horizontal=True)
        common.table(frame.to_dict("records"))
    common.freshness(max(ages), "analytics")
