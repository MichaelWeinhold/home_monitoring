from __future__ import annotations

import re
from pathlib import Path

import pytest

import pi_preflight
import prompt_audit

REPO_ROOT = Path(__file__).resolve().parents[1]
STEPS = REPO_ROOT / "docs" / "MANUAL_STEPS.md"
INSTALL = REPO_ROOT / "deploy" / "systemd" / "install.sh"

HEADING = re.compile(r"^#{2,3} (.+?)\s*$")
FENCE = "```"
CITATION = re.compile(r"""^([A-Z_]+)='docs/MANUAL_STEPS\.md, "([^"]+)"'$""", re.MULTILINE)
INSTALL_CONSTANTS = ("STEPS", "ALLOWLIST", "BROKER", "CREDENTIALS", "SPLIT", "LINK")


def headings(text: str) -> set[str]:
    found: set[str] = set()
    fenced = False
    for line in text.splitlines():
        if line.startswith(FENCE):
            fenced = not fenced
        elif not fenced and (match := HEADING.match(line)):
            found.add(match.group(1))
    return found


def install_citations() -> dict[str, str]:
    return dict(CITATION.findall(INSTALL.read_text(encoding="utf-8")))


def cited() -> list[tuple[str, str]]:
    return [
        ("pi_preflight.LAPTOP_SECTION", pi_preflight.LAPTOP_SECTION),
        ("pi_preflight.PI_SECTION", pi_preflight.PI_SECTION),
        ("pi_preflight.SUDO_SECTION", pi_preflight.SUDO_SECTION),
        ("prompt_audit.SECTION", prompt_audit.SECTION),
        *((f"install.sh {name}", section) for name, section in install_citations().items()),
    ]


def test_install_cites_each_section_through_a_constant() -> None:
    assert sorted(install_citations()) == sorted(INSTALL_CONSTANTS)


@pytest.mark.parametrize(("source", "section"), cited(), ids=[source for source, _ in cited()])
def test_cited_section_is_a_heading(source: str, section: str) -> None:
    assert section in headings(STEPS.read_text(encoding="utf-8")), (
        f'{source} cites "{section}", which is no ## or ### heading in docs/MANUAL_STEPS.md'
    )


def test_a_renamed_heading_is_missed() -> None:
    text = STEPS.read_text(encoding="utf-8").replace(
        f"## {pi_preflight.PI_SECTION}\n", "## Renamed\n"
    )
    assert pi_preflight.PI_SECTION not in headings(text)


def test_a_heading_inside_a_fence_does_not_count() -> None:
    assert headings("## Real\n```\n## Fenced\n```\n") == {"Real"}
