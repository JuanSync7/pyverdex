"""
title: Integration — a template clone refuses files its patch cannot carry
kind: tests
layer: n/a
summary: A non-ignored untracked file stops cloning before a destination exists; ignored local files do not stop it, and tracked edits and intent-to-add files reach the clone without changing the source index.
"""

import datetime
import os
import subprocess
from pathlib import Path

import pytest
from run_date import RunDateError, load
from scripts.child_env import build_child_env
from test_scratch_root_gate import child_timeout

import hermetic_git

pytestmark = pytest.mark.integration


@pytest.fixture
def source(tmp_path, monkeypatch):
    for key, value in hermetic_git.git_env_vars(tmp_path).items():
        monkeypatch.setenv(key, value)
    root = tmp_path / "source"
    root.mkdir()
    (root / ".gitignore").write_text("*.ignored\n", encoding="utf-8")
    (root / "tracked.txt").write_text("original\n", encoding="utf-8")
    (root / "stat-only.txt").write_text("unchanged\n", encoding="utf-8")
    (root / "binary.bin").write_bytes(b"\x00original\xff")
    for argv in (("init", "-q"), ("add", "."), ("commit", "-qm", "fixture")):
        _git(root, *argv)
    return root


def _git(root, *argv):
    return subprocess.run(
        ["git", *argv],
        cwd=str(root),
        env=build_child_env(),
        capture_output=True,
        check=True,
        timeout=child_timeout(),
    ).stdout


@pytest.mark.parametrize("name", ["new.py", "nested/new file.py", "line\nbreak.py"])
def test_untracked_files_refuse_before_cloning(source, tmp_path, name):
    path = source / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text("untracked\n", encoding="utf-8")
    before = (source / ".git/index").read_bytes()
    dest = tmp_path / "clone"
    with pytest.raises(AssertionError, match="untracked") as refused:
        hermetic_git.clone_including_worktree(source, dest, tmp_path)
    message = str(refused.value)
    assert repr(name) in message
    assert "1 non-ignored untracked" in message
    assert ".git/info/exclude" in message
    assert "git add -N" in message
    assert not dest.exists()
    assert (source / ".git/index").read_bytes() == before


def test_untracked_refusal_lists_only_the_first_ten_paths(source, tmp_path):
    names = ["new-%02d.txt" % n for n in range(12)]
    for name in names:
        (source / name).write_text("untracked\n", encoding="utf-8")
    with pytest.raises(AssertionError, match="untracked") as refused:
        hermetic_git.clone_including_worktree(source, tmp_path / "clone", tmp_path)
    message = str(refused.value)
    assert "12 non-ignored untracked" in message
    for name in names[:10]:
        assert repr(name) in message
    for name in names[10:]:
        assert repr(name) not in message
    assert "first 10" in message


def test_replay_commit_uses_yesterdays_gate_date(source, tmp_path, monkeypatch):
    policy = load(Path(__file__).resolve().parents[2])
    assert policy is not None
    yesterday = datetime.date.today() - datetime.timedelta(days=1)
    monkeypatch.setenv(policy.env, yesterday.isoformat())
    for key, value in hermetic_git.git_env_vars(tmp_path).items():
        monkeypatch.setenv(key, value)
    (source / "tracked.txt").write_text("changed\n", encoding="utf-8")
    dest = tmp_path / "clone"
    hermetic_git.clone_including_worktree(source, dest, tmp_path)
    assert _git(dest, "show", "-s", "--format=%as%n%cs").decode().splitlines() == [
        yesterday.isoformat(),
        yesterday.isoformat(),
    ]


@pytest.mark.parametrize("raw", ["", "yesterday", "2001-01-01", "2999-01-01"])
def test_a_date_that_is_not_the_runs_refuses_before_cloning(
    source, tmp_path, monkeypatch, raw
):
    policy = load(Path(__file__).resolve().parents[2])
    assert policy is not None
    monkeypatch.setenv(policy.env, raw)
    dest = tmp_path / "clone"
    with pytest.raises(RunDateError):
        hermetic_git.clone_including_worktree(source, dest, tmp_path)
    assert not dest.exists()


@pytest.mark.parametrize(
    "change",
    ["modified", "deleted", "renamed", "mode", "binary", "intent-to-add", "touch"],
)
def test_replay_preserves_patch_and_stale_source_index(source, tmp_path, change):
    tracked = source / "tracked.txt"
    if change == "modified":
        tracked.write_text("changed\n", encoding="utf-8")
    elif change == "deleted":
        tracked.rename(tmp_path / "removed.txt")
    elif change == "renamed":
        tracked.rename(source / "renamed.txt")
        _git(source, "add", "-A")
    elif change == "mode":
        tracked.chmod(0o755)
    elif change == "binary":
        (source / "binary.bin").write_bytes(b"\x00changed\xfe")
    elif change == "intent-to-add":
        (source / "new.txt").write_text("new\n", encoding="utf-8")
        _git(source, "add", "-N", "new.txt")
    old_patch = _git(source, "diff", "HEAD", "--binary")
    # A content-identical file with stale stats makes diff HEAD refresh the index.
    stat_only = source / "stat-only.txt"
    aged = stat_only.stat().st_mtime_ns - 86_400_000_000_000
    os.utime(stat_only, ns=(aged, aged))
    index = source / ".git/index"
    before = (index.read_bytes(), index.stat().st_mtime_ns)
    patch = _git(source, "diff-index", "-p", "--binary", "--find-renames", "HEAD")
    assert (index.read_bytes(), index.stat().st_mtime_ns) == before, "diff-index"
    assert patch == old_patch
    assert bool(patch) == (change != "touch")
    dest = tmp_path / "clone"
    hermetic_git.clone_including_worktree(source, dest, tmp_path)
    assert (index.read_bytes(), index.stat().st_mtime_ns) == before
    assert _git(dest, "status", "--porcelain") == b""
    for name in (
        "tracked.txt",
        "renamed.txt",
        "stat-only.txt",
        "binary.bin",
        "new.txt",
    ):
        original = source / name
        copied = dest / name
        assert original.exists() == copied.exists()
        if original.exists():
            assert copied.read_bytes() == original.read_bytes()
            assert copied.stat().st_mode == original.stat().st_mode


@pytest.mark.parametrize("staging", ["tracked", "staged", "intent-to-add"])
def test_replay_keeps_edits_and_ignores_local_files(source, tmp_path, staging):
    (source / "local.ignored").write_text("local\n", encoding="utf-8")
    name = "tracked.txt" if staging == "tracked" else "new.txt"
    (source / name).write_text("changed\n", encoding="utf-8")
    if staging == "staged":
        _git(source, "add", name)
    elif staging == "intent-to-add":
        _git(source, "add", "-N", name)
    before = (source / ".git/index").read_bytes()
    dest = tmp_path / "clone"
    assert hermetic_git.clone_including_worktree(source, dest, tmp_path) == dest
    assert (dest / name).read_bytes() == b"changed\n"
    assert not (dest / "local.ignored").exists()
    assert _git(dest, "status", "--porcelain") == b""
    assert (source / ".git/index").read_bytes() == before
