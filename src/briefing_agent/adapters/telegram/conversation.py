from briefing_agent.adapters.telegram.client import TelegramClient
from briefing_agent.domain import Command
from home_platform.logging import get_logger


def field(value: object, key: str) -> object:
    if not isinstance(value, dict):
        return None
    item: object = value.get(key)
    return item


def chat_id_of(update: object) -> int | None:
    identifier = field(field(field(update, "message"), "chat"), "id")
    return identifier if isinstance(identifier, int) else None


def parse_command(update: object) -> Command | None:
    message = field(update, "message")
    text = field(message, "text")
    message_id = field(message, "message_id")
    chat_id = chat_id_of(update)
    if chat_id is None or not isinstance(text, str) or not isinstance(message_id, int):
        return None
    if not text.startswith("/"):
        return None
    parts = text.split()
    name = parts[0][1:].split("@", maxsplit=1)[0].lower()
    if not name:
        return None
    return Command(name=name, args=tuple(parts[1:]), chat_id=chat_id, message_id=message_id)


class TelegramConversation:
    def __init__(self, client: TelegramClient, chat_id: int, poll_timeout: int = 30) -> None:
        self._client = client
        self._chat_id = chat_id
        self._poll_timeout = poll_timeout
        self._offset: int | None = None
        self._confirmed: int | None = None
        self._log = get_logger("telegram.conversation")

    async def poll(self) -> list[Command]:
        updates = await self._client.get_updates(self._offset, self._poll_timeout)
        self._confirmed = self._offset
        commands: list[Command] = []
        for update in updates:
            update_id = field(update, "update_id")
            if isinstance(update_id, int):
                self._offset = max(self._offset or 0, update_id + 1)
            sender = chat_id_of(update)
            if sender != self._chat_id:
                self._log.warning("update dropped", reason="unknown_chat")
                continue
            command = parse_command(update)
            if command is not None:
                commands.append(command)
        return commands

    async def acknowledge(self) -> None:
        if self._offset is None or self._offset == self._confirmed:
            return
        await self._client.get_updates(self._offset, 0)
        self._confirmed = self._offset

    async def answer(self, command: Command, text: str) -> None:
        await self._client.send_message(command.chat_id, text)
