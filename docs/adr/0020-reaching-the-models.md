# 20. Model access is one shared module reached by a function call, and a typed request over a Unix socket is what it becomes if a second process ever needs it

- **Status:** Accepted
- **Date:** 2026-12-23
- **Issue:** #343
- **Supersedes:** nothing. It **moves** what `docs/ARCHITECTURE.md`, *LLM routing*, describes
  as the briefing agent's router into shared platform code, per architecture rule 7, and it
  answers ADR 0010's 2026-10-11 amendment, which withdrew `ollama.service` from the registry
  and handed the question of whether a model runs on this host to this issue.
- **Amended:** 2026-10-26 under #455. **D4 is narrowed and gains a mechanism.** D4 wrote its
  own reopen condition — a workload that is demonstrably not personal data, per payload and
  never per provider — and #343's first consumer meets it: the mail consumer is paused, and
  the service that will send the first calls carries no sensitive content. A free tier is
  still not a backend for mail. What changes is that the per-payload exception stops being a
  sentence in an ADR and becomes a declared, enforced property, because the mail consumer is
  coming back and `AGENTS.md`, *Validation at the security boundary*, wants an allowlist
  rather than a convention. Nothing else moves: D1's one shared module, D2's unbuilt
  wire, D3's no streaming, D5's single OpenAI-shaped adapter and D6's "no model on this Pi
  until one is measured" all stand.

## Context

#343 asks for "a LLm service which takes requests and internal it has configuered if it uses
gemini or other api endpoints if it uses free tiers there or the api or if a local model will
be hosted", where "that shoud the user not know", and for a finding on "what the best thing to
access it a local grpc or a rest api internal or graph or what else or everything over mqtt".

Two readings of that have to be separated before anything can be decided, because the whole
answer turns on it. **One is an interface requirement:** a caller asks for a completion and
does not learn which backend produced it. **The other is a deployment requirement:** the thing
that answers is a separate process on the other side of a wire. The request states the first
and assumes the second. They are independent, and only the first one is actually wanted.

### What exists today, measured in this checkout

- `src/briefing_agent/ports/llm.py` defines `LLMMessage`, `LLMResult` and the `LLMProvider`
  protocol. **There are no adapters and there is no router.** `grep -rl llm src tests scripts`
  finds the port, `config.py`, `storage/db.py` and `check_instructions.py`, and no provider
  code at all. Nothing has ever called a model from this repository.
- `config.py` already parses `[llm]` into `LLMConfig`, with `LLMRoute`, `LLMBudget` and
  `providers_for(task)`. `Secrets` already holds `anthropic_api_key`, `gemini_api_key` and
  `ollama_host`. All of it sits in the **agent's** config module.
- `config.example.toml` routes `triage` to `ollama:qwen3:1.7b` first, then Gemini, then
  Anthropic; `.env.example` carries `OLLAMA_HOST=http://localhost:11434`.
- **The bus has no request/response.** `home_platform.bus.port.Bus` is `publish` and
  `subscribe` and nothing else; `MqttBus` never passes `protocol=`, so it connects as
  MQTT 3.1.1 and `QOS` is the constant `1`.
