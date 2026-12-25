---
schema: keel-doc/1
title: Runtimes
kind: package
layer: backend
status: template
owner: TBD
public_api: none
tags: [runtime, orchestration, control-flow, agents]
summary: Execute an agent's control flow as a neutral Plan — engines (in-process, LangGraph) are adapters behind one contract.
id: runtimes-readme
created: 2026-06-22
updated: 2026-12-25
visibility: internal
canonical: true
---

# Runtimes

The neutral home for **agent control flow**. An agent's policy is a
**`Plan`** — a small flowchart of typed `Step`s and `Edge`s — and a
**`Runtime`** executes it. This is the same neutral-concept-plus-adapter
shape as [`models/`](../models/README.md): a `ModelBackend` is *what an
agent runs on*; a `Runtime` is *how an agent's steps are run*.

| Path | Role |
|------|------|
| `__init__.py` | public API — `Plan`/`Step`/`Edge` + `get_runtime(name=None)` |
| `contracts.py` | the `Plan` IR (Step/Edge/RunResult) and the `Runtime` ABC; predicate state copies share one transactional dict memo, rolling back mapping mutations and C-written child entries from a failed copy |
| `registry.py` | name -> engine + the default (`inprocess`) |
| `_inprocess.py` | the default **zero-dependency** engine (reference semantics), with the shared step-cap reader and validator |
| `langgraph_adapter.py` | one engine adapter — compiles a Plan to a LangGraph `StateGraph` and counts Plan visits independently of helper nodes |

## Why a Plan, not inline `if`s

A `Plan` makes an agent's flowchart **inspectable data** instead of nested
conditionals, and moves the **dry-run effect-guard into one place**: a
`Step` whose `effect` is `writes` or `model-call` is *skipped* (its `run`
is never called) unless the run is authorized with `execute=True`. The
`effect` vocabulary is exactly the `tool_effect` set from CONVENTIONS §10,
so a step's danger level is declared the same way its tool's is.

```python
from runtimes import Plan, Step, Edge, END, READ_ONLY, WRITES, get_runtime

plan = Plan(
    name="example", entry="gate",
    steps=(Step("gate", READ_ONLY, _gate), Step("build", WRITES, _build)),
    edges=(Edge("gate", "build", when=lambda s: not s["errors"]),
           Edge("gate", END), Edge("build", END)),
)
result = get_runtime().run(plan, {}, execute=False)   # default engine; dry-run
```

## Capabilities (same result on every engine)

These are neutral `Plan`/`Runtime` capabilities; the default engine implements
each in pure stdlib, and the LangGraph adapter maps them to native mechanisms
where it adds value (concurrency). The conformance tests pin equal results. The
work done can differ: after a fan-out item pauses, LangGraph may already have run
the later items that are not `writes`.

