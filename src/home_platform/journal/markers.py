from enum import StrEnum
from typing import Final


class Kind(StrEnum):
    LIFECYCLE = "lifecycle"
    ACTION = "action"
    ALERT = "alert"
    POWER = "power"


class Marker(StrEnum):
    UNIT_CONTROL = "unit control"
    UNIT_CONTROL_REFUSED = "unit control refused"
    SLEEP_SCHEDULE_SAVED = "sleep schedule saved"
    NOTIFICATION_RULES_SAVED = "notification rules saved"
    JOURNAL_FAULT = "the journal reported a fault"
    UNEXPECTED_BOOT = "the previous boot did not end in a shutdown"
    UNIT_RESTARTED = "a unit restarted on its own"
    TIMER_SILENT = "a timer is not firing"
    CARD_FILLING = "the card is filling"
    HALTING = "halting until the window ends"
    BOOT_REASONED = "a boot was given its reason"

    @property
    def kind(self) -> Kind:
        return KINDS[self]


KINDS: Final = {
    Marker.UNIT_CONTROL: Kind.ACTION,
    Marker.UNIT_CONTROL_REFUSED: Kind.ACTION,
    Marker.SLEEP_SCHEDULE_SAVED: Kind.ACTION,
    Marker.NOTIFICATION_RULES_SAVED: Kind.ACTION,
    Marker.JOURNAL_FAULT: Kind.ALERT,
    Marker.UNEXPECTED_BOOT: Kind.ALERT,
    Marker.UNIT_RESTARTED: Kind.ALERT,
    Marker.TIMER_SILENT: Kind.ALERT,
    Marker.CARD_FILLING: Kind.ALERT,
    Marker.HALTING: Kind.POWER,
    Marker.BOOT_REASONED: Kind.POWER,
}


def classify(event: object) -> Kind | None:
    if isinstance(event, str) and event in Marker._value2member_map_:
        return Marker(event).kind
    return None
