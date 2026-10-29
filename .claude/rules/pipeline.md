---
paths:
  - ".github/workflows/**"
---

# The pipeline

The `check` job in `checks.yml` runs exactly the `## Tooling` block of `AGENTS.md`, in
that order, after its `uv sync --locked`. `scripts/check_instructions.py` compares the
two lists for **equality**, so add a flag on both sides or neither. → ADR 0009, D2 and
D4.

**Never skip one of the five, mark it `continue-on-error`, or make it conditional on the
changed paths.**

## What the job stands on is pinned

- **`runs-on: ubuntu-24.04`, never `ubuntu-latest`.** Take a new image in a pull request.
- **Pin every action to a commit SHA with the version in a trailing comment.**
  Dependabot's `github-actions` ecosystem bumps both.
- **`uv sync --locked`, never a bare `uv sync`** — the Pi installs with
  `uv sync --frozen`, so a missing relock must redden a pull request. → #16.

The `secrets` job pipes `git ls-files` through `git check-ignore`. **Never give it a list
of its own**; `.gitignore` is the single statement of what must never be tracked.

The `sudoers` job runs `visudo -c -f` on `deploy/sudoers/020_briefing-deploy`. **Keep it
out of the `check` job**: that job's steps are compared to `AGENTS.md` for equality, and
this is not one of the five. → ADR 0018, D5.

## One file, three entry points

The five checks live in **one** `workflow_call` workflow, `checks.yml`, which the three
entry points call rather than copy:

| Workflow | Trigger | What it does |
|---|---|---|
| `pr.yml` | PR into `main` or `production` | The five checks. This is the green light on a PR. |
| `main.yml` | push to `main` | The five checks. **Never installs anything.** |
| `production.yml` | push to `production`, or manual dispatch | The five checks. **No install job**, by ADR 0001 D1. |

Two more workflow files are **not** entry points:

| Workflow | Trigger | What it does |
|---|---|---|
| `pr-closes.yml` | PR into `main` or `production`, including on `edited` | One gate on the PR's closing references. Calls nothing. |
| `pr-dependencies.yml` | PR into `main` or `production`, including on `edited` | One gate: each package new in `pyproject.toml` has its `## Dependency:` section in the PR body. Calls nothing. → ADR 0031, D2. |

**Adding one of the five means editing `checks.yml` and the `## Tooling` block in
`AGENTS.md`, in the same commit.**

Two kinds of check stay out of the five:

- **A check that needs the network or a credential.** `scripts/check_issue_umbrellas.py`
  and `scripts/prompt_audit.py` run on demand. → ADR 0007, D9.
- **A gate that reads the pull request itself.** `pr-closes.yml` and `pr-dependencies.yml`
  keep their own file, trigger and `concurrency` group: `checks.yml` also runs where no PR
  body exists. → ADR 0009, D3.

`pr.yml` triggers on PRs into `main` or `production` only, so stacked work targets `main`.

## Deployment

Only `production` is ever deployed, and by hand; nothing deploys `main`. **Add no
install job.** → ADR 0001, D1; `.claude/skills/promoting-to-production/SKILL.md`.

## Adding a check that touches history

**Never add a check that grades commits already on `main`.** A check scoped to the
commits in a PR is fine.

A check that grades files as they are now is fine **if the change that adds it also
brings those files into shape** — fix first, then check.

## What is deliberately not checked

Adherence: nothing here claims to measure it. A rule that is violated and matters becomes
a hook or a setting, never a better sentence.

`scripts/prompt_audit.py` stays out of the pipeline: a runner has no `claude` binary or
credential, and its report is prose. It runs before a promotion.
→ `.claude/skills/promoting-to-production/SKILL.md`, *Before promoting*, step 4.
