import asyncio
from collections.abc import Callable
from contextlib import suppress
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Final, Protocol, Self

from home_platform import clock, host
from home_platform.capabilities import Capability, CapabilityError, require
from home_platform.logging import get_logger
from home_platform.metrics.store import DAY, INTERVAL, Readings, Sample, Store
from home_platform.profile import Profile
from home_platform.readiness import Keepalive

BATCH: Final = 15
SERVICE: Final = "metrics"
UNIT: Final = "platform-metrics.service"

log: Final = get_logger("home_platform.metrics")


class Host(Protocol):
    def boot(self) -> str: ...

    def synchronised(self) -> bool: ...

    def readings(self) -> Readings: ...


def reading[T](read: Callable[[], T]) -> T | None:
    try:
        return read()
    except CapabilityError as error:
        log.debug("a reading was missing", reason=str(error))
        return None


@dataclass(frozen=True, slots=True)
class Pi:
    profile: Profile
    state: Path

    def boot(self) -> str:
        return host.boot(self.profile)

    def synchronised(self) -> bool:
        return clock.synchronised(self.profile)

    def readings(self) -> Readings:
        return Readings(
            temperature=reading(lambda: host.temperature(self.profile)),
            memory=reading(lambda: host.memory(self.profile)),
            storage=reading(lambda: host.storage(self.profile, self.state)),
            load=reading(lambda: host.load(self.profile).one),
            fan=reading(lambda: host.fan(self.profile)),
        )


def now_utc() -> datetime:
    return datetime.now(UTC)


@dataclass(slots=True)
class Sampler:
    store: Store
    host: Host
    boot: str
    pruned: datetime
    clock: Callable[[], datetime] = now_utc
    batch: int = BATCH
    interval: float = INTERVAL.total_seconds()
    synchronised: bool = False
    pending: list[Sample] = field(default_factory=list)
    keepalive: Keepalive = field(default_factory=Keepalive)

    @classmethod
    def started(
        cls, profile: Profile, store: Store, host: Host, clock: Callable[[], datetime] = now_utc
    ) -> Self:
        require(Capability.PI_HARDWARE, profile)
        now = clock()
        sampler = cls(store, host, host.boot(), now, clock)
        dropped = store.prune(now)
        log.info("the metrics series is open", boot=sampler.boot, dropped=dropped)
        return sampler

    def tick(self) -> Sample | None:
        now = self.clock()
        if now - self.pruned >= DAY:
            self.commit()
            self.pruned = now
            log.info("the metrics series was pruned", dropped=self.store.prune(now))
        if not self._synchronised():
            return None
        sample = Sample(now, self.boot, self.host.readings())
        self.pending.append(sample)
        if len(self.pending) >= self.batch:
            self.commit()
        return sample

    def commit(self) -> None:
        if not self.pending:
            return
        self.store.append(self.pending)
        self.pending.clear()

    async def run(self, stop: asyncio.Event) -> None:
        try:
            while not stop.is_set():
                self.tick()
                self.keepalive.beat()
                with suppress(TimeoutError):
                    await asyncio.wait_for(stop.wait(), self.interval)
        finally:
            self.commit()

    def _synchronised(self) -> bool:
        if self.synchronised:
            return True
        try:
            self.synchronised = self.host.synchronised()
        except CapabilityError as error:
            log.warning("the clock could not be asked", reason=str(error))
            return False
        if not self.synchronised:
            log.info("waiting for the clock before sampling")
        return self.synchronised
