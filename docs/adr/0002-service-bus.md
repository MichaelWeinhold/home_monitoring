# 2. MQTT as the internal bus, with typed topic contracts

- **Status:** Accepted
- **Date:** 2026-09-01
- **Issue:** #23
- **Supersedes:** nothing. Narrows ADR 0001, which left the transport open.

## Context

Services on this platform have to talk to each other: a service reports its status, a
unit fails its readiness check, something has to reach Telegram. ADR 0001 decided how the
platform is deployed and said nothing about how its parts communicate.

MQTT is the transport. A broker already runs on the Pi, the sensor nodes are meant to
publish to it, and the pattern is a good fit for a set of small services that come and go
independently. Today it is bound to loopback and its only clients are this platform's own
units; a bus is the right shape for separate services whether or not any of them is
remote.

The interesting problem is not the transport. It is that a bus turns every
service-to-service call into an untyped string plus an untyped blob, and a mismatch
surfaces at the far end of the wire, in another process, at runtime — the failure mode
`AGENTS.md`'s typing rules exist to prevent everywhere else.

The prior art showed it precisely. `home-utils`, now deprecated, published a Python topic
package:

```python
def system_status_topic(service: str) -> str:
    return f"home/system/{service}/status"
```

The topic is a `str`, the payload is a protobuf class defined somewhere else, and
nothing connects them. Publishing a `SystemLog` on a sensor topic type-checks fine.
**The missing piece is not an annotation, it is a relation between topic and payload.**

## Decision

### D1 — MQTT is the transport for events between services

An event — a status, a Last Will, an alert, a reading — is published on the bus, and
whoever needs it subscribes. Producers are decoupled from consumers, a restarted consumer
does not break a producer, and no producer needs a credential belonging to a consumer.

A request, where one callee must answer, does not go on the bus. It goes over the callee's
Unix socket as typed HTTP and JSON. → ADR 0033.

An MQTT subscriber opens no listening port — it makes an outbound connection to the
broker, so architecture rule 4 does not apply to it.

### D2 — The topic carries its payload type

A topic is not a string. It is a value parameterised by the payload it accepts, and it
carries whether it is retained:

```python
@dataclass(frozen=True, slots=True)
class Topic(Generic[P]):
    path: str
    payload: type[P]
    retain: bool = False


@dataclass(frozen=True, slots=True)
class Subscription(Generic[K, P]):
    filter: str
    payload: type[P]
    key: Callable[[str], K]
```

A topic family is a `Pattern`, one template that renders both the concrete topic and the
keyed subscription, so the two cannot disagree about where the parameter sits:

```python
@dataclass(frozen=True, slots=True)
class Pattern(Generic[P]):
    template: str
    payload: type[P]
    retain: bool = False

    def topic(self, **params: str) -> Topic[P]: ...
    def keyed(self, key: Callable[[Mapping[str, str]], K]) -> Subscription[K, P]: ...


SERVICE_STATUS: Final = Pattern("home/system/{service}/status", SystemStatus, retain=True)


def service_status(service: str) -> Topic[SystemStatus]:
    return SERVICE_STATUS.topic(service=service)


ALL_SERVICE_STATUS: Final[Subscription[str, SystemStatus]] = SERVICE_STATUS.keyed(
    lambda params: params["service"]
)
```

A caller builds a topic through a named constructor such as `service_status`, so mypy
checks the parameter names and the payload type rides on the return type. The key
function receives the template's parameters by name, never a position in the split path.
Rendering refuses a missing or unknown parameter, and a value that is empty or holds `/`,
`+` or `#`.

The bus is generic over both:

```python
class Bus(Protocol):
    async def publish(self, topic: Topic[P], payload: P) -> None: ...

    async def subscribe(self, subscription: Subscription[K, P], handler: Handler[K, P]) -> None: ...
```

`publish` takes no `retain` and no QoS. Retain is the topic's, so a caller cannot retain
an alert; QoS is the adapter's, one value for the whole bus (D6).

Four classes of cross-service bug become type errors under `mypy --strict`: a payload
on a topic it does not belong to, a misspelled topic parameter, a handler whose
signature does not match what it will be handed, and `topic.split("/")[2]` at the
receiving end — the wildcard segment arrives typed.

