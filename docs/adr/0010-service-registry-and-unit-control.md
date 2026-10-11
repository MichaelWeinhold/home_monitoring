# 10. The registry is a typed list in this repository, and start/stop is a polkit grant scoped by unit and verb

- **Status:** Accepted
- **Date:** 2026-10-08, measured and accepted 2026-10-09
- **Issue:** #7
- **Supersedes:** nothing. **Amends ADR 0005 D7**, whose reopen condition names "#7's start
  and stop" as the first privileged action that reopens it by itself.
- **Amended:** 2026-10-09 under #247, when the registry was built. **D1's target test is
  restated and `Unit` gains two fields.** Between this ADR and the registry, #196 put
  `journal-archive.service` and #209 put `pi-sleep.timer` into `home-monitoring.target`, and
  both are watched — so "the target's members are exactly the non-`WATCH` units" no longer
  holds, and the test asserts *controllable ⊆ target ⊆ shipped* instead, with the shipped
  units held equal to the files in `deploy/systemd/`. `Unit.shipped` says which units this
  repository installs, which is the set the log view projects; `Unit.bus` is the name a unit
  announces on `home/system/{service}/status`, and is `None` for one that never connects —
  today `platform-ui` is the only registered unit that does. `pi-sleep.service` and
  `journal-archive.service` are registered as `WATCH`. Nothing in D4's grant changes.
- **Amended:** 2026-10-11 under #326. **`ollama.service` leaves D1's registry.** It was
  never installed, so its row only ever read "declared, not installed". Whether a model
  runs on this host at all is now a question for issue 343, and a declared unit that answers
  that question in advance is a claim the platform cannot back up. If 343's ADR puts a model
  service on this host, that service gets a registry entry again. `mosquitto.service` stays.

## Context

#7 was filed when the `RasperyPi` services were expected to publish health and logs over
mosquitto, and it asked for four things: declare which services should exist, see whether
each is online, correlate their logs, and start and stop them. Two of the four were
answered by other decisions before this one was written:

