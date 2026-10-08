# 5. HTMX and server-rendered templates for the platform UI, on loopback behind a tunnel

- **Status:** Accepted
- **Date:** 2026-09-30
- **Issue:** #8
- **Supersedes:** nothing. Decides what ADR 0001 D9 assumed a UI for, and is the
  first thing on this platform to open a listening socket.
- **Amended:** 2026-10-06 under #100. **D7's premise is corrected and its conclusion
  stands.** D7 dismissed the forgeable `Tailscale-User-Login` header because SSH to the Pi
  carried passwordless `sudo` per #52, so forging it bought an attacker nothing they did
  not already have. `/etc/sudoers.d/010_pi-nopasswd` was removed on 2026-10-06 under #59
  and the stated reason went with it. The conclusion survives on two narrower ones — the
  allowlist that replaced blanket root is still root-equivalent for `michi`, and the
  principals the old wording left out, local accounts with no SSH at all, gain only what
  the UI itself may do, which is a read view until #7 decides on start and stop. D7 below
  is the corrected text, and it names what would reopen it.

- **Amended:** 2026-10-07 under #206. **D10 added**, deciding what the UI does with a
  broker that refuses it: serve the page, say on it that the bus is gone, and keep
  retrying, rather than exit into a restart loop that cannot repair a credential.

## Context

The platform UI fronts services, agents and correlated logs. It has to look modern, run
on a Raspberry Pi 5, and stream a live log across the server dying underneath it — a
deploy stops `home-monitoring.target`, so the page has to survive losing the process that
served it and pick the stream up where it broke.

#8 asked for a stack chosen from measurements, not from benchmarks, and named the
question that inverts every answer: **where does the UI render?** It also carried an
expectation worth stating before it is contradicted — that the Pi could not build a
frontend, and that the log view would be the screen a framework falls over on.

Everything below was measured on the actual Pi 5 (Debian 13 trixie, kernel 6.12.62,
aarch64, 4 GB, 4 cores) and in Chrome, on 2026-09-30. The harness is described precisely
enough to rebuild; it was removed from the Pi afterwards and no spike code is in this
repository.

### The render location is not an assumption any more

#8 told the ADR to assume a browser on a laptop or a phone and to say so. It does not
have to assume it:

- Both HDMI outputs report `disconnected` (`/sys/class/drm/card1-HDMI-A-*/status`).
- No browser engine is installed — no `chromium`, no `chromium-browser`.

There is no kiosk today and nothing to run one with. **The Pi serves assets and an API;
rendering happens on a device with a real CPU.** If a display is ever attached this ADR
is reopened, because a Pi running a browser engine inverts every number below.

### What is actually on the Pi

Also verified rather than assumed, and some of it contradicts the record:

| | |
|---|---|
| Services running, non-OS | `mosquitto` only — the old `RasperyPi` stack was retired the same day under #52 |
| Listening sockets | `22` (ssh), `111` (rpcbind), `631` (cups, loopback), `1883` (mosquitto, **loopback only**), **`9090` (Cockpit, all interfaces)** |
| Disk | 45 G free of 58 G |
| Node / npm | absent |

Two of those matter here. The broker is bound to loopback, not the LAN — that is #57,
not this ADR. **Cockpit 356 is installed, enabled, and listening on every interface**,
with `cockpit-system`, `-storaged`, `-networkmanager` and `-packagekit`. A privileged
web console on the LAN already exists on this device, and nothing in this repository
records it. That is the strongest "build nothing" alternative and it is answered below.

## Decision

**Decision numbers are not reused**, so a gap in the sequence below is deliberate:
`README.md` and `docs/MANUAL_STEPS.md` cite these by number.

### D1 — HTMX with server-rendered Jinja templates, no build step and no second language

The measurements are the reason this is defensible rather than merely compliant with the
one-repo-one-language rule. **Nothing measurable discriminated between the candidates.**

Per-record cost of an SSE stream on the Pi, Starlette + uvicorn on loopback, 20 000
records, unthrottled:

| What the server sends | rec/s | bytes/record | CPU µs/record |
|---|---:|---:|---:|
| Raw journald JSON | 22 056 | 1131 | 45.0 |
| Projected JSON (SPA path) | 43 943 | 315 | 22.5 |
| Rendered HTML row (HTMX path) | 33 282 | **239** | 30.0 |

Server RSS was 16.7 MB and did not move between runs.

At the rates that actually occur:

| Records/s | JSON, % of one core | HTML, % of one core | JSON KiB/s | HTML KiB/s |
|---:|---:|---:|---:|---:|
| 50 (normal) | 0.7 | 1.0 | 15.2 | 11.5 |
| 500 | 4.0 | 4.2 | 143.5 | 108.8 |
| 2000 (crash loop) | 6.7 | 11.1 | 271.8 | 194.3 |

**Rendering HTML on the Pi costs fewer bytes than sending JSON**, because the row sheds
the field names and the cursor, and it costs 0.75 to 4.4 percentage points of one core
more. The worst case is 11% of one core of a Pi 5 that is otherwise running one broker.

Shipped bytes are no more decisive:

| | raw | gzip | brotli |
|---|---:|---:|---:|
| htmx 2.0.4 | 50 917 | 16 367 | 14 802 |
| htmx-ext-sse 2.2.2 | 8 896 | 2 532 | 2 107 |
| pico 2.1.1 classless | 71 040 | 10 338 | 8 964 |
| **htmx + sse + pico, total** | | | **25 873** |
| SvelteKit 2.63 / Svelte 5.56, `adapter-static` SPA, entire `build/` | 83 001 | | **29 615** |

The no-build page ships **less** than a bare SvelteKit SPA that has no component library
in it at all.

So the Pi does not care, the wire does not care, and the phone does not care. The
one-repo-one-language rule is left holding the decision by itself, which is the right
outcome: a second language and a build step have to be paid for by something, and here
there is nothing to buy. **HTMX, `htmx-ext-sse`, Jinja templates, and Pico for the CSS.**

`alpinejs` (14 700 B brotli) is the sanctioned escape hatch for local interactivity that
is genuinely client-side. Reach for it before reaching for a framework.

### D2 — The log view caps the DOM; nothing appends without a bound

This is the real finding, and it is not about frameworks. Chrome, 390×844 at 3×, 4× CPU
throttling as a mid-tier phone proxy, appending in batches of 100:

| Rows | Strategy | p95 batch | worst batch | DOM nodes | cumulative layout | sustainable rec/s |
|---:|---|---:|---:|---:|---:|---:|
| 5 000 | append, unbounded | 41.2 ms | 46.4 ms | 20 010 | 1.1 s | 2 427 |
| 5 000 | cap at 2000 rows | 32.3 ms | 32.8 ms | 8 010 | 0.8 s | 3 096 |
| 5 000 | virtualized, 60-row window | 5.8 ms | 7.4 ms | 250 | 0.1 s | 17 241 |
| 20 000 | append, unbounded | 172.4 ms | 199.9 ms | 80 010 | 16.5 s | 580 |
| 20 000 | cap at 2000 rows | 33.6 ms | 41.4 ms | 8 010 | 3.2 s | 2 976 |
| 20 000 | virtualized | 7.0 ms | 12.6 ms | 250 | 0.6 s | 14 286 |
| 50 000 | append, unbounded | **546.5 ms** | **881.5 ms** | 200 010 | **114.4 s** | **183** |
| 50 000 | cap at 2000 rows | 32.1 ms | 42.3 ms | 8 010 | 7.8 s | 3 115 |
| 50 000 | virtualized | 6.4 ms | 8.9 ms | 250 | 1.3 s | 15 625 |

Unbounded append is O(n) per batch — 41 → 172 → 547 ms as the list grows — so the total
is quadratic and the browser stops keeping up somewhere under 600 records/s. Both capping
and virtualizing are **flat**: 32 ms and 6.4 ms at every size.

The consequence is the opposite of what #8 expected. The log view does not eliminate a
candidate, because the failing strategy is the one every candidate makes easy and the
fixed strategy is available to all of them. What it eliminates is `hx-swap="beforeend"`
with nothing after it.

**Cap the rendered list at 2000 rows and discard from the front.** A 2000-row cap
sustains 3115 records/s on a throttled phone, above the 2000 records/s the Pi itself can
produce. Virtualization is 5× better again and is not needed for this screen; it is the
answer if a screen ever wants a scrollbar over the whole history rather than a window.

### D3 — The Pi projects journald records before they reach the wire

`journalctl -o json` returns **30 fields and 1113 bytes for a 109-byte message** — the
message is 9% of the record. Read throughput is not the problem:

| Records | Wall | Bytes/record | Records/s |
|---:|---:|---:|---:|
| 200 | 17.1 ms | 1113 | 11 713 |
| 1 000 | 65.6 ms | 1113 | 15 238 |
| 5 000 | 309.9 ms | 1113 | 16 135 |
| 20 000 | 1272.7 ms | 1112 | 15 715 |

