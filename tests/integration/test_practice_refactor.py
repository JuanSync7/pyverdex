"""
title: Integration — practice_refactor gated KG-walking loop
kind: tests
layer: backend
summary: A relative root reaches the corpus query as one absolute `--root`, with no `--corpus` beside it; a corpus given alone names its checkout, and the CLI hands refactor() that derived root, never its own `--root`; a root beside a corpus, a corpus outside some checkout's wiki/corpus.json, or one named that does not exist, is corpus_level.NotACheckout before any tool runs, and exit USAGE from the CLI. A corpus walk query_corpus refuses raises WalkRefused naming the exit status and the root, dry run and execute alike, before the baseline gate or any model call, and scripts/refactor_practice.py reports it as exit USAGE through the exit helper, the real query_corpus refusing a corpus that is not JSON. Dry-run walks the graph + gates the read-only baseline but proposes/writes nothing; execute proposes one bounded edit per chunk and a chunk is `refactored` only when the gated apply_refactor keeps make verify green (else rolled back -> `skipped`); a crash mid-refactor resumes at the cursor without re-applying accepted chunks. The gate is the run's: a reply that names a gate is declined before any apply, every apply is bound to its chunk's own file with `--allow`, a chunk with no path is declined before the model is called, and a chunk outside config/project.json corpus.served_visibilities is no candidate, nor is one whose file states a level outside it on disk now, or none that can be read, as a document reclassified after the corpus was built does; a saved run's chunk from such a file is declined at propose with no model call. Every tool call hands the refactored root to the runner, so run_tool reads the tool limits, and checks them against the gate keys, of the tree the gate runner reads.
"""

import json
import os
import re
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT))

from agents.practice_refactor import WalkRefused, refactor  # noqa: E402
from models import ModelMeter, RunNotApproved  # noqa: E402
from runtimes import FileCheckpointer  # noqa: E402
from scripts import corpus_level  # noqa: E402
from scripts.tool_reports import ToolReportUnreadable  # noqa: E402

import optional_deps  # noqa: E402
import reclassify  # noqa: E402

pytestmark = pytest.mark.integration

# Patch the model + CLI-subprocess seams by dotted path (no import of the private
# module symbols, so the package boundary holds — tests are callers too).
_BRAIN = "agents.practice_refactor._brain"
_CODEWORD = "CODEWORD-ZEBRA"

_NODES = [
    {
        "node_id": "n1",
        "path": "src/backend/a.py",
        "tags": ["backend"],
        "text_excerpt": "x1",
        "visibility": "internal",
    },
    {
        "node_id": "n2",
        "path": "src/backend/b.py",
        "tags": ["backend"],
        "text_excerpt": "x2",
        "visibility": "internal",
    },
]


class _Runner:
    """A fake `_run` that answers each tool CLI from data — no real subprocess.

    query_corpus -> the neighbourhood; run_make_target -> a green gate;
    apply_refactor -> accept (echoing the spec's files) or reject per `gate_ok`.
    Records the tool of every call so a test can assert what did and didn't run.
    """

    def __init__(self, nodes=_NODES, *, baseline_ok=True, gate_ok=True):
        self.nodes = nodes
        self.baseline_ok = baseline_ok
        self.gate_ok = gate_ok
        self.calls = []
        self.argvs = {}
        self.specs = []
        self.applied_files = []
        self.roots = []

    def __call__(self, args, stdin=None, *, root):
        self.roots.append(root)
        joined = " ".join(args)
        tool = next((a for a in args if a.endswith(".py")), "")
        self.argvs.setdefault(tool.rsplit("/", 1)[-1], []).append(list(args))
        if "query_corpus.py" in joined:
            self.calls.append("query_corpus")
            return 0, json.dumps(self.nodes), ""
        if "run_make_target.py" in joined:
            self.calls.append("run_make_target")
            return (
                0,
                json.dumps(
                    {
                        "target": "verify",
                        "ok": self.baseline_ok,
                        "returncode": 0 if self.baseline_ok else 1,
                        "output": "",
                    }
                ),
                "",
            )
        if "apply_refactor.py" in joined:
            self.calls.append("apply_refactor")
            spec = json.loads(stdin)
            self.specs.append(spec)
            files = [e["file"] for e in spec.get("edits", [])]
            if self.gate_ok:
                self.applied_files.extend(files)
            return (
                0 if self.gate_ok else 1,
                json.dumps(
                    {
                        "practice": spec.get("practice", ""),
                        "gate": "verify",
                        "applied": self.gate_ok,
                        "recovered": [],
                        "rolled_back": not self.gate_ok,
                        "files": files,
                        "gate_output": "ok" if self.gate_ok else "RED",
                    }
                ),
                "",
            )
        self.calls.append("other")
        return 0, "", ""


_CHUNK_PATH = re.compile(r"^path: (.*)$", re.MULTILINE)


def _chunk_edit(prompt):
    """One bounded edit to the file the prompt's chunk is from: the only file
    the brain binds apply_refactor to (`--allow <chunk path>`)."""
    path = _CHUNK_PATH.findall(prompt)[-1]
    return json.dumps({"edits": [{"file": path, "find": "old", "replace": "new"}]})


