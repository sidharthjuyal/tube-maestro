import streamlit as st

from ... import monetization
from .. import common


def render(ctx: common.Context) -> None:
    if ctx.channel is None:
        st.info("Verify the channel first.")
        return
    thresholds, have, age = common.monetization_data(ctx)
    st.info(
        f"Watch hours count over a rolling **{thresholds['watch_hours_window_days']}-day "
        "window**. YouTube counts only qualified public watch hours, so the figure here "
        "(all watch time) is an upper bound.",
        icon=":material/info:",
    )
    tiers = monetization.progress(thresholds, have)
    for column, tier in zip(st.columns(len(tiers) or 1), tiers):
        with column.container(border=True, height="stretch"):
            st.subheader(tier["name"], anchor=False)
            done = sum(row["fraction"] >= 1 for row in tier["requirements"])
            st.badge(
                f"{done} of {len(tier['requirements'])} reached",
                icon=":material/check_circle:" if tier["met"] else ":material/pending:",
                color="green" if tier["met"] else "orange",
            )
            for row in tier["requirements"]:
                left = max(row["need"] - row["have"], 0)
                st.progress(
                    row["fraction"],
                    text=f"{row['requirement']}: {row['have']:,} of {row['need']:,}",
                )
                st.caption(
                    ":material/check: Reached" if not left else f"{left:,.0f} to go"
                )
            for change in tier["upcoming"]:
                st.warning(
                    f"From {change['from']}: {change['subscribers']:,} subscribers and "
                    f"{change['watch_hours']:,} watch hours.",
                    icon=":material/event:",
                )
            if tier["shorts_alternative"]:
                st.caption(
                    f"Instead of watch hours: {tier['shorts_alternative']} (not tracked here)."
                )
            for note in tier["notes"]:
                st.caption(note)
    with st.expander(f"Where these numbers come from (checked {thresholds['last_verified']})"):
        st.caption("Edit monetization.yaml to update them.")
        for source in thresholds.get("sources", []):
            st.text(source)
    common.freshness(age, "monetization")
