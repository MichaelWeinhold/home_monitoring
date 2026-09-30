---
paths:
  - ".github/workflows/**"
---

# The pipeline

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

## One file, three entry points

They live in **one** file, `checks.yml`, which is a `workflow_call` reusable
workflow. The three entry points call it rather than copying it, so they cannot
drift apart:

| Workflow | Trigger | What it does |
|---|---|---|
| `pr.yml` | PR into `main` or `production` | The four checks. This is the green light on a PR. |
| `main.yml` | push to `main` | The four checks. **Never installs anything.** |
| `production.yml` | push to `production`, or manual dispatch | The four checks. The install job is commented out pending #12. |

**Adding a check means editing `checks.yml`.** Adding it to one entry point and
not the others is the mistake this split exists to prevent.

`pr.yml` triggers on PRs into `main` or `production` only, so a PR based on
another feature branch runs nothing. Stacked work targets `main`.

## Deployment

Deployment belongs to `production.yml` alone. That is what makes `main` safe to
merge into while the Pi keeps running the previous release.

The install job stays commented out until #12 answers how a pipeline reaches a
Pi that is not exposed to the internet. A deploy step that cannot reach the Pi
would hold `production` red, and a permanently red `production` is worse than no
automation at all.

## Adding a check that touches history

Do not add a check that grades commits already on `main`. The history predates
the current conventions, so such a check turns `production` red over commits
nobody can now rewrite. A check scoped to the commits in a PR is a different
thing and is fine.
