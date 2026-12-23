from dataclasses import dataclass
from pathlib import Path

from home_platform.notify.rules import Rules, loaded, write


@dataclass(frozen=True, slots=True)
class Notifications:
    state: Path

    def current(self) -> Rules:
        return loaded(self.state)

    def store(self, rules: Rules) -> None:
        write(self.state, rules)
