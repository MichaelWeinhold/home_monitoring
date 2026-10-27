# Manual steps

Console work that cannot be scripted. Keep this list current: when a PR needs a
console action to go with it, the step is added here in the same PR.

Status legend: `[ ]` open, `[x]` done.

This file holds the Pi's hand-made **state** and how to **reproduce** it on a new card: the
commands, one check each, the undo, each lesson as one ⚠️ line beside the command it
constrains, and the open work. A run's output, timestamps and first attempts go to
`docs/pi-history/<section>.md` in the same change, and the section ends with a pointer there.
When a step is done, delete its box and say in the section what is now true; `[x]` stays only
on checklists that repeat. A procedure meant to be repeated goes in a skill. Nothing needed
to rebuild the Pi may exist only in `docs/pi-history/`. → ADR 0016.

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
- [ ] Store client ID and secret as `agent.google-client-id` / `agent.google-client-secret`.
- [ ] Run the one-time consent flow on the Pi; the refresh token is stored
      encrypted in the state DB, not in `/etc/credstore`.

## Microsoft — Outlook mail + calendar via Graph

Personal outlook.com accounts no longer support IMAP basic auth, so Graph is the
only path.

- [ ] Azure Portal → **App registrations** → New registration.
- [ ] Supported account types: **Personal Microsoft accounts only** (`consumers`).
- [ ] Authentication → **Allow public client flows = Yes** (required for the
      device-code flow; a headless Pi has no browser).
- [ ] API permissions → Microsoft Graph → **Delegated**: `Mail.Read`,
      `Mail.ReadWrite`, `Mail.Send`, `Calendars.Read`, `offline_access`.
- [ ] No client secret — this is a public client. Only `agent.ms-client-id` is stored.
- [ ] Run the device-code login once and grant consent.

## Telegram

Both bots are set up; how each box was evidenced → `docs/pi-history/telegram.md`.

- [x] BotFather → `/newbot` → store the token as `agent.telegram-bot-token`.
      Use a **separate bot** from the platform notifier's — see below.
- [x] Send the new bot a message, then read your numeric chat ID from
      `https://api.telegram.org/bot<TOKEN>/getUpdates` → `[telegram] chat_id`.
- [x] BotFather → `/setcommands`: register a command when you want it in Telegram's menu,
      not the planned list up front. The agent answers a typed command either way.
- [x] BotFather → `/setprivacy` → **Enable** (the bot only ever needs your DMs; no group
      chat is planned). BotFather → `/setprivacy` → the bot prints the status.

## Telegram — platform alerts

A **second bot**, separate from the briefing agent's. Platform alerts must survive a
broken agent config, and a deploy stops every platform unit, so the path that carries
them cannot depend on this repo's Python being up. See #21.

- [x] BotFather → `/newbot` → store the token as `notifier.telegram-bot-token`.
- [x] Read the numeric chat ID as above → `[notifier] chat_id`. The notifier owns this
      chat ID; a publisher says what happened, never where it goes.
- [x] BotFather → `/setprivacy` → **Enable**, as for the agent's bot.
- [ ] No `/setcommands` — this bot is outbound only and never accepts input.
- [x] Verify without sending anything: `uv run platform-notifier check-config`. It
      prints the broker, the chat and the topic, and never the token. `install.sh` runs it
      under the production profile on every deploy.

## MQTT broker

The bus every service talks over. Decided in `docs/adr/0002-service-bus.md`, built in #23.

