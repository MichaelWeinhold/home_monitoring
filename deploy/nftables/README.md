# `nftables.conf` and `10-home-monitoring.conf`

Why each line of these files is there. What is installed on the Pi, and how, is
`docs/MANUAL_STEPS.md`, *The host firewall*. Moved from there under #551. → ADR 0027 D1.

- **The empty `table inet home_filter` line makes the `delete` safe** when the table does not
  exist yet, so a reload replaces the table rather than stacking a second one.
- **No `forward` or `output` chain**: ADR 0012 D9 is about inbound only.
- **The rules are indented with two spaces, not tabs.** `nft` ignores the difference, and the
  file is the host's bytes, so its hash matches the installed copy.
- **The drop-in's empty `ExecStop=`** clears Debian's `nft flush ruleset` before setting a
  stop that deletes this table alone, leaving tailscaled's chains in place.
