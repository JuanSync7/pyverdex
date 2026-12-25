"""
title: Agent runtime contract
layer: backend
public_api: yes
summary: The neutral Plan/Step/Edge flowchart IR, the Runtime ABC, and the durability/HIL/fan-out capabilities every engine implements; Checkpointer.where names a saved snapshot for a message; a resume is bound to the request identity its snapshot records, and ResumeRefused is the refusal. Checkpointer.hold gives one run at a time the key it works from, and RunBusy, a ResumeRefused, is the refusal of a second.
"""

from __future__ import annotations

import contextlib
from abc import ABC, abstractmethod
from collections.abc import MutableMapping
from copy import deepcopy
from dataclasses import dataclass
from typing import Callable, ContextManager, Iterable, Mapping, Optional, Tuple

__all__ = [
    "READ_ONLY",
    "WRITES",
    "MODEL_CALL",
    "EFFECTS",
    "END",
    "COMPLETED",
    "PAUSED",
    "Step",
    "Edge",
    "Plan",
    "TraceEntry",
    "RunResult",
    "Runtime",
    "Checkpointer",
    "Pause",
    "ResumeRefused",
    "RunBusy",
    "interrupt",
]

# Effect vocabulary -- identical to the `tool_effect` set in CONVENTIONS section
# 10, so a Step's effect IS its tool's declared effect. The runtime treats
# WRITES and MODEL_CALL as side-effecting: such a step is a no-op (never called)
# unless the run is authorized with execute=True. READ_ONLY steps always run.
# These same effectful steps are the natural durability commit points (a crash
# after them would lose real work); see Checkpointer.
READ_ONLY = "read-only"
WRITES = "writes"
MODEL_CALL = "model-call"
EFFECTS = (READ_ONLY, WRITES, MODEL_CALL)

# An edge to END ends the run; keeping the sentinel here lets plans terminate
# without importing an engine's marker.
END = "__end__"

# Keys the engines keep beside the public state; a predicate never sees them and
# a step may not take their names.
_ENGINE_KEYS = ("_interrupt", "_execute", "_trace")

# RunResult.status values.
COMPLETED = "completed"
PAUSED = "paused"


class _CopyMemo(dict[int, object]):
    """One deepcopy memo with an undo log for the current value."""

    def __init__(self, state: dict, local: dict) -> None:
        super().__init__({id(state): local})
        self.committed = set(self)
        self.changes: list[tuple[int, bool, object]] = []

    def __setitem__(self, key: int, value: object) -> None:
        self.changes.append((key, key in self, self.get(key)))
        super().__setitem__(key, value)

    def __delitem__(self, key: int) -> None:
        previous = self[key]
        self.changes.append((key, True, previous))
        super().__delitem__(key)

    def __ior__(self, other: Mapping[int, object]) -> _CopyMemo:
        self.update(other)
        return self

    # dict's mutators bypass __setitem__/__delitem__; the mapping mixins route
    # every write through them so an unsuccessful copy can undo all mutations.
    pop = MutableMapping.pop
    popitem = MutableMapping.popitem
    clear = MutableMapping.clear
    setdefault = MutableMapping.setdefault
    update = MutableMapping.update

    def copy_value(self, value: object) -> object:
        """Copy a value, rolling back memo writes if its copy raises."""
        # deepcopy appends originals to this list in place, outside __setitem__.
        # Roll those appends back too so failed copies leave no stale references.
        alive = self.get(id(self))
        length = len(alive) if isinstance(alive, list) else 0
        try:
            result = deepcopy(value, self)
        except Exception:
            # Element's C copier caches children with PyDict_SetItem, bypassing
            # our log. Discard its new keys as well as Python's logged additions.
            # They are the newest keys, so walk back over as many as there are
            # rather than over the whole memo.
            gone = {
                key
                for key, _, _ in self.changes
                if key in self.committed and key not in self
            }
            extra = len(self) - (len(self.committed) - len(gone))
            added: list[int] = []
            for key in reversed(self):
                if len(added) == extra:
                    break
                if key not in self.committed:
                    added.append(key)
            for key in added:
                super().__delitem__(key)
            for key, existed, previous in reversed(self.changes):
                if key not in self.committed:
                    continue
                if existed:
                    super().__setitem__(key, previous)
                elif key in self:
                    super().__delitem__(key)
            if isinstance(alive, list):
                del alive[length:]
            raise
        else:
            # C-written additions form a new suffix. Visit only that suffix,
            # rather than snapshotting the growing memo for every state value.
            for key in reversed(self):
                if key in self.committed:
                    break
                self.committed.add(key)
            for key, _, _ in self.changes:
                if key in self:
                    self.committed.add(key)
                else:
                    self.committed.discard(key)
        finally:
            self.changes.clear()
        return result


