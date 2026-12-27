"""
title: Per-test coverage contexts
summary: Reads which test executed each line from the coverage data and joins that onto detected boundaries to attribute tests to them.

Per-test coverage contexts + boundary test-attribution (Phase H).

Phase G could only credit a boundary with tests the *engine* wrote; every
hand-written test was invisible to the system dimension. coverage.py **dynamic
contexts** close that gap: with ``[run] dynamic_context = test_function`` on
the audit coverage run (``adapters.collect_coverage(dynamic_contexts=True)``),
the ``.coverage`` DB records *which test executed each line*. This module
reads the attribution back and joins it onto detected boundaries:

- :func:`read_test_contexts` — ``{module: {line: {test labels}}}`` straight
  from ``CoverageData.contexts_by_lineno``; ``None`` when the DB is missing or
  names no test (drives graceful fallback to Phase G behaviour).
- :func:`function_spans` — every function/method's line span(s) via a
  stdlib-ast pass (boundary records only carry a start line, and branch_map
  presence isn't guaranteed).
- :func:`boundary_test_attribution` — boundary span ∩ contexts → the tests
  covering each boundary.
- :func:`test_attribution` — the JSON-serializable orchestrator for
  ``state["test_attribution"]``.

Context-label facts (pinned by the Phase H spike, tests/test_phase_h): a label
is the test module's import name plus the test function —
``tests_pkg.test_api.test_ok`` for package test dirs, ``test_api.test_ok`` for
bare ones — so joins key on the label's *last two segments*. Parametrized
variants collapse into one label; lines executed at import time carry the
empty label ``""`` (excluded here).
"""

from __future__ import annotations

import ast
import logging
from pathlib import Path
from typing import Any, Optional

from ..tools import adapters
from ._edges import _module_name
from ._lines import read_source
from ._skips import Skipped, note

_log = logging.getLogger(__name__)


def named_test(label: str, static: str) -> str:
    """The part of a coverage context label that names a test; ``""`` when
    none does.

    A static label (the target's ``[run] context = ci``) is stamped on every
    line of a run and names no test, whatever it is spelled like; with a
    per-test label too, coverage joins them as ``ci|test_api.test_boot``. So
    the target's static label is taken off by value and what is left is the
    test. Judging by spelling instead would credit a static ``ci.test`` and
    drop a test the target collects under its own naming rule."""
    if static and label == static:
        return ""
    if static and label.startswith(static + "|"):
        return label[len(static) + 1 :]
    if static == adapters.PER_TEST_MARK:
        return ""  # the engine's own data: a test always follows the mark
    return label


