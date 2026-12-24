import json
import shutil
import subprocess
import tempfile
from pathlib import Path
from typing import Final

from pydantic import BaseModel, ConfigDict, ValidationError

from home_platform.profile import Profile
from home_platform.validation import complaints

VERSION: Final = "2.1.326"
PLATFORM: Final = "linux-arm64"
SHA256: Final = "98d56f6ffe53469767a74864a38eaf359d62ef557a8de1b1ad524d61a66ec119"
INSTALLED: Final = Path("/opt/claude")
SEARCH_PATH: Final = "/usr/bin:/bin"
SHOWN: Final = 300


class ClaudeError(RuntimeError):
    pass


class SessionError(ClaudeError):
    pass


class TimedOutError(ClaudeError):
    pass


class DeclinedError(ClaudeError):
    pass


class Result(BaseModel):
    model_config = ConfigDict(extra="ignore", frozen=True)

    is_error: bool = False
    subtype: str = ""
    result: str = ""
    structured_output: object = None


def binary(profile: Profile) -> Path:
    if profile.is_production:
        return INSTALLED / VERSION / "claude"
    found = shutil.which("claude")
    if found is None:
        raise ClaudeError("claude is not on PATH — install Claude Code")
    return Path(found)


def arguments(program: Path, schema: str, system: str, model: str) -> list[str]:
    return [
        str(program),
        "-p",
        "--output-format",
        "json",
        "--model",
        model,
        "--tools",
        "",
        "--json-schema",
        schema,
        "--strict-mcp-config",
        "--setting-sources",
        "",
        "--disable-slash-commands",
        "--permission-mode",
        "dontAsk",
        "--no-session-persistence",
        "--system-prompt",
        system,
    ]


def environment(directory: Path, token: str) -> dict[str, str]:
    return {
        "HOME": str(directory),
        "PATH": SEARCH_PATH,
        "CLAUDE_CONFIG_DIR": str(directory),
        "CLAUDE_CODE_OAUTH_TOKEN": token,
        "DISABLE_UPDATES": "1",
        "CLAUDE_CODE_DISABLE_NONESSENTIAL_TRAFFIC": "1",
    }


def shown(text: str) -> str:
    return " ".join(text.split())[:SHOWN]


def parsed(completed: subprocess.CompletedProcess[str]) -> Result:
    try:
        payload: object = json.loads(completed.stdout)
    except ValueError:
        raise ClaudeError(f"claude exited {completed.returncode} without a result") from None
    try:
        return Result.model_validate(payload)
    except ValidationError as error:
        raise ClaudeError(f"claude answered an unexpected shape: {complaints(error)}") from None


def run(command: list[str], prompt: str, token: str, timeout: float, runs: Path) -> object:
    runs.mkdir(parents=True, exist_ok=True, mode=0o700)
    directory = Path(tempfile.mkdtemp(prefix="run-", dir=runs))
    try:
        completed = subprocess.run(
            command,
            input=prompt,
            capture_output=True,
            text=True,
            timeout=timeout,
            cwd=directory,
            env=environment(directory, token),
            check=False,
        )
    except subprocess.TimeoutExpired:
        raise TimedOutError(f"the model timed out after {timeout:g} s") from None
    except OSError as error:
        raise ClaudeError(f"claude could not be started: {error.strerror}") from None
    finally:
        shutil.rmtree(directory, ignore_errors=True)
    result = parsed(completed)
    if result.is_error:
        raise SessionError(f"the Claude session failed: {shown(result.result or result.subtype)}")
    if result.structured_output is None:
        raise DeclinedError(f"the model declined: {shown(result.result)}")
    return result.structured_output


if __name__ == "__main__":
    print(VERSION, PLATFORM, SHA256)
