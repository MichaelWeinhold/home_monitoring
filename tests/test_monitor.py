import asyncio
from collections.abc import Callable
from dataclasses import replace
from datetime import timedelta
from pathlib import Path

import pytest

from home_platform.capabilities import CapabilityError
from home_platform.host import (
    Load,
    Usage,
    boot,
    fan,
    load,
    memory,
    storage,
    undervoltage,
    uptime,
)
from home_platform.profile import Profile
from home_platform.ui.history import EMPTY, Past
from home_platform.ui.monitor import (
    READERS,
    UNAVAILABLE,
    Gauge,
    Level,
    Monitor,
    Sources,
    Space,
    Temperature,
    Uptime,
    above,
    size,
    usage,
)

LOADAVG = "0.52 0.31 0.25 1/245 1234\n"
MEMINFO = "MemTotal:        4146880 kB\nMemFree:          100000 kB\nMemAvailable:    3548144 kB\n"


def written(path: Path, text: str) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="ascii")
    return path


def hwmon(root: Path, volt: str = "0\n", speed: str = "3200\n") -> Path:
    written(root / "hwmon0" / "name", "cpu_thermal\n")
    (root / "hwmon1").mkdir()
    written(root / "hwmon2" / "name", "pwmfan\n")
    written(root / "hwmon2" / "fan1_input", speed)
    written(root / "hwmon3" / "name", "rpi_volt\n")
    written(root / "hwmon3" / "in0_lcrit_alarm", volt)
    return root


def test_memory_is_read_in_bytes(tmp_path: Path) -> None:
    reading = memory(Profile.PRODUCTION, written(tmp_path / "meminfo", MEMINFO))

    assert reading == Usage(4146880 * 1024, 3548144 * 1024)
    assert reading.fraction == pytest.approx(1 - 3548144 / 4146880)


@pytest.mark.parametrize(
    ("content", "complaint"),
    [
        pytest.param("MemTotal: 4146880 kB\n", "no MemAvailable", id="no available line"),
        pytest.param("MemTotal: lots\nMemAvailable: some\n", "rather than a size", id="nonsense"),
    ],
)
def test_unreadable_memory_is_reported_not_guessed(
    tmp_path: Path, content: str, complaint: str
) -> None:
    source = written(tmp_path / "meminfo", content)

    with pytest.raises(CapabilityError, match=complaint):
        memory(Profile.PRODUCTION, source)


def test_uptime_is_the_first_field(tmp_path: Path) -> None:
    source = written(tmp_path / "uptime", "1703.92 6725.20\n")

    assert uptime(Profile.PRODUCTION, source) == timedelta(seconds=1703.92)


@pytest.mark.parametrize("raw", ["", "soon"])
def test_a_nonsense_uptime_is_reported_not_guessed(tmp_path: Path, raw: str) -> None:
    with pytest.raises(CapabilityError, match="rather than an uptime"):
        uptime(Profile.PRODUCTION, written(tmp_path / "uptime", raw))


def test_storage_measures_the_filesystem_holding_the_path(tmp_path: Path) -> None:
    reading = storage(Profile.PRODUCTION, tmp_path)

    assert reading.total > 0
    assert 0 <= reading.free <= reading.total


def test_storage_of_an_absent_path_is_reported_not_guessed(tmp_path: Path) -> None:
    with pytest.raises(CapabilityError, match="could not be measured"):
        storage(Profile.PRODUCTION, tmp_path / "absent")


