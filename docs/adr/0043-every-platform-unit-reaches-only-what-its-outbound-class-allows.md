# 43. Every platform unit reaches only what its outbound class allows

- **Status:** Proposed
- **Date:** 2026-12-23
- **Issue:** #868

In the context of ten platform units on the Pi with no limit on what they may reach,
facing services that need names such as `api.telegram.org` while every mechanism on the
host matches addresses, we decided for one outbound class per unit, held in the registry
and enforced by systemd's `PrivateNetwork=`, `RestrictAddressFamilies=` and
`IPAddressDeny=` with `IPAddressAllow=` in each unit file, naming a destination by the
address ranges its provider publishes, and against an nftables `output` chain, a forward
proxy with a domain allowlist, nftables sets filled from DNS answers, and confining the
host's own services, to achieve a unit whose compromise reaches nothing beyond what its
job needs, accepting that a blocked connection hangs until its timeout and looks to the
unit like an outage.

## Context

- **Nothing limits outbound traffic today.** `deploy/nftables/nftables.conf` has an
  `input` chain only, and no file under `deploy/systemd/` sets `PrivateNetwork=`,
  `RestrictAddressFamilies=` or `IPAddressDeny=`. Read at `1522db5`.
- **The broker already runs the loopback class on this Pi.**
  `deploy/mosquitto/hardening.conf` sets `IPAddressDeny=any` with
  `IPAddressAllow=localhost`, and `systemctl show` on the Pi reads
  `IPAddressDeny=0.0.0.0/0 ::/0`, `IPAddressAllow=127.0.0.0/8 ::1/128`.
- **The Pi runs systemd 257.13 on Debian 13 with `+BPF_FRAMEWORK`**, kernel
  `6.18.50+rpt-rpi-2712`, read with `systemctl --version` on 2026-12-23.
- **The Pi resolves every name through tailscaled.** `/etc/resolv.conf` names
  `100.100.100.100` and `fd7a:115c:a1e0::53`, and `systemd-resolved` and `dnsmasq` are
  inactive. A unit that needs a name must reach one of those two addresses.
- **Ten minutes of `ss -tunae` at one-second intervals, on the evening of 2026-12-23,
  attribute every connection to a unit by its cgroup:**

  | Unit | Peers seen |
  |---|---|
  | `briefing-agent` | `[2001:67c:4e8:f004::9]:443` (Telegram) |
  | `platform-notifier` | `[2001:67c:4e8:f004::9]:443`, `[::1]:1883` |
  | `platform-ui`, `platform-sentinel`, `platform-metrics` | `[::1]:1883` |
  | `pi-sleep` | none |
  | `tailscaled` | its control plane and two relays |

  The oneshots `pi-wifi`, `platform-updates` and the journal units did not run in the
  window, and DNS's short-lived UDP sockets are below the sampling rate.
- **The code agrees and adds three facts.** `platform-updates` publishes to the broker.
  `pi-sleep`, `pi-wifi`, `journal-archive` and `journal-snapshot` import no bus client and
  open no IP socket; they reach logind, NetworkManager and journald over D-Bus and
  `AF_UNIX`. `briefing-agent` has a broker adapter it does not yet wire, and imports no
  LLM adapter. Read at `1522db5`.
- **Every HTTP client in platform code is `httpx`**, whose default `trust_env=True`
  honours `HTTPS_PROXY`.
- **What a unit sees when it is blocked, measured** on the Pi on 2026-12-23 with a
  transient unit per setting, run as `platform-notifier` through `systemd-run`, with an
  8-second timeout:

  | Setting | TCP to a blocked address | A name | The broker on `[::1]` |
  |---|---|---|---|
  | `IPAddressDeny=any`, `IPAddressAllow=localhost` | `TimeoutError` after 8.0 s | `EAI_AGAIN` at once | connects |
  | `PrivateNetwork=yes` | `ENETUNREACH` at once | `EAI_AGAIN` at once | `ECONNREFUSED` |
  | `RestrictAddressFamilies=AF_UNIX` | `EAFNOSUPPORT` at once | `EAI_AGAIN` at once | `EAFNOSUPPORT` |

  `EAI_AGAIN` is glibc's "Temporary failure in name resolution", the same text a
  resolver outage gives.
- **The `named` class works as drafted**, measured the same way. With `IPAddressDeny=any`
  and `localhost`, the resolver and Telegram's `149.154.160.0/20`, `91.108.4.0/22` and
  `2001:67c:4e8::/48` allowed, `api.telegram.org` resolved, both its addresses and the
  broker connected at once, and an HTTPS request answered `302` in 0.2 s. Anthropic's
  `160.79.104.10`, not allowed, timed out after 8.0 s, and an HTTPS request to
  `api.anthropic.com` after 16.0 s.
