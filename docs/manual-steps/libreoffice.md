# LibreOffice

**Decided by the operator on 2026-12-22 under #787**, by ADR 0012 D4's rule that the
household's use of the desktop is theirs to call: nobody uses LibreOffice on this host.

**Why it goes.** The desktop image installed it, and nothing in this repository uses it. Its
trixie-security release `26.8.3.1-0+deb13u1` needs four packages new to the host from `trixie`
itself, which the unattended policy does not allow, so the timer held all 50 of its packages
back every day. → [*Security updates*](security-updates.md).

**State.** Not installed: the 51 packages named `libreoffice*`, `libuno-*`, `ure*`,
`uno-libs-private`, `python3-uno`, `libunoloader-java`, `liblibreoffice-java` and
`fonts-opensymbol`, `libreoffice-pi` among them. The libraries they alone used stay as
autoremovable, because `apt autoremove` is left alone, for the reason
[*The boot target*](boot-target.md) gives.

**Reproduce.** The operator's. Simulate first, then purge with the same patterns:

```bash
apt-get -s purge '~n^libreoffice' '~n^libuno-' \
  '~n^ure' uno-libs-private python3-uno \
  libunoloader-java liblibreoffice-java \
  fonts-opensymbol | grep 'to remove'
sudo apt purge '~n^libreoffice' '~n^libuno-' \
  '~n^ure' uno-libs-private python3-uno \
  libunoloader-java liblibreoffice-java \
  fonts-opensymbol
```

⚠️ The simulation must read `0 upgraded, 0 newly installed, 51 to remove`; it prints the
summary before its `Purg` lines, so `tail` shows a package, not the count. Any other count
means a pattern caught a package outside LibreOffice: purge nothing and list it.

**Verify.**

```bash
dpkg -l | grep -c -E '^ii +(libreoffice|libuno-|ure)'
apt list --upgradable 2>/dev/null | grep -c -- -security
```

Both read `0`, and the next `platform-updates` run no longer reports
`security updates are pending`.

**Undo.** `sudo apt install libreoffice-pi`, which takes the current release and its new
packages from every origin.
