# 4. Reaching the Raspberry Pi from a coding agent

- **Status:** Accepted
- **Date:** 2026-12-24
- **Issue:** #52; D10 rewritten under #877; D2's probe under #822, as ADR 0040 D12 decided
- **Supersedes:** nothing. It decides how a *developer machine* reaches the Pi. How the
  *platform* updates itself is ADR 0001 and is untouched.
- **Amended:** 2026-10-01 under #86, after the first real install. **D3 is corrected** and
  **D2 gains one command**. The seven checks D3 enumerated all establish the *operator's*
  access; the unit runs as `briefing`, and nothing asked about that principal — so the
  preflight passed seven green checks against a unit that could not start. D3 now names a
  principal per check and the checks about the deployment are asked as the service user.
  The decision itself — a script, not a checklist — is unchanged and was never in
  question.
- **Amended:** 2026-10-01 under #95. **D2's list of a person's console steps is clarified:**
  it names commands an agent may not issue ad hoc, not work that has to stay a person's
  forever. `install.sh` now runs `useradd`, `chgrp` and `chmod` itself, which is the
  resolution D2 was always pointing at.
- **Amended:** 2026-10-01 under #59, when D8's second item landed. **D2's observe entry
  reads `sudo -n -u <unit user> true|test`**, and every privileged verb the script runs is
  now pinned in a sudoers allowlist rather than covered by blanket passwordless root. The
  preflight's own gate was `sudo -n true`, which asks for exactly the blanket root the
  allowlist removes — so it would have turned every service-user check unaskable on the
  day the allowlist went in, with nothing wrong on the Pi. The decision is unchanged: both
  forms ask the kernel a question as a unit user and print nothing.
- **Amended:** 2026-10-06 under #143. **D2 gains a third set.** What falls outside Observe and
  Change is no longer a person's by definition: an agent may run it **on an explicit yes to a
  named command**, and writes what it did into `docs/MANUAL_STEPS.md` in the same change. The
  record is the condition, not the permission — the property D2 defends is derivability, and a
  yes preserves nothing by itself. This closes a gap the ADR had already documented in D10:
  three out-of-set removals had been run on request and recorded correctly, each of them
  against the written rule.
- **Amended:** 2026-10-07 under #198. **D9 is reversed on its facts and kept on its
  manners.** The Pi joined a tailnet on 2026-10-06 under #161, so "off the home network,
  this does not work" stopped being true the day after it was last quoted — and an agent
  reaching the Pi over that tailnet is **sanctioned**, because it is the same alias, the
  same key and the same login D1 already borrows, over a different transport. No listener,
  no credential and no line of code changes. What D9 keeps is the part that was never about
  mDNS: the preflight fails with a sentence rather than hanging, and a precondition this
  session cannot verify is named and handed back rather than assumed.
- **Amended:** 2026-10-10 under #317. **D5's "use the absolute `uv` path it printed" is
  corrected in wording only.** `install.sh` takes no path argument; it finds `uv` with
  `command -v` and stops at `uv is not on PATH`. What the skills and the preflight now say is
  to put that `uv`'s directory first on `PATH`, which is how the 2026-10-10 deploy ran. The
  decision — installation stays in `promoting-to-production`, preflight first — is unchanged.
- **Amended:** 2026-10-24 under #435. **D2's `systemctl show` entry gains `Result` and
  `ExecMainStatus`**, which the sleep test in `using-the-raspberry-pi` reads to tell a clean
  oneshot from a failed one. The entry stays an allowlist of named properties rather than
  any `-p`, so D7 still holds by enumeration; neither property can carry an `Environment=`
  value.

## Context

Every fact this repository holds about the Pi was written down by a person who had
looked at it once. Two of them are wrong, and both were found in the ten minutes of
`ssh` that produced this ADR:

- **`AGENTS.md`:** "There is no space on the Pi for `RasperyPi`, so no service from it
  is running and no design may assume one is." Every clause of that was false.
  `/home/michi/Develop/RasperyPi` existed, `radio-listener.service` was enabled and
  running from it, its unit declared `Requires=mosquitto.service telegram.service` with
  `telegram.service` enabled as well, and the card had 44 GB free. **The old stack was
  removed while this ADR was being written**, on the owner's instruction: three units
  stopped, disabled and their files deleted, the checkout and a 337 MB Go module cache
  gone, 741 MB reclaimed, `mosquitto` left as the only non-OS service. So the sentence
  is now true about what runs and still wrong about why — there is space, and nothing
  but this decision stops a second stack appearing. `docs/MANUAL_STEPS.md` records what
  was done.
