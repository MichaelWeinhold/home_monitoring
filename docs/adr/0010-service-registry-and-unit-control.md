# 10. The registry is a typed list in this repository, and start/stop is a polkit grant to `platform-ui` scoped by unit and verb

- **Status:** Accepted
- **Date:** 2026-12-24
- **Issue:** #7; rewritten under #588, #743 and #808; D1 under #821, as ADR 0040
  D4 decided
- **Supersedes:** nothing. **Amends ADR 0005 D7**, whose reopen condition names "#7's start
  and stop" as the first privileged action that reopens it by itself.

## Context

#7 asked for four things: declare which services should exist, see whether each is online,
correlate their logs, and start and stop them. Two of the four are answered by other decisions:

- **Liveness.** ADR 0002 D7: every long-running service connects with a Last Will that publishes
  `OFFLINE`, retained, on `home/system/{service}/status`. The dashboard's status strip reads it
  (`src/home_platform/ui/status.py`).
- **Log correlation.** ADR 0001 D9 put logs in journald, and the correlated view runs over
  `journalctl -o json` (`src/home_platform/ui/journal.py`, ADR 0005 D2–D4). Its retention is
  ADR 0011's, because the Pi's journal is `Storage=volatile`.

This ADR decides the registry, `DEGRADED`, start/stop, and the audit of start/stop. The privilege
question rests on who can reach what.

### Who can reach what

Each unit runs as its own system user (ADR 0024 D5), and a secret reaches only the unit the
registry grants it to (ADR 0024 D1, D6).

| Principal | Holds | Source |
|---|---|---|
| `platform-ui` | runs `platform-ui.service` only; its own state directory (the audit, the notification rules, the sleep schedule); the broker credential; `systemd-journal` and `platform-metrics` as groups; no sudo; **the polkit grant in D4** | `deploy/systemd/platform-ui.service`; `home_platform.registry` |
| `briefing` | runs `briefing-agent.service` only; owns `state.db` and the refresh tokens; the agent's credentials, and no broker credential; no sudo | ADR 0024 D5 |
| `platform-notifier`, `platform-sentinel`, `platform-metrics`, `platform-updates` | one unit each; the broker credential, and the notifier also the alert bot's token; no sudo | `home_platform.registry` |
| `pi-sleep`, `pi-wifi` | one unit each; no broker credential; no sudo; `pi-sleep` the `wakealarm` file through its own unit, the sleep schedule through group `platform-ui`, and `halt` by polkit; `pi-wifi` `network-control` by polkit | ADR 0038 D1–D4 |
| `platform` (broker) | the **one** broker account, granted by name to every unit above but the agent, `pi-sleep` and `pi-wifi` | ADR 0024 D4 |
| any local process | a TCP connection to `127.0.0.1` — the broker refuses it without the credential, the UI does not | ADR 0002 D8; ADR 0005 D6–D7 |
| `michi` | a sudoers allowlist, root-equivalent by composition | ADR 0018 |

The broker authenticates and has **no ACL**, so any unit holding the broker credential can
publish to any topic. A control topic on this broker would be authenticated and would still not
separate the caller allowed to stop a unit from the four that are not.

### The sandbox the UI runs in

`platform-ui.service` carries `NoNewPrivileges=yes`, `ProtectSystem=strict` and
`CapabilityBoundingSet=`. `NoNewPrivileges` means a setuid binary — `sudo` included — cannot
raise its privilege from inside the unit, so any design in which the UI shells out to `sudo`
does not work without loosening the sandbox first. A D-Bus call to systemd does work from inside
it: the decision is taken by `polkitd`, in its own process, against the caller's uid.

### The precedent

ADR 0008 put the first privileged effect behind the UI: a sleep schedule. It gave the UI **no**
sudo and no runtime verb, and made `pi-sleep.service`, a resident unit under its own user, the only
thing that enacts. That works because a schedule is a **future, validated** write that the enactor
re-reads every minute; ADR 0008 D5 says in
as many words that an **immediate** privileged action breaks the comparison carrying it. Start and
stop are immediate. So the question this ADR answers is not "how does the UI reach root" but "what
is the smallest grant that lets one named uid do one named verb to one named unit, now".

