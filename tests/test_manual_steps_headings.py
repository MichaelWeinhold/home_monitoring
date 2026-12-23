from __future__ import annotations

import re
from pathlib import Path

import pytest

import pi_preflight
import prompt_audit

REPO_ROOT = Path(__file__).resolve().parents[1]
STEPS = REPO_ROOT / "docs" / "manual-steps"
INSTALL = REPO_ROOT / "deploy" / "systemd" / "install.sh"

HEADING = re.compile(r"^#{1,3} (.+?)\s*$")
FENCE = "```"
CITATION = re.compile(
    r"""^([A-Z_]+)='docs/manual-steps/([a-z0-9-]+\.md), "([^"]+)"'$""", re.MULTILINE
)
INSTALL_CONSTANTS = (
    "STEPS",
    "ALLOWLIST",
    "BROKER",
    "CREDENTIALS",
    "SPLIT",
    "LINK",
    "FRONTEND_STEPS",
)


def headings(text: str) -> set[str]:
    found: set[str] = set()
    fenced = False
    for line in text.splitlines():
        if line.startswith(FENCE):
            fenced = not fenced
        elif not fenced and (match := HEADING.match(line)):
            found.add(match.group(1))
    return found


def install_citations() -> dict[str, tuple[str, str]]:
    return {
        name: (file, section)
        for name, file, section in CITATION.findall(INSTALL.read_text(encoding="utf-8"))
    }


def preflight(section: str) -> tuple[str, str]:
    return pi_preflight.FILES[section], section


def cited() -> list[tuple[str, tuple[str, str]]]:
    return [
        ("pi_preflight.LAPTOP_SECTION", preflight(pi_preflight.LAPTOP_SECTION)),
        ("pi_preflight.PI_SECTION", preflight(pi_preflight.PI_SECTION)),
        ("pi_preflight.SUDO_SECTION", preflight(pi_preflight.SUDO_SECTION)),
        ("pi_preflight.SPLIT_SECTION", preflight(pi_preflight.SPLIT_SECTION)),
        *(
            (f"pi_preflight.HOST_FILES {file.tracked}", preflight(file.section))
            for file in pi_preflight.HOST_FILES
        ),
        ("prompt_audit.SECTION", (Path(prompt_audit.STEPS).name, prompt_audit.SECTION)),
        *((f"install.sh {name}", pair) for name, pair in install_citations().items()),
    ]


def test_install_cites_each_section_through_a_constant() -> None:
    assert sorted(install_citations()) == sorted(INSTALL_CONSTANTS)


def test_preflight_and_audit_name_a_file_under_manual_steps() -> None:
    assert pi_preflight.STEPS == "docs/manual-steps"
    assert Path(prompt_audit.STEPS).parent.as_posix() == "docs/manual-steps"


@pytest.mark.parametrize(("source", "pair"), cited(), ids=[source for source, _ in cited()])
def test_cited_section_is_a_heading_in_its_file(source: str, pair: tuple[str, str]) -> None:
    file, section = pair
    path = STEPS / file
    assert path.is_file(), f"{source} cites docs/manual-steps/{file}, which does not exist"
    assert section in headings(path.read_text(encoding="utf-8")), (
        f'{source} cites "{section}", which is no heading in docs/manual-steps/{file}'
    )


def test_a_renamed_heading_is_missed() -> None:
    path = STEPS / pi_preflight.FILES[pi_preflight.PI_SECTION]
    text = path.read_text(encoding="utf-8").replace(f"# {pi_preflight.PI_SECTION}\n", "# Renamed\n")
    assert pi_preflight.PI_SECTION not in headings(text)


def test_a_heading_inside_a_fence_does_not_count() -> None:
    assert headings("## Real\n```\n## Fenced\n```\n") == {"Real"}
