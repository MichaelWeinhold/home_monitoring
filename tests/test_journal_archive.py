import dataclasses
import fcntl
import os
from dataclasses import dataclass
from pathlib import Path

import pytest

from home_platform.capabilities import CapabilityError
from home_platform.journal import archive
from home_platform.journal.archive import (
    BLOCK,
    LOCK,
    MEGABYTE,
    Archiver,
    Boot,
    Journald,
    Retention,
    boots,
    earlier,
    locked,
    previous,
    prune,
    read,
    sources,
    sparse,
)
from home_platform.journal.records import CURRENT, JournalError
from home_platform.profile import Profile

BOOT = "4bfd46c972254952940e0caecfefcba2"
OTHER = "0f1e2d3c4b5a69788796a5b4c3d2e1f0"
MACHINE = "abd638bb7a9c4f0e8d1c2b3a49586776"
RUNNING = "99999999999999999999999999999999"


@dataclass
class FakeJournald:
    calls: int = 0
    syncs: int = 0
    error: Exception | None = None
    lock: Path | None = None
    contended: list[bool] = dataclasses.field(default_factory=list)

    def flush(self) -> None:
        self.calls += 1
        self._observe()

    def sync(self) -> None:
        self.syncs += 1
        self._observe()

    def _observe(self) -> None:
        if self.lock is not None:
            self.contended.append(held(self.lock))
        if self.error is not None:
            raise self.error


def held(lock: Path) -> bool:
    descriptor = os.open(lock, os.O_RDWR)
    try:
        fcntl.flock(descriptor, fcntl.LOCK_EX | fcntl.LOCK_NB)
    except BlockingIOError:
        return True
    finally:
        os.close(descriptor)
    return False


def left(directory: Path) -> list[str]:
    return sorted(child.name for child in directory.iterdir() if child.name != LOCK)


def runtime(tmp_path: Path, *names: str) -> Path:
    directory = tmp_path / "run" / MACHINE
    directory.mkdir(parents=True)
    for name in names:
        (directory / name).write_bytes(name.encode())
    return directory.parent


def archiver(
    tmp_path: Path, journald: FakeJournald, *names: str, keep: Retention | None = None
) -> Archiver:
    target = tmp_path / "archive"
    target.mkdir(exist_ok=True)
    return Archiver(
        target,
        keep or Retention(),
        journald,
        lambda: BOOT,
        runtime=runtime(tmp_path, *names) if names else tmp_path / "run",
    )


def archived(directory: Path, identity: str, size: int, stamp: float) -> Boot:
    path = directory / identity
    path.mkdir(parents=True)
    (path / "system@1.journal").write_bytes(b"x" * size)
    os.utime(path, (stamp, stamp))
    return Boot(identity, path)


def test_the_rotated_files_are_copied_under_the_boot_that_wrote_them(tmp_path: Path) -> None:
    journald = FakeJournald()
    subject = archiver(
        tmp_path, journald, "system@a-1.journal", "user-1000@b-2.journal", "system.journal"
    )

    boot = subject.run()

    assert journald.calls == 1
    assert boot is not None
    assert boot.id == BOOT
    assert [file.name for file in boot.files] == ["system@a-1.journal", "user-1000@b-2.journal"]
    assert (boot.path / "system@a-1.journal").read_bytes() == b"system@a-1.journal"
    assert oct((boot.path / "system@a-1.journal").stat().st_mode & 0o777) == oct(0o640)
    assert left(subject.directory) == [BOOT]


def test_a_second_archive_of_the_same_boot_replaces_the_first(tmp_path: Path) -> None:
    subject = archiver(tmp_path, FakeJournald(), "system@a-1.journal")
    assert subject.run() is not None
    (subject.runtime / MACHINE / "system@a-2.journal").write_bytes(b"later")

    boot = subject.run()

    assert boot is not None
    assert [file.name for file in boot.files] == ["system@a-1.journal", "system@a-2.journal"]
    assert left(subject.directory) == [BOOT]


def allocated(path: Path) -> int:
    return path.stat().st_blocks * 512


