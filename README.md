# home_monitoring

Self-hosted monitoring for a Raspberry Pi. It turns sensor readings on an MQTT bus into
alerts, follows the Pi's journal and boots, says when the host has updates due, puts the
Pi to sleep on a schedule and brings its Wi-Fi back, and shows all of it in one SvelteKit
UI. Each part is a small sandboxed systemd unit with a typed bus contract, and every
decision behind it is an ADR. Optional add-ons sit beside the core, and a Pi with none
enabled is a complete system.

![The platform UI's dashboard: six services online, each with its systemd and bus state, above the table of units](docs/images/dashboard.png)

*The dashboard, rendered with sample data.*

## What core watches

- **The house.** `platform-readings` turns a sensor reading that crosses a threshold in
  `[readings]` into an alert, and again when it comes back, never on every reading.
- **The journal.** `platform-sentinel` follows the whole journal and alerts on every
  record at critical or above, repeats collapsed and storms capped.
- **The host's health.** `platform-metrics` samples temperature, storage, memory, load and
  the fan once a minute, and the UI's Monitor page draws the history.
- **Boots.** `journal-archive` keeps the journal across shutdowns, and the boot ledger
  says how each run ended and how long the Pi was off.
- **Updates.** `platform-updates` reads what the Pi still has to install, daily, and says
  so when it changes and once a week while it stays due.
- **Sleep and Wi-Fi.** `pi-sleep` halts the Pi on the schedule the UI sets, with a wake
  alarm armed, and `pi-wifi` reactivates a Wi-Fi connection that dropped.
- **The platform itself.** Every unit announces its state on the bus, with a Last Will
  for when it dies, and the dashboard shows each unit's systemd and bus state side by side.

One notifier delivers every alert, and one UI shows and controls all of it.

## Status

What runs on the Pi today.

| Area | State |
|---|---|
| Sensor alerts | **Running.** `platform-readings` and the reading contracts. No sensor node publishes yet. → ADR 0014; ADR 0040, D10. |
| Critical alerts | **Running.** `platform-sentinel`, at the level the notifications page sets. → ADR 0015. |
| Host health | **Running.** `platform-metrics` and its history. → ADR 0021. |
| Boots and the journal archive | **Running.** `journal-archive` at shutdown and on a timer, and the boot ledger. → ADR 0011, ADR 0022. |
| Host updates | **Running.** `platform-updates`, a daily oneshot. → ADR 0013. |
| Sleep and Wi-Fi recovery | **Running.** `pi-sleep` and `pi-wifi` on a five-minute timer. → ADR 0008, ADR 0036. |
| Service bus | **Running.** mosquitto with one account per unit and an ACL. → ADR 0002, ADR 0032. |
| Alerting | **Running.** `platform-notifier`, outbound Telegram on its own bot token. → ADR 0035. |
| Platform UI | **Running.** `platform-ui` on loopback behind `tailscale serve`: dashboard, logs, boots, monitor, power and notification settings, and audited start, stop and restart. → ADR 0005, ADR 0010, ADR 0041. |
| Add-ons | **Running.** The uv workspace under `addons/`, the `Addon` manifest, and `install.sh` installing exactly the enabled set. → ADR 0040. |
| Briefing add-on | **Answers `/ping`.** Its next step, a morning message with the weather and the giveaway triage, is [#780](https://github.com/MichaelWeinhold/home_monitoring/issues/780). |

The design is in `docs/`:

| Document | What it covers |
|---|---|
| [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) | Core and the add-ons, the briefing add-on's ports and pipeline, storage, deployment |
| [docs/SECURITY.md](docs/SECURITY.md) | The threat model: network posture, systemd sandboxing, outbound classes, the polkit grant, secrets, and prompt injection in the add-ons |
| [docs/ROADMAP.md](docs/ROADMAP.md) | The briefing add-on's phases, and what the platform has built |
| [docs/MANUAL_STEPS.md](docs/MANUAL_STEPS.md) | The console steps that cannot be scripted, one file per subsystem under `docs/manual-steps/` |
| [docs/adr/](docs/adr/) | Every decision, what was rejected, and what would reopen it |

## Architecture

```mermaid
flowchart LR
  nodes["sensor nodes"] -->|readings| broker
  subgraph pi["Raspberry Pi"]
    broker[("mosquitto<br/>one account per unit")]
    watchers["platform-readings<br/>platform-sentinel<br/>platform-metrics<br/>platform-updates"]
    addons["add-ons, when enabled"]
    notifier["platform-notifier"]
    ui["platform-ui<br/>on loopback"]
    host["journal-archive<br/>pi-sleep · pi-wifi"]
    state[("journal · boot ledger<br/>metrics · sleep schedule")]
    broker -->|readings| watchers
    watchers -->|alerts, status| broker
    addons -->|status| broker
    broker -->|alerts| notifier
    broker -->|status| ui
    watchers --> state
    host --> state
    state --> ui
  end
  notifier --> telegram["Telegram"]
  browser["browser on the tailnet"] -->|tailscale serve| ui
```

Every platform service is a systemd unit of its own, as its own user, with only the
credentials and the outbound reach its registry row declares. The services talk through
the broker, and each account may write only its own topics. No platform unit listens on
the LAN or the WAN; the UI is reached through a tunnel.

## How it is built

- **Every decision is an ADR.** `docs/adr/` records the context, the decision, every
  alternative rejected and the condition that would reopen it.
- **Every bus topic carries its payload type**, so a mismatch between two services is a
  `mypy --strict` error. → *The bus*, below.
- **Every unit is sandboxed.** Its own user, `ProtectSystem=strict`, an outbound class
  that bounds what it may reach, a polkit grant for exactly the verbs the UI runs, and an
  nftables policy on the host. → `docs/SECURITY.md`.
- **Anything only the Pi can do is a capability**, which raises when absent rather than
  returning a plausible zero. → *Capabilities*, below.
- **Agents write most of the code, behind gates.** Every issue is groomed, worked in its
  own worktree and merged as one squashed pull request. Hooks refuse a commit on the wrong
  branch, a malformed message, or a push before ruff, mypy strict and pytest pass.
  → [AGENTS.md](AGENTS.md).

The **rules** are in [AGENTS.md](AGENTS.md) and [CLAUDE.md](CLAUDE.md), and the split
is deliberate: this README carries the rationale, the narrative and the *why*; those
files carry the invariants, the commands and anything that constrains a change. Where
both need a fact, the rule is one line that points back here for the argument.

### Design commitments

These are the decisions the rest of the system is built around — the arguments, not the
rules. The rules they produce are numbered in [CLAUDE.md](CLAUDE.md#architecture-rules).

**Nothing listens on a port that anything else can reach.** Telegram runs on
long-polling; every other connection is outbound, including the MQTT subscribers,
which dial the broker. The platform UI is the one exception, and #8 decided how far
the exception goes: it binds loopback and is reached through a tunnel, so nothing on
the LAN or the WAN can reach this platform unasked. A request from one service to
another goes over a Unix socket under `/run`, which has no network address at all, and
only the units in the callee's callers group can open it.
→ `docs/adr/0005-platform-ui-frontend.md`, D6; `docs/adr/0033-requests-over-unix-sockets.md`.

**A validation error never reaches a human unformatted.** pydantic attaches the
input it rejected to the error it raises, and for two of the three failure shapes
that input is the *whole* dict rather than one field: a required field missing
while others are present, and a `model_validator` raising on a relationship
between fields. Both print every value the model was given, so one
`f"...: {error}"` on settings parsed from `.env` is a credential on stderr —
which is how `platform-notifier check-config` came to print `PLATFORM_BOT_TOKEN`
whenever `PLATFORM_CHAT_ID` was absent, the state a first run is in.
`home_platform.validation.complaints` formats `loc` and `msg` from
`error.errors(include_input=False)` and is the only way these are rendered. The
trap worth knowing: a field-level failure prints only that field, so a test built
on a bad value passes whether or not the leak is fixed. → #116.

### The bus

Services announce events to each other over MQTT, and **every topic carries its payload
type**. A request that needs an answer from one service is not an event; it goes over that
service's Unix socket instead (ADR 0033).
Topics and their payload models are defined together in one module,
`src/home_platform/bus/contracts.py`. If a topic is not in that module it is not on
the bus — no service builds a topic string by hand.

```python
def service_status(service: str) -> Topic[SystemStatus]:
    return SERVICE_STATUS.topic(service=service)


ALL_SERVICE_STATUS: Subscription[str, SystemStatus] = SERVICE_STATUS.keyed(
    lambda params: params["service"]
)
```

Publishing and subscribing then carry the payload type with them:

```python
await bus.publish(service_status("notifier"), SystemStatus(...))


async def on_status(service: str, status: SystemStatus) -> None: ...


await bus.subscribe(ALL_SERVICE_STATUS, on_status)
```

Four kinds of cross-service mistake are `mypy --strict` errors rather than runtime
surprises in another process: a payload on a topic it does not belong to, a
misspelled topic parameter, a handler whose signature does not match what it will be
handed, and `topic.split("/")[2]` at the receiving end — the wildcard segment arrives
typed.

| Topic | Payload | Unit | Retained |
|---|---|---|---|
| `home/system/{service}/status` | `SystemStatus` | — | yes |
| `home/notify/{service}` | `Notification` | — | no |
| `home/{room}/{device}/temperature` | `Temperature` | °C | no |
| `home/{room}/{device}/humidity` | `Humidity` | %RH | no |
| `home/{room}/{device}/power` | `Power` | W | no |
| `home/{room}/{device}/energy` | `Energy` | kWh | no |
| `home/{room}/{device}/contact` | `Contact` | open / closed | no |

**A sensor reading is one topic per quantity.** The last segment names the reading, so a
DHT22 publishes temperature and humidity to two topics rather than colliding on one
`/value`; the unit is fixed by the topic and carried in no field, and each range is an
allowlist, which is also what refuses the `NaN` a failed sensor read produces. A reading
carries a `kind` the topic already says, so a node misconfigured onto the wrong topic is
refused on receive rather than read as a plausible 48 °C. The room and the device arrive
as a `Sensor(room, device)` key. **No node exists yet** — the contract is what lets the
console sitting that opens port 1883 be about the broker rather than about the schema.

Core's `platform-readings` is what reads one, with no add-on enabled, and it is
deliberately not a feed: a reading becomes an alert on `home/notify/readings` when it
**crosses a threshold** and when it comes back, never once a minute. It keeps the band per
sensor and quantity, a quantity with no threshold in `[readings]` reaches nobody, and a
door contact needs no threshold because its two states are the event; the notifications
page mutes either kind, and contact changes start muted. Configuration names the quantity
and the bounds and **never a topic** — a topic is in `contracts.py` or it does not exist,
and a config key that could name one that does not was the half-built part this replaced.
The reasoning, including why a reading is never retained and why the node emits this JSON
itself instead of an adapter normalising ESPHome's, is in
[docs/adr/0014-sensor-reading-payloads.md](docs/adr/0014-sensor-reading-payloads.md).

**Conventions.** QoS 1 throughout. Status is retained so a late subscriber learns the
current state; alerts never are, because a retained alert re-fires on every reconnect.
Every long-running service connects with a **Last Will** that publishes `offline` on its
own status topic, so the broker announces a service that died without any heartbeat loop;
the bus republishes the service's current status on every reconnect. The notifier holds a persistent
session, so the broker queues alerts for it while it is away, and a publisher holds what
it publishes during a drop until it reconnects. The limits of both are ADR 0002, D6.

**A Last Will has no timestamp — `at` is `null`, on purpose.** MQTT fixes the will
payload at connect time and the broker republishes those exact bytes later, so any
timestamp inside one would say when the service *started*, off by the whole uptime. A
consumer that sees `null` knows the time is unavailable and can use its own receive
time; a consumer handed a wrong timestamp cannot tell. Statuses a service publishes
itself are always stamped.

**A broker that refuses a credential is not a broker that is down**, and the platform
says which it was. The connect loop carries the last refusal out to whoever started the
bus, so `[code:135] Not authorized` reads as a refused account rather than as silence —
the two are different operational problems and only one of them is the broker's fault.
`platform-ui` then serves the page anyway, with the bus marked unreachable and the log
view working, because a credential is not a fault that restarting repairs; the notifier,
whose only input is the bus, still exits. → ADR 0005, D10, and
[#206](https://github.com/MichaelWeinhold/home_monitoring/issues/206).

Payloads are pydantic models serialised as JSON — validated on receive, and readable
in `mosquitto_sub` when something is wrong at 07:00. The reasoning, and what was
rejected, is in [docs/adr/0002-service-bus.md](docs/adr/0002-service-bus.md).

**Each unit speaks only for itself on the broker.** It refuses anonymous clients, and each
platform unit connects under its own account, named by its `bus` name in the registry, so the
account and the topic segment it writes cannot drift apart. `deploy/mosquitto/acl` gives each
account exactly its own status topic, its own alert topic if it sends alerts, and the one
family it reads, and a test holds the file to the registry. A compromised UI can no longer
report the sentinel online or alert in its name. The broker is still bound to loopback; the
ACL had to come before the LAN listener the sensor nodes need, since that listener makes
`home/notify/{service}` reachable from anywhere on the LAN. → ADR 0032; ADR 0002
D8; `docs/manual-steps/mqtt-broker.md`.

### Alerting

`platform-notifier` is a service of its own: it subscribes to `home/notify/+`,
owns the platform bot token, and performs the HTTP. The sender is the topic segment, never a
payload field, and the notifier delivers only from units the registry marks `alerts`; any
other sender is dropped and logged. → ADR 0032, D2. Nothing else on the Pi holds that
token, and **the notifier owns the chat ID** — a publisher says what happened, never
where it goes.

It is outbound only. It never polls, never accepts a command, and opens no port; an
MQTT subscriber dials the broker. The briefing agent keeps its own separate bot for
the conversational thread, because a broken agent config must not take platform
alerting down with it.

Platform code publishes to the bus, and for one case that is not enough: a deploy
stops `home-monitoring.target`, so the notifier is down exactly when a failed release
needs reporting and an alert on the bus has no subscriber. That case needs a path
depending on neither the broker nor any Python here, and none is built yet: the
notifier #21 delivered covers everything but it.

### One repository, many services

**Every service built for this platform lives in this repository, as its own small
unit, in core or in an add-on.** Each one is an entry point and its own systemd unit.
Core is the root distribution, `home-monitoring`, in `src/home_platform/`. Each add-on is
a uv workspace member under `addons/<name>/`, a distribution of its own with its own
`pyproject.toml`.

**An add-on's folder holds everything it owns**: its code, its tests, its unit files, its
broker ACL lines, its polkit rule, its sudoers drop-in, its config example and its manual
steps. Deleting the folder deletes the add-on, and a reviewer sees its whole footprint in
one place (ADR 0040, D3).

**Core imports no add-on.** An add-on imports core and the library add-ons it declares,
and a service add-on never imports another (architecture rule 7). What two of them share
moves into core, or into a library add-on both declare. `tests/test_import_direction.py`
holds the direction, and `checks / check` runs core's tests with core alone installed, which
proves a Pi with no add-on runs (ADR 0040, D9).

**An add-on is on only while `[addons] enabled` names it.** It declares itself to core
through an `Addon` manifest in the `home_monitoring.addons` entry point group: its units,
their users and credentials. The registry, the UI, the sentinel and `install.sh` read it
from there, so none of them names an add-on (D4). `install.sh` syncs core and the enabled
add-ons alone, so an add-on that is off leaves no code, script or entry point on the Pi.
Turning one off is its teardown, *Turning it off* in its `MANUAL_STEPS.md`, which deletes
its units, grants and credentials and deletes its user last. `install.sh` refuses while a
turned-off add-on's unit file or user is still there (D5, D6). Each part validates only
the config tables it owns, and an add-on owns the table named after it, such as
`[briefing]` (D7).

What core and the add-ons share is one checkout, one `uv.lock` and one language, and that
is deliberate:

- **One commit is one version of the whole platform** (ADR 0001, D2). Every service moves
  together, so two components that talk to each other cannot be on different versions.
- **A bus contract changes in one commit** (ADR 0002, D4). Every publisher and subscriber
  is type-checked against `contracts.py` together, which is why the payloads can be plain
  pydantic models instead of a versioned, wire-compatible schema.
- **There is one deploy path.** What runs on the Pi is the tip of `production` plus
  `docs/MANUAL_STEPS.md` and the files it indexes (ADR 0004, D2) — one pull, one credential that can read one
  repository. A repository per service would mean a tip, a deploy key and a lockfile each.

A repository per service, shipped as container images, was weighed and rejected in
ADR 0001, *Alternatives considered*. **It reopens if a second language enters this
repository, or if a service needs a lifecycle genuinely independent of the rest.** An
ESPHome node's YAML is neither: it configures a device that publishes to the bus, and
nothing of it runs on the Pi. A repository per add-on was weighed in ADR 0040 and
rejected for the same two reasons. **It reopens if someone else writes an add-on, or if
one needs its own release cycle.**

A service built in another repository, in any language, is not part of this one and
may still run on the Pi as an add-on — behind a check rather than a ban (ADR 0031, D3).
Its folder here holds its manifest, which pins its revision, and its unit files. When
`[addons] enabled` names it, `install.sh` fetches exactly that commit. It runs as its own
unit and user with only its declared credentials, and it reaches the platform only over
bus contracts defined here. Moving it forward is a pull request here, so the Pi is still
the tip of `production` plus `docs/MANUAL_STEPS.md` and the files it indexes.

A package is the same trade at a smaller scale. One is added when it does something this
repository should not write itself, and the pull request that adds it says what it
replaces, who publishes it, whether it is maintained, its licence, what it pulls in and
whether it runs on the Pi (kit ADR 0009, D1).

### Profiles

The Pi is Linux and I develop on macOS and Linux, so anything that differs between the
deployed system and a development machine is derived from one profile rather than
hardcoded. `HOME_PLATFORM_PROFILE` selects it, and `home_platform.profile` is the only
place that reads it.

A state or config path is written in `home_platform.profile` and nowhere else; every
other module gets it from `layout(profile)`. A path that is the operating system's own
interface — a thermal zone under `/sys`, `/proc/device-tree/model`, the journal under
`/run/log/journal`, the apt history under `/var/log/apt` — is not a place we choose,
so it is written where it is read, behind a capability (see *Capabilities* below).

| | `development` | `production` |
|---|---|---|
| state | one directory under your OS user, shared by every unit | `/var/lib/<unit>`, one per unit (ADR 0024, D5) |
| log level | `DEBUG` | `INFO` |
| log output | readable console | JSON on stderr, filed by systemd in the journal |

There is no log *directory* in either profile, and `Layout` carries no `logs` field.
`configure_logging` writes to `sys.stderr` and opens no file, so in production systemd
files those lines in the journal (ADR 0001, D9) and in development they land in the
terminal.

**Unset means `development`, and that direction is deliberate.** The two mistakes are
not symmetric: an unset variable on the Pi gives a service writing state under a home
directory — obvious and harmless. An unset variable on a laptop, if the default were
`production`, gives a dev box writing to the real state paths and acting as the live
system. So `production` is never inferred, only asserted: each unit file sets it, and
`install.sh` refuses to install a unit that doesn't.

Two guards make a wrong value loud rather than quiet. `production` on anything that
isn't Linux exits non-zero, and an unrecognised value is an error instead of silently
meaning `development`. Every `check-config` prints the resolved profile, so which one a
process is in is never something you have to work out.

Branching on it looks like this — and note that the paths come from `layout`, so
neither profile has a literal path in it:

```python
from home_platform.profile import Profile, layout, resolve

profile = resolve()
places = layout(profile)
if profile.is_production:
    ...
```

### Capabilities

Some things only the Pi can do — read a thermal zone, drive GPIO, control units with
`systemctl`, ask `apt` what is still pending. `home_platform.capabilities` names them and
answers whether this process has them, so code that needs one asks instead of finding out
from a `FileNotFoundError`:

```python
from home_platform.capabilities import Capability, require

require(Capability.PI_HARDWARE, profile)
```

A capability passes two gates, in this order (ADR 0030):

1. **The profile allows it.** Every capability needs `production`, so a development run
   never touches the real hardware just because it happens to be within reach, and
   developing *on* the Pi still reports every capability unavailable. A Linux laptop has
   systemd and `/proc` too; reading them would give figures that are real but not the Pi's.
2. **A probe finds it on the host**, by looking, never by running anything:

| Capability | Present when |
|---|---|
| `pi_hardware` | `/proc/device-tree/model` starts with `Raspberry Pi`, and the thermal zone exists |
| `systemd` | `/run/systemd/system` is a directory, and `systemctl`, `journalctl` and `timedatectl` are on `PATH` |
| `packages` | `apt`, `dpkg-query` and `rpi-eeprom-update` are on `PATH` |
| `network` | `nmcli` is on `PATH` |

A probe runs once per process, on the first question about its capability; a deploy
restarts every unit, so a changed host is seen then.

`require()` raises `CapabilityError` naming the gate that refused — the profile and the OS,
or the first thing the probe found missing. The alternative — returning a plausible zero —
is the failure worth designing against: a temperature of 0 °C looks like a reading, and
something downstream will act on it. `home_platform.host.temperature()` is the first
caller and shows the shape.

`describe()`, which every `check-config` prints, answers `yes`, `no` (the profile refuses
it) or `missing` with the probe's sentence. `check-config` still exits 0 on a `missing`:
no unit needs every capability, and the call that needs one raises the first time it is
made.

Telegram and MQTT are **not** capabilities. A development run talks to the real bot and a
real broker — that is the point of testing in development.

### Relationship to the other repos

**`RasperyPi` and `home-utils` are deprecated, and this repository replaces them.**
They were read once, as prior art: the `home/system/{service}/*` topic layout was
worth keeping and is, the protobuf contracts were not and ADR 0002 records why, and
the shape of the Go `telegram/` service is written into #21. That reading is
finished. Every service this platform needed from them is rebuilt here, in Python, and
neither repository is read, imported, run or admitted as an outside service — the
check ADR 0031 puts on other repositories is not a way back for these two (D5).

Which is why the agent rule says *do not read them* rather than *read them carefully*.
What runs on the Pi has to be derivable from the tip of `production` plus
`docs/MANUAL_STEPS.md` and the files it indexes (ADR 0004, D2), and a checkout nobody
deploys from is not. Both checkouts were moved out of the development directory for the
same reason: the cheapest way to stop an agent reaching for prior art is for there to be
none within reach.

## How it runs

### Prerequisites

- Raspberry Pi 4/5, 64-bit Raspberry Pi OS
- Python 3.12 + [uv](https://docs.astral.sh/uv/)
- An MQTT broker on the Pi (mosquitto), with an account for each platform unit, named by its bus name
- A Telegram bot and your chat ID for platform alerts

An enabled add-on may need more; each says so in its own `MANUAL_STEPS.md`.

### Setup

```bash
cp .env.example .env          # development secrets, then chmod 600 .env
cp config.example.toml config.toml
cat addons/giveaways/config.example.toml >> config.toml   # each enabled add-on's table
uv sync --all-packages                 # core and every add-on, for development
uv run briefing-agent check-config     # validates config.toml, exits 2 on a problem
./deploy/systemd/install.sh            # installs and starts the systemd units
```

`check-config` is the fast way to find a typo before systemd does. `install.sh`
runs it too, and refuses to install a unit whose configuration is rejected.

The notifier is a separate process with the same idea:

```bash
uv run platform-notifier check-config   # broker, chat, topic — never prints the token
uv run platform-notifier run
```

So is the platform UI. It binds `127.0.0.1:8080` and nothing else, so it is opened on the
same machine, or through a tunnel on the Pi:

```bash
uv run platform-ui check-config         # broker and the loopback address it will bind
uv run platform-ui run                  # http://127.0.0.1:8080
```

The bus answers for itself as well, and that is the one `install.sh` runs, because it
needs no Telegram bot and no unit of its own:

```bash
uv run python -m home_platform.bus check-config   # host, port, account — never the password
uv run python -m home_platform.bus check-broker   # connects, and reports what it found
```

**Under `production` the broker credential is required**, and one half of it is refused in
every profile. A development run talks to an anonymous local broker, so the difference
comes from the profile rather than from a config key — architecture rule 5. `check-config`
is offline on purpose: it says the credential is configured, never that the broker would
accept it. `check-broker` is the one that asks, by connecting twice — once with the
credential, once without — because **only the anonymous refusal proves anything**. A
broker with `allow_anonymous true` accepts a credential and ignores it, so a connection
that works is not evidence that the account exists. It publishes nothing, and exits `1`
when the account is refused and `2` when the broker cannot be reached. With `--confined` it
also subscribes to `home/system/+/status` and exits `3` unless the ACL sends retained statuses
to `platform-ui` and none to any other account, because a refusal is otherwise silent. It
exists because the install-time check cannot tell a credential that is *present* from one
that is *right*, and a credential the broker does not know is refused, so the account has
to exist in mosquitto *before* `allow_anonymous false` reaches `conf.d`.
→ `docs/manual-steps/mqtt-broker.md`, *One account per platform unit*; #103, #205 and ADR 0032.

### Running it locally

systemd starts the platform's processes on the Pi. A development machine has no systemd
on macOS, and on Linux its systemd is not the deployed system, so Docker stands in for it:

```bash
cp .env.example .env          # fill in both bot tokens
cp config.example.toml config.toml   # and both chat IDs
cat addons/giveaways/config.example.toml >> config.toml
docker compose -f deploy/local/docker-compose.yml up
```

That brings up mosquitto, `platform-notifier` and `briefing-agent`, started by compose
instead of systemd, against your real Telegram bots. `platform-ui` is not among them: it
binds loopback inside its own container, where nothing could open it, so run it on the
host with `uv run platform-ui run` against the composed broker. The sleep timer and the
journal archive are systemd's alone and have no compose counterpart.

**What it proves:** the bus is a real broker, so topic filters, retain, QoS 1 and the
Last Will all behave as they will on the Pi. Killing the notifier leaves `offline`
retained on `home/system/notifier/status`, which no unit test can demonstrate.

**What it does not prove:** it never touches systemd, `install.sh`, or the production
paths — reaching the Pi is `docs/adr/0004-pi-access.md`, and installing on it is
`.claude/skills/promoting-to-production/SKILL.md`.
The profile stays `development` inside the containers, so `pi_hardware` is unavailable
there too; a container is not a Raspberry Pi. And the local broker allows anonymous
connections while the Pi's requires the `platform` credential — committing a password file
to make them match would buy less than saying so here.

One thing to watch: the agent long-polls Telegram, and two pollers on one bot token
steal each other's updates. Stop the Pi's agent, or use a different bot, before running
this against the same token.

### Development

Nothing needs setting for a local run: no `HOME_PLATFORM_PROFILE` means
`development`, which keeps state inside your own user directory and logs on the console.

Lint, format, types, tests and the instruction files themselves must pass before a PR,
and the branch ruleset will not let one merge until they are green. The commands are in
[CLAUDE.md](CLAUDE.md#tooling), in one place, so that adding one cannot leave a stale list
behind here.

`mypy` narrows `sys.platform` according to the machine it runs on, so a
`sys.platform` branch can pass on macOS and fail on the Linux runner. Environment
differences are decided with `platform.system()` for that reason, which mypy treats as
an ordinary runtime value and checks identically everywhere.

`mypy` runs `strict` with `warn_unreachable`, and `disallow_any_explicit` is
deliberately **off**. Pydantic's `BaseModel` contains `Any` in its own
annotations, so the flag fires on every `class X(BaseModel)` in the codebase and
says nothing about the code we wrote. Ruff's `ANN401` is what actually forbids
`Any` in our own signatures, and it has no such blind spot.

### The branch rulesets

What the rulesets on `main` and `production` hold is `docs/manual-steps/github.md`.
Two of their settings look wrong and are not:

- `production` takes a merge commit only, because promotion merges `main` in as-is; a squash
  or rebase would make the two branches diverge for good.
- Approvals are `0` because GitHub does not let an author approve their own PR, so on a
  one-person repository any higher number is a lock with no key. The ruleset and the
  required checks are the gate. The same reasoning keeps the unattributed-changes rule off;
  reopen both if a second person gets push access. → #137.

## Add-ons

**An add-on is anything a home-monitoring user could go without.** Each is its own
package under `addons/<name>/`, and it runs only when `[addons] enabled` in `config.toml`
names it. Turning one off leaves nothing of it behind. Three exist:

- **`briefing`** — the daily briefing agent. It is to read mail and the calendar, turn
  actionable mail into tasks, draft replies, and send one Telegram briefing each morning.
  Today it answers `/ping`; its phases are in [docs/ROADMAP.md](docs/ROADMAP.md).
- **`giveaways`** — the giveaway-mail triage, a library add-on the briefing agent runs.
- **`llm`** — the model router, a library add-on for the add-ons that call a model.

The briefing add-on reads a Google Cloud project's Gmail and Calendar APIs, an Azure app
registration's Microsoft Graph, and a second Telegram bot of its own; its
`MANUAL_STEPS.md` sets them up.

Adding an add-on must not require redesigning core or another add-on. That constraint
is why an add-on declares itself to core rather than core naming it, why everything
external sits behind a port, and why every input to the briefing normalises to one
`Signal` type. → ADR 0040.

**Everything that can feed the briefing is a `Signal`.** Email, calendar events,
weather, and service health all normalise to one type behind one
`SignalSource` port. Service monitoring reaching the briefing is a new adapter
class plus a config entry, not a redesign.

**The LLM is swappable and never holds a tool.** A provider-agnostic `LLMProvider`
port fronts Anthropic, Gemini, and a self-hosted model on any host. A router picks per task
class, tracks daily usage, and falls through to the next provider on quota
exhaustion or error. The model only ever returns structured JSON; the code decides
what to do with it.

**The agent can never send mail on its own.** Drafts land in your mailbox. Sending
requires you to tap a button in Telegram, and the recipient set is locked to the
original thread participants.

## License

MIT, in [LICENSE](LICENSE). The repository takes no outside contributions. To report a
vulnerability, follow [.github/SECURITY.md](.github/SECURITY.md).
