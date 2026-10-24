from __future__ import annotations

import argparse
import json
import os
import re
import statistics
import sys
from collections import Counter
from collections.abc import Iterator, Sequence
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Final

CHARS_PER_TOKEN: Final = 4
IMAGE_TOKENS: Final = 1_600
LARGE_CONTEXT: Final = 200_000
REBUILD: Final = 20_000
IDLE_SECONDS: Final = 3_600.0
LARGEST: Final = 10
SOURCES: Final = 20
INPUT_FIELDS: Final = ("input_tokens", "cache_creation_input_tokens", "cache_read_input_tokens")
BOOKKEEPING: Final = frozenset({"prompt_snapshot", "deferred_tools_record"})
WORDED: Final = frozenset({"gh", "git", "uv"})
UNSAFE: Final = re.compile(r"[^A-Za-z0-9]")
LEADING_CD: Final = re.compile(r"^cd\s+\S+\s*&&\s*")
WORKTREES: Final = (".claude", "worktrees")


def mapping(value: object) -> dict[str, object] | None:
    if not isinstance(value, dict):
        return None
    return {str(key): item for key, item in value.items()}


def count(value: object) -> int:
    if isinstance(value, bool) or not isinstance(value, int):
        return 0
    return value


def tokens(text: str) -> int:
    return len(text) // CHARS_PER_TOKEN


def blocks(content: object) -> Iterator[dict[str, object]]:
    if not isinstance(content, list):
        return
    for item in content:
        block = mapping(item)
        if block is not None:
            yield block


def instant(value: object) -> datetime | None:
    if not isinstance(value, str):
        return None
    try:
        return datetime.fromisoformat(value)
    except ValueError:
        return None


def command_label(command: str) -> str:
    words = LEADING_CD.sub("", command.strip()).split()
    if not words:
        return "Bash"
    return "Bash " + " ".join(words[:3] if words[0] in WORDED else words[:1])


def tool_label(name: str, arguments: dict[str, object]) -> str:
    if name == "Bash":
        command = arguments.get("command")
        return command_label(command if isinstance(command, str) else "")
    if name == "Read":
        target = arguments.get("file_path")
        return f"Read {Path(target).name}" if isinstance(target, str) else "Read"
    if name == "Skill":
        return f"Skill {arguments.get('skill')}"
    return name


def result_tokens(content: object) -> tuple[int, bool]:
    if isinstance(content, str):
        return tokens(content), False
    images = 0
    text = 0
    for block in blocks(content):
        if block.get("type") == "image":
            images += 1
        body = block.get("text")
        if isinstance(body, str):
            text += tokens(body)
    return text + images * IMAGE_TOKENS, images > 0


@dataclass(frozen=True, slots=True)
class Call:
    context: int
    output: int
    uncached: int
    written: int
    read: int
    model: str
    effort: str
    idle: float | None


@dataclass(slots=True)
class Session:
    path: Path
    started: datetime | None = None
    calls: list[Call] = field(default_factory=list)
    carried: Counter[str] = field(default_factory=Counter)
    compactions: int = 0

    @property
    def floor(self) -> int:
        return self.calls[0].context if self.calls else 0

    @property
    def total(self) -> int:
        return sum(call.context for call in self.calls)


def records(path: Path) -> Iterator[dict[str, object]]:
    with path.open(encoding="utf-8") as lines:
        for line in lines:
            try:
                record = mapping(json.loads(line))
            except json.JSONDecodeError:
                continue
            if record is not None:
                yield record


