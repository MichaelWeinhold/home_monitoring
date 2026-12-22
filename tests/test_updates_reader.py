import gzip
from datetime import UTC, datetime
from pathlib import Path

import pytest

from home_platform.capabilities import CapabilityError
from home_platform.profile import Profile
from home_platform.updates.reader import (
    EEPROM,
    QUERY,
    REPORTS_BY_STATUS,
    UPGRADABLE,
    Paths,
    Shell,
    entries_of,
    firmware_of,
    flavour_of,
    is_attended,
    kernel_of,
    last_attended_of,
    metapackage_of,
    pending_of,
    read,
)
from home_platform.updates.state import UpdatesError

RELEASE = "6.18.50+rpt-rpi-2712"

UPGRADABLE_OUTPUT = """Listing...
libcamera-ipa/stable 0.7.2+rpt20260817-1 arm64 [upgradable from: 0.6.0+rpt20251202-1]
rpicam-apps/stable,stable 1.13.0-1 all [upgradable from: 1.10.1-1]
xz-utils/stable-security 5.8.1-1+deb13u2 arm64 [upgradable from: 5.8.1-1+deb13u1]
openssh-server/trixie-security 1:10.0p1-7+deb13u4 arm64 [upgradable from: 1:10.0p1-7+deb13u1]
"""

EEPROM_OUTPUT = """BOOTLOADER: up to date
   CURRENT: Mon Dec  8 07:29:54 PM UTC 2025 (1765222194)
    LATEST: Fri Sep 25 03:59:09 PM UTC 2026 (1790351949)
   RELEASE: default (/usr/lib/firmware/raspberrypi/bootloader-2712/default)
"""

HISTORY_LOG = """Start-Date: 2026-03-15  10:59:46
Commandline: apt upgrade
Requested-By: michi (1000)
End-Date: 2026-03-15  11:02:01

Start-Date: 2026-10-10  00:12:37
Commandline: apt upgrade
Requested-By: michi (1000)
End-Date: 2026-10-10  00:17:56

Start-Date: 2026-10-10  00:22:03
Commandline: apt install unattended-upgrades
Requested-By: michi (1000)
End-Date: 2026-10-10  00:22:11
"""


class Fake:
    def __init__(self, answers: dict[tuple[str, ...], str]) -> None:
        self.answers = answers
        self.asked: list[tuple[str, ...]] = []

    def run(self, command: tuple[str, ...]) -> str:
        self.asked.append(command)
        return self.answers[command]


def test_the_pending_count_separates_security_from_everything_else() -> None:
    pending = pending_of(UPGRADABLE_OUTPUT)

    assert pending.total == 4
    assert pending.security == 2


def test_the_listing_header_is_not_a_package() -> None:
    assert pending_of("Listing...\n").total == 0
    assert pending_of("").total == 0


def test_a_multi_suite_line_without_security_is_not_counted_as_one() -> None:
    assert pending_of("rpicam-apps/stable,stable 1.13.0-1 all [upgradable from: x]").security == 0


def test_the_flavour_comes_out_of_the_running_release() -> None:
    assert flavour_of(RELEASE) == "rpi-2712"
    assert metapackage_of(RELEASE) == "linux-image-rpi-2712"


def test_a_release_that_is_not_the_pis_is_refused_rather_than_guessed() -> None:
    with pytest.raises(UpdatesError, match="names no flavour"):
        flavour_of("6.11.0-19-generic")


def test_the_booting_kernel_comes_from_the_metapackage() -> None:
    kernel = kernel_of(RELEASE, "linux-image-6.18.50+rpt-rpi-2712")

    assert kernel.booting == RELEASE
    assert not kernel.reboot_pending


def test_a_newer_installed_kernel_is_a_pending_reboot() -> None:
    kernel = kernel_of("6.12.62+rpt-rpi-2712", "linux-image-6.18.50+rpt-rpi-2712, initramfs-tools")

    assert kernel.booting == RELEASE
    assert kernel.reboot_pending