def read_test_contexts(
    project_root: Path,
    source_root: Path,
) -> Optional[dict[str, dict[int, set[str]]]]:
    """``{module: {line: {test labels}}}`` from ``.coverage``; ``None`` when
    the DB is absent, unreadable, empty, or holds no per-test contexts."""
    try:
        import coverage as coverage_lib
    except ImportError:  # pragma: no cover - coverage is a hard dep  # noqa: DROP001 -- None is this function's documented "no data" answer, which the audit logs as unavailable
        return None
    data_path = Path(project_root) / ".coverage"
    if not data_path.exists():
        return None
    cov = coverage_lib.Coverage(data_file=str(data_path))
    try:
        cov.load()
    except Exception:  # noqa: BLE001 - any failure to load is "no data"
        # Broad on purpose: besides its own error type, coverage lets through
        # ValueError and TypeError (a damaged setting) and ImportError (a
        # configured plugin that is not installed).
        return None
    data = cov.get_data()
    if not data.measured_files():
        return None
    # A DB with no test label (toggle off / old run) holds only "" and, when
    # the target sets one, its static label — that is "no attribution
    # available", not "no test covered anything" and not "a test ran it".
    mark = adapters.PER_TEST_MARK
    target_static = adapters.target_static_context(Path(project_root))
    if target_static.startswith(mark):
        # The target labels its own runs with the engine's mark, so its data
        # cannot be told from the engine's per-test data: nothing is credited.
        _log.warning(
            "%s: the target's static coverage label %r starts with the "
            "engine's own mark, so no test attribution is read",
            project_root,
            target_static,
        )
        return None
    if any(c == mark or c.startswith(mark + "|") for c in data.measured_contexts()):
        # The engine's own per-test run recorded this: it stamps its mark in
        # place of the target's static label, so a test is exactly a label
        # that follows the mark. Anything else in the data came from another
        # run that was combined in, and names no test of this one.
        static = mark
    else:
        static = target_static
    if not any(named_test(c, static) for c in data.measured_contexts()):
        return None
    src = Path(source_root).resolve()
    result: dict[str, dict[int, set[str]]] = {}
    for fpath in data.measured_files():
        p = Path(fpath)
        try:
            resolved = p.resolve()
            if not resolved.is_relative_to(src):
                continue
        except OSError:  # noqa: DROP001 -- a measured path that no longer resolves cannot be under the source root, so it has no line to attribute
            continue
        by_line: dict[int, set[str]] = {}
        for line, ctxs in data.contexts_by_lineno(fpath).items():
            # drop what no test ran: import-time "" and static-only labels
            labelled = {t for t in (named_test(c, static) for c in ctxs) if t}
            if labelled:
                by_line[line] = labelled
        if by_line:
            result[_module_name(resolved, src)] = by_line
    return result or None


def measured_modules(project_root: Path, source_root: Path) -> Optional[set[str]]:
    """Modules the ``.coverage`` DB holds data for; ``None`` when the DB
    is absent, unreadable or empty.

    A module the target leaves out of measurement (``omit``) is not in the
    set, so "no test ran it" cannot be claimed for it. One no test imported
    still is: the run is given ``--source``, and coverage records such files
    as measured with nothing executed."""
    try:
        import coverage as coverage_lib
    except ImportError:  # pragma: no cover - coverage is a hard dep  # noqa: DROP001 -- None is this function's documented "no data" answer
        return None
    data_path = Path(project_root) / ".coverage"
    if not data_path.exists():
        return None
    cov = coverage_lib.Coverage(data_file=str(data_path))
    try:
        cov.load()
    except Exception:  # noqa: BLE001 -- any failure to load is "no data", as in read_test_contexts
        return None
    src = Path(source_root).resolve()
    modules: set[str] = set()
    for fpath in cov.get_data().measured_files():
        try:
            resolved = Path(fpath).resolve()
            if resolved.is_relative_to(src):
                modules.add(_module_name(resolved, src))
        except OSError:  # noqa: DROP001 -- a measured path that no longer resolves cannot be under the source root
            continue
    return modules or None


def recorded_lines(
    project_root: Path, source_root: Path
) -> Optional[dict[str, set[int]]]:
    """``{module: {line}}`` of every line number ``.coverage`` recorded,
    under any label; ``None`` when the DB is absent, unreadable or empty.

    These are the numbers as recorded. Coverage's statement view folds the
    later lines of a statement that spans lines into its first, so it can
    lack a line that did run, and "this line never ran" cannot be read off
    it."""
    try:
        import coverage as coverage_lib
    except ImportError:  # pragma: no cover - coverage is a hard dep  # noqa: DROP001 -- None is this function's documented "no data" answer
        return None
    data_path = Path(project_root) / ".coverage"
    if not data_path.exists():
        return None
    cov = coverage_lib.Coverage(data_file=str(data_path))
    try:
        cov.load()
    except Exception:  # noqa: BLE001 -- any failure to load is "no data", as in read_test_contexts
        return None
    data = cov.get_data()
    src = Path(source_root).resolve()
    result: dict[str, set[int]] = {}
    for fpath in data.measured_files():
        try:
            resolved = Path(fpath).resolve()
            if not resolved.is_relative_to(src):
                continue
        except OSError:  # noqa: DROP001 -- a measured path that no longer resolves cannot be under the source root
            continue
        try:
            recorded = data.lines(fpath)
        except coverage_lib.CoverageException as exc:
            # The file opened and listed its modules, then failed on a line
            # query. Part of an answer would read as "these lines never ran".
            _log.warning("coverage data could not be queried: %s", exc)
            return None
        result.setdefault(_module_name(resolved, src), set()).update(recorded or ())
    return result or None


