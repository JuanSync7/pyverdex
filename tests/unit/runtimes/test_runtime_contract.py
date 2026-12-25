"""
title: Unit — shared runtime checkpoint and fan-out contract
kind: tests
layer: backend
summary: Each engine follows one state-write matrix for plain steps, gated steps, map bodies, selection, reduction and predicates, and shares checkpoint-key, fan-out visit and approval semantics; only optional-engine cases skip when its dependency is absent.
"""

import json
from collections.abc import Iterator
from copy import deepcopy
from dataclasses import dataclass
from pathlib import Path
from threading import Lock
from typing import Any, Callable, cast
from xml.etree.ElementTree import Element, SubElement

import pytest
from runtimes import (
    COMPLETED,
    END,
    MODEL_CALL,
    PAUSED,
    READ_ONLY,
    WRITES,
    Checkpointer,
    Edge,
    FileCheckpointer,
    MemoryCheckpointer,
    Pause,
    Plan,
    ResumeRefused,
    Runtime,
    Step,
    get_runtime,
    interrupt,
)

import optional_deps

pytestmark = pytest.mark.unit


@pytest.fixture(params=["inprocess", "langgraph"])
def engine(request: pytest.FixtureRequest) -> Runtime:
    if request.param == "langgraph":
        optional_deps.importorskip("langgraph", extra="langgraph")
    return get_runtime(str(request.param))


class _RejectingCheckpointer(Checkpointer):
    def __init__(self) -> None:
        self.store = cast(Callable[[], Checkpointer], MemoryCheckpointer)()
        self.reject: Callable[[dict[str, Any]], bool] = lambda snapshot: False
        self.error = OSError("checkpoint unavailable")
        self.saved: list[dict[str, Any]] = []
        self.loads: list[str] = []

    def save(self, key: str, snapshot: dict[str, Any]) -> None:
        if self.reject(snapshot):
            raise self.error
        self.store.save(key, snapshot)
        self.saved.append(deepcopy(snapshot))

    def load(self, key: str) -> dict[str, Any] | None:
        self.loads.append(key)
        return self.store.load(key)

    def clear(self, key: str) -> None:
        self.store.clear(key)


@pytest.mark.parametrize("failure", ["ordinary", "routing", "corrupt"])
@pytest.mark.parametrize("effect", [WRITES, MODEL_CALL])
@pytest.mark.parametrize("fan_out", [False, True])
@pytest.mark.parametrize("paused", [False, True])
def test_result_save_precedes_any_context_load(
    engine: Runtime, failure: str, effect: str, *, fan_out: bool, paused: bool
) -> None:
    class FailingLoad(_RejectingCheckpointer):
        broken = False

        def load(self, key: str) -> dict[str, Any] | None:
            if self.broken:
                self.broken = False
                if failure == "corrupt":
                    raise json.JSONDecodeError("corrupt leftover", "", 0)
                raise OSError("context load failed")
            return super().load(key)

    cp = FailingLoad()
    calls: list[str] = []
    route_error = ValueError("route failed")
    tail_error = LookupError("tail failed")
    broken = True

    def body(state: dict[str, Any]) -> dict[str, bool]:
        if paused:
            assert interrupt(state, "approve") == "yes"
        calls.append("effect")
        cp.broken = True
        return {"finished": True}

    def route(state: dict[str, Any]) -> bool:
        if broken and failure == "routing":
            raise route_error
        return True

    def tail(state: dict[str, Any]) -> None:
        if broken and failure != "corrupt":
            raise tail_error

    plan = Plan(
        "load-after-effect",
        "effect" if failure == "corrupt" else "seed",
        (
            Step("seed", READ_ONLY, lambda state: None),
            Step(
                "effect", effect, body, fan_out=(lambda state: [1]) if fan_out else None
            ),
            Step("tail", READ_ONLY, tail),
        ),
        (Edge("seed", "effect"), Edge("effect", "tail", when=route), Edge("tail", END)),
    )
    kwargs: dict[str, Any] = {}
    if paused:
        assert (
            engine.run(plan, execute=True, checkpointer=cp, identity={}).status
            == PAUSED
        )
        kwargs["resume"] = "yes"
    if failure == "corrupt":
        cp.broken = not paused
        assert (
            engine.run(
                plan, execute=True, checkpointer=cp, identity={}, **kwargs
            ).status
            == COMPLETED
        )
    else:
        expected = route_error if failure == "routing" else tail_error
        with pytest.raises(type(expected)) as raised:
            engine.run(plan, execute=True, checkpointer=cp, identity={}, **kwargs)
        assert raised.value is expected
        cp.broken = False
        snapshot = cp.load("run")
        assert snapshot is not None
        assert snapshot.get("step_done") is (True if failure == "routing" else None)
        broken = False
        assert (
            engine.run(
                plan, execute=True, checkpointer=cp, identity={}, resume=None
            ).status
            == COMPLETED
        )
    assert calls == ["effect"]


@pytest.mark.parametrize("fan_out", [False, True])
@pytest.mark.parametrize("old_trace", [False, True])
@pytest.mark.parametrize("effect", [WRITES, MODEL_CALL])
def test_fresh_marker_uses_this_runs_context(
    engine: Runtime, effect: str, *, fan_out: bool, old_trace: bool
) -> None:
    cp = _RejectingCheckpointer()
    cp.store.save(
        "run",
        {
            "cursor": "effect",
            "state": {"execute": False},
            "trace": [["old", READ_ONLY, True, ""]] if old_trace else [],
        },
    )
    cp.reject = lambda snapshot: snapshot["cursor"] == "tail"
    plan = Plan(
        "fresh-context",
        "effect",
        (
            Step(
                "effect",
                effect,
                lambda state: {"done": True},
                fan_out=(lambda state: [1]) if fan_out else None,
            ),
            Step("tail", READ_ONLY, lambda state: None),
        ),
        (Edge("effect", "tail"), Edge("tail", END)),
    )
    with pytest.raises(OSError):
        engine.run(plan, {"execute": True}, execute=True, checkpointer=cp, identity={})
    snapshot = cp.load("run")
    assert snapshot is not None and snapshot["result_not_saved"] is True
    assert snapshot["state"] == {"execute": True}
    assert snapshot["trace"] == []


def test_boundary_save_error_keeps_implicit_context_visible(engine: Runtime) -> None:
    implicit = LookupError("encoder context")
    original = OSError("save failed")

    class FailingSave(_RejectingCheckpointer):
        def save(self, key: str, snapshot: dict[str, Any]) -> None:
            try:
                raise implicit
            except LookupError:
                raise original  # noqa: B904 -- the regression requires implicit rather than explicit context

    plan = Plan(
        "implicit-save-context",
        "read",
        (
            Step("read", READ_ONLY, lambda state: None),
            Step("tail", READ_ONLY, lambda state: None),
        ),
        (Edge("read", "tail"), Edge("tail", END)),
    )
    with pytest.raises(OSError) as raised:
        engine.run(plan, checkpointer=FailingSave(), identity={})
    assert raised.value is original
    assert original.__context__ is implicit
    assert original.__cause__ is None
    assert not original.__suppress_context__


@pytest.mark.parametrize("failure", ["clear", "event"])
def test_clear_or_event_error_can_repeat_a_finished_step(
    engine: Runtime, failure: str
) -> None:
    broken = True
    error = OSError("completion failed")
    calls: list[str] = []

    class FailingClear(_RejectingCheckpointer):
        def clear(self, key: str) -> None:
            nonlocal broken
            if broken and failure == "clear":
                broken = False
                raise error
            super().clear(key)

    def event(row: dict[str, Any]) -> None:
        nonlocal broken
        if broken and failure == "event" and row["step"] == "effect":
            broken = False
            raise error

    cp = FailingClear()
    plan = Plan(
        "durability-residuals",
        "seed",
        (
            Step("seed", READ_ONLY, lambda state: None),
            Step("effect", WRITES, lambda state: calls.append("effect")),
        ),
        (Edge("seed", "effect"), Edge("effect", END)),
    )
    with pytest.raises(OSError) as raised:
        engine.run(plan, execute=True, checkpointer=cp, identity={}, on_event=event)
    assert raised.value is error
    assert calls == ["effect"]
    snapshot = cp.load("run")
    assert snapshot is not None and snapshot["cursor"] == "effect"
    assert (
        engine.run(
            plan,
            execute=True,
            checkpointer=cp,
            identity={},
            resume=None,
            on_event=event,
        ).status
        == COMPLETED
    )
    assert calls == ["effect", "effect"]


@pytest.mark.parametrize("effect", [WRITES, MODEL_CALL])
@pytest.mark.parametrize("fan_out", [False, True])
@pytest.mark.parametrize("paused", [False, True])
def test_boundary_save_failure_never_replays_finished_effect(
    engine: Runtime, effect: str, *, fan_out: bool, paused: bool
) -> None:
    cp = _RejectingCheckpointer()
    calls: list[int] = []
    tail_calls: list[str] = []
    broken = True

    def body(state: dict[str, Any]) -> dict[str, Any]:
        if paused and state.get("index", 0) == 0:
            assert interrupt(state, "approve") == "yes"
        calls.append(state.get("index", 0))
        if broken:
            cp.reject = lambda snapshot: snapshot["cursor"] == "tail"
        return {"finished": True}

    plan = Plan(
        "boundary-save",
        "seed",
        (
            Step("seed", READ_ONLY, lambda state: {"seed": True}),
            Step(
                "effect",
                effect,
                body,
                fan_out=(lambda state: [1] if paused else [1, 2]) if fan_out else None,
            ),
            Step("tail", READ_ONLY, lambda state: tail_calls.append("tail")),
        ),
        (Edge("seed", "effect"), Edge("effect", "tail"), Edge("tail", END)),
    )
    if paused:
        assert (
            engine.run(plan, execute=True, checkpointer=cp, identity={}).status
            == PAUSED
        )
    with pytest.raises(OSError) as raised:
        resume_args: dict[str, Any] = {"resume": "yes"} if paused else {}
        engine.run(
            plan,
            execute=True,
            checkpointer=cp,
            identity={},
            **resume_args,
        )
    assert raised.value is cp.error
    expected = [0, 1] if fan_out and not paused else [0]
    assert sorted(calls) == expected
    snapshot = cp.load("run")
    cp.reject = lambda snapshot: False
    for execute in (True, False):
        with pytest.raises(ResumeRefused) as refused:
            engine.run(
                plan, execute=execute, checkpointer=cp, identity={}, resume="yes"
            )
        message = str(refused.value)
        assert all(
            word in message
            for word in (
                "effect",
                "boundary-save",
                "inspect",
                "clear",
                "checkpoint",
                "spent",
                "first step",
                "earlier steps",
            )
        )
        assert cp.load("run") == snapshot
        assert sorted(calls) == expected
        assert tail_calls == []
    # Clearing is an explicit operator decision to repeat from entry.
    cp.clear("run")
    broken = False
    if paused:
        assert (
            engine.run(plan, execute=True, checkpointer=cp, identity={}).status
            == PAUSED
        )
    result = engine.run(
        plan,
        execute=True,
        checkpointer=cp,
        identity={},
        **resume_args,
    )
    assert result.status == COMPLETED
    assert tail_calls == ["tail"]
    assert cp.load("run") is None
    assert sorted(calls) == sorted(expected * 2)


