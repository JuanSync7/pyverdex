"""
title: exit_codes — the closed list of exit codes and the one place a process ends
kind: script
layer: n/a
summary: The closed list of exit codes, what each one means, and the one way a script ends: `finish(main())`. Every run ends with one stderr line that names its code; a failure also says what failed, on which input and what to do next.
effect: read-only

`report` gives a failure its three parts, `passthrough` marks a wrapped tool's own
status, and `fail` is for code that is not `main`. stdout is never written. An exit
`finish` never sees, such as argparse's, gets its line from an atexit hook. Another
program that calls `main` gets the report at once and without the prefix.

Import it by its bare name with scripts/ on sys.path, never as `scripts.exit_codes`:
two import names would be two ExitCode classes. 3.6-safe, because the pre-commit
hooks and copier's own interpreter import it. It is not a logger and reads no
config. tests/integration/test_exit_gate.py fails an exit written anywhere else.
"""

# NB: stdlib only, no `from __future__ import annotations`, no f-strings, no
# walrus, no dataclass: `python3` on a hook host may be 3.6
# (tests/integration/test_gate_scope.py `_old_python_safe`).

import atexit
import enum
import os
import sys

__all__ = [
    "BlankMessagePart",
    "ExitCode",
    "PassedThrough",
    "fail",
    "finish",
    "passthrough",
    "report",
]

# One line per failure, so a caller that reads stderr can split it back.
_LINE = "%s: %s; %s\n"
# The last line of every process, on stderr, so stdout stays the program's own.
# exit_codes.sh prints the same shape; tests/exit_line.py reads it back.
_EXIT_LINE = "%s: exit %d %s: %s\n"
# The name and meaning of a status that is no member's; the shell helper is
# generated with the same two.
WRAPPED = (
    "PASSED_THROUGH",
    "a tool it ran ended with this status; read what that tool printed above",
)
UNLISTED = ("UNLISTED", "this status is not in the exit-code list")
# The shell's spelling of "killed by signal N".
_SIGNAL_BASE = 128
# The status the interpreter ends with when stdout cannot be flushed.
_STDOUT_LOST = 120
# Read once: scripts/run_app.py rewrites sys.argv for the app it runs.
_PROG = os.path.basename((getattr(sys, "argv", None) or [""])[0]) or "python"


class _Ending(object):
    """What this process has said about how it ends."""

    pending = None  # (member, text) report left for finish to write
    status = None  # (what the last sys.exit was given,), None before any
    said = False  # the last line is written


@enum.unique
class ExitCode(enum.IntEnum):
    """Every status a keel process chooses for itself. A member is its int
    value and carries `meaning` and `action`, the two cells of its row in the
    generated exit-code table."""

    def __new__(cls, value, meaning, action):
        member = int.__new__(cls, value)
        member._value_ = value
        member.meaning = meaning
        member.action = action
        return member

    OK = (
        0,
        "it ran and found nothing wrong, or it skipped and said why",
        "nothing",
    )
    FAILED = (
        1,
        "it ran and the answer is no: a check found something, or the work "
        "did not succeed",
        "read the last stderr line, fix what it names, and run it again",
    )
    USAGE = (
        2,
        "it refused before judging: wrong usage, bad config, or an input it "
        "could not read",
        "correct the call or the input the last stderr line names, and run it again",
    )
    # 10 to 14 are numbers no tool in a gate's path already uses: the shell
    # owns 0 and 1, argparse and make 2, pytest 1 to 5, sysexits.h 64 to 78,
    # timeout and the shell 124 to 127, a signal 128 and up, and 255 is an
    # out-of-range status. A caller that runs the script itself can then act
    # on the number alone. Through make it cannot: GNU make exits 2 for every
    # failing recipe, and only its `Error <N>` line for that recipe still
    # carries the number. Through `make verify` that line is the goal's own
    # make line, printed before the outer make's `Error 2`
    # (tests/integration/test_exit_codes_through_make.py).
    RED_RECORD = (
        10,
        "every step it ran passed, and the record it wrote of the run says fail",
        "read `reasons` in the record the last stderr line names, fix what they "
        "name, and run it again",
    )
    BACKEND_ABSENT = (
        11,
        "the backend it was told to use did not answer, so nothing was judged",
        "start or configure the backend the last stderr line names, and run it again",
    )
    NO_CAPACITY = (
        12,
        "nothing ran: the farm did not start the job within the wait bound and "
        "this host had no spare compute",
        "run it again later, or raise config/project.json launcher.farm.wait_seconds",
    )
    NOTHING_JUDGED = (
        13,
        "it ran and found no item to judge, so it cannot answer yes",
        "give it something to judge, as the last stderr line names, then run it again",
    )
    CONFIG = (
        14,
        "it refused before judging: a config value is missing or wrong, in "
        "config/project.json or a variable it declares",
        "set or correct each key a `[not set]` or `accepted:` line on stderr names, "
        "then run it again",
    )
    INTERRUPTED = (
        130,
        "it was interrupted before it finished",
        "run it again; what it had written so far is not a result",
    )


class BlankMessagePart(ValueError):
    """A failure message is missing one of its three parts."""


class PassedThrough(int):
    """A wrapped tool's own exit status, which need not be an ExitCode value."""

    __slots__ = ()


def _require_parts(what, on, next_step):
    for name, part in (("what", what), ("on", on), ("next_step", next_step)):
        if not isinstance(part, str) or not part.strip():
            raise BlankMessagePart(
                "the `%s` part of a failure message is %r: say what failed, on "
                "which input, and what to do next" % (name, part)
            )