## Decision

### D1 — The registry is core's typed rows plus each enabled add-on's manifest, and the target is held to it

`home_platform.registry` declares core's units and what may be done to each:

```python
class Control(StrEnum):
    WATCH = "watch"
    RESTART = "restart"
    FULL = "full"


VERBS: Final[dict[Control, tuple[str, ...]]] = {
    Control.WATCH: (),
    Control.RESTART: ("restart",),
    Control.FULL: ("start", "stop", "restart"),
}
```

A `Unit` is a name and a `Control`, plus what the rest of the platform reads from the same row:
`shipped` (this repository installs it), `bus` (the name it announces on
`home/system/{service}/status`, `None` for a unit that never connects), `restarts` (the
sentinel counts its restarts), and ADR 0024's `user`, `credentials`, `state` and `groups`.
`platform-ui.service` is `RESTART`, and every other core unit is `WATCH`.

An add-on declares its own rows in its manifest, an `Addon` from `home_platform.addons` that
the entry point group `home_monitoring.addons` finds (ADR 0040, D4). The briefing agent's
manifest declares `briefing-agent.service`, `FULL`. The giveaway triage's declares no unit,
since it runs inside the agent's. The registry is core's rows followed by each add-on's, in
the order `[addons] enabled` names them. An enabled add-on that is not installed raises, and
so does a unit name registered twice. The registry is read in two compositions:

- **What runs** is core plus the add-ons `[addons] enabled` names. The UI's unit table and
  control and the sentinel's restart watch list read it.
- **What is known** is core plus every installed manifest. A lookup by name reads it — a
  unit's credentials, its broker account, the log view's allowlist — so a turned-off unit's
  logs and secrets stay readable.
- **The broker ACL** is rendered from core's rows, since no add-on unit holds a broker
  account.

`home-monitoring.target` stays systemd's grouping, as ADR 0001 D3 decided. It is not a second list
kept in step by hand: `tests/test_registry.py` holds the known registry's shipped units equal
to the files in
`deploy/systemd/` and asserts *controllable ⊆ target ⊆ shipped*. The target also holds watched
units — the timers and `journal-archive.service` — so equality would be the wrong test. The log
view's allowlist is a projection of the registry, so it cannot drift from it.

**Not a database table.** Everything on the Pi has to be derivable from the tip of `production`
plus `docs/MANUAL_STEPS.md`; a row that says a unit should exist is state that is not.

**Not a unit that is not installed.** A row that can only ever read "declared, not installed" is a
claim the platform cannot back up, so a unit is registered when something installs it. A model
runtime on this host is ADR 0020's question, and gets a row if that answer ever puts one here.
`mosquitto.service` is registered unshipped, because the operator installs it and the platform
depends on it.

**`platform-ui` is restart-only.** Stopping the UI from the UI leaves nothing to start it again but
SSH, so the page never offers it. **Every other core unit is watched and never controlled** — the broker,
the notifier, the sentinel, the metrics recorder, the sleep enactor, the timers and their services
are on the page so the diff shows them, and no grant in D4 names them.

### D2 — Discovered state is read from systemd with `systemctl show`, unprivileged, by each consumer

`home_platform.systemd.show` reads `LoadState`, `ActiveState`, `SubState`, `NRestarts`,
`ExecMainStartTimestampMonotonic`, `UnitFileState` and `LastTriggerUSecMonotonic` for many units
in **one** `systemctl show` subprocess, argument vector and never a shell. Reading unit state needs
no privilege and no polkit rule. Two consumers call it:

- **The dashboard**, on demand: on a page load, and while a browser holds the status stream, on
  every bus status change and at least every 30 seconds, for every registered unit.
- **The sentinel**, every 30 seconds around the clock, for the six long-running units and the
  three timers. A rise in `NRestarts` is a restart nobody asked for, and a timer past its limit has
  stopped firing; each is an alert rule of its own (`docs/ARCHITECTURE.md`, the sentinel).

