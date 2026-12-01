# Plan (awaiting approval)

## Layout

```
pyproject.toml, uv.lock          pinned dependencies
profiles.example.yaml            name -> channel ID, token location
.githooks/pre-commit             runs the secret scan
scripts/secret_scan.py
src/yt_hands/
  config.py                      profiles, limits
  auth.py                        OAuth flows, keyring, channel-ID match
  google_api.py                  the only network layer: host and method allowlist, quota charge
  quota.py                       per-bucket daily ledger, hard stop
  untrusted.py                   labels YouTube-sourced text
  reads.py                       channel, videos, stats, search
  analytics.py
  plans.py                       plan store, expiry, stale-state check
  audit.py                       append-only JSONL
  writes/videos.py               metadata, privacy, soft delete, undo
  writes/playlists.py
  writes/channel.py
  writes/upload.py               upload, thumbnail, schedule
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
- The network layer rejects every DELETE (see question 2) and every non-Google host. A test enforces it.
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
| P2 | enable-write, plan/execute, audit, undo, soft delete, playlists, channel settings | You run the first real write on a private test video |
| P3 | Resumable private upload, thumbnail, `publishAt` | Upload a short test clip, schedule it, cancel the schedule |
| P4 | README: threat model, `claude mcp add`, revoke-access steps | Follow the README from a clean clone |
