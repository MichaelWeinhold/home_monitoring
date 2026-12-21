import asyncio
from collections.abc import Callable, Mapping
from contextlib import suppress
from datetime import UTC, datetime
from typing import Final

from home_platform.bus.contracts import (
    TELEGRAM_NOTIFICATIONS,
    Notification,
    ServiceState,
    Severity,
)
from home_platform.bus.port import Bus
from home_platform.bus.topics import BusError
from home_platform.logging import get_logger
from home_platform.notify.port import Channel, NotifyError
from home_platform.notify.settings import SERVICE
from home_platform.presence import announce
from home_platform.registry import ALERTERS

PROBE_EVERY: Final = 60.0
DETAIL: Final = 1000
BODY: Final = 3000


def now_utc() -> datetime:
    return datetime.now(UTC)


class NotifierService:
    def __init__(
        self,
        bus: Bus,
        channels: tuple[Channel, ...],
        clock: Callable[[], datetime] = now_utc,
    ) -> None:
        self._bus = bus
        self._channels = channels
        self._clock = clock
        self._down: dict[Channel, str] = {}
        self._log = get_logger("home_platform.notify")

    async def listen(self) -> None:
        await self._bus.subscribe(TELEGRAM_NOTIFICATIONS, self.deliver)

    async def start(self, down: Mapping[Channel, str] | None = None) -> None:
        self._down = dict(down or {})
        await self._announce()
        self._log.info("notifier ready")
        for channel in self._channels:
            reason = self._down.get(channel)
            if reason is not None:
                await self._report(channel, reason)

    async def deliver(self, service: str, notification: Notification) -> None:
        if service not in ALERTERS:
            self._log.warning(
                "an alert from an unknown sender was dropped",
                service=service,
                title=notification.title,
            )
            return
        await self._fan_out(self._channels, service, notification, self._clock())

    async def recover(self) -> None:
        down = tuple(channel for channel in self._channels if channel in self._down)
        await asyncio.gather(*(self._probe(channel) for channel in down))

    async def probing(self, stop: asyncio.Event) -> None:
        while not stop.is_set():
            with suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), PROBE_EVERY)
            if stop.is_set():
                return
            await self.recover()

    async def _probe(self, channel: Channel) -> None:
        unanswered = await channel.answered()
        await self._went(channel, None if unanswered is None else unanswered.reason)

    async def _fan_out(
        self,
        channels: tuple[Channel, ...],
        service: str,
        notification: Notification,
        delivered: datetime,
    ) -> None:
        await asyncio.gather(
            *(self._attempt(channel, service, notification, delivered) for channel in channels)
        )

    async def _attempt(
        self, channel: Channel, service: str, notification: Notification, delivered: datetime
    ) -> None:
        try:
            await channel.send(service, notification, delivered)
        except NotifyError as error:
            self._log.error(
                "the alert could not be delivered",
                channel=channel.name.value,
                service=service,
                title=notification.title,
                error=str(error),
            )
            await self._went(channel, str(error))
            return
        self._log.info(
            "the alert was delivered",
            channel=channel.name.value,
            service=service,
            title=notification.title,
        )
        await self._went(channel, None)

    async def _went(self, channel: Channel, reason: str | None) -> None:
        if reason is None:
            if channel not in self._down:
                return
            del self._down[channel]
            self._log.info("a channel is back", channel=channel.name.value)
        else:
            known = channel in self._down
            self._down[channel] = reason
            if known:
                return
            self._log.warning("a channel is down", channel=channel.name.value, error=reason)
        await self._announce()
        await self._report(channel, reason)

    async def _announce(self) -> None:
        if self._down:
            detail = "; ".join(
                f"{channel.name}: {self._down[channel]}"
                for channel in self._channels
                if channel in self._down
            )
            state, detail = ServiceState.DEGRADED, detail[:DETAIL]
        else:
            state, detail = ServiceState.ONLINE, ""
        try:
            await announce(self._bus, SERVICE, state, detail)
        except BusError as error:
            self._log.warning("the notifier's status could not be published", error=str(error))

    async def _report(self, channel: Channel, reason: str | None) -> None:
        at = self._clock()
        if reason is None:
            notification = Notification(
                severity=Severity.INFO, title=f"the {channel.name} channel is back", at=at
            )
        else:
            notification = Notification(
                severity=Severity.WARNING,
                title=f"the {channel.name} channel is down",
                body=reason[:BODY],
                at=at,
            )
        up = tuple(other for other in self._channels if other not in self._down)
        await self._fan_out(up, SERVICE, notification, at)
