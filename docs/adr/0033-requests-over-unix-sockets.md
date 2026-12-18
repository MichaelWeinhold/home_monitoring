# 33. Requests between services go over Unix sockets as typed HTTP and JSON; events stay on MQTT

- **Status:** Accepted
- **Date:** 2026-11-01
- **Issue:** #623
- **Supersedes:** ADR 0002 D1's "services do not call each other over HTTP", and ADR 0020 D2,
  which made MQTT 5 request/response the wire for a second LLM caller. Both are rewritten in
  place to point here. Architecture rule 4 is reworded under D7.

## Context

#623 asked: "whoud it make sense to have the bus for event like things like it does today but
for things like hey telegram send a message rather a endpoint intsead of over the mqtt". Walk
part 2, the bus (#576), answered *whether* in its Stage 2, and the operator decided the
direction on 2026-10-31: **events stay on MQTT, requests go over Unix sockets.** The operator
also decided the protocol (HTTP and JSON, not REST) and the start order (systemd socket
activation). This ADR records those and decides the rest.

### What exists

Read on `origin/main` at `1b18226` on 2026-11-01.

- **ADR 0002 D1:** services publish and subscribe, and never call each other over HTTP.
- **Architecture rule 4:** no inbound listener beyond the platform UI, which binds loopback.
- **ADR 0020 D2:** if a second process ever needs a completion, the wire is MQTT 5
  request/response, matched by Correlation Data. Its alternatives reject REST or gRPC over a
  Unix socket as "a second IPC mechanism" with "its own contract convention".
- **`home_platform.llm` is a library, not a service.** Whoever calls a model holds the
  provider keys, the ledger and the breaker in its own process. Whether that changes is walk
  part 3's question (#577).
- **Every unit runs as its own system user** (ADR 0024 D5). A read across units is a
  `SupplementaryGroups=` line naming the writer's group, held to the registry by
  `tests/test_unit_users.py`. Groups and users are created by `install.sh` through the sudoers
  allowlist (ADR 0018).
- **`starlette`, `uvicorn` and `httpx` are runtime dependencies already.** The UI serves with
  the first two; the agent and `llm/gemini.py` call out with the third.
- **No unit has a `.socket` file**, and nothing in `src` reads `LISTEN_FDS`.

### What was measured

On this Mac, 2026-11-01, `uvicorn 0.54.0`, `starlette 1.9.0`, `httpx 0.28.1`, Python 3.12:

- A socket the process binds itself under `umask 0177` comes out `0600`. Served by
  `uvicorn.Server(...).serve(sockets=[sock])` and called with
  `httpx.AsyncClient(transport=httpx.AsyncHTTPTransport(uds=path))`, a `POST` with a pydantic
  body round-trips and validates on receive. **No package is added.**
- Over a Unix socket the app sees `scope["client"] = None`. uvicorn reads only `getpeername()`,
  which has no address for a Unix peer, so **the caller's identity never reaches the app**.
- uvicorn's own `Config(uds=...)` binds and then runs `os.chmod(path, 0o666)`
  (`uvicorn/config.py`, `bind_socket`), so every local account could connect. `Config(fd=...)`
  and `serve(sockets=...)` take a socket that is already bound and leave its mode alone.

### The line between the two

| | Event: "this happened" | Request: "do this and tell me how it went" |
|---|---|---|
| Receivers | any number, possibly none | exactly one |
| Sender needs an answer | no | yes, a result or a clear error |
| Sender waits | no | yes, up to a timeout |
| Channel | **MQTT** | **a Unix socket** |

## Decision

The issue asks seven questions. D1 draws the line, D2 answers 1, D3 answers 2, D4 answers 3,
D5 answers 4, D6 answers 5, D7 answers 6, and D8 answers 7.

### D1 — Events go on the bus; requests go to one callee over its Unix socket

**An event is published on MQTT**, as ADR 0002 decides: a status, a Last Will, an alert, a
sensor reading. Its sender does not know who reads it and does not wait.

**A request goes over a Unix socket to the one unit that serves it**, and the caller waits for
a typed response or a typed error. A request is anything whose caller needs to know the
outcome: a completion, "send this and tell me whether it went", a lookup only one unit can
answer.

**Alerts stay on the bus.** Many senders write to one receiver, the sender is reporting
something already broken and needs no answer, and the notifier's persistent session (ADR 0002
D6) holds an alert until the notifier is back. A request would make the sender of an alert
handle the notifier being down, which is the case an alert is for.

