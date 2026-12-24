import tomllib
from dataclasses import dataclass
from pathlib import Path

import pytest

from briefing_agent.addon import ADDON as BRIEFING
from giveaway_agent.addon import ADDON as GIVEAWAYS
from home_platform.addons import (
    DISTRIBUTION,
    Addon,
    AddonError,
    compose,
    configured,
    distributions,
    installed,
    known,
    manifests,
    plan,
    sources,
)
from home_platform.bus.acl import render
from home_platform.config_file import ConfigFileError
from home_platform.registry import CORE, Control, Outbound, RegistryError, Start, Unit

ROOT = Path(__file__).resolve().parents[1]
EXTRA = Unit("extra.service", Control.WATCH, Outbound.NONE)
PACKAGED = {"one": "home-one", "two": "home-two"}


@dataclass(frozen=True)
class Dist:
    name: str


@dataclass(frozen=True)
class Shipped:
    name: str
    dist: Dist | None


@dataclass(frozen=True)
class Point:
    name: str
    value: object

    def load(self) -> object:
        if isinstance(self.value, Exception):
            raise self.value
        return self.value


def written(tmp_path: Path, text: str) -> Path:
    path = tmp_path / "config.toml"
    path.write_text(text, encoding="utf-8")
    return path


def test_the_installed_add_ons_are_the_briefing_agent_and_the_giveaway_library() -> None:
    assert dict(installed()) == {"briefing": BRIEFING, "giveaways": GIVEAWAYS}


def test_the_briefing_agent_declares_its_unit_and_the_library_declares_none() -> None:
    assert [unit.name for unit in BRIEFING.units] == ["briefing-agent.service"]
    assert GIVEAWAYS.units == ()


def test_no_add_on_unit_is_a_core_row() -> None:
    assert not {unit.name for unit in CORE.units} & {
        unit.name for addon in installed().values() for unit in addon.units
    }


def test_the_known_registry_is_core_rows_then_every_installed_manifest() -> None:
    assert known().units == (
        *CORE.units,
        *(unit for addon in installed().values() for unit in addon.units),
    )


def test_an_enabled_add_on_follows_core_in_the_order_it_is_enabled() -> None:
    found = {"one": Addon("one", (EXTRA,)), "two": Addon("two")}

    assert compose(("one", "two"), found).units == (*CORE.units, EXTRA)
    assert compose((), found).units == CORE.units


def test_an_enabled_add_on_that_is_not_installed_raises() -> None:
    with pytest.raises(AddonError, match=r"names missing, which is not installed"):
        compose(("missing",), {"one": Addon("one")})


def test_an_add_on_unit_that_repeats_a_core_row_raises() -> None:
    with pytest.raises(RegistryError, match=r"platform-ui\.service"):
        compose(("one",), {"one": Addon("one", (CORE.by_name["platform-ui.service"],))})


@pytest.mark.parametrize("name", ["", "Briefing", "1st", "a_b", "x" * 33])
def test_an_add_on_name_outside_the_config_pattern_raises(name: str) -> None:
    with pytest.raises(AddonError, match="is not an add-on name"):
        Addon(name)


def test_a_manifest_is_read_through_its_entry_point() -> None:
    assert manifests([Point("two", Addon("two")), Point("one", Addon("one"))]) == {
        "one": Addon("one"),
        "two": Addon("two"),
    }


@pytest.mark.parametrize(
    ("point", "message"),
    [
        (Point("one", ImportError("no module")), "could not be loaded: no module"),
        (Point("one", AttributeError("no ADDON")), "could not be loaded: no ADDON"),
        (Point("one", "one"), "names a str, not an Addon"),
        (Point("one", Addon("two")), "declares itself as two"),
    ],
)
def test_a_manifest_that_is_not_its_add_on_raises(point: Point, message: str) -> None:
    with pytest.raises(AddonError, match=message):
        manifests([point])


def test_an_add_on_installed_twice_raises() -> None:
    with pytest.raises(AddonError, match="installed more than once"):
        manifests([Point("one", Addon("one")), Point("one", Addon("one"))])


