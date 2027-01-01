from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
INDEX = REPO_ROOT / "docs" / "MANUAL_STEPS.md"
STEPS = REPO_ROOT / "docs" / "manual-steps"
ADDON_STEPS = "MANUAL_STEPS.md"

ROW = re.compile(r"^\| \d+ \| \[([a-z0-9-]+\.md)\]\(manual-steps/\1\) \|", re.MULTILINE)
ADDON_ROW = re.compile(
    r"^\| \d+ \| \[(addons/[a-z0-9-]+/MANUAL_STEPS\.md)\]\(\.\./\1\) \|", re.MULTILINE
)
NUMBER = re.compile(r"^\| (\d+) \|", re.MULTILINE)
LINK = re.compile(r"\]\(((?:\.\./)*[A-Za-z0-9/_-]+\.md)(?:#[a-z0-9-]+)?\)")


def rows(text: str) -> list[str]:
    return ROW.findall(text)


def addon_rows(text: str) -> list[str]:
    return ADDON_ROW.findall(text)


def files() -> list[Path]:
    return sorted(STEPS.glob("*.md"))


def addon_files() -> list[Path]:
    return sorted(REPO_ROOT.glob(f"addons/*/{ADDON_STEPS}"))


def every_file() -> list[Path]:
    return [*files(), *addon_files()]


def test_every_file_is_a_row_and_every_row_is_a_file() -> None:
    indexed = rows(INDEX.read_text(encoding="utf-8"))

    assert sorted(indexed) == [path.name for path in files()]


def test_every_add_on_s_steps_are_a_row_and_every_add_on_row_is_a_file() -> None:
    indexed = addon_rows(INDEX.read_text(encoding="utf-8"))

    assert sorted(indexed) == [path.relative_to(REPO_ROOT).as_posix() for path in addon_files()]
    assert indexed


def test_every_row_is_a_file_row_or_an_add_on_row() -> None:
    text = INDEX.read_text(encoding="utf-8")

    assert len(NUMBER.findall(text)) == len(rows(text)) + len(addon_rows(text))


def test_the_rows_are_numbered_in_order() -> None:
    numbers = [int(number) for number in NUMBER.findall(INDEX.read_text(encoding="utf-8"))]

    assert numbers == list(range(1, len(numbers) + 1))


def test_no_file_is_indexed_twice() -> None:
    text = INDEX.read_text(encoding="utf-8")
    indexed = rows(text) + addon_rows(text)

    assert len(indexed) == len(set(indexed))


def test_a_file_the_index_does_not_name_is_missed() -> None:
    text = INDEX.read_text(encoding="utf-8")
    first = rows(text)[0]
    trimmed = "\n".join(line for line in text.splitlines() if f"[{first}]" not in line)

    assert first not in rows(trimmed)


@pytest.mark.parametrize(
    "path", every_file(), ids=[path.relative_to(REPO_ROOT).as_posix() for path in every_file()]
)
def test_every_link_to_another_file_resolves(path: Path) -> None:
    missing = [
        name
        for name in LINK.findall(path.read_text(encoding="utf-8"))
        if not (path.parent / name).is_file()
    ]

    assert missing == []
