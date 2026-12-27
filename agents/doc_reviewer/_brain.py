"""
title: Doc reviewer brain
layer: backend
public_api: no
summary: The doc reviewer's plan: gather the findings of review_docs, retrieve the style guide's rules, check that the gate is green, then ask the model for one edit per finding and keep it only if the gate stays green. A dry run calls no model.

A file's text reaches the model only when its corpus node and the level the file
states on disk now are both served; anything else is withheld and reported with the
reason. Only the configured style guide's own nodes count as rules, so no other
document is sent as if it were the guide.

A run is continued only by the request that made it. The snapshot records the root,
a digest of the guide, the gate, the chunk bound and the execute flag; another
request raises ResumeRefused naming the field. Model calls are counted against the
approved number.

An unreadable tool report raises ToolReportUnreadable; it is never read as zero
findings, a red baseline or a declined chunk. A chunk the apply tool refuses without
leaving an edit is skipped with its error. A failed rollback, a journal conflict or
a busy lock stops the loop, because the tree may not be restored.

A tool child is held to the `agents.tool_*` limits of the reviewed root, not of this
checkout, because the gate runner it starts reads that root's limits.
"""

from __future__ import annotations

import hashlib
import json
import logging
import os
from dataclasses import dataclass

from agents import gated_edits
from models import IncompleteReply, ModelMeter, get_model
from runtimes import READ_ONLY, ResumeRefused, Step
from scripts import config_loader, corpus_level, tool_reports
from scripts.tool_reports import ToolReportUnreadable

from backend.util import check_json_depth

__all__ = ["review", "DocReviewReport", "RulesRefused", "ToolReportUnreadable"]


class RulesRefused(RuntimeError):
    """A style-rule retrieval that cannot give the rules, as report()'s
    three parts."""

    def __init__(self, what, on, next_step):
        super().__init__("%s: %s; %s" % (what, on, next_step))
        self.parts = (what, on, next_step)


_REPO = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))


def _guide(root):
    """The configured guide, confined before either digesting or retrieval."""
    key = ("agents", "doc_style_guide")
    try:
        manifest = config_loader.read(root)
    except config_loader.ConfigAbsent:  # noqa: DROP001 -- a checkout without a manifest keeps the shipped guide default
        manifest = {}
    guide = config_loader.resolve(
        manifest,
        config_loader.rows(key),
        config_loader.CONFIG_FILE,
    )[key]
    # The corpus stores a normalised path with forward slashes, so a guide
    # written "./policy/style.md" has to be brought to that form to be found.
    guide = os.path.normpath(guide).replace(os.sep, "/")
    top = os.path.realpath(root)
    real = os.path.realpath(os.path.join(root, guide))
    if real != top and not real.startswith(top + os.sep):
        raise config_loader.ConfigUnreadable(
            guide, ["agents.doc_style_guide resolves outside the repository root"]
        )
    return guide


# The rules the model applies, retrieved from the corpus by these words so the
# prompt carries the guide's own text, not a paraphrase of it.
_RULE_QUERY = "documentation style roster discriminator Not for citation mention freshness updated"


@dataclass(frozen=True)
class DocReviewReport:
    """What a documentation review found, judged, applied and skipped.

    `stale`, `unresolved` and `rosters` are the deterministic facts
    (`review_docs.py`); `candidates` are the chunks the model was (or would be)
    asked about, in order; `applied` are files whose edit kept the gate green;
    `skipped` are chunks the model declined or whose edit was rolled back;
    `withheld` are (chunk id, why) pairs for findings never sent to a model,
    because the corpus does not place their file at a served level.
    `declined` holds (chunk id, path) pairs declined by the model, also
    present in `skipped` for compatibility, separately from accepted edits.
    """

    baseline_green: bool
    stale: int
    unresolved: int
    rosters: int
    candidates: tuple  # tuple[str, ...] — chunk ids, e.g. "mention:docs/a.md:4"
    applied: tuple  # tuple[str, ...] — files whose edit passed the gate
    skipped: tuple  # tuple[str, ...] — chunk ids with no accepted edit
    withheld: tuple  # tuple[tuple[str, str], ...] — (chunk id, why), never sent
    preview: str  # the prompt the first chunk WOULD send (dry-run)
    dry_run: bool
    change_openers: tuple | None = (
        None  # all advisory hits, independent of the chunk limit
    )
    declined: tuple = ()  # (chunk id, path) pairs the model declined