- **ADR 0002 D8, repeated in #7 and in `docs/MANUAL_STEPS.md`:** the broker "listens on
  the LAN because the sensor nodes publish to it", which is why per-user credentials and
  an ACL are required. `mosquitto` is bound to `127.0.0.1:1883` and `[::1]:1883`, with no
  file in `conf.d` and no password file — the mosquitto 2.x default of a loopback
  listener that permits anonymous connections.

That is the argument for access, and it is stronger than convenience. A rule whose
stated reason is false is a rule nobody can apply correctly, and #7's largest open
question rests on the premise that was checked here for the first time.

### What is actually on the machine

Read over SSH on 2026-09-30, changed nothing:

| | |
|---|---|
| Host | Raspberry Pi 5, Debian 13 (trixie), aarch64, kernel 6.12.62, 4.0 GB RAM |
| Disk | 58 GB card, 12 GB used |
| Access from this laptop | `~/.ssh/config` alias `rp5` → `rasperypi5.local`, user `michi`, key `~/.ssh/id_ed25519_rpi`, `IdentitiesOnly yes`; host key already in `known_hosts` |
| Privilege after login | `sudo -n true` succeeds — **passwordless root** |
| `sshd` | `pubkeyauthentication yes`, **`passwordauthentication yes`**, `permitrootlogin without-password` |
| `uv` | 0.10.8 at `/home/michi/.local/bin/uv`, **absent from the non-interactive `PATH`** |
| This repository | no checkout. `install.sh` has never run, `/usr/local/sbin/` is empty |
| Service account | no `briefing` user, no `/var/lib/briefing-agent`, no `/var/log/briefing-agent` |
| Everything else | the `radio-listener`, `telegram` and `grafito` units were removed under this issue; `mosquitto` is the only non-OS service left. `cockpit.socket` was enabled on `[::]:9090`; #64 purged Cockpit on 2026-10-06 |

The `uv` row is the smallest fact here and the most instructive. `ssh rp5 'uv sync'`
fails with `command not found` while the identical command in an interactive shell
works, because a non-interactive SSH command gets
`/usr/local/bin:/usr/bin:/bin:/usr/games` and nothing else. Nobody rediscovers that
twice cheerfully, and it is invisible in a pasted terminal transcript. That is the class
of knowledge a skill is for.

### What the request asked, and the one thing in it that does not fit

#52 proposes a skill that checks the setup before connecting, and a second skill that
installs a new version cleanly. The first is right and is D3. The second collides with
`.claude/skills/promoting-to-production/SKILL.md`, which already owns installation, and
with ADR 0001, which already owns the mechanism. Kit ADR 0004, D2 settles what to do about
two descriptions of one thing: they are one rule and one future contradiction. D5 keeps
installation where it is.

## Decision

### D1 — The agent borrows the person's SSH session. It gets no credential of its own

The access that exists is the access used: the `rp5` alias, the existing
`id_ed25519_rpi` key, the `michi` login, from the laptop the person is sitting at.

No agent user, no deploy key for the laptop, no remote-exec MCP server, no runner on the
Pi, nothing new listening anywhere. Every one of those adds a credential whose *purpose*
is to execute code on the device, and ADR 0001 D1 already rejected that class of thing
for the pipeline. The reasoning does not weaken because the caller is a model instead of
a workflow.

What this buys is a real control and it is worth naming precisely: **the key lives on an
attended laptop.** The session is watched, the tool calls are visible, and revoking
access is closing a terminal. Nothing in this ADR is a substitute for that, and D10 says
so plainly rather than claiming the skill is a guard.

### D2 — Read freely. Change only through the deploy path

Two named sets, and the boundary is not about danger, it is about **where the Pi's state
comes from**.

**Observe — always allowed:**

```
systemctl status|is-active|is-enabled|cat|list-units
systemctl show -p ActiveState,SubState,NRestarts,ExecMainStartTimestamp,Result,ExecMainStatus
journalctl -u <unit> -n <n> [--since …] [-o json]
df -h | free -h | uptime | ss -tlnp | id | ls
git -C <checkout> status|log|rev-parse|remote -v
sudo -n -u <unit user> true|test -r|-w|-x <path>
```

