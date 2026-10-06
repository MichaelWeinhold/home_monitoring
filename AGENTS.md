# AGENTS.md

Rules for any coding agent working in this repository. Claude Code reads this
through the `@AGENTS.md` import in `CLAUDE.md`; every other agent reads it
directly.

**Every line here is an instruction.** The reasoning behind the instructions is
in `README.md` and `docs/adr/`, deliberately: a rule and the argument for it do
not share a sentence, so neither can be mistaken for the other.

## Where a new rule goes

Classify it before writing it. Nothing is stated in full in two places; the
second place gets a pointer.

| It is… | It goes in |
|---|---|
| an invariant, a command, or anything that constrains a change | this file |
| rationale, narrative, or anything explaining *why* | `README.md` |
| a decision, what was rejected, and what would reopen it | `docs/adr/` |
| a multi-step procedure | `.claude/skills/<name>/SKILL.md` |
| true only inside one directory | `.claude/rules/<name>.md`, with `paths:` |
| something that must hold whatever an agent decides | `.claude/settings.json` or `.claude/hooks/` |

A security invariant stays in this file **unscoped**, even when a directory
would fit — it must not depend on a glob matching.

`.claude/settings.json` is the **only** settings file. Claude Code writes
`.claude/settings.local.json` on an "always allow" answer; that path is no longer
gitignored, so the file shows up in `git status` and is folded in or deleted — never
left as a second truth nobody can see.

## What this is

A self-hosted platform on a Raspberry Pi carrying two kinds of thing — **agents**
(the daily briefing agent is the first and the only one with code) and
**services** (the units running on the Pi, under research in #7, with the UI in
#8). Adding a third kind must be easy. README explains what each is for.

- **Put platform code beside the agent, never inside it.** The agent is one
  component, not the product.
- **Write Python, in this repository.** One repo, one language.
- **Depend on nothing outside this repository.** The Pi runs this platform and
  nothing else, because everything on it has to be derivable from the tip of
  `production` plus `docs/MANUAL_STEPS.md`. If the platform needs a capability,
  build it here.
- **`RasperyPi` and `home-utils` are deprecated — do not read them.** What was
  worth taking was taken and is recorded here; never import, call, subscribe to,
  run, or re-clone one.
  → README, *Relationship to the other repos*; ADR 0004, D2.
- **Define every MQTT topic and its pydantic payload model together in
  `src/home_platform/bus/contracts.py`.** A topic that is not in that module is
  not on the bus. Never build a topic string anywhere else.
  → `.claude/rules/bus-contracts.md`, `docs/adr/0002-service-bus.md`, #23.

## Read before changing anything

**Read `docs/ARCHITECTURE.md`, `docs/SECURITY.md`, `docs/ROADMAP.md` and
`docs/MANUAL_STEPS.md` before changing anything they describe.** `README.md`
says what each one covers.

**Read `docs/adr/` for any decision you are about to revisit.** It records what
was rejected and the condition that would reopen it.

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
4. **Add no inbound listener beyond the platform UI**, which binds loopback and
   is reached through a tunnel. Telegram is long-polling, outbound only; an
   MQTT subscriber dials the broker and opens no port.
   → README, *Design commitments*, for 2, 3 and 4; ADR 0005, D6, for the UI.
5. **Take every environment difference from the profile, never from a literal
   path.** `home_platform.profile` is the only module that reads
   `HOME_PLATFORM_PROFILE`; `layout(profile)` is where state and log directories
   come from. Never write a POSIX path into code or config. Never put state
   under `/var/log`. Use `platform.system()`, never `sys.platform`.
   → README, *Profiles* and *Development*.
6. **Add a new `SignalSource` for a new input type.** Never special-case a
   source inside the pipeline.
7. **Make a new kind of thing on the platform additive.** Agents and services
   are peers: neither imports the other, and anything shared moves into a common
   module. Needing to edit the first two to add a third means the shape is
   wrong.
8. **Put anything only the Pi can do behind a `Capability`.** Hardware reads and
   `systemctl` go through `home_platform.capabilities`, and a caller does
   `require(...)`. **Never return a plausible default when the capability is
   absent** — raise. Telegram and MQTT are **not** capabilities: a development
   run uses the real bot and a real broker. → README, *Capabilities*.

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

Four procedures live as skills under `.claude/skills/`. Claude Code loads a
skill's body when it is invoked; another agent opens the file. **Read the
procedure before doing the thing — never reconstruct it from memory.**

| Procedure | Read it |
|---|---|
| `.claude/skills/feature-lifecycle/SKILL.md` | before starting any feature, fix or chore; before every commit; before reporting anything finished |
| `.claude/skills/grooming-an-issue/SKILL.md` | when an issue number or a description is handed over, before a branch is cut |
| `.claude/skills/promoting-to-production/SKILL.md` | when a change is ready to go live on the Pi |
| `.claude/skills/using-the-raspberry-pi/SKILL.md` | when anything on the Pi is to be looked at or changed, before the first command |

A procedure that is not read is a rule that did not run, so nothing below
depends on one being read. These hold either way, because they are mechanisms:

- The branch ruleset blocks a merge until `checks / check` and
  `checks / secrets` are green on an up-to-date branch, and permits no direct
  push, force push or deletion on `main` or `production`.
- `main` takes **squash or rebase** merges only; `production` takes a **merge
  commit** only.
- `.claude/hooks/git_commit_guard.py` refuses a commit on `main`, `production`
  or a branch this session did not switch to, a message with a body, a
  malformed prefix, and any AI author, co-author or session trailer.

**Commit only on a branch you cut yourself, in a working tree no other session
is holding.** Another session already in this checkout means working in a
`git worktree` instead. → ADR 0006, D1.

**Run the five checks above locally before every push.** CI is where a green
result is confirmed, never where it is discovered. **Never merge a PR whose
pipeline has not finished, and never bypass the ruleset.** There is no human
review gate here: green means merge, not green means fix it.

So the ruleset and the five checks guard `main`, and the **runtime** send gate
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

**Never interpolate a `ValidationError` into a message anyone reads** — use
`home_platform.validation.complaints`. A missing field and a `model_validator` both
attach the model's whole input to the error, so `f"...: {error}"` on anything parsed
from `.env` prints the secrets. → README, *Design commitments*; #116.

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