Nothing moves today. Every message on the bus is an event, and no unit makes a request.

### D2 — HTTP/1.1 and JSON, one method, one error shape

The operator decided HTTP and JSON on 2026-10-31, and **not REST**: there is no resource
model, no `PUT`, `PATCH` or `DELETE`, and no hypermedia. Each call is an operation with one
typed request and one typed response. The conventions:

- **`POST` for every call.** A call with nothing to send sends `{}` against an empty model. One
  method means every call validates a body on the way in, and no read hides its parameters in
  an untyped query string.
- **The path is `/<operation>`**, one lowercase verb or verb phrase with hyphens, such as
  `/complete` or `/send-message`. The socket already names the callee (D4), so the path does
  not repeat it. There is no version segment: one commit is one version of the platform (ADR
  0001 D2), so both ends always come from the same checkout.
- **A `200` carries the response model.** An outcome the domain expects, such as "Telegram
  refused the message" or "the budget is spent", is a field of that model, not an HTTP error.
  A non-`200` means the call itself did not happen as a call.
- **Every non-`200` carries one body shape, `Failure`:** `code`, one of the values below, and
  `detail`, a string of at most 500 characters. A validation failure's `detail` comes from
  `home_platform.validation.complaints`, never from the `ValidationError`.

  | Status | `code` | When |
  |---|---|---|
  | `400` | `invalid` | the body is not JSON or does not validate against the request model |
  | `404`, `405` | `unknown` | no such operation, or a method other than `POST` |
  | `413` | `too-large` | the body is over the endpoint's `limit` (D3), refused before parsing |
  | `500` | `failed` | the handler raised |
  | `503` | `unavailable` | the callee cannot serve this now, such as a breaker that is open |

- **The client raises `CallError` for everything else**, with its own codes: `unreachable` (no
  socket, or permission refused on connect), `timeout`, and `bad-response` (a `200` whose body
  does not validate). A caller handles one exception type.
- **The transport never retries.** A timed-out call may still have happened at the callee, so
  the caller must treat it as "unknown", not "failed". An operation with an effect that a
  caller may retry, such as a paid completion or a sent message, takes a request ID in its
  request model, and the callee deduplicates on it. This is at most once by default, where
  MQTT's QoS 1 is at least once.
- **No header carries meaning.** No auth header, no tracing header, no content negotiation.

### D3 — Endpoints are typed contracts in one module, and nothing builds a socket path or URL elsewhere

As `bus/contracts.py` is for topics (ADR 0002 D3), **every endpoint and its request and
response models are defined together in `src/home_platform/calls/contracts.py`.** An endpoint
that is not in that module does not exist.

```python
@dataclass(frozen=True, slots=True)
class Endpoint(Generic[Q, R]):
    callee: Unit
    operation: str
    request: type[Q]
    response: type[R]
    timeout: float
    limit: int = 65_536


async def call(endpoint: Endpoint[Q, R], request: Q) -> R: ...
```

- **The callee is a registry `Unit`**, so the socket path is derived from the profile and the
  unit name (D6), never written out. Nothing outside `home_platform.profile` holds a socket path,
  and nothing outside `home_platform.calls` builds a URL.
- **The timeout is the contract's.** A caller does not pick its own, so two callers of one
  endpoint cannot disagree about how long it may take.
- **The limit is the contract's too**, in bytes, enforced by the server before parsing and by
  the client on the response.
- **Both models are trust-boundary schemas** under `AGENTS.md`, *Validation at the security
  boundary*: `extra="forbid"`, explicit types and enums, size limits on every string and list.
  They are validated on receive at both ends.
- **The server binds a handler to an endpoint**, `route(endpoint, handler)`, with
  `handler: Callable[[Q], Awaitable[R]]`, so mypy checks that a handler takes the request model
  and returns the response model of the endpoint it serves.

The same four classes of bug that ADR 0002 D2 turns into type errors on the bus become type
errors here: the wrong model for an endpoint, a misspelled operation, a handler whose signature
does not match, and a response read as an untyped dict.

### D4 — Who may call is the socket's group, one group per callee

