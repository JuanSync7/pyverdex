"""
title: Child environment tests
summary: Checks that every process the engine starts gets the allowlisted environment, that a declared pass-through name reaches it, and that the report names what was passed through.
"""

from __future__ import annotations

import subprocess
from pathlib import Path

import pytest

from pyverdex import procenv
from pyverdex.backends import ClaudeCodeBackend
from pyverdex.config import Config, ModelConfig
from pyverdex.report.builder import build_unified_report
from pyverdex.skills.fix import build_fix_graph
from pyverdex.tools import adapters

SECRET = "PYVERDEX_TEST_NOT_ALLOWED"


@pytest.fixture(autouse=True)
def _parent_holds_a_secret(monkeypatch):
    monkeypatch.setenv(SECRET, "do-not-leak")
    procenv.declare_passthrough(())
    yield
    procenv.declare_passthrough(())


class _Recorder:
    """Stands in for subprocess.run and keeps the env each call was given."""

    def __init__(self, stdout: str = "{}") -> None:
        self.envs: list[dict[str, str] | None] = []
        self._stdout = stdout

    def __call__(self, cmd, **kwargs):
        self.envs.append(kwargs.get("env"))
        return subprocess.CompletedProcess(cmd, 0, stdout=self._stdout, stderr="")


def _assert_allowlisted(env: dict[str, str] | None) -> None:
    assert env is not None, "the child inherited the whole parent environment"
    assert SECRET not in env
    assert "PATH" in env


def test_vendored_tool_runs_get_the_allowlisted_environment(monkeypatch, tmp_path):
    rec = _Recorder()
    monkeypatch.setattr(adapters.subprocess, "run", rec)
    adapters.run_lint(tmp_path)
    assert rec.envs, "no process was started"
    for env in rec.envs:
        _assert_allowlisted(env)


def test_import_smoke_gets_the_allowlisted_environment(monkeypatch, tmp_path):
    rec = _Recorder(stdout='{"total": 0, "imported": 0, "failures": []}')
    monkeypatch.setattr(adapters.subprocess, "run", rec)
    adapters.run_import_smoke(tmp_path, tmp_path)
    assert len(rec.envs) == 1
    _assert_allowlisted(rec.envs[0])


def test_fix_stage_ruff_gets_the_allowlisted_environment(monkeypatch, tmp_path):
    rec = _Recorder()
    monkeypatch.setattr(subprocess, "run", rec)
    cfg = Config()
    cfg.project_root = str(tmp_path)
    graph = build_fix_graph(cfg)
    ruff_fix = graph.get_graph().nodes["ruff_fix"].data
    ruff_fix.invoke({"source_root": str(tmp_path), "project_root": str(tmp_path)})
    assert rec.envs
    for env in rec.envs:
        _assert_allowlisted(env)


def test_claude_cli_gets_its_credentials_and_nothing_else(monkeypatch):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "test-key-for-the-child")
    rec = _Recorder(stdout='{"result": "ok", "session_id": "s"}')
    monkeypatch.setattr(subprocess, "run", rec)
    ClaudeCodeBackend(ModelConfig())._invoke_once("hello")
    assert len(rec.envs) == 1
    _assert_allowlisted(rec.envs[0])
    assert rec.envs[0]["ANTHROPIC_API_KEY"] == "test-key-for-the-child"


def _probe(root: Path) -> Path:
    test = root / "test_probe.py"
    test.write_text(
        "import os\n\n\ndef test_probe():\n"
        f"    assert os.environ.get({SECRET!r}) == 'do-not-leak'\n",
        encoding="utf-8",
    )
    return test


def test_a_real_test_run_does_not_see_an_undeclared_variable(tmp_path):
    ok, _out = adapters.get_runner("pytest").green_run(tmp_path, _probe(tmp_path))
    assert ok is False


def test_a_declared_passthrough_name_reaches_the_test_run(tmp_path):
    procenv.declare_passthrough([SECRET])
    ok, out = adapters.get_runner("pytest").green_run(tmp_path, _probe(tmp_path))
    assert ok is True, out


def test_passthrough_is_empty_by_default_and_skips_unset_names(monkeypatch):
    assert Config().child_env_passthrough == []
    assert procenv.passthrough() == {}
    monkeypatch.delenv("PYVERDEX_TEST_UNSET", raising=False)
    procenv.declare_passthrough([SECRET, "PYVERDEX_TEST_UNSET"])
    assert procenv.passthrough() == {SECRET: "do-not-leak"}


def test_a_name_that_is_not_a_variable_name_is_refused():
    with pytest.raises(ValueError, match="child_env_passthrough"):
        Config(child_env_passthrough=["NOT A NAME"])


def test_the_report_names_what_was_passed_through(tmp_path):
    cfg = Config(child_env_passthrough=[SECRET])
    cfg.project_root = str(tmp_path)
    state = {
        "project_root": str(tmp_path),
        "source_root": str(tmp_path),
        "test_root": str(tmp_path),
    }
    report = build_unified_report(state, cfg)
    assert report.env_passthrough == [SECRET]
    assert build_unified_report(state, Config()).env_passthrough == []
