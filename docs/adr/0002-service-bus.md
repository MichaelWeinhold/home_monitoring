# 2. MQTT as the internal bus, with typed topic contracts

- **Status:** Accepted
- **Date:** 2026-09-01
- **Issue:** #23
- **Supersedes:** nothing. Narrows ADR 0001, which left the transport open.
- **Amended:** 2026-10-01 under #57, after ADR 0004 (#52) looked at the broker on the Pi
  for the first time and found it bound to `127.0.0.1:1883` and `[::1]:1883`, with no
  file in `conf.d`, no password file, and anonymous connections permitted. **D8 is
  rewritten**, two supporting sentences outside it are corrected — the Context below and
  the Redis/NATS entry under *Alternatives considered* — and *Consequences* gains the one
  cross-ADR note this changes. The requirement D8 carries is unchanged and nothing built
  on it moves: ACLs are still required, and no payload, topic or client decision depends
  on where the broker listens. What was wrong was its tense. It described a LAN listener
  and a configured broker as facts, when both are work nobody has done.

## Context

Services on this platform have to talk to each other: a service reports its status, a
unit fails its readiness check, something has to reach Telegram. ADR 0001 decided how the
platform is deployed and said nothing about how its parts communicate.

MQTT is the transport. A broker already runs on the Pi, sensor nodes already publish to
it, and the pattern is a good fit for a set of small services that come and go
independently.

