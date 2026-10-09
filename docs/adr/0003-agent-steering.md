# 3. Steering coding agents: one imported file, path-scoped rules, and enforcement outside prose

- **Status:** Accepted
- **Date:** 2026-09-30
- **Issue:** #40
- **Supersedes:** nothing. It changes where the rules in `CLAUDE.md` live, not what they say.
- **Amended:** 2026-10-07 under #189. **D9's third signal keeps its conclusion and loses
  its reason.** The audit is not interactive: `claude -p "/doctor prompt-audit"` at the
  repository root on v2.1.285 completed without pausing once, so "cannot run in CI" was
  never what kept it out. It stays a promotion step on two narrower reasons — a runner has
  no `claude` binary, no credential to give one and no `~/.claude`, and the report raises
  findings at a confidence rather than returning a verdict, so a job built on it would
  redden `main` over a `Low` flag. `scripts/prompt_audit.py` now runs it, which costs
  nobody a typed command. D9 below is the corrected text.
- **Amended:** 2026-10-09 under #227. **D5's settings row named the wrong values**, and
  that row is where #76 came from. The postscript is with the row.

## Context

Every rule in this repository is a sentence addressed to a model. `CLAUDE.md` is 303
lines across thirteen sections — 15 KB, roughly 3,800 tokens — and all of it is loaded
into context on every turn of every session, whether the turn is about the MQTT
contracts, a CI workflow, or a typo. There is no `.claude/` directory: no hooks, no
skills, no rules, no project settings. There is no `AGENTS.md`, so an agent that is not
Claude Code opens this repository and is handed nothing.

The file is already drifting in a way nothing caught. The architecture rules are
numbered 1, 2, 3, 4, 5, **8**, 6, 7: rule 8 was appended into the middle during #32 and
never renumbered. A file that nothing checks, in a repository where four checks gate
every merge, is the anomaly worth naming first.

The sharper problem is that the only rule class with teeth is the one held by GitHub.
The four checks are enforced by the branch ruleset. Everything else — the commit
prefix, the single-line message, "no AI as author or co-author", grooming before the
branch, `docs/MANUAL_STEPS.md` before a promotion — holds only while a model reads 303
lines and agrees with them. Anthropic's own documentation is blunt about what that is
worth: CLAUDE.md is "context, not enforced configuration", and "when there's something
that absolutely must not happen, an instruction is the wrong tool ... A real guardrail
needs to be deterministic, and the enforcement methods are hooks and permissions."

The session that produced this ADR demonstrated it. The harness injected an instruction
to append a `Co-Authored-By: Claude` trailer to every commit; `CLAUDE.md` forbids
exactly that. The repository's rule won — but only because the harness defers to
`CLAUDE.md`, not because anything here would have stopped the trailer. Claude Code has
a first-class setting for precisely this collision, and this repository does not use it.

So the question is not what the rules should say. It is which of them belong in context
at all times, which belong in context only sometimes, and which should stop being
instructions and start being machinery.

### What the field does

Five repositories with real agent configurations, read rather than summarised:

| Repository | Root file | Nested | `.claude/` | Shape |
|---|---|---|---|---|
| `sveltejs/svelte` | 590 B | — | — | a router: points at `CONTRIBUTING.md`, the PR template, and one named skill |
| `astral-sh/uv` | 2.4 KB | — | — | ~40 imperative lines, fixed vocabulary: `ALWAYS` / `NEVER` / `PREFER` / `AVOID` |
| `openai/codex` | 22 KB | 2 | — | one large file, but with verifiable limits ("change size guidance: 800 lines") |
| `apache/airflow` | 22 KB | 13 | 6 skills | root invariants, per-subsystem files, procedures as skills |
| `vercel/next.js` | 29 KB | 16 | skills | same, plus an `evals/` tree that tests agent behaviour |