def test_the_configured_registry_reads_addons_enabled(tmp_path: Path) -> None:
    config = written(tmp_path, '[addons]\nenabled = ["briefing"]\n')

    assert configured(config).units == (*CORE.units, *BRIEFING.units)


def test_with_no_add_on_enabled_the_configured_registry_is_core_alone(tmp_path: Path) -> None:
    assert configured(written(tmp_path, "")).units == CORE.units


def test_the_example_config_composes() -> None:
    assert "briefing-agent.service" in configured(ROOT / "config.example.toml").by_name


def test_an_add_on_the_config_cannot_name_fails_as_a_config_error(tmp_path: Path) -> None:
    with pytest.raises(ConfigFileError, match=r"\[addons\]"):
        configured(written(tmp_path, '[addons]\nenabled = ["Briefing"]\n'))


SERVED = Unit(
    "served.service",
    Control.WATCH,
    Outbound.NONE,
    user="served",
    start=Start.RESTART,
    entry="served",
)


def test_the_plan_lists_core_then_each_enabled_add_on_s_shipped_units_with_owners() -> None:
    found = {"one": Addon("one", (SERVED,)), "two": Addon("two")}

    lines = plan(("one",), found, PACKAGED).lines

    assert lines[:3] == ("package home-monitoring", "package home-one", "addon one")
    assert lines[3].endswith(" core")
    assert lines[-1] == "unit served.service served ExecStart=served restart one"
    assert len(lines) == 4 + sum(unit.shipped for unit in CORE.units)


def test_the_plan_names_each_unit_of_a_turned_off_add_on_with_its_user() -> None:
    found = {"one": Addon("one", (SERVED, EXTRA)), "two": Addon("two")}

    lines = plan((), found, PACKAGED).lines

    assert lines[0] == "package home-monitoring"
    assert not any(line.startswith(("addon ", "package home-")) for line in lines[1:])
    assert lines[-2:] == ("off one served.service served", "off one extra.service -")


def test_the_plan_refuses_an_enabled_add_on_that_is_not_installed() -> None:
    with pytest.raises(AddonError, match="missing"):
        plan(("missing",), {"one": Addon("one")})


def test_every_shipped_unit_with_a_user_names_the_entry_point_it_starts() -> None:
    for unit in known().units:
        if unit.shipped:
            assert (unit.entry is None) is (unit.user is None), unit.name


def test_an_enabled_add_on_s_broker_account_is_rendered_after_core_s() -> None:
    talking = Unit("talking.service", Control.WATCH, Outbound.LOOPBACK, bus="talking")
    found = {"one": Addon("one", (talking,))}

    composed = render(compose(("one",), found).units)

    assert composed.startswith(render())
    assert composed.removeprefix(render()).strip().splitlines()[0] == "user talking"
    assert render(compose((), found).units) == render()


def test_core_s_distribution_is_the_root_project() -> None:
    with (ROOT / "pyproject.toml").open("rb") as file:
        assert tomllib.load(file)["project"]["name"] == DISTRIBUTION


def test_each_installed_add_on_ships_in_its_own_distribution_or_core_s_until_it_moves() -> None:
    assert dict(distributions()) == {"briefing": DISTRIBUTION, "giveaways": "home-giveaways"}


def test_an_add_on_s_distribution_is_read_through_its_entry_point() -> None:
    points = [Shipped("one", Dist("home-one")), Shipped("two", Dist("home-monitoring"))]

    assert sources(points) == {"one": "home-one", "two": "home-monitoring"}


def test_an_add_on_with_no_distribution_raises() -> None:
    with pytest.raises(AddonError, match="belongs to no installed distribution"):
        sources([Shipped("one", None)])


def test_the_plan_syncs_core_and_each_enabled_add_on_s_distribution_once() -> None:
    found = {"one": Addon("one"), "two": Addon("two"), "three": Addon("three")}
    packaged = {"one": DISTRIBUTION, "two": "home-two", "three": "home-two"}

    assert plan(("one", "two", "three"), found, packaged).packages == (DISTRIBUTION, "home-two")
