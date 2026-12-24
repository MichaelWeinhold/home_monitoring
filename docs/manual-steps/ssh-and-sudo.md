# SSH and sudo on the Pi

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

## 1. The sudoers allowlist

**Core's file is `deploy/sudoers/020_home-monitoring-deploy`**, and it names no add-on.
Each add-on with a unit adds its own, `addons/<name>/deploy/sudoers/030_addon-<name>`:
today the briefing's, for the agent's user, unit and verbs (ADR 0040, D3 and D12). Each is
tracked here and installed byte for byte. They and `deploy/systemd/install.sh` change
**together** or the deploy breaks. sudoers matches the exact argument vector, so argument
order in the script is load-bearing, every unit has to be spelled in full —
`briefing-agent.service`, never `briefing-agent` — and the checkout path has to be the real one.

`tests/test_install_allowlist.py` holds the script to the files argument for argument, and
each file to the `sha256` recorded below. It cannot see the Pi, so that hash is the whole of
what ties this repository to the host. → `deploy/sudoers/README.md`, *What the test holds*,
and why each entry is there and which properties are deliberate: read it before changing a file.

CI runs `visudo -c -f` on each file as the `checks / sudoers` job. A file in
`/etc/sudoers.d` that does not parse takes `sudo` down with it, on a host whose recovery
path is a physical console.

⚠️ An entry needs a tracked non-interactive caller, the Pi skill's **Change** set, or an
ADR's open measurement, and **an attended command is not a reason**: a password prompt at
the board is correct. → ADR 0018 D1.

`pi-sleep.service` takes `reenable` and `restart` alone, the two `install.sh` uses, and a
restart inside an open window halts the board (ADR 0008 D9). To see what the enactor would
decide, run `sudo .venv/bin/pi-sleep --config config.toml check-config` at the keyboard,
which halts nothing; without `sudo` it cannot read the schedule (ADR 0008 D10).
`platform-updates.service` is not startable through the allowlist, because nothing
non-interactive starts it (ADR 0018 D2), and its by-hand run needs no `sudo` at all:

```bash
cd /srv/home_monitoring
HOME_PLATFORM_PROFILE=production .venv/bin/platform-updates check-config
```

It prints what a run would read and publishes nothing. A real run needs the broker
credential from `/etc/credstore`, so it is the unit's: `sudo systemctl start
platform-updates.service` with password sudo, and it publishes exactly as the timer's run
does, so the notifier relays anything due to Telegram.

⚠️ Installing a unit file as root is root-equivalent, so the allowlist is not a confinement:
an agent holding the SSH key is `michi`, and reaches root through a sequence of deploy verbs
rather than one command. What it buys is a passwordless surface that is enumerable, and a
second account kept off it. → ADR 0004 D10.

⚠️ `Defaults:michi timestamp_type=tty` is in effect, so a typed password satisfies `sudo -n`
in its own terminal alone until it expires. `install.sh` run over a non-interactive `ssh`
proves every entry it called. Run from a terminal that typed the password, it proves
nothing about an entry unless `sudo -k` ran first. → ADR 0018 D7.

**State.** `/etc/sudoers.d/020_home-monitoring-deploy`, `sha256 65ec73da`, and
`/etc/sudoers.d/030_addon-briefing`, `sha256 eb7bcc6d`, hold the tracked files byte for
byte, each `-r--r----- root root`: installed on 2026-12-24 under #822, in place of
`020_briefing-deploy`, and `030_addon-briefing` again under #823 for `BRIEFING_POLKIT`. `sudo -n -l` lists `groupadd`, nine `useradd`, nine `usermod`,
`install -d -o journal-archive` and `chown -R journal-archive` on the journal archive, the
broker's three `install -C -v` lines, its drop-in directory, `reload` and `restart`, and no
`install -d -o root`, `pi-sleep.timer`, `tee` or `.env`. A non-interactive
`ssh rp5 sudo -n true` is refused, and `sudo -n -u` runs `true` as `platform-ui` and as
`briefing`.

- [ ] **Re-install `020_home-monitoring-deploy`, `sha256 721da9f9`, before the promotion
      that carries #827**, which adds `platform-readings`, by **Reproduce**. Record it above.

⚠️ `production`'s `install.sh` from before #822 stages into `~/.cache/briefing-agent-deploy`,
which these files do not grant: **deploy nothing older than the promotion that carries #822**.

**Reproduce.** The operator's: it is outside the allowlist and takes a password. Re-install
**before** the promotion whose `install.sh` needs a changed entry, because a deploy against
the older file stops at the first command it lacks. On the laptop, from a named revision:

```bash
git show origin/main:deploy/sudoers/020_home-monitoring-deploy > 020_home-monitoring-deploy
git show origin/main:addons/briefing/deploy/sudoers/030_addon-briefing > 030_addon-briefing
for file in 020_home-monitoring-deploy 030_addon-briefing; do
    shasum -a 256 $file
    scp $file "$HOME_MONITORING_PI_HOST":~/$file
