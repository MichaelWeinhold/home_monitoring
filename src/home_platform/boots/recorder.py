from collections.abc import Callable
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Final

from pydantic import ValidationError

from home_platform.boots import intent
from home_platform.boots.evidence import Host, Pi, Tail
from home_platform.boots.intent import Planned
from home_platform.boots.ledger import (
    Clock,
    End,
    Evidence,
    Intent,
    Ledger,
    LedgerError,
    Reason,
    Route,
    Row,
    Rtc,
    Shutdown,
    Source,
    UnreadableError,
    logs,
    path,
    read,
    set_aside,
    write,
)
from home_platform.capabilities import CapabilityError
from home_platform.journal.markers import Marker
from home_platform.logging import get_logger
from home_platform.profile import Profile, layout
from home_platform.validation import complaints

PLANNED: Final = frozenset({None, Route.HALT})

log: Final = get_logger("home_platform.boots")


def revised(row: Row, **changes: object) -> Row:
    return Row.model_validate(dict(row) | changes)


def reason(planned: bool, orderly: bool, rtc: Rtc | None) -> Reason:
    if planned:
        return Reason.SCHEDULED_HALT
    if orderly:
        return Reason.MAINS_OFF_AFTER_SHUTDOWN if rtc is Rtc.LOST else Reason.ORDERLY
    if rtc is Rtc.LOST:
        return Reason.POWER_LOSS
    if rtc is Rtc.HELD:
        return Reason.CRASH_OR_RESET
    return Reason.UNEXPLAINED


def ending(row: Row, archive: Tail | None, snapshot: Tail | None, clock: Clock) -> End | None:
    if archive is not None:
        return End(at=archive.end, source=Source.ARCHIVE)
    if row.shutdown is not None and row.shutdown.at is not None:
        return End(at=row.shutdown.at, source=Source.SHUTDOWN)
    bounds = [] if clock.anchor is None else [End(at=clock.anchor, source=Source.ANCHOR)]
    if snapshot is not None and row.shutdown is None:
        bounds.append(End(at=snapshot.end, source=Source.SNAPSHOT))
    return max(bounds, key=lambda bound: bound.at, default=None)


def lived(ended: End | None, started: datetime | None) -> timedelta | None:
    if ended is None or started is None or ended.at < started:
        return None
    return ended.at - started


def resolve(row: Row, found: Tail | None, clock: Clock) -> Row:
    archive = found if found is not None and found.route is not None else None
    snapshot = found if found is not None and archive is None else None
    route = None if archive is None else archive.route
    orderly = row.shutdown is not None or archive is not None
    planned = row.intent is not None and route in PLANNED
    ended = ending(row, archive, snapshot, clock)
    if archive is not None:
        start: datetime | None = archive.end - archive.uptime
    elif row.started is None and snapshot is not None:
        start = snapshot.end - snapshot.uptime
    else:
        start = row.started
    if archive is not None:
        uptime: timedelta | None = archive.uptime
    elif row.shutdown is not None:
        uptime = row.shutdown.uptime
    else:
        uptime = lived(ended, start)
    return revised(
        row,
        reason=reason(planned, orderly, clock.rtc),
        route=route,
        ended=ended,
        uptime=uptime,
        started=start,
        evidence=Evidence(archive=archive is not None, clock=clock),
    )


def settled(row: Row, directory: Path, host: Host, clock: Clock) -> Row:
    if row.reason is not Reason.RUNNING:
        return row
    archived = logs(row, directory)
    resolved = resolve(row, host.tail(archived) if archived else None, clock)
    log.info(Marker.BOOT_REASONED, boot=row.boot, reason=resolved.reason.value)
    return resolved


def kept(file: Path, host: Host) -> Ledger:
    try:
        return read(file)
    except UnreadableError as error:
        aside = set_aside(file, host.now())
        log.error(
            "the boot ledger could not be read, was set aside and started again",
            aside=aside.name,
            error=str(error),
        )
        return Ledger()


