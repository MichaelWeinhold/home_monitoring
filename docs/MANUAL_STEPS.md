# Manual steps

Console work that cannot be scripted. Keep this list current: when a PR needs a
console action to go with it, the step is added here in the same PR.

Status legend: `[ ]` open, `[x]` done.

## Google — Gmail + Calendar

- [ ] Create a Google Cloud project.
- [ ] Enable the **Gmail API** and the **Google Calendar API**.
- [ ] OAuth consent screen: user type **External**, add your account.
- [ ] **Publish the app to Production.** ⚠️ While the consent screen is in *Testing*,
      Google expires refresh tokens after **7 days**. The agent would silently stop
      reading mail once a week. This is the single most common way this setup breaks.
- [ ] Add scopes: `gmail.readonly`, `gmail.compose`, `calendar.readonly`.
      Note: `gmail.compose` also grants send — see `docs/SECURITY.md`, there is no
      draft-only scope on Google.
- [ ] Create an OAuth client ID of type **Desktop app**.
- [ ] Put client ID and secret into `.env` as `GOOGLE_CLIENT_ID` / `GOOGLE_CLIENT_SECRET`.
- [ ] Run the one-time consent flow on the Pi; the refresh token is stored
      encrypted in the state DB, not in `.env`.

## Microsoft — Outlook mail + calendar via Graph

Personal outlook.com accounts no longer support IMAP basic auth, so Graph is the
only path.

- [ ] Azure Portal → **App registrations** → New registration.
- [ ] Supported account types: **Personal Microsoft accounts only** (`consumers`).
- [ ] Authentication → **Allow public client flows = Yes** (required for the
      device-code flow; a headless Pi has no browser).
- [ ] API permissions → Microsoft Graph → **Delegated**: `Mail.Read`,
      `Mail.ReadWrite`, `Mail.Send`, `Calendars.Read`, `offline_access`.
- [ ] No client secret — this is a public client. Only `MS_CLIENT_ID` goes in `.env`.
- [ ] Run the device-code login once and grant consent.

## Telegram

