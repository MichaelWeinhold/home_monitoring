import json
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from typing import Final

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from home_platform.boots import ledger
from home_platform.boots.ledger import IDENTITY, WORDS, Gap, LedgerError, Reason
from home_platform.bus.contracts import Notification, Severity
from home_platform.logging import get_logger
from home_platform.profile import Profile, layout
from home_platform.registry import SENTINEL_UNIT
from home_platform.sentinel.watch import SERVICE
from home_platform.validation import complaints

FILENAME: Final = "sentinel-boot.json"
ALERTED: Final = frozenset({Reason.POWER_LOSS, Reason.CRASH_OR_RESET})

log: Final = get_logger("home_platform.sentinel")


class Reported(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    boot: str = Field(pattern=IDENTITY)


def path(profile: Profile) -> Path:
    return layout(profile).state(SENTINEL_UNIT) / FILENAME


def reported(file: Path) -> str | None:
    try:
        return Reported.model_validate(json.loads(file.read_text(encoding="utf-8"))).boot
    except FileNotFoundError:
        return None
    except (OSError, UnicodeDecodeError, json.JSONDecodeError) as error:
        log.error("the reported boot could not be read", reason=str(error))
    except ValidationError as error:
        log.error("the reported boot was refused", reason=complaints(error))
    return None


def remember(file: Path, boot: str) -> None:
    file.parent.mkdir(parents=True, exist_ok=True)
    staged = file.with_name(f"{file.name}.new")
    staged.write_text(f"{Reported(boot=boot).model_dump_json(indent=2)}\n", encoding="utf-8")
    staged.replace(file)


def off(gap: Gap | None) -> str:
    if gap is None:
        return "How long it was off is not known."
    minutes = max(int(gap.off.total_seconds()) // 60, 0)
    bound = "" if gap.end.exact else "at most "
    return f"It was off for {bound}{minutes} minutes."


def alert(reason: Reason, gap: Gap | None, now: datetime) -> Notification:
    return Notification(
        service=SERVICE,
        severity=Severity.WARNING,
        title="The Pi came back from a boot that did not end in a shutdown",
        body=f"The boot before this one ended in {WORDS[reason]}. {off(gap)} "
        "/monitor marks the gap it left.",
        at=now,
    )


@dataclass(slots=True)
class Boots:
    source: Path
    state: Path
    settled: bool = False

    def observe(self, boot: str, now: datetime) -> list[Notification]:
        if self.settled:
            return []
        if reported(self.state) == boot:
            self.settled = True
            return []
        try:
            boots = ledger.read(self.source)
        except LedgerError as error:
            log.error("the boot ledger could not be read", reason=str(error))
            self.settled = True
            return []
        row = boots.find(boot)
        if row is None:
            return []
        reason = boots.cause(row)
        remember(self.state, boot)
        self.settled = True
        log.info("the previous boot was resolved", reason=reason.value)
        return [alert(reason, boots.gap(row), now)] if reason in ALERTED else []
