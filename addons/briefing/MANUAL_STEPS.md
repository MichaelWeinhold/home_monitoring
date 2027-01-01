# The briefing add-on

The add-on `briefing` is the daily briefing agent: `briefing-agent.service`, run as the
user `briefing`, with its state in `/var/lib/briefing-agent`. Its code, unit file, polkit
rule, sudoers drop-in and example config are in this folder. → ADR 0040, D3, D5 and D6.

## Turning it on

**State.** `[addons] enabled` in `config.toml` names `briefing`. `install.sh` then syncs
`home-briefing`, creates the user `briefing`, installs `briefing-agent.service` and
`/etc/polkit-1/rules.d/60-addon-briefing.rules` from `deploy/` here, runs
`briefing-agent check-config`, and starts the unit with the rest.

**Reproduce.** Each of these comes before the first deploy that names it:

- `/etc/sudoers.d/030_addon-briefing`, from `deploy/sudoers/` here, by
  [*The sudoers allowlist*](../../docs/manual-steps/ssh-and-sudo.md#1-the-sudoers-allowlist).
- `/etc/credstore/agent.telegram-bot-token`, by
  [*Setting a credential*](../../docs/manual-steps/raspberry-pi-host.md#setting-a-credential),
  and the optional `agent.claude-oauth-token`, by the giveaways add-on's
  [*The token*](../giveaways/MANUAL_STEPS.md#the-token).
- `[briefing]` and every table under it in `config.toml`, from `config.example.toml` here.

**Verify.** `uv run python -m home_platform --config config.toml install-plan` prints
`addon briefing`, and `systemctl is-active briefing-agent.service` prints `active`.

**Undo.** *Turning it off*, below.

## Its tables under `[briefing]`

**State.** Every table the agent reads is under `[briefing]`: `[briefing.general]`,
`[briefing.weather]`, `[briefing.telegram]` and `[briefing.llm]`. → ADR 0040, D7. It reads
only what the MVP runs, refuses any other table or key, and keeps no `state.db` (#965).
The Pi's `config.toml` has this layout since the promotion of `d8db2d3` on 2027-01-01.
→ #958.

**Verify.** `.venv/bin/briefing-agent --config config.toml check-config`, run as
`briefing`, prints `in [sleep] awake_at` and exits 0, and `ls /var/lib/briefing-agent`
lists no `state.db`.

**Undo.** `cp ~/config.toml.before-826 config.toml`, together with `production` at
`6a50257`, the checkout before it. That checkout creates an empty `state.db` at its start.

## Turning it off

`install.sh` holds no grant on the add-on once its sudoers drop-in is gone, so the
teardown is by hand, in this order, with the user last. Until it is done, `install.sh`
refuses while the user `briefing` or `/etc/systemd/system/briefing-agent.service` exists.

1. Take `briefing` out of `[addons] enabled`, and delete `[briefing]` and every table
   under it.
2. Stop and remove its units and its polkit rule:

   ```bash
   sudo systemctl disable --now briefing-agent.service
   sudo rm /etc/systemd/system/briefing-agent.service
   sudo rm /etc/polkit-1/rules.d/60-addon-briefing.rules
   sudo systemctl daemon-reload
   ```

3. Delete its credentials, its sudoers drop-in and its state, then its user:

   ```bash
   sudo sh -c 'rm /etc/credstore/agent.*'
   sudo rm /etc/sudoers.d/030_addon-briefing
   sudo rm -r /var/lib/briefing-agent
   sudo userdel briefing
   ```

⚠️ The state directory holds the agent's state; copy it first when the add-on may
come back.

**Verify.** `id briefing` fails, `systemctl cat briefing-agent.service` finds no unit, and
`install.sh` runs to its end.
