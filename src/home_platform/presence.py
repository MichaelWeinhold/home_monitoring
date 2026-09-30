from datetime import UTC, datetime
from typing import Final

from home_platform.bus.contracts import ServiceState, SystemStatus, service_status
from home_platform.bus.mqtt import Will
from home_platform.bus.port import Bus

LOST: Final = "the broker lost the connection to this service"


def status_of(service: str, state: ServiceState, detail: str = "") -> SystemStatus:
    return SystemStatus(service=service, state=state, detail=detail, at=datetime.now(UTC))


def offline_will(service: str) -> Will[SystemStatus]:
    return Will(
        service_status(service),
        SystemStatus(service=service, state=ServiceState.OFFLINE, detail=LOST),
    )


async def announce(bus: Bus, service: str, state: ServiceState, detail: str = "") -> None:
    await bus.publish(service_status(service), status_of(service, state, detail))