@dataclass(frozen=True)
class Step:
    """One node in a plan: a named unit of work with a declared side-effect.

    ``run(state)`` may mutate state in place, including deleting keys and
    changing nested values. Its returned dict is merged over those mutations;
    ``None`` adds no returned update. A pause preserves mutations before the
    interrupt and restarts the step on resume. An error propagates without
    committing a snapshot of the failed step. ``effect`` is one of EFFECTS;
    a ``writes``/``model-call`` step is skipped -- its ``run`` is never invoked
    -- unless the run is authorized (``execute=True``).

    ``fan_out`` makes this a **map** step: when set, ``fan_out(state)`` returns
    an iterable of items and ``run`` is invoked once per item with
    ``state["item"]`` (and ``state["index"]``) bound; the per-item results are
    collected, in item order, under ``state[name]``. The default engine runs
    them sequentially.
    The compiled engine runs only non-``writes`` items concurrently, and only
    on fresh invocations. ``writes`` items run one at a time in item order;
    every resume runs serially. Both engines preserve result order.
    Both engines materialize all items and deep-copy every state/item pair
    before running any body; a copy failure runs no bodies.
    Each body receives a deep copy of the shared state; its local mutations
    never update shared state, even on pause or error. Only its returned value
    is collected. Each item is deep-copied with the state, preserving aliases
    within that copy. State and items used by a fan-out body must support
    ``deepcopy``. Use a following ordinary Step to reduce results.

    Both ``fan_out(state)`` and the body may call ``interrupt``. A pause keeps
    the cursor at this step, without partial results or a completion trace.
    Resume reevaluates ``fan_out`` and reruns the bodies, supplying its answer
    to the first interrupt encountered; a later interrupt pauses again.
    The dry-run guard skips both callables for gated effects.
    """

    name: str
    effect: str
    run: Callable[[dict], Optional[dict]]
    fan_out: Optional[Callable[[dict], Iterable]] = None


@dataclass(frozen=True)
class Edge:
    """A directed transition ``src -> dst``, taken when ``when(state)`` is true.

    ``when=None`` is an unconditional edge. A runtime evaluates a node's
    outgoing edges in declaration order and follows the first whose ``when`` is
    ``None`` or returns true; ``dst == END`` ends the run. Branch predicates are
    routing functions. Predicates receive a copy of state without engine keys;
    writes to that copy are discarded, and interrupting raises RuntimeError.
    Each value is deep-copied where possible. A value that cannot be deep-copied
    is shared, so a change made inside it is not undone. Values are never
    compared to detect mutation. Put state updates and approvals in a Step.
    An edge whose ``dst`` is an earlier node forms a cycle (e.g. iterative RAG).
    """

    src: str
    dst: str
    when: Optional[Callable[[dict], bool]] = None


