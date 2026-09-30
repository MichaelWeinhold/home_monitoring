from __future__ import annotations

import re
import sys
from pathlib import Path

LIMIT = 200
ALWAYS_ON = ("AGENTS.md", "CLAUDE.md")
RULES = Path(".claude/rules")
FRONTMATTER = re.compile(r"\A---\n(.*?)\n---\n", re.DOTALL)
PATHS_KEY = re.compile(r"^paths\s*:", re.MULTILINE)
HEADING = re.compile(r"^##\s+Architecture rules\s*$", re.MULTILINE)
NEXT_HEADING = re.compile(r"^##\s+", re.MULTILINE)
NUMBERED = re.compile(r"^(\d+)\.\s", re.MULTILINE)


def is_path_scoped(text: str) -> bool:
    match = FRONTMATTER.match(text)
    return match is not None and PATHS_KEY.search(match.group(1)) is not None


def always_on_files(root: Path) -> list[Path]:
    found = [root / name for name in ALWAYS_ON]
    rules = root / RULES
    if rules.is_dir():
        found += [
            rule
            for rule in sorted(rules.rglob("*.md"))
            if not is_path_scoped(rule.read_text(encoding="utf-8"))
        ]
    return [path for path in found if path.is_file()]


def length_problems(root: Path) -> list[str]:
    found = []
    for path in always_on_files(root):
        lines = len(path.read_text(encoding="utf-8").splitlines())
        if lines > LIMIT:
            found.append(
                f"{path.relative_to(root)} is {lines} lines and loads on every turn; "
                f"the limit is {LIMIT}. Move a procedure into .claude/skills/ or a "
                f"directory-specific rule into .claude/rules/ with paths: frontmatter."
            )
    return found


def numbering_problems(root: Path) -> list[str]:
    path = root / "AGENTS.md"
    if not path.is_file():
        return [f"{path.name} is missing"]
    text = path.read_text(encoding="utf-8")
    heading = HEADING.search(text)
    if heading is None:
        return ["AGENTS.md has no '## Architecture rules' section"]
    rest = text[heading.end() :]
    following = NEXT_HEADING.search(rest)
    section = rest[: following.start()] if following else rest
    numbers = [int(number) for number in NUMBERED.findall(section)]
    if not numbers:
        return ["AGENTS.md has no numbered architecture rules"]
    expected = list(range(1, len(numbers) + 1))
    if numbers != expected:
        return [
            "the architecture rules in AGENTS.md read "
            f"{', '.join(str(number) for number in numbers)} and must read "
            f"{', '.join(str(number) for number in expected)}"
        ]
    return []


def problems(root: Path) -> list[str]:
    return length_problems(root) + numbering_problems(root)


def main(argv: list[str]) -> int:
    root = Path(argv[1]).resolve() if len(argv) > 1 else Path.cwd()
    found = problems(root)
    for problem in found:
        print(problem, file=sys.stderr)
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
