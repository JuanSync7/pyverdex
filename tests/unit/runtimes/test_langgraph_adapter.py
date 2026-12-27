"""
title: Unit — compiled runtime callbacks
kind: tests
layer: backend
summary: Exercises the adapter's real node callbacks without the optional graph runner: pause causes survive, each fan-out visit starts fresh, returned exceptions remain values, and write bodies run in order only through the first pause or error.
"""

import importlib
import sys
from pathlib import Path
from types import ModuleType, SimpleNamespace
from typing import Any, Callable, cast

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT))

from runtimes import (  # noqa: E402
    END,
    MODEL_CALL,
    READ_ONLY,
    WRITES,
    Edge,
    Pause,
    Plan,
    Step,
    get_runtime,
    interrupt,
)
from runtimes.langgraph_adapter import _concat  # noqa: E402

import optional_deps  # noqa: E402

pytestmark = pytest.mark.unit

# No `importorskip("langgraph")` on purpose: the adapter imports LangGraph
# lazily inside `run()`, and the node wrapper exercised here is pure Python.
# This test must therefore hold on a default install too.

_PAYLOAD = {"q": "approve?", "gaps": ["g1"]}


@pytest.mark.parametrize("fan_out", [False, True], ids=["ordinary", "fan-out"])
@pytest.mark.parametrize("cap", [1, 3])
@pytest.mark.parametrize("over", [False, True], ids=["at-cap", "over-cap"])
def test_recursion_limit_leaves_the_plan_cap_in_control(
    monkeypatch: pytest.MonkeyPatch, *, fan_out: bool, cap: int, over: bool
) -> None:
    optional_deps.importorskip("langgraph", extra="langgraph")
    graph_api = importlib.import_module("langgraph.graph")
    compile_graph = graph_api.StateGraph.compile
    limits: list[int] = []

    def checked_compile(builder: Any, *args: Any, **kwargs: Any) -> Any:
        compiled = compile_graph(builder, *args, **kwargs)

        def invoke(state: dict[str, Any], *, config: dict[str, Any]) -> Any:
            limit = config.get("recursion_limit")
            assert isinstance(limit, int), "pass an explicit recursion_limit"
            # A nonempty fan-out visits dispatch, worker and gather. The next
            # dispatch must be allowed to report the Plan cap before the library.
            assert limit >= cap * (3 if fan_out else 1) + 1
            limits.append(limit)
            return compiled.invoke(state, config=config)

        return SimpleNamespace(invoke=invoke)

    monkeypatch.setattr(graph_api.StateGraph, "compile", checked_compile)
    events: list[dict[str, Any]] = []
    plan = Plan(
        "recursion-budget",
        "visit",
        (
            Step(
                "visit",
                READ_ONLY,
                lambda state: {"done": True},
                fan_out=(lambda state: ["a", "b"]) if fan_out else None,
            ),
        ),
        (
            Edge("visit", "visit", when=lambda state: len(events) < cap + int(over)),
            Edge("visit", END),
        ),
    )
    runtime = get_runtime("langgraph", max_steps=cap)
    if over:
        with pytest.raises(
            RuntimeError,
            match="recursion-budget.*exceeded %d steps.*runtimes.max_steps" % cap,
        ):
            runtime.run(plan, on_event=events.append)
    else:
        result = runtime.run(plan, on_event=events.append)
        assert len(result.trace) == cap
    assert len(limits) == 1
    assert len(events) == cap


