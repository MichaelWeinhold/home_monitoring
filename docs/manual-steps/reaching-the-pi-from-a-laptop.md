# Reaching the Pi from a laptop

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
      ([*The tunnel, under #161*](platform-ui.md#the-tunnel-under-161)).

      ⚠️ **Give that entry `HostKeyAlias rasperypi5.local`.** A host key is trusted per
      hostname, so the same Pi under its tailnet name is an *unknown host* and
      `StrictHostKeyChecking=yes` fails rather than prompting. `HostKeyAlias` points the
      check at the name already verified at home, rather than accepting a fresh
      fingerprint from a network you are not on.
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
