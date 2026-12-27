"""
title: The composition root runs pyverdex
kind: tests
layer: n/a
summary: `make run` runs src/app, and src/app must start the pyverdex command line, not the template's example. With no argument it lists the commands and exits 0; an argument reaches the command line unchanged.
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

from scratch_cwd import (
    scratch_cwd,  # noqa: F401 -- autouse: this file's tests run from a scratch working folder
)

_ROOT = Path(__file__).resolve().parents[1]


def _run_app(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(  # noqa: S603 - a fixed argv, never a shell string
        [sys.executable, str(_ROOT / "scripts" / "run_app.py"), *args],
        cwd=str(_ROOT),
        env={"PATH": "/usr/bin:/bin", "COLUMNS": "200", "NO_COLOR": "1"},
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


def test_the_composition_root_lists_the_pyverdex_commands() -> None:
    result = _run_app()
    assert result.returncode == 0, result.stderr
    for command in ("run", "resume", "serve", "version"):
        assert command in result.stdout


def test_an_argument_reaches_the_pyverdex_command_line() -> None:
    result = _run_app("version")
    assert result.returncode == 0, result.stderr
    assert result.stdout.startswith("pyverdex ")
