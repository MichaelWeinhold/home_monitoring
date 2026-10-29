# 30. A capability is available when the profile allows it and a probe finds it on the host

- **Status:** Accepted
- **Date:** 2026-10-29
- **Issue:** #590
- **Supersedes:** the sentence in README *Capabilities* that availability "comes from the
  profile, not from probing the host". The profile stays a gate; it is no longer the only
  one.

## Context

#575's Stage 2 re-examined architecture rule 8 and amended it. The operator asked whether
the platform could check that the things are present on the Pi, "so that it is not just
another way of saying is-this-production" (2026-10-29).

### What exists, read on `origin/main` at `55a3794`

- `home_platform.capabilities.HOSTS` maps each of `pi_hardware`, `systemd`, `packages` and
  `network` to `{PRODUCTION}`. `available()` is `profile in HOSTS[capability]`, so
  `require()` is the same test as `profile.is_production`.
- 23 call sites `require()` a capability: `host`, `metrics.sampler`, `sleep.enactor` and
  `ui.history` ask for `pi_hardware`; `systemd`, `clock`, `journal`, `boots`, `sentinel` and
  the UI's journal and boot pages ask for `systemd`; `updates.reader` asks for `packages`;
  `wifi.recover` asks for `network`. Seven `check-config` commands print `describe(profile)`,
  and `pi-wifi check-config` branches on `available(Capability.NETWORK, ...)`.
- A missing thing on the Pi is found only by the read that fails afterwards: a
  `FileNotFoundError` from `/sys`, or an `OSError` from `subprocess.run` naming a binary.
  Each caller wraps that in its own error, so the message names the read, not the absence.
- 21 test modules use `Profile.PRODUCTION`. Their reads are pointed at `tmp_path` and their
  commands are faked; none depends on the host the test runs on.

### What the Pi has, read 2026-10-29 at 15:11 CET

After a 7/7 preflight against `rp5`, with `/srv/home_monitoring` clean at `fe85555`:

- `/proc/device-tree/model` reads `Raspberry Pi 5 Model B Rev 1.1`, and is readable by all
  six unit users (`sudo -n -u <user> test -r`). No unit sets `ProcSubset=`, `ProtectProc=` or
  `PrivateDevices=`, so the sandbox does not hide it.
- `/run/systemd/system` is a directory, which is systemd's own test for "booted with
  systemd" (`sd_booted(3)`).
- `/sys/class/thermal/thermal_zone0/temp` exists.
- `systemctl`, `journalctl`, `apt`, `dpkg-query`, `rpi-eeprom-update` and `nmcli` are all on
  `PATH` under `/usr/bin`. `timedatectl`, which `clock` runs, ships with systemd and was not
  read separately.

## Decision

### D1 — The probe adds to the profile; it never replaces it

`available(capability, profile)` is true only when the profile allows the capability
**and** the probe finds it on this host. The profile is asked first, so a development run
never probes.

A Linux development laptop has systemd, `/proc` and often `nmcli`. Probing alone would make
its CPU temperature and its unit list readable from a development run, and the dashboard
would show figures that are real but not the Pi's — plausible and wrong, which is what rule 8
exists to forbid. The probe answers "is it there"; the profile still answers "is this the
deployed system". Developing *on* the Pi keeps reporting every capability unavailable.

### D2 — Each capability probes what its callers use, by looking, never by running it

| Capability | Present when |
|---|---|
| `pi_hardware` | `/proc/device-tree/model` starts with `Raspberry Pi`, and the thermal zone `host.THERMAL_ZONE` exists |
| `systemd` | `/run/systemd/system` is a directory, and `systemctl`, `journalctl` and `timedatectl` are on `PATH` |
| `packages` | `apt`, `dpkg-query` and `rpi-eeprom-update` are on `PATH` |
| `network` | `nmcli` is on `PATH` |

A probe is a `stat`, a `shutil.which` or the read of the one short model file. It starts no
process, opens no socket and writes nothing. Each probe returns the first thing it found
missing, as a sentence, so the absence can be named (D4).

