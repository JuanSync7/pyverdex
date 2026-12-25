"""
title: Integration — durable runs via the file checkpointer
kind: tests
layer: backend
summary: FileCheckpointer survives a crash on disk; a resumed run continues from the cursor; a checkpointer names a saved run for a message, a FileCheckpointer by the file a user removes to start afresh. A key one run holds is refused to a second as runtimes.RunBusy, and is free again once the holder ends or is killed.
"""

import os
import signal
import subprocess
import sys
from pathlib import Path
from typing import Any, cast

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT))
sys.path.insert(0, str(_ROOT / "tests"))

from runtimes import (  # noqa: E402
    COMPLETED,
    END,
    PAUSED,
    READ_ONLY,
    WRITES,
    Checkpointer,
    Edge,
    FileCheckpointer,
    MemoryCheckpointer,
    Plan,
    RunBusy,
    Step,
    get_runtime,
    interrupt,
)
from scripts.child_env import build_child_env  # noqa: E402

import optional_deps  # noqa: E402
import process_state  # noqa: E402
from child_read import read_child  # noqa: E402

pytestmark = pytest.mark.integration

_REQUEST = {"root": ".", "plan": "d"}  # the request a resume must repeat


@pytest.mark.parametrize("engine", ["inprocess", "langgraph"])
@pytest.mark.parametrize("paused", [False, True])
def test_unsaved_write_marker_blocks_load_or_start_replay(
    tmp_path: Path, engine: str, *, paused: bool
) -> None:
    if engine == "langgraph":
        optional_deps.importorskip("langgraph", extra="langgraph")
    cp = cast(Checkpointer, FileCheckpointer(str(tmp_path / "ckpt")))
    calls: list[str] = []
    routes: list[str] = []

    def w1(state: dict[str, Any]) -> None:
        calls.append("w1")

    def w2(state: dict[str, Any]) -> dict[str, Any]:
        if paused:
            assert interrupt(state, "approve") == "yes"
        calls.append("w2")
        return {"result": {1, 2}}

    def route(state: dict[str, Any]) -> bool:
        routes.append("route")
        raise ValueError("route failed")

    plan = Plan(
        "unsaved-write",
        "w1",
        (Step("w1", WRITES, w1), Step("w2", WRITES, w2)),
        (Edge("w1", "w2"), Edge("w2", END, when=route)),
    )
    runtime = get_runtime(engine)
    if paused:
        assert (
            runtime.run(plan, execute=True, checkpointer=cp, identity=_REQUEST).status
            == PAUSED
        )

    def load_or_start() -> None:
        kwargs: dict[str, Any] = {"resume": "yes"} if cp.load("run") is not None else {}
        runtime.run(plan, execute=True, checkpointer=cp, identity=_REQUEST, **kwargs)

    with pytest.raises(ValueError, match="route failed") as raised:
        load_or_start()
    assert isinstance(raised.value.__cause__, TypeError)
    assert calls == ["w1", "w2"]
    snapshot = cp.load("run")
    with pytest.raises(
        RuntimeError, match="w2.*finished.*result could not be saved"
    ) as refused:
        load_or_start()
    assert "inspect what the step wrote" in str(refused.value)
    assert "clear" in str(refused.value) and "checkpoint" in str(refused.value)
    assert calls == ["w1", "w2"]
    assert routes == ["route"]
    assert cp.load("run") == snapshot
    assert snapshot is not None
    assert snapshot["cursor"] == "w2" and snapshot["state"] == {}
    assert snapshot["result_not_saved"] is True
    assert snapshot["trace"] == [["w1", WRITES, True, ""]]
    marker_bytes = Path(cp.where("run")).read_bytes()
    cp.save("run", snapshot)
    assert Path(cp.where("run")).read_bytes() == marker_bytes


