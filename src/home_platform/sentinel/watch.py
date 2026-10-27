import re
from collections import deque
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from typing import Final

from home_platform.bus.contracts import Notification, Severity
from home_platform.journal.records import Entry, Priority

SERVICE: Final = "sentinel"
UNIT: Final = "platform-sentinel.service"
KERNEL: Final = "kernel"
REPEAT: Final = timedelta(minutes=15)
CAP: Final = 10
CAP_WINDOW: Final = timedelta(minutes=10)
TITLE_LIMIT: Final = 200
DIGITS: Final = re.compile(r"\d+")
QUIET: Final = frozenset({"platform-sentinel.service", "platform-notifier.service"})

type Key = tuple[str, str]


@dataclass(frozen=True, slots=True)
class Levels:
    level: Priority

    def flags(self) -> list[str]:
        return ["-p", f"{Priority.EMERGENCY}..{self.level}"]


def source(record: Entry) -> str:
    return record.unit or KERNEL


def key(record: Entry) -> Key:
    return DIGITS.sub("#", source(record)), DIGITS.sub("#", record.message)


def severity_of(priority: Priority) -> Severity:
    if priority <= Priority.CRITICAL:
        return Severity.CRITICAL
    if priority <= Priority.WARNING:
        return Severity.WARNING
    return Severity.INFO


def muted(record: Entry) -> bool:
    return record.priority > Priority.CRITICAL and source(record) in QUIET


def headline(record: Entry) -> str:
    return f"{source(record)}: {record.message.splitlines()[0] if record.message else ''}"[
        :TITLE_LIMIT
    ]


def alert(record: Entry, at: datetime) -> Notification:
    when = f"{record.priority.name.lower()} · {record.at.astimezone():%H:%M:%S}"
    return Notification(
        service=SERVICE,
        severity=severity_of(record.priority),
        title=headline(record),
        body=f"{record.message}\n\n{when}",
        at=at,
    )


@dataclass(slots=True)
class Repeat:
    record: Entry
    opened: datetime
    seen: int = 0


@dataclass(slots=True)
class Watcher:
    repeat: timedelta = REPEAT
    cap: int = CAP
    cap_window: timedelta = CAP_WINDOW
    open: dict[Key, Repeat] = field(default_factory=dict)
    sent: deque[datetime] = field(default_factory=deque)
    held: int = 0

    def observe(self, record: Entry, now: datetime) -> list[Notification]:
        ready = self.due(now)
        if muted(record):
            return ready
        current = self.open.get(key(record))
        if current is not None:
            current.seen += 1
            return ready
        self.open[key(record)] = Repeat(record=record, opened=now)
        return ready + self.send(alert(record, now), now)

    def due(self, now: datetime) -> list[Notification]:
        ready: list[Notification] = []
        for name, repeat in list(self.open.items()):
            if now - repeat.opened < self.repeat:
                continue
            del self.open[name]
            if repeat.seen:
                ready += self.send(self._again(repeat, now), now)
        return ready + self._summary(now)

    def _again(self, repeat: Repeat, now: datetime) -> Notification:
        minutes = int(self.repeat.total_seconds()) // 60
        return Notification(
            service=SERVICE,
            severity=severity_of(repeat.record.priority),
            title=f"{headline(repeat.record)} — {repeat.seen} more"[:TITLE_LIMIT],
            body=(
                f"{repeat.record.message}\n\n"
                f"{repeat.seen} more like this in the {minutes} minutes after the first."
            ),
            at=now,
        )

    def _summary(self, now: datetime) -> list[Notification]:
        self._forget(now)
        if not self.held or len(self.sent) >= self.cap:
            return []
        held, self.held = self.held, 0
        self.sent.append(now)
        minutes = int(self.cap_window.total_seconds()) // 60
        return [
            Notification(
                service=SERVICE,
                severity=Severity.WARNING,
                title=f"{held} more alerts held back",
                body=(
                    f"More than {self.cap} alerts came up within {minutes} minutes, so "
                    f"{held} were not sent. They are all in the journal — open /logs."
                ),
                at=now,
            )
        ]

    def send(self, notification: Notification, now: datetime) -> list[Notification]:
        self._forget(now)
        if len(self.sent) >= self.cap:
            self.held += 1
            return []
        self.sent.append(now)
        return [notification]

    def _forget(self, now: datetime) -> None:
        while self.sent and now - self.sent[0] >= self.cap_window:
            self.sent.popleft()
