import argparse
import json
import sys
from collections import Counter
from collections.abc import Callable
from datetime import UTC, date, datetime
from pathlib import Path
from typing import Final

import httpx

from giveaway_agent import claude
from giveaway_agent.auth import Authenticator, AuthError, NotLoggedInError, TokenStore, private
from giveaway_agent.claude import ClaudeError
from giveaway_agent.dashboard import render
from giveaway_agent.graph import Graph, GraphError
from giveaway_agent.plan import PlanError, plan
from giveaway_agent.report import lines, report
from giveaway_agent.settings import HOST, GiveawaysError, GiveawaysTable, settings, state
from giveaway_agent.tracker import Tracker, TrackerError
from giveaway_agent.triage import (
    EMPTIED,
    LAPSED,
    SUBFOLDERS,
    SYSTEM,
    record,
    schema,
    target,
    triage,
)
from home_platform.config_file import ConfigFileError
from home_platform.logging import configure_logging, get_logger
from home_platform.profile import Profile, ProfileError, resolve
from home_platform.secrets import SecretsError, credentials

SIGN_IN: Final = "token.json"
DASHBOARD: Final = "dashboard.html"
TIMEOUT: Final = 30.0
CLAUDE_CREDENTIAL: Final = "claude-oauth-token"
RUNS: Final = "runs"

log = get_logger(__name__)


class WrongMailboxError(RuntimeError):
    pass


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="giveaways")
    parser.add_argument("--config", type=Path, default=Path("config.toml"))
    parser.add_argument("--log-level", type=str, default=None)
    parser.add_argument("--env-file", type=Path, default=Path(".env"))
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("login")
    commands.add_parser("logout")
    commands.add_parser("whoami")
    folders = commands.add_parser("folders")
    folders.add_argument("--setup", action="store_true")
    fetch = commands.add_parser("fetch")
    fetch.add_argument("--folder", type=str, default="inbox")
    fetch.add_argument("--out", type=Path, required=True)
    fetch.add_argument("--limit", type=int, default=100)
    apply = commands.add_parser("apply")
    apply.add_argument("plan", type=Path)
    apply.add_argument("--dry-run", action="store_true")
    commands.add_parser("report")
    commands.add_parser("triage")
    commands.add_parser("dashboard")
    return parser


def shown(message: str) -> None:
    print(message, flush=True)


def checked(graph: Graph, table: GiveawaysTable) -> str:
    address = graph.me().address
    if address != table.mailbox.lower():
        raise WrongMailboxError(
            f"signed in as {address}, not {table.mailbox} — run: giveaways login"
        )
    return address


def rendered(tracker: Tracker, page: Path, grace_days: int) -> None:
    private(page, render(report(tracker.ledger, date.today(), grace_days), date.today()))


def published(tracker: Tracker, page: Path, grace_days: int) -> None:
    rendered(tracker, page, grace_days)
    print(f"dashboard   {page}")


def folders(graph: Graph, table: GiveawaysTable, setup: bool) -> int:
    if setup:
        for name in SUBFOLDERS.values():
            graph.folder(f"{table.root}/{name}", create=True)
    for path, folder in graph.folders():
        print(f"{folder.total:>6} {folder.unread:>6}  {path}")
    return 0


def fetch(
    graph: Graph, table: GiveawaysTable, tracker: Tracker, arguments: argparse.Namespace
) -> int:
    source = graph.folder(arguments.folder, create=False)
    if source is None:
        print(f"no folder {arguments.folder!r}", file=sys.stderr)
        return 2
    picked: list[dict[str, object]] = []
    skipped = 0
    for message in graph.messages(source):
        if source not in EMPTIED and tracker.seen(message.id):
            skipped += 1
            continue
        picked.append(record(message, table.body_max_chars))
        if len(picked) >= arguments.limit:
            break
    private(arguments.out, json.dumps({"folder": arguments.folder, "messages": picked}, indent=2))
    print(f"fetched     {len(picked)} into {arguments.out}")
    print(f"skipped     {skipped} already processed")
    return 0


