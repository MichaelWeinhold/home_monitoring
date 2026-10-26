import asyncio

import pytest

from home_platform.notify import __main__ as notifier
from home_platform.notify.__main__ import watched
from home_platform.readiness import Keepalive


class Loop:
    def __init__(self, running: bool) -> None:
        self.running = running


class Counted(Keepalive):
    def __init__(self, stop: asyncio.Event, bus: Loop, beats_before_death: int | None) -> None:
        super().__init__(limit=1.0)
        self.beats = 0
        self.stop = stop
        self.bus = bus
        self.beats_before_death = beats_before_death

    def beat(self) -> bool:
        self.beats += 1
        if self.beats == self.beats_before_death:
            self.bus.running = False
        if self.beats == 3 and self.beats_before_death is None:
            self.stop.set()
        return True


async def test_the_notifier_beats_while_its_bus_loop_runs_and_stops_cleanly(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(notifier, "TICK", 0.0)
    stop = asyncio.Event()
    bus = Loop(running=True)
    keepalive = Counted(stop, bus, None)

    assert await watched(bus, stop, keepalive) is True
    assert keepalive.beats == 3


async def test_a_dead_bus_loop_stops_the_beat_and_reports_failure(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(notifier, "TICK", 0.0)
    stop = asyncio.Event()
    bus = Loop(running=True)
    keepalive = Counted(stop, bus, 2)

    assert await watched(bus, stop, keepalive) is False
    assert keepalive.beats == 2