The socket file is owned by the callee's user and by a group that exists only to call it,
`<unit>-callers`, mode `0660`. **A caller is a unit whose `SupplementaryGroups=` names that
group.** Any other local account gets `EACCES` on `connect()`, before a byte is read.

- **The group is not the callee's own group.** ADR 0024 D5 uses a unit's own group to grant
  read access to its state directory, and permission to call must not grant that too.
- **The registry declares it.** `Unit` gains `serves: bool` and `calls: tuple[str, ...]`, the
  units it calls. A test holds every shipped `.socket` file and every `SupplementaryGroups=`
  line to the registry, as `tests/test_unit_users.py` does for the state groups. A grant is
  then a reviewable line in a diff.
- **The callee does not learn which unit called.** The measurement shows uvicorn passes no
  peer identity, and the group answers whether a unit may call, which is all an endpoint needs
  today. A caller may name itself in a request field for logging. That field is a claim, not an
  identity, and no decision may rest on it.

**When the UID is needed**, it comes from `SO_PEERCRED` on the accepted connection. That
needs a uvicorn protocol subclass, because the transport is not in the ASGI scope, and a second
path on macOS (`getpeereid`). It is not built until an endpoint must answer differently per
caller, for example a model budget that is charged to the calling unit and that a caller must
not be able to dodge.

### D5 — systemd holds the socket from boot; the callee runs from boot too

The operator decided socket activation on 2026-10-31. Each callee ships a `.socket` unit with
the same stem as its service, so systemd pairs them:

```ini
[Socket]
ListenStream=/run/home-platform/platform-notifier.sock
SocketUser=platform-notifier
SocketGroup=platform-notifier-callers
SocketMode=0660
RemoveOnStop=yes

[Install]
WantedBy=sockets.target
```

- **The socket lives in `/run/home-platform/`, not in the callee's `RuntimeDirectory=`.**
  systemd removes a `RuntimeDirectory=` when its service stops (systemd.exec(5)), which would
  delete the socket file while the `.socket` unit still listens. `/run/home-platform/` is
  created by the `.socket` unit with its default `DirectoryMode=0755`. The file's own mode
  is the boundary.
- **The `.socket` is not `PartOf=` the service or `home-monitoring.target`.** It stays open
  while the callee restarts or a deploy stops the target. A connection made then waits in the
  kernel's backlog and is served when the callee is back. **The caller's timeout bounds that
  wait.** A start order cannot stop the callee failing a request.
- **The callee runs from boot**, `WantedBy=home-monitoring.target` as today, and its service
  has `Requires=` and `After=` on its own `.socket`. Starting only on demand is rejected below.
  A request to a callee that is down still starts it, because that is what socket activation
  does.
- **A caller declares `Wants=` and `After=` on the callee's `.socket`**, not on its service.
  The caller then starts after the socket exists, whether or not the callee is up yet.
- **A deliberate stop stops the `.socket` too.** Otherwise the next request starts the callee
  again. A stop from the UI's unit control (ADR 0010 D6) or a manual step therefore names both
  units, and ADR 0010 D4's polkit grant covers the `.socket` of any callee it may stop.
  `RemoveOnStop=yes` makes the caller's next call fail at once as `unreachable`. A restart
  touches only the service.
- **The callee takes exactly the one socket systemd passes.** In production it requires
  `LISTEN_PID` to equal its own PID and `LISTEN_FDS` to be `1`, wraps fd 3, unsets both
  variables, and hands the socket to `uvicorn.Server.serve(sockets=[...])`. If they are absent,
  it **raises and does not start** rather than binding the path itself. A self-bound socket
  would bypass `SocketGroup=` and `SocketMode=` (`AGENTS.md`, rule 8: never a plausible
  default).

### D6 — The socket path comes from the profile, and development binds it itself

`Layout` gains `sockets: Path`, and `Layout.socket(unit)` is `sockets / f"{unit.name}.sock"`
(rule 5):

| Profile | `sockets` | Who binds |
|---|---|---|
| production | `/run/home-platform` | systemd, under D5 |
| development | `user_base() / "run"` | the callee, at start |

