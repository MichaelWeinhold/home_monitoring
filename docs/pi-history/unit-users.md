# One user and one state directory per unit

Kept here so that `docs/MANUAL_STEPS.md` stays under its ceiling. → kit ADR 0010, D2 and D3. That
file says whether this has run on the host; this one says how.

## One user and one state directory per unit

**Once, at the first promotion that carries #498** (ADR 0024, D5). `install.sh` creates the
unit users and then stops while any file that moved is still in `/var/lib/briefing-agent`,
because a unit started without its file would begin again from nothing. Re-install the
allowlist first (`docs/MANUAL_STEPS.md`, *The sudoers allowlist*, **Reproduce**), because it
grants the `groupadd`, `useradd` and `usermod` the new users need. Run `install.sh` once, then
at the board, with password `sudo`:

```bash
sudo systemctl stop home-monitoring.target pi-sleep.timer
cd /var/lib
B=briefing-agent
U="platform-ui platform-sentinel platform-metrics"
for u in $U; do sudo install -d -o $u -g $u -m 750 $u; done
sudo sh -c "mv $B/metrics.db* platform-metrics/"
sudo sh -c "mv $B/platform-audit.db* platform-ui/"
sudo mv $B/notification-rules.json platform-ui/
sudo mv $B/sleep-schedule.json platform-ui/
sudo mv $B/sentinel-cursor.json platform-sentinel/
sudo mv $B/sentinel-boot.json platform-sentinel/
for u in $U; do sudo chown -R $u:$u $u; done
for u in $U; do sudo chmod -R u+rwX,g+rX,g-w,o-rwx $u; done
```

`sh -c` expands the glob as root, since the operator cannot list `$B`. An `mv` of a file that
never existed fails harmlessly. Then run `install.sh` again; it starts both.

**Verify.** The preflight's `[units]` lines are green, and the dashboard still shows its
metrics history, notification rules and sleep window. This promotion also moves the polkit
rule's subject from `briefing` to `platform-ui`, which ADR 0010 D4 has not measured. So after
the second `install.sh`, ask the `pkcheck` matrix in `docs/MANUAL_STEPS.md`, *The sudoers
allowlist*, **Verify**, for `platform-ui.service`'s own `MainPID`. The pass is exit `0` for
the four granted pairs and `2` for `platform-ui.service stop` and `mosquitto.service stop`.

**Undo.** Move the files back, `chown` them to `briefing:briefing`, and run `install.sh` from
the previous `production` revision.
