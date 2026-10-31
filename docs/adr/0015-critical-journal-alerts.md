# 15. A sentinel follows the whole journal and pings Telegram at critical and above

- **Status:** Accepted
- **Date:** 2026-10-11
- **Issue:** #311
- **Supersedes:** nothing. It amends the rule `docs/ARCHITECTURE.md` states as *"The UI reads
  the journal, and it is the only unit that may"*, and the `docs/SECURITY.md` paragraph that
  accepts the `systemd-journal` grant for `platform-ui.service` alone. Neither had a decision
  number of its own; both are restated by the pull request that builds this.

## Context

#311 asked: *"on critical and above log messages send a emergeny message over telegram so that
i get a ping that the py is in a bad state"*. "py" is read as the Pi.

"Critical and above" is journald priority `0..2` — emerg, alert, crit. Three facts, read from
the tree on 2026-10-11, decide the shape:

1. **Nothing in this repository logs at `critical`.** The worst is `log.error` and one
   `log.exception`, in `bus/mqtt.py`. A hook on our own structlog output would never fire.
2. **The faults that mean the host is in trouble are written by somebody else.** The kernel
   writes undervoltage, OOM kills and filesystem errors; systemd and other daemons write their
   own. All of it is in the journal, and since #254 our own lines carry their real priority
   there too, so `journalctl -p` sees all of it at once.
3. **The way out already exists.** `platform-notifier` delivers `home/notify/+/telegram`, and
   `platform-updates` publishes on it under ADR 0013 D1 without a new contract.

The owner chose a new service over the two alternatives below on 2026-10-11, in #311's
grooming.

#313 owns the page that configures this: a level select over `Priority` and an on/off switch,
stored under `layout(profile).state` and defaulting to on, at `CRITICAL`. #311 is blocked by it.

## Decision

### D1 — `platform-sentinel` is a new long-running peer service

A console script with `run` and `check-config`, `platform-sentinel.service` with
`Type=notify`, `PartOf=home-monitoring.target`, `After=mosquitto.service`, and one line in
`home_platform.registry.UNITS` at `Control.WATCH` with `bus="sentinel"`. It announces
`SystemStatus` like every other service. It sends `READY=1` once the broker has accepted it and
`journalctl` has started. It imports nothing from the agent, the UI or the notifier
(architecture rule 7).

It reads with `journalctl --follow --output=json` as a subprocess, never a shell, through
`Capability.SYSTEMD`; on a development profile `require` raises rather than watching nothing
(rule 8). The live follow is in `home_platform.ui.journal` today, so it moves into
`home_platform.journal` beside `read()`, and the UI and the sentinel both use it from there.

### D2 — It watches every unit and the kernel, for the current boot

No `-u` filter. The UI's reads stay bounded to the platform's units; the sentinel's must not
be, because #311 is about the host and the platform's units are the part least likely to be
reporting it.

**It resumes from a cursor, and starts a boot from its first record.** The cursor of the last
record handed to the bus is kept in `layout(profile).state`, validated against
`journal.records.CURSOR` when read. A cursor from this boot resumes with `--after-cursor`. One
from an earlier boot, or none, means `--boot` from the start, so a fault the kernel wrote before
the sentinel started is still sent. The Pi cold-boots every night under ADR 0008, so the case
"a fault at boot" comes up every morning.

The cursor advances only after the publish succeeded. A broker that is away holds records back
until it returns rather than dropping them.

### D3 — The level and the switch are #313's, read while running

The sentinel follows `-p 0..<level>` with the level from #313's settings file, and sends
nothing while the rule is off. A missing file means on, at `CRITICAL`. A file that does not
parse is logged at `error` and treated as missing, because a Pi that has stopped pinging over a
typo is the failure #311 exists to prevent.

The file is re-read at a fixed interval. A changed level restarts the `journalctl` child after
the current cursor; no restart of the unit is needed.

Journal priority maps onto `Severity`: `0..2` → `critical`, `3..4` → `warning`, `5..7` →
`info`.

### D4 — Repeats collapse, and a storm is capped

The key is the unit, or `kernel` for the kernel, and the message with its digits replaced, so
`Killed process 1234` and `Killed process 5678` are one fault.

- The first record of a key is sent at once. Repeats inside **15 minutes** are counted, and one
  follow-up says how many there were when the window closes.
- Across all keys at most **10** messages go out per **10 minutes**. Past that, one message says
  how many more were held back and points at `/logs`.

Constants in the module, not settings, as ADR 0011 D5 decided for retention.

### D5 — It does not alert on its own delivery path

The sentinel never logs at `critical` itself; its failures are `error`. Below `CRITICAL`, records
from `platform-sentinel.service` and `platform-notifier.service` are dropped. At the default
level that drops nothing; with the level lowered to `ERROR` it is what stops "the alert could
not be delivered" from becoming an alert that cannot be delivered. D4's cap is the backstop.

### D6 — It holds `systemd-journal`, confined like the others

`SupplementaryGroups=systemd-journal` on `platform-sentinel.service` and not on the `briefing`
account, so the agent's process still does not hold it. ADR 0001 D10's five settings, with
`ReadWritePaths=` naming the state directory, which is where the cursor goes. It opens no port
(rule 4) and its `argv` is built from constants, a `Priority` and a validated cursor.

## Consequences

**A second unit can read the whole system journal**, `sshd` and `sudo` included. `SECURITY.md`
accepted that for the UI on the ground that `briefing` is already the realistic compromise and
both units run as that uid; the sentinel is the same uid on the same ground, so the exposure
does not grow beyond a second process holding the group.

**Journal text from any unit now leaves the host**, to Telegram's servers and the operator's
chat. The UI only ever showed it over the tunnel. It is bounded by `Notification`'s limits, and
crit-level lines rarely carry anything secret. `SECURITY.md` states it.

**When the broker or `platform-notifier` is down, no alert arrives.** A broker that is away is
covered by D2's cursor; a notifier that is down is not, because nothing retains
`home/notify/+/telegram`. The dashboard shows the notifier offline, and the journal keeps the
record.

**A crash or a power cut still loses its last boot.** ADR 0011 already accepts this. A fault
that takes the host down before the sentinel sends it is a fault nothing here reports.

**`install.sh`, the sudoers allowlist and `docs/MANUAL_STEPS.md` change together**, as they did
for ADR 0011: a new unit means new `systemctl` verbs and a sudoers reinstall before the
promotion.

**The thresholds in D4 are placeholders** until a real week of the Pi's crit lines has been
counted.

## Alternatives considered

**A background task in `platform-ui`**, which already holds `systemd-journal`, so the security
posture would not change. Rejected because alerting would stop whenever the UI restarts —
including on every restart from the UI's own dashboard — and the UI would carry a second job
that has nothing to do with serving a page. **Revisit if** a second journal grant turns out to
cost more than D6 says, for instance if the units stop sharing a uid.

**A structlog processor in each platform process**, publishing its own `critical` events. No
journal access needed. Rejected because, per *Context* 1 and 2, it would see none of the
faults that matter and none of ours, since nothing logs at `critical`. **Revisit if** the
platform starts logging its own critical faults and the journal grant is withdrawn.

**A second Telegram sender inside the sentinel**, so an alert survives the notifier being down.
Rejected: two holders of a bot token and two places that format a message, to cover a case the
dashboard already shows. **Revisit if** the notifier turns out to be down when it mattered.

**systemd's `OnFailure=` on every unit.** It catches a unit that failed, not a kernel that
reports undervoltage, and a failed unit is already on the dashboard.