@pytest.mark.parametrize("effect", [WRITES, MODEL_CALL])
@pytest.mark.parametrize("fan_out", [False, True])
@pytest.mark.parametrize(
    "failure", ["pause", "body", "interrupt", "boundary-and-marker"]
)
def test_failed_incomplete_step_or_unavailable_marker_retries_previous_snapshot(
    engine: Runtime, effect: str, failure: str, *, fan_out: bool
) -> None:
    cp = _RejectingCheckpointer()
    calls: list[str] = []
    broken = True
    body_error = ValueError("body failed")
    original_cause = LookupError("underlying save failure")
    cp.error.__cause__ = original_cause

    def body(state: dict[str, Any]) -> dict[str, bool]:
        calls.append("body")
        if broken:
            cp.reject = lambda snapshot: True
            if failure == "interrupt":
                raise KeyboardInterrupt("mid-step crash")
            if failure == "body":
                raise body_error
            if failure == "pause":
                interrupt(state, "approve")
        return {"done": True}

    plan = Plan(
        "retry-old-snapshot",
        "seed",
        (
            Step("seed", READ_ONLY, lambda state: {"kept": True}),
            Step(
                "effect", effect, body, fan_out=(lambda state: [1]) if fan_out else None
            ),
            Step("tail", READ_ONLY, lambda state: None),
        ),
        (Edge("seed", "effect"), Edge("effect", "tail"), Edge("tail", END)),
    )
    expected_error = {"body": ValueError, "interrupt": KeyboardInterrupt}.get(
        failure, OSError
    )
    with pytest.raises(expected_error) as raised:
        engine.run(plan, execute=True, checkpointer=cp, identity={})
    if failure != "interrupt":
        assert raised.value is (body_error if failure == "body" else cp.error)
    if failure not in ("body", "interrupt"):
        assert cp.error.__cause__ is original_cause
    snapshot = cp.load("run")
    assert snapshot is not None
    assert snapshot["cursor"] == "effect" and snapshot["state"] == {"kept": True}
    assert snapshot["trace"] == [["seed", READ_ONLY, True, ""]]
    broken = False
    cp.reject = lambda snapshot: False
    assert (
        engine.run(plan, execute=True, checkpointer=cp, identity={}, resume=None).status
        == COMPLETED
    )
    assert calls == ["body", "body"]


@pytest.mark.parametrize("effect", [READ_ONLY, WRITES, MODEL_CALL])
@pytest.mark.parametrize("execute", [False, True])
@pytest.mark.parametrize("fan_out", [False, True])
def test_successful_visits_save_only_the_boundary(
    engine: Runtime, effect: str, *, execute: bool, fan_out: bool
) -> None:
    cp = _RejectingCheckpointer()

    def body(state: dict[str, Any]) -> dict[str, bool]:
        assert cp.saved == []
        return {"ok": True}

    plan = Plan(
        "boundary-cost",
        "effect",
        (
            Step(
                "effect",
                effect,
                body,
                fan_out=(lambda state: [1, 2]) if fan_out else None,
            ),
            Step("later", READ_ONLY, lambda state: None),
        ),
        (Edge("effect", "later"), Edge("later", END)),
    )
    assert (
        engine.run(plan, execute=execute, checkpointer=cp, identity={}).status
        == COMPLETED
    )
    assert len(cp.saved) == 1
    assert cp.loads == []
    assert cp.saved[0]["cursor"] == "later"


def _cap_project(tmp_path: Path, value: Any) -> str:
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "project.json").write_text(
        json.dumps({"runtimes": {"max_steps": value}}), encoding="utf-8"
    )
    return str(tmp_path)


@pytest.mark.parametrize("source", ["config", "argument"])
@pytest.mark.parametrize("over", [False, True], ids=["at-cap", "over-cap"])
@pytest.mark.parametrize("count", [1, 32])
@pytest.mark.parametrize(
    "effect,execute", [(READ_ONLY, True), (WRITES, True), (WRITES, False)]
)
def test_step_cap_bounds_visits_before_effects(
    engine: Runtime,
    tmp_path: Path,
    source: str,
    *,
    over: bool,
    count: int,
    effect: str,
    execute: bool,
) -> None:
    cap = count
    target = count + int(over)
    calls: list[int] = []
    events: list[dict[str, Any]] = []

    def body(state: dict[str, Any]) -> dict[str, Any]:
        calls.append(len(calls) + 1)
        return {"n": len(calls)}

    def again(state: dict[str, Any]) -> bool:
        return len(events) < target

    plan = Plan(
        "bounded-loop",
        "visit",
        (Step("visit", effect, body),),
        (Edge("visit", "visit", when=again), Edge("visit", END)),
    )
    kwargs: dict[str, Any] = {
        "root": _cap_project(tmp_path, cap if source == "config" else 0)
    }
    if source == "argument":
        kwargs["max_steps"] = cap
    runtime = get_runtime(engine.name, **kwargs)
    cp = cast(Callable[[], Checkpointer], MemoryCheckpointer)()
    if over:
        with pytest.raises(RuntimeError) as raised:
            runtime.run(
                plan,
                execute=execute,
                checkpointer=cp,
                identity={},
                on_event=events.append,
            )
        assert str(raised.value) == (
            "plan 'bounded-loop' exceeded %d steps (cyclic plan with no exit?); "
            "raise config/project.json `runtimes.max_steps` if the plan "
            "is meant to run longer" % cap
        )
        snap = cp.load("run")
        assert snap is not None and len(snap["trace"]) == cap
    else:
        assert (
            runtime.run(
                plan,
                execute=execute,
                checkpointer=cp,
                identity={},
                on_event=events.append,
            ).status
            == COMPLETED
        )
        assert cp.load("run") is None
    assert len(events) == cap
    assert len(calls) == (cap if effect == READ_ONLY or execute else 0)


def test_default_step_cap_exceeds_library_default(engine: Runtime) -> None:
    plan = Plan(
        "long-loop",
        "visit",
        (Step("visit", READ_ONLY, lambda s: {"n": s.get("n", 0) + 1}),),
        (Edge("visit", "visit", when=lambda s: s["n"] < 32), Edge("visit", END)),
    )
    assert engine.run(plan).state == {"n": 32}


@pytest.mark.parametrize("items", [0, 40])
@pytest.mark.parametrize("visits", [1, 12])
@pytest.mark.parametrize("over", [False, True])
@pytest.mark.parametrize(
    "effect,execute", [(READ_ONLY, True), (WRITES, True), (WRITES, False)]
)
def test_step_cap_counts_fan_out_as_one_visit(
    engine: Runtime, items: int, visits: int, effect: str, *, execute: bool, over: bool
) -> None:
    events: list[dict[str, Any]] = []
    selections: list[int] = []
    bodies: list[int] = []

    def select(state: dict[str, Any]) -> range:
        selections.append(1)
        return range(items)

    def body(state: dict[str, Any]) -> dict[str, Any]:
        bodies.append(state["item"])
        return {"item": state["item"]}

    plan = Plan(
        "mapped-loop",
        "map",
        (
            Step(
                "map",
                effect,
                body,
                fan_out=select,
            ),
        ),
        (
            Edge("map", "map", when=lambda s: len(events) < visits + int(over)),
            Edge("map", END),
        ),
    )
    runtime = get_runtime(engine.name, max_steps=visits)
    if over:
        with pytest.raises(
            RuntimeError,
            match="mapped-loop.*exceeded %d steps.*runtimes.max_steps" % visits,
        ):
            runtime.run(plan, execute=execute, on_event=events.append)
        assert len(events) == visits
        assert len(selections) == (visits if execute else 0)
        assert len(bodies) == (visits * items if execute else 0)
        return
    result = runtime.run(plan, execute=execute, on_event=events.append)
    assert result.status == COMPLETED and len(result.trace) == visits
    assert result.state == (
        {"map": [{"item": n} for n in range(items)]} if execute else {}
    )


@pytest.mark.parametrize("cap", [1, 2])
def test_step_cap_restarts_on_resume(engine: Runtime, cap: int) -> None:
    plan = Plan(
        "paused-loop",
        "visit",
        (
            Step(
                "visit",
                READ_ONLY,
                lambda s: (
                    {"n": s.get("n", 0) + 1}
                    if s.get("n", 0) == 0
                    else {"answer": interrupt(s, "approve")}
                ),
            ),
        ),
        (Edge("visit", "visit", when=lambda s: "answer" not in s), Edge("visit", END)),
    )
    cp = cast(Callable[[], Checkpointer], MemoryCheckpointer)()
    runtime = get_runtime(engine.name, max_steps=cap)
    if cap == 1:
        with pytest.raises(RuntimeError, match="exceeded 1 steps"):
            runtime.run(plan, checkpointer=cp, identity={})
        assert (
            runtime.run(plan, checkpointer=cp, identity={}, resume="yes").status
            == PAUSED
        )
    else:
        assert runtime.run(plan, checkpointer=cp, identity={}).status == PAUSED
    result = runtime.run(plan, checkpointer=cp, identity={}, resume="yes")
    assert result.status == COMPLETED and result.state == {"n": 1, "answer": "yes"}
    assert len(result.trace) == 2


