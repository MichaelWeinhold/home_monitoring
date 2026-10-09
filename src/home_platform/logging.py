import logging
import sys
from collections.abc import Callable
from typing import Final, TextIO

import structlog
from pydantic import ValidationError
from structlog.typing import EventDict, Processor, WrappedLogger

from home_platform.profile import Profile
from home_platform.validation import complaints

Renderer = Callable[[WrappedLogger, str, EventDict], str | bytes]

LEVELS: Final[dict[Profile, str]] = {
    Profile.DEVELOPMENT: "DEBUG",
    Profile.PRODUCTION: "INFO",
}
CAUSES: Final = 4
PRIORITIES: Final[dict[str, int]] = {
    "critical": 2,
    "error": 3,
    "warning": 4,
    "info": 6,
    "debug": 7,
}
PRIORITY: Final = 6


def describe(error: BaseException) -> str:
    chain: list[str] = []
    current: BaseException | None = error
    while current is not None and len(chain) < CAUSES:
        detail = complaints(current) if isinstance(current, ValidationError) else str(current)
        chain.append(f"{type(current).__name__}: {detail}")
        current = current.__cause__
    return ", caused by ".join(chain)


def default_level(profile: Profile) -> str:
    return LEVELS[profile]


def prefixed(render: Renderer) -> Processor:
    def processor(logger: WrappedLogger, name: str, event: EventDict) -> str:
        priority = PRIORITIES.get(str(event.get("level", "")), PRIORITY)
        rendered = render(logger, name, event)
        line = rendered.decode() if isinstance(rendered, bytes) else rendered
        return f"<{priority}>{line}"

    return processor


def renderer(profile: Profile) -> Processor:
    if profile.is_production:
        return prefixed(structlog.processors.JSONRenderer())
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
