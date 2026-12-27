#!/usr/bin/env python3
"""
title: child_exec — re-run a shell script under the child environment allowlist
kind: script
layer: n/a
effect: read-only
summary: Runs a shell script under the same environment allowlist that Python spawns get (scripts/child_env.py). Every shell script starts with `REEXEC_LINE`, which hands the script to this module once and then runs its body.

It replaces itself with the script, started by its path under the interpreter its
`#!` line names, so the execute bit does not matter and `bash x.sh` of a `#!/bin/sh`
file runs under sh. `MARKER` holds the new pid, so the body runs once; a nested
script re-runs itself too, because an inherited marker matches no new pid.

No program, or one that cannot be read or started, is USAGE. An allowlist that
cannot be built is CONFIG, never a run under the parent's environment. check_X holds
every shell script to the line. Defence in depth, not a sandbox
(docs/adr/keel/K-0012-child-process-environment-allowlist.md). 3.6-safe, because the
host's python3 runs it.

A relative script path starting with a dash receives a `./` prefix even when
it contains a slash, so the interpreter reads it as a file operand.
"""

# NB: stdlib only, no f-strings, no annotations: REEXEC_LINE runs it with the
# host's bare `python3`, which may be 3.6 (as child_env.py's own note says).

import os
import sys

import child_env
import config_loader
from exit_codes import ExitCode, finish, report

__all__ = ["MARKER", "REEXEC_LINE", "main", "start_argv"]

# The variable that tells a re-run script it is already under the allowlist.
MARKER = "KEEL_CHILD_ENV"
# The one line check_X requires as a shell script's first command. The path may
# be any spelling that ends in /child_exec.py, as the exit gate allows for
# exit_codes.sh.
REEXEC_LINE = (
    '[ "${%s-}" = "$$" ] || exec python3 "$(dirname "$0")/child_exec.py" "$0" "$@"'
    % MARKER
)
# A file with no `#!` line is run by sh, as a shell's own exec fallback does.
_NO_SHEBANG = "/bin/sh"
# Linux reads at most this much of the `#!` line (BINPRM_BUF_SIZE, 5.1 and on).
_SHEBANG_BYTES = 256


def start_argv(path):
    """The argv that starts the file at `path` as the kernel would, without
    the execute bit: its `#!` interpreter, that line's one argument if any,
    then the path. Raises OSError when the file cannot be read."""
    if "/" not in path or path.startswith("-"):
        # The shell ran a slashless $0 from the current directory; a PATH
        # search here could start a different file of the same name. A leading
        # dash also needs a prefix so the interpreter reads a file operand.
        path = "./" + path
    with open(path, "rb") as handle:
        first = handle.read(_SHEBANG_BYTES).split(b"\n", 1)[0]
    words = []
    if first.startswith(b"#!"):
        line = os.fsdecode(first[2:]).strip()
        if line:
            words = line.split(None, 1)
    return (words or [_NO_SHEBANG]) + [path]


def main(argv=None):
    """Replace this process with argv[0] under the allowlist; return only on a
    refusal."""
    args = sys.argv[1:] if argv is None else list(argv)
    if not args:
        return report(
            ExitCode.USAGE,
            "child_exec: no program to run",
            "the command line",
            "open the shell script with the line `%s`" % REEXEC_LINE,
        )
    program = args[0]
    try:
        start = start_argv(program)
    except OSError as exc:
        return report(
            ExitCode.USAGE,
            "child_exec: the script cannot be read (%s)" % exc.strerror,
            program,
            "run it by a path that names the file, with a `#!` line naming an "
            "interpreter that exists",
        )
    try:
        env = child_env.build_child_env(extra={MARKER: str(os.getpid())})
    except child_env.ChildEnvError as exc:
        return report(
            ExitCode.USAGE
            if config_loader.is_conflict(exc.__cause__ or exc)
            else ExitCode.CONFIG,
            "child_exec: the allowlisted environment cannot be built (%s)" % exc,
            program,
            "correct config/project.json child_env as the message says, then run "
            "the script again",
        )
    try:
        os.execve(start[0], start + args[1:], env)
    except OSError as exc:
        return report(
            ExitCode.USAGE,
            "child_exec: the interpreter %s cannot be started (%s)"
            % (start[0], exc.strerror),
            program,
            "name an interpreter that exists in the script's `#!` line",
        )
    return ExitCode.OK  # unreachable: a successful exec never returns


if __name__ == "__main__":
    finish(main())
