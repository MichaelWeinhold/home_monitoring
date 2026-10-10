# 12. The Pi's security posture — the image is the risk, not the two protocols

- **Status:** Accepted
- **Date:** 2026-10-09
- **Issue:** #195
- **Supersedes:** nothing. It answers the question ADR 0004 D10 declined — "This ADR does
  not characterise the Pi's exposure … the inbound surface of the host is a different
  question with a bigger answer" — and leaves every decision in ADR 0002, 0004, 0005 and
  0008 standing.
- **Amended:** 2026-10-09 under #282, when D3 was applied. **D3's verdict holds and its
  premise did not.** `rpcbind`'s one reverse dependency is `nfs-common`, as measured — but
  `nfs-common` is itself in the `Depends:` of the desktop metapackage `rpd-common`, which
  nobody read. So removing it purged four desktop packages and left `rpcbind` orphaned
  rather than removed, and D3 became a question about the desktop, which D4 had left to the
  operator. The operator answered that nobody uses a screen; port 111 is gone. The two UDP
  ports *Not measured at all* names were `avahi-daemon`'s, read from `/proc/net/udp` without
  `sudo`.
- **Amended:** 2026-10-09 under #286, when D5 was applied. **D5's verdict holds, and "the
  only item here that is a live secret" was one secret short.** The backup also held a Buf
  Schema Registry token of the retired stack. The bot token was confirmed dead with `getMe`
  answering `401` after the operator deleted the bot, rather than by reissuing it.
- **Amended:** 2026-10-09 under #285, when D4 group two was applied. **The decision holds,
  and its boot-time argument did not.** The desktop is not on the wake boot's critical
  path, which waits on Wi-Fi, and the baseline boot had the agent running, not stopped.
  The host now boots `multi-user.target`, with the desktop left installed.
- **Amended:** 2026-10-09 under #281, while D2 was being prepared. **The verdict holds, and
  its examples were mostly not security updates.** Of the five packages named, only
  `xz-utils` has a `stable-security` candidate. A security-only timer leaves the point
  release and Raspberry Pi's `+rpt` archive (117 pending) to an attended `apt upgrade`.
- **Amended:** 2026-10-09 under #287, while D9 was being prepared. **The decision holds,
  and Debian's defaults would have broken its condition 2.** The stock `nftables.conf` and
  the unit's stop command both flush the whole ruleset, Tailscale's chains included, so the
  ruleset is a table of its own and is never flushed. Applied on 2026-10-10.

## Context

#195 asked for an audit of "my current settup with mqtt and the ssh connection of the
raspery", and for the improvements "which are worth doing" in a home setup. The readings
below were taken on 2026-10-09 between 20:25 and 20:40 CEST from one laptop on the home
network, through ADR 0004 D2's observe set, with `scripts/pi_preflight.py` **7/7**
immediately beforehand. Nothing was changed. One command came from the Ask set on an
explicit yes — `apt list --upgradable` — and is recorded in `docs/MANUAL_STEPS.md`,
*The 2026-10-09 audit readings*.

