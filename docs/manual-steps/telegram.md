# Telegram

**State.** A bot of its own, separate from the notifier's below: the token in the store
`agent.telegram-bot-token`, the chat ID in `[telegram] chat_id`, privacy **Enabled** (DMs
only). `/setcommands` is for a command wanted in the menu; a typed one is answered anyway.

**Reproduce.** The operator, in BotFather: `/newbot`; message the bot, read the chat ID from
`https://api.telegram.org/bot<TOKEN>/getUpdates`; `/setprivacy` → **Enable**.

## Telegram — platform alerts

A **second bot**, separate from the briefing agent's. Platform alerts must survive a
broken agent config, and a deploy stops every platform unit, so the path that carries
them cannot depend on this repo's Python being up. See #21.

**State.** One of the notifier's channels, chosen by `[notifier] channels = ["telegram"]`.
The token in `notifier.telegram-bot-token`, the chat ID in `[notifier.telegram] chat_id` —
the notifier owns it; a publisher says what happened, never where it goes. Privacy
**Enabled**, and no `/setcommands`: this bot is outbound only and never accepts input.
→ ADR 0035.

**Verify**, sending nothing: `uv run platform-notifier check-config` prints the broker, the
channels, the chat and the topic, never the token. `install.sh` runs it on every deploy.

- [x] **Moved on 2026-12-21, in the promotion of `09462b3`.** The Pi's `config.toml` holds
      `[notifier] channels = ["telegram"]` and the chat ID in `[notifier.telegram]`, edited
      before that `install.sh`; `~/config.toml.before-751` is the copy for a rollback past
      #751. The credential store name is unchanged.
- [x] **Alerts moved to `home/notify/{service}` on 2026-12-21, in the promotion of
      `09462b3`**, the ACL and all senders in that one `install.sh`, by ADR 0035, D6. After
      it every unit logged `bus connected` with `NRestarts=0`, the notifier `notifier
      ready`, an alert from the sentinel was delivered over Telegram, and the broker logged
      no refusal.
- [x] **`check-broker --confined` passed for each unit on 2026-12-21** (*MQTT broker*),
      the proof the new ACL confines them, run by the operator since it needs sudo's
      password. Each account was accepted, anonymous refused, exit `0`; `platform-ui` was
      delivered 5 retained statuses, `notifier`, `sentinel`, `metrics` and `updates` none.
