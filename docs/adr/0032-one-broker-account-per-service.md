# 32. One broker account per service, each confined by an explicit ACL, before the LAN listener

- **Status:** Accepted
- **Date:** 2026-12-24
- **Issue:** #587; D4 and D5 rewritten under #823
- **Supersedes:** ADR 0012 D6's verdict that the ACL waits for the LAN listener, and ADR 0024
  D4's second half, that the broker account stays shared. Both are rewritten in place to
  point here. ADR 0002 D8's order stands: the ACL still goes on before the listener, and
  now goes on well before it.

## Context

#587 asked "if it is worth using it and give diffrent serbices diffrent accoutns currently
everzhone has the same user and password". Walk part 2, the bus (#576), answered *whether* in
its Stage 2, agreed by the operator on 2026-10-31: **do it now, on loopback, before the LAN
listener.** This ADR decides *how*.

### What exists

Read on `origin/main` at `dfa4480` and on the Pi at `fe85555` on 2026-10-30, in the walk's
Stage 1.

- **One account, `platform`, for five units.** `platform-ui`, `platform-notifier`,
  `platform-sentinel`, `platform-metrics` and `platform-updates` each name
  `platform.mqtt-username` and `platform.mqtt-password` in `LoadCredential=`, as
  `home_platform.registry.MQTT` declares. Each connects with its own client ID, but the
  broker authenticates only the account.
- **No ACL.** `/etc/mosquitto/acl` is absent; `conf.d/auth.conf` is `allow_anonymous false`
  and `password_file /etc/mosquitto/passwd`, which holds one entry. The broker listens on
  loopback only, mosquitto `2.0.21-1`.
- **Who uses which topic**, from the code:

  | Unit | Bus name | Writes its status | Writes alerts | Reads |
  |---|---|---|---|---|
  | `platform-ui` | `platform-ui` | yes | yes, unit-control actions | every status |
  | `platform-notifier` | `notifier` | yes | no | every alert |
  | `platform-sentinel` | `sentinel` | yes | yes | nothing |
  | `platform-metrics` | `metrics` | yes | yes, the disk forecast | nothing |
  | `platform-updates` | `updates` | yes | yes | nothing |

- **Every alert goes to one topic shared by all senders**, and `Notification.service` is
  the only name it carries. Neither MQTT 3.1.1 nor 5 tells a subscriber who published.
- **A status names its service in the topic**, `home/system/{service}/status`. #618 drops the
  duplicate `SystemStatus.service`, so the topic is the only name.
- **A refused publish is silent.** The adapter speaks MQTT 3.1.1, where mosquitto drops a
  denied publish and acknowledges it as delivered. Under MQTT 5 the PUBACK carries a reason
  code, but `aiomqtt` 2.5.1's `_on_publish` discards it. Read in this checkout's `.venv`.

**What that allows:** any one platform unit, if compromised, can publish another unit's
status, such as `sentinel online` while the sentinel is down, or an alert in another unit's
name. The most exposed unit is the UI, which is reachable through the tunnel. Nothing off the
Pi can do either today.

### What mosquitto offers

From `mosquitto.conf(5)` and the shipped `aclfile.example`, for 2.0:

- `user <name>` followed by `topic [read|write|readwrite] <filter>` lines grants that account
  those topics.
- `pattern … <filter>` substitutes `%u` (username) or `%c` (client ID), and applies to
  **every** account.
- With `acl_file` set, an account with no matching line is denied, loopback included.
- `SIGHUP` reloads the password file and the ACL without dropping a client.

## Decision

### D1 — Each broker unit has its own account, named by its bus name

The account is the unit's `bus` name from `home_platform.registry`: `platform-ui`, `notifier`,
`sentinel`, `metrics`, `updates`. `platform-updates` gains `bus="updates"`, which is already
its `SERVICE`. **The account name and the topic segment come from the same registry field**,
so a unit cannot write under one name and authenticate under another.

The username is not a secret (ADR 0024 D2), so it stops being a credential: it is read from
the registry. The password is one credential per unit, `<owner>.mqtt-password` under ADR 0024
D1's naming (`ui`, `notifier`, `sentinel`, `metrics`, `updates`). `platform.mqtt-username`
and `platform.mqtt-password` are deleted once the switch in D6 is done. A development `.env`
leaves the password unset, and the local broker stays anonymous.

### D2 — Alerts get one topic per sender, and the notifier delivers only from known senders

