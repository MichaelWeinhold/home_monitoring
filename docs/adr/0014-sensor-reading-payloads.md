# 14. What a sensor reading is on the bus — one topic per quantity, and the node emits the model's JSON

- **Status:** Accepted
- **Date:** 2026-10-10
- **Issue:** #187
- **Supersedes:** nothing. It settles what ADR 0002's *Consequences* deferred — "Sensor
  topics are deferred. Only what the platform needs today is modelled … The
  `home/{room}/{device}/*` family is added when whatever consumes it is rebuilt" — and
  corrects the one topic path ADR 0002 D8's ACL sketch had been assuming since
  2026-09-01.
- **Amended:** 2026-10-11 under #315, which built the first consumer and found the
  question this ADR had left to it — whether configuration may name a topic — to be a
  decision about the contract rather than about the briefing. **D7 is added**, and the
  two sentences that said nothing consumes a reading are corrected where they stand.
  Nothing in D1 to D6 moves: the topics, the payloads and the ACL are what they were.

## Context

Grooming issue 183 settled what the sensor nodes are: ESP32 / ESPHome / Zigbee class,
confirmed 2026-10-06. They cannot run `tailscaled`, so they will speak plain MQTT on the
LAN, which is what makes `docs/MANUAL_STEPS.md`'s *Opening the listener to the LAN* real
work rather than an inherited premise.

What nobody noticed across ADR 0002, its 2026-10-01 amendment under #57 and its
2026-10-07 split under #205 is that **the nodes had nothing to publish to.**
`src/home_platform/bus/contracts.py` defined `home/system/{service}/status` and
`home/notify/telegram`, and nothing else. The ACL sketch in `docs/MANUAL_STEPS.md`
confined a sensor account to `home/<room>/<device>/value` — a path with no `Pattern`, no
payload model and no subscriber. `AGENTS.md` is unambiguous about what that means: *a
topic that is not in that module is not on the bus.* The ACL would have authorised an
account to write to a topic this platform does not have, and a node publishing there
would have been publishing into nothing.

**There is no node yet, and this ADR is written before the hardware on purpose.** The
alternative is deciding a payload shape during the console sitting that opens port 1883,
which is the sitting that most wants its decisions already made. Nothing here depends on
hardware in hand except the YAML in D5, which is marked as what it is.

### The finding that settled the layout

`home/<room>/<device>/value` assumes **one reading per device**, and that is false of the
cheapest sensors there are. A DHT22 reports temperature *and* humidity from one node; a
BME280 adds pressure; an energy meter reports instantaneous power and a cumulative
counter. Under a single `/value` topic those collide, and the only way out is to invent a
device per quantity — `dht22-temp` and `dht22-hum` — so that the `<device>` segment names
a measurement rather than a device. An ACL written against those names cannot tell the
two apart, and neither can anyone reading `mosquitto_sub` at 07:00.

So the quantity belongs in the topic. That is what D1 decides, and it is why the
correction to `docs/MANUAL_STEPS.md` is a real change rather than a confirmation.

### What is known about ESPHome, and how firmly

ESPHome's MQTT client publishes each entity's state to its own topic —
`<topic_prefix>/sensor/<name>/state` for a sensor, `ON` / `OFF` on a binary sensor's — and
the body is the **bare value**, not JSON. It can be made to publish anything, through an
`on_value` automation and `mqtt.publish_json` with a lambda.

That is the vendor's documented behaviour. **It has not been read off a node, because
there is no node**, and the exact YAML keys in D5 are therefore a sketch rather than a
measurement. D5 does not rest on them: it rests on the default being a bare value rather
than this platform's JSON, which is the one thing both routes it weighs agree on.

### What this ADR does not touch

**Zigbee.** A Zigbee node does not speak MQTT at all — it reaches a broker through a
bridge such as zigbee2mqtt, whose own topic layout is not this one. If a bridge enters the
picture, the shape below is what the *bridge* publishes into, and that is its own decision.

**The listener, the credentials and the ACL file themselves.** `docs/MANUAL_STEPS.md`,
*Opening the listener to the LAN*, and ADR 0002 D8. This ADR corrects what that sketch
authorises; it does not apply it.

**Whether a reading reaches the briefing.** That is architecture rule 6 — a new
`SignalSource` for a new input type — and `MqttSourceConfig`'s missing adapter.

