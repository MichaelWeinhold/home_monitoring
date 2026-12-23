import sqlite3
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Final, Protocol
from urllib.parse import parse_qs

from home_platform.audit import NOBODY, Audit, Result
from home_platform.bus.contracts import Notification, Severity
from home_platform.bus.topics import BusError
from home_platform.capabilities import CapabilityError
from home_platform.journal.markers import Marker
from home_platform.logging import get_logger
from home_platform.registry import BY_NAME, Unit
from home_platform.systemd import UnitError
from home_platform.ui.forms import LIMIT, URLENCODED
from home_platform.ui.identity import Caller
from home_platform.ui.units import Units

VERBS: Final = frozenset({"start", "stop", "restart"})
FIELDS: Final = frozenset({"unit", "verb"})
UNKNOWN: Final = "unknown"
OFFERED: Final = "that unit does not offer that verb"
UNRECORDED: Final = "the audit could not record the request, so nothing was done"


class ControlError(RuntimeError):
    pass


class AuditError(RuntimeError):
    pass


class Announcer(Protocol):
    async def notify(self, notification: Notification) -> None: ...


def requested(content_type: str, body: bytes) -> tuple[Unit, str]:
    if content_type.partition(";")[0].strip() != URLENCODED or len(body) > LIMIT:
        raise ControlError("not a unit control form")
    try:
        fields = parse_qs(body.decode("utf-8"), strict_parsing=True)
    except (UnicodeDecodeError, ValueError):
        raise ControlError("not a unit control form") from None
    if set(fields) != FIELDS or any(len(values) != 1 for values in fields.values()):
        raise ControlError("not a unit control form")
    unit = BY_NAME.get(fields["unit"][0])
    verb = fields["verb"][0]
    if unit is None or verb not in VERBS:
        raise ControlError("not a registered unit and verb")
    return unit, verb


def severity(verb: str, result: Result) -> Severity:
    if result is Result.DONE and verb != "stop":
        return Severity.INFO
    return Severity.WARNING


@dataclass(frozen=True, slots=True)
class Outcome:
    result: Result
    reason: str = ""
    state: str = UNKNOWN
    recorded: bool = True


@dataclass(frozen=True, slots=True)
class Controller:
    units: Units
    audit: Audit
    announcer: Announcer

    async def perform(self, login: str | None, unit: Unit, verb: str, same_site: bool) -> Outcome:
        log = get_logger("home_platform.ui")
        try:
            entry = self.audit.request(login, unit.name, verb)
        except sqlite3.Error as error:
            log.error("the request was not recorded", unit=unit.name, verb=verb, error=str(error))
            raise AuditError(UNRECORDED) from None
        if login is None or not same_site or verb not in unit.verbs:
            recorded = self.record(entry, Result.REFUSED, None, "")
            log.warning(
                Marker.UNIT_CONTROL_REFUSED, login=login or NOBODY, unit=unit.name, verb=verb
            )
            await self.announce(login, unit, verb, Result.REFUSED, UNKNOWN)
            said = Caller(login, same_site).refusal or OFFERED
            return Outcome(Result.REFUSED, said, recorded=recorded)
        try:
            status, reason = await self.units.act(unit.name, verb)
        except CapabilityError:
            self.record(entry, Result.FAILED, None, "")
            raise
        state = await self.state(unit.name)
        result = Result.DONE if status == 0 else Result.FAILED
        recorded = self.record(entry, result, status, state)
        log.info(
            Marker.UNIT_CONTROL,
            login=login,
            unit=unit.name,
            verb=verb,
            result=result.value,
            status=status,
            state=state,
            reason=reason,
        )
        await self.announce(login, unit, verb, result, state)
        return Outcome(result, reason, state, recorded)

    def record(self, entry: int, result: Result, status: int | None, state: str) -> bool:
        try:
            self.audit.outcome(entry, result, status, state)
        except sqlite3.Error as error:
            get_logger("home_platform.ui").error(
                "the outcome was not recorded", request=entry, error=str(error)
            )
            return False
        return True

    async def state(self, name: str) -> str:
        try:
            observed = await self.units.observe()
        except (CapabilityError, UnitError):
            return UNKNOWN
        seen = observed.get(name)
        return UNKNOWN if seen is None else seen.active

    async def announce(
        self, login: str | None, unit: Unit, verb: str, result: Result, state: str
    ) -> None:
        notification = Notification(
            severity=severity(verb, result),
            title=f"{verb} {unit.name}: {result.value}",
            body=f"Asked by {login or NOBODY} from the platform UI. systemd now reads {state}.",
            at=datetime.now(UTC),
        )
        try:
            await self.announcer.notify(notification)
        except BusError as error:
            get_logger("home_platform.ui").warning("the action was not announced", error=str(error))