The last line was added by the #86 amendment and widened from `test` to `true|test` by
#59, and is the only entry that is not the person's own access. It asks the kernel whether
a **unit user** may use a path, which is what the corrected D3 is built from. The unit
user is any account a unit in the registry runs as. `install.sh` proves the checkout as
`platform-ui`, a core unit's user, so a Pi with no add-on installed answers it too (ADR
0040, D12). It is in the observe set because it changes nothing, prints nothing and reads
no contents — and because the alternative, inferring the answer from `stat` output and the
group list, is reimplementing the permission check in order to get it wrong. It is also
the one entry an allowlist could take away: D8's second item must keep `test` as each unit
user, or the deployment checks silently become unaskable.

**Change — only these, and only on platform units:**

```
git -C <checkout> pull
<checkout>/deploy/systemd/install.sh
systemctl start|stop|restart|enable|disable <platform unit>
```

**Everything else is asked for first.** `apt`, `rm`, `useradd`, `mosquitto_passwd`, an
editor, a redirect into `/etc`, a one-off `pip` — an agent does not issue these on its own
judgement, and is not barred from them either. It names the command, says what the command
changes and whether the change is reversible, runs it **on an explicit yes**, and writes what
it did into `docs/MANUAL_STEPS.md` in the same change.

Two conditions, and the second is the one carrying the weight:

1. **The ask names the command.** "May I work on the Pi" is not an ask; `sudo apt-get purge
   cockpit cockpit-ws cockpit-bridge …`, together with what `autoremove` will then offer, is.
   The permission is per-request and never becomes standing: a yes about one command is not a
   yes about the next, and it is not a licence for the rest of the session.
2. **The record is what preserves the property.** Derivability is the whole reason for this
   boundary — the paragraph below — and consent does nothing for it. An out-of-set command
   whose effect reaches no tracked file therefore stays forbidden with a yes exactly as it was
   without one. That is the half of the old sentence that was always right, and it is why this
   is an amendment rather than a deletion.

**No yes relaxes D7**, so a secret is still never printed. And a step this side cannot verify
stays the person's, with the ask saying so rather than a report claiming success — that key
login still works from a machine this session cannot reach is nobody else's to confirm.

**That list says what an agent may not issue ad hoc. It does not say the work stays a
person's.** The #95 amendment makes this explicit, because the first reading of it produced
a `docs/MANUAL_STEPS.md` section of commands to paste, every one of which a script could
run — and the maintainer's objection to that was correct. A step moved into `install.sh`
satisfies the reason this boundary exists *better* than a documented step does: the script
is in the repository, so what it did is derivable from the tip of `production` without
anyone having kept the file current. So `useradd`, `chgrp` and `chmod` are a person's step
when an agent is about to type them, and `install.sh`'s job once somebody writes them into
it. The residue is real but small: a script in this repository cannot clone the repository
it is in, so the first copy of the code and the credential that fetches it stay a person's.

What does **not** move into the deploy path is a judgement. `install.sh` repairs the
checkout it was run from and refuses to widen anything above it — a service account that
cannot reach a checkout inside a home directory is a sign the checkout is in the wrong
place, and a script that resolved that by opening the home would be automating the
workaround #86 exists to undo.

The reason is not that the commands are dangerous. It is that **the Pi's state must stay
derivable from the tip of `production` plus `docs/MANUAL_STEPS.md`.** A file edited by
hand on the Pi is a change that is in no git history, and the next `install.sh` either
erases it or silently depends on it. That property is what makes a broken release
diagnosable at 07:00; an ad-hoc fix breaks the property, not the device.

One consequence of ADR 0001 D6 carries into the observe set: **`systemctl is-active` is
not health.** With `Restart=on-failure` a crash-looping unit reads as active between
attempts, which is why `NRestarts` and the journal are in the list beside it and why a
report never says "it is up" on the strength of `is-active` alone.

### D3 — The preflight is a script in this repository, not a paragraph in the skill

`scripts/pi_preflight.py`, run as `uv run python scripts/pi_preflight.py`. It prints one
line per check and exits non-zero on the first failure, naming the
`docs/MANUAL_STEPS.md` heading that fixes it.

Kit ADR 0004, D2 is the reason it is code: a skill that does not trigger is a rule that did
not run, and a checklist nobody executed is a checklist that passes. `scripts/` is
already under `mypy strict` and `ruff` in the Definition of Done, so the preflight is
checked the same as everything else.

