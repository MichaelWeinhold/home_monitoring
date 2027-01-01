import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from functools import cache
from importlib.metadata import entry_points
from pathlib import Path
from typing import Final, Protocol

from home_platform.config_file import CORE as OWNER
from home_platform.config_file import AddonsTable, section
from home_platform.registry import CORE, Registry, Unit

GROUP: Final = "home_monitoring.addons"
DISTRIBUTION: Final = "home-monitoring"
NAME: Final = re.compile(r"^[a-z][a-z0-9-]{0,31}$")


class AddonError(RuntimeError):
    pass


@dataclass(frozen=True, slots=True)
class Addon:
    name: str
    units: tuple[Unit, ...] = ()

    def __post_init__(self) -> None:
        if NAME.fullmatch(self.name) is None:
            raise AddonError(f"{self.name!r} is not an add-on name, which [addons] enabled takes")


class Point(Protocol):
    @property
    def name(self) -> str: ...

    def load(self) -> object: ...


def manifest(point: Point) -> Addon:
    try:
        found = point.load()
    except (ImportError, AttributeError) as error:
        raise AddonError(f"the add-on {point.name} could not be loaded: {error}") from error
    if not isinstance(found, Addon):
        raise AddonError(f"the add-on {point.name} names a {type(found).__name__}, not an Addon")
    if found.name != point.name:
        raise AddonError(f"the add-on {point.name} declares itself as {found.name}")
    return found


def manifests(points: Iterable[Point]) -> dict[str, Addon]:
    found: dict[str, Addon] = {}
    for point in points:
        if point.name in found:
            raise AddonError(f"the add-on {point.name} is installed more than once")
        found[point.name] = manifest(point)
    return dict(sorted(found.items()))


@cache
def installed() -> Mapping[str, Addon]:
    return manifests(entry_points(group=GROUP))


class Named(Protocol):
    @property
    def name(self) -> str: ...


class Packaged(Protocol):
    @property
    def name(self) -> str: ...

    @property
    def dist(self) -> Named | None: ...


def sources(points: Iterable[Packaged]) -> dict[str, str]:
    found: dict[str, str] = {}
    for point in points:
        if point.dist is None:
            raise AddonError(f"the add-on {point.name} belongs to no installed distribution")
        found[point.name] = point.dist.name
    return found


@cache
def distributions() -> Mapping[str, str]:
    return sources(entry_points(group=GROUP))


def compose(enabled: Iterable[str], found: Mapping[str, Addon] | None = None) -> Registry:
    available = installed() if found is None else found
    wanted = tuple(enabled)
    missing = [name for name in wanted if name not in available]
    if missing:
        raise AddonError(
            f"[addons] enabled names {', '.join(missing)}, which is not installed. "
            "Sync it with uv, or take it out of [addons] enabled"
        )
    return Registry((*CORE.units, *(unit for name in wanted for unit in available[name].units)))


@cache
def known() -> Registry:
    return compose(installed())


def configured(config: Path) -> Registry:
    return compose(section(config, "addons", AddonsTable).enabled)


@dataclass(frozen=True, slots=True)
class Owned:
    owner: str
    unit: Unit

    @property
    def row(self) -> str:
        user = self.unit.user or "-"
        entry = "-" if self.unit.entry is None else f"{self.unit.directive}={self.unit.entry}"
        return f"unit {self.unit.name} {user} {entry} {self.unit.start} {self.owner}"

    @property
    def retired(self) -> str:
        return f"off {self.owner} {self.unit.name} {self.unit.user or '-'}"


@dataclass(frozen=True, slots=True)
class Plan:
    packages: tuple[str, ...]
    enabled: tuple[str, ...]
    units: tuple[Owned, ...]
    off: tuple[Owned, ...]

    @property
    def lines(self) -> tuple[str, ...]:
        return (
            *(f"package {name}" for name in self.packages),
            *(f"addon {name}" for name in self.enabled),
            *(owned.row for owned in self.units if owned.unit.shipped),
            *(owned.retired for owned in self.off),
        )


def plan(
    enabled: Iterable[str],
    found: Mapping[str, Addon] | None = None,
    packaged: Mapping[str, str] | None = None,
) -> Plan:
    available = installed() if found is None else found
    wanted = tuple(enabled)
    compose(wanted, available)
    owners = distributions() if packaged is None else packaged
    return Plan(
        tuple(dict.fromkeys((DISTRIBUTION, *(owners[name] for name in wanted)))),
        wanted,
        (
            *(Owned(OWNER, unit) for unit in CORE.units),
            *(Owned(name, unit) for name in wanted for unit in available[name].units),
        ),
        tuple(
            Owned(name, unit)
            for name, addon in available.items()
            if name not in wanted
            for unit in addon.units
        ),
    )
