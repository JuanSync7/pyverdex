"""
title: Unit — the runtime contract, one suite over every engine
kind: tests
layer: backend
summary: Every contract case runs on each engine and states the result it expects, so the default engine is judged with nothing installed and the LangGraph adapter by the same words: an approval answer reaches only the step (and fan-out item) that asked, a crashed run and an old snapshot ask again, falsy fan-out results are kept, a revisited fan-out returns its latest results, a dry run saves its position, any step name but END runs, and a bad run key is refused before any step. The comparisons of the two engines skip without langgraph, or fail when KEEL_REQUIRED_EXTRAS names it.
"""

import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT))

from runtimes import (  # noqa: E402
    COMPLETED,
    END,
    MODEL_CALL,
    PAUSED,
    READ_ONLY,
    WRITES,
    Edge,
    FileCheckpointer,
    MemoryCheckpointer,
    Plan,
    Step,
    get_runtime,
    interrupt,
)

import optional_deps  # noqa: E402

pytestmark = pytest.mark.unit

ENGINES = ("inprocess", "langgraph")


def _installed(name):
    """*name*, once its package is there. The LangGraph engine is an optional
    extra (pip install -e '.[langgraph]'): its cases skip without it and the
    in-process ones still run."""
    if name == "langgraph":
        optional_deps.importorskip("langgraph", extra="langgraph")
    return name


@pytest.fixture(params=ENGINES)
def engine(request):
    """Each engine in turn, for a case that states the result it expects."""
    return _installed(request.param)


@pytest.fixture
def engines():
    """Both engines, for a case that compares one with the other."""
    return [_installed(name) for name in ENGINES]


# --- branching + dry-run guard ------------------------------------------------


def _branching(calls):
    def gate(s):
        calls.append("gate")
        return {"errors": s.get("inject_errors", 0)}

    def build(s):
        calls.append("build")
        return {"built": True}

    def report(s):
        calls.append("report")
        return {"gaps": ["a", "b"] if not s.get("errors") else []}

    def fill(s):
        calls.append("fill")
        return {"filled": len(s.get("gaps", []))}

    return Plan(
        "conf",
        "gate",
        (
            Step("gate", READ_ONLY, gate),
            Step("build", WRITES, build),
            Step("report", READ_ONLY, report),
            Step("fill", MODEL_CALL, fill),
        ),
        (
            Edge("gate", "build", when=lambda s: not s["errors"]),
            Edge("gate", "report"),
            Edge("build", "report"),
            Edge("report", "fill", when=lambda s: s.get("fix_gaps") and s.get("gaps")),
            Edge("report", END),
            Edge("fill", END),
        ),
    )


_SCENARIOS = [
    ("dry_fix", {"fix_gaps": True}, False),
    ("exec_fix", {"fix_gaps": True}, True),
    ("exec_dirty", {"inject_errors": 3, "fix_gaps": True}, True),
    ("exec_nofix", {}, True),
    ("dry_nofix", {}, False),
]


def _run(engine, init, execute):
    calls = []
    res = get_runtime(engine).run(_branching(calls), dict(init), execute=execute)
    trace = [(t.step, t.ran, t.skipped_reason) for t in res.trace]
    return res.state, trace, res.status, calls


@pytest.mark.parametrize(
    "label,init,execute", _SCENARIOS, ids=[s[0] for s in _SCENARIOS]
)
def test_branching_equivalence(engines, label, init, execute):
    a, b = (_run(name, init, execute) for name in engines)
    assert a == b  # state, trace, status, and which bodies ran — all identical


def test_dry_run_guard_holds_on_both_engines(engine):
    _, _, _, calls = _run(engine, {"fix_gaps": True}, execute=False)
    assert "build" not in calls and "fill" not in calls


# --- fan-out (map): same ordered result on both engines -----------------------


def _fan_plan():
    return Plan(
        "f",
        "src",
        (
            Step("src", READ_ONLY, lambda s: {}),
            Step(
                "sq",
                WRITES,
                lambda s: {"sq": s["item"] ** 2},
                fan_out=lambda s: s["nums"],
            ),
        ),
        (Edge("src", "sq"), Edge("sq", END)),
    )


