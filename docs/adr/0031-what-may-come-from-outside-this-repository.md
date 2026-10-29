# 31. A package or another repository's service is admitted behind a check, never by default and never banned

- **Status:** Accepted
- **Date:** 2026-10-29
- **Issue:** #589
- **Supersedes:** the `AGENTS.md` directives *Depend on nothing outside this repository* and
  *Write Python, in this repository* as they stood, and the last sentence of README's first
  paragraph under *Relationship to the other repos*. ADR 0004 D2 is not changed: what runs on
  the Pi stays derivable from the tip of `production` plus `docs/MANUAL_STEPS.md`.

## Context

#575's Stage 2 found two directives that read stricter than they were meant. The operator, on
2026-10-29:

> it is to strickt it was there so that that agents dont use code from the outdated other
> repos and dont just put one dependencie after the other in the project the rule shoud rather
> be if it is worth use a dependencie but check if it is realy worth doing and the soruce is
> trustworthy

> in the future maybe i wanna add a service which i am implementing by fetching it from
> antoher repo so taht shoud be just behind a hard check not compleatly forbidden

> for other repos this shoud be not a blocker : Write Python, in this repository. this rule is
> just for the home monitoring and for services i am building my self.

### What exists, read on `origin/main` at `4236e99`

- *Depend on nothing outside this repository* sits in `AGENTS.md` beside the `RasperyPi` and
  `home-utils` ban, and README *Relationship to the other repos* ends "nothing outside this
  repository runs on the Pi or may be depended on". Read literally it forbids a package, yet
  `pyproject.toml` has nine runtime dependencies (`aiomqtt`, `anthropic`, `httpx`, `jinja2`,
  `pydantic`, `python-dotenv`, `starlette`, `structlog`, `uvicorn`), pinned in `uv.lock`, and
  `.github/dependabot.yml` bumps them.
- Six ADRs cite the directive. ADR 0007 and ADR 0028 each had to say it governs only the Pi's
  runtime. ADR 0006, 0016, 0021, 0023 and 0024 used it as one reason, among others, for a
  rejected alternative; ADR 0023 made it the reopen condition of its *external orchestrator*.
- There is no rule for when a package is worth adding, and no check on one that is added.
- *Write Python, in this repository* makes a service built elsewhere, in any language,
  impossible rather than checked. README *One repository, many services* says a second
  language reopens ADR 0001's repository-per-service alternative.
- `RasperyPi` and `home-utils` were moved to `~/Archive/deprecated-2026-09-30` and are out of
  reach of a session in this checkout.

## Decision

### D1 — A package is added only when it is worth it, and the pull request that adds it says why

A package earns its place when it does something this repository should not write itself — a
protocol, a parser for an untrusted format, cryptography, a framework the platform is built
on — and not when it saves a few lines of the standard library.

The pull request that adds a package to `pyproject.toml` — to `[project.dependencies]` or to a
dependency group — carries one `## Dependency: <name>` section per new package, answering:

1. **What it replaces.** The code this repository would otherwise write, and why that would be
   worse.
2. **Who publishes it.** The PyPI project links to the source repository it is built from, and
   that repository is the project's own — not a fork, not a near-miss name.
3. **Whether it is maintained.** A release in the last twelve months, and an issue tracker
   that answers.
4. **Its licence.** OSI-approved, and compatible with how this repository is used.
5. **What it pulls in.** Every new name in `uv.lock` that it brings, each one checked against
   2 and 3.
6. **Whether it runs on the Pi.** A `linux-aarch64` wheel for Python 3.12, or pure Python.

It is added with `uv add` (or `uv add --group dev`), so `uv.lock` pins it. A version bump of a
package already present — Dependabot's or anyone's — needs none of this.

### D2 — A check in CI fails a pull request that adds a package without the section

`dependencies` compares the package names in `pyproject.toml` between the pull request's
base and head. Each name that is new must have a `## Dependency: <name>` section in
the PR body, holding an answer to each of D1's six questions. A missing section fails the
check; a bump, a removal or an unchanged list passes.

It runs on the PR body, like `closing-references`, so it is the job id in its own workflow,
`pr-dependencies.yml`, on the `pull_request` edit events and not a sixth step in `checks.yml`; and the ruleset requires it,
so a pull request cannot merge around it. Whether the answers are *right* stays a judgement;
the check makes the judgement happen in writing, every time. → follow-up below.

### D3 — Another repository's service may run on the Pi, behind a pin held in this repository

A service built in another repository — in any language — runs on the Pi only when all of
these hold, so the Pi stays derivable from the tip of `production` plus
`docs/MANUAL_STEPS.md` (ADR 0004, D2):

1. **Its revision is pinned here.** The service's registry row names the repository URL and a
   full commit SHA. A branch or a tag is not a pin. Moving the pin is a pull request here.
2. **`install.sh` fetches exactly that commit** into a root-owned directory the unit user can
   read and not write, and refuses to install when the checked-out `HEAD` is not the pin.
   Nothing on the Pi pulls the other repository on its own.
3. **It is a unit like any other.** Its unit file is under `deploy/systemd/`, it runs as its
   own system user, and it gets only the credentials its registry row declares (ADR 0024,
   D5, D6).
