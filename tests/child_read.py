"""
title: Child process deadlines — the configured timeout, and a pipe read held to one
kind: tests
layer: n/a
summary: Reads a child process's output with a time limit, so a test cannot hang on a child that stays silent or prints half a line. The limit is config/project.json `tests.child_timeout_seconds`.

The limit covers the whole read. It holds even when a descendant of the child keeps the
pipe open. The pipe must not have been read before, because the bytes are taken from it
directly.
"""

import os
import select
import sys
import time
from pathlib import Path
from typing import BinaryIO, TextIO

_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(_ROOT / "scripts"))

import config_loader  # noqa: E402

__all__ = ["child_timeout", "read_child"]

_TIMEOUT_KEY = ("tests", "child_timeout_seconds")


def child_timeout() -> int:
    """The seconds config/project.json `tests.child_timeout_seconds` lets a
    child this suite starts run."""
    seconds: int = config_loader.resolve(
        config_loader.read(str(_ROOT)),
        config_loader.rows(_TIMEOUT_KEY),
        config_loader.CONFIG_FILE,
    )[_TIMEOUT_KEY]
    return seconds


def read_child(
    stream: BinaryIO | TextIO, timeout: float, *, line: bool = False
) -> bytes:
    """Read an untouched pipe through newline (*line*) or EOF before *timeout*.

    Use the descriptor rather than buffered readline: readiness promises bytes,
    not a complete line, and a text wrapper can hide bytes from select.
    """
    deadline = time.monotonic() + timeout
    fd = stream.fileno()
    chunks: list[bytes] = []
    while True:
        remaining = deadline - time.monotonic()
        if remaining <= 0 or not select.select([fd], [], [], remaining)[0]:
            raise TimeoutError("child pipe did not finish within %ss" % timeout)
        chunk = os.read(fd, 1 if line else 65536)
        if not chunk:
            return b"".join(chunks)
        chunks.append(chunk)
        if line and chunk == b"\n":
            return b"".join(chunks)
