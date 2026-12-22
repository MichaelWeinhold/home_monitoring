# 38. `pi-sleep` and `pi-wifi` each run as their own system user, granted only what they act on

- **Status:** Accepted
- **Date:** 2026-12-22
- **Issue:** #773

In the context of two oneshots that run as root with an empty capability set, facing a
measurement that such a root still starts a fully privileged unit through systemd, we
decided for a dedicated system user for each, with polkit grants for exactly the
NetworkManager and logind actions it takes and a `wakealarm` handed over by its own unit,
and against keeping them root under a tighter sandbox, a udev or tmpfiles rule, and a
grant on the journal directory, to achieve two units whose compromise no longer reaches
root, accepting three polkit actions, two `ExecStartPre=+` lines and a move of `pi-sleep`'s
halt intent out of the boot ledger's directory.

## Context

- **An empty bounding set does not contain uid 0.** A root process with
  `CapabilityBoundingSet=` empty and `CapEff` zero, in each unit's own sandbox, started a
  transient unit whose `CapEff` was `000001ffffffffff`: through systemd's private socket
  with `/run/systemd` read-only, and through `StartTransientUnit` on the system bus with
  `/run/systemd/private` made inaccessible. polkit authorises uid 0 for anything. Measured
  on a Debian 13 VM with systemd 257.13, as on the Pi, on 2026-12-22, and not tried on the
  Pi (ADR 0029, D7).
- **Neither unit can lose the bus.** `pi-wifi` asks NetworkManager over D-Bus, and
  `pi-sleep` halts through logind and may ask `timedatectl`, so neither can take
  `RestrictAddressFamilies=` without `AF_UNIX` or hide the bus socket.
- **`network-control` is all `nmcli connection up` asks for.** As a system user with no
  session, NetworkManager 1.52.1 refused with "Not authorized to control networking" and
  activated the connection once polkit granted
  `org.freedesktop.NetworkManager.network-control`. The same user was still refused
  `connection modify`. Measured on the VM with a `dummy` connection, which has no secret.
- **A Wi-Fi profile with a system-owned PSK was not activated as a non-root user.** The
  VM has no Wi-Fi radio and its kernel has no `mac80211_hwsim`.
- **logind asks for two actions when someone is logged in.** As `pi-sleep`, `systemctl
  halt` was refused with only `org.freedesktop.login1.halt` granted while another user had
  a session open, and halted the VM once `halt-multiple-sessions` was granted as well.
  `reboot`, `power-off`, `halt-ignore-inhibit` and `systemd1.manage-units` stayed refused.
  The operator's SSH session is such a session on the Pi.
- **A `+` in `ExecStartPre=` hands `wakealarm` over without a file under `/etc`.**
  `chgrp pi-sleep` and `chmod 0664` run that way made the file writable to the unit's
  user with an empty `CapEff`. The VM's `rtc-efi` refuses any alarm, as root too, so the
  write itself reached the driver and was refused there; the Pi's `rpi-rtc` takes it
  (ADR 0008, *Context*).
- **`pi-sleep` writes the boot ledger by renaming a staged file into its directory**,
  `/var/lib/home-platform-journal`, `root:systemd-journal 2750`
  (`home_platform.boots.ledger.write`). Any writer of the ledger can therefore replace
  every boot's archive beside it.
- **The input that reaches each unit differs.** `pi-sleep` parses `sleep-schedule.json`,
  which `platform-ui`, the unit behind the tunnel, writes. `pi-wifi` parses
  `nmcli`'s output.

## Decision

### D1 — `pi-wifi` runs as the system user `pi-wifi`, granted `network-control` by polkit

`pi-wifi.service` takes `User=pi-wifi` and keeps its sandbox, and
`deploy/polkit/50-home-monitoring.rules` returns `YES` for
`org.freedesktop.NetworkManager.network-control` to `pi-wifi` and to nobody else. That
action brings a connection up or down and changes no setting. A compromised `pi-wifi` can
take the Pi off the network, which root could too, and can no longer start a unit.

### D2 — `pi-sleep` runs as the system user `pi-sleep`, and its own unit hands it the alarm

`pi-sleep.service` takes `User=pi-sleep` and two `ExecStartPre=+` lines that make
`/sys/class/rtc/rtc0/wakealarm` group `pi-sleep`, mode `0664`, on every start. The polkit
file returns `YES` for `org.freedesktop.login1.halt` and
`org.freedesktop.login1.halt-multiple-sessions` to `pi-sleep` and to nobody else.
`/run/systemd` leaves its `ReadWritePaths=`. The two lines are fixed commands that read
no input, so they add root code but no root decision. The halt order, arm, read back,
halt, is ADR 0008 D3's, and is unchanged.

### D3 — `pi-sleep` records its halt intent in its own state directory

