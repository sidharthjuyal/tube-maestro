# Tube Maestro

Tube Maestro is a digital employee for managing a YouTube channel. Its toolkit, **yt-hands**, is a
small, personal set of YouTube tools used from a local dashboard, a command line, or by Claude
through a local MCP server. It is hands only: no strategy, memory or "intelligence" layers.

## What it does

| | |
|---|---|
| Read | Channel overview, videos with privacy status, per-video stats, playlists, analytics, public search |
| Change | Video details and privacy, soft delete, private upload, scheduled publish, thumbnails, playlists, channel description, keywords and language |
| Not possible | Channel name, handle and profile picture |
| Never does | Delete a video, playlist or channel; scrape; automate a browser |

## Setup

1. Follow the [Google Cloud and OAuth setup](docs/SETUP_GOOGLE.md). It installs the project, stores
   your OAuth client and logs in read-only.
2. Connect Claude (below).
3. Only when you want to make changes: `python -m yt_hands enable-write`.

Commands are listed in [usage](docs/USAGE.md). Run them from the repository folder with `.venv`
active, or replace `python` with `.venv\Scripts\python.exe` (macOS and Linux: `.venv/bin/python`).

## Dashboard (Windows)

After setup, double-click [start-dashboard.cmd](start-dashboard.cmd), or run this in the repository
folder:

```powershell
.venv\Scripts\python.exe -m yt_hands ui
```

It opens <http://127.0.0.1:8501>. Press Ctrl+C or close the window to stop it. If the port is taken,
add `--port 8502`.

| Page | What you can do |
|---|---|
| Overview | Verified channel, subscribers, views, quota against budget |
| Monetization progress | Progress bars for both tiers, from `monetization.yaml` |
| Videos | Sort and filter; tick a row for details |
| Analytics | Views, watch time, traffic sources and countries for a date range |
| Actions | Enable writes; edit, change privacy, soft delete, playlists, upload, thumbnail |
| Audit and undo | Review waiting and scheduled plans, history, undo |
| Manual checklist | YouTube Studio steps for name, handle and picture |

The sidebar shows a live countdown to the daily YouTube quota reset (midnight Pacific time, shown
in your local time). It pauses while you are reviewing a change. Light and dark colours follow your
system setting and are set in `.streamlit/config.toml`.

Every change is **Preview**, then check the before and after, then **Confirm and apply**. Making
something public needs an extra tick. A plan can be applied only once. Reads are cached for 10
minutes; use **Refresh** for new data. For uploads, paste the file's location (Shift + right-click,
**Copy as path**) and keep the page open until it finishes.

**Local only.** The dashboard listens on `127.0.0.1`, refuses to start on any other address, has
Streamlit's usage statistics off, and keeps its request-forgery protections on. Do not deploy it,
share it, tunnel it or change the address. It has no password: anyone who can use this computer,
including another user account on it, can open it while it runs.

**Windows Application Control.** `pandas` and `protobuf` are pinned to older releases because Smart
App Control blocked newer builds on the development laptop. If an upgrade stops the dashboard with
"An Application Control policy has blocked this file", go back to the pinned versions.

To update thresholds, edit `src/yt_hands/monetization.yaml` (or copy it to
`~/.yt-hands/monetization.yaml`) and change `last_verified`.

## Connect Claude

**With the `claude` command**, run this in the repository folder, using your own full path:

```powershell
claude mcp add --transport stdio yt-hands -- "C:\path\to\tube-maestro\.venv\Scripts\python.exe" -m yt_hands.mcp_server
claude mcp get yt-hands
```

This registers it for you, in this project only. Add `--scope user` before the name to use it in
every project. Remove it with `claude mcp remove yt-hands`.

**Without the `claude` command** (for example, only the VS Code extension):

```powershell
Copy-Item mcp.example.json .mcp.json
```

Reload VS Code, approve the server, and check it with `/mcp`. The example uses a path relative to
the repository; if the server doesn't start, put the full path to `python.exe` in `.mcp.json`.

### Recommended: stop Claude running write commands

Claude has no MCP tool that applies a change. If it can also run terminal commands, add these rules
to `.claude/settings.local.json`:

```json
{
  "permissions": {
    "deny": [
      "Bash(*yt_hands execute*)",
      "Bash(*yt_hands approve*)",
      "Bash(*yt_hands enable-write*)",
      "PowerShell(*yt_hands execute*)",
      "PowerShell(*yt_hands approve*)",
      "PowerShell(*yt_hands enable-write*)"
    ]
  }
}
```

These rules catch the usual form of a command. Claude Code's documentation says such patterns are
not a security boundary.

## Safety rules

- Read-only by default. Writing needs a second token, added on purpose.
- Every write is planned (before and after, cost, plan ID), then confirmed by typing that ID in a
  terminal or pressing Confirm in the dashboard, or pre-approved for a set time.