class _Model:
    name = "model"

    """A model that returns one bounded edit spec per chunk (or a scripted reply)."""

    def __init__(self, replies=None):
        self.replies = replies
        self.n = 0

    def run(self, prompt):
        self.n += 1
        if self.replies is not None:
            return self.replies[self.n - 1]
        return _chunk_edit(prompt)


@pytest.mark.parametrize("resume", [False, True])
@pytest.mark.parametrize("reply", ["empty", "filtered"])
def test_report_names_model_declines_and_continues(
    tmp_path, monkeypatch, capsys, reply, resume
):
    from models import IncompleteReply
    from scripts import refactor_practice

    _files(tmp_path)
    runner = _Runner()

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
            return _chunk_edit(prompt)

    monkeypatch.setattr(_BRAIN + "._run", runner)
    model = Model()
    monkeypatch.setattr(_BRAIN + ".get_model", lambda name=None: model)
    if resume:
        with pytest.raises(RuntimeError, match="interrupted"):
            refactor("p", root=str(tmp_path), execute=True, max_model_calls=2)
    result = refactor(
        "p", root=str(tmp_path), execute=True, max_model_calls=1 if resume else 2
    )
    assert result.declined == (("n1", "src/backend/a.py"),)
    assert result.refactored == ("src/backend/b.py",)
    assert result.skipped == ("n1",)
    assert runner.calls.count("apply_refactor") == 1
    monkeypatch.setattr(refactor_practice, "refactor", lambda *args, **kwargs: result)
    assert refactor_practice.main(["p", "--root", str(tmp_path)]) == 0
    output = capsys.readouterr().out
    assert "1 declined by the model" in output
    assert "model declined n1 (src/backend/a.py)" in output
    assert refactor_practice.main(["p", "--root", str(tmp_path), "--json"]) == 0
    assert json.loads(capsys.readouterr().out)["declined"] == [
        {"id": "n1", "path": "src/backend/a.py"}
    ]


@pytest.mark.parametrize("error", [OSError, ValueError, RecursionError])
def test_unreadable_visibility_chain_refuses_before_baseline(
    tmp_path, monkeypatch, error
):
    _files(tmp_path)
    runner = _Runner()
    monkeypatch.setattr(_BRAIN + "._run", runner)

    def unreadable(*args):
        raise error("visibility chain unavailable")

    monkeypatch.setattr(corpus_level, "chain_walk", unreadable)
    with pytest.raises(WalkRefused, match="live corpus chain cannot be read") as raised:
        refactor("p", root=str(tmp_path), execute=True, max_model_calls=2)
    assert all(part.strip() for part in raised.value.parts)
    assert runner.calls == ["query_corpus"]


def _files(root):
    """Write the files _NODES name under *root*, each stating no level, so the
    level they state on disk now is `internal`, as the corpus says: the walk
    and propose serve a chunk only on the level its file states now."""
    (root / "config").mkdir(exist_ok=True)
    (root / "config" / "project.json").write_text(
        json.dumps({"corpus": {"served_visibilities": ["public", "internal"]}})
    )
    (root / "config" / "practices.json").write_text('{"practices": []}')
    for node in _NODES:
        f = root / node["path"]
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text('"""\ntitle: %s\nsummary: s.\n"""\n' % node["node_id"])
    (root / "wiki").mkdir(exist_ok=True)
    (root / "wiki/corpus.json").write_text(
        json.dumps({"nodes": _NODES, "leave_out": []})
    )
    return str(root)


def _patch(monkeypatch, runner, model):
    monkeypatch.setattr(_BRAIN + "._run", runner)
    monkeypatch.setattr(_BRAIN + ".get_model", lambda name=None: model)


def _checkpointer(tmp_path):
    # The default checkpointer writes under the checkout's wiki/.runtime, and
    # would resume a snapshot an earlier crashed run left there.
    return FileCheckpointer(str(tmp_path / "checkpoints"))


def _deep_report():
    """A report beyond the shared reader's limit on every interpreter."""
    from scripts.config_loader import JSON_MAX_DEPTH

    return "[" * (JSON_MAX_DEPTH + 1) + "0" + "]" * (JSON_MAX_DEPTH + 1)


@pytest.mark.parametrize(
    "execute,tool",
    [
        (False, "query_corpus"),
        (True, "query_corpus"),
        (False, "run_make_target"),
        (True, "run_make_target"),
        (True, "apply_refactor"),
    ],
)
@pytest.mark.parametrize(
    "out", ["not JSON", "", " \n", "[1]", '"x"', "deep", "wrong-container"]
)
def test_unreadable_report_stops_before_the_next_step(
    tmp_path, monkeypatch, tool, out, execute
):
    if out == "deep":
        out = _deep_report()
    if out == "wrong-container":
        out = "{}" if tool == "query_corpus" else "[]"
    runner, model = _Runner(), _Model()

    def run(args, stdin=None, *, root):
        if args[0] == "scripts/%s.py" % tool:
            runner.calls.append(tool)
            return 0 if tool == "query_corpus" else 3, out, "tool diagnostic"
        return runner(args, stdin, root=root)

    _patch(monkeypatch, run, model)
    with pytest.raises(ToolReportUnreadable) as raised:
        refactor(
            "precise-container-types",
            root=_files(tmp_path),
            execute=execute,
            max_model_calls=8,
            checkpointer=_checkpointer(tmp_path),
        )
    what, on, next_step = raised.value.parts
    path = "scripts/%s.py" % tool
    assert path in what and path in next_step
    assert str(tmp_path) in on and "tool diagnostic" in on
    assert "exited %d" % (0 if tool == "query_corpus" else 3) in on
    expected = ["query_corpus", "run_make_target", "apply_refactor"]
    assert runner.calls == expected[: expected.index(tool) + 1]
    assert model.n == (1 if tool == "apply_refactor" else 0)
    assert runner.applied_files == []


