"""Dashboard entry point. Start it with: python -m yt_hands ui"""

import streamlit as st

from yt_hands.errors import YtHandsError
from yt_hands.ui import common, guard
from yt_hands.ui.views import actions, analytics, audit, checklist, monetization, overview, videos

# section -> (title, url, icon, subtitle, module)
PAGES = {
    "Your channel": (
        ("Overview", "overview", "home", "How your channel is doing today", overview),
        ("Monetization progress", "monetization", "flag",
         "How close you are to the Partner Program", monetization),
        ("Videos", "videos", "video_library", "Everything you have uploaded", videos),
        ("Analytics", "analytics", "monitoring", "Who watched, for how long, from where",
         analytics),
    ),
    "Manage": (
        ("Actions", "actions", "edit_square", "Preview a change, then confirm it", actions),
        ("Audit and undo", "audit", "history", "What changed, and how to reverse it", audit),
    ),
    "Help": (
        ("Manual checklist", "checklist", "checklist",
         "Things only YouTube Studio can change", checklist),
    ),
}


def main() -> None:
    st.set_page_config(
        page_title="Tube Maestro", page_icon=":material/play_circle:", layout="wide"
    )
    problem = guard.problem(
        st.get_option("server.address"),
        st.get_option("browser.gatherUsageStats"),
        st.context.headers.get("Host"),
    )
    if problem:
        st.error(problem)
        st.stop()

    def page(title, subtitle, module):
        def show() -> None:
            st.title(title)
            st.caption(subtitle)
            ctx = common.context()
            if ctx is None:
                return
            try:
                module.render(ctx)
            except YtHandsError as exc:
                common.error("This page could not be loaded.", exc)

        return show

    st.navigation(
        {
            section: [
                st.Page(
                    page(title, subtitle, module), title=title, url_path=path,
                    icon=f":material/{icon}:", default=path == "overview",
                )
                for title, path, icon, subtitle, module in entries
            ]
            for section, entries in PAGES.items()
        }
    ).run()


main()
