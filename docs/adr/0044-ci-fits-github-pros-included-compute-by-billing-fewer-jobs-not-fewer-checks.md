# 44. CI fits GitHub Pro's included compute by billing fewer jobs, not fewer checks

- **Status:** Proposed
- **Date:** 2026-12-24
- **Issue:** #935

In the context of a private repository whose pull requests went from 33 in November to
110 in December 2026, facing an account-wide $18 of included compute that ran out on
2026-12-24 when three quarters of every billed minute was rounding, we decided for fewer
jobs per trigger — `check` plus one job for the rest, the three kit gates as one job, the
parent close skipped when there is no parent — with a budget of 2,000 minutes a month and
a measuring script, and against dropping checks, moving them to local runs only, a
self-hosted runner, a public repository and paid usage, to achieve every check still
running on every pull request at about 40% of December's minutes, accepting required
check names that change once, a kit release, and four checks that report as one job.

## Context

- **GitHub Pro includes $18 of compute a month, shared by every private repository of the
  account**; a standard Linux x64 minute costs $0.006, so $18 is 3,000 minutes. Public
  repositories, self-hosted runners and Dependabot's own update jobs draw nothing from it
  (GitHub, *How use of GitHub Actions is measured*; *Dependabot on Actions*).
- **Each job is rounded up to a whole minute** (GitHub, *Actions runner pricing*). A
  skipped job bills nothing: the 16 skipped jobs of December show no runtime.
- **December 1–24 billed $15.64 here, $2.14 in `jahr-vollgas`, $0.57 in
  `personal-command-center`** — $18.35 together, past the $18 that stopped Actions.
  `agent-kit`'s $4.67 is public and free. Reconstructed from the jobs API at one rounded
  minute per job; the billing page showed $15.76 for this repository, within 1%.
- **2,607 billed minutes ran 624 minutes of work**, 4.2 to 1. 2,583 of the 2,591 jobs that
  ran took under 60 seconds; the slowest kind, `frontend`, averages 30.
- **Every trigger starts several one-minute jobs**: a push to a PR runs five `checks.yml`
  jobs and three kit gates; an edit of the description runs the three gates again; a
  promotion runs five; every closed issue runs `close-finished-parent`.
- **A PR took 2.04 pushes and 2.87 gate runs on average** in December (117 branches);
  updates of a `BEHIND` branch under the strict ruleset are among the pushes.
- **33 of 2,616 jobs failed in December, 19 of them kit gates.** The pre-push hook runs
  the `## Tooling` block, so CI confirms far more than it discovers.
- **A push to `main` ran four or five jobs until 2026-12-24**, when issues 925 and 931
  left it `check` alone. 108 such pushes billed 458 minutes.
- **The `check` job must run exactly the `## Tooling` block**, and `run_checks.py` runs
  only `uv` commands, so `sudoers`, `secrets`, `host-files` and `frontend` cannot join it
  (kit ADR 0005, D1; `scripts/check_instructions.py`).
- **The issue object carries `parent_issue_url`** (REST, read 2026-12-24 on issue 925), so
  a workflow can see a parent before it starts a job.

<details><summary>December 1–24, billed minutes per job</summary>

| Workflow | Job | Runs | Billed | Avg s |
|---|---|---|---|---|
| PR closing references | closing-references | 336 | 339 | 11 |
| PR dependencies | dependencies | 337 | 334 | 10 |
| PR bug test | bug-test | 296 | 292 | 10 |
| PR | host-files | 239 | 245 | 23 |
| PR | check | 239 | 239 | 29 |
| PR | sudoers | 239 | 239 | 6 |
| PR | secrets | 239 | 239 | 6 |
| Main | host-files, check, sudoers, secrets, frontend | 469 | 458 | 6–30 |
| Close a finished parent | close-finished-parent | 89 | 89 | 11 |
| PR | frontend | 88 | 88 | 30 |
| Production | all five | 45 | 45 | 6–35 |
| **Total** | | | **2,607** | |

</details>

## Decision

### D1 — A push to a pull request runs two `checks.yml` jobs: `check` and `deploy`

`sudoers`, `secrets`, `host-files` and `frontend` become the steps of one job, `deploy`,
beside `check`, each step running whether or not the one before it failed. Four jobs of
6 to 30 seconds then bill one or two minutes instead of four, and every check still runs.

### D2 — The kit gates run as one job, and the parent close only under a parent

`pr-closes`, `pr-dependencies` and `pr-bug-test` become steps of one reusable job, `kit /
gates`, still on `edited` and apart from `checks.yml`. `close-finished-parent` skips its
job when the closed issue has no parent. A trigger then bills one minute, not three, and
a parentless close bills none.

### D3 — This repository's CI spends at most 2,000 minutes a month

That leaves the other private repositories about 1,000 of the 3,000. December's volume
under D1 and D2 comes to about 1,030 minutes, so the pull-request rate can double before
the budget is reached.

### D4 — Billed minutes are measured on demand by a script

`scripts/ci_minutes.py` reads the jobs API for a month and prints billed minutes per
workflow and job, at one rounded minute per job. It needs the network and a token, so it
runs on demand, as the umbrella audit does (kit ADR 0005, D3).

