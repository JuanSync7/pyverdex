"""
title: Child pipe reads — a line or EOF within one deadline
kind: tests
layer: n/a
summary: read_child reads bytes directly from an untouched child pipe until a newline or EOF, with a monotonic deadline covering the whole read. Silence and a partial line time out even while the child or an inheriting descendant keeps the pipe open. It writes nothing.
"""

import os
import select
import time
from typing import BinaryIO, TextIO

__all__ = ["read_child"]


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
