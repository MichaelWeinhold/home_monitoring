import sqlite3
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Final, Protocol

from pydantic import ValidationError

from home_platform.boots import ledger
from home_platform.boots.ledger import WORDS, Ledger, LedgerError, Reason, Row, Source, logs
from home_platform.boots.running import Pi
from home_platform.capabilities import Capability, CapabilityError, require
from home_platform.metrics import store
from home_platform.metrics.store import Store
from home_platform.profile import Profile, layout
from home_platform.ui.journal import Filter, ending, floored
from home_platform.ui.monitor import duration

DEVELOPMENT: Final = (
    "no boot history — the journal archive is not available on the development profile"
)
EMPTY: Final = "no boot has been recorded yet"
UNEXPLAINED: Final = "unexplained"
NO_SHUTDOWN: Final = "no shutdown record"
NO_ARCHIVE: Final = "no archive"
NO_CLOCK: Final = "the clock evidence for that boot is gone"
ANCHOR: Final = "by the clock anchor, give or take a few minutes"
SERIES: Final = "by the last metrics sample, up to a quarter of an hour early"
SNAPSHOT: Final = "by the last snapshot, up to four hours early"
BOUNDED: Final[dict[Source, str]] = {Source.ANCHOR: ANCHOR, Source.SNAPSHOT: SNAPSHOT}


@dataclass(frozen=True, slots=True)
class Alive:
    at: datetime
    bound: str | None


@dataclass(frozen=True, slots=True)
class Stretch:
    length: timedelta
    alive: Alive | None = None

    @property
    def bounded(self) -> bool:
        return self.alive is not None and self.alive.bound is not None


@dataclass(frozen=True, slots=True)
class Boot:
    identity: str
    reason: str
    started: datetime | None
    running: bool
    up: Stretch | None
    off: Stretch | None
    query: str | None
    pruned: bool
    snapshot: bool

    @property
    def uptime(self) -> str | None:
        if self.up is None:
            return None
        if self.up.alive is not None and self.up.bounded:
            return f"up for at least {duration(self.up.length)} — {last(self.up.alive)}"
        return duration(self.up.length)

    @property
    def gap(self) -> str | None:
        if self.off is None:
            return None
        if self.off.alive is not None and self.off.bounded:
            return f"off for at most {duration(self.off.length)} — {last(self.off.alive)}"
        return f"off for {duration(self.off.length)}"


@dataclass(frozen=True, slots=True)
class Now:
    boot: str
    uptime: timedelta
    started: datetime | None


@dataclass(frozen=True, slots=True)
class Section:
    rows: tuple[Boot, ...] = ()
    note: str | None = None


class Host(Protocol):
    def booted(self) -> str: ...

    def synchronised(self) -> bool: ...

    def uptime(self) -> timedelta: ...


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


def alive(row: Row | None, sampled: Mapping[str, datetime]) -> Alive | None:
    if row is None or row.reason is Reason.RUNNING:
        return None
    ended = row.ended
    if ended is not None and ended.exact:
        return Alive(ended.at, None)
    bounds = [] if ended is None else [(ended.at, BOUNDED[ended.source])]
    if (last := sampled.get(row.boot)) is not None:
        bounds.append((last, SERIES))
    if not bounds:
        return None
    at, bound = max(bounds, key=lambda each: each[0])
    return Alive(at, bound)


def last(end: Alive) -> str:
    return f"last alive {end.at.astimezone().strftime('%H:%M:%S')} {end.bound}"


def spent(before: Alive | None, started: datetime | None) -> Stretch | None:
    if before is None or started is None:
        return None
    return Stretch(started - before.at, before)


def lasted(row: Row, started: datetime | None, end: Alive | None) -> Stretch | None:
    if end is not None and end.bound is not None and started is not None:
        return Stretch(end.at - started, end)
    return None if row.uptime is None else Stretch(row.uptime)


def window(row: Row, started: datetime | None) -> Filter | None:
    if started is None:
        return None
    start = floored(started.astimezone())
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


def shown(
    boots: Ledger, row: Row, archive: Path, sampled: Mapping[str, datetime], now: Now | None
) -> Boot:
    current = (
        now if now is not None and row.reason is Reason.RUNNING and row.boot == now.boot else None
    )
    started = row.started or (None if current is None else current.started)
    resolved = row.reason is not Reason.RUNNING
    pruned = resolved and logs(row, archive) is None
    chosen = None if pruned else window(row, started)
    before = None if row.predecessor is None else boots.find(row.predecessor)
    return Boot(
        identity=row.boot,
        reason=sentence(row),
        started=started,
        running=not resolved,
        up=Stretch(current.uptime) if current else lasted(row, started, alive(row, sampled)),
        off=spent(alive(before, sampled), started),
        query=None if chosen is None else chosen.query(),
        pruned=pruned,
        snapshot=resolved and not pruned and row.evidence is not None and not row.evidence.archive,
    )


def utcnow() -> datetime:
    return datetime.now(UTC)


class Boots:
    def __init__(
        self,
        profile: Profile,
        archive: Path | None = None,
        file: Path | None = None,
        metrics: Path | None = None,
        host: Host | None = None,
        clock: Callable[[], datetime] = utcnow,
    ) -> None:
        self.profile = profile
        self._host = host or Pi(profile)
        self._clock = clock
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
        now = self._now()
        return Section(
            tuple(
                shown(recorded, row, self._archive, sampled, now) for row in reversed(recorded.rows)
            )
        )

    def _now(self) -> Now | None:
        at = self._clock()
        try:
            boot, up = self._host.booted(), self._host.uptime()
        except CapabilityError:
            return None
        try:
            started = at - up if self._host.synchronised() else None
        except CapabilityError:
            started = None
        return Now(boot, up, started)

    def _sampled(self) -> dict[str, datetime]:
        try:
            return self._store.latest()
        except sqlite3.Error:
            return {}
