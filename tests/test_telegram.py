import json
from collections.abc import Callable

import httpx
import pytest

from briefing_agent.adapters.telegram import TelegramClient, TelegramConversation, TelegramError
from briefing_agent.adapters.telegram.conversation import chat_id_of, parse_command

CHAT_ID = 4711
OTHER_CHAT_ID = 9999

Handler = Callable[[httpx.Request], httpx.Response]


def message_update(update_id: int, chat_id: int, text: str) -> dict[str, object]:
    return {
        "update_id": update_id,
        "message": {
            "message_id": update_id * 10,
            "date": 1700000000,
            "chat": {"id": chat_id, "type": "private"},
            "from": {"id": chat_id, "is_bot": False},
            "text": text,
        },
    }


def build_client(handler: Handler) -> tuple[TelegramClient, httpx.AsyncClient]:
    http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
    return TelegramClient("token", client=http, api_base="https://telegram.test"), http


def responder(results: list[list[dict[str, object]]], seen: list[httpx.Request]) -> Handler:
    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request)
        if request.url.path.endswith("/getUpdates"):
            batch = results.pop(0) if results else []
            return httpx.Response(200, json={"ok": True, "result": batch})
        return httpx.Response(200, json={"ok": True, "result": {}})

    return handler


def test_parse_command_reads_name_and_arguments() -> None:
    command = parse_command(message_update(1, CHAT_ID, "/snooze 42 2d"))

    assert command is not None
    assert command.name == "snooze"
    assert command.args == ("42", "2d")
    assert command.chat_id == CHAT_ID


def test_parse_command_strips_bot_mention() -> None:
    command = parse_command(message_update(1, CHAT_ID, "/ping@briefing_bot"))

    assert command is not None
    assert command.name == "ping"


def test_parse_command_ignores_plain_text() -> None:
    assert parse_command(message_update(1, CHAT_ID, "good morning")) is None


def test_parse_command_ignores_malformed_updates() -> None:
    assert parse_command({"update_id": 1}) is None
    assert parse_command("not an update") is None
    assert chat_id_of({"message": {"chat": {}}}) is None


async def test_poll_returns_commands_from_the_configured_chat() -> None:
    seen: list[httpx.Request] = []
    client, http = build_client(responder([[message_update(1, CHAT_ID, "/ping")]], seen))
    conversation = TelegramConversation(client, CHAT_ID)

    commands = await conversation.poll()

    assert [command.name for command in commands] == ["ping"]
    await http.aclose()


async def test_poll_drops_updates_from_other_chats() -> None:
    seen: list[httpx.Request] = []
    client, http = build_client(responder([[message_update(1, OTHER_CHAT_ID, "/ping")]], seen))
    conversation = TelegramConversation(client, CHAT_ID)

    assert await conversation.poll() == []
    await http.aclose()


async def test_poll_advances_the_offset_past_dropped_updates() -> None:
    seen: list[httpx.Request] = []
    batches = [[message_update(7, OTHER_CHAT_ID, "/ping")], []]
    client, http = build_client(responder(batches, seen))
    conversation = TelegramConversation(client, CHAT_ID)

    await conversation.poll()
    await conversation.poll()

    first = json.loads(seen[0].content)
    second = json.loads(seen[1].content)
    assert "offset" not in first
    assert second["offset"] == 8
    await http.aclose()


async def test_acknowledge_confirms_the_offset_without_waiting() -> None:
    seen: list[httpx.Request] = []
    client, http = build_client(responder([[message_update(7, CHAT_ID, "/ping")]], seen))
    conversation = TelegramConversation(client, CHAT_ID)

    await conversation.poll()
    await conversation.acknowledge()

    assert json.loads(seen[-1].content) == {
        "timeout": 0,
        "allowed_updates": ["message"],
        "offset": 8,
    }
    await http.aclose()


@pytest.mark.parametrize("batches", [[], [[]], [[message_update(7, CHAT_ID, "/ping")], []]])
async def test_acknowledge_sends_nothing_when_telegram_has_every_offset(
    batches: list[list[dict[str, object]]],
) -> None:
    seen: list[httpx.Request] = []
    client, http = build_client(responder(list(batches), seen))
    conversation = TelegramConversation(client, CHAT_ID)
    for _ in batches:
        await conversation.poll()
    polled = len(seen)

    await conversation.acknowledge()

    assert len(seen) == polled
    await http.aclose()


async def test_answer_sends_to_the_originating_chat() -> None:
    seen: list[httpx.Request] = []
    client, http = build_client(responder([[message_update(1, CHAT_ID, "/ping")]], seen))
    conversation = TelegramConversation(client, CHAT_ID)

    commands = await conversation.poll()
    await conversation.answer(commands[0], "pong")

    payload = json.loads(seen[-1].content)
    assert seen[-1].url.path.endswith("/sendMessage")
    assert payload == {"chat_id": CHAT_ID, "text": "pong"}
    await http.aclose()


async def test_api_failure_raises() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"ok": False, "description": "Unauthorized"})

    client, http = build_client(handler)

    with pytest.raises(TelegramError, match="Unauthorized"):
        await client.get_updates(None, 1)

    await http.aclose()


async def test_http_error_raises() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(502, text="bad gateway")

    client, http = build_client(handler)

    with pytest.raises(TelegramError, match="HTTP 502"):
        await client.get_updates(None, 1)

    await http.aclose()


@pytest.mark.parametrize("text", ["x" * 5000, "😀" * 3000])
async def test_a_message_over_the_limit_is_clipped_to_one_message(text: str) -> None:
    seen: list[httpx.Request] = []
    client, http = build_client(responder([], seen))

    await client.send_message(CHAT_ID, text)

    sent = json.loads(seen[0].content)["text"]
    assert len(seen) == 1
    assert len(sent.encode("utf-16-le")) // 2 <= 4096
    assert sent.startswith(text[:100])
    assert sent.endswith("… (truncated)")
    await http.aclose()


async def test_a_message_at_the_limit_is_sent_whole() -> None:
    seen: list[httpx.Request] = []
    client, http = build_client(responder([], seen))

    await client.send_message(CHAT_ID, "x" * 4096)

    assert json.loads(seen[0].content)["text"] == "x" * 4096
    await http.aclose()
