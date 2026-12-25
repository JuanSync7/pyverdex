"""
title: Practice refactor brain
layer: backend
public_api: no
summary: Plan: walk the corpus KG -> gate a green baseline -> (propose -> apply+gate+rollback) one chunk per step; on a durable Runtime. An execute run needs its approved count of model calls: every call goes through one run's models.ModelMeter, and a resumed run is first checked against the approved model and count (models.approve_resume). A saved run is continued only by the request that made it: the snapshot records the root, practice, a SHA-256 digest of the practice's config/practices.json definition as resolved at the start (field `practice definition`; config_loader reads the requested root, and a failed read or parse raises ConfigError rather than digesting as an absent row), gate, chunk bound and execute flag, and a resume under any other is refused naming the field before any step, in either runtime: models.RunNotApproved for a changed root, gate or execute flag (models.approve_same_flags runs first), runtimes.ResumeRefused for the rest. Every tool child runs through scripts/resource_limits.py run_tool, held to the refactored root's config/project.json `agents.tool_timeout_seconds` and `agents.tool_max_output_bytes`, the root whose make_targets gate keys the gate runner it starts reads, so the time limit is checked against that runner's own limit: past either its session is ended and the step raises ChildTimedOut or ChildOutputTooLarge naming the key. The walk and proposal use the served levels of the checkout whose corpus is read. The walk keeps a chunk only when config_loader.is_served keeps its corpus node and config_loader.is_served_now keeps the level its file states on disk now (scripts/corpus_level.py stated_now), and the propose step asks that level again, so a file reclassified after the corpus was built, or one whose level cannot be read, never reaches a prompt. refactor is given a root or a corpus, never both, and scripts/corpus_level.py checkout derives the other before any step (this checkout when neither; a relative path is the caller's directory's), raising NotACheckout for both, for an empty root, for a corpus that is not some checkout's wiki/corpus.json, or for a corpus that does not exist; the walk hands query_corpus that root alone as `--root`, so it reads the root's own corpus; a walk query_corpus refuses raises WalkRefused, a RuntimeError carrying report()'s three parts, before the baseline gate or any model call. The apply doer recovers interrupted targets before the next spec; recovered paths are logged, and journal_conflict or lock_busy stops the loop for inspection or retry. A refusal after the startup journal check that leaves no edit carries applied false and skips the chunk with its error. A failed rollback or unexplained missing applied verdict stops with the chunk and a warning that the tree may be unrestored. Consumed report fields are required with their JSON types; a missing or mistyped field raises ToolReportUnreadable. Blank, non-JSON, too deeply nested or wrong-shaped walk, baseline and apply reports raise the shared scripts/tool_reports.py ToolReportUnreadable, before baseline, proposal or the next chunk respectively; readable nonzero baseline and apply reports keep their verdicts. Model declines are checkpointed as declined (chunk id, path) pairs, also retained in skipped for compatibility; the command reports their count and paths apart from accepted edits and other skips.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
from collections.abc import Collection
from dataclasses import dataclass

from agents import gated_edits
from models import (
    IncompleteReply,
    ModelBackend,
    ModelMeter,
    approve_same_flags,
    get_model,
)
from runtimes import READ_ONLY, Step
from scripts import config_loader, corpus_level, tool_reports

__all__ = ["refactor", "propose", "RefactorReport", "WalkRefused"]


class WalkRefused(RuntimeError):
    """A corpus walk query_corpus refuses, as report()'s three parts."""

    def __init__(self, what, on, next_step):
        super().__init__("%s: %s; %s" % (what, on, next_step))
        self.parts = (what, on, next_step)


_REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
_PRACTICES = os.path.join("config", "practices.json")
_REGISTRY_REPAIR = (
    "config/practices.json needs a practices list of objects; repair the registry"
)


