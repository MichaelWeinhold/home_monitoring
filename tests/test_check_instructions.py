from __future__ import annotations

import json
from pathlib import Path

from check_instructions import GATE_PERMISSIONS, LIMIT, always_on_files, main, problems

RULES = """1. **One.**
2. **Two.**
3. **Three.**
"""

CHECKS = (
    "uv run ruff check .",
    "uv run pytest",
    "uv run python scripts/check_instructions.py",
)

SETTINGS: dict[str, object] = {
    "includeGitInstructions": False,
    "attribution": {"commit": "", "pr": "", "sessionUrl": False},
}


def write_settings(root: Path, settings: object) -> None:
    path = root / ".claude" / "settings.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(settings, indent=2) + "\n", encoding="utf-8")


def write_workflow(root: Path, commands: tuple[str, ...], sync: str = "uv sync --locked") -> None:
    path = root / ".github" / "workflows" / "checks.yml"
    path.parent.mkdir(parents=True, exist_ok=True)
    steps = "".join(
        f"      - name: Step {number}\n        run: {command}\n"
        for number, command in enumerate((sync, *commands))
    )
    path.write_text(
        "jobs:\n  check:\n    runs-on: ubuntu-24.04\n    steps:\n"
        + steps
        + "\n  secrets:\n    runs-on: ubuntu-24.04\n    steps:\n"
        + "      - name: Secrets\n        run: |\n          git ls-files\n",
        encoding="utf-8",
    )


def write_gate(root: Path, permissions: tuple[str, ...] = GATE_PERMISSIONS) -> None:
    path = root / ".github" / "workflows" / "pr-closes.yml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "name: PR closing references\n\npermissions:\n"
        + "".join(f"  {permission}\n" for permission in permissions)
        + "\njobs:\n  closing-references:\n    runs-on: ubuntu-24.04\n    steps: []\n",
        encoding="utf-8",
    )


def write_skill(root: Path, directory: str, name: str, description: str) -> None:
    path = root / ".claude" / "skills" / directory / "SKILL.md"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f"---\nname: {name}\ndescription: {description}\n---\n\n# The procedure\n",
        encoding="utf-8",
    )


def instruction_tree(
    root: Path,
    *,
    rules: str = RULES,
    filler: int = 10,
    commands: tuple[str, ...] = CHECKS,
    sync: str = "uv sync",
) -> Path:
    (root / "AGENTS.md").write_text(
        "# AGENTS.md\n\n"
        + "\n".join(f"line {n}" for n in range(filler))
        + "\n\n## Architecture rules\n\n"
        + rules
        + "\n## Tooling\n\n```bash\n"
        + "\n".join((sync, *commands))
        + "\n```\n",
        encoding="utf-8",
    )
    (root / "CLAUDE.md").write_text("@AGENTS.md\n", encoding="utf-8")
    write_settings(root, SETTINGS)
    write_workflow(root, CHECKS)
    write_gate(root)
    write_skill(root, "feature-lifecycle", "feature-lifecycle", "the Definition of Done")
    return root


def test_a_healthy_tree_passes(tmp_path: Path) -> None:
    assert problems(instruction_tree(tmp_path)) == []
    assert main(["check_instructions.py", str(tmp_path)]) == 0


def test_the_real_repository_passes() -> None:
    assert problems(Path(__file__).resolve().parents[1]) == []


def test_a_gap_in_the_numbering_fails(tmp_path: Path) -> None:
    root = instruction_tree(tmp_path, rules="1. **One.**\n2. **Two.**\n8. **Eight.**\n")
    found = problems(root)
    assert len(found) == 1
    assert "1, 2, 8" in found[0]
    assert "1, 2, 3" in found[0]


def test_a_rule_appended_into_the_middle_fails(tmp_path: Path) -> None:
    root = instruction_tree(tmp_path, rules="1. **One.**\n8. **Eight.**\n2. **Two.**\n")
    assert "1, 8, 2" in problems(root)[0]


def test_an_over_long_instruction_file_fails(tmp_path: Path) -> None:
    root = instruction_tree(tmp_path, filler=LIMIT + 1)
    found = problems(root)
    assert len(found) == 1
    assert "loads on every turn" in found[0]
    assert main(["check_instructions.py", str(root)]) == 1


def test_a_file_exactly_at_the_limit_passes(tmp_path: Path) -> None:
    root = instruction_tree(tmp_path)
    agents = root / "AGENTS.md"
    body = agents.read_text(encoding="utf-8").splitlines()
    agents.write_text("\n".join(body + ["x"] * (LIMIT - len(body))) + "\n", encoding="utf-8")
    assert len(agents.read_text(encoding="utf-8").splitlines()) == LIMIT
    assert problems(root) == []


