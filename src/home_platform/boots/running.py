from dataclasses import dataclass
from datetime import timedelta

from home_platform import clock, host
from home_platform.profile import Profile


@dataclass(frozen=True, slots=True)
class Pi:
    profile: Profile

    def booted(self) -> str:
        return host.boot(self.profile)

    def synchronised(self) -> bool:
        return clock.synchronised(self.profile)

    def uptime(self) -> timedelta:
        return host.uptime(self.profile)
