"""
title: Unit — checkpoint refusal marker persistence
kind: tests
layer: backend
summary: Unserializable finished effects preserve prior or initial public context in refusal markers on both engines, including loop visits and fan-out; saving a marker twice preserves its bytes.
"""

from pathlib import Path
from typing import Any, Callable, cast

import pytest
from runtimes import (
    END,
    MODEL_CALL,
    READ_ONLY,
    WRITES,
    Checkpointer,
    Edge,
    FileCheckpointer,
    MemoryCheckpointer,
    Plan,
    ResumeRefused,
    Step,
    get_runtime,
    interrupt,
)

import optional_deps

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("engine", ["inprocess", "langgraph"])
@pytest.mark.parametrize("fan_out", [False, True])
def test_fresh_run_overwrites_corrupt_leftover_before_pause(
    tmp_path: Path, engine: str, *, fan_out: bool
) -> None:
    if engine == "langgraph":
        optional_deps.importorskip("langgraph", extra="langgraph")
    cp = cast(Checkpointer, FileCheckpointer(str(tmp_path)))
    Path(cp.where("run")).write_text("{", encoding="utf-8")
    calls: list[str] = []

    def ask(state: dict[str, Any]) -> None:
        assert interrupt(state, "approve") == "yes"

    plan = Plan(
        "corrupt-leftover",
        "effect",
        (
            Step(
                "effect",
                WRITES,
                lambda state: calls.append("effect"),
                fan_out=(lambda state: [1]) if fan_out else None,
            ),
            Step("ask", READ_ONLY, ask),
        ),
        (Edge("effect", "ask"), Edge("ask", END)),
    )
    runtime = get_runtime(engine)
    assert (
        runtime.run(plan, execute=True, checkpointer=cp, identity={}).status == "paused"
    )
    snapshot = cp.load("run")
    assert snapshot is not None and snapshot["paused_step"] == "ask"
    assert (
        runtime.run(
            plan, execute=True, checkpointer=cp, identity={}, resume="yes"
        ).status
        == "completed"
    )
    assert calls == ["effect"]


@pytest.mark.parametrize("engine", ["inprocess", "langgraph"])
@pytest.mark.parametrize("routing", [False, True])
@pytest.mark.parametrize("marker_fails", [False, True])
def test_context_load_failure_keeps_original_error_and_attempts_marker(
    engine: str, *, routing: bool, marker_fails: bool
) -> None:
    if engine == "langgraph":
        optional_deps.importorskip("langgraph", extra="langgraph")
    store = cast(Callable[[], Checkpointer], MemoryCheckpointer)()
    save_error = OSError("save failed")
    load_error = OSError("context load failed")
    marker_error = OSError("marker failed")
    implicit = LookupError("implicit save context")
    route_error = ValueError("route failed")
    attempts: list[str] = []

    class FailingStore(Checkpointer):
        broken = False

        def save(self, key: str, snapshot: dict[str, Any]) -> None:
            if self.broken:
                if snapshot.get("result_not_saved"):
                    attempts.append("marker")
                    if marker_fails:
                        raise marker_error
                else:
                    attempts.append("result")
                    try:
                        raise implicit
                    except LookupError:
                        raise save_error  # noqa: B904 -- exercise a backend's implicit exception context
            store.save(key, snapshot)

        def load(self, key: str) -> dict[str, Any] | None:
            if self.broken:
                attempts.append("load")
                raise load_error
            return store.load(key)

        def clear(self, key: str) -> None:
            store.clear(key)

    cp = FailingStore()

    def body(state: dict[str, Any]) -> None:
        cp.broken = True

    def route(state: dict[str, Any]) -> bool:
        if routing:
            raise route_error
        return True

    plan = Plan(
        "fallback-load",
        "seed",
        (
            Step("seed", READ_ONLY, lambda state: None),
            Step("effect", WRITES, body),
            Step("tail", READ_ONLY, lambda state: None),
        ),
        (Edge("seed", "effect"), Edge("effect", "tail", when=route), Edge("tail", END)),
    )
    with pytest.raises(ValueError if routing else OSError) as raised:
        get_runtime(engine).run(
            plan, {"execute": True}, execute=True, checkpointer=cp, identity={}
        )
    assert raised.value is (route_error if routing else save_error)
    assert attempts == ["result", "load", "marker"]
    chain: list[BaseException] = []
    error: BaseException | None = raised.value
    while error is not None:
        assert error not in chain
        chain.append(error)
        error = error.__cause__
    assert save_error in chain and load_error in chain
    if marker_fails:
        assert marker_error in chain
    assert save_error.__context__ is implicit
    snapshot = store.load("run")
    assert snapshot is not None
    if not marker_fails:
        assert snapshot["result_not_saved"] is True
        assert snapshot["state"] == {"execute": True}


