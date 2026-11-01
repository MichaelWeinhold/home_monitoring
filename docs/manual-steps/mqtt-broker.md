# MQTT broker

The bus every service talks over. Decided in `docs/adr/0002-service-bus.md`, built in #23;
one account per unit, confined by an ACL, in `docs/adr/0032-one-broker-account-per-service.md`.

**State.** mosquitto `2.0.21-1` from `trixie/main`, `mosquitto.conf` the Debian default and
unedited (`dpkg -V mosquitto` is silent). It **enforces credentials** and is **bound to
loopback**: `127.0.0.1:1883` and `[::1]:1883`, no `listener` line. Nothing but this platform
publishes to it. The sensor nodes are ESP32 / ESPHome / Zigbee class (#183), cannot join the
tailnet, and reach the broker only once the LAN listener below is opened.

Switched to one account per unit, confined by the ACL, on 2026-10-31 under #626, in ADR 0032
D6's order; the `platform` account is retired.

**Verify**, for each unit. `check-broker` asks the broker, not `/etc`, with that unit's own
credential. `U` is its credential owner, `N` its unit user:

```bash
U=ui
N=platform-ui
sudo systemd-run --pipe --wait -q -p User=$N \
  -p WorkingDirectory=/srv/home_monitoring \
  -E HOME_PLATFORM_PROFILE=production \
  -p LoadCredential=mqtt-password:$U.mqtt-password \
  /srv/home_monitoring/.venv/bin/python -m home_platform.bus \
  --unit $N.service --confined check-broker
```

`N` is `platform-$U` for each of `ui`, `notifier`, `sentinel`, `metrics` and `updates`.
The pass is `as <account> accepted`, `anonymous refused`, a `confined` line, exit `0`.
**Only the anonymous refusal proves enforcement**: a broker with `allow_anonymous true`
accepts a credential and ignores it. Exit `1` is that unit locked out. **`--confined` proves
the ACL is loaded**: it counts the retained statuses `home/system/+/status` sends it.
`platform-ui` holds the read grant and must get some, every other account none; exit `3` is
either one wrong. A refusal is silent everywhere else on 2.0.21 — a denied subscribe is
acknowledged as granted, a denied publish dropped and acknowledged. Run `platform-ui` first:
a broker holding no statuses would make every other run pass.

→ `docs/pi-history/mqtt-broker.md` for the record.

## One account per platform unit

**State.** Each broker unit authenticates as its `bus` name from `home_platform.registry`:
`platform-ui`, `notifier`, `sentinel`, `metrics`, `updates`. The username is read from the
registry, not a credential. The password is `<owner>.mqtt-password` in `/etc/credstore` —
`ui`, `notifier`, `sentinel`, `metrics`, `updates` — 48 hex characters each, generated on
the Pi. Nothing reconciles a credstore entry with its `passwd` hash: change both in the same
sitting, or that unit is locked out. `check-config` names the store and reads none of it.

**Reproduce**, an account at a time, short lines only:

```bash
sudo -v
U=ui
A=platform-ui
openssl rand -hex 24 | sudo tee /etc/credstore/$U.mqtt-password >/dev/null
sudo chmod 600 /etc/credstore/$U.mqtt-password
PW=$(sudo cat /etc/credstore/$U.mqtt-password)
echo ${#PW}
sudo mosquitto_passwd -b /etc/mosquitto/passwd $A "$PW"
unset PW
```

`A` is `U`'s bus name — `platform-ui` for `ui`, the same for the rest. Then `sudo systemctl
reload mosquitto.service`, which rereads `passwd` without dropping a client.

⚠️ Read the printed length before `mosquitto_passwd`: `48`. `-b` takes an empty password
silently and writes a valid-looking entry that refuses every client.

⚠️ Never `-c`: it truncates the file, and every other account with it.

⚠️ A rollback past #624 needs a `platform` account in `passwd` and the credstore first: the
release before it authenticates every unit as `platform`, and it was retired under #626.

**Verify.** `sudo cut -d: -f1 /etc/mosquitto/passwd` lists the five names and nothing else,
then `check-broker` for each unit, as above.

## Authentication

The operator's, with a password. Authentication and the ACL are on and the listener is not,
which is the order ADR 0002 D8 requires: it forbids a broker that listens before it
authenticates and confines. → ADR 0002, D8.

**State.** `/etc/mosquitto/passwd` holds the five accounts, `root:mosquitto 0640`.
`/etc/mosquitto/conf.d/auth.conf` holds exactly:

```
allow_anonymous false
password_file /etc/mosquitto/passwd
acl_file /etc/mosquitto/acl
```

**Reproduce**, on a new card, after *One account per platform unit* and a first `install.sh`,
which writes `/etc/mosquitto/acl`:

```bash
sudo chown root:mosquitto /etc/mosquitto/passwd
sudo chmod 640 /etc/mosquitto/passwd
sudo sh -c 'printf "allow_anonymous false\n" > /etc/mosquitto/conf.d/auth.conf'
sudo sh -c 'printf "password_file /etc/mosquitto/passwd\n" >> /etc/mosquitto/conf.d/auth.conf'
sudo sh -c 'printf "acl_file /etc/mosquitto/acl\n" >> /etc/mosquitto/conf.d/auth.conf'
sudo cat /etc/mosquitto/conf.d/auth.conf
sudo systemctl restart mosquitto
```

⚠️ Short lines only, never a heredoc or a long one-liner: a wrapped paste once fed `-b` an
empty string, and a heredoc once left a 0-byte `auth.conf`. Read the `cat` before the
restart.

⚠️ `mosquitto_passwd` warns `group is not root`. **Never answer it with `chown root:root`**:
that takes the read away from the broker. → *The password file's ownership* below.

**Verify.** `check-broker --confined` for each unit, as above, then `systemctl show -p
NRestarts` on the platform units: `is-active` is not health.

**Undo.** `sudo rm /etc/mosquitto/conf.d/auth.conf && sudo systemctl restart mosquitto`.

## The ACL

**State.** `/etc/mosquitto/acl` is `deploy/mosquitto/acl`, `root:mosquitto 0640`, installed by
`install.sh` alone: an explicit `user` block per account, no `pattern`, since a pattern grants
every account. With `acl_file` set, an account with no line is denied, loopback included.
`tests/test_broker_acl.py` holds the file to the registry, and `home_platform.bus.acl.render`
writes a new unit's block. → ADR 0032, D3 and D4.

**Reproduce.** `install.sh` installs it with `install -C -v`, which copies only when content,
owner or mode differ, and reloads `mosquitto.service` only then: `SIGHUP` rereads the ACL
without dropping a client, measured on 2.0.21 under #626. `acl_file` is in *Authentication*.

**Verify.** `check-broker --confined` for each unit, `platform-ui` first.

**Undo.** Remove the `acl_file` line from `auth.conf` and restart: every account is accepted
again, and none is confined.

## The unit's confinement

**State.** `/etc/systemd/system/mosquitto.service.d/hardening.conf` is
`deploy/mosquitto/hardening.conf`, `root:root 0644`, installed by `install.sh` alone. Debian's
unit is never edited, so the drop-in survives an `apt upgrade`. The broker starts as
`mosquitto` rather than root and dropping later; Debian's root `ExecStartPre=` lines are reset,
and systemd creates `/var/lib/mosquitto` (`0700`), `/var/log/mosquitto` and `/run/mosquitto`
(`0750`), all `mosquitto:mosquitto`. `/etc/mosquitto` is read-only to it, and it reaches
`localhost` only. `systemd-analyze security mosquitto.service` reads **0.9 SAFE**, from 9.6
UNSAFE without it. Applied on 2026-11-01 under #629.

**Reproduce.** `install.sh` installs it with `install -C -v` and, only when that copies,
restarts `mosquitto.service` after `daemon-reload` and before the platform units, which drops
every client for about a second. The allowlist grants `restart` for this and no `stop`.

**Verify.** `systemd-analyze security mosquitto.service | tail -1`, then `ps -o user= -C
mosquitto` reads `mosquitto`, `ss -tln | grep 1883` shows loopback only, and
`check-broker --confined` passes for each unit, as above.

**Undo.**

```bash
sudo rm /etc/systemd/system/mosquitto.service.d/hardening.conf
sudo systemctl daemon-reload
sudo systemctl restart mosquitto.service
```

Debian's unit then recreates its directories as root. The next `install.sh` puts the drop-in
back unless `deploy/mosquitto/hardening.conf` is gone from `production`.

## The log

**State.** `/etc/mosquitto/conf.d/log.conf` is `deploy/mosquitto/log.conf`, `root:root 0644`,
installed by `install.sh` alone. `log_dest none` drops Debian's `file` destination, read before
`conf.d`; `log_dest syslog` keeps mosquitto's priorities, so `journalctl -u mosquitto` and the
archive hold connects and refused logins at `notice`, unstamped since the journal stamps them.
An ACL denial logs at `debug` only, which stays off. `/var/log/mosquitto` stays for the undo.

**Reproduce.** `install.sh`, as for the drop-in above: `install -C -v`, a restart only on a copy.

**Verify.** `check-broker` for one unit, then `journalctl -u mosquitto -o verbose -n 8`: `New
client connected … u'<account>'`, `not authorised`, each `PRIORITY=5`, `SYSLOG_IDENTIFIER=mosquitto`.

**Undo.** `sudo rm /etc/mosquitto/conf.d/log.conf && sudo systemctl restart mosquitto.service`.

## The password file's ownership

**State.** `root:mosquitto 0640` is correct while the Pi runs 2.0.x, settled under #213 from
the source rather than the warning's wording. The broker drops to `mosquitto` before it loads
`password_file`, so it needs the group read; owner `root` keeps it from rewriting its own
credentials. Every refusal upstream is still `#if 0`, a warning only, through 2.1.2.
`root:root` is the known broken answer (eclipse-mosquitto/mosquitto#2925).

The rule a future mosquitto will enforce — owner **and** group equal to the broker's user, no
world bits — cannot be met by this arrangement. The `unattended-upgrades` policy blacklists
`mosquitto` ([*Security updates*](security-updates.md)), so a new one arrives only through an attended upgrade.

- [ ] **Before every `apt upgrade` that moves `mosquitto`**, read `apt-cache policy
      mosquitto`. If the candidate is not `2.0.x`, read its `ChangeLog.txt` for *refuse*. If the
      refusal is enforced, do the migration below in the same sitting as the upgrade, never
      after: `allow_anonymous false` means a broker that cannot load the file locks out every
      client, loopback included.
- [ ] **After every one**, run `check-broker --confined` for each unit. `as <account>
      accepted` and exit `0` is the only proof the files loaded; `Restart=on-failure` makes a
      moment's `is-active` meaningless.

**The migration**, owed only then — before it, it gives up the root ownership and gains nothing:

```bash
sudo install -d -o mosquitto -g mosquitto -m 0700 /etc/mosquitto/auth
sudo install -o mosquitto -g mosquitto -m 0600 /etc/mosquitto/passwd /etc/mosquitto/auth/passwd
sudo -u mosquitto mosquitto_passwd -b /etc/mosquitto/auth/passwd <user> "<password>"
```

Then `password_file /etc/mosquitto/auth/passwd` in `auth.conf`, a restart and `check-broker`.
⚠️ Copy the file, never symlink it: 2.1 opens it with `O_NOFOLLOW`. 2.1 also deprecates
`password_file` for a plugin, so read whether the option still exists. `/etc/mosquitto/acl`
takes the same ownership, and `install.sh`'s `-o root -g mosquitto` and the allowlist line
change with it.

## Opening the listener to the LAN

Not done, and **wanted**: the sensor nodes publish from elsewhere on the LAN (#57). Nothing to
publish to yet: issue 187. ⚠️ **The listener makes `home/notify/+/telegram` reachable from the
LAN**, so every step here goes on before it, in one sitting. The platform's accounts, the ACL
and long passwords are already in place. → ADR 0032, *Consequences*.

- [ ] Create a broker user per sensor node, **without `-c`**, which truncates the file and
      every platform account with it:
      `sudo mosquitto_passwd -b /etc/mosquitto/passwd sensor-<name> "<password>"`
- [ ] Add the node's block to `deploy/mosquitto/acl` and promote it: one `topic write` line
      per topic its node publishes, never a subtree and never a `pattern`. The five reading
      topics are the ones `contracts.py` defines: `home/<room>/<device>/temperature`,
      `home/<room>/<device>/humidity`, `home/<room>/<device>/power`,
      `home/<room>/<device>/energy` and `home/<room>/<device>/contact`. For example:
      ```
      user sensor-kitchen
      topic write home/kitchen/dht22/temperature
      topic write home/kitchen/dht22/humidity
      ```
      The platform account that consumes readings gains `topic read` on exactly those
      topics, through the registry. ⚠️ A sensor account that gains a `read` line could
      subscribe to `home/notify/+/telegram`, so an actuated node is a decision, not a line.
      → ADR 0014, D1 and D5; ADR 0032, D4. `tests/test_broker_acl.py` has to learn the
      sensor blocks in the same change.
- [ ] Widen `IPAddressAllow=localhost` in `deploy/mosquitto/hardening.conf` to the LAN's
      subnet and promote it. ⚠️ Without it the listener below binds, and systemd drops every
      packet from a sensor node in silence. → *The unit's confinement*.
- [ ] Write `/etc/mosquitto/conf.d/lan.conf`, last, holding the one line `listener 1883`.
      ⚠️ `listener 1883` with no address binds every interface, loopback included. Do not
      narrow it to the LAN address: the platform connects to `localhost`.
- [ ] Restart mosquitto and verify all three: `ss -tln | grep 1883` shows the LAN address,
      `check-broker --confined` passes for each unit as above, and a `mosquitto_pub` as the
      sensor account to `home/notify/sentinel/telegram` arrives in no Telegram chat. A
      refused publish is silent on the wire, so the chat is the evidence. The last needs
      `sudo apt install mosquitto-clients`, an Ask.