def test_load_takes_three_averages_and_counts_the_cores(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("os.cpu_count", lambda: 4)
    source = written(tmp_path / "loadavg", LOADAVG)

    assert load(Profile.PRODUCTION, source) == Load(0.52, 0.31, 0.25, 4)


@pytest.mark.parametrize("raw", ["", "busy busy busy", "0.5 0.3"])
def test_a_nonsense_load_is_reported_not_guessed(tmp_path: Path, raw: str) -> None:
    with pytest.raises(CapabilityError, match="rather than a load"):
        load(Profile.PRODUCTION, written(tmp_path / "loadavg", raw))


def test_load_without_a_core_count_is_reported_not_guessed(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setattr("os.cpu_count", lambda: None)

    with pytest.raises(CapabilityError, match="number of cores"):
        load(Profile.PRODUCTION, written(tmp_path / "loadavg", LOADAVG))


@pytest.mark.parametrize(("raw", "sagging"), [("0\n", False), ("1\n", True)])
def test_undervoltage_is_found_by_sensor_name(tmp_path: Path, raw: str, sagging: bool) -> None:
    assert undervoltage(Profile.PRODUCTION, hwmon(tmp_path, volt=raw)) is sagging


def test_a_nonsense_undervoltage_alarm_is_reported_not_guessed(tmp_path: Path) -> None:
    with pytest.raises(CapabilityError, match="rather than an alarm"):
        undervoltage(Profile.PRODUCTION, hwmon(tmp_path, volt="2\n"))


def test_the_boot_id_is_read_without_its_dashes(tmp_path: Path) -> None:
    source = written(tmp_path / "boot_id", "0f3c2a1b-4d5e-6f70-8192-a3b4c5d6e7f8\n")

    assert boot(Profile.PRODUCTION, source) == "0f3c2a1b4d5e6f708192a3b4c5d6e7f8"


def test_a_malformed_boot_id_is_reported_not_guessed(tmp_path: Path) -> None:
    with pytest.raises(CapabilityError, match="rather than a boot id"):
        boot(Profile.PRODUCTION, written(tmp_path / "boot_id", "../../etc\n"))


def test_the_fan_speed_is_found_by_sensor_name(tmp_path: Path) -> None:
    assert fan(Profile.PRODUCTION, hwmon(tmp_path)) == 3200


def test_a_missing_sensor_is_reported_not_guessed(tmp_path: Path) -> None:
    written(tmp_path / "hwmon0" / "name", "cpu_thermal\n")

    with pytest.raises(CapabilityError, match="no pwmfan sensor"):
        fan(Profile.PRODUCTION, tmp_path)


def test_an_absent_sensor_root_is_reported_not_guessed(tmp_path: Path) -> None:
    with pytest.raises(CapabilityError, match="could not be listed"):
        undervoltage(Profile.PRODUCTION, tmp_path / "absent")


@pytest.mark.parametrize(
    "reader",
    [
        lambda root: memory(Profile.DEVELOPMENT, written(root / "meminfo", MEMINFO)),
        lambda root: uptime(Profile.DEVELOPMENT, written(root / "uptime", "1 2")),
        lambda root: storage(Profile.DEVELOPMENT, root),
        lambda root: load(Profile.DEVELOPMENT, written(root / "loadavg", LOADAVG)),
        lambda root: undervoltage(Profile.DEVELOPMENT, hwmon(root)),
        lambda root: fan(Profile.DEVELOPMENT, hwmon(root)),
    ],
)
def test_every_reading_refuses_off_the_pi(tmp_path: Path, reader: Callable[[Path], object]) -> None:
    with pytest.raises(CapabilityError, match="pi_hardware"):
        reader(tmp_path)


def sources(root: Path, volt: str = "0\n", degrees: str = "47950\n") -> Sources:
    return Sources(
        thermal=written(root / "temp", degrees),
        meminfo=written(root / "meminfo", MEMINFO),
        uptime=written(root / "uptime", "93784.5 1.0\n"),
        loadavg=written(root / "loadavg", LOADAVG),
        hwmon=hwmon(root / "hwmon", volt=volt),
        storage=root,
    )


def pi(chosen: Sources) -> Monitor:
    root = chosen.storage or Path()
    past = Past(Profile.PRODUCTION, root / "metrics.db", root / "boot-ledger.json")
    return Monitor(Profile.PRODUCTION, chosen, past)


def by_label(gauges: list[Gauge]) -> dict[str, Gauge]:
    return {gauge.label: gauge for gauge in gauges}


def test_the_pi_shows_every_reading(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr("os.cpu_count", lambda: 4)
    gauges = by_label(pi(sources(tmp_path)).gauges())

    assert list(gauges) == [label for label, _ in READERS]
    assert replace(gauges["CPU temperature"], spark=None, reading=None) == Gauge(
        "CPU temperature", "48.0 °C", "the SoC's own sensor", Level.OK
    )
    assert gauges["Memory"].value == "14%"
    assert gauges["Memory"].detail == "3.4 GB free of 4.0 GB"
    assert gauges["Uptime"].value == "1 d 2 h"
    assert gauges["Load"].value == "0.52"
    assert gauges["Load"].detail == "0.31 over 5 min, 0.25 over 15, on 4 cores"
    assert gauges["Power supply"].level is Level.OK
    assert gauges["Fan"].value == "3200 rpm"
    assert str(tmp_path) in gauges["Storage"].detail
    assert all(gauge.level is not Level.UNKNOWN for gauge in gauges.values())
    assert gauges["Uptime"].spark is None
    assert gauges["Power supply"].spark is None
    assert {gauge.spark.note for gauge in gauges.values() if gauge.spark} == {EMPTY}


def test_off_the_pi_every_reading_says_why_and_shows_no_value(tmp_path: Path) -> None:
    gauges = Monitor(Profile.DEVELOPMENT, sources(tmp_path)).gauges()

    assert len(gauges) == len(READERS)
    for gauge in gauges:
        assert gauge.value == UNAVAILABLE
        assert gauge.level is Level.UNKNOWN
        assert "pi_hardware" in gauge.detail


def test_one_broken_reading_leaves_the_others_standing(tmp_path: Path) -> None:
    gauges = by_label(pi(sources(tmp_path, degrees="warm")).gauges())

    assert gauges["CPU temperature"].value == UNAVAILABLE
    assert "rather than a temperature" in gauges["CPU temperature"].detail
    assert gauges["Memory"].level is not Level.UNKNOWN


def test_undervoltage_is_an_alert(tmp_path: Path) -> None:
    gauges = by_label(pi(sources(tmp_path, volt="1\n")).gauges())

    assert gauges["Power supply"].value == "under-voltage"
    assert gauges["Power supply"].level is Level.ALERT


@pytest.mark.parametrize(
    ("degrees", "level"),
    [("69999", Level.OK), ("70000", Level.WARN), ("80000", Level.ALERT)],
)
def test_the_temperature_warns_before_the_soc_throttles(
    tmp_path: Path, degrees: str, level: Level
) -> None:
    gauges = by_label(pi(sources(tmp_path, degrees=degrees)).gauges())

    assert gauges["CPU temperature"].level is level


@pytest.mark.parametrize(
    ("value", "level"), [(0.5, Level.OK), (0.8, Level.WARN), (0.95, Level.ALERT)]
)
def test_a_threshold_is_inclusive(value: float, level: Level) -> None:
    assert above(value, 0.8, 0.9) is level


def test_a_nearly_full_filesystem_is_an_alert() -> None:
    measured = usage(Usage(100 * 1024**3, 5 * 1024**3), "")

    assert measured == ("95%", "5.0 GB free of 100.0 GB", Level.ALERT)


@pytest.mark.parametrize(
    ("count", "text"),
    [(512, "512.0 B"), (2048, "2.0 KB"), (3 * 1024**3, "3.0 GB"), (2 * 1024**5, "2048.0 TB")],
)
def test_a_size_reads_in_binary_units(count: int, text: str) -> None:
    assert size(count) == text


async def test_the_change_stream_repeats_until_closed(tmp_path: Path) -> None:
    monitor = pi(sources(tmp_path))
    monitor.every = 0.01
    seen: list[list[Gauge]] = []

    async def follow() -> None:
        async for gauges in monitor.changes():
            seen.append(gauges)

    following = asyncio.create_task(follow())
    while len(seen) < 2:
        await asyncio.sleep(0.01)
    monitor.close()
    await asyncio.wait_for(following, 1)

    assert [gauge.label for gauge in seen[0]] == [gauge.label for gauge in seen[1]]


async def test_every_follower_shares_one_reading_per_tick(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    monitor = pi(sources(tmp_path))
    monitor.every = 0.05
    read = monitor.gauges
    ticks: list[int] = []

    def counted() -> list[Gauge]:
        ticks.append(1)
        return read()

    monkeypatch.setattr(monitor, "gauges", counted)
    seen: dict[int, list[list[Gauge]]] = {0: [], 1: [], 2: []}

    async def follow(follower: int) -> None:
        async for gauges in monitor.changes():
            seen[follower].append(gauges)

    following = [asyncio.create_task(follow(follower)) for follower in seen]
    while len(ticks) < 3:
        await asyncio.sleep(0.01)
    monitor.close()
    await asyncio.wait_for(asyncio.gather(*following), 1)

    assert all(len(each) <= len(ticks) for each in seen.values())
    assert all(each[0] is seen[0][0] for each in seen.values())


def test_a_reading_carries_its_quantity_in_base_units(tmp_path: Path) -> None:
    gauges = by_label(pi(sources(tmp_path)).gauges())

    assert gauges["Memory"].reading == Space(free_bytes=3548144 * 1024, total_bytes=4146880 * 1024)
    assert gauges["Uptime"].reading == Uptime(seconds=93784.5)
    assert gauges["CPU temperature"].reading == Temperature(celsius=47.95)
