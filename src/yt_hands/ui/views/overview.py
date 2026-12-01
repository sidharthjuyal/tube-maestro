import streamlit as st

from ...session import quota_status
from .. import common


def render(ctx: common.Context) -> None:
    if ctx.channel is None:
        st.info("Log in again (python -m yt_hands login) or check the profile's channel ID.")
        return
    data, age = ctx.fetch("channel")
    channel = data["channel"]
    st.caption("Authorized channel name")
    st.text(channel[common.KEY].get("title", ""))
    st.caption("Channel ID")
    st.text(channel["id"])

    columns = st.columns(3)
    for column, label, key in zip(
        columns, ("Subscribers", "Views", "Public videos"), ("subscribers", "views", "videos")
    ):
        value = channel.get(key)
        column.metric(label, f"{value:,}" if value is not None else "hidden")

    st.subheader("Quota today")
    status = quota_status()
    common.table(
        [
            {"Budget": name, "Used": status[name]["used"], "Limit": status[name]["limit"]}
            for name in ("general_units", "search_calls", "upload_calls")
        ]
    )
    st.caption("Resets at midnight Pacific time. Counts only what this tool sends.")
    common.freshness(age, "overview")
