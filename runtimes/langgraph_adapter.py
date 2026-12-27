"""
title: LangGraph runtime adapter
layer: backend
public_api: no
summary: One engine adapter -- compiles a neutral Plan into a LangGraph StateGraph with complete state-bag replacement, isolated fan-out bodies via Send, durability, HIL and streaming; resume identity and the per-invocation Plan step cap match the in-process engine, sharing its cap reader and validator.
"""

from __future__ import annotations

from collections import OrderedDict
from copy import deepcopy
from dataclasses import dataclass
from typing import Annotated, TypedDict

from ._checkpoint import (
    check_result_saved,
    initial_context,
    save_boundary,
    save_step_done,
)
from ._identity import check_resume, stamp
from ._inprocess import configured_max_steps
from .contracts import (
    COMPLETED,
    END,
    MODEL_CALL,
    PAUSED,
    WRITES,
    Pause,
    RunResult,
    Runtime,
    TraceEntry,
)

__all__ = ["LangGraphRuntime"]

_GATED = (WRITES, MODEL_CALL)
_UNSET = object()
_INTERNAL = ("_interrupt", "_execute", "_trace")


def _concat(old, new):
    """Append worker results, or clear them when a new dispatch writes None."""
    if new is None:
        return []
    return list(old or []) + list(new or [])


# Full plan state replaces the `bag` channel so a deletion stays deleted;
# only dispatch, ordinary nodes and gather publish it, never parallel workers.
# `collect` accumulates worker results (LangGraph Send) for ordered gathering.
# Defined at module scope so
# get_type_hints resolves it despite `from __future__ import annotations`.
class _PlanState(TypedDict):
    bag: dict
    collect: Annotated[list | None, _concat]
    items: list
    next_step: str


class _PauseSignal(Exception):
    """Internal: abort a LangGraph invoke when a step pauses (details in holder)."""


@dataclass(frozen=True)
class _ItemError:
    """Carry a raised item error without confusing it with a returned value."""

    error: Exception


def _public(bag):
    return {k: v for k, v in bag.items() if k not in _INTERNAL}


def _emit(on_event, name, effect, ran, reason):
    if on_event is not None:
        on_event({"step": name, "effect": effect, "ran": ran, "skipped_reason": reason})


# A graph a step body runs inherits the outer call's recursion limit, so a small
# plan cap must not lower it below the library's shipped default (10007). A
# higher default set through the library's environment variable does not reach
# such a nested graph; it passes its own limit in its config.
_NESTED_GRAPH_STEPS = 10_007


