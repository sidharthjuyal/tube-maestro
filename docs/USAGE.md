# How to try it

Run from the repository folder with `.venv` active (otherwise replace `python` with
`.venv\Scripts\python.exe`).

## Command line

```powershell
python -m yt_hands channel
python -m yt_hands videos --limit 10
python -m yt_hands video VIDEO_ID --details
python -m yt_hands analytics totals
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

## Good to know

- All tools are read-only.
- Text written on YouTube appears under `untrusted_text`, with invisible characters removed.
- Analytics lag 48 to 72 hours, and Google can leave out rows with very low counts.
- The daily budget is in `~/.yt-hands/profiles.yaml`. It counts only what this tool sends.
