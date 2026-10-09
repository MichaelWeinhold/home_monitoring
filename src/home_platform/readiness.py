import os
import socket
from typing import Final

VARIABLE: Final = "NOTIFY_SOCKET"


def address(value: str) -> str:
    return "\0" + value[1:] if value.startswith("@") else value


def notify(state: str) -> bool:
    target = os.environ.get(VARIABLE)
    if not target:
        return False
    with socket.socket(socket.AF_UNIX, socket.SOCK_DGRAM) as channel:
        channel.connect(address(target))
        channel.sendall(state.encode("utf-8"))
    return True


def ready() -> bool:
    return notify("READY=1")
