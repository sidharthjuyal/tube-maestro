# Tube Maestro

Tube Maestro is a digital employee for managing a YouTube channel.

Its toolkit, **yt-hands**, is a small, safe, personal set of YouTube tools that Claude can call
through a local stdio MCP server or a CLI. It is hands only: no strategy, memory or
"intelligence" layers.

## Status

**P0 done:** scaffold, read-only login, channel check, secret-scan hook. There are no read tools,
write tools or MCP server yet.

## Start

Follow the [Google Cloud and OAuth setup](docs/SETUP_GOOGLE.md).

Run the tests with `.venv\Scripts\python.exe -m pytest`.

## Documents

- [Project brief](docs/BRIEF.md)
- [API research](docs/RESEARCH.md)
- [Plan](docs/PLAN.md)
