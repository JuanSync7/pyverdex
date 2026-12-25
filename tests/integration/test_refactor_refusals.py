"""
title: Integration — real refactor refusal reports consumed by both brains
kind: tests
layer: n/a
summary: The apply CLI's refusals carry applied false only after the startup journal check, so ordinary refusals skip a chunk with their error. Lock or journal conflicts, a refusal before that check and a recovery error omit the verdict and stop both brains. Every refusal preserves the target bytes.
"""

import base64
import fcntl
import importlib
import io
import json
import sys
from contextlib import ExitStack, redirect_stderr, redirect_stdout
from pathlib import Path

import pytest
from scripts import child_env, config_loader
from scripts.tool_reports import ToolReportUnreadable

import hermetic_git

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))

import apply_refactor as ar  # noqa: E402

pytestmark = pytest.mark.integration
_CASES = ["find", "protected", "lock", "journal", "config"]
# Refused after the startup journal check, so the tool can vouch for the tree.
_CHECKED = ("find", "protected")
_ORIGINAL, _EDITED = b"keep = 1\n", b"keep = 2\n"


def _interrupt(root, names=("m.py",)):
    """Leave the state a run killed during its gate leaves: edits and journal."""
    for name in names:
        (root / name).write_bytes(_EDITED)
    journal = root / ".evidence/refactor-journal.json"
    journal.parent.mkdir(exist_ok=True)
    journal.write_text(
        json.dumps(
            {
                "schema": 1,
                "checkout": ar._identity(str(root)),
                "state": "applied",
                "temp_prefix": ar._TEMP_PREFIX,
                "directories": ["."],
                "targets": [
                    {
                        "path": name,
                        "prior": base64.b64encode(_ORIGINAL).decode(),
                        "prior_sha256": ar._hash(_ORIGINAL),
                        "intended_sha256": ar._hash(_EDITED),
                        "mode": 0o644,
                    }
                    for name in names
                ],
            }
        )
    )
    return journal


def _refused(monkeypatch, root, spec, *extra):
    """The JSON report of one refused CLI run."""
    monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(spec)))
    out = io.StringIO()
    with redirect_stdout(out), redirect_stderr(io.StringIO()):
        assert ar.main(["--root", str(root), "--json", *extra]) != 0
    return json.loads(out.getvalue())


@pytest.fixture
def refusal(tmp_path, monkeypatch, request):
    """Run the actual CLI entry point against a private, tracked git tree."""
    import subprocess

    for key, value in hermetic_git.git_env_vars(tmp_path).items():
        monkeypatch.setenv(key, value)
    manifest = config_loader.read(str(_ROOT))
    (tmp_path / "config").mkdir()
    config = tmp_path / "config/project.json"
    config.write_text(json.dumps(manifest))
    (tmp_path / ".gitignore").write_text(".evidence/\n")
    target = tmp_path / "m.py"
    target.write_bytes(b"keep = 1\n")
    for args in (["init", "-q"], ["add", "--", "m.py"]):
        subprocess.run(
            ["git", *args],
            cwd=tmp_path,
            check=True,
            capture_output=True,
            env=child_env.build_child_env(),
        )
    case = request.param
    spec = {
        "edits": [
            {
                "file": "m.py",
                "find": "absent" if case == "find" else "keep = 1",
                "replace": "keep = 2",
            }
        ]
    }
    expected = {
        "find": "find text not present",
        "protected": "is protected by",
        "lock": "is locked; retry",
        "journal": "preserve the journal",
        "config": "config/project.json",
    }[case]
    with ExitStack() as stack:
        if case == "protected":
            spec["edits"][0]["file"] = "AGENTS.md"
            (tmp_path / "AGENTS.md").write_bytes(target.read_bytes())
        elif case == "config":
            config.write_text("{")
        elif case in ("lock", "journal"):
            evidence = tmp_path / ".evidence"
            evidence.mkdir()
            if case == "journal":
                (evidence / "refactor-journal.json").write_text("{")
            else:
                stream = stack.enter_context(
                    (evidence / "refactor-journal.json.lock").open("a+b")
                )
                fcntl.flock(stream, fcntl.LOCK_EX | fcntl.LOCK_NB)
        out, err = io.StringIO(), io.StringIO()
        monkeypatch.setattr("sys.stdin", io.StringIO(json.dumps(spec)))
        with redirect_stdout(out), redirect_stderr(err):
            status = ar.main(["--root", str(tmp_path), "--json", "--spec", "-"])
        assert status != 0
        assert expected in json.loads(out.getvalue())["error"]
        yield tmp_path, spec, expected, (status, out.getvalue(), err.getvalue())
        assert target.read_bytes() == b"keep = 1\n"
        if case == "protected":
            assert (tmp_path / "AGENTS.md").read_bytes() == b"keep = 1\n"


@pytest.mark.parametrize("refusal", _CASES, indirect=True)
def test_only_a_refusal_after_the_journal_check_has_a_verdict(refusal, request):
    _root, _spec, _expected, (_status, out, _err) = refusal
    checked = request.node.callspec.params["refusal"] in _CHECKED
    assert json.loads(out).get("applied") is (False if checked else None)