@dataclass(frozen=True)
class Plan:
    """An agent's control flow as inspectable data: a flowchart of Steps.

    ``entry`` names the first step; ``steps`` are the nodes; ``edges`` are the
    transitions. The same Plan runs identically on any Runtime -- the engine
    changes how it executes, never what it means.
    A step named END, or named after an engine key (``_interrupt``,
    ``_execute``, ``_trace``), is refused with ValueError when the Plan is
    built: a fan-out stores its results under its step name, so such a name
    could overwrite the dry-run flag.
    """

    name: str
    entry: str
    steps: Tuple[Step, ...]
    edges: Tuple[Edge, ...]

    def __post_init__(self) -> None:
        for step in self.steps:
            if step.name == END or step.name in _ENGINE_KEYS:
                raise ValueError(
                    "reserved step name %r; use a different name" % step.name
                )

    def step(self, name: str) -> Step:
        """Return the Step with this name, or raise KeyError if absent."""
        for s in self.steps:
            if s.name == name:
                return s
        raise KeyError(name)

    def next_from(self, current: str, state: dict) -> str:
        """Return the dst of the first matching outgoing edge from ``current``.

        Edges are tried in declaration order; the first whose ``when`` is None or
        returns true wins, else END. This is the single definition of edge
        semantics both engines share, so routing can't drift between them.
        Each predicate receives a copy without engine keys; writes to copied
        state are discarded. Values are deep-copied where possible, so ``is``
        against a value outside state need not hold; compare with ``==`` instead.
        A value that refuses copying is shared, so mutations inside it remain.
        """
        for edge in self.edges:
            if edge.src != current:
                continue
            if edge.when is None:
                return edge.dst
            local = {}
            memo = _CopyMemo(state, local)
            for key, value in state.items():
                if key in _ENGINE_KEYS:
                    continue
                try:
                    local[key] = memo.copy_value(value)
                except Exception:  # noqa: BLE001 -- user values can refuse copying with any exception; share that value as the contract promises
                    local[key] = value
            matches = edge.when(local)
            if matches:
                return edge.dst
        return END

    def to_mermaid(self) -> str:
        """Render the plan as a Mermaid ``flowchart`` (it is already a graph).

        Nodes show their effect; a fan-out step is marked; conditional edges are
        dashed. Useful for docs and review without an engine-specific
        visualisation tool.
        """
        shape = {
            READ_ONLY: ('["', '"]'),
            WRITES: ('[/"', '"/]'),
            MODEL_CALL: ('{{"', '"}}'),
        }
        lines = ["flowchart TD"]
        for s in self.steps:
            lo, hi = shape.get(s.effect, ('["', '"]'))
            tag = " &laquo;map&raquo;" if s.fan_out else ""
            lines.append(
                "    %s%s%s (%s)%s%s" % (s.name, lo, s.name, s.effect, tag, hi)
            )
        lines.append('    %s(("END"))' % "_END")
        for e in self.edges:
            dst = "_END" if e.dst == END else e.dst
            arrow = "-.->" if e.when is not None else "-->"
            lines.append("    %s %s %s" % (e.src, arrow, dst))
        return "\n".join(lines)


@dataclass(frozen=True)
class TraceEntry:
    """One executed (or skipped) node, in execution order -- the run's audit trail."""

    step: str
    effect: str
    ran: bool  # False => skipped (gated step in a dry run)
    skipped_reason: str  # "" when ran; else "dry-run"


@dataclass(frozen=True)
class RunResult:
    """The final run state, the ordered trace, and the run's terminal status.

    ``status`` is ``completed`` or ``paused``; when paused, ``interrupt`` carries
    the payload a step surfaced for a human, and the run can be resumed via
    ``Runtime.run(..., checkpointer=..., run_key=..., resume=<value>)``.
    """

    state: dict
    trace: Tuple[TraceEntry, ...]
    status: str = COMPLETED
    interrupt: object = None


class Runtime(ABC):
    """Executes a Plan through interchangeable engine adapters.

    Callers depend on THIS, never on a concrete engine. An adapter changes HOW a
    plan executes (eager walk, compiled graph, durable checkpoints, fan-out) but
    never WHAT it means: the dry-run effect-guard, edge semantics, durability,
    human-in-the-loop, and fan-out ordering are identical across runtimes, pinned
    by ``test_runtime_equivalence.py`` and ``test_runtime_contract.py`` in
    ``tests/unit/runtimes/``. One cost differs: after a fan-out item pauses, a
    concurrent engine may already have run the later read-only or model-call items.
    """

    name: str

    @abstractmethod
    def run(
        self,
        plan: Plan,
        state: Optional[dict] = None,
        *,
        execute: bool = False,
        checkpointer: "Optional[Checkpointer]" = None,
        run_key: str = "run",
        resume: object = ...,
        on_event=None,
        identity: Optional[Mapping[str, object]] = None,
    ) -> RunResult:
        """Execute ``plan`` from its entry node (or resume) and return a RunResult.

        ``execute`` authorises side-effecting (``writes``/``model-call``) steps.
        ``checkpointer`` (with ``run_key``) makes the run **durable**: state is
        snapshotted at step boundaries so it can resume after a crash or a pause.
        ``resume`` (anything other than the default sentinel) resumes a suspended
        run, injecting the value into the paused step's ``interrupt`` call.
        Only a snapshot recording ``paused_step`` arms an answer for that step;
        an unused answer is discarded when it ends. Other snapshots ask again.
        The keys ``_interrupt``, ``_execute`` and ``_trace`` are engine-reserved:
        initial and restored state containing one raises ValueError before any
        step. Steps cannot change engine controls by writing or deleting them;
        writes to these keys are discarded at the step boundary.
        ``on_event`` is called once per step for **streaming** progress.
        ``identity`` is the request this run serves: the fields its caller
        declares (the root, the agent's request such as practice and gate, the
        authorisation flags and bounds). A checkpointer records it in every
        snapshot, and a resume must pass an equal one, else ResumeRefused names
        the differing field and the snapshot is kept; a snapshot with no
        identity, or a resume with none, is refused the same way.
        """
        raise NotImplementedError


