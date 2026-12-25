"""
title: Unit — atomic text and bytes publication
kind: tests
layer: n/a
summary: Published files retain existing permissions or respect the creation umask; failed publication removes temporary files and preserves the previous target, and successful publication flushes to disk before replacement.
"""

import errno
import fcntl
import os
import re
import stat
import sys
from pathlib import Path
from types import SimpleNamespace
from typing import IO, Any

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))

import atomic_write  # noqa: E402

pytestmark = pytest.mark.unit


@pytest.mark.skipif(os.geteuid() == 0, reason="root can read a mode-0200 file")
@pytest.mark.parametrize("data", ["red report\n", b"red report\n"])
def test_an_unreadable_target_is_replaced_and_keeps_its_mode(tmp_path, data):
    target = tmp_path / "published"
    target.write_bytes(b"old green report\n")
    target.chmod(0o200)
    try:
        assert atomic_write.write_if_changed(str(target), data) is True
        assert stat.S_IMODE(target.stat().st_mode) == 0o200
    finally:
        target.chmod(0o600)
    assert target.read_bytes() == b"red report\n"
    assert set(tmp_path.iterdir()) == {target}


def test_a_comparison_error_other_than_permission_denied_propagates(
    tmp_path, monkeypatch
):
    target = tmp_path / "published"
    target.write_bytes(b"old complete file")
    failure = OSError("comparison failed")

    def refuse(path, mode="r", *args, **kwargs):
        # Only the comparison read fails: were its error swallowed, the write
        # would succeed and the target would hold the new bytes.
        if mode == "rb":
            raise failure
        return open(path, mode, *args, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(atomic_write, "open", refuse, raising=False)
        with pytest.raises(OSError) as caught:
            atomic_write.write_if_changed(str(target), b"new complete file")
    assert caught.value is failure
    assert target.read_bytes() == b"old complete file"
    assert set(tmp_path.iterdir()) == {target}


@pytest.mark.parametrize("linked", [False, True])
def test_exclusive_temp_collision_preserves_unowned_file(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, *, linked: bool
) -> None:
    target = tmp_path / "published"
    target.write_bytes(b"old complete file")
    unrelated = tmp_path / "unrelated"
    unrelated.write_bytes(b"unrelated contents")
    scratch = tmp_path / ".published.collision.tmp"
    if linked:
        scratch.symlink_to(unrelated)
    else:
        scratch.write_bytes(b"unrelated contents")
    monkeypatch.setattr(
        atomic_write.uuid, "uuid4", lambda: SimpleNamespace(hex="collision")
    )

    with pytest.raises(FileExistsError):
        atomic_write.write_if_changed(str(target), b"new complete file")

    assert target.read_bytes() == b"old complete file"
    assert scratch.read_bytes() == unrelated.read_bytes() == b"unrelated contents"
    assert scratch.is_symlink() is linked


@pytest.mark.parametrize("data", ["snowman: ☃\n", b"binary: \x00\xff\n"])
@pytest.mark.parametrize("mode", [0o640, 0o664, 0o755, 0o2755])
@pytest.mark.parametrize("publisher", ["write_atomic", "write_if_changed"])
def test_existing_target_keeps_its_mode(tmp_path, data, mode, publisher):
    target = tmp_path / "published"
    target.write_bytes(b"old complete file")
    target.chmod(mode)
    if stat.S_IMODE(target.stat().st_mode) != mode:
        pytest.skip("the file system does not retain the requested permission bits")
    previous_umask = os.umask(0o077)
    try:
        getattr(atomic_write, publisher)(str(target), data)
    finally:
        os.umask(previous_umask)
    assert stat.S_IMODE(target.stat().st_mode) == mode
    assert target.read_bytes() == (
        data.encode("utf-8") if isinstance(data, str) else data
    )


@pytest.mark.parametrize("data", ["snowman: ☃\n", b"binary: \x00\xff\n"])
@pytest.mark.parametrize("mask", [0o002, 0o027, 0o077])
@pytest.mark.parametrize("publisher", ["write_atomic", "write_if_changed"])
def test_new_target_respects_umask(tmp_path, data, mask, publisher):
    target = tmp_path / "published"
    previous_umask = os.umask(mask)
    try:
        getattr(atomic_write, publisher)(str(target), data)
    finally:
        os.umask(previous_umask)
    assert stat.S_IMODE(target.stat().st_mode) == 0o666 & ~mask
    assert target.read_bytes() == (
        data.encode("utf-8") if isinstance(data, str) else data
    )


@pytest.mark.parametrize("operation", ["fchmod", "fsync", "replace"])
@pytest.mark.parametrize("error_type", [OSError, KeyboardInterrupt])
@pytest.mark.parametrize("publisher", ["write_atomic", "write_if_changed"])
def test_publication_error_removes_temp_and_preserves_target(
    tmp_path, monkeypatch, operation, error_type, publisher
):
    target = tmp_path / "published"
    before = b"old complete file"
    target.write_bytes(before)
    target.chmod(0o640)
    failure = error_type("publication interrupted")

    def refuse(*args, **kwargs):
        raise failure

    monkeypatch.setattr(os, operation, refuse)
    with pytest.raises(error_type) as caught:
        getattr(atomic_write, publisher)(str(target), b"new complete file")
    assert caught.value is failure
    assert target.read_bytes() == before
    assert stat.S_IMODE(target.stat().st_mode) == 0o640
    assert list(tmp_path.iterdir()) == [target]


def test_failed_first_publication_leaves_no_file(tmp_path, monkeypatch):
    target = tmp_path / "published"

    def refuse(*args):
        raise OSError("publication interrupted")

    monkeypatch.setattr(os, "replace", refuse)
    with pytest.raises(OSError, match="publication interrupted"):
        atomic_write.write_if_changed(str(target), b"new complete file")
    assert list(tmp_path.iterdir()) == []


@pytest.mark.parametrize("publisher", ["write_atomic", "write_if_changed"])
def test_fsync_precedes_atomic_replacement(tmp_path, monkeypatch, publisher):
    target = tmp_path / "published"
    target.write_bytes(b"old complete file")
    target.chmod(0o664)
    data = b"new complete file\n"
    fsync, replace = os.fsync, os.replace
    synced = []

    def sync(handle):
        assert os.fstat(handle).st_size == len(data)
        assert stat.S_IMODE(os.fstat(handle).st_mode) == 0o664
        synced.append(handle)
        fsync(handle)

    def publish(source, destination):
        source = Path(source)
        assert synced
        assert source != target and source.parent == target.parent
        assert source.read_bytes() == data
        assert target.read_bytes() == b"old complete file"
        replace(source, destination)

    monkeypatch.setattr(os, "fsync", sync)
    monkeypatch.setattr(os, "replace", publish)
    getattr(atomic_write, publisher)(str(target), data)
    assert target.read_bytes() == data
    assert list(tmp_path.iterdir()) == [target]


def test_unchanged_target_is_untouched(tmp_path):
    target = tmp_path / "published"
    target.write_text("complete text\n", encoding="utf-8")
    before = target.stat()
    assert not atomic_write.write_if_changed(str(target), "complete text\n")
    after = target.stat()
    assert (after.st_ino, after.st_mtime_ns, after.st_mode) == (
        before.st_ino,
        before.st_mtime_ns,
        before.st_mode,
    )
    assert list(tmp_path.iterdir()) == [target]


@pytest.mark.parametrize("name", ["published", "nested/published"])
def test_relative_target_and_missing_parent(tmp_path, monkeypatch, name):
    monkeypatch.chdir(tmp_path)
    assert atomic_write.write_if_changed(name, b"complete file")
    assert (tmp_path / name).read_bytes() == b"complete file"


@pytest.mark.parametrize(
    "error_type", [OSError, KeyboardInterrupt, GeneratorExit, RuntimeError]
)
@pytest.mark.parametrize("cleanup", ["removed", "missing", "refused"])
@pytest.mark.parametrize("publisher", ["write_atomic", "write_if_changed"])
def test_cleanup_preserves_publication_error_and_names_any_leftover(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    error_type: type[BaseException],
    cleanup: str,
    publisher: str,
) -> None:
    target = tmp_path / "published"
    target.write_bytes(b"old complete file")
    failure = error_type("publication failed")
    real_unlink = os.unlink

    def refuse(*args: object) -> None:
        raise failure

    def discard(path: str) -> None:
        assert Path(path).parent == tmp_path
        if cleanup == "refused":
            raise PermissionError("cleanup refused")
        real_unlink(path)
        if cleanup == "missing":
            raise FileNotFoundError("already gone")

    monkeypatch.setattr(os, "replace", refuse)
    monkeypatch.setattr(os, "unlink", discard)
    with pytest.raises(BaseException) as caught:
        getattr(atomic_write, publisher)(str(target), b"new complete file")

    assert target.read_bytes() == b"old complete file"
    leftovers = [path for path in tmp_path.iterdir() if path != target]
    if cleanup == "refused":
        assert len(leftovers) == 1
        if isinstance(failure, OSError):
            assert isinstance(caught.value, atomic_write.TemporaryLeft)
            assert caught.value.__cause__ is failure
            assert str(caught.value).startswith(str(failure))
            assert leftovers[0].name in str(caught.value)
            assert "could not be removed" in str(caught.value)
        else:
            assert caught.value is failure
    else:
        assert caught.value is failure
        assert leftovers == []


@pytest.mark.parametrize("name", ["published.md", "a" * 250, "é" * 125])
def test_temporary_name_identifies_target_within_the_byte_limit(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    target = tmp_path / name
    replace = os.replace

    def publish(source: str, destination: str) -> None:
        scratch = Path(source)
        matched = re.fullmatch(r"\.(.+)\.([0-9a-f]{32})\.tmp", scratch.name)
        assert matched is not None
        prefix = os.fsencode(matched.group(1))
        assert os.fsencode(name).startswith(prefix)
        assert len(os.fsencode(scratch.name)) <= 255
        assert len(prefix) == min(len(os.fsencode(name)), 217)
        replace(source, destination)

    monkeypatch.setattr(os, "replace", publish)
    atomic_write.write_atomic(str(target), b"new complete file")
    assert target.read_bytes() == b"new complete file"


@pytest.mark.parametrize("saved_mode", [None, 0o640, 0o2755])
def test_known_mode_is_private_until_all_bytes_are_written(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, saved_mode: int | None
) -> None:
    target = tmp_path / "published"
    target.write_bytes(b"old complete file")
    target.chmod(0o600)
    data = b"new complete file"
    real_open, real_chmod = os.open, os.fchmod
    changed = []

    def create(path: str, flags: int, mode: int = 0o777) -> int:
        assert mode == 0o600
        descriptor = real_open(path, flags, mode)
        assert stat.S_IMODE(os.fstat(descriptor).st_mode) & 0o077 == 0
        return descriptor

    def chmod(descriptor: int, mode: int) -> None:
        assert os.fstat(descriptor).st_size == len(data)
        assert stat.S_IMODE(os.fstat(descriptor).st_mode) & 0o077 == 0
        changed.append(mode)
        real_chmod(descriptor, mode)

    monkeypatch.setattr(os, "open", create)
    monkeypatch.setattr(os, "fchmod", chmod)
    previous_umask = os.umask(0)
    try:
        atomic_write.write_atomic(str(target), data, mode=saved_mode)
    finally:
        os.umask(previous_umask)
    assert changed == [saved_mode if saved_mode is not None else 0o600]
    assert target.read_bytes() == data


@pytest.mark.parametrize("publisher", ["write_atomic", "write_if_changed"])
@pytest.mark.parametrize("existing", [False, True])
@pytest.mark.parametrize("cleanup", ["removed", "refused"])
def test_a_partial_write_never_publishes_and_reports_failed_cleanup(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    publisher: str,
    *,
    existing: bool,
    cleanup: str,
) -> None:
    target = tmp_path / "published"
    if existing:
        target.write_bytes(b"old complete file")
    failure = OSError("write failed midway")

    class HalfWritten:
        def __init__(self, stream: IO[Any]) -> None:
            self.stream = stream

        def __enter__(self) -> "HalfWritten":
            return self

        def __exit__(self, *exc: object) -> None:
            self.stream.close()

        def write(self, data: bytes) -> None:
            self.stream.write(data[:4])
            raise failure

    def half_open(
        path: str, mode: str = "r", *args: Any, **kwargs: Any
    ) -> IO[Any] | HalfWritten:
        stream = open(path, mode, *args, **kwargs)  # noqa: SIM115 -- the publisher enters and closes the returned stream
        return HalfWritten(stream) if mode == "xb" else stream

    def refuse(path: str) -> None:
        assert Path(path).parent == tmp_path
        raise PermissionError("cleanup refused")

    monkeypatch.setattr(atomic_write, "open", half_open, raising=False)
    if cleanup == "refused":
        monkeypatch.setattr(os, "unlink", refuse)
    with pytest.raises(OSError) as caught:
        getattr(atomic_write, publisher)(str(target), b"new complete file")
    assert target.exists() is existing
    if existing:
        assert target.read_bytes() == b"old complete file"
    leftovers = [path for path in tmp_path.iterdir() if path != target]
    if cleanup == "refused":
        assert isinstance(caught.value, atomic_write.TemporaryLeft)
        assert caught.value.__cause__ is failure
        assert len(leftovers) == 1
        assert leftovers[0].name in str(caught.value)
        assert leftovers[0].read_bytes() == b"new "
    else:
        assert caught.value is failure
        assert leftovers == []


# --- the folder lock a writer holds ----------------------------------------------------


@pytest.mark.parametrize("wait", [True, False])
@pytest.mark.parametrize("number", [errno.EBADF, errno.ENOLCK, errno.EOPNOTSUPP])
def test_a_file_system_with_no_folder_lock_is_said_in_one_line(
    tmp_path, monkeypatch, number, wait
):
    def refuse(_fd, _operation):
        raise OSError(number, os.strerror(number))

    monkeypatch.setattr(fcntl, "flock", refuse)
    folder = os.open(tmp_path, os.O_RDONLY)
    try:
        said = atomic_write.lock_folder(folder, wait=wait)
    finally:
        os.close(folder)
    assert said is not None and os.strerror(number) in said
    assert "without the lock" in said and "\n" not in said


@pytest.mark.parametrize("number", [errno.EIO, errno.EACCES, errno.EPERM])
def test_any_other_lock_failure_propagates(tmp_path, monkeypatch, number):
    def refuse(_fd, _operation):
        raise OSError(number, os.strerror(number))

    monkeypatch.setattr(fcntl, "flock", refuse)
    folder = os.open(tmp_path, os.O_RDONLY)
    try:
        with pytest.raises(OSError) as caught:
            atomic_write.lock_folder(folder, wait=True)
    finally:
        os.close(folder)
    assert caught.value.errno == number


def test_a_held_folder_lock_is_honoured_and_ends_with_its_descriptor(tmp_path):
    first, second = (os.open(tmp_path, os.O_RDONLY) for _ in range(2))
    try:
        assert atomic_write.lock_folder(first, wait=False) is None
        with pytest.raises(BlockingIOError):
            atomic_write.lock_folder(second, wait=False)
        os.close(first)
        assert atomic_write.lock_folder(second, wait=False) is None
    finally:
        os.close(second)
    assert list(tmp_path.iterdir()) == []


def test_a_closed_descriptor_is_not_read_as_a_missing_lock(tmp_path):
    folder = os.open(tmp_path, os.O_RDONLY)
    os.close(folder)
    with pytest.raises(OSError) as caught:
        atomic_write.lock_folder(folder, wait=True)
    assert caught.value.errno == errno.EBADF