Shipping those records untouched is the single most expensive mistake available — 1131
against 239 bytes per row, a **4.7× saving** for a projection that costs nothing. The
server projects to timestamp, unit, priority, message and cursor, and never forwards
`_SYSTEMD_*`, `_BOOT_ID`, `_MACHINE_ID` or the rest.

"Load more" is `--after-cursor` with a page size of 200: **19.3 ms per page** measured over
25 consecutive pages, 10 366 records/s. Fast enough that paging older history from the
server is cheaper than holding it in the browser, which is what makes D2's cap free.

### D4 — SSE, not WebSockets, and the journald cursor is the SSE event id

ADR 0001 D9 chose journald cursors as the resume primitive. An SSE `id:` field is
returned by the browser as `Last-Event-ID` on reconnect. These are the same mechanism,
so wiring one to the other makes resume-after-disconnect free.

Measured against a real Chrome, a 20 records/s generator, and `SIGKILL` on the server —
the case a deploy creates when it stops `home-monitoring.target` under the page:

- The server emits `id: <__CURSOR>` per row and `retry: 500`.
- On reconnect it reads `Last-Event-ID` and resumes with `journalctl --after-cursor`.
- The browser reconnected **by itself**, with no application code: opens 1 → 2.
- **Zero duplicate cursors** received across the break.
- **Zero records lost:** 169 of the 177 the journal held when queried; the 8-record
  difference is the generator still writing at 20 records/s during the ~400 ms between
  the browser's snapshot and the journal query.

WebSockets would need all of that reimplemented — reconnect, backoff, resume token — to
reach the same place. The traffic is one-directional; commands are ordinary `POST`s.

### D6 — The app binds `127.0.0.1` and is reached through a tunnel; nothing new listens on the LAN

Architecture rule 4 says to add no inbound listener. README already anticipated that #8
is where that changes. It changes as little as possible:

**The UI binds loopback. Never `0.0.0.0`, never the LAN address.** No port forward, no
TLS to configure, nothing on the LAN to find.

Reachability is `tailscale serve`, which terminates TLS inside `tailscaled`, proxies to
the loopback port, and dials out to the tailnet rather than accepting anything inbound on
the LAN or the WAN. A phone reaches the UI from anywhere without the Pi being exposed
anywhere. Tailscale is not installed on the Pi today, so this is a manual step, and until
it is done **an SSH local forward reaches the UI with nothing new installed at all** —
`ssh -L 8080:127.0.0.1:8080 rp5`. That is how the spike in D4 was driven, from Chrome on
a laptop, and it is a working fallback rather than a blocker.

### D7 — Privileged actions require the tunnel's identity; without it the UI is read-only

Once #7 lands the page can start and stop units. Until then every view it has is a read,
and it holds no privileged action at all — updating the Pi is a human's action over SSH
under ADR 0004, and no platform process is given a path to it. It is a console, not a
status page.

`tailscale serve` injects `Tailscale-User-Login` on the proxied request. The app takes
identity from that header and **refuses start and stop when it is absent**, serving the
read-only views instead. There is no password, no session store and no login
form in the application.

The header is forgeable by anything that can reach the loopback port, and the first
version of this decision disposed of that in one step: SSH to the Pi carried passwordless
`sudo` per #52, so forging the header bought nothing. **That reason no longer exists.**
#59 removed `/etc/sudoers.d/010_pi-nopasswd` on 2026-10-06, and what `michi` holds without
a password is now an allowlist covering the deploy path. The conclusion is unchanged and
the argument for it is in two parts, because *anything that can reach the loopback port* is
a wider set than *anything with SSH* and the old sentence treated them as one.

**With SSH, forging still buys nothing** — not because `sudo` is blanket, which it is not,
but because the allowlist installs a unit file as root from a path `michi` writes
(`BRIEFING_UNIT`) and can then `daemon-reload` and `start` it (`BRIEFING_CTL`). Installing
any unit as root is root-equivalent by composition, which #59 records as the honest limit
of the allowlist rather than a gap in it: it stops a *second* account escalating and makes
the privileged surface enumerable. So the comparison holds in its strictest reading, where
the attacker has the key and not the password. D6's `ssh -L` fallback is the same principal
and gets the same answer — an operator who forges the header over that forward is `michi`,
and `michi` is already root.

