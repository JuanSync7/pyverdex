#!/usr/bin/env python3
"""
title: check_python_version — fail early on a too-old interpreter
summary: Stops with a clear message when the selected `python3` is older than pyproject.toml `requires-python`, before pytest or an import fails on syntax the old interpreter cannot read.

Without a TOML reader it falls back to reading literal lines. It uses the highest
lower bound and never goes below 3.10.

The minimum is declared once, in pyproject.toml. This file has no f-strings and no
annotations on purpose, so an old interpreter reaches the message and does not crash
on the syntax of the guard meant to help it.
"""

import os
import sys

from exit_codes import ExitCode, finish, report
from optional_import import required_min as declared_min

_FALLBACK = (3, 10)


def required_min(root):
    """Apply the guard's 3.10 minimum to the shared declared-floor reader."""
    return max(_FALLBACK, declared_min(root) or _FALLBACK)


def fault(root):
    """What `report` says failed and on which interpreter when this one is below
    the floor, or None when it meets it."""
    minimum = required_min(root)
    current = sys.version_info[:2]
    if current >= minimum:
        return None
    return (
        "check_python_version: this project requires Python >=%d.%d" % minimum,
        "%s is %d.%d" % (sys.executable, current[0], current[1]),
    )


def main():
    root = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
    old = fault(root)
    if old is not None:
        return report(
            ExitCode.FAILED,
            old[0],
            old[1],
            "point PY at a newer interpreter, e.g. `make PY=python3.11 test`, "
            "or create .venv (make picks up .venv/bin/python by itself)",
        )
    minimum = required_min(root)
    current = sys.version_info[:2]
    sys.stdout.write(
        "check_python_version: %s (%d.%d) satisfies >=%d.%d\n"
        % (sys.executable, current[0], current[1], minimum[0], minimum[1])
    )
    return ExitCode.OK


if __name__ == "__main__":
    finish(main())