class Checkpointer(ABC):
    """Persists a run snapshot so a plan can resume after a crash or a pause.

    A snapshot is a plain dict (``cursor`` + ``state`` + ``trace`` + the
    run's request ``identity``, which an engine stamps in); the default
    engine writes one at each step boundary. Durability is keyed by ``run_key``,
    so concurrent runs don't collide. Implementations: an in-memory store for
    tests, a JSON file for cross-process recovery (see ``runtimes._checkpoint``).
    A pause also records ``paused_step``, the step allowed to consume a resume
    answer. A crash snapshot or older snapshot without it never arms an answer.
    When ``step_done`` is set, ``cursor`` names a finished step whose routing
    failed; resume retries its outgoing edges without running that step again.
    A failed ordinary boundary save after an authorized effect attempts a
    ``result_not_saved`` refusal marker with the finished cursor and the prior
    snapshot's state and trace (initial public state if this run has saved or
    resumed none, empty state if that cannot be serialized). The routing-failure save uses
    the same fallback. The original error propagates, with save failures in
    its cause chain. If the marker save fails too, the older snapshot remains
    and resume can repeat the effect. No snapshot is saved before a body runs.
    Pauses restart their step; a failed pause save keeps the previous snapshot.
    """

    @abstractmethod
    def save(self, key: str, snapshot: dict) -> None:
        """Persist ``snapshot`` under ``key`` (overwriting any prior one)."""
        raise NotImplementedError

    @abstractmethod
    def load(self, key: str) -> Optional[dict]:
        """Return the snapshot saved under ``key``, or ``None`` if there is none."""
        raise NotImplementedError

    @abstractmethod
    def clear(self, key: str) -> None:
        """Drop the snapshot under ``key`` (called when a run completes)."""
        raise NotImplementedError

    def where(self, key: str) -> str:
        """Name the snapshot under ``key`` for a message telling a user what
        to remove; a store with a path overrides this to give it."""
        return "the checkpoint %r" % key

    def hold(self, key: str) -> ContextManager[None]:
        """Hold ``key`` for the one run working from it: a caller enters this
        before it loads a snapshot to resume and leaves it when the run ends.
        A store two processes can share overrides it, raises RunBusy while
        another run holds the key, and frees it when the holder dies; here,
        for a store one process keeps to itself, it holds nothing."""
        return contextlib.nullcontext()


class ResumeRefused(RuntimeError):
    """A resume the saved run's request identity does not allow, as the exit
    helper's three parts: what is wrong, on which snapshot, what to do next."""

    def __init__(self, what: str, on: str, next_step: str) -> None:
        super().__init__("%s: %s; %s" % (what, on, next_step))
        self.parts = (what, on, next_step)


class RunBusy(ResumeRefused):
    """A run asked for a checkpoint key another run holds (Checkpointer.hold).

    A ResumeRefused with the same ``parts``: raised before any step, with the
    snapshot kept for the run that is working from it."""


class Pause(Exception):
    """Raised by ``interrupt`` to suspend a run pending human input.

    Engines catch this, checkpoint, and return a ``paused`` RunResult carrying
    the payload. Callers never raise it directly -- they call ``interrupt``.
    """

    def __init__(self, payload=None):
        super().__init__("paused")
        self.payload = payload


def interrupt(state: dict, payload=None):
    """Request human input from a step body or its fan-out items function.

    On the first encounter the run **suspends**: the caller receives a ``paused``
    RunResult whose ``interrupt`` is ``payload``. When the run is resumed with a
    value, the step restarts and its first interrupt **returns that value**.
    A later interrupt pauses again. The engine
    injects the actual mechanism under ``state["_interrupt"]`` so this stays
    vendor-neutral; calling it outside a run raises RuntimeError.
    """
    impl = state.get("_interrupt")
    if impl is None:
        raise RuntimeError("interrupt() called outside a runtime run")
    return impl(payload)
