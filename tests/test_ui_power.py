import re
from collections.abc import AsyncGenerator
from datetime import datetime, time
from pathlib import Path

import pytest
from starlette.testclient import TestClient

from home_platform.audit import FILENAME as AUDIT
from home_platform.audit import Audit
from home_platform.bus.contracts import Notification
from home_platform.journal.records import Entry, JournalError
from home_platform.notify.rules import FILENAME as RULES
from home_platform.profile import Profile
from home_platform.sleep.enactor import Decision, Enactor
from home_platform.sleep.schedule import FILENAME, Schedule, Weekday, Window, loaded
from home_platform.systemd import Observed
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

REPO_ROOT = Path(__file__).resolve().parents[1]
ME = {HEADER: "michi@example.com"}
NIGHTS = ["monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday"]
FRIDAY_NOON = datetime(2026, 10, 9, 12, 0)
FRIDAY_NIGHT = datetime(2026, 10, 9, 23, 30)
NOT_A_TIME = "half past the hour"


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


class Halts:
    def synchronised(self) -> bool:
        return True

    def intend(self, wakes: datetime) -> None:
        self.wakes = wakes

    def halt(self) -> None:
        self.halted = True

    def stay(self) -> None:
        self.stayed = True


def power(tmp_path: Path, send_at: str = "06:45") -> Power:
    tmp_path.mkdir(parents=True, exist_ok=True)
    config = tmp_path / "config.toml"
    config.write_text(f'[briefing]\nsend_at = "{send_at}"\n', encoding="utf-8")
    return Power(tmp_path / FILENAME, config)


def control(place: Power) -> Controller:
    return Controller(NoUnits(), Audit(place.state.parent / AUDIT), Unheard())


def client(place: Power) -> TestClient:
    return TestClient(
        build_app(
            Parts(
                StatusBoard(),
                NoJournal(),
                place,
                NoUnits(),
                control(place),
                Monitor(Profile.DEVELOPMENT),
                Notifications(place.state.parent / RULES),
                Boots(Profile.DEVELOPMENT),
            )
        ),
        follow_redirects=False,
    )


def sleep_form(text: str) -> str:
    start = text.index('class="power-form"')
    return text[start : text.index("</form>", start)]


def nights(**values: object) -> dict[str, object]:
    return {"enabled": "on", "day": NIGHTS, "start": "23:00", "end": "06:30", **values}


def test_the_page_starts_with_no_window_and_offers_one(tmp_path: Path) -> None:
    text = client(power(tmp_path)).get("/settings/power").text

    assert "Switch off on a schedule" in text
    assert "Nothing scheduled" in text
    assert 'name="start" value="23:00"' in text
    assert 'name="end" value="06:30"' in text


def test_the_page_names_the_configured_briefing_time(tmp_path: Path) -> None:
    text = client(power(tmp_path, send_at="07:15")).get("/settings/power").text

    assert "07:15 — never slept through" in text


def test_a_saved_window_is_written_where_the_enactor_reads_it(tmp_path: Path) -> None:
    place = power(tmp_path)

    response = client(place).post(
        "/settings/power", data=nights(day=["friday", "saturday"]), headers=ME
    )

    assert response.status_code == 303
    assert response.headers["location"] == "/settings/power"
    assert loaded(place.state) == Schedule(
        sleep=Window(days=(Weekday.FRIDAY, Weekday.SATURDAY), start=time(23, 0), end=time(6, 30))
    )


def test_the_window_the_panel_wrote_is_the_one_the_enactor_sleeps_on(tmp_path: Path) -> None:
    place = power(tmp_path)
    client(place).post("/settings/power", data=nights(), headers=ME)
    host = Halts()
    enactor = Enactor(
        Profile.PRODUCTION,
        place.state,
        place.config,
        host,
        tmp_path / "wakealarm",
        lambda: FRIDAY_NIGHT,
    )
    (tmp_path / "wakealarm").write_text("", encoding="ascii")

    assert enactor.tick() is Decision.SLEEPING


def test_a_saved_window_comes_back_in_the_form(tmp_path: Path) -> None:
    place = power(tmp_path)
    opened = client(place)
    opened.post(
        "/settings/power", data=nights(day=["monday"], start="22:15", end="05:45"), headers=ME
    )

    text = opened.get("/settings/power").text

    assert 'value="monday" checked' in text
    assert 'value="tuesday"' in text
    assert 'value="tuesday" checked' not in text
    assert 'name="start" value="22:15"' in text
    assert 'name="end" value="05:45"' in text


def test_switching_it_off_writes_a_schedule_that_never_sleeps(tmp_path: Path) -> None:
    place = power(tmp_path)
    opened = client(place)
    opened.post("/settings/power", data=nights(), headers=ME)

    off = {"day": NIGHTS, "start": "23:00", "end": "06:30"}
    response = opened.post("/settings/power", data=off, headers=ME)

    assert response.status_code == 303
    assert loaded(place.state) == Schedule()
    assert "Nothing scheduled" in opened.get("/settings/power").text


def test_a_window_covering_the_briefing_is_refused_with_a_readable_message(
    tmp_path: Path,
) -> None:
    place = power(tmp_path)

    response = client(place).post("/settings/power", data=nights(end="06:40"), headers=ME)

    assert response.status_code == 422
    assert "the briefing is sent at 06:45" in response.text
    assert "10 minutes before it" in response.text
    assert loaded(place.state) == Schedule()


