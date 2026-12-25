"""
title: Unit — scripts/sync_vendor.py copies the vendored trees in
kind: tests
layer: n/a
summary: sync_vendor copies the ten tools and the knowledge documents from a juansync-synapse checkout into src/pyverdex/tools/vendored and src/pyverdex/knowledge. A run replaces what an earlier run left, leaves no __pycache__ behind, accepts the checkout or the folder holding it, and refuses with USAGE when no checkout is named or the folder holds none, and with FAILED naming the tool when the checkout lacks one, before anything is written.
"""

import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))

import sync_vendor  # noqa: E402
from exit_codes import ExitCode  # noqa: E402

pytestmark = pytest.mark.unit


def _checkout(base: Path, *, without: str = "") -> Path:
    for tool in sync_vendor.TOOLS:
        if tool == without:
            continue
        folder = base / "src" / "tools" / "testing" / tool
        (folder / "__pycache__").mkdir(parents=True)
        (folder / "__init__.py").write_text("# %s\n" % tool, encoding="utf-8")
        (folder / "__pycache__" / "x.pyc").write_bytes(b"\0")
        (folder / "TOOL.md").write_text("about %s\n" % tool, encoding="utf-8")
    for skill in sync_vendor.SKILLS:
        folder = base / "src" / "skills" / "code" / skill
        folder.mkdir(parents=True)
        (folder / "SKILL.md").write_text("skill %s\n" % skill, encoding="utf-8")
    protocols = base / "src" / "protocols" / "delivery"
    protocols.mkdir(parents=True)
    (protocols / "tdd.md").write_text("protocol\n", encoding="utf-8")
    (protocols / "notes.txt").write_text("not a protocol\n", encoding="utf-8")
    return base


def test_a_sync_copies_every_tool_skill_and_protocol(tmp_path):
    src = _checkout(tmp_path / "juansync")
    project = tmp_path / "project"
    assert sync_vendor.main([str(src)], root=str(project)) is ExitCode.OK
    dst = project / "src" / "pyverdex"
    assert (dst / "tools" / "vendored" / "__init__.py").read_text() == ""
    for tool in sync_vendor.TOOLS:
        assert (dst / "tools" / "vendored" / tool / "__init__.py").is_file()
        assert (dst / "knowledge" / "tools" / (tool + ".md")).is_file()
    for skill in sync_vendor.SKILLS:
        assert (dst / "knowledge" / "skills" / skill / "SKILL.md").is_file()
    assert (dst / "knowledge" / "protocols" / "tdd.md").is_file()
    assert not (dst / "knowledge" / "protocols" / "notes.txt").exists()
    assert not list(dst.rglob("__pycache__"))


def test_a_second_sync_replaces_what_the_first_left(tmp_path):
    src = _checkout(tmp_path / "juansync")
    project = tmp_path / "project"
    sync_vendor.main([str(src)], root=str(project))
    stale = project / "src" / "pyverdex" / "tools" / "vendored" / sync_vendor.TOOLS[0]
    (stale / "removed_upstream.py").write_text("", encoding="utf-8")
    assert sync_vendor.main([str(src)], root=str(project)) is ExitCode.OK
    assert not (stale / "removed_upstream.py").exists()


def test_the_folder_holding_the_checkout_is_accepted(tmp_path):
    _checkout(tmp_path / "outer" / "juansync-synapse")
    project = tmp_path / "project"
    assert sync_vendor.main([str(tmp_path / "outer")], root=str(project)) is ExitCode.OK


def test_no_checkout_named_is_a_usage_refusal(tmp_path, capsys):
    assert sync_vendor.main([], root=str(tmp_path)) is ExitCode.USAGE
    assert "sync_vendor" in capsys.readouterr().err
    assert not (tmp_path / "src").exists()


def test_a_folder_that_is_not_a_checkout_is_a_usage_refusal(tmp_path, capsys):
    (tmp_path / "empty").mkdir()
    project = tmp_path / "project"
    assert (
        sync_vendor.main([str(tmp_path / "empty")], root=str(project)) is ExitCode.USAGE
    )
    assert "src/tools/testing" in capsys.readouterr().err
    assert not project.exists()


def test_a_checkout_missing_a_tool_fails_before_anything_is_written(tmp_path, capsys):
    missing = sync_vendor.TOOLS[3]
    src = _checkout(tmp_path / "juansync", without=missing)
    project = tmp_path / "project"
    assert sync_vendor.main([str(src)], root=str(project)) is ExitCode.FAILED
    assert missing in capsys.readouterr().err
    assert not project.exists()
