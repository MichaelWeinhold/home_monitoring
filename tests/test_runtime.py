import asyncio
import socket

import pytest

from home_platform.runtime import run_until_complete


async def readable() -> int:
    loop = asyncio.get_running_loop()
    left, right = socket.socketpair()
    try:
        loop.add_reader(left.fileno(), lambda: None)
        loop.remove_reader(left.fileno())
    finally:
        left.close()
        right.close()
    return 0


def test_the_loop_supports_the_socket_callbacks_aiomqtt_needs() -> None:
    assert run_until_complete(readable()) == 0


def test_the_result_of_the_coroutine_is_returned() -> None:
    async def main() -> int:
        return 7

    assert run_until_complete(main()) == 7


def test_an_exception_is_not_swallowed() -> None:
    async def main() -> int:
        raise RuntimeError("boom")

    with pytest.raises(RuntimeError, match="boom"):
        run_until_complete(main())
