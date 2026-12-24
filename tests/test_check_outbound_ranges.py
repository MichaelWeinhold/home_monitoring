from datetime import date

import pytest

from check_outbound_ranges import main
from home_platform.addons import known
from home_platform.registry import TELEGRAM, Control, Destination, Outbound, Unit

SOURCE = "https://example.test/cidr.txt"
SERVICE = Destination("svc", ("192.0.2.0/24", "2001:db8::/32"), SOURCE, date(2026, 12, 23))
UNIT = Unit("svc.service", Control.WATCH, Outbound.NAMED, destinations=(SERVICE,))
TELEGRAM_CIDR = """91.108.56.0/22
91.108.4.0/22
91.108.8.0/22
91.108.16.0/22
91.108.12.0/22
149.154.160.0/20
91.105.192.0/23
91.108.20.0/22
185.76.151.0/24
2001:b28:f23d::/48
2001:b28:f23f::/48
2001:67c:4e8::/48
2001:b28:f23c::/48
2a0a:f280::/32
"""


def test_a_matching_source_passes(capsys: pytest.CaptureFixture[str]) -> None:
    code = main([], lambda url: "# ranges\n2001:db8::/32\n\n192.0.2.0/24\n", (UNIT,))

    assert code == 0
    assert capsys.readouterr().out == "every pinned range matches its source\n"


def test_a_drift_fails_naming_the_unit_and_the_prefix(capsys: pytest.CaptureFixture[str]) -> None:
    code = main([], lambda url: "192.0.2.0/24\n198.51.100.0/24\n", (UNIT,))

    assert code == 1
    assert capsys.readouterr().err.splitlines() == [
        "svc.service: svc publishes 198.51.100.0/24, which is not pinned",
        "svc.service: svc pins 2001:db8::/32, which is no longer published",
    ]


def test_a_source_that_lists_no_prefix_fails_rather_than_reading_as_empty(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert main([], lambda url: "<html>gone</html>\n", (UNIT,)) == 2
    assert "<html>gone</html>" in capsys.readouterr().err


def test_an_empty_source_fails(capsys: pytest.CaptureFixture[str]) -> None:
    assert main([], lambda url: "\n", (UNIT,)) == 2
    assert capsys.readouterr().err == f"{SOURCE} lists no prefix\n"


def test_each_source_is_read_once() -> None:
    calls: list[str] = []

    def fetch(url: str) -> str:
        calls.append(url)
        return "192.0.2.0/24\n2001:db8::/32\n"

    assert main([], fetch, (UNIT, UNIT)) == 0
    assert calls == [SOURCE]


def test_the_registry_matches_telegrams_list_as_recorded_on_its_read_date() -> None:
    sources: list[str] = []

    def fetch(url: str) -> str:
        sources.append(url)
        return TELEGRAM_CIDR

    assert main([], fetch, known().units) == 0
    assert sources == [TELEGRAM.source]