⚠️ **The baseline was a stopped one, not a clean one, and the distinction matters for
anything read off it later.** The preflight's check 7 reported `restarts=0` on all six
units it names, which reads as six healthy units and was not: `briefing-agent.service` was
`enabled inactive/dead` at 20:25. A concurrent session working #209 reports it was stopped
from the UI's unit control at 20:20:13, audited as `{"login": "MichaelWeinhold@github",
"unit": "briefing-agent.service", "verb": "stop", "result": "done"}` — which is a peer's
account, one hop from the thing itself (ADR 0006 D10), and is consistent with what the
preflight printed here. Either way the agent being down is deliberate and is nobody's
fault; what it means for this ADR is that **no reading below rests on the briefing agent
running**, and none does — every finding is about the host, the broker or `sshd`.

**The two surfaces #195 names turn out to be the two healthiest things on the host.** That
is the finding that reorganises this ADR. `sshd` offers `publickey` and nothing else, for
`michi` and for `root` alike; the broker refuses anonymous clients and accepts `platform`;
1883 is on loopback and nowhere else. Both were hardened deliberately, under #59 and #205,
and both still hold.

What the same `ss` output shows beside them is a stock Raspberry Pi OS desktop image. The
listening set on 2026-10-09, read with plain `ss -tulnH` (no `sudo`, so no process names):

| Socket | What it is | Reachable from |
|---|---|---|
| `0.0.0.0:22`, `[::]:22` | `sshd` | the LAN and the tailnet |
| `0.0.0.0:111`, `[::]:111`, `0.0.0.0:111/udp`, `*:111/udp` | `rpcbind` | **the LAN** |
| `0.0.0.0:5353/udp`, `*:5353/udp` | `avahi-daemon` | **the LAN** |
| `127.0.0.1:1883`, `[::1]:1883` | `mosquitto` | loopback only |
| `127.0.0.1:8080` | `platform-ui` | loopback only |
| `127.0.0.1:631`, `[::1]:631` | `cups` | loopback only |
| `100.69.36.62:443`, `[fd7a:…]:443` | `tailscale serve` → 8080 | the tailnet only |
| `0.0.0.0:41641/udp`, `*:41641/udp` | `tailscaled` | the LAN and the WAN |
| `0.0.0.0:43599/udp`, `*:38369/udp` | **not identified** | the LAN |
| `[fe80::…]:546/udp` | DHCPv6 client | link-local |

`systemctl list-units --state=running` names what is behind that image, and it is the
substance of this ADR: `lightdm`, `cups`, `cups-browsed`, `bluetooth`, `ModemManager`,
`avahi-daemon`, `rpcbind`, `nfs-blkmap`, `udisks2`, `accounts-daemon`, `wpa_supplicant`.
`systemctl get-default` is `graphical.target`. Debian 13 (trixie), one SD card at 22% of
58 GB.

**And one reading dwarfs every other finding here.** `apt list --upgradable` on 2026-10-09
reports **494 upgradable packages, 143 of them from a `*-security` suite** — `xz-utils`,
`wpasupplicant`, `xserver-xorg-core`, `xsltproc`, `zip` among them. `unattended-upgrades`
is **not installed**: `dpkg-query` finds no such package, and `/etc/apt/apt.conf.d/` holds
`01autoremove`, `20listchanges`, `20packagekit` and `70debconf` — no `20auto-upgrades`, no
`50unattended-upgrades`. `apt-daily.timer` and `apt-daily-upgrade.timer` are both
`enabled`, which is the trap: they run, and without the package they install nothing. The
retained apt history agrees — `/var/log/apt/history.log` is **0 bytes** since 2026-10-07,
`history.log.1.gz` is dated 2026-10-06 (the Cockpit purge, #64) and `history.log.2.gz`
2026-03-15.

So the honest shape of the answer to #195 is: the protocols you asked about are fine, and
the machine underneath them has not been patched in a way anybody can point to. The audit
therefore reports on the host, not on MQTT and SSH, and says so in D1.

### What was measured, and what rests on an earlier reading

Separated deliberately, because ADR 0004 D10's second signal is that a fact about the Pi
was verified rather than remembered.

**Measured on 2026-10-09:** the listener table above; `rpcbind.socket` and
`rpcbind.service` `enabled`/`active`, with `apt-cache rdepends --installed rpcbind`
naming `nfs-common` as its **only** reverse dependency and `findmnt -t nfs,nfs4` printing
nothing; `nfs-common` installed and `nfs-kernel-server` not; `cups`, `cups-browsed`,
`bluetooth` (adapter `hci0` present), `ModemManager` (no `ttyUSB*` at all) and
`avahi-daemon` all `enabled` and `active`; `ufw` **not installed**, `nftables` installed
with `nftables.service` **`disabled`/`inactive`** and `/etc/nftables.conf` present,
`fail2ban` not installed; `/etc/mosquitto/conf.d/` holding only `auth.conf`
(`allow_anonymous false`, `password_file /etc/mosquitto/passwd`) and the packaged `README`,
with `/etc/mosquitto/acl` **absent** and `passwd` at `root:mosquitto 0640`;
`check-broker` printing `as platform accepted`, `anonymous refused — [code:135] Not
authorized`, `verdict it enforces credentials, and this account is accepted`, exit `0`,
with the credential line `platform, with a password of 8 characters`;
`/etc/ssh/sshd_config.d/10-hardening.conf` present at 77 bytes;
`~/rasperypi-backup-20260930/` still present, mode `700`, four files at mode `600`
including `env` at 632 bytes; `tailscale status` listing three nodes, **all**
`MichaelWeinhold@`, with `tailscale status --json` reporting no `Tags` and no `ShareeNode`
on any of them, peer keys expiring 2027-04-04 and `Self.KeyExpiry` **`None`**;
`tailscale serve status` publishing `https://rasperypi5.taila0f772.ts.net` → `127.0.0.1:8080`
and nothing else.

**Measured from the laptop on 2026-10-09**, which is what makes the SSH verdict an
observation of the server rather than of a file:

```
ssh -o BatchMode=yes -o PreferredAuthentications=password      -o PubkeyAuthentication=no rp5 true
ssh -o BatchMode=yes -o PreferredAuthentications=keyboard-interactive -o PubkeyAuthentication=no rp5 true
ssh -o BatchMode=yes root@rasperypi5.local true
# all three: Permission denied (publickey).  exit 255
```

**Not re-measured, and resting on #59's reading of 2026-10-06:** `PermitRootLogin no` as
`sshd` parsed it. `sshd -T` needs root, `sudo` on this Pi is an allowlist that does not
contain it, and a non-interactive `ssh` has no terminal for the password — so this session
could not ask. The probe above shows `publickey` is the only method offered **to `root` as
well**, which is weaker evidence than `sshd -T` for the specific setting and is what there
is.

**Not measured at all:** the owners of `0.0.0.0:43599/udp` and `*:38369/udp`. Naming them
needs `sudo ss -tulnp`, which asks for a password this session cannot supply. They are
most likely `rpcbind`'s secondary bind and `avahi`'s, and that is a guess, which is why it
is in this paragraph and not in the table. D3 and D4 remove both candidates, so the
question answers itself if they are gone afterwards — and that is the check, not the
assumption.

