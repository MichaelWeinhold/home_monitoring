import json
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Final, Protocol

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from home_platform import clock, host
from home_platform.boots import ledger
from home_platform.boots.ledger import IDENTITY, WORDS, Gap, LedgerError, Reason, Row
from home_platform.bus.contracts import Notification, Severity
from home_platform.capabilities import CapabilityError
from home_platform.logging import get_logger
from home_platform.notify.rules import Rule
from home_platform.profile import Profile, layout
from home_platform.registry import SENTINEL_UNIT
from home_platform.validation import complaints

FILENAME: Final = "sentinel-boot.json"
RULES: Final = {
    Reason.CRASH_OR_RESET: Rule.BOOT_UNEXPECTED,
    Reason.POWER_LOSS: Rule.BOOT_POWER_LOSS,
}
ALERTED: Final = frozenset(RULES)
PATIENCE: Final = timedelta(minutes=15)

log: Final = get_logger("home_platform.sentinel")


class Host(Protocol):
    def synchronised(self) -> bool: ...

    def uptime(self) -> timedelta: ...


@dataclass(frozen=True, slots=True)
class Pi:
    profile: Profile

    def synchronised(self) -> bool:
        return clock.synchronised(self.profile)

    def uptime(self) -> timedelta:
        return host.uptime(self.profile)


@dataclass(frozen=True, slots=True)
class Alert:
    rule: Rule
    message: Notification


class WaitingError(Exception):
    pass


class Reported(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    boot: str = Field(pattern=IDENTITY)


def path(profile: Profile) -> Path:
    return layout(profile).state(SENTINEL_UNIT) / FILENAME


def reported(file: Path) -> str | None:
    try:
        return Reported.model_validate(json.loads(file.read_text(encoding="utf-8"))).boot
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        log.error("the reported boot could not be read", reason=str(error))
    except ValidationError as error:
        log.error("the reported boot was refused", reason=complaints(error))
    return None


def remember(file: Path, boot: str) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    staged = file.with_name(f"{file.name}.new")
    staged.write_text(f"{Reported(boot=boot).model_dump_json(indent=2)}\n", encoding="utf-8")
    staged.replace(file)


def spoken(span: timedelta) -> str:
    minutes = max(int(span.total_seconds()) // 60, 0)
    if minutes < 60:
        return f"{minutes} minutes"
    return f"{minutes // 60} h {minutes % 60} min"


def off(gap: Gap | None) -> str:
    if gap is None:
        return "How long it was off is not known."
    bound = "" if gap.end.exact else "at most "
    return f"It was off for {bound}{spoken(gap.off)}."


def alert(reason: Reason, gap: Gap | None, now: datetime) -> Alert:
    rule = RULES[reason]
    return Alert(
        rule,
        Notification(
            severity=Severity.WARNING,
            title=rule.label,
            body=f"The boot before this one ended in {WORDS[reason]}. {off(gap)} "
            "/monitor marks the gap it left.",
            at=now,
        ),
    )


@dataclass(slots=True)
class Boots:
    source: Path
    state: Path
    host: Host
    settled: bool = False

    def observe(self, boot: str, now: datetime) -> list[Alert]:
        if self.settled:
            return []
        if reported(self.state) == boot:
            self.settled = True
            return []
        try:
            boots = ledger.read(self.source)
        except LedgerError as error:
            log.error("the boot ledger could not be read", reason=str(error))
            self.settled = True
            return []
        row = boots.find(boot)
        if row is None:
            return []
        reason = boots.cause(row)
        try:
            started = self._started(row, now) if reason in ALERTED else None
        except WaitingError:
            return []
        remember(self.state, boot)
        self.settled = True
        log.info("the previous boot was resolved", reason=reason.value)
        return [alert(reason, boots.gap(row, started), now)] if reason in ALERTED else []

    def _started(self, row: Row, now: datetime) -> datetime | None:
        if row.started is not None:
            return row.started
        try:
            up = self.host.uptime()
        except CapabilityError as error:
            log.error("the uptime could not be read", reason=str(error))
            return None
        if self._synchronised():
            return now - up
        if up < PATIENCE:
            raise WaitingError
        log.warning("the clock is still not synchronised, so the time off is not known")
        return None

    def _synchronised(self) -> bool:
        try:
            return self.host.synchronised()
        except CapabilityError as error:
            log.error("the clock could not be asked whether it is synchronised", reason=str(error))
            return False
