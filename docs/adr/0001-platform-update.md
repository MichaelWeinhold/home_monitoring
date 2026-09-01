# 1. Updating the platform on the Pi

- **Status:** Accepted
- **Date:** 2026-09-01
- **Issue:** #12
- **Supersedes:** nothing. First ADR in this repo.

## Context

The Pi is not exposed to the internet and will not be. Deployment today is a human
running `git checkout production && git pull && ./deploy/systemd/install.sh` over
SSH. That has to become a button on the monitoring page that updates the whole
stack — every service and agent — and reports what happened.

Three facts shape the answer:

1. **The pipeline cannot reach the Pi**, and making it able to is the thing being avoided.
2. **The platform is one repo and one language.** Everything is Python and lives here. `RasperyPi` is out of scope — its services are being rebuilt here rather than imported or managed remotely.
3. **The application cannot update itself.** The web server rendering the button is part of the checkout being replaced, and the failure that most needs reporting is "the new version did not come up" — which no dead process can report.

## Decision

### D1 — The Pi pulls; nothing pushes to the Pi

The deployment checkout tracks `production` and updates itself with `git pull`.

A self-hosted runner or a tunnel would work and are rejected on the same ground: a
runner needs a credential whose *purpose* is to execute arbitrary code on the Pi, so
anyone who can push a workflow file owns the device. A pull-based updater needs a
credential that can read one repository. Both are secrets on the same SD card; only
one of them is a remote shell.

### D2 — The version is the tip of `production`

`git rev-parse HEAD` against `origin/production`. No tags, no release artifacts, no
registry. The branch already means "what the Pi runs", and its ruleset blocks force
pushes, so it cannot move backwards underneath the device.

One repo and one language means **one commit is one version of the whole platform**.
Every service moves together, so there is no version skew between components that
talk to each other. If the page wants something friendlier than a short SHA, it shows
the commit subject and date. Tags may be layered on later for display without
changing the mechanism.

### D3 — A systemd target groups the stack; the updater sits outside it

`home-monitoring.target` wants every platform unit. Start, stop and ordering are
declared once in systemd rather than in a list inside a script that drifts.

`systemctl stop` on the target terminates each unit's whole cgroup by default
(`KillMode=control-group`), which satisfies "kill the process, the server and all
subprocesses" with no process hunting.

The updater unit is deliberately **not** part of the target, or it would kill itself.

### D4 — The button writes a marker file; a path unit runs the updater

The web app authenticates the click and writes
`/var/lib/home-monitoring/update-requested`. A systemd path unit watches for it and
starts `home-monitoring-update.service` (oneshot, root). The updater deletes the
marker first, or the path unit retriggers forever.

The marker file is the entire interface between the platform and root. No platform
process gets `sudo`; the web app gets a button, not a shell.

### D5 — The updater is a shell script, installed outside the checkout

Two failure modes drive this, and both are cheap to avoid up front and miserable to
debug later:

- **It must not report through the application.** If the failure alert goes out via the freshly pulled Python, a broken release silences its own alarm. The updater uses `curl` against the Telegram API and has no dependency on the checkout's state.
- **It must not run from a file that `git pull` rewrites.** Bash reads scripts incrementally, so a script replaced mid-execution can misbehave unpredictably. The updater runs from `/usr/local/sbin/`, and refreshing that copy is the *last* step of a successful update.

### D6 — Health is a readiness signal, not process liveness

Every platform unit uses `Type=notify` and sends `READY=1` only once genuinely
initialised — config loaded, state DB open, outbound dependencies answering. The
updater waits on those signals with a timeout longer than one restart cycle.

`systemctl is-active` is wrong twice over: with `Restart=on-failure` and
`RestartSec=10` a crash-looping unit reads as active between attempts, so the
existing `install.sh` check (`sleep 3`, then `is-active`) would call a broken release
healthy; and a process can run while being useless.

**Any unit failing readiness fails the whole update.** A half-updated stack is the
state hardest to reason about later.

This is the same question #7 asks about service health. It is built once, as a
platform concern, and both the updater and the registry read it.

### D7 — `revert_on_failure` defaults to `false`

```toml
[update]
revert_on_failure = false
```

**`false` — stay broken, loudly.** No rollback. The report is written to the status
record and sent to Telegram, and the broken state is left intact for diagnosis
rather than hidden behind a rollback that destroys the evidence.

"Stay in that state" does not happen by itself, so the updater must also:

- **stop the failed units** rather than let them crash-loop, since `Restart=on-failure` would otherwise fill a `/var/log` that is Log2Ram-backed and small;
- **disable them**, so `WantedBy=` does not start a known-broken version again on the next reboot, until the state is cleared.

**`true` — roll back.** `git reset --hard <recorded commit>`, `uv sync --frozen`,
restart the target, re-run the readiness wait, and report both the original failure
and whether the rollback itself worked.

### D8 — Failures go to Telegram; successes go to the page

The click kills the server that served the page, so the UI must show the update as
in-flight, survive the disconnect, and read the outcome from the status record on
reconnect. Telegram is the channel that still works when the stack does not come
back at all.