@pytest.mark.parametrize(
    "execute,tool",
    [
        (False, "query_corpus"),
        (True, "query_corpus"),
        (False, "run_make_target"),
        (True, "run_make_target"),
        (True, "apply_refactor"),
    ],
)
def test_cli_reports_shared_tool_error_as_failure(
    tmp_path, monkeypatch, capsys, tool, execute
):
    from exit_codes import ExitCode
    from scripts import refactor_practice as cli

    runner, model = _Runner(), _Model()

    def run(args, stdin=None, *, root):
        if args[0] == "scripts/%s.py" % tool:
            return 0, "not JSON", "tool diagnostic"
        return runner(args, stdin, root=root)

    _patch(monkeypatch, run, model)
    root = _files(tmp_path)
    (tmp_path / "config/project.json").write_text(
        json.dumps({"agents": {"max_model_calls": 2}})
    )
    args = ["precise-container-types", "--root", root]
    if execute:
        args += ["--execute", "--max-nodes", "2"]
    assert cli.main(args) == ExitCode.FAILED
    captured = capsys.readouterr()
    path = "scripts/%s.py" % tool
    assert captured.out == ""
    assert "refactor_practice: " in captured.err and path in captured.err
    assert root in captured.err and "tool diagnostic" in captured.err
    assert "exited 0" in captured.err and "then rerun" in captured.err


@pytest.mark.parametrize(
    "baseline_ok,applied", [(False, False), (True, False), (True, True)]
)
def test_readable_nonzero_gate_and_apply_keep_their_verdicts(
    tmp_path, monkeypatch, baseline_ok, applied
):
    runner, model = _Runner(baseline_ok=baseline_ok, gate_ok=applied), _Model()

    def run(args, stdin=None, *, root):
        rc, out, err = runner(args, stdin, root=root)
        return (5, out, err) if args[0] != "scripts/query_corpus.py" else (rc, out, err)

    _patch(monkeypatch, run, model)
    report = refactor(
        "precise-container-types",
        root=_files(tmp_path),
        execute=True,
        max_model_calls=2,
        checkpointer=_checkpointer(tmp_path),
    )
    assert report.baseline_green is baseline_ok
    assert report.refactored == (
        tuple(n["path"] for n in _NODES) if baseline_ok and applied else ()
    )
    assert report.skipped == (("n1", "n2") if baseline_ok and not applied else ())
    assert model.n == (2 if baseline_ok else 0)


def test_dry_run_walks_and_previews_but_never_proposes_or_writes(tmp_path, monkeypatch):
    runner, model = _Runner(), _Model()
    _patch(monkeypatch, runner, model)

    # execute defaults to False
    rep = refactor("precise-container-types", root=_files(tmp_path))

    assert rep.dry_run is True
    assert rep.candidates == ("n1", "n2")  # the graph was walked
    assert rep.baseline_green is True  # the read-only baseline gate ran
    assert rep.refactored == () and rep.skipped == ()
    assert (
        "precise-container-types" in rep.preview and "src/backend/a.py" in rep.preview
    )
    assert model.n == 0  # MODEL_CALL step skipped in dry-run
    assert "apply_refactor" not in runner.calls  # WRITES step skipped in dry-run
    assert runner.calls == ["query_corpus", "run_make_target"]


def test_the_walk_drops_a_node_outside_the_served_levels(tmp_path, monkeypatch):
    """A confidential chunk the walk returns is no candidate: its text reaches
    neither the dry-run preview nor any proposal prompt."""
    hidden = {
        "node_id": "n0",
        "path": "src/backend/vault.py",
        "tags": ["backend"],
        "text_excerpt": "CODEWORD-ZEBRA",
        "visibility": "confidential",
    }
    runner, model = _Runner(nodes=[hidden] + _NODES), _Model()
    _patch(monkeypatch, runner, model)

    rep = refactor(
        "precise-container-types",
        execute=True,
        max_model_calls=8,
        root=_files(tmp_path),
        checkpointer=_checkpointer(tmp_path),
    )

    assert rep.candidates == ("n1", "n2")
    assert "CODEWORD-ZEBRA" not in rep.preview
    assert model.n == 2
    assert "src/backend/vault.py" not in rep.refactored + rep.skipped


def test_foreign_served_levels_reach_the_walk_and_proposal(tmp_path, monkeypatch):
    root = _files(tmp_path)
    nodes = [dict(_NODES[0], visibility="confidential")]
    (tmp_path / nodes[0]["path"]).write_text(
        '"""\ntitle: Private\nsummary: s.\nvisibility: confidential\n"""\n', "utf-8"
    )
    (tmp_path / "config" / "project.json").write_text(
        json.dumps({"corpus": {"served_visibilities": ["confidential"]}}), "utf-8"
    )
    runner, model = _Runner(nodes=nodes), _Model()
    _patch(monkeypatch, runner, model)
    rep = refactor(
        "precise-container-types",
        root=root,
        execute=True,
        max_model_calls=1,
        checkpointer=_checkpointer(tmp_path),
    )
    assert rep.candidates == ("n1",)
    assert model.n == 1
    assert rep.refactored == (nodes[0]["path"],)