`pi-sleep.service` takes `StateDirectory=pi-sleep`, mode `0750`, and writes the intended
wake there; `__JOURNAL_DIR__` leaves its `ReadWritePaths=`. The ledger's recorder reads the
intent from that directory, joining group `pi-sleep` for it. The ledger stays writable to
its root writers alone, so a compromised `pi-sleep` cannot replace an archive.

### D4 — Halt stays out of sudoers; polkit grants it to `pi-sleep`'s uid alone

ADR 0008 D9 holds: no sudoers principal gets a power-off verb, and its test stays. D2's
grant names a `nologin` system user that only systemd starts, and the process holding it
is the one that halts today as root. The set of things that can halt the board does not
grow; the uid it halts as stops being root.

## Rejected alternatives

| Option | Why not | Reopens if |
|---|---|---|
| **Keep both root**, as today | Measured: a compromised unit starts a fully privileged one, whatever its own sandbox | never |
| **Keep them root and cut the bus**: `RestrictAddressFamilies=` without `AF_UNIX`, or the bus socket inaccessible | Both units act over D-Bus, so neither could do its job | never |
| **A D-Bus policy that denies root** | Every root tool on the host uses the same bus, and a deny for uid 0 breaks them | never |
| **`DynamicUser=`** | `pi-sleep` keeps state across a halt, and the polkit rules and the preflight's checks name a fixed user (ADR 0024, *Alternatives*) | a unit with no state and no grant by name |
| **Move `pi-wifi` and keep `pi-sleep` root** | `pi-sleep` is the one fed by the tunnel-facing UI, so it is the more exposed of the two | the schedule leaves `platform-ui`'s hands |
| **A udev rule** under `/etc/udev/rules.d/` for `wakealarm` | A second install path, a pinned sudoers line and a `udevadm trigger`, for what the unit does itself | the `ExecStartPre=+` lines stop being allowed or stop running before the oneshot |
| **A `tmpfiles.d` `z` line** for `wakealarm` | The same install path, and `systemd-tmpfiles-setup` may run before the RTC module binds `rtc0` | as above |
| **`pi-sleep` in group `systemd-journal` with the journal directory `2770`** | Reads the whole system journal and can replace every archive, to add one field | the ledger moves to a file of its own outside the archive |
| **Only `login1.halt`**, no `halt-multiple-sessions` | Measured: logind refuses while the operator is logged in, so the board would not sleep during an SSH session | logind stops asking for it |
| **Halt by `manage-units` on `halt.target`** | A second action naming a unit, beside the logind path `systemctl halt` already takes | logind's halt path changes |

## Consequences

- **Good:** neither unit reaches root; a compromise costs at most the network or one
  scheduled halt, which are their jobs.
- **Good:** nothing new under `/etc` beyond the polkit file `install.sh` already ships.
- **Good:** the boot ledger loses a writer.
- **Bad:** three polkit actions to keep correct, and a wrong rule fails only at a lockout
  or a sleep window.
- **Bad:** two `ExecStartPre=+` lines run as root on every `pi-sleep` start.
- **Bad:** the recorder learns a second place to read, and joins group `pi-sleep`.
- **Bad:** `pi-wifi` as a user is unproven against a PSK profile until the Pi runs it;
  until then a failure would leave the Wi-Fi down, the failure #545 removed.

## Confirmation

- D1: `deploy/systemd/pi-wifi.service` and the polkit file, held by
  `tests/test_unit_users.py` and a test of the rules; `docs/SECURITY.md` states it.
- D2: `deploy/systemd/pi-sleep.service` and the polkit file, held by the same tests.
- D3: `StateDirectory=pi-sleep` held by `tests/test_unit_users.py`, and the recorder by
  `tests/test_boots_*.py`.
- D4: `tests/test_install_allowlist.py`'s power-off assertion, unchanged.

## Follow-ups

1. #790 — `pi-wifi` as its own user, with an attended `nmcli connection up` of the Wi-Fi
   profile as `pi-wifi` on the Pi before it ships, and ADR 0036 D1 rewritten to say so (D1).
2. #791 — `pi-sleep` as its own user, its intent in its state directory, one sleep window
   observed end to end on the Pi, and ADR 0008 D2 and D9 rewritten to say so (D2–D4).
   ADR 0024 D5 is rewritten by whichever of the two merges first.

## Sources

Read on 2026-12-22.

- A throwaway Lima VM, Debian 13.8 arm64, systemd 257.13, polkitd 126, NetworkManager
  1.52.1, kernel 6.12.118 cloud, no host mounts; the probe scripts are the session's, not
  tracked.
- `deploy/systemd/pi-sleep.service`, `deploy/systemd/pi-wifi.service`,
  `deploy/polkit/50-home-monitoring.rules`, `src/home_platform/sleep/enactor.py`,
  `src/home_platform/boots/ledger.py`, `src/home_platform/clock.py`.
- #580,
  [Stage 2](https://github.com/MichaelWeinhold/home_monitoring/issues/580#issuecomment-7924976488),
  2026-12-21.
- ADR 0008 D2, D3 and D9; ADR 0024 D5; ADR 0036 D1.