**Every check names the principal whose access it establishes.** That is the #86
correction, and it is the part this decision originally left unsaid rather than got wrong
in detail. What it checks, in this order:

1. `[operator]` — `ssh` is on `PATH`, and `ssh -G <alias>` resolves the alias, which is
   also how the hostname, user and key path are read rather than written down (D4).
2. `[operator]` — a connection with `BatchMode=yes`, `ConnectTimeout`, and
   **`StrictHostKeyChecking=yes`**. Host identity is `known_hosts`' job and it is
   already good at it; the preflight adds no fingerprint logic of its own, it only
   refuses to fall back to a prompt or to `accept-new`.
3. `[operator]` — `uv` resolves on the remote, and the preflight **prints the absolute
   path it found**. `install.sh` uses that path; nothing at runtime does, because the unit
   starts `.venv/bin/briefing-agent` directly.
4. `[operator]` — the checkout exists, is a git repository, is on `production`, and
   `git status --porcelain` is empty. A dirty deployment checkout is the state in which
   `git pull` fails halfway. The operator is the principal here because the operator is
   who pulls.
5. `[briefing]` — the service user exists, and **can write** the state and log
   directories. `install.sh` creates both owned by `briefing`, so anything else means
   something made them another way.
6. `[briefing]` — the service user can **traverse** the checkout, **read** `config.toml`
   and `.env`, and **execute what `ExecStart` names together with the interpreter its
   shebang names**. Existence and permission only, never contents (D7), and an absent file
   is told apart from an unreadable one because the fixes differ. The interpreter half was
   added by #117 after this check reported green for four hours while the unit failed to
   exec 1500 times: `ExecStart` names a console script, and the file the kernel actually
   has to run is the interpreter behind it. `readlink -f` resolves it and reads no
   contents.
7. `[system]` — `systemctl is-system-running` and the platform units' `ActiveState`,
   reported, not judged.

**Why the principal had to become explicit.** The first version of this list read as
seven facts about the Pi. It is not: checks 1–4 establish what the person at the laptop
can reach, and the unit runs as `User=briefing`. The first real install produced seven
green checks, exit 0, and a unit that could never start — the deployment checkout sat
inside `/home/michi`, mode `drwx------`, so `briefing` could not traverse to the
`config.toml` that `install.sh` had just validated **as the operator**. Every check was a
faithful implementation of what this ADR asked for, and the thing that noticed was
`install.sh`'s own `sleep 3; is-active` gate, three seconds after it had enabled the unit.
#86 carries the layout fix; this is the verification half.

So checks 5 and 6 are asked with `sudo -n -u <unit user> test`, which is in D2's observe
set for that reason. Two consequences worth stating:

- **An unaskable check fails.** If `sudo -n` refuses, the preflight does not pass with a
  caveat — it exits non-zero saying the answer is unknown. Rule 8's principle again: an
  unknown answer that reads as a good one is the failure mode, not the missing privilege.
- **The executable checked is read out of the unit file** in this repository, with
  `__ROOT__` substituted, rather than written down a second time. A unit whose `ExecStart`
  changes takes the check with it, and a unit with no `ExecStart` is an error.

When something is absent it says so and stops. Architecture rule 8's principle applies
even though no `Capability` is involved: a plausible-looking answer about a host you
cannot reach is worse than no answer, because something downstream acts on it.

### D4 — The host and the checkout path are inputs with no defaults

`HOME_MONITORING_PI_HOST` and `HOME_MONITORING_PI_ROOT`, each overridable by a flag,
neither having a default, and neither appearing in tracked source or config.

Architecture rule 5 forbids writing an environment difference into code. `rp5`,
`rasperypi5.local` and the checkout path are differences between one laptop and the
next, so the repository carries the *names of the variables* and nothing else. The alias
is resolved by `ssh -G`, which means the hostname, user and key path stay in
`~/.ssh/config` where SSH already keeps them, and this repository never learns them.

**No default for the checkout path, deliberately.** A wrong guess that fails loudly
would be tolerable; a guess that *finds something* is not, because a second checkout on
the Pi would be validated in place of the real one and every later command would target
it.

