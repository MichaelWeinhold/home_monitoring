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

Every table the agent reads is under `[briefing]`: `[briefing.general]`,
`[briefing.weather]`, `[briefing.telegram]` and `[briefing.llm]`. → ADR 0040, D7.

- [ ] Rewrite the Pi's `config.toml` in the deploy sitting of the first promotion that carries
  this layout, once the checkout is on it and before `install.sh`, first in #958's order.
  `check-config` refuses a top-level `[weather]` and the rest from then on; ⚠️ never earlier,
  since `production`'s `briefing-agent` refuses a `[briefing.weather]` just as well.

**Reproduce.** In `/srv/home_monitoring/config.toml`, keep a copy first, then prefix each
of those table headers with `briefing.` — `[weather]` becomes `[briefing.weather]`,
`[[sources]]` becomes `[[briefing.sources]]`, `[drafts.sending]` becomes
`[briefing.drafts.sending]`. Move `[briefing]` itself above them. Change no value.

```bash
cp config.toml ~/config.toml.before-826
```

⚠️ `[briefing.drafts.sending]` is the send gate; it keeps all three `true`.

**Verify.** `uv run python -m home_platform --config config.toml check-config` prints
`briefing    [briefing]` and exits 0, and `.venv/bin/briefing-agent check-config`, run as
`briefing`, exits 0.

**Undo.** `cp ~/config.toml.before-826 config.toml`, together with the checkout it came
from.

## What the MVP does not read

The agent reads only what the MVP runs (#965). It refuses a table or key it does not read,
and it no longer opens `state.db`.

- [ ] Delete the tables and keys below from the Pi's `config.toml`, and `state.db` from
  its state directory, in the deploy sitting of the first promotion that carries #965,
  after the `[briefing]` rewrite above and before `install.sh`.

**Reproduce.** In `/srv/home_monitoring/config.toml`, keep a copy first, then delete each
of these with its lines, under its old or its `briefing.` name:

- the keys `include_calendar`, `include_waiting_on` and `max_tasks_shown` in `[briefing]`;
- the key `state_db` in `[briefing.general]`;
- the tables `[[briefing.sources]]`, `[briefing.triage]`, `[briefing.drafts]`,
  `[[briefing.drafts.style_rule]]`, `[briefing.drafts.sending]`, `[briefing.tasks]`,
  `[briefing.tasks.waiting_on]` and `[briefing.knowledge]`.

```bash
cp config.toml ~/config.toml.before-965
sudo systemctl stop briefing-agent.service
sudo sh -c 'rm -f /var/lib/briefing-agent/state.db*'
```

No row was ever written to `state.db`, so nothing is lost; `install.sh` starts the unit again.

**Verify.** `.venv/bin/briefing-agent check-config`, run as `briefing`, exits 0, and
`ls /var/lib/briefing-agent` lists no `state.db`.

**Undo.** `cp ~/config.toml.before-965 config.toml`, together with the checkout it came
from. The old checkout creates an empty `state.db` again at its start.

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