Two patterns matter. **At scale, nobody keeps one file.** Airflow and Next.js both have
a root file plus a dozen or more directory-scoped ones that load only when an agent
touches that directory, and both move multi-step procedures into skills — Airflow's are
`airflow-publish-changes`, `prepare-providers-documentation`, `airflow-pr-draft-summary`,
which is the same class of thing as this repository's Definition of Done and its
grooming procedure. **And the style that survives is imperative, not narrative.** `uv`
is the extreme: every line is one directive, in one of four verbs, testable on its own.
This repository is at the opposite end — dense, argued prose, which reads well to a human
and gives a model no way to tell a rule from its justification.

### What is actually measured

Thin, and worth saying plainly rather than dressing up. The one controlled study is a
2026 paired evaluation of Codex on 124 pull requests across 10 repositories, with and
without `AGENTS.md` present: a **28.6% median reduction in wall-clock time** (98.6 s →
70.3 s) and a **16.6% median reduction in output tokens** (2,925 → 2,440), both
significant at p<0.05. Its limitations are as relevant as its result: small PRs only
(≤100 LOC, ≤5 files), one agent, and **no correctness evaluation** beyond a manual
sanity check on 50 samples.

That measures efficiency, not obedience. **No public evidence shows that restructuring
an instruction file reduces rule violations.** This ADR therefore claims a context
saving, which is arithmetic, and does not claim better adherence, which would be
guesswork. D9 says what this repository will watch instead.

## Decision

### D1 — `AGENTS.md` is the source of truth; `CLAUDE.md` imports it

`AGENTS.md` at the root holds everything that is not Claude-specific. `CLAUDE.md` becomes
`@AGENTS.md` followed by whatever is genuinely Claude-only. Every agent gets the rules;
Claude Code gets the rules plus its own configuration.

**The import, not a symlink.** Claude Code reads `AGENTS.md` natively from v2.1.277, but
only when no `CLAUDE.md` exists above the working directory — and this repository will
keep one. The documented alternatives are a symlink or an `@AGENTS.md` import, and the
symlink is ruled out by this repository's own rule 5: development happens on Windows and
macOS, and on Windows a committed symlink is checked out as a one-line text file unless
`core.symlinks` is enabled, and creating one needs Administrator rights or Developer
Mode. A rule that exists because the Pi is Linux and the laptops are not cannot be
undone by the file that carries it.

The version in use here is exactly v2.1.277, and native `AGENTS.md` reading was still
uneven until v2.1.281. The import works on every version, which settles it.

### D2 — The root file holds invariants and fits under 200 lines

Anthropic's documented target is under 200 lines per instruction file, with a startup
warning above it; this file is at 303. What stays is what a model needs before it does
anything: what the platform is, the pointer list to `docs/`, the architecture rules, the
four commands, the code style. Everything else moves, and the moves are D3 and D4.

The architecture rules are renumbered 1–8 in the same change, and D9 keeps them that way.

### D3 — Procedures become skills

Five of the thirteen sections are procedures that matter at one moment in a feature's
life and are paid for on every turn of every session:

| Section | Lines | Matters when |
|---|---|---|
| Definition of Done | 37 | a feature is being finished |
| Branches: `main` and `production` | 43 | something is promoted |
| Pipeline | 31 | a workflow file is edited |
| Git workflow | 31 | a commit or PR is made |
| Grooming a handed-over issue | 23 | an issue arrives |

**165 of 303 lines — 54% of the file — are procedure.** A skill's name and description
load at startup and its body only when invoked, so the Definition of Done goes from 37
always-on lines to roughly one. Airflow ships six skills of exactly this kind.

What a skill must not be asked to do is guarantee anything. A skill that fails to trigger
is a rule that did not run, so the *outcomes* of the Definition of Done stay where they
already are — the four checks on the ruleset, and the mechanisms in D5. The skill carries
the steps, never the guarantee.

### D4 — Directory-specific knowledge becomes path-scoped rules

`.claude/rules/*.md` with `paths:` frontmatter load only when an agent reads a matching
file:

| Rule file | `paths:` | From |
|---|---|---|
| `pipeline.md` | `.github/workflows/**` | Pipeline |
| `testing.md` | `tests/**` | Testing |
| `bus-contracts.md` | `src/home_platform/bus/**` | the contracts rule in Project overview |
| `security-boundary.md` | `src/briefing_agent/**` | Validation at the security boundary |

**Only `paths:`-scoped rules save anything.** A rule file without `paths:` loads
unconditionally, and an `@path` import loads at launch too — splitting a long file into
imports organises it and costs exactly what it cost before. This is the trap worth naming,
because it is the obvious first move and it buys nothing.

**The security boundary is split, not moved.** The invariant — LLM output is validated
against a strict schema, Telegram input is checked before parsing, and extending a domain
type extends the boundary schema in the same commit — stays in the root file as one
sentence, because a security rule must not depend on a glob matching. The detail behind it
is what gets scoped.

### D5 — Anything that must hold is a hook, a permission or a setting

| Rule, today a sentence | Mechanism | Result |
|---|---|---|
| No AI as author or co-author | `includeGitInstructions: false`, `attribution: {commit: "", pr: "", sessionUrl: false}` | the trailer is never offered, so there is nothing to resist |
| `Feat(#n):` prefix, single line | `PreToolUse` hook, `if: "Bash(git commit *)"`, exit 2 | a malformed message never reaches git |
| Never commit on `main` or `production` | the same hook, branch check | blocked locally, not only server-side at push |
| Four checks before merge | the branch ruleset | unchanged, already deterministic |
| Never commit `.env` or `config.toml` | `.gitignore`, already present | **already deterministic — the sentence is redundant** |

The settings live in `.claude/settings.json`, committed, so they hold for any checkout
rather than for one machine.

> **Amended 2026-10-09 under #227.** The row above originally read
> `attribution: {commit: false, pr: false, sessionUrl: false}`, and it was copied into
> `.claude/settings.json` as written. Two of those three keys take a **string**: the
> attribution text itself, where `""` is what "off" means. A `false` in a string key is
> invalid, and the client does not say so — it discards the value, falls back to its
> default, and offers the attribution line again on the next commit. The rule read as
> satisfied in a committed file for as long as nobody compared the types, which is #76.
>
> `claude doctor` had been reporting it the whole time, and nothing in this repository
> said to run it. That is the half worth keeping: the defect was not undetectable, it was
> unasserted. ADR 0009 D2 turns the four values into one of the five offline checks, and
> the reason it compares **values and not types** is this row — a type assertion is
> exactly what #76 would have passed. `CLAUDE.md`, *Attribution*, keeps the key table and
> the instruction to run `claude doctor` for the key nobody has asserted yet.

Two things this table deliberately does not do. It does not add a commit-message check to
`checks.yml`: the history on `main` predates the convention, so the check would turn
`production` red for commits nobody can now change, and `CLAUDE.md` is explicit that a
permanently red branch is worse than no automation. And it does not propose a hook for
"add the config key to `config.example.toml` in the same commit" — it is checkable against
the staged diff, but it is the weakest candidate in the set and belongs behind the rest.

### D6 — No subagent yet

Subagents pay off when a side task would flood the main context with intermediate results
nobody reads again. This repository is around thirty source files; a search here costs
little and a subagent's summary would lose detail that is cheap to keep.