def apply(
    graph: Graph, table: GiveawaysTable, tracker: Tracker, arguments: argparse.Namespace
) -> int:
    decided = plan(arguments.plan)
    counts: Counter[str] = Counter()
    failed = 0
    for decision in decided.decisions:
        destination = target(decision.category, table.root)
        if arguments.dry_run:
            print(f"{decision.category.value:<14} {destination:<28} {decision.subject[:60]}")
            counts[decision.category.value] += 1
            continue
        try:
            folder = graph.folder(destination, create=True)
            if folder is None:
                raise GraphError(404, f"no folder {destination!r}")
            graph.move(decision.id, folder)
        except GraphError as error:
            log.warning("giveaways.move_failed", category=decision.category.value, error=str(error))
            print(f"failed      {decision.subject[:60]} — {error}", file=sys.stderr)
            failed += 1
            continue
        tracker.record(decision, datetime.now(UTC))
        counts[decision.category.value] += 1
    verb = "would move" if arguments.dry_run else "moved"
    for category, count in sorted(counts.items()):
        print(f"{verb:<11} {count:>4} {category}")
    if failed:
        print(f"failed      {failed:>4}", file=sys.stderr)
        return 1
    return 0


def signed_in(profile: Profile, env_file: Path) -> str:
    try:
        found = credentials(HOST, (CLAUDE_CREDENTIAL,), profile, env_file)
    except SecretsError as error:
        raise ClaudeError(f"no Claude sign-in: {error}") from None
    token = found.get(CLAUDE_CREDENTIAL)
    if token is None:
        raise ClaudeError(
            "no Claude sign-in: store agent.claude-oauth-token → addons/giveaways/MANUAL_STEPS.md"
        )
    return token


def asker(profile: Profile, table: GiveawaysTable, token: str) -> Callable[[str], object]:
    command = claude.arguments(claude.binary(profile), schema(), SYSTEM, table.model)
    runs = state(profile) / RUNS

    def ask(prompt: str) -> object:
        return claude.run(command, prompt, token, table.timeout_seconds, runs)

    return ask


def triaged(
    graph: Graph, table: GiveawaysTable, tracker: Tracker, profile: Profile, env_file: Path
) -> int:
    try:
        checked(graph, table)
        ask = asker(profile, table, signed_in(profile, env_file))
    except NotLoggedInError:
        print(LAPSED)
        return 1
    except (AuthError, ClaudeError, GraphError, WrongMailboxError) as error:
        print(error)
        return 1
    run = triage(graph, table, tracker, ask)
    print("\n".join(run.lines))
    return 0 if run.ok else 1


def main() -> int:
    arguments = build_parser().parse_args()
    try:
        profile = resolve()
    except ProfileError as error:
        print(error, file=sys.stderr)
        return 2
    configure_logging(profile, arguments.log_level)
    try:
        table = settings(Path(arguments.config))
        tracker = Tracker(state(profile))
    except (ConfigFileError, GiveawaysError, TrackerError) as error:
        print(error, file=sys.stderr)
        return 2
    if arguments.command == "report":
        print("\n".join(lines(report(tracker.ledger, date.today(), table.grace_days))))
        return 0
    page = state(profile) / DASHBOARD
    if arguments.command == "dashboard":
        published(tracker, page, table.grace_days)
        return 0
    with httpx.Client(timeout=TIMEOUT) as client:
        auth = Authenticator(client, table.client_id, TokenStore(state(profile) / SIGN_IN))
        graph = Graph(client, auth.access_token)
        try:
            if arguments.command == "login":
                auth.login(shown)
                print(f"signed in   {graph.me().address}")
                return 0
            if arguments.command == "logout":
                auth.logout()
                return 0
            if arguments.command == "triage":
                outcome = triaged(graph, table, tracker, profile, arguments.env_file)
                rendered(tracker, page, table.grace_days)
                return outcome
            print(f"mailbox     {checked(graph, table)}")
            if arguments.command == "whoami":
                return 0
            if arguments.command == "folders":
                return folders(graph, table, arguments.setup)
            if arguments.command == "fetch":
                return fetch(graph, table, tracker, arguments)
            outcome = apply(graph, table, tracker, arguments)
            if not arguments.dry_run:
                published(tracker, page, table.grace_days)
            return outcome
        except (AuthError, GraphError, PlanError, WrongMailboxError) as error:
            print(error, file=sys.stderr)
            return 1


if __name__ == "__main__":
    sys.exit(main())
