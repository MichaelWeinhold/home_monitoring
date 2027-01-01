from ipaddress import ip_network
from pathlib import Path

import pytest

from deployed import DEPLOYS
from deployed import unit_file as deployed_unit
from home_platform.addons import known
from home_platform.registry import PRIVATE, RESOLVER, Destination, Outbound, Unit

ROOT = Path(__file__).resolve().parents[1] / "deploy"
KEYS = ("PrivateNetwork", "RestrictAddressFamilies", "IPAddressDeny", "IPAddressAllow")
KEYWORDS = frozenset({"any", "localhost", "link-local", "multicast"})
IP = "AF_UNIX AF_INET AF_INET6"


def unit_file(unit: Unit) -> Path:
    if unit.shipped:
        return deployed_unit(unit.name)
    return ROOT / unit.directory / "hardening.conf"


SERVICES = tuple(unit for unit in known().units if unit.name.endswith(".service"))
FILES = tuple(
    path for deploy in DEPLOYS for path in deploy.rglob("*") if path.suffix in (".service", ".conf")
)


def lines(path: Path) -> list[str]:
    return path.read_text(encoding="utf-8").splitlines()


def directives(path: Path) -> dict[str, list[str]]:
    found: dict[str, list[str]] = {key: [] for key in KEYS}
    for line in lines(path):
        key, _, value = line.partition("=")
        if key in found:
            found[key].append(value.strip())
    return found


def allowed(destination: Destination) -> str:
    return " ".join(destination.prefixes)


def comment(destination: Destination) -> str:
    return f"# {destination.name}: {destination.source}, read {destination.read.isoformat()}"


def expected(unit: Unit) -> dict[str, list[str]]:
    resolver = " ".join(RESOLVER)
    match unit.outbound:
        case Outbound.NONE:
            return {
                "PrivateNetwork": ["yes"],
                "RestrictAddressFamilies": ["AF_UNIX"],
                "IPAddressDeny": [],
                "IPAddressAllow": [],
            }
        case Outbound.LOOPBACK:
            allow = ["localhost"]
            deny = ["any"]
        case Outbound.NAMED:
            allow = ["localhost", resolver, *map(allowed, unit.destinations)]
            deny = ["any"]
        case Outbound.OPEN:
            allow = ["localhost", resolver]
            deny = ["link-local", "multicast", " ".join(PRIVATE)]
    return {
        "PrivateNetwork": [],
        "RestrictAddressFamilies": [IP],
        "IPAddressDeny": deny,
        "IPAddressAllow": allow,
    }


@pytest.mark.parametrize("unit", SERVICES, ids=lambda unit: unit.name)
def test_a_unit_file_sets_exactly_the_network_directives_of_its_class(unit: Unit) -> None:
    assert directives(unit_file(unit)) == expected(unit)


@pytest.mark.parametrize(
    "unit",
    [unit for unit in SERVICES if unit.destinations],
    ids=lambda unit: unit.name,
)
def test_each_pinned_range_carries_its_source_and_date_on_the_line_above(unit: Unit) -> None:
    text = lines(unit_file(unit))

    for destination in unit.destinations:
        line = text.index(f"IPAddressAllow={allowed(destination)}")
        assert text[line - 1] == comment(destination)


def shared_keywords(path: Path) -> list[str]:
    found = []
    for line in lines(path):
        key, _, value = line.partition("=")
        words = value.split()
        if key in ("IPAddressAllow", "IPAddressDeny") and KEYWORDS & set(words) and len(words) > 1:
            found.append(line)
    return found


@pytest.mark.parametrize("path", FILES, ids=lambda path: path.name)
def test_a_keyword_stands_on_an_ip_address_line_of_its_own(path: Path) -> None:
    assert shared_keywords(path) == []


def test_the_keyword_check_finds_localhost_beside_an_address(tmp_path: Path) -> None:
    path = tmp_path / "shared.service"
    path.write_text("IPAddressAllow=localhost\nIPAddressAllow=localhost 100.100.100.100\n")

    assert shared_keywords(path) == ["IPAddressAllow=localhost 100.100.100.100"]


def test_only_a_named_unit_names_destinations() -> None:
    for unit in known().units:
        assert bool(unit.destinations) == (unit.outbound is Outbound.NAMED), unit.name


def test_a_timer_reaches_nothing() -> None:
    for unit in known().units:
        if unit.name.endswith(".timer"):
            assert unit.outbound is Outbound.NONE, unit.name


def test_every_pinned_prefix_and_resolver_is_an_address() -> None:
    destinations = {destination for unit in known().units for destination in unit.destinations}
    prefixes = [prefix for destination in destinations for prefix in destination.prefixes]

    for prefix in (*prefixes, *RESOLVER, *PRIVATE):
        ip_network(prefix)
    for destination in destinations:
        assert destination.source.startswith("https://"), destination.name
        assert len(set(destination.prefixes)) == len(destination.prefixes), destination.name
