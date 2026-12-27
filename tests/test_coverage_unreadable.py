"""
title: Unreadable coverage data tests
summary: Checks that each reader of the coverage file reports "no data" for a file that is not a coverage database, instead of raising or inventing numbers.
"""

from __future__ import annotations

import sqlite3
from pathlib import Path

import coverage
import pytest

from pyverdex.skills import contexts, edge_coverage
from pyverdex.tools import adapters
from scratch_cwd import (
    scratch_cwd,  # noqa: F401 -- autouse: this file's tests run from a scratch working folder
)

_BAD = {
    "garbage": b"this is not a coverage database\n" * 8,
    "empty": b"",
    "truncated-sqlite": b"SQLite format 3\x00" + b"\x00" * 40,
}


@pytest.fixture(params=sorted(_BAD))
def project(request: pytest.FixtureRequest, tmp_path: Path) -> Path:
    src = tmp_path / "src"
    src.mkdir()
    (src / "m.py").write_text(
        "def helper():\n    return 1\n\ndef top():\n    return helper()\n",
        encoding="utf-8",
    )
    (tmp_path / ".coverage").write_bytes(_BAD[request.param])
    return tmp_path


def test_test_contexts_are_none_for_an_unreadable_file(project: Path) -> None:
    assert contexts.read_test_contexts(project, project / "src") is None


def test_edge_coverage_reports_no_coverage_for_an_unreadable_file(
    project: Path,
) -> None:
    ec = edge_coverage(project, project / "src")
    assert ec["have_coverage"] is False
    assert ec["pct"] is None and ec["exercised"] is None
    assert ec["total"] == 1  # the static map is still reported


def test_coverage_totals_fail_for_an_unreadable_file(project: Path) -> None:
    result = adapters.coverage_totals(project, project / "src")
    assert result.returncode != 0


_GOOD_SOURCE = "def helper():\n    return 1\n\ndef top():\n    return helper()\n"


def _measured_project(root: Path) -> Path:
    """A project whose ``.coverage`` is a real database with every line of
    ``src/m.py`` recorded as run."""
    src = root / "src"
    src.mkdir()
    module = src / "m.py"
    module.write_text(_GOOD_SOURCE, encoding="utf-8")
    data = coverage.CoverageData(basename=str(root / ".coverage"))
    data.add_lines({str(module): [1, 2, 4, 5]})
    data.write()
    return root


def test_the_measured_project_reads_as_covered(tmp_path: Path) -> None:
    # The control: without it the two tests below could pass on a fixture that
    # no reader accepts in the first place.
    project = _measured_project(tmp_path)
    assert adapters.coverage_totals(project, project / "src").returncode == 0
    assert edge_coverage(project, project / "src")["have_coverage"] is True


@pytest.mark.parametrize("value", ["'x'", "NULL"])
def test_readers_report_no_data_for_any_damaged_setting(
    tmp_path: Path, value: str
) -> None:
    project = _measured_project(tmp_path)
    db = sqlite3.connect(project / ".coverage")
    changed = db.execute(
        f"update meta set value = {value} where key = 'has_arcs'"
    ).rowcount
    db.commit()
    db.close()
    assert changed == 1
    src = project / "src"
    assert contexts.read_test_contexts(project, src) is None
    assert edge_coverage(project, src)["have_coverage"] is False
    assert adapters.coverage_totals(project, src).returncode != 0


def test_readers_report_no_data_when_a_configured_plugin_is_missing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    project = _measured_project(tmp_path)
    (project / ".coveragerc").write_text(
        "[run]\nplugins = pyverdex_missing_coverage_plugin\n", encoding="utf-8"
    )
    monkeypatch.chdir(project)  # coverage reads .coveragerc from where it runs
    src = project / "src"
    assert contexts.read_test_contexts(project, src) is None
    assert edge_coverage(project, src)["have_coverage"] is False
    assert adapters.coverage_totals(project, src).returncode != 0


@pytest.mark.parametrize("codec", ["made_up_encoding", "base64_codec", "undefined"])
def test_readers_skip_a_source_file_with_any_unusable_encoding_line(
    tmp_path: Path, codec: str
) -> None:
    project = _measured_project(tmp_path)
    src = project / "src"
    (src / "bad.py").write_text(f"# coding: {codec}\nx = 1\n", encoding="utf-8")
    assert adapters.coverage_totals(project, src).returncode == 0
    assert edge_coverage(project, src)["have_coverage"] is True
