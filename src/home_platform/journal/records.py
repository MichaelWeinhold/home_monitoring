import json
import re
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from enum import IntEnum
from typing import Final

from home_platform import registry

UNITS: Final = tuple(
    unit.name for unit in registry.UNITS if unit.shipped and unit.name.endswith(".service")
)
FIELDS: Final = ("MESSAGE", "PRIORITY", "UNIT", "_SYSTEMD_UNIT")
MESSAGE_LIMIT: Final = 4096
EPOCH: Final = datetime(1970, 1, 1, tzinfo=UTC)
CURSOR: Final = re.compile(
    r"s=[0-9a-f]{32};i=[0-9a-f]{1,16};b=[0-9a-f]{32};"
    r"m=[0-9a-f]{1,16};t=[0-9a-f]{1,16};x=[0-9a-f]{1,16}"
)


class JournalError(RuntimeError):
    pass


class Priority(IntEnum):
    EMERGENCY = 0
    ALERT = 1
    CRITICAL = 2
    ERROR = 3
    WARNING = 4
    NOTICE = 5
    INFO = 6
    DEBUG = 7


@dataclass(frozen=True, slots=True)
class Entry:
    cursor: str
    at: datetime
    unit: str
    priority: Priority
    message: str


def cursor(value: str) -> str:
    if CURSOR.fullmatch(value) is None:
        raise JournalError("not a journal cursor")
    return value


def severity(value: object) -> Priority:
    if isinstance(value, Priority):
        return value
    if isinstance(value, str) and value.upper() in Priority.__members__:
        return Priority[value.upper()]
    raise ValueError("not a syslog level")


def text(value: object) -> str:
    if isinstance(value, str):
        return value
    if isinstance(value, list) and all(isinstance(item, int) for item in value):
        return bytes(item for item in value if isinstance(item, int)).decode(
            "utf-8", errors="replace"
        )
    if isinstance(value, list) and value:
        return text(value[0])
    return ""


def priority(value: object) -> Priority:
    raw = text(value)
    if raw.isdigit() and int(raw) in Priority._value2member_map_:
        return Priority(int(raw))
    return Priority.INFO


def timestamp(value: object) -> datetime:
    raw = text(value)
    if not raw.isdigit():
        raise JournalError("a record has no realtime timestamp")
    return EPOCH + timedelta(microseconds=int(raw))


def entry(line: bytes) -> Entry:
    try:
        record: object = json.loads(line)
    except ValueError:
        raise JournalError("journalctl wrote a line that is not JSON") from None
    if not isinstance(record, dict):
        raise JournalError("journalctl wrote a record that is not an object")
    return Entry(
        cursor=cursor(text(record.get("__CURSOR"))),
        at=timestamp(record.get("__REALTIME_TIMESTAMP")),
        unit=text(record.get("UNIT")) or text(record.get("_SYSTEMD_UNIT")),
        priority=priority(record.get("PRIORITY")),
        message=text(record.get("MESSAGE"))[:MESSAGE_LIMIT],
    )
