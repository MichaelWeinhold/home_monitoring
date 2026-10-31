from __future__ import annotations

import hashlib
import re
from pathlib import Path

import pytest

REPO_ROOT = Path(__file__).resolve().parents[1]
STEPS = REPO_ROOT / "docs" / "manual-steps"
RECORDED_SHA = re.compile(r"`sha256 ([0-9a-f]{8,64})`")

HOST_FILES = {
    "deploy/nftables/nftables.conf": "host-firewall.md",
    "deploy/nftables/10-home-monitoring.conf": "host-firewall.md",
    "deploy/apt/52home-monitoring": "security-updates.md",
    "deploy/ssh/10-hardening.conf": "ssh-and-sudo.md",
}

CONTENTS = (
    "chain input {",
    "ExecStop=/usr/sbin/nft delete table inet home_filter\n```",
    "Unattended-Upgrade::Package-Blacklist {",
    "KbdInteractiveAuthentication no\nPermitRootLogin no",
)


def recorded(path: str) -> str:
    steps = STEPS / HOST_FILES[path]
    text = steps.read_text(encoding="utf-8")
    start = text.find(f"`{path}`")
    assert start >= 0, f"{steps.name} does not name {path}"
    paragraph = text[start : text.find("\n\n", start)]
    match = RECORDED_SHA.search(paragraph)
    assert match is not None, f"{steps.name} records no sha256 beside {path}"
    return match.group(1)


@pytest.mark.parametrize("path", HOST_FILES)
def test_manual_steps_records_the_sha256_of_each_tracked_host_file(path: str) -> None:
    digest = hashlib.sha256((REPO_ROOT / path).read_bytes()).hexdigest()

    assert digest.startswith(recorded(path)), (
        f"{path} hashes to {digest} and {HOST_FILES[path]} records {recorded(path)} as installed "
        "— re-install it on the Pi, or the file here is not the file the host runs"
    )


@pytest.mark.parametrize("line", CONTENTS)
def test_manual_steps_points_at_the_files_and_does_not_carry_them(line: str) -> None:
    assert all(line not in steps.read_text(encoding="utf-8") for steps in STEPS.glob("*.md"))
