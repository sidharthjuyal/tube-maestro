# Plan

Approved 2026-12-01.

## Decisions

| Topic | Decision |
|---|---|
| Brand Account | The user is the owner |
| Playlist removal | `playlistItems.delete` is the **only** delete allowed, with plan, confirm and undo |
| Confirming writes | Claude plans through MCP. Execution and approval happen in the CLI with a typed confirmation. No MCP execute tool. |
| Daily hard stops | 2,000 general units, 20 searches, 5 uploads |
| Dependencies | PyYAML and `uv` added; secret scanner written in-house |

## Scheduled writes with pre-approval (P2)

Built in P2.

- **Publishing a video at a time** uses YouTube's `publishAt`. The laptop can be off.
- **Any other write at a time:** `yt-hands approve <plan_id> --at <time>` shows the diff and takes a
  typed confirmation. `yt-hands run-due`, started by Task Scheduler or cron, executes it.
- An approval covers one exact plan, once. It is signed with a key in the keyring, so editing the
  stored file voids it. There are no standing or blanket approvals.
- At run time every check applies again: channel, stale state, batch cap, quota.
- If the time window is missed (default 60 minutes), or a check or call fails, the write is not
  retried. It is logged and must be approved again.
- These writes need the laptop awake and the user signed in. `scheduled list` and
  `scheduled cancel` manage the queue.

## Layout

```
pyproject.toml, uv.lock          pinned dependencies
profiles.example.yaml            name -> channel ID, token location
.githooks/pre-commit             runs the secret scan
scripts/secret_scan.py
src/yt_hands/
  config.py                      profiles, limits
  __main__.py                    `python -m yt_hands`
  errors.py
  auth.py                        OAuth flows, keyring, channel-ID match
  google_api.py                  the only network layer: host and method allowlist, quota charge
  quota.py                       per-bucket daily ledger, hard stop
  untrusted.py                   labels YouTube-sourced text
  session.py                     read-only connection for a profile
  reads.py                       channel, videos, stats, search
  analytics.py
  plans.py                       plan store, expiry, stale-state check
  execute.py                     checks, then applies a confirmed plan
  undo.py                        plans the reverse of an executed plan
  audit.py                       append-only JSONL
  schedule.py                    signed approvals, run-due
  writes/videos.py               metadata, privacy, soft delete, undo
  writes/playlists.py
  writes/channel.py
  writes/media.py                upload and thumbnail
  cli.py                         argparse front-end
  mcp_server.py                  stdio front-end
tests/                           mocked API only
docs/SETUP_GOOGLE.md             console steps
```

## Design rules

- Read and write tokens are separate keyring entries. Only the refresh token and minimal metadata
  are stored, to stay within the Windows credential size limit (to be confirmed in P0).
- A plan is single-use and expires. Execute re-reads the resource and refuses if it differs from the
  plan's "before" state.
- Execute checks channel ID, ownership of the target, batch cap and quota budget.
- The network layer rejects every non-Google host and every DELETE except `playlistItems`. A test
  enforces it.
- Uploads always send `privacyStatus=private`. Going public is its own plan.
- Undo creates a new plan, so it needs confirmation too. It warns if restoring would publish at once.
- Few, compact MCP tools with trimmed output, to keep context lean.
- Runtime data (plans, quota ledger, audit log) lives in the user data folder, outside the repo.

## Phases

Each ends with passing tests and a "how to try it" note.

| Phase | Delivers | Try it |
|---|---|---|
| P0 | Scaffold, lockfile, secret-scan hook, profiles, login, Google Cloud guide | Log in read-only; confirm the channel ID matches |
| P1 | Read tools in CLI and MCP; quota ledger; untrusted labels | List videos, including a private one; run analytics |
| P2 | enable-write, plan/execute, audit, undo, soft delete, playlists, channel settings, scheduled approvals | You run the first real write on a private test video |
| P3 | Resumable private upload, thumbnail, `publishAt` | Upload a short test clip, schedule it, cancel the schedule |
| P4 | README: threat model, `claude mcp add`, revoke-access steps | Follow the README from a clean clone |

## Dashboard

Approved 2026-12-01: a Streamlit front-end under `src/yt_hands/ui/`, without any chat or AI feature.
Writes are enabled from the Actions page; uploads take a pasted file location. All phases were built
together. It reuses the core for every read and write; the core gained a per-video analytics report,
playlist contents, video categories, monetization progress and a shared "plan is ready" check.