Each sender publishes its alerts on `home/notify/{service}`, a keyed `Pattern` in
`contracts.py`, and the notifier subscribes to `home/notify/+`. Then:

- `Notification.service` is dropped, as #618 drops `SystemStatus.service`. The notifier
  takes the sender from the topic key.
- **The notifier delivers only from senders the registry names as alert publishers**, and
  drops and logs any other key. The topic is a trust boundary once a LAN listener exists, and
  an allowlist costs one set lookup. An ACL that a later hand edit widens does not then
  become a way to make the Pi send.

The topic ends at the sender and names no channel; which channels deliver is the
notifier's choice alone (ADR 0035, D6). Both families read sender first, as
`home/system/{service}/status` does.

### D3 — The ACL is explicit per account, with no `pattern` line

Each account gets exactly the topics its row in *What exists* needs:

```
user platform-ui
topic write home/system/platform-ui/status
topic write home/notify/platform-ui
topic read home/system/+/status

user notifier
topic write home/system/notifier/status
topic read home/notify/+

user sentinel
topic write home/system/sentinel/status
topic write home/notify/sentinel
```

… and the same two `write` lines for `metrics` and `updates`. A Last Will is published on the
unit's own status topic, so the `write` grant covers it.

**`pattern write home/system/%u/status` was the walk's proposal and is rejected here**,
because a `pattern` applies to every account. The first sensor account would gain
`home/system/sensor-kitchen/status` and `home/notify/sensor-kitchen`, and with them a way
to make the Pi send from the LAN. Eleven explicit grant lines cost less than that.

### D4 — The registry declares the grants, and the ACL is rendered from it

`registry.Unit` declares whether a unit writes alerts and which statuses or alerts it reads.
`home_platform.bus.acl.render` writes the ACL from the units of core and of each enabled
add-on (ADR 0040, D5). The tracked `deploy/mosquitto/acl` is core's rendering, and a test
fails when it differs from what core's registry implies. This is how ADR 0024 D6 holds the
unit files to their credentials. Core's grant list stays reviewable in git, and an add-on's
lines are reviewed in its manifest.

A sensor account's lines go into the same file when its node exists (ADR 0014 D1 and D5).
Its name is not a secret.

### D5 — `install.sh` installs the rendered ACL; the accounts' passwords stay a manual step

- **The ACL** is rendered for `[addons] enabled` by `python -m home_platform acl` and
  installed by `install.sh` as `/etc/mosquitto/acl`, `root:mosquitto 0640`, through one
  allowlist line (ADR 0018). The broker is reloaded only when the content changed. That
  adds no new class of privilege: the deploy user already installs unit files that run as
  root.
- **The `acl_file` line** in `conf.d/auth.conf` is a one-time hand step in the switch (D6).
  After it, the ACL changes only through a deploy.
- **The password file** holds hashes of secrets and is never tracked. An account is added
  with `mosquitto_passwd -b`, without `-c`, in the same sitting as its credstore entry, under
  `docs/MANUAL_STEPS.md`, *Setting a credential* (ADR 0024 D8).
- **Each new password is generated long**, not copied from `platform`'s 8 characters, so ADR
  0012 D6's listener precondition is met by the switch itself.

### D6 — The switch runs in one attended sitting, accounts first and the ACL last

No step leaves a unit unable to reach the broker:

1. **Accounts, by hand.** The five accounts go into `passwd` beside `platform`, and the five
   credstore entries are written. Then `systemctl reload mosquitto`. With no ACL, every
   account can do everything, so nothing breaks.
2. **The release.** D1, D2 and D4's code, promoted. `install.sh` restarts every unit, each
   now under its own account, and installs `/etc/mosquitto/acl`, which nothing reads yet.
   `check-broker --unit <unit>` passes for each of the five.
3. **The ACL.** `acl_file /etc/mosquitto/acl` goes into `auth.conf`, then a restart.
4. **Verify**, because a refused publish is silent (*What exists*):
   - `check-broker` passes for each unit;
   - the panel shows five fresh statuses, which proves each account's status write;
   - a restart from the UI's unit control arrives in Telegram, which proves an alert write
     end to end;
   - an account is refused a topic it holds no line for. How `check-broker` proves that
     against 2.0.21 is the child issue's to measure.
5. **Retire `platform`** from `passwd` and the credstore, then reload.

**Undo** for steps 3 to 5: remove the `acl_file` line and restart. With the line gone, the
broker accepts every account again without confining any of them.

## Follow-ups

