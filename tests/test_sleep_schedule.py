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


def test_being_inside_the_evening_half_wakes_the_next_morning() -> None:
    assert window().wake_at(at(7, 23, 30)) == at(8, 6, 30)


def test_being_inside_the_morning_half_wakes_the_same_morning() -> None:
    assert window().wake_at(at(8, 2)) == at(8, 6, 30)


def test_the_first_minute_of_a_window_is_inside_it() -> None:
    assert window().wake_at(at(7, 23)) == at(8, 6, 30)


def test_the_minute_a_window_ends_is_outside_it() -> None:
    assert window().wake_at(at(8, 6, 30)) is None


def test_a_time_between_two_windows_sleeps_through_neither() -> None:
    assert window().wake_at(at(8, 12)) is None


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
    assert "same minute" in refusal(days=NIGHTS, start="23:00", end="23:00")


def test_a_window_is_a_local_time_of_day_to_the_minute() -> None:
    assert "to the minute" in refusal(days=NIGHTS, start="23:00:30", end="06:30")
    assert "to the minute" in refusal(days=NIGHTS, start="23:00+02:00", end="06:30")


def test_an_unknown_field_is_refused_and_the_refusal_carries_no_input() -> None:
    with pytest.raises(ValidationError) as error:
        Schedule.model_validate({"sleep": None, "note": SECRET})
    message = complaints(error.value)

    assert "note" in message
    assert SECRET not in message


def test_a_window_ending_ten_minutes_before_the_briefing_is_allowed() -> None:
    assert window(end="06:35").covers(time(6, 45)) is False


def test_a_window_ending_five_minutes_before_the_briefing_covers_it() -> None:
    assert window(end="06:40").covers(time(6, 45)) is True


def test_a_window_holding_the_send_time_covers_the_briefing() -> None:
    assert window(start="06:00", end="07:00").covers(time(6, 45)) is True


def test_the_first_minute_of_a_window_covers_a_briefing_sent_then() -> None:
    assert window(start="06:45", end="07:00").covers(time(6, 45)) is True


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


def test_a_file_that_is_not_json_means_never_sleep(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(
        "home_platform.sleep.schedule.layout", lambda _: Layout(tmp_path, tmp_path / "journal")
    )
    (tmp_path / FILENAME).write_text("sleep from 23:00", encoding="utf-8")

    assert load(Profile.DEVELOPMENT) == Schedule()


def test_a_file_the_model_refuses_means_never_sleep(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    monkeypatch.setattr(
        "home_platform.sleep.schedule.layout", lambda _: Layout(tmp_path, tmp_path / "journal")
    )
    (tmp_path / FILENAME).write_text('{"sleep": {"days": [], "start": "x"}}', encoding="utf-8")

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


def test_a_configuration_without_a_briefing_section_has_no_send_time(tmp_path: Path) -> None:
    file = tmp_path / "config.toml"
    file.write_text('[general]\ntimezone = "Europe/Berlin"\n', encoding="utf-8")

    with pytest.raises(ScheduleError, match="no usable"):
        send_at(file)


def test_a_configuration_without_a_send_time_has_no_send_time(tmp_path: Path) -> None:
    file = tmp_path / "config.toml"
    file.write_text("[briefing]\ninclude_weather = true\n", encoding="utf-8")

    with pytest.raises(ScheduleError, match="no usable"):
        send_at(file)


def test_an_unusable_send_time_is_reported_without_the_value_it_held(tmp_path: Path) -> None:
    file = tmp_path / "config.toml"
    file.write_text(f'[briefing]\nsend_at = "{SECRET}"\n', encoding="utf-8")

    with pytest.raises(ScheduleError) as error:
        send_at(file)

    assert SECRET not in str(error.value)


def test_a_configuration_that_is_not_toml_has_no_send_time(tmp_path: Path) -> None:
    file = tmp_path / "config.toml"
    file.write_text("send_at 06:45\n", encoding="utf-8")

    with pytest.raises(ScheduleError, match="not valid TOML"):
        send_at(file)


def test_a_missing_configuration_has_no_send_time(tmp_path: Path) -> None:
    with pytest.raises(ScheduleError, match="could not be read"):
        send_at(tmp_path / "config.toml")
