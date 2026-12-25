"""
title: Unit — one structure-gate run derives each fact once, and keeps none
kind: tests
layer: n/a
summary: Within one run_checks call each Python text is parsed once whatever number of checks read it, one document's anchors are computed once whatever number of links name it, the walks' left-out directories are asked of git once per checkout, a file whose private attributes are its own never has its scopes resolved, and the parent's environment is followed only in a file that calls build_child_env. Counted, never timed. Nothing outlives the run - a file changed between two runs in one process is read again, a direct call of a check outside a run shares nothing, and the store is dropped and the garbage collector restored after a check that raised, after a ConfigError, and before the project's own checks run.
"""

import ast
import collections
import gc
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))

import check_structure as cs  # noqa: E402

pytestmark = pytest.mark.unit

_HEADER = '"""\ntitle: %s\nsummary: planted.\n"""\n'
_OWN = _HEADER % "own" + (
    "class A:\n    def f(self):\n        return self._x, self._y._z\n"
)
_SPAWNS = _HEADER % "spawns" + (
    "import subprocess\nfrom child_env import build_child_env\n"
    'subprocess.run(["a"], env=build_child_env())\n'
)
_REACHES = _HEADER % "reaches" + "import models\nmodels._registry.X\n"
_EXTRA = _HEADER % "extra" + (
    "import os\nfrom child_env import build_child_env\n"
    'E = os.environ\nos.execve("a", [], build_child_env(extra=E))\n'
)
_FILES = {
    "config/project.json": "{}",
    "scripts/own.py": _OWN,
    "scripts/spawns.py": _SPAWNS,
    "scripts/reaches.py": _REACHES,
    "scripts/extra.py": _EXTRA,
    "models/_registry.py": _HEADER % "registry" + "X = 1\n",
    "README.md": "# Top\n\n[a](docs/one.md#one), [b](docs/one.md#two), [c](#top)\n",
    "docs/one.md": "# One\n\n[a](#one) and [b](../README.md#top)\n\n## Two\n",
}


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
def tree(tmp_path):
    for name, text in _FILES.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")
    return tmp_path


def _run(tree):
    """The findings, once no check crashed: a crash would count too little."""
    found = cs.run_checks(str(tree), project_checks=False)
    assert not [f for f in found if "did not complete" in f[2]], found
    return found


def _counted(monkeypatch, owner, name, key):
    """Count the calls of owner.name, by key(*args)."""
    calls = collections.Counter()
    real = getattr(owner, name)

    def spy(*args, **kwargs):
        calls[key(*args)] += 1
        return real(*args, **kwargs)

    monkeypatch.setattr(owner, name, spy)
    return calls


def test_a_run_parses_each_python_text_once(tree, monkeypatch):
    parses = _counted(monkeypatch, ast, "parse", lambda text, *_: text)
    _run(tree)
    ours = {name: parses[text] for name, text in _FILES.items() if name[-3:] == ".py"}
    assert set(ours.values()) == {1}, ours


def test_a_run_reads_one_documents_anchors_once(tree, monkeypatch):
    scans = _counted(monkeypatch, cs, "_anchors", lambda text: text)
    found = _run(tree)
    assert scans[_FILES["docs/one.md"]] == 1, scans
    assert scans[_FILES["README.md"]] == 1, scans
    assert not [f for f in found if "link anchor" in f[2]], found


def test_a_run_asks_git_for_the_left_out_directories_once(tree, monkeypatch):
    asked = _counted(
        monkeypatch, cs.changed_cache, "left_out_trees", lambda root, *_: str(root)
    )
    _run(tree)
    # The walks' one question, and check_H's own, which reports each refusal.
    assert asked == {str(tree): 2}, asked


def _title(tree):
    return ast.get_docstring(tree).splitlines()[0]


def test_scopes_are_resolved_only_where_a_check_has_a_question(tree, monkeypatch):
    """`self._x` can reach no package, so check_D resolves nothing for it."""
    resolved = _counted(monkeypatch, cs, "_Module", lambda tree, *_: _title(tree))
    monkeypatch.setattr(cs, "CHECKS", (("D", cs.check_D),))
    found = _run(tree)
    assert dict(resolved) == {"title: reaches": 1}, resolved
    assert [f for f in found if "submodule models._registry" in f[2]], found


def test_the_parents_environment_is_followed_only_for_a_helper_argument(
    tree, monkeypatch
):
    followed = []
    real = cs._Module._taint
    monkeypatch.setattr(
        cs._Module,
        "_taint",
        lambda self, *args: (followed.append(self.tree), real(self, *args))[1],
    )
    found = _run(tree)
    titles = [_title(t) for t in followed]
    assert titles == ["title: extra"], titles
    assert [f for f in found if f[0] == "X" and "`E` (bound from" in f[2]], found


def test_a_file_changed_between_two_runs_is_read_again(tree):
    script, page = tree / "scripts" / "reaches.py", tree / "docs" / "one.md"

    def judged():
        found = [message for _, _, message in _run(tree)]
        return (
            [m for m in found if "private submodule models._registry" in m],
            [m for m in found if "link anchor '#two'" in m],
        )

    private, anchors = judged()
    assert len(private) == 1, private
    assert not anchors, anchors
    script.write_text(_OWN, encoding="utf-8")
    page.write_text(_FILES["docs/one.md"].replace("Two", "Three"), encoding="utf-8")
    private, anchors = judged()
    assert not private, private
    assert len(anchors) == 1, anchors
    script.write_text(_REACHES, encoding="utf-8")
    page.write_text(_FILES["docs/one.md"], encoding="utf-8")
    private, anchors = judged()
    assert len(private) == 1, private
    assert not anchors, anchors


def test_a_check_called_outside_a_run_shares_nothing(tree, monkeypatch):
    monkeypatch.setattr(cs, "ROOT", str(tree))
    parses = _counted(monkeypatch, ast, "parse", lambda text, *_: text)
    cs.check_D()
    cs.check_D()
    assert parses[_REACHES] == 2, parses
    assert cs._RUN_MEMO is None


def _raise(exc):
    raise exc


@pytest.mark.parametrize(
    "exc", [KeyError("kaboom"), cs.config_loader.ConfigError(None, ["refused"])]
)
def test_the_store_is_dropped_whatever_ends_the_run(tree, monkeypatch, exc):
    inside = []
    monkeypatch.setattr(
        cs,
        "CHECKS",
        (("A", lambda: inside.append(cs._RUN_MEMO)), ("B", lambda: _raise(exc))),
    )
    assert gc.isenabled()
    try:
        cs.run_checks(str(tree), project_checks=False)
    except cs.config_loader.ConfigError:
        assert isinstance(exc, cs.config_loader.ConfigError)
    assert inside[0] is not None, "the checks ran with no store, so nothing is shared"
    assert cs._RUN_MEMO is None
    assert gc.isenabled()


def test_a_projects_own_checks_run_outside_the_store(tree, monkeypatch):
    seen = []
    monkeypatch.setattr(cs, "CHECKS", ())
    monkeypatch.setattr(
        cs,
        "_project_findings",
        lambda: seen.append((cs._RUN_MEMO, gc.isenabled())) or [],
    )
    cs.run_checks(str(tree))
    assert seen == [(None, True)], seen
