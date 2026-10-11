from datetime import UTC, datetime, timedelta

from home_platform.bus.contracts import Severity
from home_platform.updates.state import (
    STALE_AFTER,
    Firmware,
    Kernel,
    Pending,
    Reading,
    Reason,
    body_of,
    detail_of,
    severity_of,
    title_of,
)

NOW = datetime(2026, 10, 10, 6, 40, tzinfo=UTC)
CURRENT = datetime(2025, 12, 8, tzinfo=UTC)
LATEST = datetime(2026, 9, 25, tzinfo=UTC)


def reading(
    total: int = 0,
    security: int = 0,
    running: str = "6.18.50+rpt-rpi-2712",
    booting: str = "6.18.50+rpt-rpi-2712",
    firmware: Firmware | None = None,
    attended: datetime | None = None,
    flagged: bool = False,
) -> Reading:
    return Reading(
        pending=Pending(total=total, security=security),
        kernel=Kernel(running=running, booting=booting),
        firmware=firmware if firmware is not None else Firmware(current=LATEST, latest=LATEST),
        last_attended=attended if attended is not None else NOW - timedelta(days=1),
        last_unattended=NOW,
        flagged=flagged,
    )


def test_a_quiet_host_is_due_for_nothing() -> None:
    assert reading().reasons(NOW) == ()
    assert severity_of(()) is Severity.INFO


def test_a_pending_security_update_is_critical() -> None:
    reasons = reading(total=3, security=1).reasons(NOW)

    assert reasons == (Reason.SECURITY,)
    assert severity_of(reasons) is Severity.CRITICAL


def test_pending_packages_that_are_not_security_are_due_for_nothing() -> None:
    assert reading(total=18, security=0).reasons(NOW) == ()


def test_an_upgrade_older_than_the_threshold_is_a_warning() -> None:
    reasons = reading(attended=NOW - STALE_AFTER - timedelta(seconds=1)).reasons(NOW)

    assert reasons == (Reason.STALE,)
    assert severity_of(reasons) is Severity.WARNING


def test_an_upgrade_exactly_at_the_threshold_is_not_yet_stale() -> None:
    assert reading(attended=NOW - STALE_AFTER).reasons(NOW) == ()


def test_a_host_that_was_never_upgraded_is_stale() -> None:
    found = Reading(
        pending=Pending(total=0, security=0),
        kernel=Kernel(running="a", booting="a"),
        firmware=Firmware(current=LATEST, latest=LATEST),
        last_attended=None,
        last_unattended=None,
        flagged=False,
    )

    assert found.reasons(NOW) == (Reason.STALE,)
    assert found.attended_age(NOW) is None


def test_a_kernel_waiting_for_a_reboot_is_a_warning() -> None:
    reasons = reading(booting="6.18.51+rpt-rpi-2712").reasons(NOW)

    assert reasons == (Reason.REBOOT,)


def test_the_reboot_flag_is_a_warning_on_its_own() -> None:
    assert reading(flagged=True).reasons(NOW) == (Reason.REBOOT,)


def test_a_bootloader_behind_its_release_is_a_warning() -> None:
    reasons = reading(firmware=Firmware(current=CURRENT, latest=LATEST)).reasons(NOW)

    assert reasons == (Reason.FIRMWARE,)


def test_the_worst_reason_sets_the_severity() -> None:
    found = reading(
        total=5,
        security=2,
        firmware=Firmware(current=CURRENT, latest=LATEST),
        flagged=True,
    )
    reasons = found.reasons(NOW)

    assert len(reasons) == 3
    assert severity_of(reasons) is Severity.CRITICAL


def test_the_detail_carries_the_counts_and_the_age() -> None:
    detail = detail_of(reading(total=18, security=0, attended=NOW - timedelta(days=4)), NOW)

    assert "18 pending" in detail
    assert "0 security" in detail
    assert "attended 4 days ago" in detail


def test_the_detail_says_never_when_nothing_was_ever_upgraded() -> None:
    found = Reading(
        pending=Pending(total=1, security=0),
        kernel=Kernel(running="a", booting="a"),
        firmware=Firmware(current=LATEST, latest=LATEST),
        last_attended=None,
        last_unattended=None,
        flagged=False,
    )

    assert "attended never" in detail_of(found, NOW)


def test_the_detail_names_the_bootloader_dates_when_it_is_behind() -> None:
    detail = detail_of(reading(firmware=Firmware(current=CURRENT, latest=LATEST)), NOW)

    assert "2025-12-08" in detail
    assert "2026-09-25" in detail


def test_one_reason_titles_itself_and_several_are_counted() -> None:
    assert title_of((Reason.SECURITY,)) == f"The Pi: {Reason.SECURITY.value}"
    assert "2 things" in title_of((Reason.SECURITY, Reason.REBOOT))


def test_the_body_lists_every_reason_and_then_the_detail() -> None:
    found = reading(total=2, security=1, flagged=True)
    reasons = found.reasons(NOW)

    body = body_of(found, reasons, NOW)

    assert body.splitlines()[:2] == [Reason.SECURITY.value, Reason.REBOOT.value]
    assert body.splitlines()[-1] == detail_of(found, NOW)


def test_the_threshold_is_a_month_plus_slack() -> None:
    assert timedelta(days=35) == STALE_AFTER
