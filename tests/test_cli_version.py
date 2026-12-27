"""
title: CLI version command tests
summary: Checks that the version command prints a fallback instead of failing when the installed package's metadata cannot be read.
"""

from __future__ import annotations

import importlib.metadata

import pytest

from pyverdex import cli
from scratch_cwd import (
    scratch_cwd,  # noqa: F401 -- autouse: this file's tests run from a scratch working folder
)


@pytest.mark.parametrize(
    "error",
    [
        importlib.metadata.PackageNotFoundError("pyverdex"),
        UnicodeDecodeError("utf-8", b"\xff", 0, 1, "invalid start byte"),
    ],
)
def test_version_falls_back_when_metadata_cannot_be_read(
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    error: Exception,
) -> None:
    def broken(_name: str) -> str:
        raise error

    monkeypatch.setattr(importlib.metadata, "version", broken)
    cli.version()
    assert "pyverdex (dev)" in capsys.readouterr().out
