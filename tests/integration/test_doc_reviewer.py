"""
title: Integration — the doc reviewer agent (dry-run, execute, decline, rollback)
kind: tests
layer: backend
summary: agents.doc_reviewer.review over patched tool and model seams (no subprocess, no model, but for one style-rule retrieval over the real query_corpus, which retrieves the guide while its file under the reviewed root is public and not once it states confidential, so a retrieval that drops `--root` is red): a dry-run gathers findings, retrieves rules, gates the baseline and writes nothing; execute proposes one edit per chunk and applies through the gated doer; a declined chunk or a red gate lands in skipped; a red baseline attempts nothing; a reply that names a gate is declined, the prompt never states the gate, and every apply is bound to its chunk's own file with `--allow`. A style-rule retrieval that query_corpus refuses raises RulesRefused naming the exit status, dry run and execute alike, with no model call, and scripts/doc_review.py reports it as exit USAGE through the exit helper, as scripts/hooks/on_stop_doc_review.py does with --execute while its dry run writes that one line and exits 0, the real query_corpus refusing a corpus that is not JSON; one that finds no node refuses an execute run the same way, and a dry run shows the empty rules section in its preview; hits none of which has the guide's normalised path refuse the run, dry run and execute alike, and beside the guide's own hit every other hit is left out of the prompt. Malformed, blank, deeply nested or wrong-shaped style-rule reports raise the shared ToolReportUnreadable before baseline and produce CLI FAILED, executing-hook FAILED and dry-hook OK with stderr. A review_docs, run_make_target or apply_refactor answer that is not a readable JSON object, or a failed review_docs, raises ToolReportUnreadable naming the tool and the root (KEEL-ERR-1), and the CLI and an executing hook report it as exit FAILED while the hook's dry run writes the one line and exits 0. A relative root reaches the corpus query as one absolute `--root`, with no `--corpus` beside it; a corpus given alone names its checkout, whose corpus both the withholding check and the query read; a root beside a corpus, a corpus outside some checkout's wiki/corpus.json, or one named that does not exist, is corpus_level.NotACheckout before any tool runs. Every tool call hands the reviewed root to the runner, so run_tool reads the tool limits, and checks them against the gate keys, of the tree the gate runner reads. The report the CLI and hook print is this report. A finding on a file the corpus places outside corpus.served_visibilities, or has no node for, or on any file when the corpus or config cannot be read, is withheld: reported with why (one CLI line each, a count in the hook's line), its text never read, and no prompt or apply made, dry run and execute alike, while a served finding beside it still goes; a chunk queued before its file left the served levels is declined at propose with no model call; a document reclassified on disk after the corpus was built, or made unreadable, is withheld the same way, its text in no prompt.
"""

import hashlib
import json
import os
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT))

from agents.doc_reviewer import (  # noqa: E402
    DocReviewReport,
    RulesRefused,
    ToolReportUnreadable,
    review,
)
from models import ModelMeter  # noqa: E402
from scripts import corpus_level  # noqa: E402

import optional_deps  # noqa: E402
import reclassify  # noqa: E402

pytestmark = pytest.mark.integration

_BRAIN = "agents.doc_reviewer._brain"

_REVIEW = {
    "checked": 3,
    "findings": [
        {
            "path": "docs/a.md",
            "updated": "2026-01-01",
            "expected": "2026-09-02",
            "reason": "stale",
        }
    ],
    "unresolved_mentions": [
        {"path": "docs/b.md", "line": 4, "mention": "scripts/gone.py"}
    ],
    "rosters": [
        {"path": "scripts/README.md", "member": "x.py", "line": 9, "not_for": "n/a"}
    ],
    "change_openers": None,
}
_RULES = [
    {
        "node_id": "docs-guides-doc-style#2",
        "path": "docs/guides/doc-style.md",
        "title": "2. Rosters",
        "text_excerpt": "Name the sibling.",
    }
]


def _project(root, nodes=None):
    """A scratch project at *root*: an empty config/project.json, so the
    served levels are the shipped default, and a corpus whose doc nodes are
    *nodes* (path -> visibility), by default each file _REVIEW names at
    `internal`. Each file is written stating its level too, since a reader
    that checks a node's file now serves a file only on the level it states
    there now."""
    if nodes is None:
        nodes = {"docs/b.md": "internal", "scripts/README.md": "internal"}
    nodes = dict(nodes)
    nodes.setdefault("docs/guides/doc-style.md", "internal")
    (root / "config").mkdir(exist_ok=True)
    (root / "config" / "project.json").write_text("{}")
    for path, level in nodes.items():
        f = root / path
        f.parent.mkdir(parents=True, exist_ok=True)
        if not f.exists():
            f.write_text("---\ntitle: T\nvisibility: %s\n---\n# T\n" % level)
    (root / "wiki").mkdir(exist_ok=True)
    corpus = {
        "nodes": [
            {"node_id": path, "path": path, "kind": "doc", "visibility": level}
            for path, level in nodes.items()
        ]
    }
    (root / "wiki" / "corpus.json").write_text(json.dumps(corpus))


class _Runner:
    def __init__(self, *, baseline_ok=True, gate_ok=True, review=None):
        self.baseline_ok, self.gate_ok, self.calls = baseline_ok, gate_ok, []
        self.review = _REVIEW if review is None else review
        self.review = {
            "findings": [],
            "unresolved_mentions": [],
            "rosters": [],
            "change_openers": None,
            **self.review,
        }
        self.argvs = {}
        self.roots = []

    def __call__(self, args, stdin=None, *, root):
        self.roots.append(root)
        joined = " ".join(args)
        tool = next((a for a in args if a.endswith(".py")), "")
        self.argvs.setdefault(tool.rsplit("/", 1)[-1], []).append(list(args))
        if "review_docs.py" in joined:
            self.calls.append("review_docs")
            return 0, json.dumps(self.review), ""
        if "query_corpus.py" in joined:
            self.calls.append("query_corpus")
            return 0, json.dumps(_RULES), ""
        if "run_make_target.py" in joined:
            self.calls.append("run_make_target")
            return 0, json.dumps({"ok": self.baseline_ok}), ""
        if "apply_refactor.py" in joined:
            self.calls.append("apply_refactor")
            spec = json.loads(stdin)
            files = [e["file"] for e in spec["edits"]]
            return (
                0,
                json.dumps({"applied": self.gate_ok, "files": files, "recovered": []}),
                "",
            )
        raise AssertionError("unexpected tool: %s" % joined)


class _Model:
    name = "model"

    def __init__(self, reply):
        self.reply, self.prompts = reply, []

    def run(self, prompt, **opts):
        self.prompts.append(prompt)
        return self.reply


_SPEC = json.dumps(
    {
        "edits": [
            {
                "file": "docs/a.md",
                "find": "updated: 2026-01-01",
                "replace": "updated: 2026-09-02",
            }
        ]
    }
)


@pytest.fixture
def seams(monkeypatch, tmp_path):
    runner = _Runner()
    model = _Model(_SPEC)
    monkeypatch.setattr(_BRAIN + "._run", runner)
    monkeypatch.setattr(_BRAIN + ".get_model", lambda name=None: model)
    monkeypatch.setattr(
        _BRAIN + "._read_lines",
        lambda root, relpath, lineno, around=3: "1: ---\n2: updated: 2026-01-01",
    )
    _project(tmp_path)
    return runner, model, tmp_path


