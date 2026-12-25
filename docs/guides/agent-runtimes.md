---
schema: keel-doc/1
title: Agent runtimes (Plan + Runtime; LangGraph as one engine)
kind: doc
form: guide
layer: backend
status: template
owner: TBD
tags: [agents, runtime, control-flow, langgraph, determinism, guide]
summary: How to declare an agent's control flow as a neutral Plan, run it on the default engine, and opt into LangGraph as one adapter.
id: docs-guides-agent-runtimes
created: 2026-06-22
updated: 2026-12-25
visibility: internal
canonical: true
---

# Agent runtimes

An agent's *policy* is what it decides; its *control flow* is the order its
steps run in. This template keeps control flow a **neutral concept** — a
`Plan` executed by a `Runtime` — so the execution engine is one interchangeable
adapter, exactly like a model provider behind [`models/`](../../models/README.md)
(see CONVENTIONS §16 for the rule, ADR-K-0003 for the decision).

## The model

- **`Step`** — one node: a `name`, an `effect`, and a `run(state) -> dict|None`
  callable. The `effect` reuses the `tool_effect` vocabulary (CONVENTIONS §10):
  `read-only`, `writes`, or `model-call`.
- **`Edge`** — a transition `src -> dst`, optionally guarded by a pure
  `when(state) -> bool` predicate. From a node, the **first** matching outgoing
  edge is followed; an edge to `END` ends the run.
- **`Plan`** — `name`, `entry`, the `steps`, and the `edges`. The agent's
  flowchart as inspectable data.
- **`Runtime`** — executes a Plan: `run(plan, state, *, execute=False)`.

### The one rule that buys determinism

A `writes` or `model-call` step is **skipped — its `run` is never called** —
unless the run is authorized with `execute=True`. This dry-run effect-guard
lives in the runtime, in one place, instead of being copy-pasted as
`if execute:` across every agent. Read-only steps always run, so a report or a
retrieval populates its result even in a dry run.

## Declare a plan

```python
from runtimes import Plan, Step, Edge, END, READ_ONLY, WRITES, MODEL_CALL, get_runtime

def _gate(s):   return {"errors": _run_checker()}
def _build(s):  _rebuild_index(); return None
def _report(s): return {"gaps": _find_gaps()}
def _fill(s):   return {"filled": _fill_gaps(s["gaps"])}

PLAN = Plan(
    name="enforce", entry="gate",
    steps=(Step("gate",  READ_ONLY,  _gate),
           Step("build", WRITES,     _build),
           Step("report", READ_ONLY, _report),
           Step("fill",  MODEL_CALL, _fill)),
    edges=(Edge("gate", "build", when=lambda s: not s["errors"]),  # clean -> rebuild
           Edge("gate", "report"),                                 # dirty -> skip build
           Edge("build", "report"),
           Edge("report", "fill", when=lambda s: s.get("gaps")),
           Edge("report", END),
           Edge("fill", END)),
)

report = get_runtime().run(PLAN, {}, execute=False)   # default engine, dry-run
```

The branch predicates (`when=...`) are named, pure functions in place of
inline `if execute and not errors` conjunctions, so the plan reads as a
transition table.

### State updates and isolation

An ordinary step may add, replace or delete state keys in place, or mutate a
nested value such as a list.
The runtime merges the returned dict over that mutated state, so a returned
key takes precedence over an in-place write to the same key.
Returning `None` or an empty dict preserves the in-place writes.
A pause preserves the writes made before `interrupt`; resume restarts the step
with that saved state, so repeated nested mutations must be intentional.
An error propagates without publishing a new checkpoint of the failed step.
Run entry shallow-copies the supplied dict; nested writes in ordinary steps
can therefore affect the caller's objects even when the step raises.
The keys `_interrupt`, `_execute` and `_trace` belong to the engine.
Both engines refuse initial or restored state containing one with `ValueError`
before executing a step.
Writing or clearing these keys inside a step cannot change the run's execute
flag, trace or the interrupt hook installed for the next step.

A fan-out items function writes to shared state under the same rules.
Each fan-out body receives a deep copy of that state and its item.
Both engines copy every state/item pair before invoking the first body.
A copy failure therefore spends no body calls, for any effect kind.
An item that aliases shared state is rebound to the same copy.
Bodies see public state, `item`, `index` and the `_interrupt` hook;
the engine's `_execute` and `_trace` keys stay outside each copy.
Local writes in a body, including nested mutations, never reach shared state
or another body, whether the body completes, raises or pauses.
The collector stores only the body's returned value, including `None`, under
the step name in item order.
To reduce the results, put a normal step after the map and update state there;
`Step` has no separate reduce callback.
Shared state and items passed to map bodies must support `deepcopy`.