def test_a_metapackage_with_no_versioned_image_is_refused() -> None:
    with pytest.raises(UpdatesError, match="no versioned image"):
        kernel_of(RELEASE, "initramfs-tools | linux-initramfs-tool")


def test_the_firmware_pair_is_read_from_the_epochs_and_not_the_prose() -> None:
    firmware = firmware_of(EEPROM_OUTPUT)

    assert firmware.current == datetime.fromtimestamp(1765222194, UTC)
    assert firmware.latest == datetime.fromtimestamp(1790351949, UTC)
    assert firmware.behind


def test_up_to_date_in_the_output_does_not_make_the_bootloader_current() -> None:
    assert "up to date" in EEPROM_OUTPUT
    assert firmware_of(EEPROM_OUTPUT).behind


def test_a_bootloader_at_its_latest_is_not_behind() -> None:
    output = "   CURRENT: x (1790351949)\n    LATEST: y (1790351949)\n"

    assert not firmware_of(output).behind


def test_output_without_the_pair_is_refused() -> None:
    with pytest.raises(UpdatesError, match="no CURRENT and LATEST"):
        firmware_of("BOOTLOADER: up to date\n")


def test_an_unattended_run_is_not_an_attended_upgrade() -> None:
    assert not is_attended("/usr/bin/unattended-upgrade")
    assert is_attended("apt upgrade")
    assert is_attended("apt full-upgrade")
    assert is_attended("apt-get dist-upgrade")
    assert is_attended("packagekit role='update-packages'")
    assert not is_attended("apt install unattended-upgrades")


def test_the_last_attended_upgrade_is_the_newest_one(tmp_path: Path) -> None:
    history = tmp_path / "history.log"
    history.write_text(HISTORY_LOG, encoding="utf-8")

    found = last_attended_of(history)

    assert found is not None
    assert found.date() == datetime(2026, 10, 10, tzinfo=UTC).date()
    assert found.hour == 0


def test_a_rotated_gzip_log_is_read_too(tmp_path: Path) -> None:
    history = tmp_path / "history.log"
    history.write_text("", encoding="utf-8")
    rotated = tmp_path / "history.log.2.gz"
    rotated.write_bytes(gzip.compress(HISTORY_LOG.encode("utf-8")))

    found = last_attended_of(history)

    assert found is not None
    assert found.year == 2026


def test_a_history_with_no_upgrade_reports_none_rather_than_a_date(tmp_path: Path) -> None:
    history = tmp_path / "history.log"
    history.write_text("Start-Date: 2026-10-10  00:22:03\nCommandline: apt install vim\n", "utf-8")

    assert last_attended_of(history) is None


def test_an_absent_history_is_none_and_not_an_error(tmp_path: Path) -> None:
    assert last_attended_of(tmp_path / "history.log") is None


def test_a_malformed_timestamp_drops_the_entry_rather_than_the_file() -> None:
    assert entries_of("Start-Date: 2026-13-45  99:99:99\nCommandline: apt upgrade\n") == []


def test_the_reading_refuses_a_profile_without_packages_before_it_touches_a_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    touched: list[Path] = []
    monkeypatch.setattr(
        "home_platform.updates.reader.last_attended_of", lambda path: touched.append(path)
    )
    fake = Fake(
        {
            UPGRADABLE: UPGRADABLE_OUTPUT,
            (*QUERY, "linux-image-rpi-2712"): "linux-image-6.18.50+rpt-rpi-2712",
            EEPROM: EEPROM_OUTPUT,
        }
    )

    with pytest.raises(CapabilityError, match="packages"):
        read(Profile.DEVELOPMENT, fake, Paths(history=tmp_path / "history.log"))

    assert fake.asked == []
    assert touched == []


