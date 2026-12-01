import streamlit as st

from ... import monetization
from .. import common


def render(ctx: common.Context) -> None:
    if ctx.channel is None:
        st.info("Verify the channel first.")
        return
    thresholds, have, age = common.monetization_data(ctx)
    st.info(
        f"Watch hours count over a rolling {thresholds['watch_hours_window_days']}-day window. "
        "YouTube counts only qualified public watch hours; private, unlisted and Shorts time "
        "is excluded. The figure here includes all watch time, so treat it as an upper bound."
    )
    for tier in monetization.progress(thresholds, have):
        st.subheader(tier["name"])
        for row in tier["requirements"]:
            st.progress(
                row["fraction"],
                text=f"{row['requirement']}: {row['have']:,} of {row['need']:,}",
            )
        if tier["met"]:
            st.success("The numbers shown here meet this tier. YouTube Studio is the authority.")
        if tier["shorts_alternative"]:
            st.caption(f"Instead of watch hours: {tier['shorts_alternative']} (not tracked here).")
        for change in tier["upcoming"]:
            st.warning(
                f"From {change['from']}: {change['subscribers']:,} subscribers and "
                f"{change['watch_hours']:,} watch hours."
            )
        for note in tier["notes"]:
            st.caption(note)
    st.caption(f"Thresholds last verified {thresholds['last_verified']} (monetization.yaml).")
    for source in thresholds.get("sources", []):
        st.text(source)
    common.freshness(age, "monetization")