> **Amended 2026-10-09 under #282.** The guess was half wrong. Both sockets survived D3 and
> D4 group one, and `/proc/net/udp`, which needs no root, shows them owned by uid `101`,
> `avahi`, with inodes consecutive with avahi's own `5353` sockets. They are expected, and
> they stay with `avahi-daemon`. → `docs/MANUAL_STEPS.md`, *The 2026-10-09 audit readings*.

## Decision

### D1 — The audit reports on the host, because that is where the risk is

#195 scoped the question to MQTT and SSH. The readings say those two are the parts that
were done properly, and that the exposure lives in what the Raspberry Pi OS image left
running. **Answering only the question asked would have produced a reassuring and useless
ADR**, so the scope is widened to the host's inbound surface and its patch state, and the
widening is recorded here rather than done quietly.

The ranking that follows from the readings, highest first: **unapplied security updates**
(D2), **`rpcbind` on the LAN** (D3), **the inherited desktop and peripheral stack** (D4),
**a nine-day-old credential directory** (D5). MQTT and SSH appear at D6 and D7 with a
verdict of *accept* and no work attached.

**This is not a finding that anything was done wrong.** Every item below predates the
repository's rules or sits outside what any of them governs: nothing in `AGENTS.md` or the
ADRs has ever claimed the host image was audited, and ADR 0004 D10 said in as many words
that it was not.

### D2 — `unattended-upgrades` goes on, and this is the one item that is urgent

**Verdict: fix. First, and before any other item here.**

494 upgradable packages and 143 from a security suite is not a hardening opportunity, it is
the host's actual security state. Every other decision in this ADR is worth less than this
one: a default-deny firewall in front of an unpatched `sshd` guards port 22 with a version
of `sshd` that has known fixes available.

The fix is the Debian default and not an invention: install `unattended-upgrades`, and
write `/etc/apt/apt.conf.d/20auto-upgrades` so the two timers that are **already enabled**
have something to run. Confine it to the security suites to begin with, because 494
packages across a Raspberry Pi OS desktop stack is not a change anybody should take
unattended in one night — `rpt`-suffixed packages are Raspberry Pi's own and a blanket
upgrade of them has moved desktop components before.

Three conditions, each of which exists because of something already in this repository:

1. **The first catch-up upgrade is the operator's, attended, and not the timer's.** 494
   packages includes `xserver-xorg-core` and `wpasupplicant`; the second one can take the
   network away from a host whose fallback is the physical console.
2. **`mosquitto` keeps its existing guard.** `docs/MANUAL_STEPS.md` already requires
   reading `apt-cache policy mosquitto` before any upgrade that moves it, because
   `allow_anonymous false` and the `password_file` live in `conf.d` and a package upgrade
   that rewrites the main config is the way that silently stops being true.
   `Unattended-Upgrade::Package-Blacklist` is where that guard becomes a mechanism rather
   than a sentence, and `mosquitto` goes on it.
3. **Reboots stay manual.** `Unattended-Upgrade::Automatic-Reboot "false"`. ADR 0008 owns
   when this host powers down, and a package upgrade is not allowed to become a third
   thing that halts it.

> **Amended 2026-10-09 under #281.** "494 packages includes `xserver-xorg-core` and
> `wpasupplicant`" is true. Reading those two as security fixes was not: only 143 of the
> pending lines had a `stable-security` candidate, and `wpasupplicant`'s comes from
> `o=Raspberry Pi Foundation`. `openssh-server`, `libc6`, `sudo` and `systemd` came from the
> point release or from that archive too. So the timer confined to `Debian-Security` covers
> what D2 ranked, and nothing else. The rest stays an attended `apt upgrade`. Widening the
> origins would reopen the `+rpt` argument above, and nobody has decided that.
> Issue 298 is the research that decides it. It was applied on 2026-10-10 with one
> surprise: `apt upgrade`, unlike the `apt-get` simulation, installs new packages, so the
> catch-up brought in the 6.18.50 kernel. The operator then rebooted onto it while near
> the board.
> → docs/MANUAL_STEPS.md, *Security updates*.

> **Decided on 2026-10-10 under #298.** ADR 0013 D2 widens the policy by one Debian suite,
> `trixie-updates`, and rejects the Raspberry Pi archive — it publishes no
> security-labelled suite, so there is nothing to select short of the kernel and
> `wpasupplicant`. The remembering moves to a check instead. → ADR 0013.

**What would reopen it:** nothing. An unattended host that is never patched is the one
item in this ADR with no argument on the other side.

### D3 — `nfs-common` comes off, and `rpcbind` goes with it

**Verdict: fix.**

`0.0.0.0:111` on TCP **and** UDP, enabled and active, on a host that mounts no NFS and
serves none. `docs/MANUAL_STEPS.md` has carried it since 2026-09-30 as a thing "not …
mistaken for something that was examined". This is the examination.

What makes it a clean removal rather than a judgement is the dependency reading:
`apt-cache rdepends --installed rpcbind` names exactly one reverse dependency,
`nfs-common`; `findmnt -t nfs,nfs4` prints nothing; `nfs-kernel-server` is not installed.
So nothing on this host uses NFS, and `rpcbind` is listening because an NFS **client**
package is installed, not because anything asked for it. `nfs-blkmap.service` running is
the same package and goes the same way.

