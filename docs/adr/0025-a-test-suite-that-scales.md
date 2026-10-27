# 25. The suite runs in parallel and in random order from now on, and sharding is a configuration change waiting for its threshold

- **Status:** Accepted
- **Date:** 2026-10-27
- **Issue:** #522

## Context

#522 asks how the test suite keeps from becoming CI's bottleneck as agents keep adding tests:
how others do it, which tests are useless or duplicates, and how the suite runs as fast as
possible. The operator's clarification sets the bar: **adopt the approach that scales now, as the
base, so nothing has to be migrated later** — not the one that is good enough at today's size.

### What exists, measured 2026-10-27 on `origin/main`

- **1,478 collected tests** in 74 files, from 1,138 test functions and 124 `parametrize` sites.
- **Growth:** 109 test functions on main on 2026-09-27, 787 on 2026-10-13, 1,138 on 2026-10-27 —
  about a thousand a month, and the rate has not slowed.
- **Serial cost is about 13 ms a test.** `uv run pytest` takes 18.8 s on an 8-core Mac. The
  slowest test takes 0.31 s; the slow end is `test_sentinel_service.py`, the subprocess-stop tests
  in `test_journal.py`, and `test_git_commit_guard.py` and `test_next_issue.py`, which run real
  `git`. Time is spread across the suite, not in a few slow tests.
- **CI:** `checks / check` took 30–43 s over the last eight green PR runs: Test 15–20 s, mypy
  6–12 s, every other step under 3 s. The five checks run one after another in one job, on every
  PR and every push to `main` and `production`.
- **The runner has 2 vCPUs.** The repository is private, and a standard private `ubuntu-24.04`
  runner is 2 vCPU / 8 GB.
- **mypy has no cache in CI.** Locally it takes 5 s cold and under 1 s warm.
- **Two couplings constrain any change.** The ruleset requires the status `checks / check` by
  name, and `scripts/check_instructions.py` requires the `check` job's run steps to equal
  `AGENTS.md`'s Tooling block.

### What the suite does in parallel, measured the same day

| Run | Wall time |
|---|---|
| serial (`-n 0`) | 18.8 s |
| `-n 2` | 9.4 s |
| `-n 4` | 7.7 s |
| `-n 8` | 8.5 s |
| `-n 4 --dist worksteal` | 6.3 s |
| `-n 4`, random order, seeds 1, 2, 3 | 9.7 s, 7.2 s, 6.2 s — all green |
| `-n 8 --dist worksteal`, random order, `--timeout=5` | 7.0 s — all green, slowest 0.29 s |

**The suite is already isolated.** Every test passes under four and eight workers and in three
random orders. Tests use `tmp_path`, none binds a fixed port, and the long `sleep`s are in tasks
that get cancelled or in subprocesses the test kills. Two workers halve the time, which is what
the CI runner has. Beyond four workers on 1,478 tests, start-up costs more than the extra workers
save.

### How comparable projects do it

They use two independent levers, usually in this order:

1. **Parallelise within the machine** with `pytest-xdist`, and keep tests order-independent so
   that stays safe — `pytest-randomly` is the usual guard.
2. **Shard across machines** once one machine is not enough: a CI matrix of N jobs, each running
   one slice split by recorded durations (`pytest-split`), or by xdist's own grouping.

A third lever, **running only the tests a change affects** (`pytest-testmon` and similar
coverage-based selectors), is common locally and rare as a merge gate, for the reasons in
*Alternatives considered*.

## Decision

### D1 — Every run is parallel, on as many workers as the machine has

`pytest-xdist` becomes a dev dependency, and `pyproject.toml`'s pytest `addopts` gains
`-n auto --dist worksteal`. `auto` gives two workers on the CI runner and one per core locally;
`worksteal` evens out the uneven files. `-n 0` turns it off to debug one test.

The flags go in `addopts`, not on the command line, so `uv run pytest` reads the same in
`AGENTS.md` and in `checks.yml` and the parity check stays as it is.

### D2 — Every run is in random order, and an order-dependent test is a bug

`pytest-randomly` becomes a dev dependency and is on by default. Each run prints its seed, and
`--randomly-seed=<n>` replays it. A test that fails under one order is
fixed, never pinned to an order. A `pytest -p no:randomly` run is for debugging only.

This is the decision that removes any later migration. Sharding (D5) only adds CI configuration
on top of tests that run in any order, on any worker, in any process. **D1 and D2 enforce that
from now on, from the first test that would break it.**

### D3 — A test that runs longer than 5 s fails

`pytest-timeout` becomes a dev dependency, with `timeout = 5` in the pytest configuration. That
is sixteen times the slowest test today, measured with all eight cores loaded, so a pass never
sits near the limit. A test that hits it either hangs or waits on a real clock; both are fixed
with a fake clock or a cancelled task, as the suite already does elsewhere. A hang then fails one
test with its traceback instead of running out the job's 10-minute `timeout-minutes`.

`--durations=10` joins `addopts`, so every run, local and CI, lists the ten slowest tests.

### D4 — CI caches mypy's cache

`checks.yml`'s `check` job restores and saves `.mypy_cache` with `actions/cache`, keyed on
`uv.lock` and the mypy configuration, and falls back to the last cache for the branch and then for
`main`. That is a step outside the run steps, so the parity check does not see it. It takes 5–11 s
off every run, and mypy's own cache invalidation keeps the result correct.

### D5 — Shard the tests across CI jobs when the Test step passes 60 s

When the `Test` step of `checks / check` takes more than 60 s on a green run on `main`, the tests
move into their own job: a matrix of N shards split by `pytest-split` from a committed
`.test_durations` file, each shard still on D1's workers. The `check` job keeps the other four
checks and `checks / check` keeps its name; the ruleset gains one required status, the
aggregated result of the shards.

