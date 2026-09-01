import asyncio
import platform
import socket

import pytest

from home_platform.runtime import loop_factory, run_until_complete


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


def test_windows_gets_a_selector_loop_and_the_others_keep_the_default(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr("platform.system", lambda: "Windows")
    assert loop_factory() is asyncio.SelectorEventLoop

    monkeypatch.setattr("platform.system", lambda: "Linux")
    assert loop_factory() is None

    monkeypatch.setattr("platform.system", lambda: "Darwin")
    assert loop_factory() is None


def test_the_factory_matches_this_machine() -> None:
    expected = asyncio.SelectorEventLoop if platform.system() == "Windows" else None

    assert loop_factory() is expected
