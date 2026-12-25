"""
title: Unit — the gated edit loop two agents share
kind: tests
layer: n/a
summary: The doc reviewer and the practice refactorer run one loop, agents/gated_edits.py. Its step names, their order and its state keys are pinned here, because the snapshot of a run in flight holds them; a snapshot written out by hand in that form resumes at its cursor, keeps what already landed and proposes only what is left. A snapshot the agent's own check refuses is kept and no step runs, and so is one another run is still working from. A reply nested past the depth limit declines the chunk in one agent and ends the run in the other, as each documents.
@covers agents/gated_edits.py
"""

import hashlib
import importlib
import json
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT))

from agents import gated_edits  # noqa: E402
from runtimes import (  # noqa: E402
    READ_ONLY,
    FileCheckpointer,
    MemoryCheckpointer,
    RunBusy,
    Step,
)

pytestmark = pytest.mark.unit

_IDENTITY = {"root": "here"}
# As a snapshot records it: the fields and the SHA-256 of their sorted JSON.
_RECORD = {
    "digest": hashlib.sha256(b'{"root":"here"}').hexdigest(),
    "fields": _IDENTITY,
}
_DEEP = "[" * 2000 + "0" + "]" * 2000


@pytest.mark.parametrize(
    ("agent", "gather"),
    [("doc_reviewer", ["review", "retrieve"]), ("practice_refactor", ["walk"])],
)
def test_both_agents_run_the_shared_loop_under_the_saved_step_names(agent, gather):
    brain = importlib.import_module("agents.%s._brain" % agent)
    plan = brain._plan(None)
    assert plan.name == agent and plan.entry == gather[0]
    assert [s.name for s in plan.steps] == [*gather, "baseline", "propose", "apply"]
    ready = {"execute": True, "baseline_green": True, "chunks": [1, 2], "cursor": 1}
    assert plan.next_from("baseline", ready) == "propose"
    assert plan.next_from("apply", ready) == "propose"
    for change in ({"execute": False}, {"cursor": 2}):
        assert plan.next_from("baseline", {**ready, **change}) == "__end__"
        assert plan.next_from("apply", {**ready, **change}) == "__end__"
    assert plan.next_from("baseline", {**ready, "baseline_green": False}) == "__end__"


def test_the_agents_differ_only_on_a_reply_nested_too_deeply():
    doc = importlib.import_module("agents.doc_reviewer._brain")
    practice = importlib.import_module("agents.practice_refactor._brain")
    good = '```json\n{"edits": [{"file": "a"}]}\n```'
    assert doc._parse_spec(good) == {"edits": [{"file": "a"}]}
    assert practice._parse_spec(good, "p") == {
        "edits": [{"file": "a"}],
        "practice": "p",
    }
    for reply in ("no", "[]", '{"edits": []}', '{"edits": [1], "gate": "none"}'):
        assert doc._parse_spec(reply) is None
        assert practice._parse_spec(reply, "p") is None
    assert doc._parse_spec(_DEEP) is None
    with pytest.raises(practice.WalkRefused, match="nested too deeply"):
        practice._parse_spec(_DEEP, "p")


def test_a_declined_chunk_is_named_apart_from_a_proposed_one():
    """A resumed run reads its pairs back from JSON, so a list stands where a
    tuple was saved; a chunk with a spec adds nothing."""
    chunks = [{"node_id": "a", "path": "a.py"}, {"path": "b.py"}]
    state = {"chunks": chunks, "cursor": 0, "declined": [["old", "old.py"]]}
    spec = {"edits": [1]}
    kept = gated_edits.proposed(state, spec, chunk_key="node_id")
    assert kept == {"spec": spec, "declined": (["old", "old.py"],)}
    first = gated_edits.proposed({"chunks": chunks, "cursor": 0}, None, chunk_key="id")
    assert first == {"spec": None, "declined": (("", "a.py"),)}
    state = {**state, "cursor": 1, "declined": (("a", "a.py"),)}
    second = gated_edits.proposed(state, None, chunk_key="node_id")
    assert second["declined"] == (("a", "a.py"), ("", "b.py"))


