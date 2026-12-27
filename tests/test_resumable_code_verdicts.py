"""
title: Verdict tests — code a test can resume
summary: Checks that a generator or coroutine a test resumed is never reported as not run. Such code can be entered outside a test and continued inside one, so "its first line ran under no test" proves nothing unless every line it can emit is its own.
"""

import ast
from pathlib import Path

from pyverdex.skills import boot, lines
from pyverdex.tools import adapters
from scratch_cwd import (
    scratch_cwd,  # noqa: F401 -- autouse: this file's tests run from a scratch working folder
)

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


def test_a_generator_entered_outside_a_test_is_unknown_not_a_zero():
    tree = ast.parse(_SRC)
    anchors = lines.ModuleCode(_SRC).function_anchors(_fn(tree, "create_app"))
    assert anchors.lines == frozenset({2}) and anchors.entry == 2
    assert anchors.resumable is True
    # entered outside a test, continued by one on the shared line: unknown
    assert lines.judge(anchors, {3: {"test_mod.test_resume"}}, {2, 3}) == (None, [])
    # a test on its own line still proves it ran
    assert lines.judge(anchors, {2: {"test_mod.test_x"}}, {2}) == (
        True,
        ["test_mod.test_x"],
    )


def test_a_generator_nothing_ever_entered_is_a_measured_zero():
    """Its first line ran under no label at all, so there was nothing a test
    could have continued."""
    tree = ast.parse(_SRC)
    anchors = lines.ModuleCode(_SRC).function_anchors(_fn(tree, "create_app"))
    assert lines.judge(anchors, {}, set()) == (False, [])


def test_a_generator_is_unknown_when_what_ran_is_not_given():
    tree = ast.parse(_SRC)
    anchors = lines.ModuleCode(_SRC).function_anchors(_fn(tree, "own_lines"))
    assert lines.judge(anchors, {}) == (None, [])


def test_two_yields_on_one_line_continued_by_a_test_are_unknown():
    """Continuing from the first yield to the second raises no line event, so
    the test leaves no trace: the line ran outside a test and that is all the
    data can say."""
    src = "def g():\n    yield 1; yield 2\n"
    anchors = lines.ModuleCode(src).function_anchors(_fn(ast.parse(src), "g"))
    assert anchors.entry == 2 and anchors.resumable is True
    assert lines.judge(anchors, {}, {2}) == (None, [])


def test_a_coroutine_is_resumable_and_a_plain_function_is_not():
    src = "async def a():\n    return 1\n\n\ndef b():\n    return 1\n"
    code = lines.ModuleCode(src)
    tree = ast.parse(src)
    a = next(n for n in tree.body if isinstance(n, ast.AsyncFunctionDef))
    assert code.function_anchors(a).resumable is True
    assert code.function_anchors(_fn(tree, "b")).resumable is False


def test_a_plain_function_that_ran_only_outside_tests_is_a_measured_zero():
    """A plain function cannot be continued: no test ran its first line, so
    no test ran it."""
    tree = ast.parse(_SRC)
    anchors = lines.ModuleCode(_SRC).function_anchors(_fn(tree, "plain"))
    assert anchors.entry == 7 and anchors.resumable is False
    assert lines.judge(anchors, {}, {7, 8}) == (False, [])
    assert lines.judge(anchors, {}) == (False, [])


def test_a_handler_in_a_generator_entered_outside_a_test_is_unknown():
    tree = ast.parse(_SRC)
    fn = _fn(tree, "f")
    handler = next(n for n in ast.walk(fn) if isinstance(n, ast.ExceptHandler))
    anchors = lines.ModuleCode(_SRC).handler_anchors(fn, handler)
    assert anchors.lines == frozenset({20}) and anchors.entry == 20
    assert anchors.resumable is True
    assert lines.judge(anchors, {}, {20}) == (None, [])
    assert lines.judge(anchors, {}, set()) == (False, [])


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


def test_an_async_factory_no_one_awaited_is_still_a_measured_zero(tmp_path):
    pkg = tmp_path / "src" / "svc"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "mod.py").write_text(
        "async def create_app():\n    return {}\n\n\ndef other():\n    return 1\n",
        encoding="utf-8",
    )
    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "test_mod.py").write_text(
        "from svc.mod import other\n\n\ndef test_other():\n    assert other() == 1\n",
        encoding="utf-8",
    )
    (tmp_path / "pytest.ini").write_text(
        "[pytest]\npythonpath = src\n", encoding="utf-8"
    )
    adapters.collect_coverage(
        tmp_path, tmp_path / "src", tmp_path / "tests", dynamic_contexts=True
    )

    report = boot.boot_report(tmp_path, tmp_path / "src")

    (factory,) = report["factories"]
    assert factory["executed"] is False
    assert report["executed"] == 0 and report["unmeasurable"] == 0


def test_an_entry_on_a_continuation_line_is_still_seen_as_entered(tmp_path):
    """The factory's first line event is on the second line of a statement
    that spans lines. Coverage's statement view folds that line into the
    statement's first; the verdict has to use the lines as recorded."""
    pkg = tmp_path / "src" / "svc"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "mod.py").write_text(
        "def create_app():\n"
        "    cfg = (\n"
        "        1\n"
        "    )\n"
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

    report = boot.boot_report(tmp_path, tmp_path / "src")

    (factory,) = report["factories"]
    assert factory["entry_line"] == 3  # control: the entry is the continuation line
    assert factory["executed"] is None
