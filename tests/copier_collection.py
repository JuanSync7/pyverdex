"""
title: Copier collection probe — observe imports with copier unavailable
summary: A child pytest collector hides copier from spec lookups so imports fail naturally, records its importing test module and collection outcome as JSON, and leaves the verdict to its parent.
"""

import importlib.abc
import json
import sys
from pathlib import Path
from types import FrameType
from typing import Any

import pytest
from exit_codes import PassedThrough, passthrough

import optional_deps

PREFIX = "KEEL_COPIER_COLLECTION="


class CopierProbe(importlib.abc.MetaPathFinder):
    """Record copier lookups and pytest's collection reports without supplying a spec."""

    def __init__(self, root: Path) -> None:
        self.root = root
        self.attempts: list[tuple[str, str]] = []
        self.reports: list[tuple[str, str, str]] = []
        self.tests: list[tuple[str, str]] = []

    def find_spec(self, fullname: str, path: Any = None, target: Any = None) -> None:
        if fullname != "copier" and not fullname.startswith("copier."):
            return
        # Walk the real import stack, so the importer is named whatever syntax
        # the import used.
        frame: FrameType | None = sys._getframe()
        importer = "<unknown>"
        while frame is not None:
            source = Path(frame.f_code.co_filename).resolve()
            if source.name.startswith("test_") and source.is_relative_to(self.root):
                importer = source.relative_to(self.root).as_posix()
                break
            frame = frame.f_back
        self.attempts.append((importer, fullname))

    def pytest_collectreport(self, report: pytest.CollectReport) -> None:
        self.reports.append((report.nodeid, report.outcome, str(report.longrepr)))

    def pytest_runtest_logreport(self, report: pytest.TestReport) -> None:
        if report.when == "call":
            self.tests.append((report.nodeid, report.outcome))

    def pytest_sessionfinish(self) -> None:
        sys.stdout.write(
            "\n"
            + PREFIX
            + json.dumps(
                {
                    "attempts": self.attempts,
                    "reports": self.reports,
                    "tests": self.tests,
                },
                sort_keys=True,
            )
            + "\n"
        )


class WithoutCopierFinder(importlib.abc.MetaPathFinder):
    """Delegate every lookup except copier and its submodules."""

    def __init__(self, finder: Any) -> None:
        self.finder = finder

    def find_spec(self, fullname: str, path: Any = None, target: Any = None) -> Any:
        if fullname == "copier" or fullname.startswith("copier."):
            return None
        return self.finder.find_spec(fullname, path, target)


def collect(root: str, paths: list[str], *, run_tests: bool = False) -> PassedThrough:
    """Collect paths with no required extras and emit the observed inventory."""
    assert not any(
        name == "copier" or name.startswith("copier.") for name in sys.modules
    )
    # The probe models a clone that requested no optional surfaces, including
    # transports that the checkout's normal configuration declares required.
    optional_deps.required_extras = lambda loaded=None: set()
    probe = CopierProbe(Path(root).resolve())
    # No finder supplies copier's spec, so both imports and absence checks see
    # a missing package even when this interpreter has copier installed.
    sys.meta_path[:] = [
        probe,
        *(WithoutCopierFinder(finder) for finder in sys.meta_path),
    ]
    return passthrough(
        int(
            pytest.main(
                [
                    *([] if run_tests else ["--collect-only"]),
                    "-qq",
                    "-p",
                    "no:cacheprovider",
                    "-o",
                    "addopts=",
                    *paths,
                ],
                plugins=[probe],
            )
        )
    )