**No per-host publisher of unit state.** Both consumers are on the host whose systemd they read,
and each one's read is one unprivileged subprocess. A process that read systemd and published it on
the bus would be a third process, a contract in `contracts.py` and a retained topic, to save two
subprocess calls a minute on a host that runs them in milliseconds.

**Both paths earn their place, because they report different facts.** systemd says whether the
process is *running*; the retained status topic says whether the service is *connected to the bus*,
and it is the only one of the two another service can subscribe to. The page shows both, and the
interesting row is the one where they disagree, which is the diff #7 asked for:

| Declared | systemd | Bus | Reads as |
|---|---|---|---|
| yes | `not-found` | — | declared, not installed |
| yes | `active` | `online` or `degraded` | running |
| yes | `active` | `offline` or absent | running, not on the bus |
| yes | `activating (auto-restart)` | — | crash-looping, with `NRestarts` |
| yes | `failed` | — | failed |
| yes | `inactive` | — | stopped |
| yes | anything else | — | changing state |

**`ExecMainStartTimestamp` is wall-clock time at the moment of start**, and a unit started at boot
starts before NTP has corrected the clock (ADR 0008 D8). Measured on 2026-10-09: four minutes after
a 09:48 boot, `platform-ui` and `mosquitto` read `ExecMainStartTimestamp=01:14:42` — the previous
halt. Uptime is computed from `ExecMainStartTimestampMonotonic` against the host's monotonic clock,
never from the wall-clock value.

### D3 — `DEGRADED` is self-reported, and the platform never infers it

A service publishes `DEGRADED`, with `detail`, when it is running and connected but an outbound
dependency it needs is failing — a mail provider refusing, an LLM provider timing out. Only the
service knows that, the same way only the service knows it is ready (ADR 0001 D6).

The platform does **not** compute `DEGRADED` from a disagreement in D2's table. That would need a
timeout to tell "starting" from "stuck", which is the heuristic ADR 0002 D7 exists to avoid, and the
table already says what is wrong in better words than one enum value can.

### D4 — Start, stop and restart are a polkit grant to `platform-ui`, scoped by unit and by verb

One rule file, `deploy/polkit/50-home-monitoring.rules`, installed by `install.sh` to
`/etc/polkit-1/rules.d/`:

```js
polkit.addRule(function (action, subject) {
    if (action.id !== "org.freedesktop.systemd1.manage-units" || subject.user !== "platform-ui") {
        return polkit.Result.NOT_HANDLED;
    }
    var allowed = {
        "briefing-agent.service": ["start", "stop", "restart"],
        "platform-ui.service": ["restart"]
    };
    var unit = action.lookup("unit");
    if (!Object.prototype.hasOwnProperty.call(allowed, unit)) {
        return polkit.Result.NOT_HANDLED;
    }
    if (allowed[unit].indexOf(action.lookup("verb")) >= 0) {
        return polkit.Result.YES;
    }
    return polkit.Result.NOT_HANDLED;
});
```

The lookup goes through `hasOwnProperty` because `allowed[unit]` on a plain object also answers for
inherited names — `constructor`, `toString` — and a unit name is caller-supplied. `NOT_HANDLED`
leaves polkit's default for `manage-units`, `auth_admin_keep`: a password nobody in a sandbox can
type. The same file holds a second rule, ADR 0038's: `network-control` to `pi-wifi` and `halt` to
`pi-sleep`, matched by action and subject, with no `manage-units` in it.

The UI runs `systemctl --no-ask-password <verb> <unit>` as itself, behind
`require(Capability.SYSTEMD, profile)`. `tests/test_polkit_rule.py` holds the rule's table equal to
D1's `VERBS` for each controllable unit, so the registry, the target and the grant are one list
stated three times and checked, not three lists. The file is JavaScript because that is polkit's
rule language; it is configuration, in the same sense a unit file is, and no Python imports it.

**What the grant gives `platform-ui`, precisely.** `platform-ui` does not own the agent's process
and cannot signal or trace it, so **the grant is the UI's only reach into the agent**. That reach is
the agent's lifecycle and nothing inside it: a start runs fixed code from the `production` checkout
under `briefing`'s own uid, sandbox and credentials, none of which the UI can read. On its own unit
the grant adds a restart, which it could already provoke by exiting. It names no other unit. That is
the smallest grant that does the job, and it is stated rather than bounded away.