def holes(tmp_path: Path) -> bool:
    probe = tmp_path / "probe"
    with probe.open("wb") as writer:
        writer.seek(64 * BLOCK)
        writer.write(b"x")
    return allocated(probe) < 64 * BLOCK


def test_the_copy_equals_its_source_and_leaves_the_zero_blocks_as_holes(tmp_path: Path) -> None:
    source = tmp_path / "system@a-1.journal"
    source.write_bytes(b"head" + bytes(BLOCK - 4) + bytes(256 * BLOCK) + b"tail" * 1024)
    target = tmp_path / "copy.journal"

    sparse(source, target)

    assert target.read_bytes() == source.read_bytes()
    if holes(tmp_path):
        assert allocated(target) < 64 * BLOCK


def test_a_copy_that_ends_in_zeros_keeps_its_size(tmp_path: Path) -> None:
    source = tmp_path / "system.journal"
    source.write_bytes(b"data" + bytes(8 * BLOCK + 17))
    target = tmp_path / "copy.journal"

    sparse(source, target)

    assert target.stat().st_size == source.stat().st_size
    assert target.read_bytes() == source.read_bytes()


def test_an_empty_file_copies_as_empty(tmp_path: Path) -> None:
    source = tmp_path / "system.journal"
    source.write_bytes(b"")
    target = tmp_path / "copy.journal"

    sparse(source, target)

    assert target.read_bytes() == b""


def test_a_snapshot_syncs_without_rotating_and_copies_the_online_file_too(
    tmp_path: Path,
) -> None:
    journald = FakeJournald()
    subject = archiver(tmp_path, journald, "system@a-1.journal", "system.journal")

    boot = subject.snapshot()

    assert (journald.syncs, journald.calls) == (1, 0)
    assert boot is not None
    assert [file.name for file in boot.files] == ["system.journal", "system@a-1.journal"]
    assert (boot.path / "system.journal").read_bytes() == b"system.journal"
    assert left(subject.directory) == [BOOT]


def test_the_shutdown_archive_replaces_the_boots_last_snapshot(tmp_path: Path) -> None:
    subject = archiver(tmp_path, FakeJournald(), "system.journal")
    assert subject.snapshot() is not None
    live = subject.runtime / MACHINE
    (live / "system.journal").rename(live / "system@a-1.journal")

    boot = subject.run()

    assert boot is not None
    assert [file.name for file in boot.files] == ["system@a-1.journal"]
    assert left(subject.directory) == [BOOT]


def test_a_snapshot_and_an_archive_each_hold_the_lock_while_they_copy(tmp_path: Path) -> None:
    journald = FakeJournald(lock=tmp_path / "archive" / LOCK)
    subject = archiver(tmp_path, journald, "system@a-1.journal")

    assert subject.snapshot() is not None
    assert subject.run() is not None
    assert journald.contended == [True, True]
    assert not held(subject.directory / LOCK)


def test_the_lock_is_one_holder_at_a_time(tmp_path: Path) -> None:
    with locked(tmp_path):
        assert held(tmp_path / LOCK)
    assert not held(tmp_path / LOCK)


def test_a_failed_snapshot_keeps_nothing_and_never_raises(tmp_path: Path) -> None:
    subject = archiver(
        tmp_path, FakeJournald(error=CapabilityError("journald is gone")), "system.journal"
    )

    assert subject.snapshot() is None
    assert left(subject.directory) == []


def test_a_failed_flush_archives_nothing_and_never_raises(tmp_path: Path) -> None:
    subject = archiver(
        tmp_path, FakeJournald(error=CapabilityError("journald is gone")), "system@a-1.journal"
    )

    assert subject.run() is None
    assert left(subject.directory) == []


def test_nothing_rotated_is_a_failure_and_leaves_no_partial_archive(tmp_path: Path) -> None:
    subject = archiver(tmp_path, FakeJournald(), "system.journal")

    assert subject.run() is None
    assert left(subject.directory) == []


def test_an_unreadable_runtime_is_a_failure_rather_than_an_exception(tmp_path: Path) -> None:
    subject = archiver(tmp_path, FakeJournald())

    assert subject.run() is None