- [x] BotFather → `/newbot` → save the token as `TELEGRAM_BOT_TOKEN`.
      Use a **separate bot** from the platform notifier's — see below. Evidenced rather
      than recorded at the time: the agent sends `READY=1` only once Telegram answers
      (#248), and it has been ready on every deploy since — *When the Pi went silent* has
      one that waited on it.
- [x] Send the new bot a message, then read your numeric chat ID from
      `https://api.telegram.org/bot<TOKEN>/getUpdates` → `TELEGRAM_CHAT_ID`. Confirmed
      correct by the operator on 2026-10-10 (#303).
- [x] BotFather → `/setcommands`: register a command when you want it in Telegram's menu,
      not the planned list up front. The agent answers a typed command whether or not it
      is registered, and today it answers only `ping`. Decided 2026-10-10 (#303).
- [x] BotFather → `/setprivacy` → **Enable** (the bot only ever needs your DMs).
      Enabled is the wanted state — no group chat is planned (operator, 2026-10-10,
      #303). New bots start enabled; the status was not read back,
      and BotFather → `/setprivacy` → the bot prints it.

## Telegram — platform alerts

A **second bot**, separate from the briefing agent's. Platform alerts must survive a
broken agent config, and a deploy stops every platform unit, so the path that carries
them cannot depend on this repo's Python being up. See #21.

- [x] BotFather → `/newbot` → save the token as `PLATFORM_BOT_TOKEN`.
- [x] Read the numeric chat ID as above → `PLATFORM_CHAT_ID`. The notifier owns this
      chat ID; a publisher says what happened, never where it goes. Both done by 2026-10-09,
      when the dashboard's start and stop reached the platform chat — *SSH and sudo on the
      Pi*, section 1.
- [x] BotFather → `/setprivacy` → **Enable**. Enabled is the wanted state — no group
      chat is planned (operator, 2026-10-10, #303). New bots start enabled; the status was not read back,
      and BotFather → `/setprivacy` → the bot prints it.
- [ ] No `/setcommands` — this bot is outbound only and never accepts input.
- [x] Verify without sending anything: `uv run platform-notifier check-config`. It
      prints the broker, the chat and the topic, and never the token. `install.sh` runs it
      under the production profile on every deploy, and the 2026-10-09 deploy of `df5adef`
      passed it.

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
      nobody noticed. → ADR 0002's amendment, #57.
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
authenticates, not one that authenticates before it listens. → ADR 0002 D8, *Split under
issue 205*.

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

## journald settings for the log views

Decided in `docs/adr/0001-platform-update.md` (D9) and needed by the log views of
`docs/adr/0005-platform-ui-frontend.md`. The deploy key once filed here moved to *The
Pi's GitHub credential* below under #86: the first install clones the repository, so it
is needed whether or not any of this has started.

Two of the three settings D9 names live in the unit files and arrive with a deploy:
no `StandardOutput=append:…` on either unit, and `LogRateLimitIntervalSec=0` on both.
`platform-ui.service` got them under #60 and `briefing-agent.service` under #158, and
`tests/test_install_script.py` asserts them over every unit file, so a third unit cannot
land without them. The third setting is `journald.conf`, which no deploy touches.

**Decided under #196: `journald.conf` is left alone, so there is no step here.** The journal
stays `Storage=volatile`. The vendor drop-in
`/usr/lib/systemd/journald.conf.d/40-rpi-volatile-storage.conf` sets it. There is no Log2Ram on
this Pi (`systemctl is-enabled log2ram` answers `not-found`, measured 2026-10-07 under #18), so
the earlier premise of this item was wrong. The history that a volatile journal loses at every
boot is kept by `journal-archive.service` instead. That unit arrives with a deploy and copies the
rotated journal into `/var/lib/home-platform-journal/<boot-id>/` at every orderly shutdown.
→ `docs/adr/0011-journal-archive-at-shutdown.md`.

- [x] **One reboot shows that the archive works, after the first deploy that carries it.** Two
      things in ADR 0011 are reasoned and not measured: that `journalctl --sync` and `--rotate`
      work under the unit's confinement, and that `ExecStop=` runs before journald stops. One
      reboot settles both:

      ```bash
      systemctl is-active journal-archive.service
      sudo reboot
      ls -l /var/lib/home-platform-journal
      journalctl --directory=/var/lib/home-platform-journal/<boot-id> --list-boots
      HOME_PLATFORM_PROFILE=production .venv/bin/journal-archive check-config
      ```

      The first line must say `active`, from before the reboot. After it, the directory holds
      one 32-hex boot ID for every orderly shutdown since the deploy, owned
      `root:systemd-journal` with files at `0640`. `--list-boots` names each of those boots, and
      the Logs page in the platform UI says "With N earlier boot(s) archived at shutdown" with
      the same N. `/var/log/journal` must still be empty. If the directory is
      empty instead, the archive failed, and its error went down with the boot. In that case run
      `sudo systemctl stop journal-archive.service` and then read
      `journalctl -u journal-archive.service`, which shows the same run while the journal is
      still live.

      **Done 2026-10-09, on three boots rather than one.** Four of the readings are under
      *Two operator power cycles later the same day* below. The fifth was the Logs page, and the
      owner read it in the UI: "With 3 earlier boots archived at shutdown." `check-config` under
      the production profile agreed, with `archived 3 boots, 25165824 bytes`, which is 3 × 8 MiB,
      and retention `14 boots, 256 MB`. The third directory, `ff9113e0…29e6`, is the boot that
      halted at 20:40:00 in #209's end-to-end run. So `ExecStop=` runs on a scheduled halt as
      well as on a reboot, which settles the second assumption in #196.
- [ ] **Size a real day's journal.** ADR 0011 D5 keeps 14 boots and 256 MB, and both numbers
      are placeholders. Read the `bytes` that `journal-archive check-config` reports after a
      few nights, and change the constants in `home_platform.journal.archive` if they are far
      off.

## LLM providers

Only the ones enabled in `config.toml` `[llm]`.

- [ ] Anthropic Console → API key → `ANTHROPIC_API_KEY`.
- [ ] Google AI Studio → API key → `GEMINI_API_KEY`.
- [ ] Ollama on the Pi: `ollama pull qwen3:1.7b`, confirm `OLLAMA_HOST` reachable.

Open-Meteo needs no key or account.

## Reaching the Pi from a laptop

Decided in `docs/adr/0004-pi-access.md`, and the procedure is
`.claude/skills/using-the-raspberry-pi/SKILL.md`. What is here is the setup on the
laptop — it differs from one machine to the next, which is why it is in this file
and in no tracked source or config (ADR 0004 D4).

- [ ] An `ssh` alias for the Pi in `~/.ssh/config`, with `IdentitiesOnly yes` and the
      key it should use. `ssh -G <alias>` is where `scripts/pi_preflight.py` reads the
      hostname, the user and the key path, so none of the three is written down here.
- [ ] The Pi's host key in `~/.ssh/known_hosts`. The preflight connects with
      `StrictHostKeyChecking=yes` and adds no fingerprint logic of its own — it only
      refuses to fall back to a prompt or to `accept-new`.
- [ ] **A second alias, for off the home network.** The alias above is mDNS and reaches
      nothing off the LAN; a second `Host` entry whose `HostName` is the MagicDNS name
      `rasperypi5.taila0f772.ts.net` does, and `HOME_MONITORING_PI_HOST` points at that one
      for such a session. SSH over the tailnet is sanctioned — ADR 0004 D9, amended under
      #198 — and needs the laptop's tunnel up, which is **off in its normal state**
      (*The tunnel, under #161*).

      ⚠️ **Give that entry `HostKeyAlias rasperypi5.local`.** A host key is trusted per
      hostname, so the same Pi under its tailnet name is an *unknown host* and
      `StrictHostKeyChecking=yes` fails rather than prompting. Measured on 2026-10-07 with
      `ssh-keygen -F`: three entries for `rasperypi5.local`, and **none** for the MagicDNS
      name or for `100.69.36.62`. `HostKeyAlias` points the check at the name that was
      already verified at home, which is better than accepting a fresh fingerprint from a
      network you are not on.
- [ ] Two variables in the shell, **neither of which has a default**:

      | Variable | What it holds |
      |---|---|
      | `HOME_MONITORING_PI_HOST` | the `ssh` alias, for example `rp5` |
      | `HOME_MONITORING_PI_ROOT` | absolute path of the deployment checkout on the Pi |

      `--host` and `--root` override them. They are a developer's shell on a machine
      that is not the Pi, not application configuration, so neither
      `config.example.toml` nor `.env.example` gains a key.
      ⚠️ The checkout path has no default **on purpose**. A wrong guess that failed
      loudly would be tolerable; one that *found something* is not, because a second
      checkout on the Pi would be validated in place of the real one.

- [ ] Run the preflight and keep its output. It is the evidence that it ran, which
      is one of the two signals ADR 0004 D10 asks to be watched:

      ```bash
      uv run python scripts/pi_preflight.py
      ```

      ⚠️ `rasperypi5.local` is mDNS: it resolves at home and nowhere else, so off the home
      network check 1 fails saying so. **That is worked around with the tailnet alias two
      boxes up**, which needs the tunnel switched on first — so the answer off the home
      network is *turn the tunnel on and point `HOME_MONITORING_PI_HOST` at the tailnet
      alias*, never *it already works*.

## The Pi's GitHub credential

The Pi clones and pulls this repository, so it holds a credential for it. What it should
hold is a **read-only deploy key**: repo-scoped by construction, unable to reach the REST
API, and it does not expire, so there is nothing to rotate.

What it held instead, observed on 2026-10-06 with `git -C /srv/home_monitoring remote -v`
and `ls ~/.ssh`: `origin` was already `git@github.com:MichaelWeinhold/home_monitoring.git`,
and `~/.ssh/id_ed25519` was the Pi's **only** private key. So the remote URL was not the
problem and never had been — the problem was that the only identity that URL could
authenticate with belonged to the account. Every step below is run **on the Pi**, as
`michi`, except the GitHub ones. → #120.

**Done on 2026-10-06.** The Pi authenticates to this repository with a read-only deploy
key, fingerprint `SHA256:XdvBXUNC24sRBZAeizylOwl5u3x6MVppLgkrKXBawyE`, registered as deploy
key `165533075` with `read_only=true`, and it is the only key the host holds. The borrowed
account key is gone from both the Pi and GitHub. Both proofs below were run and passed, and
re-run after the account key's registration was deleted — the greeting and the refusal are
unchanged, which is what shows the two credentials were really independent.

- [x] Generate the keypair. **No passphrase**: `git pull` runs non-interactively, and a
      passphrase would need an agent that survives reboots. Done 2026-10-06.

      ```bash
      ssh-keygen -t ed25519 -N '' -C 'home_monitoring deploy (rasperypi5)' \
          -f ~/.ssh/home_monitoring_deploy
      ```

      ⚠️ Generate it **on the Pi**. The first attempt ran in a laptop shell, which put the
      private half on a machine that gets backed up and left the Pi's `IdentityFile`
      pointing at a file that did not exist. It was regenerated on the Pi rather than
      copied over: a key that has lived on two hosts cannot be made to un-live there, and
      `scp` plus a `chmod` is more steps than `ssh-keygen` is.

- [x] Add the **public** half as a deploy key: *Settings → Deploy keys → Add deploy key*
      on this repository, pasting `cat ~/.ssh/home_monitoring_deploy.pub`.
      ⚠️ Leave **Allow write access** unticked. A write-enabled deploy key fetches exactly
      as well as a read-only one, so nothing downstream would ever notice the difference —
      the read-only proof below is the only thing that does. Done 2026-10-06, and readable
      back with `gh api repos/:owner/:repo/keys`.

- [x] Give it a host alias in the Pi's `~/.ssh/config` and point the remote at the alias:

      ```
      Host github-home-monitoring
          HostName github.com
          User git
          IdentityFile ~/.ssh/home_monitoring_deploy
          IdentitiesOnly yes
      ```

      ```bash
      git -C /srv/home_monitoring remote set-url origin \
          git@github-home-monitoring:MichaelWeinhold/home_monitoring.git
      git -C /srv/home_monitoring fetch
      ```

      ⚠️ Not `git config core.sshCommand`, which selects the key just as well. The alias is
      chosen because **it is visible to the observe set**: `git -C <checkout> remote -v` is
      in it and `git config` is not (ADR 0004 D2), so the alias makes the credential in use
      readable by anyone, person or agent, while `core.sshCommand` leaves `remote -v`
      reading exactly as it does today. `IdentitiesOnly yes` is what stops `ssh` offering
      every other key it can find. Done 2026-10-06.

- [x] Prove it is the deploy key and not the account, **before** removing anything:

      ```bash
      ssh -T git@github-home-monitoring
      ```

      It must greet `Hi MichaelWeinhold/home_monitoring!` — a deploy key's greeting names
      the **repository**; the account key's is `Hi MichaelWeinhold!`. That one word is the
      whole difference this section exists for. Exit status 1 is normal: GitHub provides no
      shell. Passed 2026-10-06, verbatim: `Hi MichaelWeinhold/home_monitoring! You've
      successfully authenticated, but GitHub does not provide shell access.`

- [x] ⚠️ **Retire what the first install borrowed.** The clone on 2026-09-30 used
      `~/.ssh/id_ed25519`, which authenticates as the **account** and therefore has write
      access to every repository the account owns — routed in silently by a global
      `url.git@github.com:.insteadof=https://github.com/` in the Pi's git config. A host
      that only ever needs to read one repository should not hold that. Read the rewrite
      before unsetting it, so what was there is recorded:

      ```bash
      git config --global --get-regexp '^url\.' || echo 'no url.* rewrite configured'
      git config --global --unset 'url.git@github.com:.insteadOf'
      rm ~/.ssh/id_ed25519 ~/.ssh/id_ed25519.pub
      ```

      Done 2026-10-06. The rewrite was there, exactly as predicted, and read back as
      `url.git@github.com:.insteadof https://github.com/` before being unset — the first
      time that was confirmed rather than inferred, because the observe set has no entry
      for reading git's global config.

      ⚠️ That `rm` removes the Pi's **only outbound** SSH identity. Before running it,
      what used that key was established rather than guessed: `/srv/home_monitoring` is the
      **only** git checkout on the host, its remote is the alias above, `crontab -l` is
      empty, and no loaded timer pulls anything. So the key's only use was this repository's
      remote, which no longer needs it. Inbound access from the laptop is unaffected — that
      is `~/.ssh/authorized_keys`, a different file, and the preflight passed 7/7 after.

- [x] ⚠️ **Delete the account key's GitHub registration.** Removing the private half from
      the Pi is only half the retirement: the public half stays a registered **account**
      key, so anyone holding a copy of that private key — from a backup, or an image of the
      card — still has write access to every repository the account owns. *Settings → SSH
      and GPG keys*, or:

      ```bash
      gh api -X DELETE user/keys/<id>
      ```

      Done 2026-10-06: `id=138854931`, title `RasperyPi_5`, confirmed by title and id
      before the delete, and the Pi was its only home. Three account keys remained and
      none of them was the Pi's; one of those three went the same way under #137, leaving
      two. Afterwards the deploy key was re-tested — same greeting, same
      refusal — which is the evidence that the Pi's access never depended on the account
      key once the alias was in place.

      This box did not exist until 2026-10-06, when running the section found it missing.
      Nothing above covers it, because the rest of this section is about the Pi and this
      one is about GitHub. **A host credential is retired in two places or it is not
      retired.**

- [x] Prove the deploy key is read-only. Run it **after** the account key is gone, or it
      says nothing about which key answered:

      ```bash
      git -C /srv/home_monitoring push --dry-run origin production
      ```

      The server must **refuse** it. `--dry-run` sends no objects either way, so a pass
      here writes nothing — it is just the bad news, and it means step 2's box was ticked.
      Passed 2026-10-06, verbatim: `ERROR: The key you are authenticating with has been
      marked as read only.`, exit 128.

- [x] Confirm the deploy path still works, which is the only thing the credential is for:
      `git -C /srv/home_monitoring pull`, then `install.sh` as
      `.claude/skills/promoting-to-production/SKILL.md` prescribes, with the `uv` path from
      preflight check 3. Done 2026-10-06: the pull fast-forwarded `8118395..c7cb0ef`
      through the deploy key, and `install.sh` finished with the unit `active/running`,
      `NRestarts=0` **unmoved** across the deploy.

      ⚠️ `install.sh` does `command -v uv`, so a non-interactive `ssh` needs
      `PATH=/home/michi/.local/bin:$PATH` exported ahead of it or it fails at line 51 with
      `uv is not on PATH`. The preflight prints the absolute path; the script still wants
      the directory.

**What this does not cover, and why it is not a reason to leave a box unticked.** The alias
lives in **`michi`'s** `~/.ssh/config`, so it belongs to the operator — who is the only
principal that uses this credential today. Checked on 2026-10-06: `/usr/local/sbin` is empty,
no home-monitoring timer is loaded, and `install.sh` contains no `git` at all. Nothing on the Pi pulls on its own, and nothing pulls
as `root`: the pull happens in the operator's own session, with the operator's key, which is
why the alias living in `michi`'s `~/.ssh/config` is where it belongs. It leaves nothing
above undone.

## Raspberry Pi host

The deployment checkout is **`/srv/home_monitoring`**, owner `michi`, group `briefing`,
mode 750 — the operator pulls and runs `install.sh`, the service user reads, nobody else
gets in. It is deliberately **not** under a home directory: the unit runs as `briefing`,
`/home/michi` is `drwx------`, and a checkout below it is a unit that enables cleanly and
can never start. → #86, and ADR 0004 D3 for the check that now catches it.

**`install.sh` provisions the rest of it**, so this section is short on purpose (#95). It
creates the service account, lets it into the checkout, sets `.env` to
`<owner>:briefing` 640, makes `config.toml` group-readable, creates the state and journal
archive directories with the right owner, and keeps the Python interpreter out of a home directory
by pointing `UV_PYTHON_INSTALL_DIR` at `/opt/uv/python`. ⚠️ That last one is not
cosmetic: this project pins Python 3.12 and Debian 13 ships 3.13, so `uv` downloads its own
interpreter — by default under `~/.local/share/uv/`, where the service account cannot reach
it. The unit then dies with `203/EXEC` at the next restart, which is what happened on
2026-10-01 (#107). What it will **not** do is widen a home directory: given
a checkout it cannot let the service account into, it names the directory that blocks it
and stops. So the boxes below are the two things a script cannot do — put the first copy
of the code and a credential on the machine — and the values only a person can decide.

- [x] `uv` installed for the login user. 0.10.8 at `/home/michi/.local/bin/uv`,
      confirmed on 2026-09-30 under #52. ⚠️ It is **not** on the `PATH` a
      non-interactive `ssh` command gets, so `ssh <alias> 'uv sync'` fails with
      `command not found` while the same line typed into an interactive shell works.
      Use the absolute path `scripts/pi_preflight.py` prints. `install.sh` needs it;
      the running unit does not, because `ExecStart` is `.venv/bin/briefing-agent`.
- [x] Create the deployment checkout and check out `production`. It holds the real
      `config.toml` and `.env` — both gitignored, so `git pull` leaves them alone.
      Done 2026-10-01 under #86:
      ```bash
      sudo install -d -o michi -g michi /srv/home_monitoring
      git clone -b production <this repository> /srv/home_monitoring
      ```
      That path is what `HOME_MONITORING_PI_ROOT` names. The group and the mode did not
      have to be right — `install.sh` set them to `briefing` and 750, and
      `/srv/home_monitoring` is `michi:briefing 750` today. `nobody` cannot traverse it;
      `briefing` can.
- [x] Carry `config.toml` and `.env` over from the old checkout. Done 2026-10-01. `cp -p`
      left `.env` as `michi:michi` 640, which `briefing` could not read, and `install.sh`
      repaired it to `michi:briefing` 640 on the same run — the modes genuinely did not
      have to be right.
- [x] Remove the old checkout at `/home/michi/home_monitoring`. Done 2026-10-01, with
      `HOME_MONITORING_PI_ROOT` repointed at `/srv/home_monitoring`. It is replaced, not
      kept beside the new one — a second checkout on the Pi is exactly what ADR 0004 D4
      refuses to let a default guess at.
- [x] Generate the at-rest key and put it in `.env` as `TOKEN_ENCRYPTION_KEY`. Done
      2026-09-30 with `openssl rand -base64 32` on the Pi, which is what is installed
      there; the value was never displayed.
- [x] Set `latitude` / `longitude` in `config.toml`. Munich, `48.1372, 11.5756`, stands as
      the home location by the operator's choice on 2026-10-10 (#303) — the value already
      on the Pi. Real home coordinates, if they ever replace it, stay out of every tracked
      file.
- [x] Confirm the Pi's timezone matches `[general] timezone` (`Europe/Berlin`). The agent
      logs the timezone it resolved at startup; `timedatectl` is what confirms the host's.
      Confirmed 2026-10-07: `Time zone: Europe/Berlin (CEST, +0200)`, `RTC in local TZ: no`,
      `System clock synchronized: yes`, `NTP service: active`. The RTC running UTC is what
      ADR 0008 D3 writes the wake alarm against.
- [ ] Fit the official RTC backup cell and set `dtparam=rtc_bbat_vchg=3000000` in
      `/boot/firmware/config.txt`. `/sys/class/power_supply/` is empty and no charge voltage is
      set, so there is no cell today, and on 2026-10-07 the RTC was measured coming up at
      `1970-01-01T00:00:14` after an overnight power-off — expected without a cell, and the
      reason this is worth doing. ⚠️ Needed by ADR 0008 only for a schedule to survive a **mains
      cut** — not for the wake itself, which was observed working without a cell on 2026-10-07,
      the RTC having kept correct time across a halt with the PSU live. → *What is known about
      halt and RTC wake, as of 2026-10-07* below.

### What is known about halt and RTC wake, as of 2026-10-07

Needed by ADR 0008. Two separate things, and an earlier version of this section ran them
together and got the conclusion wrong.

**The two commands are permitted and parse.** Run by hand by the operator, at the keyboard,
**about three months before 2026-10-07** — `sudo halt` is in no allowlist and a non-interactive
`ssh` has no terminal for a password, so it is the operator's command and not an agent's:

```bash
echo +900 | sudo tee /sys/class/rtc/rtc0/wakealarm
sudo halt
```

`sudo` accepted both and the driver took the write. ⚠️ **Nobody watched for the wake**, and no
record of that cycle survives — the journal is volatile (#196), so there is nothing left to
read. So this establishes that the commands work in the sense of being accepted, and **nothing
about whether the board wakes.**

**The power cycle of 2026-10-06 was an operator restart, not a wake test.** No alarm was armed.
It is recorded here only because it is the one measurement of what the RTC does across a
power-off, read on 2026-10-07:

```
kernel: rpi-rtc soc@107c000000:rpi_rtc: setting system clock to 1970-01-01T00:00:14 UTC (14)
systemd[1]: System time advanced to timestamp on /var/lib/systemd/timesync/clock: Tue 2026-10-06 23:22:33 CEST
systemd-timesyncd[381]: Timed out waiting for reply from [2a03:4000:2:155:3::2]:123 (2.debian.pool.ntp.org).
systemd-timesyncd[381]: Initial clock synchronization to Wed 2026-10-07 09:20:07 CEST.
```

`/proc/uptime` read `771.47` at 09:32:12 CEST, so the board powered on at about **09:19:21**,
and the previous boot was alive until at least **23:22:33** — ten hours down, by hand at both
ends. `cat /proc/driver/rtc` then showed `alarm_IRQ: no` and `alrm_date: 1970-01-01`, and
`/sys/class/rtc/rtc0/wakealarm` was empty.

Two things follow, and only two:

- **The RTC came up at 14 seconds past the epoch**, so it was not counting while the board was
  down. With no backup cell that is expected for a mains-off period, and it is consistent with
  the board having been switched off at the wall. Whether the RTC survives a *halt with the PSU
  live* — the case ADR 0008 D1 depends on — is still untested.
- ⚠️ **For 46 s after boot the clock read 23:22:33 of the previous evening** before NTP corrected
  it. That one needs no further measurement: it happens on any boot after a power-off. Anything
  deciding whether to halt must check that the clock is synchronised first — ADR 0008 D8.

- [x] **The board woke itself. Run 2026-10-07 at 21:34:34 CEST and it passed**, with the PSU
      connected and switched on for the whole window — the condition the cycle above did not
      control for. ADR 0008 is `Accepted` on the strength of it. To repeat it:

      ```bash
      echo +120 | sudo tee /sys/class/rtc/rtc0/wakealarm
      cat /sys/class/rtc/rtc0/wakealarm
      sudo halt
      ```

      ⚠️ **Interactive `sudo`, at the keyboard, with a password — not `sudo -n`.** An earlier
      revision of this item opened with `sudo -k` and wrote the `tee` as `sudo -n`, which
      conflated this measurement with the allowlist proof in the `BRIEFING_WAKE` item below.
      They are separate tests and this one needs no allowlist entry at all: `sudo -n` can only
      succeed once `BRIEFING_WAKE` is installed, so until then it answers
      `sudo: a password is required` and no alarm is ever armed. Attempted that way first on
      2026-10-07 and it failed exactly so, which is how the two got separated.

      Confirm the second line prints a future epoch before halting — an armed alarm that did not
      take is the one state nothing recovers from. On 2026-10-07 `+120` read back as
      `1791401674`, so the driver resolves the relative form into an absolute epoch itself. Then
      leave the board alone for three minutes.

      What was measured on return, with `date`, `/proc/uptime`, `/proc/driver/rtc`,
      `systemd-analyze` and `timedatectl`:

      | What | Measured |
      |---|---|
      | Kernel start after the alarm fired | ~12.6 s — bootloader and firmware, before uptime begins |
      | Boot | `1.710s` kernel + `12.435s` userspace = 14.146 s |
      | `ssh` answering | 29 s after the alarm epoch |
      | `System clock synchronized` | still `no` at uptime 27 s, `yes` at uptime 51 s |
      | RTC across the halt | kept counting — `rtc_date: 2026-10-07`, correct on return |
      | Alarm afterwards | `alarm_IRQ: no`, `alrm_pending: no`, `wakealarm` empty |

      So the alarm fires, the board powers itself back on, the alarm clears itself, and the RTC
      does hold time across a halt when the PSU stays live — which is the case the mains-off
      cycle above left untested. ⚠️ The clock is **not** reported synchronised for the first
      ~51 s even though the RTC had kept it correctly; anything deciding whether to halt must
      wait for that flag, per ADR 0008 D8. The journal was not the witness and could not be —
      `journalctl --list-boots` showed one boot, as #196 describes.

- [x] **The unit is deployed and ticking, confirmed 2026-10-09 at 10:59 CEST.** `production` at
      `b9a5932`, installed by `install.sh`. `pi-sleep.timer` is `active (waiting)` with
      `NEXT 10:59:00 / LAST 10:58:00`, and `pi-sleep.service` reports `Result=success` with
      `ExecMainStatus=0` — so the `Group=briefing` fix from #258 holds and a capability-less
      root does reach its own checkout. The tick's own lines:

      ```
      {"reason": "/var/lib/briefing-agent/sleep-schedule.json does not exist",
       "event": "no sleep schedule is in effect", "level": "info"}
      {"decision": "outside every sleep window", "event": "staying up", "level": "info"}
      ```

      So four things are now observed in production rather than reasoned: the enactor reads the
      schedule path, an absent file means **never sleep** (ADR 0008 D6), the window evaluation
      runs, and the minutely timer fires. `wakealarm` read back empty and nothing was armed.

- [x] **What `install.sh`'s validation can and cannot say about the schedule, settled under
      #289 on 2026-10-09.** The installer runs `pi-sleep check-config` as the **operator**, and
      `/var/lib/briefing-agent/sleep-schedule.json` belongs to `briefing` — so that read fails
      with `[Errno 13] Permission denied` on every deploy, not now and then. Measured at 21:19
      on `production` `dd78f66`, hours after the window in the next item halted and woke the
      board.

      Until #289 it printed `window      none — the host never sleeps`, because the CLI rendered
      the schedule through the same swallow the enactor uses (ADR 0008 D6's inert default) and
      the reason went into an `info` log line instead. With a window configured that was the
      opposite of the truth, which is the failure that matters: somebody promotes, reads it, and
      is surprised when the board halts that night. It now says what it does not know:

      ```
      window      unknown — /var/lib/briefing-agent/sleep-schedule.json could not be read: [Errno 13] Permission denied: '/var/lib/briefing-agent/sleep-schedule.json'
      now         unknown — the enactor reads that file as root, this reader could not
      ```

      ⚠️ **That is not a reason to stop a deploy, and `install.sh` does not stop.**
      `check-config` still exits `0`: the enactor reads the file correctly as root, and the
      schedule is runtime state that no release contains. What still exits `2` is what a release
      can be wrong about — `[briefing] send_at` unreadable in `config.toml`, or a window that
      covers the briefing. → ADR 0008 D10.

      **Do not widen the file's mode, and do not put the operator in group `briefing`, to make
      the line go away.** That trades who may read platform state for a tidier message. To see
      the window as a person, run the check as root, which needs the operator at the keyboard
      because no `sudo` entry pins it:

      ```bash
      sudo .venv/bin/pi-sleep --config config.toml check-config
      ```

- [x] **`pi-sleep.timer` slept and woke the board on its own, end to end. Done 2026-10-09,
      halted 20:40:00 and back at 20:47:14 CEST**, on `production` `df5adef`. What the
      2026-10-07 item above proved by hand, the deployed unit has now done for itself: an
      absolute epoch it computed from a window a person set in the panel, and `halt` from
      inside its own sandbox as root with an empty `CapabilityBoundingSet`. That was the last
      thing #209 was waiting on.

      Every reading below came off the board, and the one that matters came out of the
      **archived journal of the boot that went to sleep** — which is what #196 bought and the
      reason the 2026-10-07 item could not do this.

      | What | Measured |
      |---|---|
      | Window | Friday **20:40 → 20:47**, written through `/power` — `/config/power` since #313 and #337 — and read back from the form |
      | Ticks before it | ten, each `{"decision": "outside every sleep window", "event": "staying up"}`, `wakealarm` empty throughout |
      | The halt | the 20:40:00 tick: `{"wakes": "2026-10-09T20:47", "event": "halting until the window ends", "level": "warning"}`, then `systemd-logind[725]: The system will halt now!` |
      | The witness | `journal-archive.service` stopped **inside** that halt sequence, so the pre-sleep boot `ff9113e0…29e6` became the third directory under `/var/lib/home-platform-journal` |
      | The alarm | `/proc/driver/rtc` on return: `alrm_time: 18:47:00`, `alrm_date: 2026-10-09` — the UTC epoch the enactor wrote — with `alarm_IRQ: no`, `alrm_pending: no` and `wakealarm` empty, so it fired and cleared itself |
      | Kernel start | **20:47:14** — `/proc/uptime` read `20.90` at `20:47:35`, so 14 s of firmware and bootloader after the alarm, before uptime begins |
      | `ssh` answering | 20:47:34, **34 s** after the alarm epoch. ADR 0008 measured 29 s on 2026-10-07; this host reaches `graphical.target`, which the earlier figure did not have to wait for |
      | Boot | `1.904s` kernel + `15.692s` userspace = `17.596s`, `graphical.target` at 15.506 s |
      | The clock across the halt | the wall clock was **correct at uptime 21 s** while `NTPSynchronized` still read `no`, so the RTC held time across a unit-driven halt with the PSU live — ADR 0008 D1's case, now on the deployed path and not only by hand |
      | First tick back | 20:48:01, `outside every sleep window`; `pi-sleep.service` `Result=success`, `ExecMainStatus=0`, `NRestarts=0` |

      ⚠️ **The window was cleared immediately afterwards** — an empty POST to `/power`, after
      which the form reads back unchecked at the 23:00/06:30 defaults. A window left in place
      halts the board again on its next matching night, and **no deploy clears it**:
      `install.sh` never touches `/var/lib/briefing-agent/sleep-schedule.json`. Clearing it is
      part of running this test, not tidying up after it.

      Both writes were `curl` against `127.0.0.1:8080` on the Pi with a hand-written
      `Tailscale-User-Login: claude-session@home-monitoring` header — the route ADR 0005 D7
      sanctions and the *Load the page over the SSH local forward* item already recorded, with a
      login that names the session rather than borrowing the operator's own
      `MichaelWeinhold@github`:

      ```bash
      curl -X POST -H "Tailscale-User-Login: <login>" \
          --data "enabled=on&day=friday&start=20:40&end=20:47" http://127.0.0.1:8080/power
      curl -X POST -H "Tailscale-User-Login: <login>" --data "" http://127.0.0.1:8080/power
      ```

      Both answered `303` to `/power`. The panel is the only writer of that file in normal use;
      these two lines are what a person clicking Save and then clearing the switch would send.

      ⚠️ **The address moved under #313, and again under #337.** The panel is now the Power
      section of the config page, which reads and writes at `/config/power`; `/power` and
      `/config` both answer a `303` there, and neither takes a `POST`. The two lines above are
      left as they were run on 2026-10-09 — to repeat the test today, post to
      `http://127.0.0.1:8080/config/power` instead, with the same body. Both answer `303` to
      `/config/power`.

      **To repeat it**, the procedure below stands unchanged — and it is worth repeating after
      any change to the enactor, the timer, or the host's boot path.

      ⚠️ **Every acceptance reading comes off the disk, and none of them off the network.** This
      host is Wi-Fi only — Ethernet is not permitted here, so `eth0` stays `DOWN` with
      `carrier=0` and no cable changes it — and `wlan0` drops its own association, so a `ping`
      cannot tell a board that woke from a board that never came back. ADR 0008's "29 s to a
      reachable host" measured a reachable host; on this link that is not the same question.
      → *The link this host is on* below. An earlier revision of this item said to fit an
      Ethernet cable first, which was guidance nobody could follow.

      Preconditions, all of which can be met here: the PSU connected and switched on for the
      whole window; nobody touching the board; `journal-archive.service` `active (exited)`,
      because the boot that goes to sleep is the witness and a volatile journal loses it
      otherwise (#196); and `timedatectl` reading `System clock synchronized: yes` before the
      window opens, since the clock gate holds the enactor off until it does.

      ```bash
      sudo .venv/bin/pi-sleep --config config.toml check-config
      systemctl list-timers pi-sleep.timer
      systemctl is-active journal-archive.service
      ls /var/lib/home-platform-journal
      ```

      `check-config` must print the window it read, the briefing time it read out of
      `config.toml`, and whether the current minute is inside a window. **Write down how many
      boot directories that `ls` listed** — the count before the test is half of the oracle.
      Then write a window that opens two minutes from now and closes five minutes after that —
      through `/config/power`, or by hand into
      `/var/lib/briefing-agent/sleep-schedule.json` as the `briefing` user — note the clock time
      it closes at, and leave the board alone for ten minutes.

      ⚠️ Nothing will happen in the first minute after a boot: the clock gate holds the enactor
      off until `System clock synchronized` reads `yes`, which was uptime 51 s on 2026-10-07,
      and that is ADR 0008 D8 working rather than a fault.

      On return, read these five and nothing else. Each one survives a power cycle, so none of
      them needs the link to have come back:

      | Read | What it establishes |
      |---|---|
      | `cat /proc/uptime` beside `date` | the real boot time, as `date` minus uptime. ⚠️ The only honest reading: journal timestamps and `ExecMainStartTimestamp` are the pre-NTP anchor for the first seconds of a boot, and were measured 8.5 minutes and then 8 hours out on 2026-10-09 (ADR 0010 D2) |
      | `ls /var/lib/home-platform-journal` | one boot directory more than before. The archive is written at every *orderly* shutdown, and a scheduled halt is one |
      | `journalctl --directory=/var/lib/home-platform-journal/<the new boot id> -u pi-sleep.service -n 30` | the enactor's own `{"event": "halting until the window ends", "wakes": …}`, which is the boot that went to sleep saying when it expected to be back |
      | `cat /proc/driver/rtc` and `cat /sys/class/rtc/rtc0/wakealarm` | `alarm_IRQ: no`, `alrm_pending: no`, `wakealarm` empty — the alarm fired and cleared itself |
      | `systemctl show pi-sleep.service -p Result -p ExecMainStatus -p NRestarts` | a clean oneshot on the boot that came back |

      Four outcomes. The first three are what a network oracle confuses, and the fourth is what
      it hides:

      | Outcome | What the disk says | What it is |
      |---|---|---|
      | **Woke on time** | a new archive directory holding `halting until the window ends`, and a real boot time within ~15 s of the `wakes` value in it — the firmware and bootloader take about 12.6 s before uptime begins | **a pass** |
      | **Woke on time, `wlan0` did not reassociate** | identical to the row above, once anybody can read it | **also a pass.** ⚠️ A `ping` calls this a failure and sends somebody to the room for nothing |
      | **Did not wake** | nothing readable until the board is powered on by hand; after that, the new archive directory **is** there with the `wakes` value in it, and the real boot time is the moment the button was pressed, well past it | the one genuinely unrecoverable state. ⚠️ **The recovery is the power button, in that room** — which is why `halt` is in no allowlist |
      | **Never halted** | **no** new archive directory, and the board never went down. Read the live `journalctl -u pi-sleep.service`: one of `the clock is not synchronised`, `outside every sleep window`, `the window would cover the briefing` or `the wake alarm did not take` | not a hardware result at all. The test did not run; fix the schedule or the clock and run it again |

      Rows two and three are the pair that matters, because guessing between them is wrong in
      both directions: calling a dead board a pass hides the only failure this test exists to
      catch, and calling a live board dead costs a trip to the power button. They are
      distinguished by one reading — the real boot time against the `wakes` value in the archived
      journal — and that reading is available on the board itself whether or not the network ever
      came back.

      The 2026-10-09 run landed in the first row, and it was read in that order: the third
      archive directory and the 20:47:14 boot time were the verdict, and `ssh` answering was
      only how they were reached. Had `wlan0` not come back, the same two readings would have
      been waiting on the board.

      ⚠️ A deploy on this host can fail for the link's reasons rather than the release's, and the
      response is not the usual rollback. → *When the Pi went silent, 2026-10-09* below.


### The link this host is on, measured 2026-10-09

⚠️ **Ethernet is not permitted on this network, so the Pi is Wi-Fi only and stays that way.**
`eth0` is `DOWN` with `carrier=0`, and no cable changes that. Anything here that needs to know
whether the board is alive reads the disk rather than the network, which is what the end-to-end
sleep item above is built on.

`wlan0` associates on 5 GHz and the margin is thin. Four readings on 2026-10-09, CEST:

| When | Signal | Quality | Retry discards |
|---|---|---|---|
| 10:42 | −71 dBm | 39/70 | 8 |
| 10:58 | −81 dBm | 29/70 | 0 |
| 11:41 | −76 dBm | 34/70 | 15 |
| 20:05 | −83 dBm | 27/70 | 13, after three minutes of uptime |

At 20:05 the link carried `rx 43.3 / tx 45.0 MBit/s` on channel 36, and
`iw dev wlan0 get power_save` read `on`. On the 11:28 boot `wpa_supplicant` logged two
`CTRL-EVENT-DISCONNECTED` in twelve minutes, both `locally_generated=1` — `reason=0`, then
`reason=3` — so the board gave up the association itself rather than being deauthenticated by
the access point.

⚠️ **This has already cost two real failures.** It left the host unreachable for twenty minutes
on the morning of 2026-10-09, and it failed an `install.sh` run outright on name resolution.
Both are in *When the Pi went silent, 2026-10-09* below.

**Improving the link is deliberately not this platform's business.** A watchdog that restarts
networking, roaming between access points, and turning that `power_save` off are each a change
to the host's network behaviour, each wants its own measurement, and none of them is needed to
make the sleep test answerable. If the link is to be fixed rather than worked around, that is
its own issue. Nothing above assumes the board or the access point can be moved, because
nothing says they can.

### When the Pi went silent, 2026-10-09

Kept because ADR 0004 D2 wants the Pi's state derivable from `production` plus this file, and
because it changed two things: how the sleep test above decides whether a wake worked, and what
a failed `install.sh` can mean here.

**What happened, in CEST.** The board was down overnight from about 01:14, booted at about
09:47:37, was healthy at 10:07 with `restarts=0`, and **stopped answering at about 10:21**. It
was powered and its LED was green throughout. It came back at about 10:40:08.

**It was not a halt and not an address change.** `arp -an` had `192.168.178.25 at (incomplete)`
and `ndp -an` had its global IPv6 `(incomplete)`, so nothing on the segment held either
address — a DHCP lease change would have left the IPv6 SLAAC address answering, and it did not.
`tailscale status` from the laptop read `rasperypi5 … offline, last seen 10m ago`, which
Tailscale learns from the Pi's **own outbound** connection to its coordination server and which
never touches the local network. So the board had lost *all* networking, not merely LAN
reachability. Nothing had been deployed at that point: `pi-sleep.service` and `pi-sleep.timer`
both read `not-found`, no schedule file existed, and `install.sh` had never run — so no code in
this repository could have powered it off or closed a port.

**Probable cause, and why it stays probable.** The only path is `wlan0`, which was reading
**-71 dBm** and **-81 dBm** that morning with retry discards already accumulating.
→ *The link this host is on*, above. The current boot's kernel log carries **no** undervoltage,
no throttling, no I/O error, no hung task, no OOM and no hardware error — the four warnings
present are ordinary Pi 5 boot noise — so a failing PSU or SD card is not supported. A
`brcmfmac` dropout on a marginal link fits every symptom. It cannot be proven, because the
previous boot's journal is gone: `journalctl --list-boots` lists **one** boot under
`Storage=volatile`.

⚠️ **`journal-archive.service` would not have caught this either.** It archives on an
*orderly* shutdown through `ExecStop=`, and a wedge followed by a power cut has no orderly
shutdown. The incident that most needed a record is in the class that fix misses.
→ `docs/adr/0011-journal-archive-at-shutdown.md`.

**The pre-NTP clock skew was observed again, and it is exactly what ADR 0008 D8 guards.** On the
10:40:08 boot, `briefing-agent` and `platform-ui` both recorded
`ExecMainStartTimestamp=10:31:40` at `ExecMainStartTimestampMonotonic=14.5 s` — a wall clock
**8.5 minutes earlier than the boot itself**, because systemd advances the clock to the previous
anchor before NTP corrects it. Read `ExecMainStartTimestampMonotonic` against `/proc/uptime`,
never the wall-clock value, exactly as ADR 0010 D2 says. A minutely enactor tick inside that
window would have evaluated the schedule against 10:31 instead of 10:40, which is why the clock
gate exists and why it must never gain a plausible-clock fallback.

**The first `install.sh` failed on it, and the second succeeded.** Both units are `Type=notify`
since #248, so the agent sends `READY=1` only once Telegram answers. On the first run it did
not:

```
{"error": "ConnectError: [Errno -3] Temporary failure in name resolution", "event": "poll failed"}
{"error": "ConnectError", "event": "telegram did not answer, so the agent is not ready"}
```

`install.sh` stopped at `restart briefing-agent.service`, after every unit file was installed
and the target started but **before** `platform-ui.service` was restarted — so the Pi sat with
new unit files and one old running process. `Restart=on-failure` recovered the agent by itself
on the next attempt (`restart counter is at 1`), and a re-run of `install.sh` with DNS working
completed and reported all five units installed and running, with `NRestarts=0` and
`Result=success` on every one.

⚠️ **So on this host a deploy now depends on name resolution and on Telegram answering.** That
is `Type=notify` working as designed — a unit that cannot reach its conversation adapter is not
ready — but on a `-81 dBm` link it makes `install.sh` fail for reasons that have nothing to do
with the release. Re-running it is the first thing to try, and it is safe: the script is
idempotent. Rolling `production` back, which is what a failed install normally calls for, would
have been the wrong response here.

**Two operator power cycles later the same day, so the archive is accounted for.** Neither was
a fault. The **11:28:15** reboot was `sudo` at the keyboard — `sudo[6019]: session opened for
user root(uid=0) by michi(uid=1000)`, then `systemd-logind[728]: The system will reboot now!` —
and the **11:58:50** power-off was the power key, logged `Power key pressed short` twice and
`The system will power off now!`. The board stayed off until **20:02:26**. Both shutdowns were
orderly, so `journal-archive.service` captured both boots: `/var/lib/home-platform-journal`
holds `0a80…bec0` (10:31:30 → 11:28:16) and `30be…d033` (11:28:45 → 11:58:50), 8 MB each,
owned `root:systemd-journal` at `2750`, and `journalctl --directory=… --list-boots` reads
either as the operator. `/var/log/journal` is still empty. `journal-archive check-config` in
the production profile reported `archived 2 boots, 16777216 bytes` with retention
`14 boots, 256 MB`. That is four of the readings the archive item under *journald settings for
the log views* asks for, on two boots rather than one; its box stays open for the one left —
the Logs page's own count, which needs somebody to look at the UI.

⚠️ **The 20:02 boot showed the skew again, and by eight hours this time.** On the live boot
`journalctl --list-boots` reports a first entry of **11:58:54** — the anchor in
`/var/lib/systemd/timesync/clock`, which is where the previous boot stopped — while
`/proc/uptime` read `156.92` at `20:05:03`, so the kernel started at **20:02:26**. `date` minus
`/proc/uptime` was right, and every wall clock from the first seconds of that boot was wrong by
8 h 3 min. By 20:05 `timedatectl` read `System clock synchronized: yes`, and `pi-sleep.service`
recorded `ExecMainStartTimestamp=20:05:00` against
`ExecMainStartTimestampMonotonic=153.7 s`, which agrees with the uptime arithmetic. Read the
monotonic value, as ADR 0010 D2 says.

### Hand-applied on 2026-09-30, and undone on 2026-10-01

The first install needed three console changes that were in no git history. They are kept
here because ADR 0004 D2 requires the Pi's state to stay derivable from the tip of
`production` plus this file, and the record of a workaround that has been removed is part
of that. **Nothing here needs doing again.**

- [x] `sudo chmod 711 /home/michi` — made the home directory traversable by every account
      on the Pi so `briefing` could reach the checkout inside it. Reverted to `700` on
      2026-10-01 once the checkout moved to `/srv/home_monitoring`;
      `sudo -n -u briefing test -x /home/michi` is false again, which is the condition
      `install.sh` and the preflight now both refuse on.
- [x] `sudo install -d -o briefing -g briefing -m 700 /home/briefing` — `ExecStart` was
      `uv run`, and `uv` wants a cache under `$HOME`; the account is `--no-create-home`,
      so the unit crash-looped on
      `Failed to initialize cache at /home/briefing/.cache/uv`. Directory removed on
      2026-10-01 — the unit starts `.venv/bin/briefing-agent` and needs no `$HOME`.
- [x] `.env` as `michi:briefing` 640 — the one of the three that stays, and it is no
      longer hand-applied: `install.sh` sets it on every run (#95).

## SSH and sudo on the Pi

ADR 0004 D8 recommended this and #59 applies it. Three changes, and **the order is part of
the change** — each one is a console step on a live host with a lockout failure mode.

**All three applied on 2026-10-06.** Nothing below needs doing again; it stays because the Pi's
privilege configuration has to be derivable from this file, and because the order is the part
worth keeping for the next host.

What makes the order safe was measured on 2026-10-01, before anything was applied:

| Measured | Why it matters |
|---|---|
| `passwd -S michi` → `P` | a password exists, so removing passwordless `sudo` leaves `%sudo`'s password-gated `(ALL:ALL) ALL` behind it rather than no `sudo` at all |
| `/etc/sudoers.d/010_pi-nopasswd` holds exactly `michi ALL=(ALL) NOPASSWD: ALL` | one file is the whole of passwordless root, so removing that file is the whole removal |
| `/etc/ssh/sshd_config.d/` is empty, `Include` is line 12, and nothing is uncommented in `sshd_config` | a drop-in wins, and `apt` never has to merge a hand-edited file |
| `passwd -S root` → `L`, and `/root/.ssh/authorized_keys` is 0 bytes | root SSH login is already impossible, so item 3 costs nothing |
| the unit is **`ssh.service`** | not `sshd.service`. A reload aimed at the wrong name succeeds and does nothing |
| `michi` is in `systemd-journal` | `journalctl -u` keeps working without `sudo`, so it needs no allowlist entry |

### 1. The sudoers allowlist

`deploy/systemd/install.sh` and this section change **together** or the deploy breaks. sudoers
matches the exact argument vector, so argument order in the script is load-bearing, every unit
has to be spelled in full — `briefing-agent.service`, never `briefing-agent` — and the checkout
path has to be the real one.
`tests/test_install_allowlist.py` reads both and compares them argument for argument: every
literal token in a `sudo -n` call has to match an entry below in the same position, and only a
token the script cannot resolve — `$ROOT`, `$OWNER`, the staged unit — matches freely. It also pins
the escaped colon below and strips the escape before comparing, because sudoers syntax is not
content. It cannot see the Pi, so the file here is still the only copy that matters, and it
cannot check a target *under* `$ROOT` for the same reason.

`/etc/sudoers.d/020_briefing-deploy`:

```
Cmnd_Alias BRIEFING_USER = /usr/sbin/useradd --system --user-group --no-create-home \
    --shell /usr/sbin/nologin briefing
Cmnd_Alias BRIEFING_REPAIR = /usr/bin/chgrp briefing /srv/home_monitoring, \
    /usr/bin/chmod 750 /srv/home_monitoring, \
    /usr/bin/chown michi\:briefing /srv/home_monitoring/.env, \
    /usr/bin/chmod 640 /srv/home_monitoring/.env, \
    /usr/bin/chgrp briefing /srv/home_monitoring/config.toml, \
    /usr/bin/chmod g+r /srv/home_monitoring/config.toml
Cmnd_Alias BRIEFING_DIRS = /usr/bin/install -d -o briefing -g briefing -m 750 \
    /var/lib/briefing-agent, \
    /usr/bin/install -d -o root -g systemd-journal -m 2750 \
    /var/lib/home-platform-journal
Cmnd_Alias BRIEFING_PYTHON = /usr/bin/install -d -o michi -g briefing -m 750 \
    /opt/uv /opt/uv/python
Cmnd_Alias BRIEFING_UNIT = /usr/bin/install -o root -g root -m 644 \
    /home/michi/.cache/briefing-agent-deploy/briefing-agent.service \
    /etc/systemd/system/briefing-agent.service, \
    /usr/bin/install -o root -g root -m 644 \
    /home/michi/.cache/briefing-agent-deploy/platform-ui.service \
    /etc/systemd/system/platform-ui.service, \
    /usr/bin/install -o root -g root -m 644 \
    /home/michi/.cache/briefing-agent-deploy/platform-notifier.service \
    /etc/systemd/system/platform-notifier.service, \
    /usr/bin/install -o root -g root -m 644 \
    /home/michi/.cache/briefing-agent-deploy/pi-sleep.service \
    /etc/systemd/system/pi-sleep.service, \
    /usr/bin/install -o root -g root -m 644 \
    /home/michi/.cache/briefing-agent-deploy/pi-sleep.timer \
    /etc/systemd/system/pi-sleep.timer, \
    /usr/bin/install -o root -g root -m 644 \
    /home/michi/.cache/briefing-agent-deploy/platform-updates.service \
    /etc/systemd/system/platform-updates.service, \
    /usr/bin/install -o root -g root -m 644 \
    /home/michi/.cache/briefing-agent-deploy/platform-updates.timer \
    /etc/systemd/system/platform-updates.timer, \
    /usr/bin/install -o root -g root -m 644 \
    /home/michi/.cache/briefing-agent-deploy/journal-archive.service \
    /etc/systemd/system/journal-archive.service, \
    /usr/bin/install -o root -g root -m 644 \
    /home/michi/.cache/briefing-agent-deploy/home-monitoring.target \
    /etc/systemd/system/home-monitoring.target
Cmnd_Alias BRIEFING_CTL = /usr/bin/systemctl daemon-reload, \
    /usr/bin/systemctl enable briefing-agent.service, \
    /usr/bin/systemctl reenable briefing-agent.service, \
    /usr/bin/systemctl disable briefing-agent.service, \
    /usr/bin/systemctl start briefing-agent.service, \
    /usr/bin/systemctl stop briefing-agent.service, \
    /usr/bin/systemctl restart briefing-agent.service, \
    /usr/bin/systemctl enable platform-ui.service, \
    /usr/bin/systemctl reenable platform-ui.service, \
    /usr/bin/systemctl disable platform-ui.service, \
    /usr/bin/systemctl start platform-ui.service, \
    /usr/bin/systemctl stop platform-ui.service, \
    /usr/bin/systemctl restart platform-ui.service, \
    /usr/bin/systemctl enable platform-notifier.service, \
    /usr/bin/systemctl reenable platform-notifier.service, \
    /usr/bin/systemctl disable platform-notifier.service, \
    /usr/bin/systemctl start platform-notifier.service, \
    /usr/bin/systemctl stop platform-notifier.service, \
    /usr/bin/systemctl restart platform-notifier.service, \
    /usr/bin/systemctl enable pi-sleep.timer, \
    /usr/bin/systemctl reenable pi-sleep.timer, \
    /usr/bin/systemctl disable pi-sleep.timer, \
    /usr/bin/systemctl start pi-sleep.timer, \
    /usr/bin/systemctl stop pi-sleep.timer, \
    /usr/bin/systemctl restart pi-sleep.timer, \
    /usr/bin/systemctl enable platform-updates.timer, \
    /usr/bin/systemctl reenable platform-updates.timer, \
    /usr/bin/systemctl disable platform-updates.timer, \
    /usr/bin/systemctl start platform-updates.timer, \
    /usr/bin/systemctl stop platform-updates.timer, \
    /usr/bin/systemctl restart platform-updates.timer, \
    /usr/bin/systemctl enable journal-archive.service, \
    /usr/bin/systemctl reenable journal-archive.service, \
    /usr/bin/systemctl disable journal-archive.service, \
    /usr/bin/systemctl start journal-archive.service, \
    /usr/bin/systemctl stop journal-archive.service, \
    /usr/bin/systemctl restart journal-archive.service, \
    /usr/bin/systemctl enable home-monitoring.target, \
    /usr/bin/systemctl reenable home-monitoring.target, \
    /usr/bin/systemctl disable home-monitoring.target, \
    /usr/bin/systemctl start home-monitoring.target, \
    /usr/bin/systemctl stop home-monitoring.target, \
    /usr/bin/systemctl restart home-monitoring.target
Cmnd_Alias BRIEFING_POLKIT = /usr/bin/install -o root -g root -m 644 \
    /home/michi/.cache/briefing-agent-deploy/50-home-monitoring.rules \
    /etc/polkit-1/rules.d/50-home-monitoring.rules
Cmnd_Alias BRIEFING_PROBE = /usr/bin/true, /usr/bin/test
Cmnd_Alias BRIEFING_WAKE = /usr/bin/tee /sys/class/rtc/rtc0/wakealarm

michi ALL=(root) NOPASSWD: BRIEFING_USER, BRIEFING_REPAIR, BRIEFING_DIRS, \
    BRIEFING_PYTHON, BRIEFING_UNIT, BRIEFING_POLKIT, BRIEFING_CTL, BRIEFING_WAKE
michi ALL=(briefing) NOPASSWD: BRIEFING_PROBE
```

`BRIEFING_USER` and `BRIEFING_REPAIR` are there because `install.sh` creates the service
account and repairs the checkout itself rather than asking a person to — #95 and #101, and ADR
0004 D2's amendment for why that is the resolution and not a widening. `BRIEFING_REPAIR` runs on
**every** install after #101, so it is not an optional entry.

Nine things about that file are deliberate:

- **The colon in `chown michi\:briefing` is escaped, because sudoers reserves `:`.** Without
  the backslash `visudo -c -f` refuses the file — `syntax error` at that line and column,
  measured on 2026-10-06 and not predicted — and a file in `/etc/sudoers.d` that does not parse
  takes `sudo` down with it. That is the whole reason the box below validates before installing
  rather than after. The escape is sudoers' own convention and not a quirk of this file: `sudo
  -l` prints `secure_path` with every separator escaped the same way. In `install.sh` the colon
  is a plain one, because a shell argument reserves nothing.
- **The paths are the ones `secure_path` resolves** — `/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin`
  — so `/usr/bin/install` and `/usr/bin/systemctl`, confirmed present on the Pi.
- **`BRIEFING_PROBE` takes no argument restriction and does not need one.** It runs as
  `briefing`, prints nothing and changes nothing: it is how `install.sh` and
  `scripts/pi_preflight.py` ask the kernel what the service user may reach. ADR 0004 D2 says
  this entry must survive the allowlist, or checks 5 and 6 become unaskable.
- **No wildcard on a `systemctl` verb, and none on a unit name.** `systemctl edit` opens an
  editor as root, so the verbs are listed one by one, and each unit name is written out
  beside each verb rather than globbed. `start`, `stop` and `disable` are there
  because the **Change** set in `.claude/skills/using-the-raspberry-pi/SKILL.md` lets an agent
  run them outside `install.sh`. `reenable` is there because `enable` alone cannot move a unit
  between targets: `briefing-agent.service` was `WantedBy=multi-user.target` and is now
  `WantedBy=home-monitoring.target`, and `enable` adds the new symlink without removing the old
  one, which would leave the agent started twice over at boot. → #60.
- **`BRIEFING_UNIT`'s source path is a directory only the operator can write.** `install.sh`
  stages every substituted file in `$HOME/.cache/briefing-agent-deploy` at mode 700, *not*
  in `/tmp`, which is `drwxrwxrwt`. The race is real and not only theoretical: an account that
  creates `/tmp/briefing-agent.service` first can rewrite it between the `sed` that fills it in
  and the `sudo install` that copies it, and root then installs that unit. That the staged path
  is writable by `michi` grants nothing new — anything running as `michi` can already use every
  verb in this file — and what the move buys is that no *other* account can win that race.
- **`BRIEFING_WAKE` is the only entry no deploy uses, and `halt` is deliberately not beside
  it.** Added 2026-10-07 under #18. It arms and clears the RTC wake alarm so that the
  measurement ADR 0008 is waiting on can be repeated without a person at the keyboard; the
  driver takes an integer on that one path and rejects everything else, and a `0` clears it, so
  the whole blast radius is one sysfs file. `halt` is the other half of the documented wake
  recipe and is **not** granted to anybody, because it is the one verb in reach here whose
  failure cannot be undone over the network — the board sits in the low-power state until
  somebody presses the button. ADR 0008 D9 holds the reasoning, and
  `tests/test_install_allowlist.py` asserts that no power-off verb ever appears in this block,
  so the decision does not depend on the next agent having read the ADR.
- **`pi-sleep.timer` has the six verbs and `pi-sleep.service` has none.** The timer is what
  `install.sh` reenables and starts; the unit it triggers is never enabled and never named in this
  file, because `systemctl start pi-sleep.service` arms the alarm and halts the board whenever the
  window is open — a passwordless `halt` by another route, which is exactly what ADR 0008 D9
  refuses. `tests/test_install_allowlist.py` asserts that no `systemctl` verb in this block names
  `pi-sleep.service`, for the same reason the power-off assertion exists: the next agent to edit
  the allowlist is not guaranteed to have read the ADR. To run a tick by hand, stop the timer and
  run the entry point: `sudo .venv/bin/pi-sleep --config config.toml check-config` reports what it
  would do and halts nothing.
- **`BRIEFING_REPAIR` pins the deployment checkout by name**, because sudoers matches a literal
  argument vector and `chmod` with a free argument is root. The cost is a coupling worth
  knowing: **moving the deployment checkout means editing this file too**, or the next deploy
  stops at the first repair verb. `/srv/home_monitoring` is where it is, in the section above.

⚠️ **What this does not buy.** Installing any unit file as root is root-equivalent by nature, so
the allowlist does not stop `michi` escalating — nor is it meant to. It stops a *second* account
doing it, it makes the privileged surface enumerable, and it means an agent holding the SSH key
can no longer run an arbitrary root command. ADR 0004 D10 calls D2 "a sentence, not a lock"; it
is now a sentence plus a lock on these verbs.

⚠️ **And it does not hold while a sudo timestamp is warm.** `010_global-tty` sets
`timestamp_type=global`, so one password typed in any session satisfies `sudo -n` for
*everything* `%sudo`'s `(ALL:ALL) ALL` covers until the timestamp expires — the allowlist is not
consulted at all. Measured on 2026-10-06 at 19:00: `sudo -n /usr/bin/true` as root succeeded,
which no entry above grants, off a password typed minutes earlier in an interactive session. The
consequence is about evidence, not about privilege: **`install.sh` completing proves nothing
about the allowlist unless `sudo -k` ran first**, and the deploy at 18:24 that carried
`platform-ui.service` succeeded that way against a file that did not permit it. Run `sudo -k`
before any install whose point is to prove an entry matches. → #162.

- [x] Draft the file somewhere only you can write — `~/020_briefing-deploy`, **not** `/tmp` —
      then validate it *before* it is in place and install it `root:root` mode `0440`:

      ```bash
      sudo visudo -c -f ~/020_briefing-deploy
      sudo install -o root -g root -m 440 ~/020_briefing-deploy /etc/sudoers.d/020_briefing-deploy
      sudo visudo -c
      ```

      Done on 2026-10-06. The first draft was this file's own block copied verbatim, and
      `visudo -c -f` **refused it** — `syntax error` at the `chown michi:briefing` line, column
      26. Escaping that one colon was the only change; the second draft parsed, and after
      installing it `visudo -c` read all eight files in the set, every one `parsed OK`. The
      installed file is `-r--r----- root root`, 1476 bytes. **The validate-before-install order
      is what turned a bad file into a refused file instead of a Pi with no working `sudo`.**
- [x] Re-install it with the `platform-ui.service` and `home-monitoring.target` entries added
      under #60, by the same validate-before-install route. The deploy stops at the first
      `install` of a unit file otherwise, and `install.sh` and this block change **together** or
      neither is right:

      ```bash
      sudo visudo -c -f ~/020_briefing-deploy
      sudo install -o root -g root -m 440 ~/020_briefing-deploy /etc/sudoers.d/020_briefing-deploy
      sudo visudo -c
      ```

      Done on 2026-10-06, before the promotion that carried the new units. This time the block
      was copied with the colon already escaped and `visudo -c -f` answered
      `/home/michi/020_briefing-deploy: parsed OK` on the first draft; after installing it
      `visudo -c` read seven files, every one `parsed OK`. The deploy that followed used
      `reenable` and the two new `install` targets, and sudo refused none of them.
- [x] Re-install it with the `BRIEFING_WAKE` entry added under #18, by the same
      validate-before-install route. No deploy needs this entry, so nothing broke while it was
      missing, and the wake measurement above did not need it either — that one ran with an
      interactive password. What this entry buys is arming the alarm **without a person at the
      keyboard**, which is what makes the measurement repeatable and what ADR 0008 D9 grants it
      for:

      ```bash
      sudo visudo -c -f ~/020_briefing-deploy
      sudo install -o root -g root -m 440 ~/020_briefing-deploy /etc/sudoers.d/020_briefing-deploy
      sudo visudo -c
      sudo -k
      sudo -n /usr/bin/tee /sys/class/rtc/rtc0/wakealarm </dev/null
      ```

      **Done 2026-10-07 at 21:53.** `visudo -c -f` parsed the draft, `visudo -c` then read seven
      files and every one answered `parsed OK`, and the live file is 2577 bytes,
      `-r--r----- root:root`. The draft was diffed against the block above before installing and
      differed by exactly the two `BRIEFING_WAKE` lines, so nothing else moved with it.

      ⚠️ The last two lines are the proof, not decoration: `sudo -k` first, or `010_global-tty`'s
      warm timestamp satisfies `sudo -n` for everything and the allowlist is never consulted.
      → #162, and the paragraph above. Proven twice here — the `sudo -n` returned silently where
      it had answered `sudo: a password is required` before the install, and `sudo -n -l` resolves
      `/usr/bin/tee /sys/class/rtc/rtc0/wakealarm` in the NOPASSWD set. The `</dev/null` arms
      nothing; `/sys/class/rtc/rtc0/wakealarm` was read back empty and `alarm_IRQ: no`
      afterwards.

      ⚠️ **This did not happen, and `sudo -n -l` is what says so.** Read on 2026-10-06 at
      19:00, the live file is 1476 bytes with mtime `18:22:54` — the first draft's byte count —
      and the resolved list carries no `platform-ui.service`, no `home-monitoring.target` and
      no `reenable` verb. The deploy recorded above succeeded on a warm sudo timestamp, not on
      these entries, which is the warning two paragraphs up. The re-install is **owed**, and
      #162 is the pass that pays it: its block is this one with `/var/log/briefing-agent`
      dropped, so one validate-before-install reaches the right state rather than two.
- [x] Re-install it with the #60 entries this file already claims **and**
      `/var/log/briefing-agent` dropped from `BRIEFING_DIRS`, in that one pass. **Produce the
      draft from the block above rather than by hand** — the paragraph below is what
      hand-copying cost — and never from a draft already sitting in `$HOME`:

      ```bash
      sudo visudo -c -f ~/020_briefing-deploy
      sudo install -o root -g root -m 440 ~/020_briefing-deploy /etc/sudoers.d/020_briefing-deploy
      sudo visudo -c
      sudo -n -l
      ```

      `sudo -n -l` last, because it is the only step that reports what the kernel resolved
      rather than what was written. `visudo -c -f` does **not** stand in for it: it checks
      syntax, and nothing in this sequence checks staleness.

      **The sudoers file and `install.sh` are one change in two places, and sudoers matching is
      exact in both directions.** The narrowed `BRIEFING_DIRS` does not permit the longer
      `install -d … "$STATE_DIR" "$LOG_DIR"` the pre-#162 script sends, and the narrowed script
      matches no entry in the pre-#162 file. So **no deploy succeeds between this pass and the
      pull that brings the narrowed script**, in either order, and nothing runs `install.sh` in
      that window. What makes the window acceptable rather than absent is where it breaks:
      `install -d` runs before any unit is staged or installed, so a refusal there leaves
      systemd untouched. Both promotions — #158's and #162's — land after this pass; until
      #158's does, the unit still carries
      `StandardOutput=append:/var/log/briefing-agent/agent.log`.

      Done on 2026-10-06, and `sudo -n -l` is the evidence rather than the install completing.
      The installed file is `-r--r----- root root`, **2492 bytes**, mtime `19:34` — not the
      1476 of the first draft, and that byte count is the measurement the warning above was
      missing. The draft was generated from this file's own block, `visudo -c -f` answered
      `/home/michi/020_briefing-deploy: parsed OK`, and after installing it `visudo -c` read
      seven files, every one `parsed OK`.

      The resolved list matches the block above command-for-command: **31** `(root)` entries in
      the same order, `platform-ui.service` and `home-monitoring.target` each carrying its
      `install` plus all six `systemctl` verbs, `reenable` present for all three units, and
      `BRIEFING_DIRS` naming `/var/lib/briefing-agent` **alone**. `(briefing) NOPASSWD:
      /usr/bin/true, /usr/bin/test` is unchanged. The deploy in the box below then ran on a
      cleared timestamp, which is the other half of the proof.
- [x] Remove the directory itself, **after** the promotion that carries #162 and a deploy that
      completed, with `sudo -k` run first. It is outside the allowlist and takes a password:

      ```bash
      sudo -k
      /srv/home_monitoring/deploy/systemd/install.sh
      sudo rm -rf /var/log/briefing-agent
      ls -d /var/log/briefing-agent
      ```

      `rm -rf` on a directory the agent no longer opens, so nothing is lost but the stale
      `agent.log`; `ls` is the evidence it is absent. Record the output here. **`after` is the
      load-bearing word**, and the paragraph below is what it cost the one time these two boxes
      were read as a single block to paste.

      ⚠️ **First attempt, 2026-10-06 19:20 — stale draft, refused install, early `rm`.** Both
      boxes above were run in one sitting, neither completed, and nothing in a tracked file
      would have said so:

      - `~/020_briefing-deploy` was **the first draft**, 1476 bytes, mtime `11:44` that day,
        with no `platform-ui`, no `home-monitoring.target`, no `reenable`, and
        `/var/log/briefing-agent` still in `BRIEFING_DIRS`. `visudo -c -f` answered `parsed OK`
        and `sudo install` copied the old file over the old file — same 1476 bytes, mtime
        `19:20:39`. **The 18:22 re-install recorded in the box above copied this same file**,
        which is how the device came to lack entries this document said it had. The command ran
        every time; the content was never updated.
      - `install.sh` then failed with `sudo: a password is required` on the
        `home-monitoring.target` install — the first entry the stale file lacks, now that
        `sudo -k` had cleared the warm timestamp that had been covering for it. It failed
        before any unit file was replaced, so systemd's state was untouched.
      - `sudo rm -rf /var/log/briefing-agent` ran anyway, **before** that failed deploy rather
        than after a completed one. The deployed unit at `932b665` still appends to
        `agent.log`, so from that moment the next start of `briefing-agent.service` could not
        create its output file. Nothing had restarted yet — both units `active`,
        `NRestarts=0`, `ExecMainStartTimestamp=18:24:53` — so the running process still held
        the unlinked inode and the breakage was latent rather than visible.

      The draft was replaced at 19:23 with one generated from this file's own block — 2492
      bytes, `platform-ui` and `home-monitoring.target` eight times each, three `reenable`
      verbs, the colon escaped, no `/var/log` — which is why the box above now says to produce
      it that way. → #165.

      Done on 2026-10-06 — in the wrong order, with the intended end state. `production` took
      #162 as merge commit `5593614`, `/srv/home_monitoring` pulled clean to that tip, and
      `install.sh` ran to completion after `sudo -k`, ending `home-monitoring.target,
      briefing-agent.service and platform-ui.service installed from /srv/home_monitoring and
      running`. Both units came up at `22:20:04 CEST` with `NRestarts=0`, `ActiveState=active`,
      `SubState=running` and `enabled`, and `home-monitoring.target` `active` and `enabled`.
      That install is also the first on this Pi whose success means something: the timestamp
      was cleared first, so the allowlist entries carried it rather than a warm password.

      `ls -d /var/log/briefing-agent` answers `ls: cannot access '/var/log/briefing-agent': No
      such file or directory`, and `systemctl cat briefing-agent.service` carries
      `ReadWritePaths=/var/lib/briefing-agent` and **no** `StandardOutput=append:` line. The
      journal carries the structlog JSON directly. → #173 for the one warning it did show.

      **No `rm` was run in this pass; the directory was already gone.** The early `rm -rf` in
      the warning above took effect at 19:20 even though the install it was paired with was
      refused, so the removal came before the promotion and the deploy instead of after them.
      The latent breakage that warning describes never surfaced — the unit that would have
      failed to create `agent.log` was replaced by the one that never opens it, in the same
      `install.sh` run that restarted it. **The order was wrong and the outcome is right,
      which is not the same as the order not having mattered**: between 19:20 and 22:20 any
      restart of the old unit would have failed, and nothing was holding one back.
- [x] **Done 2026-10-09 at 10:56.** Re-installed with the two `pi-sleep` unit installs and the
      six `pi-sleep.timer` verbs added under #209, by the validate-before-install route below,
      and **before** the deploy that carries them. `install.sh` installs two unit files and reenables and starts
      the timer, so a deploy against the current file stops at the first `install` of
      `pi-sleep.service` — after the units have been staged and before any of them is in place.
      Produce the draft from the block above rather than by hand:

      ```bash
      sudo visudo -c -f ~/020_briefing-deploy
      sudo install -o root -g root -m 440 ~/020_briefing-deploy /etc/sudoers.d/020_briefing-deploy
      sudo visudo -c
      sudo -k
      sudo -n -l | grep pi-sleep
      ```

      The last two lines are the proof and not decoration, for the reason two paragraphs up: a
      warm timestamp satisfies `sudo -n` whatever the file says. The resolved list must carry the
      two `install` targets and the six `pi-sleep.timer` verbs, and **no** line naming
      `pi-sleep.service` after a `systemctl` verb.

      **What was measured.** The draft was produced from the block above rather than by hand,
      and it is byte-identical to that block at both `87b3421` and `b9a5932`: **3780 bytes**,
      `sha256` beginning `c6a2e89429292c6a`. `visudo -c -f` parsed the draft, `visudo -c` then
      read every file in the set as `parsed OK`, and the live file is
      `-r--r----- root root 3780`. After `sudo -k` — so the allowlist and not a warm timestamp
      is what answers — `sudo -n -l` resolved all six unit installs, the
      `install -d -o root -g systemd-journal -m 2750 /var/lib/home-platform-journal`, six verbs
      each for `pi-sleep.timer` and `journal-archive.service`,
      `/usr/bin/tee /sys/class/rtc/rtc0/wakealarm`, and **no** `systemctl` verb naming
      `pi-sleep.service` and **no** `halt`, `poweroff`, `reboot` or `shutdown` anywhere.
      `%sudo`'s `(ALL : ALL) ALL` is still in the resolved list and carries no `NOPASSWD`, so
      `sudo -n` remains gated by this file — which is the state section 2 below left on
      purpose.
- [x] **Settled by the same 2026-10-09 10:56 reinstall as the item above**, which is what that
      item's last paragraph says should happen. Re-installed with what #196 added, by the same
      route and **before** the deploy that carries it. #196 added the `install -d` of `/var/lib/home-platform-journal` in
      `BRIEFING_DIRS`, the `journal-archive.service` install in `BRIEFING_UNIT`, and its six
      verbs in `BRIEFING_CTL`. A deploy against the older file stops at that `install -d`,
      before any unit is staged. If both this item and the one above are still open, one
      reinstall from the current block settles both. `sudo -n -l | grep journal` must then show
      the directory, the unit install and the six verbs. Unlike `pi-sleep.service`, this unit
      may be started and stopped by hand. A stop runs one archive and nothing worse, which
      `docs/adr/0011-journal-archive-at-shutdown.md` D2 relies on.

      Confirmed in the same `sudo -n -l` read: the directory, the unit install and the six
      verbs are all resolved. After the deploy, `journal-archive check-config` reports
      `archive /var/lib/home-platform-journal`, `retention 14 boots, 256 MB` and
      `archived 0 boots, 0 bytes`, and the unit is `active (exited)` with `Result=success` —
      which is `RemainAfterExit=yes` doing its job, because the work is in `ExecStop=`.
- [x] Re-install it with `BRIEFING_POLKIT`, added under #249, by the same route and **before**
      the promotion that carries it. A deploy against the older file stops at that `install`,
      after every unit is in place and before `daemon-reload`. `sudo -n -l | grep polkit` must
      then show exactly one entry: the staged `50-home-monitoring.rules` into
      `/etc/polkit-1/rules.d/`, mode `644`, owner root. Then, after the deploy, the proof that the
      file installed is the one ADR 0010 D4 measured — the same `pkcheck` matrix, asked for a
      process in `platform-ui.service` itself rather than a probe:

      ```bash
      PID=$(systemctl show -p MainPID --value platform-ui.service)
      for pair in "briefing-agent.service start" "briefing-agent.service stop" \
                  "briefing-agent.service restart" "platform-ui.service restart" \
                  "platform-ui.service stop" "mosquitto.service stop"; do
          set -- $pair
          sudo pkcheck --action-id org.freedesktop.systemd1.manage-units --process "$PID" \
              --detail unit "$1" --detail verb "$2" >/dev/null 2>&1
          echo "$1 $2 $?"
      done
      ```

      Exit `0` for the first four and `2` (a challenge) for the last two is the pass — #249's
      *Done when*. polkit answers a question about another account's process only to root, so
      the `sudo` is the operator's own password and not an allowlist entry.

      **Done on 2026-10-09**, by one reinstall from the block at the tip of `main`, which also
      settles the item below. `visudo -c -f` on the draft and `visudo -c` on the set both read
      `parsed OK`, and the resolved list showed the polkit `install` and the notifier's seven
      entries. A diff of the live file against the block afterwards matched all 56 entries, with
      none missing and none extra. Then promotion `df5adef` was deployed, and the matrix was run
      as written above against `platform-ui.service`'s own `MainPID`:

      ```
      briefing-agent.service start 0
      briefing-agent.service stop 0
      briefing-agent.service restart 0
      platform-ui.service restart 0
      platform-ui.service stop 2
      mosquitto.service stop 2
      ```
- [x] Re-install it with the `platform-notifier.service` install and its six verbs, added under
      #251, by the same route and **before** the promotion that carries them. If the item above
      is still open, one reinstall from the current block settles both. `sudo -n -l | grep
      notifier` must then show the unit install and the six verbs. Settled by the reinstall in
      the item above.
- [x] **Before that promotion, `PLATFORM_BOT_TOKEN` and `PLATFORM_CHAT_ID` are in the Pi's
      `.env`**, beside `MQTT_USERNAME` and `MQTT_PASSWORD`. `install.sh` runs `platform-notifier
      check-config` under the production profile and stops there if either is missing, so a
      missing one is found before any unit is staged rather than as a unit that cannot start.
      Edit the file by hand on the Pi, never print it, and confirm with the check itself:
      `HOME_PLATFORM_PROFILE=production uv run --frozen platform-notifier --env-file .env
      check-config` prints the chat ID and the token's **length** only. After the deploy,
      #251's *Done when*: `systemctl show -p ActiveState,SubState,NRestarts
      platform-notifier.service` reads `active`, `running`, `0`, and a notification published on
      `home/notify/telegram` arrives in the platform chat.

      **Done on 2026-10-09.** Both keys were added by hand. The deploy of `df5adef` went past
      `install.sh`'s `check-config` and ended with `home-monitoring.target, briefing-agent.service,
      platform-ui.service, platform-notifier.service, pi-sleep.timer and journal-archive.service
      installed … and running`. Read back afterwards: `briefing-agent`, `platform-ui` and
      `platform-notifier` were all `Type=notify`, `active`, `running`, `NRestarts=0`;
      `pi-sleep.timer` was `active (waiting)` and `journal-archive` `active (exited)`. The two
      dashboard messages in the item below reached the platform chat through the notifier.
- [x] After the promotion that carries #250, and with both boxes above done: **stop** and then
      **start** `briefing-agent.service` from the dashboard, over the tunnel. Each appears under
      *Recent actions* as `done` with the state read back, each arrives in the platform chat —
      which is also #251's message — and `systemctl show -p ActiveState,NRestarts
      briefing-agent.service` reads `active` again afterwards. That is #250's *Done when* for
      the stop. For the forged request: the UI refuses a `mosquitto.service` stop itself and
      audits it as `refused` before `systemctl` sees it, which `tests/test_ui_control.py` holds;
      that polkit refuses it as well is the `mosquitto.service stop` line of the `pkcheck`
      matrix above, so it is read from there rather than provoked through the page.

      **Done on 2026-10-09.** Two actions from the dashboard reached the platform chat, each
      one `Asked by MichaelWeinhold@github from the platform UI`: `🔵 start
      briefing-agent.service: done … systemd now reads active` at 09:45, then `🟠 stop
      briefing-agent.service: done … systemd now reads inactive` at 09:46. The times are the
      ones the messages carry. They came in the opposite order to the one asked for, so the stop
      came last. The Pi then went offline on both the LAN and the tailnet. The current boot's
      first journal entry carries `11:58:54`, a wall-clock time from before NTP. At 20:05, three
      minutes after it was back up, `briefing-agent`, `platform-ui` and `platform-notifier` all
      read `active`, `running`, `NRestarts=0`. briefing-agent was `active` again because it is
      enabled and started at boot, not because of a third press on the dashboard. A start and
      a stop from the page had each already been shown to work.

- [x] Re-install it with the two `platform-updates` entries added under #302, by the same
      validate-before-install route, **before** the promotion that carries the new units.
      `install.sh` stops at the first `install` of a unit file otherwise, and the block above
      and the script change **together** or neither is right. The new entries are two
      `BRIEFING_UNIT` sources — `platform-updates.service` and `platform-updates.timer` — and
      the six `BRIEFING_CTL` verbs for `platform-updates.timer`. As with `pi-sleep`, the
      **timer** carries the verbs and the service carries none: it is triggered, never enabled.

      ```bash
      sudo visudo -c -f ~/020_briefing-deploy
      sudo install -o root -g root -m 440 ~/020_briefing-deploy /etc/sudoers.d/020_briefing-deploy
      sudo visudo -c
      sudo -k
      ```

      Run `sudo -k` last, so the deploy that follows proves the entries match rather than
      riding a warm timestamp — the ⚠️ above is why that matters. Record the output here.

      **Applied on 2026-10-11 at 13:44.** The staged copy was written from the authoritative
      block above rather than pasted — 5191 bytes, `md5 f1cda139f42975dc95975b83c8293f12`, and
      its diff against the pre-#321 block is exactly the two `BRIEFING_UNIT` sources and the
      six `BRIEFING_CTL` verbs, nothing else. All four commands, in order:

      ```
      /home/michi/020_briefing-deploy: parsed OK
      /etc/sudoers: parsed OK
      /etc/sudoers.d/010_at-export: parsed OK
      /etc/sudoers.d/010_dpkg-threads: parsed OK
      /etc/sudoers.d/010_global-tty: parsed OK
      /etc/sudoers.d/010_proxy: parsed OK
      /etc/sudoers.d/020_briefing-deploy: parsed OK
      /etc/sudoers.d/README: parsed OK
      ```

      The installed file is `-r--r----- 1 root root 5191`, and `sudo -n ls` afterwards answered
      "a password is required", so the timestamp was cold for the deploy that followed. The two
      `install.sh` runs that evening both got past the unit-file installs, which is the entries
      being right rather than being present.

### 2. Removing blanket passwordless root

This is the half that can lock the deploy path out, so each step ends in evidence.

**What counts as a healthy deploy here, because `install.sh`'s own gate was not enough.** When
this section was applied, that gate was `sleep 3` and then `systemctl is-active --quiet`, which
samples once: a unit that reaches `active` and dies at second four passes it. Since #248 every
long-running unit is `Type=notify` and `install.sh`'s `systemctl restart` waits for `READY=1`,
which is readiness rather than liveness. A unit can still fail after it was ready, so the
evidence for every deploy below is `NRestarts`, read before and after:

```bash
systemctl show -p ActiveState,SubState,NRestarts briefing-agent.service
```

`ActiveState=active`, `SubState=running`, and an `NRestarts` that has **not moved** is the pass.
A climbing number is a crash loop whatever `is-active` says a moment later.

- [x] **The unit has to be healthy before any of this starts.** `NRestarts` steady and
      `active/running` — hardening applied to a crash-looping unit removes the fallback at the
      moment the deploy path's output stops being interpretable, because a failed deploy could
      then be the allowlist, the unit's own fault, or both. On 2026-10-01 this was #107, and the
      first attempt at these steps waited on it.
      Read on 2026-10-06 before anything was touched: `NRestarts=0`, `ActiveState=active`,
      `SubState=running`, `ExecMainStartTimestamp=Tue 2026-10-06 11:07:36 CEST`. The host had
      been up 2:08 at the time, so that timestamp is the boot and not a restart.
- [x] **Promote first.** The new `install.sh` has to be on the Pi before the allowlist is the
      only privilege, so this section cannot be applied until #59 is on `production`.
      Already satisfied on 2026-10-06, checked rather than assumed: `production` was at
      `c7cb0ef`, the Pi's checkout was clean at `c7cb0ef`, and
      `git diff production..main -- deploy/ src/ scripts/` was empty — the `sudo -n` script and
      the `$HOME/.cache` staging path had landed on `production` in an earlier promotion. The
      only thing `main` held ahead of `production` was documentation, so nothing had to be
      promoted *for this section*.
- [x] Deploy once with `010_pi-nopasswd` still in place, and take the `NRestarts` reading above.
      This proves the new staging path works while blanket `sudo` is still there to fall back on.
      Run on 2026-10-06: the install ended `briefing-agent.service installed from
      /srv/home_monitoring and running`, with `NRestarts=0` both before and after and the start
      timestamp moving to `11:45:16 CEST`.
- [x] Deploy again with `020_briefing-deploy` installed. Nothing has been taken away yet, so a
      failure here is the allowlist being wrong rather than missing.
      ⚠️ **Satisfied by the same deploy, and the reason belongs here.** On 2026-10-06 the
      allowlist was installed *before* the first deploy, which collapses these two boxes into
      one: while `010_pi-nopasswd` grants `NOPASSWD: ALL`, an added entry can permit something
      and can deny nothing, so the two configurations cannot produce different outcomes.
      `sudo -l` printed all three entries side by side and the deploy under them passed. The
      box below is what actually distinguishes them, because it is the only one where something
      is taken away. **Keep the original order anyway** — it costs one deploy and it is what
      tells a staging-path failure apart from an allowlist failure on a host where the deploy
      does not pass first time.
- [x] `sudo rm /etc/sudoers.d/010_pi-nopasswd`, then deploy a third time **and** run
      `uv run python scripts/pi_preflight.py`. Both green, with `NRestarts` unmoved, is what
      "applied" means.
      ⚠️ Keep a session with working `sudo` open until both are green. Undoing it is
      `sudo visudo -f /etc/sudoers.d/010_pi-nopasswd` and typing the password — `michi` is in
      `%sudo`, so password-gated `sudo` survives this step by design.

      Done on 2026-10-06, and this is what "applied" rests on. `sudo -l` afterwards printed
      three things: `(ALL : ALL) ALL` from `%sudo`, the `(root) NOPASSWD:` allowlist, and
      `(briefing) NOPASSWD: /usr/bin/true, /usr/bin/test`. `(ALL) NOPASSWD: ALL` was gone. The
      third deploy then completed with `NRestarts=0` unmoved and the start timestamp at
      `11:45:46 CEST`, and `scripts/pi_preflight.py` came back **7/7 green** — which is the
      check that 2b landed, because its gate is `sudo -n -u briefing true` and that verb is in
      the allowlist. Checks 5 and 6 would read `unaskable sudo` under the old gate.

### 3. `PasswordAuthentication no`, and `PermitRootLogin no`

Item 3 of ADR 0004 D8 was a question about the household rather than about this repository.
**Decided `no` on 2026-10-01 under #59**, on the evidence in the table above: root's password is
locked, its `authorized_keys` is empty, and there is one human account, so it is free today and
it stops a key dropped into `/root/.ssh` later from becoming a login. Cockpit is unaffected —
it authenticates through PAM, not `sshd`. → #64.

`/etc/ssh/sshd_config.d/10-hardening.conf`:

```
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin no
```

`KbdInteractiveAuthentication no` is already the effective value and is written down anyway:
with `UsePAM yes`, keyboard-interactive is the second route a password can take into `sshd`, and
turning off only `PasswordAuthentication` is the usual way to leave it open.

⚠️ **This section is the operator's, and section 2 is what makes it so.** None of `install`,
`sshd -t` or `systemctl reload ssh` on `ssh.service` is in the allowlist — nor should any of
them be, since `ssh.service` is not a platform unit — so once `010_pi-nopasswd` is gone they
need the password, and a non-interactive `ssh` command has no terminal to type one into.
Measured on 2026-10-06 rather than assumed: `sudo -n sshd -t` returns
`sudo: a password is required`, exit 1. So an agent can prepare this step and cannot run it,
which is the intended effect of the order these three sections are in and not a snag in it.

- [x] ⚠️ Confirm key login works from **every** machine that needs it, before applying.
      **Answered by the operator on 2026-10-06: no other machine has access to the Pi, or is
      meant to, yet.** That is a statement about the household and not an observation, which is
      the only form an answer to this box can take — and it agrees with what the host shows.
      Measured on 2026-10-06, as far as one laptop can measure it: the Pi's
      `~/.ssh/authorized_keys` holds **exactly one key**, fingerprint
      `SHA256:Bgh3DlG5HTqwkE62X2dsg/eUeu9VhH46QXXkLZXKNf8` commented `michi@raspberrypi`, and
      it is the same fingerprint as this laptop's `~/.ssh/id_ed25519_rpi.pub`. `/home` holds
      one directory, so no second account has keys either. **That makes this box the opposite
      of a formality:** any other machine reaching the Pi over SSH today is authenticating with
      a password, and it stops working the moment the drop-in is installed. Whether such a
      machine exists is the operator's knowledge and cannot be read off the host — which is why
      this box could not be closed from here. If the answer ever turns out to be wrong the
      fallback is the physical console, which `sshd` does not gate: `who` showed `seat0` and
      `tty1` sessions alongside the `sshd` one.
- [x] Install the drop-in, `sudo sshd -t` to validate the whole configuration, then
      `sudo systemctl reload ssh` — the unit is `ssh.service`. ⚠️ Keep the current session open
      and log in from a **second** one before closing the first.

      The file is **staged and ready** at `~/10-hardening.conf` on the Pi, 77 bytes,
      `md5 8899386d4501e0ac547a53a84f5a33b8`, extracted from the block above rather than
      retyped. So the remaining step is three commands with the password:

      ```bash
      sudo install -o root -g root -m 644 ~/10-hardening.conf /etc/ssh/sshd_config.d/10-hardening.conf
      sudo sshd -t
      sudo systemctl reload ssh
      ```

      ⚠️ **`sshd -t` before the reload, not after.** It validates the whole configuration
      including the new drop-in, and a `reload` on a configuration `sshd` rejects leaves the
      running daemon on the old one — which looks like success until the next restart. Validate
      first and the bad file is refused while every route in is still open.

      Run by the operator on 2026-10-06. The installed file is `root:root` mode `644`, 77
      bytes, `md5 8899386d4501e0ac547a53a84f5a33b8` — the same digest as the staged copy, so
      what `sshd` reads is byte-identical to the block above and not a retyping of it.
- [x] Confirm, which is also the evidence:
      ```bash
      sudo sshd -T | grep -E '^(passwordauthentication|permitrootlogin|kbdinteractiveauthentication) '
      ```

      ```
      permitrootlogin no
      passwordauthentication no
      kbdinteractiveauthentication no
      ```

      All three on 2026-10-06. **And one check the procedure did not ask for, which is worth
      more than the three above:** `sshd -T` reports the configuration the daemon parsed, not
      the authentications it will accept. Asking the server directly settles that —

      ```bash
      ssh -o BatchMode=yes -o PreferredAuthentications=password -o PubkeyAuthentication=no rp5 true
      # michi@rasperypi5.local: Permission denied (publickey).
      # exit 255
      ```

      `publickey` is the only method the server names, so password authentication is refused
      rather than merely switched off in a file. Key login was proved by the same connection
      that read all of this, and `scripts/pi_preflight.py` was **7/7** immediately afterwards
      with `NRestarts=0` — the reload cost the running unit nothing.

### What stops being passwordless, and is accepted rather than fixed

- `sudo ss -tlnp` is in the observe set and starts asking for a password. Plain `ss -tln` still
  lists the ports and silently omits the process names; the person types a password when the
  names matter. No allowlist entry for it.
- Cockpit may begin prompting where it did not. → #64.
- Every remaining console step in this file — `chmod 700 /home/michi`, the `/srv` clone,
  removing `/home/briefing`, `mosquitto_passwd` and the broker's `conf.d` listener file —
  needs the password now. None of them is **denied**: `michi` is in `%sudo`, so
  `(ALL:ALL) ALL` survives behind a password and only the deploy path is passwordless. That
  is the intended effect.
- **A new platform unit needs a new line in `BRIEFING_CTL`**, or it cannot be started through
  the deploy path. Every unit since `platform-ui.service` has needed one.

### polkit, measured under #7 on 2026-10-09

ADR 0010 D4 grants `briefing` start, stop and restart on platform units through a polkit rule.
This is the measurement it was accepted on. **Nothing was left installed**: the rule file was in
place for the length of one script run and removed by the same script. It was installed for
real under #249, through `install.sh` — the `BRIEFING_POLKIT` item in section 1 above.

**Read-only, run over the non-interactive `ssh`:**

```bash
dpkg-query -W polkitd pkexec libpolkit-gobject-1-0
pkaction --version
systemctl is-active polkit.service
pkaction --action-id org.freedesktop.systemd1.manage-units --verbose | grep implicit
grep -h -A1 addAdminRule /usr/share/polkit-1/rules.d/50-default.rules
getent group sudo
id briefing
```

```
libpolkit-gobject-1-0:arm64	126-2
pkexec	126-2
polkitd	126-2
pkaction version 126
active
  implicit any:      auth_admin
  implicit inactive: auth_admin
  implicit active:   auth_admin_keep
polkit.addAdminRule(function(action, subject) {
    return ["unix-group:sudo"];
sudo:x:27:michi
uid=997(briefing) gid=984(briefing) groups=984(briefing)
```

**As root, on an explicit yes, typed by the operator in an interactive session** — the script
and the rule were copied to `/tmp/hm-polkit/` with `scp`, and the script deleted that directory
when it finished:

```bash
sudo bash /tmp/hm-polkit/measure.sh
```

What the script did, in order:

1. Refused to run if `/etc/polkit-1/rules.d/50-home-monitoring.rules` already existed.
2. Started a transient probe, `systemd-run --unit=hm-polkit-probe -p User=briefing -p
   Group=briefing -p NoNewPrivileges=yes -p ProtectSystem=strict -p ProtectHome=yes -p
   PrivateTmp=yes -p CapabilityBoundingSet= /bin/sleep 300` — `platform-ui.service`'s sandbox.
3. Asked `pkcheck --action-id org.freedesktop.systemd1.manage-units --process <probe pid>
   --detail unit <unit> --detail verb <verb>` for each pair below, without the rule.
4. `install -o root -g root -m 0644` the rule from ADR 0010 D4 into `/etc/polkit-1/rules.d/`,
   and asked again.
5. From a second transient unit with the same properties, ran `systemctl --no-ask-password
   restart briefing-agent.service` for real, then `stop mosquitto.service` for real — the
   second only because `pkcheck` had already refused it.
6. `rm -f` the rule, asked once more, stopped the probe and removed `/tmp/hm-polkit`.

```
probe pid=2208 user=briefing
== 1. without the rule
  briefing-agent.service       start    challenge
  briefing-agent.service       stop     challenge
  briefing-agent.service       restart  challenge
  briefing-agent.service       reload   challenge
  briefing-agent.service       kill     challenge
  platform-ui.service          start    challenge
  platform-ui.service          stop     challenge
  platform-ui.service          restart  challenge
  mosquitto.service            stop     challenge
  mosquitto.service            restart  challenge
  pi-sleep.timer               stop     challenge
  ssh.service                  stop     challenge
  systemd-timesyncd.service    stop     YES
== 2. with /etc/polkit-1/rules.d/50-home-monitoring.rules
  briefing-agent.service       start    YES
  briefing-agent.service       stop     YES
  briefing-agent.service       restart  YES
  briefing-agent.service       reload   challenge
  briefing-agent.service       kill     challenge
  platform-ui.service          start    challenge
  platform-ui.service          stop     challenge
  platform-ui.service          restart  YES
  mosquitto.service            stop     challenge
  mosquitto.service            restart  challenge
  pi-sleep.timer               stop     challenge
  ssh.service                  stop     challenge
  systemd-timesyncd.service    stop     YES
== 3. real call from inside platform-ui's sandbox: restart briefing-agent.service
NRestarts=0
ExecMainStartTimestamp=Fri 2026-10-09 01:14:42 CEST
exit=0
ExecMainStartTimestamp=Fri 2026-10-09 09:50:58 CEST
ActiveState=active
SubState=running
== 4. real call refused: stop mosquitto.service
Failed to stop mosquitto.service: Interactive authentication required.
See system logs and 'systemctl status mosquitto.service' for details.
exit=1
ActiveState=active
SubState=running
== 5. rule removed
  briefing-agent.service       restart  challenge
```

Read back afterwards over the non-interactive `ssh`: the rule file absent, `hm-polkit-probe`
`inactive`, `briefing-agent`, `platform-ui` and `mosquitto` all `active (running)` with
`NRestarts=0`. The one side effect is that `briefing-agent.service` was restarted once, at
09:50:58.

⚠️ **`systemd-timesyncd.service stop` is `YES` for any local account, without our rule.** Three
vendor rules in `/usr/share/polkit-1/rules.d` grant it with no test on the subject — from the
`gui-pkinst`, `gui-updater` and `rp-prefapps` packages; `piwiz`'s fourth is scoped to
`rpi-first-boot-wizard`. It is recorded, not overridden; ADR 0010, *Consequences*, has why.

**The `01:14:42` above is not a start time.** The Pi had booted at about 09:48, after the night's
halt; the units started before NTP corrected the clock, so their wall-clock start time is the
previous halt's. → ADR 0008 D8, ADR 0010 D2.

## The 2026-10-09 audit readings

Taken under #195 between 20:25 and 20:40 CEST, from one laptop on the home network, with
`scripts/pi_preflight.py` **7/7** immediately beforehand. **Nothing was changed.** The
decisions these readings carry are `docs/adr/0012-host-security-posture.md`; what is here
is the record, so a later session can re-run a command rather than believe this file.

⚠️ **The baseline was a stopped one.** Check 7 reported `restarts=0` on all six units,
which reads as six healthy units: `briefing-agent.service` was `enabled inactive/dead`,
stopped from the UI's unit control at 20:20:13 by the operator. No reading below depends on
the agent running.

- [x] **One Ask, run on an explicit yes.** `apt` is in ADR 0004 D2's Ask set by name; this
      form is read-only, installs nothing and prints no secret. Asked and answered on
      2026-10-09, and recorded here because D2's second condition is the record and not
      the permission:

      ```bash
      ssh rp5 'apt list --upgradable'
      ```

      **494 upgradable packages, 143 of them from a `*-security` suite** — `xz-utils`,
      `wpasupplicant`, `xserver-xorg-core`, `xsltproc` and `zip` among them. This is the
      single largest finding in the audit. → ADR 0012 D2.

- [x] **The listening set**, read with plain `/usr/bin/ss -tulnH` (no `sudo`, so no process
      names). The identifications are from the unit list beside it, not from `ss`:

      | Socket | What it is | Reachable from |
      |---|---|---|
      | `0.0.0.0:22`, `[::]:22` | `sshd` | the LAN and the tailnet |
      | `0.0.0.0:111`, `[::]:111`, `:111/udp` ×2 | `rpcbind` — **removed**, #282 | **the LAN** |
      | `0.0.0.0:5353/udp`, `*:5353/udp` | `avahi-daemon` | **the LAN** |
      | `127.0.0.1:1883`, `[::1]:1883` | `mosquitto` | loopback only |
      | `127.0.0.1:8080` | `platform-ui` | loopback only |
      | `127.0.0.1:631`, `[::1]:631` | `cups` | loopback only |
      | `100.69.36.62:443`, `[fd7a:…]:443` | `tailscale serve` → 8080 | the tailnet only |
      | `0.0.0.0:41641/udp`, `*:41641/udp` | `tailscaled` | the LAN and the WAN |
      | `0.0.0.0:43599/udp`, `*:38369/udp` | `avahi-daemon` — identified under #282 | the LAN |
      | `[fe80::…]:546/udp` | DHCPv6 client | link-local |

      ⚠️ Compare this table at every promotion. A row nobody can account for is the
      finding — `rpcbind` and Cockpit were both exactly that. → ADR 0012 D10.

- [x] **Name the two unidentified UDP ports.** They are **`avahi-daemon`'s**, read on
      2026-10-09 at 22:20 without `sudo`. ⚠️ **D4's group one was not the owner**: at 21:35,
      after `cups-browsed`, `bluetooth` and `ModemManager` were purged, the two sockets were
      still bound, renumbered by then to `0.0.0.0:56783` and `*:37276` (#283). **Nor was
      `rpcbind`**: both survived its removal under #282. `/proc/net/udp` carries each
      socket's owning uid, which `ss` without `-p` does not need root to report:

      ```bash
      ssh rp5 'grep -E ":(DDCF|919C|14E9) " /proc/net/udp /proc/net/udp6'   # 56783, 37276, 5353 in hex
      ```

      All four rows are uid **`101`**, which `getent passwd avahi` names, and their inodes
      run `8836`–`8839` consecutively — the two `5353` sockets and these two were opened
      together by the same process. So they are avahi's, they are expected, and
      `avahi-daemon` stays (ADR 0012 D4). The port numbers move on every boot; the uid is
      the reading to repeat.

- [x] **`sshd` offers `publickey` and nothing else**, asked of the server rather than read
      out of a file. All three refused with `Permission denied (publickey).`, exit 255:

      ```bash
      ssh -o BatchMode=yes -o PreferredAuthentications=password -o PubkeyAuthentication=no rp5 true
      ssh -o BatchMode=yes -o PreferredAuthentications=keyboard-interactive -o PubkeyAuthentication=no rp5 true
      ssh -o BatchMode=yes root@rasperypi5.local true
      ```

      `/etc/ssh/sshd_config.d/10-hardening.conf` is present, 77 bytes. ⚠️ `PermitRootLogin
      no` as `sshd` parsed it was **not** re-measured — `sudo sshd -T` is outside the
      allowlist — so it still rests on the 2026-10-06 reading in *3. `PasswordAuthentication
      no`, and `PermitRootLogin no`*.

- [x] **The broker enforces credentials.** `check-broker` in the production profile:

      ```
      profile     production
      broker      localhost:1883
      credential  platform, with a password of 8 characters
      as platform accepted
      anonymous   refused — MqttConnectError: [code:135] Not authorized
      verdict     it enforces credentials, and this account is accepted
      ```

      `/etc/mosquitto/conf.d/` holds only `auth.conf` (`allow_anonymous false`,
      `password_file /etc/mosquitto/passwd`) and the packaged `README`; `passwd` is
      `root:mosquitto 0640`; **`/etc/mosquitto/acl` is absent** and no `listener` line
      exists, so 1883 is loopback only. ⚠️ **The password is 8 characters**, which is a
      precondition to fix before the LAN listener opens — see the box added to *Opening the
      listener to the LAN*. → ADR 0012 D6.

- [x] **No firewall, and nothing had ever decided against one.** `ufw` **not installed**;
      `nftables` installed with `nftables.service` `disabled`/`inactive` and
      `/etc/nftables.conf` present but unused; `fail2ban` not installed. ⚠️ The kernel
      ruleset itself was **not** read — `sudo nft list ruleset` needs a password — so this
      is a statement about the unit, not about the packet path. → ADR 0012 D9.

- [x] **`rpcbind` is on the LAN because an NFS *client* package is installed.**
      `apt-cache rdepends --installed rpcbind` names exactly one reverse dependency,
      `nfs-common`; `findmnt -t nfs,nfs4` prints **nothing**; `nfs-kernel-server` is not
      installed; `nfs-blkmap.service` is running. → ADR 0012 D3. ⚠️ True and incomplete:
      `nfs-common` is itself a hard dependency of the desktop metapackage `rpd-common`,
      which this reading did not look at. *nfs-common and rpcbind* below has what removing
      it actually took.

- [x] **The inherited desktop and peripheral stack.** `systemctl get-default` is
      `graphical.target`. Running: `lightdm`, `cups`, `cups-browsed`, `bluetooth`,
      `ModemManager`, `avahi-daemon`, `rpcbind`, `nfs-blkmap`, `udisks2`,
      `accounts-daemon`, `wpa_supplicant`. Bluetooth adapter `hci0` is present; there is
      **no** `ttyUSB*` device at all, so `ModemManager` manages nothing. ⚠️ `avahi-daemon`
      is **load-bearing** — `rasperypi5.local` is mDNS, so the preflight's check 1 and
      every `ssh rp5` at home go through it. → ADR 0012 D4. `cups-browsed`, `bluetooth`
      and `ModemManager` were removed the same evening — *ModemManager, cups-browsed and
      bluetooth* below. → #283.

- [x] **The tailnet is single-owner**, which is the reading ADR 0004 D9 was owed. Three
      nodes — `rasperypi5`, `macbook-pro-von-michi`, `iphone-13-mini` — **all**
      `MichaelWeinhold@` with the same `UserID`, **no** `Tags` and **no** `ShareeNode` on
      any of them. Peer keys expire 2027-04-04; **the Pi's `Self.KeyExpiry` is `None`**, so
      key expiry is disabled for it. `tailscale serve status` publishes
      `https://rasperypi5.taila0f772.ts.net` → `127.0.0.1:8080` and nothing else.
      → ADR 0012 D8.

- [x] **The 2026-09-30 credential backup is still there.**
      `~/rasperypi-backup-20260930/`, mode `700`, four files at mode `600`: `env` (632
      bytes), `deploy.env`, `radio-listener.env`, `radio-listener-q`. **Contents were not
      read.** The matching box in *Retired from the Pi* below is still open nine days on.
      → ADR 0012 D5. Deleted on 2026-10-09 under #286 — that box, ticked.

- [x] **Host**: Debian 13 (trixie), `mosquitto` 2.0.21-1, `openssh-server` 1:10.0p1-7+deb13u1,
      `tailscale` 1.102.5, `uv` 0.10.8. `/` at 22% of 58 GB. `/var/log/apt/history.log` is
      **0 bytes**; `history.log.1.gz` is 2026-10-06 (the Cockpit purge) and
      `history.log.2.gz` 2026-03-15. `/etc/apt/apt.conf.d/` holds `01autoremove`,
      `20listchanges`, `20packagekit`, `70debconf` — **no** `20auto-upgrades`, and
      `unattended-upgrades` is **not installed**, while `apt-daily.timer` and
      `apt-daily-upgrade.timer` are both `enabled`. → ADR 0012 D2.

## The 2026-10-10 update-policy readings

Taken under #298 between 11:47 and 11:53 CEST, from one laptop on the home network, with
`scripts/pi_preflight.py` **7/7** immediately beforehand. **Nothing was changed.** The
decisions these readings carry are `docs/adr/0013-keeping-the-pi-up-to-date.md`; what is
here is the record, so a later session can re-run a command rather than believe this file.

- [x] **One Ask, run on an explicit yes.** `apt` and the file reads are in ADR 0004 D2's
      Ask set; every form below is read-only, installs nothing and prints no secret. Asked
      and answered on 2026-10-10, and recorded here because D2's second condition is the
      record and not the permission. The package lists were the ones `sudo apt update` left
      at 00:12, **eleven hours old** — `sudo apt update` is not in the sudoers allowlist
      and a non-interactive `ssh` has no terminal for the password, so this session could
      not refresh them.

      ```bash
      ssh rp5 'apt list --upgradable'
      ssh rp5 'apt-get -s upgrade'
      ssh rp5 'apt-get -s full-upgrade'
      ssh rp5 'apt-cache policy'
      ssh rp5 'apt-cache policy mosquitto'
      ssh rp5 'apt-mark showhold'
      ssh rp5 'cat /etc/apt/sources.list.d/raspi.sources'
      ssh rp5 'cat /etc/apt/apt.conf.d/52home-monitoring'
      ssh rp5 'cat /etc/default/rpi-eeprom-update'
      ssh rp5 'cat /var/log/unattended-upgrades/unattended-upgrades.log'
      ssh rp5 'zcat -f /var/log/apt/history.log*'
      ssh rp5 'ls -l /var/lib/systemd/timers/*apt*'
      ```

- [x] **Pending**, as the lists stood:

      | Reading | Value |
      |---|---|
      | `apt list --upgradable` | **18**, of which **0** security and 12 `+rpt` — all `libcamera`, `pipewire` and `rpicam-apps` |
      | `apt-get -s upgrade` | `0 upgraded, 0 newly installed, 0 to remove and 18 not upgraded` |
      | `apt-get -s full-upgrade` | takes all 18, brings in `awb-nn` and others, removes `libcamera0.6` |
      | `apt-mark showhold` | empty |
      | `mosquitto` | `2.0.21-1` from `deb.debian.org trixie/main`, candidate the same, so it does not move |

- [x] **The archives, which is the reading ADR 0013 D2 turns on.** The Raspberry Pi archive
      publishes **one** suite, with no security label and no security codename:

      ```
      500 http://archive.raspberrypi.com/debian trixie/main arm64 Packages
          release o=Raspberry Pi Foundation,a=stable,n=trixie,l=Raspberry Pi Foundation,c=main
      ```

      Debian publishes three — `trixie` (`v=13.7`, `l=Debian`), `trixie-updates`
      (`a=stable-updates`, `l=Debian`) and `trixie-security` (`a=stable-security`,
      `l=Debian-Security`) — and `trixie-backports` and `pkgs.tailscale.com`
      (`o=Tailscale`) are configured as well. **So `security only` cannot be expressed
      against the Raspberry Pi archive at all.** → ADR 0013 D2.

- [x] **The policy and the timer.** `52home-monitoring` is as #281 wrote it. Two
      `unattended-upgrades` runs have ever happened — 00:26:12 and 11:51:27 on 2026-10-10,
      both `No packages found that can be upgraded unattended`.
      `apt-daily-upgrade.timer`: `LAST Sat 2026-10-10 11:51:25`,
      `NEXT Sun 2026-10-11 06:13:56`.

- [x] **The attended cadence, from `/var/log/apt/history.log*`** — every `apt` invocation
      since 2025-12-12. `apt upgrade` ran on **2026-03-15 10:59** and then not again until
      **2026-10-10 00:12**: **209 days**. The only other upgrade of any kind is
      `packagekit role='update-packages'` on 2025-12-12 17:50. → ADR 0013 D1, the
      measurement the whole decision rests on.

- [x] **Firmware.** `rpi-eeprom` is `28.33-1` and the EEPROM is not:

      ```
      Skipping automatic bootloader upgrade. current 1765222194 >= min 1746713597
      BOOTLOADER: up to date
         CURRENT: Mon Dec  8 07:29:54 PM UTC 2025 (1765222194)
          LATEST: Fri Sep 25 03:59:09 PM UTC 2026 (1790351949)
         RELEASE: default
      ```

      ⚠️ **`rpi-eeprom-update.service` is a minimum-version floor, not a catch-up.** It is
      `enabled` and it did run at 00:53 on 2026-10-10, after the reboot onto 6.18.50. It
      compares against `min`, skips, and then prints `BOOTLOADER: up to date` while the
      EEPROM is nine months behind its own `default` branch. Nothing on this host will
      close that gap on its own. → ADR 0013 D3.

- [x] **Rollback surface.** `/` is `ext4` on `/dev/mmcblk0p2`, 43G free of 58G;
      `/boot/firmware` 432M free of 510M. No LVM and no btrfs, so **there is no snapshot to
      take**. Three kernels are installed — `6.12.47`, `6.12.62` and `6.18.50`, all
      `+rpt1` — with `linux-image-rpi-2712` pointing at `6.18.50` and `uname -r` reading
      `6.18.50+rpt-rpi-2712`. → ADR 0013 D5.

- [x] **A window was missed, and nothing said so.** The operator powered the Pi off by hand
      this morning, so the 06:26 `apt-daily-upgrade` run did not happen; systemd's
      `Persistent` catch-up fired it at **11:51:25**, eighteen minutes after the host came
      back. Nothing was pending, so nothing was lost — but no reading anywhere says the
      window was missed, which is ADR 0013 D1's argument in one observation.

      ⚠️ `uptime -s` read `2026-10-10 11:33:32` while every platform unit and
      `multi-user.target` reported starting at **00:53**, inside a single boot ID whose
      journal has a ten-hour gap. **Unresolved, and nothing rests on it** — the operator's
      account is the fact used.

## Retired from the Pi

Done on 2026-09-30 under #52. It is recorded because ADR 0004 D2 requires the Pi's state
to stay derivable from the tip of `production` plus this file. Nothing here needs doing
again.

- [x] `radio-listener.service`, `telegram.service` and `grafito.service` stopped and
      disabled, their unit files deleted from `/etc/systemd/system/`, `daemon-reload`
      after. `grafito` had been failing on every boot since its binary was deleted, and
      it wanted to bind `0.0.0.0:1111`.
- [x] `/home/michi/Develop/RasperyPi` and the 337 MB `/home/michi/go` module cache
      removed. 741 MB reclaimed; the card sits at 20%.
- [x] The three files those services needed that exist in **no** git history — `.env`,
      `.deploy.env` and `radio-listener/.env`, all gitignored or untracked — copied to
      `~/rasperypi-backup-20260930/` (mode 700) before the delete.
- [x] Reissue or confirm unused the Telegram token in that backup, then delete the
      directory. `AGENTS.md` requires the platform notifier to use its own bot, so
      nothing here should be reused as-is. **Done on 2026-10-09 under #286**, three Asks
      run from the laptop on an explicit yes each. No command printed a token, a bot id or
      a value:

      1. **Which bot it was.** A script read the live `/srv/home_monitoring/.env` and the
         backup and printed key names and `same`/`different` only. `env` and
         `radio-listener.env` each held one Telegram token, the **same** bot, and it was
         `different` from both `TELEGRAM_BOT_TOKEN` and `PLATFORM_BOT_TOKEN`, so revoking
         it could not touch either live bot. The operator named it as the retired lottery
         bot and **deleted it in BotFather**.
      2. **That it is dead.** `getMe` with the backup token, printing the HTTP status only:
         **`401`** for both files at 22:37. ⚠️ It took retries: about one TLS connection in
         three from the Pi to `api.telegram.org` was reset, and IPv6 to it did not answer at
         all, while `curl -4` answered in 0.09 s.
      3. **The deletion**, by name, with `rmdir` to fail loudly on anything unaccounted for:

         ```bash
         ssh rp5 'cd ~/rasperypi-backup-20260930 && rm deploy.env env radio-listener.env radio-listener-q && cd ~ && rmdir rasperypi-backup-20260930'
         ```

         Exit `0`, and `ls` answers `No such file or directory`. At 22:58
         `platform-notifier.service` and `briefing-agent.service` were both `active` with
         `NRestarts=0` — the check that the wrong bot was not revoked.

      ⚠️ **`deploy.env` held a second credential the audit did not know about:
      `BSR_USERNAME` and `BSR_TOKEN`**, a Buf Schema Registry token. The operator confirms
      only the retired `RasperyPi` stack used it. It is **not revoked** at buf.build, which
      is the operator's call; deleting the file ended the copy on the Pi, not the token.
- [x] `mosquitto` left running — the platform bus needs it (ADR 0002).
- [x] `rpcbind` on `0.0.0.0:111` left enabled, rather than swept up with the rest. It was
      examined under #195 and **removed on 2026-10-09 under #282** — *nfs-common and
      rpcbind* below.
- [x] `cockpit.socket` on `[::]:9090` was left enabled here, and that decision was
      reversed on 2026-10-06 — Cockpit is **removed**, packages and all, under the
      **Cockpit** section below. → #64.

## GitHub

- [x] Branch protection on `main` and `production`. Both are **repository
      rulesets**, not the older per-branch protection screen, and both are
      configured through the API rather than by hand — so the settings are
      readable back with `gh api repos/:owner/:repo/rulesets`. What they enforce:

      | Rule | `main` | `production` |
      |---|---|---|
      | Direct push blocked (PR required) | yes | yes |
      | Required checks: `checks / check`, `checks / secrets`, `closing-references` | yes | yes |
      | Branch must be up to date before merge | yes | yes |
      | Force-push blocked | yes | yes |
      | Branch deletion blocked | yes | yes |
      | Conversations must be resolved | yes | yes |
      | Stale approvals dismissed on new push | yes | yes |
      | Linear history required | yes | **no** |
      | Merge methods offered | squash, rebase | merge commit only |

      `production` deliberately differs. Linear history is off and the merge
      commit is the only method, because promotion merges `main` in as-is:
      squashing would rewrite the commits and make the two branches diverge
      forever, and a rebase would do the same. On `main` the opposite is true —
      feature branches are squashed, so linear history holds.

      Nobody bypasses either ruleset, including the repo owner. Required
      approvals are **0** on both: GitHub does not let you approve your own PR,
      so on a one-person repo any higher number is not a review gate, it is a
      lock with no key. There is no human review gate: a PR is merged as soon as
      its pipeline is green, so the ruleset and the required checks are what
      actually guard `main`. See the merge policy in `AGENTS.md`.

- [x] `closing-references` added to the required checks on `main` and
      `production` on 2026-10-11 under #304. `.github/workflows/pr-closes.yml`
      landed on 2026-10-08 (ADR 0009 D3) and runs on every PR into either
      branch, but **a ruleset edit is the only thing that makes a check block a
      merge** — until this edit the gate was a visible red and not a block. It
      is now a block: a PR that closes a second issue, or that closes its own
      research issue, cannot be merged.

      The name is `closing-references` — the job id in `pr-closes.yml`, with no
      reusable workflow in front of it — reported by the GitHub Actions app
      (`integration_id` 15368), the same as the other two. It passes on a
      promotion PR (#278, #312), so requiring it on `production` blocks nothing
      legitimate. A PUT replaces the whole ruleset, so the body carried every
      existing rule unchanged; the readback differed from the state read
      beforehand by the one added check, on both rulesets:

      ```bash
      gh api repos/:owner/:repo/rulesets/21996072 --method PUT --input main.json
      gh api repos/:owner/:repo/rulesets/21996108 --method PUT --input prod.json
      gh api repos/:owner/:repo/rulesets/<id> \
        --jq '.rules[] | select(.type=="required_status_checks")
              | .parameters.required_status_checks[].context'
      # checks / check
      # checks / secrets
      # closing-references
      ```

- [x] ⚠️ Account SSH key `Pronux_HP` deleted on 2026-10-06. It was added
      2026-05-04 from a work machine that has since been wiped, and it matched
      none of the keys on this laptop — an account-wide **write** credential to
      every repository the account owns, whose private half is now wherever that
      machine went. Deleting the work address it belonged with from
      *Settings → Emails* did not touch it: an address and a key are two
      registrations, and only one of them was retired. Confirmed by id and title
      before the delete, the way the deploy-key section above asks:

      ```bash
      gh api user/keys/150451623 --jq '"\(.id) \(.title) \(.created_at)"'
      # 150451623 Pronux_HP 2026-05-04T14:13:11Z
      gh api -X DELETE user/keys/150451623
      gh api user/keys --jq '.[] | "\(.id) \(.title)"'
      # 138851969 Linux_Arch_SSh
      # 139253582 macbook pro ssh
      ```

      Two account keys remain: `macbook pro ssh`, matched by its public half to
      this laptop's `~/.ssh/id_ed25519`, and `Linux_Arch_SSh`, a personal machine
      the operator confirms is still theirs. The Pi was not searched for a key
      from the retired machine and does not need to be — the operator states it
      never had SSH access to the Pi and has since been wiped. That is not
      verifiable from here, so it is recorded as stated. → #137.

- [x] `require_extra_approval_for_unattributed_changes` stays `false` on both
      rulesets, and the step that gated it is retired rather than done. It asked
      for a work address to be linked under *Settings → Emails* first, because
      commits from this machine then carried an email GitHub could match to no
      account. Both halves are settled: that address was deleted from the account
      and is unreachable, so it can never be linked, and the premise expired on
      its own — `user.email` here is a personal address GitHub does match,
      verified by reading a commit authored with it back as
      `"author": "MichaelWeinhold"` from
      `gh api repos/:owner/:repo/commits/<sha>`.

      Turning the rule on is what is **not** being done, and not for want of the
      email. Required approvals are `0`, and an unattributed change asks for one
      above that — on a one-person repo, the lock with no key described two boxes
      above. The rule costs nothing until the day a commit arrives with an email
      matching no account, and on that day the pull request carrying it cannot be
      merged by anyone. What it defends against is forged authorship, and the
      shapes that produce one are refused already: neither `main` nor
      `production` takes a direct push, and `.claude/hooks/git_commit_guard.py`
      refuses an AI author or co-author. Reopen it if a second person ever gets
      push access — then an approval exists to be given. → #137.

- [x] Eight commits early in `main`'s history are authored with that deleted
      address and read back from the API as `"author": null` — permanently
      unattributed. They stay. Repairing them means rewriting published history
      on `main` and `production`, which both rulesets refuse a force-push on, and
      a rewritten `main` would diverge from `production` forever. → #137.

- [ ] Confirm in *Settings → Emails* that neither retired work address is still
      on the account in any role, and in *Settings → SSH and GPG keys* that no
      GPG key carries one. The token this session held had neither the `user` nor
      the `admin:gpg_key` scope, so both are taken as stated rather than read
      back. → #137.

- [ ] Search the login keychain for entries under either retired address —
      `security find-internet-password -a <address>` and its
      `find-generic-password` equivalent — and delete what is found. The sandbox
      refused both commands, so this one is unknown rather than clean, which is
      why it is a box and not a sentence. → #137.

- [ ] Decide whether `production` should refuse merges from anywhere but `main`.
      No ruleset expresses this — GitHub can restrict who merges, not what gets
      merged. Enforcing it means a job in `pr.yml` that fails when the base is
      `production` and the head is not `main`. Convention only, until then.

Not available on this plan: **secret scanning** and **push protection** are
public-repos-only unless the account has Advanced Security, and the API refuses
to enable them here. The `secrets` job in `checks.yml` is the substitute — it
asks `.gitignore` which tracked files should not be there, so the list of what
counts as a secret lives in `.gitignore` alone and is never copied into the
workflow to drift out of step with it. It catches a committed *file*, not a key
pasted into a source line; that gap is real and closes only by making the repo
public or upgrading. → #16.

## Before every promotion to `production`

Unlike the rest of this file, this list is not one-time setup — it runs again on
every promotion. The procedure itself is in
`.claude/skills/promoting-to-production/SKILL.md`; what is here is the part no
pipeline can do.

- [ ] Any config change or console action the release needs is written into this
      file **before** the promotion, rather than discovered afterwards at 07:00.

- [ ] Run `uv run python scripts/prompt_audit.py` at the repository root and
      read the report it prints. A tick on this box means a report was read,
      never that a command exited `0`.

      Nobody types the command into a session: measured on 2026-10-07 with
      v2.1.285, the headless run completed without pausing once.
      → `docs/adr/0003-agent-steering.md`, D9.3 and its amendment.

      → `.claude/skills/promoting-to-production/SKILL.md`, *Before promoting*,
      step 4, for what it runs, what each exit code means, the version it needs
      and which files it reads; `.claude/rules/pipeline.md`, *What is
      deliberately not checked*, for why it is not a CI job.

⚠️ **One line in the install's own validation is expected, and is not a reason to
stop.** `install.sh` runs `pi-sleep check-config` as the operator, who cannot read
`briefing`'s `sleep-schedule.json`, so with a window configured it prints
`window      unknown — … [Errno 13] Permission denied` and exits `0`.
→ *What `install.sh`'s validation can and cannot say about the schedule*, above, for
the readings, and `docs/adr/0008-scheduled-sleep-and-wake.md`, D10, for why it does not
stop a deploy.

## Reaching the platform UI

Decided in `docs/adr/0005-platform-ui-frontend.md` (D6, D7).

`platform-ui.service` is installed by `deploy/systemd/install.sh` like every other unit —
there is no hand-written unit file and no step here that writes one. It runs as `briefing`,
the one platform service account, confined per ADR 0001 D10 and grouped by
`home-monitoring.target` per D3. Its broker credential is the `platform` account already in
`.env`; see *The credential every platform service carries*.

- [x] Verify the unit after the first install that carries it, which is where the binding
      stops being a claim the code makes about itself:

      ```bash
      systemctl show -p ActiveState,SubState,NRestarts platform-ui.service
      systemctl list-dependencies home-monitoring.target
      ss -ltn | grep 8080
      ```

      `ActiveState=active`, `SubState=running` and an `NRestarts` that does not move; the
      target listing holds both units; and `ss` shows `127.0.0.1:8080` and **nothing on
      `0.0.0.0` or the LAN address**. A binding nobody measured is a binding that is not
      there.

      Done on 2026-10-06, on the promotion of `932b665`. `install.sh` ended
      `home-monitoring.target, briefing-agent.service and platform-ui.service installed from
      /srv/home_monitoring and running`, and printed the symlink move that made the target real:
      `Removed '/etc/systemd/system/multi-user.target.wants/briefing-agent.service'` followed by
      both units linked into `home-monitoring.target.wants`. That move is `reenable`'s whole
      reason, and it is the one part of this deploy `enable` would have left half-done.
      Both units then read `ActiveState=active SubState=running NRestarts=0`, the target read
      `active` with `briefing-agent.service` and `platform-ui.service` under it, and `ss -ltn`
      showed exactly one listener on 8080 — `127.0.0.1:8080`, with no `0.0.0.0` and no `[::]`
      line beside it. The other listeners were 22, 111, 631 and mosquitto on 1883; nothing new
      appeared on the LAN.
- [x] Load the page over the SSH local forward and confirm it is read-only there. Done on
      2026-10-06 over `ssh -L 8080:127.0.0.1:8080 rp5`: `/` answered `200` with the three
      headers the app sets — `default-src 'self'; frame-ancestors 'none'`, `no-referrer`,
      `nosniff` — and the header block read *Read-only. Open through the tailnet to act.*,
      because the forward carries no `Tailscale-User-Login`. `/status/stream` opened with
      `retry: 500` and pushed a `status` event carrying the rendered strip, `platform-ui
      online, just now`. Sending the header by hand on the same forward flipped the page to
      *Signed in as …*, which is D7 as written and not a hole: whoever is on that forward is
      `michi`. → ADR 0005 D7, as amended under #100.

### The tunnel, under #161

The Pi measured on 2026-10-06: Debian 13 trixie, arm64, no `tailscale` and no `tailscaled`,
and apt sources `backports.list`, `debian.sources`, `raspi.sources`. Every step below is a
human's — `apt` and `sudo` outside the deploy allowlist ask for a password, and a
non-interactive `ssh` command has no terminal to answer with.

- [x] Add Tailscale's apt source and install it on the Pi. **Not** the `curl … | sh`
      one-liner Tailscale documents: it pipes a remote script into a root shell, and the
      three commands below are what that script does, visibly.

      ```bash
      curl -fsSL https://pkgs.tailscale.com/stable/debian/trixie.noarmor.gpg \
        | sudo tee /usr/share/keyrings/tailscale-archive-keyring.gpg >/dev/null
      curl -fsSL https://pkgs.tailscale.com/stable/debian/trixie.tailscale-keyring.list \
        | sudo tee /etc/apt/sources.list.d/tailscale.list
      sudo apt-get update && sudo apt-get install -y tailscale
      ```

      Both URLs answered `200` when this was written, and the list file is one line:
      `deb [signed-by=/usr/share/keyrings/tailscale-archive-keyring.gpg]
      https://pkgs.tailscale.com/stable/debian trixie main`. This adds a signing key, a
      third-party apt source and a `tailscaled` unit that starts on boot. **Reversible** —
      `sudo apt-get purge tailscale` and deleting the two files — and nothing is joined to
      any tailnet until the next box.
      Done on 2026-10-06: `tailscale 1.102.5`, commit `8908149`.
- [x] `sudo tailscale up`. On a headless host it prints a sign-in URL to open in a browser
      elsewhere; the Pi joins the tailnet once that is approved. Note the machine name and
      the `100.x` address it is given, because the next boxes are measured against them.
      Done on 2026-10-06. The node is `rasperypi5`, `100.69.36.62`, MagicDNS name
      `rasperypi5.taila0f772.ts.net`, owned by the login account and **not tagged**. The
      next box is a consequence of that last fact.
- [x] ⚠️ **Disable key expiry on `rasperypi5`, or the UI goes dark on its own.** A
      user-owned, untagged node gets the tailnet's default 180-day key expiry, and when the
      key expires "connections to/from the given endpoint stop working" — so the UI becomes
      unreachable for no visible reason and the cause is six months upstream of the symptom.
      Measured on 2026-10-06 rather than assumed: `tailscale status --json` reported
      `Tags: None` and `KeyExpiry: 2027-04-04T16:54:37Z`, which is 180 days out to the hour.
      Admin console → Machines → `rasperypi5` → **Disable key expiry**. A tag would do it as
      well — tagged devices have expiry disabled by default — but tagging needs a
      `tagOwners` entry in the tailnet ACL, so it is the better shape and the longer errand.
      **Re-read `KeyExpiry` afterwards**; the console saying so is not the same as the node
      reporting it.

      Done on 2026-10-06, and re-read from the node rather than from the console:
      `tailscale status --json` now reports `KeyExpiry: None` and `Expired: None` for
      `rasperypi5`, where it had read `2027-04-04T16:54:37Z` an hour earlier. The node is
      still untagged, so a future tagged re-registration would inherit expiry-disabled by
      default and this box would stop needing a human.
- [x] Enable serve on the tailnet. This turns out to need no separate MagicDNS or HTTPS
      visit: `tailscale serve` refuses the first time with `Serve is not enabled on your
      tailnet` and prints a `https://login.tailscale.com/f/serve?node=…` link that enables
      the feature, HTTPS certificates included. Done on 2026-10-06 through that link. It is
      still a web page and not a command, which is why it keeps a box.
- [x] Install Tailscale on the phone and the laptop that open the UI, and sign them into the
      same tailnet. Done on 2026-10-06. The laptop runs the **Standalone** variant, which is
      the one Tailscale recommends — more features than the App Store build, no Apple ID, and
      security updates that do not wait on App Store review. `brew install --cask
      tailscale-app` stages exactly that `.pkg`.

      ⚠️ **The install needs a terminal, and failed once for the lack of one.** The cask runs
      `installer` under `sudo`, which has nowhere to read a password from in a
      non-interactive shell: `sudo: a terminal is required to read the password`. Homebrew
      then purges the staged cask, so nothing is left half-installed. Either run the `brew`
      command in a real terminal, or let the graphical installer ask — `brew fetch --cask
      tailscale-app` leaves the `.pkg` in `~/Library/Caches/Homebrew/downloads/` and `open`
      on it brings up the normal password dialog. The second route is what worked here.

      The laptop joined as `macbook-pro-von-michi`, `100.125.0.43`, with the CLI at
      `/usr/local/bin/tailscale`; `tailscale dns status` reported MagicDNS enabled
      tailnet-wide with suffix `taila0f772.ts.net`. The phone joined too, and the operator
      confirmed the UI loads on both.

      ⚠️ **The laptop's tunnel was then switched off on purpose**, because it is only wanted
      when the UI is. So `tailscale status` on the laptop reads `Tailscale is stopped` and the
      MagicDNS name does not resolve from it — which is the expected state, not a fault, and
      it is why the box below could not be measured from the laptop either.
- [x] `sudo tailscale serve --bg 8080`, once `platform-ui.service` is running — so
      `tailscaled` terminates TLS and proxies to the loopback port. Do **not** use
      `tailscale funnel`, which publishes to the internet and ADR 0005 D6 rejects outright.
      `tailscale serve status` then prints the URL the phone opens.
      Done on 2026-10-06: `https://rasperypi5.taila0f772.ts.net` → `proxy
      http://127.0.0.1:8080`, `tailnet only`. Undoing it is
      `tailscale serve --https=443 off`.
- [x] Measure what that changed on the Pi, rather than assuming it:

      ```bash
      ss -ltn
      systemctl is-active tailscaled
      ```

      8080 has to still be `127.0.0.1` and nothing else, and **no new listener may appear on
      `0.0.0.0` or the LAN address**. `tailscaled` serves on the tailnet address; if a LAN
      listener turns up here, `tailscale serve` is not doing what D6 assumed and the step
      stops until that is understood.

      Measured on 2026-10-06, and D6's assumption holds. `8080` was still `127.0.0.1:8080`
      and nothing else. Four listeners were new, and **every one of them is bound to a
      tailnet address, not to `0.0.0.0` and not to the LAN address**: `100.69.36.62:443` and
      `[fd7a:115c:a1e0::3639:243f]:443` are `serve`'s TLS endpoint, and
      `100.69.36.62:59956` with `[fd7a:115c:a1e0::3639:243f]:52118` are `tailscaled`'s own.
      `100.64.0.0/10` and `fd7a:115c:a1e0::/48` are Tailscale's ranges, reachable only
      inside the tailnet. The pre-existing `0.0.0.0` listeners — 22 and 111 — were there
      before and are untouched. `tailscaled` read `active`.
- [x] Confirm from a phone **off the home network** that the UI loads over the tailnet URL,
      and that the header block now reads *Signed in as …* rather than *Read-only*. This is
      the first time `Tailscale-User-Login` arrives from `tailscaled` instead of from a
      hand-written `curl` header, so it is the first real exercise of ADR 0005 D7. **This
      box stays a person's**: no session on the laptop can reach a phone, and a report
      claiming it is not evidence.

      Confirmed by the operator on 2026-10-06, on **mobile data with Wi-Fi off** — which is
      the part that matters, because on home Wi-Fi the page could load for reasons that have
      nothing to do with the tunnel. The page showed the signed-in header rather than
      *Read-only*. **This is an operator observation, not a measurement from this
      repository**, and it is recorded as such: `tailscale serve` is what injected the
      header, and nothing in the checkout can see a phone to confirm it independently.

      The same claim was then measured from the laptop, once its tunnel was switched back
      on, and this part is a measurement: `https://rasperypi5.taila0f772.ts.net/` answered
      `HTTP/2 200` with the app's three headers, and the header block read **`Signed in as
      MichaelWeinhold@github`**. That identity came from `tailscaled`, not from a
      hand-written `curl` header, so ADR 0005 D7 has now run end to end for real. Note the
      shape of it — the tailnet account is GitHub-backed, so the login is
      `<user>@github` with no dot in the domain part, and `home_platform.ui.identity`'s
      allowlist accepts it because it requires an `@` and bounded lengths rather than a
      hostname. A stricter pattern demanding a dot would have rejected the only identity
      this tailnet issues.

      **SSE survives the proxy**, which was the risk worth checking and not assuming: a
      proxy that buffered would leave the status strip permanently stale while the page
      looked fine. `/status/stream` over the tunnel delivered `retry: 500` immediately and
      then a `status` event carrying the rendered strip, with no buffering. → ADR 0005 D4.
- [x] Confirm from the LAN, with Tailscale off, that the UI is **not** reachable. A binding
      nobody tested is a binding that is not there.

      Measured on 2026-10-06 from the laptop, on the LAN, with no Tailscale installed on it —
      so "with Tailscale off" was the machine's actual state rather than a toggle. The Pi was
      `192.168.178.25`. All three answers are the negative ones:

      | From the LAN, without Tailscale | Result |
      |---|---|
      | `http://192.168.178.25:8080/` | `curl: (7)` could not connect — the app is loopback-only |
      | `https://192.168.178.25/` | `curl: (7)` could not connect — `serve`'s 443 is not on the LAN either |
      | `https://rasperypi5.taila0f772.ts.net/` | `curl: (6)` could not resolve — MagicDNS answers only inside the tailnet |

      The middle row is the one worth keeping: it is the difference between *the app* binding
      loopback, which a test already asserts, and *the tunnel* adding nothing to the LAN,
      which only the Pi can answer.

**What the tailnet carries besides the UI**, measured on 2026-10-07 from the laptop with its
tunnel on, under #198:

| Asked | Answer |
|---|---|
| `tailscale status` | `rasperypi5` at `100.69.36.62`, as recorded above a day earlier |
| `dscacheutil -q host -a name rasperypi5.taila0f772.ts.net` | `100.69.36.62` |
| `tailscale ping rasperypi5` | `pong` over a **direct** path, 402 ms, no relay |
| `nc -z 100.69.36.62 22` | **open** — `sshd`'s pre-existing `0.0.0.0:22` answers on the tailnet address too |

So the tailnet carries SSH, and that is what ADR 0004 D9 was amended on: **no new listener**,
no `serve` entry beyond 8080, and no change to the Pi — `serve` publishes the UI, while `ssh`
reaches the host the way a mesh address always could.

⚠️ **The laptop was on the home LAN while this was measured**, so `rasperypi5.local` answered
as well. These rows establish that the tailnet address carries SSH; they do **not** establish
it from a foreign network, which stays an operator observation like the phone's box above.

**The SSH local forward stays**, and is not replaced by any of the above: it needs nothing
installed and it is how the Pi is reached when the tailnet is not.

```bash
ssh -L 8080:127.0.0.1:8080 rp5          # then http://127.0.0.1:8080
```

⚠️ That path carries no `Tailscale-User-Login`, so the UI is read-only over it by design —
the unit controls and the power form do not appear. A client on
that forward can of course send the header itself, which is not a hole and is not a reason
to add a check: whoever is on that forward is `michi`. → ADR 0005 D7, as amended under #100.

## Cockpit

**Decided on 2026-10-06 under #64: removed, not bound to loopback.** Cockpit 356 was
installed, enabled and listening on **every interface** on port 9090 — a privileged host
console on the LAN that predates every rule in this repository, and a stricter exposure
than anything ADR 0005 adds. Keeping it behind a `ListenStream=127.0.0.1:9090` drop-in was
the alternative; it was rejected because a tunnel plus an `ssh` session already reaches
everything Cockpit does for this host, so loopback would keep a web stack and a PAM login
path running to duplicate what SSH gives for free.

What is given up, so it is not a surprise later: `cockpit-storaged` and
`cockpit-networkmanager` were a disk and network GUI, and `cockpit-packagekit` was a
visible "updates available" surface. All three become console work. Accepted — a GUI that
changes the host outside this file is a way to break ADR 0004 D2, not only a convenience.
`sudo apt install cockpit` puts it all back if ADR 0005's reopen condition is ever met.

Run on the Pi, as `michi`. ⚠️ **Do this before *SSH and sudo on the Pi*** — that section
takes away passwordless `sudo`, after which every command here needs a password. Nothing
breaks in the other order; it is only the typing.

**Applied on 2026-10-06.** Verified on the Pi: `dpkg -l | grep -i cockpit` lists nothing,
`/usr/share/cockpit` is gone, `systemctl cat cockpit.socket` says `No files found for
cockpit.socket.`, and `ss -tln` shows nothing on 9090. The remaining listeners are `22`,
`111`, `631` (loopback) and `1883` (loopback) — the set ADR 0005 measured, minus 9090.

- [x] Stop it listening **before** removing anything, so there is no half-removed state
      still bound to `*:9090`:

      ```bash
      sudo systemctl disable --now cockpit.socket cockpit.service
      ss -ltn | grep ':9090' || echo 'nothing on 9090'
      ```

- [x] Purge the seven packages **by name**. ⚠️ Not `cockpit*` — a glob hands `apt` whatever
      else the archive happens to call `cockpit-…`, and this is running as root:

      ```bash
      sudo apt purge cockpit cockpit-bridge cockpit-ws cockpit-system \
          cockpit-storaged cockpit-networkmanager cockpit-packagekit
      ```

- [x] ⚠️ **Read the list before confirming** `autoremove`. ⚠️ Read it with `-s` first, and
      purge what you want **by name** — on this host a blanket `autoremove` would have taken
      a package that has nothing to do with Cockpit:

      ```bash
      sudo apt-get -s autoremove                      # read it
      sudo apt purge <the ones you mean>              # then take them by name
      ```

      **What it offered on 2026-10-06**, once the seven were gone — three packages, and the
      third is the one this box is written for:

      | Package | Outcome |
      |---|---|
      | `libevent-pthreads-2.1-7t64` | purged by name |
      | `libpwquality-tools` | purged by name |
      | `libwlroots-0.18` | ⚠️ **left installed**, and still queued — see below |

      ⚠️ **`libwlroots-0.18` is not Cockpit's, and is still pending.** It is an orphan of a
      `labwc` upgrade: installed `labwc` 0.9.2 depends on `libwlroots-0.19 (>= 0.19.0~)` and
      `libwlroots-0.19` is installed alongside it, so removing 0.18 breaks nothing — the
      desktop compositor does not use it. It was left anyway, because a Cockpit removal is
      not the operation that should quietly decide the fate of the desktop stack. Take it by
      name whenever that is actually the intent; what must not happen is a blanket
      `autoremove` deciding it. Recorded here because ADR 0004 D2 wants the Pi derivable
      from the tip of `production` plus this file, and a package pending removal that
      appears in neither is not.

      **`packagekit` and `polkit` did *not* go, and could not have.** An earlier draft of
      this box predicted them as typical pull-ins. `pi-package-session` (0.19),
      `rp-prefapps` (1.10) and `piwiz` (1.6) are all `ii` and each carries a hard
      `packagekit` dependency, so it was never a candidate — `apt-mark showauto packagekit`
      prints it, which means the *dependency* retains it, not the mark. `polkitd`, `pkexec`,
      `lxpolkit` and `mate-polkit` stay for the desktop. Only `cockpit-packagekit`, the
      Cockpit page, went. → #141.

- [x] ⚠️ **Remove `/etc/cockpit`, which `apt` does not take.** `cockpit-ws` generates a
      self-signed TLS certificate and its **private key** at runtime, into
      `/etc/cockpit/ws-certs.d/`. No package owns them — `dpkg -S /etc/cockpit` finds
      nothing — so they survive both `purge` and `autoremove` and sit there as a root-owned
      private key for a service that no longer exists. Found on 2026-10-06, after the
      packages were already gone. By name and with `rmdir`, never `rm -rf` as root:

      ```bash
      sudo rm -f /etc/cockpit/ws-certs.d/0-self-signed.cert \
          /etc/cockpit/ws-certs.d/0-self-signed.key
      sudo rmdir /etc/cockpit/ws-certs.d /etc/cockpit
      ```

      `rmdir` refuses a directory that still holds something, which is the point: it fails
      loudly if there is more in there than this box accounts for.

- [x] Confirm it is gone, which is the evidence and also #64's *Done when*:

      ```bash
      ss -ltn
      systemctl cat cockpit.socket 2>&1 | head -1
      ```

      Nothing on `9090`, and `No files found for cockpit.socket.` The remaining listeners
      should be `22`, `111` (rpcbind, above), `631` (cups, loopback) and `1883`
      (mosquitto, loopback) — the set ADR 0005 recorded, minus 9090. Confirmed 2026-10-06.
      `111` went too on 2026-10-09 — *nfs-common and rpcbind* below.

## Security updates

**Decided in ADR 0012 D2 and applied on 2026-10-10 under #281.** The Pi installs
Debian's security updates by itself, through the `apt-daily` timers that were already
enabled and had nothing to run. Everything else stays an attended `apt upgrade`. Three
conditions are D2's:

1. The first catch-up is attended and run by the operator, never by the timer.
2. `mosquitto` is blacklisted.
3. Nothing reboots.

`sudo apt purge unattended-upgrades` followed by `sudo rm
/etc/apt/apt.conf.d/52home-monitoring` undoes it. The purge removes `20auto-upgrades` as
well.

**The steps of an attended upgrade are not here.** They are
`.claude/skills/upgrading-the-pi/SKILL.md` — read first, the `apt-get -s full-upgrade`
mismatch, the conffile rule, the EEPROM hand step, the rollback inventory and the
verification set. This heading keeps the **record of each run**, which is the division
ADR 0013 D4 decided.

Run on the Pi as `michi`, in the operator's own terminal. **Be near the board**, because
`wpasupplicant` is among the packages and the console is the only fallback on a Wi-Fi-only
host. No sleep window is set: `sleep-schedule.json` read `"sleep": null` at 23:40, so
nothing halts the Pi part-way through `dpkg`.

- [x] Read first, at 23:40 on 2026-10-09, from the lists as they stood, with no
      `apt update` run. The preflight was **7/7**:

      | Reading | Value |
      |---|---|
      | `apt list --upgradable` | **489** lines, **143** with a `stable-security` candidate, 117 `+rpt` (Raspberry Pi's archive) |
      | `apt-get -s upgrade` | 459 upgraded, 0 new, 0 removed, **30 kept back** |
      | `apt-get -s full-upgrade` | 489 upgraded, 28 new, 1 removed (`libcamera0.6`) |
      | `unattended-upgrades` | not installed; candidate `2.12` from `trixie/main` |
      | `/etc/apt/apt.conf.d/` | `01autoremove 20listchanges 20packagekit 70debconf` |
      | `mosquitto` | `2.0.21-1`, candidate the same, so it does not move |
      | `check-broker` | `as platform accepted`, `it enforces credentials, and this account is accepted`, exit `0` |

      The 30 kept back are:

      - the 6.18.50 kernel and its headers (`linux-image-rpi-2712`, `linux-image-rpi-v8`);
      - `rpi-eeprom`, the bootloader update;
      - `libcamera`, `pipewire`, `labwc` and the desktop pieces that hang off them.

      They are not this section's: `full-upgrade` takes them, and they want a reboot.

      ⚠️ **Most of what ADR 0012 D2 named as security is not.** Of `xz-utils`,
      `wpasupplicant`, `xserver-xorg-core`, `xsltproc` and `zip`, only `xz-utils` has a
      `stable-security` candidate.
      - `wpasupplicant` moves `2:2.10-24` → `2:2.10-24+rpt3`, from
        `o=Raspberry Pi Foundation`.
      - `openssh-server`, `libc6`, `sudo` and `systemd` come from the point release or
        from the Raspberry Pi archive.

      The timer below matches neither, so **those packages only ever move through an
      attended `apt upgrade`**.

- [x] Refresh the lists, then take the catch-up. Run by the operator from 00:12:37 to
      00:17:56 on 2026-10-10:

      ```bash
      sudo apt update
      sudo apt upgrade
      ```

      `/var/log/apt/history.log` for that run: **471 upgraded, 24 newly installed,
      0 removed**, and no purge. No conffile prompt came up. `term.log` shows dpkg
      replacing only files nobody had edited:

      - `/etc/debian_version`;
      - ImageMagick's `policy.xml`;
      - two Java security files;
      - the two `z50-raspi-firmware` hooks.

      Nothing under `/etc/mosquitto`, `/etc/ssh` or `/etc/NetworkManager` was touched.

      ⚠️ **`apt upgrade` is not `apt-get upgrade`, and the simulation above was the
      second.** `apt` installs new packages when an upgrade needs them, so the 24 new
      packages include the **6.18.50 kernel** (`linux-image-6.18.50+rpt-rpi-2712` and
      `-v8`), and `rpi-eeprom` moved to `28.33-1`. They became the next boot's kernel the
      moment dpkg copied them to `/boot/firmware/kernel_2712.img`. Rebooting was then the
      operator's to do while near the board, rather than something the next wake from
      sleep would do unattended. The bootloader itself did not move: at 00:19,
      `rpi-eeprom-update` reported CURRENT 2025-12-08 and LATEST 2026-09-25, with no
      `pieeprom.upd` staged.

- [x] Read straight after, at 00:19 to 00:21:

      | Reading | Value |
      |---|---|
      | `apt list --upgradable` | **18** left, **0** security; all of them `libcamera`, `rpicam-apps` and `pipewire`, which need `libcamera0.6` removed |
      | `mosquitto` | `2.0.21-1`, unchanged |
      | `xz-utils` / `wpasupplicant` / `openssh-server` | `5.8.1-1+deb13u2` / `2:2.10-24+rpt3` / `1:10.0p1-7+deb13u4` |
      | `ssh.service` | restarted by the upgrade at 00:16:48, `NRestarts=0` |
      | a password login from the laptop | `Permission denied (publickey)`, exit 255, so the sshd drop-in survived |
      | `check-broker` | `it enforces credentials, and this account is accepted`, exit 0 |
      | `scripts/pi_preflight.py` | **7/7** |

- [x] Write the local policy. ⚠️ **Not as first written, and not before the package.**
      The one-line `printf` this box first held was wrapped by the terminal the
      operator copied it from. The line breaks split `sh -c`'s script, so the
      `> /etc/apt/apt.conf.d/52home-monitoring` landed on a line of its own. That line
      failed with `not found`, and it left the file **0 bytes**. `apt install` in the
      same paste then ran against Debian's defaults. At 00:22, `apt-config dump` showed
      three `Origins-Pattern` entries, the point release among them, and no blacklist.
      **Nothing ran on those defaults:** the next `apt-daily-upgrade.timer` run was at
      06:26. So D2 condition 1 held by six hours, not by the order of the steps.

      ⚠️ **Corrected on 2026-10-10 under #298: "06:26" was a `NEXT` reading and not a
      run.** The timer's `LAST` was still `2026-10-09 10:57` when it was read at 11:48, so
      no unattended run happened at 06:26 at all — the host was off. The conclusion holds
      and is stronger than it was: nothing ran on Debian's defaults because nothing ran.
      → *The 2026-10-10 update-policy readings*; ADR 0013 D1.

      What fixed it, at 00:25, is short lines that cannot wrap:

      ```bash
      sudo tee /etc/apt/apt.conf.d/52home-monitoring >/dev/null <<'EOF'
      #clear Unattended-Upgrade::Origins-Pattern;
      Unattended-Upgrade::Origins-Pattern {
        "origin=Debian,codename=${distro_codename}-security,label=Debian-Security";
      };
      Unattended-Upgrade::Package-Blacklist { "mosquitto"; };
      Unattended-Upgrade::Automatic-Reboot "false";
      EOF
      ```

      The paste indented every line by two spaces, which apt ignores. The file is 278
      bytes, `md5 79a22c91161d3375cc5a17517c9e1302`.

      - `#clear` empties the list from Debian's `50unattended-upgrades`, which would
        otherwise add the point release as well.
      - `52` sorts after `50`, so these values win.
      - The blacklist is a regular expression, so it holds back `libmosquitto1` and
        `mosquitto-clients` too, which is wanted.
      - ⚠️ **For a command handed to the operator, the length of its lines is the hazard,
        not the form.** A heredoc only works if its `EOF` line arrives without indentation.
        *The host firewall* below has the case where it did not.

- [x] Install. Run at about 00:21, inside the same paste:

      ```bash
      sudo apt install unattended-upgrades
      ```

      `Installing: 2` (`unattended-upgrades 2.12`, `python3-distro-info 1.13`),
      `Removing: 0`, `Not Upgrading: 18`. **The package writes `20auto-upgrades` itself**:
      `Creating config file /etc/apt/apt.conf.d/20auto-upgrades with new version`, holding
      `Update-Package-Lists "1"` and `Unattended-Upgrade "1"`. Those are the values the
      second command was meant to write, so that command is not needed. It also failed in
      the same paste, with `Syntax error: newline unexpected`.

- [x] Verify with the tool rather than by reading `/etc`. Run at 00:25:

      ```bash
      apt-config dump | grep -E "Origins-Pattern|Package-Blacklist|Automatic-Reboot |Periodic::(Update|Unattended)"
      ```

      ```
      APT::Periodic::Update-Package-Lists "1";
      APT::Periodic::Unattended-Upgrade "1";
      Unattended-Upgrade::Origins-Pattern "";
      Unattended-Upgrade::Origins-Pattern:: "origin=Debian,codename=${distro_codename}-security,label=Debian-Security";
      Unattended-Upgrade::Package-Blacklist "";
      Unattended-Upgrade::Package-Blacklist:: "mosquitto";
      Unattended-Upgrade::Automatic-Reboot "false";
      ```

      ```bash
      sudo unattended-upgrade --dry-run --debug 2>&1 | grep -E "Allowed origins|blacklist|Packages that will|No packages found"
      ```

      ```
      Allowed origins are: origin=Debian,codename=trixie-security,label=Debian-Security
      Initial blacklist: mosquitto
      Packages blacklist due to conffile prompts: []
      No packages found that can be upgraded unattended and no pending auto-removals
      ```

- [x] Reboot onto the new kernel, run by the operator at about 00:26. Doing it attended
      was a deliberate choice, so that 6.18.50's first start was not left to an unwatched
      wake. SSH answered again at **00:27:18**:

      | Reading | Value |
      |---|---|
      | `uname -r` | `6.18.50+rpt-rpi-2712` |
      | `systemd-analyze` | `1.714s (kernel) + 14.426s (userspace) = 16.140s` |
      | `systemctl is-system-running` / `--failed` | `running` / none |
      | platform units, `mosquitto`, `tailscaled`, `ssh`, `unattended-upgrades` | all `active running`, `NRestarts=0` |
      | `check-broker` | `it enforces credentials, and this account is accepted` |
      | the UI over the tailnet | HTTP 200 |
      | `scripts/pi_preflight.py` | **7/7** |

      `journalctl -b -p err` held five lines, none from a platform unit: two from the
      ALSA udev rule, one firmware request, and two from `wpa_supplicant`'s `bgscan`.
      The figures for *The boot target*'s next-boot box come from this boot as well.

The old kernels stay installed (`6.12.62` and `6.12.47`). `apt autoremove` offers the
`6.12.47` ones among about 150 desktop packages, and that is left alone for the reason
*The boot target* gives.

### Widening the policy to `trixie-updates`

**Decided in ADR 0013 D2, under #306, and not yet applied.** The policy #281 wrote takes
`trixie-security` only. It gains one suite and nothing else:

```
"origin=Debian,codename=${distro_codename}-updates,label=Debian";
```

`trixie-updates` is `a=stable-updates, o=Debian, l=Debian` — Debian's own channel for fixes
too urgent to wait for a point release. On **this** host it cannot reach the kernel or the
firmware, because neither is Debian's: `linux-image-rpi-2712` is `+rpt` and `/boot/firmware`
is Raspberry Pi's. The Raspberry Pi archive and Tailscale stay attended, and ADR 0013 D2 says
why for each. `mosquitto` stays on `Package-Blacklist`, because it *is* Debian's package and
this is the widening that would otherwise newly expose it.

Rewriting the file with the one-suite heredoc of *Security updates* above undoes it; nothing
else here has to be undone.

Run on the Pi as `michi`, in the operator's own terminal. `tee` is not in the sudoers
allowlist and a non-interactive `ssh` has no terminal to type a password into, so this is not
a step a session can take — → *SSH and sudo on the Pi*. **Short lines that cannot wrap**, for
the reason the ⚠️ in *Security updates* records.

- [ ] Read first, and keep the readings. What `trixie-updates` currently offers is what the
      next timer run would take, so it is read before the policy can take it:

      ```bash
      apt-config dump | grep -E "Origins-Pattern|Package-Blacklist|Automatic-Reboot "
      md5sum /etc/apt/apt.conf.d/52home-monitoring
      apt list --upgradable 2>/dev/null | grep -c .
      apt list --upgradable 2>/dev/null | grep stable-updates
      systemctl show -p ActiveState,SubState,NRestarts,ExecMainStartTimestamp \
          apt-daily-upgrade.service
      ```

      The file should still be the 278 bytes and `md5 79a22c91161d3375cc5a17517c9e1302`
      *Security updates* recorded. A different sum means something edited it since
      2026-10-10, and that is read before anything is written over it.

- [ ] Write both suites. The whole file, so the result does not depend on where a line
      landed:

      ```bash
      sudo tee /etc/apt/apt.conf.d/52home-monitoring >/dev/null <<'EOF'
      #clear Unattended-Upgrade::Origins-Pattern;
      Unattended-Upgrade::Origins-Pattern {
        "origin=Debian,codename=${distro_codename}-security,label=Debian-Security";
        "origin=Debian,codename=${distro_codename}-updates,label=Debian";
      };
      Unattended-Upgrade::Package-Blacklist { "mosquitto"; };
      Unattended-Upgrade::Automatic-Reboot "false";
      EOF
      ```

      The `EOF` line has to arrive without indentation. Record the new size and md5 here.

- [ ] Verify with the tool and not by reading `/etc`:

      ```bash
      apt-config dump | grep Origins-Pattern
      sudo unattended-upgrade --dry-run --debug 2>&1 | grep -E "Allowed origins|blacklist"
      ```

      Both suites and nothing else, and both of them in `Allowed origins`:

      ```
      Allowed origins are: origin=Debian,codename=trixie-security,label=Debian-Security, origin=Debian,codename=trixie-updates,label=Debian
      Initial blacklist: mosquitto
      ```

      A third `Origins-Pattern` entry means `#clear` did not run and Debian's
      `50unattended-upgrades` is still contributing the point release. Paste what it printed.

- [ ] If the dry run names packages, take them attended in the same sitting, with
      `sudo apt install <names>` and not `upgrade`. The reason is ADR 0012 D2 condition 1's:
      the first catch-up under a widened policy is watched by a person, not handed to an
      unwatched timer. Record what moved, and whether `mosquitto` stayed at `2.0.21-1`.

- [ ] Close with the two checks this host is judged by, and paste both:

      ```bash
      cd /srv/home_monitoring
      HOME_PLATFORM_PROFILE=production ./.venv/bin/python -m home_platform.bus check-broker
      ```

      `it enforces credentials, and this account is accepted`, and
      `scripts/pi_preflight.py` **7/7** from the laptop afterwards.

## The update check's first runs

**ADR 0013 D1, built under #302, and on the Pi since 2026-10-11.** `platform-updates` is a
`Type=oneshot` running as `briefing`, fired by `platform-updates.timer` at 06:40 with
`RandomizedDelaySec=300` and `Persistent=true`. It reads what the host still has to install and
publishes a retained `SystemStatus` on `home/system/updates/status` every run, plus a
`Notification` on `home/notify/telegram` **only when something is due**. It installs nothing.

It took **two deploys and two runs**, and both runs are kept: the first one failed, and that
failure is the evidence that this section's own acceptance line was worth having.

- [x] **Promoted and deployed at 22:21.** `production` fb8a183 → **2f49f3f**, ten commits,
      merge commit. The allowlist entries went in first — → *SSH and sudo on the Pi*, item 1 —
      and `install.sh` reported `home-monitoring.target, briefing-agent.service,
      platform-ui.service, platform-notifier.service, pi-sleep.timer, platform-updates.timer
      and journal-archive.service installed from /srv/home_monitoring and running`.
      `platform-updates check-config` ran inside that install and printed
      `host pi_hardware yes, systemd yes, packages yes`, `status home/system/updates/status,
      retained`, `alerts home/notify/telegram, only when something is due`,
      `stale after 35 days`.

      The preflight was **7/7** afterwards, with check 6 naming
      `/srv/home_monitoring/.venv/bin/platform-updates` among the entry points `briefing` can
      execute. ⚠️ **Before** that first install it read `6 FAIL … holds no
      /srv/home_monitoring/.venv/bin/platform-updates`, because the console script is what the
      install builds. A failing check 6 on the deploy that introduces a new entry point is
      expected and is not a reason to stop; a second session reading the Pi independently saw
      the same line.

- [x] **First run, 22:26:11 — it failed**, started by hand with
      `sudo systemctl start platform-updates.service`:

      ```
      {"error": "rpi-eeprom-update failed: Command '('rpi-eeprom-update',)' returned non-zero
       exit status 1.", "event": "the host could not be read", "level": "error"}
      ```

      `rpi-eeprom-update` **exits 1 when a bootloader update is available** — the very condition
      the check exists to report — and the reader treated any non-zero status as an unreadable
      host. → *The bootloader EEPROM*, the ⚠️ on exit statuses, and #333 for the fix.

      What it proved on the way down is worth as much as the fix: the failure was **loud**. A
      retained `DEGRADED` status carrying the error, an `error` log line, exit 1, and the unit
      left in `failed` — no comfortable zero invented, which is architecture rule 8 holding
      under a real fault.

- [x] **Promoted again and deployed at 22:33.** `production` 2f49f3f → **2f7af51**, carrying
      #334 (the fix) and #330 (the config page, which only came along because `production` moves
      forward from `main`). The preflight was 7/7 at 2f7af51, and the UI answered `GET /config`
      **200** and `GET /power` **303**, which is #313 live on the host.

- [x] **Second run, 22:39:56 — it worked.** `ExecMainStatus=0`, `ActiveState=inactive`,
      `systemctl --failed` empty and `is-system-running` back to `running`:

      ```
      {"reasons": ["the bootloader is behind its release"], "detail": "18 pending, 0 security,
       attended 1 days ago, bootloader 2025-12-08 of 2026-09-25", "event": "something is due",
       "level": "warning"}
      ```

      And the message arrived on the phone, which is the only place that can be checked — the
      notifier logs nothing on a successful send, so a silent success and a message that never
      arrived look identical in the journal:

      ```
      🟠 The Pi: the bootloader is behind its release
      updates · 20:39

      the bootloader is behind its release
      18 pending, 0 security, attended 1 days ago, bootloader 2025-12-08 of 2026-09-25
      ```

      One reason, one message. The 18 pending packages carry **0** security updates, so they
      ride in the retained status and generate no message of their own — the split ADR 0013 D1
      chose, working as intended on the first real reading.

- [x] **The timer's first firing is Mon 2026-10-12 06:44:53** — 06:40 plus a 293-second
      randomized delay — and `apt-daily-upgrade.timer` is at 06:43:48, so the check reads the
      lists shortly after the unattended run has had its chance at them.

Two readings that belong with this, taken the same evening:

| Reading | Value |
|---|---|
| the UI's unit list | holds `platform-updates.timer` and `platform-updates.service` |
| `platform-updates run` on a laptop | exits **1**, and ⚠️ **not where #302 predicted** — with no broker on the laptop it fails at the bus (`MqttError: [Errno 61] Connection refused`) **before** the capability check. The capability refusal itself is pinned by `tests/test_updates_reader.py` and `tests/test_updates_service.py`, and by `check-config` printing `packages no`; it was not observed in this run |
| `apt list --upgradable` | 18 pending, 0 with a security candidate |
| the bootloader | `CURRENT` 2025-12-08, `LATEST` 2026-09-25 — still issue 308's to close |

## The bootloader EEPROM

**Decided in ADR 0013 D3, under #308, and not yet applied.** The EEPROM on this board is nine
months behind its own release branch, and the service that looks like it would fix that says
the opposite. Read on 2026-10-10 at 11:48:

```
Skipping automatic bootloader upgrade. current 1765222194 >= min 1746713597
BOOTLOADER: up to date
   CURRENT: Mon Dec  8 07:29:54 PM UTC 2025 (1765222194)
    LATEST: Fri Sep 25 03:59:09 PM UTC 2026 (1790351949)
   RELEASE: default (/usr/lib/firmware/raspberrypi/bootloader-2712/default)
```

`rpi-eeprom-update.service` is `enabled`, it ran at 00:53 that morning, and it is **a
minimum-version floor rather than a catch-up**: it compares `current` against `min`, is
satisfied, skips, and prints `BOOTLOADER: up to date` anyway. The unit is not at fault — a
floor is what it is for — and ADR 0013 D3 rejects masking it for that reason. So this is a hand
step, and `platform-updates` is what keeps it from sitting unnoticed for another nine months by
reporting the `CURRENT`/`LATEST` pair every day. → *The 2026-10-10 update-policy readings*.

**This one is the operator's at the board, and not over SSH.** `sudo rpi-eeprom-update` and
`reboot` are both outside the allowlist, and more to the point a bootloader that does not come
back is not reachable over SSH at all. `RELEASE` stays `default`: `latest` is the feature
branch, and this host has no want that a newer bootloader serves.

**How the tool does it**, from its own `-h` on this host, read on 2026-10-11:

- `-a` writes `recovery.bin`, `pieeprom.upd` and `pieeprom.sig` to the boot partition. **It
  does not flash anything.** At the next boot the ROM runs `recovery.bin`, which updates the
  EEPROM, renames itself to `recovery.000` so it cannot run twice, and resets the system.
- The `.sig` file is a SHA256 of the image, against filesystem corruption rather than against
  an attacker — the help text says so itself.
- The current bootloader **config** is retained (`-d` is what would replace it, and is not
  used here), and a backup of it goes to `/var/lib/raspberrypi/bootloader/backup`.
- `-r` removes the staged files and cancels a pending update.

⚠️ **It reports availability through its exit status, and `1` is ambiguous.** Measured on
2026-10-11 at 22:30: with the bootloader behind, a hand run prints `BOOTLOADER: update
available` with the pair and **exits 1**, while the vendor unit — which passes `-s` — logged
`Skipping automatic bootloader upgrade. current 1765222194 >= min 1746713597` and
`BOOTLOADER: up to date` at 13:53:11 the same day. Same tool, same pair, opposite prose,
because the unit asks whether a floor is met and a hand run asks whether a newer release
exists. The script's own `die()` also exits `1`, so a non-zero status alone cannot tell "an
update is available" from "the tool failed" — only the presence of the `CURRENT`/`LATEST` pair
on stdout can. That is what #333 fixed in the reader after this exact status failed the
check's first run on the Pi.

- [ ] Read first, and keep the readings:

      ```bash
      rpi-eeprom-update
      cat /etc/default/rpi-eeprom-update
      ls -l /boot/firmware/ | grep -iE "pieeprom|recovery"
      df -h /boot/firmware
      ```

      `FIRMWARE_RELEASE_STATUS` should read `default`. Nothing should be staged yet — if
      anything is, something is already half-applied and that gets read before anything is
      added to it. `/boot/firmware` had 432M free of 510M on 2026-10-10.

      Also read the sleep window, as `briefing`, because a `halt` from `pi-sleep` part-way
      through this is the one interruption it cannot survive:

      ```bash
      sudo -u briefing cat /var/lib/briefing-agent/sleep-schedule.json
      ```

      `"sleep": null` is what "nothing will halt the board" looks like. An absent file means
      the same. → `.claude/skills/upgrading-the-pi/SKILL.md`, *When it runs*; ADR 0008 D4.

- [ ] Stage the write:

      ```bash
      sudo rpi-eeprom-update -a
      ls -l /boot/firmware/ | grep -iE "pieeprom|recovery"
      ```

      Record what it printed and which files appeared. **Nothing in the EEPROM has changed at
      this point**, so this is the last moment at which stopping costs nothing:
      `sudo rpi-eeprom-update -r` cancels it.

- [ ] Reboot, standing at the board, and watch it come back:

      ```bash
      sudo reboot
      ```

      The flash happens before the kernel starts, so a monitor on HDMI is the only thing that
      can show a failure while it is happening.

- [ ] Confirm the EEPROM moved, and record all of it:

      ```bash
      rpi-eeprom-update
      ls -l /boot/firmware/ | grep -iE "pieeprom|recovery"
      uname -r
      systemd-analyze
      ```

      `CURRENT` must read the 2026-09-25 release — epoch **1790351949**, the `LATEST` above —
      and `recovery.bin` should have become `recovery.000`. If `CURRENT` still reads
      1765222194, the write did not take: record what `rpi-eeprom-update` says about why, and
      stop rather than repeating it.

- [ ] Close with the verification set, and paste each one:

      ```bash
      systemctl is-system-running
      systemctl --failed
      systemctl show -p ActiveState,SubState,NRestarts \
          briefing-agent.service platform-ui.service platform-notifier.service
      cd /srv/home_monitoring
      HOME_PLATFORM_PROFILE=production ./.venv/bin/python -m home_platform.bus check-broker
      ```

      `running`, nothing failed, every platform unit `active running` with `NRestarts=0`, and
      `it enforces credentials, and this account is accepted`. Then the UI over the tailnet,
      and `scripts/pi_preflight.py` at **7/7** from the laptop. → ADR 0013 D5 for why these
      five and not `is-active`.

⚠️ **If the board does not come back, the recovery path has never been exercised here.**
Raspberry Pi's documented route is a bootloader recovery image written to an SD card, which the
ROM loads instead of the installed bootloader; this host boots from `/dev/mmcblk0`, so the card
is also where the rest of it lives. Nobody on this host has tried it, so treat it as the
documented route and not as a tested one — which is the reason the step before it says to stop
at the first refusal rather than retry.

## ModemManager, cups-browsed and bluetooth

**Decided in ADR 0012 D4, group one, and applied on 2026-10-09 under #283.** All three
came with the Raspberry Pi OS desktop image, and nothing was using any of them: there is no
`ttyUSB*` device for `ModemManager` to manage, `cups-browsed` is network printer discovery
and the component behind the 2024 remote-code-execution chain, and adapter `hci0` exists but
nothing in this repository has ever used Bluetooth. `sudo apt install modemmanager
cups-browsed bluez pulseaudio-module-bluetooth` puts all four packages back.

⚠️ **Not in this section:** `cups`, `avahi-daemon` and `lightdm` with `graphical.target`
are D4's group two, and they are the operator's question. **`avahi-daemon` stays** either
way — `rasperypi5.local` is mDNS. The desktop was answered under #285 → *The boot target*.

Run on the Pi as `michi`, in the operator's own terminal — `sudo` needs a password since
*SSH and sudo on the Pi*. `scripts/pi_preflight.py` was **7/7** at 21:32 beforehand.

- [x] Read first. All three units were `enabled active`, `ls /dev/ttyUSB*` found nothing,
      and the dry run named exactly four packages, with `cups` and `avahi-daemon` not among
      them:

      ```bash
      apt-get -s remove --purge modemmanager cups-browsed bluez
      ```

      `pulseaudio-module-bluetooth` is the fourth, pulled in because it depends on `bluez`.
      The dry run also listed `libmbim-glib4`, `libmbim-proxy`, `libmbim-utils`,
      `libqmi-glib5`, `libqmi-proxy`, `libqmi-utils`, `libqrtr-glib0` and
      `libwlroots-0.18` as no longer required.

- [x] Stop and disable the three first, so nothing half-removed is left running:

      ```bash
      sudo systemctl disable --now ModemManager.service cups-browsed.service bluetooth.service
      ```

      It removed `bluetooth.target.wants/bluetooth.service`, `dbus-org.bluez.service`,
      `dbus-org.freedesktop.ModemManager1.service`, and the `multi-user.target.wants`
      links for `cups-browsed.service` and `ModemManager.service`.

- [x] Purge the four **by name**:

      ```bash
      sudo apt purge modemmanager cups-browsed bluez pulseaudio-module-bluetooth
      ```

      `Removing: 4`, 13.9 MB freed, and config files purged for `cups-browsed`, `bluez` and
      `modemmanager`.

- [x] ⚠️ Read `autoremove` with `-s` first, then purge the orphans **by name** — the
      *Cockpit* precedent above:

      ```bash
      sudo apt-get -s autoremove
      sudo apt purge libmbim-glib4 libmbim-proxy libmbim-utils libqmi-glib5 \
          libqmi-proxy libqmi-utils libqrtr-glib0
      ```

      `-s autoremove` offered eight: the seven `ModemManager` libraries and
      `libwlroots-0.18`. The seven were purged (`Removing: 7`, 7,419 kB freed).
      ⚠️ `libwlroots-0.18` was **left installed**, for the reason the *Cockpit* section gives,
      and is still queued. `bluez-firmware` also stays installed — it is firmware files
      only, with no unit.

- [x] Confirm it, which is #283's *Done when*. Read at 21:35, from the laptop:

      ```bash
      ssh rp5 'systemctl is-active ModemManager.service cups-browsed.service bluetooth.service cups.service avahi-daemon.service'
      ssh rp5 'ss -tulnH'
      HOME_MONITORING_PI_HOST=rp5 HOME_MONITORING_PI_ROOT=/srv/home_monitoring \
          uv run python scripts/pi_preflight.py
      ```

      The three are `not-found`, and `cups` and `avahi-daemon` are `enabled active`.
      `ss -tulnH` is **row-for-row identical** to the reading at
      21:32: it gained no row and lost none, `cups` is still on `127.0.0.1:631` and
      `[::1]:631`, and `avahi-daemon` is still on `5353/udp`. `/etc/bluetooth`,
      `/var/lib/bluetooth`, `/etc/ModemManager` and `/etc/cups/cups-browsed.conf` are gone.
      The preflight is **7/7** again, so mDNS and `ssh rp5` were untouched.

## nfs-common and rpcbind

**Decided in ADR 0012 D3, amended, and applied on 2026-10-09 under #282.** `rpcbind` was
on `0.0.0.0:111` over TCP and UDP because the NFS client `nfs-common` was installed, on a
host that mounts no NFS and serves none.

⚠️ **It was not the clean removal D3 described.** `rpd-common`, the Raspberry Pi desktop's
core metapackage, lists `nfs-common` in its `Depends:`, so purging `nfs-common` also purges
`rpd-common`, `rpd-x-core`, `rpd-wayland-core` and `pcmanfm` — and removes **nothing** from
`rpcbind`, which is only left orphaned beside the whole desktop. Asked of the operator on
2026-10-09: nobody uses a screen on this Pi, so the host goes headless, and that answer is
#285's as well. The desktop programs themselves (`labwc`, `lightdm`, `lxpanel-pi`, …) were
**left installed**; `sudo apt install nfs-common rpd-wayland-core rpd-x-core` puts all of it
back.

Run on the Pi as `michi`, in the operator's own terminal. `scripts/pi_preflight.py` was
**7/7** at 21:40 beforehand.

- [x] Read first. All three units `enabled active`; `rpcinfo -p` listed only the portmapper
      itself; `rpc-statd` inactive. The dry run is where the coupling showed:

      ```bash
      apt-get -s remove --purge nfs-common
      ```

      `REMOVED: nfs-common pcmanfm rpd-common rpd-wayland-core rpd-x-core`, with `rpcbind`
      only in the *no longer required* list. `network-manager` and `wpasupplicant` — the
      Pi's only link is Wi-Fi — are `apt-mark` **manual**, and neither they nor
      `openssh-server` nor `avahi-daemon` were in that list.

- [x] Stop the listeners first:

      ```bash
      sudo systemctl disable --now rpcbind.socket rpcbind.service nfs-blkmap.service
      ```

      It removed the `sockets.target.wants`, `nfs-client.target.wants` and
      `multi-user.target.wants` links. The "triggering units are still active" warning is
      the order the three were named in: at 22:15 all three were `inactive` and nothing was
      on `111`.

- [x] Purge the five the dry run named, **by name**:

      ```bash
      sudo apt purge nfs-common rpd-common rpd-x-core rpd-wayland-core pcmanfm
      ```

      `Removing: 5`, 5,163 kB freed. `update-alternatives` moved `x-session-manager` to
      `lxsession`, and `dpkg` left `/usr/share/raspi-ui-overrides/applications` behind as
      not empty.

- [x] ⚠️ Read `autoremove` with `-s` first, then purge **by name** — the *Cockpit*
      precedent:

      ```bash
      apt-get -s autoremove | grep -E '^Remv' | wc -l
      apt-get -s purge rpcbind libnfsidmap1
      sudo apt purge rpcbind libnfsidmap1
      ```

      `-s autoremove` offered **69**: `rpcbind`, `libnfsidmap1` and the 67 desktop
      packages the four metapackages had held. Only the two were purged (`Removing: 2`,
      569 kB). The 67 are **still queued**, so a blanket `autoremove` now takes the desktop —
      which on a headless host is not a loss, and is still a decision for #285 rather than a
      side effect of anything else. `libnfsidmap1` had no installed reverse dependency.

- [x] Confirm it, which is #282's *Done when*. Read at 22:17, from the laptop:

      ```bash
      ssh rp5 'ss -tulnH'
      HOME_MONITORING_PI_HOST=rp5 HOME_MONITORING_PI_ROOT=/srv/home_monitoring \
          uv run python scripts/pi_preflight.py
      ```

      Against the 21:40 reading `ss -tulnH` lost **exactly the four `111` rows** and gained
      none; `dpkg -l` no longer knows `rpcbind` or `libnfsidmap1`. The preflight is **7/7**,
      `avahi-daemon`, `NetworkManager` and `ssh` are `active`, and `systemctl get-default`
      is still `graphical.target` — the boot target is #285's change, not this one. The two
      UDP sockets that survived were named under *The 2026-10-09 audit readings*: avahi's.

## The boot target

**Decided in ADR 0012 D4 group two, amended, and applied on 2026-10-09 under #285.** The
operator's answer, which is a statement about the household and cannot be read off the
host: **nobody uses a screen on this Pi.** So it boots `multi-user.target`, and the
desktop is installed but never started. `sudo systemctl set-default graphical.target`
puts it back at the next boot.

Run on the Pi as `michi`, in the operator's own terminal. `scripts/pi_preflight.py` was
**7/7** at 23:07 beforehand.

- [x] Read first, on the wake boot of 20:47:14 that the end-to-end sleep item above
      measured — still the running boot at 23:07, `/proc/uptime` `8409.76`:

      ```bash
      systemd-analyze
      systemd-analyze critical-chain graphical.target
      systemctl show -p ActiveEnterTimestampMonotonic lightdm.service ssh.service \
          multi-user.target graphical.target
      ```

      | Unit | Active at, monotonic |
      |---|---|
      | `ssh.service` | 8.216 s |
      | `lightdm.service` | 8.346 s |
      | `multi-user.target` | 17.411 s |
      | `graphical.target` | 17.411 s |

      ⚠️ **The desktop is not on the critical path, so this change does not shorten a wake.**
      `multi-user.target` and `graphical.target` are reached in the same instant, and what
      both wait for is `home-monitoring.target` → `network-online.target` →
      `NetworkManager-wait-online.service` at **+7.033 s**, the longest unit in
      `systemd-analyze blame` — the Wi-Fi association, *The link this host is on* above.
      `lightdm` was up nine seconds before either target.

      ⚠️ **That boot did not have the briefing agent stopped**, though ADR 0012 D4 said so.
      It was stopped from the UI at 20:20:13 on the boot before; it is `enabled`, so
      `journalctl -u briefing-agent.service -b` shows it starting at 20:47:29 and ready at
      20:47:31 on this one.

      So the before/after wake-boot pair #285 asked for was **not taken**, on the operator's
      decision: the reading above predicts no difference, and the pair costs a sleep cycle.
      What would reopen it is the next boot's `systemd-analyze` putting `multi-user.target`
      materially earlier than 15.5 s of userspace.

- [x] Switch the default, which is the whole change:

      ```bash
      sudo systemctl set-default multi-user.target
      systemctl get-default
      ```

      ```
      Removed '/etc/systemd/system/default.target'.
      Created symlink '/etc/systemd/system/default.target' → '/usr/lib/systemd/system/multi-user.target'.
      multi-user.target
      ```

      At 23:33 `readlink /etc/systemd/system/default.target` read
      `/usr/lib/systemd/system/multi-user.target` and the preflight was **7/7**. `lightdm`
      is still `active`: `set-default` changes the next boot and stops nothing, and nobody
      ran `systemctl stop lightdm.service`, so the desktop runs until the Pi next boots.

- [x] At the next boot, for whatever reason it happens, read `systemctl get-default`,
      `systemctl is-active lightdm.service` (expect `inactive`) and `systemd-analyze`, and
      write the figures here beside the table above.

      The next boot was the attended reboot onto the 6.18.50 kernel at 00:27 on 2026-10-10,
      under *Security updates*. `get-default` read `multi-user.target` and `lightdm.service`
      read `inactive`. `systemd-analyze` read
      `Startup finished in 1.714s (kernel) + 14.426s (userspace) = 16.140s` and
      `multi-user.target reached after 14.354s in userspace`; `ssh.service` was active at
      8.176 s. That is 14.4 s of userspace against the 15.5 s that would reopen the
      before/after pair. It was not a wake boot and it ran a different kernel, so it is
      consistent with the prediction rather than a measurement of the desktop's cost.

⚠️ **Not changed, and found on the way: `michi` is logged in automatically on the console.**
`/etc/systemd/system/getty@tty1.service.d/autologin.conf` runs
`agetty --autologin michi`, and `/etc/lightdm/lightdm.conf` sets `autologin-user=michi`
with `autologin-session=rpd-labwc`. Booting headless ends the second; the first stays, so
anybody at the keyboard has a shell as `michi`. `sudo` still asks for the password. That is
a physical-access question and nobody has asked it yet.

**The 67 desktop packages `apt-get -s autoremove` offers are left installed**, on the
operator's decision. Nothing starts them on `multi-user.target`, and removing them is a large
`apt` change best made on its own, read package by package — never as a blanket
`autoremove`.

## The host firewall

**Decided in ADR 0012 D9 and applied on 2026-10-10 under #287.**
The Pi drops every inbound connection it was not told to accept, so the next package that
opens a port on every interface is blocked rather than invisible. It accepts:

- loopback;
- replies to connections the Pi opened;
- everything on `tailscale0`;
- ICMP;
- `22/tcp`, which is key-only SSH;
- `5353/udp`, which is mDNS and **load-bearing**, since the preflight resolves
  `rasperypi5.local` through it;
- `41641/udp`, which is tailscaled's direct path;
- DHCP replies.

`sudo systemctl disable --now nftables.service` undoes it, and with the drop-in below that
removes only this table.

⚠️ **This section is the operator's.** `sudo nft` is not in the allowlist, so an agent can
prepare it but not apply it. **Apply it only after the *Security updates* section is
finished**, which is D9 condition 1. Be near the board: the fallback is the physical
console, where `tty1` logs `michi` in by itself (*The boot target*). ADR 0012 D9's reopen
condition is a ruleset that has locked the operator out once, so the undo timer below
protects against that.

- [x] Read first, at 23:52 on 2026-10-09, as `michi` without `sudo`. The preflight was
      **7/7** beforehand.

      | Reading | Value |
      |---|---|
      | `ss -tulnH`, LAN-facing | `0.0.0.0:22`, `[::]:22`, `*:5353/udp`, `*:41641/udp`, `[fe80::…]:546/udp`, and two ephemeral UDP ports, `56783` and `37276` |
      | `ss -tulnH`, not LAN-facing | `127.0.0.1` and `[::1]` on `631`, `1883` and `8080`; `100.69.36.62` and `fd7a:…` on `443` and tailscaled's own ports |
      | `nftables.service` | `disabled`, `inactive` |
      | `/etc/nftables.conf` | Debian's stock file, 243 bytes, an empty `inet filter` table that opens with **`flush ruleset`** |
      | `ExecStop=` of `nftables.service` | **`/usr/sbin/nft flush ruleset`** |
      | packages | `nftables 1.1.3-1`, `iptables 1.8.11-2` as `iptables-nft`, `tailscale 1.102.5` |
      | tailscaled | `NetfilterMode` `2` (on), `PORT="41641"` in `/etc/default/tailscaled` |
      | kernel | `6.12.62+rpt-rpi-2712` |

      ⚠️ **The stock file and the stock unit would each break D9 condition 2.** tailscaled
      writes its own chains (`ts-input`, `ts-forward`, `ts-postrouting`) through
      `iptables-nft`, so they live in the same kernel ruleset. `flush ruleset` deletes all of
      them. It would happen once when the file is loaded, and again every time the service
      stops. So the ruleset below is a table of its own, `inet home_filter`, replaced by
      itself on reload and never flushed. The drop-in below changes the stop command to delete
      only that table.

      The two ephemeral UDP ports were `avahi-daemon`'s on the last reading (ADR 0012, the
      #282 amendment). They receive replies to queries the Pi sent, which the
      `established,related` rule accepts.

- [x] The ruleset, checked by the Pi's own `nft` in a throwaway user and network namespace.
      The check used no `sudo`, wrote no file and never touched the host's ruleset. It was
      run with the operator's yes on 2026-10-09:

      ```bash
      ssh rp5 'unshare -rn sh -c "r=\$(cat); printf %s\\\\n \"\$r\" | /usr/sbin/nft -f - && printf %s\\\\n \"\$r\" | /usr/sbin/nft -f - && /usr/sbin/nft list ruleset"' < nftables.conf
      ```

      It loaded twice and listed one table, so a reload replaces the table rather than
      stacking a second copy. Exit 0. `/etc/nftables.conf`, 489 bytes,
      `md5 ccbcfa4556c158c03c8056ddeaf48fb7`:

      ```
      #!/usr/sbin/nft -f

      table inet home_filter
      delete table inet home_filter

      table inet home_filter {
      	chain input {
      		type filter hook input priority filter; policy drop;
      		iif "lo" accept
      		ct state established,related accept
      		ct state invalid drop
      		iifname "tailscale0" accept
      		meta l4proto { icmp, ipv6-icmp } accept
      		tcp dport 22 accept
      		udp dport 5353 accept
      		udp dport 41641 accept
      		udp sport 67 udp dport 68 accept
      		ip6 saddr fe80::/10 udp sport 547 udp dport 546 accept
      	}
      }
      ```

      The empty `table` line before the `delete` makes the delete safe when the table does
      not exist yet. There is no `forward` or `output` chain, because D9 is about inbound
      only. Indentation is tabs.

- [x] **Read again on the day, after *Security updates* was finished and the reboot onto
      6.18.50, at about 00:28 on 2026-10-10.** Two of these are readings ADR 0012 D10 could
      not take, and both gaps close here.

      - `ss -tulnH` showed the same LAN-facing set: `22`, `5353/udp`, `41641/udp` and
        `546/udp`. The two ephemeral ports were now `51255` and `60535`.
      - `sudo ss -tulnp` named every owner:

        | Port | Owner |
        |---|---|
        | `5353/udp` and both ephemeral ports | `avahi-daemon` |
        | `41641/udp` | `tailscaled` |
        | `546/udp` on `fe80::…` | `NetworkManager` (DHCPv6) |
        | `22/tcp` | `sshd` |

      - `sudo nft list ruleset` held only `iptables-nft`'s tables: `ip`/`ip6` `filter`,
        `nat` and `mangle`, with tailscaled's `ts-input`, `ts-forward` and
        `ts-postrouting` chains in them. Nothing else was loaded.
      - `nc -vz 192.168.178.25 111` from the laptop said `Connection refused`.

- [x] Write both files. ⚠️ **The first paste failed, harmlessly.** The terminal indented
      every pasted line by two spaces, so the shell never saw either `EOF` and both
      heredocs ran on. The operator ended them by typing `EOF` at the `>` prompt.
      `/etc/nftables.conf` was left with a trailing `  EOF` line. The drop-in was left with
      the `EOF` line and the two commands that should have followed it, so `daemon-reload`
      and `nft -c` never ran. The service was still `disabled` and nothing was loaded. Each
      file was read back with `cat -A`, then repaired with short lines that cannot wrap:

      ```bash
      sudo sed -i '/^ *EOF$/d' /etc/nftables.conf
      sudo sed -i -e '/^ *EOF$/,$d' -e 's/^ *//' /etc/systemd/system/nftables.service.d/10-home-monitoring.conf
      sudo systemctl daemon-reload
      sudo nft -c -f /etc/nftables.conf && echo CHECK-OK
      ```

      `CHECK-OK`.

      - The drop-in is byte-identical to the block below,
        `md5 7a8d0a872b588c651009ca23a1a3b726`, and `systemctl cat nftables.service`
        shows it after the stock `ExecStop=`.
      - `/etc/nftables.conf` holds the rules above, word for word, indented with two
        spaces instead of tabs, which `nft` does not care about:
        `md5 78e7684cab9a476dd4ccc21712c87de2`.

      ```
      [Service]
      ExecStop=
      ExecStop=/usr/sbin/nft delete table inet home_filter
      ```

      The empty `ExecStop=` clears Debian's `flush ruleset` before the new command is set.
      If a later `nftables` upgrade asks about `/etc/nftables.conf`, answer **N**.

- [x] **Arm the undo, then load.** Run with the first terminal held open, at about 00:34:

      ```bash
      sudo systemd-run --unit=nft-revert --on-active=10min /usr/sbin/nft delete table inet home_filter
      sudo nft -f /etc/nftables.conf && echo LOADED
      ```

      ```
      Running timer as unit: nft-revert.timer
      Will run service as unit: nft-revert.service
      LOADED
      ```

      Unless it is cancelled, the timer deletes the table ten minutes later. That covers a
      lockout that also loses this terminal.

- [x] From the laptop, as the **second** session, at 00:34 to 00:37:

      | Check | Result |
      |---|---|
      | `ssh rp5 true` | ok |
      | `scripts/pi_preflight.py`, whose check 1 resolves `rasperypi5.local` over mDNS | **7/7** |
      | `nc -vz 192.168.178.25 22` | `succeeded` |
      | `nc -vz 192.168.178.25 111` | **`Operation timed out`**, where it said `Connection refused` before the load |
      | the UI over the tailnet | HTTP 200 |
      | `tailscale ping rasperypi5` | `via 192.168.178.25:41641 in 9ms`, a direct path and not a DERP relay |
      | outbound from the Pi | `ping 1.1.1.1` answered; `tailscale netcheck` `UDP: true` |
      | `check-broker` | `it enforces credentials, and this account is accepted` |

      The timeout on 111 is the evidence #287 asked for, where its done criteria said
      "refused". A port nothing listens on answers with a refusal. Under a drop policy it
      answers nothing at all.

      On macOS, `nc -w` does not bound the connect. Use `nc -G3` instead, or a closed port
      hangs for about 75 s.

- [x] Keep it. In the first terminal, at 00:37:

      ```bash
      sudo systemctl stop nft-revert.timer
      sudo systemctl enable --now nftables.service
      systemctl is-enabled nftables.service; systemctl is-active nftables.service
      sudo nft list ruleset | grep -E "^table"
      ```

      `Created symlink '/etc/systemd/system/sysinit.target.wants/nftables.service'`,
      `enabled`, `active`. The tables listed were `ip filter`, `ip nat`, `ip6 filter`,
      `ip6 nat`, `ip mangle`, `ip6 mangle` **and** `inet home_filter`, so starting the
      service flushed nothing of tailscaled's. At 00:37:47 the revert timer was gone,
      `tailscaled` had `NRestarts=0`, the UI answered 200 and the preflight was **7/7**.

- [x] Reboot, attended, at about 00:39, so that the boot order is proved while the
      operator is near the board rather than at the next wake from sleep. SSH answered at
      **00:39:54**.

      - `nftables.service` was `enabled` and `active`, and the system was `running` with no
        failed units: `1.710s (kernel) + 17.005s (userspace)`. Every platform unit,
        `mosquitto`, `tailscaled` and `ssh` was at `NRestarts=0`.
      - Active at, monotonic: `nftables.service` 4.37 s → `network-pre.target` 6.19 s →
        `NetworkManager.service` 8.02 s → `tailscaled.service` 9.03 s. So the table is in
        place before Wi-Fi comes up, and tailscaled adds its chains after it.
      - `sudo nft list ruleset | grep -E "^table"` showed `inet home_filter` and all six of
        `iptables-nft`'s tables.
      - Port 22 was `succeeded` and port 111 `Operation timed out`. The UI answered 200,
        `tailscale ping` went direct via `:41641` in 9 ms, and the preflight was **7/7**.

## Automatic deployment to the Pi

**Nothing to do here, and nothing pending.** ADR 0001 D1 rejects anything whose
purpose is to execute code on the Pi from the pipeline, so `production.yml` carries
no install job rather than a gated one: `production` shows only the checks, and a red
`production` still means something is actually wrong. Deploying is
`.claude/skills/promoting-to-production/SKILL.md`, by hand, against the deployment
checkout created above under *Raspberry Pi host* and reached as described under
*Reaching the Pi from a laptop*.

The sketch that used to stand here — a self-hosted runner, and a repository
variable `PI_DEPLOY_ROOT` naming the deployment checkout — was deleted under #58.
It named the same directory as `HOME_MONITORING_PI_ROOT` under a second name, and
ADR 0001 D1 had already rejected the runner it assumed.

