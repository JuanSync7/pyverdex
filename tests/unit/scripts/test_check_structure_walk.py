"""
title: Unit — the shared walker reports a directory it cannot list
kind: tests
layer: n/a
summary: check_structure.walk records one error finding for a directory os.walk cannot list, naming the path, once per run however many checks walk it, so files under it that no check could read are never taken for an empty directory. The cases make a directory unreadable with chmod inside pytest's own scratch and restore it before cleanup; they skip with a reason when the process is root, because root reads anything.
"""

import os
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))

import check_structure as cs  # noqa: E402

pytestmark = pytest.mark.unit


@pytest.fixture(autouse=True)
def _isolated(monkeypatch):
    """run_checks rebinds module state; monkeypatch restores keel's afterwards."""
    for name in ("ROOT", "errors", "warnings", "GOVERNED"):
        monkeypatch.setattr(cs, name, getattr(cs, name))
    monkeypatch.setattr(cs, "_CONFIG_READ", dict(cs._CONFIG_READ))
    monkeypatch.setattr(cs, "_READ_REPORTED", set(cs._READ_REPORTED))
    monkeypatch.setattr(cs, "_PARSE_REPORTED", set(cs._PARSE_REPORTED))
    monkeypatch.setattr(cs, "_CONFIG_REFUSALS", {})


@pytest.fixture
def _locked(tmp_path):
    """A tree whose src/locked directory cannot be listed, restored afterwards."""
    if hasattr(os, "geteuid") and os.geteuid() == 0:
        pytest.skip("root reads every directory, so chmod cannot make one unreadable")
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "project.json").write_text("{}", encoding="utf-8")
    for name in ("open", "locked"):
        package = tmp_path / "src" / name
        package.mkdir(parents=True)
        (package / "__init__.py").write_text("__all__ = []\n", encoding="utf-8")
    locked = tmp_path / "src" / "locked"
    locked.chmod(0)
    try:
        if os.access(str(locked), os.R_OK | os.X_OK):
            pytest.skip("this filesystem ignores directory modes")
        yield tmp_path
    finally:
        locked.chmod(0o755)


def test_an_unreadable_directory_is_an_error_naming_it(_locked, monkeypatch):
    monkeypatch.setattr(cs, "CHECKS", (("C", cs.check_C),))
    found = cs.run_checks(str(_locked), project_checks=False)
    mine = [m for _l, tier, m in found if tier == "error" and "src/locked" in m]
    assert len(mine) == 1, found
    assert "cannot list" in mine[0], mine


def test_the_error_is_reported_once_however_many_checks_walk_the_directory(
    _locked, monkeypatch
):
    monkeypatch.setattr(
        cs, "CHECKS", (("C", cs.check_C), ("D", cs.check_D), ("E", cs.check_E))
    )
    found = cs.run_checks(str(_locked), project_checks=False)
    mine = [m for _l, tier, m in found if tier == "error" and "src/locked" in m]
    assert len(mine) == 1, found


def test_a_readable_tree_has_no_such_finding(tmp_path, monkeypatch):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "project.json").write_text("{}", encoding="utf-8")
    package = tmp_path / "src" / "open"
    package.mkdir(parents=True)
    (package / "__init__.py").write_text("__all__ = []\n", encoding="utf-8")
    monkeypatch.setattr(cs, "CHECKS", (("C", cs.check_C),))
    assert cs.run_checks(str(tmp_path), project_checks=False) == []
