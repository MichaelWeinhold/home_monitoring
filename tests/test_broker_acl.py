from pathlib import Path

import pytest

from home_platform.addons import known
from home_platform.bus.acl import FEEDS, PROBE, PROBED, Access, grants, render
from home_platform.bus.contracts import (
    ALL_CONTACT,
    ALL_ENERGY,
    ALL_HUMIDITY,
    ALL_POWER,
    ALL_SERVICE_STATUS,
    ALL_TEMPERATURE,
    NOTIFICATIONS,
    SERVICE_STATUS,
    service_status,
)
from home_platform.registry import Control, Feed, Outbound, Unit

ACL = Path(__file__).resolve().parents[1] / "deploy" / "mosquitto" / "acl"
BROKER_UNITS = tuple(unit for unit in known().units if unit.bus is not None)


def test_the_tracked_acl_is_what_the_registry_implies() -> None:
    assert ACL.read_text(encoding="utf-8") == render(), (
        f"{ACL.name} differs from the registry — write it from home_platform.bus.acl.render"
    )


def test_the_acl_has_no_pattern_line() -> None:
    for line in ACL.read_text(encoding="utf-8").splitlines():
        assert not line.startswith("pattern"), line


def test_every_broker_unit_has_exactly_one_account_in_the_acl() -> None:
    users = [
        line.removeprefix("user ")
        for line in ACL.read_text(encoding="utf-8").splitlines()
        if line.startswith("user ")
    ]

    assert users == [unit.bus for unit in BROKER_UNITS]


@pytest.mark.parametrize("unit", BROKER_UNITS, ids=lambda unit: unit.name)
def test_a_unit_writes_only_its_own_topics(unit: Unit) -> None:
    written = [grant.filter for grant in grants(unit) if grant.access is Access.WRITE]

    assert unit.bus is not None
    assert written[0] == service_status(unit.bus).path
    assert all(path.split("/")[2] == unit.bus for path in written)
    assert not any("+" in path or "#" in path for path in written)
    assert len(written) == (2 if unit.alerts else 1)


def test_each_feed_has_exactly_one_reader() -> None:
    readers = {feed: [unit.bus for unit in BROKER_UNITS if feed in unit.reads] for feed in Feed}

    assert readers == {
        Feed.STATUS: ["platform-ui"],
        Feed.ALERTS: ["notifier"],
        Feed.READINGS: ["readings"],
    }
    assert {
        Feed.STATUS: (ALL_SERVICE_STATUS.filter,),
        Feed.ALERTS: (NOTIFICATIONS.filter,),
        Feed.READINGS: (
            ALL_TEMPERATURE.filter,
            ALL_HUMIDITY.filter,
            ALL_POWER.filter,
            ALL_ENERGY.filter,
            ALL_CONTACT.filter,
        ),
    } == FEEDS


def test_the_reading_account_reads_the_sensor_topics_and_nothing_of_the_platform() -> None:
    read = {
        grant.filter
        for unit in BROKER_UNITS
        if unit.bus == "readings"
        for grant in grants(unit)
        if grant.access is Access.READ
    }

    assert read == set(FEEDS[Feed.READINGS])
    assert all(path.startswith("home/+/+/") for path in read)


def test_the_probe_feed_is_retained_so_a_refused_read_is_observable() -> None:
    assert FEEDS[PROBE] == (PROBED,)
    assert ALL_SERVICE_STATUS.filter == PROBED
    assert SERVICE_STATUS.retain
    assert {unit.bus for unit in BROKER_UNITS if PROBE in unit.reads} == {"platform-ui"}


def test_a_unit_added_to_the_registry_changes_the_acl() -> None:
    added = Unit("sensor.service", Control.WATCH, Outbound.LOOPBACK, bus="sensor-kitchen")

    assert render((*known().units, added)) != render()
    assert render((*known().units, added)).endswith(
        f"user sensor-kitchen\ntopic write {service_status('sensor-kitchen').path}\n"
    )


def test_a_unit_without_a_bus_name_has_no_account() -> None:
    assert grants(Unit("pi-wifi.timer", Control.WATCH, Outbound.NONE)) == ()
    assert "pi-sleep" not in render()