**Remove `nfs-common`, which takes `rpcbind` with it.** Not `systemctl mask rpcbind.socket`:
masking leaves two packages installed whose next upgrade re-enables the units, and the
state "installed but masked" is exactly the kind of fact that has to be remembered rather
than derived. Not a firewall rule in front of it either — D9 is about the ports that are
left after this one is gone, not an alternative to removing it.

⚠️ **By name, never a glob, and read `autoremove -s` before confirming it.** #64's Cockpit
removal is the precedent in this repository for both halves of that sentence, including the
`libwlroots-0.18` orphan a blanket `autoremove` would have taken.

**What would reopen it:** wanting an NFS mount on the Pi. `apt install nfs-common` puts it
back, and at that point port 111 is a thing with a reason, which is all this decision asks
for.

> **Amended 2026-10-09 under #282.** "Remove `nfs-common`, which takes `rpcbind` with it" was
> wrong on both halves. `apt-get -s remove --purge nfs-common` named five packages —
> `nfs-common`, `rpd-common`, `rpd-x-core`, `rpd-wayland-core`, `pcmanfm` — because
> `rpd-common` hard-depends on `nfs-common`, and it listed `rpcbind` only as no longer
> required. The reading above asked who depends on `rpcbind` and never asked who depends on
> `nfs-common`. That made the removal D4's group-two question in disguise: on a host that
> keeps its desktop, the only options are the mask this decision rejects or accepting 111
> behind D9's ruleset. The operator answered that nobody uses a screen on this Pi, so the
> metapackages came off with `nfs-common`, and `rpcbind` and `libnfsidmap1` were purged by
> name after reading `autoremove -s`. The desktop programs stay installed, and how the host
> boots is still #285's. The lesson for the next removal is to dry-run the package, not to
> reason from `rdepends` alone: one level of reverse dependencies is not the transaction.
> → `docs/MANUAL_STEPS.md`, *nfs-common and rpcbind*.

### D4 — The inherited desktop and peripheral stack is narrowed, in two groups

**Verdict: fix for the three with no hardware or no user; the desktop itself is the
operator's.**

The image boots `graphical.target` and runs a session manager, a print stack, a Bluetooth
stack and a modem manager on a host whose job is four systemd units. This is where "a home
setup, which are worth doing" has the most to give, and it splits cleanly by whether the
reading shows anything using the thing.

**Group one — nothing is using these, and they come off:**

| Unit | The reading that decides it |
|---|---|
| `ModemManager.service` | no `ttyUSB*` device exists on the host, so it manages nothing |
| `cups-browsed.service` | network printer discovery, and the component with the 2024 remote-code-execution chain; no UDP 631 was listening on 2026-10-09, so it is off its exposed path today and is one configuration change away from being on it |
| `bluetooth.service` | adapter `hci0` is present, so this one is a *use* question rather than a hardware one — and nothing in this repository has ever used Bluetooth |

**Group two — `cups` itself, `avahi-daemon`, and `lightdm` with `graphical.target`.** These
are **not** decided here, deliberately, and for the same reason ADR 0004 D8 refused to
decide `PermitRootLogin no` on its own: each is a question about how the household uses the
machine, not about this repository. `cups` on loopback prints nothing to the LAN but is a
print stack; `avahi` publishes `0.0.0.0:5353` and is **load-bearing** — `rasperypi5.local`
is mDNS, so the preflight's check 1 and every `ssh rp5` at home go through it, and removing
it would break the access this repository's own skill depends on; `lightdm` and
`graphical.target` are a desktop somebody may sit in front of, and this Pi has a power key
and `seat0`/`tty1` sessions in its history.

So group two gets a **recommendation and a question**, not a decision: `systemctl
set-default multi-user.target` is the single reversible change that takes the desktop out
of the boot path without uninstalling it, and it is worth doing **if** nobody uses a
screen on this Pi. **`avahi-daemon` stays** either way.

**There is a second argument for group two that is not a security one, and it is ADR
0008's.** On the wake boot the RTC alarm brought up at 20:47:14 on 2026-10-09,
`systemd-analyze` measured `1.904s` kernel plus **`15.692s` userspace**, with
`graphical.target` reached at **15.506s** of that userspace — so essentially all of
userspace is spent getting to the desktop. `ssh` answered 34 s after the alarm epoch, of
which about 14 s is firmware and bootloader before `/proc/uptime` counts at all. The
hand-run cycle of 2026-10-07 was `1.710s + 12.435s` with `ssh` at 29 s; kernel time is flat
between the two, so the whole difference is userspace. **ADR 0008's own metric is how long
the platform is absent after a wake**, which makes this the one number group two would
improve, and on a wake boot `graphical.target` is the least useful thing the host does.

