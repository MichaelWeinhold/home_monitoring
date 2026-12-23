from dataclasses import dataclass
from datetime import datetime, time
from pathlib import Path

from home_platform.sleep.schedule import MARGIN, Schedule, loaded, send_at, write


@dataclass(frozen=True, slots=True)
class Power:
    state: Path
    config: Path

    def current(self) -> Schedule:
        return loaded(self.state)

    def briefing(self) -> time:
        return send_at(self.config)

    def store(self, schedule: Schedule) -> None:
        write(self.state, schedule)


def refusal(schedule: Schedule, briefing: time) -> str | None:
    if not schedule.covers(briefing):
        return None
    sent = briefing.isoformat(timespec="minutes")
    margin = int(MARGIN.total_seconds()) // 60
    return (
        f"That window is in effect when the briefing is sent at {sent}, or ends less than "
        f"{margin} minutes before it. Move the end earlier or the start later."
    )


def now() -> datetime:
    return datetime.now()