def test_fan_out_equivalence_ordered(engines):
    nums = [3, 1, 4, 1, 5, 9, 2, 6]
    a, b = (
        get_runtime(name).run(_fan_plan(), {"nums": nums}, execute=True)
        for name in engines
    )
    # Write items execute in item order, so collection must preserve that order.
    assert a.state["sq"] == b.state["sq"] == [{"sq": n**2} for n in nums]
    assert [t.step for t in a.trace] == [t.step for t in b.trace] == ["src", "sq"]


# --- streaming: same events on both engines -----------------------------------


def test_streaming_equivalence(engines):
    out = {}
    for engine in engines:
        seen = []
        get_runtime(engine).run(
            _branching([]),
            {"fix_gaps": True},
            execute=True,
            on_event=lambda e, _seen=seen: _seen.append((e["step"], e["ran"])),
        )
        out[engine] = seen
    assert out["inprocess"] == out["langgraph"]


# --- durability: full run completes + clears on both --------------------------


def test_durable_run_equivalence(engine):
    def mk(k, v):
        return lambda s: {k: v}

    plan = Plan(
        "d",
        "s1",
        (
            Step("s1", WRITES, mk("a", 1)),
            Step("s2", WRITES, mk("b", 2)),
            Step("s3", WRITES, mk("c", 3)),
        ),
        (Edge("s1", "s2"), Edge("s2", "s3"), Edge("s3", END)),
    )
    cp = MemoryCheckpointer()
    res = get_runtime(engine).run(plan, {}, execute=True, checkpointer=cp, run_key="k")
    assert res.state == {"a": 1, "b": 2, "c": 3} and res.status == COMPLETED
    assert cp.load("k") is None


# --- human-in-the-loop: same pause payload, same resumed state ----------------


def _approval_plan():
    def ask(s):
        return {"approved": interrupt(s, {"q": "approve?", "gaps": s.get("gaps", [])})}

    return Plan(
        "h",
        "prep",
        (
            Step("prep", READ_ONLY, lambda s: {"gaps": ["g1", "g2"]}),
            Step("ask", MODEL_CALL, ask),
            Step("act", WRITES, lambda s: {"acted": s["approved"]}),
        ),
        (Edge("prep", "ask"), Edge("ask", "act"), Edge("act", END)),
    )


def test_human_in_the_loop_equivalence(engines):
    paused, resumed = {}, {}
    for engine in engines:
        cp = MemoryCheckpointer()
        p = get_runtime(engine).run(
            _approval_plan(),
            {},
            execute=True,
            checkpointer=cp,
            run_key="h",
            identity=_ASKED,
        )
        r = get_runtime(engine).run(
            _approval_plan(),
            {},
            execute=True,
            checkpointer=cp,
            run_key="h",
            resume="OK",
            identity=_ASKED,
        )
        paused[engine] = (p.status, p.interrupt)
        resumed[engine] = (r.status, r.state)
    assert (
        paused["inprocess"]
        == paused["langgraph"]
        == (PAUSED, {"q": "approve?", "gaps": ["g1", "g2"]})
    )
    assert resumed["inprocess"] == resumed["langgraph"]
    assert resumed["inprocess"][1]["approved"] == "OK"


# --- resume is bound to the request that made the snapshot, on both engines ---

_ASKED = {"root": "/a", "practice": "p1", "gate": "check-docs", "execute": True}


def _refusal(engine, saved, asked):
    """The ResumeRefused a resume under *asked* raises over a snapshot made
    for *saved* (None = no identity recorded; asked None = none named), and
    whether the snapshot survived it."""
    import runtimes

    cp = MemoryCheckpointer()
    extra = {} if saved is None else {"identity": saved}
    get_runtime(engine).run(
        _approval_plan(), {}, execute=True, checkpointer=cp, run_key="h", **extra
    )
    before = cp.load("h")
    extra = {} if asked is None else {"identity": asked}
    with pytest.raises(runtimes.ResumeRefused) as raised:
        get_runtime(engine).run(
            _approval_plan(),
            {},
            execute=True,
            checkpointer=cp,
            run_key="h",
            resume="OK",
            **extra,
        )
    return str(raised.value), cp.load("h") == before


