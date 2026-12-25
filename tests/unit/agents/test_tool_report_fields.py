"""
title: Unit — agent tool report field refusals
kind: tests
layer: n/a
summary: Both editing brains stop on uncertain rollback and refuse missing or mistyped tool report fields before another chunk or model call.
"""

import importlib
import json

import pytest
from models import ModelBackend
from runtimes import MemoryCheckpointer
from scripts.tool_reports import ToolReportUnreadable

pytestmark = pytest.mark.unit


class _Edits(ModelBackend):
    name = "edits"

    def __init__(self):
        self.calls = 0

    def run(self, prompt, **opts):
        self.calls += 1
        return json.dumps(
            {"edits": [{"file": "docs/a.md", "find": "a", "replace": "b"}]}
        )


@pytest.fixture()
def harness(request, tmp_path, monkeypatch):
    name = request.param
    package = importlib.import_module("agents." + name)
    brain = importlib.import_module("agents." + name + "._brain")
    (tmp_path / "config").mkdir()
    (tmp_path / "config/project.json").write_text(
        '{"corpus": {"served_visibilities": ["internal"]}}'
    )
    (tmp_path / "config/practices.json").write_text('{"practices": []}')
    (tmp_path / "docs/guides").mkdir(parents=True)
    for path in ["docs/a.md", "docs/b.md", "docs/guides/doc-style.md"]:
        (tmp_path / path).write_text("---\nvisibility: internal\n---\na\n")
    nodes = [
        {"node_id": path, "path": path, "visibility": "internal", "tags": []}
        for path in ["docs/a.md", "docs/b.md", "docs/guides/doc-style.md"]
    ]
    (tmp_path / "wiki").mkdir()
    (tmp_path / "wiki/corpus.json").write_text(json.dumps({"nodes": nodes}))
    review = {
        "findings": [],
        "unresolved_mentions": [
            {"path": n["path"], "line": 4, "mention": "missing"} for n in nodes[:2]
        ],
        "rosters": [],
        "change_openers": None,
    }
    replies = {
        "scripts/query_corpus.py": (
            0,
            nodes if name == "practice_refactor" else nodes[2:],
        ),
        "scripts/jobs/review_docs.py": (0, review),
        "scripts/run_make_target.py": (0, {"ok": True}),
        "scripts/apply_refactor.py": (
            0,
            {"applied": False, "files": [], "recovered": []},
        ),
    }
    tools = []

    def run(args, **kwargs):
        tools.append(args[0])
        rc, report = replies[args[0]]
        return rc, json.dumps(report), "diagnostic"

    model = _Edits()
    monkeypatch.setattr(brain, "_run", run)
    monkeypatch.setattr(brain, "get_model", lambda *args, **kwargs: model)

    def invoke(*, execute=True):
        kwargs = {
            "root": str(tmp_path),
            "execute": execute,
            "max_model_calls": 3,
            "checkpointer": MemoryCheckpointer(),
        }
        if name == "practice_refactor":
            return package.refactor("practice", **kwargs)
        return package.review(**kwargs)

    return name, replies, tools, model, invoke


@pytest.mark.parametrize(
    "harness", ["practice_refactor", "doc_reviewer"], indirect=True
)
@pytest.mark.parametrize("excluded", [False, True])
def test_live_visibility_uses_one_walk_including_alias_chains(
    harness, tmp_path, monkeypatch, excluded
):
    from unittest.mock import Mock

    from scripts import corpus_level

    _, _, _, model, invoke = harness
    alias = tmp_path / "private"
    alias.mkdir()
    (alias / "README.md").write_text("---\nvisibility: confidential\n---\n")
    (alias / "a.md").symlink_to(tmp_path / "docs/a.md")
    corpus = tmp_path / "wiki/corpus.json"
    data = json.loads(corpus.read_text())
    data["leave_out"] = ["private"] if excluded else []
    corpus.write_text(json.dumps(data))
    walk = Mock(wraps=corpus_level.chain_walk)
    monkeypatch.setattr(corpus_level, "chain_walk", walk)
    result = invoke(execute=False)
    assert any("docs/a.md" in node for node in result.candidates) is excluded
    assert any("docs/b.md" in node for node in result.candidates)
    assert walk.call_count == 1
    assert model.calls == 0


