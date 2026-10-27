from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import StrEnum
from typing import Final

from home_platform.bus.contracts import Severity

SERVICE: Final = "updates"
UNIT: Final = "platform-updates.service"
STALE_AFTER: Final = timedelta(days=35)


class UpdatesError(RuntimeError):
    pass


class Reason(StrEnum):
    SECURITY = "security updates are pending"
    STALE = "the last attended upgrade is too old"
    REBOOT = "a reboot is pending"
    FIRMWARE = "the bootloader is behind its release"


SEVERITIES: Final[dict[Reason, Severity]] = {
    Reason.SECURITY: Severity.CRITICAL,
    Reason.STALE: Severity.WARNING,
    Reason.REBOOT: Severity.WARNING,
    Reason.FIRMWARE: Severity.WARNING,
}

RANK: Final[dict[Severity, int]] = {
    Severity.INFO: 0,
    Severity.WARNING: 1,
    Severity.CRITICAL: 2,
}


@dataclass(frozen=True, slots=True)
class Pending:
    total: int
    security: int


@dataclass(frozen=True, slots=True)
class Kernel:
    running: str
    booting: str

    @property
    def reboot_pending(self) -> bool:
        return self.running != self.booting


@dataclass(frozen=True, slots=True)
class Firmware:
    current: datetime
    latest: datetime

    @property
    def behind(self) -> bool:
        return self.latest > self.current


@dataclass(frozen=True, slots=True)
class Reading:
    pending: Pending
    kernel: Kernel
    firmware: Firmware
    last_attended: datetime | None
    last_unattended: datetime | None
    flagged: bool

    @property
    def reboot_pending(self) -> bool:
        return self.flagged or self.kernel.reboot_pending

    def attended_age(self, now: datetime) -> timedelta | None:
        if self.last_attended is None:
            return None
        return now - self.last_attended

    def reasons(self, now: datetime) -> tuple[Reason, ...]:
        age = self.attended_age(now)
        found = [
            reason
            for reason, due in (
                (Reason.SECURITY, self.pending.security > 0),
                (Reason.STALE, age is None or age > STALE_AFTER),
                (Reason.REBOOT, self.reboot_pending),
                (Reason.FIRMWARE, self.firmware.behind),
            )
            if due
        ]
        return tuple(found)


def severity_of(reasons: tuple[Reason, ...]) -> Severity:
    if not reasons:
        return Severity.INFO
    return max((SEVERITIES[reason] for reason in reasons), key=lambda level: RANK[level])


def days(span: timedelta) -> int:
    return span.days


def detail_of(reading: Reading, now: datetime) -> str:
    age = reading.attended_age(now)
    attended = "never" if age is None else f"{days(age)} days ago"
    parts = [
        f"{reading.pending.total} pending",
        f"{reading.pending.security} security",
        f"attended {attended}",
    ]
    if reading.reboot_pending:
        parts.append(f"reboot pending for {reading.kernel.booting}")
    if reading.firmware.behind:
        current = reading.firmware.current.date()
        parts.append(f"bootloader {current} of {reading.firmware.latest.date()}")
    return ", ".join(parts)


def title_of(reasons: tuple[Reason, ...]) -> str:
    if len(reasons) == 1:
        return f"The Pi: {reasons[0].value}"
    return f"The Pi needs attention: {len(reasons)} things"


def body_of(reading: Reading, reasons: tuple[Reason, ...], now: datetime) -> str:
    lines = [reason.value for reason in reasons]
    lines.append(detail_of(reading, now))
    return "\n".join(lines)


def now_utc() -> datetime:
    return datetime.now(UTC)
