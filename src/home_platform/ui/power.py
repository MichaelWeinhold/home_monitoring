from dataclasses import dataclass
from datetime import datetime, time
from pathlib import Path
from typing import Final

from pydantic import ValidationError

from home_platform.sleep.schedule import MARGIN, Schedule, loaded, send_at, write
from home_platform.ui.forms import FormError, one, parsed
from home_platform.validation import complaints

ENABLED: Final = "enabled"
DAY: Final = "day"
START: Final = "start"
END: Final = "end"
FIELDS: Final = frozenset({ENABLED, DAY, START, END})


class PowerError(FormError):
    pass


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


def submitted(content_type: str, body: bytes) -> Schedule:
    fields = parsed(content_type, body, FIELDS)
    if ENABLED not in fields:
        return Schedule()
    window = {
        "days": tuple(fields.get(DAY, [])),
        "start": one(fields, START),
        "end": one(fields, END),
    }
    try:
        return Schedule.model_validate({"sleep": window})
    except ValidationError as error:
        raise PowerError(complaints(error).replace("sleep.", "")) from error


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