@pytest.mark.parametrize(
    "saved, asked, field",
    [
        (_ASKED, dict(_ASKED, practice="p2"), "practice"),
        (_ASKED, dict(_ASKED, root="/b"), "root"),
        (_ASKED, dict(_ASKED, execute=False), "execute"),
        (None, _ASKED, "no request identity"),
        (_ASKED, None, "identity"),
    ],
    ids=["practice", "root", "execute", "old-snapshot", "unnamed"],
)
def test_resume_under_another_request_is_refused_alike_on_both_engines(
    engines, saved, asked, field
):
    messages = {}
    for engine in engines:
        message, kept = _refusal(engine, saved, asked)
        assert field in message and kept
        messages[engine] = message
    assert messages["inprocess"] == messages["langgraph"]


def test_resume_under_the_same_request_continues_on_both_engines(engine):
    cp = MemoryCheckpointer()
    get_runtime(engine).run(
        _approval_plan(),
        {},
        execute=True,
        checkpointer=cp,
        run_key="h",
        identity=_ASKED,
    )
    res = get_runtime(engine).run(
        _approval_plan(),
        {},
        execute=True,
        checkpointer=cp,
        run_key="h",
        resume="OK",
        identity=dict(_ASKED),
    )
    assert res.status == COMPLETED and res.state["acted"] == "OK"


# --- an approval answer reaches only the step that asked ----------------------


def _go(engine, plan, cp=None, state=None, **kw):
    """One executed run of *plan* under the request the resumes repeat."""
    kw.setdefault("execute", True)
    return get_runtime(engine).run(
        plan, state or {}, checkpointer=cp, identity=_ASKED, **kw
    )


def _approval_after(first, ask, fan_out=None):
    """Two steps, the second asking for approval."""
    return Plan(
        "h",
        "first",
        (Step("first", WRITES, first), Step("ask", MODEL_CALL, ask, fan_out=fan_out)),
        (Edge("first", "ask"), Edge("ask", END)),
    )


def _once_crashing(ask):
    """*ask*, whose first call dies before it asks anything."""
    calls = []

    def step(s):
        calls.append(1)
        if len(calls) == 1:
            raise RuntimeError("crash")
        return ask(s)

    return step


def _ask(s):
    return {"approved": interrupt(s, "approve?")}


@pytest.mark.parametrize("fan_out", [None, lambda s: ["x"]], ids=["plain", "fan-out"])
def test_a_resumed_crash_still_asks_for_the_approval(engine, fan_out):
    """The run died before the question was put, so the resume carries no
    answer to it: the step must ask, never go on with the resume's value."""
    cp = MemoryCheckpointer()
    plan = _approval_after(lambda s: {"a": 1}, _once_crashing(_ask), fan_out)
    with pytest.raises(RuntimeError, match="crash"):
        _go(engine, plan, cp)
    asked = _go(engine, plan, cp, resume=None)
    assert (asked.status, asked.interrupt) == (PAUSED, "approve?")
    done = _go(engine, plan, cp, resume="yes")
    assert done.status == COMPLETED
    want = {"approved": "yes"}
    assert done.state == (
        {"a": 1, **want} if fan_out is None else {"a": 1, "ask": [want]}
    )


def test_an_unused_answer_is_dropped_when_the_step_ends(engine):
    """A step that asks only while a condition holds can resume without
    asking: its answer must not approve the step after it."""
    cp, world = MemoryCheckpointer(), {"unsure": True}

    def maybe(s):
        if world["unsure"]:
            interrupt(s, "first?")

    plan = _approval_after(maybe, _ask)
    assert _go(engine, plan, cp).interrupt == "first?"
    world["unsure"] = False
    after = _go(engine, plan, cp, resume="yes to the first")
    assert (after.status, after.interrupt) == (PAUSED, "approve?")


