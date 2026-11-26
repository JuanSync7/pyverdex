"""
title: Unreadable coverage data tests
summary: Checks that each reader of the coverage file reports "no data" for a file that is not a coverage database, instead of raising or inventing numbers.
"""

from __future__ import annotations

from pathlib import Path

import pytest

from pyverdex.skills import contexts, edge_coverage
from pyverdex.tools import adapters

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