def test_a_window_clear_of_the_briefing_by_the_whole_margin_is_accepted(tmp_path: Path) -> None:
    place = power(tmp_path)

    response = client(place).post("/settings/power", data=nights(end="06:35"), headers=ME)

    assert response.status_code == 303
    assert loaded(place.state) != Schedule()


def test_the_refusal_follows_the_configured_send_time_and_not_a_fixed_one(
    tmp_path: Path,
) -> None:
    late = client(power(tmp_path / "late")).post("/settings/power", data=nights(), headers=ME)
    early = client(power(tmp_path / "early", send_at="06:35")).post(
        "/settings/power", data=nights(), headers=ME
    )

    assert late.status_code == 303
    assert early.status_code == 422
    assert "06:35" in early.text


def test_a_configuration_with_no_send_time_refuses_the_write(tmp_path: Path) -> None:
    place = Power(tmp_path / FILENAME, tmp_path / "config.toml")
    (tmp_path / "config.toml").write_text("[general]\n", encoding="utf-8")

    response = client(place).post("/settings/power", data=nights(), headers=ME)

    assert response.status_code == 422
    assert "no usable" in response.text
    assert not place.state.exists()


def test_a_configuration_with_no_send_time_says_so_on_the_page(tmp_path: Path) -> None:
    place = Power(tmp_path / FILENAME, tmp_path / "config.toml")

    text = client(place).get("/settings/power").text

    assert "nothing will be slept" in text


def test_the_next_transition_is_the_window_opening(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    place = power(tmp_path)
    opened = client(place)
    opened.post("/settings/power", data=nights(), headers=ME)
    monkeypatch.setattr("home_platform.ui.app.now", lambda: FRIDAY_NOON)

    assert "Asleep from Fri 9 Oct, 23:00" in opened.get("/settings/power").text


def test_the_next_transition_is_the_window_closing_while_it_is_in_effect(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    place = power(tmp_path)
    opened = client(place)
    opened.post("/settings/power", data=nights(), headers=ME)
    monkeypatch.setattr("home_platform.ui.app.now", lambda: FRIDAY_NIGHT)

    assert "Awake again Sat 10 Oct, 06:30" in opened.get("/settings/power").text


def test_a_write_without_an_identity_does_not_exist(tmp_path: Path) -> None:
    place = power(tmp_path)

    response = client(place).post("/settings/power", data=nights())

    assert response.status_code == 404
    assert not place.state.exists()


def test_a_write_with_a_malformed_identity_does_not_exist(tmp_path: Path) -> None:
    place = power(tmp_path)

    response = client(place).post("/settings/power", data=nights(), headers={HEADER: "michi"})

    assert response.status_code == 404
    assert not place.state.exists()


def test_the_form_is_read_only_without_an_identity(tmp_path: Path) -> None:
    form = sleep_form(client(power(tmp_path)).get("/settings/power").text)

    assert form.count("disabled") == 10
    assert '<button type="submit">' not in form
    assert "Open through the tailnet" in form


def test_the_form_is_writable_with_an_identity(tmp_path: Path) -> None:
    form = sleep_form(client(power(tmp_path)).get("/settings/power", headers=ME).text)

    assert "disabled" not in form
    assert '<button type="submit">Save</button>' in form


def test_a_field_this_page_does_not_take_is_refused(tmp_path: Path) -> None:
    place = power(tmp_path)

    response = client(place).post("/settings/power", data=nights(sleep_now="1"), headers=ME)

    assert response.status_code == 422
    assert "sleep_now" in response.text
    assert not place.state.exists()


def test_a_window_naming_no_day_is_refused(tmp_path: Path) -> None:
    place = power(tmp_path)

    response = client(place).post(
        "/settings/power", data={"enabled": "on", "start": "23:00", "end": "06:30"}, headers=ME
    )

    assert response.status_code == 422
    assert "days" in response.text
    assert not place.state.exists()


def test_a_malformed_time_is_refused_without_echoing_what_was_sent(tmp_path: Path) -> None:
    place = power(tmp_path)

    response = client(place).post("/settings/power", data=nights(start=NOT_A_TIME), headers=ME)

    assert response.status_code == 422
    assert "start" in response.text
    assert NOT_A_TIME not in response.text
    assert not place.state.exists()


def test_a_window_that_starts_and_ends_in_the_same_minute_is_refused(tmp_path: Path) -> None:
    place = power(tmp_path)

    response = client(place).post("/settings/power", data=nights(end="23:00"), headers=ME)

    assert response.status_code == 422
    assert "less than 6 minutes" in response.text
    assert not place.state.exists()


def test_a_window_shorter_than_six_minutes_is_a_form_error(tmp_path: Path) -> None:
    place = power(tmp_path)

    response = client(place).post(
        "/settings/power", data=nights(start="23:00", end="23:05"), headers=ME
    )

    assert response.status_code == 422
    assert "less than 6 minutes" in response.text
    assert not place.state.exists()


def test_this_feature_adds_no_bus_topic() -> None:
    topic = re.compile(r"home/[a-z{+#]")
    platform = REPO_ROOT / "src" / "home_platform"
    owned = (platform / "ui", platform / "sleep")
    found = {
        path.relative_to(REPO_ROOT).as_posix()
        for folder in owned
        for path in folder.rglob("*.py")
        if topic.search(path.read_text(encoding="utf-8"))
    }

    assert found == set()
