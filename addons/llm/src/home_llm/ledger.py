import sqlite3
from dataclasses import dataclass
from datetime import date
from decimal import Decimal
from typing import Final

SCHEMA: Final = """
CREATE TABLE IF NOT EXISTS llm_usage (
    id            INTEGER PRIMARY KEY AUTOINCREMENT,
    day           TEXT NOT NULL,
    provider      TEXT NOT NULL,
    model         TEXT NOT NULL,
    task          TEXT NOT NULL,
    requests      INTEGER NOT NULL DEFAULT 0,
    input_tokens  INTEGER NOT NULL DEFAULT 0,
    output_tokens INTEGER NOT NULL DEFAULT 0,
    cost_eur      REAL NOT NULL DEFAULT 0.0
);
CREATE UNIQUE INDEX IF NOT EXISTS llm_usage_day_provider_model_task
    ON llm_usage (day, provider, model, task);
"""


@dataclass(frozen=True, slots=True)
class Spent:
    requests: int
    eur: Decimal


@dataclass(frozen=True, slots=True)
class Usage:
    provider: str
    model: str
    task: str
    input_tokens: int
    output_tokens: int
    cost: Decimal


class UsageLedger:
    def __init__(self, connection: sqlite3.Connection) -> None:
        self._connection = connection
        connection.executescript(SCHEMA)

    def spent(self, day: date, provider: str) -> Spent:
        requests, eur = self._connection.execute(
            "SELECT COALESCE(SUM(requests), 0), COALESCE(SUM(cost_eur), 0.0) "
            "FROM llm_usage WHERE day = ? AND provider = ?",
            (day.isoformat(), provider),
        ).fetchone()
        return Spent(requests=int(requests), eur=Decimal(str(eur)))

    def record(self, day: date, usage: Usage) -> None:
        self._connection.execute(
            "INSERT INTO llm_usage "
            "(day, provider, model, task, requests, input_tokens, output_tokens, cost_eur) "
            "VALUES (?, ?, ?, ?, 1, ?, ?, ?) "
            "ON CONFLICT (day, provider, model, task) DO UPDATE SET "
            "requests = requests + 1, "
            "input_tokens = input_tokens + excluded.input_tokens, "
            "output_tokens = output_tokens + excluded.output_tokens, "
            "cost_eur = cost_eur + excluded.cost_eur",
            (
                day.isoformat(),
                usage.provider,
                usage.model,
                usage.task,
                usage.input_tokens,
                usage.output_tokens,
                float(usage.cost),
            ),
        )