The paths are OS interface paths, written in `capabilities` beside the probe, which rule 5
allows (#591).

### D3 — A probe runs once per process, on the first question about its capability

The answer is cached for the life of the process. A binary or a device that appears or
disappears while a unit runs is a change to the host, and a deploy restarts every unit; a
oneshot such as `pi-wifi` probes afresh on every run.

The cache is the probe's, not the caller's, and tests replace it: a fixture sets the probe's
answers, so a test under `Profile.PRODUCTION` passes on a CI runner and on a Mac alike, and
a test of a missing capability says which one is missing rather than relying on the host.
No test may depend on the host it runs on.

### D4 — The error and `check-config` say which gate refused

`require()` raises `CapabilityError` in both cases, never a default, and says which gate
refused:

- the profile: `pi_hardware needs the Raspberry Pi, but the profile is development on
  Darwin` — as today;
- the probe: `pi_hardware is missing on this host: /proc/device-tree/model does not name a
  Raspberry Pi`.

`describe(profile)` gives each capability one of three answers — `yes`, `no` (the profile
refuses it) and `missing` (the profile allows it and the host lacks it, followed by the
probe's sentence). `check-config` prints that line as it does now and still exits `0` on a
`missing`, because no unit uses every capability and the registry does not record which one
a unit needs; the call that needs it raises with the probe's sentence the first time it is
made. A UI page shows that sentence where it shows "needs the Pi" today.

### D5 — Rule 8 and README *Capabilities* are replaced, not annotated

When the implementation merges, in the same pull request:

- **Rule 8** in `AGENTS.md` reads: *"Put anything only the Pi can do behind a `Capability`.
  Hardware reads and `systemctl` go through `home_platform.capabilities`, and a caller does
  `require(...)`, which passes only when the profile allows the capability and a probe finds
  it on the host. **Never return a plausible default when the capability is absent** —
  raise."* The sentence on Telegram and MQTT stays.
- **README *Capabilities*** loses "availability comes from the profile, not from probing the
  host" and says what D1–D4 say: two gates, the probe table, once per process, the three
  answers of `describe`.

Neither text changes before the code does, so the rule never describes behaviour the
platform does not have.

## Follow-ups

Filed under #590:

- #607 **Feat: capabilities probe the host, in addition to the profile** — D1–D4 in
  `home_platform.capabilities`, the test fixture of D3, and the wording of D5, in one pull
  request.

## Consequences

- A Pi without a fan sensor, without `nmcli`, or booted without systemd fails with a
  sentence naming what is absent, at the first call that needs it, instead of a
  `FileNotFoundError` from wherever the read happened to be.
- `require()` is no longer a synonym for `is_production`, so the capability names
  discriminate: a host that has `systemd` and lacks `network` is described as such.
- A second board — a test Pi without a fan, say — needs no `HOSTS` edit to be described
  correctly, only the probe.
- One more read at the first `require()` of each capability per process: four `stat`s, up to
  seven `PATH` lookups and a 30-byte file. Nothing on the hot path, since the answer is cached.
- Tests gain a fixture they must use under `Profile.PRODUCTION`. A test that forgets it fails
  on every machine without a Pi's device tree — loudly, which is the right direction.

## Alternatives considered

**The probe replaces the profile.** Rejected in D1: a Linux laptop would pass three of the
four probes and read its own hardware as if it were the Pi's. **Reopens** if development
moves entirely off Linux, so no development machine can pass a probe — and even then the
profile costs one comparison.

**Probing by running the command** (`systemctl --version`, `nmcli --version`,
`apt-get --version`). Rejected: a process per probe, a timeout to choose, and a failure mode
of its own, to learn what `shutil.which` already says. **Reopens** if a binary is found on
`PATH` that cannot run — a broken package — and that case is seen on the Pi.

**Probing on every call.** Rejected in D3: every `host` read calls `require()`, so the
metrics sampler would probe on every sample, and a host does not change between two of them. **Reopens** if a capability is found
that legitimately comes and goes while a unit runs.

**Probing every capability eagerly at start.** Rejected: every process would probe for
things it never uses, and a unit would fail to start over a capability only one of its pages
needs. **Reopens** together with the next alternative.

**Declaring each unit's capabilities in the registry, and failing `check-config` on a missing
one.** Rejected for now: the registry would carry a list nothing yet needs, and D4 already
names the absence at the first use. **Reopens** the first time a missing capability goes
unnoticed past a deploy because nothing called it until later.

**A host description file** listing what this board has. Rejected: another truth to keep in
step with the board, and the one the probe exists to avoid. **Reopens** if a capability is
found that cannot be probed without side effects.

## Sources

- Readings on this Pi, 2026-10-29 at 15:11 CET, after a 7/7 preflight against `rp5` with
  `/srv/home_monitoring` clean at `fe85555`: `/proc/device-tree/model`; `ls -ld` of
  `/run/systemd/system`, `/proc/device-tree` and the thermal zone; `command -v` of the six
  binaries; `sudo -n -u <user> test -r /proc/device-tree/model` for the six unit users;
  `uname -r` (`6.18.50+rpt-rpi-2712`).
- `deploy/systemd/*.service` for the sandboxing directives.
- `man 3 sd_booted`: a system booted with systemd has `/run/systemd/system/`.
- `src/home_platform/capabilities.py`, `host.py`, `clock.py`, `systemd.py`,
  `updates/reader.py`, `wifi/recover.py`, `wifi/__main__.py`.
- #575, Stage 1 running list 1 and Stage 2's row on rule 8.