def test_the_recursion_limit_grows_with_a_large_plan_cap(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A fan-out visit costs three library steps, so the limit covers all three."""
    optional_deps.importorskip("langgraph", extra="langgraph")
    graph_api = importlib.import_module("langgraph.graph")
    limits: list[int] = []

    def compile_stub(builder: Any) -> Any:
        def invoke(state: dict[str, Any], *, config: dict[str, Any]) -> Any:
            limits.append(config["recursion_limit"])
            return state

        return SimpleNamespace(invoke=invoke)

    monkeypatch.setattr(graph_api.StateGraph, "compile", compile_stub)
    plan = Plan("wide", "one", (Step("one", READ_ONLY, dict),), (Edge("one", END),))
    cap = 100_000
    get_runtime("langgraph", max_steps=cap).run(plan)
    assert limits[0] > 3 * cap


def test_a_small_plan_cap_does_not_limit_a_graph_a_step_runs() -> None:
    """A step may drive its own graph; the plan cap counts plan steps only."""
    optional_deps.importorskip("langgraph", extra="langgraph")
    graph_api = importlib.import_module("langgraph.graph")
    visits = 40

    def count(state: dict[str, Any]) -> dict[str, Any]:
        builder = graph_api.StateGraph(dict)
        builder.add_node("add", lambda inner: {"n": inner["n"] + 1})
        builder.set_entry_point("add")
        builder.add_conditional_edges(
            "add", lambda inner: "add" if inner["n"] < visits else graph_api.END
        )
        return {"n": builder.compile().invoke({"n": 0})["n"]}

    plan = Plan(
        "nested", "count", (Step("count", READ_ONLY, count),), (Edge("count", END),)
    )
    result = get_runtime("langgraph", max_steps=1).run(plan)
    assert result.state["n"] == visits


def _fire_pause_node() -> tuple[Exception, dict[str, Any]]:
    """Drive the adapter's node wrapper through a human-in-the-loop pause.

    Returns ``(raised, holder)``. The pause -> internal-signal conversion is the
    one `raise` inside an `except` clause in this adapter, and it is unreachable
    from `Runtime.run` (the signal is always swallowed into a PAUSED RunResult),
    so the wrapper is driven directly — via the *public* runtime object.
    """
    holder: dict[str, Any] = {}
    step = Step(
        name="ask", effect=READ_ONLY, run=lambda state: interrupt(state, _PAYLOAD)
    )
    node = cast(Any, get_runtime("langgraph"))._node(
        None, step, None, "run", None, {"has": False, "value": None}, holder, {}
    )
    with pytest.raises(Exception) as excinfo:  # noqa: PT011 - signal type is private
        node({"bag": {"_execute": True}})
    return excinfo.value, holder


def test_the_pause_signal_keeps_the_pause_as_its_explicit_cause() -> None:
    """`raise ... from p`: the Pause that triggered the abort stays attached.

    Without it the signal escaping (holder never set — the bug path this
    diagnostic exists for) reaches the operator stripped of the step that
    paused, which is exactly what the `exception-chaining` practice forbids.
    """
    raised, _ = _fire_pause_node()
    assert isinstance(raised.__cause__, Pause), (
        "the adapter's pause signal dropped its cause: __cause__=%r "
        "(exception-chaining is a gate-tier practice; use `raise ... from p`)"
        % (raised.__cause__,)
    )
    assert raised.__cause__.payload == _PAYLOAD


def test_the_pause_signal_still_hands_the_pause_to_the_caller() -> None:
    """Non-regression: chaining must not disturb the PAUSED hand-off."""
    _, holder = _fire_pause_node()
    assert holder["paused"] is True
    assert holder["payload"] == _PAYLOAD
    assert holder["cursor"] == "ask"


@pytest.fixture
def fan_nodes(monkeypatch: pytest.MonkeyPatch) -> Any:
    """Capture the adapter's real node callables without the optional graph runner."""
    module = ModuleType("langgraph.types")
    monkeypatch.setattr(
        module, "Send", lambda name, state: (name, state), raising=False
    )
    monkeypatch.setitem(sys.modules, "langgraph.types", module)
    nodes: dict[str, Any] = {}

    def add_route(name: str, route: Any, *_: Any) -> None:
        def dispatch_and_route(state: dict[str, Any]) -> Any:
            state.update(nodes[name](state))
            return route(state)

        nodes["route"] = dispatch_and_route

    builder = SimpleNamespace(
        add_node=lambda name, node: nodes.__setitem__(name, node),
        add_conditional_edges=add_route,
        add_edge=lambda *args: None,
    )

    def compile_step(
        step: Step,
        resume_box: dict[str, Any] | None = None,
        holder: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        plan = Plan("fan", step.name, (step,), (Edge(step.name, END),))
        cast(Any, get_runtime("langgraph"))._add_fan_out(
            builder,
            plan,
            step,
            "_step_0",
            None,
            "run",
            None,
            {"has": False, "value": None} if resume_box is None else resume_box,
            {} if holder is None else holder,
            {},
        )
        for suffix in ("", "__worker", "__gather"):
            nodes[step.name + suffix] = nodes["_step_0" + suffix]
        return nodes

    return compile_step


def test_fan_out_visits_keep_only_their_own_results(fan_nodes: Any) -> None:
    concat = cast(Callable[[Any, Any], list[Any]], _concat)
    step = Step("map", READ_ONLY, lambda state: state["item"], fan_out=lambda state: [])
    nodes = fan_nodes(step)
    state: dict[str, Any] = {"bag": {}, "collect": []}
    for items in ([{"old": True}], [], [None, {}, {"new": True}]):
        dispatch = nodes["map"](state)
        if "collect" in dispatch:
            state["collect"] = concat(state["collect"], dispatch["collect"])
        for index, item in enumerate(items):
            update = nodes["map__worker"]({"bag": {"item": item, "index": index}})
            state["collect"] = concat(state["collect"], update["collect"])
        state["bag"].update(nodes["map__gather"](state)["bag"])
        assert state["bag"]["map"] == items


def test_only_writes_items_share_one_worker(fan_nodes: Any) -> None:
    """A pause can stop later writes only when one worker holds every item."""
    sent = {}
    for effect in (WRITES, MODEL_CALL):
        step = Step("map", effect, lambda state: None, fan_out=lambda state: [7, 8, 9])
        nodes = fan_nodes(step)
        sent[effect] = nodes["route"]({"bag": {"_execute": True}, "collect": []})
    assert [state["items"] for _, state in sent[WRITES]] == [[7, 8, 9]]
    assert [state["bag"]["item"] for _, state in sent[MODEL_CALL]] == [7, 8, 9]


def test_fan_out_worker_has_a_runtime_interrupt_hook(fan_nodes: Any) -> None:
    step = Step(
        "ask",
        READ_ONLY,
        lambda state: {"approved": interrupt(state, _PAYLOAD)},
        fan_out=lambda state: ["item"],
    )
    nodes = fan_nodes(step)
    update = nodes["ask__worker"]({"bag": {"item": "item", "index": 0}})
    paused = update["collect"][0][2].error
    assert isinstance(paused, Pause)
    assert paused.payload == _PAYLOAD


@pytest.mark.parametrize("effect", [READ_ONLY, MODEL_CALL, WRITES])
def test_fan_out_items_have_the_same_pause_and_resume_hook(
    fan_nodes: Any, effect: str
) -> None:
    holder: dict[str, Any] = {}
    resume_box: dict[str, Any] = {"has": False, "value": None}
    answers: list[Any] = []
    calls: list[int] = []

    def items(state: dict[str, Any]) -> list[str]:
        answers.append(interrupt(state, _PAYLOAD))
        return ["b", "a"]

    def body(state: dict[str, Any]) -> dict[str, Any]:
        calls.append(state["index"])
        return {"item": state["item"]}

    nodes = fan_nodes(
        Step("map", effect, body, fan_out=items), resume_box=resume_box, holder=holder
    )
    bag = {"_execute": True, "kept": True, "_trace": [["seed", READ_ONLY, True, ""]]}
    with pytest.raises(Exception) as raised:  # noqa: PT011 -- signal type is private
        nodes["route"]({"bag": bag})
    assert isinstance(raised.value.__cause__, Pause)
    assert raised.value.__cause__.payload == _PAYLOAD
    assert holder == {
        "steps": 1,
        "paused": True,
        "payload": _PAYLOAD,
        "cursor": "map",
        "state": {"kept": True},
        "trace": [["seed", READ_ONLY, True, ""]],
    }
    assert "_interrupt" not in bag
    assert answers == calls == []

    resume_box.update(has=True, value=False)
    sends = nodes["route"]({"bag": bag})
    collected = []
    for _, state in sends:
        collected.extend(nodes["map__worker"](state)["collect"])
    result = nodes["map__gather"]({"bag": bag, "collect": collected})
    assert result["bag"]["map"] == [{"item": "b"}, {"item": "a"}]
    assert answers == [False]
    assert calls == [0, 1]
    assert resume_box["has"] is False
    assert "_interrupt" not in bag


@pytest.mark.parametrize("second_pause", ["items", "body"])
def test_fan_out_items_answer_is_not_reused_for_another_interrupt(
    fan_nodes: Any, second_pause: str
) -> None:
    holder: dict[str, Any] = {}
    answers: list[Any] = []

    def items(state: dict[str, Any]) -> list[str]:
        answers.append(interrupt(state, _PAYLOAD))
        if second_pause == "items":
            interrupt(state, {"where": "items"})
        return ["a"]

    step = Step(
        "map",
        READ_ONLY,
        lambda state: interrupt(state, {"where": "body"}),
        fan_out=items,
    )
    nodes = fan_nodes(step, resume_box={"has": True, "value": None}, holder=holder)
    state: dict[str, Any] = {"bag": {"kept": True}}
    with pytest.raises(Exception) as raised:  # noqa: PT011 -- signal type is private
        sends = nodes["route"](state)
        state["collect"] = nodes["map__worker"](sends[0][1])["collect"]
        nodes["map__gather"](state)
    assert isinstance(raised.value.__cause__, Pause)
    assert raised.value.__cause__.payload == {"where": second_pause}
    assert holder["payload"] == {"where": second_pause}
    assert holder["cursor"] == "map"
    assert holder["state"] == {"kept": True}
    assert holder["trace"] == []
    assert answers == [None]


@pytest.mark.parametrize("effect", [READ_ONLY, MODEL_CALL, WRITES])
@pytest.mark.parametrize("outcome", ["complete", "pause", "error"])
def test_items_publish_a_copy_without_changing_the_engine_bag(
    fan_nodes: Any, effect: str, outcome: str
) -> None:
    holder: dict[str, Any] = {}
    error = ValueError("selection failed")

    def items(state: dict[str, Any]) -> list[int]:
        state["prep"] = 10
        if outcome == "pause":
            interrupt(state, {"prep": state["prep"]})
        if outcome == "error":
            raise error
        return [1, 2]

    nodes = fan_nodes(
        Step("map", effect, lambda state: state["prep"], fan_out=items), holder=holder
    )
    bag: dict[str, Any] = {"_execute": True}
    state: dict[str, Any] = {"bag": bag}
    if outcome == "complete":
        sends = nodes["route"](state)
        assert all("_interrupt" not in sent["bag"] for _, sent in sends)
        state["collect"] = [
            row for _, sent in sends for row in nodes["map__worker"](sent)["collect"]
        ]
        assert nodes["map__gather"](state)["bag"]["map"] == [10, 10]
        assert state["bag"] == {"_execute": True, "_trace": [], "prep": 10}
        assert holder == {"steps": 1}
    elif outcome == "error":
        with pytest.raises(ValueError, match="selection failed") as raised:
            nodes["route"](state)
        assert raised.value is error
        assert holder == {"steps": 1}
    else:
        with pytest.raises(Exception) as paused:  # noqa: PT011 -- signal type is private
            nodes["route"](state)
        assert isinstance(paused.value.__cause__, Pause)
        assert holder == {
            "steps": 1,
            "paused": True,
            "payload": {"prep": 10},
            "cursor": "map",
            "state": {"prep": 10},
            "trace": [],
        }
    assert bag == {"_execute": True}


@pytest.mark.parametrize("effect", [MODEL_CALL, WRITES])
def test_fan_out_dry_run_does_not_evaluate_interrupting_items(
    fan_nodes: Any, effect: str
) -> None:
    calls: list[str] = []

    def items(state: dict[str, Any]) -> list[str]:
        calls.append("items")
        interrupt(state, _PAYLOAD)
        return ["a"]

    step = Step("map", effect, lambda state: calls.append("body"), fan_out=items)
    nodes = fan_nodes(step)
    state: dict[str, Any] = {"bag": {}, "collect": []}
    assert nodes["route"](state) == "_step_0__gather"
    assert nodes["map__gather"](state)["bag"]["_trace"] == [
        ["map", effect, False, "dry-run"]
    ]
    assert calls == []


def test_fan_out_gather_pauses_at_the_first_item_without_committing(
    fan_nodes: Any,
) -> None:
    holder: dict[str, Any] = {}
    step = Step(
        "ask",
        READ_ONLY,
        lambda state: interrupt(state, {"index": state["index"]}),
        fan_out=lambda state: [],
    )
    nodes = fan_nodes(step, holder=holder)
    first = nodes["ask__worker"]({"bag": {"index": 0}})["collect"][0][2]
    last = nodes["ask__worker"]({"bag": {"index": 2}})["collect"][0][2]
    with pytest.raises(Exception) as raised:  # noqa: PT011 -- signal type is private
        nodes["ask__gather"](
            {
                "bag": {"kept": True, "_trace": []},
                "collect": [["ask", 2, last], ["ask", 1, {}], ["ask", 0, first]],
            }
        )
    assert raised.value.__cause__ is first.error
    assert holder == {
        "paused": True,
        "payload": {"index": 0},
        "cursor": "ask",
        "state": {"kept": True},
        "trace": [],
    }


def test_fan_out_resume_consumes_one_answer_in_item_order(fan_nodes: Any) -> None:
    step = Step(
        "ask",
        READ_ONLY,
        lambda state: {"approved": interrupt(state, {"index": state["index"]})},
        fan_out=lambda state: ["a", "b"],
    )
    nodes = fan_nodes(step, resume_box={"has": True, "value": False})
    first = nodes["ask__worker"]({"bag": {"item": "a", "index": 0}})
    second = nodes["ask__worker"]({"bag": {"item": "b", "index": 1}})
    assert first["collect"][0][2] == {"approved": False}
    assert isinstance(second["collect"][0][2].error, Pause)
    assert second["collect"][0][2].error.payload == {"index": 1}


@pytest.mark.parametrize("effect", [READ_ONLY, MODEL_CALL, WRITES])
@pytest.mark.parametrize(
    "value", [ValueError("returned value"), cast(Any, Pause)(_PAYLOAD)]
)
def test_fan_out_keeps_returned_exceptions_as_values(
    fan_nodes: Any, effect: str, value: Exception
) -> None:
    calls: list[int] = []
    returned: dict[int, Any] = {}

    def body(state: dict[str, Any]) -> Any:
        calls.append(state["index"])
        returned[state["index"]] = state["item"]
        return state["item"]

    items = [value, {"later": True}]
    step = Step("map", effect, body, fan_out=lambda state: items)
    holder: dict[str, Any] = {}
    nodes = fan_nodes(step, holder=holder)
    bag = {"_execute": True}
    if effect == WRITES:
        collected = nodes["map__worker"]({"bag": bag, "items": items})["collect"]
    else:
        collected = [
            nodes["map__worker"]({"bag": {**bag, "index": index, "item": item}})[
                "collect"
            ][0]
            for index, item in enumerate(items)
        ]
    result = nodes["map__gather"]({"bag": bag, "collect": collected})
    assert result["bag"]["map"] == [returned[index] for index in range(2)]
    assert result["bag"]["map"][0] is returned[0]
    assert type(returned[0]) is type(value)
    assert returned[0].args == value.args
    assert result["bag"]["map"][1] == items[1]
    assert calls == [0, 1]
    assert holder == {}


@pytest.mark.parametrize(
    ("outcome", "stop_index"),
    [
        ("complete", 2),
        *[(kind, index) for kind in ("pause", "error") for index in range(3)],
    ],
)
def test_writes_worker_runs_items_in_order_and_stops_at_the_first_failure(
    fan_nodes: Any, outcome: str, stop_index: int
) -> None:
    items = ["c", "a", "b"]
    calls: list[tuple[int, str]] = []
    error = ValueError("item failed")
    holder: dict[str, Any] = {}

    def body(state: dict[str, Any]) -> dict[str, Any]:
        calls.append((state["index"], state["item"]))
        if state["index"] == stop_index:
            if outcome == "pause":
                interrupt(state, _PAYLOAD)
            if outcome == "error":
                raise error
        return {"item": state["item"]}

    nodes = fan_nodes(
        Step("map", WRITES, body, fan_out=lambda state: items), holder=holder
    )
    state: dict[str, Any] = {
        "bag": {"_execute": True, "kept": True},
        "items": items,
    }
    state.update(nodes["map__worker"](state))
    assert calls == list(enumerate(items))[: stop_index + 1]
    assert [row[1] for row in state["collect"]] == list(range(stop_index + 1))
    if outcome == "complete":
        result = nodes["map__gather"](state)
        assert result["bag"]["map"] == [{"item": item} for item in items]
        assert holder == {}
    elif outcome == "error":
        with pytest.raises(ValueError, match="item failed") as raised:
            nodes["map__gather"](state)
        assert raised.value is error
        assert holder == {}
    else:
        with pytest.raises(Exception) as paused:  # noqa: PT011 -- signal type is private
            nodes["map__gather"](state)
        assert isinstance(paused.value.__cause__, Pause)
        assert holder == {
            "paused": True,
            "payload": _PAYLOAD,
            "cursor": "map",
            "state": {"kept": True},
            "trace": [],
        }
