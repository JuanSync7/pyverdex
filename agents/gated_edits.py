"""
title: The gated edit loop two agents share
layer: backend
public_api: yes
summary: What agents/doc_reviewer and agents/practice_refactor do the same way, in one place: run a scripts/ doer as a bounded child (run_doer), prove a green gate before any edit (baseline), read one bounded edit spec from a model's reply (parse_spec), save it or the chunk the model declined (proposed), apply it through scripts/apply_refactor.py bound to the chunk's own file and record it as landed or skipped (apply), the loop's step order and guards (loop_plan), and start or resume the durable run (run_loop). Each agent keeps what differs: how it finds its chunks, its prompt, its report, the state key its landed files go under, and what it checks before a saved run is resumed. The step names and state keys are what a saved snapshot holds, so changing one strands every run in flight. A reply nested past the depth limit raises JsonTooDeep from parse_spec, and each agent says what that means for its run.
"""

from __future__ import annotations

import contextlib
import json
import logging
import os
import sys
from collections.abc import Callable, Mapping, Sequence
from typing import Any

from agents.tree_runtime import runtime_for
from models import approve_resume
from runtimes import (
    END,
    MODEL_CALL,
    READ_ONLY,
    WRITES,
    Checkpointer,
    Edge,
    FileCheckpointer,
    Plan,
    Step,
)
from scripts import tool_reports
from scripts.resource_limits import run_tool

from backend.util import JsonTooDeep, check_json_depth

__all__ = [
    "JsonTooDeep",
    "apply",
    "baseline",
    "loop_plan",
    "parse_spec",
    "proposed",
    "run_doer",
    "run_loop",
]

State = dict[str, Any]
# (args, stdin=None, *, root) -> (returncode, stdout, stderr), as run_doer is.
Run = Callable[..., tuple[int, str, str]]

_REPO = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
_CKPT_DIR = os.path.join("wiki", ".runtime")  # gitignored; durable run snapshots
_GATE_TOOL = "scripts/run_make_target.py"
_APPLY_TOOL = "scripts/apply_refactor.py"
_LOG = logging.getLogger(__name__)


def run_doer(
    args: Sequence[str], stdin: str | None = None, *, root: str | None
) -> tuple[int, str, str]:
    """Invoke a repo script via its CLI (tools are consumed as CLIs, never
    imported), under the interpreter running this agent. *stdin*, when given,
    is piped to the child: an edit spec reaches apply_refactor this way.
    Bounded by scripts/resource_limits.py run_tool: past config/project.json
    agents.tool_timeout_seconds or agents.tool_max_output_bytes the child's
    session is ended and ChildTimedOut or ChildOutputTooLarge names the key.
    Both keys are read from *root*, the tree the tool acts on: the gate runner
    reads its make_targets limit there, so the time limit is checked against
    the limit that runner really uses, never this checkout's.
    """
    proc = run_tool([sys.executable, *args], cwd=_REPO, stdin_text=stdin, root=root)
    return proc.returncode, proc.stdout, proc.stderr


def baseline(state: State, run: Run) -> State:
    """Read-only: the gate must be green BEFORE any edit (run_make_target), or
    the loop's guard ends the run with nothing attempted. An unreadable report
    raises ToolReportUnreadable before any proposal."""
    # A red gate exits non-zero with its report, so the report, not the exit
    # status, says whether the baseline is green.
    rc, out, err = run(
        [_GATE_TOOL, state["gate"], "--json", "--dir", state["root"]],
        root=state["root"],
    )
    res = tool_reports.read_report(
        _GATE_TOOL, rc, out, err, state["root"], container=dict
    )
    return {
        "baseline_green": tool_reports.require_field(
            _GATE_TOOL, res, "ok", bool, state["root"]
        )
    }