def _applying(report):
    calls = []

    def run(args, stdin=None, *, root):
        calls.append((args[args.index("--allow") + 1], json.loads(stdin), root))
        return 0, json.dumps(report), ""

    return run, calls


@pytest.mark.parametrize("landed", ["applied", "refactored"])
def test_apply_records_the_files_or_the_skipped_chunk(landed):
    state = {
        "root": "/r",
        "gate": "check",
        "chunks": [{"id": "one", "path": "a.md"}],
        "cursor": 0,
        "spec": {"edits": [1]},
        landed: ["earlier.md"],
    }
    run, calls = _applying({"applied": True, "files": ["a.md"], "recovered": []})
    done = gated_edits.apply(state, run, landed=landed, chunk_key="id")
    assert done == {
        "cursor": 1,
        "spec": None,
        landed: ("earlier.md", "a.md"),
        "skipped": (),
    }
    assert calls == [("a.md", {"edits": [1]}, "/r")]
    run, _calls = _applying({"applied": False, "recovered": []})
    red = gated_edits.apply(state, run, landed=landed, chunk_key="id")
    assert red[landed] == ("earlier.md",) and red["skipped"] == ("one",)
    run, calls = _applying({})
    declined = gated_edits.apply(
        {**state, "spec": None}, run, landed=landed, chunk_key="id"
    )
    assert declined["skipped"] == ("one",) and calls == []


def _resume(store, proposed, check_saved):
    def propose(state):
        proposed.append(state["chunks"][state["cursor"]]["id"])
        return {"spec": {"edits": [1]}}

    run, _calls = _applying({"applied": True, "files": ["new.md"], "recovered": []})
    plan = gated_edits.loop_plan(
        "a_loop",
        (Step("review", READ_ONLY, lambda state: pytest.fail("ran again")),),
        baseline=lambda state: pytest.fail("ran again"),
        propose=propose,
        apply=lambda state: gated_edits.apply(
            state, run, landed="applied", chunk_key="id"
        ),
    )
    return gated_edits.run_loop(
        plan,
        {"root": "/r", "execute": True, "model": "m"},
        identity=_IDENTITY,
        runtime=None,
        checkpointer=store,
        run_key="job",
        max_model_calls=1,
        check_saved=check_saved,
    )


def _saved_run(store=None):
    store = store or MemoryCheckpointer()
    store.save(
        "job",
        {
            "cursor": "propose",
            "state": {
                "root": "/r",
                "gate": "check",
                "execute": True,
                "model": "m",
                "baseline_green": True,
                "chunks": [{"id": "one", "path": "1"}, {"id": "two", "path": "2"}],
                "cursor": 1,
                "applied": ["old.md"],
                "skipped": [],
            },
            "trace": [],
            "identity": _RECORD,
        },
    )
    return store


def test_a_run_in_flight_resumes_at_its_cursor():
    store, proposed, checked = _saved_run(), [], []
    state = _resume(store, proposed, lambda saved, where: checked.append(where))
    assert proposed == ["two"], "an accepted chunk is not proposed again"
    assert state["applied"] == ("old.md", "new.md") and state["cursor"] == 2
    assert checked == [store.where("job")]
    assert store.load("job") is None


def test_a_saved_run_the_agent_refuses_is_kept_and_runs_no_step():
    store, proposed = _saved_run(), []
    before = store.load("job")

    def refuse(_saved, _where):
        raise ValueError("another request")

    with pytest.raises(ValueError, match="another request"):
        _resume(store, proposed, refuse)
    assert proposed == [] and store.load("job") == before


def test_a_second_run_does_not_resume_the_first_ones_work(tmp_path):
    """Both once read the snapshot the first had just written, so the second
    proposed and applied the first one's chunks beside it."""
    store = _saved_run(FileCheckpointer(str(tmp_path)))
    proposed, refusals = [], []

    def second_run_starts(_saved, _where):
        other = FileCheckpointer(str(tmp_path))
        with pytest.raises(RunBusy) as raised:
            _resume(other, proposed, lambda saved, where: pytest.fail("read it"))
        refusals.append(raised.value.parts)

    state = _resume(store, proposed, second_run_starts)
    assert len(refusals) == 1 and proposed == ["two"]
    assert state["applied"] == ("old.md", "new.md")
