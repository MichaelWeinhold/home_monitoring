import json
import re
from collections.abc import AsyncGenerator
from pathlib import Path

import pytest
from starlette.testclient import TestClient
from structlog.testing import capture_logs

from home_platform.audit import FILENAME as AUDIT
from home_platform.audit import Audit
from home_platform.bus.contracts import Notification
from home_platform.journal.markers import Marker
from home_platform.journal.records import Entry, JournalError, Priority
from home_platform.notify.rules import FILENAME as RULES
from home_platform.notify.rules import RULES as SWITCHES
from home_platform.notify.rules import Rule, Rules, loaded, read
from home_platform.profile import Profile
from home_platform.sleep.schedule import FILENAME as SCHEDULE
from home_platform.systemd import Observed
from home_platform.ui.app import SECTIONS, build_app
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
    config.write_text('[briefing]\nsend_at = "06:45"\n', encoding="utf-8")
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


def notify_form(text: str) -> str:
    start = text.index('class="notify-form"')
    return text[start : text.index("</form>", start)]


def rail(text: str) -> str:
    start = text.index('class="rail"')
    return text[start : text.index("</nav>", start)]


@pytest.mark.parametrize("path", [path for path, _ in SECTIONS])
def test_every_section_carries_the_rail_and_marks_its_own_entry(tmp_path: Path, path: str) -> None:
    rows = rail(client(place(tmp_path)).get(path).text)

    for other, label in SECTIONS:
        assert f'href="{other}"' in rows
        assert label in rows
    assert re.findall(r'<a href="([^"]+)" aria-current="page">', rows) == [path]


@pytest.mark.parametrize("path", [path for path, _ in SECTIONS])
def test_every_section_holds_the_page_still_and_scrolls_only_the_pane(
    tmp_path: Path, path: str
) -> None:
    text = client(place(tmp_path)).get(path).text

    assert '<body class="page fill">' in text


def test_only_one_section_is_rendered_at_a_time(tmp_path: Path) -> None:
    settings = place(tmp_path)

    assert 'class="notify-form"' not in client(settings).get("/config/power").text
    assert 'class="power-form"' not in client(settings).get("/config/notifications").text


@pytest.mark.parametrize("path", ["/config", "/power"])
def test_the_addresses_that_name_no_section_land_on_the_first_one(
    tmp_path: Path, path: str
) -> None:
    response = client(place(tmp_path)).get(path)

    assert response.status_code == 303
    assert response.headers["location"] == "/config/power"


def test_an_unsaved_page_offers_critical_and_the_rule_switched_on(tmp_path: Path) -> None:
    settings = place(tmp_path)

    form = notify_form(client(settings).get("/config/notifications").text)

    assert '<option value="critical" selected>' in form
    assert 'value="log_level" role="switch" checked' in form
    assert not settings.state.exists()


def test_a_saved_level_and_rule_come_back_in_the_form(tmp_path: Path) -> None:
    settings = place(tmp_path)
    opened = client(settings)

    response = opened.post(
        "/config/notifications", data={"level": "error", "rule": "log_level"}, headers=ME
    )

    assert response.status_code == 303
    assert response.headers["location"] == "/config/notifications"
    form = notify_form(opened.get("/config/notifications").text)
    assert '<option value="error" selected>' in form
    assert 'value="log_level" role="switch" checked' in form


def test_what_was_saved_survives_a_restart_of_the_page(tmp_path: Path) -> None:
    settings = place(tmp_path)
    client(settings).post("/config/notifications", data={"level": "warning"}, headers=ME)

    form = notify_form(client(place(tmp_path)).get("/config/notifications").text)

    assert '<option value="warning" selected>' in form
    assert 'value="log_level" role="switch" checked' not in form


def test_switching_the_rule_off_leaves_nothing_allowed_to_notify(tmp_path: Path) -> None:
    settings = place(tmp_path)

    client(settings).post("/config/notifications", data={"level": "alert"}, headers=ME)

    stored = loaded(settings.state)
    assert stored.allowed == ()
    assert not stored.permits(Rule.LOG_LEVEL)
    assert not stored.notifies(Priority.EMERGENCY)


def test_the_stored_file_names_the_level_rather_than_numbering_it(tmp_path: Path) -> None:
    settings = place(tmp_path)

    client(settings).post(
        "/config/notifications", data={"level": "error", "rule": "log_level"}, headers=ME
    )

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


def test_a_write_without_an_identity_does_not_exist(tmp_path: Path) -> None:
    settings = place(tmp_path)

    response = client(settings).post("/config/notifications", data={"level": "error"})

    assert response.status_code == 404
    assert not settings.state.exists()


def test_the_form_is_read_only_without_an_identity(tmp_path: Path) -> None:
    form = notify_form(client(place(tmp_path)).get("/config/notifications").text)

    assert form.count("disabled") == 1 + len(SWITCHES)
    assert '<button type="submit">' not in form
    assert "Open through the tailnet" in form


def test_the_form_is_writable_with_an_identity(tmp_path: Path) -> None:
    form = notify_form(client(place(tmp_path)).get("/config/notifications", headers=ME).text)

    assert "disabled" not in form
    assert '<button type="submit">Save</button>' in form


