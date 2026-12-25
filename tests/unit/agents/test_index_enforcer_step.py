"""
title: Unit — the index enforcer's model step runs on an injected backend
kind: tests
layer: n/a
summary: index_enforcer.summarize_gap(node, backend=b) sends b the agent's real gap prompt (its prompt.md preamble, the one-sentence task and the node's title, path and text excerpt) and returns b's reply stripped; the plan's fill step calls the same function, so the eval harness judges the code enforce() runs.
"""

import json
import sys
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import Mock

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT))

from agents.index_enforcer import enforce, summarize_gap  # noqa: E402
from models import ModelBackend  # noqa: E402
from runtimes import FileCheckpointer, MemoryCheckpointer  # noqa: E402
from scripts import config_loader  # noqa: E402
from scripts.tool_reports import ToolReportUnreadable  # noqa: E402

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("resume", [False, True])
def test_filtered_gap_is_reported_once_and_next_gap_fills(
    tmp_path, monkeypatch, resume
):
    from models import IncompleteReply

    nodes = [
        {"node_id": name, "path": name + ".md", "visibility": "internal"}
        for name in ("filtered", "first", "last")
    ]
    corpus = tmp_path / "wiki/corpus.json"
    corpus.parent.mkdir()
    corpus.write_text(json.dumps({"nodes": nodes}))
    (tmp_path / "config").mkdir()
    (tmp_path / "config/project.json").write_text("{}")
    for node in nodes:
        (tmp_path / node["path"]).write_text("---\nvisibility: internal\n---\nbody\n")
    calls = []

    class Model(ModelBackend):
        name = "filtering"
        interrupted = False

        def run(self, prompt, **opts):
            path = next(
                line for line in prompt.splitlines() if line.startswith("path:")
            )
            calls.append(path)
            if path == "path: filtered.md":
                raise IncompleteReply("completion refused: content_filter")
            if resume and not self.interrupted:
                self.interrupted = True
                raise RuntimeError("interrupted")
            return "Generated summary."

    model = Model()
    monkeypatch.setattr("agents.index_enforcer._brain._run", lambda args: (0, "[]", ""))
    monkeypatch.setattr("agents.index_enforcer._brain.get_model", lambda *args: model)
    cp = (
        FileCheckpointer(str(tmp_path / "checkpoints"))
        if resume
        else MemoryCheckpointer()
    )
    options = {
        "root": str(tmp_path),
        "execute": True,
        "fix_gaps": True,
        "checkpointer": cp,
    }
    if resume:
        with pytest.raises(RuntimeError, match="interrupted"):
            enforce(**options, max_model_calls=3)
    report = enforce(**options, max_model_calls=2 if resume else 3)
    assert report.declined == (("filtered", "filtered.md"),)
    assert report.gaps_filled == 2
    assert calls.count("path: filtered.md") == 1
    assert "summary_source" not in json.loads(corpus.read_text())["nodes"][0]


def test_unsendable_gap_is_read_only_once_per_run(tmp_path, monkeypatch):
    from scripts import corpus_level

    nodes = [
        {"node_id": name, "path": name + ".md", "visibility": "internal"}
        for name in ("hidden", "first", "last")
    ]
    corpus = tmp_path / "wiki/corpus.json"
    corpus.parent.mkdir()
    corpus.write_text(json.dumps({"nodes": nodes}))
    (tmp_path / "config").mkdir()
    (tmp_path / "config/project.json").write_text("{}")
    reads = []

    def stated(root, path, walked=None):
        reads.append(path)
        return ["confidential" if path == "hidden.md" else "internal"]

    monkeypatch.setattr(corpus_level, "stated_now", stated)
    monkeypatch.setattr("agents.index_enforcer._brain._run", lambda args: (0, "[]", ""))
    monkeypatch.setattr(
        "agents.index_enforcer._brain.get_model", lambda *args: _Seen("Summary.")
    )
    report = enforce(
        root=str(tmp_path),
        execute=True,
        fix_gaps=True,
        checkpointer=MemoryCheckpointer(),
        max_model_calls=2,
    )
    assert report.gaps_filled == 2
    assert reads.count("hidden.md") == 1


