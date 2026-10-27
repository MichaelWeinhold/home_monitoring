import sqlite3
from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime, time, timedelta
from pathlib import Path
from typing import Final

from pydantic import ValidationError

from home_platform.boots import ledger
from home_platform.boots.ledger import WORDS, Ledger, LedgerError, Reason, Row, logs
from home_platform.capabilities import Capability, CapabilityError, require
from home_platform.metrics import store
from home_platform.metrics.store import Store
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
ANCHOR: Final = "by the clock anchor, give or take a few minutes"
SERIES: Final = "by the last metrics sample, up to a quarter of an hour early"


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
class Off:
    elapsed: timedelta
    alive: datetime
    bound: str | None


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


def off(boots: Ledger, row: Row, sampled: Mapping[str, datetime]) -> Off | None:
    if row.predecessor is None or row.started is None:
        return None
    before = boots.find(row.predecessor)
    ended = None if before is None else before.ended
    if ended is not None and ended.exact:
        return Off(row.started - ended.at, ended.at, None)
    bounds = [] if ended is None else [(ended.at, ANCHOR)]
    if (last := sampled.get(row.predecessor)) is not None:
        bounds.append((last, SERIES))
    if not bounds:
        return None
    alive, bound = max(bounds, key=lambda each: each[0])
    return Off(row.started - alive, alive, bound)


def spent(gap: Off | None) -> str | None:
    if gap is None:
        return None
    elapsed = duration(gap.elapsed)
    if gap.bound is None:
        return f"off for {elapsed}"
    alive = gap.alive.astimezone().strftime("%H:%M:%S")
    return f"off for at least {elapsed} — last alive {alive} {gap.bound}"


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


def shown(boots: Ledger, row: Row, archive: Path, sampled: Mapping[str, datetime]) -> Boot:
    pruned = row.reason is not Reason.RUNNING and logs(row, archive) is None
    chosen = None if pruned else window(row)
    return Boot(
        identity=row.boot,
        reason=sentence(row),
        started=row.started,
        uptime=row.uptime,
        gap=spent(off(boots, row, sampled)),
        query=None if chosen is None else chosen.query(),
        pruned=pruned,
    )


class Boots:
    def __init__(
        self,
        profile: Profile,
        archive: Path | None = None,
        file: Path | None = None,
        metrics: Path | None = None,
    ) -> None:
        self.profile = profile
        self._archive = archive or layout(profile).journal
        self._file = file or ledger.path(profile)
        self._store = Store(metrics or store.path(profile))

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
        sampled = self._sampled()
        return Section(
            tuple(shown(recorded, row, self._archive, sampled) for row in reversed(recorded.rows))
        )

    def _sampled(self) -> dict[str, datetime]:
        try:
            return self._store.latest()
        except sqlite3.Error:
            return {}
