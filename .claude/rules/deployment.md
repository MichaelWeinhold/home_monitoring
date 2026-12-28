---
paths:
  - ".github/workflows/**"
---

# Deployment and the `production` branch

The kit's `pipeline.md` holds the shared pipeline rules; this file holds what this
repository adds to them.

## Two more entry points

| Workflow | Trigger | What it does |
|---|---|---|
| `production.yml` | push to `production`, or manual dispatch | The checks. **It runs the checks only**, never an install job, by ADR 0001 D1. |
| `outbound-ranges.yml` | Mondays, or manual dispatch | `scripts/check_outbound_ranges.py`: fails, naming the unit and the prefix, when a range the registry pins differs from its source. It needs the network, so it gates no PR. → ADR 0043, D4. |

`pr.yml` triggers on PRs into `main` or `production` only, so stacked work targets `main`.
The kit's gates run on a PR into either.

The `host-files` job parses every file the Pi installs by hand on Debian's userland: the
firewall, the sshd hardening, the apt policy, and with `visudo -c -f` each file in
`deploy/sudoers/` and `addons/*/deploy/sudoers/` that starts `0`. **Add a new host file's
parser there**, never in a job of its own or in the `check` job, whose steps are compared
to the `## Tooling` block of `CLAUDE.md` for equality. → ADR 0044, D3; ADR 0018, D5.

The `check` job installs, type-checks and builds `frontend/` with the last three Tooling
lines, after a setup step that installs Node from `frontend/.node-version`.
→ ADR 0044, D2.

## Deployment

Only `production` is ever deployed, and by hand; nothing deploys `main`. **Add no
install job.** → ADR 0001, D1; `.claude/skills/promoting-to-production/SKILL.md`.

`scripts/prompt_audit.py` stays out of the pipeline: a runner has no `claude` binary or
credential, and its report is prose. It runs before a promotion. → ADR 0003, D9.
→ `.claude/skills/promoting-to-production/SKILL.md`, *Before promoting*, step 4.
