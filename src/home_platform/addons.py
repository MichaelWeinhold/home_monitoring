import re
from collections.abc import Iterable, Mapping
from dataclasses import dataclass
from functools import cache
from importlib.metadata import entry_points
from pathlib import Path
from typing import Final, Protocol

from home_platform.config_file import AddonsTable, section
from home_platform.registry import CORE, Registry, Unit

GROUP: Final = "home_monitoring.addons"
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