The variables are documented in `docs/MANUAL_STEPS.md` and nowhere else. They are not
application configuration: `config.example.toml` is the deployed agent's behaviour and
`.env.example` is its secrets, and these two describe a developer's shell on a machine
that is not the Pi. The rule about adding a config key in the same commit is not being
skipped here — it does not apply, and this sentence exists so the next reader does not
have to wonder.

`docs/MANUAL_STEPS.md` also names a `PI_DEPLOY_ROOT` repository variable, inside the
self-hosted-runner sketch that ADR 0001 D1 rejected and that the file itself labels "a
sketch, not a plan". It is the same directory under a second name. The follow-up that
lands the preflight deletes that sketch, so one name survives.

### D5 — One new skill, for reaching and observing. Installation does not move

`.claude/skills/using-the-raspberry-pi/SKILL.md` — the preflight, the two command sets
from D2, the redaction rule from D7, what to refuse, and how to say "I cannot reach it".
It is invoked when something on the Pi needs looking at.

`.claude/skills/promoting-to-production/SKILL.md` keeps installation and gains two
lines: run the preflight first, and use the absolute `uv` path it printed. Splitting a
three-command install and a rollback rule across two files would buy nothing and would
create the second copy that kit ADR 0004, D2 warns about.

> **Amended 2026-10-10 under #317.** `install.sh` takes no `uv` path; it finds `uv` with
> `command -v`. The line the skill gained is to put the printed `uv`'s directory first on
> `PATH`.

### D6 — Nothing under `src/` learns to reach another machine

No SSH client, no `paramiko`, no remote-exec `Capability`. The preflight lives in
`scripts/`, which is developer tooling.

Architecture rule 8's `Capability` is for the Pi acting on **itself** — hardware reads,
`systemctl` on its own units. One host reaching another is a different thing, and the
platform is deliberately given no version of it at all: the privileged path onto the Pi
is an operator with a shell, which is what this ADR decides, and no platform process
holds `sudo` or an interface to anything that does. An SSH client in `src/` would hand
the web app exactly what that keeps away from it.

### D7 — Nothing in the allowed set can print a secret, and the journal is treated as if it could

The Pi will hold `.env` with mail refresh tokens and `TOKEN_ENCRYPTION_KEY`. So:

- **Never** `cat .env`, `env`, or a bare `systemctl show` — the last one prints
  `Environment=` lines, which is why D2 lists the properties it may ask for by name.
- The preflight prints paths and booleans. `platform-notifier check-config` is the
  precedent: it prints the broker, the chat and the topic, and never the token.
- **Journal output is treated as secret-bearing.** A `structlog` exception can carry a
  token into a log line. Reading it to diagnose is the point; pasting it into an issue,
  a PR, a commit message or a chat message without reading it first is not.

### D8 — The hardening is recommended here and done in its own issues

Three, in the order they are worth doing:

1. **`PasswordAuthentication no`.** Key authentication already works from this laptop,
   so this costs nothing and removes the weakest thing on the LAN.
2. **A `sudoers` allowlist** for the exact verbs `install.sh` needs — `install -d`,
   `install` of the unit file, `daemon-reload`, `enable`, `restart` — so the deploy path
   stops requiring blanket root.
3. **Decide `PermitRootLogin no`**, which is a question about the rest of the household's
   use of the machine and not only about this repository.

None is bundled into this ADR. Each is a console change on a live host with a lockout
failure mode, which is the definition of a `docs/MANUAL_STEPS.md` step, and #2 changes
`install.sh` as well.

### D9 — Off the home network, the tailnet is the way in, and an unmet precondition says so

`rasperypi5.local` is mDNS: it resolves at home and nowhere else. The preflight fails at
check 1 with that sentence rather than hanging on a connect timeout. Off the home network
the Pi is reached over the tailnet instead, with the laptop's tunnel up and an alias whose
`HostName` is the MagicDNS name — the laptop's side of that is
`docs/MANUAL_STEPS.md`, *Reaching the Pi from a laptop*, by D4. Neither precondition is an
agent's to satisfy or to assume: when one is unmet, it is named and handed back, because
the tunnel is off in its normal state and turning it on is the person's.

