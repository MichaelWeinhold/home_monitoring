---
paths:
  - ".github/workflows/**"
---

# The pipeline

Five steps are **mandatory** in CI — lint, format, type check, test and
instruction files. They run on every PR into `main` or `production` and on every
push to either.

The commands are the `## Tooling` block in `AGENTS.md`, and the `check` job in
`checks.yml` must run exactly those five in that order after its
`uv sync --locked`. That is not a convention to remember:
`scripts/check_instructions.py` compares the two lists for **equality** and
fails on any difference, so a flag added on one side has to be added to the other
or dropped. A prefix comparison would have accepted
`uv run pytest --ignore=tests/test_x.py` as agreeing with `uv run pytest`.
→ ADR 0009, D2 and D4.

None of the five may be skipped, marked `continue-on-error`, or made conditional
on the changed paths. A red pipeline blocks the feature.

## What the job stands on is pinned

Three things in `checks.yml` are deliberately exact, and a change that loosens
one of them undoes the reason it is there:

- **`runs-on: ubuntu-24.04`, never `ubuntu-latest`.** That label moves to each
  new Ubuntu release. Take a new image in a pull request, where it is confirmed,
  rather than on the morning it ships.
- **Every action is a commit SHA with the version in a trailing comment.** A tag
  can be moved to another commit; a SHA cannot. Dependabot's `github-actions` ecosystem
  bumps a SHA pin and rewrites the comment, so this costs nothing to keep.
- **`uv sync --locked`, never a bare `uv sync`.** `deploy/systemd/install.sh`
  installs the Pi with `uv sync --frozen`, so a `pyproject.toml` edit pushed
  without a relock has to redden a pull request here. A bare `uv sync`
  re-resolves on the runner, goes green, and leaves the failure to be discovered
  during a promotion instead. → #16.

The `secrets` job keeps no list of its own. It pipes `git ls-files` through
`git check-ignore`, so `.gitignore` is the single statement of what must never
be tracked and the workflow cannot fall behind it.

## One file, three entry points

They live in **one** file, `checks.yml`, which is a `workflow_call` reusable
workflow. The three entry points call it rather than copying it, so they cannot
drift apart:

| Workflow | Trigger | What it does |
|---|---|---|
| `pr.yml` | PR into `main` or `production` | The five checks. This is the green light on a PR. |
| `main.yml` | push to `main` | The five checks. **Never installs anything.** |
| `production.yml` | push to `production`, or manual dispatch | The five checks. **No install job**, by ADR 0001 D1. |

A fourth workflow file exists and is **not** an entry point:

| Workflow | Trigger | What it does |
|---|---|---|
| `pr-closes.yml` | PR into `main` or `production`, including on `edited` | One gate on the PR's closing references. Calls nothing. |

**Adding one of the five means editing `checks.yml` and the `## Tooling` block in
`AGENTS.md`, in the same commit.** Adding it to one entry point and not the
others is the mistake the split above exists to prevent; the equality assertion
is what now makes the second half of it unskippable.

That sentence is about **the five mandatory offline checks**, and two other kinds
of check are deliberately not among them:

- **A check that needs the network or a credential.**
  `scripts/check_issue_umbrellas.py` and `scripts/prompt_audit.py` run on demand,
  because a check that fails on a plane is a check that gets commented out.
  → ADR 0007, D9.
- **A gate that reads the pull request itself.** `pr-closes.yml` gets its own
  file because `checks.yml` is also called by `main.yml` and `production.yml`,
  where no PR body exists, and because it needs `edited` in its trigger — on
  `pr.yml` that would re-run all five offline checks every time a description is
  corrected. It keeps its own `concurrency` group for the same reason: `pr.yml`
  cancels in progress, and a shared group would have the two cancel each other.
  → ADR 0009, D3.

`pr.yml` triggers on PRs into `main` or `production` only, so a PR based on
another feature branch runs nothing. Stacked work targets `main`.

## Deployment

Deployment belongs to `production.yml` alone. That is what makes `main` safe to
merge into while the Pi keeps running the previous release.

There is no install job and none is pending. ADR 0001 D1 rejects anything whose
purpose is to execute code on the Pi from the pipeline, so the install is run by
hand through `.claude/skills/promoting-to-production/SKILL.md`. A deploy step
that cannot reach the Pi would hold `production` red, and a permanently red
`production` is worse than no automation at all.

## Adding a check that touches history

Do not add a check that grades commits already on `main`. The history predates
the current conventions, so such a check turns `production` red over commits
nobody can now rewrite. A check scoped to the commits in a PR is a different
thing and is fine.

The instruction-file check is the safe shape of the same idea: it grades the
files as they are now, and they were brought into shape in the same series of
changes that added it. That ordering is the whole difference — fix first, then
check, never the reverse.

## What is deliberately not checked

Adherence. No public evidence links the structure of an instruction file to the
number of rule violations, so nothing here claims to measure it. A rule that is
violated and matters becomes a hook or a setting, never a better sentence.

`/doctor prompt-audit` finds contradictions between instruction files, and
`scripts/prompt_audit.py` runs it. It stays out of this pipeline: a runner has
no `claude` binary and no credential to give one, and the report is prose
carrying `High`, `Medium` and `Low` confidence, so a job that reddened `main`
over a `Low` flag would be the adherence grade this section refuses. It runs
before a promotion instead. → `.claude/skills/promoting-to-production/SKILL.md`,
*Before promoting*, step 4.
