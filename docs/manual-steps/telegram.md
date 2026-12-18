# Telegram

**State.** A bot of its own, separate from the notifier's below: the token in the store
`agent.telegram-bot-token`, the chat ID in `[telegram] chat_id`, privacy **Enabled** (DMs
only). `/setcommands` is for a command wanted in the menu; a typed one is answered anyway.

**Reproduce.** The operator, in BotFather: `/newbot`; message the bot, read the chat ID from
`https://api.telegram.org/bot<TOKEN>/getUpdates`; `/setprivacy` → **Enable**.

→ `docs/pi-history/telegram.md` for the record.

## Telegram — platform alerts

A **second bot**, separate from the briefing agent's. Platform alerts must survive a
broken agent config, and a deploy stops every platform unit, so the path that carries
them cannot depend on this repo's Python being up. See #21.

**State.** The token in `notifier.telegram-bot-token`, the chat ID in `[notifier] chat_id` —
the notifier owns it; a publisher says what happened, never where it goes. Privacy
**Enabled**, and no `/setcommands`: this bot is outbound only and never accepts input.

**Verify**, sending nothing: `uv run platform-notifier check-config` prints the broker, the
chat and the topic, never the token. `install.sh` runs it on every deploy.

→ `docs/pi-history/telegram.md` for the record.