### D3 — One contracts module, and nothing builds a topic outside it

Topics and their payload models are defined together, in one module, in shared platform
code. **If a topic is not in that module, it is not on the bus.** No service builds a
topic string itself.

This is the decision that makes D2 worth anything. A single `f"home/..."` elsewhere in
the codebase reintroduces the whole problem, and it is the kind of shortcut that looks
harmless in review.

Per architecture rule 7 this is common code beside agents and services, not inside
either — the first shared platform package in the repo.

### D4 — Payloads are pydantic models, serialised as JSON

Rather than reusing the existing protobuf schemas from `home-utils`.

Protobuf's real benefit is wire compatibility between independently deployed versions.
ADR 0001 D2 makes one commit one version of the entire platform, so there are no
independently deployed versions to be compatible with — the benefit is bought and never
collected.

Against that, pydantic is already in this repo, is clean under mypy strict, and
**validates on receive**, which protobuf does not: proto3 has no required fields, so a
missing field silently arrives as `0` or `""` and the bug appears somewhere else
entirely. JSON payloads are also readable in `mosquitto_sub`, which is how a bus problem
on a Pi actually gets diagnosed.

Reusing the protobuf schemas would additionally make `home-utils` a hard dependency of
a platform whose stated rule is one repo and one language, and add a buf codegen step
to CI.

**Accepted cost:** Go services cannot read these payloads. `RasperyPi` is out of scope
per ADR 0001 and is being rebuilt here in Python.

### D5 — Status under `home/system/`, alerts under `home/notify/`, sender first

Two topic families carry the platform's own traffic, and both name the sender in the
topic, never in the payload:

- `home/system/{service}/status` — a `SystemStatus`, retained (D6).
- `home/notify/{service}` — a `Notification`, never retained.

`{service}` is the unit's `bus` name from `home_platform.registry`, the same name it
authenticates as (D8). Sender comes before kind in both, so a filter on one service reads
the same in either family. The topic is the only name a message carries: neither payload
has a `service` field, because any publisher could set one (ADR 0032, D2).

There is no log topic. A service's log is its journal, kept across shutdowns by the
archive and read by the UI's log view (ADR 0011, ADR 0026), so the bus carries state and
alerts only.

Alerts are named `home/notify/*` rather than after the API that delivers them, such as the
deprecated Go notifier's `telegram/out/+/message`. The prefix says what the message is
for, and the topic names no channel: the notifier delivers each alert to every channel
`config.toml` chooses, so a sender never knows where an alert lands and a channel is added
or dropped without a topic changing (ADR 0035, D6).

### D6 — QoS 1, a persistent session for the notifier; status retained, alerts not

QoS 1 throughout. A duplicate notification is cheap; a lost one is the failure this
platform exists to report.

QoS 1 alone covers a message in flight between two connected parties. It does not cover a
subscriber that is away, because a clean session leaves the broker nothing to queue for,
nor a publisher that is away, because there is no connection to send on. The bus closes
both gaps for alerts, and only for alerts:

- **The notifier holds a persistent session.** It connects as client ID `notifier`, held
  by it alone, with `clean_session=False`, so the broker queues every alert published
  while it is restarting, stopped by a deploy, or dropped. A clean connect under that ID
  discards the queue, so no probe or second client ever uses it.
- **The notifier subscribes before it connects.** The broker sends the queue straight
  after the connect is accepted and the client acknowledges a QoS 1 message on receipt, so
  a queued alert dispatched before its handler exists is gone.
- **A publisher holds what it publishes while disconnected.** `MqttBus.publish` puts a
  message it cannot send on an outbox in memory, at most 100 deep, and sends it in order
  on the next connect, after the standing status (D7). It raises `BusError` only before
  `start`, after `stop`, or on a full outbox, and a publish the drop interrupts
  mid-flight goes on the outbox too rather than raising `aiomqtt`'s error past a caller
  that catches `BusError`. The outbox dies with the process; the Will reports that
  death.

