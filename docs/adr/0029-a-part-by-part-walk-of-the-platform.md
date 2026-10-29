# 29. The platform is walked bottom-up in eleven parts, one research issue each, measured before it is changed

- **Status:** Accepted
- **Date:** 2026-10-29
- **Issue:** #574
- **Supersedes:** nothing. It changes no rule; it decides how every rule is re-examined, and
  each re-examination that wants a change goes through the ADR it would amend.

## Context

#574 asks for every part of the platform to be taken apart on its own, understood, discussed
for how it could be better, and improved while that happens — less smell, more speed,
security and robustness — with a plan that walks one part after the other until the whole
architecture and every current rule has been looked at for its pros and cons. The operator
put the test suite out of scope for this run (2026-10-29, in session).

The goal is twofold, and the order matters: **the operator's understanding first, the
improvement second.** A change made to a part nobody has walked yet is a change made blind.

### What there is to walk, measured on `origin/main` at the branch point, 2026-10-29

- `src/home_platform` 8,948 lines, `src/briefing_agent` 1,001 lines; nine runtime
  dependencies in `pyproject.toml`; no `noqa`, `type: ignore` or `pragma: no cover` anywhere
  in `src`.
- The largest files: `ui/app.py` 568, `metrics/store.py` 295, `ui/journal.py` 267,
  `ui/history.py` 247, `bus/mqtt.py` 240.
- 14 files under `deploy/systemd/`, the polkit grant, the sudoers allowlist and `install.sh`.
- 8 architecture rules in `AGENTS.md`, 5 path-scoped rules, 6 skills, one commit hook, 28 ADRs.

### How the modules depend on each other, read from their imports

A walk that reads a module before what it imports explains it on top of something not yet
understood. The import graph between top-level modules, read with `ast` over `src/`:

| Module | Imports from the platform |
|---|---|
| `registry`, `validation`, `runtime`, `readiness` | nothing |
| `profile` | `registry` |
| `capabilities`, `secrets`, `logging`, `config_file`, `host`, `systemd`, `clock`, `audit` | only the rows above |
| `bus`, `presence` | core |
| `llm` | `logging`, `validation` |
| `boots`, `journal` | core, each other |
| `notify` | core, `bus`, `presence`, `journal` |
| `sentinel`, `metrics`, `updates`, `sleep`, `wifi` | core, `bus`, `boots`, `journal`, `notify` |
| `briefing_agent` | core, `bus`, `llm` |
| `ui` | almost all of the above |

The graph has no cycle between top-level modules, so a bottom-up order exists. It also shows
what the obvious grouping hides: `profile` imports `registry`, so the registry is foundation
and not "service control", and `notify` stands on the journal, so the notifier cannot be
walked with the bus.

### What the Pi already records, and what it does not

The metrics history (ADR 0021) is **host-wide**: temperature, memory, storage, load and fan.
It holds nothing per unit. A per-unit baseline therefore comes from systemd itself —
`MemoryPeak`, `CPUUsageNSec`, `NRestarts`, the exposure score of `systemd-analyze security` —
and from the journal the Pi retains.

## Decision

### D1 — Eleven parts, in import order, then one walk across all of them

