"""Every action here only builds a plan. Applying it is the separate Confirm step."""

from datetime import datetime, timedelta

import streamlit as st

from ... import auth, plans
from ...errors import YtHandsError
from .. import common, logic

PRIVACY = ["private", "unlisted", "public"]
SECTIONS = ["Edit video", "Privacy and soft delete", "Playlists", "Upload", "Thumbnail"]


def write_access(ctx: common.Context) -> None:
    with st.expander(
        "Editing is on" if ctx.write_enabled else "Editing is off: turn it on to apply changes",
        expanded=not ctx.write_enabled,
        icon=":material/lock_open:" if ctx.write_enabled else ":material/lock:",
    ):
        if ctx.write_enabled:
            st.write("A separate write token is stored. Turn it off when you are not editing.")
            if st.button("Disable writes", key="disable-writes"):
                auth.logout(ctx.profile, "write")
                st.rerun()
            return
        st.write(
            "Enabling opens Google's sign-in page and stores a second token that can change the "
            "channel. Google has no permission that edits without also allowing deletion; this "
            "tool has no delete-video action. Pick the same Brand Account."
        )
        agreed = st.checkbox("I want this computer to be able to change the channel", key="agree")
        if st.button("Enable writes", disabled=not agreed or ctx.channel is None, key="enable"):
            try:
                with st.spinner("Finish signing in in the browser tab that opened (5 min limit)…"):
                    auth.enable_write(ctx.profile)
            except YtHandsError as exc:
                common.error("Write access was not enabled.", exc)
            else:
                st.rerun()


def video_picker(ctx: common.Context, key: str, many: bool = False) -> list[dict]:
    data, _ = ctx.fetch("videos")
    search = st.text_input("Title contains", key=f"{key}-search")
    rows = logic.video_rows(data["videos"], None)
    rows = [
        {k: row[k] for k in ("Title", "Privacy", "Published", "Views", "ID")}
        for row in rows
        if search.lower() in row["Title"].lower()
    ]
    # The key includes the filter, so a selection never silently moves to another row.
    return common.pick(rows, key=f"{key}-table-{search}", many=many)


def schedule_picker(key: str) -> str:
    soon = datetime.now() + timedelta(days=1)
    day = st.date_input("Publish date", soon.date(), key=f"{key}-day")
    clock = st.time_input(
        "Publish time (this computer's time zone)",
        soon.time().replace(minute=0, second=0, microsecond=0),
        key=f"{key}-clock",
    )
    moment = logic.local_moment(day, clock)
    st.caption(f"Local {moment:%Y-%m-%d %H:%M %Z} = {logic.utc_for(moment)} (UTC)")
    return logic.utc_for(moment)


def edit_video(ctx: common.Context) -> None:
    selected = video_picker(ctx, "edit")
    if not selected:
        st.caption("Select a video to edit.")
        return
    video_id = selected[0]["ID"]
    state, _ = ctx.fetch("video_state", video_id)
    channel_country = ctx.channel.get("country") or "US"
    names, _ = ctx.fetch("categories", channel_country)
    current_tags = ", ".join(state["tags"])
    ids = list(names)
    if state["category_id"] not in ids:
        ids.insert(0, state["category_id"])
    with st.form(f"edit-{video_id}"):
        title = st.text_input("Title", state["title"] or "", max_chars=100)
        description = st.text_area("Description", state["description"], height=200)
        tags = st.text_input("Tags (comma separated)", current_tags)
        category = st.selectbox(
            "Category", ids, index=ids.index(state["category_id"]),
            format_func=lambda i: names.get(i, f"Category {i}"),
        )
        language = st.text_input("Language code (for example en or hi)", state["language"] or "")
        submitted = st.form_submit_button("Preview change")
    if submitted:
        changes = logic.changed_fields(
            state,
            {"title": title, "description": description, "category_id": category},
        )
        if tags != current_tags:
            changes["tags"] = logic.split_list(tags)
        if language and language != (state["language"] or ""):
            changes["language"] = language
        if changes:
            common.prepare(ctx, plans.video_update, video_id, **changes)
        else:
            st.info("Nothing was edited.")


def privacy(ctx: common.Context) -> None:
    selected = video_picker(ctx, "privacy", many=True)
    ids = [row["ID"] for row in selected]
    st.caption(f"{len(ids)} selected. At most {ctx.config.limits.batch_cap} per change.")
    value = st.radio("New privacy", PRIVACY, horizontal=True)
    left, right = st.columns(2)
    if left.button("Preview privacy change", disabled=not ids):
        common.prepare(ctx, plans.privacy, ids, value)
    if right.button("Preview soft delete (make private)", disabled=not ids):
        common.prepare(ctx, plans.soft_delete, ids)
    st.divider()
    st.write("Schedule one private, never-published video. YouTube publishes it for you.")
    when = schedule_picker("schedule")
    if st.button("Preview scheduled publish", disabled=len(ids) != 1):
        common.prepare(ctx, plans.publish_at, ids[0], when)


