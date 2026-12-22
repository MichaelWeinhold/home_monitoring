# 1. Updating the platform on the Pi

- **Status:** Proposed
- **Date:** 2026-12-22
- **Issue:** #12; D6's readiness under #248; the rewrite under #772
- **Supersedes:** nothing. First ADR in this repo.

## Context

The Pi is not exposed to the internet and will not be. Updating it means getting new
code onto the device and bringing every service and agent back up on it: a human runs
`git checkout production && git pull && ./deploy/systemd/install.sh` over SSH, per
`.claude/skills/promoting-to-production/SKILL.md`.

Three facts shape the answer:

1. **The pipeline cannot reach the Pi**, and making it able to is the thing being avoided.
2. **The platform is one repo and one language.** Everything is Python and lives here. `RasperyPi` is out of scope — its services are being rebuilt here rather than imported or managed remotely.
3. **The platform cannot update itself, and is not given the means to try.** The web server is part of the checkout being replaced, so a process inside the stack cannot stop that stack, pull over its own code and still be there to report what happened. The update is a human's action from outside the stack — the only privileged path onto the Pi is the one `docs/adr/0004-pi-access.md` decides, and no platform process holds it.

## Decision

**Decision numbers are not reused**, so a gap in the sequence below is
deliberate: the other ADRs, `docs/ARCHITECTURE.md` and
`.github/workflows/production.yml` all cite these by number.

### D1 — The Pi pulls; nothing pushes to the Pi

The deployment checkout tracks `production` and updates itself with `git pull`.

A self-hosted runner or a tunnel would work and are rejected on the same ground: a
runner needs a credential whose *purpose* is to execute arbitrary code on the Pi, so
anyone who can push a workflow file owns the device. A pull needs a credential that can
read one repository. Both are secrets on the same SD card; only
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

### D3 — A systemd target groups the stack

`home-monitoring.target` wants every platform unit. Start, stop and ordering are
declared once in systemd rather than in a list inside a script that drifts.

`systemctl stop` on the target terminates each unit's whole cgroup by default
(`KillMode=control-group`), which satisfies "kill the process, the server and all
subprocesses" with no process hunting.

### D6 — Health is a readiness signal, not process liveness

Every long-running platform unit uses `Type=notify` and sends `READY=1` only once
genuinely initialised — config loaded, state open, and the outbound dependencies it
cannot work without answering. Which dependencies those are is read per unit:

- `briefing-agent` sends it once its state is open and Telegram answers `getMe`.
- `platform-ui` sends it once it is listening. The broker is **not** a readiness
  dependency of the UI: the UI is where a dead broker is diagnosed — it serves the log
  view and says the bus is unreachable — so withholding readiness would turn a broker
  outage into a UI outage.

A deploy waits on those signals rather than calling the stack up because the processes
exist. The wait is `systemctl restart` itself, which for a `Type=notify` unit blocks
until `READY=1` and fails if the unit exits or exceeds `TimeoutStartSec=90`, longer than
one `RestartSec=10` cycle.

**A oneshot has no readiness.** It runs to an end, so its health is its exit code, and
for one a timer starts, the sentinel's limit on the timer's last trigger says when it
stopped firing (ADR 0010 D2).

`systemctl is-active` is wrong twice over: with `Restart=on-failure` and
`RestartSec=10` a crash-looping unit reads as active between attempts, so the
existing `install.sh` check (`sleep 3`, then `is-active`) would call a broken release
healthy; and a process can run while being useless.

**Any unit failing readiness fails the deploy.** A half-updated stack is the state
hardest to reason about later, and `promoting-to-production` answers a failed install
by rolling back to the previous `production` commit rather than leaving it standing.

This is the same question #7 asks about service health. It is built once, as a
platform concern, and both the deploy check and the registry read it.

### D9 — Logs go to journald

The requirement is per-service logs *and* one combined view. Under journald both come
from one store, because every line is already labelled with the unit that produced
it — `journalctl -u a -u b -f` merges in timestamp order with nothing collected or
shipped.

For the UI, `-o json` gives structured records with `_SYSTEMD_UNIT`, priority and
timestamps; `--since`/`--until`, `-p`, and `-f` cover the rest. Journald **cursors**
(`--after-cursor`) are the right primitive for "load more" and for resuming a live
tail after a reconnect.

Three things are required or this does not work:

- Remove `StandardOutput=append:/var/log/briefing-agent/agent.log` from the unit. It writes to a file, so the agent is not in the journal at all today.
- `LogRateLimitIntervalSec=0` on platform units. Journald drops messages per service beyond 1000–10000 per 30s, and a crash-looping service after a bad update is both the high-volume case and the case being investigated.
- A journal that outlives the boot it records. It is volatile, in `/run/log/journal`, and
  is snapshotted every four hours and archived at every orderly shutdown (ADR 0011). There
  is no Log2Ram on this host, so no `SystemMaxUse=` is sized against one.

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

## Consequences

**What gets easier.** No build step on the device, no registry, no image credential, no
artifact to publish. `deploy/systemd/install.sh` stays the install step rather than
becoming first-time bootstrap.

**Atomicity has a window.** `git pull` is close to atomic; `uv sync` is not, since it
mutates `.venv` in place, so a failure there leaves new code against old dependencies.
The recovery is the one `promoting-to-production` already prescribes — roll back to the
previous `production` commit rather than leave a release half-applied. Closing the window
entirely would need `git worktree` per version plus a `current` symlink, and that variant
would force `config.toml` and `.env` out of the checkout, which is real cost for a problem
that already has a recovery path.

**Config is untouched.** `config.toml` and `.env` are gitignored and live in the
checkout root, which never moves. `git pull` leaves them alone.

**Blast radius on compromise.** The Pi holds a read-only deploy key and a Telegram
bot token. Neither can write to the repository or act on the GitHub account.

**Dependencies.** D6 shares the readiness contract with #7. D9 is what ADR 0005 D4
builds the log view and its resume-after-disconnect on. Nothing here waits on the UI.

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
