import json
from pathlib import Path

import pytest
from structlog.testing import capture_logs

from home_platform.sentinel.state import (
    FILENAME,
    Resume,
    ResumeError,
    resumed,
    write,
)

SEQNUM = "a468490dd4e24a368a4e1319b6c4fa25"
BOOT = "4bfd46c972254952940e0caecfefcba2"
EARLIER = "0f1e2d3c4b5a69788796a5b4c3d2e1f0"


def make_cursor(index: int, boot: str = BOOT) -> str:
    return f"s={SEQNUM};i={index:x};b={boot};m=abd638bb7;t=65d31b95b10ab;x=b03d522c5ade81f2"


def place(tmp_path: Path) -> Path:
    return tmp_path / FILENAME


def test_a_cursor_from_this_boot_is_where_the_sentinel_resumes(tmp_path: Path) -> None:
    file = place(tmp_path)
    write(file, make_cursor(7))

    assert resumed(file, BOOT) == make_cursor(7)


def test_a_cursor_from_an_earlier_boot_starts_the_boot_from_its_first_record(
    tmp_path: Path,
) -> None:
    file = place(tmp_path)
    write(file, make_cursor(7, boot=EARLIER))

    assert resumed(file, BOOT) is None


def test_no_file_yet_starts_the_boot_from_its_first_record(tmp_path: Path) -> None:
    with capture_logs() as logs:
        assert resumed(place(tmp_path), BOOT) is None

    assert logs == []


def test_a_file_that_cannot_be_parsed_is_logged_and_treated_as_absent(tmp_path: Path) -> None:
    file = place(tmp_path)
    file.write_text("{not json", encoding="utf-8")

    with capture_logs() as logs:
        assert resumed(file, BOOT) is None

    [entry] = [line for line in logs if line["event"].startswith("the stored journal cursor")]
    assert entry["log_level"] == "error"


def test_a_stored_value_that_is_not_a_cursor_is_refused(tmp_path: Path) -> None:
    file = place(tmp_path)
    file.write_text(json.dumps({"cursor": "--reverse"}), encoding="utf-8")

    with capture_logs() as logs:
        assert resumed(file, BOOT) is None

    [entry] = [line for line in logs if line["event"].startswith("the stored journal cursor")]
    assert entry["log_level"] == "error"
    assert "--reverse" not in entry["reason"]


def test_a_field_the_file_does_not_take_is_refused(tmp_path: Path) -> None:
    file = place(tmp_path)
    file.write_text(json.dumps({"cursor": make_cursor(1), "boot": BOOT}), encoding="utf-8")

    with capture_logs() as logs:
        assert resumed(file, BOOT) is None

    assert [line for line in logs if line["log_level"] == "error"]


def test_the_stored_file_holds_the_cursor_and_nothing_else(tmp_path: Path) -> None:
    file = place(tmp_path)

    write(file, make_cursor(3))

    assert json.loads(file.read_text(encoding="utf-8")) == {"cursor": make_cursor(3)}


def test_a_write_replaces_the_previous_resume_point(tmp_path: Path) -> None:
    file = place(tmp_path)
    write(file, make_cursor(1))

    write(file, make_cursor(2))

    assert resumed(file, BOOT) == make_cursor(2)
    assert not file.with_name(f"{file.name}.new").exists()


def test_the_boot_is_read_out_of_the_cursor() -> None:
    assert Resume(cursor=make_cursor(1)).boot == BOOT
    assert Resume(cursor=make_cursor(1, boot=EARLIER)).boot == EARLIER


def test_a_cursor_that_is_not_one_cannot_be_stored(tmp_path: Path) -> None:
    with pytest.raises(ResumeError):
        write(place(tmp_path), "; rm -rf /")