@pytest.mark.parametrize("bad", [0, -1, "10", 2.5, True, False, [], {}])
def test_step_cap_refuses_invalid_values(
    engine: Runtime, tmp_path: Path, bad: Any
) -> None:
    from scripts import config_loader

    with pytest.raises(config_loader.WrongValue, match="runtimes.max_steps"):
        get_runtime(engine.name, root=_cap_project(tmp_path, bad))
    with pytest.raises(ValueError) as raised:
        get_runtime(engine.name, max_steps=bad)
    assert str(raised.value) == "max_steps must be an integer >= 1, not %r" % bad


@pytest.mark.parametrize("surface", ["plain", "items", "body"])
@pytest.mark.parametrize("effect", [READ_ONLY, MODEL_CALL, WRITES])
def test_paused_gated_step_requires_execute_on_resume(
    engine: Runtime, surface: str, effect: str
) -> None:
    cp = cast(Callable[[], Checkpointer], MemoryCheckpointer)()
    calls: list[str] = []
    events: list[dict[str, Any]] = []

    def body(state: dict[str, Any]) -> dict[str, Any]:
        if surface != "items":
            assert interrupt(state, "approve") == "yes"
        calls.append("body")
        return {"done": True}

    def items(state: dict[str, Any]) -> list[int]:
        if surface == "items":
            assert interrupt(state, "approve") == "yes"
        return [1]

    plan = Plan(
        "resume-execute",
        "approve",
        (Step("approve", effect, body, fan_out=items if surface != "plain" else None),),
        (Edge("approve", END),),
    )
    assert engine.run(plan, execute=True, checkpointer=cp, identity={}).status == PAUSED
    before = deepcopy(cp.load("run"))
    if effect != READ_ONLY:
        with pytest.raises(RuntimeError, match="approve.*execute=True"):
            engine.run(
                plan, checkpointer=cp, identity={}, resume="yes", on_event=events.append
            )
        assert cp.load("run") == before
        assert calls == []
        assert events == []
    result = engine.run(
        plan, execute=effect != READ_ONLY, checkpointer=cp, identity={}, resume="yes"
    )
    assert result.status == COMPLETED
    assert calls == ["body"]
    assert cp.load("run") is None


@pytest.mark.parametrize("fan_out", [False, True])
@pytest.mark.parametrize("checkpoint", [False, True])
@pytest.mark.parametrize("execute", [False, True])
def test_predicate_call_count_matches_step_visits(
    engine: Runtime, *, fan_out: bool, checkpoint: bool, execute: bool
) -> None:
    calls: list[int] = []
    cp = cast(Callable[[], Checkpointer], MemoryCheckpointer)() if checkpoint else None

    def again(state: dict[str, Any]) -> bool:
        calls.append(state["visit"])
        return bool(state["visit"] < 3)

    plan = Plan(
        "predicate-visits",
        "advance",
        (
            Step("advance", READ_ONLY, lambda state: {"visit": state["visit"] + 1}),
            Step(
                "probe",
                WRITES,
                lambda state: None,
                fan_out=(lambda state: [1]) if fan_out else None,
            ),
        ),
        (
            Edge("advance", "probe"),
            Edge("probe", "advance", when=again),
            Edge("probe", END),
        ),
    )
    result = engine.run(
        plan, {"visit": 0}, execute=execute, checkpointer=cp, identity={}
    )
    assert result.status == COMPLETED
    assert calls == [1, 2, 3]


@pytest.mark.parametrize("fan_out", [False, True])
@pytest.mark.parametrize("destination", ["later", END])
def test_predicate_error_after_resumed_write_does_not_repeat_write(
    engine: Runtime, destination: str, *, fan_out: bool
) -> None:
    cp = cast(Callable[[], Checkpointer], MemoryCheckpointer)()
    calls: list[str] = []
    routing_calls = 0

    def write(state: dict[str, Any]) -> dict[str, Any]:
        assert interrupt(state, "approve") == "yes"
        calls.append("write")
        return {"written": True}

    def route(state: dict[str, Any]) -> bool:
        nonlocal routing_calls
        routing_calls += 1
        if routing_calls <= 2:
            raise ValueError("route failed")
        return True

    plan = Plan(
        "route-recovery",
        "write",
        (
            Step(
                "write", WRITES, write, fan_out=(lambda state: [1]) if fan_out else None
            ),
            Step("later", READ_ONLY, lambda state: calls.append("later")),
        ),
        (Edge("write", destination, when=route), Edge("later", END)),
    )
    assert engine.run(plan, execute=True, checkpointer=cp, identity={}).status == PAUSED
    for _ in range(2):
        with pytest.raises(ValueError, match="route failed"):
            engine.run(plan, execute=True, checkpointer=cp, identity={}, resume="yes")
        assert calls == ["write"]
        snapshot = cp.load("run")
        assert snapshot is not None and "paused_step" not in snapshot
        assert snapshot["trace"] == [["write", WRITES, True, ""]]
    result = engine.run(plan, checkpointer=cp, identity={}, resume="unused")
    assert result.status == COMPLETED
    assert result.state == (
        {"write": [{"written": True}]} if fan_out else {"written": True}
    )
    assert calls == (["write", "later"] if destination == "later" else ["write"])
    assert routing_calls == 3
    assert cp.load("run") is None


@pytest.mark.parametrize("store", ["memory", "file"])
@pytest.mark.parametrize("resume", [False, True])
@pytest.mark.parametrize("fan_out", [False, True])
def test_final_write_result_need_not_be_checkpointable(
    engine: Runtime, tmp_path: Path, store: str, *, resume: bool, fan_out: bool
) -> None:
    cp = (
        cast(Callable[[], Checkpointer], MemoryCheckpointer)()
        if store == "memory"
        else FileCheckpointer(str(tmp_path))
    )
    value = Lock() if store == "memory" else {1, 2}
    calls: list[str] = []

    def write(state: dict[str, Any]) -> dict[str, Any]:
        if resume:
            assert interrupt(state, "approve") == "yes"
        calls.append("write")
        return {"result": value}

    plan = Plan(
        "final-result",
        "write",
        (
            Step(
                "write", WRITES, write, fan_out=(lambda state: [1]) if fan_out else None
            ),
        ),
        (Edge("write", END),),
    )
    if resume:
        assert (
            engine.run(plan, execute=True, checkpointer=cp, identity={}).status
            == PAUSED
        )
        result = engine.run(
            plan, execute=True, checkpointer=cp, identity={}, resume="yes"
        )
    else:
        result = engine.run(plan, execute=True, checkpointer=cp, identity={})
    assert result.status == COMPLETED
    output = result.state["write"][0] if fan_out else result.state
    assert output["result"] is value
    assert calls == ["write"]
    assert cp.load("run") is None


@pytest.mark.parametrize("store", ["memory", "file"])
@pytest.mark.parametrize("error_type", [ValueError, BaseException])
@pytest.mark.parametrize("fan_out", [False, True])
def test_unsaveable_routing_failure_marks_finished_step_and_preserves_original_error(
    engine: Runtime,
    tmp_path: Path,
    store: str,
    error_type: type[BaseException],
    *,
    fan_out: bool,
) -> None:
    cp = (
        cast(Callable[[], Checkpointer], MemoryCheckpointer)()
        if store == "memory"
        else FileCheckpointer(str(tmp_path))
    )
    value = Lock() if store == "memory" else {1, 2}
    error = error_type("route failed")
    calls: list[str] = []

    def write(state: dict[str, Any]) -> dict[str, Any]:
        assert interrupt(state, "approve") == "yes"
        calls.append("write")
        return {"result": value}

    def route(state: dict[str, Any]) -> bool:
        raise error

    plan = Plan(
        "unsaveable-route",
        "write",
        (
            Step(
                "write", WRITES, write, fan_out=(lambda state: [1]) if fan_out else None
            ),
        ),
        (Edge("write", END, when=route),),
    )
    assert engine.run(plan, execute=True, checkpointer=cp, identity={}).status == PAUSED
    with pytest.raises(error_type, match="route failed") as raised:
        engine.run(plan, execute=True, checkpointer=cp, identity={}, resume="yes")
    assert raised.value is error
    assert isinstance(raised.value.__cause__, TypeError)
    snapshot = cp.load("run")
    assert snapshot is not None
    assert snapshot["cursor"] == "write"
    assert snapshot["result_not_saved"] is True
    assert snapshot["state"] == {}
    assert snapshot["trace"] == []
    for execute in (False, True):
        with pytest.raises(
            RuntimeError, match="write.*finished.*result could not be saved"
        ):
            engine.run(
                plan, execute=execute, checkpointer=cp, identity={}, resume="yes"
            )
        assert cp.load("run") == snapshot
    assert calls == ["write"]


@pytest.mark.parametrize("store", ["memory", "file"])
def test_completed_cursor_must_exist_in_resumed_plan(
    engine: Runtime, tmp_path: Path, store: str
) -> None:
    cp = (
        cast(Callable[[], Checkpointer], MemoryCheckpointer)()
        if store == "memory"
        else FileCheckpointer(str(tmp_path))
    )
    calls: list[str] = []

    def route(state: dict[str, Any]) -> bool:
        raise ValueError("route failed")

    plan = Plan(
        "changed-plan",
        "write",
        (
            Step("write", WRITES, lambda state: calls.append("write")),
            Step("later", READ_ONLY, lambda state: calls.append("later")),
        ),
        (Edge("write", "later", when=route), Edge("later", END)),
    )
    with pytest.raises(ValueError, match="route failed"):
        engine.run(plan, execute=True, checkpointer=cp, identity={})
    snapshot = cp.load("run")
    assert snapshot is not None and snapshot["step_done"] is True
    changed = Plan(
        "changed-plan",
        "renamed",
        (Step("renamed", WRITES, plan.step("write").run), plan.step("later")),
        (Edge("renamed", "later"), Edge("later", END)),
    )
    with pytest.raises(KeyError, match="write"):
        engine.run(changed, checkpointer=cp, identity={}, resume="unused")
    assert cp.load("run") == snapshot
    assert calls == ["write"]


