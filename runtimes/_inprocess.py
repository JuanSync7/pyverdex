"""
title: In-process runtime
layer: backend
public_api: no
summary: The default zero-dependency Plan executor; reference semantics for the dry-run guard, durability, HIL, fan-out, and streaming. A run that takes more steps than its cap is a RuntimeError naming the plan and the cap; the cap is the constructor's `max_steps`, or config/project.json `runtimes.max_steps` read through scripts/config_loader.py when none is given, and a cap that is not an integer >= 1 is refused, a configured one as config_loader.WrongValue naming the key. A resume is checked against the run's `identity` before any step (runtimes/_identity.py check_resume): another request, a snapshot with no identity or a resume with none is a ResumeRefused with the snapshot kept.
"""

from __future__ import annotations

import os
from copy import deepcopy

from scripts import config_loader

from ._checkpoint import (
    check_result_saved,
    initial_context,
    save_boundary,
    save_step_done,
)
from ._identity import check_resume, stamp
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

__all__ = ["InProcessRuntime"]

_GATED = (WRITES, MODEL_CALL)
_MAX_STEPS = ("runtimes", "max_steps")
_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_UNSET = object()
_INTERNAL = ("_interrupt", "_execute", "_trace")


def configured_max_steps(root=None, *, max_steps=None):
    """Resolve and validate a step cap, preferring an explicit argument.

    None reads config/project.json `runtimes.max_steps` of *root* (this
    checkout when None) through scripts/config_loader.py. Invalid config
    raises config_loader.WrongValue; an invalid argument raises ValueError.
    """
    if max_steps is not None:
        # bool is an int to isinstance, and `True` steps is a typo, not a cap.
        if (
            isinstance(max_steps, bool)
            or not isinstance(max_steps, int)
            or max_steps < 1
        ):
            raise ValueError("max_steps must be an integer >= 1, not %r" % max_steps)
        return max_steps
    loaded = config_loader.read(_REPO if root is None else root)
    values = config_loader.resolve(
        loaded, config_loader.rows(_MAX_STEPS), config_loader.CONFIG_FILE
    )
    return values[_MAX_STEPS]


def _public(state):
    """Return state without engine-internal keys (e.g. the interrupt hook)."""
    return {k: v for k, v in state.items() if k not in _INTERNAL}


def _rows(trace):
    return [[t.step, t.effect, t.ran, t.skipped_reason] for t in trace]


def _objs(rows):
    return [TraceEntry(*r) for r in rows]


def _run_step(step, state, interrupt_hook):
    """Run a Step. A fan-out step runs its body per item (in order) and collects
    the per-item results, in item order, under ``state[step.name]``."""
    if step.fan_out is None:
        return step.run(state)
    items = list(step.fan_out(state))
    # Selection's reserved-key writes must not enter body state or copying.
    for key in _INTERNAL:
        state.pop(key, None)
    bodies = []
    for index, item in enumerate(items):
        memo = {}
        sub = deepcopy(state, memo)
        sub["item"] = deepcopy(item, memo)
        sub["index"] = index
        # Selection may clear or replace the hook in its own state bag.
        sub["_interrupt"] = interrupt_hook
        bodies.append(sub)
    # A later uncopyable item must fail before an earlier body can spend.
    return {step.name: [step.run(sub) for sub in bodies]}