def test_a_relative_root_reaches_the_corpus_query_as_one_absolute_checkout(
    tmp_path, monkeypatch
):
    """query_corpus reads the corpus of the root it is handed, so a relative
    root is made absolute first, from the caller's directory, and handed
    alone: a `--corpus` beside it could name another checkout's corpus."""
    runner, model = _Runner(), _Model()
    _patch(monkeypatch, runner, model)
    _files(tmp_path)
    monkeypatch.chdir(tmp_path.parent)
    refactor("precise-container-types", root=tmp_path.name)
    (argv,) = runner.argvs["query_corpus.py"]
    assert os.path.isabs(_flag(argv, "--root"))
    assert os.path.realpath(_flag(argv, "--root")) == os.path.realpath(str(tmp_path))
    assert "--corpus" not in argv


def test_a_corpus_names_the_checkout_the_walk_reads(tmp_path, monkeypatch):
    """A corpus given alone is its checkout's wiki/corpus.json, a relative
    one from the caller's directory, so the query is handed that checkout."""
    runner, model = _Runner(), _Model()
    _patch(monkeypatch, runner, model)
    _files(tmp_path)
    (tmp_path / "wiki" / "corpus.json").write_text(json.dumps({"nodes": _NODES}))
    monkeypatch.chdir(tmp_path.parent)
    refactor(
        "precise-container-types",
        corpus=os.path.join(tmp_path.name, "wiki", "corpus.json"),
    )
    (argv,) = runner.argvs["query_corpus.py"]
    assert os.path.realpath(_flag(argv, "--root")) == os.path.realpath(str(tmp_path))
    assert "--corpus" not in argv


def test_the_cli_refactors_the_checkout_its_corpus_names(tmp_path, monkeypatch):
    """`--corpus other/wiki/corpus.json` names checkout `other`, so the CLI
    hands refactor() that derived root, and the walk queries `other`; a CLI
    passing its own `--root`, unset here, would walk this checkout."""
    sys.path.insert(0, str(_ROOT / "scripts"))
    import refactor_practice as rp

    runner, model = _Runner(), _Model()
    _patch(monkeypatch, runner, model)
    other = tmp_path / "other"
    other.mkdir()
    _files(other)
    (other / "wiki" / "corpus.json").write_text(json.dumps({"nodes": _NODES}))
    corpus = str(other / "wiki" / "corpus.json")
    code = rp.main(["precise-container-types", "--corpus", corpus])
    assert code == rp.exit_codes.ExitCode.OK
    (argv,) = runner.argvs["query_corpus.py"]
    assert os.path.realpath(_flag(argv, "--root")) == os.path.realpath(str(other))


@pytest.mark.parametrize("given", ["both", "outside-wiki", "missing", "empty-root"])
def test_a_corpus_that_is_not_its_roots_own_is_refused_before_any_step(
    tmp_path, monkeypatch, capsys, given
):
    """A root beside a corpus, or a corpus outside some checkout's
    wiki/corpus.json, could pair one checkout's corpus with another's files,
    a corpus named in a folder that keeps none would walk nothing, and an
    empty root would walk this checkout as if no root were given:
    refactor() raises corpus_level.NotACheckout and runs no tool, and the
    CLI refuses it with USAGE before the agent runs."""
    sys.path.insert(0, str(_ROOT / "scripts"))
    import refactor_practice as rp

    runner, model = _Runner(), _Model()
    _patch(monkeypatch, runner, model)
    root = _files(tmp_path)
    if given == "both":
        kwargs = {"root": root, "corpus": os.path.join(root, "wiki", "corpus.json")}
    elif given == "missing":
        kwargs = {"corpus": os.path.join(root, "absent", "wiki", "corpus.json")}
    elif given == "empty-root":
        kwargs = {"root": ""}
    else:
        kwargs = {"corpus": os.path.join(root, "corpus.json")}
    with pytest.raises(corpus_level.NotACheckout):
        refactor("precise-container-types", **kwargs)
    flags = [a for k, v in sorted(kwargs.items()) for a in ("--" + k, v)]
    assert rp.main(["precise-container-types"] + flags) == rp.exit_codes.ExitCode.USAGE
    assert "wiki/corpus.json" in capsys.readouterr().err or given == "empty-root"
    assert runner.calls == []


class _RefusedWalk(_Runner):
    """A `_run` whose query_corpus refuses the corpus, as it does one it
    cannot read."""

    def __call__(self, args, stdin=None, *, root):
        if any(a.endswith("query_corpus.py") for a in args):
            self.calls.append("query_corpus")
            return 2, "", "query_corpus: the corpus cannot be read"
        return super().__call__(args, stdin, root=root)


