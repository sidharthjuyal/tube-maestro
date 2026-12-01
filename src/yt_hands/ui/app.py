"""Dashboard entry point. Start it with: python -m yt_hands ui"""

import streamlit as st

from yt_hands.errors import YtHandsError
from yt_hands.ui import common, guard
from yt_hands.ui.views import actions, analytics, audit, checklist, monetization, overview, videos

PAGES = (
    ("Overview", "overview", overview),
    ("Monetization progress", "monetization", monetization),
    ("Videos", "videos", videos),
    ("Analytics", "analytics", analytics),
    ("Actions", "actions", actions),
    ("Audit and undo", "audit", audit),
    ("Manual checklist", "checklist", checklist),
)


def main() -> None:
    st.set_page_config(page_title="Tube Maestro", layout="wide")
    problem = guard.problem(
        st.get_option("server.address"),
        st.get_option("browser.gatherUsageStats"),
        st.context.headers.get("Host"),
    )
    if problem:
        st.error(problem)
        st.stop()

    def page(title, module):
        def show() -> None:
            st.title(title)
            ctx = common.context()
            if ctx is None:
                return
            try:
                module.render(ctx)
            except YtHandsError as exc:
                common.error("This page could not be loaded.", exc)

        return show

    st.navigation(
        [st.Page(page(title, module), title=title, url_path=path, default=path == "overview")
         for title, path, module in PAGES]
    ).run()


main()
