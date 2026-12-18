from __future__ import annotations

import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
INDEX = REPO_ROOT / "docs" / "MANUAL_STEPS.md"
STEPS = REPO_ROOT / "docs" / "manual-steps"
HISTORY = REPO_ROOT / "docs" / "pi-history"

ROW = re.compile(r"^\| \d+ \| \[([a-z0-9-]+\.md)\]\(manual-steps/\1\) \|", re.MULTILINE)
POINTER = re.compile(r"`docs/pi-history/([^`]+\.md)`")
LINK = re.compile(r"\]\(([a-z0-9-]+\.md)(?:#[a-z0-9-]+)?\)")


def rows(text: str) -> list[str]:
    return ROW.findall(text)


def files() -> list[Path]:
    return sorted(STEPS.glob("*.md"))


def test_every_file_is_a_row_and_every_row_is_a_file() -> None:
    indexed = rows(INDEX.read_text(encoding="utf-8"))

    assert sorted(indexed) == [path.name for path in files()]


def test_no_file_is_indexed_twice() -> None:
    indexed = rows(INDEX.read_text(encoding="utf-8"))

    assert len(indexed) == len(set(indexed))


def test_a_file_the_index_does_not_name_is_missed() -> None:
    text = INDEX.read_text(encoding="utf-8")
    first = rows(text)[0]
    trimmed = "\n".join(line for line in text.splitlines() if f"[{first}]" not in line)

    assert first not in rows(trimmed)


@pytest.mark.parametrize("path", files(), ids=[path.name for path in files()])
def test_every_pointer_names_a_history_file_that_exists(path: Path) -> None:
    missing = [
        name
        for name in POINTER.findall(path.read_text(encoding="utf-8"))
        if not (HISTORY / name).is_file()
    ]

    assert missing == [], f"{path.name} points at docs/pi-history/ files that do not exist"


@pytest.mark.parametrize("path", files(), ids=[path.name for path in files()])
def test_every_link_to_another_file_resolves(path: Path) -> None:
    missing = [
        name
        for name in LINK.findall(path.read_text(encoding="utf-8"))
        if not (STEPS / name).is_file()
    ]

    assert missing == []
