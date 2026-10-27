from datetime import UTC, datetime

import httpx
from structlog.testing import capture_logs

from home_platform.bus.contracts import (
    Notification,
    ServiceState,
    Severity,
    SystemStatus,
    service_status,
)
from home_platform.bus.memory import MemoryBus
from home_platform.bus.topics import decode
from home_platform.notify.publisher import BusNotifier
from home_platform.notify.service import NotifierService
from home_platform.notify.settings import NotifierSettings
from home_platform.notify.telegram import TelegramSender
from home_platform.presence import offline_will

AT = datetime(2026, 9, 1, 6, 45, tzinfo=UTC)


def alert() -> Notification:
    return Notification(
        service="briefing-agent",
        severity=Severity.CRITICAL,
        title="readiness timed out",
        body="no READY=1 before the timeout",
        at=AT,
    )


def sender(handler: object) -> TelegramSender:
    transport = httpx.MockTransport(handler)  # type: ignore[arg-type]
    settings = NotifierSettings(bot_token="token", chat_id=1, retry_backoff_seconds=0.001)
    return TelegramSender(settings, httpx.AsyncClient(transport=transport))


async def test_a_published_alert_reaches_telegram() -> None:
    sent: list[bytes] = []

    def handler(request: httpx.Request) -> httpx.Response:
        sent.append(request.content)
        return httpx.Response(200, json={"ok": True})

    bus = MemoryBus()
    await NotifierService(bus, sender(handler)).start()
    await BusNotifier(bus).notify(alert())

    assert len(sent) == 1
    assert b"readiness+timed+out" in sent[0]


async def test_the_notifier_announces_itself_as_online() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(200, json={"ok": True})

    bus = MemoryBus()
    await NotifierService(bus, sender(handler)).start()

    assert bus.delivered[0].path == "home/system/notifier/status"
    assert bus.delivered[0].retain is True
    status = decode(SystemStatus, bus.delivered[0].payload)
    assert (status.service, status.state) == ("notifier", ServiceState.ONLINE)


async def test_a_failing_send_does_not_reach_the_publisher() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, text="rejected")

    bus = MemoryBus()
    await NotifierService(bus, sender(handler)).start()
    with capture_logs() as logs:
        await BusNotifier(bus).notify(alert())

    assert [entry["event"] for entry in logs] == ["the alert could not be delivered"]


async def test_the_publisher_never_chooses_the_destination() -> None:
    bus = MemoryBus()
    await BusNotifier(bus).notify(alert())

    assert bus.delivered[0].path == "home/notify/telegram"
    assert b"chat_id" not in bus.delivered[0].payload


async def test_the_will_marks_the_service_offline_on_its_own_status_topic() -> None:
    will = offline_will("notifier")

    assert will.topic == service_status("notifier")
    assert will.topic.retain is True
    assert will.payload.state is ServiceState.OFFLINE
