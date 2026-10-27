import os
import re
import shutil
from contextlib import suppress
from dataclasses import dataclass
from datetime import timedelta
from pathlib import Path
from typing import Final

from home_platform.capabilities import Capability, CapabilityError, require
from home_platform.profile import Profile

THERMAL_ZONE: Final = Path("/sys/class/thermal/thermal_zone0/temp")
MEMINFO: Final = Path("/proc/meminfo")
UPTIME: Final = Path("/proc/uptime")
LOADAVG: Final = Path("/proc/loadavg")
HWMON: Final = Path("/sys/class/hwmon")
BOOT_ID: Final = Path("/proc/sys/kernel/random/boot_id")
BOOT: Final = re.compile(r"[0-9a-f]{32}")
VOLTAGE_SENSOR: Final = "rpi_volt"
FAN_SENSOR: Final = "pwmfan"
KIBIBYTE: Final = 1024
FULL: Final = 0.8
EXHAUSTED: Final = 0.9


@dataclass(frozen=True, slots=True)
class Usage:
    total: int
    free: int

    @property
    def used(self) -> int:
        return self.total - self.free

    @property
    def fraction(self) -> float:
        return self.used / self.total if self.total else 0.0


@dataclass(frozen=True, slots=True)
class Load:
    one: float
    five: float
    fifteen: float
    cores: int


def read(profile: Profile, source: Path) -> str:
    require(Capability.PI_HARDWARE, profile)
    try:
        return source.read_text(encoding="ascii").strip()
    except (OSError, UnicodeDecodeError) as error:
        raise CapabilityError(f"{source} could not be read: {error}") from error


def whole(source: Path, raw: str, what: str) -> int:
    try:
        return int(raw)
    except ValueError:
        raise CapabilityError(f"{source} held {raw!r} rather than {what}") from None


def temperature(profile: Profile, source: Path = THERMAL_ZONE) -> float:
    return whole(source, read(profile, source), "a temperature") / 1000.0


def memory(profile: Profile, source: Path = MEMINFO) -> Usage:
    fields: dict[str, str] = {}
    for line in read(profile, source).splitlines():
        key, _, value = line.partition(":")
        fields[key] = value.removesuffix("kB").strip()
    try:
        total, available = fields["MemTotal"], fields["MemAvailable"]
    except KeyError as error:
        raise CapabilityError(f"{source} has no {error.args[0]}") from None
    return Usage(
        whole(source, total, "a size") * KIBIBYTE, whole(source, available, "a size") * KIBIBYTE
    )


def uptime(profile: Profile, source: Path = UPTIME) -> timedelta:
    raw = read(profile, source)
    try:
        return timedelta(seconds=float(raw.split()[0]))
    except (IndexError, ValueError):
        raise CapabilityError(f"{source} held {raw!r} rather than an uptime") from None


def storage(profile: Profile, path: Path) -> Usage:
    require(Capability.PI_HARDWARE, profile)
    try:
        usage = shutil.disk_usage(path)
    except OSError as error:
        raise CapabilityError(f"{path} could not be measured: {error}") from error
    return Usage(usage.total, usage.free)


def load(profile: Profile, source: Path = LOADAVG) -> Load:
    raw = read(profile, source)
    try:
        one, five, fifteen = (float(field) for field in raw.split()[:3])
    except ValueError:
        raise CapabilityError(f"{source} held {raw!r} rather than a load") from None
    cores = os.cpu_count()
    if not cores:
        raise CapabilityError("the number of cores could not be determined")
    return Load(one, five, fifteen, cores)


def sensor(profile: Profile, name: str, root: Path) -> Path:
    require(Capability.PI_HARDWARE, profile)
    try:
        candidates = sorted(root.iterdir())
    except OSError as error:
        raise CapabilityError(f"{root} could not be listed: {error}") from error
    for candidate in candidates:
        with suppress(CapabilityError):
            if read(profile, candidate / "name") == name:
                return candidate
    raise CapabilityError(f"no {name} sensor under {root}")


def undervoltage(profile: Profile, root: Path = HWMON) -> bool:
    source = sensor(profile, VOLTAGE_SENSOR, root) / "in0_lcrit_alarm"
    raw = read(profile, source)
    if raw not in {"0", "1"}:
        raise CapabilityError(f"{source} held {raw!r} rather than an alarm")
    return raw == "1"


def fan(profile: Profile, root: Path = HWMON) -> int:
    source = sensor(profile, FAN_SENSOR, root) / "fan1_input"
    return whole(source, read(profile, source), "a speed")


def boot(profile: Profile, source: Path = BOOT_ID) -> str:
    identity = read(profile, source).replace("-", "")
    if BOOT.fullmatch(identity) is None:
        raise CapabilityError(f"{source} held {identity!r} rather than a boot id")
    return identity