- `home_platform.registry` no longer declares `ollama.service` (#326).

### What this Pi has, measured on 2026-10-24 at 22:12 CEST

The preflight was 7/7 beforehand; every reading below is an observe-only SSH command.

| Reading | Value |
|---|---|
| Board | `Raspberry Pi 5 Model B Rev 1.1`, 4 cores, `aarch64` |
| Memory | 4.0 GiB total, 494 MiB used, **3.5 GiB available** |
| Swap | 2.0 GiB, 0 B used — and it is on the SD card |
| Disk | 43 GB free of 58 GB |
| Load / thermals | `0.16 0.11 0.04`, `temp=49.9'C`, `throttled=0x0` |
| Runtimes | **no `ollama`, no `llama-server`, no `llama-cli`** |
| Broker | `mosquitto 2.0.21-1`, which the package itself describes as "MQTT version 5.0/3.1.1/3.1 compatible" |

The board is idle and cool, and it has headroom. What it does not have is a second core
budget: five platform units already run on those four cores, and 06:45 is when the briefing
wants them.

### What the installed MQTT client can do

Verified against the pinned `aiomqtt 2.5.1` on `paho-mqtt 2.1.0` by inspecting the installed
package, not the changelog:

- `aiomqtt.ProtocolVersion` has `V31`, `V311` and `V5`, and `Client(protocol=…)` takes it.
- `Client.publish` and `Client.subscribe` both take `properties: Properties | None`.
- `aiomqtt.Message` carries a `properties` attribute, documented in the class itself as
  "(MQTT v5.0 only) The properties associated with the message".

So MQTT 5's Response Topic and Correlation Data — the two properties that make
request/response a protocol feature rather than a convention [F4, F5] — are reachable from
this repository without a new dependency, against the broker that is already installed.

### What the providers' own terms say, and this is the finding that decides the most

Google's Gemini API Additional Terms, on the **Unpaid Services**: "Google uses the content you
submit to the Services and any generated responses to provide, improve, and develop Google
products and services", "Human reviewers may read, annotate, and process your API input and
output", and — in Google's words, not a summary — **"Do not submit sensitive, confidential, or
personal information to the Unpaid Services."** The pricing page carries the same thing as a
column: for the free tier of the current Flash model, *Used to improve our products: Yes*. On
the paid tier, "Google doesn't use your prompts … or responses to improve our products" [F1,
F2].

This platform's entire LLM workload is **other people's email**, read out of two personal
mailboxes. There is no reading of that under which a free tier whose terms forbid personal
information and permit human review is an acceptable backend. The free tier is not a cheap
provider with a quota; for this workload it is a disclosure. That answers "if it uses free
tiers there or the api" on the terms rather than on the price, and it is the one place where
the research came back with a flat no.

The paid rates, for the route table rather than for the decision: Haiku 4.5 at $1/$5 per
million input/output tokens and Sonnet 5 at $2/$10 [A1]; Gemini 3.8 Flash at $0.75/$3.75
through 2026-12-31 and $1.50/$7.50 after, Gemini 3.1 Pro at $2.00/$12.00 under 200k [F2].
**`docs/ARCHITECTURE.md` currently prices Sonnet 5 at $3/$15, which is Sonnet 4.6's rate.**

Free-tier **rate** limits are no longer published per model: Google's rate-limit page says
they "can be viewed in Google AI Studio" and lists only the tier structure [F3]. A
`requests_per_day` budget in `config.toml` therefore cannot be derived from any document.

### What a local model costs on this board

Nguyen and Nguyen measured 25 quantized models across three single-board computers, the
Raspberry Pi 5 among them — on the **8 GB** board. Sub-360M models exceeded 20 tokens/second,
models up to 1.5B sustained 5–15 tokens/second, and 3B models held 2–5 tokens/second [S1].

Put against this platform's own volume estimate — ~60 mails a day, triage at ~90k input tokens
with a small JSON object out — the arithmetic is unkind, and it is an **estimate**, flagged as
one:

- The **output** side alone, at ~60 tokens of JSON per mail, is 3,600 tokens: 4–12 minutes on
  a 1.5B, 12–30 minutes on a 3B, of all four cores.
- The **input** side is 90,000 tokens that have to be prefilled on those same four cores, and
  **that figure is not measured here at all.** Prefill is faster per token than decode, but it
  is the dominant term by volume, and nothing in this ADR establishes it.
- Weights are roughly 1 GB for a 1.5B at 4-bit and roughly 2 GB for a 3B, plus KV cache,
  against 3.5 GiB available. The small one fits. The 3B is tight enough that the 2 GiB of
  **SD-card** swap becomes load-bearing, which is both slow and card wear.

Whichever way the unmeasured term lands, routing triage to this board means minutes to tens of
minutes of a four-core Pi that is also running five services, every morning. `config.toml`
shipping `ollama:qwen3:1.7b` as the **first** provider for triage is therefore a default that
nobody has measured and that the measurement above makes unlikely to hold.

### What a transport would have to be, if there were one

Architecture rule 4 permits **no network listener beyond the platform UI**, which binds
loopback and is reached through a tunnel. ADR 0002 D1 already records that an MQTT subscriber
dials out and opens no port, and ADR 0012 D9 put a default-drop firewall on the host, so a new
TCP port is now two decisions to reopen rather than one.

| Option | Listener | Contract | Auth | Verdict |
|---|---|---|---|---|
| MQTT 5 req/rep | none — dials out | `bus/contracts.py`, where ADR 0002 D3 requires it | the broker account and its ACL (ADR 0032) | a request waits in the broker while its callee is down, and QoS 1 can duplicate a paid call |
| REST over TCP | a port | OpenAPI or nothing | invented from scratch | reopens rule 4 |
| gRPC over TCP | a port | `.proto` plus codegen in CI, which ADR 0002 D4 already rejected | invented from scratch | reopens rule 4 and D4 |
| GraphQL | a port | a schema layer over a single verb | invented from scratch | one `complete` call is not a graph |
| HTTP and JSON over a Unix socket | **none** — a file under `/run` | `calls/contracts.py` (ADR 0033 D3) | the socket's group and mode | **the one that fits**, ADR 0033 |

Latency decides nothing: a loopback hop is sub-millisecond against a generation that
ADR-level estimates put at 30–60 seconds locally and hundreds of milliseconds to seconds
remotely. Payload size decides nothing either — a fenced mail body and a JSON schema are
kilobytes. What decides it is that the socket adds no network listener, fails at once when the
callee is gone, and delivers a call at most once. → ADR 0033.

## Decision

The issue asks five questions. D1 answers 1, D2 and D3 answer 2, D4 to D7 answer 3, D8
answers 4, and D9 answers 5. D10 records that the module is inactive today.

### D1 — Model access is one shared module, `home_platform.llm`, and not a service

The port, the router, the budgets, the breaker, the prompt fencing and every adapter live in
`home_platform.llm`, beside the agents and the services and inside neither, exactly as
architecture rule 7 and ADR 0002 D3 place shared platform code. `ports/llm.py` moves there,
and so do `LLMRoute`, `LLMBudget` and `LLMConfig` out of the agent's `config.py`.

**A caller asks for a completion and does not learn which backend answered.** That is the
requirement #343 states, and a module satisfies it: `complete(task, messages, schema)` reads
the route table, tries providers in order, and returns an `LLMResult`. The backend is named in
the result for the audit log and in no decision the caller makes.

**What a separate process would add, and why none of it is wanted today**, stated as plainly
as the request was:

- *Reuse by a second consumer.* There is one consumer, and it is the briefing agent, which has
  no LLM code yet. A second one is hypothetical.
- *Secret isolation.* This is the real prize and today it is already spent: the process that
  would hold the API keys is the same process that holds the Gmail and Graph refresh tokens,
  the Telegram bot token and `TOKEN_ENCRYPTION_KEY`. A compromised `briefing-agent` already
  owns the mailbox; taking its model keys away protects nothing.
- *Independent restart.* ADR 0001 D2 makes one commit one version of the whole platform.
  There is nothing to deploy independently.

Against that, a process boundary costs a systemd unit, a registry entry, a polkit line, a bus
contract, a correlation scheme, at-least-once duplicate handling, a second place for a
timeout, and a second process on a four-core board — for a function call that mypy checks
today.

**Reopen it when a consumer outside the `briefing-agent` process needs a completion** — the
UI, the sentinel, or a second agent. That is the condition, and it is about processes and not
about backends: a model on another host is a backend, reached outbound by an adapter, and does
not reopen this.

### D2 — If that day comes, it is a typed request over the model service's Unix socket

A completion is a request, not an event: one callee, and a caller that waits for the answer.
So it goes over the model service's Unix socket as ADR 0033 decides — `POST /complete`, an
`Endpoint` in `home_platform.calls.contracts` with a strict request and response model, a
contract timeout, and a socket only units in the service's callers group can open.

Two things hold with it and are stated now so they are not rediscovered later: **a timed-out
completion may still have been paid for**, so the request carries an ID the service
deduplicates on (ADR 0033 D2); and **a model on another host stays a backend**, reached
outbound by an adapter inside the service, never by a caller.

**No TCP listener, in any option, ever** — that is rule 4 and this ADR does not reopen it.

### D3 — No streaming

Architecture rule 2 gives the model no tool and takes its output as JSON validated against a
strict schema. A document that must be valid as a whole before anything may act on it has
nothing to stream: there is no partial state a consumer could use, and the delivery surface is
one Telegram message rather than a cursor. Streaming is what would have made a transport hard,
and it is not needed.

**Reopen it if a human ever waits on token-by-token output** — an interactive chat in the UI,
rather than the pipeline. Nothing in P0–P6 asks for that.

### D4 — The free tier leaves the route table

No route may name a free tier while the payload is mail. Google's terms forbid personal
information on the Unpaid Services and permit human review of input and output, and this
platform's input is other people's correspondence. `config.example.toml` keeps Gemini as a
**paid** provider, and `docs/SECURITY.md`, *Data leaving the Pi*, gains the sentence.

**Reopen it for a workload that is demonstrably not personal data** — a synthetic benchmark, a
prompt with no mail content in it. The exception is per-payload and never per-provider.

> **Narrowed by the #455 amendment.** That reopen condition has been met, and meeting it
> exposed what the sentence above is missing. "Per-payload and never per-provider" names no
> payload and no provider: there is nothing in the route table that says which payload a task
> carries, and nothing on a provider that says what its terms permit. So the rule held only
> while somebody remembered it — and the mail consumer is paused, not cancelled. A comment in
> `config.example.toml` was considered and is not enough, because `AGENTS.md`, *Validation at
> the security boundary*, requires an explicit allowlist on a trust boundary rather than a
> convention. The rest of this decision is what that allowlist is.

**A route declares the class of payload it carries.** `[[llm.route]]` takes
`payload = "personal" | "nonpersonal"`, and the default is **`personal`**. The default is the
whole point: a route added next year by someone who has not read this ADR cannot reach a free
tier by leaving a field out. Omission fails closed.

**A provider declares what its terms permit**, which is the axis this decision actually turns
on. "Free" and "paid" are billing words, and the reason D4 exists is not the price:

| `terms` | What it means | Who declares it |
|---|---|---|
| `unpaid` | the provider trains on submitted content and permits human review of it | config, per entry |
| `paid` | the provider is contractually bound not to train on it | the adapter |
| `self_hosted` | the content never leaves a host we run | the adapter |

An adapter states its own, with one exception that is the reason the column exists: **Gemini
serves the Unpaid and the Paid Services from one endpoint**, nothing in a response says which
tier the key is on, and so the adapter cannot infer it and must not guess. A Gemini route
entry whose `terms` are undeclared is a configuration error.

**The rule: a route declared `personal` may name only a `paid` or a `self_hosted` provider.**
An `unpaid` provider is reachable only from a route declared `nonpersonal`.

**It is enforced twice, and it raises both times.** At config load, so a bad route fails when
the process starts rather than at 06:45 with a briefing waiting on it; and in the router
immediately before dispatch, because the route table is not the only way a provider is
reached and the check belongs at the point of use as well as at the point of declaration. It
is **never** a skip-to-the-next-provider: a security rule that degrades into a fall-through is
a latency cost, not a rule, and architecture rule 8's "never return a plausible default when
the capability is absent" is the same instinct applied one layer up. The refusal names the
payload class and the terms, and is not an interpolated `ValidationError` — that carries the
model's whole input, which is the thing being protected.

**What this does not authorise.** No shipped route names a free tier. There is no
`nonpersonal` task yet — the consumer service is unnamed as of this amendment — so the
mechanism lands with nothing exercising it, and the first `nonpersonal` route is a config line
on the day that service exists. The exception stays per-payload: a provider does not become
acceptable for mail by having once answered a `nonpersonal` call.

### D5 — A self-hosted model is a base URL, not an adapter per runtime

`llama-server` and Ollama both expose `/v1/chat/completions`, and both accept a JSON schema on
it [F6, F7]. So the platform builds **one** OpenAI-shaped adapter with a configurable base
URL, and "a local model on this Pi" and "a local model on another Pi" are the same adapter
with a different host — which is precisely the indistinguishability #343 asked for, obtained
for free. `OLLAMA_HOST` in `.env.example` becomes a runtime-neutral key.

A remote one is an **outbound** HTTPS call over the tailnet, so rule 4 holds and ADR 0012's
firewall needs no hole. Since `self_hosted` terms let a route carry `personal` payload, the
base URL is checked when the config loads: `https`, or plain `http` only to a loopback address
or to the tailnet (`100.64.0.0/10`, `*.ts.net`). A LAN address over plain `http` is refused.

### D6 — No model runs on this Pi until one has been measured on it

Nothing is installed, and this ADR installs nothing. The route table ships paid providers
first, and `ollama:` leaves the shipped `triage` route rather than sitting there as an
unmeasured default. ADR 0010's amendment asked whether a model service belongs in the
registry: **not yet**, and the registry stays as #326 left it.

**Reopen it with a measurement on this board** — a runtime installed under
`docs/MANUAL_STEPS.md` and one real triage call timed end to end, prefill included. The
estimate above is an estimate, and it names the term it does not know. If that measurement
comes back inside the briefing's window, a local backend is a config line and a registry
entry, and no code written under this ADR changes.

### D7 — Budgets, the breaker and route order move with the module, and the request-count budget is advisory

The design `docs/ARCHITECTURE.md` already describes is kept: providers tried in order,
skipped on a spent daily budget or an open breaker, counters in the state DB resetting at
local midnight, and `DegradedMode` when a route is exhausted so the pipeline degrades rather
than aborts. It moves from the agent into the module, unchanged in shape.

One correction rides along: a `requests_per_day` ceiling is **advisory**, because the
provider's own limit is not published and is visible only in that provider's console [F3]. The
platform's number is a self-imposed budget and never a mirror of the provider's.

### D8 — The strict schema is validated here, by us, after whatever the provider promised

Every provider's structured-output feature — Anthropic's `output_config.format` and
`strict: true` [A1], Gemini's response schema, a GBNF grammar on a local runtime [F6] — is an
optimisation that makes conformance likely. **None of them is the check.** The module validates
every response against the schema itself, with `additionalProperties: false`, and fails hard on
an unexpected field, at the one choke point every backend's output passes through. A
`ValidationError` is never interpolated into a message anyone reads; it goes through
`home_platform.validation.complaints`, because it carries the model's whole input. The
provider's response envelope around that answer is not ours and is read the other way: the
fields the adapter needs, with unknown fields ignored (ADR 0034).

Fencing untrusted content as data (`docs/SECURITY.md`, defence 2) is the module's job too,
which is the second argument for one module: per-provider prompt assembly is how a fence gets
forgotten for one backend.

API keys stay in `.env` at `0640`, read by the one process. If D1 is ever reopened, **the keys
move to the service and leave the agent** — that is the security gain a split buys, and it
should be collected on the day the split happens and not before.

### D9 — No "not implemented" placeholder ships

Point 3 of the request offered one and then doubted it — "maybe not even that" — and the doubt
is right. There is no second process to receive anything, and a bus contract that exists only
to answer "not implemented" would be a topic in `contracts.py` that nothing can ever legally
carry, which is the opposite of what ADR 0002 D3 made that module for. #326 removed
`ollama.service` from the registry eleven days ago precisely because a declared-but-absent
thing is a claim the platform cannot back up; shipping a stub service would re-create it one
layer up.

The honest placeholder is already in the tree and needs no code: the port, the `[llm]` config
block, and a pipeline that already degrades when no provider answers.

### D10 — `home_platform.llm` is inactive

The module stays in the tree with its tests, and no part of the daily agent calls it. The
operator set the router inactive on #581: "set the llm routing as currently inactive and
ignore it for the walk and implementation". The giveaway triage reaches a model through
`claude -p` on the operator's subscription instead (ADR 0039). #661 and #648 change nothing
here (ADR 0029, D6).

**Reopen it when the operator funds an API key** or names a caller for the module.

## Follow-ups

Filed under #343, which closes when the last of them closes:

1. **Feat** — `home_platform.llm`: the port, the router, budgets, the breaker, prompt
   fencing and schema validation, moved out of `briefing_agent` (D1, D7, D8).
2. **Feat** — the Anthropic adapter, the first real backend (D4, D8).
3. **Feat** — one OpenAI-shaped adapter with a configurable base URL, for a self-hosted model
   on any host (D5).
4. **Fix** — `docs/ARCHITECTURE.md`: Sonnet 5 is $2/$10, the ports table points at the shared
   module, and the router section says where the code lives.
5. **Chore** — `config.example.toml` and `.env.example`: paid providers first, `ollama:` out of
   the shipped `triage` route, a runtime-neutral local base URL, and the advisory nature of a
   request budget written beside the budget (D4, D5, D6, D7).
6. **Chore** — `docs/SECURITY.md`, *Data leaving the Pi*: the free tier is not a backend for
   mail, in Google's own words, and the redaction hook's home is the module (D4).

Filed later, by the #455 amendment:

7. **Chore** — #455, this amendment itself: D4's per-payload exception becomes a declared
   payload class and a declared `terms` value, enforced at config load and before dispatch.
8. **Feat** — #456, the Gemini adapter. Not filed on 2026-10-24, because D4 had just taken the
   free tier out of the route table and the paid Gemini entries in `config.example.toml` had
   nothing asking for them. The amendment gives them a consumer.

D2 is built only with its first caller: #648, under ADR 0033 and blocked by walk part 3
(#577), which decides whether that day has come. Building it sooner would be the placeholder
D9 refuses.

## Consequences

- While D10 holds, no route in the table is called, and the budgets, the breaker and the
  payload rule guard nothing at run time. They stay tested so that reactivating the module
  is a config change.
- The briefing agent gets its first LLM code as a consumer of platform code, not as the owner
  of it, so P1 lands with the module in place rather than with a router to move later.
- There is no new unit, no new topic, no new listener and no new secret holder. The platform's
  process count and its attack surface are unchanged by this decision.
- The cheapest provider in the shipped config is no longer free. Triage runs against a paid
  API, at the rates in D4's note — a few cents a day at this volume, and the mitigation
  `docs/SECURITY.md` offers for cloud exposure is now redaction and a self-hosted model rather
  than a free tier.
- The platform can still be told to use a local model tomorrow without a code change, and the
  day it is, the thing that changes is a base URL.
- `docs/ARCHITECTURE.md`'s ports table and router section stop describing where the code lives
  correctly until follow-up 4 lands. That is a documented inconsistency with an issue on it,
  not an accident.

## Alternatives considered

**A separate LLM service now.** What the request asked for literally. Rejected
because every benefit it has is unclaimable today — one consumer, keys already pooled in that
consumer, one deployable version — while every cost is immediate. **Reopens** the moment a
process other than `briefing-agent` needs a completion.

**REST over TCP, inside the host.** The most familiar option and the easiest to build.
Rejected because it opens an inbound listener, which architecture rule 4 forbids and ADR 0012
D9's default-drop firewall would also have to be opened for. **Reopens** only if rule 4 itself
is revisited, which this ADR does not do.

**gRPC.** Rejected twice over: the listener, and the `.proto` plus codegen step that ADR 0002
D4 already weighed and dropped for payloads on this platform. Its streaming and deadline
semantics are its real draw, and D3 removes the streaming half of that. **Reopens** if
something here ever needs bidirectional streaming between two processes.

**GraphQL.** Rejected because there is one verb with one input and one output. A query
language for selecting fields across a graph of resources has nothing to select here, and the
schema layer would be the second strict schema in the path for no gain. **Reopens** if the
platform ever exposes a graph of related resources to a client that picks fields — which is a
UI question, not this one.

**MQTT 5 request/response on the bus.** The response addressed by Response Topic and matched
by Correlation Data, with no listener and the contract in `bus/contracts.py`. Rejected under
ADR 0033: a request waits in the broker while its callee is down instead of failing, QoS 1
makes a duplicate request a duplicate paid call, and every caller needs a response topic, a
correlation scheme and ACL lines. A model on another Pi is not a reason for it either, since
that is a backend the service reaches outbound. **Reopens** if a caller of the model service
is off this host.

**Ollama as the named local runtime.** The config and `.env` already assumed it. Rejected as a
*name* rather than as a tool: D5's OpenAI-shaped adapter runs against Ollama, `llama-server` or
anything else, and naming one in a config key or an adapter class makes the platform care which
one, which is what #343 asked it not to do. **Reopens** if a runtime-specific feature is ever
needed that the shared endpoint does not expose.

**Protobuf payloads on the bus.** Not re-argued; ADR 0002 D4 decided it and nothing here
changes its premise.

**The Gemini free tier for everything, with redaction in front of it.** Tempting, since the
redaction hook is already planned. Rejected because redaction is best-effort against a term
that is absolute: "do not submit sensitive, confidential, or personal information", with human
review permitted, is not a bar that a regex for IBANs clears. **Reopens** per payload for
traffic that carries no mail content at all, never per provider.

## Sources

- [A1] The Anthropic API's current model and price table and its structured-output surface —
  `output_config.format`, `strict: true` with `additionalProperties: false` — as the
  `claude-api` skill states them on 2026-10-24: Haiku 4.5 $1/$5 per MTok at 200K context,
  Sonnet 5 $2/$10 at 1M.
- [F1] Gemini API Additional Terms of Service, *Unpaid Services* and *Paid Services* —
  https://ai.google.dev/gemini-api/terms
- [F2] Gemini API pricing, including the per-tier *Used to improve our products* column —
  https://ai.google.dev/gemini-api/docs/pricing
- [F3] Gemini API rate limits, which publish the tier structure and send per-model numbers to
  the AI Studio console — https://ai.google.dev/gemini-api/docs/rate-limits
- [F4] MQTT Version 5.0, OASIS Standard, Response Topic and Correlation Data properties —
  https://docs.oasis-open.org/mqtt/mqtt/v5.0/mqtt-v5.0.html
- [F5] The MQTT 5 request/response interaction, as described for implementers —
  http://www.steves-internet-guide.com/mqttv5-request-response/
- [F6] `llama.cpp`'s server README: an OpenAI-compatible `/v1/chat/completions` with JSON
  schema converted to a GBNF grammar —
  https://github.com/ggml-org/llama.cpp/blob/master/tools/server/README.md
- [F7] Ollama's OpenAI-compatible endpoint, the second runtime behind the same shape.
- [S1] Tung Nguyen and Tuyen Nguyen, *An Evaluation of LLMs Inference on Popular Single-board
  Computers*, arXiv:2511.07425, 2025-10-20 — Raspberry Pi 5 (8 GB): sub-360M above 20 tok/s,
  up to 1.5B at 5–15 tok/s, 3B at 2–5 tok/s. https://arxiv.org/html/2511.07425v1
- Readings on this Pi, 2026-10-24 at 22:12 CEST, observe-only over SSH after a 7/7 preflight;
  `aiomqtt 2.5.1` and `paho-mqtt 2.1.0` inspected as installed in this checkout.