@dataclass(slots=True)
class Reader:
    session: Session
    alive: Counter[str] = field(default_factory=Counter)
    tools: dict[str, str] = field(default_factory=dict)
    seen: set[str] = field(default_factory=set)
    last: datetime | None = None

    def feed(self, record: dict[str, object]) -> None:
        kind = record.get("type")
        moment = instant(record.get("timestamp"))
        if self.session.started is None and moment is not None:
            self.session.started = moment
        if kind == "system" and record.get("subtype") == "compact_boundary":
            self.session.compactions += 1
            self.alive.clear()
            return
        if kind == "attachment":
            self.attachment(record.get("attachment"))
            return
        message = mapping(record.get("message"))
        if message is None:
            return
        if kind == "assistant":
            self.usage(message, record, moment)
            self.assistant(message.get("content"))
        elif kind == "user":
            self.user(message.get("content"))

    def attachment(self, value: object) -> None:
        attachment = mapping(value)
        if attachment is None:
            return
        name = attachment.get("type")
        if isinstance(name, str) and name not in BOOKKEEPING:
            self.alive[f"attachment {name}"] += tokens(json.dumps(attachment))

    def usage(
        self, message: dict[str, object], record: dict[str, object], moment: datetime | None
    ) -> None:
        usage = mapping(message.get("usage"))
        identifier = message.get("id")
        if usage is None or not isinstance(identifier, str) or identifier in self.seen:
            return
        self.seen.add(identifier)
        uncached, written, read = (count(usage.get(name)) for name in INPUT_FIELDS)
        idle = (moment - self.last).total_seconds() if moment and self.last else None
        if moment is not None:
            self.last = moment
        model = message.get("model")
        effort = record.get("effort")
        self.session.calls.append(
            Call(
                context=uncached + written + read,
                output=count(usage.get("output_tokens")),
                uncached=uncached,
                written=written,
                read=read,
                model=model if isinstance(model, str) else "unknown",
                effort=effort if isinstance(effort, str) else "unset",
                idle=idle,
            )
        )
        self.session.carried.update(self.alive)

    def assistant(self, content: object) -> None:
        for block in blocks(content):
            kind = block.get("type")
            if kind == "text":
                body = block.get("text")
                self.alive["assistant text"] += tokens(body if isinstance(body, str) else "")
            elif kind == "tool_use":
                arguments = mapping(block.get("input")) or {}
                self.alive["assistant tool calls"] += tokens(json.dumps(arguments))
                name, identifier = block.get("name"), block.get("id")
                if isinstance(name, str) and isinstance(identifier, str):
                    self.tools[identifier] = tool_label(name, arguments)

    def user(self, content: object) -> None:
        if isinstance(content, str):
            self.alive["user prompts"] += tokens(content)
            return
        for block in blocks(content):
            if block.get("type") == "text":
                body = block.get("text")
                self.alive["user prompts"] += tokens(body if isinstance(body, str) else "")
            elif block.get("type") == "tool_result":
                size, image = result_tokens(block.get("content"))
                identifier = block.get("tool_use_id")
                label = self.tools.get(identifier, "unknown") if isinstance(identifier, str) else ""
                self.alive[f"{label} (image)" if image else label or "unknown"] += size


def read_session(path: Path) -> Session:
    reader = Reader(Session(path))
    for record in records(path):
        reader.feed(record)
    return reader.session


def main_checkout(repo: Path) -> Path:
    parts = repo.resolve().parts
    for index in range(len(parts) - 1):
        if parts[index : index + 2] == WORKTREES:
            return Path(*parts[:index])
    return Path(*parts)


def slug(path: Path) -> str:
    return UNSAFE.sub("-", str(path))


def transcripts(projects: Path, repo: Path) -> list[Path]:
    name = slug(main_checkout(repo))
    worktree = name + slug(Path(*WORKTREES)).join(("-", "-"))
    found: list[Path] = []
    for directory in sorted(projects.iterdir()) if projects.is_dir() else []:
        if directory.name == name or directory.name.startswith(worktree):
            found.extend(sorted(directory.glob("*.jsonl")))
    return found


def share(part: int, whole: int) -> str:
    return f"{part / whole:6.1%}" if whole else "   n/a"


def thousands(value: float) -> str:
    return f"{value / 1_000:,.0f}K"


def millions(value: float) -> str:
    return f"{value / 1_000_000:,.1f}M"


def by_tool(carried: Counter[str]) -> Counter[str]:
    tools: Counter[str] = Counter()
    for label, value in carried.items():
        tools[label.split(" ", 1)[0] if not label.startswith(("assistant", "user")) else label] += (
            value
        )
    return tools