def test_an_old_snapshot_that_records_no_question_asks_again(engine):
    cp = MemoryCheckpointer()
    plan = _approval_after(lambda s: {"a": 1}, _ask)
    _go(engine, plan, cp)
    known = ("cursor", "state", "trace", "identity")
    cp.save("run", {k: v for k, v in cp.load("run").items() if k in known})
    asked = _go(engine, plan, cp, resume="yes")
    assert (asked.status, asked.interrupt) == (PAUSED, "approve?")
    assert _go(engine, plan, cp, resume="yes").state["approved"] == "yes"


def test_a_later_visit_of_the_same_step_asks_again(engine):
    cp = MemoryCheckpointer()

    def ask(s):
        n = s.get("n", 0) + 1
        return {"n": n, "said": s.get("said", []) + [interrupt(s, "round %d?" % n)]}

    plan = Plan(
        "loop",
        "ask",
        (Step("ask", READ_ONLY, ask),),
        (Edge("ask", "ask", when=lambda s: s["n"] < 2), Edge("ask", END)),
    )
    assert _go(engine, plan, cp).interrupt == "round 1?"
    assert _go(engine, plan, cp, resume="a").interrupt == "round 2?"
    assert _go(engine, plan, cp, resume="b").state["said"] == ["a", "b"]


# --- approval inside a fan-out ------------------------------------------------


@pytest.mark.parametrize("asks_first", [True, False])
def test_a_fan_out_ends_at_its_lowest_item_that_did_not_finish(engine, asks_first):
    """One item asks and another fails: the lower one decides, whatever order
    a concurrent engine finished them in."""

    def body(s):
        if s["item"] == "ask":
            return interrupt(s, "approve?")
        raise ValueError("broken item")

    items = ["ask", "break"] if asks_first else ["break", "ask"]
    plan = _approval_after(lambda s: None, body, lambda s: items)
    if asks_first:
        assert _go(engine, plan).status == PAUSED
    else:
        with pytest.raises(ValueError, match="broken item"):
            _go(engine, plan)


# --- fan-out results ----------------------------------------------------------


@pytest.mark.parametrize("value", [0, False, "", None, {}, []])
def test_a_falsy_fan_out_result_is_kept_as_it_is(engine, value):
    plan = _approval_after(lambda s: None, lambda s: value, lambda s: [1, 2])
    got = _go(engine, plan).state["ask"]
    assert got == [value, value] and [type(v) for v in got] == [type(value)] * 2


def test_a_revisited_fan_out_returns_only_its_latest_results(engine):
    plan = Plan(
        "loop",
        "map",
        (
            Step("map", READ_ONLY, lambda s: s["item"], fan_out=lambda s: s["todo"]),
            Step("next", READ_ONLY, lambda s: {"todo": s["todo"][1:]}),
        ),
        (
            Edge("map", "next", when=lambda s: len(s["todo"]) > 1),
            Edge("map", END),
            Edge("next", "map"),
        ),
    )
    res = _go(engine, plan, state={"todo": [1, 2, 3]})
    assert res.state == {"todo": [3], "map": [3]}


def test_an_empty_fan_out_records_no_results(engine):
    plan = _approval_after(lambda s: None, lambda s: 1, lambda s: [])
    assert _go(engine, plan).state == {"ask": []}


# --- state: a step's own view of it -------------------------------------------


def test_a_step_that_edits_its_state_in_place_keeps_the_edit(engine):
    """The reference engine hands a step the run's own state, so an edit made
    without returning it lasts, a removed key included."""

    def edit(s):
        s["b"] = 2
        del s["a"]

    plan = _approval_after(edit, lambda s: {"keys": sorted(set(s) & {"a", "b"})})
    assert _go(engine, plan, state={"a": 1}).state == {"b": 2, "keys": ["b"]}


# --- step names ---------------------------------------------------------------

_NAMES = ["map__worker", "map__gather", "a:b", "a|b", "bag", "__start__", "a b"]


@pytest.mark.parametrize("name", _NAMES)
def test_a_step_may_have_any_name_beside_a_fan_out(engine, name):
    plan = Plan(
        "names",
        "map",
        (
            Step("map", READ_ONLY, lambda s: s["item"], fan_out=lambda s: [1]),
            Step(name, READ_ONLY, lambda s: {"ran": True}),
        ),
        (Edge("map", name), Edge(name, END)),
    )
    res = _go(engine, plan)
    assert res.state == {"map": [1], "ran": True}
    assert [t.step for t in res.trace] == ["map", name]