Two honest qualifications on using those figures. They are a **peer's reading from #209,
one hop from the thing itself** (ADR 0006 D10, PR 279) and were not taken here. And that
boot had `briefing-agent.service` **stopped**, so the agent's readiness wait is not in the
15.692 s — it is `Type=notify` and reports ready only once Telegram answers, which on a bad
link is seconds. **So the after-number must be taken with the agent in the same state as the
before-number**, or the comparison flatters whichever run had it down.

**And the boot cause has to be held constant too, which is what makes the measurement cost
something.** The ~14 s of firmware above sits ahead of `/proc/uptime` and is specific to the
alarm path, so `systemd-analyze` cannot see it: a before taken on an RTC wake and an after
taken on a `reboot` would differ by a chunk of firmware time that neither figure reports.
Since ADR 0008's metric is the platform's absence after a *scheduled wake*, the honest
comparison is wake boot against wake boot, with the firmware interval measured as the alarm
epoch against `date` minus `/proc/uptime`. **So the after-number costs a sleep cycle, not a
reboot** — named here rather than discovered by the issue that has to take it. Measuring
that pair is the follow-up issue's job, and it is the evidence that would turn this
recommendation into a decision.

> **Amended 2026-10-09 under #285.** The second argument above does not survive the boot
> it was read from, and neither does the qualification about the agent. On that same
> 20:47:14 boot, `systemd-analyze critical-chain` puts `multi-user.target` and
> `graphical.target` in the **same instant**, both behind `home-monitoring.target` →
> `network-online.target` → `NetworkManager-wait-online.service` at +7.033 s, while
> `lightdm` was active nine seconds earlier. Userspace is spent waiting for Wi-Fi, not for
> the desktop, so `multi-user.target` predicts no saving on a wake, and the paid
> wake-boot pair was not taken. And `briefing-agent.service` was not stopped on that boot:
> it is `enabled`, so the 20:20 stop on the previous boot lasted only until the halt, and
> the agent started at 20:47:29. The decision stands on the security argument alone. The
> operator answered that nobody uses a screen, the host boots `multi-user.target`, and the
> desktop packages stay installed. What would reopen the timing question is the next
> boot's `systemd-analyze` reaching `multi-user.target` materially earlier than this one.
> → `docs/MANUAL_STEPS.md`, *The boot target*.

**And one cost of group two, stated rather than bounded away.** The physical console is the
recovery path for a failed wake — ADR 0008's third outcome ends at somebody walking to the
board — and a graphical login is friendlier than a bare tty for whoever is standing there.
The power button works either way, so this is a real cost and a small one; it belongs in the
question put to the operator, not in an argument against asking.

**What would reopen group one:** plugging in a USB modem, wanting network printer
discovery, or using a Bluetooth device on the Pi.

### D5 — The 2026-09-30 credential directory is emptied, and the token reissued

**Verdict: fix. Small, and the only item here that is a live secret.**

`~/rasperypi-backup-20260930/` is still present, mode `700`, with four files at mode `600`:
`env` (632 bytes), `deploy.env`, `radio-listener.env` and `radio-listener-q`. It is the
backup #52 took before deleting the retired stack, and the matching box in
`docs/MANUAL_STEPS.md` — "Reissue or confirm unused the Telegram token in that backup, then
delete the directory" — is the **only** unchecked box in that section, nine days later.

The contents were **not** read while taking these readings, and nothing in this ADR needs
them read: `AGENTS.md` already requires the platform notifier to use its own bot, so
nothing in there is reusable as-is and the only question is whether the old token is still
live. **Reissue it in BotFather rather than reading it to find out**, then `rm` the four
files and `rmdir` the directory — `rmdir` because it fails loudly if there is more in there
than this decision accounts for, which is #64's precedent again.

**What would reopen it:** nothing. A credential with no owner is not a thing to keep.

> **Amended 2026-10-09 under #286.** Applied, with two corrections to the reasoning above.
> "Reissue it rather than reading it" turned out to be one way to settle the question, not
> the only one. A script compared bot ids and printed only `same`/`different`, so the
> operator knew which bot to delete without anybody seeing a secret, and `getMe` answering
> `401` measured that the token was dead instead of assuming it. And the directory held a
> second credential, a `BSR_TOKEN` in `deploy.env`, which only reading key names could have
> found. It is not revoked, and that is the operator's call. → `docs/MANUAL_STEPS.md`,
> *Retired from the Pi*.

### D6 — The owed MQTT ACL is accepted, not fixed, and the password length is a listener precondition

**Verdict: accept, and ADR 0002 D8's ordering already handles it. One addition.**

This is the item the audit expected to be a finding and the readings say is not, so the
reasoning matters more than the verdict.

`/etc/mosquitto/acl` is **absent**, which #195 read as the single `platform` account being
unconfined. It is. But the ACL D8 specifies grants `platform` `readwrite` on `home/system/#`
**and** `home/notify/#` — and `home/notify/telegram`, the topic whose reachability is the
whole threat in D8, is *inside* `home/notify/#`. **So writing the ACL today would not
remove a single thing the `platform` account can currently do.** It confines sensor
accounts, there are no sensor accounts, and the topic they would be confined to does not
exist yet (issue 187). D8 said exactly this when it split on 2026-10-07; the readings
confirm it rather than overturn it.

