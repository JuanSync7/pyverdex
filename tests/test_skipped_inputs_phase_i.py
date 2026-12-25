"""
title: Skipped inputs tests — failure paths and boot smoke
summary: Checks that a source file the failure-path and boot-smoke measurements cannot read is named in their reports and reaches the audit's list of skipped inputs, instead of being left out silently.
"""

from pathlib import Path

from pyverdex.skills import boot, failpaths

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
