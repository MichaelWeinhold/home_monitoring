from dataclasses import dataclass
from datetime import datetime, time
from pathlib import Path
from typing import Final
from urllib.parse import parse_qs

from pydantic import ValidationError

from home_platform.sleep.schedule import MARGIN, Schedule, loaded, send_at, write
from home_platform.validation import complaints

ENABLED: Final = "enabled"
DAY: Final = "day"
START: Final = "start"
END: Final = "end"
FIELDS: Final = frozenset({ENABLED, DAY, START, END})
URLENCODED: Final = "application/x-www-form-urlencoded"
LIMIT: Final = 4096


class PowerError(RuntimeError):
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


def one(fields: dict[str, list[str]], key: str) -> str:
    values = fields.get(key, [])
    if len(values) != 1:
        raise PowerError(f"{key} was given {'more than once' if values else 'not at all'}")
    return values[0]


def submitted(content_type: str, body: bytes) -> Schedule:
    if content_type.partition(";")[0].strip() != URLENCODED:
        raise PowerError("the form did not arrive as a form")
    if len(body) > LIMIT:
        raise PowerError("the form was larger than this page accepts")
    if not body:
        return Schedule()
    try:
        fields = parse_qs(body.decode("utf-8"), keep_blank_values=True, strict_parsing=True)
    except (UnicodeDecodeError, ValueError):
        raise PowerError("the form could not be read") from None
    unknown = sorted(set(fields) - FIELDS)
    if unknown:
        raise PowerError(f"the form carried a field this page does not take: {unknown[0]}")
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