@pytest.mark.parametrize("effect", [READ_ONLY, WRITES, MODEL_CALL])
@pytest.mark.parametrize(
    "failure", ["result", "marker", "interrupt-result", "interrupt-marker"]
)
def test_routing_save_failure_preserves_progress_and_failure_chain(
    engine: Runtime, effect: str, failure: str
) -> None:
    store = cast(Callable[[], Checkpointer], MemoryCheckpointer)()
    result_error = OSError("result save failed")
    marker_error = OSError("marker save failed")
    interrupted = KeyboardInterrupt("save interrupted")
    cleared: list[str] = []

    class FailingSave(Checkpointer):
        def save(self, key: str, snapshot: dict[str, Any]) -> None:
            if snapshot.get("step_done"):
                if failure == "interrupt-result":
                    raise interrupted
                raise result_error
            if snapshot.get("result_not_saved"):
                if failure == "interrupt-marker":
                    raise interrupted
                if failure == "marker":
                    raise marker_error
            store.save(key, snapshot)

        def load(self, key: str) -> dict[str, Any] | None:
            return store.load(key)

        def clear(self, key: str) -> None:
            cleared.append(key)
            pytest.fail("routing failure must never clear progress")

    cp = FailingSave()
    original = {"cursor": "work", "state": {"old": True}, "trace": [], "identity": {}}
    store.save("run", original)
    calls: list[str] = []
    routing_error = ValueError("route failed")

    def route(state: dict[str, Any]) -> bool:
        raise routing_error

    plan = Plan(
        "save-failure",
        "work",
        (Step("work", effect, lambda state: calls.append("work")),),
        (Edge("work", END, when=route),),
    )
    interrupts = failure == "interrupt-result" or (
        failure == "interrupt-marker" and effect != READ_ONLY
    )
    with pytest.raises(KeyboardInterrupt if interrupts else ValueError) as raised:
        engine.run(plan, execute=True, checkpointer=cp, identity={})
    assert calls == ["work"]
    assert cleared == []
    if interrupts:
        assert raised.value is interrupted
    else:
        assert raised.value is routing_error
        if failure == "marker" and effect != READ_ONLY:
            assert raised.value.__cause__ is marker_error
            assert marker_error.__cause__ is result_error
        else:
            assert raised.value.__cause__ is result_error
    if failure == "result" and effect != READ_ONLY:
        snapshot = store.load("run")
        assert snapshot is not None and snapshot["result_not_saved"] is True
        assert snapshot["state"] == {}
        assert snapshot["trace"] == []
    else:
        assert store.load("run") == original
    if failure == "result" and effect != READ_ONLY:
        with pytest.raises(ResumeRefused, match="work.*save-failure.*inspect"):
            engine.run(plan, execute=True, checkpointer=cp, identity={}, resume=None)
        assert calls == ["work"]


@pytest.mark.parametrize("selection", ["set-control", "uncopyable-control", "clear"])
@pytest.mark.parametrize("execute", [False, True])
def test_items_cannot_change_engine_controls(
    engine: Runtime, selection: str, *, execute: bool
) -> None:
    calls: list[str] = []

    def items(state: dict[str, Any]) -> list[int]:
        if selection == "clear":
            state.clear()
        elif selection == "uncopyable-control":
            state.update({key: Lock() for key in ("_interrupt", "_execute", "_trace")})
        else:
            state["_execute"] = not execute
            state["_trace"] = []
        return [1]

    plan = Plan(
        "controls",
        "seed",
        (
            Step("seed", READ_ONLY, lambda state: None),
            Step("map", READ_ONLY, lambda state: None, fan_out=items),
            Step("act", WRITES, lambda state: calls.append("write")),
        ),
        (Edge("seed", "map"), Edge("map", "act"), Edge("act", END)),
    )
    result = engine.run(plan, execute=execute)
    assert calls == (["write"] if execute else [])
    assert [row.step for row in result.trace] == ["seed", "map", "act"]
    assert result.state == {"map": [None]}


def test_clear_cannot_remove_the_next_steps_interrupt(engine: Runtime) -> None:
    plan = Plan(
        "clear-hook",
        "clear",
        (
            Step("clear", READ_ONLY, lambda state: state.clear()),
            Step("ask", READ_ONLY, lambda state: interrupt(state, "approve")),
        ),
        (Edge("clear", "ask"), Edge("ask", END)),
    )
    result = engine.run(plan)
    assert (result.status, result.interrupt, result.state) == (PAUSED, "approve", {})


def test_items_clear_cannot_remove_the_body_interrupt(engine: Runtime) -> None:
    def items(state: dict[str, Any]) -> list[int]:
        state.clear()
        return [1]

    plan = Plan(
        "clear-items-hook",
        "map",
        (
            Step(
                "map",
                READ_ONLY,
                lambda state: interrupt(state, "approve"),
                fan_out=items,
            ),
        ),
        (Edge("map", END),),
    )
    result = engine.run(plan)
    assert (result.status, result.interrupt, result.state) == (PAUSED, "approve", {})


@pytest.mark.parametrize("kind", ["exception", "object", "lock", "list"])
def test_pure_predicates_accept_identity_and_uncopyable_values(
    engine: Runtime, kind: str
) -> None:
    value = {
        "exception": ValueError("value"),
        "object": object(),
        "lock": Lock(),
        "list": [1],
    }[kind]
    identities: list[bool] = []

    def predicate(state: dict[str, Any]) -> bool:
        copied = state["value"]
        identities.append(copied is value)
        if kind == "exception":
            assert copied.args == cast(ValueError, value).args
        elif kind == "list":
            assert copied == value
        return True

    plan = Plan(
        "predicate-values",
        "probe",
        (Step("probe", READ_ONLY, lambda state: None),),
        (Edge("probe", END, when=predicate),),
    )
    assert engine.run(plan, {"value": value}).status == COMPLETED
    assert identities and identities == [kind == "lock"] * len(identities)


@pytest.mark.parametrize("effect", [READ_ONLY, MODEL_CALL, WRITES])
def test_fan_out_bodies_see_only_public_state_and_the_interrupt_hook(
    engine: Runtime, effect: str
) -> None:
    def body(state: dict[str, Any]) -> dict[str, Any]:
        return {"keys": sorted(state)}

    plan = Plan(
        "body-keys",
        "map",
        (Step("map", effect, body, fan_out=lambda state: [1, 2]),),
        (Edge("map", END),),
    )
    result = engine.run(plan, {"kept": True}, execute=True)
    assert result.state == {
        "kept": True,
        "map": [{"keys": ["_interrupt", "index", "item", "kept"]}] * 2,
    }
    assert set(result.state) == {"kept", "map"}


@pytest.mark.parametrize("effect", [READ_ONLY, MODEL_CALL, WRITES])
@pytest.mark.parametrize("uncopyable", ["item", "state"])
def test_fan_out_copies_every_pair_before_running_any_body(
    engine: Runtime, effect: str, uncopyable: str
) -> None:
    calls: list[int] = []
    copies = 0
    cp = cast(Callable[[], Checkpointer], MemoryCheckpointer)()

    class RefuseSecondCopy:
        def __deepcopy__(self, memo: dict[int, Any]) -> "RefuseSecondCopy":
            nonlocal copies
            copies += 1
            if copies == 2:
                raise TypeError("cannot pickle second state copy")
            return self

    items = [1, Lock()] if uncopyable == "item" else [1, 2]
    initial = {} if uncopyable == "item" else {"value": RefuseSecondCopy()}
    plan = Plan(
        "copy-before-spend",
        "map",
        (
            Step(
                "map",
                effect,
                lambda state: calls.append(state["index"]),
                fan_out=lambda state: items,
            ),
        ),
        (Edge("map", END),),
    )
    with pytest.raises(TypeError, match="cannot pickle"):
        engine.run(plan, initial, execute=True, checkpointer=cp, identity={})
    assert calls == []
    assert cp.load("run") is None


@pytest.mark.parametrize("fan_out", [False, True])
@pytest.mark.parametrize("effect", [MODEL_CALL, WRITES])
def test_dry_run_skip_saves_the_next_cursor_before_a_crash(
    engine: Runtime, effect: str, *, fan_out: bool
) -> None:
    calls: list[str] = []
    cp = cast(Callable[[], Checkpointer], MemoryCheckpointer)()

    def crash(state: dict[str, Any]) -> None:
        calls.append("crash")
        if len(calls) == 1:
            raise ValueError("crash after skipped step")

    plan = Plan(
        "skip-checkpoint",
        "seed",
        (
            Step("seed", READ_ONLY, lambda state: None),
            Step(
                "gated",
                effect,
                lambda state: calls.append("spent"),
                fan_out=(lambda state: [1]) if fan_out else None,
            ),
            Step("crash", READ_ONLY, crash),
        ),
        (Edge("seed", "gated"), Edge("gated", "crash"), Edge("crash", END)),
    )
    with pytest.raises(ValueError, match="crash after skipped step"):
        engine.run(plan, checkpointer=cp, identity={})
    snapshot = cp.load("run")
    assert snapshot is not None
    assert snapshot["cursor"] == "crash"
    assert snapshot["trace"] == [
        ["seed", READ_ONLY, True, ""],
        ["gated", effect, False, "dry-run"],
    ]
    result = engine.run(plan, checkpointer=cp, identity={}, execute=True, resume=None)
    assert result.status == COMPLETED
    assert calls == ["crash", "crash"]