**Install is an allowlist entry.** `BRIEFING_POLKIT` installs the one pinned file as root, the shape
`BRIEFING_UNIT` already has, and `install.sh`, the sudoers allowlist and `tests/test_install_allowlist.py`
change together. Installing a root-read rule from a path `michi` writes is root-equivalent by
composition, which is the honest limit ADR 0018 records for the allowlist and is not widened by this.

**The control path stays on one host.** polkit judges a local uid over the local system bus; nothing
in this design can be reached from another machine, and nothing in it would carry over if one were
added.

### D5 — There is no control topic and no `ServiceCommand`

Control does not travel on the bus. Nothing in `home_platform.bus.contracts` carries it, so the
questions a bus command raises — request/response correlation on a bus that has none, a retained
command replaying on reconnect, which account may publish it — do not arise. The bus carries status
and notifications.

This is the decision most worth reopening if the premise changes: **reopen D5 if** a caller other
than the platform UI ever needs to start or stop a unit — an agent, a sensor node, another host. That
caller would need a contract in `contracts.py`, its own broker account and the ACL ADR 0024 D4 does
not build, and none of it should be built before there is a caller.

### D6 — The UI holds start/stop, and ADR 0005 D7 is amended

ADR 0005 D7 accepted the forgeable `Tailscale-User-Login` header because "the set a forgery buys is
what the UI may do", and ADR 0008 D5 widened that set to a bounded future schedule. This decision
widens it again, so the ground is argued here rather than inherited.

**What a forged header buys:** start, stop or restart of `briefing-agent`, and restart of
`platform-ui`. Nothing on any other unit, and no verb but those three — the grant in D4 is enforced by
`polkitd`, not by the web process, so a compromised UI cannot ask for more than the rule allows. The UI
also refuses a request another page sent (`Sec-Fetch-Site`), so a browser cannot be made to carry the
header for someone else; what is left is a process on the Pi that opens the loopback port itself.

**Who can forge it, and what it buys each of them:**

- **`briefing`** — the realistic compromise, since it processes mail, Telegram and LLM output. Over
  its own unit it gains nothing: it can already stop the briefing by exiting cleanly, which
  `Restart=on-failure` does not undo. Over the UI it gains a restart, which brings the UI back by
  itself within seconds.
- **The other platform units** — `platform-sentinel`, `platform-metrics`, `platform-updates` — and
  the distribution's own daemons, `mosquitto` among them, gain something real: a stop of the briefing,
  which they cannot cause otherwise. It is recoverable with one tap, recorded under D7 in a table only
  `platform-ui` can write, and announced on the phone.
- **`pi-sleep` and `pi-wifi`** gain nothing beyond what they hold: `pi-sleep` can already halt the
  board and `pi-wifi` take it off the network (ADR 0038), and either stops the briefing as surely as
  a forged stop does.
- **`platform-notifier`** gains the same stop and could drop its announcement. That is no new reach:
  it already decides whether any alert reaches the phone, so a compromised notifier silences the
  platform with or without this. The audit row and the dashboard's "stopped" stand either way.
- **`platform-ui`** holds the grant without a header, and is bounded by D4's table, not by D7 of
  ADR 0005.
- **`michi`** is already root-equivalent (ADR 0018).

So the most a forgery buys anyone is a denial of service against the briefing, recoverable with one
tap, recorded, and announced unless the announcing unit is the one forging. It is accepted on those
terms.

**Reopen D6 if** the controllable set grows beyond the agent and the UI — above all to the notifier,
the sentinel or the broker, whose stop removes the announcement or the alert that makes a forged stop
visible; if a verb other than start, stop and restart is added; or if an account appears on the Pi
that is neither a platform unit, a distribution daemon nor `michi` — a second human login, a
third-party service — and is trusted less than they are. Each makes the forgery buy more than a
recoverable stop. ADR 0005 D7's own reopen condition stands unchanged.