def test_a_boot_id_the_host_refuses_archives_nothing(tmp_path: Path) -> None:
    def refused() -> str:
        raise CapabilityError("/proc/sys/kernel/random/boot_id held '../../etc'")

    subject = dataclasses.replace(
        archiver(tmp_path, FakeJournald(), "system@a-1.journal"), booted=refused
    )

    assert subject.run() is None
    assert left(subject.directory) == []


def test_pruning_keeps_the_newest_boots_up_to_the_count(tmp_path: Path) -> None:
    for index in range(5):
        archived(tmp_path, f"{index:032x}", 10, 1_000 + index)

    dropped = prune(tmp_path, Retention(keep_boots=2))

    assert sorted(boot.id for boot in dropped) == [f"{index:032x}" for index in range(3)]
    assert [boot.id for boot in boots(tmp_path)] == [f"{4:032x}", f"{3:032x}"]


def test_pruning_drops_the_oldest_until_the_archive_fits(tmp_path: Path) -> None:
    for index in range(3):
        archived(tmp_path, f"{index:032x}", MEGABYTE, 1_000 + index)

    prune(tmp_path, Retention(keep_megabytes=2))

    assert [boot.id for boot in boots(tmp_path)] == [f"{2:032x}", f"{1:032x}"]


def test_the_newest_boot_survives_even_when_it_alone_is_over_the_ceiling(tmp_path: Path) -> None:
    archived(tmp_path, OTHER, 10, 1_000)
    archived(tmp_path, BOOT, 2 * MEGABYTE, 2_000)

    prune(tmp_path, Retention(keep_megabytes=1))

    assert [boot.id for boot in boots(tmp_path)] == [BOOT]


def test_only_boot_directories_count_as_archived(tmp_path: Path) -> None:
    archived(tmp_path, BOOT, 10, 1_000)
    (tmp_path / f"{OTHER}.partial").mkdir()
    (tmp_path / "notes").mkdir()

    assert [boot.id for boot in boots(tmp_path)] == [BOOT]
    assert previous(tmp_path) == Boot(BOOT, tmp_path / BOOT)
    assert boots(tmp_path / "missing") == []
    assert previous(tmp_path / "missing") is None


def test_with_no_archive_the_log_view_reads_the_current_boot_only(tmp_path: Path) -> None:
    assert sources(tmp_path / "missing", BOOT) == CURRENT
    assert sources(tmp_path, BOOT) == CURRENT


def test_the_running_boots_own_snapshot_is_not_an_earlier_boot(tmp_path: Path) -> None:
    archived(tmp_path, BOOT, 1, 2_000)

    assert sources(tmp_path, BOOT) == CURRENT
    assert earlier(tmp_path, BOOT) == []
    assert earlier(tmp_path, OTHER) == [Boot(BOOT, tmp_path / BOOT)]


def test_with_an_archive_the_log_view_reads_it_before_the_runtime_journal(tmp_path: Path) -> None:
    store = tmp_path / "archive"
    archived(store, OTHER, 1, 1_000)
    archived(store, BOOT, 1, 2_000)
    live = runtime(tmp_path, "system.journal")

    found = sources(store, RUNNING, live)

    assert found == (
        f"--file={store / OTHER / 'system@1.journal'}",
        f"--file={store / BOOT / 'system@1.journal'}",
        f"--file={live / MACHINE / 'system.journal'}",
    )
    assert sources(store, BOOT, live) == (
        f"--file={store / OTHER / 'system@1.journal'}",
        f"--file={live / MACHINE / 'system.journal'}",
    )


def test_an_archive_that_cannot_be_listed_is_a_journal_error(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    def refused(directory: Path) -> list[Boot]:
        raise PermissionError("denied")

    monkeypatch.setattr(archive, "boots", refused)

    with pytest.raises(JournalError):
        sources(tmp_path, BOOT)


def test_without_systemd_nothing_is_flushed_or_read(tmp_path: Path) -> None:
    with pytest.raises(CapabilityError):
        Journald(Profile.DEVELOPMENT).flush()
    with pytest.raises(CapabilityError):
        Journald(Profile.DEVELOPMENT).sync()
    with pytest.raises(CapabilityError):
        read(Profile.DEVELOPMENT, Boot(BOOT, tmp_path))