class InProcessRuntime(Runtime):
    """Walk a Plan's edges in pure Python -- no dependencies, runs anywhere.

    This is the DEFAULT runtime and the *reference semantics* every other engine
    must match: a ``writes``/``model-call`` step is skipped unless
    ``execute=True``; the first matching outgoing edge is followed until END;
    a ``checkpointer`` snapshots state at each step boundary (durable resume);
    ``interrupt`` suspends for human input; ``fan_out`` maps a step over items;
    ``on_event`` streams per-step progress. Pure stdlib -- runs under CI,
    pre-commit, and the app with no install.
    """

    name = "inprocess"

    def __init__(self, max_steps=None, root=None):
        """*max_steps* caps the steps of one run; None reads
        `runtimes.max_steps` from *root*'s config (this checkout when None)."""
        self.max_steps = configured_max_steps(root, max_steps=max_steps)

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
        """Execute (or resume) the plan; return final state, trace, and status.
        A resume continues only the request its snapshot records: *identity*
        must equal it, else ResumeRefused before any step."""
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
            st = dict(snap["state"])
            trace = _objs(snap["trace"])
            current = snap["cursor"]
            resume_box["has"] = snap.get("paused_step") == current
            if (
                resume_box["has"]
                and plan.step(current).effect in _GATED
                and not execute
            ):
                raise RuntimeError(
                    "paused step %r requires execute=True to resume" % current
                )
            step_done = snap.get("step_done", False)
        else:
            st = dict(state or {})
            trace = []
            current = plan.entry

        for key in _INTERNAL:
            if key in st:
                raise ValueError("reserved state key %r; use a different key" % key)

        fallback_state = initial_context(st) if checkpointer is not None else {}

        if step_done:
            # Routing may fail repeatedly; completed effects must not replay.
            plan.step(current)
            current = plan.next_from(current, st)
            if current != END:
                checkpointer.save(
                    run_key,
                    {"cursor": current, "state": _public(st), "trace": _rows(trace)},
                )

        def _interrupt(payload):
            if resume_box["has"]:
                resume_box["has"] = False
                return resume_box["value"]
            raise Pause(payload)

        steps = 0
        while current and current != END:
            if steps >= self.max_steps:
                raise RuntimeError(
                    "plan %r exceeded %d steps (cyclic plan with no exit?); "
                    "raise config/project.json `runtimes.max_steps` if the plan "
                    "is meant to run longer" % (plan.name, self.max_steps)
                )
            step = plan.step(current)
            if step.effect in _GATED and not execute:
                trace.append(
                    TraceEntry(
                        step.name, step.effect, ran=False, skipped_reason="dry-run"
                    )
                )
                self._emit(
                    on_event, step.name, step.effect, ran=False, reason="dry-run"
                )
            else:
                # Each step owns a public bag; clearing it cannot erase the
                # hook needed by the next step or change engine controls.
                local = _public(st)
                local["_interrupt"] = _interrupt
                try:
                    update = _run_step(step, local, _interrupt)
                except Pause as p:
                    if checkpointer is not None:
                        checkpointer.save(
                            run_key,
                            {
                                "cursor": current,
                                "paused_step": current,
                                "state": _public(local),
                                "trace": _rows(trace),
                            },
                        )
                    return RunResult(
                        state=_public(local),
                        trace=tuple(trace),
                        status=PAUSED,
                        interrupt=p.payload,
                    )
                if update:
                    local.update(update)
                st = _public(local)
                trace.append(
                    TraceEntry(step.name, step.effect, ran=True, skipped_reason="")
                )
                self._emit(on_event, step.name, step.effect, ran=True, reason="")
            # A conditional approval that was not asked cannot answer another
            # step (including another visit to the same step through a cycle).
            resume_box["has"] = False
            try:
                successor = plan.next_from(current, st)
            except BaseException as routing_error:
                if checkpointer is not None:
                    save_step_done(
                        checkpointer,
                        run_key,
                        step,
                        _public(st),
                        _rows(trace),
                        routing_error,
                        fallback_state,
                        executed=execute,
                        prior_in_run=resume is not _UNSET or steps > 0,
                    )
                raise
            current = successor
            # Durability commit point: snapshot after every step. The effect
            # taxonomy means we only strictly need this after writes/model-call
            # steps; snapshotting after read-only steps too is a harmless, simpler
            # over-approximation (a resume just skips re-running cheap steps).
            if checkpointer is not None and current != END:
                save_boundary(
                    checkpointer,
                    run_key,
                    step,
                    {"cursor": current, "state": _public(st), "trace": _rows(trace)},
                    fallback_state,
                    executed=execute,
                    prior_in_run=resume is not _UNSET or steps > 0,
                )
            steps += 1
        if checkpointer is not None:
            checkpointer.clear(run_key)
        return RunResult(state=_public(st), trace=tuple(trace), status=COMPLETED)

    @staticmethod
    def _emit(on_event, name, effect, ran, reason):
        if on_event is not None:
            on_event(
                {"step": name, "effect": effect, "ran": ran, "skipped_reason": reason}
            )