> **Corrected 2026-10-11 (#315).** It is in scope after all, and D7 is where it landed.
> Not because the source itself is a contract decision — it is not — but because the
> thing that stopped it from being written was `MqttSourceConfig`'s `topic: str`, and
> what a topic may be named in is this ADR's subject.

## Decision

### D1 — One topic per quantity: `home/{room}/{device}/{quantity}`

The last segment names the reading, and each quantity is a separate `Pattern` binding
exactly one payload model:

```python
TEMPERATURE: Final = Pattern("home/{room}/{device}/temperature", Temperature)
HUMIDITY: Final = Pattern("home/{room}/{device}/humidity", Humidity)
POWER: Final = Pattern("home/{room}/{device}/power", Power)
ENERGY: Final = Pattern("home/{room}/{device}/energy", Energy)
CONTACT: Final = Pattern("home/{room}/{device}/contact", Contact)
```

The quantity is **not** a `Pattern` parameter. A rendered parameter cannot change the
payload type, and the whole point of ADR 0002 D2 is that the topic carries its payload
type — so a new quantity is a new `Pattern`, a new model and a new ACL line, additively.
A DHT22 publishes to two topics and needs no invented device name.

This also keeps the ACL exact. An account is confined to the topics its node actually
publishes, one `topic write` line each, rather than to a `home/<room>/<device>/#` subtree
that would let a thermometer publish energy.

### D2 — Five quantities, and the unit is fixed by the topic rather than carried in the payload

```
home/{room}/{device}/temperature   Temperature   value: float   °C,  -80 … 80
home/{room}/{device}/humidity      Humidity      value: float   %RH,   0 … 100
home/{room}/{device}/power         Power         value: float   W, -30000 … 30000
home/{room}/{device}/energy        Energy        value: float   kWh,   0 … 1e6
home/{room}/{device}/contact       Contact       state: ContactState (open | closed)
```

`Reading` holds the one field all five share (`at`), and `NumericReading` the one the
first four share (`value`), so a consumer that plots any numeric reading has a type to
name without caring which quantity it is.

**No `unit` field.** A unit that cannot disagree with the topic is noise, and one that can
disagree is a bug waiting to be found by whoever reads the chart. The unit is fixed per
quantity, here and in the README's topic table, and conversion is the node's problem.

**Each bound is an allowlist, not a sanity check.** A DHT22 that fails its read reports
`NaN`, and ESPHome's `on_value` fires with it; `NaN >= -80` is false, so the range refuses
it without a line of code about NaN. `Infinity` goes the same way. Every numeric reading
therefore carries **both** bounds — a one-sided range would let `NaN` through on the open
side.

**A reading payload carries no free text at all**, which is the strongest available answer
to the size limit every boundary schema owes: there is no string whose length could need
one. `Model` is already `extra="forbid"` and `frozen=True`, so a field a node invented is
a hard failure rather than a silent drop.

### D3 — A reading carries `kind`, even though the topic already says it

```python
class Temperature(NumericReading):
    kind: Literal["temperature"]
    value: float = Field(ge=-80.0, le=80.0)
```

Required, with no default. The duplication is deliberate, and it buys the one error class
the type system cannot reach: **a node misconfigured to publish the right shape on the
wrong topic.** `{"value": 48.0}` is a valid temperature payload and a plausible one — 48 °C
is in range — so without a discriminator a humidity reading on the temperature topic is
undetectable by anything, and the mistake surfaces as a weather anomaly. With it, the
payload is refused on receive, which is precisely the property ADR 0002 D4 chose pydantic
for over protobuf.

A default would defeat it: a node that omits `kind` would have one assumed, which is the
plausible-default failure the architecture rules forbid everywhere else.

### D4 — A reading is never retained, and `at` may be null

**Not retained.** The platform's retain convention exists so a late subscriber learns a
*service's* current state, and it is safe there because the value cannot go stale while
the publisher lives — the Last Will covers the publisher's death. Neither half holds for a
sensor node: this platform owns no Last Will on a node it did not build, so a retained
reading is a value with **no expiry and no visible age**. The broker would serve a
three-day-old "door closed" to every subscriber that connects, with nothing in the payload
to say so.

**`at` is `datetime | None`, defaulting to `None`.** A node with SNTP stamps its reading,
which is worth having: after a reconnect, a queued batch would otherwise all look
simultaneous. A node without a clock, or one that has not synchronised since boot, omits
the field — and a consumer that sees `null` knows the time is unavailable and can use its
own receive time, exactly as it does for a Last Will. A *required* `at` would force every
node to run SNTP and would turn an unsynchronised boot into a 1970 timestamp, which is
worse than an absent one: a consumer handed a wrong timestamp cannot tell.

The two halves are one decision. `at` may be null **because** nothing is retained — a
consumer's receive time is a truthful stand-in for a message that has just arrived, and a
lie about one served from the retained store.

**What would reopen it:** a consumer that needs last-known state across its own restart.
The change to make then is not a retained reading — it is a liveness contract for a node
(a status topic of its own, or the retain flag surfaced to the handler, which
`home_platform.bus.port` drops today), and only then retain on top of it.

### D5 — The node emits the model's JSON; there is no normalising adapter

The node is configured to publish this platform's JSON directly to the topic in D1.
Nothing subscribes to ESPHome's native topics and republishes.

The sketch, which is a sketch:

```yaml
mqtt:
  broker: <the Pi on the LAN>
  username: sensor-kitchen
  password: !secret mqtt_password
  discovery: false

sensor:
  - platform: dht
    temperature:
      id: kitchen_temperature
      on_value:
        - mqtt.publish_json:
            topic: home/kitchen/dht22/temperature
            payload: |-
              root["kind"] = "temperature";
              root["value"] = id(kitchen_temperature).state;
```

`at` is left out rather than set, which is what D4's default is for. The exact keys that
suppress ESPHome's own state topics are **verified on the first node and not before** —
see *What is known about ESPHome*.

Why not an adapter. A normalising service would have to subscribe to a second topic
family — ESPHome's `<prefix>/sensor/<name>/state`, carrying a bare `21.4` — and that family
is not in `contracts.py`. Putting it there means modelling a bare float as a payload model
so that a topic nobody designed can be "on the bus"; leaving it out breaks the invariant
outright. It also costs a permanent unit on the Pi on the path between a sensor and
everything that reads it, and an ACL that grants the node a whole vendor subtree instead of
five exact topics. The node-side lambda costs two lines of YAML and no process.

The accepted cost is that the schema has a second home — `contracts.py` and the node's
YAML — and nothing type-checks the second one. **When the first node exists, its YAML
lives in this repository**, so a change to a model and a change to its only publisher are
one commit, which is the property ADR 0002's *Consequences* calls "contracts change in one
commit". No YAML is added now: a configuration file for hardware nobody owns, which has
never been flashed, is a claim this repository cannot stand behind.

### D6 — The room and the device are an allowlist, and arrive keyed

Both are wildcard segments, so a subscriber receives them through `Subscription.keyed`
rather than splitting the path:

```python
class Sensor(NamedTuple):
    room: str
    device: str


ALL_TEMPERATURE: Final[Subscription[Sensor, Temperature]] = TEMPERATURE.keyed(sensor_of)
```

`sensor_of` validates both segments against `[a-z0-9][a-z0-9-]{0,31}` and raises
`BusError` otherwise, in **both** directions — the publishing accessor and the subscribing
key use the same function, so the two ends cannot disagree about what a name is. A
refusal on receive is already handled: `MqttBus._dispatch` catches `BusError` and logs
`dropped an invalid payload` without taking the loop down.

The exact ACL is the real boundary, since it names whole topics and a node cannot forge a
room it has no rule for. The allowlist is what holds when the ACL is wider than it should
be — a `+` where a name belongs, or the `platform` account itself — and it makes the naming
convention executable instead of prose: lowercase ASCII, digits and hyphens, so
`wohnzimmer` and `door-north`, never `Küche`.

### D7 — Configuration names quantities and thresholds, never a topic, and a reading is a signal only when it crosses one

**No topic string in configuration.** `MqttSourceConfig`'s `topic: str` is gone, and with
it the last place outside `contracts.py` where a topic could be written. What took its
place names the input instead of the path:

```python
class ReadingThreshold(Section):
    quantity: NumericQuantity
    below: float | None = None
    above: float | None = None


class ReadingSourceConfig(SourceBase):
    type: Literal["readings"]
    threshold: list[ReadingThreshold] = Field(default_factory=list)
```

`Quantity` and `NumericQuantity` are in `contracts.py`, beside the `Pattern`s they name,
and a test asserts each member is the last segment of exactly one topic and the `kind` its
payload carries — so a sixth quantity cannot be added to one and forgotten in the other.
Validating the old string against the module instead was the obvious alternative and is
weaker; it is argued below.

The discriminator moves with it, from the transport to the input: `type = "readings"`,
not `type = "mqtt"`. Pi health is `ALL_SERVICE_STATUS` and not a reading, so when it
arrives it is its own source type rather than a second meaning for this one — architecture
rule 7, applied before there are two things to keep in step.

**A reading is a signal only when it crosses a threshold.** `ReadingSource` keeps the last
band per sensor and quantity — below, normal, above — and emits a `Signal` when that band
changes, the return to normal included. A quantity with no threshold configured produces
nothing at all, so the config is the allowlist of what is worth waking anybody for. A
contact needs no threshold: its two states **are** its bands, and a change of state is the
event. The quiet band is the assumed prior, so a first reading already out of range, or a
door first seen open, is reported — and a door first seen closed is not.

The band lives in the source, not in the pipeline, which is architecture rule 6 read
strictly: the pipeline does not learn what a reading is, and the state a threshold needs is
exactly what would otherwise leak into it.

Four smaller things follow from decisions already made, and are recorded so the next
consumer does not re-decide them:

- **The subject carries no unit** — `kitchen/dht22 temperature 34.2 above 30.0`. D2 fixed
  the unit to the topic and put it in no field; a unit in the prose would be a third place
  to keep in step, and the first one a human would mistrust.
- **`importance` and `urgency` stay at 0 and `actionable` stays false.** Triage scores
  them (`docs/ARCHITECTURE.md`, stage 3). A source that scored its own signals would be
  guessing in the one place the pipeline is designed to decide.
- **`Signal.received_at` is the node's `at` when it has an offset, and our receive time
  when `at` is null or carries none.** D4 made an absent timestamp legitimate; a naive one
  is the same thing less honestly, and a consumer cannot place it on the timeline. The
  model is **not** tightened to `AwareDatetime`, because that would drop an otherwise
  valid reading over its clock — and it keeps every signal comparable against the `since`
  the pipeline passes, which a mix of naive and aware timestamps would not be.
- **The pending queue is bounded** at 256 signals, oldest dropped with a log line. The
  briefing pulls once a day, and a source that buffers a push until then has to say what
  it does when nobody comes.

**What would reopen it:** a consumer that wants every reading rather than the crossings —
a chart, a UI gauge, the journal. That is a different subscriber on the same topics with no
bands at all, not a widening of this one. And hysteresis: a value resting on a bound flaps,
one signal per reading. Nothing in hand says how wide a dead band should be, and a guessed
one is worse than the flap it hides, so the first node that flaps is what decides it.

## Consequences

**The ACL sketch in `docs/MANUAL_STEPS.md` changed in two ways, and one of them is a
correction to the platform's own rule.** A reading lives under neither `home/system/#` nor
`home/notify/#`, so the `platform` account as sketched could send alerts and **not read a
thermometer**. It gains `topic read home/#`: the platform writes only its own two subtrees
and reads everything on the bus; a node writes its own topics and reads nothing. A sensor
account that gained a `read` rule would be able to subscribe to `home/notify/+/telegram` and
learn what the Pi reports, so an actuated node — a relay, a valve — is a decision rather
than a line to add.

**A test asserts the sketch still names the topics that exist.**
`tests/test_bus_readings.py` reads `docs/MANUAL_STEPS.md` and fails if any of the five
templates is missing from it, so a sixth quantity cannot be added while the console
instructions still authorise five.

**Nothing subscribes yet.** Five topics exist, five models validate, and no code consumes
a reading. That is the shape this issue was scoped to, and the two follow-ons are named
above: a `SignalSource` so a reading can reach the briefing (architecture rule 6, and
`MqttSourceConfig`'s `topic: str` which can presently name a topic that is not on the
bus), and a node liveness contract if retain is ever wanted.

> **Corrected 2026-10-11 (#315).** The first of those two is built.
> `briefing_agent.adapters.bus.ReadingSource` subscribes to all five, and
> `MqttSourceConfig` is gone — D7. The second is still open and still wants a node. What
> remains true of the paragraph is its last clause: retain is not the change to make.

**The first node is the first measurement.** D5's YAML, the suppression of ESPHome's own
state topics, and whether `on_value` fires often enough to be useful are all open until
something is flashed. The contract is what lets that sitting be about the node rather than
about the schema.

## Alternatives considered

**One model with a unit enum and a float** — `{"value": 21.4, "unit": "celsius"}` on a
single `/value` topic. Rejected: a door contact has no honest unit, so it becomes
`value=1.0` with `unit=none`, and "is the door open" gets written as `value == 1.0`. That
is a plausible default standing in for a type, which is the failure mode architecture rule
8 forbids by name elsewhere. It also keeps the one-reading-per-device collision that the
finding above is about.

**Revisit if** a quantity arrives that genuinely is dimensionless and continuous and
wants no model of its own — and even then, a new `Pattern` is cheaper than widening this
one.

**One topic, a discriminated union of reading kinds.** Keeps `home/{room}/{device}/value`
exactly as the ACL sketch had it, and has a real virtue: a new kind makes every subscriber
whose `match` is not exhaustive a `mypy --strict` error. Rejected on the collision — a
DHT22's two quantities need two device names, so `<device>` stops naming a device — and
because `Topic[P]` binds one payload type, so the union would have to be wrapped in a
model or a `RootModel` to be a `type[P]` at all, putting a layer between the wire and the
reading.

**Revisit if** the number of quantities grows past the point where one `Pattern` each is
unwieldy, and a consumer genuinely wants every reading through one subscription.

**Validating `MqttSourceConfig`'s `topic: str` against `contracts.py`.** The shape the
question arrived in, and the cheaper change: a `field_validator` refusing any string that
is not one of the filters the module already defines. Rejected because what it buys is
smaller than it looks. A string that passes still has to be matched back to a payload type
at runtime, which is the relation ADR 0002 D2 exists to make static — so the adapter behind
it would be handed a validated string and still no type. Naming the input instead inherits
the binding `contracts.py` already holds, and the free-form field stops existing rather
than becoming correct.

**Revisit if** a source arrives whose topic genuinely is an operator's choice — a
third-party bridge publishing under a prefix someone picked. Then the string is data, and
validating it against an allowlist is the right shape for it.

**Every reading becomes a signal, and triage decides.** Rejected: a DHT22 on a
sixty-second interval is 1,440 signals a day per quantity, of which approximately none is
an event, and the briefing's own question is what changed. Triage's rules would have to
learn a reading's shape to drop them, which is architecture rule 6 inverted — the special
case inside the pipeline that the rule exists to forbid.

**Revisit if** a consumer wants the series rather than the crossings, which is the chart
case D7 names: a second subscriber, not a louder source.

**One threshold per sensor rather than per quantity.** A threshold in D7 applies to every
sensor publishing that quantity, and 5 °C is a sensible floor in a cellar and not in a
bathroom. Rejected only because there is no second node to disagree with the first: with
one sensor per quantity at most, a per-sensor key is configuration nobody can fill in yet.
`ReadingThreshold` gains optional `room` and `device` fields additively when it is wrong,
and the lookup becomes most-specific-wins.

**Revisit if** a second node publishes a quantity the first one already does, which is the
first moment the question has an answer.

**An adapter normalising ESPHome's native topics.** Argued and rejected in D5: a second
topic family that `contracts.py` does not define, a permanent unit in the path, and a
wider ACL, to save two lines of YAML on the node.

**Revisit if** a node class arrives whose firmware cannot be told where to publish — a
commercial device with fixed topics, or a zigbee2mqtt bridge, which is the likelier of the
two. The bridge case is the one named under *What this ADR does not touch*, and an adapter
is the obvious answer there precisely because nobody can edit the bridge's layout.

**Retaining the last reading.** Weighed in D4, and it is the one rejection that felt close:
a door contact publishes on change, so a UI restarting could wait days to learn the door's
state. Rejected because a retained reading has no visible age and this platform owns no
liveness signal for a node, so the value it serves after a node dies is indistinguishable
from a fresh one. D4 names what would reopen it.
