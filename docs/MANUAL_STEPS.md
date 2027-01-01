# Manual steps

Console work that cannot be scripted. Keep it current: when a PR needs a console action to
go with it, the step is added in the same PR, to the file below for its subsystem.

Status legend: `[ ]` open, `[x]` done.

Each file under `docs/manual-steps/` holds one subsystem's hand-made **state** and how to
**reproduce** it on a new card: the commands, one check each, the undo, each lesson as one ⚠️
line beside the command it constrains, and the open work. It holds how its steps are done
now; git holds how they got there. A run's output goes in the issue when it changes how the
issue is handled, in the pull request's body when it changes what the pull request
delivers, and nowhere else. When a step is done, delete its box and say in the file what is
now true; `[x]` stays only on checklists that repeat. A procedure meant to be repeated goes
in a skill. → kit ADR 0010.

Read this index and the file for the subsystem being changed. A new subsystem is a new file
and a new row. A reference to another file's heading is a relative link. → kit ADR 0010.

An add-on's steps are `MANUAL_STEPS.md` in its own folder, with a row here. → ADR 0040, D3.

The rows are in the order a new card is rebuilt; the last four are not part of a rebuild.

| # | File | What it covers |
|---|---|---|
| 1 | [google.md](manual-steps/google.md) | The Google Cloud project, OAuth client and consent |
| 2 | [microsoft.md](manual-steps/microsoft.md) | The Azure app registration for Graph |
| 3 | [telegram.md](manual-steps/telegram.md) | The briefing bot and the platform alerts bot |
| 4 | [llm-providers.md](manual-steps/llm-providers.md) | The API keys for the enabled providers |
| 5 | [reaching-the-pi-from-a-laptop.md](manual-steps/reaching-the-pi-from-a-laptop.md) | The laptop's `ssh` aliases, host key and shell variables |
| 6 | [github-credential.md](manual-steps/github-credential.md) | The Pi's read-only deploy key |
| 7 | [raspberry-pi-host.md](manual-steps/raspberry-pi-host.md) | The checkout, the credstore, halt and wake, the Wi-Fi link |
| 8 | [ssh-and-sudo.md](manual-steps/ssh-and-sudo.md) | The sudoers allowlist, `sshd` hardening, the vendor sudoers files |
| 9 | [unit-users.md](manual-steps/unit-users.md) | One system user and state directory per unit |
| 10 | [mqtt-broker.md](manual-steps/mqtt-broker.md) | `mosquitto`: accounts, authentication, the ACL, the log, the LAN listener |
| 11 | [journald.md](manual-steps/journald.md) | The journal settings and the archive at shutdown |
| 12 | [sentinel.md](manual-steps/sentinel.md) | The sentinel's alert path and the watchdog |
| 13 | [platform-ui.md](manual-steps/platform-ui.md) | The UI's loopback bind, the frontend build and the Tailscale tunnel |
| 14 | [addons/briefing/MANUAL_STEPS.md](../addons/briefing/MANUAL_STEPS.md) | The briefing add-on: turning it on, its tables under `[briefing]`, what the MVP does not read, the teardown |
| 15 | [addons/giveaways/MANUAL_STEPS.md](../addons/giveaways/MANUAL_STEPS.md) | The giveaways add-on: the app registration, the pinned `claude` binary, its token, the training setting, the mailbox login, the teardown |
| 16 | [security-updates.md](manual-steps/security-updates.md) | `unattended-upgrades` and its policy |
| 17 | [bootloader-eeprom.md](manual-steps/bootloader-eeprom.md) | The bootloader EEPROM release |
| 18 | [cockpit.md](manual-steps/cockpit.md) | Cockpit, removed |
| 19 | [modemmanager-cups-browsed-bluetooth.md](manual-steps/modemmanager-cups-browsed-bluetooth.md) | ModemManager, cups-browsed and bluetooth, removed |
| 20 | [print-stack.md](manual-steps/print-stack.md) | The print stack, removed |
| 21 | [nfs-common-and-rpcbind.md](manual-steps/nfs-common-and-rpcbind.md) | The NFS client and `rpcbind`, removed |
| 22 | [libreoffice.md](manual-steps/libreoffice.md) | LibreOffice, removed |
| 23 | [boot-target.md](manual-steps/boot-target.md) | `multi-user.target` as the default |
| 24 | [host-firewall.md](manual-steps/host-firewall.md) | `nftables` and the expected listening set |
| 25 | [retired-from-the-pi.md](manual-steps/retired-from-the-pi.md) | What the deprecated stack left, and that it is gone |
| 26 | [github.md](manual-steps/github.md) | The repository rulesets and the account |
| 27 | [before-every-promotion-to-production.md](manual-steps/before-every-promotion-to-production.md) | The checklist that repeats on every promotion |
| 28 | [going-public.md](manual-steps/going-public.md) | The re-scan before the repository goes public, the operator's flip, and the settings after it |
