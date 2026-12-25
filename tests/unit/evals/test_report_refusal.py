"""
title: Unit — refused report destinations identify earlier results
kind: tests
layer: n/a
summary: A report destination refused before publication names the earlier report as belonging to an earlier run and leaves its bytes untouched, for replay and live and for git and symlink refusals.
"""

import json
import sys
from collections.abc import Callable
from dataclasses import replace
from pathlib import Path

import pytest
import run_evals
from evals import ConfigError, LiveRun, SuiteResult, load_config

pytestmark = pytest.mark.unit
_ROOT = Path(__file__).resolve().parents[3]
# The CLI and this test import scripts by their bare names; a scripts.git_tree
# import can create another module whose classes and patches it never sees.
_GIT_TREE = sys.modules["git_tree"]


@pytest.mark.parametrize("basis", ["billed", "notional", "unknown"])
def test_live_report_uses_the_selected_adapters_spend_basis(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, basis: str
) -> None:
    cfg = replace(
        load_config(_ROOT),
        report_dir="reports",
        live_model="adapter-a",
        live_spend_basis=basis,
    )
    monkeypatch.setattr(run_evals, "load_config", lambda _root: cfg)
    monkeypatch.setattr(run_evals, "load_suites", lambda *_args: [])
    monkeypatch.setattr(run_evals, "_unignored", lambda *_args: [])
    result = SuiteResult("suite", "data/suite.jsonl", 1, 1, "pass", [])
    monkeypatch.setattr(run_evals, "run_live", lambda *_args: LiveRun([result], 1, []))
    assert run_evals.main(["--root", str(tmp_path), "--mode", "live"]) == 0
    report = json.loads((tmp_path / "reports/live.json").read_text(encoding="utf-8"))
    assert report["spend_basis"] == basis
    assert report["calls"] == 1


def test_a_replay_report_never_claims_the_adapters_spend_basis(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    cfg = replace(load_config(_ROOT), report_dir="reports", live_spend_basis="billed")
    monkeypatch.setattr(run_evals, "load_config", lambda _root: cfg)
    monkeypatch.setattr(run_evals, "load_suites", lambda *_args: [])
    monkeypatch.setattr(run_evals, "_unignored", lambda *_args: [])
    run_evals.main(["--root", str(tmp_path), "--mode", "replay"])
    report = json.loads((tmp_path / "reports/replay.json").read_text(encoding="utf-8"))
    assert (report["spend_basis"], report["calls"]) == ("unknown", 0)


@pytest.mark.parametrize("mode", ["replay", "live"])
@pytest.mark.parametrize("guard", ["unignored", "symlink", "git-failed"])
def test_a_refused_config_that_keeps_the_earlier_report_says_so(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    mode: str,
    guard: str,
) -> None:
    report = tmp_path / "reports" / (mode + ".json")
    report.parent.mkdir()
    old = '{"result":"pass"}\n'
    report.write_text(old, encoding="utf-8")

    def refused(_root: str) -> None:
        raise ConfigError("evals.threshold: 2", in_config=True, report_dir="reports")

    def unignored(_root: str, paths: list[str]) -> list[str]:
        if guard == "git-failed":
            failure: Callable[[int, str], Exception] = _GIT_TREE.GitFailedError
            raise failure(1, "git refused the probe")
        return paths

    monkeypatch.setattr(run_evals, "load_config", refused)
    monkeypatch.setattr(
        _GIT_TREE,
        "through_symlink",
        lambda *_args: ["reports"] if guard == "symlink" else [],
    )
    monkeypatch.setattr(run_evals, "_unignored", unignored)
    assert run_evals.main(["--root", str(tmp_path), "--mode", mode]) == 14
    assert (
        "'reports/%s.json' is from an earlier run and was kept; it is not this "
        "run's result" % mode
    ) in capsys.readouterr().err
    assert report.read_text(encoding="utf-8") == old


@pytest.mark.parametrize("mode", ["replay", "live"])
@pytest.mark.parametrize("guard", ["unignored", "symlink", "git-failed"])
def test_refused_destination_names_the_earlier_report(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    mode: str,
    guard: str,
) -> None:
    cfg = replace(load_config(_ROOT), report_dir="reports")
    report = tmp_path / "reports" / (mode + ".json")
    report.parent.mkdir()
    old = '{"result":"pass"}\n'
    report.write_text(old, encoding="utf-8")
    monkeypatch.setattr(run_evals, "load_config", lambda _root: cfg)
    monkeypatch.setattr(
        _GIT_TREE,
        "through_symlink",
        lambda *_args: ["reports"] if guard == "symlink" else [],
    )

    def unignored(_root: str, paths: list[str]) -> list[str]:
        if guard == "git-failed":
            failure: Callable[[int, str], Exception] = _GIT_TREE.GitFailedError
            raise failure(1, "git refused the probe")
        return paths

    monkeypatch.setattr(run_evals, "_unignored", unignored)
    assert run_evals.main(["--root", str(tmp_path), "--mode", mode]) != 0
    diagnostic = capsys.readouterr().err
    assert "reports/" + mode + ".json" in diagnostic
    assert "earlier" in diagnostic
    assert "result" in diagnostic
    assert report.read_text(encoding="utf-8") == old
