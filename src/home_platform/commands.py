import subprocess
from typing import Final

from home_platform.capabilities import Capability, CapabilityError, require
from home_platform.profile import Profile

TIMEOUT: Final = 30.0
STDERR: Final = 512


class CommandError(CapabilityError):
    pass


def said(error: subprocess.SubprocessError) -> str:
    stderr = getattr(error, "stderr", None)
    if isinstance(stderr, bytes):
        stderr = stderr.decode(errors="replace")
    if not isinstance(stderr, str) or not stderr.strip():
        return ""
    return f": {stderr.strip()[:STDERR]}"


def ask(
    profile: Profile,
    command: tuple[str, ...],
    needs: Capability = Capability.SYSTEMD,
    *,
    timeout: float = TIMEOUT,
    checked: bool = True,
) -> str:
    require(needs, profile)
    try:
        done = subprocess.run(
            command, capture_output=True, check=checked, text=True, timeout=timeout
        )
    except subprocess.SubprocessError as error:
        raise CommandError(f"{' '.join(command)} failed: {error}{said(error)}") from error
    except OSError as error:
        raise CommandError(f"{' '.join(command)} failed: {error}") from error
    return done.stdout