def test_an_unscoped_rule_counts_as_always_on(tmp_path: Path) -> None:
    root = instruction_tree(tmp_path)
    (root / "tests").mkdir()
    (root / "tests" / "test_thing.py").write_text("", encoding="utf-8")
    rules = root / ".claude" / "rules"
    rules.mkdir(parents=True)
    (rules / "scoped.md").write_text(
        '---\npaths:\n  - "tests/**"\n---\n\n' + "x\n" * (LIMIT + 5), encoding="utf-8"
    )
    (rules / "unscoped.md").write_text("# Loaded always\n" + "x\n" * (LIMIT + 5), encoding="utf-8")

    names = [path.name for path in always_on_files(root)]
    assert "unscoped.md" in names
    assert "scoped.md" not in names

    found = problems(root)
    assert len(found) == 1
    assert "unscoped.md" in found[0]


def test_frontmatter_without_paths_is_not_scoped(tmp_path: Path) -> None:
    root = instruction_tree(tmp_path)
    rules = root / ".claude" / "rules"
    rules.mkdir(parents=True)
    (rules / "titled.md").write_text(
        "---\ndescription: a rule\n---\n\n" + "x\n" * (LIMIT + 5), encoding="utf-8"
    )
    assert "titled.md" in [path.name for path in always_on_files(root)]


def test_a_missing_architecture_section_fails(tmp_path: Path) -> None:
    root = instruction_tree(tmp_path)
    (root / "AGENTS.md").write_text("# AGENTS.md\n\nnothing here\n", encoding="utf-8")
    assert "no '## Architecture rules' section" in problems(root)[0]


def test_a_missing_agents_file_fails(tmp_path: Path) -> None:
    assert "AGENTS.md is missing" in problems(tmp_path)


def test_numbers_outside_the_section_are_ignored(tmp_path: Path) -> None:
    root = instruction_tree(tmp_path)
    agents = root / "AGENTS.md"
    agents.write_text(
        agents.read_text(encoding="utf-8") + "\n## Later\n\n7. **Seven.**\n9. **Nine.**\n",
        encoding="utf-8",
    )
    assert problems(root) == []


def test_an_attribution_key_of_the_wrong_type_fails(tmp_path: Path) -> None:
    root = instruction_tree(tmp_path)
    write_settings(
        root,
        {
            "includeGitInstructions": False,
            "attribution": {"commit": False, "pr": "", "sessionUrl": False},
        },
    )
    found = problems(root)
    assert len(found) == 1
    assert "attribution.commit" in found[0]
    assert "#76" in found[0]


def test_a_setting_with_the_wrong_value_fails(tmp_path: Path) -> None:
    root = instruction_tree(tmp_path)
    write_settings(
        root,
        {
            "includeGitInstructions": True,
            "attribution": {"commit": "", "pr": "", "sessionUrl": False},
        },
    )
    found = problems(root)
    assert len(found) == 1
    assert "includeGitInstructions" in found[0]


def test_a_false_for_a_string_key_is_not_read_as_empty(tmp_path: Path) -> None:
    root = instruction_tree(tmp_path)
    write_settings(
        root,
        {
            "includeGitInstructions": 0,
            "attribution": {"commit": "", "pr": "", "sessionUrl": 0},
        },
    )
    found = problems(root)
    assert len(found) == 2
    assert all("wrong type is discarded" in problem for problem in found)


def test_a_missing_settings_key_fails(tmp_path: Path) -> None:
    root = instruction_tree(tmp_path)
    write_settings(root, {"includeGitInstructions": False, "attribution": {"commit": ""}})
    found = problems(root)
    assert len(found) == 2
    assert all("has no attribution." in problem for problem in found)


def test_a_missing_settings_file_fails(tmp_path: Path) -> None:
    root = instruction_tree(tmp_path)
    (root / ".claude" / "settings.json").unlink()
    assert "settings.json is missing" in problems(root)[0]


def test_a_drifted_command_list_fails(tmp_path: Path) -> None:
    root = instruction_tree(tmp_path)
    write_workflow(root, ("uv run ruff check .", "uv run pytest -q", *CHECKS[2:]))
    found = problems(root)
    assert len(found) == 1
    assert "drifted" in found[0]
    assert "uv run pytest -q" in found[0]


def test_an_extra_workflow_step_fails(tmp_path: Path) -> None:
    root = instruction_tree(tmp_path)
    write_workflow(root, (*CHECKS, "uv run python scripts/pi_preflight.py"))
    assert "drifted" in problems(root)[0]


def test_a_bare_sync_in_the_workflow_fails(tmp_path: Path) -> None:
    root = instruction_tree(tmp_path)
    write_workflow(root, CHECKS, sync="uv sync")
    found = problems(root)
    assert len(found) == 1
    assert "must open with 'uv sync --locked'" in found[0]