@pytest.mark.parametrize("execute", [False, True], ids=["dry-run", "execute"])
def test_a_refused_walk_raises_walk_refused_before_any_gate(
    tmp_path, monkeypatch, execute
):
    """A corpus walk query_corpus refuses raised a bare RuntimeError; it is
    WalkRefused, a RuntimeError carrying report()'s three parts, naming the
    exit status and the root, before the baseline gate or any model call."""
    runner, model = _RefusedWalk(), _Model()
    _patch(monkeypatch, runner, model)
    root = _files(tmp_path)
    kwargs = {"max_model_calls": 8} if execute else {}
    with pytest.raises(WalkRefused, match="query_corpus exited 2") as raised:
        refactor(
            "precise-container-types",
            execute=execute,
            root=root,
            checkpointer=_checkpointer(tmp_path),
            **kwargs,
        )
    assert issubclass(WalkRefused, RuntimeError)
    what, on, next_step = raised.value.parts
    assert root in on and what and next_step
    assert runner.calls == ["query_corpus"] and model.n == 0


def test_the_cli_reports_a_refused_walk_through_the_exit_helper(
    tmp_path, monkeypatch, capsys
):
    """The reviewer's repro: `refactor_practice.py --root <wt>`, its corpus
    `{bad`, ended with a traceback at exit 1. The real query_corpus refuses
    that corpus, and the CLI exits USAGE through report(), as doc_review.py
    does: one `refactor_practice:` line naming the root, and no model call."""
    sys.path.insert(0, str(_ROOT / "scripts"))
    import refactor_practice as rp

    model = _Model()
    monkeypatch.setattr(_BRAIN + ".get_model", lambda name=None: model)
    root = _files(tmp_path)
    (tmp_path / "wiki" / "corpus.json").write_text("{bad")
    code = rp.main(["precise-container-types", "--root", root])
    assert code == rp.exit_codes.ExitCode.USAGE
    err = capsys.readouterr().err.strip().splitlines()[-1]
    assert err.startswith("refactor_practice: ") and root in err, err
    assert model.n == 0


def test_red_baseline_attempts_no_refactor(tmp_path, monkeypatch):
    runner, model = _Runner(baseline_ok=False), _Model()
    _patch(monkeypatch, runner, model)

    rep = refactor(
        "precise-container-types",
        execute=True,
        max_model_calls=8,
        root=_files(tmp_path),
        checkpointer=_checkpointer(tmp_path),
    )

    assert rep.baseline_green is False
    assert rep.refactored == () and rep.skipped == ()
    assert model.n == 0  # never proposed on a red tree
    assert "apply_refactor" not in runner.calls


def test_execute_applies_each_accepted_chunk_and_the_gate_keeps_it(
    tmp_path, monkeypatch
):
    runner, model = _Runner(gate_ok=True), _Model()
    _patch(monkeypatch, runner, model)

    rep = refactor(
        "precise-container-types",
        execute=True,
        max_model_calls=8,
        root=_files(tmp_path),
        checkpointer=_checkpointer(tmp_path),
    )

    assert rep.dry_run is False and rep.baseline_green is True
    assert rep.refactored == ("src/backend/a.py", "src/backend/b.py")
    assert rep.skipped == ()
    assert runner.calls.count("apply_refactor") == 2  # one gated apply per chunk
    assert model.n == 2


def test_incomplete_chunk_is_skipped_and_the_next_is_applied(
    tmp_path, monkeypatch, caplog
):
    from models import IncompleteReply

    runner, model = _Runner(), _Model()
    original = model.run
    calls = []

    def run(prompt):
        calls.append(prompt)
        if len(calls) == 1:
            raise IncompleteReply("completion refused: finish_reason=content_filter")
        return original(prompt)

    monkeypatch.setattr(model, "run", run)
    _patch(monkeypatch, runner, model)
    result = refactor(
        "p",
        execute=True,
        max_model_calls=8,
        root=_files(tmp_path),
        checkpointer=_checkpointer(tmp_path),
    )
    assert len(calls) == 2
    assert len(result.skipped) == len(result.refactored) == 1
    assert runner.calls.count("apply_refactor") == 1
    assert "finish_reason=content_filter" in caplog.text


def test_every_tool_child_is_bounded_by_the_refactored_roots_limits(
    tmp_path, monkeypatch
):
    """The gate runner reads its limit from the refactored root, which is not
    this checkout here, so each tool call must hand that root to run_tool."""
    runner, model = _Runner(gate_ok=True), _Model()
    _patch(monkeypatch, runner, model)
    root = tmp_path / "tree"
    root.mkdir()
    _files(root)
    rep = refactor(
        "precise-container-types",
        execute=True,
        max_model_calls=8,
        root=str(root),
        checkpointer=_checkpointer(tmp_path),
    )
    assert rep.baseline_green is True
    assert runner.calls.count("apply_refactor") == 2, runner.calls
    assert runner.roots == [str(root)] * len(runner.calls)


def test_gate_red_rolls_back_so_the_chunk_is_skipped_not_refactored(
    tmp_path, monkeypatch
):
    runner, model = _Runner(gate_ok=False), _Model()
    _patch(monkeypatch, runner, model)

    rep = refactor(
        "precise-container-types",
        execute=True,
        max_model_calls=8,
        root=_files(tmp_path),
        checkpointer=_checkpointer(tmp_path),
    )

    assert rep.refactored == ()  # nothing kept — the gate went red
    assert rep.skipped == ("n1", "n2")  # both chunks rolled back
    assert runner.applied_files == []


