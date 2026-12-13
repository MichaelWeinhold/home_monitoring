# AGENTS.md

Rules for any coding agent working in this repository. Every line is an
instruction; the reasoning is in `README.md` and `docs/adr/`.

## Where a new rule goes

Classify it before writing it. Nothing is stated in full in two places; the
second place gets a pointer. How it is worded → `.claude/rules/instruction-files.md`.

| It is… | It goes in |
|---|---|
| an invariant, a command, or anything that constrains a change | this file |
| rationale, narrative, or anything explaining *why* | `README.md`, or one beside the tracked `deploy/` file it explains |
| a decision, what was rejected, and what would reopen it | `docs/adr/` |
| a multi-step procedure | `.claude/skills/<name>/SKILL.md` |
| true only inside one directory | `.claude/rules/<name>.md`, with `paths:` |
| something that must hold whatever an agent decides | `.claude/settings.json` or `.claude/hooks/` |

A security invariant stays in this file **unscoped**, even when a directory
would fit — it must not depend on a glob matching.

`.claude/settings.json` is the **only** settings file. A second one a client
writes for itself is folded in or deleted, never left as a truth nobody sees.
→ `CLAUDE.md`, *What Claude Code loads on its own*.

## What this is

A self-hosted platform on a Raspberry Pi carrying **agents** (the daily briefing
agent is the first and only one with code) and **services** (the units on the
Pi, decided in ADR 0010, with the UI in ADR 0005). → README, the opening section.

- **Put platform code beside the agent, never inside it.** The agent is one
  component, not the product.
- **Write the platform and every service built here in Python, in this repository.**
  One repo, one language. → README, *One repository, many services*.
- **Add a package only when it is worth it.** The PR that adds one answers ADR 0031,
  D1's six questions in a `## Dependency: <name>` section per package; a version bump
  needs none.
- **Run another repository's service on the Pi only at a commit pinned here**, under
  every condition of ADR 0031, D3. Everything on the Pi is derivable from the tip of
  `production` plus `docs/MANUAL_STEPS.md` and the files it indexes.
- **`RasperyPi` and `home-utils` are deprecated — do not read them.** What was
  worth taking was taken and is recorded here; never import, call, subscribe to,
  run, or re-clone one.
  → README, *Relationship to the other repos*; ADR 0004, D2.
- **Define every MQTT topic and its pydantic payload model together in
  `src/home_platform/bus/contracts.py`.** A topic that is not in that module is
  not on the bus. Never build a topic string anywhere else.
  → `.claude/rules/bus-contracts.md`, `docs/adr/0002-service-bus.md`, #23.
- **Publish an event on the bus; send a request over the callee's Unix socket.**
  A request has one receiver and a caller that needs the answer.
  → `docs/adr/0033-requests-over-unix-sockets.md`.

## Read before changing anything

**Read `docs/ARCHITECTURE.md`, `docs/SECURITY.md`, `docs/ROADMAP.md`, and
`docs/MANUAL_STEPS.md` and the files it indexes, before changing anything they
describe.** `README.md` says what each one covers.

**Read `docs/adr/` for any decision you are about to revisit.** It records what
was rejected and the condition that would reopen it.

**Start a research issue's implementation only after its ADR is accepted.**

## Architecture rules

The numbers are stable: cite them, and keep them consecutive when one is added.

1. **Import ports, never adapters, from the pipeline.** A stage that names a
   provider is wrong.
2. **Never give the LLM a tool.** Every call returns schema-validated JSON, and
   Python performs the action.
3. **Compute recipients from the thread.** No model emits one. The drafting
   schema has no recipient field.
4. **Listen on no network socket beyond the platform UI**, which binds loopback
   and is reached through a tunnel. **Take a request only on a Unix socket** that
   the unit's `.socket` holds under `/run/home-platform/`. Telegram is
   long-polling, outbound only; an MQTT subscriber dials the broker and opens no
   port.
   → README, *Design commitments*, for 2, 3 and 4; ADR 0005, D6, for the UI;
   ADR 0033 for the sockets.
5. **Take every environment difference from the profile, never from a literal
   path.** `home_platform.profile` is the only module that reads
   `HOME_PLATFORM_PROFILE`; `layout(profile)` is where the state and journal
   archive directories come from. Never write a state or config path outside
   `home_platform.profile`. Read an OS interface path — `/proc`, `/sys`, `/run`,
   `/var/lib/systemd` — only behind a `Capability`. Never put state under `/var/log`.
   Use `platform.system()`, never `sys.platform`.
   → README, *Profiles* and *Development*.
6. **Add a new `SignalSource` for a new input type.** Never special-case a
   source inside the pipeline.