def _failure_text(code, what, on, next_step):
    """The one line that says a failure; refuses a *code* that is no failure
    member and a blank part."""
    if not isinstance(code, ExitCode):
        raise TypeError("report takes an ExitCode member, not %r" % (code,))
    if code is ExitCode.OK:
        raise ValueError("report is for a failure; return ExitCode.OK itself")
    _require_parts(what, on, next_step)
    return _LINE % (what, on, next_step)


def _write_stderr(text):
    """Write *text* to stderr. A stderr that is closed or has lost its reader
    is let go: the status is the answer, and it must not change for a line
    nobody can read."""
    try:
        sys.stderr.write(text)
        sys.stderr.flush()
    except (AttributeError, OSError, ValueError):  # noqa: DROP001 -- no stderr to say it on, as documented
        pass


def _ends_here():
    """Whether this process is a program that ends through this helper: its
    `__main__` binds the module, `finish` or `fail`. A test runner or a server
    that only imports a module using the helper does not."""
    here = sys.modules.get(__name__)
    bound = list(vars(sys.modules.get("__main__", object)).values())
    return any(value is own for value in bound for own in (here, finish, fail))


def _write_pending():
    """Write the text report left, plain: another ending has replaced it."""
    if _Ending.pending is not None:
        _write_stderr(_Ending.pending[1])
        _Ending.pending = None


def _say_ending(status, meaning=None):
    """Write the last line for the int *status*, with *meaning* in place of
    the status's own when given. stdout is flushed first, so the line is last
    where both streams go to one file."""
    _write_pending()
    try:
        if sys.stdout is not None:
            sys.stdout.flush()
    except ValueError:  # noqa: DROP001 -- the program closed stdout itself, so nothing is left to lose
        pass
    except OSError as exc:
        status = _STDOUT_LOST
        meaning = "its stdout could not be written (%s)" % type(exc).__name__
    # The system keeps the low byte of a status.
    code = int(status) & 0xFF
    if code in ExitCode.__members__.values() and not (
        code and isinstance(status, PassedThrough)
    ):
        name, own = ExitCode(code).name, ExitCode(code).meaning
    else:
        name, own = WRAPPED if isinstance(status, PassedThrough) else UNLISTED
    # A message part may hold a tool's own lines; the last line is one line.
    text = " ".join((meaning or own).split("\n")).strip()
    _write_stderr(_EXIT_LINE % (_PROG, code, name, text))
    _Ending.said = True


def _note_exit(status=None):
    """sys.exit, noting *status* for the atexit hook: argparse ends a usage
    error and `--help` through it, past `finish`."""
    _Ending.status = (status,)
    _real_exit(status)


def _at_exit():
    """Write the last line of an exit `finish` did not see. A status nothing
    here can read (a bare `raise SystemExit`, which
    tests/integration/test_exit_gate.py refuses) gets no line, not a guess."""
    if _Ending.said or not _ends_here():
        return
    crash = getattr(sys, "last_type", None)
    if crash is not None:
        # Since 3.8 an uncaught Ctrl-C ends the process by the signal.
        stopped = issubclass(crash, KeyboardInterrupt) and sys.version_info >= (3, 8)
        if stopped:
            _say_ending(ExitCode.INTERRUPTED)
        else:
            _say_ending(
                ExitCode.FAILED,
                "it stopped on an error it does not handle: %s; read the traceback "
                "above" % crash.__name__,
            )
    elif _Ending.status is not None:
        status = _Ending.status[0]
        if status is None:
            status = 0
        # sys.exit writes any other object to stderr and exits 1.
        _say_ending(status if isinstance(status, int) else 1)


def report(code, what, on, next_step, stream=None):
    """Say `<what>: <on>; <next_step>` and return *code*, for `main` to
    return. *code* is a member other than OK: a success has nothing to report.
    In a program that ends through this helper the text waits for `finish`,
    which writes it once, on the last line. Anywhere else it is written now, as
    one line, to *stream* or to stderr: no process is about to end there."""
    text = _failure_text(code, what, on, next_step)
    if stream is None and sys.stderr is sys.__stderr__ and _ends_here():
        _write_pending()
        _Ending.pending = (code, text)
    else:
        (sys.stderr if stream is None else stream).write(text)
    return code


def passthrough(returncode):
    """The exit status of a tool this process wrapped, marked as not chosen
    here. A child killed by signal N reports -N; the shell's spelling is 128+N,
    and a negative status would wrap to a value that hides the signal."""
    if type(returncode) is not int:
        raise TypeError(
            "passthrough takes a child's int exit status, not %r" % (returncode,)
        )
    if returncode < 0:
        return PassedThrough(_SIGNAL_BASE - returncode)
    return PassedThrough(returncode)


def finish(result):
    """End the process with *result*, what `main` returned: an ExitCode member
    or a passthrough status, named on the last line. Anything else is a `main`
    that chose a code outside the list, and ends as USAGE with a line saying
    so."""
    if not isinstance(result, (ExitCode, PassedThrough)):
        fail(
            ExitCode.USAGE,
            "this process tried to exit with a status outside the exit-code list",
            repr(result),
            "return an ExitCode member, or passthrough(<a wrapped tool's status>), "
            "from main (scripts/exit_codes.py)",
        )
    meaning = None
    if _Ending.pending is not None and _Ending.pending[0] is result:
        meaning, _Ending.pending = _Ending.pending[1], None
    _say_ending(result, meaning)
    sys.exit(int(result))


def fail(code, what, on, next_step):
    """Write the failure as the last line and end the process. For code that
    is not `main` and has no caller to return a member to."""
    _say_ending(code, _failure_text(code, what, on, next_step))
    sys.exit(int(code))


# A copy loaded twice in one process wraps the interpreter's own exit once.
_real_exit = getattr(sys.exit, "real", sys.exit)
_note_exit.real = _real_exit
sys.exit = _note_exit
atexit.register(_at_exit)
