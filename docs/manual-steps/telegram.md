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

- [ ] **Before the `install.sh` of the first promotion carrying #751**, edit the Pi's
      `config.toml`: replace `[notifier] chat_id = <id>` with `[notifier]` holding
      `channels = ["telegram"]` and a `[notifier.telegram]` table holding that `chat_id`.
      `check-config` refuses the old shape, so the install fails until this is done. The
      credential store name is unchanged. Tick this box in the promotion's PR.
- [ ] **The first promotion carrying #752 moves every alert to `home/notify/{service}`**, the
      ACL and all senders in that one `install.sh`, by ADR 0035, D6. Nothing is done by hand.
      An alert queued for the notifier under the old `…/telegram` topic during that
      promotion is lost, which D6 accepts. After it, `check-broker --confined` passes for
      each unit (*MQTT broker*) and `journalctl -u platform-notifier` shows `notifier
      ready`. Tick this box in the promotion's PR.