@pytest.mark.parametrize("engine", ["inprocess", "langgraph"])
@pytest.mark.parametrize("effect", [WRITES, MODEL_CALL])
@pytest.mark.parametrize("fan_out", [False, True])
@pytest.mark.parametrize("previous", ["initial", "boundary", "pause", "loop"])
@pytest.mark.parametrize("routing", [False, True])
def test_unsaveable_result_keeps_previous_context_and_refuses_replay(
    tmp_path: Path,
    engine: str,
    effect: str,
    previous: str,
    *,
    fan_out: bool,
    routing: bool,
) -> None:
    if engine == "langgraph":
        optional_deps.importorskip("langgraph", extra="langgraph")
    store = cast(Checkpointer, FileCheckpointer(str(tmp_path / "ckpt")))
    calls: list[int] = []
    broken = True
    route_error = ValueError("route failed")
    original_cause = LookupError("predicate failed")
    route_error.__cause__ = original_cause

    def body(state: dict[str, Any]) -> dict[str, Any]:
        if previous == "pause":
            assert interrupt(state, "approve") == "yes"
        visit = len(calls) + 1
        calls.append(visit)
        state["execute"] = False
        state["nested"].append(visit)
        return (
            {"result": {1, 2}} if broken and (previous != "loop" or visit == 3) else {}
        )

    def route(state: dict[str, Any]) -> bool:
        if routing and broken and (previous != "loop" or len(calls) == 3):
            raise route_error
        return previous == "loop" and len(calls) < 3

    plan = Plan(
        "unsaveable-boundary",
        "seed" if previous == "boundary" else "effect",
        (
            Step("seed", READ_ONLY, lambda state: {"seed": True}),
            Step(
                "effect", effect, body, fan_out=(lambda state: [1]) if fan_out else None
            ),
            Step("tail", READ_ONLY, lambda state: None),
        ),
        (
            Edge("seed", "effect"),
            Edge("effect", "effect", when=route),
            Edge("effect", "tail"),
            Edge("tail", END),
        ),
    )
    runtime = get_runtime(engine)
    initial = {"execute": True, "nested": []}
    kwargs: dict[str, Any] = {}
    if previous == "pause":
        runtime.run(plan, initial, execute=True, checkpointer=store, identity={})
        kwargs["resume"] = "yes"
    with pytest.raises(ValueError if routing else TypeError) as raised:
        runtime.run(
            plan, initial, execute=True, checkpointer=store, identity={}, **kwargs
        )
    if routing:
        assert raised.value is route_error
        assert raised.value.__cause__ is original_cause
    snapshot = store.load("run")
    assert snapshot is not None and snapshot["result_not_saved"] is True
    assert snapshot["cursor"] == "effect"
    expected_initial = {"execute": True, "nested": []}
    if previous == "boundary":
        expected_state = dict(expected_initial, seed=True)
        expected_trace = [["seed", READ_ONLY, True, ""]]
    elif previous == "loop":
        expected_state = (
            dict(expected_initial, effect=[{}])
            if fan_out
            else dict(expected_initial, execute=False, nested=[1, 2])
        )
        expected_trace = [["effect", effect, True, ""]] * 2
    else:
        expected_state, expected_trace = expected_initial, []
    assert snapshot["state"] == expected_state
    assert snapshot["trace"] == expected_trace
    path = Path(store.where("run"))
    marker_bytes = path.read_bytes()
    count = len(calls)
    for _ in range(2):
        with pytest.raises(ResumeRefused) as refused:
            runtime.run(
                plan, execute=True, checkpointer=store, identity={}, resume=None
            )
        assert all(
            word in str(refused.value)
            for word in (
                "effect",
                "unsaveable-boundary",
                str(path),
                "wrote or spent",
                "first step",
                "earlier steps",
            )
        )
        assert len(calls) == count
        assert path.read_bytes() == marker_bytes
        store.save("run", snapshot)
        assert path.read_bytes() == marker_bytes
    store.clear("run")
    broken = False
    if previous == "pause":
        runtime.run(plan, initial, execute=True, checkpointer=store, identity={})
    result = runtime.run(
        plan, initial, execute=True, checkpointer=store, identity={}, **kwargs
    )
    assert result.status == "completed"


@pytest.mark.parametrize("engine", ["inprocess", "langgraph"])
def test_unsaveable_initial_context_falls_back_to_empty_marker(
    tmp_path: Path,
    engine: str,
) -> None:
    if engine == "langgraph":
        optional_deps.importorskip("langgraph", extra="langgraph")
    cp = FileCheckpointer(str(tmp_path))
    plan = Plan(
        "bad-initial",
        "effect",
        (
            Step("effect", WRITES, lambda state: None),
            Step("tail", READ_ONLY, lambda state: None),
        ),
        (Edge("effect", "tail"), Edge("tail", END)),
    )
    with pytest.raises(TypeError):
        get_runtime(engine).run(
            plan, {"bad": {1}}, execute=True, checkpointer=cp, identity={}
        )
    snapshot = cp.load("run")
    assert snapshot is not None and snapshot["result_not_saved"] is True
    assert snapshot["state"] == {} and snapshot["trace"] == []
