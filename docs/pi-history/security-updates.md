# Security updates — the record

The record of each attended run of `.claude/skills/upgrading-the-pi/SKILL.md`, and of the
unattended policy's changes, written in the same change as the state it left in
`docs/MANUAL_STEPS.md`, *Security updates*. → kit ADR 0010, D2, ADR 0013 D4 as amended.

Opened under #348. Below is that section as it stood before #349 reshaped it, verbatim: the
#281 catch-up of 2026-10-10 and the widening's plan. New runs go after it.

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
      → `docs/pi-history/2026-10-10-update-policy.md`; ADR 0013 D1.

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

## The widening applied, 2026-10-12 — #306

This is the run of the plan above. The state it left is `docs/MANUAL_STEPS.md`,
*Security updates*, whose **State** now carries the 333-byte two-suite file; the boxes above
are the plan as it stood before, and are superseded by what follows.

Applied at 11:55 by the operator at the keyboard, with the session staging the file.

**Read first, 11:4x.** The policy file was still exactly what #281 wrote — 278 bytes,
`md5 79a22c91161d3375cc5a17517c9e1302` — so nothing had edited it in the two days since:

```
Unattended-Upgrade::Origins-Pattern "";
Unattended-Upgrade::Origins-Pattern:: "origin=Debian,codename=${distro_codename}-security,label=Debian-Security";
Unattended-Upgrade::Package-Blacklist "";
Unattended-Upgrade::Package-Blacklist:: "mosquitto";
Unattended-Upgrade::Automatic-Reboot "false";
```

One `Origins-Pattern` entry, so `#clear` was doing its job and Debian's
`50unattended-upgrades` was contributing nothing.

`apt list --upgradable | grep stable-updates` printed **nothing**: no package from
`trixie-updates` was pending, so the widening took nothing at the moment it was applied, and
the "take it attended in the same sitting" step was a no-op rather than a judgement call.
`apt-daily-upgrade.service` was `inactive/dead` with an empty `ExecMainStartTimestamp`, not
having run since that morning's boot.

**Staged, not pasted.** The session wrote `~/52home-monitoring` over SSH from the block in
`docs/MANUAL_STEPS.md` — 333 bytes, `md5 3b146597ee3caae1aad4919756b12b54`, byte-identical to
the copy on the laptop. This is the route the sudoers re-install had used an hour earlier,
chosen because a pasted heredoc is what left this same file 0 bytes on 2026-10-10.

The pre-install parse, with the staged file layered on the installed one:

```
Unattended-Upgrade::Origins-Pattern:: "origin=Debian,codename=${distro_codename}-security,label=Debian-Security";
Unattended-Upgrade::Origins-Pattern:: "origin=Debian,codename=${distro_codename}-updates,label=Debian";
Unattended-Upgrade::Package-Blacklist:: "mosquitto";
Unattended-Upgrade::Package-Blacklist:: "mosquitto";
```

The doubled blacklist is the layering, not the file; `Origins-Pattern` is not doubled because
`#clear` empties the list before the staged file adds its two.

**Installed at 11:55**, `sudo install -o root -g root -m 644`. Afterwards:

```
Unattended-Upgrade::Origins-Pattern "";
Unattended-Upgrade::Origins-Pattern:: "origin=Debian,codename=${distro_codename}-security,label=Debian-Security";
Unattended-Upgrade::Origins-Pattern:: "origin=Debian,codename=${distro_codename}-updates,label=Debian";
Unattended-Upgrade::Package-Blacklist "";
Unattended-Upgrade::Package-Blacklist:: "mosquitto";
Unattended-Upgrade::Automatic-Reboot "false";
```

```
Allowed origins are: origin=Debian,codename=trixie-security,label=Debian-Security, origin=Debian,codename=trixie-updates,label=Debian
Initial blacklist: mosquitto
Packages blacklist due to conffile prompts: []
```