4. **It talks to the platform through the bus.** Every topic it publishes or subscribes to is
   defined in `src/home_platform/bus/contracts.py`; it imports no platform module, and no
   platform module imports it (rule 7).
5. **Its toolchain is installed by `install.sh`** or recorded in `docs/MANUAL_STEPS.md`, and
   a private repository's read credential is a manual step recorded there.
6. **A test holds the registry to the unit files**: every unit whose `ExecStart` lies outside
   this checkout has a pinned source row, as `tests/test_unit_credentials.py` holds the
   credentials.

None of this is built before the first such service exists. That service's own issue carries
the registry field, the `install.sh` step and the test, and the service does not run on the
Pi until they merge.

### D4 — *Write Python, in this repository* governs the platform and the services built here

The platform's own code, and every agent and service built in this repository, is Python in
this repository — one language, one `uv.lock`, one commit per version (README, *One
repository, many services*). A service admitted under D3 is not part of this repository and
may be written in anything.

ADR 0001's repository-per-service alternative reopens when a second language enters **this
repository**, not when a D3 service runs on the Pi.

### D5 — `RasperyPi` and `home-utils` stay out absolutely

They are never read, imported, called, subscribed to, run or re-cloned — not as a package,
not as a D3 service, not as prior art. D3 admits a repository the operator is building now;
it is not a way back for the deprecated ones.

### D6 — The old directives are replaced, and the ADRs that cited them say what still holds

In `AGENTS.md`, *Depend on nothing outside this repository* and *Write Python, in this
repository* are replaced by D1, D3 and D4's directives. README *One repository, many
services* and *Relationship to the other repos* say the same.

Where an earlier ADR rejected an alternative partly because of the old directive, the
directive is removed from its reasons and the rejection stands on the others:

| ADR | Alternative | Still rejected because |
|---|---|---|
| 0006 | a third-party orchestrator | it would own branch naming, PR creation and cleanup a second time |
| 0016 | the record in a PR body | a PR body is not in the clone |
| 0021 | Prometheus, `node_exporter`, Netdata | a listening endpoint (rule 4) and a second store on the card |
| 0023 | an external orchestrator | it isolates worktrees and does not pick issues |
| 0024 | Vault, OpenBao, Infisical | another daemon with its own unseal secret on the same card |

ADR 0023's reopen condition, "nothing short of that rule changing", is met in letter. Its
other reason still stands, so it now reopens when an orchestrator picks issues the way
`scripts/next_issue.py` does, and that orchestrator passes D1.

## Follow-ups

Filed under #589:

- #609 **Chore: `checks / dependencies` fails a PR that adds a package without its
  `## Dependency:` section** — D2's workflow and script, its tests, and the ruleset entry.

D3's implementation is the first outside service's own issue, as D3 says.

## Consequences

- An agent may reach for a package again, and has to argue it in writing each time; the
  argument is reviewable in the PR and enforced by D2.
- The nine existing packages are not re-argued. D1 applies to what is added from now on.
- A service the operator builds elsewhere can reach the Pi without this repository growing a
  second language, at the cost of a registry row, an `install.sh` step and a test the first
  time.
- Moving a D3 service forward is a pull request here, so a deploy of `production` and the
  services it pins are one version of what runs on the Pi.
- `dependencies` is a fifth required check in the ruleset.

## Alternatives considered

**Keep the ban, and list the existing packages as exceptions.** Rejected: it is what the
directive already was in practice, with ADRs explaining it away, and it gives no answer for the
tenth package. **Reopens** if D2's check is bypassed often enough that no check is honester.

**An allowlist file of approved packages.** Rejected: `pyproject.toml` already is that list,
and a second one drifts. The PR section holds the reasoning beside the change that needs it.
**Reopens** if the reasoning is wanted in the clone, not on GitHub — then it moves into a
`docs/dependencies.md` the check reads instead of the PR body.

**Vendoring an outside service's code into this repository.** Rejected: it hides another
project's history inside ours, and a second language would enter *this* repository, which D4
keeps out. **Reopens** if the other repository goes away and the service has to be kept alive
here.

**A git submodule for an outside service.** Rejected: a submodule pins a commit, which D3
wants, but makes every clone, CI run and worktree of this repository fetch it too. A registry
pin costs only the Pi. **Reopens** if CI has to test this repository against the service.

**Running an outside service from a container image.** Rejected for now: a registry, a
runtime and an image digest to pin, for one service that does not exist yet. ADR 0001's
alternatives already weighed images for the platform's own services. **Reopens** if the first
D3 service's toolchain cannot be installed cleanly by `install.sh`.

## Sources

- #575, Stage 2, the operator's three comments of 2026-10-29 quoted above.
- `AGENTS.md`, `README.md` (*One repository, many services*, *Relationship to the other
  repos*), `pyproject.toml`, `uv.lock`, `.github/dependabot.yml`,
  `.github/workflows/pr-closes.yml`, `scripts/check_pr_closes.py`,
  `tests/test_unit_credentials.py`.
- ADR 0001, 0004 D2, 0006, 0007, 0016, 0021, 0023, 0024 D5 and D6, 0028.
