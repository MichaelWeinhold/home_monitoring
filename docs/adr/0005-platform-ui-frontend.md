# 5. The platform UI binds loopback behind a tunnel, streams a capped log over SSE and serves its own assets

- **Status:** Accepted
- **Date:** 2026-12-23
- **Issue:** #8
- **Supersedes:** nothing. Decides what ADR 0001 D9 assumed a UI for, and is the
  first thing on this platform to open a listening socket.

## Context

The platform UI fronts services, agents and correlated logs. It has to look modern, run
on a Raspberry Pi 5, and stream a live log across the server dying underneath it — a
deploy stops `home-monitoring.target`, so the page has to survive losing the process that
served it and pick the stream up where it broke.

#8 asked for a stack chosen from measurements, not from benchmarks, and named the
question that inverts every answer: **where does the UI render?** It also carried an
expectation worth stating before it is contradicted — that the log view would be the
screen a framework falls over on.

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

Two of those matter here. The broker is bound to loopback, not the LAN — that is #57,
not this ADR. **Cockpit 356 is installed, enabled, and listening on every interface**,
with `cockpit-system`, `-storaged`, `-networkmanager` and `-packagekit`. A privileged
web console on the LAN already exists on this device, and nothing in this repository
records it. That is the strongest "build nothing" alternative and it is answered below.

## Decision

**Decision numbers are not reused**, so a gap in the sequence below is deliberate:
`README.md` and `docs/MANUAL_STEPS.md` cite these by number. The pages' stack and where
they are built are ADR 41's.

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

Architecture rule 4 allows one network listener, the platform UI's, and this decision
keeps it as small as it can be:

**The UI binds loopback. Never `0.0.0.0`, never the LAN address.** No port forward, no
TLS to configure, nothing on the LAN to find.

Reachability is `tailscale serve`, which terminates TLS inside `tailscaled`, proxies to
the loopback port, and dials out to the tailnet rather than accepting anything inbound on
the LAN or the WAN. A phone reaches the UI from anywhere without the Pi being exposed
anywhere. Tailscale is installed on the Pi, node `rasperypi5`, and serves the UI on the
tailnet only (`docs/manual-steps/platform-ui.md`). **An SSH local forward reaches the UI
with nothing installed at all** — `ssh -L 8080:127.0.0.1:8080 rp5` — read-only, since it
carries no `Tailscale-User-Login`. That is how the spike in D4 was driven, from Chrome on
a laptop.

**Cockpit no longer listens on `:9090`.** The LAN-exposed console the Context records was
purged under #64, so the UI's loopback port behind the tunnel is the only web console on
the Pi (`docs/manual-steps/cockpit.md`).

### D7 — Privileged actions require the tunnel's identity; without it the UI is read-only

`tailscale serve` injects `Tailscale-User-Login` on the proxied request, and **the header
is the identity**. The app takes exactly one value shaped like a login, and every
privileged action needs it: start, stop and restart of a registered unit, the power
schedule, and the notification rules. Without it those are refused and the read-only
views are served instead; a request another page sent is refused too (`Sec-Fetch-Site`).
There is no password, no session store and no login form in the application. Updating the
Pi stays a human's action over SSH under ADR 0004, and no platform process is given a path
to it.

The header is a usable identity on positive ground. The socket is loopback-only under D6,
so nothing off the device can present the header at all; the app reads it from the request
`tailscaled` handed it and trusts no `X-Forwarded-*` chain, because nothing else is ever
in front of it.

**The header is forgeable by anything that can open the loopback port, and the bound on
what a forgery buys is what makes it acceptable.** With SSH the forger is `michi`, who
is already root-equivalent through the sudo allowlist (ADR 0018), and D6's `ssh -L`
forward is the same principal. Without SSH it is a local account, `briefing` the
realistic one, and a forgery buys exactly the set the UI may do. That set is argued where
each grant joined it: a future, bounded power schedule in ADR 0008 D5, a recoverable
start, stop or restart in ADR 0010 D6, and the notification rules in `docs/SECURITY.md`.