@pytest.mark.parametrize("fan_out", [False, True])
@pytest.mark.parametrize(
    "name",
    [
        "map__worker",
        "map__gather",
        "a:b",
        "a|b",
        "__start__",
        "_step_0",
        "_step_0__worker",
        "bag",
    ],
)
def test_step_names_do_not_collide_with_engine_nodes(
    engine: Runtime, name: str, *, fan_out: bool
) -> None:
    cp = cast(Callable[[], Checkpointer], MemoryCheckpointer)()

    def body(state: dict[str, Any]) -> dict[str, Any]:
        return {"seen": interrupt(state, "approve")}

    plan = Plan(
        "private-nodes",
        "map",
        (
            Step("map", READ_ONLY, lambda state: None, fan_out=lambda state: [1]),
            Step(
                name,
                READ_ONLY,
                body,
                fan_out=(lambda state: [1]) if fan_out else None,
            ),
            Step("done", READ_ONLY, lambda state: None),
        ),
        (
            Edge("map", name, when=lambda state: True),
            Edge(name, "done"),
            Edge("done", END),
        ),
    )
    paused = engine.run(plan, checkpointer=cp, identity={})
    assert (paused.status, paused.interrupt) == (PAUSED, "approve")
    snapshot = cp.load("run")
    assert snapshot is not None
    assert snapshot["cursor"] == snapshot["paused_step"] == name
    result = engine.run(plan, checkpointer=cp, identity={}, resume=True)
    expected = (
        {"map": [None], name: [{"seen": True}]}
        if fan_out
        else {"map": [None], "seen": True}
    )
    assert result.state == expected
    assert [row.step for row in result.trace] == ["map", name, "done"]


@dataclass(slots=True)
class _Slotted:
    done: bool = False


def test_a_predicate_writes_to_a_copy_of_every_value(engine: Runtime) -> None:
    # One value cannot show this: an object id is reused only by a later copy.
    values = {f"value{index}": _Slotted() for index in range(12)}
    seen: list[bool] = []

    def mark(state: dict[str, Any]) -> bool:
        seen.extend(isinstance(value, _Slotted) for value in state.values())
        for value in state.values():
            value.done = True
        return True

    plan = Plan(
        "slotted-values",
        "first",
        (Step("first", READ_ONLY, lambda state: None),),
        (Edge("first", END, when=mark),),
    )
    result = engine.run(plan, dict(values))
    assert seen == [True] * len(values)
    assert [result.state[key].done for key in values] == [False] * len(values)


def test_predicate_copy_uses_one_memo_and_visits_each_value_once() -> None:
    visits: list[int] = []

    class Counted:
        def __deepcopy__(self, memo: dict[int, Any]) -> list[int]:
            visits.append(id(memo))
            return []

    state = {str(index): Counted() for index in range(120)}
    plan = Plan("copy-work", "s", (), (Edge("s", END, when=lambda state: True),))
    assert plan.next_from("s", state) == END
    assert len(visits) == len(state)
    assert len(set(visits)) == 1


def test_predicate_copies_elements_and_rolls_back_c_extension_memo_writes() -> None:
    root = Element("root")
    child = SubElement(root, "child")

    class Refuses:
        def __deepcopy__(self, memo: dict[int, Any]) -> object:
            deepcopy(root, memo)[0].set("partial", "yes")
            raise ValueError("copy refused")

    refused = Refuses()

    def predicate(local: dict[str, Any]) -> bool:
        assert local["bad"] is refused
        assert local["root"] is not root
        assert local["child"] is local["root"][0]
        assert local["child"].attrib == {}
        local["root"].set("changed", "yes")
        local["child"].set("changed", "yes")
        return True

    plan = Plan("element-copy", "s", (), (Edge("s", "chosen", when=predicate),))
    assert (
        plan.next_from("s", {"bad": refused, "root": root, "child": child}) == "chosen"
    )
    assert root.attrib == {}
    assert child.attrib == {}


@pytest.mark.parametrize(
    "mutation",
    ["setitem", "setdefault", "update", "ior", "pop", "popitem", "del", "clear"],
)
def test_failed_predicate_copy_discards_partial_memo_and_keeps_aliases(
    mutation: str,
) -> None:
    shared = [1]

    class Refuses:
        def __deepcopy__(self, memo: dict[int, Any]) -> object:
            deepcopy(shared, memo).append(99)
            if mutation == "setitem":
                memo[id(self)] = "half-copied"
            elif mutation == "setdefault":
                memo.setdefault(id(self), "half-copied")
            elif mutation == "update":
                memo.update({id(self): "half-copied", id(state): "overwritten"})
            elif mutation == "ior":
                memo |= {id(self): "half-copied", id(state): "overwritten"}
            elif mutation == "pop":
                memo.pop(id(state))
            elif mutation == "popitem":
                while memo:
                    memo.popitem()
            elif mutation == "del":
                del memo[id(state)]
            else:
                memo.clear()
            raise ValueError("copy refused")

    refused = Refuses()
    state: dict[str, Any] = {
        "first": [2],
        "bad": refused,
        "bad_alias": refused,
        "value": shared,
        "alias": shared,
    }
    state["self"] = state
    state["first_alias"] = state["first"]

    def predicate(local: dict[str, Any]) -> bool:
        assert local["first"] == [2]
        local["first"].append(3)
        assert local["bad"] is refused and local["bad_alias"] is refused
        assert local["value"] == [1]
        assert local["value"] is local["alias"]
        assert local["self"] is local
        assert local["first_alias"] is local["first"]
        local["value"].append(2)
        return True

    plan = Plan("copy-rollback", "s", (), (Edge("s", END, when=predicate),))
    assert plan.next_from("s", state) == END
    assert shared == [1]
    assert state["first"] == [2]


@pytest.mark.parametrize("name", ["_interrupt", "_execute", "_trace"])
@pytest.mark.parametrize("fan_out", [False, True])
def test_plan_refuses_a_step_named_after_an_engine_key(
    name: str, *, fan_out: bool
) -> None:
    items = (lambda state: [1]) if fan_out else None
    with pytest.raises(ValueError, match=f"reserved step name.*{name}"):
        Plan(
            "reserved-key",
            name,
            (Step(name, READ_ONLY, lambda state: None, fan_out=items),),
            (Edge(name, END),),
        )


@pytest.mark.parametrize("fan_out", [False, True])
@pytest.mark.usefixtures("engine")
def test_plan_refuses_a_step_named_end(*, fan_out: bool) -> None:
    with pytest.raises(ValueError, match="reserved step name.*__end__"):
        Plan(
            "reserved-end",
            END,
            (
                Step(
                    END,
                    READ_ONLY,
                    lambda state: None,
                    fan_out=(lambda state: [1]) if fan_out else None,
                ),
            ),
            (Edge(END, END),),
        )


def test_predicate_writes_are_not_seen_by_later_steps(engine: Runtime) -> None:
    seen: list[list[int]] = []

    def predicate(state: dict[str, Any]) -> bool:
        state["nested"].append(1)
        state.clear()
        state["new"] = True
        return True

    plan = Plan(
        "discard-predicate-writes",
        "probe",
        (
            Step("probe", READ_ONLY, lambda state: None),
            Step(
                "later", READ_ONLY, lambda state: seen.append(deepcopy(state["nested"]))
            ),
        ),
        (Edge("probe", "later", when=predicate), Edge("later", END)),
    )
    assert engine.run(plan, {"nested": []}).state == {"nested": []}
    assert seen == [[]]


@pytest.mark.parametrize("fan_out", [False, True])
def test_crash_resume_does_not_answer_a_future_interrupt(
    engine: Runtime, *, fan_out: bool
) -> None:
    cp = cast(Callable[[], Checkpointer], MemoryCheckpointer)()
    crashed = False
    calls: list[str] = []

    def work(state: dict[str, Any]) -> None:
        nonlocal crashed
        if not crashed:
            crashed = True
            raise ValueError("crash once")

    plan = Plan(
        "crash-approval",
        "prep",
        (
            Step("prep", READ_ONLY, lambda state: None),
            Step("work", READ_ONLY, work),
            Step(
                "approve",
                READ_ONLY,
                lambda state: {"answer": interrupt(state, "approve")},
                fan_out=(lambda state: [1]) if fan_out else None,
            ),
            Step("act", WRITES, lambda state: calls.append("write")),
        ),
        (
            Edge("prep", "work"),
            Edge("work", "approve"),
            Edge("approve", "act"),
            Edge("act", END),
        ),
    )
    with pytest.raises(ValueError, match="crash once"):
        engine.run(plan, execute=True, checkpointer=cp, identity={})
    result = engine.run(plan, execute=True, checkpointer=cp, identity={}, resume=None)
    assert (result.status, result.interrupt, calls) == (PAUSED, "approve", [])
    snapshot = cp.load("run")
    assert snapshot is not None
    assert snapshot["paused_step"] == "approve"
    result = engine.run(plan, execute=True, checkpointer=cp, identity={}, resume=True)
    assert (result.status, calls) == (COMPLETED, ["write"])


@pytest.mark.parametrize("fan_out", ["plain", "items", "body"])
@pytest.mark.parametrize("legacy", [False, True])
def test_resume_answer_is_bound_to_the_paused_step(
    engine: Runtime, fan_out: str, *, legacy: bool
) -> None:
    cp = cast(Callable[[], Checkpointer], MemoryCheckpointer)()
    ask = True

    def conditional(state: dict[str, Any]) -> None:
        if ask:
            interrupt(state, "first")

    def items(state: dict[str, Any]) -> list[int]:
        if fan_out == "items":
            conditional(state)
        return [1]

    plan = Plan(
        "bound-answer",
        "first",
        (
            Step(
                "first",
                READ_ONLY,
                (lambda state: None) if fan_out == "items" else conditional,
                fan_out=items if fan_out != "plain" else None,
            ),
            Step("later", READ_ONLY, lambda state: interrupt(state, "later")),
        ),
        (Edge("first", "later"), Edge("later", END)),
    )
    assert engine.run(plan, checkpointer=cp, identity={}).interrupt == "first"
    snapshot = cp.load("run")
    assert snapshot is not None
    if legacy:
        snapshot.pop("paused_step", None)
        cp.save("run", snapshot)
    else:
        ask = False
    result = engine.run(plan, checkpointer=cp, identity={}, resume="unused")
    assert (result.status, result.interrupt) == (PAUSED, "first" if legacy else "later")


