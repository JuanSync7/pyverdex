"""
title: Exit line — a child's stderr split at the last line that says how it ended
summary: Splits a child process's error output into its message and the last line that says how it ended, `<prog>: exit <code> <NAME>: <meaning>`. A test uses it to compare a message without allowing for that line, and fails when the line is wrong.

The shape is written here a second time on purpose: if scripts/exit_codes.py or
exit_codes.sh printed another one, this would fail. tests/unit/test_exit_line.py holds
each refusal.
"""

import collections
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "scripts"))

from exit_codes import ExitCode

# A status no member of ExitCode carries, or one a wrapped tool chose.
_OTHER = ("PASSED_THROUGH", "UNLISTED")

# *before* is the stderr text above the last line, *meaning* that line's text.
Ending = collections.namedtuple("Ending", "before prog code name meaning")


def read(stderr):
    """The Ending *stderr* closes with. AssertionError when its last line is
    not one an exit helper prints."""
    lines = stderr.splitlines(keepends=True)
    last = lines[-1] if lines else ""
    prog, ended, rest = last.partition(": exit ")
    how, colon, said = rest.partition(": ")
    status, _, name = how.partition(" ")
    shaped = prog.split() == [prog] and ended and colon and last.endswith("\n")
    assert shaped and status.isascii() and status.isdigit(), (
        "the last stderr line is no exit line: %r" % (stderr[-2000:],)
    )
    code, said = int(status), said[:-1]
    own = {int(m): m.name for m in ExitCode}.get(code)
    assert name == own or (name in _OTHER and code), last
    assert said.strip(), "the exit line says nothing: %r" % last
    return Ending("".join(lines[:-1]), prog, code, name, said)