The queue is mosquitto's, as configured by Debian: `persistence true`, the default
`max_queued_messages` of 1000 per client and the default `autosave_interval` of 30
minutes. Nothing is tuned. The platform raises a few alerts a day, so a thousand is an
outage of weeks; past it, the broker drops the newest. A clean broker restart writes the
queue to disk and reads it back; a broker crash or a power cut loses what arrived since
the last save, which is accepted.

**A queued alert is delivered however late, never dropped by age.** Late is still news to
the operator. The rendered message names the day it was raised when that is not the day it
is delivered, so a late alert reads as late.

QoS 1 ends at the notifier. The client acknowledges an alert before the notifier sends
it, so a notifier killed mid-send loses that one, and a send Telegram refuses is logged
and not retried.

Status topics are retained, so a subscriber that connects late still learns the current
state of every service, and needs no session. **Alert topics are never retained** — a
retained alert re-fires on every reconnect, and a channel that cries wolf on reconnect is
a channel that gets muted.

### D7 — Liveness comes from the Last Will, not from heartbeats

Every **long-running** service connects with an LWT that publishes `offline`, retained, on
its own status topic. If a service dies or its connection drops, the broker publishes that
on its behalf. A Will carries no timestamp: the broker sends the bytes fixed at connect,
so any time inside it would be the connect's.

**On every connect, not only the first, the bus republishes the last status the service
announced** over that Will, its current state rather than a blanket `online`: the sentinel
may be `degraded`, and metrics carries a detail. `MqttBus` does it, so no service can
forget it.

A oneshot carries no Will. `platform-updates` connects for one run and is not running
between runs, so its retained status is the result of its last run, not liveness. Whether
its timer still fires is the sentinel's to watch, not the bus's.

This is most of what #7 needs for liveness, with no heartbeat loop, no timeout table,
and no polling — and it works for the case a heartbeat handles worst, a process killed
without a chance to clean up. It is built here, once, rather than in the registry.

Readiness remains separate and stays as ADR 0001 D6 defined it: `Type=notify` and
`READY=1`. The broker knows a service is *connected*; only the service knows it is
*ready*.

### D8 — The ACL goes on before the broker ever listens on the LAN

The threat is the reason this decision exists: on a broker reachable from the LAN,
**anything on that LAN can publish to `home/notify/+` and make the Pi send
messages** — an unauthenticated remote trigger for a component whose entire job is to be
trusted.

So authentication and the ACL are preconditions of opening the listener, never hardening
applied after it. **A broker that listens before it authenticates and confines is the one
state this decision forbids**, and it is reachable by a single file in `conf.d`. The order
is what matters, not the simultaneity: authentication and the ACL may go on long before
the listener, and both have.

What is in place on the Pi, all on loopback (`127.0.0.1:1883` and `[::1]:1883`), with no
`listener` line:

- **Authentication.** `allow_anonymous false` and a `password_file`. That binds loopback
  clients too, so every platform unit holds its own account; none is let in by being
  local.
- **One account per unit**, named by its `bus` name (D5), so a unit cannot write under one
  name and authenticate under another. The username is read from the registry; the
  password is one credential per unit, `<owner>.mqtt-password` in `/etc/credstore`,
  handed to the unit by `LoadCredential=` (ADR 0024). A development `.env` leaves it unset
  against an anonymous local broker. → ADR 0032, D1.
- **The ACL**, `deploy/mosquitto/acl`, installed by `install.sh` and held to the registry
  by a test: each account writes its own status topic, its own alert topic if it alerts,
  and reads the one family it consumes. No `pattern` line, since a pattern grants every
  account, sensors included. → ADR 0032, D3 and D4.

What opening the listener still needs, in one sitting and in this order: an account per
sensor node, its `topic write` lines and nothing it can read, the unit's
`IPAddressAllow=` widened to the LAN, and the `listener` line last. All of it is a manual
step written into `docs/manual-steps/mqtt-broker.md`, *Opening the listener to the LAN*,
before it is applied, per ADR 0004 D2.

Until then **the attack surface is local processes, not the LAN**: a process on the Pi
with no broker credential is refused, and a unit with one speaks only for itself.

### D9 — `aiomqtt` is the client

