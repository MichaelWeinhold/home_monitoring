# MQTT broker — the record

Moved verbatim from `docs/MANUAL_STEPS.md`, *MQTT broker*, under #349. → kit ADR 0010, D2.
What is still true on the host is stated there; this is the record of how it got that
way, kept for whoever follows a pointer here. It is not required reading.

## MQTT broker

The bus every service talks over. Decided in `docs/adr/0002-service-bus.md`, built in
#23. A broker already runs on the Pi, **it is bound to loopback**, and since 2026-10-07 it
**enforces credentials** — see *Authentication, applied by hand on 2026-10-07*. The rest of
this section is about the sensor nodes, which cannot reach the broker until a LAN listener
is opened.
They are **ESP32 / ESPHome / Zigbee class**, confirmed 2026-10-06 under #183, so they
cannot join the tailnet and a listener on the LAN is the only way they reach the broker —
binding `tailscale0` instead was considered and does not fit the hardware. They have
nothing to publish to yet either: issue 187. The one step that is not about them is the
credential `.env` carries — it is a precondition of an install rather than of the
listener, so it has its own subsection.

- [x] Confirm the broker is the only thing from the old setup still expected on the
      Pi. Done on 2026-09-30 under #52: the `RasperyPi` units were removed, so nothing
      else publishes under `home/system/` or `telegram/`. See *Retired from the Pi*.
- [x] Measure what the broker listens on, rather than assuming. Done on 2026-09-30
      under #52: `127.0.0.1:1883` and `[::1]:1883`, `/etc/mosquitto/conf.d/` holding
      only the packaged `README`, no password file, and `mosquitto.conf` the Debian
      default. That is the mosquitto 2.x default — no listener configured means loopback
      only, with anonymous connections permitted, so `allow_anonymous` is in fact **on**.
      The old `radio-listener` reached the broker from the same host, which is why
      nobody noticed. → #57.
- [x] Re-measure it rather than citing the box above, which is what #183 asked for.
      Done on 2026-10-06, and nothing has moved: the same two loopback listeners,
      `conf.d` still holding only the packaged `README`, and only the package's
      `.example` files where a `passwd` and an `acl` would be. mosquitto is 2.0.21-1 and
      `dpkg -V mosquitto` is **silent**, so `mosquitto.conf` is the Debian default and
      provably unedited — conffiles included, which is the part `ls` cannot tell you.
      `ss -tnp | grep 1883` shows a client connected over `[::1]` while no password file
      exists: the platform's own services, connecting anonymously. That is the
      measurement the inference above was standing in for.
- [x] Read it with the command rather than from `/etc`, which is what #183 built.
      `check-broker` is not on the Pi until the next promotion, so this run is from the
      laptop through an SSH local forward — the Pi's broker is loopback-bound and that is
      the whole point. Done on 2026-10-06:
      ```
      $ ssh -f -N -L 18830:127.0.0.1:1883 rp5
      $ MQTT_PORT=18830 uv run python -m home_platform.bus check-broker
      profile     development
      broker      localhost:18830
      credential  none, and this profile allows an anonymous broker
      anonymous   accepted
      verdict     it accepts anonymous clients, so it enforces nothing
      $ echo $?
      0
      ```
      The forward changed nothing on the Pi: one anonymous CONNECT and DISCONNECT, no
      publish and no subscribe. `credential none` is the laptop having no `.env`, not the
      Pi having none — and it did not need one, because an **accepted anonymous
      connection settles the verdict by itself**. That is the state the listener section
      below starts from, and after it the same command has to print `it enforces
      credentials, and this account is accepted`.

### The credential every platform service carries