@pytest.mark.parametrize(
    "harness", ["practice_refactor", "doc_reviewer"], indirect=True
)
@pytest.mark.parametrize(
    "report",
    [
        {"error": "RollbackError: could not restore docs/a.md", "recovered": []},
        {"recovered": []},
        {
            "applied": False,
            "error": "RollbackError: could not restore docs/a.md",
            "recovered": [],
        },
    ],
)
def test_uncertain_rollback_stops_before_next_chunk(harness, report):
    _, replies, tools, model, invoke = harness
    replies["scripts/apply_refactor.py"] = (1, report)
    with pytest.raises(RuntimeError, match=r"docs/a.md.*tree may be unrestored"):
        invoke()
    assert model.calls == 1
    assert tools.count("scripts/apply_refactor.py") == 1


@pytest.mark.parametrize(
    "harness", ["practice_refactor", "doc_reviewer"], indirect=True
)
@pytest.mark.parametrize("report", [{"ok": "false"}, {}, {"ok": 0}, {"ok": None}])
def test_gate_fields_refused_before_model(harness, report):
    _, replies, _, model, invoke = harness
    replies["scripts/run_make_target.py"] = (0, report)
    with pytest.raises(ToolReportUnreadable, match=r"run_make_target.py.*ok.*rerun"):
        invoke()
    assert model.calls == 0


@pytest.mark.parametrize(
    "field", ["findings", "unresolved_mentions", "rosters", "change_openers"]
)
@pytest.mark.parametrize("bad", ["missing", "text", "object", "scalar-item"])
@pytest.mark.parametrize("harness", ["doc_reviewer"], indirect=True)
def test_empty_review_report_is_unreadable(harness, field, bad):
    _, replies, _, model, invoke = harness
    report = replies["scripts/jobs/review_docs.py"][1].copy()
    if bad == "missing":
        del report[field]
    else:
        report[field] = {"text": "", "object": {}, "scalar-item": [1]}[bad]
    replies["scripts/jobs/review_docs.py"] = (0, report)
    with pytest.raises(
        ToolReportUnreadable, match=r"review_docs.py.*" + field + r".*rerun"
    ):
        invoke(execute=False)
    assert model.calls == 0


@pytest.mark.parametrize("harness", ["doc_reviewer"], indirect=True)
def test_empty_review_object_is_unreadable(harness):
    _, replies, _, _, invoke = harness
    replies["scripts/jobs/review_docs.py"] = (0, {})
    with pytest.raises(ToolReportUnreadable, match="findings"):
        invoke(execute=False)


@pytest.mark.parametrize(
    "harness", ["practice_refactor", "doc_reviewer"], indirect=True
)
@pytest.mark.parametrize(
    "field,bad",
    [
        (field, bad)
        for field in ("applied", "recovered", "files")
        for bad in ("missing", "string", "scalar-item")
        if (field, bad) != ("applied", "missing")
    ],
)
def test_apply_fields_refused_before_next_chunk(harness, field, bad):
    _, replies, tools, model, invoke = harness
    report = {"applied": True, "files": ["docs/a.md"], "recovered": []}
    if bad == "missing":
        del report[field]
    else:
        report[field] = "false" if bad == "string" else [1]
    replies["scripts/apply_refactor.py"] = (0, report)
    with pytest.raises(
        ToolReportUnreadable, match=r"apply_refactor.py.*" + field + r".*rerun"
    ):
        invoke()
    assert model.calls == 1
    assert tools.count("scripts/apply_refactor.py") == 1


@pytest.mark.parametrize(
    "harness", ["practice_refactor", "doc_reviewer"], indirect=True
)
@pytest.mark.parametrize("field", ["journal_conflict", "lock_busy", "error"])
def test_apply_optional_fields_are_typed_when_present(harness, field):
    _, replies, _, model, invoke = harness
    report = {"applied": False, "files": [], "recovered": [], field: ["false"]}
    replies["scripts/apply_refactor.py"] = (1, report)
    with pytest.raises(ToolReportUnreadable, match=field):
        invoke()
    assert model.calls == 1