Filed under #587, which closes when the last of them closes.

1. **Feat**, #624 — per-unit broker accounts in code: the registry, `broker_settings`, the five unit
   files, `.env.example` and `check-broker --unit` (D1).
2. **Feat**, #625 — per-sender alert topics: `contracts.py`, the four alert publishers, the
   notifier's keyed subscription and sender allowlist, and `Notification.service` dropped
   (D2).
3. **Chore**, #626 — the ACL and the switch: `deploy/mosquitto/acl` with its test, `install.sh`
   and the allowlist line, a refusal probe in `check-broker`, and `docs/MANUAL_STEPS.md`
   rewritten for D6 and for the listener section's ACL sketch (D3–D6). Blocked by #624 and #625.

The rewrite of ADR 0002's D5 and D8 to match is #619's.

## Consequences

**A compromised unit speaks only for itself.** The UI can no longer report the sentinel
online or send an alert in the sentinel's name. It still reads every status, which it shows,
and still alerts in its own name.

**A wrong ACL drops messages silently.** D4's test catches a drift between the file and the
registry. D6's verification catches a broker that loaded something else. Nothing at runtime
tells a publisher it was refused, while `aiomqtt` discards the reason code.

**The cost is five credstore entries instead of one**, five passwords to rotate, one more
allowlist line, eleven ACL grant lines, and one attended sitting. The cost recurs only when a
unit joins the bus, as one registry row, its ACL lines and one manual step.

**The LAN listener's sitting gets shorter.** Accounts, the ACL and long passwords are already
in place. What remains is the sensor accounts, their lines and `lan.conf`.

## Alternatives considered

**Keep the one `platform` account.** ADR 0012 D6's position. Rejected: any unit can speak for
any other, and the ACL is owed before the listener anyway. **Reopens** if the bus shrinks to
one publisher.

**`pattern` lines with `%u`.** One line per topic family for every unit. Rejected in D3: a
pattern grants every account, sensors included. **Reopens** if mosquitto gains patterns
scoped to a group, or if the dynamic security plugin below is adopted.

**mosquitto's dynamic security plugin**, with roles and groups. Rejected: the grants live in a
broker-managed JSON file edited over `$CONTROL` topics, not in a reviewable file held by a
test, and it replaces `password_file`. **Reopens** at a count of accounts where the plain ACL
is hard to read, or when grants must change without a deploy.

**Sign each payload per sender**, an HMAC key per unit. Rejected: every unit still needs its
own key, and every consumer needs verification code, where the broker does this with none.
**Reopens** if a message has to be trusted after passing a broker this platform does not run.

**One alert topic, trusting `Notification.service`.** Rejected: that field is the gap. **Reopens**
never while the field can be set by any publisher.

**MQTT 5, so that a refused publish raises.** Rejected for now: `aiomqtt` 2.5.1 discards the
PUBACK reason code, so it buys nothing. **Reopens** when `aiomqtt` surfaces it, and then a
refused alert becomes a logged `BusError` rather than silence.

**Generate the ACL from the registry at deploy time.** No drift at all. Rejected: the grants
would never appear in a diff, which is ADR 0024 D4's reason for keeping them in the unit
files. **Reopens** if the hand-kept file and its test become the slower path.

**Do it with the LAN listener.** Rejected by the walk's verdict: loopback, with only our own
units to break, is the cheaper sitting. The contract changes are cheapest before a node
exists.

## Sources

- #576, Stage 1 and Stage 2, the verdict at
  https://github.com/MichaelWeinhold/home_monitoring/issues/576#issuecomment-6541738627.
- `src/home_platform/bus/contracts.py`, `src/home_platform/bus/settings.py`,
  `src/home_platform/bus/__main__.py`, `src/home_platform/registry.py`,
  `src/home_platform/presence.py`, and the alert publishers in `sentinel/`, `metrics/`,
  `updates/` and `ui/control.py`, on `dfa4480`.
- `.venv/lib/python3.12/site-packages/aiomqtt/client.py`, 2.5.1, `_on_publish`.
- `mosquitto.conf(5)` and `aclfile.example`, mosquitto 2.0: `user`, `topic`, `pattern`,
  default deny under `acl_file`, `SIGHUP` reload.
- `docs/MANUAL_STEPS.md`, *MQTT broker*; ADR 0002 D5 and D8, ADR 0012 D6, ADR 0014, ADR 0018,
  ADR 0024 D1, D2, D4, D6 and D8.
