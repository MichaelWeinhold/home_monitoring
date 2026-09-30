from __future__ import annotations

import json
import subprocess
import sys
from pathlib import Path

import pytest

GUARD = Path(__file__).resolve().parents[1] / ".claude" / "hooks" / "git_commit_guard.py"

WELL_FORMED = 'git commit -m "Chore(#45): enforce the git rules with settings and hooks"'


def guard(command: str, cwd: Path, tool: str = "Bash") -> subprocess.CompletedProcess[str]:
    payload = json.dumps({"tool_name": tool, "cwd": str(cwd), "tool_input": {"command": command}})
    return subprocess.run(
        [sys.executable, str(GUARD)],
        input=payload,
        capture_output=True,
        text=True,
        check=False,
    )


def repository(path: Path, branch: str) -> Path:
    subprocess.run(["git", "init", "--quiet", "--initial-branch", branch, str(path)], check=True)
    return path


@pytest.fixture
def feature_branch(tmp_path: Path) -> Path:
    return repository(tmp_path, "chore/agent-enforcement")


def test_a_well_formed_commit_passes(feature_branch: Path) -> None:
    assert guard(WELL_FORMED, feature_branch).returncode == 0


@pytest.mark.parametrize(
    "message",
    [
        "tidy up trailing whitespace",
        "Chore(#45): a chore",
        "Feat(#1): a feature",
        "Fix(#123): a fix",
    ],
)
def test_accepted_messages(feature_branch: Path, message: str) -> None:
    assert guard(f'git commit -m "{message}"', feature_branch).returncode == 0


@pytest.mark.parametrize(
    "message",
    [
        "feat(#45): a lowercase prefix",
        "Feat: no issue number",
        "Feat(45): no hash",
        "Chore(#45):no space",
        "Refactor(#45): not one of the three",
    ],
)
def test_a_malformed_prefix_is_blocked(feature_branch: Path, message: str) -> None:
    result = guard(f'git commit -m "{message}"', feature_branch)
    assert result.returncode == 2
    assert "prefix is malformed" in result.stderr


def test_a_multi_line_message_is_blocked(feature_branch: Path) -> None:
    result = guard("git commit -m 'Chore(#45): a chore\n\nand a body'", feature_branch)
    assert result.returncode == 2
    assert "more than one line" in result.stderr


def test_a_second_message_argument_is_blocked(feature_branch: Path) -> None:
    result = guard(
        'git commit -m "Chore(#45): a chore" -m "and a body"',
        feature_branch,
    )
    assert result.returncode == 2
    assert "several -m arguments" in result.stderr


@pytest.mark.parametrize(
    "trailer",
    [
        "Co-Authored-By: Claude <noreply@anthropic.com>",
        "Generated with Claude Code",
        "Claude-Session: abc123",
        "see https://claude.ai/chat/abc123",
    ],
)
def test_an_attribution_trailer_is_blocked(feature_branch: Path, trailer: str) -> None:
    result = guard(f"git commit -m 'Chore(#45): a chore — {trailer}'", feature_branch)
    assert result.returncode == 2
    assert "author or co-author" in result.stderr


@pytest.mark.parametrize("branch", ["main", "production"])
def test_a_commit_on_a_protected_branch_is_blocked(tmp_path: Path, branch: str) -> None:
    result = guard(WELL_FORMED, repository(tmp_path, branch))
    assert result.returncode == 2
    assert f"commit on {branch}" in result.stderr


def test_the_branch_check_survives_a_compound_command(tmp_path: Path) -> None:
    result = guard(f"cd . && {WELL_FORMED}", repository(tmp_path, "main"))
    assert result.returncode == 2


def test_a_combined_short_flag_is_read(feature_branch: Path) -> None:
    result = guard("git commit -am 'Feat: no issue number'", feature_branch)
    assert result.returncode == 2


def test_a_global_option_before_the_subcommand_is_skipped(feature_branch: Path) -> None:
    result = guard(
        f"git -c core.hooksPath=/dev/null -C {feature_branch} commit -m 'Feat: bad'",
        feature_branch,
    )
    assert result.returncode == 2


@pytest.mark.parametrize(
    "command",
    [
        "git log --oneline -3",
        "git status",
        "uv run pytest",
        "grep -r 'git commit' docs",
    ],
)
def test_other_commands_pass(feature_branch: Path, command: str) -> None:
    assert guard(command, feature_branch).returncode == 0


def test_another_tool_passes(feature_branch: Path) -> None:
    assert guard(WELL_FORMED, feature_branch, tool="Edit").returncode == 0


def test_an_amend_without_a_message_passes(feature_branch: Path) -> None:
    assert guard("git commit --amend --no-edit", feature_branch).returncode == 0


def test_malformed_input_passes(feature_branch: Path) -> None:
    result = subprocess.run(
        [sys.executable, str(GUARD)],
        input="not json",
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0