@dataclass(frozen=True)
class RefactorReport:
    """What a practice-refactor pass walked, applied, and skipped — with provenance.

    Every accepted chunk (`refactored`) passed the gate; every `skipped` chunk
    either drew no bounded edit or would have turned the gate red (so it was
    rolled back). `baseline_green` records whether the tree was green *before*
    refactoring — a red baseline means nothing was attempted.
    `declined` holds (chunk id, path) pairs declined by the model, also
    present in `skipped` for compatibility, separately from accepted edits.
    """

    practice: str
    baseline_green: bool
    candidates: tuple  # tuple[str, ...] — node_ids in the walked neighbourhood
    refactored: tuple  # tuple[str, ...] — files whose edit passed the gate
    skipped: tuple  # tuple[str, ...] — node_ids no accepted edit was made for
    preview: str  # the prompt the first chunk WOULD send (dry-run)
    dry_run: bool
    declined: tuple = ()  # (chunk id, path) pairs the model declined


# The runner every step starts a doer through, looked up here at call time.
_run = gated_edits.run_doer


def _system_prompt():
    with open(
        os.path.join(os.path.dirname(__file__), "prompt.md"), encoding="utf-8"
    ) as fh:
        return fh.read()


def _load_practice(corpus_root, practice):
    """Return the named practice's registry row, or None if it is not registered.

    A missing registry raises ConfigAbsent through the shared loader.
    Other loader refusals retain their diagnostics and add registry repair guidance.
    A registry without a list of objects raises ConfigUnreadable, so the
    caller reports the file and repair as CONFIG.
    """
    path = os.path.join(corpus_root, _PRACTICES)
    try:
        data = config_loader.read(corpus_root, _PRACTICES)
    except config_loader.ConfigUnreadable as exc:
        raise config_loader.ConfigUnreadable(
            exc.path or path,
            exc.lines + [_REGISTRY_REPAIR],
            conflict_line=exc.conflict_line,
            unchecked=exc.unchecked,
        ) from exc
    rows = data.get("practices")
    if not isinstance(rows, list) or not all(isinstance(row, dict) for row in rows):
        raise config_loader.ConfigUnreadable(
            path,
            [_REGISTRY_REPAIR],
        )
    for row in rows:
        if row.get("id") == practice:
            return row
    return None


def _definition_digest(pdef):
    """SHA-256 of the canonical JSON of a practice's registry row (None, a
    practice the registry does not hold, digests as JSON null), so a changed
    definition, or one added or removed since the run began, is a different
    digest."""
    canonical = json.dumps(pdef, sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canonical.encode("utf-8")).hexdigest()


def _practice_query(practice, pdef):
    """The retrieval query for the KG walk: the practice's own words when known.

    A practice's tags/title scope its checks to corpus nodes carrying those tags
    (the graph tells us where the rule is even relevant); fall back to the raw id
    when the practice is not in the registry.
    """
    if not pdef:
        return practice
    parts = [
        practice,
        pdef.get("id") or "",
        pdef.get("title") or pdef.get("name") or "",
        pdef.get("summary") or "",
    ]
    parts.extend(pdef.get("tags") or [])
    return " ".join(p for p in parts if p)


def _propose_prompt(practice, pdef, node):
    """The per-chunk prompt: the named practice + one chunk to refactor toward it."""
    rule = ""
    if pdef:
        rule = "%s (%s): %s" % (
            pdef.get("title") or pdef.get("name") or practice,
            pdef.get("tier") or "",
            pdef.get("summary") or "",
        )
    return (
        _system_prompt() + "\n\n# Practice to apply\n%s\n%s\n\n# Chunk to refactor\n"
        "node_id: %s\npath: %s\ntags: %s\n---\n%s\n"
        % (
            practice,
            rule,
            node.get("node_id", ""),
            node.get("path", ""),
            ", ".join(node.get("tags") or []),
            node.get("text_excerpt") or node.get("summary") or "",
        )
    )


