"""
title: Coverage-reader tests — a damaged data file
summary: Checks that a coverage data file which opens but cannot be queried is read as "no data". A crash here would take the whole failure-path and boot report down with it instead of marking the verdicts unknown.
"""

import sqlite3
from pathlib import Path

import coverage

from pyverdex.skills import contexts
from scratch_cwd import (
    scratch_cwd,  # noqa: F401 -- autouse: this file's tests run from a scratch working folder
)


def _damaged(tmp_path: Path) -> tuple[Path, Path]:
    """(project, source root): a real data file whose line table is gone, so
    it loads and lists its files but fails on the first line query."""
    src = tmp_path / "src"
    src.mkdir()
    mod = src / "mod.py"
    mod.write_text("a = 1\n", encoding="utf-8")
    data = coverage.CoverageData(basename=str(tmp_path / ".coverage"))
    data.add_lines({str(mod): [1]})
    data.write()
    with sqlite3.connect(tmp_path / ".coverage") as db:
        db.execute("DROP TABLE line_bits")
    return tmp_path, src


def test_the_fixture_is_readable_before_the_damage(tmp_path):
    """The same file, undamaged, gives the line: the next test cannot pass
    only because the fixture never held data."""
    src = tmp_path / "src"
    src.mkdir()
    mod = src / "mod.py"
    mod.write_text("a = 1\n", encoding="utf-8")
    data = coverage.CoverageData(basename=str(tmp_path / ".coverage"))
    data.add_lines({str(mod): [1]})
    data.write()
    assert contexts.recorded_lines(tmp_path, src) == {"mod": {1}}


def test_a_data_file_that_cannot_be_queried_is_no_data(tmp_path):
    project, src = _damaged(tmp_path)
    assert contexts.recorded_lines(project, src) is None


def test_the_other_readers_do_not_crash_on_it_either(tmp_path):
    project, src = _damaged(tmp_path)
    assert contexts.read_test_contexts(project, src) is None
    # this one only lists the files, which the damaged file can still do
    assert contexts.measured_modules(project, src) == {"mod"}
