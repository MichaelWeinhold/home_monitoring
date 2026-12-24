from dataclasses import dataclass
from datetime import datetime, time
from pathlib import Path

from home_platform.sleep.schedule import MARGIN, Schedule, awake_at, loaded, spoken, write


@dataclass(frozen=True, slots=True)
class Power:
    state: Path
    config: Path

    def current(self) -> Schedule:
        return loaded(self.state)

    def awake(self) -> tuple[time, ...]:
        return awake_at(self.config)

    def store(self, schedule: Schedule) -> None:
        write(self.state, schedule)


def refusal(schedule: Schedule, awake: tuple[time, ...]) -> str | None:
    covered = schedule.covered(awake)
    if not covered:
        return None
    margin = int(MARGIN.total_seconds()) // 60
    return (
        f"That window is in effect at {spoken(covered)}, when [sleep] awake_at keeps the Pi "
        f"awake, or ends less than {margin} minutes before. Move the end earlier or the start "
        "later."
    )


def now() -> datetime:
    return datetime.now()