**The check D7 does not have** is one that tells the tunnel apart from a local caller, and
it is not needed while that bound holds. **Reopen D7 if** the UI gains a privileged action
whose forgery no decision bounds, or if an account appears on the Pi that is neither a
platform unit, a distribution daemon nor `michi`. Either makes the bound the thing being
relied on, and identifying the peer of a loopback connection is a design change with its
own ADR rather than a clause in this one.

### D8 — The Python app serves its own assets; no nginx and no Caddy

ADR 41's build is 33 files and 1.1 MB, and a first load ships 165–183 KB brotli.
Starlette's `StaticFiles` serves it, and the same process already has to be running for
the API. A reverse proxy would be a second component to install, confine under ADR 0001
D10, update and keep in `home-monitoring.target` — in exchange for nothing, since TLS
terminates in `tailscaled` under D6. Neither nginx nor Caddy is installed today and
neither becomes necessary.

### D10 — The UI degrades when the bus refuses it; the notifier still exits

#206 found a broker account with an empty password restarting `platform-ui` six times.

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

**A control acts without the bus, and only its announcement is lost.** The unit control
publishes its outcome as a `Notification` (`src/home_platform/ui/control.py`), the action
writing to the bus that this decision named as its reopen condition. The action runs
through systemd and is recorded in the audit before and after, neither of which touches
the broker; a refused publish is logged as `the action was not announced`, and the audit
row stands either way. **Reopen D10 if** a control's effect, not only
its announcement, ever travels over the bus, since a control that silently does nothing
cannot be honest the way a stale read view can.

**`platform-notifier` keeps exiting**, and the asymmetry is the point rather than an
inconsistency: the notifier's only input is the bus, so there is nothing to degrade to and
no page on which to say so. It fails, and the journal carries the reason.

Rejected: **failing loudly in both**, which is what this replaces. It is honest and it is
one rule, and it took the log view away during the only bus outage this platform has had.
Rejected too: **serving a page that does not say the bus is down** — states that are stale
but look live are worse than no dashboard at all.

## Consequences

**The log view is a design with rules, not a component.** Cap at 2000 rendered rows,
project on the server, page older history by cursor, resume by `Last-Event-ID`. Those four
belong in the implementation issue explicitly, because each one is invisible until the
day it is missing and the phone locks up.

**Cockpit is recorded, and gone.** The Context found it on `*:9090`, a LAN-exposed
privileged console that predated every rule in this repository; #64 purged it, and D6
records that.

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
the screens that matter here are the ones it cannot grow. A Cockpit module would be a
second UI toolkit beside ADR 41's, for a worse fit.

**Revisit if** the platform UI never gets past showing unit status, in which case it is
not worth building at all.

**SvelteKit or Next.js with SSR, via `adapter-node`.** Rejected outright rather than
measured: it runs Node on the Pi as a second long-lived service in
`home-monitoring.target`, under ADR 0001 D10's confinement, to render pages ADR 41 builds
once at install. Two runtimes serving one page.

**WebSockets for the log stream.** Rejected under D4. Bidirectional transport for a
one-directional feed, and the resume semantics SSE gets from journald cursors for free
would have to be built.

**Virtualizing the log list.** Possible, and unnecessary at the measured rates — D2's cap
is flat at 32 ms per batch under 4× throttling, where the Pi can produce at most 2000
records/s. **Revisit if** a screen needs to scroll the whole history rather than a window,
which is when the 2000-row cap becomes the thing the user notices.

**LAN binding with a password.** The obvious thing, and the one that puts a privileged
console on the LAN with a credential this repository would then own, store and rotate.
Rejected under D6 and D7: the tunnel provides both the reachability and the identity, and
neither has to be built here.

**Exposing it to the internet with TLS.** No. The Pi sends mail as the account owner.
