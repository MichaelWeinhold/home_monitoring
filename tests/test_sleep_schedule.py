from datetime import UTC, datetime, time, timedelta
from pathlib import Path

import pytest
from pydantic import ValidationError

from home_platform.profile import Layout, Profile, layout
from home_platform.registry import UI_UNIT
from home_platform.sleep.schedule import (
    FILENAME,
    Schedule,
    ScheduleError,
    ScheduleMissingError,
    Weekday,
    Window,
    load,
    path,
    read,
    save,
    send_at,
    stored,
    write,
)
from home_platform.validation import complaints

SECRET = "AAHfakebottokenvalue"
NIGHTS = ("monday", "tuesday", "wednesday", "thursday", "friday", "saturday", "sunday")


def window(**values: object) -> Window:
    return Window.model_validate({"days": NIGHTS, "start": "23:00", "end": "06:30", **values})


def at(day: int, hour: int, minute: int = 0) -> datetime:
    return datetime(2026, 10, day, hour, minute, tzinfo=UTC)


def refusal(**values: object) -> str:
    with pytest.raises(ValidationError) as error:
        Window.model_validate(values)
    return complaints(error.value)


def test_an_empty_schedule_never_sleeps() -> None:
    assert Schedule().sleep is None
    assert Schedule().wake_at(at(5, 3)) is None


def test_a_night_window_is_the_span_from_start_to_end() -> None:
    assert window().length == timedelta(hours=7, minutes=30)


def test_a_daytime_window_is_the_span_from_start_to_end() -> None:
    assert window(start="13:00", end="14:00").length == timedelta(hours=1)


@pytest.mark.parametrize(
    "now",
    [
        pytest.param(at(7, 23, 30), id="inside the evening half"),
        pytest.param(at(8, 2), id="inside the morning half"),
        pytest.param(at(7, 23), id="the first minute of the window"),
    ],
)
def test_being_inside_the_window_wakes_when_it_ends(now: datetime) -> None:
    assert window().wake_at(now) == at(8, 6, 30)


@pytest.mark.parametrize(
    "now",
    [
        pytest.param(at(8, 6, 30), id="the minute a window ends"),
        pytest.param(at(8, 12), id="between two windows"),
    ],
)
def test_a_time_outside_every_window_sleeps_through_none(now: datetime) -> None:
    assert window().wake_at(now) is None


def test_a_window_only_starts_on_a_day_it_names() -> None:
    weekdays = window(days=("monday", "tuesday", "wednesday", "thursday", "friday"))

    assert weekdays.wake_at(at(10, 23, 30)) is None
    assert weekdays.wake_at(at(10, 2)) == at(10, 6, 30)


def test_the_days_are_stored_in_week_order_however_they_arrive() -> None:
    assert window(days=("friday", "monday")).days == (Weekday.MONDAY, Weekday.FRIDAY)


def test_a_window_must_name_at_least_one_day() -> None:
    assert "days" in refusal(days=(), start="23:00", end="06:30")


def test_a_window_may_not_name_a_day_twice() -> None:
    assert "twice" in refusal(days=("monday", "monday"), start="23:00", end="06:30")


def test_a_window_may_not_start_and_end_in_the_same_minute() -> None:
    assert "less than 10 minutes" in refusal(days=NIGHTS, start="23:00", end="23:00")


@pytest.mark.parametrize(("start", "end"), [("23:00", "23:09"), ("23:55", "00:04")])
def test_a_window_shorter_than_ten_minutes_is_refused(start: str, end: str) -> None:
    assert "less than 10 minutes" in refusal(days=NIGHTS, start=start, end=end)


def test_a_window_of_ten_minutes_is_accepted() -> None:
    assert window(start="23:55", end="00:05").length == timedelta(minutes=10)


def test_a_window_is_a_local_time_of_day_to_the_minute() -> None:
    assert "to the minute" in refusal(days=NIGHTS, start="23:00:30", end="06:30")
    assert "to the minute" in refusal(days=NIGHTS, start="23:00+02:00", end="06:30")


def test_an_unknown_field_is_refused_and_the_refusal_carries_no_input() -> None:
    with pytest.raises(ValidationError) as error:
        Schedule.model_validate({"sleep": None, "note": SECRET})
    message = complaints(error.value)

    assert "note" in message
    assert SECRET not in message


@pytest.mark.parametrize(
    ("start", "end", "covered"),
    [
        pytest.param("23:00", "06:35", False, id="ending ten minutes before is allowed"),
        pytest.param("23:00", "06:40", True, id="ending five minutes before covers it"),
        pytest.param("06:00", "07:00", True, id="holding the send time"),
        pytest.param("06:45", "07:00", True, id="the first minute of the window"),
    ],
)
def test_a_window_covers_the_briefing_within_the_margin(
    start: str, end: str, covered: bool
) -> None:
    assert window(start=start, end=end).covers(time(6, 45)) is covered


def test_a_window_of_nearly_a_whole_day_covers_every_briefing() -> None:
    whole = window(start="00:00", end="23:55")

    assert all(whole.covers(time(hour, 0)) for hour in range(24))


def test_the_configured_send_time_is_what_is_checked() -> None:
    nights = window()

    assert nights.covers(time(6, 45)) is False
    assert nights.covers(time(6, 30)) is True