The surface that does exist is local: any process that can read `.env` can publish to
`home/notify/telegram`. That is `briefing`, which **is** the agent, and `docs/SECURITY.md`
has already accepted that principal twice on the ground that a compromised `briefing` can
do worse by simply not doing its job. An ACL does not change it.

**The one addition this audit makes to D8's still-owed second half:** the credential is
`platform, with a password of 8 characters`. On loopback that is unreachable by anything
that is not already on the host. The moment the `listener` line lands it becomes a
LAN-guessable secret, so **a longer password is a precondition of opening the listener, in
the same sitting as the ACL and the `listener` line**, and it goes on that checklist in
`docs/MANUAL_STEPS.md` beside them.

**What would reopen the ACL as a fix in its own right:** the first sensor account, or any
second broker account — because from that point the ACL confines something that exists.

### D7 — SSH is accepted as it stands, with nothing to do

**Verdict: accept.**

Key-only, measured against the running server from the laptop on 2026-10-09 and not read
out of a file: `password`, `keyboard-interactive` and a `root` login are all refused with
`Permission denied (publickey)`. `10-hardening.conf` is in place. One key is authorised,
and it is this laptop's.

Three things are named rather than left implicit:

- **`PermitRootLogin no` rests on #59's `sshd -T` of 2026-10-06**, not on a reading taken
  here; `sudo sshd -T` is outside the allowlist and this session had no terminal for a
  password. The probe above is consistent with it and is not the same evidence.
- **Port 22 answers on the tailnet as well as the LAN**, because `sshd` binds `0.0.0.0`.
  ADR 0004 D9 decided that is the intended path and needed no listener of its own. It is
  not a second exposure; it is the same one.
- **`fail2ban` buys nothing here and is rejected** — with `publickey` as the only method
  offered there is no password to brute-force, and a log-watching daemon that bans IPs is
  one more thing that can lock the operator out of their own Pi.

**What would reopen it:** a second machine needing SSH access, which is the one condition
the #59 checklist could not close from the laptop and still cannot. Adding a key is not a
decision this ADR constrains; what it constrains is that `PasswordAuthentication` does not
come back to make it easier.

### D8 — The tailnet meets ADR 0004 D9's condition, and the Pi's disabled key expiry is accepted

**Verdict: accept, with one property recorded that nobody had written down.**

ADR 0004 D9 admitted SSH over the tailnet and named what would reopen it: "a tailnet that
stops being single-owner — a tagged node, a shared node, or an ACL admitting a device this
operator does not hold". Measured on 2026-10-09, for the first time: three nodes —
`rasperypi5`, `macbook-pro-von-michi`, `iphone-13-mini` — **all** owned by
`MichaelWeinhold@`, all with the same `UserID`, **no** `Tags` on any node and **no**
`ShareeNode`. The condition is not met. D9 holds, and this is the reading it was always
owed.

`tailscale serve` publishes one thing, `https://rasperypi5.taila0f772.ts.net` → `127.0.0.1:8080`,
which is what ADR 0005 D7 and `docs/SECURITY.md` describe. Never `funnel`.

**The property that is new:** `Self.KeyExpiry` is `None` — key expiry is **disabled** for
the Pi, while both peers expire on 2027-04-04. **Accepted, and re-enabling it is the wrong
fix.** A node key that expires on a headless host is a lockout: the tailnet path dies, and
with it the only way in from off the home network, at a moment nobody chose. The right
reading of this is that the tailnet is an authenticated path whose lifetime is managed in
the Tailscale admin console and not on the Pi, which is also why it is recorded here rather
than changed.

**What would reopen it:** the D9 conditions above, verbatim, plus a fourth — a second
person on the tailnet, which makes "all nodes are this operator's" stop being the sentence
that carries D1's control.

### D9 — A default-deny inbound ruleset goes on, last, and the argument is Cockpit

**Verdict: fix, ordered behind D2, D3 and D4.**

`ufw` is not installed, `nftables.service` is `disabled`/`inactive`, `/etc/nftables.conf`
exists unused, and nothing in any tracked file has ever decided for or against a firewall —
not even as a rejected alternative. So this is the item with no prior argument at all.

**The weak argument for it is defence in depth, and it is not the one that decides this.**
After D3 and D4 the LAN-listening set is `22` (key-only) and `5353` (mDNS, load-bearing).
A ruleset that permits exactly those two is guarding a hardened service and a service it
must not block, which is close to guarding nothing, at the price of a lockout failure mode
on a host whose fallback is walking to the physical console.

**The argument that decides it is this repository's own history.** `cockpit.socket` listened
on **every interface on 9090** — a privileged host console with a PAM login path — and
nobody knew until ADR 0004 D10 went looking on 2026-09-30. It had been there for as long as
the image had. The audit in this ADR found `rpcbind` the same way. Both are the same
failure: **a package decided this host's inbound surface, and the decision was invisible
until somebody read `ss` by hand.** A default-deny policy is the only mechanism here that
turns the next one of those from invisible into blocked, and ADR 0003 D5 is explicit about
preferring a mechanism to a rule that must be remembered.

So it goes on, with three conditions:

1. **Last.** After D2, D3 and D4, so the ruleset is written against the listener set that
   is meant to exist rather than the one being dismantled. Writing it first would encode
   `111` as permitted.
2. **`tailscale` is not firewalled by hand.** `tailscaled` manages its own `nftables`
   chains and the tailnet interface is how the host is reached from outside the LAN. The
   ruleset accepts the `tailscale0` interface wholesale and leaves Tailscale's chains
   alone.
3. **The sshd drop-in's lockout discipline, which is already written down.** Validate the
   ruleset, apply it with a session held open, log in from a **second** session before
   closing the first, and keep the physical console as the fallback. `docs/MANUAL_STEPS.md`,
   *SSH and sudo on the Pi*, step 3 is the model.

> **Amended 2026-10-09 under #287.** Condition 2 is harder than it reads. tailscaled writes
> its chains through `iptables-nft`, so they share the kernel ruleset with anything
> `nftables.service` loads. Debian's stock `/etc/nftables.conf` begins with `flush ruleset`,
> and the unit's `ExecStop=` is `nft flush ruleset`. Either one deletes Tailscale's chains,
> on load and again on every stop. So the ruleset is a table of its own, `inet home_filter`,
> which replaces itself on reload. A drop-in makes the stop command delete only that table.
> The accepted set also needs two inputs beyond `22` and `5353`: `41641/udp`, which is
> tailscaled's direct path, and DHCP replies. "Refused" in the issue's done criteria
> becomes a **timeout**. Port 111 answers `Connection refused` when nothing listens and
> nothing filters, and it times out once a drop policy filters it. That difference is what
> shows the policy at work. The procedure adds a ten-minute `systemd-run` timer that undoes
> the load unless it is cancelled, so a lockout that also loses the open terminal ends on
> its own. Applied on 2026-10-10 with no lockout, and proved across an attended reboot.
> The same session took two of D10's three missing readings. The two unnamed UDP ports
> are `avahi-daemon`'s, and the kernel held only `iptables-nft`'s tables before the load.
> → `docs/MANUAL_STEPS.md`, *The host firewall*.

**What would reopen it as a rejection:** a ruleset that has locked the operator out once.
A firewall that costs an evening of recovery on a home Pi has spent more than it saved, and
D3 and D4 — which remove the ports instead of filtering them — are where most of the actual
risk reduction in this ADR lives.

### D10 — What is honest about this, and what gets watched

**The audit is one afternoon of readings from one laptop.** 20:25 to 20:40 CEST on
2026-10-09, cut short by rp5's scheduled sleep for #209's wake test. Every reading above is
reproducible with the command beside it; none of it is a scan, and no exploit was attempted
against anything.

**Three readings this session could not take**, each because `sudo` on this Pi is an
allowlist and a non-interactive `ssh` has no terminal for a password:

| Not taken | Needs | Consequence |
|---|---|---|
| owners of `0.0.0.0:43599/udp`, `*:38369/udp` | `sudo ss -tulnp` | two LAN-facing UDP ports have no name in this ADR |
| `PermitRootLogin` as `sshd` parsed it | `sudo sshd -T` | D7's third sentence rests on #59 |
| the `nftables` ruleset in the kernel | `sudo nft list ruleset` | D9 reads the *unit* as inactive, which is strong but not the same statement |

**"143 security updates" is a grep, not an analysis.** It counts entries whose suite name
contains `security` in `apt list --upgradable`. It is not a CVE assessment, nothing was
checked for exploitability, and the number will be different tomorrow. What it supports is
D2's ranking; it does not support a claim about any specific vulnerability.

**The two signals worth watching**, both cheap and both falsifiable:

1. **The upgradable count, after D2 lands.** It should fall and stay low. A count that
   climbs back into the hundreds means the timers are running and installing nothing again,
   which is the exact state this host is in today with both timers `enabled`.
2. **`ss -tulnH`, compared against the table in this ADR's Context.** Before every
   promotion to `production` is the natural moment, and `docs/MANUAL_STEPS.md` already has
   a section for it. A new row nobody can account for is the finding; `rpcbind` and Cockpit
   were both exactly that, discovered years late.