7. **Make a new kind of thing on the platform additive.** Agents and services
   are peers: neither imports the other, and anything shared moves into a common
   module. Needing to edit the first two to add a third means the shape is
   wrong.
8. **Put anything only the Pi can do behind a `Capability`.** Hardware reads and
   `systemctl` go through `home_platform.capabilities`, and a caller does
   `require(...)`, which passes only when the profile allows the capability and a
   probe finds it on the host. **Never return a plausible default when the
   capability is absent** — raise. Telegram and MQTT are **not** capabilities: a
   development run uses the real bot and a real broker. → README, *Capabilities*.

## Tooling

Python 3.12 and `uv` — never pip or poetry. `ruff` for lint and format, `mypy`
strict, `pytest`. Structured logging through `structlog`, JSON output.

```bash
uv sync
uv run ruff check .
uv run ruff format --check .
uv run mypy src tests scripts .claude/hooks
uv run pytest
uv run python scripts/check_instructions.py
```

## How work happens here

**Read the procedure before doing the thing — never reconstruct it from memory.**

| Procedure | Read it |
|---|---|
| `.claude/skills/feature-lifecycle/SKILL.md` | before starting any feature, fix or chore; before every commit; before reporting anything finished |
| `.claude/skills/picking-the-next-issue/SKILL.md` | when told to pick the next issue, before choosing one |
| `.claude/skills/grooming-an-issue/SKILL.md` | when an issue number or a description is handed over, before a branch is cut |
| `.claude/skills/promoting-to-production/SKILL.md` | when a change is ready to go live on the Pi |
| `.claude/skills/using-the-raspberry-pi/SKILL.md` | when anything on the Pi is to be looked at or changed, before the first command |
| `.claude/skills/upgrading-the-pi/SKILL.md` | when the Pi's monthly attended upgrade is due, before the first `apt` command |

These are mechanisms, and hold whether or not a procedure is read:

- The branch ruleset blocks a merge until `checks / check`,
  `checks / secrets`, `checks / sudoers`, `closing-references` and `dependencies`
  are green on an up-to-date branch, and permits no direct push, force push or deletion on
  `main` or `production`.
- `main` takes **squash or rebase** merges only; `production` takes a **merge
  commit** only.
- `.claude/hooks/git_commit_guard.py` refuses a commit on `main`, `production`,
  a branch named none of `feat/`, `fix/` and `chore/`, or a branch this session
  did not switch to; a message with a body; a malformed prefix; and any AI
  author, co-author or session trailer.

**Work in a tree no other session is holding.** Another session already in this
checkout means a `git worktree` instead. → ADR 0006, D1.

**Run the five checks above locally before every push**; CI confirms a green
result, never discovers it. **Never merge a PR whose
pipeline has not finished, and never bypass the ruleset.** There is no human
review gate here: green means merge, not green means fix it.

The **runtime** send gate guards the mailbox — `require_confirm_tap`,
recipients computed from the thread, no send without a tap in Telegram.
**Weakening it is the one change worth stopping to think about.**
→ `docs/SECURITY.md`, *The send gate*.

## Code style

- **Write raw code.** No inline comments, no docstrings, no block comments.
- **Type strictly, with no half measures.** `mypy` runs `strict` and
  `warn_unreachable`.
- **Never write `Any` in our own code** — ruff's `ANN401` makes it an error, and
  `disallow_any_explicit` is off. → README, *Development*.
- **Take external payloads in as `object`** — mail APIs, Telegram, LLM responses
  — and narrow with `isinstance`, or parse into a pydantic model at the adapter
  boundary. Nothing untyped reaches the pipeline.

## Validation at the security boundary

**Make every schema we define on a trust boundary an explicit allowlist** — field
names, types, enums, size limits, `extra="forbid"` — never a shape check. **Read an
envelope we do not own with `extra="ignore"` stated**, and bound its content where it
becomes ours. Validate LLM output against a strict schema with
`additionalProperties: false` and **fail hard on an unexpected field**. **Check the
Telegram chat ID before parsing an update.** **Extend a domain type and its boundary
schema in the same commit.** → ADR 0034.

**Never interpolate a `ValidationError` into a message anyone reads** — use
`home_platform.validation.complaints`; the error carries the model's whole input,
secrets included. → README, *Design commitments*; #116;
`.claude/rules/security-boundary.md`; `docs/SECURITY.md`.

## Testing

**Never let a test touch production data.** No test authenticates against the
real Gmail, Outlook or Telegram account, and none calls a paid LLM provider.

→ `.claude/rules/testing.md`.

## Secrets

**Never commit `.env`, `config.toml` or a credential file.** `checks / secrets`
fails the build if one is tracked.

**Add a new config key to `config.example.toml` (behaviour) or `.env.example`
(secrets) in the same commit.** → `docs/SECURITY.md`, *Secrets*.
