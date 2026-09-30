# AGENTS.md

Rules for any coding agent working in this repository. Claude Code reads this
through the `@AGENTS.md` import in `CLAUDE.md`; every other agent reads it
directly.

**Every line here is an instruction.** The reasoning behind the instructions is
in `README.md` and `docs/adr/`, deliberately: a rule and the argument for it do
not share a sentence, so neither can be mistaken for the other.

## What this is

`home_monitoring` is a self-hosted platform for running and watching everything
on a Raspberry Pi. Two kinds of thing live on it, and adding a third must be
easy:

- **Agents** do work on the user's behalf. The daily briefing agent is the first
  and the only one with code today: Gmail and Outlook in, triage, tasks, drafted
  replies, one morning Telegram briefing. Approval and control happen in
  Telegram.
- **Services** are the units running on the Pi — which should exist, whether
  they are up, their logs, starting and stopping them. Under research in #7; the
  UI that fronts it in #8.

- **Put platform code beside the agent, never inside it.** The agent is one
  component, not the product.
- **Write Python, in this repository.** One repo, one language.
- **Depend on nothing outside this repository.** There is no space on the Pi for
  `RasperyPi`, so no service from it is running and no design may assume one is.
  If the platform needs a capability, build it here.
- **Read `RasperyPi` and `home-utils` as reference only** — never import, call,
  subscribe to, or leave one running. Its Go `telegram/` service is a good model
  for an outbound-only notifier (#21); `home-utils` is where the
  `home/system/{service}/*` layout comes from.
- **Define every MQTT topic and its pydantic payload model together in
  `src/home_platform/bus/contracts.py`.** A topic that is not in that module is
  not on the bus. Never build a topic string anywhere else.
  → `.claude/rules/bus-contracts.md`, `docs/adr/0002-service-bus.md`, #23.

## Read before changing anything

| File | What it covers |
|---|---|
| `docs/ARCHITECTURE.md` | ports, pipeline stages, storage, deployment |
| `docs/SECURITY.md` | prompt injection defences and the send gate |
| `docs/ROADMAP.md` | phase order and what each one delivers |
| `docs/MANUAL_STEPS.md` | console steps that cannot be scripted |
| `docs/adr/` | accepted decisions, what was rejected, and what would reopen it |

**Start a research issue's implementation only after its ADR is accepted.**

## Architecture rules

Violating one of these usually means the change is in the wrong place. The
numbers are stable: cite them, and keep them consecutive when one is added.

1. **Import ports, never adapters, from the pipeline.** A stage that names a
   provider is wrong.
2. **Never give the LLM a tool.** Every call returns schema-validated JSON, and
   Python performs the action.
3. **Compute recipients from the thread.** No model emits one. The drafting
   schema has no recipient field.
4. **Add no inbound listener.** Telegram is long-polling, outbound only. An MQTT
   subscriber does not count — it dials the broker and opens no port.
5. **Take every environment difference from the profile, never from a literal
   path.** `home_platform.profile` is the only module that reads
   `HOME_PLATFORM_PROFILE`; `layout(profile)` is where state and log directories
   come from. Never write a POSIX path into code or config — it is a bug on
   Windows and macOS, not a detail. Never put state under `/var/log`, which is
   Log2Ram-backed and volatile. Use `platform.system()`, never `sys.platform`.
6. **Add a new `SignalSource` for a new input type.** Never special-case a
   source inside the pipeline.
7. **Make a new kind of thing on the platform additive.** Agents and services
   are peers: neither imports the other, and anything shared moves into a common
   module. Needing to edit the first two to add a third means the shape is
   wrong.
8. **Put anything only the Pi can do behind a `Capability`.** Hardware reads and
   `systemctl` go through `home_platform.capabilities`, and a caller does
   `require(...)`. Never return a plausible default when the capability is
   absent — a temperature of `0.0` is indistinguishable from a reading, and
   something downstream will act on it. Telegram and MQTT are **not**
   capabilities: a development run uses the real bot and a real broker.

## Tooling

Python 3.12 and `uv` — never pip or poetry. `ruff` for lint and format, `mypy`
strict, `pytest`. Structured logging through `structlog`, JSON output.

```bash
uv sync
uv run ruff check .
uv run ruff format --check .
uv run mypy src
uv run pytest
```

## How work happens here

Three procedures live as skills under `.claude/skills/`. Claude Code loads a
skill's body when it is invoked; another agent opens the file. **Read the
procedure before doing the thing — never reconstruct it from memory.**

| Procedure | Read it |
|---|---|
| `.claude/skills/feature-lifecycle/SKILL.md` | before starting any feature, fix or chore; before every commit; before reporting anything finished |
| `.claude/skills/grooming-an-issue/SKILL.md` | when an issue number or a description is handed over, before a branch is cut |
| `.claude/skills/promoting-to-production/SKILL.md` | when a change is ready to go live on the Pi |

A procedure that is not read is a rule that did not run, so nothing below
depends on one being read. These hold either way, because they are mechanisms:

- The branch ruleset blocks a merge until `checks / check` and
  `checks / secrets` are green on an up-to-date branch, and permits no direct
  push, force push or deletion on `main` or `production`.
- `main` takes **squash or rebase** merges only; `production` takes a **merge
  commit** only.
- `.claude/hooks/git_commit_guard.py` refuses a commit on `main` or
  `production`, a message with a body, a malformed prefix, and any AI author,
  co-author or session trailer.

**Run the four checks above locally before every push.** CI is where a green
result is confirmed, never where it is discovered. **Never merge a PR whose
pipeline has not finished, and never bypass the ruleset.** There is no human
review gate here: green means merge, not green means fix it.

So the ruleset and the four checks guard `main`, and the **runtime** send gate
guards the mailbox — `require_confirm_tap`, recipients computed from the thread,
no send without a tap in Telegram. A merge gate delays code; it never stopped a
send. **Weakening the send gate is the one change worth stopping to think
about.** → `docs/SECURITY.md`.

## Code style

- **Write raw code.** No inline comments, no docstrings, no block comments.
- **Use the most idiomatic solution for the language.**
- **Keep it DRY and SOLID**, with standard security and error handling.
- **Write minimal boilerplate.**
- **Type strictly, with no half measures.** `mypy` runs `strict` and
  `warn_unreachable`.
- **Never write `Any` in our own code** — ruff's `ANN401` makes it an error.
  `disallow_any_explicit` stays off because pydantic's base class contains
  `Any`, so it flags every `class X(BaseModel)` and says nothing about our code.
- **Take external payloads in as `object`** — mail APIs, Telegram, LLM responses
  — and narrow with `isinstance`, or parse into a pydantic model at the adapter
  boundary. Nothing untyped reaches the pipeline.

## Validation at the security boundary

**Make every schema on a trust boundary an explicit allowlist** — field names,
types, enums, size limits — never a shape check. Validate LLM output against a
strict schema with `additionalProperties: false` and **fail hard on an
unexpected field**. **Check the Telegram chat ID before parsing an update.**
**Extend a domain type and its boundary schema in the same commit.**

This rule is not path-scoped, on purpose: a security rule must not depend on a
glob matching. → `.claude/rules/security-boundary.md`, `docs/SECURITY.md`.

## Testing

**Never let a test touch production data.** No test authenticates against the
real Gmail, Outlook or Telegram account, and none calls a paid LLM provider.

Not path-scoped either: a new test file can be written before any existing one
is read. → `.claude/rules/testing.md`.

## Secrets

`.env`, `config.toml` and the credential files are in `.gitignore`, and the
`checks / secrets` job fails the build if one is ever tracked. That rule is a
mechanism, so it is not repeated here as a sentence to remember.

**Add a new config key to `config.example.toml` (behaviour) or `.env.example`
(secrets) in the same commit.** That one is not mechanical.