| # | Part | What it covers | Governing rules and ADRs | Open issues inside it |
|---|---|---|---|---|
| 1 | Core | `registry`, `profile`, `validation`, `config_file`, `capabilities`, `secrets`, `logging`, `runtime`, `readiness`, `clock`, `host`, `systemd`, `audit` (~1.2k lines) | rules 5, 8; ADR 0010, 0024 | — |
| 2 | The bus | `bus/`, `presence`, the broker's configuration | ADR 0002, 0014 | #187, #316 |
| 3 | LLM routing | `llm/` | rule 2; ADR 0020 | #557, #561 |
| 4 | Boots and the journal | `boots/`, `journal/` | ADR 0011, 0022 | — |
| 5 | Notification and the sentinel | `notify/`, `sentinel/` | ADR 0015 | #564 |
| 6 | Host services | `metrics/`, `sleep/`, `wifi/`, `updates/` | ADR 0001, 0008, 0013, 0021 | — |
| 7 | The briefing agent | `src/briefing_agent/`: ports, adapters, pipeline, storage, the send gate | rules 1–3, 6, 7 | #108, #109 |
| 8 | The UI | `ui/` (~2k lines) | rule 4; ADR 0005, 0026 | — |
| 9 | Deploy and host security | `deploy/`, `install.sh`, polkit, sudoers, network posture, `docs/MANUAL_STEPS.md` | ADR 0004, 0012, 0016, 0018, 0024, 0027 | #525, #551, #552, #560 |
| 10 | The way of working | `AGENTS.md`, `CLAUDE.md`, rules, skills, the hook, CI, `scripts/` | ADR 0003, 0006, 0007, 0009, 0017, 0019, 0023 | — |
| 11 | A day on the Pi | one trace from wake to sleep across every part: what starts, what talks to what, what a failure at each step does | all of the above | — |

Parts 1–8 follow the import graph, so each reads only on ground already walked. Part 9 comes
after the code because a unit file is read best once what it runs is known. Part 10 comes
after the platform because its rules are judged best against what they govern. Part 11
exists for the understanding goal: eleven separate walks do not yet show the whole, and the
trace is where gaps between parts show up.

**Walk one part at a time.** The next part's walk starts once the current one's walkthrough
and rule review are posted; its improvement issues may still be open.

### D2 — A walk is one `Research:` issue in three stages, and it ends in issues, not in code

Each part is one follow-up under #574. Its walk has three stages, each posted to that issue
as a comment, and the operator discusses each one in the session before the next starts:

1. **Learn.** What the part does and why it exists; its entry points; what runs where on the
   Pi, as which unit and user; the data flowing in and out, and the trust boundaries it
   crosses. A diagram where a flow crosses more than two modules. Written for the operator,
   not as a code listing.
2. **Re-examine.** Every architecture rule, `AGENTS.md` directive and ADR decision that
   governs the part, one row each: what it costs, what it buys, and a verdict — **keep**,
   **amend** or **drop**. An amend or drop is not applied in the walk (D4).
3. **Improve.** The baseline of D3, then the findings: smell, speed, security, robustness,
   each with where it is and what it would change.

The walk issue is done when the three comments are posted and every finding is filed as an
issue under it, or recorded in it as considered and not worth doing. A walk changes no code
itself.

### D3 — "Improved" is measured against a baseline taken before the first change of a part

Each walk records, in its Improve comment, what applies to its part:

- **Speed.** Per unit on the Pi: `systemctl show -p MemoryPeak,CPUUsageNSec,NRestarts`, and
  the time from `ExecMainStartTimestamp` to ready. Locally: `python -X importtime` of the
  unit's entry module. For the UI: the response time of each page on the Pi.
- **Security.** `systemd-analyze security <unit>` exposure score; the list of trust
  boundaries the part crosses and the schema that guards each one.
- **Robustness.** What the part does when each thing it depends on is absent — the broker,
  the network, the clock, the disk, a capability — read from the code and checked against
  what the retained journal shows has actually happened.
- **Smell.** `uv run ruff check --select C90,PLR --statistics` over the part's files, read
  as a list of places to look, not as a gate; the part's largest functions by length.

An improvement issue names the baseline figure it moves and restates it after the merge.
A figure that cannot be measured on the Pi without changing it is not taken; the walk says
so instead.

### D4 — A finding becomes its own issue; a rule changes only through its ADR

- **A code change** is a `Chore:`, `Fix:` or `Feat:` issue with `--parent` the walk issue,
  worked through `feature-lifecycle` like any other. **Nothing is refactored without an
  issue**, and a refactor preserves behaviour: the five checks are green before and after.
- **A rule found wanting** — an architecture rule, a directive, an ADR decision — becomes a
  `Research:` issue under the walk that names the ADR it would amend, and that ADR is
  amended or superseded through it. A walk never edits a rule in passing.
