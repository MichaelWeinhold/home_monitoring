# home_monitoring

A self-hosted platform for running and watching everything on my Raspberry Pi.

Two kinds of things live on it today:

- **Agents** — long-running assistants that do work on my behalf. The first is the
  daily briefing agent: it reads Gmail and Outlook, triages what matters, turns
  actionable mail into tasks, drafts replies in my own writing style, and sends one
  Telegram briefing with the weather, calendar, deadlines, and anything I am still
  waiting on.
- **Services** — everything else running on the Pi. Which ones are supposed to
  exist, whether they are up, their logs correlated into one stream, and starting
  and stopping them.

Adding a third kind of thing must not require redesigning the first two. That
constraint is why everything external sits behind a port, and why every input to
the briefing normalises to one `Signal` type.

## Status

| Area | State |
|---|---|
| Briefing agent | **P0 — skeleton.** Config, storage, ports, systemd unit, Telegram bot answering `/ping`. Mail, weather, tasks and drafts land in P1–P4. |
| Service management | **Research.** See [#7](https://github.com/MichaelWeinhold/home_monitoring/issues/7) — registry, health, log aggregation, start/stop. |
| Platform UI | **Research.** See [#8](https://github.com/MichaelWeinhold/home_monitoring/issues/8) — frontend stack for a Pi 5. |

The design is in `docs/`:

| Document | What it covers |
|---|---|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Ports & adapters, the daily pipeline, storage, deployment |
| [docs/ROADMAP.md](docs/ROADMAP.md) | Phased build order, P0 through P6 |
| [docs/SECURITY.md](docs/SECURITY.md) | Threat model — prompt injection, secrets, OAuth scopes, systemd hardening |
| [docs/TASK_MODEL.md](docs/TASK_MODEL.md) | Placeholder for your task organisation system |
| [docs/MANUAL_STEPS.md](docs/MANUAL_STEPS.md) | Console steps that cannot be scripted — Google, Azure, Telegram, host |

## Design commitments

These are the decisions the rest of the system is built around.

**Everything that can feed the briefing is a `Signal`.** Email, calendar events,
weather, and — once #7 lands — service health all normalise to one type behind one
`SignalSource` port. Service monitoring reaching the briefing is a new adapter
class plus a config entry, not a redesign.

**The LLM is swappable and never holds a tool.** A provider-agnostic `LLMProvider`
port fronts Anthropic, Gemini, and a local Ollama model. A router picks per task
class, tracks daily usage, and falls through to the next provider on quota
exhaustion or error. The model only ever returns structured JSON; the code decides
what to do with it.

**The agent can never send mail on its own.** Drafts land in your mailbox. Sending
requires you to tap a button in Telegram, and the recipient set is locked to the
original thread participants.

**Nothing listens on a port.** Telegram runs on long-polling; every other
connection is outbound. When the platform UI arrives it will change this — that is
exactly why #8 has to decide how it is served and reached.

## Relationship to the other repos

**`RasperyPi`** — sibling monorepo holding the services that already run on the Pi.
No hard dependency. Its Go `telegram/` service stays the outbound MQTT→Telegram
alert hub; this repo's agent runs its own bot token for the conversational thread.

**`home-utils`** — the shared contract. Protobuf schemas and MQTT topic builders
for Go and Python. It already defines `SystemStatus` and `SystemLog` on
`home/system/{service}/status|log`, which is why #7 starts by asking what still
needs inventing rather than designing a protocol from scratch.

## Prerequisites

- Raspberry Pi 4/5, 64-bit Raspberry Pi OS
- Python 3.12 + [uv](https://docs.astral.sh/uv/)
- A Telegram bot token and your chat ID
- Google Cloud project (Gmail + Calendar APIs) and an Azure app registration (Microsoft Graph)

## Setup

```bash
cp .env.example .env          # fill in secrets, then chmod 600 .env
cp config.example.toml config.toml
uv sync
uv run briefing-agent check-config     # validates both files, exits 2 on a problem
./deploy/systemd/install.sh            # installs and starts the systemd unit
```

`check-config` is the fast way to find a typo before systemd does. `install.sh`
runs it too, and refuses to install a unit whose configuration is rejected.

## Development

```bash
uv run ruff check .
uv run ruff format --check .
uv run mypy src
uv run pytest
```

All four must pass before a PR — see `CLAUDE.md`.