# The runner every step starts a doer through, looked up here at call time.
_run = gated_edits.run_doer


def _system_prompt():
    with open(
        os.path.join(os.path.dirname(__file__), "prompt.md"), encoding="utf-8"
    ) as fh:
        return fh.read()


def _read_lines(root, relpath, lineno, around=3):
    """The lines around `lineno` of a document, numbered — the chunk's own text,
    read by path as data (never imported), so the model edits what is there."""
    try:
        with open(os.path.join(root, relpath), encoding="utf-8") as fh:
            lines = fh.read().split("\n")
    except (OSError, ValueError):  # noqa: DROP001 -- context for the prompt only; apply_refactor reads the file again for the edit
        return ""
    lo, hi = max(0, lineno - 1 - around), min(len(lines), lineno + around)
    return "\n".join("%d: %s" % (i + 1, lines[i]) for i in range(lo, hi))


def _withhold(root):
    """A function giving, for a document's path, why a finding on it must
    not be sent to a model, or None when it may be.

    A file may be sent only when *root*'s corpus (its
    scripts/corpus_level.py CORPUS_PATH) has a node for
    it, config_loader.is_served keeps every such node at *root*'s
    `corpus.served_visibilities`, and config_loader.is_served_now keeps it at
    the level the file states on disk now (scripts/corpus_level.py
    stated_now), so a file reclassified after the corpus was built is
    withheld at its new level. Fail closed: a corpus or config that cannot
    be read withholds every finding, a file the corpus has no node for is
    withheld, its level unknown, and so is a file whose level on disk cannot
    be read. One walk supplies every alias's README chain using the corpus's
    recorded exclusions; a legacy corpus without exclusions conservatively
    includes all aliases."""
    try:
        served = config_loader.served_visibilities(root)
    except config_loader.ConfigError as exc:
        refused = "corpus.served_visibilities cannot be read (%s)" % (
            "; ".join(exc.lines) or exc.path or config_loader.CONFIG_FILE
        )
        return lambda path: refused
    corpus_path = os.path.join(root, corpus_level.CORPUS_PATH)
    try:
        with open(corpus_path, encoding="utf-8") as fh:
            corpus = json.load(fh)
        check_json_depth(corpus)
        nodes = corpus.get("nodes", []) if isinstance(corpus, dict) else None
        if not isinstance(nodes, list):
            raise ValueError("it holds no list of nodes")
        walked = corpus_level.chain_walk(
            root, corpus_level.leave_out_from_record(root, corpus.get("leave_out", []))
        )
    except (OSError, ValueError, RecursionError) as exc:
        unread = "the corpus at %s cannot be read (%s), so no file's level is known" % (
            corpus_path,
            exc,
        )
        return lambda path: unread
    by_path: dict = {}
    for n in nodes:
        if isinstance(n, dict) and n.get("path"):
            by_path.setdefault(n["path"], []).append(n)

    def why(path):
        found = by_path.get(path)
        if not found:
            return "%s has no corpus node, so its level is unknown" % path
        if not all(config_loader.is_served(n, served) for n in found):
            return "%s is at a level outside corpus.served_visibilities" % path
        now = corpus_level.stated_now(root, path, walked)
        if not all(config_loader.is_served_now(n, served, now) for n in found):
            return (
                "%s states a level outside corpus.served_visibilities on disk "
                "now, or none that can be read" % path
            )
        return None

    return why


def _guide_digest(root, guide):
    """Digest the guide's current bytes, or None when they cannot be read.

    A fresh retrieval checks visibility before sending rules and may return
    no rules for a dry run without a guide. A resume refuses unreadable bytes.
    """
    try:
        with open(os.path.join(root, guide), "rb") as fh:
            return hashlib.sha256(fh.read()).hexdigest()
    except OSError:  # noqa: DROP001 -- a fresh dry run may have no guide; resume refuses None before any cached rules are used
        return None


