# journald settings for the log views

Decided in `docs/adr/0001-platform-update.md` (D9) and needed by the log views of
`docs/adr/0005-platform-ui-frontend.md`.

**State.** Two of D9's three settings live in the unit files and arrive with a deploy: no
`StandardOutput=append:…`, and `LogRateLimitIntervalSec=0`, which `tests/test_install_script.py`
asserts over every unit file. The third, `journald.conf`, is **left alone** (#196): the journal
stays `Storage=volatile`, set by the vendor drop-in
`/usr/lib/systemd/journald.conf.d/40-rpi-volatile-storage.conf`, and there is no Log2Ram.
`/var/log/journal` is empty. `journal-archive.service` arrives with a deploy and copies the
journal into `/var/lib/home-platform-journal/<boot-id>/`, `journal-archive:systemd-journal 2750`,
at every **orderly** shutdown — reboots and scheduled halts alike. Both journal units run as
`journal-archive`; `install.sh` hands it the archive once, while root still owns it. `journal-snapshot.timer` arrives
with the same deploy and copies the running boot there every four hours. → ADR 0011.

⚠️ A wedge followed by a power cut has no orderly shutdown, so that boot keeps only its last
snapshot, and nothing if it ran less than four hours.

**Verify.**

```bash
systemctl is-active journal-archive.service
systemctl list-timers journal-snapshot.timer
ls -l /var/lib/home-platform-journal
journalctl --directory=/var/lib/home-platform-journal/<boot-id> --list-boots
HOME_PLATFORM_PROFILE=production .venv/bin/journal-archive check-config
```

`active (exited)` (its work is in `ExecStop=`); the timer's next run at most four hours out; one
32-hex directory per orderly shutdown, plus the running boot's once it has run four hours; the
Boots page saying "N earlier boots are archived, besides the running one" with N leaving out
the running boot. If a
directory is missing, `sudo systemctl stop journal-archive.service` and read
`journalctl -u journal-archive.service` while the journal is still live.