done
```

Then on the Pi, core's file first:

```bash
sudo visudo -c -f ~/020_home-monitoring-deploy
sudo install -o root -g root -m 440 ~/020_home-monitoring-deploy /etc/sudoers.d/020_home-monitoring-deploy
sudo visudo -c -f ~/030_addon-briefing
sudo install -o root -g root -m 440 ~/030_addon-briefing /etc/sudoers.d/030_addon-briefing
sudo visudo -c
sudo -k
sudo -n -l
```

⚠️ Name a revision, and never reuse a draft already in `$HOME`: on 2026-10-06 a stale one
parsed, was installed twice, and lacked three entries. Compare the `sha256` at both ends
before installing and `rm ~/020_home-monitoring-deploy ~/030_addon-briefing` after. →
#165.

⚠️ Validate before installing. A file in `/etc/sudoers.d` that does not parse takes `sudo`
down with it. Draft under `$HOME`, never in `/tmp`.

⚠️ A new unit's lines reach `main` while the Pi is on `production`, which is why the `git show`
above is the laptop's: the Pi's checkout being behind does not block the install, and the
install has to come first.

**Verify.** `sudo -n -l` resolves the file command for command, and answers with no live
timestamp — the `sudo -k` above guards a later `sudo -n <command>`, not this listing. It prints
each `NOPASSWD:` set as **one line**, so `grep -c` returns 1 and reads as a missing entry:
count occurrences, and `grep -o platform-sentinel.service | wc -l` is 8, one `install` plus six
verbs. ⚠️ `sudo -n -l <command>` answers yes when **any** rule permits it, the password rule
`michi` holds through `sudo` included, so it never proves an entry passwordless: over a
non-interactive `ssh`, `sudo -n true` refused, then the command itself under `sudo -n` does.
→ #626.
`pi-sleep.service` takes `reenable` and `restart` and no other verb, no `systemctl` verb
names `platform-updates.service` or `journal-snapshot.service`, and there is no
`halt`, `poweroff`, `reboot` or `shutdown`. `visudo -c -f` checks syntax only, never
staleness. After a change to a polkit rule, core's or an add-on's, ask the matrix ADR 0010
D4 measured, for `platform-ui.service`'s own process:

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

The rule's second grant is `pi-wifi`'s, and NetworkManager answers it for its caller:

```bash
cd / && sudo -u pi-wifi nmcli general permissions | grep network-control
cd / && sudo -u platform-ui nmcli general permissions | grep network-control
```

`yes` for `pi-wifi` and `auth` for `platform-ui` is the pass. → ADR 0038 D1.

**Undo.** `sudo rm /etc/sudoers.d/030_addon-briefing
/etc/sudoers.d/020_home-monitoring-deploy`. `install.sh` then stops at its first `sudo
-n`.

## 2. Removing blanket passwordless root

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
`(<user>) NOPASSWD: /usr/bin/true, /usr/bin/test` per unit user, no `(ALL) NOPASSWD: ALL`.
The preflight is **8/8**: its gate, `sudo -n -u <user> true`, is in the allowlist.

**Undo.** `sudo visudo -f /etc/sudoers.d/010_pi-nopasswd`, with the password.

## 3. `PasswordAuthentication no`, and `PermitRootLogin no`

Decided `no` on 2026-10-01 under #59: root's password is locked, its `authorized_keys` is empty,
and there is one human account.

**State.** `/etc/ssh/sshd_config.d/10-hardening.conf` is `deploy/ssh/10-hardening.conf` byte
for byte, `root:root 644`, `sha256 707ade3a`: `PasswordAuthentication`,
`KbdInteractiveAuthentication` and `PermitRootLogin`, each `no`. The preflight's check 8
fails when it differs from its tracked file in the checkout.
`KbdInteractiveAuthentication no` is already effective and is written anyway: with `UsePAM yes`
it is the second route a password takes into `sshd`.

**Reproduce.** The operator's: none of these commands is in the allowlist, nor should be.
Copy the file to `~/10-hardening.conf` from a named revision and compare the `sha256` at both
ends, as *1. The sudoers allowlist* does, then:

```bash
sudo install -o root -g root -m 644 ~/10-hardening.conf /etc/ssh/sshd_config.d/10-hardening.conf
sudo sshd -t
sudo systemctl reload ssh
rm ~/10-hardening.conf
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

`Permission denied (publickey).`, exit 255. Then the preflight, whose check 8 compares the
installed file with the checkout.

**Undo.** `sudo rm /etc/ssh/sshd_config.d/10-hardening.conf && sudo systemctl reload ssh`.

## What stops being passwordless, and is accepted rather than fixed

- `sudo ss -tlnp` asks for a password. Plain `ss -tln` lists the ports and omits the process
  names. No allowlist entry for it.
- Every other console step in `docs/manual-steps/` needs the password. None is **denied**: `michi` is in
  `%sudo`, so `(ALL:ALL) ALL` survives behind it, and only the deploy path is passwordless.
- **A new core unit needs new lines in `CORE_UNIT` and `CORE_CTL`**, and an add-on's unit
  lines in its own drop-in, or the deploy path cannot install or start it.

## The other five files in `/etc/sudoers.d`

Five vendor files, none of them this platform's, recorded under #412 and not adopted
(ADR 0018 D6). Each is a conffile of a package the **attended** upgrade moves, so one can
arrive as a conffile prompt. → `.claude/skills/upgrading-the-pi/SKILL.md`.

⚠️ **`secure_path`** decides the binaries the allowlist spells, `/usr/bin/install` and
`/usr/bin/systemctl`, so a changed `secure_path` breaks every entry at once.

⚠️ **`timestamp_type=global`** stays in `010_global-tty`, and `020_home-monitoring-deploy`
overrides it for `michi` with `timestamp_type=tty`. → section 1, ADR 0018 D7.