def _chunks(report, root, max_chunks, withhold):
    """The ordered work list from a review_docs JSON report, unresolved
    mentions, then change openers, then roster rows to judge, as (chunks, withheld): the first
    *max_chunks* findings *withhold* clears, each with its file's text, and a
    (chunk id, why) pair for every finding it does not, whose text is never
    read. Stale stamps are counted (`stale`) but never a chunk: a rule
    decides them, so the deterministic writer clears them
    (`make restamp-docs`), and while one is outstanding `make check-docs` is
    red, so a gated edit could never land and the baseline stops the run."""
    findings = (
        [
            {
                "id": "mention:%s:%d" % (m["path"], m["line"]),
                "kind": "mention",
                "path": m["path"],
                "line": m["line"],
                "finding": "`%s` resolves to nothing" % m["mention"],
                "around": 3,
            }
            for m in report["unresolved_mentions"]
        ]
        + [
            {
                "id": "opener:%s:%d" % (o["path"], o["line"]),
                "kind": "opener",
                "path": o["path"],
                "line": o["line"],
                "finding": "opens a thought with %r: keep a present claim, move a "
                "change report to the changelog" % o["phrase"],
                "around": 0,
            }
            # null when review_docs read no manifest: unchecked, nothing to judge.
            for o in report["change_openers"] or []
        ]
        + [
            {
                "id": "roster:%s:%s" % (r["path"], r["member"]),
                "kind": "roster",
                "path": r["path"],
                "line": r["line"],
                "finding": "Not for: %s" % r["not_for"],
                "around": 0,
            }
            for r in report["rosters"]
        ]
    )
    chunks: list = []
    withheld: list = []
    for f in findings:
        why = withhold(f["path"])
        if why is not None:
            withheld.append((f["id"], why))
            continue
        if len(chunks) < max_chunks:
            around = f.pop("around")
            f["text"] = _read_lines(root, f["path"], f["line"], around=around)
            chunks.append(f)
    return chunks, tuple(withheld)


def _propose_prompt(rules, chunk):
    """The per-chunk prompt: the guide's rules + one finding + the text it is about."""
    rule_text = "\n\n".join(
        "## %s\n%s"
        % (n.get("title", ""), n.get("text_excerpt") or n.get("summary") or "")
        for n in rules
    )
    # The rules are the configured guide's nodes, so the first one names it.
    guide = rules[0].get("path") if rules else None
    return (
        _system_prompt() + "\n\n# Rules (from %s, via the corpus)\n%s"
        "\n\n# Chunk to review\nkind: %s\npath: %s\nline: %d\nfinding: %s\n---\n%s\n"
        % (
            guide or "docs/guides/doc-style.md",
            rule_text,
            chunk["kind"],
            chunk["path"],
            chunk["line"],
            chunk["finding"],
            chunk["text"],
        )
    )


def _parse_spec(reply):
    """A bounded edit spec from the model reply (gated_edits.parse_spec), or
    None to decline the chunk, one nested past the depth limit included."""
    try:
        return gated_edits.parse_spec(reply)
    except gated_edits.JsonTooDeep:  # noqa: DROP001 -- an unreadable reply declines the chunk, as documented
        return None


# --- plan steps ---------------------------------------------------------------


def _review(state):
    """Read-only: the deterministic facts, from the review_docs doer's JSON."""
    rc, out, err = _run(
        ["scripts/jobs/review_docs.py", "--json", "--root", state["root"]],
        root=state["root"],
    )
    if rc != 0:
        raise ToolReportUnreadable(
            "scripts/jobs/review_docs.py failed",
            "scripts/jobs/review_docs.py exited %d under %s; its stderr: %s"
            % (rc, state["root"], err.strip() or "(empty)"),
            "fix what scripts/jobs/review_docs.py names, then rerun",
        )
    report = tool_reports.read_report(
        "scripts/jobs/review_docs.py", rc, out, err, state["root"], container=dict
    )
    tool = "scripts/jobs/review_docs.py"
    for field in ("findings", "unresolved_mentions", "rosters", "change_openers"):
        tool_reports.require_field(
            tool,
            report,
            field,
            (list, type(None)) if field == "change_openers" else list,
            state["root"],
            item_type=dict,
        )
    for field, text_fields in (
        ("unresolved_mentions", ("path", "mention")),
        ("rosters", ("path", "member", "not_for")),
        ("change_openers", ("path", "phrase")),
    ):
        for row in report[field] or []:
            for key in text_fields:
                tool_reports.require_field(tool, row, key, str, state["root"])
            tool_reports.require_field(tool, row, "line", int, state["root"])
    chunks, withheld = _chunks(
        report,
        state["root"],
        state["max_chunks"],
        _withhold(state["root"]),
    )
    return {
        "stale": len(report["findings"]),
        "unresolved": len(report["unresolved_mentions"]),
        "rosters": len(report["rosters"]),
        "change_openers": None
        if report["change_openers"] is None
        else tuple(
            (o["path"], o["line"], o["phrase"]) for o in report["change_openers"]
        ),
        "chunks": chunks,
        "candidates": tuple(c["id"] for c in chunks),
        "withheld": withheld,
        "cursor": 0,
        "applied": (),
        "skipped": (),
    }