def test_a_plan_refuses_a_step_named_as_the_end():
    """An edge to that name ends the run, so the step could never run."""
    with pytest.raises(ValueError, match="__end__"):
        Plan("p", END, (Step(END, READ_ONLY, lambda s: None),), ())


def test_an_edge_to_no_step_is_the_same_error(engine):
    plan = Plan("p", "a", (Step("a", READ_ONLY, lambda s: None),), (Edge("a", "gone"),))
    with pytest.raises(KeyError, match="gone"):
        _go(engine, plan)


def _step(name, value=None):
    return Step(name, READ_ONLY, lambda s: {"ran": s.get("ran", []) + [value or name]})


@pytest.mark.parametrize(
    "steps, edges",
    [
        ((_step("a"),), (Edge("a", "gone", when=lambda s: False),)),
        ((_step("a"), _step("b")), (Edge("b", "gone"),)),
        ((_step("a"),), (Edge("a", END), Edge("a", "gone"))),
        ((_step("a"),), (Edge("gone", "a"),)),
        ((_step("a"),), (Edge("a", END), Edge(END, "a"))),
        ((_step("a"), _step("a", "second")), ()),
        ((_step("a"),), (Edge("a", ""),)),
    ],
    ids=[
        "to-no-step-untaken",
        "to-no-step-unreached",
        "to-no-step-after-the-end",
        "from-no-step",
        "from-the-end",
        "two-steps-of-one-name",
        "to-an-empty-name",
    ],
)
def test_wiring_the_run_never_reaches_does_not_stop_it(engine, steps, edges):
    res = _go(engine, Plan("p", "a", steps, edges))
    assert (res.status, res.state) == (COMPLETED, {"ran": ["a"]})
    assert [t.step for t in res.trace] == ["a"]


def test_an_edge_to_no_step_fails_after_the_step_before_it(engine):
    ran = []
    plan = Plan(
        "p", "a", (Step("a", READ_ONLY, lambda s: ran.append(1)),), (Edge("a", "gone"),)
    )
    with pytest.raises(KeyError, match="gone"):
        _go(engine, plan)
    assert ran == [1]


@pytest.mark.parametrize("entry", [END, ""])
def test_a_plan_that_starts_at_the_end_runs_no_step(engine, entry):
    res = _go(engine, Plan("p", entry, (_step("a"),), ()), state={"x": 1})
    assert (res.status, res.state, res.trace) == (COMPLETED, {"x": 1}, ())


# --- the saved position -------------------------------------------------------


class _Recording(MemoryCheckpointer):
    """A checkpointer that keeps every snapshot it was given."""

    def __init__(self):
        super().__init__()
        self.saves = []

    def save(self, key, snapshot):
        super().save(key, snapshot)
        self.saves.append(self.load(key))


@pytest.mark.parametrize("fan_out", [None, lambda s: [1]], ids=["plain", "fan-out"])
def test_a_skipped_step_saves_the_position_after_it(engine, fan_out):
    cp = _Recording()
    plan = Plan(
        "dry",
        "a",
        (
            Step("a", WRITES, lambda s: None, fan_out=fan_out),
            Step("b", WRITES, lambda s: None),
        ),
        (Edge("a", "b"), Edge("b", END)),
    )
    _go(engine, plan, cp, state={"k": 1}, execute=False)
    assert [(s["cursor"], s["state"], s["trace"]) for s in cp.saves] == [
        ("b", {"k": 1}, [["a", WRITES, False, "dry-run"]])
    ]


def test_a_run_key_the_checkpointer_refuses_stops_the_run_before_any_step(
    engine, tmp_path
):
    ran = []
    plan = _approval_after(ran.append, _ask)
    cp = FileCheckpointer(str(tmp_path / "ck"))
    with pytest.raises(ValueError, match="checkpoint key"):
        _go(engine, plan, cp, run_key="Not A Key")
    assert ran == []
