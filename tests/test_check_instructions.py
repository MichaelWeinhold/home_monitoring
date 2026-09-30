from __future__ import annotations

from pathlib import Path

from check_instructions import LIMIT, always_on_files, main, problems

RULES = """1. **One.**
2. **Two.**
3. **Three.**
"""


def instruction_tree(root: Path, *, rules: str = RULES, filler: int = 10) -> Path:
    (root / "AGENTS.md").write_text(
        "# AGENTS.md\n\n"
        + "\n".join(f"line {n}" for n in range(filler))
        + "\n\n## Architecture rules\n\n"
        + rules
        + "\n## Tooling\n\nuv sync\n",
        encoding="utf-8",
    )
    (root / "CLAUDE.md").write_text("@AGENTS.md\n", encoding="utf-8")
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
    (tmp_path / "AGENTS.md").write_text("# AGENTS.md\n\nnothing here\n", encoding="utf-8")
    assert "no '## Architecture rules' section" in problems(tmp_path)[0]


def test_a_missing_agents_file_fails(tmp_path: Path) -> None:
    assert problems(tmp_path) == ["AGENTS.md is missing"]


def test_numbers_outside_the_section_are_ignored(tmp_path: Path) -> None:
    root = instruction_tree(tmp_path)
    agents = root / "AGENTS.md"
    agents.write_text(
        agents.read_text(encoding="utf-8") + "\n## Later\n\n7. **Seven.**\n9. **Nine.**\n",
        encoding="utf-8",
    )
    assert problems(root) == []