Success is reported on the page only. An alert channel that also fires on success is
one you learn to ignore, and this one has to be trusted at the exact moment the UI is
unreachable.

Platform alerting is its own component with its own bot token — see #21. It is not
the briefing agent's bot, because a broken agent config must not take alerting down
with it.

### D9 — Logs go to journald

The requirement is per-service logs *and* one combined view. Under journald both come
from one store, because every line is already labelled with the unit that produced
it — `journalctl -u a -u b -f` merges in timestamp order with nothing collected or
shipped.

For the UI, `-o json` gives structured records with `_SYSTEMD_UNIT`, priority and
timestamps; `--since`/`--until`, `-p`, and `-f` cover the rest. Journald **cursors**
(`--after-cursor`) are the right primitive for "load more" and for resuming a live
tail after a reconnect.

Three settings are required or this does not work:

- Remove `StandardOutput=append:/var/log/briefing-agent/agent.log` from the unit. It writes to a file, so the agent is not in the journal at all today.
- `LogRateLimitIntervalSec=0` on platform units. Journald drops messages per service beyond 1000–10000 per 30s, and a crash-looping service after a bad update is both the high-volume case and the case being investigated.
- `SystemMaxUse=` sized against the Log2Ram volume, since `/var/log/journal` lives on it.

### D10 — Confinement comes from systemd, not containers

Every platform unit sets `NoNewPrivileges=`, `ProtectSystem=strict`, `ProtectHome=`,
`PrivateTmp=`, a restricted `CapabilityBoundingSet=`, and `ReadWritePaths=` limited to
its state and log directories. For a Python service this is close to
container-equivalent confinement without the layer, and it matters because this
platform runs a process that can send mail as the account owner.

### D11 — The credential is a read-only deploy key

An SSH key on the Pi registered against this repository, read-only. Repo-scoped by
construction, cannot reach the REST API, and does not expire, so there is no
rotation step.

### D12 — Concurrency is refused, not queued

No update while a briefing is running, and no two updates at once. The oneshot unit
serialises the second; the first needs an explicit check.

## Consequences

**What gets easier.** No build step on the device, no registry, no image credential,
no artifact to publish. The manual deploy command disappears. `deploy/systemd/install.sh`
is reduced to first-time bootstrap or retired.

**What we now own.** Recording the rollback commit and the revert path are code we
write and test, rather than behaviour inherited from a tool.

**Atomicity has a window.** `git pull` is close to atomic; `uv sync` is not, since it
mutates `.venv` in place, so a failure there leaves new code against old
dependencies. That is exactly what D7's `true` branch recovers from. Closing the
window entirely would need `git worktree` per version plus a `current` symlink — and
that variant would force `config.toml` and `.env` out of the checkout, which is real
cost for a problem that already has a recovery path.

**Config is untouched.** `config.toml` and `.env` are gitignored and live in the
checkout root, which never moves. `git pull` leaves them alone.

**Blast radius on compromise.** The Pi holds a read-only deploy key and a Telegram
bot token. Neither can write to the repository or act on the GitHub account.

**Dependencies.** D6 shares the readiness contract with #7. D4 and D8 need the
frontend from #8 for the button and the log views. D8 needs #21 for platform
alerting. The updater itself depends on none of them and can be built and tested
first by touching the marker file by hand.

## Alternatives considered

**OCI images via Podman Quadlet and GHCR.** The stronger design *when there is more
than one language or more than one repo*: `podman auto-update` supplies digest-based
version identity, atomic swap and automatic rollback without writing any of it, and
Quadlet keeps it systemd-native. Rejected because the composition argument was the
whole case for it, and the platform is now single-language and single-repo. Its costs
were real: Dockerfiles, arm64 image builds, a config-image workaround to deliver
Quadlet files (auto-update updates images, not unit definitions), an image retention
policy that must not disarm rollback, and a GHCR credential that must be a **classic
PAT** — account-wide, because fine-grained tokens do not support the container
registry at all. A monorepo pull also gives lockstep versioning that independently
tagged images cannot.

**Revisit if** a second language enters the platform, or if services need genuinely
independent lifecycles. Running one off-the-shelf container beside systemd services —
a metrics store, a dashboard — requires none of this.

**Release artifacts** (tarball or wheel attached to a GitHub Release). Nothing is
compiled and `uv.lock` is already in the repo, so the artifact is a worse copy of
what `git pull` provides. Versioned release directories were also the only reason
config would have had to move out of the checkout. Downloading release assets from a
private repo additionally requires a PAT, because deploy keys authenticate git
transport only — so it forced the weaker credential too.

**k3s with Flux or Argo.** The textbook GitOps answer and genuinely self-healing. On
a single node it is a control plane to babysit for benefits that need a fleet.

**bootc / image mode.** The whole OS as an OCI image, atomic at machine level, with
working Fedora and AlmaLinux Pi images. Rejected because it means replacing Raspberry
Pi OS, rebooting for every update, and making the entire machine the unit of change.

**Signed provenance.** `actions/attest` is public-repos-only on Free, Pro and Team;
private repositories need Enterprise Cloud. Not available at this tier. Under D1 it
matters less — the commit is what the branch ruleset already protects.