**State.** mosquitto `2.0.21-1` from `trixie/main`, `mosquitto.conf` the Debian default and
unedited (`dpkg -V mosquitto` is silent). It **enforces credentials** and is **bound to
loopback**: `127.0.0.1:1883` and `[::1]:1883`, no `listener` line, no `/etc/mosquitto/acl`.
Nothing but this platform publishes to it. The sensor nodes are ESP32 / ESPHome / Zigbee
class (#183), cannot join the tailnet, and reach the broker only once the LAN listener below
is opened.

**Verify.** `check-broker` asks the broker, not `/etc`, with the units' credential:

```bash
sudo systemd-run --pipe --wait -q -p User=briefing \
  -p WorkingDirectory=/srv/home_monitoring -E HOME_PLATFORM_PROFILE=production \
  -p LoadCredential=mqtt-username:platform.mqtt-username \
  -p LoadCredential=mqtt-password:platform.mqtt-password \
  /srv/home_monitoring/.venv/bin/python -m home_platform.bus check-broker
```

`as platform accepted`, `anonymous refused`, `verdict it enforces credentials, and this account
is accepted`, exit `0`. **Only the anonymous refusal proves enforcement**: a broker with
`allow_anonymous true` accepts a credential and ignores it. Exit `1` is the account refused,
which is every platform service locked out, loopback included.

→ `docs/pi-history/mqtt-broker.md` for the record.

### The credential every platform service carries

**State.** `platform.mqtt-username` is `platform` and `platform.mqtt-password` its password, the
account `mosquitto_passwd` created below → *Setting a credential*. Nothing reconciles the two
halves: change the broker's password and the credstore in the same sitting, or every platform
service is locked out. `check-config` names the stores and reads none of them.

### Authentication

The operator's, with a password. ADR 0002 D8 bundles credential, ACL and listener into one
change; authentication went first on its own on 2026-10-07, which D8 permits — it forbids
listening before authenticating, not the reverse. → ADR 0002 D8, *Split under issue 205*.

**State.** `/etc/mosquitto/passwd` holds the `platform` account, `root:mosquitto 0640`.
`/etc/mosquitto/conf.d/auth.conf` holds exactly:

```
allow_anonymous false
password_file /etc/mosquitto/passwd
```

**Reproduce.**

```bash
PW=$(sudo cat /etc/credstore/platform.mqtt-password)
echo ${#PW}
sudo mosquitto_passwd -b /etc/mosquitto/passwd platform "$PW"
unset PW
sudo chown root:mosquitto /etc/mosquitto/passwd
sudo chmod 640 /etc/mosquitto/passwd
sudo sh -c 'printf "allow_anonymous false\npassword_file /etc/mosquitto/passwd\n" > /etc/mosquitto/conf.d/auth.conf'
sudo systemctl restart mosquitto
```

⚠️ Read the printed length before `mosquitto_passwd`, and stop if it is not what `sudo wc -c`
reports for the store. `-b` takes an empty password silently and writes a valid-looking entry that refuses
every client.

⚠️ Short lines only, never a heredoc or a long one-liner: a wrapped paste once fed `-b` an
empty string, and a heredoc once left a 0-byte `auth.conf`.

⚠️ `mosquitto_passwd` then warns `group is not root`. **Never answer it with
`chown root:root`**: that takes the read away from the broker. → *The password file's
ownership* below.

⚠️ No `acl_file` here: an ACL with no `platform` rule denies the platform's own services
everything. It goes on with the listener.

**Verify.** `check-broker`, as above, then `systemctl show -p NRestarts` on the platform units:
`is-active` is not health.

**Undo.** `sudo rm /etc/mosquitto/conf.d/auth.conf && sudo systemctl restart mosquitto`.

### The password file's ownership

**State.** `root:mosquitto 0640` is correct while the Pi runs 2.0.x, settled under #213 from
the source rather than the warning's wording. The broker drops to `mosquitto` before it loads
`password_file`, so it needs the group read; owner `root` keeps it from rewriting its own
credentials. Every refusal upstream is still `#if 0`, a warning only, through 2.1.2.
`root:root` is the known broken answer (eclipse-mosquitto/mosquitto#2925).

The rule a future mosquitto will enforce — owner **and** group equal to the broker's user, no
world bits — cannot be met by this arrangement. The `unattended-upgrades` policy blacklists
`mosquitto` (*Security updates*), so a new one arrives only through an attended upgrade.

- [ ] **Before every `apt upgrade` that moves `mosquitto`**, read `apt-cache policy
      mosquitto`. If the candidate is not `2.0.x`, read its `ChangeLog.txt` for *refuse*. If the
      refusal is enforced, do the migration below in the same sitting as the upgrade, never
      after: `allow_anonymous false` means a broker that cannot load the file locks out every
      client, loopback included.
- [ ] **After every one**, run `check-broker`. `as platform accepted` and exit `0` is the only
      proof the file loaded; `Restart=on-failure` makes a moment's `is-active` meaningless.

**The migration**, owed only then — before it, it gives up the root ownership and gains nothing:

```bash
sudo install -d -o mosquitto -g mosquitto -m 0700 /etc/mosquitto/auth
sudo install -o mosquitto -g mosquitto -m 0600 /etc/mosquitto/passwd /etc/mosquitto/auth/passwd
sudo -u mosquitto mosquitto_passwd -b /etc/mosquitto/auth/passwd <user> "<password>"
```

Then `password_file /etc/mosquitto/auth/passwd` in `auth.conf`, a restart and `check-broker`.
⚠️ Copy the file, never symlink it: 2.1 opens it with `O_NOFOLLOW`. 2.1 also deprecates
`password_file` for a plugin, so read whether the option still exists. `/etc/mosquitto/acl`
takes the same ownership.

### Opening the listener to the LAN

Not done, and **wanted**: the sensor nodes publish from elsewhere on the LAN (#57). Nothing to
publish to yet: issue 187. ⚠️ **The listener makes `home/notify/telegram` reachable from the
LAN**, so every step here goes on before it, in one sitting.

- [ ] Create a broker user per sensor node, **without `-c`**, which truncates the file and the
      `platform` account with it:
      `sudo mosquitto_passwd -b /etc/mosquitto/passwd sensor-<name> "<password>"`
- [ ] Write `/etc/mosquitto/acl`. The one `platform` account covers every platform service; a
      sensor account gets one `topic write` line per topic its node publishes, never a subtree.
      The five reading topics are the ones `contracts.py` defines:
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
      `topic read home/#` is what lets the platform hear a reading at all. ⚠️ A sensor account
      that gains a `read` rule could subscribe to `home/notify/telegram`, so an actuated node is
      a decision, not a line. → ADR 0014, D1 and D5. The file takes the password file's
      ownership, `root:mosquitto 0640`.
- [ ] **Lengthen the `platform` password**, in this sitting: it is 8 characters, harmless on
      loopback and LAN-guessable behind a listener. `mosquitto_passwd -b` without `-c`, then
      the credstore, then `check-broker` **before** `lan.conf`. → ADR 0012 D6.
- [ ] Write `/etc/mosquitto/conf.d/lan.conf`, last:
      ```
      listener 1883
      acl_file /etc/mosquitto/acl
      ```
      ⚠️ `listener 1883` with no address binds every interface, loopback included. Do not
      narrow it to the LAN address: the platform connects to `localhost`.
- [ ] Restart mosquitto and verify all three: `ss -tln | grep 1883` shows the LAN address,
      `check-broker` passes as above, and a sensor account is **refused** on
      `home/notify/telegram`. The last needs `sudo apt install mosquitto-clients`, an Ask.

## journald settings for the log views

Decided in `docs/adr/0001-platform-update.md` (D9) and needed by the log views of
`docs/adr/0005-platform-ui-frontend.md`.

**State.** Two of D9's three settings live in the unit files and arrive with a deploy: no
`StandardOutput=append:…`, and `LogRateLimitIntervalSec=0`, which `tests/test_install_script.py`
asserts over every unit file. The third, `journald.conf`, is **left alone** (#196): the journal
stays `Storage=volatile`, set by the vendor drop-in
`/usr/lib/systemd/journald.conf.d/40-rpi-volatile-storage.conf`, and there is no Log2Ram.
`/var/log/journal` is empty. `journal-archive.service` arrives with a deploy and copies the
journal into `/var/lib/home-platform-journal/<boot-id>/`, `root:systemd-journal 2750`, at every
**orderly** shutdown — reboots and scheduled halts alike. → ADR 0011.

⚠️ A wedge followed by a power cut has no orderly shutdown, so that boot's journal is lost.

**Sized on 2026-10-24**: `archived 13 boots, 134217728 bytes`, which is 128 MiB exactly — ten
boots of 8 MiB and three of 16. The quantum is journald's preallocated volatile file, so a
boot costs 8 MiB whatever it logged, and 16 if it filled the first. 14 boots is therefore
112 MiB, or 224 MiB at two files each, both inside the ceiling: the **count** binds and the
256 MB is a backstop. ADR 0011 D5's constants stand, amended there rather than changed.

**Verify.**

```bash
systemctl is-active journal-archive.service
ls -l /var/lib/home-platform-journal
journalctl --directory=/var/lib/home-platform-journal/<boot-id> --list-boots
HOME_PLATFORM_PROFILE=production .venv/bin/journal-archive check-config
```

`active (exited)` (its work is in `ExecStop=`); one 32-hex directory per orderly shutdown; the
Logs page saying "With N earlier boots archived at shutdown" with the same N. If a directory
is missing, `sudo systemctl stop journal-archive.service` and read
`journalctl -u journal-archive.service` while the journal is still live.

→ `docs/pi-history/journald.md` for the record.

## LLM providers

Only the ones enabled in `config.toml` `[llm]`.

- [ ] Anthropic Console → API key → `ANTHROPIC_API_KEY`.
- [ ] Google AI Studio → API key → `GEMINI_API_KEY`.
- [ ] A self-hosted model: none until one is measured on the Pi (ADR 0020, D6). Then
      an `[llm.endpoint.<name>]` with its `base_url` in `config.toml` — no credential.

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

The Pi clones and pulls this repository with a **read-only deploy key**: repo-scoped by
construction, unable to reach the REST API, and with nothing to rotate. Applied on 2026-10-06
under #120. Run on the Pi as `michi`, except the GitHub steps.

**State.**

- `~/.ssh/home_monitoring_deploy`, no passphrase, is the Pi's **only** outbound SSH key:
  deploy key `165533075`, `read_only=true`, fingerprint
  `SHA256:XdvBXUNC24sRBZAeizylOwl5u3x6MVppLgkrKXBawyE`.
- `michi`'s `~/.ssh/config` holds the alias, and `origin` points at it:

  ```
  Host github-home-monitoring
      HostName github.com
      User git
      IdentityFile ~/.ssh/home_monitoring_deploy
      IdentitiesOnly yes
  ```

  `origin` is `git@github-home-monitoring:MichaelWeinhold/home_monitoring.git`.
- No account key on the Pi, no `url.*.insteadOf` rewrite in its global git config, and no
  account key registered for it on GitHub.
- Nothing on the Pi pulls on its own, and nothing pulls as `root`: the operator pulls in their
  own session, which is why the alias belongs to `michi`.

**Reproduce.**

```bash
ssh-keygen -t ed25519 -N '' -C 'home_monitoring deploy (rasperypi5)' \
    -f ~/.ssh/home_monitoring_deploy
```

Add the `.pub` half under *Settings → Deploy keys* on this repository, with **Allow write
access unticked**. Write the alias above, then:

```bash
git -C /srv/home_monitoring remote set-url origin \
    git@github-home-monitoring:MichaelWeinhold/home_monitoring.git
git -C /srv/home_monitoring fetch
```

⚠️ Generate the key **on the Pi**, never on a laptop and copied over.

⚠️ No passphrase: `git pull` runs non-interactively.

⚠️ The alias, not `git config core.sshCommand`: `git remote -v` is in the observe set and
`git config` is not, so the alias keeps the credential in use readable. → ADR 0004 D2.

⚠️ A host credential is retired in two places or it is not retired: delete the private half
on the host **and** the public half's registration on GitHub (`gh api -X DELETE
user/keys/<id>`, confirmed by title and id first).

⚠️ A non-interactive `ssh` needs `PATH=/home/michi/.local/bin:$PATH` ahead of `install.sh`,
which does `command -v uv`.

**Verify**, in this order, the second only once no account key exists:

- `ssh -T git@github-home-monitoring` greets `Hi MichaelWeinhold/home_monitoring!` — the
  repository, not the account. Exit `1` is normal.
- `git -C /srv/home_monitoring push --dry-run origin production` is refused:
  `ERROR: The key you are authenticating with has been marked as read only.`, exit `128`.
  A write-enabled key fetches exactly as well, so this is the only check that sees the tick.

**Undo.** Remove the deploy key under *Settings → Deploy keys*; the Pi can then no longer pull.

→ `docs/pi-history/github-credential.md` for the record.

## Raspberry Pi host

**State.**

- The deployment checkout is **`/srv/home_monitoring`**, `michi:briefing 750`, on
  `production`, cloned from this repository. It holds the real `config.toml`, gitignored. `HOME_MONITORING_PI_ROOT` names it. It is deliberately **not** under a home
  directory: `/home/michi` is `drwx------`, and a checkout below it is a unit that enables
  cleanly and never starts. → #86, ADR 0004 D3.
- **`install.sh` provisions the rest** (#95): the service account, the checkout's group,
  `config.toml` group-readable, the state and journal
  archive directories, and the interpreter under `/opt/uv/python`. It never widens a home
  directory: given a checkout it cannot let the service account into, it names the directory
  and stops.
- `uv` 0.10.8 for `michi`, at `/home/michi/.local/bin/uv`.
- `agent.token-encryption-key` was generated on the Pi with `openssl rand -base64 32` and never
  displayed.
- `config.toml` has `latitude`/`longitude` at Munich, `48.1372, 11.5756`, by the operator's
  choice (#303). Real home coordinates stay out of every tracked file.
- The timezone is `Europe/Berlin` (`timedatectl`), matching `[general] timezone`, and the RTC
  runs UTC, which is what ADR 0008 D3 writes the wake alarm against.

**Reproduce**, the two things a script cannot do — put the code and a credential on the machine:

```bash
sudo install -d -o michi -g michi /srv/home_monitoring
git clone -b production <this repository> /srv/home_monitoring
```

Then write `config.toml` and the credstore → *Setting a credential*, and run `install.sh`.

⚠️ `uv` is **not** on the `PATH` a non-interactive `ssh` command gets: use the absolute path the
preflight prints. `install.sh` needs it; the running units do not.

⚠️ `UV_PYTHON_INSTALL_DIR=/opt/uv/python` is not cosmetic: the project pins 3.12, Debian 13
ships 3.13, and `uv`'s default under `~/.local/share/uv/` is unreachable for the service
account — `203/EXEC` at the next restart (#107).

⚠️ One checkout on the Pi, never two: a second is exactly what ADR 0004 D4 refuses to let a
default guess at.

- [ ] Fit the official RTC backup cell and set `dtparam=rtc_bbat_vchg=3000000` in
      `/boot/firmware/config.txt`. No cell today (`/sys/class/power_supply/` is empty). ADR 0008
      needs it only for a schedule to survive a **mains cut**, not the wake. → *Halt and RTC wake*.

### Setting a credential

**State.** Every secret is a file in `/etc/credstore`, `root:root 0700`, named for its store,
`0600`, handed to a unit by its `LoadCredential=` lines. No `.env` is read in production; what
is not secret — `[telegram]`, `[broker]`, `[notifier]` — is in `config.toml`. → ADR 0024.
`.venv/bin/python -m home_platform.secrets required` lists the stores no deploy starts without;
a unit's `check-config` names all of its own. An optional one left absent is read as unset.

**Reproduce**, a store at a time; `sudo -v` first, and read the length, never the value:

```bash
sudo -v
sudo install -d -m 700 /etc/credstore
S=platform.mqtt-password
systemd-ask-password -n "$S:" | sudo tee /etc/credstore/$S >/dev/null
sudo chmod 600 /etc/credstore/$S
sudo wc -c /etc/credstore/$S
```

**Verify.** `sudo ls -l /etc/credstore`, then `install.sh`: a unit missing a required store
exits before it reports ready, so the install's restarts fail. `NRestarts=0` on each after.

The five stores `.env` had values for are in place since 2026-10-27; there is no `[broker]`.
- [ ] **Edit `config.toml` in the promotion carrying #497 and #456**, after `git pull`, before
      `install.sh` — old `production` refuses unknown tables. Copy it to `config.toml.before-497`
      (a rollback restores it), then add `[telegram] chat_id` = `TELEGRAM_CHAT_ID`, `[notifier]
      chat_id` = `PLATFORM_CHAT_ID`, and `[llm.terms] "gemini" = "paid"`. Once it ran clean,
      `rm .env`. → `docs/pi-history/raspberry-pi-host.md`, *The move to `/etc/credstore`*.

### Halt and RTC wake

ADR 0008 was accepted on what this host does across a halt.

**State.**

- **The RTC has no backup cell**, so it stops counting across a mains cut: it came up at
  `1970-01-01T00:00:14` after one on 2026-10-06 — and that line is what `POWER_LOSS` rests on,
  so the open box above, still the fix, turns nine of ADR 0022's fourteen boots `UNEXPLAINED`.
- **With the PSU live, a halt keeps the RTC's time and the alarm wakes the board.** By hand on
  2026-10-07, and by `pi-sleep.timer` itself on 2026-10-09, the kernel started about 14 s after
  the alarm epoch, and the alarm cleared itself.
- **`pi-sleep.timer` ticks every minute.** With no `/var/lib/briefing-agent/sleep-schedule.json`
  the host never sleeps (ADR 0008 D6). The panel at `/config/power` writes that file; no deploy
  writes or clears it.

⚠️ `halt` is in no allowlist. Arming the alarm by hand is interactive `sudo` at the keyboard,
never `sudo -n`, and a board that does not wake needs the power button. → ADR 0008 D9.

⚠️ The clock is not reported synchronised for about the first 51 s of a boot, and the enactor
holds off until it is. → ADR 0008 D8.

⚠️ `install.sh` runs `pi-sleep check-config` as the operator, who cannot read the schedule, so
it prints `window      unknown — … [Errno 13] Permission denied` and exits `0`. Never widen the
file's mode or put the operator in group `briefing` to quiet it. To see the window, run
`sudo .venv/bin/pi-sleep --config config.toml check-config` at the keyboard. → ADR 0008 D10.

**Verify** after any change to the enactor, the timer or the host's boot path:
`.claude/skills/using-the-raspberry-pi/SKILL.md`, *The end-to-end sleep test*.

→ `docs/pi-history/raspberry-pi-host.md` for the record.

### The link this host is on

- **Wi-Fi only.** Ethernet is not permitted on this network, so `eth0` stays `DOWN` with
  `carrier=0`, and no cable changes that.
- **`wlan0` is on 5 GHz with a thin margin**: −71 to −83 dBm on 2026-10-09, `power_save` on,
  and it drops its own association. Anything that has to know whether the board is alive
  reads the disk, not the network.
- **Improving the link is not this platform's business.** A watchdog, roaming or turning
  `power_save` off is each a change to the host's network behaviour, and its own issue.

⚠️ Early in a boot the wall clock is the previous boot's anchor until NTP corrects it, by
eight hours once here. Read `ExecMainStartTimestampMonotonic` against `/proc/uptime`, never
the wall-clock start time. → ADR 0008 D8, ADR 0010 D2.

→ `docs/pi-history/raspberry-pi-host.md` and `docs/pi-history/2026-10-09-pi-went-silent.md`
for the record.

## SSH and sudo on the Pi

ADR 0004 D8 recommended this and #59 applied it on 2026-10-06. Three changes, and **the order
is part of the change**: each is a console step on a live host with a lockout failure mode.

**State.** `michi` has a password (`passwd -S` → `P`) and is in `%sudo` and `systemd-journal`,
so `journalctl -u` needs no `sudo`. Root's password is locked and `/root/.ssh/authorized_keys`
is empty. `/etc/sudoers.d/010_pi-nopasswd` is gone: passwordless `sudo` covers exactly section
1's allowlist, and `%sudo`'s `(ALL:ALL) ALL` stays behind the password. `sshd` takes public keys
only, and `~/.ssh/authorized_keys` holds one key,
`SHA256:Bgh3DlG5HTqwkE62X2dsg/eUeu9VhH46QXXkLZXKNf8`, the laptop's `id_ed25519_rpi`.

⚠️ The unit is **`ssh.service`**, not `sshd.service`. A reload aimed at the wrong name succeeds
and does nothing.

### 1. The sudoers allowlist

**The file is `deploy/sudoers/020_briefing-deploy`**, tracked here and installed byte for byte.
It and `deploy/systemd/install.sh` change **together** or the deploy breaks. sudoers matches the
exact argument vector, so argument order in the script is load-bearing, every unit has to be
spelled in full — `briefing-agent.service`, never `briefing-agent` — and the checkout path has
to be the real one.

`tests/test_install_allowlist.py` reads both and compares them argument for argument: every
literal token in a `sudo -n` call has to match an entry in the same position, and only a token
the script cannot resolve — `$ROOT`, `$OWNER`, the staged unit — matches freely. It strips the
escaped colon before comparing, because sudoers syntax is not content, and it checks the
`sha256` below against the tracked file. It cannot see the Pi, so that hash is the whole of
what ties this repository to the host, and it cannot check a target *under* `$ROOT`.

CI runs `visudo -c -f` on the file as the `checks / sudoers` job. A file in `/etc/sudoers.d`
that does not parse takes `sudo` down with it, on a host whose recovery path is a physical
console.

**Why each entry is there**, under ADR 0018 D1 — a tracked non-interactive caller, the Pi
skill's **Change** set, or an ADR's open measurement. An entry citing none of the three comes
off, and **an attended command is not a reason**: a password prompt at the board is correct.

| Entry | Source |
|---|---|
| `BRIEFING_USER`, `BRIEFING_REPAIR`, `BRIEFING_DIRS`, `BRIEFING_PYTHON`, `BRIEFING_UNIT`, `BRIEFING_POLKIT` | `install.sh` |
| `BRIEFING_CTL` — `daemon-reload`, `reenable`, `start`, `restart` | `install.sh` |
| `BRIEFING_CTL` — `enable`, `disable`, `stop` | the **Change** set; `install.sh` calls none of the three |
| `BRIEFING_WAKE` | ADR 0008 D9's open question, and the one entry with an **expiry**: it comes off once whether this RTC holds an alarm across a power-off is measured and recorded |
| `BRIEFING_PROBE` | the preflight's checks 5 and 6 |

`BRIEFING_USER` and `BRIEFING_REPAIR` are there because `install.sh` creates the service
account and repairs the checkout itself rather than asking a person to — #95 and #101, and ADR
0004 D2's amendment for why that is the resolution and not a widening. `BRIEFING_REPAIR` runs on
**every** install after #101, so it is not an optional entry.

Deliberate, and kept that way:

- **The colon in `chown michi\:briefing` is escaped**, because sudoers reserves `:`. Without it
  `visudo -c -f` refuses the file. `install.sh` uses a plain colon.
- **The paths are the ones `secure_path` resolves**: `/usr/bin/install`, `/usr/bin/systemctl`.
- **`BRIEFING_PROBE` takes no argument restriction**, runs as `briefing` and changes nothing.
  It is how `install.sh` and the preflight ask what the service user may reach, so it survives
  any narrowing, or checks 5 and 6 become unaskable. → ADR 0004 D2.
- **No wildcard on a `systemctl` verb or a unit name**, because `systemctl edit` opens an
  editor as root. `reenable` moves a unit between targets, which `enable` cannot.
  → #60, ADR 0018 D1.
- **`BRIEFING_UNIT` installs from `~/.cache/briefing-agent-deploy`**, mode 700, never from
  `/tmp`, so no other account can swap a staged unit before root installs it.
- **No deploy uses `BRIEFING_WAKE`, and no power-off verb is granted.** Unused is not
  unjustified: ADR 0008 D9 granted it so the RTC question above can be measured without a
  person at a keyboard. `tests/test_install_allowlist.py` asserts the second.
- **A timer carries the verbs and the service it triggers carries none**: `pi-sleep.timer`
  and `platform-updates.timer`. `systemctl start pi-sleep.service` would halt the board when
  the window is open. To run a sleep tick by hand, stop the timer and run
  `sudo .venv/bin/pi-sleep --config config.toml check-config`, which halts nothing.
  `platform-updates.service` is refused for the other reason — nothing non-interactive starts
  it, ADR 0018 D2 — and its by-hand run needs no `sudo` at all:

  ```bash
  cd /srv/home_monitoring
  HOME_PLATFORM_PROFILE=production .venv/bin/platform-updates check-config
  ```

  It prints what a run would read and publishes nothing. A real run needs the broker
  credential from `/etc/credstore`, so it is the unit's: `sudo systemctl start
  platform-updates.service` with password sudo, and it publishes exactly as the timer's run
  does, so the notifier relays anything due to Telegram.
- **`BRIEFING_REPAIR` names `/srv/home_monitoring` literally**, so moving the deployment
  checkout means editing that file too.

⚠️ Installing a unit file as root is root-equivalent, so the allowlist does not stop `michi`
escalating. It stops a second account, makes the privileged surface enumerable, and keeps an
agent holding the SSH key off arbitrary root commands. → ADR 0004 D10.

⚠️ `timestamp_type=global` is in effect, so one typed password satisfies `sudo -n` for
everything until it expires, and the allowlist is not consulted. `install.sh` completing proves
nothing about an entry unless `sudo -k` ran first. → *The other five files in
`/etc/sudoers.d`* below; #162.

**State.** `/etc/sudoers.d/020_briefing-deploy` holds `deploy/sudoers/020_briefing-deploy`
byte for byte,
`-r--r----- root root`. Last re-installed on 2026-10-27 under #460, ahead of the promotion
that needs `platform-metrics.service`'s lines; `sha256 28edea39`, read off the host, not off
this page.

**Reproduce.** The operator's: it is outside the allowlist and takes a password. Re-install
**before** the promotion whose `install.sh` needs a changed entry, because a deploy against
the older file stops at the first command it lacks. On the laptop, from a named revision:

```bash
git show origin/main:deploy/sudoers/020_briefing-deploy > 020_briefing-deploy
shasum -a 256 020_briefing-deploy
scp 020_briefing-deploy "$HOME_MONITORING_PI_HOST":~/020_briefing-deploy
```

Then on the Pi:

```bash
sudo visudo -c -f ~/020_briefing-deploy
sudo install -o root -g root -m 440 ~/020_briefing-deploy /etc/sudoers.d/020_briefing-deploy
sudo visudo -c
sudo -k
sudo -n -l
```

⚠️ Name a revision, and never reuse a draft already in `$HOME`: on 2026-10-06 a stale one
parsed, was installed twice, and lacked three entries. Compare the `sha256` at both ends
before installing and `rm ~/020_briefing-deploy` after. → #165.

⚠️ Validate before installing. A file in `/etc/sudoers.d` that does not parse takes `sudo`
down with it. Draft under `$HOME`, never in `/tmp`.

⚠️ A new unit's lines reach `main` while the Pi is on `production`, which is why the `git show`
above is the laptop's: the Pi's checkout being behind does not block the install, and the
install has to come first.

**Verify.** `sudo -n -l` resolves the file command for command, and answers with no live
timestamp — the `sudo -k` above guards a later `sudo -n <command>`, not this listing. It prints
each `NOPASSWD:` set as **one line**, so `grep -c` returns 1 and reads as a missing entry:
count occurrences, and `grep -o platform-sentinel.service | wc -l` is 8, one `install` plus six
verbs. `sudo -n -l <command>` answers for a single exact argument vector without running it,
which is how a promotion's calls are checked before the deploy. No
`systemctl` verb names `pi-sleep.service` or `platform-updates.service`, and there is no
`halt`, `poweroff`, `reboot` or `shutdown`. `visudo -c -f` checks syntax only, never
staleness. After a change to the polkit rule, ask the matrix ADR 0010 D4 measured, for
`platform-ui.service`'s own process:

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

Exit `0` for the first four and `2` for the last two is the pass. polkit answers about another
account's process only to root, so that `sudo` is the operator's password.

**Undo.** `sudo rm /etc/sudoers.d/020_briefing-deploy`. `install.sh` then stops at its first
`sudo -n`.

### 2. Removing blanket passwordless root

The half that can lock the deploy path out, so each step ends in evidence. **Healthy** means
`systemctl show -p ActiveState,SubState,NRestarts <unit>` reads `active`, `running` and an
`NRestarts` that has **not moved**, read before and after: `Type=notify` proves the unit got
ready, not that it stayed up.

**Reproduce**, on a new card, in this order:

1. The units healthy, and the `sudo -n` `install.sh` on `production`, before anything else.
2. Deploy once with `010_pi-nopasswd` still in place, so the staging path is proved while
   blanket `sudo` is there to fall back on.
3. Install section 1's allowlist and deploy again: a failure now is the allowlist being wrong,
   not missing.
4. `sudo rm /etc/sudoers.d/010_pi-nopasswd`, deploy a third time, and run the preflight.

⚠️ Keep a session with working `sudo` open until step 4 is green.

⚠️ Keep the order even where steps 2 and 3 collapse into one deploy: it is what tells a
staging-path failure from an allowlist failure.

**Verify.** `sudo -l` lists `(ALL : ALL) ALL`, the `(root) NOPASSWD:` allowlist and
`(briefing) NOPASSWD: /usr/bin/true, /usr/bin/test`, and no `(ALL) NOPASSWD: ALL`. The
preflight is **7/7**: its gate, `sudo -n -u briefing true`, is in the allowlist.

**Undo.** `sudo visudo -f /etc/sudoers.d/010_pi-nopasswd`, with the password.

### 3. `PasswordAuthentication no`, and `PermitRootLogin no`

Decided `no` on 2026-10-01 under #59: root's password is locked, its `authorized_keys` is empty,
and there is one human account.

**State.** `/etc/ssh/sshd_config.d/10-hardening.conf`, `root:root 644`, 77 bytes,
`md5 8899386d4501e0ac547a53a84f5a33b8`:

```
PasswordAuthentication no
KbdInteractiveAuthentication no
PermitRootLogin no
```

`KbdInteractiveAuthentication no` is already effective and is written anyway: with `UsePAM yes`
it is the second route a password takes into `sshd`.

**Reproduce.** The operator's: none of these commands is in the allowlist, nor should be.
Stage the file from the block above, then:

```bash
sudo install -o root -g root -m 644 ~/10-hardening.conf /etc/ssh/sshd_config.d/10-hardening.conf
sudo sshd -t
sudo systemctl reload ssh
```

⚠️ First confirm key login from **every** machine that needs it: any other reaches the Pi with
a password today and stops the moment this lands. The fallback is the physical console.

⚠️ `sshd -t` before the reload: a reload on a rejected configuration leaves the old one
running, which looks like success until the next restart.

⚠️ Keep the current session open, and log in from a second one before closing it.

**Verify.** `sudo sshd -T | grep -E '^(passwordauthentication|permitrootlogin|kbdinteractiveauthentication) '`
reads `no` three times. Then ask the server, which is worth more than the parsed configuration:

```bash
ssh -o BatchMode=yes -o PreferredAuthentications=password -o PubkeyAuthentication=no rp5 true
```

`Permission denied (publickey).`, exit 255.

**Undo.** `sudo rm /etc/ssh/sshd_config.d/10-hardening.conf && sudo systemctl reload ssh`.

### What stops being passwordless, and is accepted rather than fixed

- `sudo ss -tlnp` asks for a password. Plain `ss -tln` lists the ports and omits the process
  names. No allowlist entry for it.
- Every other console step in this file needs the password. None is **denied**: `michi` is in
  `%sudo`, so `(ALL:ALL) ALL` survives behind it, and only the deploy path is passwordless.
- **A new platform unit needs new lines in `BRIEFING_UNIT` and `BRIEFING_CTL`**, or the deploy
  path cannot install or start it.

### The other five files in `/etc/sudoers.d`

**Recorded under #412, not adopted.** None is this platform's, nothing here manages one, and
ADR 0018 D6 says recording their effect is worth doing and changing them is not.

**State**, read on 2026-10-24 with `ls -l` and `dpkg -S`:

| File | Size | Shipped by | Conffile |
|---|---|---|---|
| `010_at-export` | 36 | `raspberrypi-sys-mods 1:20260914` | yes |
| `010_dpkg-threads` | 44 | `raspberrypi-sys-mods 1:20260914` | yes |
| `010_global-tty` | 31 | `raspberrypi-sys-mods 1:20260914` | yes |
| `010_proxy` | 211 | `raspi-config 20261026` | yes |
| `README` | 1068 | `sudo 1.9.16p2-3+deb13u2` | yes |
| `020_briefing-deploy` | 5718 | no package — section 1 above | — |

All six are `-r--r----- root root`. The five vendor files are conffiles of packages the
**attended** upgrade moves, so one can arrive as a conffile prompt.
→ `.claude/skills/upgrading-the-pi/SKILL.md`.

Their merged effect is the `Defaults` line of `sudo -n -l`, read the same day (the `\:`
escapes `sudo -l` prints are plain colons here):

```
env_reset, mail_badpass,
secure_path=/usr/local/sbin:/usr/local/bin:/usr/sbin:/usr/bin:/sbin:/bin, use_pty,
env_keep+=NO_AT_BRIDGE, env_keep+=DPKG_DEB_THREADS_MAX, timestamp_type=global,
env_keep+="http_proxy HTTP_PROXY", env_keep+="https_proxy HTTPS_PROXY",
env_keep+="ftp_proxy FTP_PROXY", env_keep+=RSYNC_PROXY, env_keep+="no_proxy NO_PROXY"
```

Two of those the deploy path depends on:

- **`secure_path`** decides the binaries the allowlist spells. The entries say `/usr/bin/install`
  and `/usr/bin/systemctl` because that is what it resolves, so a changed `secure_path` breaks
  every entry at once rather than one.
- **`timestamp_type=global`** is the ⚠️ in section 1: one typed password satisfies `sudo -n`
  until it expires. → #162.

⚠️ **Which file sets which entry is not established.** The four are `-r--r-----`, so reading one
is an attended `sudo` at the board, and `dpkg --verify` answers `????????? c` for each because
it cannot read them either — they are not verified unmodified, only recorded as shipped. The
names say the obvious thing; the `Defaults` line above is the part that was read.

⚠️ The proxy `env_keep` entries carry into a root command. This host sets no proxy, so there is
nothing to do here — it is worth knowing rather than discovering.

**Verify.** `ls -l /etc/sudoers.d/` and `sudo -n -l`, both the operator's own and neither
needing a password. **Undo.** Nothing was changed.

→ `docs/pi-history/ssh-and-sudo.md` for the record: the 2026-10-06 sitting, every sudoers
re-install, and the polkit measurement ADR 0010 D4 was accepted on.

## Retired from the Pi

No `RasperyPi` unit, checkout or credential backup remains on the Pi. → #52, #286.

→ `docs/pi-history/retired-from-the-pi.md` for the record.

## GitHub

**State.** `main` and `production` are protected by **repository rulesets**, configured
through the API and readable back with `gh api repos/:owner/:repo/rulesets` (ids `21996072`
and `21996108`). Nobody bypasses either, the owner included.

| Rule | `main` | `production` |
|---|---|---|
| Direct push blocked (PR required) | yes | yes |
| Required checks: `checks / check`, `checks / secrets`, `checks / sudoers`, `closing-references` | yes | yes |
| Branch must be up to date before merge | yes | yes |
| Force-push blocked | yes | yes |
| Branch deletion blocked | yes | yes |
| Conversations must be resolved | yes | yes |
| Stale approvals dismissed on new push | yes | yes |
| Linear history required | yes | **no** |
| Merge methods offered | squash, rebase | merge commit only |
| Required approvals | 0 | 0 |
| `require_extra_approval_for_unattributed_changes` | `false` | `false` |

- `production` takes a merge commit only, because promotion merges `main` in as-is; a squash
  or rebase would make the two branches diverge for good.
- Approvals are `0` because GitHub does not let an author approve their own PR, so on a
  one-person repository any higher number is a lock with no key. The ruleset and the
  required checks are the gate. The same reasoning keeps the unattributed-changes rule off;
  reopen both if a second person gets push access. → #137.
- All four required checks are reported by the GitHub Actions app (`integration_id`
  15368); `closing-references` is the job id in `pr-closes.yml` (#304), and `checks / sudoers`
  is a job of its own in `checks.yml` rather than a sixth step in `check` (ADR 0018 D5).
- Two account SSH keys remain, `macbook pro ssh` (this laptop's `~/.ssh/id_ed25519`) and
  `Linux_Arch_SSh` (the operator's). The key from a wiped work machine was deleted. → #137.
- Eight early commits on `main` read back as `"author": null` and stay: repairing them would
  rewrite published history both rulesets protect.
- **Secret scanning and push protection are not available on this plan.** The `secrets` job
  in `checks.yml` is the substitute: it asks `.gitignore` which tracked files should not be
  there. It catches a committed file, not a key pasted into a source line. → #16.

**Reproduce.** ⚠️ A ruleset PUT replaces the whole ruleset, so read it first, change one rule
in the body, and diff the readback against the state before:

```bash
gh api repos/:owner/:repo/rulesets/<id> > ruleset.json
gh api repos/:owner/:repo/rulesets/<id> --method PUT --input ruleset.json
```

**Verify.**

```bash
gh api repos/:owner/:repo/rulesets/<id> \
  --jq '.rules[] | select(.type=="required_status_checks")
        | .parameters.required_status_checks[].context'
```

`checks / check`, `checks / secrets`, `checks / sudoers`, `closing-references`, on both ids.
⚠️ A ruleset edit is the only thing that makes a check **block** a merge; a workflow on its own
is a visible red.

- [ ] Confirm in *Settings → Emails* that neither retired work address is still on the account
      in any role, and in *Settings → SSH and GPG keys* that no GPG key carries one. Taken as
      stated so far: the token in use lacked the `user` and `admin:gpg_key` scopes. → #137.
- [ ] Search the login keychain for entries under either retired address —
      `security find-internet-password -a <address>` and its `find-generic-password`
      equivalent — and delete what is found. The sandbox refused both, so this is unknown
      rather than clean. → #137.
- [ ] Decide whether `production` should refuse merges from anywhere but `main`. No ruleset
      expresses it; enforcing it means a job in `pr.yml` that fails when the base is
      `production` and the head is not `main`. Convention only, until then.
- [ ] Revoke the Buf Schema Registry token, `BSR_TOKEN`, at buf.build. Only the retired
      `RasperyPi` stack used it, and deleting `deploy.env` from the Pi on 2026-10-09 ended
      the copy, not the token. The operator's call. → #286,
      `docs/pi-history/retired-from-the-pi.md`.

→ `docs/pi-history/github.md` for the record.

## The sentinel's sudoers entries and its first alert

Decided in ADR 0015 D4 and D6, applied on 2026-10-22 under #388, verified on 2026-10-24
under #405. `platform-sentinel.service` was the first new platform unit since the allowlist
was written, so it needed seven new sudoers lines before the promotion that carried it.

**State.** The seven lines are in the block under *SSH and sudo on the Pi*, where they are
state: the unit install into `/etc/systemd/system/platform-sentinel.service` plus the six
verbs `enable`, `reenable`, `disable`, `start`, `stop`, `restart`, each pinned to
`platform-sentinel.service` by name. The unit itself is installed by `install.sh`, so
nothing here is hand-made any more. The alert path is proven end to end: one
`logger -p user.crit` line produced one Telegram message, the identical line ten minutes
later produced none, and `— 1 more` followed when the fifteen-minute window closed.

⚠️ **Until the config page writes `notification-rules.json`, every rule is on at
`CRITICAL`** — a first deploy alerts with nothing configured. The file is the config
page's and needs no hand edit.

⚠️ **The only thing this host has ever logged at `0..2` is `sudo: a password is
required`** — ADR 0018's allowlist refusing a command, five times in the fifteen days to
2026-10-24 and no hardware or kernel fault at all, so an arriving alert is likelier to be a
session reaching past the allowlist than a Pi in trouble. It **does** collapse on a repeat
from a second login since #422: the collapse key masks the digits in the unit as well, so a
per-login `session-8.scope` and `session-24.scope` are one fault. → #360, #422.

**Verify.** `logger -p user.crit "sentinel test"` → one message titled
`kernel: sentinel test`, `kernel` because `logger` writes with no unit. A repeat of the
same line inside fifteen minutes is collapsed and **logs nothing**, so confirm it from
`journalctl -p crit`, never from the chat it did not reach.

**A rules change is picked up without a restart**, proven on 2026-10-26: a switch saved
on `/config/notifications` at 14:45 had the sentinel log `the notification rules changed,
so the watch restarts` at 14:45:18 CET, and the unit never restarted.

⚠️ **`restarts` is switched off on this host, deliberately. Do not switch it back on.**
The file did not exist when #449 was promoted, so every rule defaulted on and the
demonstration below alerted with nothing configured; the operator's own save that
afternoon created it with `log_level` alone. Off is the state the operator chose.

⚠️ **`timers` reads off after the promotion that carries #451**, because the saved file
lists `log_level` alone. Switching it on is the operator's choice, as `restarts` was.

- [ ] **Watch a stopped timer become one alert, after the promotion that carries #451,
      with `timers` on.** `sudo systemctl stop pi-sleep.timer`, wait a minute for exactly one
      `pi-sleep.timer is stopped`, then `sudo systemctl start pi-sleep.timer`. Both verbs
      are in the allowlist. Record it under `docs/pi-history/`.

⚠️ **`boot_unexpected` (#483) and `storage_forecast` (#462) read off after their promotions**,
for the same reason: the saved file lists `log_level` alone. Each is the operator's to switch.

- [ ] **See one boot alert, after the promotion that carries #483, with `boot_unexpected`
      on.** Pull the Pi's power while it runs, restore it, and expect exactly one
      `The Pi came back from a boot that did not end in a shutdown`; then
      `sudo systemctl restart platform-sentinel.service` and expect nothing more. Record it under
      `docs/pi-history/`.

**The watchdog is proven on the Pi since 2026-10-26.** A frozen `platform-ui` was killed
by systemd inside its `WatchdogSec=`, restarted, and its `NRestarts` rise produced exactly
one `… restarted on its own` message. → #449.

**Verify.** The operator types the freeze — the process is `briefing`'s and the verb is in
no allowlist, and a session's refused attempt is itself an alert:

```bash
sudo systemctl kill -s STOP --kill-whom=main platform-ui.service
```

`journalctl -u platform-ui.service` then shows `Watchdog timeout` between half and the
whole of `WatchdogSec=` later, and `NRestarts` reads one higher.

→ `docs/pi-history/sentinel.md` for the record.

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
→ *Halt and RTC wake*, above, and `docs/adr/0008-scheduled-sleep-and-wake.md`, D10, for why it does not
stop a deploy.

⚠️ **A failed `install.sh` on this host may be the Wi-Fi link or Telegram, not the release.**
A unit that did not report ready because DNS or Telegram did not answer means re-run it, which
is idempotent, before rolling back. → `docs/pi-history/2026-10-09-pi-went-silent.md`.

⚠️ On the deploy that introduces a new entry point, the preflight's check 6 fails **before**
`install.sh` runs, because the install builds the console script. That is expected and not a
reason to stop. → `docs/pi-history/update-check.md`.

## Reaching the platform UI

Decided in `docs/adr/0005-platform-ui-frontend.md` (D6, D7).

**State.** `platform-ui.service` is installed by `install.sh` like every other unit, runs as
`briefing` under `home-monitoring.target`, carries the `platform` broker credential, and binds
**`127.0.0.1:8080` only**. It is reached two ways:

- **Over the tailnet**, at `https://rasperypi5.taila0f772.ts.net`, signed in. `tailscaled`
  terminates TLS and injects `Tailscale-User-Login`; the tailnet's login is
  `MichaelWeinhold@github`.
- **Over an SSH local forward**, read-only, needing nothing installed:

  ```bash
  ssh -L 8080:127.0.0.1:8080 rp5          # then http://127.0.0.1:8080
  ```

  ⚠️ That path carries no `Tailscale-User-Login`, so the unit controls and the power form do
  not appear. A client on it can send the header itself; that is not a hole, because whoever is
  on that forward is `michi`. → ADR 0005 D7, as amended under #100.

**Verify** after any install that touches the unit:

```bash
systemctl show -p ActiveState,SubState,NRestarts platform-ui.service
systemctl list-dependencies home-monitoring.target
ss -ltn | grep 8080
```

`active`, `running`, an `NRestarts` that does not move, both units under the target, and
exactly one listener, `127.0.0.1:8080` — nothing on `0.0.0.0`, `[::]` or the LAN address.

### The tunnel, under #161

The operator's: `apt` and `sudo` outside the allowlist ask for a password. Applied on 2026-10-06.

**State.** `tailscale` from `pkgs.tailscale.com` on the Pi, node `rasperypi5`, `100.69.36.62`,
user-owned and **untagged**, **key expiry disabled** (`KeyExpiry: None`). Serve is enabled on
the tailnet and publishes one entry, `https://rasperypi5.taila0f772.ts.net` → `proxy
http://127.0.0.1:8080`, tailnet only. The tailnet also carries SSH to the Pi through `sshd`'s
existing listener, with no new one (ADR 0004 D9, amended under #198). The laptop
(`macbook-pro-von-michi`, Standalone build) and the phone are on the same tailnet. **The
laptop's tunnel is off in its normal state**, switched on only when the UI or the tailnet SSH
alias is wanted.

**Reproduce**, on the Pi:

```bash
curl -fsSL https://pkgs.tailscale.com/stable/debian/trixie.noarmor.gpg \
  | sudo tee /usr/share/keyrings/tailscale-archive-keyring.gpg >/dev/null
curl -fsSL https://pkgs.tailscale.com/stable/debian/trixie.tailscale-keyring.list \
  | sudo tee /etc/apt/sources.list.d/tailscale.list
sudo apt-get update && sudo apt-get install -y tailscale
sudo tailscale up
sudo tailscale serve --bg 8080
```

`tailscale up` prints a sign-in URL to approve elsewhere. The first `serve` refuses with
`Serve is not enabled on your tailnet` and prints the link that enables it, certificates
included. Then, in the admin console: *Machines → `rasperypi5` → Disable key expiry*.

⚠️ Not Tailscale's `curl … | sh` one-liner: it pipes a remote script into a root shell, and the
commands above are what it does, visibly.

⚠️ **Disable key expiry, or the UI goes dark on its own** 180 days later, with the cause six
months upstream of the symptom. Re-read `KeyExpiry` from the node afterwards, not the console.

⚠️ Never `tailscale funnel`: it publishes to the internet, which ADR 0005 D6 rejects.

⚠️ On the laptop, `brew install --cask tailscale-app` needs a terminal for `sudo`. From a
non-interactive shell, `brew fetch --cask tailscale-app` and `open` the `.pkg` instead.

**Verify.**

- On the Pi, `ss -ltn`: `8080` still `127.0.0.1` only, and every new listener on a tailnet
  address (`100.64.0.0/10`, `fd7a:115c:a1e0::/48`), none on `0.0.0.0` or the LAN address.
- From the tailnet, `https://rasperypi5.taila0f772.ts.net/` answers `200` and the header reads
  *Signed in as …*; `/status/stream` delivers `retry: 500` and a `status` event without
  buffering.
- From the LAN without Tailscale, all three refuse: `http://<LAN address>:8080/` and
  `https://<LAN address>/` cannot connect, and the MagicDNS name does not resolve.
- From a phone **on mobile data with Wi-Fi off**, the page loads signed in. That one is the
  operator's: no session here can reach a phone.

**Undo.** `tailscale serve --https=443 off`; `sudo apt-get purge tailscale` and delete the
keyring and the list file.

→ `docs/pi-history/platform-ui.md` for the record.

## Cockpit

Not installed, decided on 2026-10-06 under #64. The seven `cockpit` packages are purged,
`/etc/cockpit`, which `apt` does not take and which held a private key, was removed by hand,
and nothing listens on 9090. `sudo apt install cockpit` restores it, if ADR 0005's reopen
condition is ever met.

⚠️ Read `sudo apt-get -s autoremove` before any autoremove and purge **by name**, never by a
glob such as `cockpit*`. `libwlroots-0.18`, an orphan of a `labwc` upgrade, is left installed on
purpose: removing something else is not the operation that should decide the desktop stack.

→ `docs/pi-history/cockpit.md` for the record.

## Security updates

**Decided in ADR 0012 D2 and applied on 2026-10-10 under #281.** The Pi installs Debian's
security updates by itself through the `apt-daily` timers; everything else is an attended
`apt upgrade`, whose steps are `.claude/skills/upgrading-the-pi/SKILL.md`. D2's three
conditions: the first catch-up is attended, `mosquitto` is blacklisted, and nothing reboots.

**State.**

- `unattended-upgrades 2.12` is installed. It wrote `/etc/apt/apt.conf.d/20auto-upgrades`
  itself, with `Update-Package-Lists "1"` and `Unattended-Upgrade "1"`.
- `/etc/apt/apt.conf.d/52home-monitoring`, 333 bytes,
  `md5 3b146597ee3caae1aad4919756b12b54`:

  ```
  #clear Unattended-Upgrade::Origins-Pattern;
  Unattended-Upgrade::Origins-Pattern {
    "origin=Debian,codename=${distro_codename}-security,label=Debian-Security";
    "origin=Debian,codename=${distro_codename}-updates,label=Debian";
  };
  Unattended-Upgrade::Package-Blacklist { "mosquitto"; };
  Unattended-Upgrade::Automatic-Reboot "false";
  ```

  `#clear` empties the list Debian's `50unattended-upgrades` would add the point release to,
  and `52` sorts after `50`. The blacklist is a regular expression, so `libmosquitto1` and
  `mosquitto-clients` are held as well.
- Most of what looks like security is not on this host: `wpasupplicant`, `openssh-server`,
  `libc6`, `sudo` and `systemd` come from the point release or the Raspberry Pi archive, so
  they move **only** through an attended upgrade.
- The kernel is `6.18.50+rpt-rpi-2712`; `6.12.62` and `6.12.47` stay installed as the
  rollback. `apt autoremove` is left alone, for the reason *The boot target* gives.
- The last attended run was **2026-10-26 09:16**, under #490: 45 upgraded, nothing newly
  installed, nothing removed, no conffile prompt, and no reboot owed. It left `tailscale
  1.104.2` and `rpi-eeprom 28.34-1`, whose bootloader image did not move — `CURRENT` is
  still the release *The bootloader EEPROM* names.
- **18 packages are held back, 0 of them security**: the `libcamera`, `rpicam-apps` and
  `pipewire` cluster, which moves only if `libcamera0.6` is removed. `apt upgrade` will
  not take it, and taking it is its own decision. → ADR 0013, D3.

**Reproduce.** The operator's, in their own terminal, **near the board**: `wpasupplicant` is
among the packages on a Wi-Fi-only host. Take the attended catch-up first, then the policy,
then the package:

```bash
sudo apt update
sudo apt upgrade
sudo tee /etc/apt/apt.conf.d/52home-monitoring >/dev/null <<'EOF'
<the five lines above>
EOF
sudo apt install unattended-upgrades
```

⚠️ The policy before the package, or the package runs on Debian's defaults, the point release
included.

⚠️ Short lines that cannot wrap. A wrapped one-line `printf` once left the policy at 0 bytes;
a heredoc works only if its `EOF` line arrives unindented.

⚠️ `apt upgrade` is not `apt-get upgrade`: it installs new packages, the kernel among them.
`apt-get -s full-upgrade` is the simulation that predicts it. Reboot attended afterwards.

**Verify** with the tool, not by reading `/etc`:

```bash
apt-config dump | grep -E "Origins-Pattern|Package-Blacklist|Automatic-Reboot |Periodic::(Update|Unattended)"
sudo unattended-upgrade --dry-run --debug 2>&1 | grep -E "Allowed origins|blacklist|Packages that will|No packages found"
```

One `Origins-Pattern` entry, `-security`; `Initial blacklist: mosquitto`;
`Automatic-Reboot "false"`; both `Periodic` values `"1"`. Then `check-broker` and the preflight.

**Undo.** `sudo apt purge unattended-upgrades` (which takes `20auto-upgrades` with it), then
`sudo rm /etc/apt/apt.conf.d/52home-monitoring`.

→ `docs/pi-history/security-updates.md` for the record of each run.

### Widening the policy to `trixie-updates`

Decided in ADR 0013 D2, applied on 2026-10-12 at 11:55 under #306. The second origin in
**State** above is this: Debian's `-updates` suite, its channel for fixes too urgent to wait
for a point release. On this host it reaches neither the kernel nor the firmware, which are
Raspberry Pi's. The Raspberry Pi archive and Tailscale stay attended, and `mosquitto` stays
blacklisted — this is the widening that would otherwise newly expose it.

**Reproduce.** The session stages the file into the operator's home; the operator parses and
installs it, because `sudo install` into `/etc/apt` is not in the allowlist and a
non-interactive `ssh` has no terminal to type a password into.

```bash
ssh rp5 'cat > ~/52home-monitoring'
apt-config --config-file ~/52home-monitoring dump | grep Origins-Pattern
sudo install -o root -g root -m 644 ~/52home-monitoring /etc/apt/apt.conf.d/52home-monitoring
```

⚠️ Parse the staged file before installing it: a file in `/etc/apt/apt.conf.d/` that does not
parse breaks every `apt` invocation on the host.
⚠️ That parse **layers** the staged file on the installed one, so `Package-Blacklist` appears
twice in its output while `Origins-Pattern` does not — `#clear` empties that list first.
⚠️ Staging it beats handing the operator a heredoc, for the reason the ⚠️ above gives: an
indented `EOF` closes nothing, and this is the file that was left at 0 bytes by it.

**Verify.** `sudo unattended-upgrade --dry-run --debug` → `Allowed origins are:
origin=Debian,codename=trixie-security,label=Debian-Security,
origin=Debian,codename=trixie-updates,label=Debian` and `Initial blacklist: mosquitto`. A
third origin means `#clear` did not run.
**Undo.** Install the one-suite file over it; nothing else has to be undone.

## The bootloader EEPROM

**Decided in ADR 0013 D3, under #308, and applied on 2026-10-22 at 14:57.**

**State.** The EEPROM holds the `default` release of 2026-09-25, epoch **1790351949**, flashed by
hand after nine months behind. `rpi-eeprom-update` reads `BOOTLOADER: up to date` with `CURRENT`
equal to `LATEST`, and exits `0`. `/etc/default/rpi-eeprom-update` keeps
`FIRMWARE_RELEASE_STATUS="default"`: `latest` is the feature branch and this host has no want it
serves. `/boot/firmware` holds no `pieeprom*` and no `recovery*` — the tool cleans up after a
verified write. `rpi-eeprom-update.service` stays `enabled` and stays a **minimum-version floor
rather than a catch-up**, which ADR 0013 D3 rejects masking, so the next gap is
`platform-updates`' to report and the operator's to close.

⚠️ **`-a` flashes this board during the command; it stages nothing.** The `recovery.bin` route
is the Pi 4 / CM4 one. Here the script probes for `flashrom`, finds the SPI EEPROM on
`/dev/spidev10.0`, writes `/boot/firmware/pieeprom.upd` and flashes it in place, then verifies by
reading the chip back — so there is no checkpoint, `-r` cancels nothing, and the minute carrying
`*** Do not disconnect the power ***` is over when the command returns. The reboot is still
required: `CURRENT` comes from `/proc/device-tree/chosen/bootloader/build-timestamp`, the
**running** bootloader, so it does not move until one.

⚠️ `rpi-eeprom-update` **exits 1** both when an update is available and when it fails; only the
`CURRENT`/`LATEST` pair on stdout tells them apart. → #333.

**Reproduce**, when `platform-updates` reports the firmware reason again. The operator's at the
board: `rpi-eeprom-update -a` and `reboot` are outside the allowlist, and a bootloader that does
not come back is not reachable over SSH at all.

```bash
rpi-eeprom-update
cat /etc/default/rpi-eeprom-update
ls -l /boot/firmware/ | grep -iE "pieeprom|recovery"
df -h /boot/firmware
sudo -u briefing cat /var/lib/briefing-agent/sleep-schedule.json
sudo rpi-eeprom-update -a
sudo reboot
```

Nothing staged, `"sleep": null` and room on `/boot/firmware` are what the reads establish — a
`halt` from `pi-sleep` part-way through the write is the one interruption it cannot survive
(ADR 0008 D4). `sudo -u briefing cat` is not in the allowlist, so it prompts: fine at the board,
and it fails over SSH. → ADR 0018 D3.

**Verify.** `rpi-eeprom-update` reads `CURRENT` at the release above, then the set in
`.claude/skills/upgrading-the-pi/SKILL.md`, *Verify*. If `CURRENT` has not moved, record what the
tool says about why and **stop** — never repeat it.

**Undo.** None from the host: the old image is not kept, and
`/var/lib/raspberrypi/bootloader/backup` holds the bootloader *config*. The documented route is a
rescue image written with Raspberry Pi Imager to the SD card this host also boots from, and it
has **never been exercised here** — documented, not tested.

→ `docs/pi-history/bootloader-eeprom.md` for the record.

## ModemManager, cups-browsed and bluetooth

**Decided in ADR 0012 D4, group one, and applied on 2026-10-09 under #283.**

**State.** Not installed: `modemmanager`, `cups-browsed`, `bluez` and
`pulseaudio-module-bluetooth`, and the seven `libmbim`/`libqmi`/`libqrtr` libraries
`ModemManager` left behind. `/etc/bluetooth`, `/var/lib/bluetooth`, `/etc/ModemManager` and
`/etc/cups/cups-browsed.conf` are gone. `bluez-firmware` stays; it is files only. `cups` and
`avahi-daemon` stay `enabled active`, and **`avahi-daemon` is load-bearing**:
`rasperypi5.local` is mDNS.

**Reproduce.** The operator's. Stop before removing, then purge by name:

```bash
sudo systemctl disable --now ModemManager.service cups-browsed.service bluetooth.service
sudo apt purge modemmanager cups-browsed bluez pulseaudio-module-bluetooth
sudo apt-get -s autoremove
sudo apt purge libmbim-glib4 libmbim-proxy libmbim-utils libqmi-glib5 \
    libqmi-proxy libqmi-utils libqrtr-glib0
```

⚠️ Read `apt-get -s remove --purge` first: it must name the four and not `cups` or
`avahi-daemon`. Read `-s autoremove` and purge by name: it also offers `libwlroots-0.18`, which
stays, for the reason *Cockpit* gives.

**Verify.** `systemctl is-active` reads `not-found` for the three and `active` for `cups` and
`avahi-daemon`; `ss -tulnH` gains and loses no row; the preflight is **7/7**.

**Undo.** `sudo apt install modemmanager cups-browsed bluez pulseaudio-module-bluetooth`.

→ `docs/pi-history/modemmanager-cups-browsed-bluetooth.md` for the record.

## nfs-common and rpcbind

**Decided in ADR 0012 D3, amended, and applied on 2026-10-09 under #282.** `rpcbind` was on
`0.0.0.0:111` because the NFS client was installed, on a host that mounts and serves no NFS.

**State.** Not installed: `nfs-common`, `rpcbind`, `libnfsidmap1`, and the desktop
metapackages that depended on `nfs-common` — `rpd-common`, `rpd-x-core`, `rpd-wayland-core` —
with `pcmanfm`. Nothing listens on `111`. The desktop programs themselves (`labwc`, `lightdm`,
`lxpanel-pi`, …) are still installed, and 67 of their packages sit in `apt-get -s autoremove`,
left on purpose (*The boot target*).

**Reproduce.** The operator's:

```bash
sudo systemctl disable --now rpcbind.socket rpcbind.service nfs-blkmap.service
sudo apt purge nfs-common rpd-common rpd-x-core rpd-wayland-core pcmanfm
sudo apt purge rpcbind libnfsidmap1
```

⚠️ `rpd-common` lists `nfs-common` in `Depends:`, so purging the NFS client takes the desktop
metapackages with it and leaves `rpcbind` merely orphaned. Read `apt-get -s remove --purge
nfs-common` first. `network-manager` and `wpasupplicant`, the only link, are `apt-mark manual`
and must not be in that list.

⚠️ Purge `rpcbind` by name, never through a blanket `autoremove`: that takes the desktop too.

**Verify.** `ss -tulnH` has lost exactly the `111` rows and gained none, `dpkg -l` knows neither
`rpcbind` nor `libnfsidmap1`, and the preflight is **7/7**.

**Undo.** `sudo apt install nfs-common rpd-wayland-core rpd-x-core`.

→ `docs/pi-history/nfs-common-and-rpcbind.md` for the record.

## The boot target

**Decided in ADR 0012 D4 group two, amended, and applied on 2026-10-09 under #285**, on the
operator's answer: nobody uses a screen on this Pi.

**State.** `/etc/systemd/system/default.target` → `/usr/lib/systemd/system/multi-user.target`.
The desktop is installed and never started; `lightdm.service` is `inactive` after a boot. The 67
desktop packages `apt-get -s autoremove` offers are **left installed**, on the operator's
decision: removing them is a large `apt` change to make on its own, package by package.

⚠️ The desktop was never on the critical path, so this does not shorten a wake: both targets
wait on `NetworkManager-wait-online.service`, the Wi-Fi association (*The link this host is
on*). Measured at 14.4 s of userspace afterwards against 15.5 s before; a boot well under that
would reopen the before/after measurement #285 asked for.

⚠️ `tty1` still logs `michi` in automatically
(`/etc/systemd/system/getty@tty1.service.d/autologin.conf`, `agetty --autologin michi`), so
anybody at the keyboard has a shell, though `sudo` still asks for the password. It is also the
fallback console *The host firewall* relies on. A physical-access question nobody has asked yet.

**Reproduce.** The operator's:

```bash
sudo systemctl set-default multi-user.target
```

It changes the next boot and stops nothing.

**Verify**, after the next boot: `systemctl get-default` reads `multi-user.target` and
`systemctl is-active lightdm.service` reads `inactive`.

**Undo.** `sudo systemctl set-default graphical.target`.

→ `docs/pi-history/boot-target.md` for the record.

## The host firewall

**Decided in ADR 0012 D9 and applied on 2026-10-10 under #287.** The Pi drops every inbound
connection it was not told to accept, so the next package that opens a port on every
interface is blocked rather than invisible.

**State.** `nftables.service` is `enabled` and `active`, and loads one table of its own,
`inet home_filter`, beside the `ip`/`ip6` `filter`, `nat` and `mangle` tables that tailscaled
writes through `iptables-nft`. The table accepts loopback, replies to connections the Pi
opened, everything on `tailscale0`, ICMP, `22/tcp`, `5353/udp` (mDNS, **load-bearing**: the
preflight resolves `rasperypi5.local` through it), `41641/udp` (tailscaled's direct path) and
DHCP replies, and drops the rest. It is in place at about 4 s of boot, before
`NetworkManager`, and tailscaled adds its chains after it.

`/etc/nftables.conf`, indented with two spaces instead of tabs, which `nft` ignores
(`md5 78e7684cab9a476dd4ccc21712c87de2`):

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

The empty `table` line makes the `delete` safe when the table does not exist yet, so a reload
replaces the table rather than stacking a second one. No `forward` or `output` chain: D9 is
about inbound only.

`/etc/systemd/system/nftables.service.d/10-home-monitoring.conf`
(`md5 7a8d0a872b588c651009ca23a1a3b726`):

```
[Service]
ExecStop=
ExecStop=/usr/sbin/nft delete table inet home_filter
```

⚠️ **Debian's stock file and stock unit would each delete tailscaled's chains**: the stock
`/etc/nftables.conf` opens with `flush ruleset`, and the stock `ExecStop=` is
`nft flush ruleset`. Hence a table of its own, and the empty `ExecStop=` that clears the stock
command before setting the new one. If an `nftables` upgrade asks about `/etc/nftables.conf`,
answer **N**.

**The expected listening set**, as read on 2026-10-10 after the reboot onto 6.18.50.
⚠️ Compare `ss -tulnH` with it at every promotion: a row nobody can account for is the
finding, as `rpcbind` and Cockpit both were. → ADR 0012 D10.

| Socket | What it is | Reachable from |
|---|---|---|
| `0.0.0.0:22`, `[::]:22` | `sshd` | the LAN and the tailnet |
| `0.0.0.0:5353/udp`, `*:5353/udp`, and two ephemeral UDP ports that move every boot | `avahi-daemon`, uid `101` | the LAN |
| `127.0.0.1:1883`, `[::1]:1883` | `mosquitto` | loopback only |
| `127.0.0.1:8080` | `platform-ui` | loopback only |
| `127.0.0.1:631`, `[::1]:631` | `cups` | loopback only |
| `100.69.36.62:443`, `[fd7a:…]:443` | `tailscale serve` → 8080 | the tailnet only |
| `0.0.0.0:41641/udp`, `*:41641/udp` | `tailscaled` | the LAN and the WAN |
| `[fe80::…]:546/udp` | `NetworkManager`, DHCPv6 | link-local |

**Reproduce.** ⚠️ **The operator's**: `sudo nft` is not in the allowlist. Only after
*Security updates* is finished (D9 condition 1), and **near the board**: the fallback is the
physical console, where `tty1` logs `michi` in by itself (*The boot target*). An agent may
check the ruleset without `sudo`, in a throwaway namespace that touches nothing on the host:

```bash
ssh rp5 'unshare -rn sh -c "r=\$(cat); printf %s\\\\n \"\$r\" | /usr/sbin/nft -f - && printf %s\\\\n \"\$r\" | /usr/sbin/nft -f - && /usr/sbin/nft list ruleset"' < nftables.conf
```

Loaded twice and one table listed is the pass. Then, in the operator's terminal: write both
files, then

```bash
sudo systemctl daemon-reload
sudo nft -c -f /etc/nftables.conf && echo CHECK-OK
sudo systemd-run --unit=nft-revert --on-active=10min /usr/sbin/nft delete table inet home_filter
sudo nft -f /etc/nftables.conf && echo LOADED
```

Keep that terminal open and check from a **second** session (**Verify**). Then keep it:

```bash
sudo systemctl stop nft-revert.timer
sudo systemctl enable --now nftables.service
```

and reboot, attended, so the boot order is proved while someone is near the board.

⚠️ Arm the revert timer before loading: it deletes the table ten minutes later unless
stopped, which covers a lockout that also loses the first terminal.

⚠️ Short lines that cannot wrap. A pasted heredoc once arrived indented, so neither `EOF`
was seen; read each file back with `cat -A` before `daemon-reload`.

**Verify**, from the laptop:

- `ssh rp5 true`, and the preflight **7/7** (its check 1 goes through mDNS);
- `nc -G3 -vz <LAN address> 22` succeeds and `nc -G3 -vz <LAN address> 111` **times out** —
  a drop answers nothing, where a closed port refuses. On macOS `nc -w` does not bound the
  connect, so use `-G3`;
- the UI answers `200` over the tailnet, and `tailscale ping rasperypi5` goes direct via
  `:41641`, not through a DERP relay;
- on the Pi, `sudo nft list ruleset | grep -E "^table"` lists `inet home_filter` and all six
  `iptables-nft` tables.

**Undo.** `sudo systemctl disable --now nftables.service`, which with the drop-in removes only
this table.

→ `docs/pi-history/host-firewall.md` for the record.
