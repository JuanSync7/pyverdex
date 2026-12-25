"""
title: Unit — child pipe deadlines include silence and partial output
kind: tests
layer: n/a
summary: Silent and partial-line children time out, completed lines return without waiting for EOF, and complete byte and text pipes return their content at EOF.
"""

import subprocess
import sys

import pytest
from scripts.child_env import build_child_env

from child_read import read_child

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("line", [False, True])
@pytest.mark.parametrize("partial", [False, True])
def test_silence_and_incomplete_output_obey_the_deadline(line, partial):
    body = "import os, time\n"
    if partial:
        body += "os.write(1, b'partial')\n"
    body += "time.sleep(60)\n"
    with subprocess.Popen(
        [sys.executable, "-c", body], stdout=subprocess.PIPE, env=build_child_env()
    ) as child:
        try:
            with pytest.raises(TimeoutError, match="child pipe"):
                read_child(child.stdout, 0.1, line=line)
        finally:
            child.kill()
            child.wait(timeout=5)


@pytest.mark.parametrize("text", [False, True])
def test_lines_do_not_lose_buffered_bytes_and_eof_returns_the_remainder(text):
    with subprocess.Popen(
        [sys.executable, "-c", "import os; os.write(1, b'one\\ntwo\\ntail')"],
        stdout=subprocess.PIPE,
        text=text,
        env=build_child_env(),
    ) as child:
        try:
            assert read_child(child.stdout, 5, line=True) == b"one\n"
            assert read_child(child.stdout, 5, line=True) == b"two\n"
            assert read_child(child.stdout, 5) == b"tail"
        finally:
            child.wait(timeout=5)


def test_a_complete_line_returns_while_the_child_keeps_the_pipe_open():
    with subprocess.Popen(
        [
            sys.executable,
            "-c",
            "import os, time; os.write(1, b'ready\\n'); time.sleep(60)",
        ],
        stdout=subprocess.PIPE,
        env=build_child_env(),
    ) as child:
        try:
            assert read_child(child.stdout, 5, line=True) == b"ready\n"
            assert child.poll() is None
        finally:
            child.kill()
            child.wait(timeout=5)