- A plan runs once and is refused if the target changed. Unused plans expire after 24 hours.
- "Delete" sets a video to private. The only delete request removes a playlist entry.
- Uploads are private. Publishing is a separate step.
- Default limits: 10 changes per plan; per day 2,000 quota units, 20 searches, 5 uploads.
- Before a write, the authorized channel must match the profile.
- Every write attempt is logged to `~/.yt-hands/audit.jsonl`.

## Threat model

### What is protected

Your channel, your OAuth tokens and client secret, and your channel's private data.

### What it assumes

Your computer and user account are not compromised, Google's services and the pinned dependencies
are trustworthy, and you read each diff before confirming it.

### Threats and defences

| Threat | Defence | What remains |
|---|---|---|
| Text on YouTube tries to instruct Claude | Marked as untrusted, invisible characters removed; Claude can only plan | Claude may still be misled into a bad plan. Read the diff. |
| Claude makes an unwanted change | No MCP tool applies changes; the MCP server never loads the write token; confirmation needs an interactive terminal | See "Code running as you" below |
| Misleading diff | Hidden characters are spelled out; the request is built from what is shown; warnings are recalculated | Long descriptions need careful reading |
| Edited plan or approval file | Plans are re-validated; targets must still match; approvals are signed with a key in the keyring | An edited unconfirmed plan shows its edited content when you confirm |
| Credentials sent elsewhere | API traffic is HTTPS to listed Google hosts and paths only; redirects not followed; URLs in the client file ignored | The login code exchange goes to a fixed Google address through Google's library |
| Secrets leaked to disk or Git | Tokens only in the OS credential store; secret scan before commit | The scan matches known patterns only |
| A tool argument reads other files or network shares | Upload accepts local video and image files, checked by content; network paths and links refused | A plan can name any such file on your disk. Check the path. |
| Repeated or duplicate writes | Single-use plans; writes sent once; only an open upload session is resumed | After an `unknown` result, check YouTube yourself |
| A web page tries to drive the dashboard | Loopback only; XSRF and CORS protection on; other host names refused | A program that can control your browser can click Confirm |
| Text on YouTube injects content into the dashboard | Shown only as plain text or table cells; no raw HTML | Depends on Streamlit's rendering |
| Runaway use | Batch cap and daily budget with hard stop | The ledger counts only this tool, and you can edit it |

### Limits you should know

- **Code running as you can bypass every local check.** That includes an AI agent with unrestricted
  terminal access: it can read the credential store, call the library or edit the source. The
  typed confirmation guards against accidents and against instructions that only reach the MCP
  tools. Keep terminal permission prompts on.
- **The dashboard's confirmation is weaker than the terminal's.** It is a button, in the same
  program that can write. Turn writes off when you are not editing.
- **The write token can delete.** Google has no permission that edits without allowing deletion.
  The block on deletion is in this code. Remove the token when you won't be writing for a while.
- **The audit log is not tamper-proof.** The code only appends to it, but the file is yours.
- **Data goes to Anthropic** when you use the tools through Claude, including private video titles
  and analytics.
- **Stored data:** plans and the audit log keep channel data until you delete them. YouTube's
  developer policies set time limits on stored API data; review them if this grows beyond personal
  use.
- Network settings in environment variables (proxy and certificate overrides) are honoured by the
  underlying libraries.

## Revoke access

Do the steps that match what you want to end.

1. **Stop writes on this computer:** `python -m yt_hands disable-write`
2. **Stop scheduled writes:** `python -m yt_hands scheduled list`, `scheduled cancel PLAN_ID`, then
   `runner remove`. A publish time already set on YouTube stays set: cancel it with
   `plan privacy private VIDEO_ID` before removing write access.
3. **Stop reads on this computer:** `python -m yt_hands logout`
4. **End access at Google:** open <https://myaccount.google.com/permissions>, switch to the Brand
   Account if needed, choose Tube Maestro and remove access. Expect this to end both tokens.
5. **Remove the rest of the stored secrets:**

   ```powershell
   python -m keyring del yt-hands oauth-client
   python -m keyring del yt-hands approval-key
   ```

   An error for a missing entry means there is nothing to remove. Do steps 1 and 3 for each profile.
6. **If a secret may have leaked:** revoke access (step 4), then delete the client under
   [Clients](https://console.developers.google.com/auth/clients) and create a new one.
7. **Remove everything:** delete the `.yt-hands` folder in your home folder (this erases the audit
   log), remove the server with `claude mcp remove yt-hands` or delete `.mcp.json`, and delete the
   Google Cloud project.

## Development

```powershell
python -m uv sync
git config core.hooksPath .githooks
.venv\Scripts\python.exe -m pytest
```

Tests use fake Google responses, a fake keyring and no network.

## Documents

- [Setup](docs/SETUP_GOOGLE.md) and [usage](docs/USAGE.md)
- [Project brief](docs/BRIEF.md), [API research](docs/RESEARCH.md), [plan](docs/PLAN.md)
- [Privacy policy](docs/privacy.md)