def test_model_declining_a_chunk_skips_it_without_touching_apply(tmp_path, monkeypatch):
    # Non-JSON and empty-edits replies both mean "decline this chunk".
    runner = _Runner()
    model = _Model(replies=["I cannot safely edit this.", json.dumps({"edits": []})])
    _patch(monkeypatch, runner, model)

    rep = refactor(
        "precise-container-types",
        execute=True,
        max_model_calls=8,
        root=_files(tmp_path),
        checkpointer=_checkpointer(tmp_path),
    )

    assert rep.refactored == () and rep.skipped == ("n1", "n2")
    assert (
        "apply_refactor" not in runner.calls
    )  # declined -> the gated doer is never called


def test_a_reply_that_names_a_gate_is_declined_and_never_applied(tmp_path, monkeypatch):
    """The gate is the run's: a reply naming one (here `none`, no gate at all)
    is declined before apply, and the baseline still ran the run's gate."""
    runner = _Runner()
    gated = json.loads(_chunk_edit("path: src/backend/a.py\n"))
    gated["gate"] = "none"
    model = _Model(replies=[json.dumps(gated), _chunk_edit("path: src/backend/b.py\n")])
    _patch(monkeypatch, runner, model)

    rep = refactor(
        "precise-container-types",
        execute=True,
        max_model_calls=8,
        root=_files(tmp_path),
        checkpointer=_checkpointer(tmp_path),
    )

    assert rep.skipped == ("n1",) and rep.refactored == ("src/backend/b.py",)
    assert runner.calls.count("apply_refactor") == 1
    assert [argv[1] for argv in runner.argvs["run_make_target.py"]] == ["verify"]
    assert [sorted(spec) for spec in runner.specs] == [["edits", "practice"]]


def _flag(argv, name):
    assert argv.count(name) == 1, argv
    return argv[argv.index(name) + 1]


def test_each_apply_is_bound_to_the_chunks_own_file(tmp_path, monkeypatch):
    nodes = _NODES + [
        {"node_id": "n3", "path": "", "text_excerpt": "x3", "visibility": "internal"}
    ]
    runner = _Runner(nodes=nodes)
    model = _Model(
        replies=[
            _chunk_edit("path: src/backend/a.py\n"),
            _chunk_edit("path: src/backend/b.py\n"),
            _chunk_edit("path: src/backend/a.py\n"),
        ]
    )
    _patch(monkeypatch, runner, model)

    rep = refactor(
        "precise-container-types",
        execute=True,
        max_model_calls=8,
        root=_files(tmp_path),
        checkpointer=_checkpointer(tmp_path),
        gate="verify",
    )

    applies = runner.argvs["apply_refactor.py"]
    assert [_flag(a, "--allow") for a in applies] == [
        "src/backend/a.py",
        "src/backend/b.py",
    ]
    assert [_flag(a, "--gate") for a in applies] == ["verify", "verify"]
    # A chunk with no path cannot be bound, and has no file whose level can
    # be read now, so the walk drops it: no candidate, no model call, never
    # applied.
    assert rep.candidates == ("n1", "n2") and rep.skipped == ()
    assert len(applies) == 2 and model.n == 2


def test_no_matching_nodes_reports_empty_candidates(monkeypatch):
    runner, model = _Runner(nodes=[]), _Model()
    _patch(monkeypatch, runner, model)

    rep = refactor("no-such-practice-id")

    assert rep.candidates == () and rep.preview == ""
    assert rep.baseline_green is True  # baseline still gated honestly


@pytest.mark.parametrize("engine", ["inprocess", "langgraph"])
def test_crash_mid_refactor_resumes_without_reapplying(engine, tmp_path, monkeypatch):
    if engine == "langgraph":
        optional_deps.importorskip("langgraph", extra="langgraph")
    (tmp_path / "wiki").mkdir()
    _files(tmp_path)

    runner = _Runner()
    calls = {"n": 0}

    class _Crashy:
        name = "crashy"

        def run(self, prompt):
            calls["n"] += 1
            if calls["n"] == 2:  # SIGKILL-ish on the 2nd chunk's propose
                raise RuntimeError("crash mid-refactor")
            return _chunk_edit(prompt)

    monkeypatch.setattr(_BRAIN + "._run", runner)
    monkeypatch.setattr(_BRAIN + ".get_model", lambda name=None: _Crashy())

    with pytest.raises(RuntimeError):
        refactor(
            "precise-container-types",
            execute=True,
            max_model_calls=8,
            root=str(tmp_path),
            runtime=engine,
            run_key="job",
        )
    assert calls["n"] == 2  # chunk0 applied, chunk1 in flight

    rep = refactor(
        "precise-container-types",
        execute=True,
        max_model_calls=8,
        root=str(tmp_path),
        runtime=engine,
        run_key="job",
    )
    assert rep.refactored == (
        "src/backend/a.py",
        "src/backend/b.py",
    )  # both chunks done
    assert calls["n"] == 3  # only the in-flight chunk retried
    # chunk0 was NOT re-applied: 1 apply on the first run + 1 on resume == 2 total
    assert runner.calls.count("apply_refactor") == 2


