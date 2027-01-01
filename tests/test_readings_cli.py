from collections.abc import Iterator
from pathlib import Path

import pytest
import structlog

from home_platform.profile import ENV_KEY
from home_platform.readings.__main__ import main

CREDENTIAL = "READINGS_MQTT_PASSWORD=secret-not-to-be-printed\n"
THRESHOLDS = """
[[readings.threshold]]
quantity = "temperature"
below = 5.0
above = 30.0

[[readings.threshold]]
quantity = "humidity"
above = 70.0
"""


@pytest.fixture(autouse=True)
def restore_structlog() -> Iterator[None]:
    yield
    structlog.reset_defaults()


def run(monkeypatch: pytest.MonkeyPatch, tmp_path: Path, tables: str = "") -> int:
    config = tmp_path / "config.toml"
    config.write_text("[broker]\nhost = 'localhost'\n" + tables, encoding="utf-8")
    env = tmp_path / ".env"
    env.write_text(CREDENTIAL, encoding="utf-8")
    monkeypatch.delenv(ENV_KEY, raising=False)
    monkeypatch.setattr(
        "sys.argv",
        ["platform-readings", "--config", str(config), "--env-file", str(env), "check-config"],
    )
    return main()


def test_check_config_lists_each_threshold_and_where_alerts_go(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(monkeypatch, tmp_path, THRESHOLDS) == 0

    printed = capsys.readouterr().out
    assert "threshold   temperature below 5.0 or above 30.0" in printed
    assert "threshold   humidity above 70.0" in printed
    assert "alerts      home/notify/readings" in printed
    assert "home/+/+/contact" in printed
    assert "notification-rules.json" in printed
    assert "secret-not-to-be-printed" not in printed


def test_check_config_with_no_table_watches_contacts_alone(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run(monkeypatch, tmp_path) == 0

    assert "only a contact that opens or closes is raised" in capsys.readouterr().out


def test_a_malformed_table_exits_2_and_names_it(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    tables = "\n[[readings.threshold]]\nquantity = 'temperature'\n"

    assert run(monkeypatch, tmp_path, tables) == 2

    assert "[readings]" in capsys.readouterr().err
