import asyncio
import sqlite3
from contextlib import suppress
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Final

from home_platform.bus.contracts import Notification, Severity, telegram_notification
from home_platform.bus.port import Bus
from home_platform.bus.topics import BusError
from home_platform.host import EXHAUSTED
from home_platform.journal.markers import Marker
from home_platform.logging import get_logger
from home_platform.metrics.store import DAY, Store, Trend
from home_platform.notify.rules import Rule, loaded

WINDOW: Final = timedelta(days=7)
DAYS: Final = 3
HORIZON: Final = 14.0
RESEND: Final = timedelta(hours=24)
EVERY: Final = timedelta(hours=1)
SERVICE: Final = "metrics"
TITLE: Final = "The card is filling"
UNKNOWN: Final = f"no forecast before {DAYS} days of samples"
STEADY: Final = "not filling at this rate"

log: Final = get_logger("home_platform.metrics")


@dataclass(frozen=True, slots=True)
class Forecast:
    trend: Trend
    days: float | None

    @property
    def filling(self) -> bool:
        return self.days is not None and self.days <= HORIZON

    def __str__(self) -> str:
        if self.days is None:
            return STEADY
        if self.days < 1:
            return "under a day left at this rate"
        whole = round(self.days)
        return f"about {whole} day{'' if whole == 1 else 's'} left at this rate"


def forecast(trend: Trend | None) -> Forecast | None:
    if trend is None or trend.days < DAYS:
        return None
    if trend.slope >= 0:
        return Forecast(trend, None)
    limit = trend.total * (1 - EXHAUSTED)
    seconds = max(0.0, (limit - trend.free) / trend.slope)
    return Forecast(trend, seconds / DAY.total_seconds())


def outlook(current: Forecast | None) -> str:
    return UNKNOWN if current is None else str(current)


def notification(current: Forecast) -> Notification:
    return Notification(
        service=SERVICE,
        severity=Severity.WARNING,
        title=TITLE,
        body=f"{str(current).capitalize()}, until the card is {EXHAUSTED:.0%} full.",
        at=current.trend.at,
    )


@dataclass(frozen=True, slots=True)
class Alarm:
    store: Store
    bus: Bus
    rules: Path
    every: float = EVERY.total_seconds()

    async def check(self) -> Forecast | None:
        try:
            current = forecast(self.store.trend(WINDOW))
            if current is None or not current.filling:
                return current
            sent = self.store.sent()
        except sqlite3.Error as error:
            log.error("the storage forecast could not be read", reason=str(error))
            return None
        if not loaded(self.rules).permits(Rule.STORAGE_FORECAST):
            return current
        if sent is not None and current.trend.at - sent < RESEND:
            return current
        await self.bus.publish(telegram_notification(), notification(current))
        self.store.mark(current.trend.at)
        log.warning(Marker.CARD_FILLING, forecast=str(current))
        return current

    async def run(self, stop: asyncio.Event) -> None:
        while not stop.is_set():
            try:
                await self.check()
            except (BusError, sqlite3.Error) as error:
                log.error("the storage forecast could not be sent", error=str(error))
            with suppress(TimeoutError):
                await asyncio.wait_for(stop.wait(), self.every)
