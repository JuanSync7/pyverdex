"""
title: Test execution helpers
summary: Parses an authored test, runs it green under pytest and checks it for flakiness, for the generate and integrate apply paths.

Shared test-execution helpers for the apply paths (generate + integrate).

These run an authored test file against the target project — parse it, green-run
it under pytest, and flakiness-check it. No LLM is involved: this is the
deterministic "prove the written test actually works" layer that both the
``generate`` (unit) and ``integrate`` (real-service) apply paths reuse.
"""

from __future__ import annotations

import ast
from pathlib import Path
from typing import Optional

from ..config import Thresholds
from ..tools import adapters
from ..tools.adapters import Runner


def test_path(test_root: Path, subdir: str, module: str, fn: str) -> Path:
    """Deterministic path for a generated test file under ``test_root/subdir``."""
    slug = module.replace(".", "_")
    return test_root / subdir / f"test_{slug}_{fn}.py"


def valid_python(code: str) -> bool:
    """Return True when the code parses as Python, False on a SyntaxError."""
    try:
        ast.parse(code)
        return True
    except SyntaxError:  # noqa: DROP001 -- the answer to "does it parse" is the return value
        return False


def green_run(
    root: Path, test_path: Path, timeout: float = 120.0, runner: Optional[Runner] = None
) -> tuple[bool, str]:
    """Run one test file; return (passed, short_output). rc 0 == green.

    ``root`` (the target project root) is the cwd so the test resolves the
    project's imports and conftest. Delegates to the selected :class:`Runner`
    (pytest by default) — the seam for alternate runners.
    """
    return (runner or adapters.get_runner()).green_run(root, test_path, timeout=timeout)


def flakiness(
    root: Path, test_path: Path, thresholds: Thresholds
) -> tuple[bool, float | None]:
    """Re-run the written test to catch nondeterminism. Returns (is_flaky, fail_rate).

    A test only counts as flaky when the checker actually completed the minimum
    number of runs AND observed a fail-rate at/above the configured threshold. A
    tool error or too-few runs is treated as *not* flaky (advisory), so a good
    test is never rejected merely because the checker could not run. ``root`` is
    the cwd so the reruns resolve the project's imports (same as the green-run).
    """
    try:
        res = adapters.run_flakiness(
            str(test_path), runs=thresholds.flakiness_min_runs, cwd=root
        )
    except Exception:  # noqa: BLE001 - flakiness is advisory; never crash the caller
        return False, None
    if not res.ok or res.data is None:
        return False, None
    fail_rate = res.data.get("fail_rate")
    total = res.data.get("total_runs", 0)
    if not isinstance(fail_rate, (int, float)) or total < thresholds.flakiness_min_runs:
        return False, (
            float(fail_rate) if isinstance(fail_rate, (int, float)) else None
        )
    return fail_rate >= thresholds.flakiness_max_fail_rate, float(fail_rate)


__all__ = ["test_path", "valid_python", "green_run", "flakiness"]
