from pathlib import Path

from briefing_agent.storage.db import SCHEMA_VERSION, connect, migrate, open_state, schema_version

EXPECTED_TABLES = {
    "signals",
    "tasks",
    "drafts",
    "waiting_on",
    "sync_cursors",
    "oauth_tokens",
    "llm_usage",
    "audit_log",
}


def test_migrate_creates_every_table(tmp_path: Path) -> None:
    connection = open_state(tmp_path / "state" / "state.db")

    rows = connection.execute("SELECT name FROM sqlite_master WHERE type = 'table'").fetchall()
    names = {str(row["name"]) for row in rows}

    assert names >= EXPECTED_TABLES
    assert schema_version(connection) == SCHEMA_VERSION
    connection.close()


def test_migrate_is_idempotent(tmp_path: Path) -> None:
    path = tmp_path / "state.db"
    first = open_state(path)
    first.close()

    second = connect(path)
    assert migrate(second) == SCHEMA_VERSION
    assert migrate(second) == SCHEMA_VERSION
    second.close()


def test_state_directory_is_created(tmp_path: Path) -> None:
    path = tmp_path / "nested" / "deeper" / "state.db"

    connection = open_state(path)
    connection.close()

    assert path.is_file()


def test_foreign_keys_are_enforced(tmp_path: Path) -> None:
    connection = open_state(tmp_path / "state.db")

    enabled = connection.execute("PRAGMA foreign_keys").fetchone()[0]

    assert int(enabled) == 1
    connection.close()
