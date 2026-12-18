---
paths:
  - "src/home_platform/bus/**"
---

# The service bus

## Adding a topic

Define the topic **and** its pydantic payload model together in `contracts.py`. Never
build a topic string anywhere else, and never take a segment apart with
`topic.split("/")[2]` — a wildcard segment arrives typed through `Subscription`.

```python
def service_status(service: str) -> Topic[SystemStatus]:
    return SERVICE_STATUS.topic(service=service)


ALL_SERVICE_STATUS: Subscription[str, SystemStatus] = SERVICE_STATUS.keyed(
    lambda params: params["service"]
)
```

## Explicit TypeVars, not PEP 695

**Never replace the explicit TypeVars in `topics.py` and `mqtt.py` with PEP 695 syntax**,
and never remove their `UP046`/`UP047` suppressions. PEP 695 would infer `Topic`
covariant, letting `publish()` accept a mismatched payload; explicit TypeVars are
invariant.

## Conventions

- **QoS 1** throughout.
- **Status is retained**, so a late subscriber learns the current state.
- **Alerts are never retained** — a retained alert re-fires on every reconnect.
- **A sensor reading is never retained either, and its `at` may be `null`.** → ADR 0014,
  D4.
- **A new sensor quantity is a new `Pattern`, a new model, a new `Quantity` member and
  a `topic write` line in `deploy/mosquitto/acl`** — and `NumericQuantity` when it has
  a `value`. Never a parameter in the last segment: a rendered parameter cannot change
  the payload type. The topic fixes the unit, so no field carries it. Every numeric
  reading carries **both** range bounds, since a one-sided range lets `NaN` through.
  → ADR 0014, D1 to D3.
- **A long-running service connects with a Last Will; only the notifier holds a
  persistent session.** → ADR 0002, D6 and D7.
- **A Last Will carries no timestamp: `at` is `null`.** Never add one. Statuses a service
  publishes itself are always stamped. → README, *The bus*.
- **Payloads are pydantic models serialised as JSON**, validated on receive.

## Before changing the shape of any of this

Read `docs/adr/0002-service-bus.md`.
