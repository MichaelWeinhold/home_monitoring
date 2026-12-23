from dataclasses import dataclass

from home_platform.ui.boots import Boots
from home_platform.ui.control import Controller
from home_platform.ui.journal import Journal
from home_platform.ui.monitor import Monitor
from home_platform.ui.notifications import Notifications
from home_platform.ui.power import Power
from home_platform.ui.status import StatusBoard
from home_platform.ui.units import Units


@dataclass(frozen=True, slots=True)
class Parts:
    board: StatusBoard
    journal: Journal
    power: Power
    units: Units
    control: Controller
    monitor: Monitor
    notifications: Notifications
    boots: Boots
