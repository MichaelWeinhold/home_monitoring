from __future__ import annotations

import hashlib
import re
import shutil
import tomllib
from pathlib import Path

import pytest
from pydantic import BaseModel, ConfigDict, Field

REPO_ROOT = Path(__file__).resolve().parents[1]
COPIES = REPO_ROOT / "docs" / "reference" / "ui"
MANIFEST = "sources.toml"

COMMIT = r"^[0-9a-f]{40}$"
DIGEST = r"^[0-9a-f]{64}$"
REPOSITORY = r"^[A-Za-z0-9-]+/[A-Za-z0-9._-]+$"


class Copy(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    path: str = Field(min_length=1)
    repository: str = Field(pattern=REPOSITORY)
    commit: str = Field(pattern=COMMIT)
    sha256: str = Field(pattern=DIGEST)


class Manifest(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    file: tuple[Copy, ...] = Field(min_length=1)


def manifest(root: Path) -> Manifest:
    with (root / MANIFEST).open("rb") as handle:
        return Manifest.model_validate(tomllib.load(handle))


def on_disk(root: Path) -> list[str]:
    return sorted(
        path.relative_to(root).as_posix()
        for path in root.rglob("*")
        if path.is_file() and path.relative_to(root).as_posix() != MANIFEST
    )


def problems(root: Path) -> list[str]:
    copies = manifest(root).file
    named = [copy.path for copy in copies]
    found: list[str] = [
        f"{path} is named twice" for path in sorted(set(named)) if named.count(path) > 1
    ]
    present = on_disk(root)
    found += [f"{path} is not in {MANIFEST}" for path in present if path not in named]
    for copy in copies:
        directory = copy.repository.replace("/", "-")
        if copy.path.split("/", 1)[0] != directory:
            found.append(f"{copy.path} is not under {directory}/")
        target = root / copy.path
        if not target.is_file():
            found.append(f"{copy.path} is missing")
        elif hashlib.sha256(target.read_bytes()).hexdigest() != copy.sha256:
            found.append(f"{copy.path} does not match its sha256")
    return found


def test_every_copy_matches_its_hash_and_nothing_else_is_there() -> None:
    assert problems(COPIES) == []


def test_every_source_carries_its_licence() -> None:
    sources = {copy.path.split("/", 1)[0] for copy in manifest(COPIES).file}
    licensed = {
        copy.path.split("/", 1)[0]
        for copy in manifest(COPIES).file
        if re.fullmatch(r"[^/]+/LICEN[CS]E(\.md|\.txt)?", copy.path)
    }

    assert sources == licensed


def test_each_source_is_pinned_to_one_commit() -> None:
    pins: dict[str, set[str]] = {}
    for copy in manifest(COPIES).file:
        pins.setdefault(copy.repository, set()).add(copy.commit)

    assert all(len(commits) == 1 for commits in pins.values())


@pytest.fixture
def copies(tmp_path: Path) -> Path:
    root = tmp_path / "ui"
    shutil.copytree(COPIES, root)
    return root


def test_an_edited_copy_is_caught(copies: Path) -> None:
    first = manifest(copies).file[0].path
    target = copies / first
    target.write_bytes(target.read_bytes() + b"\n")

    assert problems(copies) == [f"{first} does not match its sha256"]


def test_a_file_the_manifest_does_not_name_is_caught(copies: Path) -> None:
    extra = copies / "vercel-labs-web-interface-guidelines" / "extra.md"
    extra.write_text("x", encoding="utf-8")

    assert problems(copies) == [
        "vercel-labs-web-interface-guidelines/extra.md is not in sources.toml"
    ]


def test_a_removed_copy_is_caught(copies: Path) -> None:
    first = manifest(copies).file[0].path
    (copies / first).unlink()

    assert problems(copies) == [f"{first} is missing"]
