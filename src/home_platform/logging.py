import logging
import sys
from typing import Final, TextIO

import structlog
from structlog.typing import Processor

from home_platform.profile import Profile

LEVELS: Final[dict[Profile, str]] = {
    Profile.DEVELOPMENT: "DEBUG",
    Profile.PRODUCTION: "INFO",
}


def default_level(profile: Profile) -> str:
    return LEVELS[profile]


def renderer(profile: Profile) -> Processor:
    if profile.is_production:
        return structlog.processors.JSONRenderer()
    return structlog.dev.ConsoleRenderer()


def configure_logging(
    profile: Profile,
    level: str | None = None,
    stream: TextIO | None = None,
) -> None:
    chosen = level or default_level(profile)
    levels = logging.getLevelNamesMapping()
    if chosen.upper() not in levels:
        raise ValueError(f"unknown log level: {chosen}")
    structlog.configure(
        processors=[
            structlog.contextvars.merge_contextvars,
            structlog.processors.add_log_level,
            structlog.processors.TimeStamper(fmt="iso", utc=True),
            structlog.processors.StackInfoRenderer(),
            structlog.processors.format_exc_info,
            renderer(profile),
        ],
        wrapper_class=structlog.make_filtering_bound_logger(levels[chosen.upper()]),
        logger_factory=structlog.PrintLoggerFactory(stream or sys.stderr),
        cache_logger_on_first_use=True,
    )


def get_logger(name: str) -> structlog.stdlib.BoundLogger:
    logger: structlog.stdlib.BoundLogger = structlog.get_logger(name)
    return logger
