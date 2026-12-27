"""
title: Static coverage label tests
summary: Checks that the target's own static coverage label is told apart from a test's label by what the recorded data holds, and that a label written as an environment reference is compared in its expanded form, so a static label is never credited as a test and a test is never dropped as a static label.
"""

from pathlib import Path

import coverage
import pytest

from pyverdex import procenv
from pyverdex.skills import boot, contexts
from pyverdex.tools import adapters
from scratch_cwd import (
    scratch_cwd,  # noqa: F401 -- autouse: this file's tests run from a scratch working folder
)


@pytest.fixture(autouse=True)
def _no_declared_names_left_behind():
    """Some tests here declare pass-through names; none may reach the next."""
    yield
    procenv.declare_passthrough([])


_SRC = "def create_app():\n    return {}\n\n\ndef other():\n    return 1\n"
_TEST = (
    "from svc.mod import create_app\n\n\n"
    "def test_boot():\n    assert create_app() == {}\n"
)


def _project(tmp_path: Path) -> Path:
    pkg = tmp_path / "src" / "svc"
    pkg.mkdir(parents=True)
    (pkg / "__init__.py").write_text("", encoding="utf-8")
    (pkg / "mod.py").write_text(_SRC, encoding="utf-8")
    tests = tmp_path / "tests"
    tests.mkdir()
    (tests / "test_mod.py").write_text(_TEST, encoding="utf-8")
    (tmp_path / "pytest.ini").write_text(
        "[pytest]\npythonpath = src\n", encoding="utf-8"
    )
    return tmp_path


def _labels(root: Path) -> set[str]:
    data = coverage.CoverageData(basename=str(root / ".coverage"))
    data.read()
    return set(data.measured_contexts())


def _tests_seen(root: Path) -> set[str]:
    by_module = contexts.read_test_contexts(root, root / "src") or {}
    return {t for lines in by_module.values() for ts in lines.values() for t in ts}


def test_a_static_label_spelled_like_the_test_does_not_remove_the_test(tmp_path):
    """The engine's own per-test run leaves the target's static label out, so
    a label equal to it in that data is the test, not the static label."""
    root = _project(tmp_path)
    adapters.collect_coverage(root, root / "src", root / "tests", dynamic_contexts=True)
    (label,) = _tests_seen(root)
    (root / ".coveragerc").write_text(f"[run]\ncontext = {label}\n", encoding="utf-8")

    adapters.collect_coverage(root, root / "src", root / "tests", dynamic_contexts=True)

    # control: the per-test data carries the engine's mark, not the target's label
    assert adapters.PER_TEST_MARK + "|" + label in _labels(root)
    assert _tests_seen(root) == {label}
    report = boot.boot_report(root, root / "src")
    assert report["have_coverage"] is True and report["executed"] == 1


def test_a_static_label_from_the_environment_is_not_credited_as_a_test(
    tmp_path, monkeypatch
):
    """Per-test contexts off, and the target writes its static label as an
    environment reference: the data holds the expanded value, so the label
    has to be compared expanded."""
    root = _project(tmp_path)
    monkeypatch.setenv("PYVERDEX_TEST_RUN_LABEL", "nightly")
    procenv.declare_passthrough(["PYVERDEX_TEST_RUN_LABEL"])
    (root / ".coveragerc").write_text(
        "[run]\ncontext = ${PYVERDEX_TEST_RUN_LABEL}\n", encoding="utf-8"
    )

    adapters.collect_coverage(
        root, root / "src", root / "tests", dynamic_contexts=False
    )

    assert _labels(root) == {"nightly"}  # control: the expanded label is recorded
    assert adapters.target_static_context(root) == "nightly"
    assert contexts.read_test_contexts(root, root / "src") is None
    report = boot.boot_report(root, root / "src")
    assert report["have_coverage"] is False and report["executed"] is None


def test_an_environment_reference_the_run_did_not_receive_expands_to_nothing(
    tmp_path, monkeypatch
):
    """The label is expanded against what the test run's process receives: a
    variable the operator did not declare is absent there, whatever the
    engine's own environment holds."""
    monkeypatch.setenv("PYVERDEX_TEST_RUN_LABEL", "nightly")
    procenv.declare_passthrough([])
    (tmp_path / ".coveragerc").write_text(
        "[run]\ncontext = ${PYVERDEX_TEST_RUN_LABEL}\n", encoding="utf-8"
    )
    assert adapters.target_static_context(tmp_path) == ""


def test_combined_data_with_both_labels_does_not_credit_the_static_one(tmp_path):
    """Data combined from a run with the static label and a run without it
    holds both the static label and the empty one. The static label is still
    no test."""
    root = _project(tmp_path)
    (root / ".coveragerc").write_text("[run]\ncontext = ci\n", encoding="utf-8")
    mod = str((root / "src" / "svc" / "mod.py").resolve())
    data = coverage.CoverageData(basename=str(root / ".coverage"))
    data.set_context("ci")
    data.add_lines({mod: [1, 2, 5]})
    data.set_context("")
    data.add_lines({mod: [6]})
    data.write()

    assert _labels(root) == {"ci", ""}  # control
    assert contexts.read_test_contexts(root, root / "src") is None
    report = boot.boot_report(root, root / "src")
    assert report["have_coverage"] is False and report["executed"] is None


def test_the_per_test_run_marks_its_own_data(tmp_path):
    """The engine's per-test run stamps its own static label, so what it
    recorded is known from the data itself and not guessed from its shape."""
    root = _project(tmp_path)
    adapters.collect_coverage(root, root / "src", root / "tests", dynamic_contexts=True)
    labels = _labels(root)
    assert adapters.PER_TEST_MARK in labels
    assert adapters.PER_TEST_MARK + "|test_mod.test_boot" in labels
    assert "" not in labels
    assert _tests_seen(root) == {"test_mod.test_boot"}


def test_an_expanded_label_keeps_the_spaces_coverage_keeps(tmp_path, monkeypatch):
    monkeypatch.setenv("PYVERDEX_TEST_RUN_LABEL", " ci ")
    procenv.declare_passthrough(["PYVERDEX_TEST_RUN_LABEL"])
    (tmp_path / ".coveragerc").write_text(
        "[run]\ncontext = ${PYVERDEX_TEST_RUN_LABEL}\n", encoding="utf-8"
    )
    assert adapters.target_static_context(tmp_path) == " ci "


def test_a_target_label_that_starts_with_the_engines_mark_is_not_measured(tmp_path):
    """A target may by chance or on purpose label its runs with the engine's
    own mark. Its data cannot then be told from the engine's per-test data, so
    nothing is attributed."""
    root = _project(tmp_path)
    label = adapters.PER_TEST_MARK + "|ci"
    (root / ".coveragerc").write_text(f"[run]\ncontext = {label}\n", encoding="utf-8")
    adapters.collect_coverage(
        root, root / "src", root / "tests", dynamic_contexts=False
    )

    assert _labels(root) == {label}  # control
    assert contexts.read_test_contexts(root, root / "src") is None
    report = boot.boot_report(root, root / "src")
    assert report["have_coverage"] is False and report["executed"] is None
