#!/usr/bin/env python3
from __future__ import annotations

import json
import re
import shlex
import subprocess
import sys
from pathlib import Path

SEPARATORS = frozenset({"&&", "||", ";", "|", "\n"})
VALUED_GLOBALS = frozenset(
    {"-C", "-c", "--git-dir", "--work-tree", "--namespace", "--exec-path", "--super-prefix"}
)
PROTECTED = frozenset({"main", "production"})
GIT = frozenset({"git", "git.exe"})

PREFIXED = re.compile(r"^(Feat|Fix|Chore)\(#\d+\): \S")
CLAIMS_PREFIX = re.compile(r"^[A-Za-z]+\s*[(:]")
MESSAGE_FLAG = re.compile(r"^-[A-Za-z]*m(.*)$")

FORBIDDEN = (
    ("co-authored-by", "a Co-Authored-By trailer"),
    ("generated with", 'a "generated with" footer'),
    ("claude-session", "a session trailer"),
    ("claude.ai/", "a session link"),
)

USAGE = (
    "Feat(#n): …, Fix(#n): … or Chore(#n): … on one line, "
    "or a plain one-liner with no prefix for an incidental commit. "
    "See the Definition of Done."
)


def segments(command: str) -> list[list[str]]:
    try:
        words = shlex.split(command, comments=False, posix=True)
    except ValueError:
        return []
    found: list[list[str]] = []
    current: list[str] = []
    for word in words:
        if word in SEPARATORS:
            found.append(current)
            current = []
        else:
            current.append(word)
    found.append(current)
    return [segment for segment in found if segment]


def commit_arguments(segment: list[str]) -> list[str] | None:
    if not segment or Path(segment[0]).name not in GIT:
        return None
    index = 1
    while index < len(segment):
        word = segment[index]
        if word in VALUED_GLOBALS:
            index += 2
            continue
        if word.startswith("-"):
            index += 1
            continue
        return segment[index + 1 :] if word == "commit" else None
    return None


def messages(arguments: list[str]) -> list[str]:
    found: list[str] = []
    index = 0
    while index < len(arguments):
        word = arguments[index]
        if word in {"--message", "-m"}:
            if index + 1 < len(arguments):
                found.append(arguments[index + 1])
            index += 2
            continue
        if word.startswith("--message="):
            found.append(word.removeprefix("--message="))
            index += 1
            continue
        inline = MESSAGE_FLAG.match(word) if not word.startswith("--") else None
        if inline is not None:
            if inline.group(1):
                found.append(inline.group(1))
            elif index + 1 < len(arguments):
                found.append(arguments[index + 1])
                index += 1
        index += 1
    return found


def message_problem(message: str) -> str | None:
    if "\n" in message.strip():
        return (
            "the message has more than one line, and a commit message here is the subject line only"
        )
    lowered = message.lower()
    for needle, name in FORBIDDEN:
        if needle in lowered:
            return f"the message carries {name}, and no AI is an author or co-author here"
    if CLAIMS_PREFIX.match(message) and not PREFIXED.match(message):
        return f"the prefix is malformed: {USAGE}"
    return None


def current_branch(cwd: str) -> str | None:
    try:
        result = subprocess.run(
            ["git", "branch", "--show-current"],
            cwd=cwd,
            capture_output=True,
            text=True,
            timeout=5,
            check=False,
        )
    except (OSError, subprocess.SubprocessError):
        return None
    if result.returncode != 0:
        return None
    return result.stdout.strip() or None


def violation(command: str, cwd: str) -> str | None:
    for segment in segments(command):
        arguments = commit_arguments(segment)
        if arguments is None:
            continue
        branch = current_branch(cwd)
        if branch in PROTECTED:
            return (
                f"Refusing to commit on {branch}. Every change goes on a feature branch "
                "cut from main — feat/<shortname>, fix/<shortname> or chore/<shortname>."
            )
        written = messages(arguments)
        if len(written) > 1:
            return f"Refusing this commit: several -m arguments make a message body. {USAGE}"
        for message in written:
            problem = message_problem(message)
            if problem is not None:
                return f"Refusing this commit: {problem}"
    return None


def main() -> int:
    try:
        payload = json.load(sys.stdin)
    except ValueError:
        return 0
    if not isinstance(payload, dict) or payload.get("tool_name") != "Bash":
        return 0
    tool_input = payload.get("tool_input")
    command = tool_input.get("command") if isinstance(tool_input, dict) else None
    if not isinstance(command, str) or "commit" not in command:
        return 0
    cwd = payload.get("cwd")
    problem = violation(command, cwd if isinstance(cwd, str) else ".")
    if problem is None:
        return 0
    print(problem, file=sys.stderr)
    return 2


if __name__ == "__main__":
    sys.exit(main())