**Before the next promotion, not with the listener.** Under the production profile
`deploy/systemd/install.sh` refuses to install while `MQTT_USERNAME` / `MQTT_PASSWORD` are
missing from `.env`, and refuses one without the other in every profile (#103). The check
is offline: it reads `.env` and never connects, so it says the credential is *configured*,
never that the broker would accept it.

- [x] Put the platform account in `.env` as `MQTT_USERNAME` / `MQTT_PASSWORD`. Done on
      2026-10-01: account `platform` in `/srv/home_monitoring/.env`, accepted by the install
      that promoted 8118395. ⚠️ **This box read `[x]` for an hour while it was false.** The
      evidence was "both keys are present", measured by key name — and both were present with
      nothing after the `=`, copied from `.env.example` and never filled. `broker_settings()`
      reads values with `if value:` after `dotenv_values()`, which strips quotes, so an empty
      value and a missing key are the same thing to it and `MQTT_USERNAME=""` is empty too.
      A key-name check cannot answer this; **this** can, and prints a count rather than a
      value:
      ```bash
      /srv/home_monitoring/.venv/bin/python -c 'from dotenv import dotenv_values as d; v=d("/srv/home_monitoring/.env"); print(sum(1 for k in ("MQTT_USERNAME","MQTT_PASSWORD") if v.get(k)))'
      ```
      `2` is the pass. It printed `0` before the first deploy of 8118395, which is how the
      false `[x]` was caught — by the install refusing, exactly as #103 intended. A matching
      broker account exists since 2026-10-07; the next subsection is how it was made.
- [x] Use that same account name when `mosquitto_passwd` creates it below, and change
      `.env` in the same sitting if the password chosen there differs. The two halves of
      one account live in two files, and nothing reconciles them automatically. Done on
      2026-10-07 by reading the password out of `.env` rather than choosing one, so the two
      halves cannot disagree — the next subsection has the command.
- [x] Keep both keys in `.env` through *SSH and sudo on the Pi* — that section deploys
      three times while blanket passwordless `sudo` is being removed, and an install that
      stops here fails for a missing credential rather than for the allowlist being wrong,
      which is a confusing way to find out either one. That section was applied on
      2026-10-06 with all three deploys completing, and `check-broker` accepted the account
      on 2026-10-07 and again on 2026-10-09.

Setting the credential this far ahead was free, which is the whole reason it went first:
with `allow_anonymous true` and no password file, mosquitto accepted a client that offered
credentials and ignored them. The pair sat unused in `.env` from 2026-10-01 until the
account existed on 2026-10-07, so the platform never had to gain a credential and lose the
broker in the same minute.
`uv run python -m home_platform.bus check-config` prints what is configured, and never a
password. `check-broker` is the one that asks the broker instead of `.env`, and it is how
the verification step below is read — it needs no `mosquitto-clients`, which this Pi does
not have.

### Authentication, applied by hand on 2026-10-07

The broker **enforces credentials**, and **the listener is still closed** — it remains bound
to `127.0.0.1:1883` and `[::1]:1883`. ADR 0002 D8 bundles the credential, the ACL and the
listener into "one console change"; this sitting deliberately took the first half alone,
which is the direction D8 exists to protect. It forbids a broker that listens before it
authenticates, not one that authenticates before it listens. → ADR 0002, D8; issue
205.

- [x] Create the `platform` account. `-b` takes the password as an argument, which is how it
      comes out of `.env` without being retyped:
      ```
      PW=$(grep -m1 '^MQTT_PASSWORD=' /srv/home_monitoring/.env | cut -d= -f2-)
      echo ${#PW}
      sudo mosquitto_passwd -b /etc/mosquitto/passwd platform "$PW"
      unset PW
      ```
      ⚠️ **Read that length before running `mosquitto_passwd`, and stop if it is not what
      `check-config` reports.** `-b` accepts an empty password without complaint and writes
      a valid-looking 122-byte entry, so a command substitution that fails silently creates
      an account that refuses every client. That is what happened on the first attempt: a
      long `python -c` one-liner broke on a line wrap with `IndentationError`, its stdout
      was empty, and `mosquitto_passwd` took `""` without a word. Nothing in `/etc` looked
      wrong afterwards. `check-broker` is what found it, and keeping each command on one
      short line is what avoids it.
- [x] Let the broker read the file, which `mosquitto_passwd` creates `0600 root:root`:
      ```
      sudo chown root:mosquitto /etc/mosquitto/passwd
      sudo chmod 640 /etc/mosquitto/passwd
      ```
      ⚠️ The next `sudo mosquitto_passwd` then warns `File /etc/mosquitto/passwd group is not
      root. Future versions will refuse to load this file`. **Do not answer it with
      `chown root:root`** — that takes the read away from the broker and it stops loading the
      file. `root:mosquitto 0640` is correct for 2.0.21; *The password file's ownership* below
      is why, and what changes when a mosquitto that enforces the check arrives.
- [x] Turn authentication on **without a listener**. The file is `auth.conf`, not the
      `lan.conf` below — that name belongs to the step that opens the port:
      ```
      sudo sh -c 'printf "allow_anonymous false\npassword_file /etc/mosquitto/passwd\n" > /etc/mosquitto/conf.d/auth.conf'
      sudo systemctl restart mosquitto
      ```
      Two lines and no `listener`, so mosquitto keeps its default loopback binding while
      `allow_anonymous false` now applies to it. Deliberately no `acl_file`: an ACL with no
      `platform` rule in it denies this platform's own services everything, so it waits for
      the sensor accounts below. A heredoc was what failed here on the first attempt — it
      left a 0-byte `auth.conf`, which is a silent no-op — so this is a `printf` on one line.
- [x] Verify with the command rather than by reading `/etc`:
      ```
      $ cd /srv/home_monitoring
      $ HOME_PLATFORM_PROFILE=production ./.venv/bin/python -m home_platform.bus check-broker
      profile     production
      broker      localhost:1883
      credential  platform, with a password of 8 characters
      as platform accepted
      anonymous   refused — MqttConnectError: [code:135] Not authorized
      verdict     it enforces credentials, and this account is accepted
      $ echo $?
      0
      ```
      The same command before the sitting printed `anonymous accepted` and `it accepts
      anonymous clients, so it enforces nothing`, and in between — with the empty-password
      account — `as platform refused` and exit `1`.
- [x] Confirm the services kept the bus, because `is-active` is not health.
      `briefing-agent` never restarted. `platform-ui` restarted **six** times while the
      account was wrong, reconnected at 21:18:47 and has logged nothing above `warning`
      since. Its journal named the real cause every time —
      `MqttConnectError: [code:135] Not authorized`, which is #181's fix working — and then
      `MqttBus.start()` reported `broker at localhost:1883 did not answer`, which is wrong
      about a broker that answered four times. That is issue 206, not a broker problem.

### The password file's ownership, settled under #213

**`/etc/mosquitto/passwd` is `root:mosquitto 0640`, and stays so while the Pi runs 2.0.x.**
Owner `root`, so the broker cannot rewrite its own credentials; group `mosquitto`, so it can
read them. Read from the source on 2026-10-08 rather than from the warning's wording:

| Fact | Where it is |
|---|---|
| The check compares the file with the **calling process's** `getuid()` and `getgid()`, not with root | `mosquitto__fopen` in `lib/misc_mosq.c` at `v2.0.21`; `mosquitto_fopen` in `libcommon/file_common.c` at `v2.1.2` and on `develop` |
| So `group is not root` came from `mosquitto_passwd` running under `sudo` — it says nothing about what the broker needs | the same function; `mosquitto_passwd` opens the file through it |
| The broker drops to `mosquitto:mosquitto` **before** it loads `password_file`, at startup as well as on a SIGHUP reload | `src/mosquitto.c` at `v2.0.21`: `drop_privileges` at line 521, `mosquitto_security_init` at 551 |
| `root:root` is the broken answer, and upstream has it reported under that title | eclipse-mosquitto/mosquitto#2925 |
| Every refusal is still `#if 0` — a warning, nowhere enforced | `v2.0.21`, `v2.1.2` and `develop`, all read on 2026-10-08 |
| The rule that will be enforced: owner **and** group equal to the user and group the broker runs as, and no world bits | 2.1.0's `ChangeLog.txt`: *"In future versions the broker will refuse to open these files"* |

The arrangement that works today therefore **cannot satisfy** the enforced rule: the broker
runs as `mosquitto`, and the rule wants a file it owns. That is the migration below, owed
when — and only when — a mosquitto that enforces it is about to be installed.

Measured on the Pi on 2026-10-08, which is why none of this is urgent:

- `mosquitto` is `2.0.21-1` from `trixie/main`, and `apt-cache policy` shows the candidate
  equal to it. `trixie-backports` carries no mosquitto, and Debian testing carries 2.1.2,
  which still only warns.
- `unattended-upgrades` is not installed. `apt-daily-upgrade.timer` is enabled, but without
  that package it installs nothing, so a new mosquitto arrives only through an `apt upgrade`
  typed by the operator. ⚠️ **Since 2026-10-10 the package is installed** (*Security
  updates*, below), and that conclusion still holds only because its policy blacklists
  `mosquitto`. Taking the blacklist out puts the broker back on the timer.
- `id mosquitto` is `uid=110(mosquitto) gid=116(mosquitto) groups=116(mosquitto)`, and
  `/etc/mosquitto` is `root:root 0755`.
- The broker logs to `/var/log/mosquitto/mosquitto.log`, `0600 mosquitto`. Read from the
  source, its own warning there is `owner is not mosquitto` on every start. This has not been
  read on the Pi, because that file needs a password.

- [ ] **Before every `apt upgrade` that moves `mosquitto`**, read `apt-cache policy
      mosquitto`. If the candidate is not `2.0.x`, read that version's `ChangeLog.txt` for
      *refuse* before installing. If the refusal is enforced there, do the migration in the
      same sitting as the upgrade, never after it: `allow_anonymous false` means a broker
      that cannot load the file locks every platform client out at once, loopback included.
- [ ] **After every one**, run `check-broker` as in the box above. `as platform accepted`
      and exit `0` is the only proof that the file still loaded. A broker that cannot open
      it logs `Unable to open pwfile` and exits, and `Restart=on-failure` in the packaged unit
      brings it back to the same refusal, so a moment's `is-active` proves nothing either.

The migration is **not to be applied before then**: until then it only gives up the root
ownership that stops the broker from writing to the file, and gets nothing back.
`mosquitto_passwd` writes `passwd.backup.XXXXXX` into the file's own directory, which is
`root:root` here, so a mosquitto-owned file needs a mosquitto-owned directory to be editable
as `mosquitto`:

```
sudo install -d -o mosquitto -g mosquitto -m 0700 /etc/mosquitto/auth
sudo install -o mosquitto -g mosquitto -m 0600 /etc/mosquitto/passwd /etc/mosquitto/auth/passwd
sudo -u mosquitto mosquitto_passwd -b /etc/mosquitto/auth/passwd <user> "<password>"
```

followed by `password_file /etc/mosquitto/auth/passwd` in `auth.conf`, a restart and
`check-broker`. **Copy the file. Do not symlink it**: 2.1 opens it with `O_NOFOLLOW`. 2.1
also deprecates `password_file` in favour of the password-file plugin, so the same sitting
reads whether that option still exists. `/etc/mosquitto/acl` falls under the same check and
takes the same ownership.

### Opening the listener to the LAN

Not done, and **wanted**: the sensor nodes publish from elsewhere on the LAN (decided
2026-10-01 under #57). ⚠️ **The listener is what makes `home/notify/telegram` reachable
from anything on the LAN**, so every step here goes on *before* it, in one sitting. A
broker that listens before it authenticates is an unauthenticated remote trigger for the
one component whose entire job is to be trusted.

- [ ] Create a broker user per sensor node —
      `sudo mosquitto_passwd -b /etc/mosquitto/passwd sensor-<name> "<password>"`, without
      `-c`, which would truncate the file and take the `platform` account with it. That
      account itself is **done**: see *Authentication, applied by hand on 2026-10-07* above,
      which is also where the empty-password trap and the file's ownership are written down.
- [ ] Write `/etc/mosquitto/acl` so accounts are confined to their own subtrees. One
      `platform` account covers every platform service, so a new one — `platform-ui` under
      #60 — needs no account and no rule of its own: it connects as `platform` and its two
      topics, `home/system/platform-ui/status` and the `home/system/+/status` it subscribes
      to, are inside `home/system/#` already. The client identifier is per service; the
      broker account is not.

      A sensor account is confined to the **exact topics its node publishes**, one
      `topic write` line each, never to a subtree: a node carrying a thermometer has no
      business publishing energy. One reading is one topic, so a device that measures two
      quantities gets two lines. The five topics that exist are the ones `contracts.py`
      defines, and nothing else is on the bus:
      ```
      home/<room>/<device>/temperature
      home/<room>/<device>/humidity
      home/<room>/<device>/power
      home/<room>/<device>/energy
      home/<room>/<device>/contact
      ```
      ```
      user platform
      topic readwrite home/system/#
      topic readwrite home/notify/#
      topic read home/#

      user sensor-kitchen
      topic write home/kitchen/dht22/temperature
      topic write home/kitchen/dht22/humidity
      ```
      `topic read home/#` is what lets a platform subscriber hear a node at all: a reading
      is outside both `home/system/#` and `home/notify/#`, so without that line the platform
      would be authorised to send alerts and not to read a thermometer. The platform writes
      only its own two subtrees and reads everything; a node writes its own topics and reads
      nothing. ⚠️ **A sensor account that gains a `read` rule changes the threat model** —
      it could subscribe to `home/notify/telegram` and learn what the Pi reports — so an
      actuated node, a relay or a valve, is a decision rather than a line to add here.
      → ADR 0014, D1 and D5.
      Then give it the password file's ownership, `root:mosquitto 0640` — the broker opens it
      through the same check. → *The password file's ownership, settled under #213*.
- [ ] **Lengthen the `platform` password, in this same sitting.** Measured on 2026-10-09
      under #195: it is **8 characters**. On loopback that is unreachable by anything not
      already on the host; the `listener` line is what turns it into a LAN-guessable
      secret, which is why it belongs here and not in its own issue.
      `sudo mosquitto_passwd -b /etc/mosquitto/passwd platform "<new password>"` — without
      `-c`, which would truncate the file — then update `MQTT_USERNAME` / `MQTT_PASSWORD`
      in `.env` and confirm with `check-broker` **before** `lan.conf` goes on. ⚠️ Changing
      it without updating `.env` locks every platform service out, loopback included.
      → ADR 0012 D6.
- [ ] Write `/etc/mosquitto/conf.d/lan.conf`. Only this step takes the broker off
      loopback, and it is deliberately the last one. `allow_anonymous false` and
      `password_file` are already in `auth.conf`, so this file adds the two that are not:
      ```
      listener 1883
      acl_file /etc/mosquitto/acl
      ```
      ⚠️ `listener 1883` with no address binds every interface, loopback included. Do
      **not** narrow it to the LAN address alone — the platform services connect to
      `localhost`, which would then need a second `listener 1883 127.0.0.1` beside it.
- [ ] Restart mosquitto and verify all three, because a rule nobody tested is a rule
      that is not there: `ss -tln | grep 1883` shows the LAN address, an anonymous
      connection is **refused**, and a sensor account is **refused** on
      `home/notify/telegram`. The middle one is
      `/srv/home_monitoring/.venv/bin/python -m home_platform.bus check-broker`, which
      has to print **it enforces credentials, and this account is accepted** and exit
      `0`. Read it before the other two: it connects twice, as the account in `.env` and
      anonymously, and **only the anonymous refusal proves anything** — a broker with
      `allow_anonymous true` accepts the credential and ignores it, so a working
      connection is not evidence. Exit `1` is this account refused, which is every
      platform service locked out, loopback included. Plain `ss -tlnp` asks for a
      password now that `sudo` is an allowlist; `ss -tln` lists the ports and omits the
      process names. The third check is the one that still needs
      `sudo apt install mosquitto-clients` — an *Ask*, recorded here when it is run.
- [x] Confirm `MQTT_USERNAME` / `MQTT_PASSWORD` in `.env` are the account
      `mosquitto_passwd` created. Done on 2026-10-07, in the sitting above rather than in
      this one: `allow_anonymous false` applies to loopback clients too, so the services
      stopped connecting the moment that file landed, and a credential that was merely
      *present* stopped being enough — from there on it had to be *right*. The install-time
      check cannot tell the difference, because it never connects; `check-broker` is what
      can, and it reported `as platform refused` until the account was fixed.

## The switch to one account per unit, 2026-10-31

Under #626, attended, in ADR 0032 D6's order. The Pi ran `fe85555` with the one `platform`
account and no ACL before it, and `82c72ca` with five accounts and `/etc/mosquitto/acl` in
force after it. All times CET.

**Measured first, on a 2.0.21 built from source** (Docker Desktop crashed on this laptop),
against the tracked ACL under MQTT 3.1.1: a denied subscribe is answered `Granted QoS 1`,
because the broker checks read access per message on delivery; a denied publish is answered
as delivered and logged `Denied PUBLISH` at debug level only. On `home/system/+/status`,
`platform-ui` was sent three retained statuses and `notifier` and `sentinel` none; without
`acl_file`, all three were sent all three. `SIGHUP` applied a widened grant without a
restart. That is why `check-broker --confined` counts deliveries rather than reading a SUBACK.

**Read on the Pi first:** `mosquitto.service` has `ExecReload=/bin/kill -HUP $MAINPID`;
coreutils `9.7`, whose `install -C -v` prints only when it copies.

0. **Sudoers.** `deploy/sudoers/020_briefing-deploy` from `origin/main` at `3fb8c3b`, `sha256
   7abfe163` on both ends, `visudo` `parsed OK` for the draft and the whole tree, installed,
   draft removed, `sudo -k`. ⚠️ `sudo -n -l <command>` answered yes for
   `systemctl restart mosquitto.service` and for `rm /etc/hostname`, neither in the allowlist:
   `michi` is in `sudo`, and `-l` counts the password rule. The entry was proven instead by
   `sudo -n true` refused, then `sudo -n systemctl reload mosquitto.service` succeeding.
1. **Accounts.** Five `openssl rand -hex 24` passwords, each read back as `48` before
   `mosquitto_passwd -b`; `passwd` listed `platform` and the five, each credstore entry
   `49` bytes. Reloaded at 13:03:21 through the allowlist; mosquitto kept its start time, no
   unit restarted or disconnected.
2. **The release.** Promotion PR #636, merge commit `82c72ca`. The prompt audit exited `0`,
   with one finding on `feature-lifecycle`'s claim wording. The first `install.sh` printed
   `/etc/mosquitto/acl changed — reloading the broker`, then stopped: `briefing-agent.service`
   logged `telegram did not answer` (`ConnectError`) twice, while `curl` from the Pi reached
   `api.telegram.org` over both families seconds later, and its third start at 13:08:08 was
   clean. The link, not the release. The re-run completed, and printed no ACL line, the
   `-C` no-op. All four long-running units logged `bus connected` at 13:08:39–41.
   `check-broker` for all five units: `as <account> accepted`, `anonymous refused`, exit `0`.
3. **The ACL.** `acl_file /etc/mosquitto/acl` appended to `auth.conf`, read back as three
   lines, mosquitto restarted at 14:03:02. Every unit logged `bus disconnected` with
   `[code:128]` and `bus connected` within a second; none restarted. The UI dropped the
   old-shape retained `updates` status, as #618 predicts.
4. **Verify.** `check-broker --confined`: `platform-ui` `delivered 5 retained`, the other four
   `delivered nothing`, all exit `0`. `platform-updates.service` started by hand at 14:05:06,
   `Result=success`, and the UI dropped nothing after it. A restart from the panel's unit
   control arrived in Telegram.
5. **Retired `platform`.** `mosquitto_passwd -D`, both `platform.mqtt-*` stores removed; `passwd`
   lists the five, `root:mosquitto 0640`, and `/etc/credstore` holds eight stores. Reloaded
   through the allowlist, no unit disconnected, and step 4's `--confined` loop passed again.

## The unit confined by a drop-in, 2026-11-01

Under #629, from walk part 2 (#576), Stage 3. `production` at `82c72ca` throughout; the files
came from `chore/mosquitto-hardening` at `238b959`.

**Scored offline first.** `systemd-analyze security --offline=true` on the Pi, against a copy of
Debian's unit with the draft's lines appended to `[Service]`: **0.9 SAFE**. What it still marks
is `RootDirectory=`, the `AF_UNIX` and `AF_INET`/`AF_INET6` families, `PrivateNetwork=`, the
`char-rtc` device and the `localhost` allow list, each one the broker needs.

0. **Before**, at 10:35:47. `systemd-analyze security mosquitto.service`: **9.6 UNSAFE**. All
   five units `active running`; `NRestarts` 0, except `platform-notifier` at 2, both from boot
   at 00:31. mosquitto as `mosquitto`, PID 1108, on `127.0.0.1:1883` and `[::1]:1883`.
   `/var/lib/mosquitto` `mosquitto:root 0755`, `/var/log/mosquitto` `mosquitto:mosquitto 0755`,
   `/run/mosquitto` `0740`.
1. **Sudoers.** `deploy/sudoers/020_briefing-deploy` at `238b959`, `sha256 181a31cf` on both
   ends, `visudo` `parsed OK` for the draft and the whole tree, installed by the operator, draft
   removed, `sudo -k`. `sudo -n -l` listed the drop-in directory, its `install -C -v` and
   `restart mosquitto.service`.
2. **The drop-in.** `hardening.conf`, `sha256 6ebe46f3` on both ends, staged at `0600`.
   `install -d` of the directory, `install -C -v` printed the copy, `daemon-reload`.
   `systemctl show` read `User=mosquitto`, no `ExecStartPre`, the three directories, and the
   drop-in path; the score already read 0.9 before the restart.
3. **The restart**, at 10:35:59, through the allowlist: exit `0`, `Result=success`,
   `NRestarts` 0, PID 2116 as `mosquitto`, loopback only. `platform-ui`, `-notifier`,
   `-sentinel` and `-metrics` each logged one `bus disconnected` and one `bus connected`; none
   restarted, and four clients were connected. The directories now read `/var/lib/mosquitto`
   `mosquitto:mosquitto 0700`, `/var/log/mosquitto` and `/run/mosquitto` `0750`, so the operator's
   login can no longer list them.
4. **After.** `systemd-analyze security mosquitto.service`: **0.9 SAFE**. `check-broker
   --confined` for all five units: `as <account> accepted`, `anonymous refused`, `platform-ui`
   `delivered 5 retained` and the other four `delivered nothing`, all exit `0`.

## The log sent to the journal, 2026-11-01

Under #630, from walk part 2 (#576). `production` at `82c72ca` throughout; the files came from
`chore/broker-log-journal` at `be9e35e`.

0. **Before.** `journalctl -u mosquitto` held systemd's lines and one stderr line per start;
   `conf.d` held `auth.conf` alone. mosquitto PID 2116, `NRestarts` 0, since 10:35:59.
   `platform-ui` 1096, `-notifier` 1274 (`NRestarts` 2, from boot), `-sentinel` 1112,
   `-metrics` 1110.
1. **Sudoers.** `deploy/sudoers/020_briefing-deploy`, `sha256 91089528` on both ends, `visudo`
   `parsed OK`, installed by the operator at 11:23, draft removed, `sudo -k`. `sudo -n -l`
   listed the `mosquitto-log.conf` install.
2. **`log.conf`.** `sha256 fb2ff379` on both ends, staged at `0600`, `install -C -v` printed
   the copy, `root:root 0644`.
3. **The restart**, at 11:23:52, through the allowlist: exit `0`, `Result=success`, `NRestarts`
   0, PID 4773 as `mosquitto`, loopback only. The two `Loading config file` lines still came
   through stdout with an epoch prefix, since they print before `log.conf` is read; every line
   after came through `_TRANSPORT=syslog` under `mosquitto.service`, unstamped: `notice` (5) for
   connections, `warning` (4) for the two `owner is not mosquitto` lines and local-only mode,
   `info` (6) for the rest. All four long-running clients reconnected within a second, and each
   unit kept its PID and restart count.
4. **After.** `check-broker --confined` for all five units: accepted, anonymous refused,
   `platform-ui` `delivered 5 retained` and the other four `delivered nothing`, all exit `0`.
   `platform-ui` with a wrong 16-character password through `SetCredential=`: refused, exit
   `1`, logged as `Client check-broker disconnected, not authorised.` at priority 5. A refusal
   names the client ID and not the account; the anonymous ones read
   `Client check-broker-anonymous disconnected, not authorised.`