def _parse_spec(reply, practice):
    """A bounded edit spec from the model reply (gated_edits.parse_spec), or
    None to decline, so a chunk the model can't safely edit is simply skipped —
    never a half-formed write. A reply nested past the depth limit raises
    WalkRefused with a bounded-reply remedy.
    """
    try:
        spec = gated_edits.parse_spec(reply)
    except gated_edits.JsonTooDeep as exc:
        raise WalkRefused(
            "model reply cannot be decoded",
            "the edit spec is nested too deeply",
            "retry with a bounded edit spec",
        ) from exc
    if spec is not None:
        spec.setdefault("practice", practice)
    return spec


def _served(nodes, served=None):
    """The members of *nodes* at a level in *served*, or in this repository's
    ``corpus.served_visibilities`` when None. A node that states no level, or a
    level outside the vocabulary, is dropped: absent, never assumed open, by
    config_loader.is_served, the decision every corpus reader shares."""
    if served is None:
        served = config_loader.served_visibilities(_REPO)
    return [n for n in nodes if config_loader.is_served(n, served)]


def _served_now(nodes, root):
    """The members of *nodes* whose files under *root* may be sent as they are
    on disk now: config_loader.is_served_now over scripts/corpus_level.py
    stated_now, at *root*'s ``corpus.served_visibilities``. A file
    reclassified after the corpus was built, or one whose level cannot be
    read now, is dropped, so its text never reaches a prompt. One walk supplies
    every alias's README chain using the corpus's recorded exclusions; a
    legacy corpus without exclusions conservatively includes all aliases."""
    served = config_loader.served_visibilities(root)
    if not nodes:
        return []
    try:
        with open(os.path.join(root, corpus_level.CORPUS_PATH), encoding="utf-8") as fh:
            corpus = json.load(fh)
        config_loader.check_json_depth(corpus)
        if not isinstance(corpus, dict):
            raise ValueError("the corpus is not an object")
        walked = corpus_level.chain_walk(
            root, corpus_level.leave_out_from_record(root, corpus.get("leave_out", []))
        )
    except (OSError, ValueError, RecursionError) as exc:
        raise WalkRefused(
            "the live corpus chain cannot be read",
            corpus_level.CORPUS_PATH,
            "rebuild the corpus and repair unreadable directories, then rerun",
        ) from exc
    return [
        n
        for n in nodes
        if config_loader.is_served_now(
            n, served, corpus_level.stated_now(root, n.get("path"), walked)
        )
    ]


def propose(
    practice: str,
    practice_def: dict | None,
    node: dict,
    *,
    backend: ModelBackend,
    served: Collection[str] | None = None,
) -> dict | None:
    """The agent's one model call: ONE bounded edit spec moving the corpus
    *node* toward *practice* (its config/practices.json row *practice_def*, or
    None when the registry has none), from *backend*; None when the model
    declines, the reply does not parse, or it names its own gate. A node at a
    level outside *served* (None reads ``corpus.served_visibilities``) is None
    with no model call, so its text never reaches a prompt. The plan's propose
    step and the eval harness (evals/_doers.py) both call it; the step first
    asks the level the chunk's file states on disk now."""
    if not _served([node], served):
        return None
    if not node.get("path"):
        # An apply is bound to the chunk's own file (--allow), so a chunk with
        # no path can never be applied; declining here spends no model call.
        return None
    try:
        reply = backend.run(_propose_prompt(practice, practice_def, node))
    except IncompleteReply as exc:
        logging.getLogger(__name__).warning("Declined chunk %s: %s", node["path"], exc)
        return None
    spec: dict | None = _parse_spec(reply, practice)
    return spec


# --- plan steps: each returns a dict merged into the run state -----------------
# Deterministic logic stays in pure-stdlib scripts/ doers invoked as CLIs; these
# steps orchestrate them. The model is reached only in `propose` (MODEL_CALL) and
# the tree is touched only in `apply` (WRITES), so the runtime skips BOTH unless
# execute=True — a dry-run walks the graph and gates the baseline, nothing more.


