import json
from collections.abc import AsyncGenerator
from pathlib import Path
from typing import Protocol

import pytest
from starlette.testclient import TestClient
from structlog.testing import capture_logs

from home_platform.addons import known
from home_platform.audit import FILENAME as AUDIT
from home_platform.audit import Audit
from home_platform.bus.contracts import Notification
from home_platform.journal.markers import Marker
from home_platform.journal.records import Entry, JournalError, Priority
from home_platform.notify.rules import FILENAME as RULES
from home_platform.notify.rules import RULES as SWITCHES
from home_platform.notify.rules import Rule, Rules, loaded, read
from home_platform.profile import Profile
from home_platform.registry import Unit
from home_platform.sleep.schedule import FILENAME as SCHEDULE
from home_platform.systemd import Observed
from home_platform.ui.api.common import Failure
from home_platform.ui.api.settings import Notifying
from home_platform.ui.app import build_app
from home_platform.ui.boots import Boots
from home_platform.ui.control import Controller
from home_platform.ui.identity import HEADER
from home_platform.ui.journal import Filter
from home_platform.ui.monitor import Monitor
from home_platform.ui.notifications import Notifications
from home_platform.ui.parts import Parts
from home_platform.ui.power import Power
from home_platform.ui.status import StatusBoard

ME = {HEADER: "michi@example.com"}
NOT_A_LEVEL = "whenever it feels like it"
NOTIFY = "/api/settings/notifications"
POWER = "/api/settings/power"


class NoJournal:
    async def newest(self, chosen: Filter) -> list[Entry]:
        return []

    async def older(self, before: str, chosen: Filter) -> list[Entry]:
        return []

    def follow(self, after: str | None, chosen: Filter) -> AsyncGenerator[list[Entry], None]:
        raise JournalError("no journal in this test")

    def archived(self) -> int:
        return 0


class NoUnits:
    registered: tuple[Unit, ...] = known().units

    async def observe(self) -> dict[str, Observed]:
        return {}

    async def act(self, unit: str, verb: str) -> tuple[int, str]:
        return 1, ""


class Unheard:
    async def notify(self, notification: Notification) -> None:
        return None


def place(tmp_path: Path) -> Notifications:
    return Notifications(tmp_path / RULES)


def client(settings: Notifications) -> TestClient:
    state = settings.state.parent
    state.mkdir(parents=True, exist_ok=True)
    config = state / "config.toml"
    config.write_text('[sleep]\nawake_at = ["06:45"]\n', encoding="utf-8")
    power = Power(state / SCHEDULE, config)
    return TestClient(
        build_app(
            Parts(
                StatusBoard(),
                NoJournal(),
                power,
                NoUnits(),
                Controller(NoUnits(), Audit(state / AUDIT), Unheard()),
                Monitor(Profile.DEVELOPMENT),
                settings,
                Boots(Profile.DEVELOPMENT),
            )
        ),
        follow_redirects=False,
    )


def shown(opened: TestClient, headers: dict[str, str] | None = None) -> Notifying:
    return Notifying.model_validate_json(opened.get(NOTIFY, headers=headers).text)


class Answer(Protocol):
    @property
    def status_code(self) -> int: ...

    @property
    def text(self) -> str: ...


def refused(response: Answer) -> str:
    assert response.status_code in {403, 413, 422}
    return Failure.model_validate_json(response.text).reason


@pytest.mark.parametrize("path", ["/config", "/power", "/config/power", "/settings"])
def test_no_old_or_bare_settings_address_is_served(tmp_path: Path, path: str) -> None:
    assert client(place(tmp_path)).get(path).status_code == 404


def test_an_unsaved_page_offers_critical_and_every_rule_but_power_loss(tmp_path: Path) -> None:
    settings = place(tmp_path)

    found = shown(client(settings))

    assert found.rules.level is Priority.CRITICAL
    assert Rule.LOG_LEVEL in found.rules.allowed
    assert Rule.BOOT_POWER_LOSS not in found.rules.allowed
    assert [choice.rule for choice in found.choices] == list(SWITCHES)
    assert "The Pi came back from a power loss" in [choice.label for choice in found.choices]
    assert not settings.state.exists()


