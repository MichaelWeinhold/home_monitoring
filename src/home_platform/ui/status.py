import asyncio
from collections.abc import AsyncIterator
from contextlib import suppress

from home_platform.bus.contracts import ALL_SERVICE_STATUS, SystemStatus
from home_platform.bus.port import Bus


class StatusBoard:
    def __init__(self) -> None:
        self._services: dict[str, SystemStatus] = {}
        self._unreachable: str | None = None
        self._version = 0
        self._closed = False
        self._changed = asyncio.Condition()

    async def start(self, bus: Bus) -> None:
        await bus.subscribe(ALL_SERVICE_STATUS, self.record)

    @property
    def unreachable(self) -> str | None:
        return self._unreachable

    async def link(self, unreachable: str | None) -> None:
        async with self._changed:
            self._unreachable = unreachable
            self._version += 1
            self._changed.notify_all()

    async def record(self, service: str, status: SystemStatus) -> None:
        async with self._changed:
            self._services[service] = status
            self._version += 1
            self._changed.notify_all()

    async def close(self) -> None:
        async with self._changed:
            self._closed = True
            self._changed.notify_all()

    def snapshot(self) -> dict[str, SystemStatus]:
        return {name: self._services[name] for name in sorted(self._services)}

    async def changes(self, every: float) -> AsyncIterator[dict[str, SystemStatus]]:
        seen = -1
        while True:
            async with self._changed:
                if self._version == seen and not self._closed:
                    with suppress(TimeoutError):
                        await asyncio.wait_for(self._changed.wait(), every)
                if self._closed:
                    return
                seen = self._version
                current = self.snapshot()
            yield current