@pytest.mark.parametrize("engine", ["inprocess", "langgraph"])
def test_unsaved_read_only_result_keeps_previous_file_snapshot(
    tmp_path: Path, engine: str
) -> None:
    if engine == "langgraph":
        optional_deps.importorskip("langgraph", extra="langgraph")
    cp = cast(Checkpointer, FileCheckpointer(str(tmp_path / "ckpt")))
    calls: list[str] = []

    def read(state: dict[str, Any]) -> dict[str, Any]:
        calls.append("read")
        return {"result": {1, 2}}

    def route(state: dict[str, Any]) -> bool:
        raise ValueError("route failed")

    plan = Plan(
        "read-only-retry",
        "write",
        (
            Step("write", WRITES, lambda state: calls.append("write")),
            Step("read", READ_ONLY, read),
        ),
        (Edge("write", "read"), Edge("read", END, when=route)),
    )
    runtime = get_runtime(engine)
    with pytest.raises(ValueError, match="route failed"):
        runtime.run(plan, execute=True, checkpointer=cp, identity=_REQUEST)
    before = Path(cp.where("run")).read_bytes()
    snapshot = cp.load("run")
    assert snapshot is not None and snapshot["cursor"] == "read"
    assert snapshot["state"] == {}
    with pytest.raises(ValueError, match="route failed"):
        runtime.run(plan, execute=True, checkpointer=cp, identity=_REQUEST, resume=None)
    assert Path(cp.where("run")).read_bytes() == before
    assert calls == ["write", "read", "read"]


@pytest.mark.parametrize("engine", ["inprocess", "langgraph"])
def test_file_resume_keeps_approval_then_saves_write_on_routing_failure(
    tmp_path: Path, engine: str
) -> None:
    if engine == "langgraph":
        optional_deps.importorskip("langgraph", extra="langgraph")
    cp = cast(Checkpointer, FileCheckpointer(str(tmp_path / "ckpt")))
    calls: list[str] = []
    routes: list[bool] = []

    def write(state: dict[str, Any]) -> dict[str, bool]:
        assert interrupt(state, "approve") == "yes"
        calls.append("write")
        return {"written": True}

    def route(state: dict[str, Any]) -> bool:
        routes.append(state["written"])
        if len(routes) == 1:
            raise ValueError("route failed")
        return True

    plan = Plan(
        "durable-approval",
        "write",
        (Step("write", WRITES, write), Step("later", READ_ONLY, lambda state: None)),
        (Edge("write", "later", when=route), Edge("later", END)),
    )
    runtime = get_runtime(engine)
    assert (
        runtime.run(plan, execute=True, checkpointer=cp, identity=_REQUEST).status
        == PAUSED
    )
    path = Path(cp.where("run"))
    paused_bytes = path.read_bytes()
    with pytest.raises(RuntimeError, match="write.*execute=True"):
        runtime.run(plan, checkpointer=cp, identity=_REQUEST, resume="yes")
    assert path.read_bytes() == paused_bytes
    assert calls == []
    assert routes == []

    with pytest.raises(ValueError, match="route failed"):
        runtime.run(
            plan, execute=True, checkpointer=cp, identity=_REQUEST, resume="yes"
        )
    assert calls == ["write"]
    restored = FileCheckpointer(str(tmp_path / "ckpt"))
    snapshot = restored.load("run")
    assert snapshot is not None and "paused_step" not in snapshot
    assert snapshot["state"] == {"written": True}
    result = get_runtime(engine).run(
        plan, checkpointer=restored, identity=_REQUEST, resume=None
    )
    assert result.status == COMPLETED
    assert result.state == {"written": True}
    assert [row.step for row in result.trace] == ["write", "later"]
    assert calls == ["write"] and routes == [True, True]
    assert restored.load("run") is None


def _plan(spy, fail_once):
    def s1(s):
        spy.append("s1")
        return {"a": 1}

    def s2(s):
        spy.append("s2")
        if fail_once and spy.count("s2") == 1:
            raise RuntimeError("crash before s2 commits")
        return {"b": 2}

    def s3(s):
        spy.append("s3")
        return {"c": 3}

    return Plan(
        "d",
        "s1",
        (Step("s1", WRITES, s1), Step("s2", WRITES, s2), Step("s3", WRITES, s3)),
        (Edge("s1", "s2"), Edge("s2", "s3"), Edge("s3", END)),
    )