Both suites resolved against the real host: `${distro_codename}` became `trixie` in each,
which is the half of ADR 0013 D6 that could be checked without waiting for 2028.

**Closing checks.** `check-broker` → `as platform accepted`, `anonymous refused —
MqttConnectError: [code:135] Not authorized`, `verdict it enforces credentials, and this
account is accepted`, exit 0. `scripts/pi_preflight.py` → checks 1–6 `ok` at `053ba97`.

The file survived the reboot that followed at 11:57 — same size and same md5 on the next
boot, which is the only thing that would have shown a write that never reached the card.

⚠️ **Check 7 of that preflight was not clean, and it was nothing to do with this.**
`briefing-agent.service` read `deactivating/stop-sigterm restarts=2`. The two restarts were
`{"error": "ConnectError", "event": "telegram did not answer, so the agent is not ready"}`
seconds after a boot, and the third attempt started cleanly on the same binary — reachability,
not a release fault. The stop that followed was the operator's through the dashboard, and the
UI's audit row is what named it rather than any inference:
`{"login": "MichaelWeinhold@github", "unit": "briefing-agent.service", "verb": "stop",
"result": "done", "status": 0, "state": "inactive", "event": "unit control"}`.

## The attended upgrade of 2026-10-26 — #490

Written down after the fact, under #490: the run left no record in the repository on the
day, and the readings below come from a session dossier that was scratch. Everything in it
that is still checkable on the host was re-checked on 2026-10-26 before it was written
here; what is not — the counts from before the packages moved — survives only in this
section. → kit ADR 0010, D2.

**Deliberate, and not triggered.** `platform-updates` said nothing was due before it
started — 63 pending, **0** security, attended 16 days ago — and said it again after,
with 18 pending, 0 security and attended 0 days ago. The operator typed every `apt`
command at the board.

- [x] Read first, at 09:1x on 2026-10-26, all five readings:

      | Reading | Value |
      |---|---|
      | `apt-cache policy mosquitto` | Installed and Candidate both `2.0.21-1`, so it does not move |
      | `apt-get -s upgrade` | `45 upgraded, 0 newly installed, 0 to remove, 18 not upgraded` |
      | `apt-get -s full-upgrade` | `63 upgraded, 4 newly installed, 1 to remove, 0 not upgraded`, on `Remv libcamera0.6 [0.6.0+rpt20251202-1] [libcamera-ipa:arm64 ]`; the four new are `libfarmhash0`, `libtensorflow-lite2.20.0`, `libcamera0.7` and `awb-nn` |
      | `apt list --upgradable` | **63** lines, **0** with a `stable-security` candidate; 62 from Debian and Raspberry Pi stable, 1 from `o=Tailscale` (`tailscale` 1.104.1 → 1.104.2) |
      | `rpi-eeprom-update` | `CURRENT == LATEST == 1790351949`, `RELEASE default` |

      Neither plan held a kernel, a `linux-image`, firmware, boot, initramfs or dkms
      package, and neither held `wpasupplicant`, `openssh`, `libc6`, `systemd`, `sudo`,
      `NetworkManager` or `mosquitto`. So this is the one shape of this routine where
      nothing the platform depends on was in the plan.

- [x] Take it, run by the operator at 09:16:

      ```bash
      sudo apt update
      sudo apt upgrade
      ```

      It did **exactly the `apt-get -s upgrade` plan** — 45 upgraded, 0 newly installed,
      0 removed, 18 held back — which is the agreement the two counts predict when the
      gap between the plans is a removal cluster and nothing else.
      `/var/log/apt/history.log`: `Start-Date 2026-10-26 09:16:17`, `End-Date 09:16:41`,
      `Commandline: apt upgrade`, `Requested-By: michi (1000)`. Twenty-four seconds.

      Versions after it, the ones a later step reads: `tailscale` 1.104.2, `rpi-eeprom`
      28.34-1, `firefox` 157.0.1-1+rpt1, `raspi-config` 20261026+2, `vlc`
      1:3.0.24-0+deb13u1+rpt2, `python3-picamera2` 0.3.38-1, `rpi-connect` 2.14.0,
      `wf-panel-pi` 1.42, the `rpd-*` set 1.35, `pipewire-libcamera` 1.4.2-1+rpt4.
      `libcamera0.6` is still installed and `libcamera0.7` never arrived.

