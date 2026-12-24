# 40. Home monitoring is the core and runs alone, and everything else is an add-on turned on by name

- **Status:** Accepted
- **Date:** 2026-12-24
- **Issue:** #778; D5 and D6 rewritten under #823

In the context of a repository the operator wants to be a full home-monitoring system
first, facing core code that reads the briefing agent's config, a deploy built around the
agent's unit and user, and one schema that validates every table in `config.toml`, we
decided for a core that watches the house and the host and runs alone, and for add-ons
that are uv workspace members under `addons/<name>/`, each declaring itself to core
through a typed manifest and turned on by naming it in `[addons] enabled`, and against
top-level packages in one distribution, extras, a namespace package and a repository per
add-on, to achieve a Pi that runs home monitoring with no add-on installed and loses
every trace of an add-on that is turned off, accepting a workspace to keep in step, a
renamed distribution and staging path, and config tables that move under their add-on's
name.

## Context

- **The operator asked for the split.** "all services which are not part of home
  monitoring shoud be seperated in a add on or so package or folder … the user of the
  repo can use the add on modules but dont need to and the bigger part is that it is a
  full fletched home moniroitng system", on #581, 2026-12-22.
- **Core cannot run without the agent today.** `pi-sleep` reads `[briefing] send_at`
  (`src/home_platform/sleep/schedule.py`), and the enactor will not sleep at all when that
  key cannot be read (`deploy/systemd/install.sh`, its `check-config` message). The UI's
  power page reads the same key (`src/home_platform/ui/power.py`). Read at `origin/main`
  on 2026-12-23.
- **The deploy is built around the agent.** The distribution is named `briefing-agent`.
  `install.sh` proves the checkout readable as the user `briefing`, through
  `BRIEFING_PROBE` in `deploy/sudoers/020_briefing-deploy`. It stages units in
  `~/.cache/briefing-agent-deploy`, and its first unit is the agent's. Read on 2026-12-23.
- **Every unit is listed by hand in five places.** `install.sh` names each unit, user and
  entry point. So do the sudoers allowlist, `deploy/polkit/50-home-monitoring.rules`,
  `WATCHED` in `src/home_platform/sentinel/restarts.py` and `home_platform.registry`. Only
  the registry, the ACL and the polkit rule are held to each other by tests. Read on
  2026-12-23.
- **One schema validates every table.** The agent's `Config`
  (`src/briefing_agent/config.py`) is `extra="forbid"` over the whole of `config.toml`,
  including `[broker]`, `[notifier]` and `[giveaways]`. So #674 had to edit the agent to
  add the giveaway table, and `GiveawaysTable` sits in core's `config_file.py`.
- **Turning a sensor reading into an alert lives in the agent.** The threshold crossing of
  ADR 0014 is `briefing_agent/adapters/bus/readings.py`, configured by
  `[[sources.threshold]]`. It is disabled while no sensor node exists. Read on 2026-12-23.
- **Core imports no agent.** No module under `src/home_platform/` imports `briefing_agent`
  or `giveaway_agent`, and only the agent imports `home_platform.llm`. Nothing checks
  this; it holds by habit. Read with `grep` on 2026-12-23.
- **Add-ons would save no dependencies today.** All eight runtime dependencies serve core.
  The model adapters speak HTTP through `httpx`, with no vendor SDK (`pyproject.toml`).
- **A uv workspace installs exactly the members asked for.** In a scratch workspace on uv
  0.13.10, a plain `uv sync` installed the root alone. `uv sync --package core --package
  demo` added the member, its script and its entry point. Syncing the root alone again
  removed all three. One `uv.lock` served both. Measured on 2026-12-23. [U1]
- **ADR 0028 already shaped one add-on.** The scraper is "neither platform core nor part
  of the agent", a top-level package with its own unit, user and `[llm]` table (D2, D5).
