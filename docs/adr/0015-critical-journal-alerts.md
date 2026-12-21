# 15. A sentinel follows the whole journal and pings Telegram at critical and above

- **Status:** Proposed
- **Date:** 2026-12-21
- **Issue:** #311; rewritten under #743
- **Supersedes:** nothing. It amends the rule `docs/ARCHITECTURE.md` states as *"The UI
  reads the journal, and it is the only unit that may"*, and the `docs/SECURITY.md`
  paragraph that accepts the `systemd-journal` grant for `platform-ui.service` alone.
  Neither had a decision number of its own; both are restated by the pull request that
  builds this.

## Context

#311 asked: *"on critical and above log messages send a emergeny message over telegram so that
i get a ping that the py is in a bad state"*. "py" is read as the Pi.

"Critical and above" is journald priority `0..2` — emerg, alert, crit. Three facts, read
from the tree on 2026-10-11, decide the shape:

1. **Nothing in this repository logs at `critical`.** The worst is `log.error` and one
   `log.exception`, in `bus/mqtt.py`. A hook on our own structlog output would never fire.
2. **The faults that mean the host is in trouble are written by somebody else.** The
   kernel writes undervoltage, OOM kills and filesystem errors; systemd and other daemons
   write their own. All of it is in the journal, and since #254 our own lines carry their
   real priority there too, so `journalctl -p` sees all of it at once.
3. **The way out already exists.** `platform-notifier` delivers `home/notify/+/telegram`,
   and `platform-updates` publishes on it under ADR 0013 D1 without a new contract.

The owner chose a new service over the two alternatives below on 2026-10-11, in #311's
grooming.

