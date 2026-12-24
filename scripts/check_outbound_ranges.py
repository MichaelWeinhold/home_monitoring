from __future__ import annotations

import sys
from collections.abc import Callable, Iterable
from ipaddress import IPv4Network, IPv6Network, ip_network
from typing import Final

import httpx

from home_platform.addons import known
from home_platform.registry import Unit

TIMEOUT: Final = 30.0

Fetch = Callable[[str], str]
Network = IPv4Network | IPv6Network


class RangeError(RuntimeError):
    pass


def from_url(url: str) -> str:
    try:
        response = httpx.get(url, timeout=TIMEOUT, follow_redirects=True)
        response.raise_for_status()
    except httpx.HTTPError as error:
        raise RangeError(f"{url} could not be read: {error}") from error
    return response.text


def published(text: str, source: str) -> set[Network]:
    found: set[Network] = set()
    for raw in text.splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        try:
            found.add(ip_network(line))
        except ValueError as error:
            raise RangeError(f"{source} lists {line!r}, which is no address prefix") from error
    if not found:
        raise RangeError(f"{source} lists no prefix")
    return found


def drift(units: Iterable[Unit], fetch: Fetch) -> list[str]:
    sources: dict[str, set[Network]] = {}
    problems: list[str] = []
    for unit in units:
        for destination in unit.destinations:
            if destination.source not in sources:
                sources[destination.source] = published(
                    fetch(destination.source), destination.source
                )
            listed = sources[destination.source]
            pinned = {ip_network(prefix) for prefix in destination.prefixes}
            problems.extend(
                f"{unit.name}: {destination.name} publishes {prefix}, which is not pinned"
                for prefix in sorted(listed - pinned, key=str)
            )
            problems.extend(
                f"{unit.name}: {destination.name} pins {prefix}, which is no longer published"
                for prefix in sorted(pinned - listed, key=str)
            )
    return problems


def main(argv: list[str], fetch: Fetch = from_url, units: Iterable[Unit] | None = None) -> int:
    del argv
    try:
        problems = drift(known().units if units is None else units, fetch)
    except RangeError as error:
        print(error, file=sys.stderr)
        return 2
    for problem in problems:
        print(problem, file=sys.stderr)
    if not problems:
        print("every pinned range matches its source")
    return 1 if problems else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