def test_a_locked_sync_in_agents_md_fails(tmp_path: Path) -> None:
    root = instruction_tree(tmp_path, sync="uv sync --locked")
    found = problems(root)
    assert len(found) == 1
    assert "must open with 'uv sync'" in found[0]


def test_a_missing_workflow_fails(tmp_path: Path) -> None:
    root = instruction_tree(tmp_path)
    (root / ".github" / "workflows" / "checks.yml").unlink()
    assert "checks.yml is missing" in problems(root)[0]


def test_the_gate_without_issues_read_fails(tmp_path: Path) -> None:
    root = instruction_tree(tmp_path)
    write_gate(root, ("contents: read", "pull-requests: read"))
    found = problems(root)
    assert len(found) == 1
    assert "issues: read" in found[0]
    assert "passes every pull request in silence" in found[0]


def test_the_gate_without_pull_requests_read_fails(tmp_path: Path) -> None:
    root = instruction_tree(tmp_path)
    write_gate(root, ("contents: read", "issues: read"))
    assert "pull-requests: read" in problems(root)[0]


def test_a_missing_gate_workflow_fails(tmp_path: Path) -> None:
    root = instruction_tree(tmp_path)
    (root / ".github" / "workflows" / "pr-closes.yml").unlink()
    assert "pr-closes.yml is missing" in problems(root)[0]


def test_a_glob_matching_nothing_fails(tmp_path: Path) -> None:
    root = instruction_tree(tmp_path)
    rules = root / ".claude" / "rules"
    rules.mkdir(parents=True)
    (rules / "scoped.md").write_text(
        '---\npaths:\n  - "src/home_platform/bus/**"\n---\n\n# A rule\n', encoding="utf-8"
    )
    found = problems(root)
    assert len(found) == 1
    assert "src/home_platform/bus/**" in found[0]
    assert "silently absent" in found[0]


def test_a_glob_matching_a_directory_only_fails(tmp_path: Path) -> None:
    root = instruction_tree(tmp_path)
    (root / "src").mkdir()
    rules = root / ".claude" / "rules"
    rules.mkdir(parents=True)
    (rules / "scoped.md").write_text('---\npaths:\n  - "src/**"\n---\n\n# A rule\n', "utf-8")
    assert "matches no file" in problems(root)[0]


def test_a_glob_matching_one_file_passes(tmp_path: Path) -> None:
    root = instruction_tree(tmp_path)
    (root / "src" / "home_platform" / "bus").mkdir(parents=True)
    (root / "src" / "home_platform" / "bus" / "contracts.py").write_text("", encoding="utf-8")
    rules = root / ".claude" / "rules"
    rules.mkdir(parents=True)
    (rules / "scoped.md").write_text(
        '---\npaths:\n  - "src/home_platform/bus/**"\n---\n\n# A rule\n', encoding="utf-8"
    )
    assert problems(root) == []


def test_a_paths_key_with_no_glob_fails(tmp_path: Path) -> None:
    root = instruction_tree(tmp_path)
    rules = root / ".claude" / "rules"
    rules.mkdir(parents=True)
    (rules / "scoped.md").write_text("---\npaths:\n---\n\n# A rule\n", encoding="utf-8")
    assert "no glob under it" in problems(root)[0]


def test_a_skill_whose_name_differs_from_its_directory_fails(tmp_path: Path) -> None:
    root = instruction_tree(tmp_path)
    write_skill(root, "promoting-to-production", "promoting", "how a promotion happens")
    found = problems(root)
    assert len(found) == 1
    assert "promoting-to-production/SKILL.md" in found[0]
    assert "invoked by its directory" in found[0]


def test_a_skill_with_an_empty_description_fails(tmp_path: Path) -> None:
    root = instruction_tree(tmp_path)
    write_skill(root, "grooming-an-issue", "grooming-an-issue", "")
    found = problems(root)
    assert len(found) == 1
    assert "has no description:" in found[0]


def test_a_skill_without_frontmatter_fails(tmp_path: Path) -> None:
    root = instruction_tree(tmp_path)
    path = root / ".claude" / "skills" / "using-the-raspberry-pi" / "SKILL.md"
    path.parent.mkdir(parents=True)
    path.write_text("# No frontmatter\n", encoding="utf-8")
    assert "no frontmatter" in problems(root)[0]


def test_a_missing_skills_directory_fails(tmp_path: Path) -> None:
    root = instruction_tree(tmp_path)
    (root / ".claude" / "skills" / "feature-lifecycle" / "SKILL.md").unlink()
    (root / ".claude" / "skills" / "feature-lifecycle").rmdir()
    (root / ".claude" / "skills").rmdir()
    assert "skills is missing" in problems(root)[0]