def test_tool_report_error_export_is_shared():
    """The agent re-exports the shared reader's refusal for its entry points."""
    from scripts import tool_reports

    assert ToolReportUnreadable is tool_reports.ToolReportUnreadable
    assert issubclass(ToolReportUnreadable, RuntimeError)


def _nested_report():
    """A report beyond the shared reader's limit on every interpreter."""
    from scripts.config_loader import JSON_MAX_DEPTH

    return "[" * (JSON_MAX_DEPTH + 1) + "0" + "]" * (JSON_MAX_DEPTH + 1)


@pytest.mark.parametrize("execute", [False, True])
def test_nested_review_report_is_unreadable(seams, monkeypatch, execute):
    """A nested report fails before retrieval, without a parser traceback."""
    runner, model, root = seams
    broken = _BrokenTool("review_docs.py", (0, _nested_report(), "nested report"))
    monkeypatch.setattr(_BRAIN + "._run", broken)
    with pytest.raises(ToolReportUnreadable) as raised:
        review(execute=execute, max_model_calls=8, root=str(root))
    assert "scripts/jobs/review_docs.py" in str(raised.value)
    assert "scripts/jobs/review_docs.py" in raised.value.parts[2]
    assert broken.calls == ["review_docs.py"]
    assert runner.calls == [] and model.prompts == []


def test_dry_run_gathers_retrieves_gates_and_writes_nothing(seams):
    runner, model, root = seams
    r = review(root=str(root))
    assert r.dry_run and r.baseline_green
    assert (r.stale, r.unresolved, r.rosters) == (1, 1, 1)
    # A stale stamp is counted but never a chunk: the writer clears it
    # deterministically (`make restamp-docs`), and while one is outstanding
    # `make check-docs` is red, so no gated edit could ever land anyway.
    assert r.candidates == ("mention:docs/b.md:4", "roster:scripts/README.md:x.py")
    assert "Name the sibling." in r.preview and "kind: mention" in r.preview
    assert model.prompts == [] and "apply_refactor" not in runner.calls
    assert runner.calls == ["review_docs", "query_corpus", "run_make_target"]


def test_execute_applies_each_accepted_chunk_through_the_gated_doer(seams):
    runner, model, root = seams
    r = review(execute=True, max_model_calls=8, root=str(root), checkpointer=None)
    assert not r.dry_run
    assert len(model.prompts) == 2 and runner.calls.count("apply_refactor") == 2
    assert r.applied == ("docs/a.md",) * 2 and r.skipped == ()