def render(sessions: list[Session]) -> str:
    calls = [call for session in sessions for call in session.calls]
    total = sum(call.context for call in calls)
    carried: Counter[str] = Counter()
    for session in sessions:
        carried.update(session.carried)
    floor = sum(session.floor * len(session.calls) for session in sessions)
    contexts = sorted(call.context for call in calls)
    large = [value for value in contexts if value > LARGE_CONTEXT]
    rebuilds = [call for call in calls if call.idle is not None and call.written > REBUILD]
    idle = [call for call in rebuilds if call.idle is not None and call.idle > IDLE_SECONDS]
    ranked = sorted(sessions, key=lambda session: session.total, reverse=True)
    lines = [
        f"sessions {len(sessions)}, calls {len(calls)}, "
        f"compactions {sum(session.compactions for session in sessions)}",
        f"input: uncached {millions(sum(call.uncached for call in calls))}, "
        f"cache write {millions(sum(call.written for call in calls))}, "
        f"cache read {millions(sum(call.read for call in calls))}; "
        f"output {millions(sum(call.output for call in calls))}",
        f"context per call: median {thousands(statistics.median(contexts))}, "
        f"p90 {thousands(statistics.quantiles(contexts, n=10)[-1] if len(contexts) > 1 else 0)}, "
        f"max {thousands(contexts[-1])}",
        f"calls over {thousands(LARGE_CONTEXT)}: {share(len(large), len(contexts))} of calls, "
        f"{share(sum(large), total)} of input",
        f"base context (first call of a session): median "
        f"{thousands(statistics.median(session.floor for session in sessions))}, "
        f"{share(floor, total)} of input",
        f"unattributed (summaries, retained thinking, estimate error): "
        f"{share(total - floor - sum(carried.values()), total)} of input",
        f"{LARGEST} largest sessions: {share(sum(s.total for s in ranked[:LARGEST]), total)} "
        f"of input; calls per session median "
        f"{statistics.median(len(session.calls) for session in sessions):.0f}, "
        f"max {max(len(session.calls) for session in sessions)}",
        f"cache rebuilds over {thousands(REBUILD)}: {len(rebuilds)}, "
        f"{millions(sum(call.written for call in rebuilds))} written; "
        f"after an idle hour {len(idle)}, {millions(sum(call.written for call in idle))}",
        "models: "
        + ", ".join(f"{k} {v}" for k, v in Counter(c.model for c in calls).most_common()),
        "effort: "
        + ", ".join(f"{k} {v}" for k, v in Counter(c.effort for c in calls).most_common()),
        "",
        "carried into later calls, by tool (estimated at "
        f"{CHARS_PER_TOKEN} characters a token, {IMAGE_TOKENS:,} an image):",
        *(f"  {share(v, total)}  {k}" for k, v in by_tool(carried).most_common(SOURCES)),
        "",
        "carried into later calls, by source:",
        *(f"  {share(v, total)}  {k}" for k, v in carried.most_common(SOURCES)),
    ]
    return "\n".join(lines)


def default_projects() -> Path:
    configured = os.environ.get("CLAUDE_CONFIG_DIR")
    return (Path(configured) if configured else Path.home() / ".claude") / "projects"


def parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description="Where this repository's Claude Code sessions spend input tokens."
    )
    parser.add_argument("--projects", type=Path, default=default_projects())
    parser.add_argument("--repo", type=Path, default=Path.cwd())
    parser.add_argument("--since", type=date.fromisoformat, default=None)
    return parser


def main(argv: Sequence[str] | None = None) -> int:
    arguments = parser().parse_args(argv)
    since: date | None = arguments.since
    sessions = [
        session
        for session in map(read_session, transcripts(arguments.projects, arguments.repo))
        if session.calls
        and (
            since is None
            or (session.started is not None and session.started.astimezone(UTC).date() >= since)
        )
    ]
    if not sessions:
        print(f"no session with a model call under {arguments.projects}", file=sys.stderr)
        return 1
    print(render(sessions))
    return 0


if __name__ == "__main__":
    sys.exit(main())