- [x] **No conffile prompt came up, and that is a reading rather than an absence of
      memory.** `/var/log/dpkg.log` records no conffile decision for the run —
      re-checked at 14:25 CET on 2026-10-26, zero matching lines in a log that runs from
      2026-10-09 21:34 to 2026-10-26 09:16:41, so the run is inside the window the log
      covers. The one leftover under `/etc` is `ca-certificates.conf.dpkg-old`, mtime
      2025-10-01, which predates this routine.

- [x] The EEPROM was not touched, and nothing was flashed. The predicted risk — that
      `rpi-eeprom` 28.34-1 would ship a newer bootloader image and open a gap the
      minimum-version service would not report — did not materialise: after the upgrade
      `rpi-eeprom-update` still read `CURRENT == LATEST == 1790351949`. The package
      version moving is not the image moving. → `docs/pi-history/bootloader-eeprom.md`.

- [x] **No reboot, because none was owed.** No `/var/run/reboot-required` and no `.pkgs`
      beside it, and no kernel in either plan, so the running `6.18.50+rpt-rpi-2712` is
      still the kernel this upgrade left.

- [x] Verify, all clean:

      | Check | Value |
      |---|---|
      | `check-broker` | exit 0 — `as platform accepted`, `anonymous refused — MqttConnectError: [code:135] Not authorized` |
      | a password login from the laptop | `Permission denied (publickey)`, exit 255 |
      | `systemctl --failed` | empty |
      | the four platform units | `Result=success NRestarts=0 active/running`, and `journal-archive` `active/exited` — none restarted by the upgrade |
      | the UI on loopback | HTTP 200 |
      | `scripts/pi_preflight.py` | **7/7** at `080a958` |
      | `tailscaled` | 1.104.2, `active/running NRestarts=0`, tailnet direct to the laptop |

**The timer ran separately the same morning**, and is not part of the above:
08:52:33–35 `libheif1` and its two plugins 1.23.4 → 1.23.6, 08:52:37–38 `libbrotli1`
1.1.0-2+b7 → 1.1.0-2+deb13u1, 08:52:41–45 `tzdata` 2026c → 2026e — all from
`trixie-updates` under the widened policy, which is the first time that half of
ADR 0013 D2 is visible in a log.

**What the 18 held-back packages are is the point of keeping this.** They are the
`libcamera`, `rpicam-apps` and `pipewire` cluster the 2026-10-12 section already names,
and they hinge on removing `libcamera0.6` — the evidence #489 rewrote
`.claude/skills/upgrading-the-pi/SKILL.md` against, so that it no longer predicts `apt
upgrade` with `apt-get -s full-upgrade`. It is still reproducible on the host: read at
14:20 CET on 2026-10-26, `apt-get -s upgrade` says `0 upgraded … 18 not upgraded` and
`apt-get -s full-upgrade` says `18 upgraded, 4 newly installed, 1 to remove and 0 not
upgraded`. The 63 from before the run is **not derivable any more**, because 45 of those
packages have since been installed.

## Moved under #548, 2026-10-27

Verbatim from `docs/MANUAL_STEPS.md`, *Security updates*, as it stood at `5b15f19`.

- The last attended run was **2026-10-26 09:16**, under #490: 45 upgraded, nothing newly
  installed, nothing removed, no conffile prompt, and no reboot owed. It left `tailscale
  1.104.2` and `rpi-eeprom 28.34-1`, whose bootloader image did not move — `CURRENT` is
  still the release *The bootloader EEPROM* names.