Until then, sharding costs more than it saves. Every job pays 5–8 s of setup and sync before its
first test, and at today's size the whole parallel suite on two workers is around 10 s. The
threshold is about four times today's Test step, which the growth rate reaches in months, not
years.

What is decided now is the shape, so reaching the threshold is a configuration change: D1 and D2
make every test shardable, and the job split is described here. Nothing in a test file changes.

### D6 — A test that adds nothing is deleted, and tests that differ only in data are merged

Pruning is a matter of clarity, not speed. Time is spread evenly at about 13 ms a test, so
deleting even a tenth of the suite saves under 2 s of serial time, less than one extra worker.
It is still done, by criteria that can be checked:

- **Useless:** a test that contains no `assert` and no `pytest.raises`; or a test that checks
  only third-party behaviour — pydantic, the standard library — and none of ours.
- **Duplicate:** two or more tests in one module whose bodies are the same once literals are
  replaced by placeholders. They become one `parametrize`d test.
- **Candidate, decided by reading it:** a test whose covered lines (from `coverage` with
  per-test contexts) are a subset of another test's in the same module, asserting on the same
  function.

The first two are mechanical. A script under `scripts/` produces the list, and the pruning pass
works through it. The third is a report, not a rule: a subset of coverage can still assert
something the larger test does not.

## Follow-ups

Filed under #522:

- #528 — parallel, random-order runs, a per-test timeout and durations as the default (D1–D3).
- #529 — cache mypy's cache in CI (D4).
- #530 — an audit script for useless and duplicate tests, and the pruning pass it drives (D6).

D5 is not filed: it is a threshold, and the issue that crosses it carries the work.

## Consequences

- `uv run pytest` runs the suite on every core, in a new order each time. A red that does not
  reproduce is replayed with the seed the run printed; it is never retried until green.
- A newly written test that shares state, depends on order, or waits on a real clock fails at
  once in its own PR, not later when it is harder to find.
- Debugging one test pays xdist's start-up of about a second; `-n 0` avoids it.
- The CI `check` job should drop from 30–43 s to roughly 15–25 s. That is an estimate from
  the two-worker local time and the cache; the follow-up's PR measures it.
- Three dev dependencies are added: `pytest-xdist`, `pytest-randomly`, `pytest-timeout`. None
  reaches the Pi's runtime.

## Alternatives considered

**Test-impact selection as the merge gate** (`pytest-testmon`, coverage-based selection).
Rejected. A green result would then mean "the tests the database picked passed", and the database
is a cache that can go stale: a change in a data file, a config default or an instruction file
— which `test_check_instructions.py` and `test_manual_steps_headings.py` read — leaves no
coverage trace. That contradicts *CI confirms a green result, never discovers it*. testmon also
does not support xdist, so it would replace D1 rather than add to it. *Reopens* if the full suite
passes 5 minutes even when sharded, and only as a fast pre-pass ahead of a full run, never in
place of one.

**Path filters that skip tests for documentation-only changes.** Rejected. Several tests read
documents (`AGENTS.md`, `docs/MANUAL_STEPS.md`, the rules and skills), so "documentation only" is
not "no test affected". A required check skipped by a path filter also stays pending and blocks
the merge unless a second workflow reports a stand-in status. *Reopens* if documentation-only PRs
are a majority and the full check job passes 2 minutes.

**Splitting the five checks into parallel jobs now.** Rejected for now. After D1 and D4, the
non-test steps total about 3 s, so running them beside the tests saves less than the 5–8 s of
setup the second job costs. It also changes the parity check's single-job assumption. D5 does
this split when it pays.

**Sharding now (D5 today).** Rejected for now. It is a cost with no gain at 10 s of parallel
test time, and choosing it later needs no test changes, because D1 and D2 are what make it safe.
*Reopens* at D5's threshold.

**Larger runners.** Rejected. A 4- or 8-core runner is billed per minute on a private repository,
and sharding on standard runners buys the same parallelism within the included minutes.
*Reopens* if sharding's setup overhead per job comes to dominate the shards' test time.

**A whole-suite time budget that fails CI.** Rejected. Wall time on a shared runner varies by
±30 % between identical runs (15–20 s above), so a budget tight enough to matter flakes. The
per-test limit (D3) and the D5 threshold catch the same drift without flaking.

**`-n 4` fixed instead of `-n auto`.** Rejected. On the 2-vCPU runner, four workers oversubscribe
the CPU, and a machine with more cores than four gets no benefit. *Reopens* if `auto` measurably
loses to a fixed count on the runner.

**`--dist load` (xdist's default).** Rejected. `worksteal` was 1.4 s faster at four workers,
because the slow files rebalance rather than holding one worker.

## Sources

- Measurements above: this repository, 2026-10-27, `origin/main`, and the timings of the last
  eight green `checks / check` runs on PRs.
- GitHub, *Supported runners and hardware resources* — standard private Linux runner, 2 vCPU.
  <https://docs.github.com/en/actions/reference/runners/github-hosted-runners>
- `pytest-xdist` documentation — `-n auto`, `--dist worksteal`.
  <https://pytest-xdist.readthedocs.io/>
- `pytest-randomly`. <https://pypi.org/project/pytest-randomly/>
- `pytest-timeout`. <https://pypi.org/project/pytest-timeout/>
- `pytest-split` — duration-based sharding across CI jobs.
  <https://pypi.org/project/pytest-split/>
- `pytest-testmon` — coverage-based selection; xdist not supported.
  <https://pypi.org/project/pytest-testmon/>