def test_failed_publication_preserves_previous_corpus(tmp_path, monkeypatch):
    import builtins

    target = tmp_path / "wiki/corpus.json"
    target.parent.mkdir()
    old = json.dumps(
        {"nodes": [{"node_id": "gap", "path": "node.md", "visibility": "internal"}]}
    ).encode("utf-8")
    target.write_bytes(old)
    monkeypatch.setattr("agents.index_enforcer._brain._run", lambda args: (0, "[]", ""))
    cp = MemoryCheckpointer()
    monkeypatch.setattr(
        "agents.index_enforcer._brain.get_model", lambda *args: _Seen("Summary.")
    )
    (tmp_path / "config").mkdir()
    (tmp_path / "config/project.json").write_text("{}", "utf-8")
    (tmp_path / "node.md").write_text("---\nvisibility: internal\n---\nbody\n", "utf-8")
    real_open = builtins.open

    @contextmanager
    def failing_open(path, mode="r", *args, **kwargs):
        with real_open(path, mode, *args, **kwargs) as stream:
            if "w" in mode or "x" in mode:

                def partial_write(data):
                    stream.write(data[:1])
                    raise OSError("disk full")

                proxy = Mock(wraps=stream)
                proxy.write.side_effect = partial_write
                yield proxy
            else:
                yield stream

    monkeypatch.setattr(builtins, "open", failing_open)
    with pytest.raises(OSError, match="disk full"):
        enforce(
            root=str(tmp_path),
            execute=True,
            fix_gaps=True,
            max_model_calls=1,
            checkpointer=cp,
        )
    assert target.read_bytes() == old
    assert list(target.parent.iterdir()) == [target]
    assert cp.load("index_enforce")["cursor"] == "commit"


def test_fill_reads_only_through_first_eligible_gap(tmp_path, monkeypatch):
    from scripts import corpus_level

    nodes = [
        {"node_id": name, "path": name + ".md", "visibility": "internal"}
        for name in ["hidden", "first", "last"]
    ]
    corpus = tmp_path / "wiki/corpus.json"
    corpus.parent.mkdir()
    corpus.write_text(json.dumps({"nodes": nodes, "leave_out": []}))
    (tmp_path / "config").mkdir()
    (tmp_path / "config/project.json").write_text("{}")
    reads = []
    walks = Mock(wraps=corpus_level.chain_walk)
    monkeypatch.setattr(corpus_level, "chain_walk", walks)

    def stated(root, path, walked=None):
        reads.append(path)
        assert walked is not None
        return ["confidential" if path == "hidden.md" else "internal"]

    monkeypatch.setattr(corpus_level, "stated_now", stated)
    monkeypatch.setattr("agents.index_enforcer._brain._run", lambda args: (0, "[]", ""))

    class StopAfterFirst(ModelBackend):
        name = "stop"

        def run(self, prompt, **opts):
            assert "path: first.md" in prompt
            raise RuntimeError("first eligible gap reached")

    monkeypatch.setattr(
        "agents.index_enforcer._brain.get_model", lambda *args: StopAfterFirst()
    )
    with pytest.raises(RuntimeError, match="first eligible gap reached"):
        enforce(
            root=str(tmp_path),
            execute=True,
            fix_gaps=True,
            max_model_calls=1,
            checkpointer=MemoryCheckpointer(),
        )
    assert reads == ["hidden.md", "first.md", "first.md"]
    assert walks.call_count == 1


@pytest.mark.parametrize("fault", ["directory", "leave_out"])
def test_unreadable_fill_chain_is_a_tool_report(tmp_path, monkeypatch, fault):
    corpus = tmp_path / "wiki/corpus.json"
    corpus.parent.mkdir()
    corpus.write_text(
        json.dumps({"nodes": [], "leave_out": "x" if fault == "leave_out" else []})
    )
    (tmp_path / "config").mkdir()
    (tmp_path / "config/project.json").write_text("{}")
    monkeypatch.setattr("agents.index_enforcer._brain._run", lambda args: (0, "[]", ""))
    if fault == "directory":
        import os

        blocked = tmp_path / "blocked"
        blocked.mkdir()
        scandir = os.scandir

        def refusing_scandir(path):
            if Path(path) == blocked:
                raise PermissionError(13, "cannot list", str(blocked))
            return scandir(path)

        monkeypatch.setattr(os, "scandir", refusing_scandir)
    with pytest.raises(ToolReportUnreadable, match="visibility") as raised:
        enforce(root=str(tmp_path), fix_gaps=True, checkpointer=MemoryCheckpointer())
    assert all(part.strip() for part in raised.value.parts)
    assert ("blocked" if fault == "directory" else "leave_out") in raised.value.parts[1]
    assert "rerun" in raised.value.parts[2]


