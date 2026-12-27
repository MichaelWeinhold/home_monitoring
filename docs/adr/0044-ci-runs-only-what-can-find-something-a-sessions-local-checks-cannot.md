# 44. CI runs only what can find something a session's local checks cannot

- **Status:** Accepted
- **Date:** 2026-12-27
- **Issue:** #935

In the context of a repository going public, whose sessions run every check before every
push, facing a CI that started eight jobs on every push of a pull request and found
nothing on any pull request a session wrote, we decided for kit ADR 0021's local merge
gate on `main` with the UI's checks in the local list, and CI only on pull requests into
`production`, on pushes to it and on Dependabot's pull requests, in three check jobs, and
against CI on every pull request, going public with CI as it stands, a merge hook with no
required status and a permanent `interim` branch, to achieve a CI whose every run checks a
change on Linux before the Pi receives it or a change no session wrote, accepting the Pi's
host files reaching `main` unparsed until a promotion and a gate that waits on the kit.

## Context

- **ADR 0045 makes this repository public**, Accepted on 2026-12-26, and a public
  repository's runs on standard runners bill nothing (GitHub, *How use of GitHub Actions
  is measured*). The billing problem that opened issue 935 ends there.
- **The operator wants CI useful whatever the billing**: "i found the ci currenlty is
  overboarding anywhay of the billing problem" (issue 935, 2026-12-27).
- **December 1–24 ran 2,591 jobs here for 624 minutes of work**, billed as 2,607 rounded
  minutes, until the account's $18 ran out on 2026-12-24. 2,583 of them took under 60
  seconds, and a push to a pull request started eight. Read from the jobs API.
- **Pull requests rose from 33 in November to 110 in December**, a PR taking 2.04 pushes
  on average, `BEHIND` updates under the strict ruleset among them.
- **No check job failed on a pull request a session wrote.** The only two that caught a
  fault were `frontend` on Dependabot's npm pull requests; the failures from 08:36 on 24
  December were the spent allowance.
- **Four gate failures were real, all `kit / dependencies`**: two on Dependabot's pull
  requests, one on a session's, one on a promotion. The gate scripts find the same when
  run by hand with the pull request number.
- **Kit ADR 0021, Accepted, lets a taking repository gate `main` by a local merge gate**:
  `main-gate = "local"`, `scripts/merge_gate.py` on a clean worktree of the up-to-date
  head, a `local / merge-gate` status `main`'s ruleset requires, and gate callers that run
  only into another branch and on Dependabot's pull requests. It rejects a hook on
  `gh pr merge` with no required status. Its follow-ups are kit issues 142–145, open.
- **The merge gate runs the `## Tooling` block, the secrets check and the three gate
  scripts** (kit ADR 0021, D2), so a check outside the block stays CI's alone.
- **`frontend` and `host-files` are outside the `## Tooling` block**, so today only CI
  runs them.
- **The frontend's checks take about 14 seconds on the operator's Mac**: `npm ci
  --ignore-scripts` 3.6 s, `npm run check` 5.1 s, `npm run build` 5.4 s, timed on
  2026-12-27. Its Node is 26.13.1 against `frontend/.node-version`'s 26.15.1.
- **`host-files` parses with `nft`, `sshd` and Debian's `apt-config`**, and the Mac lacks
  `nft` and `apt-config`. `visudo` runs there, from macOS's own sudo.
- **`main.yml` re-runs `check` on the tree its up-to-date pull request already passed**,
  to save the caches a pull request restores (issues 925, 931; ADR 0025, D4).
- **`pipeline.md`, a kit rule, forbids a check conditional on the changed paths.**

<details><summary>December 1–24, jobs per workflow</summary>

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

### D1 — `main` is guarded by kit ADR 0021's local merge gate

`[tool.agent-kit]` sets `main-gate = "local"`, and `main`'s ruleset requires the
`local / merge-gate` status in place of the CI checks. Everything CI ran on a session's
pull request the gate runs on a clean checkout of the same up-to-date head, and in
December CI found nothing there that the local checks had not.

### D2 — The frontend's install, type check and build are in the `## Tooling` block

The `check` job runs them after its Python steps, and the separate `frontend` job is gone.
The UI then has a check on every push and in the gate, at about 14 seconds on the Mac,
where today a session's pull request into `main` is the first place it is checked.

### D3 — One `host-files` job parses every file the Pi installs by hand

It parses the sudoers allowlist too, so `checks.yml` holds three jobs: `check`,
`host-files` and `secrets`. The allowlist is a host file like the firewall, sshd and apt
policy, parsed on the Debian userland the Pi runs, and a six-second job of its own adds a
status and no signal.

### D4 — CI runs into `production`, on a push to it, and on Dependabot's pull requests

`pr.yml` takes the same `if:` the kit's `sync` writes on the gate callers, `main.yml` is
removed, and `production`'s ruleset requires the CI checks. Everything the Pi receives is
then checked on a clean Linux machine, and so is every change no session wrote, which the
gate also requires green (kit ADR 0021, D4). `outbound-ranges.yml` and
`kit-close-finished-parent.yml` keep their triggers, since no session runs what they do.