def test_an_empty_schedule_covers_no_briefing() -> None:
    assert Schedule().covers(time(6, 45)) is False


def test_a_schedule_round_trips_through_its_file(tmp_path: Path) -> None:
    schedule = Schedule(sleep=window())
    file = tmp_path / FILENAME
    write(file, schedule)

    assert read(file) == schedule


def test_an_empty_schedule_round_trips_through_its_file(tmp_path: Path) -> None:
    file = tmp_path / FILENAME
    write(file, Schedule())

    assert read(file) == Schedule()


def test_the_file_is_written_into_a_state_directory_that_did_not_exist(tmp_path: Path) -> None:
    file = tmp_path / "state" / FILENAME
    write(file, Schedule())

    assert file.is_file()


def test_the_schedule_lives_beside_the_rest_of_the_runtime_state() -> None:
    for profile in Profile:
        assert path(profile) == layout(profile).state(UI_UNIT) / FILENAME


def test_a_missing_file_means_never_sleep(monkeypatch: pytest.MonkeyPatch, tmp_path: Path) -> None:
    monkeypatch.setattr(
        "home_platform.sleep.schedule.layout", lambda _: Layout(tmp_path, tmp_path / "journal")
    )

    assert load(Profile.DEVELOPMENT) == Schedule()


@pytest.mark.parametrize(
    "content",
    [
        pytest.param("sleep from 23:00", id="not json"),
        pytest.param('{"sleep": {"days": [], "start": "x"}}', id="refused by the model"),
    ],
)
def test_an_unreadable_file_means_never_sleep(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path, content: str
) -> None:
    monkeypatch.setattr(
        "home_platform.sleep.schedule.layout", lambda _: Layout(tmp_path, tmp_path / "journal")
    )
    (tmp_path / FILENAME).write_text(content, encoding="utf-8")

    assert load(Profile.DEVELOPMENT) == Schedule()


def test_a_schedule_saved_for_a_profile_is_the_one_loaded_back(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(
        "home_platform.sleep.schedule.layout", lambda _: Layout(tmp_path, tmp_path / "journal")
    )
    schedule = Schedule(sleep=window(days=("saturday", "sunday")))
    save(Profile.DEVELOPMENT, schedule)

    assert load(Profile.DEVELOPMENT) == schedule


def test_an_absent_file_is_missing_and_not_merely_unreadable(tmp_path: Path) -> None:
    with pytest.raises(ScheduleMissingError):
        read(tmp_path / FILENAME)


def test_nothing_is_stored_when_the_file_is_absent(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(
        "home_platform.sleep.schedule.layout", lambda _: Layout(tmp_path, tmp_path / "journal")
    )

    assert stored(Profile.DEVELOPMENT) == Schedule()


def test_what_is_stored_is_the_reason_when_the_file_cannot_be_read(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(
        "home_platform.sleep.schedule.layout", lambda _: Layout(tmp_path, tmp_path / "journal")
    )
    (tmp_path / FILENAME).write_text("sleep from 23:00", encoding="utf-8")

    answer = stored(Profile.DEVELOPMENT)

    assert isinstance(answer, ScheduleError)
    assert "is not JSON" in str(answer)


def test_what_is_stored_is_the_window_that_was_saved(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(
        "home_platform.sleep.schedule.layout", lambda _: Layout(tmp_path, tmp_path / "journal")
    )
    schedule = Schedule(sleep=window(days=("saturday", "sunday")))
    save(Profile.DEVELOPMENT, schedule)

    assert stored(Profile.DEVELOPMENT) == schedule


def test_a_refused_file_is_reported_without_the_values_it_held(tmp_path: Path) -> None:
    file = tmp_path / FILENAME
    file.write_text(f'{{"sleep": null, "note": "{SECRET}"}}', encoding="utf-8")

    with pytest.raises(ScheduleError) as error:
        read(file)

    assert "note" in str(error.value)
    assert SECRET not in str(error.value)


def test_the_send_time_is_read_from_the_configuration(example_config_path: Path) -> None:
    assert send_at(example_config_path) == time(6, 45)


@pytest.mark.parametrize(
    ("content", "complaint"),
    [
        pytest.param(
            '[general]\ntimezone = "Europe/Berlin"\n', "no usable", id="no briefing section"
        ),
        pytest.param("[briefing]\ninclude_weather = true\n", "no usable", id="no send time"),
        pytest.param("send_at 06:45\n", "not valid TOML", id="not toml"),
    ],
)
def test_a_configuration_without_a_usable_send_time_has_none(
    tmp_path: Path, content: str, complaint: str
) -> None:
    file = tmp_path / "config.toml"
    file.write_text(content, encoding="utf-8")

    with pytest.raises(ScheduleError, match=complaint):
        send_at(file)


def test_an_unusable_send_time_is_reported_without_the_value_it_held(tmp_path: Path) -> None:
    file = tmp_path / "config.toml"
    file.write_text(f'[briefing]\nsend_at = "{SECRET}"\n', encoding="utf-8")

    with pytest.raises(ScheduleError) as error:
        send_at(file)

    assert SECRET not in str(error.value)


def test_a_missing_configuration_has_no_send_time(tmp_path: Path) -> None:
    with pytest.raises(ScheduleError, match="could not be read"):
        send_at(tmp_path / "config.toml")
