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

    left, right = st.columns([2, 3], vertical_alignment="bottom")
    wanted = left.pills("Privacy", ["public", "unlisted", "private"], selection_mode="multi")
    search = right.text_input("Search titles", icon=":material/search:")
    if wanted:
        rows = [row for row in rows if row["Privacy"] in wanted]
    if search:
        rows = [row for row in rows if search.lower() in row["Title"].lower()]

    st.caption(
        f"Showing {len(rows)} of {len(data['videos'])}. Click a column to sort, or tick a row "
        "for details. Watch time lags 2-3 days."
    )
    selected = common.pick(
        rows,
        key="videos-table",
        height=460,
        columns={
            "Title": st.column_config.TextColumn("Title", width="large"),
            "Views": st.column_config.NumberColumn("Views", format="localized"),
            "Watch time (min)": st.column_config.NumberColumn(
                "Watch time (min)", format="localized"
            ),
        },
    )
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