## Rejected alternatives

| Option | Why not | Reopens if |
|---|---|---|
| Going public with CI as it stands | the bill goes, and eight jobs on every push stay, which found nothing on a session's pull request | the operator wants CI on every pull request back |
| CI on every pull request, in fewer jobs | about a thousand runs a month to confirm what the gate already ran | a pull request merged through the gate breaks `main` in a way CI would have caught |
| A hook that runs the gate on `gh pr merge`, with no required status | it holds only inside a session; kit ADR 0021 rejected it | a ruleset can no longer require a commit status |
| A permanent `interim` before `main`, with CI into `main` | CI runs twice on each batch, and every issue is closed by hand | never |
| No CI at all, `production` gated locally too | `host-files` needs Linux, and the Pi's input deserves a clean machine | never |
| The gate on the working tree, as the pre-push hook runs | an untracked file or a stale environment passes what the commit fails | never |
| `frontend` kept in CI, run only when `frontend/` changes | `pipeline.md` forbids it, and `main`'s UI would go unchecked until a promotion | the kit allows a path-filtered check |
| The sudoers allowlist parsed in the `## Tooling` block by macOS's `visudo` | the Pi runs Debian's sudo, and `host-files` already parses on Debian | a sudoers fault reaches `production`'s pull request and holds a promotion |
| Keep `main.yml` to save the caches | it runs on a tree already passed, for caches that only promotions and Dependabot then restore | `production`'s `check` job runs past 60 s without them |
| No CI on Dependabot's pull requests | the operator keeps it: a change no session wrote gets a clean machine | Dependabot's runs pass half of what CI runs |
| A monthly minutes budget, measured by a script | a public repository bills nothing | the repository goes private again |
| A self-hosted runner on the Pi | it would run every pull request's code, Dependabot's bumps included, on the production host | never |
| A self-hosted runner on the operator's Mac | CI would wait for the laptop, and run workflow code as the operator's user beside the Keychain | a spare machine exists and CI is still too slow |
| Pay for minutes or raise the spending limit | out of scope: the operator will not pay | never |

## Consequences

- **Good:** every CI run checks a change before the Pi receives it, or a change no
  session wrote; December's volume comes to about 450 runs instead of 2,591.
- **Good:** GitHub still refuses a merge into `main` that skipped the gate, whoever
  merges (kit ADR 0021).
- **Good:** the UI is checked on every push, where today only CI checks it.
- **Good:** should the repository go private again, its CI fits the included minutes.
- **Bad:** a fault in `deploy/nftables`, `deploy/ssh`, `deploy/apt` or the sudoers
  allowlist reaches `main` unparsed, and the pull request into `production` finds it.
- **Bad:** the gate checks the UI on whatever Node the Mac has, 26.13.1 today against the
  pinned 26.15.1; CI on `production` uses the pinned one.
- **Bad:** each push runs the frontend's checks too, about 14 seconds.
- **Bad:** D1 and D4 wait on kit issues 142–145 and a kit tag taken here.
- **Bad:** each merge waits a minute or two for the gate, on the operator's machine.

## Confirmation

- D1: `main-gate` in `[tool.agent-kit]` in `pyproject.toml`, and the `main` ruleset in
  `docs/MANUAL_STEPS.md`.
- D2: the `## Tooling` block in `CLAUDE.md`, and the `check` job in `checks.yml`, which
  `scripts/check_instructions.py` holds equal.
- D3: the `host-files` job in `checks.yml`, and `required-checks` in `pyproject.toml`.
- D4: `pr.yml`, the gate callers `sync` writes, and the `production` ruleset in
  `docs/MANUAL_STEPS.md`.

## Follow-ups

Filed as sub-issues of issue 935.

1. #998: take the kit tag that carries kit issues 142–145 (D1, D4).
2. #999: `main-gate = "local"`, `required-checks` and both rulesets match D1 and D4,
   recorded in `docs/MANUAL_STEPS.md`, with `interim` merged into `main` (D1, D4).
3. #1000: the frontend's checks move into the `## Tooling` block and the `check` job (D2).
4. #1001: the sudoers allowlist is parsed in `host-files`, and the `sudoers` job is gone
   (D3).
5. #1002: `pr.yml` runs only into `production` and for Dependabot, `main.yml` is removed,
   and ADR 0025, D4 is brought up to that (D4).

## Sources

Read on 2026-12-24.

- GitHub, [How use of GitHub Actions is measured](https://docs.github.com/en/billing/concepts/product-billing/github-actions).
- GitHub, [Actions runner pricing](https://docs.github.com/en/billing/reference/actions-runner-pricing).
- GitHub, [Dependabot on Actions](https://docs.github.com/en/code-security/concepts/supply-chain-security/dependabot-on-actions).
- The jobs API of `home_monitoring`, December 1–24, 2026, reconstructed at one rounded
  minute per job.