def parse_spec(reply: str) -> dict[str, Any] | None:
    """A bounded edit spec from the model's *reply*, or None to decline the
    chunk: text that is not JSON, an empty edit list, or a reply that names a
    gate. Tolerates a ```json ...``` fence. Raises JsonTooDeep for JSON nested
    past the depth limit."""
    text = reply.strip()
    if text.startswith("```"):
        lines = text.splitlines()
        lines = lines[1:] if lines and lines[0].startswith("```") else lines
        if lines and lines[-1].strip().startswith("```"):
            lines = lines[:-1]
        text = "\n".join(lines).strip()
    try:
        data = json.loads(text)
        check_json_depth(data)
    except RecursionError as exc:
        raise JsonTooDeep(str(exc)) from exc
    except JsonTooDeep:
        raise
    except ValueError:  # noqa: DROP001 -- a reply that is not JSON declines the chunk, as documented
        return None
    if not isinstance(data, dict):
        return None
    edits = data.get("edits")
    if not isinstance(edits, list) or not edits:
        return None
    # The gate is the run's (--gate), never the reply's: a reply that names one
    # is trying to choose its own judge, so it is declined, fail-closed, rather
    # than stripped and applied.
    if "gate" in data:
        return None
    return data


def proposed(state: State, spec: dict[str, Any] | None, *, chunk_key: str) -> State:
    """What the propose step saves once the model was asked: *spec*, and with
    none the current chunk's (*chunk_key* id, path) among the `declined`, so
    the report tells a declined chunk from one the gate rolled back."""
    declined = tuple(state.get("declined", ()))
    if spec is None:
        chunk = state["chunks"][state["cursor"]]
        declined += ((chunk.get(chunk_key, ""), chunk["path"]),)
    return {"spec": spec, "declined": declined}


def _landed_files(
    state: State, run: Run, spec: Mapping[str, Any], path: str, chunk_id: str
) -> list[str] | None:
    """The files *spec* changed with the gate green, or None when it was
    refused or rolled back and the tree is as it was. Raises RuntimeError when
    the tree may not be, or another refactor holds the journal."""
    # --allow binds the apply to the chunk the model was shown, so the reply's
    # edits[].file cannot reach any other file; an empty one binds to no file.
    rc, out, err = run(
        [
            _APPLY_TOOL,
            "--spec",
            "-",
            "--root",
            state["root"],
            "--gate",
            state["gate"],
            "--allow",
            path,
            "--json",
        ],
        stdin=json.dumps(spec),
        root=state["root"],
    )
    # A refused or rolled-back edit exits non-zero with its report, so the
    # report says whether the edit landed.
    res = tool_reports.read_report(
        _APPLY_TOOL, rc, out, err, state["root"], container=dict
    )

    def field(name: str, kind: type, item_type: type | None = None) -> Any:
        return tool_reports.require_field(
            _APPLY_TOOL, res, name, kind, state["root"], item_type=item_type
        )

    for name, kind in (("journal_conflict", bool), ("lock_busy", bool), ("error", str)):
        if name in res:
            field(name, kind)
    recovered_paths = field("recovered", list, str)
    if res.get("journal_conflict") or res.get("lock_busy"):
        raise RuntimeError(
            "apply_refactor journal conflict or lock busy: %s"
            % res.get(
                "error", "inspect the configured journal and lock before retrying"
            )
        )
    # Missing verdicts include failed restores: no later chunk is safe.
    if "applied" not in res or (
        isinstance(res.get("error"), str) and res["error"].startswith("RollbackError:")
    ):
        raise RuntimeError(
            "apply_refactor stopped on chunk %s: tree may be unrestored; "
            "inspect the tree and retained journal before retrying: %s"
            % (chunk_id, res.get("error", "missing applied verdict"))
        )
    landed = field("applied", bool)
    for recovered in recovered_paths:
        _LOG.info("Recovered refactor target: %s", recovered)
    if landed:
        files: list[str] = field("files", list, str)
        return files
    if "error" in res:
        _LOG.warning("Skipped refactor chunk %s: %s", chunk_id, res["error"])
    return None


def apply(state: State, run: Run, *, landed: str, chunk_key: str) -> State:
    """Writes: apply the proposed spec through the gated doer, advance the
    cursor. A chunk's files go under the state key *landed* only when the gate
    stays green; anything else (no spec, an intact-tree refusal, a red gate)
    puts its id, the chunk's *chunk_key*, in `skipped`.

    A durable journal restores originals on red or at startup after a crash.
    Recovery paths are logged. A conflict or busy lock stops for inspection;
    an intact-tree refusal skips the chunk and logs its error. A failed
    rollback or unexplained missing verdict stops with the unrestored warning,
    and an unreadable report raises ToolReportUnreadable, each before the next
    chunk.
    """
    chunk = state["chunks"][state["cursor"]]
    chunk_id = chunk.get(chunk_key, "")
    done = list(state.get(landed, ()))
    skipped = list(state.get("skipped", ()))
    spec = state.get("spec")
    files = (
        _landed_files(state, run, spec, chunk.get("path", ""), chunk_id)
        if spec
        else None
    )
    if files is None:
        skipped.append(chunk_id)
    else:
        done.extend(files)
    return {
        "cursor": state["cursor"] + 1,
        "spec": None,
        landed: tuple(done),
        "skipped": tuple(skipped),
    }


