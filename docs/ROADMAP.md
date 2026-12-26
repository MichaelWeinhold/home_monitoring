# Roadmap

Two tracks run in this repo. They are independent — neither blocks the other.

**Agent track (below).** The daily briefing agent. P0 is done, the MVP (#780) is next,
and P1–P6 are `future`. It holds read-only credentials to the personal mailboxes until P4.

**Platform track.** Managing the services on the Pi, and the UI that fronts it. It
is not phased here: each piece starts as a research issue, gets code only once its
ADR is accepted, and is tracked by the follow-up issues that ADR opens. Built so far:

- the service bus — ADR 0002
- the platform notifier — #21
- the platform UI, SvelteKit on loopback behind a tunnel — ADR 0005, ADR 41, #8
- the service registry and audited start, stop and restart — ADR 0010, #7
- scheduled sleep and wake — ADR 0008
- the journal archive at shutdown — ADR 0011
- the host's security posture — ADR 0012

What is open is on the issue tracker, not here.

Ordered so that every phase ends with something running on the Pi that you can
judge. Each phase is one branch, one PR, per
`.claude/skills/feature-lifecycle/SKILL.md`.

The ordering has one deliberate property: **the agent gets read-only credentials to the
personal mailboxes until P4.** By the time it can write to one, you have already watched
its triage judgement for a couple of weeks and know whether to trust it.

The giveaway mailbox is read-write from the MVP on: the run moves its mail (ADR 0039, D4)
with a `Mail.ReadWrite` token (D5). It holds giveaway mail only, so a wrong move there
costs a giveaway, not a relationship.

## P0 — Skeleton

**Done** — #4. Nothing intelligent, everything wired.

- `pyproject.toml`, uv lock, ruff + mypy + pytest, GitHub Actions CI
- Package layout, all `ports/` protocols defined, `NullKnowledgeStore`
- Config loader (`config.toml` + `.env`), Pydantic-validated, fails loudly
- SQLite schema and migrations
- Every port but `Conversation` and `WeatherProvider`, `NullKnowledgeStore` and the schema
  deleted again while the MVP is all that runs (#965); git keeps them
- systemd unit + `install.sh` with `__ROOT__` substitution
- Telegram bot: responds to `/ping` from your chat ID only

**Done when:** `systemctl status briefing-agent` is green and `/ping` answers.

## MVP — Weather and the giveaway triage

**Next** — #780. One short briefing in Telegram each morning, with no LLM router.

- The day's weather
- The giveaway triage through `claude -p` (ADR 0039), with its report
- A failed part reported as failed, and the other part still run

**Done when:** each morning one Telegram message gives the weather and the giveaway run.
The add-on may be set inactive soon after; it counts as built either way.

## P1 — Read-only briefing

`future`.

The daily message, no writes anywhere.

- `OpenMeteoProvider`: morning temp, day min/max, rain probability
- `GoogleCalendarSource`
- `GmailSource` with `historyId` incremental sync
- Rules-based triage (allow/blocklists, `List-Unsubscribe`)
- `LLMProvider` + router + budget counters; Anthropic and self-hosted adapters
- LLM triage scoring
- Compose and deliver the 06:45 Telegram briefing

**Done when:** you get a useful morning message. Scopes so far are read-only.
Run it for a week and tune `[briefing.triage]` before moving on.

## P2 — Tasks

`future`.

- Extraction stage: signal → task candidate, structured output
- `SqliteTaskStore`, reconciliation against existing tasks
- Deadlines and top-N tasks in the briefing
- `/tasks`, `/why`, `/snooze`, done buttons

**Done when:** the briefing shows real deadlines and you manage tasks from Telegram.

## P3 — Outlook and waiting-on

`future`.

- Azure app registration, device-code flow, `GraphMailSource`
- Cross-account thread dedup
- Waiting-on tracker: sent threads with no reply after `nudge_after_days`
- Waiting-on section in the briefing

**Done when:** both mailboxes feed one briefing and it catches dropped balls.

## P4 — Drafts

`future`.

The first phase with write access.

- `styles/` cards, per-domain style selection
- Drafting stage, thread-derived recipients
- `GmailWriter` / `GraphMailWriter` — drafts into your mailbox
- Telegram review: Edit / Send / Discard
- The full send gate from SECURITY.md

**Open question:** whether the send gate's three `[briefing.drafts.sending]` switches stay
config, or become code that only a reviewed PR can change (#581, Stage 2).

**Done when:** you review a draft in Telegram, tap Send, and it goes.

## P5 — Hardening

`future`.

- The rest of the systemd sandboxing directives. The base set is on every unit
  already (#158); `docs/SECURITY.md`, *systemd sandboxing*, has what P5 adds
- Whether to encrypt refresh tokens at rest, an open question (`docs/SECURITY.md`,
  *Secrets*)
- `audit_log` and `/audit` — the platform's own audit exists (`home_platform.audit`),
  and the agent's moves into it
- Degraded-mode paths: LLM down, provider budget exhausted, mail API 5xx
- Prompt-injection regression tests — a corpus of hostile emails asserting that
  no recipient escapes the thread and no send happens without a tap

**Done when:** the injection suite is green and you would leave it unattended.

## P6+ — Deferred, ports already in place

`future`.

- **Server monitoring in the briefing.** The platform already watches itself: every
  service announces `SystemStatus` on `home/system/{service}/status`,
  `platform-notifier` sends alerts, and the UI's Monitoring page reads the host. What
  is left is a `service_status` source subscribing to `ALL_SERVICE_STATUS`, so those
  alerts join the briefing. Optional `IssueSink`
  to open GitHub issues.
- **Knowledge.** `sqlite-vec` behind `KnowledgeStore`, wired into drafting.
- **Redaction.** Local scrubber in the router before cloud calls.

Neither of the first two requires touching the pipeline — that is the point of the
`SignalSource` and `KnowledgeStore` ports in the design (`docs/ARCHITECTURE.md`, *Ports*).

## Rough effort

P0 and P1 are the bulk of the scaffolding but conceptually simple. P4 is the phase
that deserves care — it is where correctness stops being cosmetic. P5's injection
test suite is not optional given P4 grants send capability.
