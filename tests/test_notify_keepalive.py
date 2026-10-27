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


@pytest.mark.parametrize(
    ("dies_after", "healthy", "beats"),
    [
        pytest.param(None, True, 3, id="beats while the loop runs and stops cleanly"),
        pytest.param(2, False, 2, id="a dead loop stops the beat and reports failure"),
    ],
)
async def test_the_beat_follows_the_bus_loop(
    monkeypatch: pytest.MonkeyPatch, dies_after: int | None, healthy: bool, beats: int
) -> None:
    monkeypatch.setattr(notifier, "TICK", 0.0)
    stop = asyncio.Event()
    bus = Loop(running=True)
    keepalive = Counted(stop, bus, dies_after)

    assert await watched(bus, stop, keepalive) is healthy
    assert keepalive.beats == beats