**Without SSH, forging buys something, and the bound is what makes it acceptable.** Every
local account can open a loopback socket. `briefing` is the one that matters — it runs the
agent across mail, Telegram and LLM output, so it is the realistic compromise — and the
allowlist gives it `true` and `test` as itself and nothing more. A forged header would get
it the privileged views — today none, after #7 the start and stop of units. **That was
equally true before #59**, and the old wording hid it by equating loopback reachability
with SSH. It is accepted because the set a forgery buys is exactly the set the UI is
permitted to do, and the platform holds no privileged path of its own: the deploy runs as
a human over SSH, so there is nothing behind this app for a forged identity to reach.
Start and stop are the first grant that would change that, and justifying them is #7's,
which is why they are named in the reopen condition rather than assumed here.

The header is therefore a usable identity on positive ground rather than on a comparison.
The socket is loopback-only under D6, so nothing off the device can present the header at
all; the app reads it from the request `tailscaled` handed it and trusts no
`X-Forwarded-*` chain, because nothing else is ever in front of it; and a forgery from on
the device is bounded by what the UI is permitted to do, which is currently nothing.
**The check D7 does not have** is one that tells the tunnel apart from a local caller, and
it is not needed while that bound holds. **Reopen D7 if** the UI gains any privileged
action — #7's start and stop is the first candidate and reopens this by itself — or if a
second non-platform account appears on the Pi. Either makes the bound the thing being
relied on, and identifying the peer of a loopback connection is a design change with its
own ADR rather than a clause in this one.

### D8 — The Python app serves its own assets; no nginx and no Caddy

The built page is 13 files and 83 KB. Starlette's `StaticFiles` serves it, and the same
process already has to be running for the API. A reverse proxy would be a second
component to install, confine under ADR 0001 D10, update and keep in
`home-monitoring.target` — in exchange for nothing, since TLS terminates in `tailscaled`
under D6. Neither nginx nor Caddy is installed today and neither becomes necessary.

### D9 — The Pi can build a frontend, and still will not

#8 expected to confirm that CI must build and the Pi must only serve. The measurement
says the opposite, so it is recorded rather than quietly inherited. Node 22.21.1 arm64,
unpacked into a scratch directory on the Pi:

| Step | Wall | Peak RSS |
|---|---:|---:|
| `npm ci` (1741 files, 71 MB `node_modules`) | 16.7 s | 177 MB |
| `vite build` (SvelteKit SPA, 304 KB out) | 4.5 s | 546 MB |
| `svelte-check`, TypeScript `strict` | 3.5 s | 546 MB |

**The Pi builds a SvelteKit app in 25 seconds** and type-checks it clean. Capability is
not the constraint.

The decision stands anyway, for a reason that is about the update path rather than the
hardware. ADR 0001 D1 makes `git pull` the whole update, and the install that follows it
adds no packages the lockfile does not name. A build step adds a 202 MB Node runtime and 71 MB
of `node_modules` to the device, and puts "the npm registry is reachable" on the critical
path of every release. With D1 there is no build to run, on the Pi or in CI, and nothing
generated is committed.

### D10 — The UI degrades when the bus refuses it; the notifier still exits

Added on 2026-10-07 under issue 206, after a broker account with an empty password
restarted `platform-ui` six times.

**`platform-ui` serves the page without the bus.** A bus it cannot reach is something to
display rather than something to die of: the dashboard carries a notice naming what the
broker said and marks the states below it as stale, the reconnect loop keeps running, and
the notice clears and the UI announces itself the moment the broker accepts it.

What decides it is **what the page can still do**. The log view reads the journal
directly — D3 projects records on the Pi, and none of that path touches the broker — so a
bus-less UI still shows every unit's log, which is the one view that explains where the
bus went. Exiting removes it exactly when it is wanted. `Restart=on-failure` then turns a
wrong credential into a unit that flaps and reads `active` between attempts, and a
credential is not a fault a restart repairs, so the loop does not terminate either.

**`platform-notifier` keeps exiting**, and the asymmetry is the point rather than an
inconsistency: the notifier's only input is the bus, so there is nothing to degrade to and
no page on which to say so. It fails, and the journal carries the reason.

Rejected: **failing loudly in both**, which is what this replaces. It is honest and it is
one rule, and it took the log view away during the only bus outage this platform has had.
Rejected too: **serving a page that does not say the bus is down** — states that are stale
but look live are worse than no dashboard at all.

Reopened if the UI gains an action that writes to the bus. A read view can be honest about
being stale; a control that silently does nothing cannot, and the answer then is to
disable the controls rather than to exit. → D7, which keeps the UI read-only until #7
decides on start and stop.

## Consequences

