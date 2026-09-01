import argparse
import asyncio
import signal
import sys
from pathlib import Path
from types import FrameType

from briefing_agent import __version__
from briefing_agent.adapters.telegram import TelegramClient, TelegramConversation
from briefing_agent.app import Application
from briefing_agent.config import Config, ConfigError, Secrets, load_config, load_secrets
from briefing_agent.logging import configure_logging, get_logger
from briefing_agent.storage import SCHEMA_VERSION
from briefing_agent.storage.db import open_state


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="briefing-agent")
    parser.add_argument("--version", action="version", version=__version__)
    parser.add_argument("--config", type=Path, default=Path("config.toml"))
    parser.add_argument("--env-file", type=Path, default=Path(".env"))
    parser.add_argument("--log-level", default="INFO")
    commands = parser.add_subparsers(dest="command", required=True)
    commands.add_parser("run")
    commands.add_parser("check-config")
    return parser


def install_signal_handlers(stop: asyncio.Event) -> None:
    def request_stop(signum: int, frame: FrameType | None) -> None:
        stop.set()

    loop = asyncio.get_running_loop()
    for signum in (signal.SIGINT, signal.SIGTERM):
        try:
            loop.add_signal_handler(signum, stop.set)
        except (NotImplementedError, RuntimeError):
            signal.signal(signum, request_stop)


async def run(config: Config, secrets: Secrets) -> int:
    log = get_logger("main")
    connection = open_state(config.general.state_db)
    log.info("state ready", path=str(config.general.state_db), schema=SCHEMA_VERSION)
    client = TelegramClient(secrets.telegram_bot_token)
    conversation = TelegramConversation(client, secrets.telegram_chat_id)
    application = Application(config, conversation, connection)
    stop = asyncio.Event()
    install_signal_handlers(stop)
    try:
        await application.run(stop)
    finally:
        await client.close()
        connection.close()
    return 0


def check_config(config: Config, secrets: Secrets) -> int:
    sources = ", ".join(source.name for source in config.enabled_sources()) or "none"
    print(f"config      {len(config.sources)} sources defined, enabled: {sources}")
    print(f"briefing    {config.briefing.send_at.isoformat()} {config.general.timezone}")
    print(f"weather     {config.weather.latitude}, {config.weather.longitude}")
    print(f"state       {config.general.state_db} (schema {SCHEMA_VERSION})")
    print(f"telegram    chat {secrets.telegram_chat_id}")
    return 0


def main() -> int:
    arguments = build_parser().parse_args()
    configure_logging(str(arguments.log_level))
    try:
        config = load_config(Path(arguments.config))
        secrets = load_secrets(Path(arguments.env_file))
    except ConfigError as error:
        print(error, file=sys.stderr)
        return 2
    if arguments.command == "check-config":
        return check_config(config, secrets)
    return asyncio.run(run(config, secrets))


if __name__ == "__main__":
    sys.exit(main())