**Reopened by:** the platform UI (#8) landing a second language and a large dependency
tree, or a research issue that needs a survey of an external codebase too big to read
directly. Both are foreseeable; neither has happened.

### D7 — The README is for arriving, the agent file is for changing

The two overlap by accident, not design: profiles, capabilities, the bus contract and the
four checks are each explained twice, in different words, and the word "profile" appears
fifteen times in the README and four in `CLAUDE.md`. Two copies of a rule is one rule and
one future contradiction.

The boundary: **rationale, narrative and anything that explains *why* go to the README;
invariants, commands and anything that constrains a change go to the agent file.** Where
both need a fact, the agent file states the rule in one line and points at the README for
the argument. The bus section is the model — the README explains why a Last Will carries
no timestamp, and the agent file needs only the rule that topics live in the contracts
module.

### D8 — The house style is imperative

`uv` is the evidence: one directive per line, in a fixed vocabulary, each verifiable on
its own. This repository's prose is good prose, and that is the problem — a model cannot
reliably tell the rule from the paragraph arguing for it.

The rules move to imperative lines. The arguments move to the README or to the ADR that
decided them, which is where this repository already keeps its reasoning. Nothing is
deleted; the rule and its justification stop sharing a sentence.

### D9 — What gets watched

An ADR that says "better" without a signal is the same prose problem one level up. Three,
in increasing cost:

1. **Length.** The root file stays under 200 lines. Mechanical, and it catches regrowth,
   which is how it got to 303.
2. **Numbering.** The architecture rules are consecutive. This is a small check for a
   small bug, and it is the one defect this audit found unaided.
3. **Contradiction.** `/doctor prompt-audit` reports instructions that conflict, reference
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
If a rule is violated and the violation matters, the answer is D5, not a better sentence.

## Consequences

**Always-on context drops by roughly half.** 165 lines of procedure and about 30 lines of
directory-specific rules leave the always-loaded set; a trimmed root file lands near 150.
The saving is arithmetic and does not depend on the study above being right about anything.

**A `.claude/` directory now exists, and it is code.** Hooks are shell scripts that can
block a commit, so a bug in one is a bug that stops work. They are reviewed like the rest
of the repository, and a hook that misfires is a `Fix(#n)` like any other.

**Rules can now fail to load.** A path-scoped rule that does not match, or a skill that
does not trigger, is silently absent — the failure mode the single file did not have. That
is the price, and it is why the security invariant stays unscoped and why the Definition of
Done's guarantees stay on the ruleset.

**Other agents can work here.** That is the point of D1 and also a new obligation: the rules
have to be true for an agent that is not Claude Code, or say plainly that they are not.

**The commit trailer conflict disappears** rather than being won each session.

**`CLAUDE.md` stops being the place to put things.** A new rule now has to be classified —
invariant, directory knowledge, procedure, or constraint — before it is written. That is
friction, and it is the intended kind.

## Alternatives considered

**Leave it as one file.** `openai/codex` does this at 22 KB, so it is not absurd. Rejected:
this file is already over the documented length where adherence degrades, it is already
drifting unnoticed, and more than half its content is procedure that one session in five
needs. **Reopened by** evidence that path-scoped rules or skills miss often enough to cost
more than the context they save.

**Symlink `CLAUDE.md` → `AGENTS.md`.** Simpler than the import and keeps one file exactly.
Rejected on Windows: Git checks the symlink out as a text file unless `core.symlinks` is
set, leaving that clone with a one-line `CLAUDE.md` in place of the rules. **Reopened by**
this repository no longer being developed on Windows, which would also weaken rule 5.

**Drop `CLAUDE.md` and rely on native `AGENTS.md` reading.** Cleanest of all, and the
direction the tooling is going. Rejected for now: v2.1.277 is the first version that reads
it, some session types did not until v2.1.281, and a repository whose rules silently fail
to load on an older client is worse than one extra line. **Reopened by** a version floor the
repository is willing to state.

**Split `CLAUDE.md` with `@path` imports.** The obvious move, and it saves nothing — imports
expand at launch. Recorded here so it is not proposed again.

**Move everything into hooks.** Tempting after finding that only one rule class has teeth.
Rejected because most of these rules are not mechanically checkable — "the pipeline imports
ports, never adapters" is a judgement, and a hook that approximates it would block correct
work. Hooks get the rules that are exactly decidable; the rest stay instructions, honestly
labelled as such.

**Add a commit-message check to `checks.yml`.** Rejected in D5: it would redden branches over
history that cannot be rewritten. **Reopened by** scoping such a check to the commits in a PR
rather than to the branch.