> **Amended 2026-10-07 under #198.** As written, D9 said off the home network "this does
> not work" and the skill and the checklist both quoted it as *there is nothing to work
> around — there is no tunnel today*. #161 put the Pi on a tailnet on 2026-10-06, one day
> before `scripts/prompt_audit.py` flagged the sentence on its first run. The permission
> this amendment settles is **not** a capability: measured on 2026-10-07, `sshd`'s
> pre-existing `0.0.0.0:22` already answers on `100.69.36.62`, `tailscale serve` publishes
> 8080 and nothing else, and `pi_preflight.py` takes its host from `ssh -G <alias>`, so the
> tailnet path needed no listener, no `serve` entry and no code. It is the same borrowed
> session D1 decided on, over a different transport, which is why the answer is yes rather
> than a new set in D2. The alternative — *the tunnel is the UI's alone* — was rejected as
> an instruction with nothing behind it: D10 already concedes D2 "is a sentence, not a
> lock", and a rule forbidding a path one `~/.ssh/config` line reaches is the shape the
> #143 amendment removed. **What would reopen it:** a tailnet that stops being
> single-owner — a tagged node, a shared node, or an ACL admitting a device this operator
> does not hold — because D1's control is that the session is the person's and watched, and
> none of those is.

### D10 — The agent holds `michi`'s reach, and four mechanisms are all that bound it

**This ADR does not characterise the Pi's exposure.** It decides how a developer machine
reaches the Pi, and the inbound surface of the host is a different question with a bigger
answer, which ADR 0012 decides. Its D9 drops every inbound connection the Pi was not told
to accept, and `docs/manual-steps/host-firewall.md` holds that ruleset as installed.
Recorded here only so that "the Pi is reached over SSH" is not read as "SSH is how the Pi
is reached".

**The agent's reach is whatever `michi` holds**, because D1 hands it `michi`'s session:

- **Passwordless, the sudoers allowlist and nothing else.**
  `deploy/sudoers/020_briefing-deploy` pins each deploy verb to an exact argument vector,
  and ADR 0018 decides what it carries.
- **`(ALL : ALL) ALL` behind `michi`'s password**, from `%sudo`. A password
  typed in one terminal answers that terminal alone, so an agent's non-interactive
  `sudo -n` never inherits it. → ADR 0018 D7.
- **Root through the deploy path.** Installing a unit file as root is root-equivalent, so
  the allowlist does not stop `michi` escalating, and an agent is `michi`.

So the allowlist is not a confinement. What it buys is a passwordless surface that is
enumerable, and a second account kept off it.

**D2 is a sentence, not a lock.** An agent holding `ssh rp5` can reach root on the Pi, and
nothing in this ADR prevents a command outside the allowed set. Four mechanisms exist:

1. **The preflight refuses to proceed** (D3) when the host, the checkout or the service
   user's access is not what a deploy needs.