def _retrieve(state):
    """Read-only: the style guide's rule nodes, from the corpus (query_corpus).
    A nonzero status raises RulesRefused. Unreadable output, including a
    deeply nested report or anything but a list of objects, raises
    ToolReportUnreadable. No nodes on an execute run also raises RulesRefused,
    so no model is asked for edits with an empty rules section. A dry run,
    which asks none, keeps that empty section in its preview. Only a node
    whose path, as the corpus stores it, is exactly the guide's is a rule: hits with none of them
    raise RulesRefused, dry run and execute alike, and a hit from any other
    path is dropped beside the guide's own."""
    guide = state["guide"] if "guide" in state else _guide(state["root"])
    rc, out, err = _run(
        [
            "scripts/query_corpus.py",
            _RULE_QUERY,
            "--max-nodes",
            "6",
            "--root",
            state["root"],
        ],
        root=state["root"],
    )
    if rc != 0:
        raise RulesRefused(
            "the style rules cannot be retrieved",
            "query_corpus exited %d under %s: %s"
            % (rc, state["root"], err.strip() or "it wrote nothing to stderr"),
            "fix what query_corpus names, then rerun",
        )
    nodes = tool_reports.read_report(
        "scripts/query_corpus.py", rc, out, err, state["root"], container=list
    )
    if not nodes and state.get("execute"):
        raise RulesRefused(
            "no style rules were retrieved, so no model is asked for edits",
            "query_corpus found no node for the rule query in the corpus under "
            "%s" % state["root"],
            "run `make site-data` in that checkout so its corpus holds %s, "
            "then rerun" % guide,
        )
    rules = [n for n in nodes if n.get("path") == guide]
    if nodes and not rules:
        raise RulesRefused(
            "no retrieved node is from the style guide, so none is sent as its rules",
            "query_corpus found %d node(s) under %s and none has the path %s"
            % (len(nodes), state["root"], guide),
            "run `make site-data` in that checkout so its corpus holds %s, "
            "then rerun" % guide,
        )
    chunks = state.get("chunks", [])
    preview = _propose_prompt(rules, chunks[0]) if chunks else ""
    return {"rules": rules, "preview": preview}


def _baseline(state):
    """Read-only: the gate must be green BEFORE any edit."""
    return gated_edits.baseline(state, _run)


def _propose(state, meter):
    """Model-call: ONE bounded edit spec for the chunk at the cursor, or a decline,
    from the run's counted backend (*meter*). The chunk's level is asked of
    the corpus again, so a run resumed from a snapshot taken before its file
    left the served levels declines it with no model call."""
    chunk = state["chunks"][state["cursor"]]
    if _withhold(state["root"])(chunk["path"]) is not None:
        return {"spec": None}
    try:
        reply = meter.backend().run(_propose_prompt(state.get("rules", []), chunk))
    except IncompleteReply as exc:
        logging.getLogger(__name__).warning("Declined chunk %s: %s", chunk["path"], exc)
        spec = None
    else:
        spec = _parse_spec(reply)
    return gated_edits.proposed(state, spec, chunk_key="id")


def _apply(state):
    """Writes: apply the spec through the gated doer, advance the cursor."""
    return gated_edits.apply(state, _run, landed="applied", chunk_key="id")