def _walk(state):
    """Read-only: walk the corpus KG for the practice's neighbourhood
    (query_corpus). Nonzero status raises WalkRefused; an unreadable list
    raises ToolReportUnreadable before baseline."""
    pdef = _load_practice(state["root"], state["practice"])
    query = _practice_query(state["practice"], pdef)
    rc, out, err = _run(
        [
            "scripts/query_corpus.py",
            query,
            "--max-nodes",
            str(state["max_nodes"]),
            "--root",
            state["root"],
        ],
        root=state["root"],
    )
    if rc != 0:
        raise WalkRefused(
            "the corpus cannot be walked",
            "query_corpus exited %d under %s: %s"
            % (rc, state["root"], err.strip() or "it wrote nothing to stderr"),
            "fix what query_corpus names, then rerun",
        )
    hits = tool_reports.read_report(
        "scripts/query_corpus.py", rc, out, err, state["root"], container=list
    )
    # The preview prompt carries a chunk's text too, so the cut comes first.
    hits = _served_now(hits, state["root"])
    preview = _propose_prompt(state["practice"], pdef, hits[0]) if hits else ""
    return {
        "practice_def": pdef,
        "candidates": tuple(h.get("node_id", "") for h in hits),
        "chunks": hits,
        "preview": preview,
        "cursor": 0,
        "refactored": (),
        "skipped": (),
    }


def _baseline(state):
    """Read-only: gate the tree green BEFORE refactoring. A dirty tree yields a
    dirty refactor, so a red gate ends the run with nothing attempted."""
    return gated_edits.baseline(state, _run)


def _propose(state, meter):
    """Model-call: draft ONE bounded edit spec for the chunk at the cursor, on
    the run's counted backend (*meter*).

    One chunk per step (not the whole loop) so the runtime checkpoints after each
    apply — a crash mid-refactor resumes at the cursor and accepted chunks are not
    re-proposed.
    """
    node = state["chunks"][state["cursor"]]
    if not node.get("path"):
        # Checked here as well as in propose, so a pathless chunk never builds
        # a backend.
        return {"spec": None}
    if not _served_now([node], state["root"]):
        # Asked again here, not only at the walk: a run resumed from a
        # snapshot may hold a chunk whose file was reclassified since.
        return {"spec": None}
    spec = propose(
        state["practice"],
        state.get("practice_def"),
        node,
        backend=meter.backend(),
        served=config_loader.served_visibilities(state["root"]),
    )
    return gated_edits.proposed(state, spec, chunk_key="node_id")


def _apply(state):
    """Writes: apply the proposed spec through the gated doer, advance the
    cursor. The agent cannot mark a chunk done unless it satisfies the very
    `make verify` it gates on."""
    return gated_edits.apply(state, _run, landed="refactored", chunk_key="node_id")


def _plan(meter):
    """The refactor plan, its model step bound to this run's counted backend:
    the backend is the run's own, never one a step builds from saved state."""
    return gated_edits.loop_plan(
        "practice_refactor",
        (Step("walk", READ_ONLY, _walk),),
        baseline=_baseline,
        propose=lambda state: _propose(state, meter),
        apply=_apply,
    )


