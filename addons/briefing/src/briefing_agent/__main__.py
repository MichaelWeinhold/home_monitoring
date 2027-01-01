import argparse
import asyncio
import sys
from functools import partial
from pathlib import Path
from typing import Final

import httpx

from briefing_agent import __version__
from briefing_agent.adapters.telegram import TelegramClient, TelegramConversation, TelegramError
from briefing_agent.app import Application
from briefing_agent.config import (
    UNIT,
    Config,
    ConfigError,
    Secrets,
    kept_awake,
    load_config,
    load_secrets,
)
from home_platform.capabilities import describe
from home_platform.logging import configure_logging, get_logger
from home_platform.profile import Profile, ProfileError, resolve
from home_platform.readiness import Keepalive, Unanswered, ready, until_answered
from home_platform.runtime import install_signal_handlers, run_until_complete
from home_platform.secrets import described

PROBE: Final = 10.0
RETRYABLE: Final = frozenset({429})


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="briefing-agent")
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--config", type=Path, default=Path("config.toml"))
    parser.add_argument("--env-file", type=Path, default=Path(".env"))
    parser.add_argument("--log-level", type=str, default=None)
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("run")
    commands.add_parser("check-config")
    return parser


def lasting(error: TelegramError) -> bool:
    return error.status is None or (
        error.status < httpx.codes.INTERNAL_SERVER_ERROR and error.status not in RETRYABLE
    )


async def answered(client: TelegramClient) -> Unanswered | None:
    try:
        async with asyncio.timeout(PROBE):
            await client.call("getMe", {})
    except TelegramError as error:
        return Unanswered(str(error), lasting=lasting(error))
    except (httpx.HTTPError, TimeoutError) as error:
        return Unanswered(type(error).__name__, lasting=False)
    return None


def retrying(attempt: int, unanswered: Unanswered) -> None:
    get_logger("main").warning(
        "telegram did not answer yet, so the agent asks again",
        attempt=attempt,
        error=unanswered.reason,
    )


async def run(profile: Profile, config: Config, secrets: Secrets) -> int:
    log = get_logger("main")
    client = TelegramClient(secrets.telegram_bot_token)
    conversation = TelegramConversation(client, config.telegram.chat_id)
    application = Application(config, conversation)
    stop = asyncio.Event()
    install_signal_handlers(stop)
    keepalive = Keepalive()
    try:
        unanswered = await until_answered(partial(answered, client), stop, keepalive, retrying)
        if stop.is_set():
            return 0
        if unanswered is not None:
            log.error("telegram did not answer, so the agent is not ready", error=unanswered.reason)
            return 1
        ready()
        await application.run(stop, keepalive.beat)
    finally:
        await client.close()
    return 0


def check_config(profile: Profile, config: Config, path: Path) -> int:
    sent = kept_awake(path, config)
    print(f"profile     {profile}")
    print(f"briefing    {sent.isoformat()} {config.general.timezone}, in [sleep] awake_at")
    print(f"weather     {config.weather.latitude}, {config.weather.longitude}")
    print(f"telegram    chat {config.telegram.chat_id}")
    print(f"credentials {described(UNIT, profile)}")
    print(f"host        {describe(profile)}")
    return 0


def main() -> int:
    arguments = build_parser().parse_args()
    try:
        profile = resolve()
    except ProfileError as error:
        print(error, file=sys.stderr)
        return 2
    configure_logging(profile, arguments.log_level)
    try:
        path = Path(arguments.config)
        config = load_config(path)
        if arguments.command == "check-config":
            return check_config(profile, config, path)
        secrets = load_secrets(profile, Path(arguments.env_file))
    except ConfigError as error:
        print(error, file=sys.stderr)
        return 2
    return run_until_complete(run(profile, config, secrets))


if __name__ == "__main__":
    sys.exit(main())
