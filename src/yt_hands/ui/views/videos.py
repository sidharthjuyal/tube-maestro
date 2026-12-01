import streamlit as st

from ...errors import YtHandsError
from .. import common, logic

PERIODS = {"Last 28 days": 28, "Last 90 days": 90, "Last 365 days": 365, "Last 10 years": 3650}


def render(ctx: common.Context) -> None:
    if ctx.channel is None:
        st.info("Verify the channel first.")
        return
    period = st.selectbox("Watch time period", list(PERIODS), index=2)
    data, age = ctx.fetch("videos")
    try:
        report, _ = ctx.fetch("report", "videos", None, None, PERIODS[period])
    except YtHandsError as exc:
        common.error("Watch time is unavailable right now.", exc)
        report = None
    rows = logic.video_rows(data["videos"], report)

    left, right = st.columns(2)
    wanted = left.multiselect("Privacy", ["public", "unlisted", "private"])
    search = right.text_input("Title contains")
    if wanted:
        rows = [row for row in rows if row["Privacy"] in wanted]
    if search:
        rows = [row for row in rows if search.lower() in row["Title"].lower()]

    st.caption(
        f"{len(rows)} of {len(data['videos'])} videos. Click a column to sort, or a row's "
        "checkbox for details. Watch time covers the top 200 videos and lags 48-72 hours."
    )
    selected = common.pick(rows, key="videos-table")
    if selected:
        details(ctx, selected[0])
    common.freshness(age, "videos")


def details(ctx: common.Context, row: dict) -> None:
    data, _ = ctx.fetch("video", (row["ID"],), True)
    if not data["videos"]:
        st.warning("YouTube no longer returns this video.")
        return
    video = data["videos"][0]
    text = video[common.KEY]
    with st.container(border=True):
        st.subheader("Video details")
        st.text(text.get("title", ""))
        st.text(f"https://www.youtube.com/watch?v={video['id']}")
        columns = st.columns(4)
        columns[0].metric("Views", video.get("views", 0))
        columns[1].metric("Likes", video.get("likes", 0))
        columns[2].metric("Comments", video.get("comments", 0))
        columns[3].metric("Privacy", video.get("privacy", "?"))
        common.table(
            [
                {"Field": name, "Value": str(video.get(name, ""))}
                for name in ("published", "publish_at", "duration", "category_id", "language")
            ]
        )
        st.caption("Description (shortened)")
        st.text(text.get("description", ""))
        st.caption("Tags")
        st.text(", ".join(text.get("tags", [])))