@pytest.mark.parametrize("key", ["_interrupt", "_execute", "_trace"])
@pytest.mark.parametrize("resume", [False, True])
def test_reserved_state_keys_are_refused_before_execution(
    engine: Runtime, key: str, *, resume: bool
) -> None:
    cp = cast(Callable[[], Checkpointer], MemoryCheckpointer)()
    calls: list[str] = []
    plan = Plan(
        "reserved",
        "probe",
        (Step("probe", READ_ONLY, lambda s: calls.append("run")),),
        (Edge("probe", END),),
    )
    kwargs: dict[str, Any] = {}
    if resume:
        paused_plan = Plan(
            "reserved",
            "probe",
            (Step("probe", READ_ONLY, lambda s: interrupt(s)),),
            (Edge("probe", END),),
        )
        engine.run(paused_plan, checkpointer=cp, identity={})
        snapshot = cp.load("run")
        assert snapshot is not None
        snapshot["state"][key] = "user value"
        cp.save("run", snapshot)
        kwargs = {"checkpointer": cp, "identity": {}, "resume": None}
    with pytest.raises(ValueError, match="reserved state key.*" + key):
        engine.run(plan, {key: "user value"}, **kwargs)
    assert calls == []


@pytest.mark.parametrize(
    "surface",
    [
        "plain",
        "gated-off",
        "gated-on",
        "body-read",
        "body-write",
        "body-model",
        "reduce",
        "items",
        "edge",
    ],
)
@pytest.mark.parametrize("mutation", ["new", "changed", "deleted", "nested"])
@pytest.mark.parametrize(
    "outcome", ["none", "empty", "other", "same", "raise", "pause"]
)
def test_state_write_contract_matrix(
    engine: Runtime, surface: str, mutation: str, outcome: str
) -> None:
    """In-place writes precede returned updates; map bodies own isolated state."""
    initial = {"old": 0, "a": []}
    expected: dict[str, Any] = deepcopy(initial)
    key = {"new": "new", "changed": "old", "deleted": "old", "nested": "a"}[mutation]
    returned = {"other": 20} if outcome == "other" else {key: 30}
    if outcome not in ("other", "same"):
        returned = {}
    error = ValueError("matrix callback failed")
    calls: list[str] = []

    def mutate(state: dict[str, Any]) -> None:
        if mutation == "new":
            state["new"] = 10
        elif mutation == "changed":
            state["old"] = 10
        elif mutation == "deleted":
            state.pop("old", None)
        else:
            state["a"].append(1)

    def callback(state: dict[str, Any]) -> dict[str, Any] | None:
        calls.append("callback")
        mutate(state)
        if outcome == "raise":
            raise error
        if outcome == "pause" and state.get("index", 0) == 0:
            interrupt(state, "matrix approval")
        return None if outcome in ("none", "pause") else dict(returned)

    def items(state: dict[str, Any]) -> list[int]:
        callback(state)
        return [0, 1]

    is_body = surface.startswith("body-")
    effect = {
        "gated-off": WRITES,
        "gated-on": MODEL_CALL,
        "body-write": WRITES,
        "body-model": MODEL_CALL,
    }.get(surface, READ_ONLY)
    step = Step("probe", effect, callback)
    edges = [Edge("seed", "probe"), Edge("probe", END)]
    if is_body:
        step = Step("probe", effect, callback, fan_out=lambda state: [0, 1])
    elif surface == "items":
        step = Step("probe", effect, lambda state: None, fan_out=items)
    elif surface == "edge":
        step = Step("probe", effect, lambda state: None)
        edges[-1] = Edge("probe", END, when=cast(Any, callback))
    seed = Step("seed", READ_ONLY, lambda state: None)
    if surface == "reduce":
        seed = Step("seed", READ_ONLY, lambda state: None, fan_out=lambda state: [0, 1])
        expected["seed"] = [None, None]
    plan = Plan("state-write-matrix", "seed", (seed, step), tuple(edges))
    cp = cast(Callable[[], Checkpointer], MemoryCheckpointer)()
    identity = {"plan": plan.name}
    events: list[dict[str, Any]] = []
    kwargs: dict[str, Any] = {
        "execute": surface != "gated-off",
        "checkpointer": cp,
        "identity": identity,
        "on_event": events.append,
    }
    if surface == "edge":
        if outcome in ("raise", "pause"):
            error_type = ValueError if outcome == "raise" else RuntimeError
            message = (
                "matrix callback failed"
                if outcome == "raise"
                else "interrupt\\(\\) called outside"
            )
            with pytest.raises(error_type, match=message):
                engine.run(plan, deepcopy(initial), **kwargs)
            snapshot = cp.load("run")
            assert snapshot is not None
            assert snapshot["state"] == expected
        else:
            result = engine.run(plan, deepcopy(initial), **kwargs)
            assert (result.status, result.state) == (COMPLETED, expected)
            assert cp.load("run") is None
        return
    if outcome == "raise" and surface != "gated-off":
        with pytest.raises(ValueError, match="matrix callback failed") as raised:
            engine.run(plan, initial, **kwargs)
        assert raised.value is error
        snapshot = cp.load("run")
        assert snapshot is not None
        assert snapshot["state"] == expected
        if is_body:
            assert initial == {"old": 0, "a": []}
        return

    result = engine.run(plan, initial, **kwargs)
    active = surface != "gated-off"
    if active and not is_body:
        mutate(expected)
        if surface != "items" and outcome != "pause":
            expected.update(returned)
    if outcome == "pause" and active:
        assert (result.status, result.interrupt, result.state) == (
            PAUSED,
            "matrix approval",
            expected,
        )
        assert [row.step for row in result.trace] == ["seed"]
        assert [event["step"] for event in events] == ["seed"]
        snapshot = cp.load("run")
        assert snapshot is not None
        assert (snapshot["cursor"], snapshot["state"]) == ("probe", expected)
        result = engine.run(plan, resume=True, **kwargs)
        if not is_body:
            mutate(expected)
    if active and (is_body or surface == "items"):
        value = None if surface == "items" or outcome in ("none", "pause") else returned
        expected["probe"] = [value, value]
    assert (result.status, result.state) == (COMPLETED, expected)
    assert [row.step for row in result.trace] == ["seed", "probe"]
    assert [event["step"] for event in events] == ["seed", "probe"]
    assert cp.load("run") is None
    if surface == "gated-off":
        assert calls == []
        assert result.trace[-1].ran is False
    if is_body:
        assert initial == {"old": 0, "a": []}


@pytest.mark.parametrize("effect", [READ_ONLY, MODEL_CALL, WRITES])
@pytest.mark.parametrize("item_shape", ["direct", "wrapped", "root"])
def test_fan_out_body_state_and_item_aliases_are_isolated(
    engine: Runtime, effect: str, item_shape: str
) -> None:
    shared: list[int] = []

    def body(state: dict[str, Any]) -> dict[str, Any]:
        if item_shape == "root":
            assert state["item"] is state
            state["item"]["a"].append(state["index"])
            return {"seen": list(state["a"])}
        value = state["item"] if item_shape == "direct" else state["item"]["ref"]
        assert value is state["a"]
        value.append(state["index"])
        return {"seen": list(state["a"])}

    def items(state: dict[str, Any]) -> list[Any]:
        if item_shape == "root":
            return [state, state]
        value = state["a"] if item_shape == "direct" else {"ref": state["a"]}
        return [value, value]

    plan = Plan(
        "isolated-items",
        "map",
        (Step("map", effect, body, fan_out=items),),
        (Edge("map", END),),
    )
    result = engine.run(plan, {"a": shared}, execute=True)
    assert result.state == {"a": [], "map": [{"seen": [0]}, {"seen": [1]}]}
    assert shared == []


def test_edge_predicates_cannot_interrupt(engine: Runtime) -> None:
    plan = Plan(
        "pure-routing",
        "probe",
        (Step("probe", READ_ONLY, lambda state: None),),
        (Edge("probe", END, when=lambda state: interrupt(state, "approve?")),),
    )
    with pytest.raises(RuntimeError, match=r"interrupt\(\) called outside"):
        engine.run(plan)


@pytest.mark.parametrize("key", ["a b", "../run", "Job", "", "x" * 129])
@pytest.mark.parametrize("fan_out", [False, True])
def test_invalid_checkpoint_key_is_refused_before_any_step(
    engine: Runtime, key: str, tmp_path: Path, *, fan_out: bool
) -> None:
    calls: list[str] = []
    events: list[dict[str, Any]] = []

    def body(state: dict[str, Any]) -> dict[str, Any]:
        calls.append("body")
        return {"spent": True}

    def items(state: dict[str, Any]) -> list[int]:
        calls.append("items")
        return [1]

    plan = Plan(
        "key-validation",
        "spend",
        (Step("spend", MODEL_CALL, body, fan_out=items if fan_out else None),),
        (Edge("spend", END),),
    )
    with pytest.raises(ValueError, match="checkpoint key"):
        engine.run(
            plan,
            execute=True,
            checkpointer=FileCheckpointer(str(tmp_path / "checkpoints")),
            run_key=key,
            identity={"plan": plan.name},
            on_event=events.append,
        )
    assert calls == []
    assert events == []


@pytest.mark.parametrize("visits", [[[3, 1], [4, 2]], [[3], []], [[], [5]]])
def test_fan_out_revisit_replaces_the_previous_results(
    engine: Runtime, visits: list[list[int]]
) -> None:
    events: list[dict[str, Any]] = []

    def advance(state: dict[str, Any]) -> dict[str, Any]:
        visit = state["visit"]
        assert state["map"] == [{"value": item} for item in visits[visit]]
        return {"visit": visit + 1}

    plan = Plan(
        "revisit",
        "map",
        (
            Step(
                "map",
                READ_ONLY,
                lambda state: {"value": state["item"]},
                fan_out=lambda state: visits[state["visit"]],
            ),
            Step("advance", READ_ONLY, advance),
        ),
        (
            Edge("map", "advance"),
            Edge("advance", "map", when=lambda state: state["visit"] < len(visits)),
            Edge("advance", END),
        ),
    )
    result = engine.run(plan, {"visit": 0}, on_event=events.append)
    assert result.status == COMPLETED
    assert result.state["map"] == [{"value": item} for item in visits[-1]]
    assert [entry.step for entry in result.trace] == ["map", "advance"] * len(visits)
    assert [event["step"] for event in events] == [entry.step for entry in result.trace]


