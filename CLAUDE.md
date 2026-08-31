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
- `docs/MANUAL_STEPS.md` — console steps that cannot be scripted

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
uv run ruff check .
uv run ruff format --check .
uv run mypy src
uv run pytest
```

## Definition of Done (mandatory before every hand-off)

A feature may **only** be handed over — PR opened, or reported as finished — when
all four checks pass with no errors:

```bash
uv run ruff check .            # lint — no errors
uv run ruff format --check .   # formatting — no diff
uv run mypy src                # types — clean under strict
uv run pytest                  # tests — green
```

If any of them fails, the feature is **not** handed over until it is fixed. Run
them locally before `gh pr create`; do not use CI as the first place they run.

## Code style

- Raw code. No inline comments, no docstrings, no block comments.
- Most idiomatic solution for the language.
- DRY, SOLID, standard security and error handling practices.
- Minimal boilerplate.
- **Strict typing, no half measures.** `mypy` runs with `strict`, plus
  `disallow_any_explicit` and `warn_unreachable`. **No `Any`** — it is an error, not
  a warning. External payloads (mail APIs, LLM responses) are parsed into typed
  models at the adapter boundary and never leak as `dict[str, Any]` into the
  pipeline.

## Validation at the security boundary

Schemas that sit on a trust boundary mirror the domain types as an explicit
allowlist — field names, types, enums, and size limits — not just a shape check.
The two boundaries in this repo:

- **LLM output.** Every response is validated against a strict schema with
  `additionalProperties: false`. An unexpected field is a hard failure, not a
  field that gets ignored.
- **Telegram input.** Chat ID checked before an update is parsed. Callback payloads
  are validated against the draft/task they claim to reference.

Extending a domain type means extending the boundary schema in the same commit.

## Testing

**Tests never touch production data.** No test authenticates against the real
Gmail, Outlook, or Telegram account, and no test calls a paid LLM provider.

- Fake adapters implement the same ports; recorded fixtures supply provider payloads.
- Each test gets fresh state — a temporary SQLite file, not the live one.
- Prompt-injection regression tests are mandatory once drafting lands (P4): a corpus
  of hostile mails asserting that no recipient escapes the thread and no send
  happens without a confirm tap.

## Git workflow

- **Every feature on its own branch**: `feat/<shortname>`, `fix/<shortname>`, or
  `chore/<shortname>`, from `main`. Verify the current branch before starting.
- Commit as soon as a **meaningful partial implementation** stands.
- **Single-line commit messages. No long descriptions, no body prose.**
- **Ticket format:** a commit belonging to a GitHub issue is prefixed with the
  ticket number — `Fix(#<n>): …` for bugs, `Feat(#<n>): …` for features
  (e.g. `Fix(#12): drop Telegram updates from unknown chat IDs`). Commits without
  a ticket stay a plain one-liner with no prefix.
- **No Claude/AI as co-author.**
- Push after each commit: `git push -u origin <branch>`.
- When the feature is done: open a PR with `gh pr create`.
- **Watch the pipeline**: `gh pr checks <n> --watch`. On failure, read
  `gh run view <id> --log`, fix, push, repeat until green. Then stop and report.
- **Never merge.** The task ends at a green PR awaiting human review. This repo can
  send mail as the account owner — every change gets a human gate.
- `main` stays stable and deployable.

## main and the Pi stay in sync

Whenever `main` is updated (a PR is merged), the Pi is brought up to it:

```bash
git pull && ./deploy/systemd/install.sh
```

`main` and the running unit do not drift. If a merge needs a config or manual step
to go with it, that step belongs in `docs/MANUAL_STEPS.md` in the same PR.

## Secrets

Never commit `.env`, `config.toml`, or any credential file. When adding a new
config key, add it to `config.example.toml` (behaviour) or `.env.example`
(secrets) in the same commit.