def test_a_saved_level_and_rule_come_back(tmp_path: Path) -> None:
    opened = client(place(tmp_path))

    response = opened.post(NOTIFY, json={"level": "error", "allowed": ["log_level"]}, headers=ME)

    assert response.status_code == 200
    assert shown(opened).rules == Rules(level=Priority.ERROR, allowed=(Rule.LOG_LEVEL,))


def test_what_was_saved_survives_a_restart_of_the_page(tmp_path: Path) -> None:
    client(place(tmp_path)).post(NOTIFY, json={"level": "warning", "allowed": []}, headers=ME)

    found = shown(client(place(tmp_path)))

    assert found.rules.level is Priority.WARNING
    assert found.rules.allowed == ()


def test_switching_every_rule_off_leaves_nothing_allowed_to_notify(tmp_path: Path) -> None:
    settings = place(tmp_path)

    client(settings).post(NOTIFY, json={"level": "alert", "allowed": []}, headers=ME)

    stored = loaded(settings.state)
    assert stored.allowed == ()
    assert not stored.permits(Rule.LOG_LEVEL)
    assert not stored.notifies(Priority.EMERGENCY)


def test_the_stored_file_names_the_level_rather_than_numbering_it(tmp_path: Path) -> None:
    settings = place(tmp_path)

    client(settings).post(NOTIFY, json={"level": "error", "allowed": ["log_level"]}, headers=ME)

    assert json.loads(settings.state.read_text(encoding="utf-8")) == {
        "level": "error",
        "allowed": ["log_level"],
    }


def test_the_level_is_a_floor_on_severity_and_not_a_single_level() -> None:
    rules = Rules.model_validate({"level": "error"})

    assert rules.notifies(Priority.EMERGENCY)
    assert rules.notifies(Priority.ERROR)
    assert not rules.notifies(Priority.WARNING)


def test_a_file_that_cannot_be_parsed_leaves_the_working_default_in_place(
    tmp_path: Path,
) -> None:
    settings = place(tmp_path)
    settings.state.parent.mkdir(parents=True, exist_ok=True)
    settings.state.write_text("{not json", encoding="utf-8")

    with capture_logs() as logs:
        stored = loaded(settings.state)

    assert stored == Rules()
    assert stored.notifies(Priority.CRITICAL)
    [entry] = [line for line in logs if line["event"].startswith("the stored notification")]
    assert entry["log_level"] == "error"


def test_a_file_that_is_not_there_yet_is_not_an_error(tmp_path: Path) -> None:
    settings = place(tmp_path)

    with capture_logs() as logs:
        stored = loaded(settings.state)

    assert stored == Rules()
    assert logs == []


def test_a_write_without_an_identity_is_refused(tmp_path: Path) -> None:
    settings = place(tmp_path)

    reason = refused(client(settings).post(NOTIFY, json={"level": "error"}))

    assert reason == "no identity came with the request"
    assert not settings.state.exists()


def test_the_controls_are_offered_only_with_an_identity(tmp_path: Path) -> None:
    opened = client(place(tmp_path))

    assert not shown(opened).controls
    assert shown(opened, ME).controls


@pytest.mark.parametrize(
    ("sent", "complaint"),
    [
        pytest.param({"level": "error", "silence": 1}, "silence", id="a field it does not take"),
        pytest.param({"allowed": ["every_poll"]}, "allowed", id="a rule it does not have"),
        pytest.param({"level": NOT_A_LEVEL}, "not a syslog level", id="a level off the scale"),
        pytest.param(
            {"allowed": ["log_level", "log_level"]}, "names a rule twice", id="a rule twice"
        ),
    ],
)
def test_rules_this_page_does_not_accept_are_refused_without_echoing_them(
    tmp_path: Path, sent: dict[str, object], complaint: str
) -> None:
    settings = place(tmp_path)

    reason = refused(client(settings).post(NOTIFY, json=sent, headers=ME))

    assert complaint in reason
    assert NOT_A_LEVEL not in reason
    assert not settings.state.exists()