### D5 — Work lands in `interim` on local checks while the allowance is spent

The procedure used from 2026-12-24 becomes a skill: branches cut from `interim`, the
local checks and the gates read by hand before a squash merge, and one rebase-merged pull
request from `interim` into `main` after the reset. `main` and its ruleset stay untouched.

## Rejected alternatives

| Option | Why not | Reopens if |
|---|---|---|
| All of `checks.yml` as one job | the `check` job is bound to the `## Tooling` block, and the merged job would run past 60 s and bill two minutes anyway | the parity check allows steps beyond the block |
| The gates as steps of `checks.yml` | every edit of a description would re-run every check (kit ADR 0005, D2) | GitHub lets one step run on `edited` alone |
| Drop `sudoers`, `secrets`, `host-files` or `frontend` | each guards a file that breaks sudo, sshd, the firewall, apt or the UI on a Pi with a console as its recovery path; together in `deploy` they cost one minute | never |
| Run the checks locally only, CI for the gates alone | the ruleset cannot see a local run, and a clean machine confirming the result is what CI is for (kit ADR 0005) | D1–D3 in place and the budget still exceeded |
| A self-hosted runner on the Pi | it would run every PR's code, Dependabot's bumps included, on the production host | never |
| A self-hosted runner on the operator's Mac | CI would wait for the laptop, and run workflow code as the operator's user beside the Keychain | a spare machine exists and D1–D3 do not fit the budget |
| Make the repository public | it publishes the Pi's firewall, sshd, sudoers and security model; the minutes would be free | the operator decides to publish it after an audit |
| Linux arm64 runners at $0.005 a minute | 17% off a bill D1–D3 already halve, for a runner image not yet tried here | D1–D3 in place and the budget still exceeded |
| Drop the strict "up to date" rule | parallel sessions merge changes that pass apart and fail together | updates of a `BEHIND` branch exceed a third of all pushes |
| Drop `edited` from the gates | a fixed description would leave a red gate standing; after D2 an edit costs one minute | never |
| Skip checks by changed paths | `.claude/rules/pipeline.md` runs every check on every PR, and in one job a skipped step saves seconds, not minutes | never |
| Drop the push to `main` | it saves the caches every PR restores, for one minute a merge | `check` runs under 60 s without its caches |
| Pay for minutes or raise the spending limit | out of scope: the operator will not pay | never |

## Consequences

- **Good:** December's volume bills about 1,030 minutes instead of about 2,450 under
  today's workflows, and every check still runs on every PR.
- **Good:** the measuring script answers the next "where did the minutes go" in a minute.
- **Bad:** the required checks change to `checks / check`, `checks / deploy` and `kit /
  gates` in both rulesets, by hand, and `required-checks` in `pyproject.toml` with them.
- **Bad:** D2 is a change in the kit, which every taking repository receives as a release.
- **Bad:** a failure in `deploy` names the job, not the check; the step's log says which.
- **Bad:** the other private repositories' minutes are not watched here.

## Confirmation

- D1: `.claude/rules/pipeline.md`, and the `main` and `production` rulesets in
  `docs/MANUAL_STEPS.md`.
- D2: the kit's `.claude/rules/pipeline.md`, and `scripts/agent_kit.py check`.
- D3, D4: `scripts/ci_minutes.py`, run by `promoting-to-production` before a promotion.
- D5: `.claude/skills/working-without-ci-minutes/SKILL.md`.

## Follow-ups

1. `checks.yml` runs `sudoers`, `secrets`, `host-files` and `frontend` as one job,
   `deploy`, and `.claude/rules/pipeline.md` says so (D1).
2. In the kit: the three PR gates run as one reusable job, `gates` (D2).
3. In the kit: `close-finished-parent` skips its job for an issue with no parent (D2).
4. The rulesets and `required-checks` require `checks / check`, `checks / deploy` and
   `kit / gates`, changed with the merge of `interim` into `main` (D1, D2).
5. `scripts/ci_minutes.py` prints a month's billed minutes per workflow and job (D3, D4).
6. The skill `working-without-ci-minutes` holds the `interim` procedure (D5).

## Sources

Read on 2026-12-24.

- GitHub, [How use of GitHub Actions is measured](https://docs.github.com/en/billing/concepts/product-billing/github-actions).
- GitHub, [Actions runner pricing](https://docs.github.com/en/billing/reference/actions-runner-pricing).
- GitHub, [Dependabot on Actions](https://docs.github.com/en/code-security/concepts/supply-chain-security/dependabot-on-actions).
- GitHub, [Update to GitHub Actions pricing](https://github.blog/changelog/2025-12-16-coming-soon-simpler-pricing-and-a-better-experience-for-GitHub-Actions/), 2025-12-16: the self-hosted platform fee it announced was postponed and is not in effect.
- The jobs API of `home_monitoring`, `agent-kit`, `jahr-vollgas` and
  `personal-command-center`, December 1–24, 2026, reconstructed at one rounded minute per
  job.
