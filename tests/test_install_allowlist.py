from __future__ import annotations

import re
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]
INSTALL = REPO_ROOT / "deploy" / "systemd" / "install.sh"
STEPS = REPO_ROOT / "docs" / "MANUAL_STEPS.md"

FENCE = re.compile(r"^```\n(Cmnd_Alias BRIEFING_.*?)^```", re.DOTALL | re.MULTILINE)
CONTINUATION = re.compile(r"\\\n\s*")
ALIAS = re.compile(r"^Cmnd_Alias\s+(\w+)\s*=\s*(.+)$", re.MULTILINE)
SPEC = re.compile(r"^\S+\s+ALL=\((\w+)\)\s+NOPASSWD:\s*(.+)$", re.MULTILINE)
AS_ROOT = re.compile(r"^[ \t]*sudo -n (?!-u\b)(\S+)\s+(\S+)", re.MULTILINE)
AS_SERVICE = re.compile(r"^as_service (\S+)", re.MULTILINE)
UNGUARDED = re.compile(r"^[ \t]*sudo (?!-n\b)", re.MULTILINE)
STAGE_DIR = re.compile(r'^STAGE_DIR="(.+)"$', re.MULTILINE)
CONSTANT = re.compile(r'^([A-Z_]+)="([^"$]*)"$', re.MULTILINE)
UNIT = "briefing-agent.service"

Verb = tuple[str, str | None]


def allowlist() -> str:
    found = FENCE.search(STEPS.read_text(encoding="utf-8"))
    assert found is not None, f"{STEPS.name} has no sudoers block to compare against"
    return CONTINUATION.sub(" ", found.group(1))


def commands(text: str) -> dict[str, list[list[str]]]:
    return {
        name: [command.split() for command in body.split(",")] for name, body in ALIAS.findall(text)
    }


def verbs(text: str, runas: str) -> set[Verb]:
    aliases = commands(text)
    found: set[Verb] = set()
    for principal, body in SPEC.findall(text):
        if principal != runas:
            continue
        for name in (name.strip() for name in body.split(",")):
            for command in aliases[name]:
                binary = Path(command[0]).name
                found.add((binary, command[1] if len(command) > 1 else None))
    return found


def script() -> str:
    return INSTALL.read_text(encoding="utf-8")


def resolved(argument: str, constants: dict[str, str]) -> str | None:
    for name, value in constants.items():
        argument = argument.replace(f'"${name}"', value).replace(f"${name}", value)
    argument = argument.strip('"')
    return None if "$" in argument else argument


def root_verbs(text: str) -> set[Verb]:
    constants = dict(CONSTANT.findall(text))
    return {(binary, resolved(argument, constants)) for binary, argument in AS_ROOT.findall(text)}


def test_every_root_verb_install_sh_uses_is_in_the_allowlist() -> None:
    allowed = verbs(allowlist(), "root")
    binaries = {binary for binary, _ in allowed}
    used = root_verbs(script())

    assert used
    for binary, argument in sorted(used, key=str):
        if argument is None:
            assert binary in binaries, f"{binary} is in no allowlist entry"
        else:
            assert (binary, argument) in allowed, f"not in the allowlist: {binary} {argument}"


def test_every_service_user_verb_install_sh_uses_is_in_the_allowlist() -> None:
    allowed = {binary for binary, _ in verbs(allowlist(), "briefing")}
    used = set(AS_SERVICE.findall(script()))

    assert used
    assert used <= allowed, f"not in the allowlist: {sorted(used - allowed)}"


def test_the_probes_are_allowed_as_the_service_user_and_not_as_root() -> None:
    text = allowlist()

    assert ("true", None) in verbs(text, "briefing")
    assert ("test", None) in verbs(text, "briefing")
    assert not {"true", "test"} & {binary for binary, _ in verbs(text, "root")}


def test_install_sh_asks_for_no_password_it_cannot_answer() -> None:
    assert not UNGUARDED.findall(script())


def test_the_allowlist_pins_every_systemctl_verb_by_name() -> None:
    for command in commands(allowlist())["BRIEFING_CTL"]:
        assert not any("*" in token or "?" in token for token in command), command
        assert len(command) >= 2


def test_the_staged_unit_is_the_path_the_allowlist_pins() -> None:
    directory = STAGE_DIR.search(script())
    assert directory is not None
    staged = f"{directory.group(1)}/{UNIT}".removeprefix("$HOME/")

    source = commands(allowlist())["BRIEFING_UNIT"][0][-2]

    assert source.endswith(staged)
    assert not source.startswith("/tmp/")
    assert not staged.startswith("/tmp/")
