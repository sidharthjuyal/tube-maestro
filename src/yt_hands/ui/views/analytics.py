from datetime import timedelta

import pandas as pd
import streamlit as st

from ... import monetization
from .. import common

PRESETS = {"7 days": 7, "28 days": 28, "90 days": 90, "1 year": 365, "Custom": None}
SOURCES = {
    "ADVERTISING": "Advertising",
    "EXT_URL": "Other websites",
    "NO_LINK_OTHER": "Direct or unknown",
    "PLAYLIST": "Playlists",
    "RELATED_VIDEO": "Suggested videos",
    "SHORTS": "Shorts feed",
    "SUBSCRIBER": "Home and subscriptions",
    "YT_CHANNEL": "Channel pages",
    "YT_OTHER_PAGE": "Other YouTube pages",
    "YT_SEARCH": "YouTube search",
    "NOTIFICATION": "Notifications",
    "END_SCREEN": "End screens",
}


def _frame(report: dict) -> pd.DataFrame:
    return pd.DataFrame(report["rows"], columns=report["columns"])


def _range():
    last = monetization.today() - timedelta(days=1)
    choice = st.segmented_control(
        "Period", list(PRESETS), default="28 days", key="period", required=True
    )
    if PRESETS[choice]:
        return last - timedelta(days=PRESETS[choice] - 1), last
    chosen = st.date_input(
        "Date range", (last - timedelta(days=27), last), max_value=last, key="range"
    )
    return chosen if len(chosen) == 2 else None


def render(ctx: common.Context) -> None:
    if ctx.channel is None:
        st.info("Verify the channel first.")
        return
    chosen = _range()
    if not chosen:
        st.info("Pick both a start and an end date.")
        return
    start, end = (day.isoformat() for day in chosen)
    reports, ages = {}, []
    for kind in ("totals", "daily", "traffic", "geography"):
        reports[kind], age = ctx.fetch("report", kind, start, end)
        ages.append(age)
    st.caption(
        f"{start} to {end}. Figures lag 2-3 days, and YouTube can leave out very small counts."
    )

    totals = _frame(reports["totals"])
    if not totals.empty:
        row = totals.iloc[0]
        columns = st.columns(4)
        columns[0].metric("Views", f"{int(row['views']):,}", border=True)
        columns[1].metric(
            "Watch time (min)", f"{int(row['estimatedMinutesWatched']):,}", border=True
        )
        columns[2].metric("Avg view (s)", int(row["averageViewDuration"]), border=True)
        columns[3].metric(
            "Net subscribers",
            int(row["subscribersGained"] - row["subscribersLost"]),
            border=True,
        )

    daily = _frame(reports["daily"])
    with st.container(border=True):
        st.subheader("Over time", anchor=False)
        if daily.empty:
            st.info("No daily data for this period.")
        else:
            daily["day"] = pd.to_datetime(daily["day"])
            views, watch = st.tabs(["Views", "Watch time"])
            views.area_chart(daily, x="day", y="views", x_label="", y_label="Views")
            watch.area_chart(
                daily, x="day", y="estimatedMinutesWatched", x_label="", y_label="Minutes"
            )

    for column, kind, title, key, label in zip(
        st.columns(2),
        ("traffic", "geography"),
        ("Where viewers came from", "Top countries"),
        ("insightTrafficSourceType", "country"),
        ("Source", "Country"),
    ):
        with column.container(border=True, height="stretch"):
            st.subheader(title, anchor=False)
            frame = _frame(reports[kind])
            if frame.empty:
                st.info("No data for this period.")
                continue
            frame[label] = [SOURCES.get(value, value) for value in frame[key]]
            st.bar_chart(
                frame, x=label, y="views", horizontal=True, sort="-views",
                x_label="", y_label="Views",
            )
            shown = frame.rename(
                columns={"views": "Views", "estimatedMinutesWatched": "Watch time (min)"}
            )
            common.table(shown[[label, "Views", "Watch time (min)"]].to_dict("records"))
    common.freshness(max(ages), "analytics")