- **systemd refuses `localhost` in a list.** `IPAddressAllow=localhost 100.100.100.100`
  failed with "Failed to parse IP address prefix: localhost"; `localhost` alone parsed.
- **Two providers publish fixed ranges, and Google does not.** Telegram lists nine IPv4
  and five IPv6 prefixes; both addresses the Pi uses fall in `149.154.160.0/20` and
  `2001:67c:4e8::/48`. Anthropic states that `api.anthropic.com` is reached on
  `160.79.104.0/23`, `153.61.224.0/22` and `2607:6bc0::/48`, which "don't change without
  notice". Google publishes `goog.json` minus `cloud.json`, 148 prefixes, and says they
  "change often". → *Sources*.
- **The host's own outbound traffic is not a platform unit's.** apt fetches as root and
  `_apt` from `deb.debian.org` (Fastly), `archive.raspberrypi.com` and
  `pkgs.tailscale.com` (CloudFront); `systemd-timesyncd` from `debian.pool.ntp.org`;
  `tailscaled` from its control plane and relays; `install.sh` from `nodejs.org` and
  `registry.npmjs.org` (Cloudflare) in the operator's own session (#856).
- **The sentinel alerts at journald priority 0 to 2 only** (ADR 0015). Every unit here
  logs a failed connection at `error`, priority 3.

## Decision

### D1 — Every platform unit has one outbound class, and the registry holds it