**In development the callee binds the socket itself**, since macOS has no systemd: under
`umask 0177`, so the file is `0600` and only the developer's own account can connect. A stale
file at the path is unlinked only if it is a socket. Every development unit runs as the same
user, so D4's groups do not exist there. **uvicorn's `uds=` option is never used**, because it
makes the socket `0666`.

**`layout()` refuses a socket path longer than the platform allows** (`sun_path`: 104 bytes on
macOS, 108 on Linux) rather than let `bind()` fail with a confusing error. A test that binds a
real socket does it under a short temporary directory, because `tmp_path` on macOS can exceed
104 bytes. Every other test drives the app in process through `httpx.ASGITransport`, with no
socket at all.

The profile chooses between bind and fd. The presence of `LISTEN_FDS` does not, so a
development run that inherits stray variables still binds its own socket.

### D7 — Rule 4 forbids network listeners, not Unix sockets

Rule 4's purpose is that nothing on the LAN or the WAN can reach this platform unasked. A Unix
socket under `/run` has no address on any network, so it keeps that purpose. A TCP port on
loopback does not: any local account can reach it, and only the UI is permitted one. The rule
reads:

> **Listen on no network socket beyond the platform UI**, which binds loopback and is reached
> through a tunnel. **Take a request only on a Unix socket** that the unit's `.socket` holds
> under `/run/home-platform/`. Telegram is long-polling, outbound only; an MQTT subscriber
> dials the broker and opens no port.

`AGENTS.md` also gains the line from D1, beside the bus contract rule: **publish an event on
the bus; send a request over the callee's Unix socket.** The rule that every endpoint is in
`calls/contracts.py` (D3) goes in with that module, in the first follow-up, and not before the
file it names exists.

**No endpoint sends mail.** The send gate (`docs/SECURITY.md`, *The send gate*) stays in the
agent, behind a tap in Telegram. An endpoint that could send mail, or approve a send, would
weaken it. That is the one change `AGENTS.md` says is worth stopping to think about, and it
needs its own ADR.

### D8 — The first consumer is #577's to decide; the machinery lands with it