def function_spans(
    source_root: Path, *, skipped: Optional[Skipped] = None
) -> dict[tuple[str, str], list[tuple[int, int]]]:
    """``{(module, function_name): [(line_start, line_end), ...]}`` for every
    function *and method* in the source tree.

    Methods key by bare name to match boundary_classifier's ``function_name``;
    a name defined twice in one module keeps *both* spans (attribution then
    unions over them — the same (module, fn) ambiguity Phase G's join already
    has, never a merged interval that would swallow unrelated lines).
    """
    spans: dict[tuple[str, str], list[tuple[int, int]]] = {}
    root = Path(source_root)
    for py in sorted(root.rglob("*.py")):
        try:
            tree = ast.parse(read_source(py), filename=str(py))
        except (SyntaxError, OSError, ValueError) as exc:
            note(skipped, py, "test attribution", exc)
            continue
        mod = _module_name(py, root)
        for node in ast.walk(tree):
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                end = getattr(node, "end_lineno", None) or node.lineno
                spans.setdefault((mod, node.name), []).append((node.lineno, end))
    return spans


def boundary_test_attribution(
    boundaries: list[dict[str, Any]],
    contexts: dict[str, dict[int, set[str]]],
    spans: dict[tuple[str, str], list[tuple[int, int]]],
) -> dict[tuple[str, str], list[str]]:
    """``{(module, function_name): sorted covering test labels}`` — a test
    covers a boundary when it executed any line inside the boundary's span."""
    out: dict[tuple[str, str], list[str]] = {}
    for b in boundaries:
        key = (str(b.get("module", "")), str(b.get("function_name", "")))
        if key in out:  # boundary listed twice -> one attribution entry
            continue
        tests: set[str] = set()
        mod_lines = contexts.get(key[0], {})
        for start, end in spans.get(key, []):
            for line, ctxs in mod_lines.items():
                if start <= line <= end:
                    tests.update(ctxs)
        out[key] = sorted(tests)
    return out


def test_attribution(
    project_root: Path,
    source_root: Path,
    boundaries: Optional[list[dict[str, Any]]],
) -> dict[str, Any]:
    """JSON-serializable payload for ``state["test_attribution"]``.

    Degrades to ``{"have_contexts": False, ...}`` when the ``.coverage`` DB is
    absent or context-free (toggle off, old DB, failed run) — callers fall
    back to Phase G behaviour, never to fake zeros.
    """
    contexts = read_test_contexts(Path(project_root), Path(source_root))
    if contexts is None:
        return {"have_contexts": False, "boundaries": [], "tests_seen": 0}
    all_tests: set[str] = set()
    for by_line in contexts.values():
        for ctxs in by_line.values():
            all_tests.update(ctxs)
    skipped: Skipped = []
    attrib = boundary_test_attribution(
        boundaries or [], contexts, function_spans(Path(source_root), skipped=skipped)
    )
    records = [
        {"module": m, "function_name": f, "covering_tests": tests}
        for (m, f), tests in sorted(attrib.items())
    ]
    return {
        "have_contexts": True,
        "boundaries": records,
        "tests_seen": len(all_tests),
        "skipped_files": skipped,
    }


__all__ = [
    "named_test",
    "read_test_contexts",
    "measured_modules",
    "recorded_lines",
    "function_spans",
    "boundary_test_attribution",
    "test_attribution",
]
