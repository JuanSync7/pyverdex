"""
title: Skipped inputs tests — failure paths and boot smoke
summary: Checks that a source file the failure-path and boot-smoke measurements cannot read is named in their reports and reaches the audit's list of skipped inputs, instead of being left out silently.
"""

from pathlib import Path

from pyverdex.config import Config, GateMode, StageConfig, StageName
from pyverdex.skills import boot, failpaths
from pyverdex.skills.audit import build_audit_graph
from scratch_cwd import (
    scratch_cwd,  # noqa: F401 -- autouse: this file's tests run from a scratch working folder
)

_BROKEN = "def broken(:\n"


def _package(tmp_path: Path) -> Path:
    pkg = tmp_path / "src" / "svc"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    return pkg


def test_boot_report_names_a_file_it_could_not_parse(tmp_path):
    pkg = _package(tmp_path)
    (pkg / "app.py").write_text("def create_app():\n    return 1\n", encoding="utf-8")
    (pkg / "bad.py").write_text(_BROKEN, encoding="utf-8")

    report = boot.boot_report(tmp_path, tmp_path / "src")

    assert [f["function_name"] for f in report["factories"]] == ["create_app"]
    skipped = report["skipped_files"]
    assert [(s["stage"], Path(s["path"]).name) for s in skipped] == [
        ("boot smoke", "bad.py")
    ]
    assert skipped[0]["reason"]


def test_boot_report_with_every_file_readable_skips_nothing(tmp_path):
    pkg = _package(tmp_path)
    (pkg / "app.py").write_text("def create_app():\n    return 1\n", encoding="utf-8")

    assert boot.boot_report(tmp_path, tmp_path / "src")["skipped_files"] == []


def test_failure_path_report_names_a_boundary_file_it_could_not_parse(tmp_path):
    pkg = _package(tmp_path)
    (pkg / "bad.py").write_text(_BROKEN, encoding="utf-8")
    boundaries = [{"module": "svc.bad", "function": "broken", "kind": "http"}]

    report = failpaths.failure_path_report(tmp_path, tmp_path / "src", boundaries)

    skipped = report["skipped_files"]
    assert [(s["stage"], Path(s["path"]).name) for s in skipped] == [
        ("failure paths", "bad.py")
    ]


def test_failure_path_report_with_every_file_readable_skips_nothing(tmp_path):
    pkg = _package(tmp_path)
    (pkg / "ok.py").write_text(
        "def call():\n    try:\n        return 1\n    except OSError:\n        return 0\n",
        encoding="utf-8",
    )
    boundaries = [{"module": "svc.ok", "function": "call", "kind": "http"}]

    report = failpaths.failure_path_report(tmp_path, tmp_path / "src", boundaries)

    assert report["skipped_files"] == []


def _audit(root: Path) -> dict:
    cfg = Config()
    cfg.project_root = str(root)
    cfg.paths.source_root = "src"
    cfg.paths.test_root = "tests"
    cfg.stages = {
        n: StageConfig(enabled=(n == StageName.audit), gate=GateMode.auto)
        for n in StageName
    }
    cfg.ensure_dirs()
    return build_audit_graph(cfg).invoke(
        {
            "project_root": str(root),
            "source_root": str(root / "src"),
            "test_root": str(root / "tests"),
        }
    )


def test_the_audit_lists_what_both_phase_i_measurements_skipped(tmp_path, monkeypatch):
    pkg = _package(tmp_path)
    (pkg / "bad.py").write_text(_BROKEN, encoding="utf-8")
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "test_ok.py").write_text(
        "def test_ok():\n    assert True\n", encoding="utf-8"
    )
    (tmp_path / "pytest.ini").write_text(
        "[pytest]\npythonpath = src\n", encoding="utf-8"
    )
    real = failpaths.failure_path_report

    def with_a_skip(*args, **kwargs):
        report = real(*args, **kwargs)
        report["skipped_files"] = [
            {"path": "src/svc/gone.py", "stage": "failure paths", "reason": "planted"}
        ]
        return report

    monkeypatch.setattr(failpaths, "failure_path_report", with_a_skip)

    state = _audit(tmp_path)

    found = {(Path(s["path"]).name, s["stage"]) for s in state["skipped_inputs"]}
    assert ("bad.py", "boot smoke") in found
    assert ("gone.py", "failure paths") in found
