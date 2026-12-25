# 31. Another repository's service runs on the Pi behind a pin, and the deprecated repositories stay out

- **Status:** Accepted
- **Date:** 2026-12-16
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
- *Write Python, in this repository* makes a service built elsewhere, in any language,
  impossible rather than checked. README *One repository, many services* says a second
  language reopens ADR 0001's repository-per-service alternative.
- `RasperyPi` and `home-utils` were moved to `~/Archive/deprecated-2026-09-30` and are out of
  reach of a session in this checkout.

## Decision

### D3 — Another repository's service may run on the Pi as an add-on, behind a pin held in its manifest

A service built in another repository — in any language — runs on the Pi only as an add-on
of this one (ADR 0040), and only when all of these hold, so the Pi stays derivable from the
tip of `production` plus `docs/MANUAL_STEPS.md` (ADR 0004, D2):

1. **It is an add-on, turned on by name.** Its folder here, `addons/<name>/`, holds its
   `Addon` manifest, its unit files and its manual steps, and none of its code. It runs only
   while `[addons] enabled` names it, and turning it off is its teardown, like any add-on's.
2. **Its revision is pinned in its manifest.** The manifest names the repository URL and a
   full commit SHA. A branch or a tag is not a pin. Moving the pin is a pull request here.
3. **`install.sh` fetches exactly that commit** into a root-owned directory the unit user can
   read and not write, and refuses to install when the checked-out `HEAD` is not the pin.
   Nothing on the Pi pulls the other repository on its own.
4. **It is a unit like any other.** Its unit file is under its folder's `deploy/systemd/`, it
   runs as its own system user, and it gets only the credentials its manifest declares (ADR
   0024, D5, D6).
5. **It talks to the platform through the bus.** Every topic it publishes or subscribes to is
   defined in `src/home_platform/bus/contracts.py` (ADR 0040, D11); it imports no module of
   core or of another add-on, and none imports it (rule 7).
6. **Its toolchain is installed by `install.sh`** or recorded in its `MANUAL_STEPS.md`, and a
   private repository's read credential is a manual step recorded there.
7. **A test holds the manifest to the unit files**: every unit whose `ExecStart` lies outside
   this checkout has a pin in its add-on's manifest, as `tests/test_unit_credentials.py` holds
   the credentials.

None of this is built before the first such service exists. That service's own issue carries
the manifest's pin field, the `install.sh` step and the test, and the service does not run
on the Pi until they merge.

### D4 — *Write Python, in this repository* governs core and the add-ons built here

Core, and every add-on whose code is in this repository, is Python in this repository — one
language, one `uv.lock`, one commit per version (README, *One repository, many services*).
The code of a service admitted under D3 is not part of this repository and may be written in
anything.

ADR 0001's repository-per-service alternative reopens when a second language enters **this
repository**, not when a D3 service runs on the Pi.

### D5 — `RasperyPi` and `home-utils` stay out absolutely

They are never read, imported, called, subscribed to, run or re-cloned — not as a package,
not as a D3 service, not as prior art. D3 admits a repository the operator is building now;
it is not a way back for the deprecated ones.

## Follow-ups

D3's implementation is the first outside service's own issue, as D3 says.

## Consequences

- A service the operator builds elsewhere can reach the Pi without this repository growing a
  second language, at the cost of an add-on folder, an `install.sh` step and a test the first
  time.
- Moving a D3 service forward is a pull request here, so a deploy of `production` and the
  services it pins are one version of what runs on the Pi.

## Alternatives considered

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
- ADR 0001, 0004 D2, 0006, 0021, 0024 D5 and D6, 0028.