def _more(state: State) -> bool:
    """Loop guard: authorized, and a chunk is left (one per step)."""
    return bool(state.get("execute")) and state.get("cursor", 0) < len(
        state.get("chunks", [])
    )


def _wants_edits(state: State) -> bool:
    """True when authorized to edit a green tree that has chunks to touch."""
    return bool(state.get("baseline_green")) and _more(state)


def loop_plan(
    name: str,
    gather: Sequence[Step],
    *,
    baseline: Callable[[State], State],
    propose: Callable[[State], State],
    apply: Callable[[State], State],
) -> Plan:
    """The plan *name*: the read-only *gather* steps in order, the green
    baseline, then propose and apply once per chunk, a step each, so the
    runtime snapshots after every apply and a crash resumes at the cursor
    without proposing an accepted chunk again. A dry run, a red baseline and an
    empty work list each end after the baseline."""
    order = [*(step.name for step in gather), "baseline"]
    return Plan(
        name=name,
        entry=order[0],
        steps=(
            *gather,
            Step("baseline", READ_ONLY, baseline),
            Step("propose", MODEL_CALL, propose),
            Step("apply", WRITES, apply),
        ),
        edges=(
            *(Edge(a, b) for a, b in zip(order, order[1:], strict=False)),
            Edge("baseline", "propose", when=_wants_edits),
            Edge("baseline", END),
            Edge("propose", "apply"),
            Edge("apply", "propose", when=_more),
            Edge("apply", END),
        ),
    )


def run_loop(
    plan: Plan,
    init: State,
    *,
    identity: Mapping[str, object],
    runtime: str | None,
    checkpointer: Checkpointer | None,
    run_key: str,
    max_model_calls: int | None,
    check_saved: Callable[[State, str], None],
) -> State:
    """Run *plan* from *init*, or resume the run saved under *run_key*, and
    return its final state. An execute run with no *checkpointer* of the
    caller's snapshots to <root>/wiki/.runtime. The run holds *run_key* from
    before it looks for a saved run until it ends, so a second run of the same
    key raises runtimes.RunBusy at once and a crashed one blocks nobody.

    A saved run is first handed to *check_saved* with its state and the
    snapshot's name, which raises to refuse it; an execute run is then held to
    the approved model and *max_model_calls* (models.approve_resume), and the
    runtime refuses one whose request *identity* differs. Every refusal comes
    before any step and keeps the snapshot."""
    execute = init["execute"]
    if checkpointer is None and execute:
        checkpointer = FileCheckpointer(os.path.join(init["root"], _CKPT_DIR))
    kwargs: dict[str, Any] = {"execute": execute, "identity": identity}
    if checkpointer is not None:
        kwargs["checkpointer"] = checkpointer
        kwargs["run_key"] = run_key
    # Held from before the snapshot is read: a second run that read it while
    # the first was still working would propose and apply the same chunks.
    with (
        contextlib.nullcontext() if checkpointer is None else checkpointer.hold(run_key)
    ):
        saved = None if checkpointer is None else checkpointer.load(run_key)
        if (
            checkpointer is not None and saved is not None
        ):  # a prior run crashed -> resume
            left = saved["state"]
            where = checkpointer.where(run_key)
            check_saved(left, where)
            if execute:
                approve_resume(
                    where=where,
                    saved_model=left.get("model"),
                    model=init["model"],
                    left=len(left.get("chunks", ())) - left.get("cursor", 0),
                    cap=max_model_calls or 0,
                )
            kwargs["resume"] = None
        state: State = (
            runtime_for(runtime, init["root"]).run(plan, init, **kwargs).state
        )
    return state
