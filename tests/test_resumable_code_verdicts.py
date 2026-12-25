"""
title: Verdict tests — code a test can resume
summary: Checks that a generator or coroutine a test resumed is never reported as not run. Such code can be entered outside a test and continued inside one, so "its first line ran under no test" proves nothing unless every line it can emit is its own.
"""

import ast
from pathlib import Path

from pyverdex.skills import boot, lines
from pyverdex.tools import adapters

_SRC = (
    "def create_app():\n"  # 1
    "    yield 1\n"  # 2  entry, its own
    "    yield (lambda: 2)\n"  # 3  shared with the lambda
    "\n\n"
    "def plain():\n"  # 6
    "    a = 1\n"  # 7
    "    return (lambda: a)\n"  # 8  shared with the lambda
    "\n\n"
    "def own_lines():\n"  # 11
    "    yield 1\n"  # 12
    "    yield 2\n"  # 13
    "\n\n"
    "def f():\n"  # 16
    "    try:\n"  # 17
    "        yield {}['k']\n"  # 18
    "    except KeyError:\n"  # 19
    "        yield 1\n"  # 20  handler entry, its own
    "        yield (lambda: 2)\n"  # 21  shared with the lambda
)


def _fn(tree: ast.Module, name: str) -> ast.FunctionDef:
    return next(
        n for n in tree.body if isinstance(n, ast.FunctionDef) and n.name == name
    )


def test_a_generator_with_a_shared_line_has_no_entry_to_prove_it_did_not_run():
    tree = ast.parse(_SRC)
    anchors = lines.ModuleCode(_SRC).function_anchors(_fn(tree, "create_app"))
    assert anchors.lines == frozenset({2})
    assert anchors.entry is None
    # entered outside a test, resumed by one on the shared line: unknown
    assert lines.judge(anchors, {3: {"test_mod.test_resume"}}) == (None, [])
    # a test on its own line still proves it ran
    assert lines.judge(anchors, {2: {"test_mod.test_x"}}) == (True, ["test_mod.test_x"])


def test_a_plain_function_with_a_shared_line_keeps_its_entry():
    """A plain function cannot be resumed: nothing in it runs unless its
    first line did, so the measured zero stays."""
    tree = ast.parse(_SRC)
    anchors = lines.ModuleCode(_SRC).function_anchors(_fn(tree, "plain"))
    assert anchors.entry == 7
    assert lines.judge(anchors, {}) == (False, [])


def test_a_generator_whose_lines_are_all_its_own_keeps_its_entry():
    tree = ast.parse(_SRC)
    anchors = lines.ModuleCode(_SRC).function_anchors(_fn(tree, "own_lines"))
    assert anchors.lines == frozenset({12, 13}) and anchors.entry == 12
    assert lines.judge(anchors, {}) == (False, [])


def test_a_handler_in_a_generator_with_a_shared_line_has_no_entry():
    tree = ast.parse(_SRC)
    fn = _fn(tree, "f")
    handler = next(n for n in ast.walk(fn) if isinstance(n, ast.ExceptHandler))
    anchors = lines.ModuleCode(_SRC).handler_anchors(fn, handler)
    assert anchors.lines == frozenset({20})
    assert anchors.entry is None


def test_a_factory_resumed_by_a_test_is_not_reported_as_never_run(tmp_path):
    pkg = tmp_path / "src" / "svc"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    # line 2 is the factory's own and runs when the test module is imported;
    # the test resumes it from one shared line to the next
    (pkg / "mod.py").write_text(
        "def create_app():\n"
        "    cfg = 1\n"
        "    yield (lambda: cfg)\n"
        "    yield (lambda: 2)\n",
        encoding="utf-8",
    )
    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "test_mod.py").write_text(
        "from svc.mod import create_app\n\n"
        "GEN = create_app()\nFIRST = next(GEN)\n\n\n"
        "def test_resume():\n    assert next(GEN)() == 2\n",
        encoding="utf-8",
    )
    (tmp_path / "pytest.ini").write_text(
        "[pytest]\npythonpath = src\n", encoding="utf-8"
    )
    adapters.collect_coverage(
        tmp_path, tmp_path / "src", tmp_path / "tests", dynamic_contexts=True
    )

    report = boot.boot_report(tmp_path, Path(tmp_path / "src"))

    (factory,) = report["factories"]
    assert factory["function_name"] == "create_app"
    assert factory["executed"] is None  # unknown, never a measured "did not run"
    assert report["executed"] == 0 and report["unmeasurable"] == 1