| Class | It may reach | Units today |
|---|---|---|
| `none` | no IP at all, only `AF_UNIX` | `pi-sleep`, `pi-wifi`, `journal-archive`, `journal-snapshot` |
| `loopback` | `localhost` only: the broker, and the UI's tunnel inbound | `platform-ui`, `platform-sentinel`, `platform-metrics`, `platform-updates` |
| `named` | `localhost`, the resolver, and the published ranges of named services | `platform-notifier`: Telegram. `briefing-agent`: Telegram |
| `open` | `localhost`, the resolver, and the public internet; no private or tailnet range | `climbing-comps` (#560), under ADR 0028 |

`none` and `loopback` are the operator's "no internet"; `none` is the stronger form, for a
unit that needs not even the broker. Each `Unit` in `home_platform.registry` names its
class, and for `named` its services, so a new unit cannot be added without deciding it. A
test holds each unit file to its class, as `tests/test_unit_users.py` does for users.

### D2 — systemd enforces the class, in the unit file `install.sh` installs

- `none`: `PrivateNetwork=yes` and `RestrictAddressFamilies=AF_UNIX`.
- `loopback`: `IPAddressDeny=any`, `IPAddressAllow=localhost`, and
  `RestrictAddressFamilies=AF_UNIX AF_INET AF_INET6`.
- `named`: `loopback`, plus an `IPAddressAllow=` line for the resolver and one per
  service.
- `open`: `IPAddressDeny=` for link-local, multicast, RFC 1918, `100.64.0.0/10` and
  `fc00::/7`, with `IPAddressAllow=` for `localhost` and the resolver.

`localhost` stands on an `IPAddressAllow=` line of its own. The directives live in the
tracked unit, so the Pi stays derivable from `production` with no hand step, and they
reach the root oneshots that a per-user rule would not. They are what the broker already
runs on this Pi. Whether a `named` unit's resolver lookups need `AF_NETLINK` is measured
when it is set.

### D3 — A named service is the address ranges its provider publishes

A `named` service enters `IPAddressAllow=` as the provider's published prefixes, copied
into the unit with the URL and the date read. Only a provider that publishes fixed ranges
qualifies: Telegram and Anthropic today. A unit that needs a service with no published
fixed range — Google's APIs, Microsoft Graph, Open-Meteo — is `open` until a domain
allowlist is decided, which is this ADR's first reopening condition. Addresses resolved by
hand are never pinned, since a CDN moves them without notice.

### D4 — A weekly check finds a moved range, and a block stays the unit's own error

A scheduled workflow fetches each pinned source and fails when it differs from the unit
file, so a provider's move is found before a unit is cut off. On the Pi a block shows only
in the blocked unit's journal at `error`: a `TimeoutError` or `ConnectError` after the
client's timeout for `IPAddressDeny=`, or `ENETUNREACH` and `EAFNOSUPPORT` at once for
`none`. The sentinel does not alert on it, and its threshold stays ADR 0015's. To tell a
block from an outage, compare the address the unit names with `systemctl show <unit> -p
IPAddressAllow`.

### D5 — The host's own services stay unconfined

apt and `unattended-upgrades`, `tailscaled`, `systemd-timesyncd`, NetworkManager's DHCP
and `install.sh` keep open outbound. Their destinations are CDNs and relays with no
published fixed range, and confining them risks the update path (ADR 0012, D2) and the way
in (ADR 0004, D9) for a gain the image's own packages do not need. `install.sh` runs in
the operator's attended session, not as a unit.

## Rejected alternatives

| Option | Why not | Reopens if |
|---|---|---|
| Amend ADR 0012 | D9 decides inbound and is not outdated; outbound is a question of its own | never |
| An nftables `output` chain matching `meta skuid` | A hand-installed `/etc` file, so each class change is an attended step with a revert timer; matches addresses just as systemd does; cannot tell the root oneshots apart. Its one gain is a `log` line and an immediate `reject` | a block is mistaken for an outage, or the silent timeout costs a debugging session |
| The same chain matching `socket cgroupv2` | as above, and the cgroup is resolved to an id when the ruleset loads, while systemd recreates a unit's cgroup on every start | never, while units restart |
| A forward proxy with a domain allowlist, units given `HTTPS_PROXY` | a new daemon and a second listener, which `CLAUDE.md` rule 4 allows only the UI, for a need no unit has today: every named destination publishes its ranges. An allowed domain still carries an attacker's account | a unit holding mail tokens needs a service with no published range: the agent's first Gmail, Graph or Gemini adapter |
| nftables sets filled from DNS answers | needs a local resolver in front of tailscaled's, and the set races the answer | as the proxy |
| `IPAddressAllow=` with addresses resolved today | a CDN moves them without notice, and the unit then times out | never |
| A custom BPF program through `IPEgressFilterPath=` | a program to build, pin and maintain, for logging the chain would give more cheaply | as the nftables chain |
| Confining the host's own services | D5 | one is found reaching a destination its package does not explain |

## Consequences

- **Good:** eight of ten units reach no internet; a compromised UI, sentinel or metrics
  unit cannot send anything off the host.
- **Good:** the two units holding the bot token reach Telegram's ranges and nothing else.
- **Good:** the class is a registry field with a test, so a new unit decides it at once.
- **Bad:** a block hangs to the client's timeout and logs like an outage; only D4's
  workflow and the unit's own error tell them apart.
- **Bad:** pinned ranges are copied data; a provider's change fails a workflow and needs a
  promotion.
- **Bad:** `named` stops at addresses. A unit allowed Telegram can still reach an
  attacker's bot on the same address.
- **Bad:** the agent becomes `open` the day it needs Google or Microsoft, unless the proxy
  is decided first.

## Confirmation

- D1: a test holds each unit file to its `registry` class.
- D2: the same test, and `systemctl show -p IPAddressDeny -p IPAddressAllow -p
  RestrictAddressFamilies -p PrivateNetwork` on the Pi after the promotion.
- D3: each pinned line carries its source URL and date, checked by the D4 workflow.
- D4: the scheduled workflow; `docs/SECURITY.md`, *Network posture*.
- D5: `docs/SECURITY.md`, *Network posture*.

## Follow-ups

1. The outbound class in `home_platform.registry`, and a test holding each unit file to it
   (D1, D2).
2. The `none` class on `pi-sleep`, `pi-wifi`, `journal-archive` and `journal-snapshot`,
   each shown working on the Pi (D2).
3. The `loopback` class on `platform-ui`, `platform-sentinel`, `platform-metrics` and
   `platform-updates`, each shown working on the Pi, with the UI reached through
   `tailscale serve` (D2).
4. The `named` class on `platform-notifier` and `briefing-agent`, with Telegram's ranges
   and the resolver, and `docs/SECURITY.md` updated (D2, D3).
5. A weekly workflow comparing each pinned range with its source (D4).

`climbing-comps` takes `open` in its own deploy, #560, under ADR 0028.

## Sources

Read on 2026-12-23.

- Telegram, [cidr.txt](https://core.telegram.org/resources/cidr.txt), 2026-12-23.
- Anthropic, [IP addresses](https://platform.claude.com/docs/en/api/ip-addresses),
  2026-12-23.
- Google, [goog.json](https://www.gstatic.com/ipranges/goog.json), created
  2026-12-23T12:04:37, and [Obtain Google IP address
  ranges](https://support.google.com/a/answer/10026322), updated 2026-12-17.
- systemd 257,
  [systemd.resource-control(5)](https://www.freedesktop.org/software/systemd/man/257/systemd.resource-control.html),
  `IPAddressAllow=` and `IPEgressFilterPath=`.