class LangGraphRuntime(Runtime):
    """Execute a Plan on LangGraph -- the vendor name is confined to THIS file.

    Compiles each Step into a ``StateGraph`` node and each Edge into an
    ``add_edge`` / ``add_conditional_edges`` transition, applying the IDENTICAL
    dry-run guard, durability, human-in-the-loop, and edge order as the
    in-process reference, so it changes execution and never the result. Fan-out
    steps dispatch via LangGraph's ``Send`` and are reassembled in item order.
    WRITES items share one sequential worker so a pause prevents later writes;
    other effects dispatch concurrently only on fresh invocations, so items after
    the one that pauses may already have run and spent model calls.
    Resume re-enters at the checkpoint cursor and serializes workers so one
    answer reaches the first interrupt.

    LangGraph is an optional dependency (``pip install -e '.[langgraph]'``)
    imported lazily here, so the default install and the pre-commit path pull
    nothing. Equivalence with the default engine is pinned by
    ``tests/unit/runtimes/test_runtime_equivalence.py``.
    """

    name = "langgraph"

    def __init__(self, max_steps=None, root=None):
        """Cap Plan steps per invocation, using the reference engine's config."""
        self.max_steps = configured_max_steps(root, max_steps=max_steps)

    def _count_step(self, plan, holder):
        """Count a Plan visit before its effects, independently of helper nodes."""
        steps = holder.get("steps", 0)
        if steps >= self.max_steps:
            raise RuntimeError(
                "plan %r exceeded %d steps (cyclic plan with no exit?); "
                "raise config/project.json `runtimes.max_steps` if the plan "
                "is meant to run longer" % (plan.name, self.max_steps)
            )
        holder["steps"] = steps + 1

    def run(
        self,
        plan,
        state=None,
        *,
        execute=False,
        checkpointer=None,
        run_key="run",
        resume=_UNSET,
        on_event=None,
        identity=None,
    ):
        """Compile ``plan`` to a StateGraph, invoke (or resume) it, return a RunResult.
        A resume continues only the request its snapshot records: *identity*
        must equal it, else ResumeRefused before any step."""
        from langgraph.graph import StateGraph

        if checkpointer is not None:
            # A rejected key must not be discovered after a step has spent.
            checkpointer.where(run_key)
        checkpointer = stamp(checkpointer, identity)
        resume_box = {"has": False, "value": resume}
        step_done = False
        if resume is not _UNSET:
            if checkpointer is None:
                raise RuntimeError("resume requires a checkpointer")
            snap = checkpointer.load(run_key)
            if snap is None:
                raise RuntimeError("no checkpoint to resume for run_key %r" % run_key)
            check_resume(snap, identity, checkpointer.where(run_key))
            check_result_saved(snap, checkpointer.where(run_key), plan.name)
            bag0 = dict(snap["state"])
            trace0 = [list(r) for r in snap["trace"]]
            entry = snap["cursor"]
            resume_box["has"] = snap.get("paused_step") == entry
            if resume_box["has"] and plan.step(entry).effect in _GATED and not execute:
                raise RuntimeError(
                    "paused step %r requires execute=True to resume" % entry
                )
            step_done = snap.get("step_done", False)
        else:
            bag0 = dict(state or {})
            trace0 = []
            entry = plan.entry
        for key in _INTERNAL:
            if key in bag0:
                raise ValueError("reserved state key %r; use a different key" % key)
        fallback_state = initial_context(bag0) if checkpointer is not None else {}

        if step_done:
            # A completed effect is durable even if choosing its successor fails.
            plan.step(entry)
            entry = plan.next_from(entry, bag0)
            if entry != END:
                checkpointer.save(
                    run_key, {"cursor": entry, "state": bag0, "trace": trace0}
                )
        if _ends(entry):
            if checkpointer is not None:
                checkpointer.clear(run_key)
            return RunResult(
                state=bag0,
                trace=tuple(TraceEntry(*r) for r in trace0),
                status=COMPLETED,
            )
        bag0["_trace"] = trace0
        bag0["_execute"] = execute

        holder = {"resumed": resume is not _UNSET}
        builder = StateGraph(_PlanState)
        # User names remain in state, traces and checkpoints; graph identifiers
        # occupy their own namespace so library syntax and helper nodes cannot
        # collide with any plan step.
        # Of two steps with one name the first runs, as Plan.step finds it.
        steps = {step.name: step for step in reversed(plan.steps)}
        node_names = {name: "_step_%d" % i for i, name in enumerate(steps)}
        for step in steps.values():
            if step.fan_out is None:
                builder.add_node(
                    node_names[step.name],
                    self._node(
                        plan,
                        step,
                        checkpointer,
                        run_key,
                        on_event,
                        resume_box,
                        holder,
                        fallback_state,
                    ),
                )
            else:
                self._add_fan_out(
                    builder,
                    plan,
                    step,
                    node_names[step.name],
                    checkpointer,
                    run_key,
                    on_event,
                    resume_box,
                    holder,
                    fallback_state,
                )
        builder.set_entry_point(node_names[entry])
        _wire(builder, plan, node_names)
        graph = builder.compile()

        try:
            # One resume value belongs to the first interrupt in item order.
            # Serial workers keep scheduling from choosing which item gets it.
            # A Plan visit uses at most dispatch, worker and gather super-steps.
            # Leave room for the next visit to raise our cap error first.
            config = {
                "recursion_limit": max(3 * self.max_steps + 2, _NESTED_GRAPH_STEPS)
            }
            if resume is not _UNSET:
                config["max_concurrency"] = 1
            final = graph.invoke({"bag": bag0, "collect": []}, config=config)
        except Exception:
            if not holder.get("paused"):
                raise
            if checkpointer is not None:
                checkpointer.save(
                    run_key,
                    {
                        "cursor": holder["cursor"],
                        "paused_step": holder["cursor"],
                        "state": holder["state"],
                        "trace": holder["trace"],
                    },
                )
            return RunResult(
                state=holder["state"],
                trace=tuple(TraceEntry(*r) for r in holder["trace"]),
                status=PAUSED,
                interrupt=holder["payload"],
            )

        bag = final["bag"]
        if checkpointer is not None:
            checkpointer.clear(run_key)
        return RunResult(
            state=_public(bag),
            trace=tuple(TraceEntry(*r) for r in bag.get("_trace", [])),
            status=COMPLETED,
        )

    def _node(
        self,
        plan,
        step,
        checkpointer,
        run_key,
        on_event,
        resume_box,
        holder,
        fallback_state,
    ):
        """Wrap a normal Step as a LangGraph node (dry-run guard, HIL, checkpoint)."""

        def _interrupt(payload):
            if resume_box["has"]:
                resume_box["has"] = False
                return resume_box["value"]
            raise Pause(payload)

        def node(state):
            self._count_step(plan, holder)
            bag = state["bag"]
            execute = bag.get("_execute", False)
            trace = list(bag.get("_trace", []))
            if step.effect in _GATED and not execute:
                resume_box["has"] = False
                _emit(on_event, step.name, step.effect, ran=False, reason="dry-run")
                new = {
                    **bag,
                    "_trace": trace + [[step.name, step.effect, False, "dry-run"]],
                }
                nxt = _checkpoint_after(
                    checkpointer,
                    run_key,
                    plan,
                    step.name,
                    new,
                    new["_trace"],
                    fallback_state,
                    prior_in_run=holder.get("resumed", False) or len(new["_trace"]) > 1,
                )
                return {"bag": new, "next_step": nxt}
            local = _public(bag)
            local["_interrupt"] = _interrupt
            try:
                update = step.run(local) or {}
            except Pause as p:
                holder.update(
                    paused=True,
                    payload=p.payload,
                    cursor=step.name,
                    state=_public(local),
                    trace=trace,
                )
                raise _PauseSignal from p
            new = _public(local)
            new.update(update)
            new.pop("_interrupt", None)
            new["_execute"] = execute
            new["_trace"] = trace + [[step.name, step.effect, True, ""]]
            resume_box["has"] = False
            _emit(on_event, step.name, step.effect, ran=True, reason="")
            nxt = _checkpoint_after(
                checkpointer,
                run_key,
                plan,
                step.name,
                new,
                new["_trace"],
                fallback_state,
                prior_in_run=holder.get("resumed", False) or len(new["_trace"]) > 1,
            )
            return {"bag": new, "next_step": nxt}

        return node

    def _add_fan_out(
        self,
        builder,
        plan,
        step,
        node_name,
        checkpointer,
        run_key,
        on_event,
        resume_box,
        holder,
        fallback_state,
    ):
        """Compile a fan-out Step into dispatch -> worker (Send) -> gather nodes."""
        from langgraph.types import Send

        worker_name = node_name + "__worker"
        gather_name = node_name + "__gather"

        def _interrupt(payload):
            if resume_box["has"]:
                resume_box["has"] = False
                return resume_box["value"]
            raise Pause(payload)

        def dispatch(state):
            self._count_step(plan, holder)
            # A visit owns its results even when it dispatches no workers.
            bag = state["bag"]
            if step.effect in _GATED and not bag.get("_execute", False):
                return {"bag": bag, "collect": None, "items": []}
            local = _public(bag)
            local["_interrupt"] = _interrupt
            try:
                items = list(step.fan_out(local))
            except Pause as p:
                holder.update(
                    paused=True,
                    payload=p.payload,
                    cursor=step.name,
                    state=_public(local),
                    trace=list(bag.get("_trace", [])),
                )
                raise _PauseSignal from p
            # Preserve the bag object's identity for an item that aliases the
            # items-function state; workers deepcopy state and item together.
            for key in _INTERNAL:
                local.pop(key, None)
            local["_execute"] = bag.get("_execute", False)
            local["_trace"] = list(bag.get("_trace", []))
            return {"bag": local, "collect": None, "items": items}

        def route(state):
            bag = state["bag"]
            items = state["items"]
            if not items:
                return gather_name
            if step.effect == WRITES:
                # A pause or error must stop later bodies before they write.
                return [Send(worker_name, {"bag": bag, "items": items})]
            sends = []
            for index, item in enumerate(items):
                memo = {}
                payload = deepcopy(bag, memo)
                payload.pop("_execute", None)
                payload.pop("_trace", None)
                payload["item"] = deepcopy(item, memo)
                payload["index"] = index
                sends.append(Send(worker_name, {"bag": payload}))
            return sends

        def run_item(bag):
            bag["_interrupt"] = _interrupt
            try:
                return step.run(bag)
            except Exception as error:  # noqa: BLE001 -- gather replays the first pause or error in item order
                return _ItemError(error)

        def worker(state):
            if step.effect != WRITES:
                bag = state["bag"]
                return {"collect": [[step.name, bag["index"], run_item(bag)]]}
            results = []
            bodies = []
            for index, item in enumerate(state["items"]):
                memo = {}
                bag = deepcopy(state["bag"], memo)
                bag.pop("_execute", None)
                bag.pop("_trace", None)
                bag["item"] = deepcopy(item, memo)
                bag["index"] = index
                bodies.append(bag)
            # Validate every copy before a body can spend or write externally.
            for index, bag in enumerate(bodies):
                result = run_item(bag)
                results.append([step.name, index, result])
                if isinstance(result, _ItemError):
                    break
            return {"collect": results}

        def gather(state):
            bag = state["bag"]
            execute = bag.get("_execute", False)
            trace = list(bag.get("_trace", []))
            if step.effect in _GATED and not execute:
                resume_box["has"] = False
                _emit(on_event, step.name, step.effect, ran=False, reason="dry-run")
                new = {
                    **bag,
                    "_trace": trace + [[step.name, step.effect, False, "dry-run"]],
                }
                nxt = _checkpoint_after(
                    checkpointer,
                    run_key,
                    plan,
                    step.name,
                    new,
                    new["_trace"],
                    fallback_state,
                    prior_in_run=holder.get("resumed", False) or len(new["_trace"]) > 1,
                )
                return {"bag": new, "next_step": nxt}
            mine = [
                (idx, res)
                for (nm, idx, res) in state.get("collect", [])
                if nm == step.name
            ]
            mine.sort(key=lambda pair: pair[0])
            for _, result in mine:
                if not isinstance(result, _ItemError):
                    continue
                error = result.error
                if isinstance(error, Pause):
                    holder.update(
                        paused=True,
                        payload=error.payload,
                        cursor=step.name,
                        state=_public(bag),
                        trace=trace,
                    )
                    raise _PauseSignal from error
                raise error
            update = {step.name: [res for _, res in mine]}
            new = dict(bag)
            new.update(update)
            new["_trace"] = trace + [[step.name, step.effect, True, ""]]
            resume_box["has"] = False
            _emit(on_event, step.name, step.effect, ran=True, reason="")
            nxt = _checkpoint_after(
                checkpointer,
                run_key,
                plan,
                step.name,
                new,
                new["_trace"],
                fallback_state,
                prior_in_run=holder.get("resumed", False) or len(new["_trace"]) > 1,
            )
            return {"bag": new, "next_step": nxt}

        builder.add_node(node_name, dispatch)
        builder.add_node(worker_name, worker)
        builder.add_node(gather_name, gather)
        builder.add_conditional_edges(
            node_name, route, {gather_name: gather_name, worker_name: worker_name}
        )
        builder.add_edge(worker_name, gather_name)
        # gather_name -> the step's normal successors is wired by _wire (it
        # re-homes the plan edges whose src == step.name onto the gather node).