The operator sets what may notify on `/config/notifications` (#313, #337). The UI stores
it as `notification-rules.json` in its own state directory: a level over `Priority`, and
the `Rule`s of `home_platform.notify.rules` that are allowed to send.

Walk part 5 (#579) counted the retained journal on 2026-12-20: 15 boots from 2026-10-12 to
2026-12-20, about 400 records at `warning` or worse per boot and about 44 at `err` or
worse, 11 records at `crit` or worse in all, and 24 alerts from every sender together. 9
of those 11 records are `sudo`'s *"a password is required"*.

## Decision

### D1 — `platform-sentinel` is a long-running peer service

A console script with `run` and `check-config`, `platform-sentinel.service` with
`Type=notify`, `PartOf=home-monitoring.target`, `After=` the network, `mosquitto.service`
and `journal-archive.service`, and one line in `home_platform.registry.UNITS` at
`Control.WATCH` with `bus="sentinel"`. It announces `SystemStatus` like every other
service. It sends `READY=1` once the broker has accepted it and `journalctl` has started.
It imports nothing from the agent, the UI or the notifier's process (architecture rule 7);
the rules model it reads is `home_platform.notify.rules`, shared with the UI.

It reads with `journalctl --follow --output=json` as a subprocess, never a shell, through
`Capability.SYSTEMD`; on a development profile `require` raises rather than watching
nothing (rule 8). The live follow is `home_platform.journal.follow`, which the UI's log
view uses too.

On the same 30-second tick it reads systemd for restarts and silent timers (ADR 0010 D2)
and reports an unexpected boot (ADR 0022 D7). This ADR decides the journal follow.

### D2 — It watches every unit and the kernel, for the current boot

No `-u` filter. The UI's reads stay bounded to the platform's units; the sentinel's must
not be, because #311 is about the host and the platform's units are the part least likely
to be reporting it.

**It resumes from a cursor, and starts a boot from its first record.** The cursor of the
last record followed is kept in `layout(profile).state`, validated against
`journal.records.CURSOR` when read and when written. A cursor from this boot resumes with
`--after-cursor`. One from an earlier boot, or none, means the boot from its first record,
so a fault the kernel wrote before the sentinel started is still sent. The Pi cold-boots
every night under ADR 0008, so the case "a fault at boot" comes up every morning.

The cursor advances only after the publish succeeded. A broker that is away holds records
back until it returns rather than dropping them. A cursor that cannot be written is held
in memory, and the watch goes on (#742).

**The cursor moves only on a followed record.** At `critical` that is a handful of records
a month, so the stored cursor can be weeks old and from a boot long gone. That is no
fault: a cursor from another boot is set aside, as above.

### D3 — The rules are read while running, and a level change takes effect from now

The sentinel follows `-p 0..<level>` with the level from the rules file. Of the `Rule`s in
`home_platform.notify.rules`, it acts on `log_level` (this follow), `restarts`, `timers`,
`boot_unexpected` and `boot_power_loss`; `storage_forecast` is the metrics sampler's (ADR
0021). Each one off sends nothing of its kind. A missing file means the defaults: every
rule on but `boot_power_loss`, at `CRITICAL`. A file that does not parse is logged at
`error` and treated as missing, because a Pi that has stopped pinging over a typo is the
failure #311 exists to prevent.

The file is read after every batch, and at least every 30 seconds. A changed file restarts
the `journalctl` child; no restart of the unit is needed.

**A changed level takes effect from now.** The new follow starts at the journal's end, and
the cursor moves on from the first record after it. Resuming after the old cursor would
send every record at the new level since the last one at the old: lowering `critical` to
`warning` would replay up to a boot's 400 warnings as ten alerts and "N more held back",
none of which says anything about now. **Only a boot's first start reads back to its first
record**, by D2. A change that keeps the level, and a sentinel restarted within the boot,
resume after the cursor.

Journal priority maps onto `Severity`: `0..2` → `critical`, `3..4` → `warning`, `5..7` →
`info`.

### D4 — Repeats collapse, and a storm is capped

The key is the unit, or `kernel` for the kernel, and the message with its digits replaced,
so `Killed process 1234` and `Killed process 5678` are one fault.

- The first record of a key is sent at once. Repeats inside **15 minutes** are counted,
  and one follow-up says how many there were when the window closes.
- Across all keys at most **10** messages go out per **10 minutes**. Past that, one
  message says how many more were held back and points at `/logs`.

Constants in the module, not settings, as ADR 0011 D5 decided for retention. #579's count
holds them: 24 alerts in 15 boots, **at most two in any ten minutes**, so the cap never
came near, and the collapse fired once.

### D5 — It does not alert on its own delivery path

The sentinel never logs at `critical` itself; its failures are `error`. Below `CRITICAL`,
records from `platform-sentinel.service` and `platform-notifier.service` are dropped. At
the default level that drops nothing; with the level lowered to `ERROR` it is what stops
"the alert could not be delivered" from becoming an alert that cannot be delivered. D4's
cap is the backstop.

### D6 — It runs as its own user, holds `systemd-journal`, and is confined like the others

`User=platform-sentinel`, its own system user (ADR 0024 D5).
`SupplementaryGroups=systemd-journal platform-ui`: the first for the journal, the second
to read the rules file in the UI's state directory. Only `platform-ui.service` and
`platform-sentinel.service` join `systemd-journal`, and a test asserts that. ADR 0001
D10's five settings, with `StateDirectory=platform-sentinel` for the cursor and the boot
report, and `ReadWritePaths=` empty. It opens no port (rule 4), and its `argv` is built
from constants, a `Priority` and a validated cursor.

## Consequences

**A second unit can read the whole system journal**, `sshd` and `sudo` included. Each of
the two holders runs as its own user, so a compromised agent reaches neither. A
compromised sentinel holds the whole journal, and through `platform-ui` reads the UI's
state directory. That is accepted because the sentinel takes no input from the network or
the bus: its inputs are the journal, `systemctl`, the boot ledger and the rules file the
UI writes.

**Journal text from any unit now leaves the host**, to Telegram's servers and the
operator's chat. The UI only ever showed it over the tunnel. It is bounded by
`Notification`'s limits. What leaves in practice is `sudo`'s refusals: *"a password is
required"*, logged at `alert`, carrying the working directory, the target user and **the
full command line**. They are kept, because the same alert is the one that shows someone
else trying root on the Pi, and `using-the-raspberry-pi` tells an agent what the line
means. `SECURITY.md` states it.

**A notifier that is down loses no alert.** It holds a persistent session and subscribes
at QoS 1 (#643), so the broker queues `home/notify/+/telegram` while it is away. The Pi's
`mosquitto.conf`, Debian's and not this repository's, has `persistence true`, saved every
30 minutes and on a clean stop, so a queue survives a clean broker restart; an alert is
lost only in a broker crash. A broker that is away is covered by D2's cursor.

**A record written before a level change is not sent at the new level.** `/logs` shows it.
A level changed while the sentinel is stopped is still read from the cursor on its next
start, because the rules file does not record when the level changed.

**A crash or a power cut still loses its last boot.** ADR 0011 already accepts this. A
fault that takes the host down before the sentinel sends it is a fault nothing here
reports.

**`install.sh`, the sudoers allowlist and `docs/MANUAL_STEPS.md` change together**, as
they did for ADR 0011: a new unit means new `systemctl` verbs and a sudoers reinstall
before the promotion.

## Alternatives considered

**A background task in `platform-ui`**, which already holds `systemd-journal`, so the
security posture would not change. Rejected because alerting would stop whenever the UI
restarts — including on every restart from the UI's own dashboard — and the UI would carry
a second job that has nothing to do with serving a page. Its reopen condition, the units
no longer sharing a uid, was met by ADR 0024 D5 and weighed under #579 on 2026-12-20. It
stays rejected: the agent now reaches neither holder, and the sentinel's inputs make the
second holder little surface. **Revisit if** the sentinel ever takes input from the bus or
the network.

**Resuming after the cursor when the level changes**, so no record at the new level is
missed. Rejected under D3: it replays the boot's backlog as a burst the cap cuts short,
about the past. **Revisit if** an alert is ever wanted for what happened before a change,
which `/logs` already shows.

**A structlog processor in each platform process**, publishing its own `critical` events.
No journal access needed. Rejected because, per *Context* 1 and 2, it would see none of
the faults that matter and none of ours, since nothing logs at `critical`. **Revisit if**
the platform starts logging its own critical faults and the journal grant is withdrawn.

**A second Telegram sender inside the sentinel**, so an alert survives the notifier being
down. Rejected: two holders of a bot token and two places that format a message, to cover
a case the persistent session and the dashboard already cover. In #579's 15 boots no alert
went undelivered. **Revisit if** the notifier turns out to be down when it mattered.

**systemd's `OnFailure=` on every unit.** It catches a unit that failed, not a kernel that
reports undervoltage, and a failed unit is already on the dashboard.