- **A finding inside an open issue** (D1's last column) is added to that issue, not filed
  again.

### D5 — The test suite is out of this run

`tests/` is not walked, reviewed or restructured. A test is touched only where an
improvement's own change breaks it or needs a new one, as `feature-lifecycle` requires.
ADR 0025 stands as it is.

### D6 — The walk does not stop the feature work, and does not race it

The climbing-competition work (#556–#561) and any other open issue proceed on their own. A
walk of a part with open feature issues takes them as context, records what they will
change, and files no improvement that would collide with one before it merges — it waits
with `--add-blocked-by`.

### D7 — On the Pi, a walk observes only

A walk reads the Pi through `using-the-raspberry-pi`, starting with `scripts/pi_preflight.py`,
and changes nothing there. Every change reaches the Pi through an improvement issue and
`promoting-to-production`.

## Follow-ups

Filed under #574, one per part of D1, each a `Research:` issue ending in its three comments
and its improvement issues. #574 closes when the last of them closes.

1. #575 — Core.
2. #576 — The bus.
3. #577 — LLM routing.
4. #578 — Boots and the journal.
5. #579 — Notification and the sentinel.
6. #580 — Host services.
7. #581 — The briefing agent.
8. #582 — The UI.
9. #583 — Deploy and host security.
10. #584 — The way of working.
11. #585 — A day on the Pi.

## Consequences

**The operator understands each part before anything in it changes**, at the cost of
improvements arriving later than a sweep would deliver them.

**Every improvement is traceable to a part and a baseline**, so "faster, safer, more robust"
is a set of before-and-after figures, not an impression.

**Rules get a recorded verdict.** Every rule that governs a part is reviewed once, with its
costs written down — including the ones kept.

**Eleven research issues open at once** under one umbrella; the queue `picking-the-next-issue`
reads grows by that many.

## Alternatives considered

**Walking by user-facing flow first** — mail to briefing, a sensor reading to an alert. A flow
crosses most modules, so every flow re-reads the core, and its rules are seen only where the
flow happens to touch them. Rejected as the first pass; it survives as part 11. **Reopens**
if a bottom-up walk leaves the operator unable to follow a flow.

**Walking top-down, from the UI** — what the operator sees first. Rejected: the UI imports
nearly every module, so its walk would explain each of them second-hand. **Reopens** if the
operator would rather start from what is visible.

**The grouping the issue first proposed** — the bus with the notifier, the registry with
service control. Rejected because the import graph contradicts it: `profile` stands on the
registry, and `notify` stands on the journal.

**One rework branch across the platform.** Faster to start. Rejected: it violates one issue,
one branch, and a large diff is exactly what the operator cannot learn from. **Reopens**
never.

**Fixing smell during the Learn stage.** Rejected: a part is understood more easily before it
moves, and a fix without a baseline cannot show it improved anything. **Reopens** for a
defect found during a walk that is a `bug` — that is filed and worked at once, as any bug is.

**A new analysis dependency** — `radon`, `pylint`, `vulture`. Rejected for now: ruff's
`C90` and `PLR` rules give complexity and size without one. **Reopens** if a walk's findings
show dead code ruff cannot see.

**Walking the test suite as a twelfth part.** Rejected by the operator for this run (D5).
**Reopens** when the operator asks for it.

**All eleven walks at once, in parallel sessions.** Rejected: the walks build on each other,
and the operator discusses each one. **Reopens** never for parts 1–8; parts 9 and 10 could
run beside the code walks if the operator wants them sooner.

## Sources

- The body of #574 and the operator's in-session exclusion of the test suite, 2026-10-29.
- An `ast` read of every `import` under `src/`, line counts with `wc -l`, and `grep` for
  `noqa`, `type: ignore` and `pragma: no cover`, on the branch point, 2026-10-29.
- `pyproject.toml`; `deploy/`; `src/home_platform/metrics/store.py` for what the metrics
  history records.
- `AGENTS.md`, `docs/ARCHITECTURE.md`, `docs/ROADMAP.md`, and the ADRs D1 cites.
