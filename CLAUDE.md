# CLAUDE.md

Guidance for Claude Code when working in this repository.

## Project overview

A two-way daily briefing agent for a Raspberry Pi. Reads Gmail and Outlook, triages
mail, creates tasks, drafts replies, and delivers a morning Telegram briefing with
weather, calendar, deadlines, and waiting-on items. Approval and control happen in
Telegram.

Sibling to the `RasperyPi` monorepo but independent. It runs its own Telegram bot
token; the Go `telegram/` service there stays the outbound MQTT alert hub.

## Read before changing anything

- `docs/ARCHITECTURE.md` — ports, pipeline stages, storage, deployment
- `docs/SECURITY.md` — prompt injection defences and the send gate
- `docs/ROADMAP.md` — phase order and what each one delivers

## Architecture rules

These are load-bearing. Violating one usually means the change is in the wrong place.

1. **The pipeline imports ports, never adapters.** If a stage names a provider, it
   is wrong.
2. **The LLM never gets a tool.** Every call returns schema-validated JSON. Actions
   are performed by Python.
3. **Recipients are computed from the thread**, never emitted by a model. The
   drafting schema has no recipient field.
4. **No new inbound listeners.** Telegram is long-polling. Outbound only.
5. **State lives in `/var/lib/briefing-agent/`, logs in `/var/log/briefing-agent/`.**
   `/var/log` is Log2Ram-backed and volatile — never put state there.
6. **New input type → new `SignalSource`.** Do not special-case a source inside the
   pipeline.

## Tooling

Python 3.12, `uv` (not pip or poetry). `ruff` for lint and format, `mypy` strict,
`pytest`. Structured logging via `structlog`, JSON output.

```bash
uv sync
uv run pytest
uv run ruff check .
uv run mypy src
```

## Code style

- Raw code. No inline comments, no docstrings, no block comments.
- Most idiomatic solution for the language.
- DRY, SOLID, standard security and error handling practices.
- Minimal boilerplate.

## Git workflow

1. **Branch first.** `feat/…`, `fix/…`, `chore/…` from `main`. Verify the current
   branch before starting.
2. **Atomic commits**, Conventional Commits style. Raw messages only.
3. **Push after each commit**: `git push -u origin <branch>`.
4. **PR via `gh pr create`** after the final push.
5. **Watch the pipeline**: `gh pr checks <n> --watch`. On failure, read
   `gh run view <id> --log`, fix, push, repeat until green. Then stop and report.
6. **Never merge.** The task ends at a green PR awaiting human review.

## Secrets

Never commit `.env`, `config.toml`, or any credential file. When adding a new
config key, add it to `config.example.toml` (behaviour) or `.env.example`
(secrets) in the same commit.