@pytest.mark.parametrize("agent", ["practice_refactor", "doc_reviewer"])
@pytest.mark.parametrize("refusal", _CASES, indirect=True)
def test_both_brains_consume_real_refusal(refusal, monkeypatch, caplog, agent):
    root, spec, expected, output = refusal
    brain = importlib.import_module(f"agents.{agent}._brain")
    monkeypatch.setattr(brain, "_run", lambda *args, **kwargs: output)
    state = {
        "root": str(root),
        "gate": "verify",
        "spec": spec,
        "cursor": 0,
        "chunks": [{"id": "chunk", "node_id": "chunk", "path": "m.py"}],
    }
    report = json.loads(output[1])
    if report.get("lock_busy") or report.get("journal_conflict"):
        with pytest.raises(
            RuntimeError, match="journal conflict or lock busy"
        ) as caught:
            brain._apply(state)
        assert expected in str(caught.value)
        assert "unrestored" not in str(caught.value)
    elif "applied" not in report:
        with pytest.raises(RuntimeError, match="tree may be unrestored") as caught:
            brain._apply(state)
        assert expected in str(caught.value)
    else:
        caplog.set_level("WARNING")
        result = brain._apply(state)
        assert result["skipped"] == ("chunk",)
        assert result["cursor"] == 1 and result["spec"] is None
        assert result["refactored" if agent == "practice_refactor" else "applied"] == ()
        assert report["error"] in caplog.text


@pytest.mark.parametrize("agent", ["practice_refactor", "doc_reviewer"])
@pytest.mark.parametrize("recovered", [None, "wrong", [1]])
def test_recovered_field_remains_required(monkeypatch, tmp_path, agent, recovered):
    brain = importlib.import_module(f"agents.{agent}._brain")
    report = {"applied": False, "error": "refused"}
    if recovered is not None:
        report["recovered"] = recovered
    monkeypatch.setattr(
        brain, "_run", lambda *args, **kwargs: (2, json.dumps(report), "")
    )
    with pytest.raises(ToolReportUnreadable, match="recovered"):
        brain._apply(
            {
                "root": str(tmp_path),
                "gate": "verify",
                "spec": {"edits": [1]},
                "cursor": 0,
                "chunks": [{"id": "chunk", "node_id": "chunk", "path": "m.py"}],
            }
        )


@pytest.mark.parametrize("refusal", ["journal"], indirect=True)
@pytest.mark.parametrize("seam", ["replay", "restore", "cleanup"])
def test_incomplete_recovery_withholds_verdict(refusal, monkeypatch, seam):
    root, spec, _expected, _output = refusal
    target = root / "m.py"
    journal = _interrupt(root)
    target.write_bytes(_ORIGINAL)

    def denied(*args, **kwargs):
        raise OSError("recovery denied")

    monkeypatch.setattr(
        ar,
        {"replay": "_clean", "restore": "_publish", "cleanup": "_remove"}[seam],
        denied,
    )
    report = _refused(monkeypatch, root, spec)
    assert "recovery denied" in report["error"]
    assert "applied" not in report
    assert journal.exists() and target.read_bytes() == _ORIGINAL
    for agent in ("practice_refactor", "doc_reviewer"):
        brain = importlib.import_module(f"agents.{agent}._brain")
        monkeypatch.setattr(
            brain, "_run", lambda *args, **kwargs: (2, json.dumps(report), "")
        )
        with pytest.raises(RuntimeError, match="tree may be unrestored"):
            brain._apply(
                {
                    "root": str(root),
                    "gate": "verify",
                    "spec": spec,
                    "cursor": 0,
                    "chunks": [{"id": "chunk", "node_id": "chunk", "path": "m.py"}],
                }
            )


@pytest.mark.parametrize("refusal", ["find"], indirect=True)
@pytest.mark.parametrize(
    ("fault", "extra"),
    [
        ("conflict", ()),
        ("conflict", ("--dry-run",)),
        ("config", ()),
        ("gate", ("--gate", "")),
    ],
)
def test_no_verdict_while_an_interrupted_edit_remains(
    refusal, monkeypatch, fault, extra
):
    root, spec, _expected, _output = refusal
    (root / "n.py").write_bytes(_ORIGINAL)
    journal = _interrupt(root, ("m.py", "n.py"))
    config = root / "config/project.json"
    manifest = config.read_bytes()
    if fault == "conflict":
        (root / "n.py").write_bytes(b"someone else's edit\n")
    elif fault == "config":
        config.write_text("{")
    report = _refused(monkeypatch, root, spec, *extra)
    assert "applied" not in report
    assert (root / "m.py").read_bytes() == _EDITED and journal.exists()
    config.write_bytes(manifest)
    (root / "m.py").write_bytes(_ORIGINAL)


@pytest.mark.parametrize("refusal", ["find"], indirect=True)
@pytest.mark.parametrize("extra", [(), ("--recover",), ("--discard-journal", "--yes")])
def test_a_journal_removed_but_not_synced_has_no_verdict(refusal, monkeypatch, extra):
    """The unlink landed and its directory fsync failed: no journal is on disk,
    and the tool still cannot promise that its removal or the restore is durable."""
    root, spec, _expected, _output = refusal
    journal = _interrupt(root)
    remove = ar._remove

    def unsynced(path):
        remove(path)
        raise OSError("fsync failed")

    monkeypatch.setattr(ar, "_remove", unsynced)
    report = _refused(monkeypatch, root, spec, *extra)
    assert "fsync failed" in report["error"] and "applied" not in report
    assert not journal.exists()
    (root / "m.py").write_bytes(_ORIGINAL)