def refactor(
    practice,
    *,
    execute=False,
    model=None,
    corpus=None,
    root=None,
    max_nodes=8,
    gate="verify",
    runtime=None,
    checkpointer=None,
    run_key="practice_refactor",
    max_model_calls=None,
):
    """Walk the corpus KG for a NAMED practice and refactor each chunk toward it,
    gating every applied edit on ``make <gate>`` (default ``verify``).

    The pipeline is a neutral ``Plan`` executed by a ``Runtime`` (default the
    pure-stdlib ``inprocess`` engine; ``runtime="langgraph"`` runs the same plan
    on LangGraph). The model-backed ``propose`` and the tree-touching ``apply``
    run only when ``execute=True`` (dry-run default): a dry run walks the graph
    (so ``candidates`` and ``preview`` are populated) and gates the read-only
    baseline, but proposes and writes nothing.

    When actually refactoring, the loop is **durable**: each chunk is its own
    step, so the runtime snapshots after every apply and a crash mid-refactor
    **resumes** at the cursor instead of re-proposing accepted chunks. By default
    a ``FileCheckpointer`` under ``wiki/.runtime`` is used and a leftover snapshot
    (from a prior crash) is auto-resumed; pass your own ``checkpointer`` to
    override. The model comes via ``models.get_model(model)`` — never a provider;
    edits land only through the gated ``apply_refactor`` doer, never a raw write.

    An execute run needs ``max_model_calls``, the approved count, or raises
    ValueError: every model call goes through one ``models.CountedModel`` of
    that count, so the call past it raises ``models.CallCapReached``. A saved
    run is resumed only on the same model and with no more chunks left than
    that count; otherwise ``models.RunNotApproved`` is raised before any step.
    It is resumed only by the request that made it (the root, ``practice``, a
    digest of that practice's ``config/practices.json`` definition, ``gate``,
    ``max_nodes`` and ``execute``); under another,
    ``runtimes.ResumeRefused`` names the differing field before any step and
    the snapshot is kept.
    Before that identity check, every resume also compares root (by resolved
    path), gate and execute with this call; a changed or unrecorded field raises
    ``models.RunNotApproved`` before any step, naming the checkpoint to discard.

    ``root`` or ``corpus`` names the checkout refactored, never both
    (scripts/corpus_level.py checkout): ``root`` is the checkout (``None`` =
    this one), ``corpus`` its ``wiki/corpus.json``, a relative one taken
    from the caller's directory. The walk reads that checkout's corpus and
    files; both given, a corpus that does not exist, or one that is not
    some checkout's ``wiki/corpus.json``, raises corpus_level.NotACheckout, a ValueError,
    before any step.
    """
    if execute and max_model_calls is None:
        raise ValueError(
            "refactor(execute=True) needs max_model_calls, the approved model-call count"
        )
    # Absolute, from the caller's directory: a tool child runs in this
    # checkout, and is handed the root alone, so it reads that root's corpus.
    root, _ = corpus_level.checkout(
        root, corpus, _REPO, name=config_loader.checkout_name
    )
    init = {
        "practice": practice,
        "model": model,
        "root": root,
        "max_nodes": max_nodes,
        "gate": gate,
        "execute": execute,
    }
    # The request a snapshot is resumed for: a resume under another is refused.
    # The walk caches the practice's definition in the snapshot, so the id alone
    # would let a resume continue under text config/practices.json no longer
    # holds; its digest, resolved now, binds the resume to the text the run began
    # with. The tree's own state is not bound: the run's edits change it.
    identity = {
        "root": root,
        "practice": practice,
        "practice definition": _definition_digest(_load_practice(root, practice)),
        "gate": gate,
        "max_nodes": max_nodes,
        "execute": execute,
    }

    def check_saved(state, where):
        left = dict(state)
        if isinstance(left.get("root"), str) and left["root"]:
            left["root"] = os.path.realpath(left["root"])
        approve_same_flags(
            where=where,
            saved=left,
            asked={
                "root": os.path.realpath(root),
                "gate": gate,
                "execute": execute,
            },
        )

    meter = ModelMeter(model, max_model_calls or 0, get_model)
    st = gated_edits.run_loop(
        _plan(meter),
        init,
        identity=identity,
        runtime=runtime,
        checkpointer=checkpointer,
        run_key=run_key,
        max_model_calls=max_model_calls,
        check_saved=check_saved,
    )
    return RefactorReport(
        declined=tuple(tuple(pair) for pair in st.get("declined", ())),
        practice=practice,
        baseline_green=bool(st.get("baseline_green", False)),
        candidates=tuple(st.get("candidates", ())),
        refactored=tuple(st.get("refactored", ())),
        skipped=tuple(st.get("skipped", ())),
        preview=st.get("preview", ""),
        dry_run=not execute,
    )