@pytest.mark.parametrize("resume", [False, True])
def test_fill_walks_once_per_run(tmp_path, monkeypatch, resume):
    from scripts import corpus_level

    nodes = [
        {"node_id": str(i), "path": "%d.md" % i, "visibility": "internal"}
        for i in range(3)
    ]
    corpus = tmp_path / "wiki/corpus.json"
    corpus.parent.mkdir()
    corpus.write_text(json.dumps({"nodes": nodes, "leave_out": []}))
    (tmp_path / "config").mkdir()
    (tmp_path / "config/project.json").write_text("{}")
    for node in nodes:
        (tmp_path / node["path"]).write_text("---\nvisibility: internal\n---\nbody\n")
    walks = Mock(wraps=corpus_level.chain_walk)
    monkeypatch.setattr(corpus_level, "chain_walk", walks)
    monkeypatch.setattr("agents.index_enforcer._brain._run", lambda args: (0, "[]", ""))
    model = _Seen("Generated summary.")
    cp = MemoryCheckpointer()
    if resume:

        class Interrupted(ModelBackend):
            name = "interrupted"

            def run(self, prompt, **opts):
                raise RuntimeError("interrupted")

        monkeypatch.setattr(
            "agents.index_enforcer._brain.get_model", lambda *args: Interrupted()
        )
        with pytest.raises(RuntimeError, match="interrupted"):
            enforce(
                root=str(tmp_path),
                execute=True,
                fix_gaps=True,
                max_model_calls=3,
                checkpointer=cp,
            )
        walks.reset_mock()
    monkeypatch.setattr("agents.index_enforcer._brain.get_model", lambda *args: model)
    report = enforce(
        root=str(tmp_path),
        execute=True,
        fix_gaps=True,
        max_model_calls=3,
        checkpointer=cp,
    )
    assert report.gaps_filled == 3
    assert len(model.prompts) == 3
    assert walks.call_count == 1


@pytest.mark.parametrize("excluded", [False, True])
def test_fill_respects_alias_visibility_and_recorded_exclusions(
    tmp_path, monkeypatch, excluded
):
    corpus = tmp_path / "wiki/corpus.json"
    corpus.parent.mkdir()
    node = {"node_id": "gap", "path": "node.md", "visibility": "internal"}
    corpus.write_text(
        json.dumps({"nodes": [node], "leave_out": ["private"] if excluded else []})
    )
    (tmp_path / "node.md").write_text("---\nvisibility: internal\n---\nbody\n")
    (tmp_path / "config").mkdir()
    (tmp_path / "config/project.json").write_text("{}")
    private = tmp_path / "private"
    private.mkdir()
    (private / "README.md").write_text("---\nvisibility: confidential\n---\n")
    (private / "alias.md").symlink_to(tmp_path / "node.md")
    model = _Seen("Generated summary.")
    monkeypatch.setattr("agents.index_enforcer._brain.get_model", lambda *args: model)
    monkeypatch.setattr("agents.index_enforcer._brain._run", lambda args: (0, "[]", ""))
    report = enforce(
        root=str(tmp_path),
        execute=True,
        fix_gaps=True,
        max_model_calls=1,
        checkpointer=MemoryCheckpointer(),
    )
    assert report.gaps_filled == int(excluded)
    assert len(model.prompts) == int(excluded)


@pytest.mark.parametrize(
    "data", ["{broken", "[]", "{}", '{"nodes": null}', '{"nodes": 5}', '{"nodes": [5]}']
)
def test_malformed_corpus_counts_are_unknown(tmp_path, monkeypatch, data):
    corpus = tmp_path / "wiki/corpus.json"
    corpus.parent.mkdir()
    corpus.write_text(data, "utf-8")
    calls = []

    def run(args):
        calls.append(args[0])
        return 0, "[]", ""

    monkeypatch.setattr("agents.index_enforcer._brain._run", run)
    with pytest.raises(ToolReportUnreadable, match="unknown") as raised:
        enforce(root=str(tmp_path), checkpointer=MemoryCheckpointer())
    assert "wiki/corpus.json" in raised.value.parts[1]
    assert "scripts/accountability_report.py" not in calls


