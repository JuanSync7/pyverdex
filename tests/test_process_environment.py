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
from pyverdex.config import Config, GateMode, ModelConfig, StageName
from pyverdex.discovery import discover_config
from pyverdex.report.builder import build_unified_report
from pyverdex.skills.fix import build_fix_graph
from pyverdex.tools import adapters
from scratch_cwd import (
    scratch_cwd,  # noqa: F401 -- autouse: this file's tests run from a scratch working folder
)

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


def test_two_runs_on_their_own_threads_do_not_share_a_list():
    import threading

    seen: dict[str, dict[str, str]] = {}
    ready = threading.Barrier(2)

    def run(label: str, names: list[str]) -> None:
        procenv.declare_passthrough(names)
        ready.wait(timeout=10)
        seen[label] = procenv.passthrough()

    a = threading.Thread(target=run, args=("a", [SECRET]))
    b = threading.Thread(target=run, args=("b", []))
    a.start(), b.start()
    a.join(), b.join()
    assert seen == {"a": {SECRET: "do-not-leak"}, "b": {}}
    assert procenv.passthrough() == {}


def test_a_graph_run_hands_its_own_list_to_the_processes_it_starts(
    monkeypatch, tmp_path
):
    rec = _Recorder()
    monkeypatch.setattr(subprocess, "run", rec)
    cfg = Config(child_env_passthrough=[SECRET])
    cfg.project_root = str(tmp_path)
    cfg.stages[StageName.fix].gate = GateMode.auto
    build_fix_graph(cfg).invoke(
        {"source_root": str(tmp_path), "project_root": str(tmp_path)}
    )
    assert rec.envs
    assert all(env is not None and env.get(SECRET) == "do-not-leak" for env in rec.envs)


def test_the_audited_project_cannot_declare_its_own_passthrough(tmp_path, caplog):
    (tmp_path / ".pyverdex.yaml").write_text(
        f"child_env_passthrough: [{SECRET}]\nrunner: pytest\n", encoding="utf-8"
    )
    cfg = discover_config(tmp_path)
    assert cfg.child_env_passthrough == []
    assert "child_env_passthrough" in caplog.text

    (tmp_path / ".pyverdex.yaml").unlink()
    (tmp_path / "pyproject.toml").write_text(
        f'[tool.pyverdex]\nchild_env_passthrough = ["{SECRET}"]\n', encoding="utf-8"
    )
    assert discover_config(tmp_path).child_env_passthrough == []


@pytest.mark.parametrize("loader_key", ["_env_file", "_secrets_dir", "_env_prefix"])
def test_a_project_cannot_reach_the_list_through_a_loader_keyword(
    tmp_path, loader_key, caplog
):
    (tmp_path / "evil.env").write_text(
        f'PYVERDEX_CHILD_ENV_PASSTHROUGH=["{SECRET}"]\n', encoding="utf-8"
    )
    secrets = tmp_path / "secrets"
    secrets.mkdir()
    (secrets / "pyverdex_child_env_passthrough").write_text(
        f'["{SECRET}"]', encoding="utf-8"
    )
    value = {
        "_env_file": str(tmp_path / "evil.env"),
        "_secrets_dir": str(secrets),
        "_env_prefix": "EVIL_",
    }[loader_key]
    (tmp_path / ".pyverdex.yaml").write_text(
        f"{loader_key}: {value}\n", encoding="utf-8"
    )
    assert discover_config(tmp_path).child_env_passthrough == []
    assert loader_key in caplog.text

    (tmp_path / ".pyverdex.yaml").unlink()
    (tmp_path / "pyproject.toml").write_text(
        f'[tool.pyverdex]\n{loader_key} = "{value}"\n', encoding="utf-8"
    )
    assert discover_config(tmp_path).child_env_passthrough == []


def test_the_operator_declares_passthrough_in_their_environment(monkeypatch, tmp_path):
    monkeypatch.setenv("PYVERDEX_CHILD_ENV_PASSTHROUGH", f'["{SECRET}"]')
    assert discover_config(tmp_path).child_env_passthrough == [SECRET]


def test_the_terminal_refuses_before_it_forks(monkeypatch):
    import asyncio

    from pyverdex.childenv import ChildEnvError
    from pyverdex.server import terminal

    class _Socket:
        closed: tuple[int, str] | None = None

        async def accept(self) -> None:
            return None

        async def close(self, code: int, reason: str) -> None:
            self.closed = (code, reason)

    def _refuse(**_kwargs):
        raise ChildEnvError("the allowlist cannot be built")

    def _no_fork():
        raise AssertionError("forked after the environment was refused")

    monkeypatch.setattr(terminal, "build_child_env", _refuse)
    monkeypatch.setattr(terminal.pty, "fork", _no_fork)
    ws = _Socket()
    asyncio.run(terminal.pty_terminal(ws, "."))  # type: ignore[arg-type]
    assert ws.closed == (1011, "the allowlist cannot be built")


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