| Capability | How to use it | Default engine | LangGraph engine |
|------------|---------------|----------------|------------------|
| **Visualize** | `plan.to_mermaid()` | renders the graph | same (it's a graph) |
| **Stream** | `run(..., on_event=cb)` — `cb` gets `{step, effect, ran, skipped_reason}` per step | per-step callback | per-node callback |
| **Durable / resume** | `run(..., checkpointer=cp, run_key=k, identity=req)`; resume with `run(..., resume=value, identity=req)` | snapshot at each step, re-enter at cursor | rebuild graph at `entry=cursor` |
| **Human-in-the-loop** | a step body or its `fan_out` items function calls `interrupt(state, payload)`; the run returns `RunResult(status=PAUSED, interrupt=payload)` with the cursor at that step; resume with `run(..., resume=human_value, identity=req)` reevaluates the items function and supplies the answer to the first interrupt; a paused `writes`/`model-call` step requires `execute=True` or the resume is refused with its snapshot kept | raise → pause; inject on resume | same hook, caught around `invoke` |
| **Fan-out (map)** | `Step(..., fan_out=lambda s: items)`; all items materialize and every state/item pair is copied before any body runs; items-function state writes persist through a pause; the body runs per item with `state["item"]`, results collected under `state[name]` in item order | sequential | `Send`: only non-`writes` items run concurrently, only on fresh invocations; `writes` items run one at a time in item order; resumes run serially |

**State writes.** An ordinary step's in-place additions, replacements, deletions
and nested mutations count as state updates on both engines.
Its returned dict is merged over those mutations; `None` adds no update.
A pause preserves the mutations and restarts the step on resume.
A raised body error propagates without saving the failed step's state.
A mid-step exception or process kill leaves the last snapshot for retry.
Effects before that failure may repeat on resume.
Fan-out bodies receive deep copies of shared state and each item; local writes never
change shared state, including on pause or error.
An item that aliases shared state is rebound to its copy.
The collector stores only returned values, including `None`, in item order.
Use a following ordinary step to reduce those results into shared state.
Conditional edge predicates receive isolated state and cannot interrupt.
`Plan.next_from` discards predicate writes to copied state without comparing
values. Copies share one memo per predicate, preserving aliases without copying
the growing memo for each value. A failed copy rolls back its memo entries and
retained originals before the next value. A value that refuses deep copying
is shared, so changes inside it remain.
Fan-out state and items must support `deepcopy`.
If any pair cannot be copied, no body runs on either engine, for any effect.
Bodies see public state, `item`, `index` and the `_interrupt` hook; `_execute`
and `_trace` are excluded from each body copy.
Copied predicate values need not preserve identity with objects outside state;
compare them with `==`, rather than `is`.
The engine reserves `_interrupt`, `_execute` and `_trace`; both engines refuse
initial or restored state containing these keys before any step.
Step writes to those keys do not alter engine controls.
`tests/unit/runtimes/test_runtime_contract.py` pins these rules on both engines.

Step names are independent of the adapter's private graph node IDs.
`Plan` refuses a step named `END` (`"__end__"`) with `ValueError` at construction.

**Durability boundary.** Both engines save after a completed step, never before
its body runs. If an ordinary boundary save fails after an authorized `writes`
or `model-call` step, the shared helper in `runtimes/_checkpoint.py` attempts a
`result_not_saved` refusal marker. This covers ordinary steps and whole fan-out
visits, including a visit completed after resuming a pause.
The marker keeps the finished cursor and this run's previous snapshot's state and trace,
so agents' saved-flag checks can reach the engine's refusal.
Only a snapshot saved or resumed by this invocation supplies previous context.
Otherwise the marker uses the initial public state and empty trace;
initial state JSON cannot hold falls back to empty state.
Resume raises `ResumeRefused` before any step or predicate and keeps the marker.
The message names the step, plan and checkpoint and directs the operator to inspect
what the step wrote or spent and reconcile its effects.
It states that clearing the checkpoint starts again from the first step and
repeats the earlier steps too.

A predicate error first saves the completed state and trace with `step_done`,
including a step skipped by a dry run. Resume checks that the finished step exists,
then retries routing without repeating its body or consuming the answer.
An unknown finished step raises `KeyError` and keeps the snapshot.
If saving the result of an authorized effect fails, the same helper attempts the
refusal marker. The original boundary or routing error remains raised, with save
and fallback-load failures in its cause chain and each error's own cause preserved.
The result save is attempted before any fallback read.
A failed fallback read still permits a marker-save attempt using initial context.
Process interrupts during these saves propagate directly and can leave an older
snapshot, so resume can repeat the finished step.
If the marker save fails too, as on a full or vanished disk, the older snapshot
stays and resume repeats the step.
A failed read-only result save also leaves the older snapshot for retry.
Each predicate reached in edge order runs once per step visit; a routing retry
reevaluates it.
Successful routing saves the next cursor; completion clears the snapshot without
saving the final result.

Healthy boundaries add no read or extra checkpoint write.
Initial public JSON context is captured in memory once per invocation.
A failed effectful boundary adds at most one previous-context read and one
marker-save attempt.
Read-only and dry-run visits add no marker write.
Pause saves stay unchanged: the step restarts on resume, including its prefix and
fan-out items. A failed pause save leaves the previous snapshot and permits the
same retry; no completed result exists to mark.
Marker-free checkpoints keep their existing resume and identity rules.
Exactly-once execution is not promised.
A failed checkpoint clear can leave a snapshot that repeats a finished step.
An event-callback error before the boundary save can also repeat a finished step.
Non-`writes` fan-out items after an item that pauses or raises may already have run.
Starting without a checkpoint or explicitly clearing one repeats work from entry.
Use `MemoryCheckpointer` for in-process pauses/tests and
`FileCheckpointer` for crash recovery across processes (state must be JSON-able).
Pause snapshots record `paused_step`; only that step can consume a resume answer,
and an unused answer is discarded at its end.
A crash snapshot or an older snapshot without this record asks again.
A `FileCheckpointer` key is its file name, so a key with a character outside
`a-z0-9._-` (upper case included, because `Job` and `job` are one file on a
case-insensitive filesystem) or longer than `MAX_KEY_LENGTH` (128) characters is
refused with a `ValueError` that says what to pass, never rewritten onto the
file of another key.

**A resume is bound to its request.** `identity` is the request a run serves:
the fields its caller declares (the root, the agent's own request such as the
practice and gate, the authorisation flags and the bounds). A checkpointer
records it, as canonical JSON and its SHA-256 digest, in every snapshot, and a
resume continues the snapshot only when its own `identity` is equal. Another
request, a snapshot that records none (one an earlier version wrote) and a
resume that names none each raise `ResumeRefused` before any step, naming the
differing field and the snapshot to remove; both engines apply the same check
(`runtimes/_identity.py`), and the snapshot is kept.

**A key belongs to one run at a time.** A caller that resumes enters
`checkpointer.hold(run_key)` before it loads the snapshot and leaves it when the
run ends, as the agents do. While one run holds the key of a
`FileCheckpointer`, another raises `RunBusy`, a `ResumeRefused`, at once. The
hold is a kernel lock on the empty `<key>.lock` file beside the snapshot, so it
goes with the process: a crashed run blocks nobody, and the file itself stays.
`MemoryCheckpointer`, which no other process can open, holds nothing. A
checkpointer of your own that processes share should override `hold`.

A runtime resume restores the snapshot's state and cursor. Agents validate the
saved execution context before requesting a resume. Practice-refactor compares
root by resolved path, gate and execute with the caller's values, and checks
the approved model and remaining model-call count for execute runs. A changed
or unrecorded execution field raises `models.RunNotApproved` before any step,
with instructions to remove the checkpoint to start afresh.

`FileCheckpointer` publishes JSON through a unique sibling temporary file,
created exclusively with mode `0600` and `O_NOFOLLOW`, then replaced atomically.
Both engines check `max_steps` before each Plan step; a cap of one permits
exactly one step, including its effects and checkpoint.
The constructor argument overrides `config/project.json` `runtimes.max_steps`;
both engines share its reader and validator in `runtimes/_inprocess.py`.
An invalid argument raises `ValueError`; invalid configuration raises
`config_loader.WrongValue` naming the key.
Exceeding the cap raises the same `RuntimeError` naming the plan, cap and key.
A fan-out visit counts once, including an empty or dry-run visit.
Each invocation, including a resume, starts a fresh budget; saved trace entries
and retrying routing for a finished step do not consume it.
The compiled adapter counts before the ordinary node or fan-out dispatch runs;
its recursion limit allows three helper super-steps per permitted visit plus
room for the next visit to raise the Plan cap error.

## Engines are interchangeable (the vendor stays in one file)

`get_runtime(name)` mirrors `models.get_model(name)`. The default
`inprocess` engine is pure stdlib and is the **reference semantics**. A
graph engine such as **LangGraph** is *one adapter*, registered **lazily**
so the default install and the pre-commit path import nothing extra — it
is an optional dependency:

```bash
pip install -e '.[langgraph]'     # only if/when you select runtime="langgraph"
```

A different engine (Burr, pydantic-graph, a durable executor) is a new
sibling adapter over the same `Runtime` contract — never an edit to the
contract or to `agents/`. Adopt a heavier engine **per agent** only when a
real trigger arrives (durable resume across a crash, mid-flow human
approval, or a genuine cycle/fan-out), not for uniformity.

See [`docs/adr/keel/K-0003-agent-control-flow-runtime.md`](../docs/adr/keel/K-0003-agent-control-flow-runtime.md)
for the decision and [`docs/guides/agent-runtimes.md`](../docs/guides/agent-runtimes.md)
for the how-to.
