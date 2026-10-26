from dataclasses import dataclass
from datetime import datetime, timedelta
from typing import Final

THRESHOLD: Final = 3
COOLDOWN: Final = timedelta(minutes=15)


@dataclass(slots=True)
class Breaker:
    failures: int = 0
    opened_at: datetime | None = None

    def allows(self, now: datetime) -> bool:
        return self.opened_at is None or now - self.opened_at >= COOLDOWN

    def succeeded(self) -> None:
        self.failures = 0
        self.opened_at = None

    def failed(self, now: datetime) -> None:
        self.failures += 1
        if self.failures >= THRESHOLD:
            self.opened_at = now
