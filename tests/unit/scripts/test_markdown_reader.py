"""
title: Unit — markdown_reader (the gate scripts' one Markdown grammar)
kind: tests
layer: n/a
summary: scripts/markdown_reader.py imports nothing of check_structure, directly or through a module it imports. check_structure defines none of its names again and hands on each one as the same object. A structure-gate run lends the reader its store, so each text is scanned once per run, and takes it back however the run ends; outside a run the reader keeps nothing. The grammar itself is held by test_check_structure_fences.py, test_check_q.py and test_review_docs.py.
"""

import ast
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))

import check_structure as cs  # noqa: E402
import markdown_reader  # noqa: E402
from jobs import conflict_guard  # noqa: E402

pytestmark = pytest.mark.unit


def _defined(name):
    """The names scripts/<name> binds itself at module level, imports left out."""
    tree = ast.parse((_ROOT / "scripts" / name).read_text(encoding="utf-8"))
    out = set()
    for node in tree.body:
        if isinstance(node, (ast.FunctionDef, ast.ClassDef)):
            out.add(node.name)
        elif isinstance(node, ast.Assign):
            out.update(t.id for t in node.targets if isinstance(t, ast.Name))
        elif isinstance(node, ast.AnnAssign) and isinstance(node.target, ast.Name):
            out.add(node.target.id)
    return out


# Each module has its own: the store a run binds, the path setup every script
# opens with, and the conflict guard's declaration.
_OWN = {"_RUN_MEMO", "_HERE", "PROJECT_PATHS_NOT_READ"}


def test_check_structure_hands_on_every_name_as_the_same_object():
    names = _defined("markdown_reader.py") - _OWN
    assert "_fence_scan" in names, "the reader's own names were not found"
    assert not names & _defined("check_structure.py")
    for name in sorted(names):
        # A name review_docs reads too is public here and kept its old,
        # underscored spelling on check_structure.
        old = "_" + name if name in ("INLINE_CODE", "unfenced_lines") else name
        assert getattr(cs, old) is getattr(markdown_reader, name), name


def test_the_reader_reaches_no_check_structure():
    closure = conflict_guard.job_closure(
        str(_ROOT / "scripts/markdown_reader.py"), str(_ROOT)
    )
    names = {Path(relpath).name for relpath, _path in closure}
    assert "corpus_level.py" in names, names
    assert "check_structure.py" not in names


def _counted(monkeypatch):
    """Every text _fence_scan is asked for, in order."""
    calls = []
    real = markdown_reader._fence_scan

    def spy(text):
        calls.append(text)
        return real(text)

    monkeypatch.setattr(markdown_reader, "_fence_scan", spy)
    return calls


def test_a_run_scans_each_text_once_and_keeps_none(tmp_path, monkeypatch):
    calls = _counted(monkeypatch)
    texts = ["# One\n", "# Two\n"]

    def check():
        for text in texts * 2:
            cs._unfenced_lines(text)
            cs._prose_lines(text)
        assert markdown_reader._RUN_MEMO is cs._RUN_MEMO

    monkeypatch.setattr(cs, "CHECKS", (("A", check),))
    for _ in range(2):
        del calls[:]
        assert cs.run_checks(str(tmp_path), project_checks=False) == []
        assert calls == texts
        assert markdown_reader._RUN_MEMO is None
    del calls[:]
    cs._unfenced_lines(texts[0])
    cs._unfenced_lines(texts[0])
    assert calls == [texts[0]] * 2, "a call outside a run was answered from a store"


@pytest.mark.parametrize(
    "exc", [KeyError("kaboom"), cs.config_loader.ConfigError(None, ["refused"])]
)
def test_the_reader_gives_the_store_back_whatever_ends_the_run(
    tmp_path, monkeypatch, exc
):
    seen = []

    def check():
        seen.append(markdown_reader._RUN_MEMO)
        raise exc

    monkeypatch.setattr(cs, "CHECKS", (("A", check),))
    try:
        cs.run_checks(str(tmp_path), project_checks=False)
    except cs.config_loader.ConfigError:
        assert isinstance(exc, cs.config_loader.ConfigError)
    assert seen[0] is not None, "the check ran with no store, so nothing is shared"
    assert markdown_reader._RUN_MEMO is None
