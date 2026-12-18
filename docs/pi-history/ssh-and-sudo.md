# SSH and sudo on the Pi — the record

Moved verbatim from `docs/MANUAL_STEPS.md`, *SSH and sudo on the Pi*, under #348. → kit ADR 0010, D2.
What is still true on the host is stated there; this is the record of how it got that
way, kept for whoever follows a pointer here. It is not required reading.

## SSH and sudo on the Pi

### 1. The sudoers allowlist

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

**Re-installed on 2026-10-22 at 14:51 under #388**, for `platform-sentinel.service`'s seven
lines. That run is in `docs/pi-history/sentinel.md`, with the section it belonged to: the draft
was produced on the laptop from `origin/main` and sent over, because a new unit's lines reach
`main` while the Pi is still on `production`.

**The draft it left in `$HOME` was removed on 2026-10-24 under #416.** It had sat there for two
days at `-rw------- 1 michi michi 5718`, byte-identical to the installed file —
`sha256 50f6e001958e2ec8e71d9c4577e7837fc7bfb290b207f8d53b7e32aefaa32ce6`, 102 lines — so it was
not a divergent copy, only the next re-install's trap. `rm ~/020_briefing-deploy`, asked for by
name and answered yes, because `rm` is in the **Ask** set. Afterwards
`/home/michi/020_briefing-deploy` is absent, `/etc/sudoers.d/020_briefing-deploy` is unchanged at
`-r--r----- 1 root root 5718 Oct 22 14:51`, and
`sudo -n -l | grep -o platform-sentinel.service | wc -l` still answers `8`.

⚠️ **An identical hash is not a reason to keep the draft.** #165's stale file would have hashed
differently, but nothing on the Pi compares them before an install — the next re-install reuses
whatever `$HOME` holds. What makes a draft safe is being generated from the block in
`docs/MANUAL_STEPS.md` at the time of use, not having been correct once.

**Re-installed on 2026-10-29 under #601**, for #498's `groupadd`, `useradd` and `usermod`
entries and #545's `pi-wifi.service`, before the promotion of `fe85555`. The draft was made on the
laptop with `git show cce43d6:deploy/sudoers/020_briefing-deploy`, sent with `scp` to a `$HOME`
that held none, and hashed `3b4aacd0a0c0334f1034424f6582d6d43b76d4faa3fab73db1acb1aec2a09a59`
at both ends. Before it, the host held `28edea39`, and `sudo -n -l` listed one `useradd` and no
`groupadd`, `usermod` or `pi-wifi.service`. The operator ran the five commands of **Reproduce**
and then `rm ~/020_briefing-deploy`:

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

Afterwards `sudo -n -l` listed `groupadd` once, `useradd` six times, `usermod` six times and
`pi-wifi.service` twice, as the tracked file does, and the draft was gone. ⚠️ The state move
that followed took password `sudo`, so the timestamp was warm for the second `install.sh`. That
run proves the entries for this promotion's commands only in combination with the first
`install.sh`, which ran before any password was typed and got through all six account
creations.

**Re-installed on 2026-12-18 under #722**, for `journal-snapshot.service` and `.timer`'s two
installs and the timer's six verbs, before the PR that adds them merged. The draft was made on
the laptop with `git show 9fc0fb7:deploy/sudoers/020_briefing-deploy`, sent with `scp`, and
hashed `2151236098f1851d5047c503eabab03f650f8294cde061c8c55610e53e833ef1` at both ends. Both
`visudo -c` runs parsed every file, as under #601, and after `sudo -k`,
`sudo -n -l | grep -o journal-snapshot | wc -l` answered `10`: each install line names the unit
twice, staged and installed. The draft was removed on the Pi and on the laptop.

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

### The vendor drop-ins, measured under #412 on 2026-10-24

ADR 0018 D6 left `/etc/sudoers.d`'s other files unrecorded and said recording their effect was
worth doing. This is that reading. **Nothing was changed, and nothing needed a password** — all
four commands are the operator's own, over the non-interactive `ssh`.

```
$ ls -l /etc/sudoers.d/
total 28
-r--r----- 1 root root   36 Apr 29  2019 010_at-export
-r--r----- 1 root root   44 Jun 19  2024 010_dpkg-threads
-r--r----- 1 root root   31 Jul 25  2023 010_global-tty
-r--r----- 1 root root  211 Mar 18  2022 010_proxy
-r--r----- 1 root root 5718 Oct 22 14:51 020_briefing-deploy
-r--r----- 1 root root 1068 Jun 30  2025 README

$ dpkg -S /etc/sudoers.d/<each>
raspberrypi-sys-mods: /etc/sudoers.d/010_at-export
raspberrypi-sys-mods: /etc/sudoers.d/010_dpkg-threads
raspberrypi-sys-mods: /etc/sudoers.d/010_global-tty
raspi-config: /etc/sudoers.d/010_proxy
sudo: /etc/sudoers.d/README
dpkg-query: no path found matching pattern /etc/sudoers.d/020_briefing-deploy

$ dpkg-query -W -f='${Package} ${Version}\n' raspberrypi-sys-mods raspi-config sudo
raspberrypi-sys-mods 1:20260914
raspi-config 20261026
sudo 1.9.16p2-3+deb13u2
```

All five vendor files are listed in their package's `.conffiles`, so each is a conffile an
upgrade can replace, and `/var/lib/dpkg/status` records the shipped `md5` of each.
`020_briefing-deploy` belongs to no package, which is the expected answer for a file this
repository installs.

**`sudo -n -l`, the same day, first two lines:**

```
Matching Defaults entries for michi on rasperypi5:
    env_reset, mail_badpass, secure_path=/usr/local/sbin\:/usr/local/bin\:/usr/sbin\:/usr/bin\:/sbin\:/bin, use_pty, env_keep+=NO_AT_BRIDGE, env_keep+=DPKG_DEB_THREADS_MAX, timestamp_type=global, env_keep+="http_proxy HTTP_PROXY", env_keep+="https_proxy HTTPS_PROXY", env_keep+="ftp_proxy FTP_PROXY", env_keep+=RSYNC_PROXY, env_keep+="no_proxy NO_PROXY"
```

The `\:` escapes are `sudo -l`'s own output convention, the same one the allowlist's
`chown michi\:briefing` uses.

⚠️ **Which file sets which `Defaults` entry was not established, and is not inferable from
here.** The four are `-r--r----- root root`, so reading one is an attended `sudo` at the board.
`dpkg --verify raspberrypi-sys-mods` and `dpkg --verify raspi-config` run as `michi` return
`????????? c` for each of the four for exactly that reason — dpkg cannot read them either, so
they are also not *verified* as unmodified from the vendor's copy. The file names say the
obvious thing; the merged `Defaults` line is the only part that was read.

⚠️ The two cached debs in `/var/cache/apt/archives` are older than what is installed —
`raspberrypi-sys-mods 1:20251028+1` against `1:20260914`, `raspi-config 20251202` against
`20261026` — so extracting a conffile from one would answer about a version this host is past.

### The other five files in `/etc/sudoers.d`, as `docs/MANUAL_STEPS.md` stated them

Moved verbatim under #549, kit ADR 0004, D2. The two ⚠️ facts that constrain a command stay
there.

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

## SSH and sudo on the Pi, before #349 reshaped it

The section's opening, sections 2 and 3, and the passwordless list, verbatim. Section 1's
record is above.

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

→ `docs/pi-history/ssh-and-sudo.md` for the record: every sudoers re-install, and the polkit
measurement ADR 0010 D4 was accepted on.
