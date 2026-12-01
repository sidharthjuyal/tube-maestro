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
    st.write("The YouTube API cannot change these, so do them in YouTube Studio.")
    st.caption("Menu names may differ slightly. Ticks are kept only while this tab stays open.")
    for title, steps in STEPS.items():
        st.subheader(title)
        for number, step in enumerate(steps):
            st.checkbox(step, key=f"check-{title}-{number}")
