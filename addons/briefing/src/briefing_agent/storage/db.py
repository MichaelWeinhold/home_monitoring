import sqlite3
from pathlib import Path

MIGRATIONS: tuple[str, ...] = (
    """
    CREATE TABLE signals (
        id            TEXT PRIMARY KEY,
        source        TEXT NOT NULL,
        kind          TEXT NOT NULL,
        received_at   TEXT NOT NULL,
        subject       TEXT NOT NULL DEFAULT '',
        thread_ref    TEXT,
        raw_ref       TEXT,
        participants  TEXT NOT NULL DEFAULT '',
        importance    INTEGER NOT NULL DEFAULT 0,
        urgency       INTEGER NOT NULL DEFAULT 0,
        actionable    INTEGER NOT NULL DEFAULT 0,
        dedup_key     TEXT
    );
    CREATE INDEX signals_thread_ref ON signals (thread_ref);
    CREATE INDEX signals_dedup_key ON signals (dedup_key);

    CREATE TABLE tasks (
        id          TEXT PRIMARY KEY,
        title       TEXT NOT NULL,
        notes       TEXT NOT NULL DEFAULT '',
        due_at      TEXT,
        priority    INTEGER NOT NULL DEFAULT 0,
        project     TEXT,
        tags        TEXT NOT NULL DEFAULT '',
        status      TEXT NOT NULL DEFAULT 'open',
        source_ref  TEXT REFERENCES signals (id) ON DELETE SET NULL,
        created_at  TEXT NOT NULL DEFAULT (datetime('now')),
        updated_at  TEXT NOT NULL DEFAULT (datetime('now'))
    );
    CREATE INDEX tasks_status ON tasks (status);
    CREATE INDEX tasks_source_ref ON tasks (source_ref);

    CREATE TABLE drafts (
        id                TEXT PRIMARY KEY,
        thread_ref        TEXT NOT NULL,
        recipients        TEXT NOT NULL,
        cc                TEXT NOT NULL DEFAULT '',
        subject           TEXT NOT NULL,
        body              TEXT NOT NULL,
        style_used        TEXT NOT NULL,
        state             TEXT NOT NULL DEFAULT 'pending',
        provider_draft_id TEXT,
        created_at        TEXT NOT NULL DEFAULT (datetime('now'))
    );
    CREATE INDEX drafts_state ON drafts (state);

    CREATE TABLE waiting_on (
        thread_ref      TEXT PRIMARY KEY,
        subject         TEXT NOT NULL,
        last_message_at TEXT NOT NULL,
        participants    TEXT NOT NULL DEFAULT '',
        nudged_at       TEXT
    );

    CREATE TABLE sync_cursors (
        source     TEXT PRIMARY KEY,
        cursor     TEXT NOT NULL,
        updated_at TEXT NOT NULL DEFAULT (datetime('now'))
    );

    CREATE TABLE oauth_tokens (
        account       TEXT PRIMARY KEY,
        provider      TEXT NOT NULL,
        refresh_token BLOB NOT NULL,
        scopes        TEXT NOT NULL DEFAULT '',
        updated_at    TEXT NOT NULL DEFAULT (datetime('now'))
    );

    CREATE TABLE llm_usage (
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
    CREATE UNIQUE INDEX llm_usage_day_provider_model_task
        ON llm_usage (day, provider, model, task);

    CREATE TABLE audit_log (
        id         INTEGER PRIMARY KEY AUTOINCREMENT,
        at         TEXT NOT NULL DEFAULT (datetime('now')),
        actor      TEXT NOT NULL,
        action     TEXT NOT NULL,
        subject_id TEXT,
        detail     TEXT NOT NULL DEFAULT ''
    );
    CREATE INDEX audit_log_at ON audit_log (at);
    """,
)

SCHEMA_VERSION = len(MIGRATIONS)


def connect(path: Path) -> sqlite3.Connection:
    if str(path) != ":memory:":
        path.parent.mkdir(parents=True, exist_ok=True)
    connection = sqlite3.connect(path, isolation_level=None)
    connection.row_factory = sqlite3.Row
    connection.execute("PRAGMA journal_mode = WAL")
    connection.execute("PRAGMA synchronous = NORMAL")
    connection.execute("PRAGMA foreign_keys = ON")
    return connection


def schema_version(connection: sqlite3.Connection) -> int:
    return int(connection.execute("PRAGMA user_version").fetchone()[0])


def migrate(connection: sqlite3.Connection) -> int:
    applied = schema_version(connection)
    for version, script in enumerate(MIGRATIONS[applied:], start=applied + 1):
        connection.executescript(script)
        connection.execute(f"PRAGMA user_version = {version:d}")
    return schema_version(connection)


def open_state(path: Path) -> sqlite3.Connection:
    connection = connect(path)
    migrate(connection)
    return connection
