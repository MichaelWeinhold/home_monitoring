# The briefing add-on

The add-on `briefing` is the daily briefing agent: `briefing-agent.service`, run as the
user `briefing`, with its state in `/var/lib/briefing-agent`. → ADR 0040, D5 and D6.

## Turning it on

- [ ] Re-install `030_addon-briefing` before the promotion that carries #823, whose
      `install.sh` installs `60-addon-briefing.rules` and stops without `BRIEFING_POLKIT`.
      → [*The sudoers allowlist*](ssh-and-sudo.md#1-the-sudoers-allowlist).

**State.** `[addons] enabled` in `config.toml` names `briefing`. `install.sh` then creates
the user `briefing`, installs `briefing-agent.service` and
`/etc/polkit-1/rules.d/60-addon-briefing.rules`, runs `briefing-agent check-config`, and
starts the unit with the rest.

**Reproduce.** Each of these comes before the first deploy that names it:

- `/etc/sudoers.d/030_addon-briefing`, by [*The sudoers allowlist*](ssh-and-sudo.md#1-the-sudoers-allowlist).
- `/etc/credstore/agent.telegram-bot-token` and the optional `agent.*` credentials the
  unit's `LoadCredential=` lines name, by
  [*Setting a credential*](raspberry-pi-host.md#setting-a-credential).
- The briefing's tables in `config.toml`, from `config.example.toml`.

**Verify.** `uv run python -m home_platform --config config.toml install-plan` prints
`addon briefing`, and `systemctl is-active briefing-agent.service` prints `active`.

**Undo.** *Turning it off*, below.

## Turning it off

`install.sh` holds no grant on the add-on once its sudoers drop-in is gone, so the
teardown is by hand, in this order, with the user last. Until it is done, `install.sh`
refuses while the user `briefing` or `/etc/systemd/system/briefing-agent.service` exists.

1. Take `briefing` out of `[addons] enabled`, and delete each table
   `uv run python -m home_platform --config config.toml check-config` then names as the
   briefing's.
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

⚠️ The state directory holds the agent's database; copy it first when the add-on may
come back.

**Verify.** `id briefing` fails, `systemctl cat briefing-agent.service` finds no unit, and
`install.sh` runs to its end.
