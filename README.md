# Tube Maestro

Tube Maestro is a digital employee for managing a YouTube channel.

Its toolkit, **yt-hands**, is a small, safe, personal set of YouTube tools that Claude can call
through a local stdio MCP server or a CLI. It is hands only: no strategy, memory or
"intelligence" layers.

## Status

**P3 done:** read tools, two-step writes with audit log, undo and soft delete, playlists, channel
settings, scheduled pre-approvals, private upload, scheduled publishing and thumbnails. The threat
model and final setup notes (P4) are still to come.

## Start

Follow the [Google Cloud and OAuth setup](docs/SETUP_GOOGLE.md), then [try it](docs/USAGE.md).

Run the tests with `.venv\Scripts\python.exe -m pytest`.

## Documents

- [Project brief](docs/BRIEF.md)
- [API research](docs/RESEARCH.md)
- [Plan](docs/PLAN.md)