@pytest.mark.parametrize("ask_index", [0, 1])
@pytest.mark.parametrize("answer", [True, False, None])
def test_fan_out_approval_pauses_and_restarts_the_step(
    engine: Runtime, ask_index: int, *, answer: bool | None
) -> None:
    cp = cast(Callable[[], Checkpointer], MemoryCheckpointer)()
    identity = {"plan": "approval-map"}
    events: list[dict[str, Any]] = []
    payload = {"question": "approve?", "index": ask_index}

    def body(state: dict[str, Any]) -> dict[str, Any]:
        if state["index"] == ask_index:
            return {"approved": interrupt(state, payload)}
        return {"item": state["item"]}

    plan = Plan(
        "approval-map",
        "map",
        (Step("map", MODEL_CALL, body, fan_out=lambda state: ["a", "b"]),),
        (Edge("map", END),),
    )
    paused = engine.run(
        plan, execute=True, checkpointer=cp, identity=identity, on_event=events.append
    )
    assert (paused.status, paused.interrupt, paused.state, paused.trace) == (
        PAUSED,
        payload,
        {},
        (),
    )
    snapshot = cp.load("run")
    assert snapshot is not None
    assert snapshot["cursor"] == "map"
    assert snapshot["state"] == {}
    assert events == []
    resumed = engine.run(
        plan,
        execute=True,
        checkpointer=cp,
        identity=identity,
        resume=answer,
        on_event=events.append,
    )
    expected: list[dict[str, Any]] = [{"item": "a"}, {"item": "b"}]
    expected[ask_index] = {"approved": answer}
    assert resumed.status == COMPLETED
    assert resumed.state == {"map": expected}
    assert [entry.step for entry in resumed.trace] == ["map"]
    assert [event["step"] for event in events] == ["map"]
    assert cp.load("run") is None


def test_fan_out_resume_answers_only_the_first_interrupt(engine: Runtime) -> None:
    cp = cast(Callable[[], Checkpointer], MemoryCheckpointer)()
    identity = {"plan": "multiple-approvals"}
    plan = Plan(
        "multiple-approvals",
        "map",
        (
            Step(
                "map",
                MODEL_CALL,
                lambda state: {"approved": interrupt(state, {"index": state["index"]})},
                fan_out=lambda state: ["a", "b"],
            ),
        ),
        (Edge("map", END),),
    )
    paused = engine.run(plan, execute=True, checkpointer=cp, identity=identity)
    assert (paused.status, paused.interrupt) == (PAUSED, {"index": 0})
    for answer in (True, False):
        paused = engine.run(
            plan, execute=True, checkpointer=cp, identity=identity, resume=answer
        )
        assert (paused.status, paused.interrupt, paused.state, paused.trace) == (
            PAUSED,
            {"index": 1},
            {},
            (),
        )


@pytest.mark.parametrize("effect", [READ_ONLY, MODEL_CALL, WRITES])
@pytest.mark.parametrize("answer", [True, False, None])
def test_fan_out_items_pause_and_resume_before_running_every_item(
    engine: Runtime, effect: str, *, answer: bool | None
) -> None:
    cp = cast(Callable[[], Checkpointer], MemoryCheckpointer)()
    identity = {"plan": "select-items"}
    payload = {"question": "select these items?"}
    selections: list[bool | None] = []
    calls: list[int] = []
    events: list[dict[str, Any]] = []

    def items(state: dict[str, Any]) -> list[str]:
        selections.append(interrupt(state, payload))
        return cast(list[str], state["items"])

    def body(state: dict[str, Any]) -> dict[str, Any]:
        calls.append(state["index"])
        return {"item": state["item"]}

    plan = Plan(
        "select-items",
        "seed",
        (
            Step("seed", READ_ONLY, lambda state: {"items": ["c", "a", "b"]}),
            Step("map", effect, body, fan_out=items),
        ),
        (Edge("seed", "map"), Edge("map", END)),
    )
    paused = engine.run(
        plan, execute=True, checkpointer=cp, identity=identity, on_event=events.append
    )
    assert (paused.status, paused.interrupt, paused.state) == (
        PAUSED,
        payload,
        {"items": ["c", "a", "b"]},
    )
    assert [entry.step for entry in paused.trace] == ["seed"]
    snapshot = cp.load("run")
    assert snapshot is not None
    assert snapshot["cursor"] == "map"
    assert snapshot["state"] == paused.state
    assert snapshot["trace"] == [["seed", READ_ONLY, True, ""]]
    assert calls == selections == []
    assert [event["step"] for event in events] == ["seed"]

    resumed = engine.run(
        plan,
        execute=True,
        checkpointer=cp,
        identity=identity,
        resume=answer,
        on_event=events.append,
    )
    assert resumed.status == COMPLETED
    assert resumed.state == {
        "items": ["c", "a", "b"],
        "map": [{"item": item} for item in ["c", "a", "b"]],
    }
    assert selections == [answer]
    assert sorted(calls) == [0, 1, 2]
    if effect == WRITES:
        assert calls == [0, 1, 2]
    assert [entry.step for entry in resumed.trace] == ["seed", "map"]
    assert [event["step"] for event in events] == ["seed", "map"]
    assert cp.load("run") is None


@pytest.mark.parametrize("effect", [READ_ONLY, MODEL_CALL, WRITES])
@pytest.mark.parametrize("second_pause", ["items", "body"])
def test_fan_out_items_resume_can_pause_again(
    engine: Runtime, effect: str, second_pause: str
) -> None:
    cp = cast(Callable[[], Checkpointer], MemoryCheckpointer)()
    identity = {"plan": "select-and-approve"}
    answers: list[Any] = []
    calls: list[int] = []
    events: list[dict[str, Any]] = []

    def items(state: dict[str, Any]) -> list[str]:
        answers.append(interrupt(state, {"where": "selection"}))
        if second_pause == "items":
            interrupt(state, {"where": second_pause})
        return ["a", "b", "c"]

    def body(state: dict[str, Any]) -> dict[str, Any]:
        calls.append(state["index"])
        if state["index"] == 1:
            interrupt(state, {"where": "body"})
        return {"item": state["item"]}

    plan = Plan(
        "select-and-approve",
        "map",
        (Step("map", effect, body, fan_out=items),),
        (Edge("map", END),),
    )
    paused = engine.run(
        plan, execute=True, checkpointer=cp, identity=identity, on_event=events.append
    )
    assert (paused.status, paused.interrupt) == (PAUSED, {"where": "selection"})
    assert calls == []
    for answer in (True, None):
        paused = engine.run(
            plan,
            execute=True,
            checkpointer=cp,
            identity=identity,
            resume=answer,
            on_event=events.append,
        )
        assert (paused.status, paused.interrupt, paused.state, paused.trace) == (
            PAUSED,
            {"where": second_pause},
            {},
            (),
        )
        snapshot = cp.load("run")
        assert snapshot is not None
        assert (snapshot["cursor"], snapshot["state"], snapshot["trace"]) == (
            "map",
            {},
            [],
        )
    assert answers == [True, None]
    assert events == []
    if second_pause == "items":
        assert calls == []
    elif effect == WRITES:
        assert calls == [0, 1, 0, 1]


@pytest.mark.parametrize("effect", [READ_ONLY, MODEL_CALL, WRITES])
def test_fan_out_items_interrupt_obeys_the_dry_run_guard(
    engine: Runtime, effect: str
) -> None:
    calls: list[str] = []

    def items(state: dict[str, Any]) -> list[str]:
        calls.append("items")
        interrupt(state, {"question": "select?"})
        return ["a"]

    def body(state: dict[str, Any]) -> None:
        calls.append("body")

    plan = Plan(
        "dry-selection",
        "map",
        (Step("map", effect, body, fan_out=items),),
        (Edge("map", END),),
    )
    result = engine.run(plan)
    assert result.state == {}
    if effect == READ_ONLY:
        assert (result.status, result.interrupt, result.trace, calls) == (
            PAUSED,
            {"question": "select?"},
            (),
            ["items"],
        )
    else:
        assert result.status == COMPLETED
        assert calls == []
        assert [
            (entry.step, entry.ran, entry.skipped_reason) for entry in result.trace
        ] == [("map", False, "dry-run")]


@pytest.mark.parametrize("effect", [READ_ONLY, MODEL_CALL, WRITES])
@pytest.mark.parametrize("outcome", ["complete", "pause", "error"])
def test_fan_out_items_state_writes_survive_selection(
    engine: Runtime, effect: str, outcome: str
) -> None:
    cp = cast(Callable[[], Checkpointer], MemoryCheckpointer)()
    identity = {"plan": "preparation"}
    calls: list[int] = []
    preparations: list[Any] = []
    error = ValueError("selection failed")

    def items(state: dict[str, Any]) -> list[int]:
        preparations.append(state.get("prep"))
        state["prep"] = 10
        if outcome == "error":
            raise error
        if outcome == "pause":
            interrupt(state, {"prep": state["prep"]})
        return [1, 2]

    def body(state: dict[str, Any]) -> dict[str, Any]:
        calls.append(state["item"])
        return {"value": state["prep"] + state["item"]}

    plan = Plan(
        "preparation",
        "map",
        (Step("map", effect, body, fan_out=items),),
        (Edge("map", END),),
    )
    if outcome == "error":
        with pytest.raises(ValueError, match="selection failed") as raised:
            engine.run(plan, execute=True, checkpointer=cp, identity=identity)
        assert raised.value is error
        assert calls == []
        assert cp.load("run") is None
        return

    result = engine.run(plan, execute=True, checkpointer=cp, identity=identity)
    if outcome == "pause":
        assert (result.status, result.interrupt, result.state, result.trace) == (
            PAUSED,
            {"prep": 10},
            {"prep": 10},
            (),
        )
        snapshot = cp.load("run")
        assert snapshot is not None
        assert (snapshot["cursor"], snapshot["state"], snapshot["trace"]) == (
            "map",
            {"prep": 10},
            [],
        )
        assert calls == []
        result = engine.run(
            plan, execute=True, checkpointer=cp, identity=identity, resume=True
        )
        assert preparations == [None, 10]
    assert result.status == COMPLETED
    assert result.state == {"prep": 10, "map": [{"value": 11}, {"value": 12}]}
    assert sorted(calls) == [1, 2]
    assert cp.load("run") is None