**What this ADR did not look at**, so it is not mistaken for a clean bill: the send gate and
prompt-injection defences (`docs/SECURITY.md`, and #195 put them out of scope), the platform
UI's forged-header argument (ADR 0005 D6/D7, ADR 0008 D5, #210), email bodies reaching a
cloud LLM provider (`docs/SECURITY.md`, *Data leaving the Pi*), the laptop's own posture, and
the GitHub credential on the Pi. #266 was closed as covered by #195 on 2026-10-09, which
means those questions have no issue holding them — stated here so that is a choice on the
record rather than a gap.

## Consequences

**The host stops being the unexamined part.** ADR 0004 D10 named the Pi's inbound surface as
a bigger question it was not answering, and `docs/MANUAL_STEPS.md` has carried `rpcbind` as
explicitly un-examined since 2026-09-30. Both are now closed, and the listener table in the
Context is the baseline the second signal in D10 compares against.

**The patch state becomes a mechanism instead of an intention.** It is the only item here
that was actively getting worse while nobody looked, and the one where this repository's
habits — a rule written down, a step in a file — would not have helped, because nothing was
being skipped. Nobody had decided to patch by hand; the image simply never installed the
package that does it.

**Five of the nine items need a console change on a live host**, which by ADR 0004 D2 makes
each one a `docs/MANUAL_STEPS.md` step and, where an agent would type it, an Ask naming the
command. None is bundled into this ADR, following ADR 0004 D8's precedent exactly.

**Two of the nine are the operator's question and not this repository's** — the desktop in
D4's group two, and whether a second machine ever needs SSH in D7. Both are written as
questions with the reversible command beside them, not as recommendations with an implied
yes.

**`docs/SECURITY.md` gains the readings by pointer and states nothing in full twice**, as
`AGENTS.md` requires. Its *Network posture* section already describes the loopback bindings
and the tailnet; what it did not have is the rest of the listener set.

**Six follow-up issues**, in the order D1 ranks them and filed under #195:

| Issue | Decision | Note |
|---|---|---|
| #281 | D2 | `unattended-upgrades`. The one worth doing this week |
| #282 | D3 | `nfs-common`, which takes `rpcbind` and port 111 |
| #283 | D4 group one | `ModemManager`, `cups-browsed`, `bluetooth` |
| #285 | D4 group two | the `graphical.target` question, which is the operator's |
| #286 | D5 | the 2026-09-30 credential directory |
| #287 | D9 | the `nftables` default-deny ruleset, **blocked by #282 and #283** |

**Six and not seven, and the seventh is the interesting one.** D6's broker password length
has no issue, because there is no open issue for the LAN listener it is a precondition of —
#57 and #205 are closed and #187 is the sensor topic. An issue whose whole content is "do
this when something that is not scheduled happens" is a blocked issue with nothing to block
on, so it went where ADR 0002 D8 already put the rest of that sitting: a box in
`docs/MANUAL_STEPS.md`, *Opening the listener to the LAN*, beside the ACL and the `listener`
line. That checklist is the mechanism; an issue would have been a reminder.

## Alternatives considered

**Audit only MQTT and SSH, as #195 asked.** Rejected in D1: both are in good order, so the
ADR would have reported two *accept* verdicts and missed 494 unapplied updates and a
LAN-facing `rpcbind`. The request's second half — "improvements which could be made in a
home setup, which are worth doing" — is what the widening rests on. **Reopened by** nothing;
the scope change is recorded, not assumed.

**`systemctl mask rpcbind.socket` instead of removing `nfs-common`.** Rejected in D3: it
leaves the packages installed, their next upgrade can re-enable the units, and "installed
but masked" is a fact that has to be remembered rather than derived from the tip of
`production`. **Reopened by** an NFS mount being wanted, at which point the package stays
and the socket is the thing to decide about.

**A firewall instead of removing the ports.** Rejected as a substitute and accepted as a
complement in D9. Filtering `111` leaves `rpcbind` running and reachable from the host, and
the next person to read `ss` finds it again. **Reopened by** nothing — D3 and D9 are both
*fix*, in that order.

**A firewall first, before the removals.** Rejected in D9 condition 1: a ruleset written
today would permit `111` and `631`, encoding the surface being dismantled.

**`fail2ban`.** Rejected in D7: `publickey` is the only method `sshd` offers, so there is no
password to guess, and an automatic IP ban is a lockout risk on a host whose fallback is the
physical console. **Reopened by** `PasswordAuthentication` ever coming back, which D7
forbids.

**Re-enabling the Pi's tailnet key expiry.** Rejected in D8: an expiring node key on a
headless host is an outage of the only off-LAN path, at a time nobody chose. **Reopened by**
the tailnet gaining a second person, where the lifetime of a device's authorisation starts
to matter more than the continuity of this one's.

**Writing the MQTT ACL now, decoupled from the LAN listener.** Rejected in D6 on the
readings: the ACL D8 specifies grants `platform` the topics that matter, including
`home/notify/#`, so it removes nothing the account can do today. **Reopened by** the first
sensor account or any second broker account.

**Unattended upgrades across every suite, not only security.** Rejected in D2: 494 packages
across a Raspberry Pi OS desktop stack, with `rpt`-suffixed packages that have moved desktop
components before, is not a change to take unattended overnight. **Reopened by** the host
dropping its desktop stack under D4 group two, which would make the blast radius of a
blanket upgrade much smaller. That condition was met on 2026-10-09 and reopened under #298:
ADR 0013 D2 answers it, and the answer is still no, for a reason this ADR did not have —
the archive has no security suite to select, and the blast radius that stayed is the kernel
and `wpasupplicant`, not the desktop.

**Automatic reboots after upgrades.** Rejected in D2 condition 3: ADR 0008 owns when this
host powers down and a package upgrade is not allowed to become a third thing that halts it.

**Routing `sudo ss -tulnp` through an Ask so the two UDP ports get names.** Rejected for
this ADR and left in D10's table instead: the password cannot be typed into a
non-interactive `ssh` at all, so it is the operator's command rather than an Ask, and D3 and
D4 remove both likely owners — which turns it into a check worth doing *after* those land
rather than a reading this ADR waits on.