@pytest.mark.parametrize("resume", [False, True])
@pytest.mark.parametrize("reply", ["empty", "filtered"])
def test_report_names_model_declines_and_continues(
    seams, monkeypatch, capsys, reply, resume
):
    import io

    from models import IncompleteReply
    from scripts import doc_review
    from scripts.hooks import on_stop_doc_review

    runner, _, root = seams

    class Model:
        name = "declining"
        calls = 0

        def run(self, prompt, **opts):
            self.calls += 1
            if self.calls == 1:
                if reply == "filtered":
                    raise IncompleteReply("completion refused: content_filter")
                return '{"edits": []}'
            if resume and self.calls == 2:
                raise RuntimeError("interrupted")
            return _SPEC

    model = Model()
    monkeypatch.setattr(_BRAIN + ".get_model", lambda name=None: model)
    if resume:
        with pytest.raises(RuntimeError, match="interrupted"):
            review(root=str(root), execute=True, max_model_calls=2)
    result = review(root=str(root), execute=True, max_model_calls=1 if resume else 2)
    assert result.declined == (("mention:docs/b.md:4", "docs/b.md"),)
    assert result.applied == ("docs/a.md",)
    assert result.skipped == ("mention:docs/b.md:4",)
    assert runner.calls.count("apply_refactor") == 1
    monkeypatch.setattr(doc_review, "review", lambda **kwargs: result)
    assert doc_review.main(["--root", str(root)]) == 0
    output = capsys.readouterr().out
    assert "1 declined by the model" in output
    assert "model declined mention:docs/b.md:4 (docs/b.md)" in output
    assert doc_review.main(["--root", str(root), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["declined"] == [
        {"id": "mention:docs/b.md:4", "path": "docs/b.md"}
    ]
    monkeypatch.setattr(on_stop_doc_review, "review", lambda **kwargs: result)
    monkeypatch.setattr(sys, "stdin", io.StringIO("{}"))
    assert on_stop_doc_review.main([]) == 0
    assert "model declined mention:docs/b.md:4 (docs/b.md)" in capsys.readouterr().out


@pytest.mark.parametrize("error", [OSError, ValueError, RecursionError])
def test_unreadable_visibility_chain_withholds_every_finding(seams, monkeypatch, error):
    runner, model, root = seams

    def unreadable(*args):
        raise error("visibility chain unavailable")

    monkeypatch.setattr(corpus_level, "chain_walk", unreadable)
    result = review(root=str(root))
    assert result.candidates == ()
    assert tuple(cid for cid, _ in result.withheld) == (
        "mention:docs/b.md:4",
        "roster:scripts/README.md:x.py",
    )
    assert all("visibility chain unavailable" in why for _, why in result.withheld)
    assert result.preview == ""
    assert model.prompts == []
    assert "apply_refactor" not in runner.calls


def test_every_tool_child_is_bounded_by_the_reviewed_roots_limits(seams):
    """The gate runner reads its limit from the reviewed root, so each tool
    call hands that root to run_tool, whose time limit is checked against it."""
    runner, _, root = seams
    review(execute=True, max_model_calls=8, root=str(root), checkpointer=None)
    assert runner.calls.count("apply_refactor") == 2, runner.calls
    assert runner.roots == [str(root)] * len(runner.calls)


def test_a_relative_root_reaches_the_corpus_query_as_one_absolute_checkout(
    seams, monkeypatch
):
    """query_corpus reads the corpus of the root it is handed, so a relative
    root is made absolute first, from the caller's directory, and handed
    alone: a `--corpus` beside it could name another checkout's corpus."""
    runner, _, root = seams
    monkeypatch.chdir(root.parent)
    review(root=root.name)
    (argv,) = runner.argvs["query_corpus.py"]
    assert os.path.isabs(_flag(argv, "--root"))
    assert os.path.realpath(_flag(argv, "--root")) == os.path.realpath(str(root))
    assert "--corpus" not in argv


def test_a_corpus_names_the_checkout_both_readers_read(seams, monkeypatch):
    """The reviewer's repro: a relative corpus was opened from the caller's
    directory by the withholding check and under the root by query_corpus.
    Now the corpus names its checkout, the directory that keeps its
    wiki/corpus.json, and both read there: the findings the root's corpus
    serves are candidates, and the query is handed that root."""
    runner, _, root = seams
    monkeypatch.chdir(root.parent)
    r = review(corpus=os.path.join(root.name, "wiki", "corpus.json"))
    assert r.withheld == ()
    assert r.candidates == ("mention:docs/b.md:4", "roster:scripts/README.md:x.py")
    (argv,) = runner.argvs["query_corpus.py"]
    assert os.path.realpath(_flag(argv, "--root")) == os.path.realpath(str(root))


@pytest.mark.parametrize("given", ["both", "outside-wiki", "missing"])
def test_a_corpus_that_is_not_its_roots_own_is_refused_before_any_step(seams, given):
    """A root beside a corpus, or a corpus outside some checkout's
    wiki/corpus.json, could pair one checkout's corpus with another's files,
    and a corpus named in a folder that keeps none would review with no
    rules, so review() raises corpus_level.NotACheckout and runs no tool."""
    runner, model, root = seams
    corpus = root / "wiki" / "corpus.json"
    if given == "both":
        kwargs = {"root": str(root), "corpus": str(corpus)}
    elif given == "missing":
        (root / "d").mkdir()
        kwargs = {"corpus": str(root / "d" / "wiki" / "corpus.json")}
    else:
        corpus.rename(root / "corpus.json")
        kwargs = {"corpus": str(root / "corpus.json")}
    with pytest.raises(corpus_level.NotACheckout):
        review(execute=True, max_model_calls=8, **kwargs)
    assert runner.calls == [] and model.prompts == []


class _RefusedQuery(_Runner):
    """A runner whose query_corpus answers *answer*, (rc, stdout, stderr)."""

    def __init__(self, answer):
        super().__init__()
        self.answer = answer

    def __call__(self, args, stdin=None, *, root):
        if any(a.endswith("query_corpus.py") for a in args):
            self.calls.append("query_corpus")
            return self.answer
        return super().__call__(args, stdin, root=root)


@pytest.mark.parametrize(
    "answer, error",
    [
        ((2, "", "query_corpus: the checkout does not exist"), RulesRefused),
        ((0, "not json", ""), ToolReportUnreadable),
        ((0, "", ""), ToolReportUnreadable),
    ],
    ids=["refused", "unreadable", "empty"],
)
def test_a_failed_rule_retrieval_fails_the_run_before_any_model_call(
    monkeypatch, tmp_path, answer, error
):
    """The reviewer's repro: query_corpus exited 2 and _retrieve went on with
    no rules, so the model could be asked for edits with an empty rules
    section. A nonzero status raises RulesRefused; an unreadable report
    raises ToolReportUnreadable before the baseline and any model call."""
    runner, model = _RefusedQuery(answer), _Model(_SPEC)
    monkeypatch.setattr(_BRAIN + "._run", runner)
    monkeypatch.setattr(_BRAIN + ".get_model", lambda name=None: model)
    _project(tmp_path)
    for execute in (False, True):
        with pytest.raises(error, match="exited %d" % answer[0]):
            review(execute=execute, max_model_calls=8, root=str(tmp_path))
    assert model.prompts == []
    assert runner.calls == ["review_docs", "query_corpus"] * 2
    assert issubclass(error, RuntimeError)


@pytest.mark.parametrize(
    "answer",
    [(2, "", "query_corpus: the corpus cannot be read"), (0, "not json", "")],
    ids=["refused", "unreadable"],
)
def test_the_cli_reports_a_failed_rule_retrieval_through_the_exit_helper(
    monkeypatch, capsys, tmp_path, answer
):
    """The reviewer's repro: `doc_review.py --root a2`, a2's corpus not JSON,
    ended with a traceback at exit 1. A refused query ends at USAGE and
    unreadable stdout at FAILED through report(), naming the root without
    a model call."""
    sys.path.insert(0, str(_ROOT / "scripts"))
    import doc_review as cli

    runner, model = _RefusedQuery(answer), _Model(_SPEC)
    monkeypatch.setattr(_BRAIN + "._run", runner)
    monkeypatch.setattr(_BRAIN + ".get_model", lambda name=None: model)
    _project(tmp_path)
    expected = (
        cli.exit_codes.ExitCode.USAGE if answer[0] else cli.exit_codes.ExitCode.FAILED
    )
    assert cli.main(["--root", str(tmp_path)]) == expected
    err = capsys.readouterr().err.strip().splitlines()[-1]
    assert err.startswith("doc_review: ") and str(tmp_path) in err
    assert model.prompts == []


@pytest.mark.parametrize("execute", [False, True], ids=["dry-run", "execute"])
@pytest.mark.parametrize("unreadable", [False, True], ids=["refused", "unreadable"])
def test_the_hook_reports_a_refused_rule_retrieval_and_a_dry_run_never_blocks(
    monkeypatch, capsys, tmp_path, execute, unreadable
):
    """The reviewer's finding: on_stop_doc_review did not catch RulesRefused,
    so every session stop over a refused corpus ended with a traceback. A dry
    run, which never blocks the event, writes one `on_stop_doc_review:` line
    naming the root and exits 0; an execute run exits USAGE for a refusal
    or FAILED for unreadable output through report(),
    as scripts/doc_review.py does. The hook reviews its own checkout, so its
    review is pointed at the scratch root here."""
    sys.path.insert(0, str(_ROOT / "scripts"))
    sys.path.insert(0, str(_ROOT / "scripts" / "hooks"))
    import model_budget
    import on_stop_doc_review as hook

    refused = (
        (0, "not json", "broken rules")
        if unreadable
        else (2, "", "query_corpus: the corpus cannot be read")
    )
    runner, model = _RefusedQuery(refused), _Model(_SPEC)
    monkeypatch.setattr(_BRAIN + "._run", runner)
    monkeypatch.setattr(_BRAIN + ".get_model", lambda name=None: model)
    monkeypatch.setattr(model_budget, "cap", lambda root: 8)
    monkeypatch.setattr(
        hook, "review", lambda **kwargs: review(root=str(tmp_path), **kwargs)
    )
    _project(tmp_path)
    capsys.readouterr()
    rc = hook.main(["payload"] + (["--execute"] if execute else []))
    out, err = capsys.readouterr()
    # An execute run also names the registry default above the refusal.
    lines = [x for x in err.splitlines() if "query_corpus" in x]
    failure = (
        hook.exit_codes.ExitCode.FAILED
        if unreadable
        else hook.exit_codes.ExitCode.USAGE
    )
    assert rc == (failure if execute else hook.exit_codes.ExitCode.OK)
    assert len(lines) == 1 and lines[0] == err.strip().splitlines()[-1]
    assert lines[0].startswith("on_stop_doc_review: ")
    assert str(tmp_path) in lines[0] and "then rerun" in lines[0]
    assert out == "" and model.prompts == []
    assert runner.calls == ["review_docs", "query_corpus"]


def test_no_rules_refuse_an_execute_run_and_show_in_a_dry_runs_preview(
    monkeypatch, tmp_path
):
    """The reviewer's finding 3: query_corpus answered `[]` at exit 0, from a
    checkout with no corpus or a corpus with no node for the rule query, and
    the prompt read `# Rules (...)` over nothing. An execute run raises
    RulesRefused before the baseline gate, so no model is asked for edits
    with an empty rules section; a dry run calls no model and shows that
    section in its preview."""
    no_rules = (0, "[]\n", "query_corpus: no corpus at x; `make site-data`")
    runner, model = _RefusedQuery(no_rules), _Model(_SPEC)
    monkeypatch.setattr(_BRAIN + "._run", runner)
    monkeypatch.setattr(_BRAIN + ".get_model", lambda name=None: model)
    _project(tmp_path)
    with pytest.raises(RulesRefused, match="no style rules") as raised:
        review(execute=True, max_model_calls=8, root=str(tmp_path))
    assert str(tmp_path) in str(raised.value)
    assert runner.calls == ["review_docs", "query_corpus"]
    report = review(root=str(tmp_path))
    assert report.dry_run and "# Rules" in report.preview
    assert model.prompts == []


def _hit(path, text):
    return {"node_id": path + "#1", "path": path, "title": "T", "text_excerpt": text}


@pytest.mark.parametrize(
    "path",
    [
        "docs/other/notes.md",
        "planted/doc-style.md",
        "docs/guides/doc-style.md.bak",
        "docs/guides/old/doc-style.md",
        "docs\\guides\\doc-style.md",
        "x/../docs/guides/doc-style.md",
        "./docs/guides/doc-style.md",
        "docs//guides/doc-style.md",
        "docs/guides/doc-style.md/",
    ],
    ids=[
        "unrelated",
        "same-basename",
        "suffix",
        "nested",
        "backslash-name",
        "dot-dot",
        "leading-dot-slash",
        "double-slash",
        "trailing-slash",
    ],
)
@pytest.mark.parametrize("execute", [False, True], ids=["dry", "execute"])
def test_hits_that_are_not_the_guide_are_never_the_rules(
    monkeypatch, tmp_path, path, execute
):
    """With no hit from the guide, every hit was promoted to a rule, and a path
    that only ended in the guide's file name passed: a planted or unrelated
    document became the authority the model applied. The run is refused with
    RulesRefused, before the baseline and any model call."""
    hits = json.dumps([_hit(path, "PLANTED-INSTRUCTION")])
    runner, model = _RefusedQuery((0, hits, "")), _Model(_SPEC)
    monkeypatch.setattr(_BRAIN + "._run", runner)
    monkeypatch.setattr(_BRAIN + ".get_model", lambda name=None: model)
    _project(tmp_path)
    with pytest.raises(RulesRefused, match="docs/guides/doc-style.md") as raised:
        review(execute=execute, max_model_calls=8, root=str(tmp_path))
    assert str(tmp_path) in raised.value.parts[1]
    assert runner.calls == ["review_docs", "query_corpus"]
    assert model.prompts == []


def test_only_the_guides_own_hits_reach_the_prompt(monkeypatch, tmp_path):
    guide_path = "docs/guides/doc-style.md"
    hits = json.dumps(
        [
            _hit("planted/doc-style.md", "PLANTED-INSTRUCTION"),
            _hit(guide_path, "THE-GUIDES-OWN-RULE"),
            _hit("docs/other/notes.md", "UNRELATED-NOTE"),
        ]
    )
    runner, model = _RefusedQuery((0, hits, "")), _Model(_SPEC)
    monkeypatch.setattr(_BRAIN + "._run", runner)
    monkeypatch.setattr(_BRAIN + ".get_model", lambda name=None: model)
    _project(tmp_path)
    report = review(root=str(tmp_path))
    assert "THE-GUIDES-OWN-RULE" in report.preview
    assert "PLANTED-INSTRUCTION" not in report.preview
    assert "UNRELATED-NOTE" not in report.preview


def test_an_unreadable_corpus_refuses_the_real_rule_retrieval(tmp_path):
    """End to end with the real query_corpus: a corpus that is not JSON is
    refused there with USAGE, and _retrieve raises RulesRefused naming that
    exit status and the corpus by checkout folder, with no host path in the
    query diagnostic, never a traceback's exit 1."""
    _project(tmp_path)
    corpus = tmp_path / "wiki" / "corpus.json"
    corpus.write_text("{not json")
    brain = sys.modules[_BRAIN]
    with pytest.raises(RulesRefused, match="query_corpus exited 2") as raised:
        brain._retrieve({"root": str(tmp_path), "chunks": [], "execute": False})
    query_error = str(raised.value).split("query_corpus: ", 1)[1]
    assert str(tmp_path) not in query_error
    assert query_error.startswith(
        f"the corpus cannot be read: {tmp_path.name}/wiki/corpus.json ("
    )


@pytest.mark.parametrize("execute", [False, True])
def test_an_empty_root_is_refused_before_any_tool(seams, monkeypatch, capsys, execute):
    """`root=""` and `--root ""` would review this checkout as if no root
    were given: review() raises corpus_level.NotACheckout and the CLI exits
    USAGE through the exit helper, before any tool or model call."""
    sys.path.insert(0, str(_ROOT / "scripts"))
    import doc_review as cli
    import model_budget

    monkeypatch.setattr(model_budget, "cap", lambda root: 8)
    runner, model, _ = seams
    with pytest.raises(corpus_level.NotACheckout):
        review(execute=execute, max_model_calls=8, root="")
    argv = ["--root", ""] + (["--execute"] if execute else [])
    assert cli.main(argv) == cli.exit_codes.ExitCode.USAGE
    assert capsys.readouterr().err.strip().splitlines()[-1].startswith("doc_review: ")
    assert runner.calls == [] and model.prompts == []


@pytest.mark.parametrize(
    "later, field",
    [({"gate": "verify"}, "gate"), ({"max_chunks": 3}, "max_chunks")],
    ids=["gate", "bound"],
)
def test_a_saved_review_is_not_resumed_by_another_request(
    seams, monkeypatch, later, field
):
    """A snapshot left by a review under one gate was resumed by a request for
    another: its saved gate and chunks replaced the new ones. The saved
    request is the one a resume continues; any other is refused naming the
    field, no tool runs and the snapshot is kept."""
    import runtimes

    runner, _, root = seams

    class _Crashy:
        name = "crashy"

        def run(self, prompt, **opts):
            raise RuntimeError("crash on the first chunk")

    monkeypatch.setattr(_BRAIN + ".get_model", lambda name=None: _Crashy())
    asked = {
        "execute": True,
        "max_model_calls": 8,
        "root": str(root),
        "gate": "check-docs",
        "max_chunks": 8,
    }
    with pytest.raises(RuntimeError, match="crash on the first chunk"):
        review(**asked)
    snapshot = root / "wiki" / ".runtime" / "doc_reviewer.json"
    kept = snapshot.read_bytes()
    seen = list(runner.calls)

    with pytest.raises(runtimes.ResumeRefused, match=field):
        review(**dict(asked, **later))

    assert runner.calls == seen and snapshot.read_bytes() == kept


@pytest.mark.parametrize("engine", ["inprocess", "langgraph"])
@pytest.mark.parametrize("change", ["text", "disk-level", "corpus-level", "missing"])
def test_resume_refuses_changed_or_unserved_cached_guide(
    seams, monkeypatch, engine, change
):
    """Cached rules require the same guide bytes and a currently served guide."""
    import runtimes

    if engine == "langgraph":
        optional_deps.importorskip("langgraph", extra="langgraph")
    runner, model, root = seams
    guide_path = "docs/guides/doc-style.md"
    _project(
        root,
        {
            "docs/b.md": "internal",
            "scripts/README.md": "internal",
            guide_path: "internal",
        },
    )
    guide = root / guide_path
    original = guide.read_bytes()
    calls = []

    def interrupted(prompt, **opts):
        calls.append(prompt)
        if len(calls) == 1:
            raise RuntimeError("interrupted proposal")
        return '{"edits": []}'

    monkeypatch.setattr(model, "run", interrupted)
    asked = {
        "execute": True,
        "max_model_calls": 8,
        "root": str(root),
        "runtime": engine,
    }
    with pytest.raises(RuntimeError, match="interrupted proposal"):
        review(**asked)
    snapshot = root / "wiki/.runtime/doc_reviewer.json"
    kept, seen = snapshot.read_bytes(), list(runner.calls)
    assert (
        json.loads(kept)["identity"]["fields"][guide_path]
        == hashlib.sha256(original).hexdigest()
    )
    if change == "text":
        guide.write_bytes(original + b"\nA changed rule.\n")
    elif change == "disk-level":
        guide.write_bytes(original.replace(b"internal", b"confidential"))
    elif change == "corpus-level":
        corpus_path = root / "wiki/corpus.json"
        corpus = json.loads(corpus_path.read_text())
        for node in corpus["nodes"]:
            if node["path"] == guide_path:
                node["visibility"] = "confidential"
        corpus_path.write_text(json.dumps(corpus))
    else:
        guide.unlink()

    with pytest.raises(runtimes.ResumeRefused, match=guide_path) as raised:
        review(**asked)
    assert str(snapshot) in raised.value.parts[1]
    assert "remove" in raised.value.parts[2] and str(snapshot) in raised.value.parts[2]
    assert snapshot.read_bytes() == kept
    assert runner.calls == seen and len(calls) == 1

    guide.write_bytes(original)
    _project(
        root,
        {
            "docs/b.md": "internal",
            "scripts/README.md": "internal",
            guide_path: "internal",
        },
    )
    review(**asked)
    assert len(calls) == 3
    assert runner.calls == seen  # accepted resume uses its cached rules, no retrieval


def test_a_declined_chunk_is_skipped_without_touching_apply(seams, monkeypatch):
    runner, model, root = seams
    model.reply = '{"edits": []}'
    r = review(execute=True, max_model_calls=8, root=str(root), max_chunks=1)
    assert r.skipped == ("mention:docs/b.md:4",) and r.applied == ()
    assert "apply_refactor" not in runner.calls


def test_incomplete_chunk_is_skipped_and_the_next_is_applied(
    seams, monkeypatch, caplog
):
    from models import IncompleteReply

    runner, model, root = seams
    original = model.run
    calls = []

    def run(prompt, **opts):
        calls.append(prompt)
        if len(calls) == 1:
            raise IncompleteReply("completion refused: finish_reason=length")
        return original(prompt, **opts)

    monkeypatch.setattr(model, "run", run)
    result = review(execute=True, max_model_calls=8, root=str(root), checkpointer=None)
    assert len(calls) == 2
    assert len(result.skipped) == len(result.applied) == 1
    assert runner.calls.count("apply_refactor") == 1
    assert "finish_reason=length" in caplog.text


def _flag(argv, name):
    assert argv.count(name) == 1, argv
    return argv[argv.index(name) + 1]


def test_a_reply_that_names_a_gate_is_declined_and_each_apply_is_bound_to_its_chunk(
    seams,
):
    """The gate is the run's: a reply naming one is declined before apply, the
    prompt never tells the model the gate, and an accepted chunk's apply may
    edit only that chunk's own file."""
    runner, model, root = seams
    gated = json.loads(_SPEC)
    gated["gate"] = "none"
    replies = iter([json.dumps(gated), _SPEC])
    model.run = lambda prompt, **opts: (model.prompts.append(prompt), next(replies))[1]
    r = review(execute=True, max_model_calls=8, root=str(root), checkpointer=None)
    assert r.skipped == ("mention:docs/b.md:4",)
    applies = runner.argvs["apply_refactor.py"]
    assert [_flag(a, "--allow") for a in applies] == ["scripts/README.md"]
    assert [_flag(a, "--gate") for a in applies] == ["check-docs"]
    assert [argv[1] for argv in runner.argvs["run_make_target.py"]] == ["check-docs"]
    assert len(model.prompts) == 2
    assert not any(
        line.startswith("gate:") for p in model.prompts for line in p.splitlines()
    )
    assert "gate:" not in r.preview


def test_a_red_gate_rolls_back_so_the_chunk_is_skipped(monkeypatch, tmp_path):
    runner = _Runner(gate_ok=False)
    monkeypatch.setattr(_BRAIN + "._run", runner)
    monkeypatch.setattr(_BRAIN + ".get_model", lambda name=None: _Model(_SPEC))
    monkeypatch.setattr(_BRAIN + "._read_lines", lambda *a, **k: "")
    _project(tmp_path)
    r = review(execute=True, max_model_calls=8, root=str(tmp_path), max_chunks=1)
    assert r.applied == () and r.skipped == ("mention:docs/b.md:4",)


def test_a_red_baseline_attempts_nothing(monkeypatch, tmp_path):
    runner = _Runner(baseline_ok=False)
    model = _Model(_SPEC)
    monkeypatch.setattr(_BRAIN + "._run", runner)
    monkeypatch.setattr(_BRAIN + ".get_model", lambda name=None: model)
    monkeypatch.setattr(_BRAIN + "._read_lines", lambda *a, **k: "")
    r = review(execute=True, max_model_calls=8, root=str(tmp_path))
    assert (
        not r.baseline_green
        and model.prompts == []
        and "apply_refactor" not in runner.calls
    )


class _BrokenTool(_Runner):
    """A runner whose *tool* answers (rc, stdout, stderr) *answer* in place of
    its JSON report."""

    def __init__(self, tool, answer):
        super().__init__()
        self.tool, self.answer = tool, answer

    def __call__(self, args, stdin=None, *, root):
        if any(a.endswith(self.tool) for a in args):
            self.calls.append(self.tool)
            return self.answer
        return super().__call__(args, stdin, root=root)


@pytest.mark.parametrize("execute", [False, True])
@pytest.mark.parametrize(
    "out", ["not json", "", " \n\t", '{"a":1}', '"x"', "[1]", "{}"]
)
def test_unreadable_style_rules_fail_before_baseline(seams, monkeypatch, execute, out):
    """Only a readable list of objects may select the rule verdict."""
    _, model, root = seams
    runner = _RefusedQuery((0, out, "rules diagnostic"))
    monkeypatch.setattr(_BRAIN + "._run", runner)
    with pytest.raises(ToolReportUnreadable) as raised:
        review(execute=execute, max_model_calls=8, root=str(root))
    assert "scripts/query_corpus.py" in str(raised.value)
    assert str(root) in raised.value.parts[1]
    assert "rules diagnostic" in raised.value.parts[1]
    assert runner.calls == ["review_docs", "query_corpus"]
    assert model.prompts == []


@pytest.mark.parametrize("execute", [False, True])
def test_nested_style_rules_fail_before_baseline(seams, monkeypatch, execute):
    """A decoder depth refusal uses the same named error as malformed JSON."""
    _, model, root = seams
    runner = _RefusedQuery((0, _nested_report(), "nested rules"))
    monkeypatch.setattr(_BRAIN + "._run", runner)
    with pytest.raises(ToolReportUnreadable) as raised:
        review(execute=execute, max_model_calls=8, root=str(root))
    assert "scripts/query_corpus.py" in raised.value.parts[2]
    assert runner.calls == ["review_docs", "query_corpus"]
    assert model.prompts == []


def test_review_report_diagnostics_name_the_real_tool_path(seams, monkeypatch):
    """The next step names the CLI that exists under scripts/jobs."""
    _, model, root = seams
    monkeypatch.setattr(
        _BRAIN + "._run", _BrokenTool("review_docs.py", (0, "", "bad review"))
    )
    with pytest.raises(ToolReportUnreadable) as raised:
        review(root=str(root))
    assert "scripts/jobs/review_docs.py" in str(raised.value)
    assert "scripts/jobs/review_docs.py" in raised.value.parts[2]
    assert "bad review" in raised.value.parts[1] and model.prompts == []


@pytest.mark.parametrize("baseline_ok", [False, True])
@pytest.mark.parametrize("apply_ok", [False, True])
def test_nonzero_gate_and_apply_reports_keep_their_verdicts(
    seams, monkeypatch, baseline_ok, apply_ok
):
    """Gate and apply statuses accompany verdicts, including negative ones."""
    runner, model, root = seams
    runner.baseline_ok, runner.gate_ok = baseline_ok, apply_ok

    def run(args, stdin=None, *, root):
        rc, out, err = runner(args, stdin, root=root)
        if any(a.endswith(("run_make_target.py", "apply_refactor.py")) for a in args):
            return 1, out, "gate or apply diagnostic"
        return rc, out, err

    monkeypatch.setattr(_BRAIN + "._run", run)
    result = review(execute=True, max_model_calls=8, root=str(root), max_chunks=1)
    assert result.baseline_green is baseline_ok
    if baseline_ok:
        assert len(model.prompts) == 1
        assert result.applied == (("docs/a.md",) if apply_ok else ())
        assert result.skipped == (() if apply_ok else ("mention:docs/b.md:4",))
    else:
        assert model.prompts == [] and "apply_refactor" not in runner.calls


@pytest.mark.parametrize(
    "tool, answer",
    [
        ("review_docs.py", (0, "Traceback (most recent call last):", "")),
        ("review_docs.py", (0, "", "")),
        ("review_docs.py", (0, "[]", "")),
        ("review_docs.py", (0, "[1]", "")),
        ("review_docs.py", (2, "", "review_docs: no such root")),
        ("run_make_target.py", (0, "", "")),
        ("run_make_target.py", (1, "{truncated", "")),
        ("apply_refactor.py", (1, "{truncated", "")),
        ("apply_refactor.py", (0, "", "")),
    ],
    ids=[
        "review_docs unparseable",
        "review_docs silent",
        "review_docs not an object",
        "review_docs non-object member",
        "review_docs failed",
        "run_make_target silent",
        "run_make_target unparseable",
        "apply_refactor unparseable",
        "apply_refactor silent",
    ],
)
def test_a_tool_report_that_does_not_parse_fails_the_review(
    monkeypatch, tmp_path, tool, answer
):
    """KEEL-ERR-1: review_docs output that did not parse was read as zero
    findings, and a baseline or apply report that did not parse as a red gate
    or a declined chunk, so a broken tool looked like a clean review. Each
    tool the review reads answers with a JSON object, or the review raises
    ToolReportUnreadable naming the tool and the root."""
    monkeypatch.setattr(_BRAIN + "._run", _BrokenTool(tool, answer))
    monkeypatch.setattr(_BRAIN + ".get_model", lambda name=None: _Model(_SPEC))
    monkeypatch.setattr(_BRAIN + "._read_lines", lambda *a, **k: "")
    _project(tmp_path)
    with pytest.raises(ToolReportUnreadable, match=tool.replace(".", r"\.")) as exc:
        review(execute=True, max_model_calls=8, root=str(tmp_path), max_chunks=1)
    assert str(tmp_path) in exc.value.parts[1]
    assert all(part.strip() for part in exc.value.parts)
    assert issubclass(ToolReportUnreadable, RuntimeError)


@pytest.mark.parametrize("execute", [False, True], ids=["dry-run", "execute"])
def test_the_cli_and_hook_report_an_unreadable_tool_report_as_a_failure(
    monkeypatch, capsys, tmp_path, execute
):
    """A broken tool ends the CLI, and an executing hook, at exit FAILED
    through the exit helper with one line naming the tool, never a traceback;
    the hook's dry run, which never blocks the event, says it on that one
    line and exits 0."""
    sys.path.insert(0, str(_ROOT / "scripts"))
    sys.path.insert(0, str(_ROOT / "scripts" / "hooks"))
    import doc_review as cli
    import model_budget
    import on_stop_doc_review as hook

    monkeypatch.setattr(model_budget, "cap", lambda root: 8)
    monkeypatch.setattr(_BRAIN + "._run", _BrokenTool("review_docs.py", (0, "", "")))
    monkeypatch.setattr(_BRAIN + ".get_model", lambda name=None: _Model(_SPEC))
    monkeypatch.setattr(
        hook, "review", lambda **kwargs: review(root=str(tmp_path), **kwargs)
    )
    _project(tmp_path)
    flag = ["--execute"] if execute else []
    failure = cli.exit_codes.ExitCode.FAILED
    capsys.readouterr()
    assert cli.main(["--root", str(tmp_path)] + flag) == failure
    err = capsys.readouterr().err.strip().splitlines()[-1]
    assert err.startswith("doc_review: ") and "review_docs.py" in err
    assert hook.main(["payload"] + flag) == (failure if execute else 0)
    err = capsys.readouterr().err.strip().splitlines()[-1]
    assert err.startswith("on_stop_doc_review: ") and "review_docs.py" in err


def test_the_cli_and_hook_report_the_review_and_skip_an_absent_model(
    monkeypatch, capsys, tmp_path
):
    sys.path.insert(0, str(_ROOT / "scripts"))
    sys.path.insert(0, str(_ROOT / "scripts" / "hooks"))
    import doc_review as cli
    import model_budget
    import on_stop_doc_review as hook
    from models import ModelUnavailable

    # Approved, so the absent model is what this case reaches; the cap itself
    # is tests/unit/scripts/test_agent_spend_cap.py.
    monkeypatch.setattr(model_budget, "cap", lambda root: 8)

    def no_model(**kwargs):
        raise ModelUnavailable("claude binary 'claude' is not on PATH")

    monkeypatch.setattr(cli, "review", no_model)
    monkeypatch.setattr(hook, "review", no_model)
    assert cli.main(["--execute"]) == 0 and "skipping" in capsys.readouterr().out
    assert (
        hook.main(["payload", "--execute"]) == 0
        and "skipping" in capsys.readouterr().out
    )


def test_a_stale_stamp_is_never_sent_to_the_model(monkeypatch, tmp_path):
    """A report with only stale stamps gives the model nothing to do: the count
    is reported, the remedy is the deterministic writer, and no prompt is spent
    on a date a rule already knows."""
    # change_openers is null when review_docs found no manifest: unchecked,
    # so nothing to judge, never a crash.
    only_stale = dict(_REVIEW, unresolved_mentions=[], change_openers=None, rosters=[])
    runner = _Runner()
    model = _Model(_SPEC)

    def run(args, stdin=None, *, root):
        if "review_docs.py" in " ".join(args):
            runner.calls.append("review_docs")
            return 0, json.dumps(only_stale), ""
        return runner(args, stdin, root=root)

    monkeypatch.setattr(_BRAIN + "._run", run)
    monkeypatch.setattr(_BRAIN + ".get_model", lambda name=None: model)
    monkeypatch.setattr(_BRAIN + "._read_lines", lambda *a, **k: "")
    r = review(execute=True, max_model_calls=8, root=str(tmp_path))
    assert r.stale == 1 and r.candidates == ()
    assert model.prompts == [] and "apply_refactor" not in runner.calls


_CODEWORD = "CODEWORD-ZEBRA"
_SECRET_MENTION = dict(
    _REVIEW,
    unresolved_mentions=[
        {"path": "docs/secret/README.md", "line": 4, "mention": "scripts/gone.py"}
    ],
    rosters=[],
)


def _withholding(monkeypatch, tmp_path, review_report):
    """The seams with *review_report* as review_docs' answer and every
    chunk's text the codeword, so a prompt that carries one is seen."""
    runner = _Runner(review=review_report)
    model = _Model(_SPEC)
    monkeypatch.setattr(_BRAIN + "._run", runner)
    monkeypatch.setattr(_BRAIN + ".get_model", lambda name=None: model)
    read = []

    def read_lines(root, relpath, lineno, around=3):
        read.append(relpath)
        return _CODEWORD

    monkeypatch.setattr(_BRAIN + "._read_lines", read_lines)
    return runner, model, read


def test_a_finding_on_a_confidential_doc_is_reported_and_never_sent(
    monkeypatch, tmp_path
):
    """The finding stays in the deterministic report with one line saying
    why, and no prompt, preview or apply carries its file or text."""
    runner, model, read = _withholding(monkeypatch, tmp_path, _SECRET_MENTION)
    _project(tmp_path, {"docs/secret/README.md": "confidential"})
    for execute in (False, True):
        r = review(execute=execute, max_model_calls=8, root=str(tmp_path))
        assert r.unresolved == 1 and r.candidates == ()
        ((chunk, why),) = r.withheld
        assert chunk == "mention:docs/secret/README.md:4"
        assert "corpus.served_visibilities" in why and _CODEWORD not in why
        assert r.preview == "" and model.prompts == []
    assert "apply_refactor" not in runner.calls and read == []


@pytest.mark.parametrize(
    "corpus", ["absent", "not-json", "not-in-it", "no-config"], ids=lambda c: c
)
def test_a_finding_whose_level_the_corpus_cannot_give_is_never_sent(
    monkeypatch, tmp_path, corpus
):
    """Fail closed: with no readable corpus, no node for the file, or no
    config to give the served levels, the finding is withheld and no prompt
    is sent."""
    runner, model, _ = _withholding(monkeypatch, tmp_path, _SECRET_MENTION)
    _project(tmp_path, {"docs/other.md": "internal"})
    if corpus == "absent":
        (tmp_path / "wiki" / "corpus.json").unlink()
    elif corpus == "not-json":
        (tmp_path / "wiki" / "corpus.json").write_text("{not json")
    elif corpus == "no-config":
        _project(tmp_path, {"docs/secret/README.md": "public"})
        (tmp_path / "config" / "project.json").unlink()
    r = review(execute=True, max_model_calls=8, root=str(tmp_path))
    assert r.candidates == () and model.prompts == []
    assert [chunk for chunk, _ in r.withheld] == ["mention:docs/secret/README.md:4"]
    assert "apply_refactor" not in runner.calls


@pytest.mark.parametrize("hidden_first", [True, False])
def test_a_file_with_one_hidden_node_is_withheld_beside_a_served_one(
    monkeypatch, tmp_path, hidden_first
):
    """Every node a file carries must be served, not one: a file whose corpus
    holds a public node and a confidential one for it is withheld, though the
    file states a served level on disk and one of its nodes is served. The
    hidden node comes first and last, so a check that keeps only one node per
    path is caught in either order."""
    runner, model, read = _withholding(monkeypatch, tmp_path, _SECRET_MENTION)
    _project(tmp_path, {"docs/secret/README.md": "public"})
    path = "docs/secret/README.md"
    served = {"node_id": "doc", "path": path, "kind": "doc", "visibility": "public"}
    hidden = {
        "node_id": "doc#part",
        "path": path,
        "kind": "section",
        "visibility": "confidential",
    }
    corpus = {"nodes": [hidden, served] if hidden_first else [served, hidden]}
    (tmp_path / "wiki" / "corpus.json").write_text(json.dumps(corpus))
    r = review(execute=True, max_model_calls=8, root=str(tmp_path))
    assert r.candidates == () and model.prompts == [] and read == []
    ((chunk, why),) = r.withheld
    assert chunk == "mention:docs/secret/README.md:4"
    # The corpus check refuses it, not the on-disk one: the file states public.
    assert "is at a level outside corpus.served_visibilities" in why
    assert "apply_refactor" not in runner.calls


def test_a_served_finding_still_goes_beside_a_withheld_one(monkeypatch, tmp_path):
    both = dict(
        _SECRET_MENTION,
        unresolved_mentions=_SECRET_MENTION["unresolved_mentions"]
        + _REVIEW["unresolved_mentions"],
    )
    runner, model, read = _withholding(monkeypatch, tmp_path, both)
    _project(tmp_path, {"docs/secret/README.md": "restricted", "docs/b.md": "public"})
    r = review(execute=True, max_model_calls=8, root=str(tmp_path))
    assert r.candidates == ("mention:docs/b.md:4",) and len(model.prompts) == 1
    assert "docs/secret" not in model.prompts[0] and "docs/secret/README.md" not in read
    assert [chunk for chunk, _ in r.withheld] == ["mention:docs/secret/README.md:4"]


def test_a_chunk_whose_file_left_the_served_levels_is_declined_at_propose(
    monkeypatch, tmp_path
):
    """A run resumed from a snapshot queued before the file's level changed
    asks the corpus again at propose, so the chunk gets no model call."""
    # By its module name, as the seams patch it: check_D keeps the private
    # submodule out of an import statement.
    brain = sys.modules[_BRAIN]

    _project(tmp_path, {"docs/secret/README.md": "confidential"})
    model = _Model(_SPEC)
    meter = ModelMeter(None, 8, lambda name: model)
    chunk = {
        "id": "mention:docs/secret/README.md:4",
        "kind": "mention",
        "path": "docs/secret/README.md",
        "line": 4,
        "finding": "`x` resolves to nothing",
        "text": _CODEWORD,
    }
    state = {
        "root": str(tmp_path),
        "corpus": str(tmp_path / "wiki" / "corpus.json"),
        "chunks": [chunk],
        "cursor": 0,
    }
    assert brain._propose(state, meter) == {"spec": None}
    assert model.prompts == []


def test_the_cli_prints_one_line_per_withheld_finding_and_the_hook_counts_them(
    monkeypatch, capsys
):
    sys.path.insert(0, str(_ROOT / "scripts"))
    sys.path.insert(0, str(_ROOT / "scripts" / "hooks"))
    import doc_review as cli
    import on_stop_doc_review as hook

    why = "docs/secret/README.md is at a level outside corpus.served_visibilities"
    report = DocReviewReport(
        baseline_green=True,
        stale=0,
        unresolved=1,
        rosters=0,
        candidates=(),
        applied=(),
        skipped=(),
        withheld=(("mention:docs/secret/README.md:4", why),),
        preview="",
        dry_run=True,
    )
    monkeypatch.setattr(cli, "review", lambda **kwargs: report)
    assert cli.main([]) == 0
    assert "  withheld mention:docs/secret/README.md:4: %s\n" % why in (
        capsys.readouterr().out
    )
    assert cli.main(["--json"]) == 0
    assert json.loads(capsys.readouterr().out)["withheld"] == [
        {"id": "mention:docs/secret/README.md:4", "why": why}
    ]
    monkeypatch.setattr(hook, "review", lambda **kwargs: report)
    assert hook.main(["payload"]) == 0
    assert "0 chunk(s) queued, 1 withheld from the model" in capsys.readouterr().out


_GUIDE_MENTION = dict(
    _REVIEW,
    findings=[],
    unresolved_mentions=[
        {"path": reclassify.GUIDE, "line": 13, "mention": "scripts/gone.py"}
    ],
    rosters=[],
)


@pytest.mark.parametrize("how", reclassify.HOWS)
def test_a_doc_reclassified_after_the_build_is_never_sent(monkeypatch, tmp_path, how):
    """The corpus says `docs/pubguide.md` is public; the file then states a
    stricter level, or none that can be read. Its text is read from disk, so
    the level it states there now decides: the finding is withheld with why,
    no prompt carries the text, and a chunk queued before the change is
    declined at propose with no model call."""
    runner = _Runner(review=_GUIDE_MENTION)
    model = _Model(_SPEC)
    monkeypatch.setattr(_BRAIN + "._run", runner)
    monkeypatch.setattr(_BRAIN + ".get_model", lambda name=None: model)
    reclassify.public_project(tmp_path, _CODEWORD)
    before = review(execute=True, max_model_calls=8, root=str(tmp_path))
    # The text reaches a prompt while the file is public, so a leak is seen.
    assert before.withheld == () and any(_CODEWORD in p for p in model.prompts)
    queued = review(execute=False, max_model_calls=8, root=str(tmp_path))
    assert _CODEWORD in queued.preview
    reclassify.reclassify(tmp_path / reclassify.GUIDE, how)
    model.prompts.clear()
    for execute in (False, True):
        r = review(execute=execute, max_model_calls=8, root=str(tmp_path))
        assert r.candidates == () and r.preview == "" and model.prompts == []
        ((chunk, why),) = r.withheld
        assert chunk == "mention:%s:13" % reclassify.GUIDE
        assert "on disk now" in why and _CODEWORD not in why
    brain = sys.modules[_BRAIN]
    state = {
        "root": str(tmp_path),
        "corpus": str(tmp_path / "wiki" / "corpus.json"),
        "chunks": [
            {
                "id": "mention:%s:13" % reclassify.GUIDE,
                "kind": "mention",
                "path": reclassify.GUIDE,
                "line": 13,
                "finding": "`x` resolves to nothing",
                "text": _CODEWORD,
            }
        ],
        "cursor": 0,
    }
    assert brain._propose(state, ModelMeter(None, 8, lambda name: model)) == {
        "spec": None
    }
    assert model.prompts == []


def test_the_style_rules_are_retrieved_on_the_level_each_file_states_under_the_root(
    tmp_path,
):
    """The style-rule retrieval hands query_corpus the reviewed root as
    `--root`, over the real tool: the guide, whose body carries the rule
    query's words, is a retrieved rule while it is public, and is not once
    the file under that root states confidential. This checkout holds no
    such file, so a retrieval that drops `--root` retrieves no guide at all."""
    # The reviewer takes only the guide's own path as its rules.
    style_guide = "docs/guides/doc-style.md"
    reclassify.public_project(
        tmp_path,
        "Documentation style: a roster row names its discriminator.",
        path=style_guide,
    )
    brain = sys.modules[_BRAIN]
    state = {
        "root": str(tmp_path),
        "corpus": str(tmp_path / "wiki" / "corpus.json"),
        "chunks": [],
    }
    guide = {"pubguide", "pubguide#part"}

    def retrieved():
        return {n["node_id"] for n in brain._retrieve(state)["rules"]} & guide

    assert retrieved() == guide
    reclassify.reclassify(tmp_path / style_guide, "own")
    assert retrieved() == set()


def test_a_change_opener_is_a_chunk_between_mentions_and_rosters(monkeypatch, tmp_path):
    """The opener rule is advisory, so a reader judges each one: "Now run X"
    is a step to keep, "Now runs X" a change report for CHANGELOG.md."""
    with_opener = dict(
        _REVIEW, change_openers=[{"path": "docs/c.md", "line": 2, "phrase": "now"}]
    )
    _project(
        tmp_path,
        {
            "docs/b.md": "internal",
            "docs/c.md": "internal",
            "scripts/README.md": "internal",
        },
    )
    runner = _Runner(review=with_opener)
    monkeypatch.setattr(_BRAIN + "._run", runner)
    monkeypatch.setattr(_BRAIN + "._read_lines", lambda *a, **k: "")
    r = review(root=str(tmp_path))
    assert r.candidates == (
        "mention:docs/b.md:4",
        "opener:docs/c.md:2",
        "roster:scripts/README.md:x.py",
    )
    assert "kind: mention" in r.preview


def test_an_opener_on_a_hidden_document_is_withheld_before_reading(
    monkeypatch, tmp_path
):
    report = dict(
        _REVIEW,
        unresolved_mentions=[],
        rosters=[],
        change_openers=[{"path": "docs/secret/README.md", "line": 4, "phrase": "now"}],
    )
    runner, model, read = _withholding(monkeypatch, tmp_path, report)
    _project(tmp_path, {"docs/secret/README.md": "confidential"})
    for execute in (False, True):
        result = review(execute=execute, max_model_calls=8, root=str(tmp_path))
        assert result.candidates == () and result.preview == ""
        assert [chunk for chunk, _why in result.withheld] == [
            "opener:docs/secret/README.md:4"
        ]
    assert read == [] and model.prompts == []
    assert "apply_refactor" not in runner.calls


@pytest.mark.parametrize(
    "mode", [[], ["--json"], ["--execute"], ["--execute", "--json"]]
)
def test_the_doc_review_cli_reports_every_opener_beyond_the_chunk_limit(
    monkeypatch, tmp_path, capsys, mode
):
    sys.path.insert(0, str(_ROOT / "scripts"))
    import doc_review as cli

    openers = [
        {"path": "docs/b.md", "line": 4, "phrase": "now"},
        {"path": "docs/c.md.jinja", "line": 2, "phrase": "removed"},
    ]
    report = dict(_REVIEW, unresolved_mentions=[], rosters=[], change_openers=openers)
    runner = _Runner(review=report)
    monkeypatch.setattr(_BRAIN + "._run", runner)
    _project(tmp_path)
    assert cli.main(["--root", str(tmp_path), "--max-chunks", "0"] + mode) == 0
    out = capsys.readouterr().out
    if "--json" in mode:
        assert json.loads(out)["change_openers"] == openers
    else:
        lines = [line for line in out.splitlines() if line.startswith("OPENER ")]
        assert len(lines) == 2
        assert lines[0].startswith("OPENER docs/b.md:4:")
        assert lines[1].startswith("OPENER docs/c.md.jinja:2:")
        assert all("(advisory)" in line for line in lines)
    assert "apply_refactor" not in runner.calls


def test_pending_journal_then_spec_applies_and_logs_recovery(
    seams, monkeypatch, caplog
):
    runner, model, root = seams
    calls = []

    def pending(args, stdin=None, *, root):
        if "scripts/apply_refactor.py" not in args:
            return runner(args, stdin, root=root)
        calls.append(args)
        assert not {"--recover", "--discard-journal", "--yes"}.intersection(args)
        return (
            0,
            json.dumps(
                {
                    "recovered": ["prior.md"],
                    "applied": True,
                    "files": [args[args.index("--allow") + 1]],
                }
            ),
            "",
        )

    monkeypatch.setattr(_BRAIN + "._run", pending)
    caplog.set_level("INFO")
    result = review(execute=True, max_model_calls=8, root=str(root))
    assert result.applied and len(calls) == 2
    assert "prior.md" in caplog.text and "recover" in caplog.text.lower()