**Architecture rule 4 becomes untrue when the UI lands, and not before.** The wording it
should take is "no inbound listener beyond the platform UI, which binds loopback and is
reached through a tunnel" — the point of the rule, that nothing on the LAN or the WAN can
reach this platform unasked, survives intact. The edit belongs with the code that makes
it true, so it is a follow-up and this ADR does not touch `AGENTS.md`. Leaving the rule as
it is today is correct today: nothing in this repository listens.

**Tailwind is out, and that is the cost of D1.** Tailwind needs its own build, which is
the build step D1 declined. Pico is classless, so the markup stays plain and the styling
is a stylesheet rather than a vocabulary — good for a console, and worse the day someone
wants a distinctive design. `simple.css` (2428 B brotli) is the smaller option if Pico
proves heavy; `missing.css` (6996 B) is between them.

**The log view is a design with rules, not a component.** Cap at 2000 rendered rows,
project on the server, page older history by cursor, resume by `Last-Event-ID`. Those four
belong in the implementation issue explicitly, because each one is invisible until the
day it is missing and the phone locks up.

**Cockpit is left as it is, and is now recorded.** It is answered as an alternative
below, but its existence on `*:9090` is a LAN-exposed privileged console that predates
every rule in this repository and contradicts the spirit of rule 4 more than anything
this ADR adds. Deciding its fate is a follow-up, not a thing to settle inside a frontend
ADR.

**#7 and this ADR meet at the log view.** #7 owns the registry and the aggregation; this
owns the transport and the screen. The status feed already exists — `ALL_SERVICE_STATUS`
is a retained wildcard subscription — so the UI subscribes to the bus and does not invent
a second source.

**#18 is unblocked.** The Pi configuration and sleep/wake panel was waiting on this.

**Measurement residue.** The spike wrote ~20 000 synthetic records under the `spike8`
identifier into the Pi's journal, taking it from 8 MB to 21 MB. They rotate out on their
own. Everything else — the scratch directory, the Node runtime, the spike server — was
removed, and the Pi's listening sockets are back to what they were.

## Alternatives considered

**Cockpit, already installed and running.** It does service start/stop, a journal viewer
and storage, today, for free, with PAM authentication. It is genuinely the cheapest path
to most of #7. Rejected as the platform UI because it is a host administration console,
not this platform's: it knows about units, not about agents, briefings or budgets, and
the screens that matter here are the ones it cannot grow. A Cockpit module would be a second language (JavaScript against its API) and a
second UI toolkit, which is the cost D1 declined for a worse fit.

**Revisit if** the platform UI never gets past showing unit status, in which case it is
not worth building at all.

**SvelteKit with `adapter-static`, built in CI.** The measured runner-up and the stack
this ADR would name if the one-language rule went away: 29 615 B brotli, `svelte-check`
clean under `strict`, and a virtualized list that is 5× cheaper than the cap D2 settles
for. Rejected because every one of those advantages is below the threshold where anything
notices, and the price is a second language, a build step, a lockfile and a generated
artifact in a repository whose update mechanism is `git pull`.

**Revisit if** a screen appears with genuine client-side state — a config form that
validates as you type, a chart with client-side zoom over a large series — where HTMX's
swap model stops fitting and Alpine is no longer enough. That is a real possibility, not a
formality, and this ADR expects it to be the thing that reopens the question.

**SvelteKit or Next.js with SSR, via `adapter-node`.** Rejected outright rather than
measured: it puts a Node runtime on the Pi permanently, as a service, in
`home-monitoring.target`, under ADR 0001 D10's confinement, updated by a mechanism that
does not install packages. Two languages and two runtimes for one page.

**Astro with islands.** A real middle path — mostly static HTML, JavaScript only where
asked. It still has a build step and still ships components in a second language, so it
pays D1's price to land between two options that already work.

**WebSockets for the log stream.** Rejected under D4. Bidirectional transport for a
one-directional feed, and the resume semantics SSE gets from journald cursors for free
would have to be built.

**Virtualizing the log list in HTMX.** Possible, and unnecessary at the measured rates —
D2's cap is flat at 32 ms per batch under 4× throttling, where the Pi can produce at most
2000 records/s. **Revisit if** a screen needs to scroll the whole history rather than a
window, which is when the 2000-row cap becomes the thing the user notices.

**LAN binding with a password.** The obvious thing, and the one that puts a privileged
console on the LAN with a credential this repository would then own, store and rotate.
Rejected under D6 and D7: the tunnel provides both the reachability and the identity, and
neither has to be built here.

**Exposing it to the internet with TLS.** No. The Pi sends mail as the account owner.