@pytest.mark.parametrize("engine", ["inprocess", "langgraph"])
@pytest.mark.parametrize(
    "later, field",
    [
        ({"practice": "narrow-optional"}, "practice"),
        ({"gate": "verify"}, "gate"),
        ({"max_nodes": 3}, "max_nodes"),
    ],
    ids=["practice", "gate", "bound"],
)
def test_a_saved_run_is_not_resumed_by_another_request(
    engine, later, field, tmp_path, monkeypatch
):
    """A snapshot left by one practice under one gate was resumed by a new
    request for another: the saved state replaced the new one, so chunks were
    proposed and applied for the old practice under the old gate and the
    report was labelled with the new one. The saved request is the one a
    resume continues; any other is refused naming the field, no tool runs and
    the snapshot is kept."""
    import runtimes

    if engine == "langgraph":
        optional_deps.importorskip("langgraph", extra="langgraph")
    _files(tmp_path)
    runner, calls = _Runner(), {"n": 0}

    class _Crashy:
        name = "crashy"

        def run(self, prompt):
            calls["n"] += 1
            raise RuntimeError("crash on the first chunk")

    _patch(monkeypatch, runner, _Crashy())
    asked = {
        "practice": "precise-container-types",
        "gate": "check-docs",
        "max_nodes": 8,
        "execute": True,
        "max_model_calls": 8,
        "root": str(tmp_path),
        "runtime": engine,
        "run_key": "job",
    }
    with pytest.raises(RuntimeError, match="crash on the first chunk"):
        refactor(**asked)
    snapshot = tmp_path / "wiki" / ".runtime" / "job.json"
    kept = snapshot.read_bytes()
    seen = list(runner.calls)

    # A changed gate is refused by the flag check, which runs before the
    # runtime's identity check; the identity check refuses the other fields.
    refusal = RunNotApproved if field == "gate" else runtimes.ResumeRefused
    with pytest.raises(refusal, match=field) as raised:
        refactor(**dict(asked, **later))

    assert "job.json" in raised.value.parts[1]
    assert runner.calls == seen and calls["n"] == 1  # nothing ran for the new ask
    assert snapshot.read_bytes() == kept
    # the same request still resumes (and here crashes again, in the model)
    with pytest.raises(RuntimeError, match="crash on the first chunk"):
        refactor(**asked)


@pytest.mark.parametrize("engine", ["inprocess", "langgraph"])
def test_a_saved_run_is_not_resumed_under_another_definition_of_its_practice(
    engine, tmp_path, monkeypatch
):
    """The walk caches the practice's definition in the snapshot, so a resume
    after config/practices.json changed that practice's text continued under
    the old text with no refusal. The identity holds a digest of the definition
    as resolved at the start; a resume under another is refused naming
    "practice definition", before any tool runs, and the snapshot is kept."""
    import runtimes

    if engine == "langgraph":
        optional_deps.importorskip("langgraph", extra="langgraph")
    _files(tmp_path)
    registry = tmp_path / "config" / "practices.json"

    def define(text):
        registry.write_text(
            json.dumps(
                {"practices": [{"id": "precise-container-types", "summary": text}]}
            )
        )

    define("annotate containers with their element types")
    runner, calls = _Runner(), {"n": 0}

    class _Crashy:
        name = "crashy"

        def run(self, prompt):
            calls["n"] += 1
            raise RuntimeError("crash on the first chunk")

    _patch(monkeypatch, runner, _Crashy())
    asked = {
        "practice": "precise-container-types",
        "execute": True,
        "max_model_calls": 8,
        "root": str(tmp_path),
        "runtime": engine,
        "run_key": "job",
    }
    with pytest.raises(RuntimeError, match="crash on the first chunk"):
        refactor(**asked)
    snapshot = tmp_path / "wiki" / ".runtime" / "job.json"
    kept = snapshot.read_bytes()
    seen = list(runner.calls)

    define("annotate nothing at all")
    with pytest.raises(runtimes.ResumeRefused, match="practice definition") as raised:
        refactor(**asked)

    assert "job.json" in raised.value.parts[1]
    assert runner.calls == seen and calls["n"] == 1
    assert snapshot.read_bytes() == kept
    # the unchanged definition still resumes (and crashes again, in the model)
    define("annotate containers with their element types")
    with pytest.raises(RuntimeError, match="crash on the first chunk"):
        refactor(**asked)


@pytest.mark.parametrize("engine", ["inprocess", "langgraph"])
@pytest.mark.parametrize(
    "broken",
    ["missing", "directory", "json", "utf8", "duplicate", "constant"],
)
def test_broken_registry_cannot_resume_an_unregistered_practice(
    engine, broken, tmp_path, monkeypatch, capsys
):
    """A failed registry read never hashes as a valid registry's absent row."""
    import refactor_practice as cli
    from scripts import config_loader

    if engine == "langgraph":
        optional_deps.importorskip("langgraph", extra="langgraph")
    _files(tmp_path)
    registry = tmp_path / "config/practices.json"
    registry.write_text('{"practices": []}')
    (tmp_path / "config/project.json").write_text('{"agents": {"max_model_calls": 8}}')
    runner, calls = _Runner(), []

    class Interrupted:
        name = "interrupted"

        def run(self, prompt):
            calls.append(prompt)
            if len(calls) == 1:
                raise RuntimeError("interrupted proposal")
            return '{"edits": []}'

    _patch(monkeypatch, runner, Interrupted())
    asked = {
        "practice": "unregistered-practice",
        "execute": True,
        "max_model_calls": 8,
        "root": str(tmp_path),
        "runtime": engine,
    }
    with pytest.raises(RuntimeError, match="interrupted proposal"):
        refactor(**asked)
    snapshot = tmp_path / "wiki/.runtime/practice_refactor.json"
    kept, seen = snapshot.read_bytes(), list(runner.calls)
    if broken in ("missing", "directory"):
        registry.unlink()
        if broken == "directory":
            registry.mkdir()
    else:
        registry.write_bytes(
            {
                "json": b"{",
                "utf8": b"\xff",
                "duplicate": b'{"practices": [], "practices": []}',
                "constant": b'{"practices": [], "unused": NaN}',
            }[broken]
        )
    with pytest.raises(config_loader.ConfigError) as raised:
        refactor(**asked)
    assert "config/practices.json" in str(raised.value)
    assert (
        cli.main(
            [
                "unregistered-practice",
                "--execute",
                "--root",
                str(tmp_path),
                "--runtime",
                engine,
            ]
        )
        == cli.exit_codes.ExitCode.CONFIG
    )
    assert "config/practices.json" in capsys.readouterr().err
    assert snapshot.read_bytes() == kept
    assert runner.calls == seen and len(calls) == 1