def test_the_reading_asks_the_three_commands_and_nothing_else(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("platform.uname", lambda: _Uname(RELEASE))
    history = tmp_path / "history.log"
    history.write_text(HISTORY_LOG, encoding="utf-8")
    fake = Fake(
        {
            UPGRADABLE: UPGRADABLE_OUTPUT,
            (*QUERY, "linux-image-rpi-2712"): "linux-image-6.18.50+rpt-rpi-2712",
            EEPROM: EEPROM_OUTPUT,
        }
    )

    reading = read(
        Profile.PRODUCTION,
        fake,
        Paths(history=history, flag=tmp_path / "flag"),
    )

    assert fake.asked == [UPGRADABLE, (*QUERY, "linux-image-rpi-2712"), EEPROM]
    assert reading.pending.security == 2
    assert not reading.reboot_pending
    assert reading.firmware.behind


def test_the_reboot_flag_alone_is_a_pending_reboot(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("platform.uname", lambda: _Uname(RELEASE))
    flag = tmp_path / "reboot-required"
    flag.write_text("", encoding="utf-8")
    fake = Fake(
        {
            UPGRADABLE: "Listing...\n",
            (*QUERY, "linux-image-rpi-2712"): "linux-image-6.18.50+rpt-rpi-2712",
            EEPROM: EEPROM_OUTPUT,
        }
    )

    reading = read(
        Profile.PRODUCTION,
        fake,
        Paths(history=tmp_path / "history.log", flag=flag),
    )

    assert not reading.kernel.reboot_pending
    assert reading.reboot_pending


def stub(directory: Path, name: str, script: str) -> None:
    tool = directory / name
    tool.write_text(f"#!/bin/sh\n{script}\n", encoding="utf-8")
    tool.chmod(0o755)


def test_a_bootloader_update_being_available_is_a_reading_and_not_a_failure(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stub(
        tmp_path,
        "rpi-eeprom-update",
        "printf '%s\\n' '   CURRENT: x (1765222194)' '    LATEST: y (1790351949)'\nexit 1",
    )
    monkeypatch.setenv("PATH", str(tmp_path))

    firmware = firmware_of(Shell(Profile.PRODUCTION).run(EEPROM))

    assert firmware.behind


def test_a_tool_that_fails_outright_is_still_refused_even_when_its_status_may_carry_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stub(tmp_path, "rpi-eeprom-update", "echo '* Must be run as root' >&2\nexit 1")
    monkeypatch.setenv("PATH", str(tmp_path))

    with pytest.raises(UpdatesError, match="no CURRENT and LATEST"):
        firmware_of(Shell(Profile.PRODUCTION).run(EEPROM))


def test_a_tool_whose_status_carries_nothing_still_refuses_a_non_zero_one(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stub(tmp_path, "apt", "printf 'Listing...\\n'\nexit 1")
    monkeypatch.setenv("PATH", str(tmp_path))

    with pytest.raises(UpdatesError, match="failed"):
        Shell(Profile.PRODUCTION).run(UPGRADABLE)


def test_a_failing_command_carries_what_it_wrote_to_stderr(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    stub(tmp_path, "apt", "echo 'E: Could not get lock /var/lib/dpkg/lock-frontend' >&2\nexit 100")
    monkeypatch.setenv("PATH", str(tmp_path))

    with pytest.raises(UpdatesError, match="Could not get lock"):
        Shell(Profile.PRODUCTION).run(UPGRADABLE)


def test_only_the_bootloader_tool_reports_through_its_exit_status() -> None:
    assert frozenset({EEPROM}) == REPORTS_BY_STATUS


def test_the_shell_refuses_to_run_anything_off_the_pi() -> None:
    with pytest.raises(CapabilityError, match="packages"):
        Shell(Profile.DEVELOPMENT).run(UPGRADABLE)


def test_the_shell_reports_a_failed_command_rather_than_returning_nothing() -> None:
    with pytest.raises(UpdatesError, match="failed"):
        Shell(Profile.PRODUCTION).run(("definitely-not-a-command-on-this-machine",))


class _Uname:
    def __init__(self, release: str) -> None:
        self.release = release
