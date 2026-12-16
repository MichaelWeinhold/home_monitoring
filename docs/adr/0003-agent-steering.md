# 3. Steering coding agents: no subagent yet, and what gets watched

- **Status:** Proposed
- **Date:** 2026-12-16
- **Issue:** #40
- **Supersedes:** nothing.
- **Amended:** 2026-10-07 under #189. **D9's second signal keeps its conclusion and loses
  its reason.** The audit is not interactive: `claude -p "/doctor prompt-audit"` at the
  repository root on v2.1.285 completed without pausing once, so "cannot run in CI" was
  never what kept it out. It stays a promotion step on two narrower reasons — a runner has
  no `claude` binary, no credential to give one and no `~/.claude`, and the report raises
  findings at a confidence rather than returning a verdict, so a job built on it would
  redden `main` over a `Low` flag. `scripts/prompt_audit.py` now runs it, which costs
  nobody a typed command. D9 below is the corrected text.

## Context

`CLAUDE.md` was drifting in a way nothing caught. The architecture rules were
numbered 1, 2, 3, 4, 5, **8**, 6, 7: rule 8 was appended into the middle during #32 and
never renumbered. A file that nothing checks, in a repository where four checks gate
every merge, is the anomaly worth naming first.

### What is actually measured

Thin, and worth saying plainly rather than dressing up. The one controlled study is a
2026 paired evaluation of Codex on 124 pull requests across 10 repositories, with and
without `AGENTS.md` present: a **28.6% median reduction in wall-clock time** (98.6 s →
70.3 s) and a **16.6% median reduction in output tokens** (2,925 → 2,440), both
significant at p<0.05. Its limitations are as relevant as its result: small PRs only
(≤100 LOC, ≤5 files), one agent, and **no correctness evaluation** beyond a manual
sanity check on 50 samples.

That measures efficiency, not obedience. **No public evidence shows that restructuring
an instruction file reduces rule violations.** This ADR does not claim better adherence,
which would be guesswork. D9 says what this repository will watch instead.

## Decision

### D6 — No subagent yet

Subagents pay off when a side task would flood the main context with intermediate results
nobody reads again. This repository is around thirty source files; a search here costs
little and a subagent's summary would lose detail that is cheap to keep.

**Reopened by:** the platform UI (#8) landing a second language and a large dependency
tree, or a research issue that needs a survey of an external codebase too big to read
directly. Both are foreseeable; neither has happened.

### D9 — What gets watched

An ADR that says "better" without a signal is the same prose problem one level up. Two,
in increasing cost; length is kit ADR 0004, D5:

1. **Numbering.** The architecture rules are consecutive. This is a small check for a
   small bug, and it is the one defect this audit found unaided.
2. **Contradiction.** `/doctor prompt-audit` reports instructions that conflict, reference
   things that no longer exist, or were written for older models. `scripts/prompt_audit.py`
   runs it, so it costs nobody a typed command, and it runs before a promotion to
   `production`, alongside the `docs/MANUAL_STEPS.md` check that already happens there —
   not in CI, because a runner has no `claude` binary and the report grades nothing: it
   raises findings at `High`, `Medium` and `Low` confidence for a person to decide on.

> **Amended 2026-10-07 under #189.** This item originally read "it is interactive and
> cannot run in CI". The first half was wrong, and the audit is what found it: run headless
> on v2.1.285 it completed without pausing and flagged those very words where this
> repository had written them, at `Low` confidence, as a volatile claim about an installed
> tool. The conclusion survives on the two reasons above. What would reopen it: a runner
> that can hold a `claude` credential **together with** a report that separates a
> contradiction from a suggestion — the first on its own buys only a flaky gate.

Adherence is not on this list, because nothing measured here can support a claim about it.
If a rule is violated and the violation matters, the answer is a mechanism, not a better
sentence. → kit ADR 0004, D2.
