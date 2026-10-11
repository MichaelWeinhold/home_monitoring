from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import datetime

from home_platform.bus.contracts import Notification, ServiceState, telegram_notification
from home_platform.bus.port import Bus
from home_platform.logging import get_logger
from home_platform.presence import announce
from home_platform.profile import Profile
from home_platform.updates.reader import Commands, Paths, read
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
        reasons = reading.reasons(now)
        if not reasons:
            log.info("nothing is due", detail=detail)
            return ServiceState.ONLINE
        await self._alert(reading, now)
        log.warning("something is due", reasons=[reason.value for reason in reasons], detail=detail)
        return ServiceState.ONLINE

    async def _alert(self, reading: Reading, now: datetime) -> None:
        reasons = reading.reasons(now)
        await self.bus.publish(
            telegram_notification(),
            Notification(
                service=SERVICE,
                severity=severity_of(reasons),
                title=title_of(reasons),
                body=body_of(reading, reasons, now),
                at=now,
            ),
        )