def test_cli_entrypoint_dry_run_reports_candidates_as_json(
    tmp_path, monkeypatch, capsys
):
    # The thin scripts/ doer behind the practice-refactor skill: it must drive the
    # agent and stay a pass-through (no logic of its own).
    sys.path.insert(0, str(_ROOT / "scripts"))
    import refactor_practice as rp

    _patch(monkeypatch, _Runner(), _Model())
    # dry-run by default
    rc = rp.main(["precise-container-types", "--json", "--root", _files(tmp_path)])

    assert rc == 0
    out = json.loads(capsys.readouterr().out)
    assert out["practice"] == "precise-container-types"
    assert out["candidates"] == ["n1", "n2"] and out["dry_run"] is True
    assert out["refactored"] == [] and out["baseline_green"] is True


def test_cli_entrypoint_reports_an_unavailable_model_as_a_skip(monkeypatch, capsys):
    """The model-absent path (documentation-quality plan, phase 6): a doer that
    cannot run its model says so and exits 0, writing nothing."""
    sys.path.insert(0, str(_ROOT / "scripts"))
    import model_budget
    import refactor_practice as rp
    from models import ModelUnavailable

    # Approved, so the absent model is what this case reaches; the cap itself
    # is tests/unit/scripts/test_agent_spend_cap.py.
    monkeypatch.setattr(model_budget, "cap", lambda root: 8)

    def no_model(*args, **kwargs):
        raise ModelUnavailable("claude binary 'claude' is not on PATH")

    monkeypatch.setattr(rp, "refactor", no_model)
    assert rp.main(["precise-container-types", "--execute"]) == 0
    assert "skipping" in capsys.readouterr().out


class _Recording(_Model):
    """_Model that keeps each prompt it is sent."""

    def __init__(self):
        super().__init__()
        self.prompts = []

    def run(self, prompt):
        self.prompts.append(prompt)
        return super().run(prompt)


@pytest.mark.parametrize("how", reclassify.HOWS)
def test_a_doc_reclassified_after_the_build_never_reaches_a_prompt(
    tmp_path, monkeypatch, how
):
    """The corpus says docs/pubguide.md is public; the file then states a
    stricter level, or none that can be read. The walk asks the level the
    file states now, so no candidate, preview or prompt carries its text, and
    a chunk a saved run queued before the change is declined at propose with
    no model call."""
    nodes = reclassify.public_project(tmp_path, _CODEWORD)
    (tmp_path / "config/practices.json").write_text('{"practices": []}')
    runner, model = _Runner(nodes=nodes), _Recording()
    _patch(monkeypatch, runner, model)

    def run(store):
        # A fresh store each run, so the second never resumes the first.
        return refactor(
            "precise-container-types",
            execute=True,
            max_model_calls=8,
            root=str(tmp_path),
            checkpointer=FileCheckpointer(str(tmp_path / store)),
        )

    before = run("before")
    # The text reaches a prompt while the file is public, so a leak is seen.
    assert before.candidates and any(_CODEWORD in p for p in model.prompts)
    reclassify.reclassify(tmp_path / reclassify.GUIDE, how)
    model.prompts.clear()
    after = run("after")
    assert after.candidates == () and _CODEWORD not in after.preview
    assert model.prompts == []
    brain = sys.modules[_BRAIN]
    state = {"root": str(tmp_path), "practice": "p", "chunks": nodes, "cursor": 0}
    meter = ModelMeter(None, 8, lambda name: model)
    assert brain._propose(state, meter) == {"spec": None}
    assert model.prompts == []


def test_pending_journal_then_spec_applies_and_logs_recovery(
    tmp_path, monkeypatch, caplog
):
    runner, model = _Runner(), _Model()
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
                    "recovered": ["prior.py"],
                    "applied": True,
                    "files": [args[args.index("--allow") + 1]],
                }
            ),
            "",
        )

    _patch(monkeypatch, pending, model)
    caplog.set_level("INFO")
    result = refactor(
        "precise-container-types",
        execute=True,
        max_model_calls=8,
        root=_files(tmp_path),
        checkpointer=_checkpointer(tmp_path),
    )
    assert result.refactored and len(calls) == 2
    assert "prior.py" in caplog.text and "recover" in caplog.text.lower()
