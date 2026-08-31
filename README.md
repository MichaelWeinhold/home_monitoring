# daily-briefing-agent

A two-way personal briefing agent running on a Raspberry Pi.

Every morning it reads your Gmail and Outlook inboxes, triages what matters, turns
actionable mail into tasks, drafts replies in your own writing style, and sends you
one Telegram briefing containing the weather, your calendar, your deadlines, and
anything you're still waiting on. You reply in Telegram to approve, edit, send,
snooze, or ask for more.

## Status

**Planning.** No runtime code yet. The design is in `docs/`:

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
weather, and — later — Raspberry Pi health alerts all normalise to one type behind
one `SignalSource` port. Adding server monitoring to the briefing is a new adapter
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
connection is outbound. The Pi exposes no new attack surface.

## Relationship to the RasperyPi monorepo

Sibling repo, no hard dependency. The existing Go `telegram/` service stays an
outbound MQTT→Telegram alert hub for the rest of the Pi; this agent runs its own
bot token for the conversational briefing thread. It can additionally publish
plain notifications to the MQTT `telegram-out` topic — see `Notifier` in
`docs/ARCHITECTURE.md`.

## Prerequisites

- Raspberry Pi 4/5, 64-bit Raspberry Pi OS
- Python 3.12 + [uv](https://docs.astral.sh/uv/)
- A Telegram bot token and your chat ID
- Google Cloud project (Gmail + Calendar APIs) and an Azure app registration (Microsoft Graph)

## Setup

Not yet implemented. Once P0 lands:

```bash
cp .env.example .env          # fill in secrets, then chmod 600
cp config.example.toml config.toml
uv sync
./deploy/systemd/install.sh
```
