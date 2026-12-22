from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path

from home_platform.bus.contracts import Notification, ServiceState, notification
from home_platform.bus.port import Bus
from home_platform.logging import get_logger
from home_platform.presence import announce
from home_platform.profile import Profile
from home_platform.updates.reader import Commands, Paths, read
from home_platform.updates.sent import Sent, SentError, SentMissingError, due
from home_platform.updates.sent import read as recalled
from home_platform.updates.sent import write as remember
from home_platform.updates.state import (
    SERVICE,
    Reading,
    UpdatesError,
    body_of,
    detail_of,
    now_utc,
    severity_of,
    title_of,
)


@dataclass(frozen=True, slots=True)
class UpdatesService:
    bus: Bus
    profile: Profile
    commands: Commands
    record: Path
    paths: Paths = field(default_factory=Paths)
    clock: Callable[[], datetime] = field(default=now_utc)

    async def tick(self) -> ServiceState:
        log = get_logger("home_platform.updates")
        try:
            reading = read(self.profile, self.commands, self.paths)
        except UpdatesError as error:
            log.error("the host could not be read", error=str(error))
            await announce(self.bus, SERVICE, ServiceState.DEGRADED, str(error))
            return ServiceState.DEGRADED
        now = self.clock()
        detail = detail_of(reading, now)
        await announce(self.bus, SERVICE, ServiceState.ONLINE, detail)
        reasons = frozenset(reading.reasons(now))
        last = self._last(now)
        if not reasons:
            log.info("nothing is due", detail=detail)
            if last is not None and not last.reasons:
                return ServiceState.ONLINE
            return self._remember(Sent(reasons=reasons, at=now))
        if last is not None and not due(reasons, last, now):
            log.info("what is due has not changed", since=last.at.isoformat(), detail=detail)
            return ServiceState.ONLINE
        await self._alert(reading, now)
        log.warning(
            "something is due", reasons=sorted(reason.value for reason in reasons), detail=detail
        )
        return self._remember(Sent(reasons=reasons, at=now))

    def _last(self, now: datetime) -> Sent | None:
        log = get_logger("home_platform.updates")
        try:
            return recalled(self.record, now)
        except SentMissingError as error:
            log.warning("no earlier alert is on record", reason=str(error))
        except SentError as error:
            log.warning("the earlier alert on record cannot be used", reason=str(error))
        return None

    def _remember(self, sent: Sent) -> ServiceState:
        log = get_logger("home_platform.updates")
        try:
            remember(self.record, sent)
        except SentError as error:
            log.error("the alert could not be recorded", error=str(error))
            return ServiceState.DEGRADED
        return ServiceState.ONLINE

    async def _alert(self, reading: Reading, now: datetime) -> None:
        reasons = reading.reasons(now)
        await self.bus.publish(
            notification(SERVICE),
            Notification(
                severity=severity_of(reasons),
                title=title_of(reasons),
                body=body_of(reading, reasons, now),
                at=now,
            ),
        )