def playlists(ctx: common.Context) -> None:
    with st.form("new-playlist"):
        st.write("New playlist")
        title = st.text_input("Title", key="new-title", max_chars=150)
        description = st.text_area("Description", key="new-description")
        visibility = st.selectbox("Privacy", PRIVACY, key="new-privacy")
        if st.form_submit_button("Preview new playlist"):
            common.prepare(ctx, plans.playlist_create, title, description, visibility)

    st.write("Existing playlists")
    data, _ = ctx.fetch("playlists", 50)
    rows = [
        {"Title": p[common.KEY].get("title", ""), "Privacy": p["privacy"],
         "Videos": p["videos"], "ID": p["id"]}
        for p in data["playlists"]
    ]
    selected = common.pick(rows, key="playlist-table")
    if not selected:
        return
    playlist_id = selected[0]["ID"]
    action = st.radio("Action", ["Edit", "Add videos", "Remove videos"], horizontal=True)
    if action == "Edit":
        state, _ = ctx.fetch("playlist_state", playlist_id)
        with st.form(f"playlist-{playlist_id}"):
            title = st.text_input("Title", state["title"] or "", max_chars=150)
            description = st.text_area("Description", state["description"])
            visibility = st.selectbox(
                "Privacy", PRIVACY, index=PRIVACY.index(state["privacy"])
            )
            if st.form_submit_button("Preview playlist change"):
                changes = logic.changed_fields(
                    state,
                    {"title": title, "description": description, "privacy": visibility},
                )
                if changes:
                    common.prepare(ctx, plans.playlist_update, playlist_id, **changes)
                else:
                    st.info("Nothing was edited.")
    elif action == "Add videos":
        chosen = video_picker(ctx, f"add-{playlist_id}", many=True)
        if st.button("Preview adding videos", disabled=not chosen):
            common.prepare(ctx, plans.playlist_add, playlist_id, [row["ID"] for row in chosen])
    else:
        contents, _ = ctx.fetch("playlist_videos", playlist_id)
        items = [
            {"Title": i[common.KEY].get("title", ""), "Position": i["position"],
             "ID": i["video_id"]}
            for i in contents["items"]
        ]
        chosen = common.pick(items, key=f"remove-{playlist_id}", many=True)
        st.caption("Removing takes the video out of the playlist only. The video is kept.")
        if st.button("Preview removal", disabled=not chosen):
            common.prepare(ctx, plans.playlist_remove, playlist_id, [row["ID"] for row in chosen])


def upload(ctx: common.Context) -> None:
    st.write("Uploads are always **private**. Going public is a separate change.")
    path = st.text_input(
        "Video file location", placeholder=r"C:\Videos\song.mp4",
        help="In File Explorer, hold Shift, right-click the file and choose Copy as path.",
    ).strip().strip('"')
    title = st.text_input("Title", max_chars=100, key="upload-title")
    description = st.text_area("Description", key="upload-description")
    tags = st.text_input("Tags (comma separated)", key="upload-tags")
    names, _ = ctx.fetch("categories", ctx.channel.get("country") or "US")
    ids = list(names) or ["22"]
    category = st.selectbox(
        "Category", ids, index=ids.index("10") if "10" in ids else 0,
        format_func=lambda i: names.get(i, f"Category {i}"), key="upload-category",
    )
    kids = st.radio("Is this video made for kids? (required)", ["Yes", "No"], index=None,
                    horizontal=True)
    notify = st.checkbox("Notify subscribers", value=False)
    synthetic = st.checkbox("Contains realistic altered or AI-made content")
    scheduled = st.checkbox("Schedule publishing")
    when = schedule_picker("upload") if scheduled else None
    if st.button("Preview upload", disabled=not (path and title and kids)):
        common.prepare(
            ctx, plans.upload, path, title, kids == "Yes", description=description,
            tags=logic.split_list(tags), category_id=category, publish_at=when,
            notify_subscribers=notify, synthetic_media=synthetic,
        )
    st.caption("While uploading, keep this page open. Large files take a while.")


def thumbnail(ctx: common.Context) -> None:
    selected = video_picker(ctx, "thumb")
    path = st.text_input(
        "Image file location (JPEG or PNG, up to 50 MB)", placeholder=r"C:\Pictures\cover.png"
    ).strip().strip('"')
    st.caption("A thumbnail change cannot be undone here.")
    if st.button("Preview thumbnail change", disabled=not (selected and path)):
        common.prepare(ctx, plans.thumbnail, selected[0]["ID"], path)


def render(ctx: common.Context) -> None:
    write_access(ctx)
    common.confirm_panel(ctx)
    if "review" in st.session_state:
        st.caption("Apply or close this change to prepare another.")
        return
    if ctx.channel is None:
        st.info("Changes are blocked until the channel is verified.")
        return
    section = st.segmented_control(
        "What do you want to do?", SECTIONS, default=SECTIONS[0], key="section", required=True
    )
    {
        "Edit video": edit_video,
        "Privacy and soft delete": privacy,
        "Playlists": playlists,
        "Upload": upload,
        "Thumbnail": thumbnail,
    }[section](ctx)
