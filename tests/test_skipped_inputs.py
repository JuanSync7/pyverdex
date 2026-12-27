"""
title: Skipped input tests
summary: Checks that a source or test file the audit cannot read is named in the engine state, the run log and the report, so a report never looks complete when part of the project was left out.
"""

from __future__ import annotations

from pathlib import Path

from pyverdex.config import Config, GateMode, StageConfig, StageName
from pyverdex.report.builder import build_unified_report, render_html
from pyverdex.skills import (
    build_function_edges,
    contexts,
    edge_coverage,
    realness,
    skips,
)
from pyverdex.skills.audit import build_audit_graph
from scratch_cwd import (
    scratch_cwd,  # noqa: F401 -- autouse: this file's tests run from a scratch working folder
)

GOOD = "def helper():\n    return 1\n\n\ndef top():\n    return helper()\n"
BROKEN = "def (:\n"


def _project(tmp_path: Path) -> Path:
    pkg = tmp_path / "src" / "pkg"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "good.py").write_text(GOOD, encoding="utf-8")
    (pkg / "broken.py").write_text(BROKEN, encoding="utf-8")
    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "test_good.py").write_text(
        "from pkg.good import top\n\n\ndef test_top():\n    assert top() == 1\n",
        encoding="utf-8",
    )
    (tests / "test_broken.py").write_text(BROKEN, encoding="utf-8")
    (tmp_path / "pytest.ini").write_text(
        "[pytest]\npythonpath = src\n", encoding="utf-8"
    )
    return tmp_path


def _paths(skipped: list[dict[str, str]]) -> set[str]:
    return {Path(s["path"]).name for s in skipped}


def test_the_edge_map_names_a_file_it_could_not_parse(tmp_path):
    root = _project(tmp_path)
    skipped: list[dict[str, str]] = []
    edges = build_function_edges(root / "src", skipped=skipped)
    assert len(edges) == 1  # the readable file is still mapped
    assert _paths(skipped) == {"broken.py"}
    assert skipped[0]["stage"] == "edge map"
    assert "SyntaxError" in skipped[0]["reason"]


def test_edge_coverage_carries_the_skipped_files(tmp_path):
    root = _project(tmp_path)
    ec = edge_coverage(root, root / "src")
    assert _paths(ec["skipped_files"]) == {"broken.py"}


def test_function_spans_names_a_file_it_could_not_parse(tmp_path):
    root = _project(tmp_path)
    skipped: list[dict[str, str]] = []
    spans = contexts.function_spans(root / "src", skipped=skipped)
    assert ("pkg.good", "top") in spans
    assert _paths(skipped) == {"broken.py"}


def test_realness_names_a_test_file_it_could_not_parse(tmp_path):
    root = _project(tmp_path)
    rr = realness.classify_tests(root / "tests", root)
    assert _paths(rr["skipped_files"]) == {"test_broken.py"}
    assert rr["skipped_files"][0]["stage"] == "test realness"


def test_a_clean_project_skips_nothing(tmp_path):
    root = _project(tmp_path)
    (root / "src" / "pkg" / "broken.py").unlink()
    (root / "tests" / "test_broken.py").unlink()
    assert edge_coverage(root, root / "src")["skipped_files"] == []
    assert realness.classify_tests(root / "tests", root)["skipped_files"] == []


def _audit_cfg(root: Path) -> Config:
    cfg = Config()
    cfg.project_root = str(root)
    cfg.paths.source_root = "src"
    cfg.paths.test_root = "tests"
    cfg.stages = {
        n: StageConfig(enabled=(n == StageName.audit), gate=GateMode.auto)
        for n in StageName
    }
    cfg.ensure_dirs()
    return cfg


def test_the_audit_puts_skipped_files_in_state_log_and_report(tmp_path):
    root = _project(tmp_path)
    cfg = _audit_cfg(root)
    state = build_audit_graph(cfg).invoke(
        {
            "project_root": str(root),
            "source_root": str(root / "src"),
            "test_root": str(root / "tests"),
        }
    )
    skipped = state["skipped_inputs"]
    assert {"broken.py", "test_broken.py"} <= _paths(skipped)
    # one line per file and stage, never the same pair twice
    keys = [(s["path"], s["stage"]) for s in skipped]
    assert len(keys) == len(set(keys))
    assert any("skipped" in line and "broken.py" in line for line in state["log"])

    report = build_unified_report(state, cfg)
    assert {"broken.py", "test_broken.py"} <= {
        Path(s.path).name for s in report.skipped_inputs
    }


def test_a_report_with_nothing_skipped_says_so_with_an_empty_list(tmp_path):
    cfg = Config()
    state = {
        "project_root": str(tmp_path),
        "source_root": str(tmp_path),
        "test_root": str(tmp_path),
    }
    assert build_unified_report(state, cfg).skipped_inputs == []


def test_the_html_report_shows_what_was_left_out(tmp_path):
    state = {
        "project_root": str(tmp_path),
        "source_root": str(tmp_path),
        "test_root": str(tmp_path),
        "skipped_inputs": [
            {"path": "src/pkg/broken.py", "stage": "edge map", "reason": "SyntaxError"}
        ],
    }
    html = render_html(build_unified_report(state, Config()))
    assert "1 file could not be read" in html
    assert "src/pkg/broken.py" in html and "edge map" in html
    state["skipped_inputs"] = []
    assert "could not be read" not in render_html(build_unified_report(state, Config()))


EVIL = "src/<img src=x onerror=alert(1)>.py"


def test_a_hostile_file_name_is_escaped_in_the_html_report(tmp_path):
    state = {
        "project_root": str(tmp_path),
        "source_root": str(tmp_path),
        "test_root": str(tmp_path),
        "skipped_inputs": [{"path": EVIL, "stage": "edge map", "reason": "<b>x</b>"}],
    }
    html = render_html(build_unified_report(state, Config()))
    assert "<img src=x" not in html and "<b>x</b>" not in html
    assert "&lt;img src=x onerror=alert(1)&gt;.py" in html


def test_a_skipped_path_carries_no_control_character(tmp_path):
    skipped: list[dict[str, str]] = []
    skips.note(skipped, Path("a\x1b[31mred\nb.py"), "edge map", ValueError("x\x1by"))
    assert skipped[0]["path"] == "a?[31mred?b.py"
    assert "\x1b" not in skipped[0]["reason"]


def test_the_command_line_prints_a_hostile_name_as_text():
    from io import StringIO

    from rich.console import Console

    from pyverdex import cli

    out = StringIO()
    old = cli.console
    cli.console = Console(file=out, force_terminal=False, width=200)
    try:
        cli._print_log({"log": ["skipped [red]x[/red] [/nope]"], "errors": ["[bold]e"]})
        cli._print_summary(
            {
                "unified_coverage": {
                    "dimensions": [],
                    "overall_status": "pass",
                    "skipped_inputs": [
                        {"path": "[red]p[/red].py", "stage": "[/x]", "reason": "r"}
                    ],
                },
                "report_path": "r",
            }
        )
    finally:
        cli.console = old
    text = out.getvalue()
    assert "skipped [red]x[/red] [/nope]" in text
    assert "[bold]e" in text
    assert "[red]p[/red].py ([/x])" in text