def _plan(meter):
    """The review plan, its model step bound to this run's counted backend:
    the backend is the run's own, never one a step builds from saved state."""
    return gated_edits.loop_plan(
        "doc_reviewer",
        (Step("review", READ_ONLY, _review), Step("retrieve", READ_ONLY, _retrieve)),
        baseline=_baseline,
        propose=lambda state: _propose(state, meter),
        apply=_apply,
    )


def review(
    *,
    execute=False,
    model=None,
    corpus=None,
    root=None,
    max_chunks=8,
    gate="check-docs",
    runtime=None,
    checkpointer=None,
    run_key="doc_reviewer",
    max_model_calls=None,
):
    """Review the documentation: gather what the deterministic doer found (stale
    stamps, unresolved mentions, change openers, every roster row), retrieve the style guide's
    rules from the corpus, and — only with ``execute=True`` — ask the model for
    one bounded edit per chunk and apply it through the gated ``apply_refactor``
    doer, which attempts per-file restoration unless ``make <gate>`` (default
    ``check-docs``: the structure gate plus strict freshness) stays green.
    RollbackError names failed restores; a crash can leave a partial tree.

    Dry-run is the default and never calls a model: the report is real (counts,
    candidates, the prompt the first chunk would get) and nothing is written.
    The loop is durable (one chunk per step, ``FileCheckpointer`` under
    ``wiki/.runtime``); a crash resumes at the cursor. The model comes from
    ``models.get_model(model)`` — never a provider.

    An execute run needs ``max_model_calls``, the approved count, or raises
    ValueError: every model call goes through one ``models.CountedModel`` of
    that count, so the call past it raises ``models.CallCapReached``. A saved
    run is resumed only on the same model and with no more chunks left than
    that count; otherwise ``models.RunNotApproved`` is raised before any step.
    It is resumed only by the request that made it (the root, the current
    byte digest of ``agents.doc_style_guide``, ``gate``, ``max_chunks`` and
    ``execute``); the guide must also pass the current visibility check.
    Under another request or an unreadable or unserved guide,
    ``runtimes.ResumeRefused`` names the differing field before any step and
    the snapshot is kept.

    ``root`` or ``corpus`` names the checkout reviewed, never both
    (scripts/corpus_level.py checkout): ``root`` is the checkout (``None`` =
    this one), ``corpus`` its ``wiki/corpus.json``, a relative one taken
    from the caller's directory. Every step reads that checkout's corpus and
    files; both given, a corpus that does not exist, or one that is not
    some checkout's ``wiki/corpus.json``, raises corpus_level.NotACheckout, a ValueError,
    before any step.
    """
    if execute and max_model_calls is None:
        raise ValueError(
            "review(execute=True) needs max_model_calls, the approved model-call count"
        )
    # Absolute, from the caller's directory: a tool child runs in this
    # checkout. Each step reads the root's corpus, so only the root is kept.
    root, _ = corpus_level.checkout(
        root, corpus, _REPO, name=config_loader.checkout_name
    )
    init = {
        "model": model,
        "root": root,
        "max_chunks": max_chunks,
        "gate": gate,
        "execute": execute,
    }
    # The request a snapshot is resumed for: a resume under another is refused.
    guide = _guide(root)
    init["guide"] = guide
    identity = {
        "root": root,
        guide: _guide_digest(root, guide),
        "gate": gate,
        "max_chunks": max_chunks,
        "execute": execute,
    }

    def check_saved(_state, where):
        why = _withhold(root)(guide)
        if why is not None or identity[guide] is None:
            raise ResumeRefused(
                "cached style rules require a readable, served %s" % guide,
                "%s: %s" % (where, why or "the guide's bytes cannot be read"),
                "remove %s to start afresh" % where,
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
    return DocReviewReport(
        declined=tuple(tuple(pair) for pair in st.get("declined", ())),
        baseline_green=bool(st.get("baseline_green", False)),
        stale=int(st.get("stale", 0)),
        unresolved=int(st.get("unresolved", 0)),
        rosters=int(st.get("rosters", 0)),
        candidates=tuple(st.get("candidates", ())),
        applied=tuple(st.get("applied", ())),
        skipped=tuple(st.get("skipped", ())),
        withheld=tuple(tuple(pair) for pair in st.get("withheld", ())),
        preview=st.get("preview", ""),
        dry_run=not execute,
        change_openers=st.get("change_openers"),
    )
