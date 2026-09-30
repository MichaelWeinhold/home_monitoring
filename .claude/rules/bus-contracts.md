---
paths:
  - "src/home_platform/bus/**"
---

# The service bus

The invariant — topics and their payload models are defined together in
`contracts.py`, and a topic that is not in that module is not on the bus — is in
the root instruction file, because every publisher and subscriber needs it and
most of them live outside this directory. This file is what holds inside it.

## Adding a topic

Define the topic **and** its pydantic payload model together in `contracts.py`.
Never build a topic string anywhere else, and never take a segment apart at the
receiving end with `topic.split("/")[2]` — a wildcard segment arrives typed
through `Subscription`.

```python
def service_status(service: str) -> Topic[SystemStatus]:
    return SERVICE_STATUS.topic(service=service)


ALL_SERVICE_STATUS: Subscription[str, SystemStatus] = SERVICE_STATUS.keyed(
    lambda params: params["service"]
)
```

Four kinds of cross-service mistake are `mypy --strict` errors rather than
runtime surprises in another process: a payload on a topic it does not belong
to, a misspelled topic parameter, a handler whose signature does not match what
it will be handed, and a hand-parsed wildcard segment.

## Explicit TypeVars, not PEP 695

`topics.py` and `mqtt.py` carry `per-file-ignores` for `UP046`/`UP047`, and the
reason is load-bearing. PEP 695 classes get automatic variance inference, and a
frozen dataclass whose only type-carrying field is `type[P]` is inferred
covariant — which makes `Topic[SystemStatus]` a valid `Topic[Model]` and lets
`publish()` widen a mismatched payload to `Model` instead of rejecting it.
Explicit TypeVars are invariant, which is the entire point of binding a payload
type to a topic. Do not "modernise" these files.

## Conventions

- **QoS 1** throughout.
- **Status is retained** so a late subscriber learns the current state.
- **Alerts are never retained** — a retained alert re-fires on every reconnect.
- **Every service connects with a Last Will** publishing `offline` on its own
  status topic, so the broker announces a service that died without any
  heartbeat loop.
- **A Last Will carries no timestamp: `at` is `null`, on purpose.** MQTT fixes
  the will payload at connect time and the broker republishes those exact bytes
  later, so a timestamp inside one would say when the service *started*, off by
  the whole uptime. A consumer that sees `null` knows the time is unavailable.
  Statuses a service publishes itself are always stamped.
- Payloads are pydantic models serialised as JSON — validated on receive, and
  readable in `mosquitto_sub` when something is wrong at 07:00.

## Before changing the shape of any of this

Read `docs/adr/0002-service-bus.md`. It records why the protobuf contracts from
`home-utils` were not reused, and what would reopen that. An MQTT subscriber is
not an inbound listener — it dials the broker and opens no port, so it does not
touch architecture rule 4.