Conditional edge predicates choose a route.
`Plan.next_from` copies state without engine keys and discards predicate writes.
It deep-copies each value where possible; a value that cannot be copied is shared,
so changes made inside that value are not undone.
It never compares values to detect mutations.
Copied values need not be identical (`is`) to objects outside state;
compare their values with `==` instead.
A predicate interrupt raises `RuntimeError`; other predicate errors propagate.
Put approvals and state writes in ordinary steps before the edge.
The parametrized matrix in `tests/unit/runtimes/test_runtime_contract.py`
covers these forms on each engine, including dry runs, errors and pauses.

A pause snapshot records `paused_step`, including pauses in fan-out selection.
Only that step can consume the resume answer, and any unused answer is discarded
when the step ends.
Crash snapshots and older snapshots without this record ask for approval again.
Steps skipped by a dry run save the next cursor and their skipped trace entry,
so resuming with execution enabled does not rerun them.
Resuming a paused `writes` or `model-call` step requires `execute=True`;
both engines refuse a resume without it before any step or predicate runs,
naming the paused step and keeping its snapshot for an authorized resume.
A paused `read-only` step can resume without `execute=True`.
If an outgoing predicate raises, both engines save the completed step's state
and trace with `step_done`.
Resume checks that the finished step exists in the plan, then retries routing
from that result without rerunning the step or consuming the resume answer.
An unknown finished step raises `KeyError` and keeps the snapshot.
If any save after an authorized `writes` or `model-call` step fails, both engines
try to replace the checkpoint with a marker holding `result_not_saved`, the
finished step, and the state and trace this run last saved.
A run that has saved or resumed nothing puts its initial state in the marker.
Resume refuses this marker before any step or predicate runs and keeps it.
The refusal names the finished step and directs the caller to inspect what it
wrote or spent. Clearing the checkpoint starts again from the first step, which
repeats the earlier steps too.
For a `read-only` step, a failed save leaves the previous snapshot intact.
The original error is raised with the save failures in its cause chain.
If saving the marker also fails, the old snapshot remains.
An interrupt during a save propagates directly, without clearing progress.
Each predicate reached in edge order is evaluated once per step visit on both
engines, with or without a checkpointer; routing retries evaluate it again.
Successful routing saves only a successor cursor; a final result need not be
checkpointable because completion clears the snapshot without saving it.
Exactly-once execution is not promised.
A failed or interrupted marker save, any other interrupted save, or a failed
checkpoint clear can leave an older cursor that repeats a finished step.
A failed save after a read-only step permits that step to repeat.
An unfinished or paused step restarts on resume, including its fan-out prefix;
effects before a step error, pause, process crash or event-callback error can
repeat because no finished-step checkpoint records them.
Starting without a checkpoint or explicitly clearing one repeats work from entry.

## Run it on a different engine

`get_runtime(name)` mirrors `models.get_model(name)`:

```python
get_runtime().run(PLAN, {}, execute=True)              # 'inprocess' (default, stdlib)
get_runtime("langgraph").run(PLAN, {}, execute=True)   # same plan, LangGraph engine
```

The default **`inprocess`** engine is pure stdlib and is the *reference
semantics*. LangGraph is **one adapter**, registered lazily and shipped as an
optional extra — install it only if you select it:

```bash
pip install -e '.[langgraph]'
```

Without it installed, `get_runtime("langgraph")` raises `ImportError`; the
default path imports nothing extra.

The compiled adapter publishes complete state bags through a last-value
channel so deletions survive a node boundary.
Fan-out selection publishes its state from the dispatch node; routing returns
destinations and workers publish only collected results.
The worker collector uses an annotated reducer to accumulate results and
clears them at each dispatch.
Each step has a private graph node ID independent of its public name;
traces, result keys and checkpoint cursors retain the public name.
`Plan` rejects a step named `END` (`"__end__"`) with `ValueError` at construction.

## Add another engine

Write an adapter implementing the `Runtime` ABC (`runtimes/contracts.py`),
register a lazy thunk in `runtimes/registry.py`, and add its dependency as a new
optional extra in `pyproject.toml`. Keep the vendor name inside that one file.
Your adapter must produce the **same final state and trace** as the `inprocess`
reference — that equivalence is enforced by
`tests/unit/runtimes/test_runtime_equivalence.py`.

That file is the one contract suite: each case states the result it expects and
runs on every engine. Add the new engine's name to its `ENGINES`.

The runtime tests skip an engine that is not installed. A project that selects
one installs its extra in CI and declares it required, so a broken install fails
instead of skipping:

```bash
pip install -e '.[langgraph]' && KEEL_REQUIRED_EXTRAS=langgraph python -m pytest tests/unit/runtimes
```

The oldest release the `langgraph` extra allows is 0.2.54: an earlier one
refuses the graph of a resumed run.

## Capabilities (work on *every* engine)

