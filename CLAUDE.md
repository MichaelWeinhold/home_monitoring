# CLAUDE.md

Guidance for Claude Code when working in this repository.

## Project overview

`home_monitoring` is a self-hosted platform for running and watching everything on
a Raspberry Pi. Two kinds of things live on it, and adding a third must be easy:

- **Agents.** The first is the daily briefing agent — reads Gmail and Outlook,
  triages mail, creates tasks, drafts replies, and delivers a morning Telegram
  briefing with weather, calendar, deadlines and waiting-on items. Approval and
  control happen in Telegram.
- **Services.** The units running on the Pi: which ones should exist, whether they
  are up, their logs correlated into one stream, starting and stopping them. Under
  research in #7; the UI that fronts it is under research in #8.

Only the briefing agent has code today. When platform code lands it goes beside
the agent, not inside it — the agent is one component, not the product.

**This platform is one repo and one language.** Everything on it is Python and lives
here.

**Nothing outside this repository runs on the Pi, and nothing outside it may be
depended on.** There is no space on the Pi for `RasperyPi`, so no service from it is
running, and no design may assume one is. If the platform needs a capability, it is
built here. `RasperyPi` and `home-utils` are **reference only** — read them for how a
thing could be built, never as something to import, call, subscribe to, or leave
running. Its Go `telegram/` service is a good reference for an outbound-only notifier
(#21), and `home-utils` is where the `home/system/{service}/*` layout comes from; see
`docs/adr/0002-service-bus.md` for why the protobuf contracts were not reused.

**Services talk over MQTT, and every topic carries its payload type.** Topics and
their pydantic payload models are defined together in one shared contracts module. If
a topic is not in that module it is not on the bus — no service builds a topic string
itself. See `docs/adr/0002-service-bus.md` and #23.

## Read before changing anything

- `docs/ARCHITECTURE.md` — ports, pipeline stages, storage, deployment
- `docs/SECURITY.md` — prompt injection defences and the send gate
- `docs/ROADMAP.md` — phase order and what each one delivers
- `docs/MANUAL_STEPS.md` — console steps that cannot be scripted
- `docs/adr/` — accepted architecture decisions and, just as importantly, what was
  rejected and the condition that would reopen it. A research issue ends in an ADR,
  and no implementation starts before that ADR is accepted.

## Architecture rules

These are load-bearing. Violating one usually means the change is in the wrong place.

1. **The pipeline imports ports, never adapters.** If a stage names a provider, it
   is wrong.
2. **The LLM never gets a tool.** Every call returns schema-validated JSON. Actions
   are performed by Python.
3. **Recipients are computed from the thread**, never emitted by a model. The
   drafting schema has no recipient field.
4. **No new inbound listeners.** Telegram is long-polling. Outbound only. An MQTT
   subscriber is not a listener — it dials the broker and opens no port.
5. **Environment differences come from the profile, never from a literal path.**
   `home_platform.profile` is the only module that reads `HOME_PLATFORM_PROFILE`, and
   `layout(profile)` is where state and log directories come from. In production those
   are `/var/lib/briefing-agent/` and `/var/log/briefing-agent/`; `/var/log` is
   Log2Ram-backed and volatile, so state never goes there. A POSIX path written into
   code or config is a bug on Windows and macOS, not a detail. Use
   `platform.system()` rather than `sys.platform` — mypy narrows `sys.platform` per
   machine, so a `sys.platform` branch checks differently locally and in CI.
8. **Anything only the Pi can do is a `Capability`.** Hardware reads and `systemctl`
   go through `home_platform.capabilities`; a caller does `require(...)` and gets an
   error naming the capability, the profile and the OS. Never return a plausible
   default when the capability is absent — a temperature of `0.0` is indistinguishable
   from a reading and something downstream will act on it. Telegram and MQTT are not
   capabilities: a development run uses the real bot and a real broker.
6. **New input type → new `SignalSource`.** Do not special-case a source inside the
   pipeline.
7. **A new kind of thing on the platform is additive.** Agents and services are
   peers. Neither imports the other; anything they share moves into a common
   module. If adding a third kind would mean editing the first two, the shape is
   wrong.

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

## Definition of Done

A feature is **done** only when every step below has happened, in this order.
Missing any one of them means the feature is still in progress: it is not
reported as finished and it is not handed over.

1. **It has a GitHub issue, and the issue has been groomed.** Every feature
   starts from one. Either an issue number is handed over and the work follows
   it, or a description is handed over and the issue is opened first with
   `gh issue create` — then the work follows it. A handed-over issue is groomed
   before anything else happens; see below. No branch is cut before the issue
   exists and reads correctly.
2. **It lives on its own feature branch**, cut from `main` — `feat/<shortname>`,
   `fix/<shortname>`, or `chore/<shortname>`.
3. **All four checks pass locally, with no errors:**

   ```bash
   uv run ruff check .            # lint — no errors
   uv run ruff format --check .   # formatting — no diff
   uv run mypy src                # types — clean under strict
   uv run pytest                  # tests — green
   ```

4. **It is committed in the style defined below** — single line, prefixed with the
   issue number from step 1, no AI author, no session trailer.
5. **It is pushed and a PR is open** — `git push -u origin <branch>`, then
   `gh pr create`, referencing the issue so the merge closes it.
6. **The pipeline has finished and is green** — `gh pr checks <n> --watch`. A
   pipeline that is still running is not done. On failure, read
   `gh run view <id> --log`, fix, commit, push, and wait again until green.
7. **It is merged** — `gh pr merge <n> --squash --delete-branch`, once step 6 is
   green and only then.

Only then is the feature done, and only then is it reported as finished. Step 3
exists so that step 6 is a confirmation rather than a discovery — do not use CI
as the first place the checks run.

## Grooming a handed-over issue

An issue arrives as a note to self, not as a specification. Before any branch is
cut, read it, investigate what it points at, and rewrite it in place with
`gh issue edit`:

- **Title** — states the outcome, prefixed like a commit: `Feat:`, `Fix:`,
  `Chore:`, or `Research:`.
- **Description** — the original wording kept verbatim under an
  `## Original request` heading, then the actual scope, then a **Done when**
  line naming how the issue is verified. Anything inferred rather than stated is
  marked as an assumption, so a wrong guess is visible instead of buried.
- **Labels** — applied from the existing set. A new label is created only when
  nothing fits.

If the issue points at something — a failing build, another repo, a linked PR —
reading it is part of grooming, and what it turns out to say belongs in the
description. That is usually where the scope changes: what looks like one line of
work is often a different problem than the title suggests.

The grooming is reported back before the work starts, so a misread is caught
while it is still cheap. Then the work follows the groomed issue.

## Pipeline

Four steps are **mandatory** in CI. They run on every PR and on every push to
`main` and `production`:

| Step | Command |
|---|---|
| Lint | `uv run ruff check .` |
| Format | `uv run ruff format --check .` |
| Type check | `uv run mypy src` |
| Test | `uv run pytest` |

None of them may be skipped, marked `continue-on-error`, or made conditional on
the changed paths. A red pipeline blocks the feature.

They live in **one** file, `.github/workflows/checks.yml`, which is a
`workflow_call` reusable workflow. The three entry points call it rather than
copying it, so they cannot drift apart:

| Workflow | Trigger | What it does |
|---|---|---|
| `pr.yml` | PR into `main` or `production` | The four checks. This is the green light on a PR. |
| `main.yml` | push to `main` | The four checks. **Never installs anything.** |
| `production.yml` | push to `production`, or manual dispatch | The four checks. The install job is commented out pending #12. |

Deployment belongs to `production.yml` alone. That is what makes `main` safe to
merge into while the Pi keeps running the previous release.

Adding a check means editing `checks.yml`. Adding it to one entry point and not
the others is the mistake this split exists to prevent.

## Code style

- Raw code. No inline comments, no docstrings, no block comments.
- Most idiomatic solution for the language.
- DRY, SOLID, standard security and error handling practices.
- Minimal boilerplate.
- **Strict typing, no half measures.** `mypy` runs with `strict` and
  `warn_unreachable`. **No `Any` in our own code** — ruff's `ANN401` makes it an
  error. `disallow_any_explicit` is deliberately *off*: pydantic's base class
  contains `Any`, so mypy flags every `class X(BaseModel)` line and says nothing
  about the code we actually wrote. External payloads (mail APIs, Telegram, LLM
  responses) enter as `object` and are narrowed with `isinstance`, or are parsed
  into pydantic models at the adapter boundary. Nothing untyped reaches the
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
- **Every feature has an issue**, so every feature commit carries its number:
  `Fix(#<n>): …` for bugs, `Feat(#<n>): …` for features, `Chore(#<n>): …` for the
  rest (e.g. `Fix(#12): drop Telegram updates from unknown chat IDs`). The PR
  closes the issue. Only incidental one-off commits — a typo, a formatting fix —
  may stay a plain one-liner with no prefix.
- **No Claude/AI as author or co-author.** The commit author is the human. No
  `Co-Authored-By: Claude`, no "generated with" footer.
- **No session trailer.** A commit message carries no `Claude-Session:` line and
  no link to the session it was written in. The message is the subject line and
  nothing else.
- **The three rules above are enforced, not requested.** `.claude/settings.json`
  sets `includeGitInstructions: false` and turns off all three attribution
  lines, so no trailer is offered in the first place, and
  `.claude/hooks/git_commit_guard.py` refuses a commit on `main` or
  `production`, a message with a body, a malformed prefix, and any attribution
  trailer that reaches the command another way. A blocked commit prints the
  reason; fix the message rather than working around the hook.
- Push after each commit: `git push -u origin <branch>`.
- When the feature is done: open a PR with `gh pr create`.
- **Watch the pipeline**: `gh pr checks <n> --watch`. On failure, read
  `gh run view <id> --log`, fix, push, repeat until green.
- **Merge when green**: `gh pr merge <n> --squash --delete-branch`. There is no
  human review gate on this repo. Green means merge; not green means fix it.
  Never merge a PR whose pipeline has not finished, and never bypass the ruleset.

  What guards `main` is therefore the ruleset and the four checks, and what guards
  the mailbox is the **runtime** send gate — `require_confirm_tap`, recipients
  computed from the thread, no send without a tap in Telegram. That was always
  true: a merge gate delays code, it never stopped a send. It now carries the
  weight alone, so weakening it is the one change worth stopping to think about.
  See `docs/SECURITY.md`.

## Branches: `main` and `production`

Two long-lived branches.

**`main` — integration.** Feature branches merge here. Work may land on `main`
before it is ready to run on the Pi: unfinished sources, experiments, anything
that does not yet touch the deployed unit. The pipeline must be green, but the Pi
is **not** required to track `main`, and a change on `main` that would not deploy
cleanly is not an incident.

**`production` — what the Pi actually runs.** `main` is promoted to `production`
when a change is ready to go live. Nothing is committed to `production` directly;
it only ever moves forward from `main`.

Both branches are covered by a repository ruleset with no bypass, so the rules
above are enforced by GitHub rather than by good intentions: no direct pushes, no
force pushes, no deletion, and `checks / check` plus `checks / secrets` green on
an up-to-date branch before anything merges. Two consequences worth knowing
before opening a PR: `main` takes **squash or rebase** merges only, `production`
takes a **merge commit** only — promotion must not rewrite what `main` already
contains. `docs/MANUAL_STEPS.md` holds the full table and the two settings still
open.

Deployment is mandatory on `production` alone:

```bash
git checkout production && git pull && ./deploy/systemd/install.sh
```

That command is run by hand today. Automating it is #12 — how a pipeline reaches
a Pi that is not exposed to the internet — and until that is answered the install
job in `production.yml` stays commented out. A deploy step that cannot reach the
Pi would hold `production` red, and a permanently red `production` is worse than
no automation at all.

On `production` a failed install is an **error**: the release is broken, and it is
rolled back to the previous `production` commit rather than left half-applied. The
running systemd unit always corresponds to the tip of `production`. On `main` no
such guarantee exists and none is expected.

If a promotion needs a config change or a console action to go with it, that step
belongs in `docs/MANUAL_STEPS.md` before the promotion happens.

## Secrets

`.env`, `config.toml` and the credential files are in `.gitignore`, and the
`checks / secrets` job fails the build if one is ever tracked. That rule is a
mechanism, so it is not repeated here as a sentence to remember.

What is not mechanical: a new config key goes into `config.example.toml`
(behaviour) or `.env.example` (secrets) in the **same commit**.