def test_a_body_larger_than_the_page_accepts_is_refused(tmp_path: Path) -> None:
    settings = place(tmp_path)

    response = client(settings).post(
        NOTIFY, json={"level": "error", "allowed": ["x" * 5000]}, headers=ME
    )

    assert response.status_code == 413
    assert not settings.state.exists()


def test_a_refused_notification_save_leaves_the_power_setting_saved(tmp_path: Path) -> None:
    opened = client(place(tmp_path))
    window = {"days": ["friday"], "start": "23:00", "end": "06:30"}
    opened.post(POWER, json={"sleep": window}, headers=ME)

    response = opened.post(NOTIFY, json={"level": NOT_A_LEVEL}, headers=ME)

    assert response.status_code == 422
    assert opened.get(POWER).json()["schedule"]["sleep"]["days"] == ["friday"]


def test_a_refused_power_save_leaves_the_notification_setting_saved(tmp_path: Path) -> None:
    opened = client(place(tmp_path))
    opened.post(NOTIFY, json={"level": "error", "allowed": ["log_level"]}, headers=ME)
    window = {"days": ["friday"], "start": "23:00", "end": "06:40"}

    response = opened.post(POWER, json={"sleep": window}, headers=ME)

    assert response.status_code == 422
    assert shown(opened).rules.level is Priority.ERROR


def test_a_saved_notification_rule_is_logged_with_the_login_and_the_value(
    tmp_path: Path,
) -> None:
    with capture_logs() as logs:
        client(place(tmp_path)).post(
            NOTIFY, json={"level": "error", "allowed": ["log_level"]}, headers=ME
        )

    assert [log for log in logs if log["event"] == Marker.NOTIFICATION_RULES_SAVED] == [
        {
            "event": Marker.NOTIFICATION_RULES_SAVED,
            "log_level": "info",
            "login": ME[HEADER],
            "rules": {"level": "error", "allowed": ["log_level"]},
        }
    ]


def test_a_saved_sleep_schedule_is_logged_with_the_login_and_the_value(tmp_path: Path) -> None:
    window = {"days": ["friday"], "start": "23:00", "end": "06:30"}
    with capture_logs() as logs:
        client(place(tmp_path)).post(POWER, json={"sleep": window}, headers=ME)

    assert [log for log in logs if log["event"] == Marker.SLEEP_SCHEDULE_SAVED] == [
        {
            "event": Marker.SLEEP_SCHEDULE_SAVED,
            "log_level": "info",
            "login": ME[HEADER],
            "schedule": {"sleep": {"days": ["friday"], "start": "23:00:00", "end": "06:30:00"}},
        }
    ]


def test_a_refused_save_logs_nothing_saved(tmp_path: Path) -> None:
    with capture_logs() as logs:
        client(place(tmp_path)).post(NOTIFY, json={"level": NOT_A_LEVEL}, headers=ME)

    assert all(log["event"] != Marker.NOTIFICATION_RULES_SAVED for log in logs)


def test_the_power_loss_switch_can_be_turned_on(tmp_path: Path) -> None:
    settings = place(tmp_path)

    client(settings).post(
        NOTIFY,
        json={"level": "critical", "allowed": ["boot_unexpected", "boot_power_loss"]},
        headers=ME,
    )

    stored = loaded(settings.state)
    assert stored.permits(Rule.BOOT_POWER_LOSS)
    assert stored.permits(Rule.BOOT_UNEXPECTED)


def test_a_rules_file_written_before_the_power_loss_switch_reads_with_it_off(
    tmp_path: Path,
) -> None:
    settings = place(tmp_path)
    settings.state.parent.mkdir(parents=True, exist_ok=True)
    before = {
        "level": "critical",
        "allowed": ["log_level", "restarts", "timers", "boot_unexpected", "storage_forecast"],
    }
    settings.state.write_text(json.dumps(before), encoding="utf-8")

    stored = read(settings.state)

    assert stored.permits(Rule.BOOT_UNEXPECTED)
    assert not stored.permits(Rule.BOOT_POWER_LOSS)
    assert not stored.permits(Rule.SENSOR_THRESHOLD)