The likely first callee is the LLM as a service: it would hold the provider keys, the one
ledger and the one breaker for every caller. Whether it should be a service is walk part 3's
question (#577). ADR 0020 D1's reopen condition — a process other than `briefing-agent`
needs a completion — is unchanged, and so is the place this ADR answers it: if that condition
is met, the wire is D2 on a socket, not MQTT 5.

**`home_platform.calls` is built with its first endpoint, not ahead of it.** A transport with
no caller is the placeholder ADR 0020 D9 refuses, and the first real endpoint is what tests
D2's conventions.

## Follow-ups

Filed under #623, which closes when the last of them closes.

1. **Feat**, #648 — the first request endpoint over a Unix socket, with `home_platform.calls`:
   the contracts module and `Failure` (D2, D3), the server on a passed or bound socket and the
   client (D5, D6), `Layout.sockets`, the registry's `serves` and `calls` with the test holding
   the `.socket` and `SupplementaryGroups=` lines to it, the `<unit>-callers` group in
   `install.sh` and the allowlist (D4), and the contracts rule in `AGENTS.md` (D7). Blocked by
   #577, which decides the consumer.

## Consequences

**Two channels, and a rule for which is which.** A new message is an event or a request, never
a design question. D1's table decides it: one receiver and a needed answer is a request.

**A caller now knows its callee and handles it being down.** That is ADR 0002's argument
against HTTP between services, and for a request it is the point rather than a cost: the
caller needs the answer, so it has to know when there is none. D5's backlog covers a restart,
and the contract's timeout covers the rest.

**The cost per callee** is one `.socket` file, one group with one allowlist line to create it,
one registry field, and a `SupplementaryGroups=` entry per caller. The cost per endpoint is
one `Endpoint` and two models in the contracts module.

**A unit can be started by a request**, including one that was stopped and whose `.socket`
was left running. D5's deliberate stop closes that, and the unit-control code that ADR 0010
D6 permits must stop both units.

**What a compromised caller gains** is the callee's endpoints, and nothing of its state. Since
the grant is a group in a unit file and a row in the registry, it shows in review.

## Alternatives considered

**MQTT 5 request/response**, ADR 0020 D2's answer until now. No listener, and the contract
would sit in `bus/contracts.py`. Rejected: a request sits in the broker when its callee is
down instead of failing, so the caller learns nothing until its timeout. QoS 1 delivers at
least once, so a duplicate request is a duplicate paid call unless every callee deduplicates.
Every caller needs a response topic and a correlation scheme, and the ACL needs a line for
each (ADR 0032 D3). **Reopens** if a caller is off this host, such as a sensor node or a second
Pi, which a Unix socket cannot reach.

**Requests over the bus as two plain events**, a command topic and a reply topic, on MQTT
3.1.1. Rejected for every reason above, plus correlation in our own payloads.

**gRPC over the socket.** Deadlines and status codes built in. Rejected: a `.proto` file and a
code-generation step in CI, the trade ADR 0002 D4 rejected for the bus, and a package. **Reopens**
if two processes here need bidirectional streaming.

**Self-built JSON Lines or length-prefixed frames.** No HTTP at all. Rejected: message
boundaries, errors, status and timeouts become our own code, and `curl --unix-socket` can no
longer poke an endpoint. **Reopens** if HTTP parsing ever shows up in a callee's CPU on the Pi.

**REST.** Resources and verbs. Rejected by the operator, 2026-10-31: the operations here are
calls, not resources, and a resource model would be invented to fit. **Reopens** if a callee
ever serves a collection that callers create, update and delete.

**`GET` for reads.** Rejected in D2: parameters in a query string are untyped until parsed, and
two methods give every endpoint a choice to get wrong. **Reopens** if an endpoint must be
cacheable by something in between, which nothing here is.

**A TCP port on loopback.** What the UI does. Rejected: every local account can connect, and
the only access control left is in the app. Rule 4 permits the UI and nothing else. **Reopens**
only with rule 4.

**The caller's UID per request from `SO_PEERCRED`, now.** Rejected in D4 until an endpoint
needs it: a uvicorn protocol subclass, a second path on macOS, and no endpoint that would read
it. **Reopens** when an endpoint must answer differently per caller.

**The callee's own group on the socket.** No new group to create. Rejected in D4: calling would
grant reading the callee's state directory. **Reopens** if a callee has no state directory and
never will.

**A shared secret per caller**, sent in a header. Rejected: a credential to store and rotate
per caller-callee pair, for what a file mode already enforces before any byte is read.
**Reopens** if a request must cross a boundary that file permissions do not cover.

**The callee binds its own socket in production.** No `.socket` files. Rejected in D5: a
restart refuses connections for its duration, the callee picks its own permissions, and a
caller must order itself after the service rather than the socket. **Reopens** if a callee
needs something a `.socket` unit cannot express.

**Start the callee only on demand.** Memory is spent only while it is used. Rejected in D5: a
callee that is not running publishes `offline` through its Will (ADR 0002 D7), so the panel
and the sentinel would report a healthy idle unit as down, and the first request after idle
pays a Python start on the Pi. **Reopens** if a callee holds enough memory, such as a local
model, that keeping it resident costs more than the cold start.

**Put the UI on a Unix socket too**, behind `tailscale serve`, with `SO_PEERCRED`. ADR 0010's
rejected alternative. Out of scope here. **Reopens** under ADR 0010's condition.

## Sources

- #576, Stage 2, the row for ADR 0002 D1 and the operator's verdict of 2026-10-31; #623.
- `.venv/lib/python3.12/site-packages/uvicorn/config.py`, `bind_socket`, and
  `uvicorn/protocols/utils.py`, `get_remote_addr`, at `uvicorn 0.54.0`.
- The measurement in *What was measured*, run with `httpx 0.28.1` and `starlette 1.9.0`.
- `systemd.socket(5)`: `ListenStream=`, `SocketUser=`, `SocketGroup=`, `SocketMode=`,
  `RemoveOnStop=`, `DirectoryMode=`; `systemd.exec(5)`: `RuntimeDirectory=` is removed when the
  unit stops; `sd_listen_fds(3)`: `LISTEN_PID`, `LISTEN_FDS`, fd 3.
- `unix(7)` and macOS `unix(4)`: `sun_path` length; `SO_PEERCRED`, `getpeereid(3)`.
- ADR 0001 D2, ADR 0002 D1–D4, D6 and D7, ADR 0010 D6, ADR 0018, ADR 0020 D1, D2 and D9,
  ADR 0024 D5, ADR 0032 D3.