def test_file_checkpointer_survives_a_crash_and_resumes(tmp_path):
    cp = FileCheckpointer(str(tmp_path / "ckpt"))
    spy = []
    # First attempt crashes inside s2; the snapshot from after s1 is on disk.
    with pytest.raises(RuntimeError):
        get_runtime("inprocess").run(
            _plan(spy, fail_once=True),
            {},
            execute=True,
            checkpointer=cp,
            run_key="job",
            identity=_REQUEST,
        )
    snap = cp.load("job")
    assert snap is not None and snap["cursor"] == "s2"
    assert snap["state"] == {"a": 1}  # JSON-persisted partial state

    # A brand-new checkpointer over the same dir = "another process" resuming.
    cp2 = FileCheckpointer(str(tmp_path / "ckpt"))
    spy2 = []
    res = get_runtime("inprocess").run(
        _plan(spy2, fail_once=False),
        {},
        execute=True,
        checkpointer=cp2,
        run_key="job",
        resume=None,
        identity=_REQUEST,
    )
    assert res.state == {"a": 1, "b": 2, "c": 3} and res.status == COMPLETED
    assert spy2 == ["s2", "s3"]  # s1 not re-run; resumed at the cursor
    assert cp2.load("job") is None  # cleared on completion


@pytest.mark.parametrize(
    "one, other",
    [
        ("a_b", "a b"),
        ("a_b", "a/b"),
        ("a_b", "a:b"),
        ("x", "x.json"),
        ("job", "Job"),
    ],
    ids=["space", "slash", "punctuation", "suffix", "case"],
)
def test_two_distinct_keys_never_share_a_snapshot_file(tmp_path, one, other):
    """The key was rewritten to a safe name, so "a b" and "a_b" were one file:
    saving one overwrote the other and clearing one removed both; "Job" and
    "job" are one file on a case-insensitive filesystem. The first key is a valid
    one and must save, so the test cannot pass when both saves raise; the
    second either is refused or names a file of its own."""
    cp = FileCheckpointer(str(tmp_path / "ckpt"))
    snap_one = {"cursor": "s1", "state": {"who": "one"}, "trace": []}
    snap_other = {"cursor": "s2", "state": {"who": "other"}, "trace": []}
    cp.save(one, snap_one)
    assert cp.load(one) == snap_one
    try:
        cp.save(other, snap_other)
    except ValueError:
        # refused: nothing written under the first key's name
        assert cp.load(one) == snap_one
        return
    assert cp.where(one).lower() != cp.where(other).lower()
    assert cp.load(one) == snap_one and cp.load(other) == snap_other
    cp.clear(one)
    assert cp.load(other) == snap_other


@pytest.mark.parametrize(
    "key", ["a b", "a/b", "../x", "", "a\x00b", "é", "Job", "A_b-C", "x" * 129]
)
def test_a_key_outside_the_safe_alphabet_is_refused_saying_what_to_pass(tmp_path, key):
    cp = FileCheckpointer(str(tmp_path / "ckpt"))
    for call in (
        lambda: cp.save(key, {"cursor": "s", "state": {}, "trace": []}),
        lambda: cp.load(key),
        lambda: cp.clear(key),
        lambda: cp.where(key),
    ):
        with pytest.raises(ValueError, match="a-z0-9") as raised:
            call()
        assert repr(key) in str(raised.value)
    # The old rewrite of this key must not have been written either.
    rewritten = "".join(c if (c.isalnum() or c in "-_.") else "_" for c in key)
    assert not (tmp_path / "ckpt" / (rewritten + ".json")).exists()


@pytest.mark.parametrize("key", ["job", "practice_refactor", "run-1.2", "x" * 128])
def test_a_key_in_the_safe_alphabet_names_its_own_file(tmp_path, key):
    cp = FileCheckpointer(str(tmp_path / "ckpt"))
    cp.save(key, {"cursor": "s", "state": {}, "trace": []})
    assert cp.where(key) == str(tmp_path / "ckpt" / (key + ".json"))
    assert cp.load(key) is not None


def test_a_file_snapshot_names_the_file_a_user_removes_to_start_afresh(tmp_path):
    cp = FileCheckpointer(str(tmp_path / "ckpt"))
    cp.save("job", {"cursor": "s2", "state": {}, "trace": []})
    path = cp.where("job")
    assert path == str(tmp_path / "ckpt" / "job.json") and Path(path).is_file()
    assert MemoryCheckpointer().where("job") == "the checkpoint 'job'"