@pytest.mark.parametrize(
    ("field", "value", "complaint"),
    [
        pytest.param("silence", "1", "silence", id="a field this page does not take"),
        pytest.param("rule", "every_poll", "allowed", id="a rule this page does not have"),
    ],
)
def test_a_form_this_page_does_not_accept_is_refused(
    tmp_path: Path, field: str, value: str, complaint: str
) -> None:
    settings = place(tmp_path)

    response = client(settings).post(
        "/config/notifications", data={"level": "error", field: value}, headers=ME
    )

    assert response.status_code == 422
    assert complaint in response.text
    assert not settings.state.exists()


def test_a_level_outside_the_syslog_scale_is_refused_without_echoing_it(tmp_path: Path) -> None:
    settings = place(tmp_path)

    response = client(settings).post(
        "/config/notifications", data={"level": NOT_A_LEVEL}, headers=ME
    )

    assert response.status_code == 422
    assert "not a syslog level" in response.text
    assert NOT_A_LEVEL not in response.text
    assert not settings.state.exists()


def test_the_same_rule_twice_is_refused(tmp_path: Path) -> None:
    settings = place(tmp_path)

    response = client(settings).post(
        "/config/notifications",
        data={"level": "error", "rule": ["log_level", "log_level"]},
        headers=ME,
    )

    assert response.status_code == 422
    assert "names a rule twice" in response.text
    assert not settings.state.exists()


def test_a_level_given_twice_is_refused(tmp_path: Path) -> None:
    settings = place(tmp_path)

    response = client(settings).post(
        "/config/notifications", data={"level": ["error", "warning"]}, headers=ME
    )

    assert response.status_code == 422
    assert "more than once" in response.text
    assert not settings.state.exists()


def test_a_body_larger_than_the_page_accepts_is_refused(tmp_path: Path) -> None:
    settings = place(tmp_path)

    response = client(settings).post(
        "/config/notifications", data={"level": "error", "rule": "x" * 5000}, headers=ME
    )

    assert response.status_code == 422
    assert "more than a form" in response.text
    assert not settings.state.exists()


def test_a_refused_notification_form_leaves_the_power_section_saved(tmp_path: Path) -> None:
    settings = place(tmp_path)
    opened = client(settings)
    opened.post(
        "/config/power",
        data={"enabled": "on", "day": "friday", "start": "23:00", "end": "06:30"},
        headers=ME,
    )

    response = opened.post("/config/notifications", data={"level": NOT_A_LEVEL}, headers=ME)

    assert response.status_code == 422
    assert 'class="rail"' in response.text
    assert 'value="friday" checked' in opened.get("/config/power").text


def test_a_refused_power_form_leaves_the_notification_section_saved(tmp_path: Path) -> None:
    settings = place(tmp_path)
    opened = client(settings)
    opened.post("/config/notifications", data={"level": "error", "rule": "log_level"}, headers=ME)

    response = opened.post(
        "/config/power",
        data={"enabled": "on", "day": "friday", "start": "23:00", "end": "06:40"},
        headers=ME,
    )

    assert response.status_code == 422
    assert 'class="rail"' in response.text
    form = notify_form(opened.get("/config/notifications").text)
    assert '<option value="error" selected>' in form


def test_a_saved_notification_rule_is_logged_with_the_login_and_the_value(
    tmp_path: Path,
) -> None:
    with capture_logs() as logs:
        client(place(tmp_path)).post(
            "/config/notifications", data={"level": "error", "rule": "log_level"}, headers=ME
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
    with capture_logs() as logs:
        client(place(tmp_path)).post(
            "/config/power",
            data={"enabled": "on", "day": "friday", "start": "23:00", "end": "06:30"},
            headers=ME,
        )

    assert [log for log in logs if log["event"] == Marker.SLEEP_SCHEDULE_SAVED] == [
        {
            "event": Marker.SLEEP_SCHEDULE_SAVED,
            "log_level": "info",
            "login": ME[HEADER],
            "schedule": {"sleep": {"days": ["friday"], "start": "23:00:00", "end": "06:30:00"}},
        }
    ]


def test_a_refused_form_logs_no_save(tmp_path: Path) -> None:
    with capture_logs() as logs:
        client(place(tmp_path)).post(
            "/config/notifications", data={"level": NOT_A_LEVEL}, headers=ME
        )

    assert all(log["event"] != Marker.NOTIFICATION_RULES_SAVED for log in logs)


def test_a_power_loss_switch_starts_off_and_a_crash_switch_on(tmp_path: Path) -> None:
    form = notify_form(client(place(tmp_path)).get("/config/notifications", headers=ME).text)

    assert 'value="boot_unexpected" role="switch" checked' in form
    assert 'value="boot_power_loss" role="switch">' in form
    assert "The Pi came back from a power loss" in form


def test_the_power_loss_switch_can_be_turned_on(tmp_path: Path) -> None:
    settings = place(tmp_path)

    client(settings).post(
        "/config/notifications",
        data={"level": "critical", "rule": ["boot_unexpected", "boot_power_loss"]},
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
    assert stored == Rules()