def current(ledger: Ledger, boot: str) -> Row:
    found = ledger.find(boot)
    if found is not None:
        return found
    last = ledger.last
    return Row(boot=boot, predecessor=None if last is None else last.boot)


def started(host: Host) -> datetime | None:
    return host.now() - host.uptime() if host.synchronised() else None


def planned(file: Path) -> Planned | None:
    try:
        return intent.read(file)
    except LedgerError as error:
        log.error("the halt intent could not be read and was ignored", error=str(error))
        return None


def attached(ledger: Ledger, found: Planned | None, boot: str) -> Ledger:
    if found is None or found.boot == boot:
        return ledger
    row = ledger.find(found.boot)
    if row is None or row.intent is not None or row.reason is not Reason.RUNNING:
        return ledger
    return ledger.put(revised(row, intent=found.intent))


def opened(file: Path, directory: Path, host: Host, intents: Path) -> Row:
    boot = host.booted()
    ledger = kept(file, host)
    found = ledger.find(boot)
    if found is not None:
        if found.intent is None:
            return found
        withdrawn = revised(found, intent=None)
        write(file, ledger.put(withdrawn))
        log.warning("a halt intent outlived its boot and was withdrawn", boot=boot)
        return withdrawn
    ledger = attached(ledger, planned(intents), boot)
    clock = host.clock()
    last = ledger.last
    for row in ledger.rows:
        ledger = ledger.put(settled(row, directory, host, clock if row is last else Clock()))
    row = Row(
        boot=boot,
        predecessor=None if last is None else last.boot,
        started=started(host),
        clock=clock,
    )
    write(file, ledger.put(row))
    return row


def shut(file: Path, host: Host) -> Row:
    boot = host.booted()
    ledger = kept(file, host)
    row = current(ledger, boot)
    at = host.now() if host.synchronised() else None
    uptime = host.uptime()
    closed = revised(
        row,
        shutdown=Shutdown(at=at, uptime=uptime),
        started=row.started or (None if at is None else at - uptime),
    )
    write(file, ledger.put(closed))
    return closed


def archived(file: Path, host: Host, done: bool) -> Row | None:
    boot = host.booted()
    ledger = kept(file, host)
    row = ledger.find(boot)
    if row is None or row.shutdown is None:
        log.warning("an archive was reported for a boot with no shutdown record", boot=boot)
        return None
    marked = revised(row, shutdown=row.shutdown.model_copy(update={"archived": done}))
    write(file, ledger.put(marked))
    return marked


def intended(file: Path, host: Host, wakes: datetime) -> Planned:
    found = Planned(
        boot=host.booted(), intent=Intent(at=host.now(), wakes=wakes.astimezone(UTC))
    )
    intent.write(file, found)
    return found


def stood(file: Path, host: Host) -> bool:
    withdrawn = intent.withdraw(file, host.booted())
    if withdrawn:
        log.warning("a halt intent outlived its boot and was withdrawn", boot=host.booted())
    return withdrawn


def boot(profile: Profile) -> Row:
    return opened(path(profile), layout(profile).journal, Pi(profile), intent.path(profile))


def shutdown(profile: Profile) -> Row:
    return shut(path(profile), Pi(profile))


def archive(profile: Profile, done: bool) -> Row | None:
    return archived(path(profile), Pi(profile), done)


def halting(profile: Profile, wakes: datetime) -> Planned:
    return intended(intent.path(profile), Pi(profile), wakes)


def staying(profile: Profile) -> bool:
    return stood(intent.path(profile), Pi(profile))


def recorded[T](write: Callable[[], T]) -> T | None:
    try:
        return write()
    except ValidationError as error:
        log.error("the boot ledger was not written", error=complaints(error))
    except (LedgerError, CapabilityError, OSError) as error:
        log.error("the boot ledger was not written", error=str(error))
    return None
