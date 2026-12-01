"""Things the API cannot change. Static steps; ticks are not saved."""

import streamlit as st

from .. import common

STEPS = {
    "Channel name": [
        "Open https://studio.youtube.com and switch to the Brand Account channel",
        "Open Customisation in the left menu, then the Profile tab",
        "Edit Name",
        "Click Publish",
    ],
    "Handle": [
        "In Customisation, open the Profile tab",
        "Edit Handle and wait for the availability check",
        "Click Publish",
        "Check old links that used the previous handle",
    ],
    "Profile picture": [
        "Prepare a square image (YouTube recommends at least 98 x 98 pixels, under 15 MB)",
        "In Customisation, open the Profile tab",
        "Under Picture, choose Change and upload the image",
        "Adjust the crop, click Done, then Publish",
    ],
}


def render(ctx: common.Context) -> None:
    st.info(
        "The YouTube API cannot change these, so do them in YouTube Studio. Menu names may "
        "differ slightly. Ticks are kept only while this tab stays open.",
        icon=":material/info:",
    )
    for column, (title, steps) in zip(st.columns(len(STEPS)), STEPS.items()):
        with column.container(border=True, height="stretch"):
            st.subheader(title, anchor=False)
            done = [
                st.checkbox(step, key=f"check-{title}-{number}")
                for number, step in enumerate(steps)
            ]
            st.progress(sum(done) / len(done), text=f"{sum(done)} of {len(done)} done")