### D7 — Every action is recorded before it runs and after it returns

The UI writes one row **before** calling `systemctl` — who (the header's login, or `none` when the
action was refused for its absence), when, the unit, the verb — and completes it **after**, with the
result, the exit status and the `ActiveState` read back under D2. A row with no outcome is a request
that never returned, which is the case an audit most needs to show. A request the unit's `Control`
does not offer is refused and recorded before `systemctl` sees it; polkit is the second refusal behind
that one.

- **Where:** an append-only SQLite table, `platform-audit.db`, in `platform-ui`'s own state directory,
  owned by `home_platform.audit`. Triggers refuse any update or delete. It lives in platform code so
  that the agent's own audit can move there rather than the UI importing an agent (architecture rule
  7). Not the journal: it is volatile, and an audit that vanishes at the next reboot is not one.
- **Also logged** as one structlog line, `unit control` or `unit control refused`, so the log view
  shows it in place among the unit's own lines (ADR 0026).
- **Also announced** as a `Notification` on `home/notify/platform-ui`, which `platform-notifier`
  sends to the phone, so a stop nobody meant is seen there.

A restart of `platform-ui` itself is queued with `--no-block`, because a blocking one would kill the
request that asked for it; its row's exit status says the restart was queued, not finished.

### D8 — A restart from the UI returns when the unit is ready

Every long-running unit is `Type=notify` and sends `READY=1` (ADR 0001 D6), so `systemctl restart`
returns once the unit reports ready, not once it has forked. D7's recorded outcome is therefore
"ready", or the failure that stopped it getting there. `install.sh` relies on the same property for
its own restarts.

### D9 — Off the Pi, control raises and the page says so

`Capability.SYSTEMD` is production-only. In a development profile and in the Docker stack the page
renders the registry with "not on this host" in place of a state, and a start/stop request raises
`CapabilityError` rather than pretending — architecture rule 8. Containers do not log to the host
journal, so the log view has the same answer there, which is ADR 0005's to keep.

## Consequences

**Nothing new listens.** No port, no subscriber, no helper — architecture rule 4 is untouched.

**`docs/SECURITY.md`, *The polkit grant*, is the standing description of D4**, and its *Audit log*
section says where the platform's audit lives. `docs/ARCHITECTURE.md` describes the registry and the
control path.

**D4's rule was measured on the Pi on 2026-10-09 and the ADR accepted on it**, with `briefing` as the
subject, since the UI then ran as `briefing`. The commands were run under #7 on
2026-10-09:

1. `polkitd` 126 is installed, `polkit.service` is active, and it reads JavaScript rules from
   `/etc/polkit-1/rules.d`. `manage-units` defaults to `auth_admin_keep`, and the admin rule is
   `unix-group:sudo`, which holds `michi` alone.
2. Asked by `pkcheck` for a process in `platform-ui.service`'s sandbox, the rule answers `YES` for
   exactly start, stop and restart on `briefing-agent.service` and restart on `platform-ui.service`.
   Every other pair asked — `reload` and `kill` on the agent, start and stop on the UI, `mosquitto`,
   `pi-sleep.timer`, `ssh` — stays a challenge, which `--no-ask-password` turns into a refusal.
3. A real `systemctl --no-ask-password restart briefing-agent.service` from that sandbox exited 0 and
   the unit came back `active (running)`; a real `stop mosquitto.service` exited 1 with
   `Interactive authentication required.` and the broker stayed up. `NoNewPrivileges=yes` does not
   stand in the way: polkit judges the caller over D-Bus, and no setuid is involved.
4. Removing the file put the restart back to a challenge, with no polkit restart needed.

**The subject is now `platform-ui`, and that is unmeasured until the promotion carrying #498.** Only
the subject test changed; the table and the lookup are the ones measured. The proof on the host is the
same `pkcheck` matrix asked for `platform-ui.service`'s own `MainPID` — the four granted pairs exit `0`
and the two refused ones `2` — which `docs/MANUAL_STEPS.md`, *The sudoers allowlist*, already asks for
after any change to the rule. #595 puts it into that promotion's step.

