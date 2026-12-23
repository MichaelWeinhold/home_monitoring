import asyncio
from collections.abc import AsyncIterator
from datetime import datetime
from typing import Annotated, Final

from pydantic import Field
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

from home_platform.ui.api.common import Strict, answer, event, parts, stream
from home_platform.ui.history import SPANS, Series, Spark
from home_platform.ui.monitor import Gauge, Level, Measured

DEFAULT_DAYS: Final = "7"


class Point(Strict):
    at: datetime
    value: float


class Gap(Strict):
    start: datetime
    end: datetime
    label: str


class Curve(Strict):
    series: Series
    span_seconds: float
    note: str | None
    caption: str
    runs: list[list[Point]]
    gaps: list[Gap]
    low: float | None
    high: float | None
    last: datetime | None


class Dial(Strict):
    label: str
    value: str
    detail: str
    level: Level
    reading: Annotated[Measured, Field(discriminator="kind")] | None
    curve: Curve | None


class Dials(Strict):
    gauges: list[Dial]


def curve(spark: Spark) -> Curve:
    low, high = spark.bounds or (None, None)
    return Curve(
        series=spark.series,
        span_seconds=spark.span.length.total_seconds(),
        note=spark.note,
        caption=spark.caption,
        runs=[[Point(at=each.at, value=each.value) for each in run] for run in spark.samples],
        gaps=[Gap(start=mark.start, end=mark.end, label=mark.label) for mark in spark.marks],
        low=low,
        high=high,
        last=spark.last,
    )


def dials(gauges: list[Gauge]) -> Dials:
    return Dials(
        gauges=[
            Dial(
                label=gauge.label,
                value=gauge.value,
                detail=gauge.detail,
                level=gauge.level,
                reading=gauge.reading,
                curve=None if gauge.spark is None else curve(gauge.spark),
            )
            for gauge in gauges
        ]
    )


async def gauges(request: Request) -> Response:
    return answer(dials(await asyncio.to_thread(parts(request).monitor.gauges)))


async def follow(request: Request) -> Response:
    monitor = parts(request).monitor

    async def events() -> AsyncIterator[str]:
        async for current in monitor.changes():
            yield event("gauges", dials(current).model_dump_json())

    return stream(events())


async def history(request: Request) -> Response:
    try:
        series = Series(request.path_params["series"])
        span = SPANS[int(request.query_params.get("days", DEFAULT_DAYS))]
    except (ValueError, KeyError):
        raise HTTPException(status_code=404) from None
    return answer(curve(parts(request).monitor.history(series, span)))


ROUTES: Final = [
    Route("/api/monitor", gauges),
    Route("/api/monitor/stream", follow),
    Route("/api/monitor/{series}", history),
]
