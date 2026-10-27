from dataclasses import dataclass
from datetime import datetime, time, timedelta
from pathlib import Path
from typing import Final

from pydantic import ValidationError

from home_platform.boots import ledger
from home_platform.boots.ledger import WORDS, Gap, Ledger, LedgerError, Reason, Row, logs
from home_platform.capabilities import Capability, CapabilityError, require
from home_platform.profile import Profile, layout
from home_platform.ui.journal import Filter
from home_platform.ui.monitor import duration

DEVELOPMENT: Final = (
    "no boot history — the journal archive is not available on the development profile"
)
EMPTY: Final = "no boot has been recorded yet"
UNEXPLAINED: Final = "unexplained"
NO_SHUTDOWN: Final = "no shutdown record"
NO_ARCHIVE: Final = "no archive"
NO_CLOCK: Final = "the clock evidence for that boot is gone"
MINUTE: Final = timedelta(minutes=1)
DAY: Final = timedelta(days=1)


@dataclass(frozen=True, slots=True)
class Boot:
    identity: str
    reason: str
    started: datetime | None
    uptime: timedelta | None
    gap: str | None
    query: str | None
    pruned: bool


@dataclass(frozen=True, slots=True)
class Section:
    rows: tuple[Boot, ...] = ()
    note: str | None = None


def listed(parts: tuple[str, ...]) -> str:
    if len(parts) < 2:
        return "".join(parts)
    return f"{', '.join(parts[:-1])}{',' if len(parts) > 2 else ''} and {parts[-1]}"


def missing(row: Row) -> tuple[str, ...]:
    absent = [NO_SHUTDOWN] if row.shutdown is None else []
    if row.evidence is not None:
        if not row.evidence.archive:
            absent.append(NO_ARCHIVE)
        if row.evidence.clock.rtc is None and row.evidence.clock.anchor is None:
            absent.append(NO_CLOCK)
    return tuple(absent)


def sentence(row: Row) -> str:
    absent = missing(row) if row.reason is Reason.UNEXPLAINED else ()
    return f"{UNEXPLAINED} — {listed(absent)}" if absent else WORDS[row.reason]


def spent(gap: Gap | None) -> str | None:
    if gap is None:
        return None
    off = duration(gap.off)
    if gap.end.exact:
        return f"off for {off}"
    alive = gap.end.at.astimezone().strftime("%H:%M:%S")
    return f"off for at least {off} — last alive {alive}, give or take a few minutes"


def floored(at: datetime) -> datetime:
    return at.replace(second=0, microsecond=0)


def ceiled(at: datetime) -> datetime:
    floor = floored(at)
    return floor if floor == at else floor + MINUTE


def ending(at: datetime) -> dict[str, object]:
    end = ceiled(at.astimezone())
    if end.time() == time.min:
        return {"last": (end - DAY).date()}
    return {"last": end.date(), "end": end.time()}


def window(row: Row) -> Filter | None:
    if row.started is None:
        return None
    start = floored(row.started.astimezone())
    opened: dict[str, object] = {"first": start.date(), "start": start.time()}
    if row.reason is Reason.RUNNING:
        closed: dict[str, object] = {}
    elif row.ended is None:
        return None
    else:
        closed = ending(row.ended.at)
    try:
        return Filter.model_validate(opened | closed)
    except ValidationError:
        return None


def shown(boots: Ledger, row: Row, archive: Path) -> Boot:
    pruned = row.reason is not Reason.RUNNING and logs(row, archive) is None
    chosen = None if pruned else window(row)
    return Boot(
        identity=row.boot,
        reason=sentence(row),
        started=row.started,
        uptime=row.uptime,
        gap=spent(boots.gap(row)),
        query=None if chosen is None else chosen.query(),
        pruned=pruned,
    )


class Boots:
    def __init__(
        self, profile: Profile, archive: Path | None = None, file: Path | None = None
    ) -> None:
        self.profile = profile
        self._archive = archive or layout(profile).journal
        self._file = file or ledger.path(profile)

    def section(self) -> Section:
        try:
            require(Capability.SYSTEMD, self.profile)
            recorded = ledger.read(self._file)
        except CapabilityError:
            return Section(note=DEVELOPMENT)
        except LedgerError as error:
            return Section(note=f"the boot history could not be read: {error}")
        if not recorded.rows:
            return Section(note=EMPTY)
        return Section(
            tuple(shown(recorded, row, self._archive) for row in reversed(recorded.rows))
        )