2. **The preflight's drift check fails** when a hand-installed host file no longer equals
   its tracked file in the deployed checkout, and names the section that re-installs it
   (#871).
3. **The attended laptop** (D1) holds the key: the session is watched, and revoking
   access is closing a terminal.
4. **The sudoers allowlist** (ADR 0018) keeps the passwordless surface to named argument
   vectors, and `tests/test_install_allowlist.py` ties it to `install.sh`.

Everything else is an instruction, and ADR 0003 already said what an instruction is worth.

The session that wrote this ADR is the demonstration. Asked to clear the old stack off
the Pi, it ran `systemctl disable --now`, deleted three unit files and `rm -rf`'d two
directories — and `rm` was a thing D2 assigned to a person. It was the right outcome, it
was asked for explicitly, and it is in `docs/MANUAL_STEPS.md` so the Pi stays derivable;
under the #143 amendment that is the Ask set working, not a rule broken well. Two later
sessions did the same — Cockpit under #64, the borrowed SSH key under #120 — and that is
what moved the rule. **A rule broken every time it is load-bearing, with the maintainer's
approval, is the wrong rule**, and the records those sessions left behind are what showed
the right one was already being kept.

What has not changed is that the allowed set held because the agent consulted it, which is
the property a lock would not need. The Ask set only makes the consulting explicit by
putting a person in it, and a person who can be asked is a better instruction — not a
mechanism.

Two signals, both cheap:

1. **The preflight ran.** Before an install, and before the first change in any session
   that touches the Pi. Its output is the evidence.
2. **A fact about the Pi in a tracked file was verified, not remembered.** The two
   errors in the Context section are what the alternative produces.

## Consequences

**The Pi stops being folklore.** Statements about it become checkable, and two of them
are already known to need fixing.

**Two follow-up issues exist to correct the record.** `AGENTS.md` still gives a false
reason for a rule whose conclusion is now held by the removal rather than by a full SD
card; and ADR 0002 D8, `docs/MANUAL_STEPS.md` and #7 all describe a broker on the LAN
that is bound to loopback. The second matters beyond documentation — #7's privilege
question has a different answer if the bus never leaves the host.

**A skill can now fail to trigger and leave an agent on the Pi with no preflight.** This
is the failure mode ADR 0003 accepted knowingly when procedures moved into skills, and
it is why D3 is a script that can be demanded rather than steps to be recalled.

**`AGENTS.md` is at 184 lines of a 200-line limit.** Whatever this decision needs in the
always-on file is one or two lines, or it displaces something. The detail belongs in the
skill, which loads when it is used.

**`install.sh` is the only write path, so it has to be good enough to be the only one.**
It already checks `uv`, `config.toml`, `.env`, the service user and the profile, and
ADR 0001 D6 has already found its `sleep 3; is-active` health check wanting. That is now
a single point of failure by design. Under #86 it also refuses a `$ROOT` the service user
cannot traverse or read, and refuses an entry point it cannot execute — before it writes
the unit, rather than three seconds after enabling it.

## Alternatives considered

**No agent access at all** — the person runs every command and pastes the output.
Rejected: it is the status quo, and the status quo is two false statements in tracked
files and a `uv`-on-`PATH` trap that a pasted interactive transcript cannot reveal.
**Reopened by** the session being unattended. An unattended agent holding a root key is
a different risk from an attended one, and D1's only real control is the person
watching.

**A dedicated `agent` user on the Pi with forced commands in `authorized_keys`.**
Genuinely stronger than D1 and the direction to go. Rejected for now because the allowed
set includes `install.sh`, which needs `sudo systemctl`: until D8's sudoers allowlist
exists, the restricted user either cannot deploy or holds the same root under a
different name. **Reopened by** D8 item 2 landing — at which point this becomes the
obvious next step.

**An MCP server exposing `ssh_exec`.** Rejected: it converts a bounded command set into
an arbitrary remote shell the model calls directly, with the allowlist living in a
server that this repository's four checks never see. It also cuts against rule 2's
spirit — here every privileged action is performed by a script or a person, never chosen
freely by a model. **Reopened by** an MCP server whose allowlist lives in this
repository and is covered by the checks.

**A self-hosted runner, or a tunnel, so the pipeline reaches the Pi.** Rejected by
ADR 0001 D1 already; restated because it is the first idea everyone has. A runner
credential's purpose is to execute arbitrary code on the device; a read-only pull
credential's is not.

**Run the coding agent on the Pi itself.** 4 GB of RAM and 44 GB free make it possible.
Rejected: it puts an agent on the host that holds the mail tokens and the at-rest key,
and it destroys D1's control by moving the key off the attended laptop onto the target.
**Reopened by** nothing, for this host.

**Tailscale or WireGuard for off-LAN access.** Deferred by D9 rather than rejected on
merit. **Reopened by** needing to diagnose the Pi while away from home — and it was, by
#161, which installed Tailscale for the UI on 2026-10-06. The 2026-10-07 amendment to D9
settles the part #161 did not ask: SSH over that tailnet is an agent's to use, under two
preconditions it may not assume.

**A second skill that owns installation**, as #52 suggested. Rejected in D5: one
procedure, two files, and the pair drifts.

**The preflight as a checklist inside the skill** instead of a script. Rejected by
kit ADR 0004, D2. A checklist is a rule that did not run whenever the skill does not trigger.

**A check 8 bolted on to the original six**, asking about the service user beside the
existing checks rather than correcting them. Rejected under #86: it treats a wrong subject
as a missing item, and it leaves checks 4–6 asserting the operator's reach forever, which
is exactly the reading that produced seven green checks against a dead unit. The principal
is now part of what every check states. **Reopened by** nothing — a new check still has
to name its principal.

**Inferring the service user's access from `stat` and the group list**, so the preflight
needs no `sudo`. Rejected under #86: it reimplements the kernel's permission check in
Python, where setgid bits, supplementary groups, ACLs and every parent directory in the
path are each a way to be confidently wrong. `sudo -n -u <unit user> test` asks the system
that owns the answer. **Reopened by** the sudoers allowlist (D8, item 2) removing the
verb — at which point the honest move is to add it back to the allowlist, not to guess.