> **Corrected 2026-10-01 (#57).** The middle clause was never true of this Pi. Nothing
> outside the host has ever reached that broker: it is loopback-bound, and the only
> client it ever had was `radio-listener` on the same machine, now removed under #52. The
> sensor nodes exist and are meant to publish to it, which is why the paragraph read
> plausibly for a month. The decision below is unaffected — a bus is the right shape for
> separate services whether or not any of them is remote.

The interesting problem is not the transport. It is that a bus turns every
service-to-service call into an untyped string plus an untyped blob, and a mismatch
surfaces at the far end of the wire, in another process, at runtime — the failure mode
`CLAUDE.md`'s typing rules exist to prevent everywhere else.

The prior art shows it precisely. `home-utils` already publishes a Python topic package:

```python
def system_status_topic(service: str) -> str:
    return f"home/system/{service}/status"
```

The topic is a `str`, the payload is a protobuf class defined somewhere else, and
nothing connects them. Publishing a `SystemLog` on a sensor topic type-checks fine.
**The missing piece is not an annotation, it is a relation between topic and payload.**

## Decision

### D1 — MQTT is the transport for service-to-service communication

Services publish and subscribe; they do not call each other over HTTP. Producers are
decoupled from consumers, a restarted consumer does not break a producer, and no
producer needs a credential belonging to a consumer.

An MQTT subscriber opens no listening port — it makes an outbound connection to the
broker. `CLAUDE.md` rule 4 ("no new inbound listeners") is intact, and this ADR records
that so it is not re-argued.

### D2 — The topic carries its payload type

A topic is not a string. It is a value parameterised by the payload it accepts:

```python
@dataclass(frozen=True, slots=True)
class Topic(Generic[P]):
    path: str
    payload: type[P]


@dataclass(frozen=True, slots=True)
class Subscription(Generic[K, P]):
    filter: str
    payload: type[P]
    key: Callable[[Sequence[str]], K]
```

Topic constructors are functions, so parameter names are checked by mypy and the
payload type rides on the return type:

```python
def service_status(service: str) -> Topic[SystemStatus]:
    return Topic(f"home/system/{service}/status", SystemStatus)


ALL_SERVICE_STATUS: Subscription[str, SystemStatus] = Subscription(
    "home/system/+/status", SystemStatus, lambda parts: parts[2]
)
```

The bus is generic over both:

```python
class Bus(Protocol):
    async def publish(
        self, topic: Topic[P], payload: P, *, qos: QoS = QoS.AT_LEAST_ONCE, retain: bool = False
    ) -> None: ...
    async def subscribe(
        self, sub: Subscription[K, P], handler: Callable[[K, P], Awaitable[None]]
    ) -> None: ...
```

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

Per `CLAUDE.md` rule 7 this is common code beside agents and services, not inside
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

### D5 — The topic layout is kept; alerting gets new names

`home/system/{service}/status|log` stays as `home-utils` defines it. The layout is
sound and #7 wants exactly it.

Platform alerting uses **new** topics (`home/notify/telegram`) rather than the existing
`telegram/out/+/message`. `home/notify/*` says what the message is for rather than which
API happens to deliver it, which is what lets a second channel be added later without
the topic lying about itself.

> **Amended 2026-09-01.** This decision originally also argued that a new name prevents
> the Go notifier and the Python one from both acting on the same message during the
> rebuild. That premise is gone: there is no space on the Pi for `RasperyPi`, so none of
> its services run and none may be depended on. The decision stands on the naming
> argument alone. The sentence about a Python service taking over a `home/system/` name
> "once its Go counterpart is stopped" is withdrawn — there is no counterpart running.

### D6 — QoS 1; status retained, alerts not

QoS 1 throughout. A duplicate notification is cheap; a lost one is the failure this
platform exists to report.

Status topics are retained, so a subscriber that connects late still learns the current
state of every service. **Alert topics are never retained** — a retained alert re-fires
on every reconnect, and a channel that cries wolf on reconnect is a channel that gets
muted.

### D7 — Liveness comes from the Last Will, not from heartbeats

Every service connects with an LWT that publishes `offline`, retained, on its own status
topic. If a service dies or its connection drops, the broker publishes that on its
behalf.

This is most of what #7 needs for liveness, with no heartbeat loop, no timeout table,
and no polling — and it works for the case a heartbeat handles worst, a process killed
without a chance to clean up. It is built here, once, rather than in the registry.

Readiness remains separate and stays as ADR 0001 D6 defined it: `Type=notify` and
`READY=1`. The broker knows a service is *connected*; only the service knows it is
*ready*.

### D8 — The ACLs go on before the broker ever listens on the LAN

The threat is unchanged and it is the reason this decision exists: on a broker reachable
from the LAN, **anything on that LAN can publish to `home/notify/telegram` and make the
Pi send messages** — an unauthenticated remote trigger for a component whose entire job
is to be trusted.

What changed is the order and the tense. This decision first read *"The broker listens on
the LAN, because sensor nodes publish to it"*, and described mosquitto as already
configured with per-user credentials and an ACL file. Neither was true of this Pi.
Measured on 2026-09-30 under #52: `127.0.0.1:1883` and `[::1]:1883`, an empty `conf.d`, no
password file, `allow_anonymous` therefore **on** — the mosquitto 2.x default, where
configuring no listener yields a loopback one that accepts anonymous clients. The sensor
nodes do exist and a LAN listener is wanted (#57, 2026-10-01); nothing has ever opened
one.

So the ACL is not hardening applied to a running LAN broker. **It is a precondition of
opening the listener, and the two are one console change**: per-user credentials, an ACL
file confining sensor accounts beneath their own topics while platform services own
`home/system/#` and `home/notify/#`, and only then a `listener` line. Credentials live in
`.env`; all of it is a manual step, written into `docs/MANUAL_STEPS.md` *before* it is
applied, per ADR 0004 D2. A broker that listens before it authenticates is the one state
this decision exists to forbid, and it is reachable by a single file in `conf.d`.

Two consequences follow from the measurement rather than from the decision. **The attack
surface today is local processes, not the LAN** — any process on the Pi can publish to
`home/notify/telegram` right now, with no credential, which is a smaller surface and a
different privilege argument; #7's scope item 1 is re-argued against that premise rather
than against the one this ADR used to assert. And **`allow_anonymous false` binds loopback
clients too**, so the platform's own services need their credentials in the same sitting
as the listener; they are not grandfathered in by being local.

> **Split on 2026-10-07 under issue 205.** "One console change" has been taken apart, and
> only the first half applied: `/etc/mosquitto/conf.d/auth.conf` carries `allow_anonymous
> false` and a `password_file`, the `platform` account exists, and **no listener was
> opened** — the broker is still on `127.0.0.1:1883` and `[::1]:1883`.
>
> This does not weaken the decision, because the order is what D8 protects rather than the
> simultaneity. The forbidden state is a broker that listens before it authenticates; a
> broker that authenticates while listening to nobody is the same state as before, minus a
> credential nobody could have used remotely anyway. What the bundling was for is the
> *other* consequence above — that `allow_anonymous false` cuts off loopback clients too —
> and that risk was taken deliberately and verified: `check-broker` reported `as platform
> accepted` with `anonymous refused`, and `platform-ui` reconnected after six restarts.
>
> Two reasons to split it. The ACL cannot land alone — with no `platform` rule it denies
> this platform's own services everything — and the sensor accounts it exists to confine do
> not exist yet, nor does the topic they would be confined to (issue 187). And the
> credential half is the half that can break the Pi silently, so doing it on its own, with
> the services watched, is cheaper than doing it in the same minute as a port opening.
>
> **The second half is still owed**, and the condition is unchanged: the ACL and the
> `listener` line go on together, never the listener alone. `docs/MANUAL_STEPS.md`,
> *Opening the listener to the LAN*, holds what is left, and its first box now creates
> sensor accounts only.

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
reporting, and an alert published to the bus then has no subscriber. That case needs a
path bypassing both the bus and the platform's Python.

**Contracts change in one commit.** Extending a payload means extending the model in the
contracts module, and every publisher and subscriber is type-checked against it in the
same commit — the monorepo property that made D4 affordable.

**Tests get a fake bus.** The `Bus` port has an in-memory implementation, so a test
publishes and asserts without a broker. Nothing in the pipeline needs mosquitto running.

**Sensor topics are deferred.** Only what the platform needs today is modelled —
`home/system/*` and `home/notify/*`. The `home/{room}/{device}/*` family is added when
whatever consumes it is rebuilt.

**Dependencies.** #23 builds this. #21 is its first consumer. #7 should read status and
liveness from here rather than inventing its own.

**Added 2026-10-01 under #57 — the LAN listener is the one inbound socket this platform
plans to open, and it changes what architecture rule 4 can say.** ADR 0005's Consequences
propose rewording the rule to "no inbound listener beyond the platform UI, which binds
loopback and is reached through a tunnel", on the grounds that *nothing on the LAN or the
WAN can reach this platform unasked* survives intact. Under D8 that clause does not
survive: a sensor node reaching port 1883 is the LAN reaching this platform unasked, by
design. The rule's reword (#63) therefore has two exceptions to carry, not one, and the
broker's is the only one that accepts traffic from a device this repository does not
build. Which is the whole reason D8 puts the ACL before the listener: the account is the
boundary, because the port cannot be.

## Alternatives considered

**Reusing the `home-utils` protobuf contracts.** One schema for Go and Python, and
wire-compatible with the running services. Rejected under D4: it buys cross-version and
cross-language compatibility that a single-language monorepo does not need, while
costing validation on receive, a codegen step in CI, weaker types under mypy strict, and
a cross-repo dependency this platform explicitly does not want.

**Revisit if** a second language returns to the platform, or if a Go service has to keep
running permanently rather than being rebuilt.

**Direct HTTP between services.** Simpler with two services and worse with five: every
producer needs to know where every consumer lives and what to do when it is down, and a
restart becomes an error path for everyone holding a reference.

**In-process function calls, no bus at all.** Correct for a single process, and the
platform is explicitly not one — services are separate systemd units with separate
lifecycles, which is the point of ADR 0001 D3.

**Redis pub/sub, or NATS.** Both fine. Neither is already running on this Pi, and neither
is worth a second broker. *(Corrected 2026-10-01 under #57: this read "already running on
this Pi with sensor nodes publishing to it". Mosquitto runs; the sensor nodes do not
publish to it. The clause that carries the rejection is the first one, and it still
holds.)*

**Topic strings with runtime validation** — a registry checked at startup instead of by
the type checker. Catches the same mistakes one process-start later, in an environment
where the feedback loop is a deploy to a Pi rather than a save in an editor.
