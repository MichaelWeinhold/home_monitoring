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

**Never replace the explicit TypeVars in `topics.py` and `mqtt.py` with PEP 695
syntax**, and never remove their `UP046`/`UP047` suppressions. PEP 695 infers
variance, and a frozen dataclass whose only type-carrying field is `type[P]` is
inferred covariant — which would make `Topic[SystemStatus]` a valid
`Topic[Model]` and let `publish()` widen a mismatched payload instead of
rejecting it. Explicit TypeVars are invariant, which is the entire point of
binding a payload type to a topic.

## Conventions

- **QoS 1** throughout.
- **Status is retained** so a late subscriber learns the current state.
- **Alerts are never retained** — a retained alert re-fires on every reconnect.
- **A sensor reading is never retained either, and its `at` may be `null`.** This
  platform owns no Last Will on a node it did not build, so a retained reading has no
  expiry and no visible age. → ADR 0014, D4.
- **A new sensor quantity is a new `Pattern`, a new model, a new `Quantity` member and a
  new `topic write` line in the ACL sketch** — and `NumericQuantity` too when it carries a
  `value`. A test asserts the enum, the topics and each payload's `kind` agree, because
  configuration names a quantity and never a topic. Never a parameter in the last segment:
  a rendered parameter cannot change the payload type. The unit is fixed by the topic and belongs in no field, and
  every numeric reading carries **both** range bounds, because a one-sided range lets
  `NaN` through. → ADR 0014, D1 to D3.
- **Every service connects with a Last Will** publishing `offline` on its own
  status topic, so the broker announces a service that died without any
  heartbeat loop.
- **A Last Will carries no timestamp: `at` is `null`, on purpose.** Never add
  one. Statuses a service publishes itself are always stamped.
  → README, *The bus*, for why.
- **Payloads are pydantic models serialised as JSON**, validated on receive.

## Before changing the shape of any of this

Read `docs/adr/0002-service-bus.md`. It records why the protobuf contracts from
`home-utils` were not reused, and what would reopen that. An MQTT subscriber is
not an inbound listener — it dials the broker and opens no port, so it does not
touch architecture rule 4.
