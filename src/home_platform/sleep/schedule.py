import json
import tomllib
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from enum import StrEnum
from pathlib import Path
from typing import Final, Self

from pydantic import BaseModel, ConfigDict, Field, ValidationError, field_validator, model_validator

from home_platform.logging import get_logger
from home_platform.profile import Profile, layout
from home_platform.registry import UI_UNIT
from home_platform.validation import complaints

FILENAME: Final = "sleep-schedule.json"
MARGIN: Final = timedelta(minutes=10)
LEAD: Final = timedelta(minutes=5)
TICK: Final = timedelta(minutes=1)
SHORTEST: Final = LEAD + TICK
DAY: Final = timedelta(days=1)

log: Final = get_logger("home_platform.sleep")


class ScheduleError(RuntimeError):
    pass


class ScheduleMissingError(ScheduleError):
    pass


class Weekday(StrEnum):
    MONDAY = "monday"
    TUESDAY = "tuesday"
    WEDNESDAY = "wednesday"
    THURSDAY = "thursday"
    FRIDAY = "friday"
    SATURDAY = "saturday"
    SUNDAY = "sunday"


WEEKDAYS: Final = tuple(Weekday)


class Change(StrEnum):
    SLEEP = "sleep"
    WAKE = "wake"


@dataclass(frozen=True, slots=True)
class Transition:
    change: Change
    at: datetime


def minutes(moment: time) -> timedelta:
    return timedelta(hours=moment.hour, minutes=moment.minute)


class Window(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    days: tuple[Weekday, ...] = Field(min_length=1)
    start: time
    end: time

    @field_validator("days")
    @classmethod
    def distinct(cls, value: tuple[Weekday, ...]) -> tuple[Weekday, ...]:
        if len(set(value)) != len(value):
            raise ValueError("names a weekday twice")
        return tuple(day for day in WEEKDAYS if day in value)

    @field_validator("start", "end")
    @classmethod
    def local_minute(cls, value: time) -> time:
        if value.tzinfo is not None or value.second or value.microsecond:
            raise ValueError("is a local time of day, to the minute")
        return value

    @model_validator(mode="after")
    def spans_time(self) -> Self:
        if self.length < SHORTEST:
            raise ValueError(f"lasts less than {SHORTEST.seconds // 60} minutes")
        return self

    @property
    def length(self) -> timedelta:
        return (minutes(self.end) - minutes(self.start)) % DAY

    def begins_on(self, day: date) -> bool:
        return WEEKDAYS[day.weekday()] in self.days

    def wake_at(self, now: datetime) -> datetime | None:
        for offset in (timedelta(), DAY):
            day = now.date() - offset
            if not self.begins_on(day):
                continue
            begins = datetime.combine(day, self.start, tzinfo=now.tzinfo)
            closes = day if self.end > self.start else day + DAY
            wakes = datetime.combine(closes, self.end, tzinfo=now.tzinfo)
            if begins <= now < wakes:
                return wakes
        return None

    def covers(self, send_at: time) -> bool:
        return (minutes(send_at) - minutes(self.start)) % DAY < self.length + MARGIN

    def next_start(self, now: datetime) -> datetime | None:
        for offset in range(len(WEEKDAYS) + 1):
            day = now.date() + offset * DAY
            if not self.begins_on(day):
                continue
            begins = datetime.combine(day, self.start, tzinfo=now.tzinfo)
            if begins > now:
                return begins
        return None


class Schedule(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    sleep: Window | None = None

    def wake_at(self, now: datetime) -> datetime | None:
        return None if self.sleep is None else self.sleep.wake_at(now)

    def covers(self, send_at: time) -> bool:
        return self.sleep is not None and self.sleep.covers(send_at)

    def next_transition(self, now: datetime) -> Transition | None:
        if self.sleep is None:
            return None
        wakes = self.sleep.wake_at(now)
        if wakes is not None:
            return Transition(Change.WAKE, wakes)
        begins = self.sleep.next_start(now)
        return None if begins is None else Transition(Change.SLEEP, begins)


def path(profile: Profile) -> Path:
    return layout(profile).state(UI_UNIT) / FILENAME


def read(file: Path) -> Schedule:
    try:
        document = json.loads(file.read_text(encoding="utf-8"))
    except FileNotFoundError as error:
        raise ScheduleMissingError(f"{file} does not exist") from error
    except (OSError, UnicodeDecodeError) as error:
        raise ScheduleError(f"{file} could not be read: {error}") from error
    except json.JSONDecodeError as error:
        raise ScheduleError(f"{file} is not JSON: {error.msg}") from error
    try:
        return Schedule.model_validate(document)
    except ValidationError as error:
        raise ScheduleError(f"{file} was refused: {complaints(error)}") from error


def loaded(file: Path) -> Schedule:
    try:
        return read(file)
    except ScheduleError as error:
        log.info("no sleep schedule is in effect", reason=str(error))
        return Schedule()


def load(profile: Profile) -> Schedule:
    return loaded(path(profile))


def stored(profile: Profile) -> Schedule | ScheduleError:
    try:
        return read(path(profile))
    except ScheduleMissingError:
        return Schedule()
    except ScheduleError as error:
        return error


def write(file: Path, schedule: Schedule) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    staged = file.with_name(f"{file.name}.new")
    staged.write_text(f"{schedule.model_dump_json(indent=2)}\n", encoding="utf-8")
    staged.replace(file)


def save(profile: Profile, schedule: Schedule) -> None:
    write(path(profile), schedule)


class SendTime(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    send_at: time


def send_at(file: Path) -> time:
    try:
        document = tomllib.loads(file.read_bytes().decode("utf-8-sig"))
    except (OSError, UnicodeDecodeError) as error:
        raise ScheduleError(f"{file} could not be read for the briefing time: {error}") from error
    except tomllib.TOMLDecodeError as error:
        raise ScheduleError(f"{file} is not valid TOML: {error}") from error
    section = document.get("briefing")
    given = section.get("send_at") if isinstance(section, dict) else None
    try:
        return SendTime.model_validate({"send_at": given}).send_at
    except ValidationError as error:
        raise ScheduleError(f"{file} has no usable [briefing] send_at") from error