def test_writes_fan_out_materializes_items_before_any_body(engine: Runtime) -> None:
    cp = cast(Callable[[], Checkpointer], MemoryCheckpointer)()
    identity = {"plan": "late-selection"}
    calls: list[int] = []
    answers: list[Any] = []

    def items(state: dict[str, Any]) -> Iterator[int]:
        yield 1
        yield 2
        answers.append(interrupt(state, {"question": "select?"}))

    def body(state: dict[str, Any]) -> dict[str, Any]:
        calls.append(state["item"])
        return {"item": state["item"]}

    plan = Plan(
        "late-selection",
        "map",
        (Step("map", WRITES, body, fan_out=items),),
        (Edge("map", END),),
    )
    paused = engine.run(plan, execute=True, checkpointer=cp, identity=identity)
    assert (paused.status, paused.interrupt, paused.state, paused.trace) == (
        PAUSED,
        {"question": "select?"},
        {},
        (),
    )
    assert calls == []
    resumed = engine.run(
        plan, execute=True, checkpointer=cp, identity=identity, resume=False
    )
    assert resumed.status == COMPLETED
    assert resumed.state == {"map": [{"item": 1}, {"item": 2}]}
    assert calls == [1, 2]
    assert answers == [False]
    assert cp.load("run") is None


def test_fan_out_cycle_asks_again_after_a_paused_selection(engine: Runtime) -> None:
    cp = cast(Callable[[], Checkpointer], MemoryCheckpointer)()
    identity = {"plan": "select-each-visit"}
    questions: list[int] = []
    answers: list[Any] = []
    calls: list[tuple[int, int]] = []

    def items(state: dict[str, Any]) -> list[int]:
        questions.append(state["visit"])
        answers.append(interrupt(state, {"visit": state["visit"]}))
        return [1, 2]

    def body(state: dict[str, Any]) -> dict[str, Any]:
        calls.append((state["visit"], state["item"]))
        return {"item": state["item"]}

    plan = Plan(
        "select-each-visit",
        "map",
        (
            Step("map", WRITES, body, fan_out=items),
            Step("advance", READ_ONLY, lambda state: {"visit": state["visit"] + 1}),
        ),
        (
            Edge("map", "advance"),
            Edge("advance", "map", when=lambda state: state["visit"] < 2),
            Edge("advance", END),
        ),
    )
    paused = engine.run(
        plan, {"visit": 0}, execute=True, checkpointer=cp, identity=identity
    )
    assert (paused.status, paused.interrupt) == (PAUSED, {"visit": 0})
    assert calls == []
    paused = engine.run(
        plan, execute=True, checkpointer=cp, identity=identity, resume="first"
    )
    assert (paused.status, paused.interrupt, paused.state) == (
        PAUSED,
        {"visit": 1},
        {"visit": 1, "map": [{"item": 1}, {"item": 2}]},
    )
    assert [entry.step for entry in paused.trace] == ["map", "advance"]
    snapshot = cp.load("run")
    assert snapshot is not None
    assert snapshot["cursor"] == "map"
    assert snapshot["state"] == paused.state
    assert calls == [(0, 1), (0, 2)]
    assert answers == ["first"]
    completed = engine.run(
        plan, execute=True, checkpointer=cp, identity=identity, resume="second"
    )
    assert completed.status == COMPLETED
    assert completed.state == {"visit": 2, "map": [{"item": 1}, {"item": 2}]}
    assert calls == [(0, 1), (0, 2), (1, 1), (1, 2)]
    assert questions == [0, 0, 1, 1]
    assert answers == ["first", "second"]
    assert cp.load("run") is None


def test_fan_out_preserves_empty_item_results(engine: Runtime) -> None:
    plan = Plan(
        "empty-results",
        "map",
        (
            Step(
                "map",
                READ_ONLY,
                lambda state: state["item"],
                fan_out=lambda state: [None, {}, {"value": 0}],
            ),
        ),
        (Edge("map", END),),
    )
    assert engine.run(plan).state == {"map": [None, {}, {"value": 0}]}


@pytest.mark.parametrize("effect", [READ_ONLY, MODEL_CALL, WRITES])
@pytest.mark.parametrize(
    "value", [ValueError("returned value"), cast(Any, Pause)({"q": "value"})]
)
def test_fan_out_collects_returned_exceptions_without_raising(
    engine: Runtime, effect: str, value: Exception
) -> None:
    items = [value, {"later": True}]
    returned: dict[int, Any] = {}

    def body(state: dict[str, Any]) -> Any:
        returned[state["index"]] = state["item"]
        return state["item"]

    plan = Plan(
        "exception-values",
        "map",
        (Step("map", effect, body, fan_out=lambda state: items),),
        (Edge("map", END),),
    )
    result = engine.run(plan, execute=True)
    assert result.status == COMPLETED
    assert result.state["map"] == [returned[index] for index in range(2)]
    assert result.state["map"][0] is returned[0]
    assert type(returned[0]) is type(value)
    assert returned[0].args == value.args
    assert result.state["map"][1] == items[1]


@pytest.mark.parametrize("effect", [READ_ONLY, MODEL_CALL, WRITES])
@pytest.mark.parametrize("pause_index", [0, 1])
def test_fan_out_replays_the_first_pause_or_error_in_item_order(
    engine: Runtime, effect: str, pause_index: int
) -> None:
    cp = cast(Callable[[], Checkpointer], MemoryCheckpointer)()
    identity = {"plan": "ordered-outcomes"}
    error = ValueError("item failed")

    def body(state: dict[str, Any]) -> dict[str, Any]:
        if state["index"] == pause_index:
            return {"approved": interrupt(state, {"index": pause_index})}
        raise error

    plan = Plan(
        "ordered-outcomes",
        "map",
        (Step("map", effect, body, fan_out=lambda state: ["a", "b"]),),
        (Edge("map", END),),
    )
    if pause_index == 0:
        paused = engine.run(plan, execute=True, checkpointer=cp, identity=identity)
        assert (paused.status, paused.interrupt, paused.state, paused.trace) == (
            PAUSED,
            {"index": 0},
            {},
            (),
        )
        snapshot = cp.load("run")
        assert snapshot is not None
        assert snapshot["cursor"] == "map"
        with pytest.raises(ValueError, match="item failed") as raised:
            engine.run(
                plan, execute=True, checkpointer=cp, identity=identity, resume=True
            )
    else:
        with pytest.raises(ValueError, match="item failed") as raised:
            engine.run(plan, execute=True, checkpointer=cp, identity=identity)
        assert cp.load("run") is None
    assert raised.value is error


@pytest.mark.parametrize("ask_index", [0, 1, 2])
def test_writes_fan_out_stops_body_calls_at_approval_and_replays_only_the_prefix(
    engine: Runtime, ask_index: int
) -> None:
    cp = cast(Callable[[], Checkpointer], MemoryCheckpointer)()
    identity = {"plan": "write-approval"}
    calls: list[int] = []

    def body(state: dict[str, Any]) -> dict[str, Any]:
        calls.append(state["index"])
        if state["index"] == ask_index:
            return {"approved": interrupt(state, {"index": ask_index})}
        return {"item": state["item"]}

    plan = Plan(
        "write-approval",
        "map",
        (Step("map", WRITES, body, fan_out=lambda state: ["a", "b", "c"]),),
        (Edge("map", END),),
    )
    paused = engine.run(plan, execute=True, checkpointer=cp, identity=identity)
    assert (paused.status, paused.interrupt) == (PAUSED, {"index": ask_index})
    assert calls == list(range(ask_index + 1))
    resumed = engine.run(
        plan, execute=True, checkpointer=cp, identity=identity, resume=True
    )
    assert resumed.status == COMPLETED
    expected: list[dict[str, Any]] = [{"item": "a"}, {"item": "b"}, {"item": "c"}]
    expected[ask_index] = {"approved": True}
    assert resumed.state == {"map": expected}
    assert calls == list(range(ask_index + 1)) + [0, 1, 2]


@pytest.mark.parametrize("routing", [False, True])
def test_save_failures_keep_the_original_errors_own_causes(
    engine: Runtime, *, routing: bool
) -> None:
    save_error = OSError("result save failed")
    save_cause = ValueError("underlying encoder failed")
    save_error.__cause__ = save_cause
    marker_error = OSError("marker save failed")
    marker_cause = LookupError("underlying marker failure")
    marker_error.__cause__ = marker_cause
    route_error = RuntimeError("route failed")
    route_cause = ValueError("underlying predicate failure")
    route_error.__cause__ = route_cause

    def reject(key: str, snapshot: dict[str, Any]) -> None:
        if snapshot.get("result_not_saved"):
            raise marker_error
        raise save_error

    class FailingSave(_RejectingCheckpointer):
        def save(self, key: str, snapshot: dict[str, Any]) -> None:
            reject(key, snapshot)

    cp = FailingSave()

    def route(state: dict[str, Any]) -> bool:
        if routing:
            raise route_error
        return True

    plan = Plan(
        "save-causes",
        "effect",
        (
            Step("effect", WRITES, lambda state: None),
            Step("tail", READ_ONLY, lambda state: None),
        ),
        (Edge("effect", "tail", when=route), Edge("tail", END)),
    )
    with pytest.raises(RuntimeError if routing else OSError) as raised:
        engine.run(plan, execute=True, checkpointer=cp, identity={})
    assert raised.value is (route_error if routing else save_error)
    assert route_error.__cause__ is route_cause
    assert save_error.__cause__ is save_cause
    assert marker_error.__cause__ is marker_cause
    chain: list[BaseException] = []
    error: BaseException | None = raised.value
    while error is not None:
        assert error not in chain
        chain.append(error)
        error = error.__cause__
    assert save_error in chain and marker_error in chain
