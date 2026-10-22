import asyncio
from collections.abc import AsyncGenerator, Callable
from contextlib import suppress
from typing import Final, Protocol

from home_platform.capabilities import CapabilityError
from home_platform.journal.records import FIELDS, Entry, JournalError, entry

BATCH: Final = 500
WINDOW: Final = 0.25
BACKLOG: Final = 2000
LINE_LIMIT: Final = 1 << 20
BOOT: Final = ("--boot",)


class Selection(Protocol):
    def flags(self) -> list[str]: ...


def arguments(chosen: Selection, *extra: str, files: tuple[str, ...] = BOOT) -> list[str]:
    return [
        "journalctl",
        *files,
        "--output=json",
        "--all",
        "--no-pager",
        f"--output-fields={','.join(FIELDS)}",
        *chosen.flags(),
        *extra,
    ]


async def spawn(
    chosen: Selection, *extra: str, files: tuple[str, ...] = BOOT
) -> asyncio.subprocess.Process:
    try:
        return await asyncio.create_subprocess_exec(
            *arguments(chosen, *extra, files=files),
            stdin=asyncio.subprocess.DEVNULL,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.DEVNULL,
            limit=LINE_LIMIT,
        )
    except OSError as error:
        raise CapabilityError(f"journalctl could not be started: {error}") from error


async def following(
    chosen: Selection,
    *extra: str,
    files: tuple[str, ...] = BOOT,
    started: Callable[[], None] = lambda: None,
) -> AsyncGenerator[list[Entry], None]:
    process = await spawn(chosen, "--follow", *extra, files=files)
    started()
    queue: asyncio.Queue[Entry | None] = asyncio.Queue(BACKLOG)
    reading = asyncio.create_task(pump(process, queue))
    try:
        async for batch in drain(queue):
            yield batch
        await reading
    finally:
        reading.cancel()
        with suppress(asyncio.CancelledError):
            await reading
        await stop(process)


async def pump(process: asyncio.subprocess.Process, queue: asyncio.Queue[Entry | None]) -> None:
    try:
        if process.stdout is None:
            raise JournalError("journalctl has no output")
        async for line in process.stdout:
            await queue.put(entry(line))
    except JournalError:
        await queue.put(None)
        raise
    await queue.put(None)


async def drain(
    queue: asyncio.Queue[Entry | None], window: float = WINDOW
) -> AsyncGenerator[list[Entry], None]:
    loop = asyncio.get_running_loop()
    ended = False
    while not ended:
        item = await queue.get()
        deadline = loop.time() + window
        batch: list[Entry] = []
        while item is not None:
            batch.append(item)
            remaining = deadline - loop.time()
            if len(batch) >= BATCH or remaining <= 0:
                break
            try:
                item = await asyncio.wait_for(queue.get(), remaining)
            except TimeoutError:
                break
        ended = item is None
        if batch:
            yield batch


async def stop(process: asyncio.subprocess.Process) -> None:
    if process.returncode is None:
        with suppress(ProcessLookupError):
            process.kill()
    await process.wait()