Async, typed, maintained, a thin wrapper over paho. The repo is already async, and a
callback-threaded client inside an async service is a source of bugs that are hard to
reproduce.

Reconnect with backoff and re-subscription after reconnect belong to the adapter, not to
every caller.

## Consequences

**A new runtime dependency.** The broker is now a dependency of platform alerting, which
is why #21 cannot rest on the bus alone: a deploy stops `home-monitoring.target`, so the
notifier is killed with everything else exactly when a failed release is what most needs
reporting. The persistent session (D6) queues an alert until the notifier is back, and a
failed release is the case where it may not come back. That case needs a path bypassing
both the bus and the platform's Python.

**Contracts change in one commit.** Extending a payload means extending the model in the
contracts module, and every publisher and subscriber is type-checked against it in the
same commit — the monorepo property that made D4 affordable.

**Tests get a fake bus.** The `Bus` port has an in-memory implementation, so a test
publishes and asserts without a broker. Nothing in the pipeline needs mosquitto running.

**Sensor topics follow the same shape.** `home/{room}/{device}/{quantity}`, one `Pattern`
and one payload model per quantity, is in the contracts module under ADR 0014. No node
publishes to it until the LAN listener is open (#187).

**Dependencies.** #23 builds this. #21 is its first consumer. #7 should read status and
liveness from here rather than inventing its own.

**The LAN listener is the one network listener beyond the platform UI this platform plans
to open.** Architecture rule 4 names the UI as its only exception, so the change that
opens the listener rewords the rule with it. It is the only exception that accepts traffic
from a device this repository does not build, which is the whole reason D8 puts the ACL
before the listener: the account is the boundary, because the port cannot be.

## Alternatives considered

**Reusing the `home-utils` protobuf contracts.** One schema for Go and Python, and
wire-compatible with the running services. Rejected under D4: it buys cross-version and
cross-language compatibility that a single-language monorepo does not need, while
costing validation on receive, a codegen step in CI, weaker types under mypy strict, and
a cross-repo dependency this platform explicitly does not want.

**Revisit if** a second language returns to the platform, or if a Go service has to keep
running permanently rather than being rebuilt.

**Direct HTTP between services, for events.** Simpler with two services and worse with
five: every producer needs to know where every consumer lives and what to do when it is
down, and a restart becomes an error path for everyone holding a reference. For a request,
whose caller needs the answer and has to know when there is none, that cost is the point,
and ADR 0033 takes it. **Revisit if** an event ever has exactly one consumer whose answer
the producer needs, which makes it a request.

**In-process function calls, no bus at all.** Correct for a single process, and the
platform is explicitly not one — services are separate systemd units with separate
lifecycles, which is the point of ADR 0001 D3.

**Redis pub/sub, or NATS.** Both fine. Neither runs on this Pi, mosquitto does, and
neither is worth a second broker.

**Topic strings with runtime validation** — a registry checked at startup instead of by
the type checker. Catches the same mistakes one process-start later, in an environment
where the feedback loop is a deploy to a Pi rather than a save in an editor.

**A persistent session for every subscriber.** Rejected: the notifier is the only consumer
whose missed message is an alert. The UI and every other status reader learn the current
state from the retained topic, and a sensor reading is superseded by the next one.

**Revisit if** a consumer other than the notifier subscribes to a topic that is not
retained and whose every message matters.

**MQTT 5 and a message expiry on each alert**, so a queued alert dies after a set age.
Rejected: it moves the whole bus to another protocol version for one property, and an
expired alert is one the operator never hears of. A late alert renders its date instead
(D6).

**Revisit if** an alert ever asks for an action that is harmful when taken late.

**An outbox on disk**, so a publisher's held messages survive its own death. Rejected: the
outbox only fills during a drop of a second or two, and a process that dies inside one is
reported by its Will.

**Revisit if** an alert is found lost to a publisher dying while disconnected.

**Raising `max_queued_messages` or shortening `autosave_interval`.** Rejected: a thousand
alerts is weeks of this platform's traffic, and a broker crash between saves has not
happened.

**Revisit if** mosquitto logs that it is dropping messages queued for `notifier`, or a
broker crash loses a queued alert.
