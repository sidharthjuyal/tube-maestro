# How to try it

Run from the repository folder with `.venv` active (otherwise replace `python` with
`.venv\Scripts\python.exe`).

## Dashboard

`python -m yt_hands ui` opens the local dashboard. See the [README](../README.md#dashboard-windows).

## Command line

```powershell
python -m yt_hands channel
python -m yt_hands videos --limit 10
python -m yt_hands video VIDEO_ID --details
python -m yt_hands analytics totals
python -m yt_hands analytics videos --days 365
python -m yt_hands analytics daily --days 7
python -m yt_hands analytics traffic --start 2026-10-01 --end 2026-10-31
python -m yt_hands analytics geography --days 365
python -m yt_hands search "indie cover songs" --limit 5
python -m yt_hands quota
```

## Claude Code (MCP)

Copy the example config, then reload VS Code:

```powershell
Copy-Item mcp.example.json .mcp.json
```

Claude Code asks you to approve the `yt-hands` server. Check it with `/mcp`, then ask for example
"list my videos and their privacy status". On macOS or Linux, change the command to
`.venv/bin/python`.

| Tool | Cost |
|---|---|
| `channel_overview` | 1 unit |
| `list_videos` | 3 units |
| `video_stats` | 1 unit |
| `analytics_report` | 1 unit |
| `search_youtube` | 1 search |
| `quota_used` | free |
| `list_playlists` | 1 unit |
| `plan_*` (8 tools) | a few units or free; nothing is applied |

## Good to know

- Reading never needs write access.
- Text written on YouTube appears under `untrusted_text`, with invisible characters removed.
- Analytics lag 48 to 72 hours, and Google can leave out rows with very low counts.
- The daily budget is in `~/.yt-hands/profiles.yaml`. It counts only what this tool sends.

## Making changes

Every change has two steps. **Plan** shows the exact before and after, the quota cost and a plan ID.
**Execute** applies it after you type that ID in your own terminal. Claude can plan, but has no tool
to execute or approve.

### Once: enable write access

```powershell
python -m yt_hands enable-write
```

This stores a second token. Planning does not use it.

### Your first real write (use a private test video)

```powershell
python -m yt_hands videos --limit 10
python -m yt_hands plan video VIDEO_ID --title "yt-hands test"
python -m yt_hands execute PLAN_ID
python -m yt_hands undo PLAN_ID
python -m yt_hands execute UNDO_PLAN_ID
python -m yt_hands audit
```

### Other changes

```powershell
python -m yt_hands plan video VIDEO_ID --description-file notes.txt --tags "indie,cover song"
python -m yt_hands plan privacy unlisted VIDEO_ID VIDEO_ID
python -m yt_hands plan delete VIDEO_ID                      # sets private; undo restores
python -m yt_hands plan publish-at VIDEO_ID 2026-12-10T18:00
python -m yt_hands playlists
python -m yt_hands plan playlist-create --title "Covers"
python -m yt_hands plan playlist-update PLAYLIST_ID --title "New name"
python -m yt_hands plan playlist-add PLAYLIST_ID VIDEO_ID
python -m yt_hands plan playlist-remove PLAYLIST_ID VIDEO_ID
python -m yt_hands plan channel --description-file about.txt --keywords "music,covers"
python -m yt_hands plans
```

Plans expire after 24 hours and run once. A plan is refused if the target changed after it was made.
A batch holds at most 10 changes.

### Scheduled writes with pre-approval

For publishing a video at a time, prefer `plan publish-at`: YouTube does it, and your computer can
be off. For other changes:

```powershell
python -m yt_hands runner install                  # once: checks every 5 minutes
python -m yt_hands approve PLAN_ID --at 2026-12-05T18:00 --window 120
python -m yt_hands scheduled list
python -m yt_hands scheduled cancel PLAN_ID
```

- Times are your computer's local time unless you add an offset such as `+05:30`.
- The computer must be awake and you must be signed in. A run later than the window is dropped.
- A failed or refused run is not retried. See `audit`.
- Remove the task with `runner remove`.

### Upload, schedule and thumbnail

```powershell
python -m yt_hands plan upload "C:\Videos\song.mp4" --title "Song" --made-for-kids no --category 10
python -m yt_hands execute PLAN_ID
python -m yt_hands plan thumbnail VIDEO_ID "C:\Videos\song.png"
python -m yt_hands execute PLAN_ID
```

- Every upload is **private**. To go public, use `plan privacy public`, or schedule it.
- Schedule at upload with `--publish-at 2026-12-10T18:00` (at least 15 minutes ahead), or later with
  `plan publish-at`. YouTube publishes it; your computer can be off.
- Subscribers are not notified unless you add `--notify-subscribers`.
- `--made-for-kids` is required. Declare paid promotion in YouTube Studio.
- Videos: mp4, m4v, mov, mkv, webm or avi. Thumbnails: JPEG or PNG, up to 50 MB.
- The file must not change between planning and executing.
- Dropped chunks are resumed. Starting an upload is never retried: if the result is `unknown`,
  check YouTube Studio before planning again, or you may create a duplicate.
- Undo keeps an upload private and cancels its schedule. A thumbnail change cannot be undone.

### If something goes wrong

- A failed batch stops at the first error. `undo` reverses the changes that did succeed.
- `unknown` in the audit log means the connection dropped during a write. Check YouTube Studio.
- Undo cannot remove a created playlist; it sets it to private.
- `disable-write` removes the local write token.
