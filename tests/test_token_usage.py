from __future__ import annotations

import json
from pathlib import Path

import pytest

from token_usage import (
    IMAGE_TOKENS,
    command_label,
    main,
    main_checkout,
    read_session,
    slug,
    transcripts,
)

REPO = Path("/work/home_monitoring")


def assistant(
    identifier: str, context: int, at: str, *content: dict[str, object]
) -> dict[str, object]:
    return {
        "type": "assistant",
        "timestamp": at,
        "effort": "high",
        "message": {
            "id": identifier,
            "model": "claude-test",
            "content": list(content),
            "usage": {
                "input_tokens": 0,
                "cache_creation_input_tokens": 0,
                "cache_read_input_tokens": context,
                "output_tokens": 10,
            },
        },
    }


def result(identifier: str, content: object) -> dict[str, object]:
    return {
        "type": "user",
        "message": {
            "content": [{"type": "tool_result", "tool_use_id": identifier, "content": content}]
        },
    }


def write(path: Path, *lines: object) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        "\n".join(json.dumps(line) for line in lines) + "\nnot json\n", encoding="utf-8"
    )
    return path


def transcript(path: Path) -> Path:
    run: dict[str, object] = {
        "type": "tool_use",
        "id": "t1",
        "name": "Bash",
        "input": {"command": "cd /x && gh pr view 3"},
    }
    look: dict[str, object] = {
        "type": "tool_use",
        "id": "t2",
        "name": "Read",
        "input": {"file_path": "/x/shot.png"},
    }
    return write(
        path,
        {"type": "user", "timestamp": "2026-10-01T10:00:00Z", "message": {"content": "start"}},
        assistant("m1", 1_000, "2026-10-01T10:00:01Z", run),
        assistant("m1", 1_000, "2026-10-01T10:00:01Z"),
        result("t1", "x" * 400),
        assistant("m2", 1_200, "2026-10-01T10:00:02Z", look),
        result("t2", [{"type": "image", "source": {}}, {"type": "text", "text": "y" * 40}]),
        {"type": "attachment", "attachment": {"type": "prompt_snapshot", "body": "z" * 4_000}},
        assistant("m3", 3_000, "2026-10-01T10:00:03Z"),
        {"type": "system", "subtype": "compact_boundary"},
        assistant("m4", 500, "2026-10-01T12:00:00Z"),
    )


def test_a_session_charges_each_result_to_every_later_call(tmp_path: Path) -> None:
    session = read_session(transcript(tmp_path / "s.jsonl"))
    assert [call.context for call in session.calls] == [1_000, 1_200, 3_000, 500]
    assert session.floor == 1_000
    assert session.compactions == 1
    assert session.carried["Bash gh pr view"] == 100 * 2
    assert session.carried["Read shot.png (image)"] == IMAGE_TOKENS + 10
    assert session.carried["user prompts"] == 1 * 3
    assert session.calls[-1].idle == pytest.approx(7_197.0)
    assert not any(label.startswith("attachment") for label in session.carried)


@pytest.mark.parametrize(
    ("command", "label"),
    [
        ("cd /repo && uv run pytest -q", "Bash uv run pytest"),
        ("sed -n 1,20p a.md", "Bash sed"),
        ("git show origin/main:README.md", "Bash git show origin/main:README.md"),
        ("   ", "Bash"),
    ],
)
def test_a_command_is_labelled_by_its_leading_words(command: str, label: str) -> None:
    assert command_label(command) == label


def test_a_worktree_resolves_to_its_main_checkout() -> None:
    assert main_checkout(REPO / ".claude" / "worktrees" / "chore-x") == main_checkout(REPO)


def test_transcripts_cover_the_checkout_and_its_worktrees_only(tmp_path: Path) -> None:
    name = slug(main_checkout(REPO))
    for directory in (name, f"{name}--claude-worktrees-chore-x", f"{name}-other", "elsewhere"):
        write(tmp_path / directory / "a.jsonl", {})
    found = transcripts(tmp_path, REPO / ".claude" / "worktrees" / "chore-x")
    assert sorted(path.parent.name for path in found) == [name, f"{name}--claude-worktrees-chore-x"]


def test_the_report_names_the_measures(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    transcript(tmp_path / slug(main_checkout(REPO)) / "s.jsonl")
    assert main(["--projects", str(tmp_path), "--repo", str(REPO)]) == 0
    report = capsys.readouterr().out
    assert "sessions 1, calls 4, compactions 1" in report
    assert "models: claude-test 4" in report
    assert "Bash gh pr view" in report


def test_since_excludes_older_sessions(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    transcript(tmp_path / slug(main_checkout(REPO)) / "s.jsonl")
    assert main(["--projects", str(tmp_path), "--repo", str(REPO), "--since", "2026-10-02"]) == 1
    assert "no session" in capsys.readouterr().err