**A grant the vendor already ships, found by the same measurement.** Without this rule,
`systemd-timesyncd.service stop` answers `YES` for any local subject. Raspberry Pi OS ships three rules
in `/usr/share/polkit-1/rules.d`, from the `gui-pkinst`, `gui-updater` and `rp-prefapps` packages, that
grant `manage-units` on that unit with no test on the subject. So any account on the Pi can stop time
sync; once the kernel drops its synchronised flag, ADR 0008 D8's gate stays shut and the Pi stays awake
until the next boot. That fails safe, nothing in this ADR widens it, and it is recorded rather than
overridden: an override is a second rule file whose only job is to fight a vendor package, and it
reopens if the sleep schedule ever enacts on a clock that is not synchronised.

**The implementation** was #247 (the registry, the target test and D2's read path), #248 (readiness),
#249 (the polkit rule and its install), #250 (`home_platform.audit` and the controls), #251 (a unit for
`platform-notifier`), and #498 (the per-unit users, which moved the grant's subject).

## Alternatives considered

**A privileged helper subscribed to a control topic.** The shape #7 first proposed. Rejected: it puts a
root process on the far side of a broker whose one account is shared by every platform unit but the
agent, so the authentication it relies on does not separate callers (*Context*). Making it safe needs a
dedicated account, an ACL, request correlation and a non-retained command — all to reach the same two
verbs on the same two units D4 grants directly. **Revisit if** D5 reopens.

**Sudoers entries for `platform-ui`.** Rejected twice over: no platform unit holds sudo, and
`NoNewPrivileges=yes` stops `sudo` working inside the UI's unit at all, so it would also cost the
sandbox. polkit decides in its own process and needs neither. **Revisit if** polkit leaves the
distribution.

**A unit of its own reading a desired-state file**, the way ADR 0008 enacts the schedule. Rejected: ADR
0008 D5 is explicit that the comparison carrying it fails for an immediate action, and a desired-state
file is a second source of truth beside systemd's own, reconciled up to a minute late. **Revisit if** a
control is ever wanted that is a *future* state rather than an action now.

**A per-host agent publishing systemd state over MQTT.** Rejected under D2. The sentinel is the second
consumer of unit state this alternative waited for, and it still does not earn the publisher: both
consumers sit on the host they read, and each reads directly with one unprivileged subprocess. **Revisit
if** a consumer appears that cannot run `systemctl` on this host — one on another machine, or in a
container.

**A D-Bus client library** (`dbus-fast`, `jeepney`) subscribing to systemd's `PropertiesChanged` instead
of running `systemctl show`. Push instead of a polled read, and a new dependency plus an async D-Bus
client to own. The sentinel's tick means D2's read runs around the clock, so there is now an idle
cost a push would remove: one short subprocess per 30 seconds, not yet measured. It is still rejected,
because a dependency and a D-Bus client are a known cost and that one is not. **Revisit if** D2's reads
show up in the Pi's CPU or I/O — the per-unit `CPUUsageNSec` baseline of ADR 0029 D3, taken in #575's
Improve stage, is where that is measured.

**The registry as a database table.** Rejected under D1: it is state not derivable from `production`.

**Inferring `DEGRADED` from D2's disagreements.** Rejected under D3: it needs a timeout heuristic, and the
table states the disagreement more precisely than the enum.

**Telling the tunnel from a local caller** — `tailscale serve` to a unix socket and `SO_PEERCRED` on the
peer, so a forged header from another local account is refused. The real fix for D6's second and third
bullets, and a change to ADR 0005 D6 and its `ssh -L` fallback that ADR 0005 D7 says deserves its own
ADR. Rejected here because what it buys is a stop of the briefing, recorded and announced. **Revisit if**
D6 reopens.

**A Telegram tap gate on stop**, as ADR 0008 considered for the schedule. Rejected for the reason ADR 0008
gives: the conversation adapter lives in `briefing_agent`, and `platform-notifier` only sends, so lifting
a tap into a shared module is larger than the action it would gate. **Revisit if** the controllable set
grows under D6's reopen condition.
