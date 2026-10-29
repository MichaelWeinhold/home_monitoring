import sqlite3
from collections.abc import Iterator
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import UTC, datetime
from enum import StrEnum
from pathlib import Path
from typing import Final

from home_platform.profile import Profile, layout
from home_platform.registry import UI_UNIT

FILENAME: Final = "platform-audit.db"
NOBODY: Final = "none"
SCHEMA: Final = """
CREATE TABLE IF NOT EXISTS requests (
    id     INTEGER PRIMARY KEY AUTOINCREMENT,
    at     TEXT NOT NULL,
    login  TEXT NOT NULL,
    unit   TEXT NOT NULL,
    verb   TEXT NOT NULL
);
CREATE TABLE IF NOT EXISTS outcomes (
    request  INTEGER PRIMARY KEY REFERENCES requests (id),
    at       TEXT NOT NULL,
    result   TEXT NOT NULL,
    status   INTEGER,
    state    TEXT NOT NULL
);
CREATE TRIGGER IF NOT EXISTS requests_kept BEFORE UPDATE ON requests
BEGIN SELECT RAISE(ABORT, 'the audit is append-only'); END;
CREATE TRIGGER IF NOT EXISTS requests_never_removed BEFORE DELETE ON requests
BEGIN SELECT RAISE(ABORT, 'the audit is append-only'); END;
CREATE TRIGGER IF NOT EXISTS outcomes_kept BEFORE UPDATE ON outcomes
BEGIN SELECT RAISE(ABORT, 'the audit is append-only'); END;
CREATE TRIGGER IF NOT EXISTS outcomes_never_removed BEFORE DELETE ON outcomes
BEGIN SELECT RAISE(ABORT, 'the audit is append-only'); END;
"""
RECENT: Final = """
SELECT requests.id, requests.at, login, unit, verb, result, status, state
FROM requests LEFT JOIN outcomes ON outcomes.request = requests.id
ORDER BY requests.id DESC LIMIT ?
"""


class Result(StrEnum):
    DONE = "done"
    FAILED = "failed"
    REFUSED = "refused"


@dataclass(frozen=True, slots=True)
class Record:
    id: int
    at: datetime
    login: str
    unit: str
    verb: str
    result: Result | None
    status: int | None
    state: str | None


def path(profile: Profile) -> Path:
    return layout(profile).state(UI_UNIT) / FILENAME


def stamp() -> str:
    return datetime.now(UTC).isoformat(timespec="seconds")


class Audit:
    def __init__(self, location: Path) -> None:
        self._location = location

    @contextmanager
    def _connection(self) -> Iterator[sqlite3.Connection]:
        self._location.parent.mkdir(parents=True, exist_ok=True)
        with closing(sqlite3.connect(self._location)) as connection, connection:
            connection.executescript(SCHEMA)
            yield connection

    def request(self, login: str | None, unit: str, verb: str) -> int:
        with self._connection() as connection:
            cursor = connection.execute(
                "INSERT INTO requests (at, login, unit, verb) VALUES (?, ?, ?, ?)",
                (stamp(), login or NOBODY, unit, verb),
            )
            if cursor.lastrowid is None:
                raise sqlite3.DatabaseError("the audit row was not written")
            return cursor.lastrowid

    def outcome(self, request: int, result: Result, status: int | None, state: str) -> None:
        with self._connection() as connection:
            connection.execute(
                "INSERT INTO outcomes (request, at, result, status, state) VALUES (?, ?, ?, ?, ?)",
                (request, stamp(), result.value, status, state),
            )

    def recent(self, limit: int = 10) -> list[Record]:
        with self._connection() as connection:
            rows = connection.execute(RECENT, (limit,)).fetchall()
        return [
            Record(
                id=row[0],
                at=datetime.fromisoformat(row[1]),
                login=row[2],
                unit=row[3],
                verb=row[4],
                result=None if row[5] is None else Result(row[5]),
                status=row[6],
                state=row[7],
            )
            for row in rows
        ]