- **The giveaway triage has no unit of its own.** It runs inside `briefing-agent.service`
  as `briefing`, with the optional credential `agent.claude-oauth-token`, and keeps its
  Pi state in `/var/lib/briefing-agent/giveaways` (ADR 0039, D5; #803). Its `giveaways`
  script is a command line for the operator. Read on 2026-12-23.
- **Several things under `src/` are not home monitoring.** The briefing agent, the
  giveaway triage of ADR 0039 and the model router of ADR 0020 are not. ADR 0039 and #777
  set that router inactive.

## Decision

### D1 — Core is what watches the house and the host and tells the operator, and everything else is an add-on

Core holds the bus and broker accounts, the sensor readings and their alerts, host
metrics, the journal and boot ledger, update checks, sleep and Wi-Fi recovery, the
notifier and the UI. It also holds the shared plumbing: profile, capabilities, secrets,
registry and validation. An add-on is anything a home-monitoring user could go without.
That test is about the function, not the code's current place, so the sensor threshold
leaves the agent (D10).

<details><summary>Every package, unit and script, marked</summary>

| Thing | Kind | Side | Why |
|---|---|---|---|
| `home_platform` (all but `llm`) | package | core | the monitoring services and the plumbing every unit uses |
| `home_platform.llm` | package | library add-on `llm` | only add-ons call a model; the router is inactive (ADR 0039) |
| `briefing_agent` | package | add-on `briefing` | mail, tasks, drafts and the daily message are not home monitoring |
| `briefing_agent.adapters.bus.readings` | module | core, moved by D10 | a threshold crossing on a sensor is the house watching itself |
| `giveaway_agent` | package | library add-on `giveaways` | triaging a giveaway mailbox is not home monitoring; it runs in the briefing unit (ADR 0039, D5) |
| `climbing_comps` (ADR 0028, not built) | package | add-on `climbing-comps` | scraping competitions is not home monitoring |
| `briefing-agent.service` | unit | add-on `briefing` | runs the agent |
| `platform-ui.service` | unit | core | the dashboard of the house and host |
| `platform-notifier.service` | unit | core | delivers every alert core raises |
| `platform-sentinel.service` | unit | core | watches the journal and unit restarts |
| `platform-metrics.service` | unit | core | the host's health history |
| `platform-updates.service`, `.timer` | unit | core | says when the host needs an upgrade |
| `pi-sleep.service` | unit | core | the host's power schedule |
| `pi-wifi.service`, `.timer` | unit | core | keeps the host on its network |
| `journal-archive.service` | unit | core | keeps the logs across a halt |
| `journal-snapshot.service`, `.timer` | unit | core | keeps the logs across a cut |
| `home-monitoring.target` | unit | core | groups every installed unit (ADR 0001, D3) |
| `mosquitto.service` (unshipped) | unit | core | the bus every service speaks on |
| `briefing-agent` | script | add-on `briefing` | the agent's entry point |
| `giveaways` | script | add-on `giveaways` | the triage's entry point |
| `platform-ui`, `platform-notifier`, `platform-sentinel`, `platform-metrics`, `platform-updates`, `pi-sleep`, `pi-wifi`, `journal-archive` | scripts | core | the entry points of the core units above |

</details>

### D2 — An add-on is a uv workspace member under `addons/<name>/`, its own distribution in the one lockfile

The root `pyproject.toml` is core's distribution and lists `addons/*` as workspace
members. Each add-on has its own `pyproject.toml`, which names its dependencies, its
scripts, and a dependency on core. Its package keeps a top-level name of its own:
`briefing_agent`, `giveaway_agent`, and `home_llm` for the router. One `uv.lock` holds
every member, so one commit is still one version of everything (ADR 0001, D2). A bus
contract still changes in one commit (ADR 0002, D4). An add-on that is not synced leaves
no code, no script and no entry point in the environment, which is what "need not
install" means.

### D3 — Everything an add-on owns lives in its folder

An add-on's folder holds its code under `src/`, its tests under `tests/` and its unit
files under `deploy/systemd/`. It also holds its broker ACL lines, its polkit rule and its
sudoers drop-in. Its config example is a `config.example.toml` holding its own table, and
its manual steps are a `MANUAL_STEPS.md` indexed from `docs/MANUAL_STEPS.md`. Deleting
the folder deletes the add-on from the repository, and a reviewer sees an add-on's whole
footprint in one place.

### D4 — An add-on declares itself to core through a typed manifest in the `home_monitoring.addons` entry point group

Core defines an `Addon` dataclass in `home_platform.addons`: the add-on's name, its
`Unit` rows with their users, credentials and bus accounts, and whether the sentinel
watches each for restarts. Each add-on exposes one `Addon` as an entry point in the group
`home_monitoring.addons`, from a module that imports only core. The registry is core's
rows plus the rows of every enabled add-on. The UI, the sentinel's watch list, the ACL and
polkit checks, and `install.sh` all read that registry, so no one of them names an
add-on. Entry points are the packaging standard's way to find a plugin at run time, and
mypy checks a manifest like any other module. [P1]

### D5 — An add-on is on when `[addons] enabled` names it, and `install.sh` installs exactly the enabled set

`[addons] enabled` is a list of add-on names in `config.toml`, and core owns that table.
An add-on that is enabled but not installed is an error, never an empty row (rule 8's
reasoning). `install.sh` reads the enabled set from a core command and runs
`uv sync --frozen` with `--package` for core and each enabled add-on. It then creates
each enabled add-on's users and checks that its declared credentials are set. It stages
its unit files into `home-monitoring.target`, writes its ACL lines into the composed
broker ACL, installs its polkit rule, and starts it with the rest. The credentials, the
broker password and the sudoers drop-in stay manual steps in the add-on's
`MANUAL_STEPS.md` (ADR 0024, D8; ADR 0032, D5). A development checkout runs
`uv sync --all-packages`. Until the workspace of D2 exists, one environment holds every
add-on, and `install.sh` installs the enabled set's units, users, ACL lines and polkit
rules from it.

### D6 — Turning an add-on off is a hand teardown, and `install.sh` refuses while its user or a unit file remains

An add-on is turned off by taking its name out of `[addons] enabled`. The add-on's
`MANUAL_STEPS.md` has a teardown, run by hand. It stops and disables the add-on's units
and deletes their files and its polkit rule. It then deletes the credentials, the broker
password, the sudoers drop-in and the state directory, and deletes the add-on's users
last. `install.sh` holds no grant on a turned-off add-on's units, since that grant is in
the drop-in the teardown deletes. While a turned-off add-on's user or one of its unit
files still exists, `install.sh` names the teardown and refuses before it changes
anything. On its next run it renders the ACL without the add-on's lines. A grant left
without its unit is access nobody watches. The user and the unit files are the traces
`install.sh` can see without privilege, and the user goes last.

### D7 — Each part validates only the config tables it owns, and an add-on owns the table named after it

Core validates its own tables and `[addons]`. An add-on validates `[<name>]` and every
table under it: the agent's `[weather]`, `[telegram]`, `[[sources]]`, `[llm]` and the rest
become `[briefing.weather]`, `[briefing.telegram]` and so on. Each table is
`extra="forbid"`. Core's `check-config` refuses a top-level table that neither core nor an
enabled add-on owns, so a typo still fails loudly. A library add-on such as `llm` defines
a table schema that its callers embed, as in `[briefing.llm]`; it owns no table. With
ownership written in the name, adding an add-on edits nobody else's schema.

### D8 — Core reads no add-on's table, and what the Pi stays awake for is `[sleep] awake_at`

`[sleep] awake_at` is a list of times that a sleep window may not cover, plus the margin
of ADR 0008, D4. `pi-sleep` and the UI's power page read that list in place of
`[briefing] send_at`. An add-on that must run at a time checks, in its own
`check-config`, that the time is in `awake_at`. It reads core's table, which the import
direction allows. With no add-on enabled, `awake_at` may be empty and the Pi still
sleeps.

### D9 — Core imports no add-on, and an add-on imports core and the library add-ons it declares

A library add-on has no unit of its own and runs inside the units of the add-ons that
declare it: `llm`, and `giveaways` inside `briefing`. A service add-on has a unit, and
never imports another service add-on. What two of them share moves into core, or into a
library add-on both declare as a dependency. A test walks the syntax tree
of every module under `src/home_platform/` and fails on an import of any workspace
member's package. It also fails on an add-on importing a package its `pyproject.toml`
does not declare. `checks / check` also runs core's tests in an environment synced with
core alone, which proves core runs with no add-on installed. A convention would hold only
until the first deadline.

### D10 — Turning a sensor reading into an alert is core

The threshold crossing of ADR 0014 moves out of the agent into a core unit. That unit
publishes on core's alert topic through the notifier, like the sentinel and the metrics
recorder. `[[sources.threshold]]` becomes core's `[readings]` table. An add-on may still
subscribe to a reading topic as an input of its own. The house raising an alarm is the
first thing a home-monitoring system does, and it must not depend on an optional agent.

### D11 — Every topic stays in core's `contracts.py`, including one only an add-on uses

The bus is core, and a contract is the interface rather than either end of it. A topic
an add-on publishes is defined beside its pydantic payload in
`src/home_platform/bus/contracts.py`, and the broker ACL for it comes from the add-on's
manifest. One file of topics is what lets every publisher and subscriber type-check
together (ADR 0002, D4).

### D12 — The deploy names no add-on

The root distribution is renamed `home-monitoring`. `install.sh` proves the checkout
readable as a core unit's user instead of `briefing`. Its staging directory becomes
`~/.cache/home-monitoring-deploy`, and the sudoers file becomes
`020_home-monitoring-deploy`, holding core's commands alone. Each list `install.sh` keeps
by hand becomes a loop over the registry. A core install on a Pi that has never seen the
agent has to succeed, and today it cannot.

### D13 — This amends the README, rule 7 and seven ADRs, each in the move that makes it true

| Amended | What changes | In the move |
|---|---|---|
| README, *One repository, many services* | one repository, a core and add-on workspace members | 11 |
| `CLAUDE.md` rule 7 | core imports no add-on; an add-on imports core and declared library add-ons | 1 |
| ADR 0004, D2 | the observe line's probe runs as a core user, not `briefing` | 5 |
| ADR 0008, D4 and D5 | `awake_at` replaces the briefing time; D5's forger is any add-on's user | 3 |
| ADR 0010, D1 | the registry is core's rows plus enabled add-ons' manifests | 4 |
| ADR 0024, D6 | an add-on's manifest declares its credentials | 4 |
| ADR 0028, D2 | the scraper is the add-on `addons/climbing-comps/` | 11 |
| ADR 0031, D3 | an outside service is enabled as an add-on, its pin in its manifest | 11 |
| ADR 0032, D4 and D5 | the ACL is composed from core's and each enabled add-on's lines | 6 |

The remaining walks read this ADR with their part:

- **#582, the UI**: the power page reads `awake_at`, the unit list includes enabled
  add-ons, and no page is an add-on's.
- **#583, deploy and host security**: `install.sh`'s hand lists, the `briefing` probe,
  and the per-add-on sudoers, polkit and ACL pieces of D5 and D6.
- **#584, the way of working**: the tooling block and `.claude/rules` paths across
  `addons/*`, rule 7, and the core-only run of D9.
- **#585, a day on the Pi**: a day with no add-on enabled is the baseline, and the
  agent's day is an add-on's.

### D14 — The moves start once walk part 11 (#585) is done, one issue each, guard first

The check comes first, so no later move can break the direction it holds. The config
changes come before any folder moves, so each move is a file move with nothing to
untangle. The order is in *Follow-ups*. #780 builds the daily agent where the code lives
when it starts, and the briefing move carries it along.

## Rejected alternatives

| Option | Why not | Reopens if |
|---|---|---|
| Add-ons as top-level packages in one distribution, as ADR 0028 placed the scraper | every add-on's code and scripts are installed on every Pi; nothing proves core runs alone | the workspace's tooling costs more than it saves, measured on the first two moves |
| Add-ons as optional-dependency extras | an extra gates dependencies, not code or scripts, and add-ons have no dependencies of their own today | never |
| One namespace package, `home_addons.<name>` | renames every import and isolates nothing a workspace member does not | never |
| A repository per add-on, admitted under ADR 0031, D3 | gives up one commit per version and contracts type-checked together | someone else writes an add-on, or one needs its own release cycle |
| Add-on rows written into `home_platform.registry` | core would name every add-on, which is the coupling this removes | never |
| The manifest as a TOML file core reads by path | untyped, and a literal path into an add-on's folder breaks rule 5 | never |
| Installed means enabled, with no config key | what runs would be whatever was last synced, and the UI could not tell installed from wanted | never |
| Add-on tables keep their top-level names, with owned names listed in the manifest | `[telegram]` and `[notifier.telegram]` already collide in meaning, and ownership is unreadable in the file | never |
| `pi-sleep` keeps reading `[briefing] send_at` | core then cannot sleep without the agent, as today | never |
| `import-linter` for the direction check | a package for what a short syntax-tree test does (kit ADR 0009, D1) | the rule grows into layers the test cannot express |
| A turned-off add-on's grants left to a periodic audit | a credential with no unit is access nobody watches, and the Pi stops being derivable | never |
| A uv workspace with members whose requirements conflict | uv does not support it; such a member needs its own environment [U1] | an add-on needs a dependency that conflicts with core's |

## Consequences

- **Good:** a Pi with no add-on enabled is a complete home-monitoring system, and a test
  proves it.
- **Good:** adding an add-on touches its own folder and one name in `config.toml`, and
  removing it leaves nothing behind.
- **Good:** `install.sh`, the sudoers file and the sentinel stop carrying hand lists that
  drift.
- **Bad:** the tooling runs across workspace members: mypy, pytest and ruff paths, and the
  core-only run of D9 add time to every check.
- **Bad:** `config.toml` on the Pi is rewritten once, with the agent's tables moving under
  `[briefing]` and `[sleep] awake_at` added. That is a manual step.
- **Bad:** the distribution, staging directory and sudoers file are renamed. The sudoers
  change is a password-`sudo` step on the Pi.
- **Bad:** sensor alerts move units, so one release changes who raises them.

## Confirmation

- D1: this ADR's table; each move's issue cites its row.
- D2, D3: the root `pyproject.toml` lists `addons/*`, and `tests/test_registry.py` holds
  each add-on's unit files to its manifest.
- D4: `tests/test_registry.py` holds the composed registry to the core rows and the
  installed manifests.
- D5, D6: `tests/test_install_script.py` asserts the plan read and the refusal on a
  turned-off add-on's user or unit file; each add-on's `MANUAL_STEPS.md` holds the set-up and the
  teardown.
- D7: `tests/test_config.py` refuses an unowned top-level table and an extra key in each
  owned one.
- D8: `tests/test_sleep_schedule.py` reads `awake_at` and no `[briefing]` table.
- D9: the import-direction test, and the core-only step in `checks / check`; `CLAUDE.md`
  rule 7.
- D10: `tests/test_reading_source.py` moves with the code into core's suite.
- D11: `.claude/rules/bus-contracts.md`.
- D12: `tests/test_install_allowlist.py` holds the sudoers file to core's units.
- D13, D14: the follow-ups below, each naming what it amends.

## Follow-ups

Filed under #778 before this ADR's pull request merges, each started after #585 closes,
in this order.

1. **Test**: core imports no add-on, held by a syntax-tree test and a core-only test run;
   rule 7 reworded (D9).
2. **Refactor**: each part validates only its own tables, `[addons] enabled` added, and
   `GiveawaysTable` leaves core (D7).
3. **Refactor**: `[sleep] awake_at` replaces `[briefing] send_at` in `pi-sleep` and the
   UI; ADR 0008 amended (D8).
4. **Feat**: the `Addon` manifest and the composed registry; the sentinel's watch list
   read from it; ADRs 0010 and 0024 amended (D4).
5. **Refactor**: the deploy names no add-on: distribution, probe user, staging directory
   and sudoers file; ADR 0004 amended (D12).
6. **Feat**: `install.sh` installs the enabled add-ons and refuses on a turned-off one's
   user or unit file; ADR 0032 amended (D5, D6).
7. **Build**: the uv workspace, with `home_platform.llm` moved to `addons/llm/` as
   `home_llm` (D2, D3).
8. **Refactor**: `giveaway_agent` moved to `addons/giveaways/`, a library add-on the
   briefing add-on declares (D3, D9).
9. **Refactor**: `briefing_agent` moved to `addons/briefing/`, its tables under
   `[briefing]` (D3, D7).
10. **Feat**: the sensor threshold crossing as a core unit with a `[readings]` table
    (D10).
11. **Docs**: the README's *One repository, many services*, `docs/ARCHITECTURE.md`, and
    ADRs 0028 and 0031 amended (D13).

## Sources

Read on 2026-12-23.

- [U1] Astral, [Using
  workspaces](https://docs.astral.sh/uv/concepts/projects/workspaces/), uv docs,
  2026-12-17.
- [P1] PyPA, [Entry points
  specification](https://packaging.python.org/en/latest/specifications/entry-points/),
  Python Packaging User Guide, last revised 2026-01.