def test_checkpoint_save_does_not_follow_a_fixed_temporary_symlink(tmp_path):
    cp = FileCheckpointer(str(tmp_path / "ckpt"))
    target = tmp_path / "keep.txt"
    target.write_text("keep these bytes", encoding="utf-8")
    scratch = Path(cp.where("job") + ".tmp")
    scratch.symlink_to(target)
    snapshot = {"cursor": "s2", "state": {}, "trace": []}

    cp.save("job", snapshot)

    assert target.read_text(encoding="utf-8") == "keep these bytes"
    assert scratch.is_symlink()
    assert cp.load("job") == snapshot


def test_a_key_held_by_one_run_is_refused_to_another_and_then_free(tmp_path):
    """Two checkpointers on one directory are two runs, in this process or in
    two: the lock belongs to the open file, not to the process."""
    first, second = (FileCheckpointer(str(tmp_path / "ckpt")) for _ in range(2))
    first.save("job", {"cursor": "s2"})
    with first.hold("job"):
        with pytest.raises(RunBusy) as raised, second.hold("job"):
            pytest.fail("the key was held twice")
        with second.hold("another"):
            pass
    what, on, next_step = raised.value.parts
    assert "another run" in what and on == first.where("job")
    assert "wait" in next_step
    with pytest.raises(ValueError, match="a step failed"), second.hold("job"):
        raise ValueError("a step failed")
    with first.hold("job"):
        assert first.load("job") == {"cursor": "s2"}


def test_a_killed_holder_blocks_nobody(tmp_path):
    """The kernel drops the lock with the process, so a crash needs no hand
    step, and a child the run left behind does not carry the lock on."""
    directory = str(tmp_path / "ckpt")
    code = (
        "import subprocess, sys, time\n"
        "sys.path[:0] = [%r, %r]\n"
        "from runtimes import FileCheckpointer\n"
        "with FileCheckpointer(%r).hold('job'):\n"
        "    child = subprocess.Popen([sys.executable, '-c',\n"
        "        'import time; time.sleep(60)'], env={})\n"
        "    print(child.pid, flush=True)\n"
        "    time.sleep(60)\n"
    ) % (str(_ROOT), str(_ROOT / "src"), directory)
    holder = subprocess.Popen(
        [sys.executable, "-B", "-c", code],
        stdout=subprocess.PIPE,
        text=True,
        env=build_child_env(),
    )
    child = None
    store = FileCheckpointer(directory)
    try:
        child = int(read_child(holder.stdout, 60, line=True))
        with pytest.raises(RunBusy), store.hold("job"):
            pytest.fail("a live run holds the key")
        holder.kill()
        holder.wait(timeout=30)
        assert process_state.alive(child), "the case needs a child that outlives it"
        with store.hold("job"):
            pass
    finally:
        holder.kill()
        holder.wait(timeout=30)
        holder.stdout.close()
        if child is not None:
            os.kill(child, signal.SIGKILL)


def test_a_store_that_no_other_process_can_open_holds_nothing():
    store = MemoryCheckpointer()
    with store.hold("job"), store.hold("job"):
        store.save("job", {"cursor": "s1"})
    assert store.load("job") == {"cursor": "s1"}


def test_a_lock_file_another_user_made_is_still_a_lock(tmp_path, monkeypatch):
    """On a shared tree the file one user left is read-only to the next, whose
    run it must neither stop nor let past a holder. Root ignores modes, so the
    refusal to open it for writing is made here."""
    real = os.open

    def readonly(path, flags, *args, **kwargs):
        if str(path).endswith(".lock") and flags & os.O_RDWR:
            raise PermissionError(13, "Permission denied", str(path))
        return real(path, flags, *args, **kwargs)

    mine, theirs = (FileCheckpointer(str(tmp_path)) for _ in range(2))
    with theirs.hold("job"):
        monkeypatch.setattr(os, "open", readonly)
        with pytest.raises(RunBusy), mine.hold("job"):
            pytest.fail("the key was held twice")
    with mine.hold("job"):
        pass