def _checkpoint_after(
    checkpointer, run_key, plan, name, bag, new_trace, initial_state, *, prior_in_run
):
    """Route once and save the boundary through the completed-effect fallback."""
    post = _public(bag)
    try:
        nxt = plan.next_from(name, post)
    except BaseException as routing_error:
        if checkpointer is not None:
            save_step_done(
                checkpointer,
                run_key,
                plan.step(name),
                post,
                new_trace,
                routing_error,
                initial_state,
                executed=bag.get("_execute", False),
                prior_in_run=prior_in_run,
            )
        raise
    if checkpointer is not None and nxt != END:
        save_boundary(
            checkpointer,
            run_key,
            plan.step(name),
            {"cursor": nxt, "state": post, "trace": new_trace},
            initial_state,
            executed=bag.get("_execute", False),
            prior_in_run=prior_in_run,
        )
    return nxt


def _ends(name):
    """Whether *name* ends the run where a step's name would go: END, and the
    empty name, at which the in-process walk stops too."""
    return not name or name == END


def _wire(builder, plan, node_names):
    """Translate plan edges into LangGraph (conditional) edges, by source.

    An edge from no step is never followed. An edge to no step is an error only
    in the run that takes it, as in the in-process engine: the router raises it.

    A fan-out step's outgoing edges are re-homed onto its private gather node, so
    routing after the fan-out sees the collected results.
    """
    from langgraph.graph import END as LG_END

    fan_names = {s.name for s in plan.steps if s.fan_out is not None}
    by_src = OrderedDict()
    for edge in plan.edges:
        if edge.src not in node_names:
            continue
        src = node_names[edge.src]
        if edge.src in fan_names:
            src += "__gather"
        by_src.setdefault(src, []).append(edge)
    for src, edges in by_src.items():
        targets = _dest_map(edges, LG_END, node_names)
        if len(edges) == 1 and edges[0].when is None and edges[0].dst in targets:
            builder.add_edge(src, targets[edges[0].dst])
        else:
            builder.add_conditional_edges(src, _router(plan), targets)


def _router(plan):
    """Reuse the successor already chosen for the current step result."""

    def route(state):
        name = state["next_step"]
        if not _ends(name):
            plan.step(name)  # raises the reference engine's KeyError
        return name

    return route


def _dest_map(edges, lg_end, node_names):
    """Map each router result that names a step or the end to its target."""
    dest = {}
    for edge in edges:
        if _ends(edge.dst):
            dest[edge.dst] = lg_end
        elif edge.dst in node_names:
            dest[edge.dst] = node_names[edge.dst]
    dest[END] = lg_end  # fallback when no edge matched
    return dest