- **Liveness is built.** ADR 0002 D7: every service connects with a Last Will that
  publishes `OFFLINE`, retained, on `home/system/{service}/status`. The dashboard's status
  strip reads it (`src/home_platform/ui/status.py`, #170).
- **Log correlation is built.** ADR 0001 D9 put logs in journald, and #61 and #178 shipped
  the correlated view over `journalctl -o json` (`src/home_platform/ui/journal.py`, ADR 0005
  D2–D4). Its retention is #196, because the Pi's journal is `Storage=volatile`.

What is left is the registry, `DEGRADED`, start/stop, and the audit of start/stop. The
facts the privilege question rests on, all on record by 2026-10-08:

### Who can reach what today

| Principal | Holds | Source |
|---|---|---|
| `briefing` | runs **both** `briefing-agent.service` and `platform-ui.service`; reads `.env`; no sudo | `deploy/systemd/*.service`; ADR 0008, *The UI cannot do any of it* |
| `platform` (broker) | the **one** broker account, shared by every platform service through `MQTT_USERNAME` / `MQTT_PASSWORD` in `.env` | `MANUAL_STEPS.md`; issue 205 |
| any local process | a TCP connection to `127.0.0.1` — the broker refuses it without the credential, the UI does not | ADR 0002 D8 amendment; ADR 0005 D6–D7 |
| `michi` | a sudoers allowlist including `systemctl start|stop|restart <platform unit>`, root-equivalent by composition | ADR 0004 D2; #59 |

The broker now authenticates (`allow_anonymous false`, issue 205) and has **no ACL**, so
anything that can read `.env` — which is `briefing`, which is the agent that processes mail,
Telegram and LLM output — can publish to any topic. A control topic on this broker would be
authenticated and would still not separate the caller allowed to stop a unit from the one
that is not.

### The sandbox the UI runs in

`platform-ui.service` carries `NoNewPrivileges=yes`, `ProtectSystem=strict`,
`CapabilityBoundingSet=` and no `RestrictAddressFamilies=`. `NoNewPrivileges` means a
setuid binary — `sudo` included — cannot raise its privilege from inside the unit, so any
design in which the UI shells out to `sudo` does not work without loosening the sandbox
first. A D-Bus call to systemd does work from inside it: the decision is taken by
`polkitd`, in its own process, against the caller's uid.

### The precedent

ADR 0008 put the first privileged effect behind the UI: a sleep schedule. It gave
`briefing` **no** sudo and no runtime verb, and made a root `oneshot` the only thing that
enacts. That works because a schedule is a **future, validated** write that root re-reads
every minute; ADR 0008 D5 says in as many words that an **immediate** privileged action
breaks the comparison carrying it. Start and stop are immediate. So the question this ADR
answers is not "how does the UI reach root" but "what is the smallest grant that lets one
named uid do one named verb to one named unit, now".

## Decision

### D1 — The registry is a typed tuple in `home_platform.registry`, and the target is held equal to it

One module declares every unit the platform knows about and what it may do to each:

```python
class Control(StrEnum):
    WATCH = "watch"
    RESTART = "restart"
    FULL = "full"


@dataclass(frozen=True)
class Unit:
    name: str
    control: Control


UNITS: Final = (
    Unit("briefing-agent.service", Control.FULL),
    Unit("platform-ui.service", Control.RESTART),
    Unit("mosquitto.service", Control.WATCH),
    Unit("ollama.service", Control.WATCH),
    Unit("pi-sleep.timer", Control.WATCH),
)
```

`home-monitoring.target` stays systemd's grouping, as ADR 0001 D3 decided. It is not a
second list to keep in step by hand: a test reads `deploy/systemd/` and asserts that the
units with `WantedBy=home-monitoring.target` are exactly the registry's non-`WATCH` units,
the same way `tests/test_install_script.py` already holds every unit file to D9's settings.
`UNITS` in `src/home_platform/ui/journal.py` — today a hand-kept second list — becomes a
projection of the registry, so the log view's allowlist cannot drift from it.

**Not a database table.** Everything on the Pi has to be derivable from the tip of
`production` plus `docs/MANUAL_STEPS.md`; a row that says a unit should exist is state that
is not.

**`platform-ui` is restart-only.** Stopping the UI from the UI leaves nothing to start it
again but SSH, so the page never offers it. **Units outside the target are watched and never
controlled** — mosquitto, ollama and the root `pi-sleep` timer from #209 are on the page so the
diff shows them, and no grant in D4 names them.

### D2 — Discovered state is read from systemd with `systemctl show`, on demand, unprivileged

The UI reads `LoadState`, `ActiveState`, `SubState`, `NRestarts` and
`ExecMainStartTimestampMonotonic` for every registered unit in **one** `systemctl show` subprocess,
argument vector and never a shell, the way `journal.py` already runs `journalctl`. It runs
only while a browser is connected, at the status strip's existing interval, so an unwatched
Pi spends nothing on it. Reading unit state needs no privilege and no polkit rule.

**No per-host agent.** The process that would read systemd for units that never connect to
the broker already exists and already reads systemd's journal: it is `platform-ui`.

**Both paths earn their place, because they report different facts.** systemd says whether
the process is *running*; the retained status topic says whether the service is *connected to
the bus*, and it is the only one of the two another service can subscribe to. The page shows
both, and the interesting row is the one where they disagree, which is the diff #7 asked for:

| Declared | systemd | Bus | Reads as |
|---|---|---|---|
| yes | `not-found` | — | declared, not installed |
| yes | `active` | `online` | running |
| yes | `active` | `offline` or absent | running, not on the bus |
| yes | `failed` / `activating (auto-restart)` | — | crash-looping, with `NRestarts` |
| yes | `inactive` | — | stopped |

**`ExecMainStartTimestamp` is wall-clock time at the moment of start**, and a unit started at
boot starts before NTP has corrected the clock (ADR 0008 D8). Measured on 2026-10-09: four
minutes after a 09:48 boot, `platform-ui` and `mosquitto` read `ExecMainStartTimestamp=01:14:42`
— the previous halt. The page shows uptime from `ExecMainStartTimestampMonotonic` against the
host's monotonic clock, never the wall-clock value.

### D3 — `DEGRADED` is self-reported, and the platform never infers it

A service publishes `DEGRADED`, with `detail`, when it is running and connected but an outbound
dependency it needs is failing — a mail provider refusing, an LLM provider timing out. Only the
service knows that, the same way only the service knows it is ready (ADR 0001 D6).

The platform does **not** compute `DEGRADED` from a disagreement in D2's table. That would need
a timeout to tell "starting" from "stuck", which is the heuristic ADR 0002 D7 exists to avoid,
and the table already says what is wrong in better words than one enum value can.

### D4 — Start, stop and restart are a polkit grant to `briefing`, scoped by unit and by verb

One rule file, shipped in `deploy/polkit/` and installed to `/etc/polkit-1/rules.d/`:

```js
polkit.addRule(function (action, subject) {
    if (action.id !== "org.freedesktop.systemd1.manage-units" || subject.user !== "briefing") {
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

The lookup goes through `hasOwnProperty` because `allowed[unit]` on a plain object also answers
for inherited names — `constructor`, `toString` — and a unit name is caller-supplied.

The UI then runs `systemctl --no-ask-password <verb> <unit>` as itself, behind
`require(Capability.SYSTEMD, profile)`. A test holds the rule's table equal to D1's `Control`
values, so the registry, the target and the grant are one list stated three times and checked,
not three lists. The file is JavaScript because that is polkit's rule language; it is
configuration, in the same sense a unit file is, and no Python imports it.

**What the grant gives `briefing` that it does not already have, precisely.** `briefing` already
owns both processes and can signal them — `kill` is a stop that systemd's `Restart=on-failure`
undoes, `kill -STOP` is one it does not. Start runs fixed code from the `production` checkout,
under the same uid, inside the same sandbox. So the new power is a **stop that systemd honours**,
on two units the account already runs, and nothing on any unit it does not. That is the smallest
grant that does the job, and it is stated rather than bounded away.

**Install is a manual step and an allowlist entry**, the shape `BRIEFING_UNIT` already has —
install one pinned file as root. `install.sh`, the sudoers allowlist and `MANUAL_STEPS.md` change
together, as `tests/test_install_allowlist.py` already forces. Installing a root-read rule from a
path `michi` writes is root-equivalent by composition, which is the honest limit #59 recorded for
the allowlist and is not widened by this.

**The control path stays on one host.** polkit judges a local uid over the local system bus;
nothing in this design can be reached from another machine, and nothing in it would carry over if
one were added.

### D5 — There is no control topic and no `ServiceCommand`

Control does not travel on the bus. Nothing in `home_platform.bus.contracts` changes, so the
questions a bus command raises — request/response correlation on a bus that has none, a retained
command replaying on reconnect, which account may publish it — do not arise. The bus still carries
what it carries today: status, and notifications.

This is the decision most worth reopening if the premise changes: **reopen D5 if** a caller other
than the platform UI ever needs to start or stop a unit — an agent, a sensor node, another host.
That caller would need a contract in `contracts.py`, its own broker account and the ACL D8 has so
far deferred, and none of it should be built before there is a caller.

### D6 — The UI holds start/stop, and ADR 0005 D7 is amended

D7 accepted the forgeable `Tailscale-User-Login` header because "the set a forgery buys is what the
UI may do", and ADR 0008 D5 widened that set to a bounded future schedule. This decision widens it
again, so the ground is restated rather than inherited.

**What a forged header now buys:** start, stop or restart of `briefing-agent`, and restart of
`platform-ui`. Nothing on mosquitto, ollama, `pi-sleep` or any unit outside D1's table, and no
verb but those three — the grant in D4 is enforced by `polkitd`, not by the web process, so a
compromised UI cannot ask for more than the rule allows.

**Who can forge it, and what it costs them:**

- **`briefing`** — gains nothing it lacks beyond D4's honoured stop. A compromised `briefing` is the
  agent, and can already decline to do its job.
- **`michi`** — is already root-equivalent (ADR 0005 D7, #59).
- **Any other local account** — a service user such as `ollama` — gains something real: it can stop
  the briefing, which it cannot do today. It cannot start anything that is not already the
  platform's code, and every request is recorded and announced under D7. That is a denial of service
  against the briefing, recoverable with one tap, visible on the phone, and it is accepted on those
  terms.

**Reopen D6 if** the controllable set grows beyond units that run as `briefing`; if a verb other
than start, stop and restart is added; or if a second non-platform account appears that is trusted
less than `ollama` — each makes the forgery buy more than a recoverable stop. D7's own reopen
condition about a second account stands unchanged.

### D7 — Every action is recorded before it runs and after it returns

The UI writes one row **before** calling `systemctl` — who (the header's login, or `none` when the
action was refused for its absence), when, the unit, the verb — and completes it **after**, with the
exit status and the `ActiveState` read back under D2. A row with no outcome is a request that never
returned, which is the case an audit most needs to show.

- **Where:** an append-only SQLite table under `layout(profile).state`, owned by a new
  `home_platform.audit` module. `docs/SECURITY.md` already describes the audit log as append-only
  SQLite; it lives in platform code so that the agent's own audit can move there rather than the UI
  importing an agent (architecture rule 7). Not the journal: it is volatile (#196), and an audit that
  vanishes at the next reboot is not one.
- **Also logged** as one structlog line, so the log view shows it in place among the unit's own
  lines.
- **Also announced** as a `Notification` on `home/notify/telegram`, so a stop nobody meant is seen on
  the phone. `platform-notifier` has no unit on the Pi yet, so until it does, that message is published
  to nobody; the row in SQLite is the record either way.

`platform-ui.service` gains `ReadWritePaths=` for its state directory. #208 needs the same for the
sleep schedule (ADR 0008 D6), and whichever lands first adds it.

### D8 — Readiness is a separate issue, and nothing here waits for it

ADR 0001 D6's `Type=notify` and `READY=1` are not built: both units are `Type=simple`, and
`install.sh` still checks `is-active`. Until they are, `systemctl restart` returns once the process
has forked, and D7 records exactly that. Once they are, the same call blocks until `READY=1` and the
recorded outcome becomes "ready", with no change here. Readiness is filed as its own issue under
this one, and the registry ships without it.

### D9 — Off the Pi, control raises and the page says so

`Capability.SYSTEMD` is production-only. In a development profile and in the Docker stack (#32) the
page renders the registry with "not on this host" in place of a state, and a start/stop request
raises `CapabilityError` rather than pretending — architecture rule 8. Containers do not log to the
host journal, so the log view has the same answer there, which is ADR 0005's to keep.

## Consequences

**Nothing new listens.** No port, no subscriber, no helper — architecture rule 4 is untouched.

**`docs/SECURITY.md` gains a section on the polkit grant**, beside *systemd sandboxing*, and its
*Audit log* section says where the platform's audit lives. `docs/ARCHITECTURE.md` describes the
registry. Those land with the implementation issues, not with this ADR.

**D4 was measured on the Pi on 2026-10-09 and the ADR accepted on it.** The commands and the
full output are in `MANUAL_STEPS.md`, *polkit, measured under #7 on 2026-10-09*:

1. `polkitd` 126 is installed, `polkit.service` is active, and it reads JavaScript rules from
   `/etc/polkit-1/rules.d`. `manage-units` defaults to `auth_admin_keep`, and the admin rule is
   `unix-group:sudo`, which holds `michi` alone.
2. Asked by `pkcheck` for a process running as `briefing` in `platform-ui.service`'s sandbox, the
   rule answers `YES` for exactly start, stop and restart on `briefing-agent.service` and restart
   on `platform-ui.service`. Every other pair asked — `reload` and `kill` on the agent, start and
   stop on the UI, `mosquitto`, `pi-sleep.timer`, `ssh` — stays a challenge, which
   `--no-ask-password` turns into a refusal.
3. A real `systemctl --no-ask-password restart briefing-agent.service` from that sandbox exited 0
   and the unit came back `active (running)`; a real `stop mosquitto.service` exited 1 with
   `Interactive authentication required.` and the broker stayed up. `NoNewPrivileges=yes` does not
   stand in the way, as expected: polkit judges the caller over D-Bus, and no setuid is involved.
4. Removing the file put the restart back to a challenge, with no polkit restart needed.

**A grant the vendor already ships, found by the same measurement.** Without this rule,
`systemd-timesyncd.service stop` answers `YES` for `briefing` — for any local subject. Raspberry Pi
OS ships three rules in `/usr/share/polkit-1/rules.d`, from the `gui-pkinst`, `gui-updater` and
`rp-prefapps` packages, that grant `manage-units` on that unit with no test on the subject. So any account on the Pi can stop time sync; once the kernel drops its
synchronised flag, ADR 0008 D8's gate stays shut and the Pi stays awake until the next boot. That fails safe, nothing in this ADR widens it, and it is recorded
rather than overridden: an override is a second rule file whose only job is to fight a vendor
package, and it reopens if the sleep schedule ever enacts on a clock that is not synchronised.

**The implementation issues** are filed under #7, each its own branch:

- #247 — `home_platform.registry`, the target test, `journal.UNITS` derived from it, and the `systemctl
  show` read path with D2's table on the dashboard.
- #248 — `Type=notify` and `READY=1` for both units, and `install.sh` waiting on readiness — ADR 0001 D6.
- #249 — the polkit rule, its install, the allowlist entry and its `MANUAL_STEPS.md` box.
- #250 — `home_platform.audit`, and the start/stop actions in the UI behind the header and the capability.
- #251 — a unit for `platform-notifier`, so D7's announcement reaches someone.

## Alternatives considered

**A privileged helper subscribed to a control topic.** The shape #7 first proposed. Rejected: it puts
a root process on the far side of a broker whose only credential is shared with the agent, so the
authentication it relies on does not separate callers (*Context*). Making it safe needs a dedicated
account, the ACL ADR 0002 D8 defers to the LAN sitting, request correlation and a non-retained command
— all to reach the same two verbs on the same two units D4 grants directly. **Revisit if** D5 reopens.

**Sudoers entries for `briefing`.** Rejected twice over: ADR 0008 D2 gave `briefing` no sudo on purpose,
and `NoNewPrivileges=yes` stops `sudo` working inside the UI's unit at all, so it would also cost the
sandbox. polkit decides in its own process and needs neither.

**A root `oneshot` reading a desired-state file**, the way ADR 0008 enacts the schedule. Rejected: ADR
0008 D5 is explicit that the comparison carrying it fails for an immediate action, and a desired-state
file is a second source of truth beside systemd's own, reconciled up to a minute late. **Revisit if** a
control is ever wanted that is a *future* state rather than an action now.

**A per-host agent publishing systemd state over MQTT.** Rejected under D2: it is a new process to read
what `platform-ui` can read directly, and the only subscriber is the UI. **Revisit if** a second consumer
of unit state appears — an alerting service, for instance, which ADR 0008 notes does not exist.

**A D-Bus client library** (`dbus-fast`, `jeepney`) subscribing to systemd's `PropertiesChanged` instead
of running `systemctl show`. Push instead of a bounded read, and a new dependency plus an async D-Bus
client to own. Rejected for now because D2 reads only while a browser is open, so there is no idle cost to
remove. **Revisit if** D2's read shows up in the Pi's CPU or I/O while a page is open.

**The registry as a database table.** Rejected under D1: it is state not derivable from `production`.

**Inferring `DEGRADED` from D2's disagreements.** Rejected under D3: it needs a timeout heuristic, and the
table states the disagreement more precisely than the enum.

**Telling the tunnel from a local caller** — `tailscale serve` to a unix socket and `SO_PEERCRED` on the
peer, so a forged header from another local account is refused. The real fix for D6's third bullet, and a
change to ADR 0005 D6 and its `ssh -L` fallback that ADR 0005 D7 says deserves its own ADR. Rejected here
because what it buys is a stop of the briefing, recorded and announced. **Revisit if** D6 reopens.

**A Telegram tap gate on stop**, as ADR 0008 considered for the schedule. Rejected for the reason ADR 0008
gives: the conversation adapter lives in `briefing_agent`, and lifting it into a shared module is larger
than the action it would gate. **Revisit if** the controllable set grows under D6's reopen condition.