The operational features people reach for LangGraph for are **neutral
capabilities** of the `Plan`/`Runtime` contract — the default engine implements
each in pure stdlib, and the conformance test pins both engines to the same
result. You opt into each by passing an argument or marking a step; you do not
switch engines to get them.

```python
from runtimes import get_runtime, interrupt, MemoryCheckpointer, PAUSED

# Streaming — a callback per step.
get_runtime().run(plan, {}, execute=True, on_event=lambda e: print(e["step"], e["ran"]))

# Durable / resumable — snapshot at each step boundary; resume continues from the cursor.
# `identity` is the request the run serves; a resume must pass an equal one, else
# ResumeRefused names the field that differs.
cp = MemoryCheckpointer()                 # or FileCheckpointer(dir) for cross-process
req = {"root": ".", "plan": "gaps"}
get_runtime().run(plan, {}, execute=True, checkpointer=cp, run_key="job", identity=req)

# Human-in-the-loop — a step asks, the run pauses, you resume with the answer.
def review(s):
    decision = interrupt(s, {"question": "approve these gaps?", "gaps": s["gaps"]})
    return {"approved": decision}
paused = get_runtime().run(plan, {}, execute=True, checkpointer=cp, run_key="job", identity=req)
assert paused.status == PAUSED            # paused.interrupt holds the question
get_runtime().run(plan, {}, execute=True, checkpointer=cp, run_key="job", resume="yes", identity=req)

# Fan-out (map) — a step's body runs per item; results collected in item order.
Step("fill", MODEL_CALL, fill_one, fan_out=lambda s: s["gaps"])

# Visualize — render the flowchart (no engine needed).
print(plan.to_mermaid())
```

**Durability boundary (why "after every step").** The `effect` of a step tells
us exactly where a crash would lose work: `writes`/`model-call` steps are the
commit points. Snapshotting after `read-only` steps too is a deliberate, harmless
over-approximation — slightly *more* durability than strictly needed — so a
resume can also skip re-running cheap steps. Idempotent doers (the template's
rule: "safe to run twice") mean re-running the in-flight step on resume is safe.

Both engines call `checkpointer.where(run_key)` before executing any step.
`FileCheckpointer` rejects an invalid key there, before a step can spend or
produce an effect.

A fan-out visit replaces `state[step.name]` with that visit's results in item
order, including an empty list when there are no items.
The compiled adapter clears its worker collector at each dispatch so a cycle
cannot include results from an earlier visit.
Both engines materialize the entire items iterable before running any body.
An items generator that pauses after yielding therefore runs no bodies before
the pause, including on a `writes` step.

A fan-out items function and its body can call `interrupt` on either engine.
A pause keeps the cursor at the fan-out step and saves the run state,
including in-place writes made by the items function before the pause.
It commits no partial item results, trace entry or completion event.
Resume reevaluates the items function and reruns the bodies in item order.
Its answer goes to the first interrupt encountered, including one in the
items function; a later interrupt in either callable pauses again.
Returning to the step through a cycle asks again; the earlier answer is consumed.
The dry-run guard skips both callables for `writes` and `model-call` steps.
Multiple approvals within one fan-out therefore cannot accumulate answers
across resumes; put separate approval steps before the map for that workflow.
The compiled adapter runs `writes` items in one sequential worker on fresh
and resumed invocations.
An item that pauses or raises prevents every later write body from running.
Resume repeats only the prefix through the paused item before continuing,
matching the in-process engine's body calls.
For other effects, fresh invocations dispatch workers concurrently and resumed
invocations serialize them to preserve answer order.
The collector replays the first pause or error in item order, so a later
worker's error cannot prevent an earlier pause from saving its checkpoint.
The compiled adapter runs later `model-call` bodies even after the first item
pauses or raises, on fresh invocations and on resumes.
Those calls can spend even though the collector discards their results.
All bodies must therefore be safe to rerun.

## When the LangGraph engine specifically earns its keep

The capabilities above run on `inprocess`, so **default to it**. Switch a given
agent to `runtime="langgraph"` only when LangGraph's *execution* adds something
the stdlib walker can't:

| Trigger | What the LangGraph engine adds |
|---------|--------------------------------|
| A fan-out step with many slow items (e.g. N model calls) | `Send` runs non-`writes` items **concurrently** on fresh invocations (the default engine is sequential) |
| You want LangGraph Studio / its native persistence backends | deeper adapter integration, kept inside `langgraph_adapter.py` |

A linear 1–2 step agent (e.g. `triage`) stays a Plan on the default engine, or
need not adopt one at all. Don't switch engines for uniformity.

## See also

- [`runtimes/README.md`](../../runtimes/README.md) — the package map.
- [`docs/adr/keel/K-0003-agent-control-flow-runtime.md`](../adr/keel/K-0003-agent-control-flow-runtime.md) — the decision.
- [`docs/guides/deterministic-checks.md`](deterministic-checks.md) — the suite that keeps the repo (and the conformance test) honest.