def test_missing_corpus_is_unknown_before_owner_report(tmp_path, monkeypatch):
    calls = []

    def run(args):
        calls.append(args[0])
        return 0, "[]", ""

    monkeypatch.setattr("agents.index_enforcer._brain._run", run)
    with pytest.raises(ToolReportUnreadable, match="unknown") as raised:
        enforce(root=str(tmp_path))
    assert "wiki/corpus.json" in raised.value.parts[1]
    assert "scripts/accountability_report.py" not in calls


@pytest.mark.parametrize("stage", ["report", "commit"])
@pytest.mark.parametrize(
    "depth", [config_loader.JSON_MAX_DEPTH, config_loader.JSON_MAX_DEPTH + 1, 10000]
)
def test_corpus_depth_refused_before_truncation(tmp_path, monkeypatch, stage, depth):
    corpus = tmp_path / "wiki" / "corpus.json"
    corpus.parent.mkdir()
    text = '{"nodes": [], "pad":' + "[" * (depth - 1) + "0" + "]" * (depth - 1) + "}"
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "project.json").write_text("{}", "utf-8")
    source = tmp_path / "node.md"
    source.write_text("---\nvisibility: internal\n---\nbody\n", "utf-8")
    initial = {
        "nodes": [{"node_id": "gap", "path": "node.md", "visibility": "internal"}]
    }
    corpus.write_text(text if stage == "report" else json.dumps(initial), "utf-8")

    class Rebuilt(ModelBackend):
        name = "rebuilt"

        def run(self, prompt, **opts):
            corpus.write_text(text, "utf-8")
            return "A summary."

    def run(args):
        if args[0] == "scripts/accountability_report.py":
            return 0, "[]", ""
        return 0, "", ""

    monkeypatch.setattr("agents.index_enforcer._brain._run", run)
    monkeypatch.setattr(
        "agents.index_enforcer._brain.get_model", lambda *args: Rebuilt()
    )
    options = {
        "root": str(tmp_path),
        "execute": True,
        "fix_gaps": True,
        "max_model_calls": 1,
        "checkpointer": MemoryCheckpointer(),
    }
    if depth > config_loader.JSON_MAX_DEPTH:
        with pytest.raises(ToolReportUnreadable, match="corpus") as raised:
            enforce(**options)
        assert all(part.strip() for part in raised.value.parts)
        assert str(corpus) in raised.value.parts[1]
        assert corpus.read_text("utf-8") == text
        saved = options["checkpointer"].load("index_enforce")
        assert saved["cursor"] == stage
        if stage == "commit":
            assert saved["state"]["corpus"]["nodes"][0]["summary"] == "A summary."
    else:
        report = enforce(**options)
        assert report.nodes == (1 if stage == "commit" else 0)
        assert report.gaps_filled == 0


class _Seen(ModelBackend):
    name = "seen"

    def __init__(self, reply):
        self.reply = reply
        self.prompts = []

    def run(self, prompt, **opts):
        self.prompts.append(prompt)
        return self.reply


def test_summarize_gap_sends_the_real_prompt_and_strips_the_reply():
    node = {
        "title": "Ingest",
        "path": "src/ingest.py",
        "text_excerpt": "def ingest(): ...",
    }
    seen = _Seen("\n Reads events into the queue.  \n")
    assert summarize_gap(node, backend=seen) == "Reads events into the queue."
    (prompt,) = seen.prompts
    preamble = (_ROOT / "agents" / "index_enforcer" / "prompt.md").read_text("utf-8")
    assert prompt.startswith(preamble)
    assert "Write ONE plain sentence" in prompt
    assert "title: Ingest\npath: src/ingest.py\n---\ndef ingest(): ..." in prompt


def test_owner_report_uses_the_corpus_under_the_agent_root(tmp_path, monkeypatch):
    corpus = tmp_path / "wiki" / "corpus.json"
    corpus.parent.mkdir()
    corpus.write_text('{"nodes": []}', "utf-8")
    calls = []

    def run(args):
        calls.append(args)
        return (
            (0, "[]", "")
            if args[0] == "scripts/accountability_report.py"
            else (0, "", "")
        )

    monkeypatch.setattr("agents.index_enforcer._brain._run", run)
    enforce(root=str(tmp_path))
    owner_calls = [
        args for args in calls if args[0] == "scripts/accountability_report.py"
    ]
    assert owner_calls == [
        ["scripts/accountability_report.py", "--corpus", str(corpus), "--json"]
    ]


@pytest.mark.parametrize("relative", [False, True], ids=["absolute", "relative"])
def test_every_tool_uses_the_absolute_agent_root(tmp_path, monkeypatch, relative):
    root = tmp_path / "rel"
    corpus = root / "wiki" / "corpus.json"
    corpus.parent.mkdir(parents=True)
    corpus.write_text('{"nodes": []}', "utf-8")
    monkeypatch.chdir(tmp_path)
    calls = []

    def run(args):
        calls.append(args)
        return (
            (0, "[]", "")
            if args[0] == "scripts/accountability_report.py"
            else (0, "", "")
        )

    monkeypatch.setattr("agents.index_enforcer._brain._run", run)
    report = enforce(root="rel" if relative else str(root), execute=True)
    assert calls == [
        ["scripts/check_structure.py", "--root", str(root)],
        [
            "scripts/jobs/build_corpus.py",
            "--root",
            str(root),
            "--out",
            str(corpus),
        ],
        ["scripts/jobs/link_corpus.py", "--corpus", str(corpus)],
        ["scripts/accountability_report.py", "--corpus", str(corpus), "--json"],
    ]
    assert report.corpus_path == "wiki/corpus.json"


@pytest.mark.parametrize("execute", [False, True], ids=["dry-run", "execute"])
@pytest.mark.parametrize(
    "out",
    ["not JSON", "", "{}", "[1]", "no corpus at wiki/corpus.json; unexpected"],
    ids=["non-JSON", "blank", "object", "non-object-member", "other-notice"],
)
def test_unreadable_owner_report_fails_the_run(tmp_path, monkeypatch, execute, out):
    """A broken tool raises the shared refusal, never a clean owner-gap report."""
    corpus = tmp_path / "wiki" / "corpus.json"
    corpus.parent.mkdir()
    corpus.write_text('{"nodes": []}', "utf-8")

    def run(args):
        if args[0] == "scripts/accountability_report.py":
            return 0, out, "owner report diagnostic"
        return 0, "", ""

    monkeypatch.setattr("agents.index_enforcer._brain._run", run)
    with pytest.raises(ToolReportUnreadable, match="accountability_report") as raised:
        enforce(root=str(tmp_path), execute=execute)
    assert str(tmp_path) in raised.value.parts[1]
    assert "exited 0" in raised.value.parts[1]
    assert "owner report diagnostic" in raised.value.parts[1]
    assert all(part.strip() for part in raised.value.parts)


@pytest.mark.parametrize("execute", [False, True], ids=["dry-run", "execute"])
def test_absent_corpus_refuses_before_the_owner_tool(tmp_path, monkeypatch, execute):
    calls = []

    def run(args):
        calls.append(args)
        return (
            (0, "[]", "")
            if args[0] == "scripts/accountability_report.py"
            else (0, "", "")
        )

    monkeypatch.setattr("agents.index_enforcer._brain._run", run)
    with pytest.raises(ToolReportUnreadable, match="unknown"):
        enforce(root=str(tmp_path), execute=execute)
    assert not any(args[0] == "scripts/accountability_report.py" for args in calls)


@pytest.mark.parametrize("execute", [False, True], ids=["dry-run", "execute"])
def test_existing_corpus_rejects_a_no_corpus_notice(tmp_path, monkeypatch, execute):
    corpus = tmp_path / "wiki" / "corpus.json"
    corpus.parent.mkdir()
    corpus.write_text('{"nodes": []}', "utf-8")

    def run(args):
        if args[0] == "scripts/accountability_report.py":
            return 0, "no corpus at wiki/corpus.json; run build_corpus.py first.\n", ""
        return 0, "", ""

    monkeypatch.setattr("agents.index_enforcer._brain._run", run)
    with pytest.raises(ToolReportUnreadable, match="accountability_report"):
        enforce(root=str(tmp_path), execute=execute)


def test_unreadable_owner_report_with_failed_status_fails_the_run(
    tmp_path, monkeypatch
):
    corpus = tmp_path / "wiki" / "corpus.json"
    corpus.parent.mkdir()
    corpus.write_text('{"nodes": []}', "utf-8")

    def run(args):
        if args[0] == "scripts/accountability_report.py":
            return 1, "not JSON", "owner report diagnostic"
        return 0, "", ""

    monkeypatch.setattr("agents.index_enforcer._brain._run", run)
    with pytest.raises(ToolReportUnreadable, match="exited 1"):
        enforce(root=str(tmp_path))
