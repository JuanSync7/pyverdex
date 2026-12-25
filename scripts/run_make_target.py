#!/usr/bin/env python3
"""
title: Run make target (the read-only gate runner)
kind: script
layer: n/a
summary: Deterministic doer — run a make target as a gate and report a structured pass/fail, but only a target whose effect label, closed over what it runs, falls inside config/project.json `make_targets.gate_effects`. It refuses an unknown, unlabelled or wider target, an extra argument that is not a NAME=VALUE variable named in `make_targets.gate_vars` with a one-word path-like value, a tree without git, and an allowlist scripts/child_env.py cannot build or that would copy a value carrying a credential, all before make runs; it forwards a `make_targets.gate_vars` variable found in its own environment onto make's command line under the same one-word rule (an explicit one wins), and refuses any gate value, explicit or forwarded, that carries a credential by scripts/child_env.py's carries_credential under the project's child_env policy (user information, or a `child_env.credential_value_patterns` match, named by its label), even one `child_env.credentialed_values` opts in, because make's command line reaches every recipe; a `PY` it forwards, explicit or inherited, must also be a Python: after target admission and the initial snapshot, it is resolved and run once with a fixed probe argument list under the allowlisted environment, a 10-second timeout and a 4096-byte combined output cap through the same supervised child path as make (TERM then KILL, interruption cleanup and leaked-process reporting included), and refused as ExitCode.CONFIG unless it reports a version at or above the floor scripts/check_python_version.py reads from pyproject.toml (or its 3.10 fallback) and an executable whose real path is its own (a program that exits 0 without running Python, such as /usr/bin/true, would otherwise make every $(PY) recipe pass); every interpreter refusal names the variable and never quotes a value; the final unchanged-tree check also covers a probe that refuses the interpreter before make starts; because make and git get the allowlisted environment from scripts/child_env.py, never this one; it sets the gate-runner variable last so WRITE_GUARD refuses a [write] target. Its snapshots from scripts/git_tree.py record HEAD's commit and branch, the index entries of paths git status lists, their status, working content and mode, nested repository identity, and the working mode of every tracked path. A green run that changed that snapshot fails with paths and readable tree-identity labels from snapshot_changes. A run whose tree cannot be re-read afterwards fails. It reads config/project.json through scripts/config_loader.py `read`, so a manifest it cannot use, a key written twice in one object included, is a refusal carrying the loader's line. It starts make in a session of its own and gives it `--timeout` seconds, else config/project.json `make_targets.gate_timeout_seconds` (scripts/config_loader.py KEYS gives its type and default; a value that is not a whole number from 1 to 604800 is ExitCode.CONFIG, or a refusal from run_target, and a `--timeout` outside that range is ExitCode.USAGE). With /proc, on that timeout, on KeyboardInterrupt (ExitCode.INTERRUPTED) and on a SIGTERM or SIGHUP to itself it ends make's whole session, every process group in it included (GNU `timeout` moves itself to a group of its own and stays in the session): SIGTERM, then SIGKILL once `make_targets.gate_stop_grace_seconds` pass with any member alive (a second interrupt during that wait still sends the SIGKILL; a signal the caller ignored stays ignored); without /proc, stop signals reach only make's original group while its leader remains held, since other groups cannot be listed; it signals no process outside that session, and signals only while make is unreaped: make is held as a zombie (os.waitid WNOWAIT) until the session is ended and its output read, so the ids cannot pass to another process while a signal can still reach them, without os.waitid, polling reaps make when it exits, so leftovers are reported as possibly still running and are not signalled; without /proc, an unreaped exited leader makes membership unknown until settling reaps make and probes its group again: an absent group is clean, while a remaining group is unlisted, reported red and left unsignalled because its id is no longer held. A stop signal that lands while make is being started is deferred until the runner has make's pid, and then acts. It waits on make's exit, not on its output, so a background job holding the output open does not hold the run. A timeout is red with `timed_out` true in the result and ExitCode.FAILED from the command line; with os.waitid and /proc, a process still in the session (a zombie excepted) after make exits and a short settle is ended the same way, listed by pid and command in `leaked`, and fails closed: a make that exited 0 is red (ExitCode.FAILED, naming each leftover), and a make that failed keeps its own status. A process outside the session that still holds make's output when the run ends is listed in `escaped` and makes the run red (ExitCode.FAILED, giving the kill command), though the runner signals it not at all. A SIGCHLD the caller set to ignore is set to its default for the run and put back afterwards, so make stays a zombie the runner holds; off the main thread, where Python cannot change it, the run is refused before make starts. A make that another waiter in the runner's process reaped has an unknown status: the run ends as soon as it is seen (held asks again before every signal, so only the moment between that check and a signal stays open), red with `reaped` true and returncode None (ExitCode.FAILED, naming the cause), nothing is signalled after it, and what it left in its session is named in `leaked` as not ended, or said to be unlisted and possibly still running without /proc. The supervision is scripts/resource_limits.py's (ChildSession, start_child, supervised), the same run_bounded uses, so a runner killed with SIGKILL still has make's session ended by the watcher that core starts beside make. The refactor loop (agents/practice_refactor, scripts/apply_refactor.py) and tests/integration/test_make_target_effects.py gate through it. Admission, credential checks, interpreter lookup and gate/probe command environments use the requested root's child-environment policy. Vendor-neutral, stdlib; it writes nothing itself.
"""

from __future__ import annotations

import argparse
import functools
import json
import os
import re
import shutil
import subprocess
import sys
import time
from collections.abc import Callable, Mapping, Sequence
from typing import Any

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
# The repository root too, for the bottom-layer modules imported as
# `scripts.<name>`, as scripts/doc_review.py imports them.
sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))

import check_python_version  # the one reader of the interpreter floor
import check_structure  # the one owner of the label grammar and policy
import child_env  # the environment make and git inherit
import config_loader  # the one reader of config/project.json
from child_env_entry import child_env_errors
from exit_codes import ExitCode, finish, report

# One definition of what git lists, shared with scripts/gate_evidence.py. `_git`
# is re-exported, not used here: tests/unit/scripts/test_run_make_target.py proves
# through it that git, like make, runs with the allowlisted environment.
from git_tree import (
    GitFailedError,
    NoGitError,
    _git,  # noqa: F401
    snapshot_changes,
    tree_snapshot,
)

# The one process-session supervisor (KEEL-PROC-1), shared with models'
# bounded CLI child. It imports scripts.child_env, a second module object
# beside the bare `child_env` above, so its ChildEnvError is a second class.
from scripts import child_env as spawn_env
from scripts import resource_limits

# A make target is a plain token — reject anything that could be a shell
# injection (the target reaches `make` as an argv element, never a shell string,
# but validating keeps callers honest and the intent auditable).
_TARGET_RE = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_.-]*$")
# The only extra argument a gate run accepts: a make variable. A flag could point
# make at another makefile (`-f`, `-C`) or add a goal whose label nobody read.
_VARIABLE_ARG = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*=.*$")
# ...and only one config/project.json `make_targets.gate_vars` names, with a value
# that is one path-like word. A recipe expands the value into a shell line, so a
# space, `;`, `$` or a quote would let a [local] target run a [write] one with the
# guard unset (measured: `PY=make deploy-apply RALPH= ; true` did). A leading
# `-`/`+`/`@` would become a make recipe prefix. The value still names a program
# the recipe runs; choosing it is the caller's, and the tree snapshot is the
# backstop for what that program does. `PY` is the exception, judged by
# interpreter_fault: it must identify itself as a Python.
_GATE_VALUE = re.compile(r"^(?:[A-Za-z0-9_./~][A-Za-z0-9_./+,:@%~-]*)?$")
_MANIFEST = os.path.join("config", "project.json")
# The gate's time limit and the grace a stopped run gets between SIGTERM and
# SIGKILL; scripts/config_loader.py `KEYS` gives each its type, bound and default.
LIMIT_KEYS = (
    ("make_targets", "gate_timeout_seconds"),
    ("make_targets", "gate_stop_grace_seconds"),
)
# The gate variables that name the interpreter a recipe runs through `$(PY)`. The
# Makefile owns this name (`PY ?=`), so it is a fact of the Makefile, not of one
# project's policy. Another gate variable that names a program is not probed:
# the tree snapshot is its only backstop (docs/guides/dev-loops.md).
_INTERPRETER_VARS = ("PY",)
# What the probe asks a candidate: its version and its own executable path. The
# argument list is fixed so a candidate is never handed anything of the caller's;
# -I leaves PYTHON* variables and the user's site directory out, -S skips site.
_PROBE_CODE = (
    "import json,sys;print(json.dumps([list(sys.version_info[:3]),sys.executable]))"
)
_PROBE_ARGS = ("-I", "-S", "-c", _PROBE_CODE)
# A real interpreter answers in tens of milliseconds (measured 0.02 s with -I -S);
# ten seconds separates a slow NFS first read from a program that never answers.
_PROBE_TIMEOUT_SECONDS = 10
# The answer is a version triple and one filesystem path; 4 KiB leaves room
# for a long executable path without retaining an arbitrary program's output.
_PROBE_OUTPUT_BYTES = 4096
# (returncode, combined_output) — the shape a runner returns.
Runner = Callable[[Sequence[str], "str | None", int], "tuple[int, str]"]
# Keys are repo-relative paths plus tree-identity keys so clean HEAD moves cannot pass.
Snapshot = Callable[[str], "dict[str, str]"]


def is_safe_target(name: str) -> bool:
    """True when `name` is a plain make-target token (no shell metacharacters).

    SAFE means well-formed, NOT read-only: `fmt` is a plain token and rewrites
    the tree. Read-only-ness is the effect label's claim (check_W), which
    run_target checks and then tests by snapshotting the tree.
    """
    return bool(_TARGET_RE.fullmatch(name or ""))


# Named here as the runner's own refusal: run_target turns it into one, and a
# caller catches it from this module.
ChildSignalIgnored = resource_limits.ChildSignalIgnored


class LeftRunning(Exception):
    """make exited with *returncode* and *output*, but the processes in
    *leftovers* ((pid, command) pairs; empty when they could not be listed)
    were still running in its session. *ended* says whether they have been
    ended by the time this is raised: it is false where make was reaped as it
    exited (no os.waitid), since nothing then holds its ids to signal."""

    def __init__(
        self,
        returncode: int,
        output: str,
        leftovers: Sequence[tuple[int, str]],
        holders: Sequence[tuple[int, str]] | None = None,
        *,
        ended: bool = True,
    ) -> None:
        super().__init__(returncode, output, leftovers, holders, ended)
        self.ended = ended
        self.returncode = returncode
        self.output = output
        self.leftovers = list(leftovers)
        # As OutputHeld gives them, or None when make's output closed.
        self.holders = None if holders is None else list(holders)


class OutputHeld(Exception):
    """make exited with *returncode* and *output*, its session is empty, but
    the processes in *holders* ((pid, command) pairs; empty when they could
    not be listed) still hold make's output open: they left make's session
    (`setsid`), so the runner has not signalled them and they still run."""

    def __init__(
        self, returncode: int, output: str, holders: Sequence[tuple[int, str]]
    ) -> None:
        super().__init__(returncode, output, holders)
        self.returncode = returncode
        self.output = output
        self.holders = list(holders)


class MakeReaped(Exception):
    """make exited with *output* read, but another waiter in this process
    reaped it, so its status is unknown and its pid is free. *leftovers*
    ((pid, command) pairs) were listed in make's session after that, and none
    was signalled. *listed* is false where /proc could not list the session,
    so leftovers is empty and says nothing. *holders* is as OutputHeld gives
    it, or None when make's output closed."""

    def __init__(
        self,
        output: str,
        leftovers: Sequence[tuple[int, str]],
        *,
        listed: bool,
        holders: Sequence[tuple[int, str]] | None = None,
    ) -> None:
        super().__init__(output, leftovers, listed, holders)
        self.output = output
        self.leftovers = list(leftovers)
        self.listed = listed
        self.holders = None if holders is None else list(holders)


class TimedOut(subprocess.TimeoutExpired):
    """subprocess.TimeoutExpired, with *holders* as OutputHeld gives them,
    or None when make's output closed."""

    def __init__(
        self,
        cmd: Sequence[str],
        timeout: float,
        output: str,
        holders: Sequence[tuple[int, str]] | None = None,
    ) -> None:
        super().__init__(list(cmd), timeout, output=output)
        self.holders = None if holders is None else list(holders)


def _make_text(reader: resource_limits.PipeReader, wait: float) -> str:
    """make's output from *reader* after up to *wait* seconds for end of
    file, line endings made `\n`; a pipe still open then is held by a process
    outside make's session, which is not this runner's to end, and the text
    says so (reader.holders names each one)."""
    text = reader.finish(wait).decode("utf-8", "replace")
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    if not reader.eof:
        text += (
            "run_make_target: output after this point was not read: a process "
            "outside make's session holds make's output open\n"
        )
    return text


# The shell that waits for one line on its input before it becomes the command
# after it, with no input of its own: the process, and so its group, exists
# before the command does.
_HELD = ("sh", "-c", 'read -r release && exec "$@" < /dev/null', "held-gate")


def _default_runner(
    cmd: Sequence[str],
    cwd: str | None,
    timeout: int,
    grace: int,
    *,
    output_cap: int | None = None,
    before_exec: Callable[[int], None] | None = None,
) -> tuple[int, str]:
    """(returncode, combined output) of *cmd*, run supervised in a session of
    its own by scripts/resource_limits.py (start_child, supervised), so that
    every process it starts can be ended with it, and a watcher process ends
    it if this runner is killed. The run ends when make exits, whatever still
    holds its output. Past *timeout* seconds, or on any exception while it
    runs (KeyboardInterrupt included), the whole session is ended
    (ChildSession.end, SIGTERM then SIGKILL after *grace*) and
    subprocess.TimeoutExpired, carrying the output read so far (TimedOut), or
    the exception, is raised. A session member still running after make exits
    is ended too, and LeftRunning names it. Output a process outside the
    session still holds once the session is empty is OutputHeld, naming the
    holders, which are not signalled. With *output_cap*, retained output is
    bounded and exceeding it raises ValueError after session cleanup. With
    *before_exec*, it is called with the process group's id before *cmd* is
    exec'd, so a caller can record the group first; if it raises, *cmd* never
    runs."""
    held = before_exec is not None
    session = resource_limits.ChildSession(grace)
    reader: resource_limits.PipeReader | None = None
    with resource_limits.supervised(session):
        try:
            # A stop signal between fork and Popen's return would find no make
            # to end, so start_child defers it until session.proc is set,
            # inside this try, so that the KeyboardInterrupt a replayed Ctrl-C
            # raises reaches the except that ends make.
            proc = resource_limits.start_child(
                session,
                [*_HELD, *cmd] if held else cmd,
                cwd,
                subprocess.PIPE if held else None,
                subprocess.STDOUT,
                root=cwd,
            )
            if before_exec is not None:
                before_exec(proc.pid)
                assert proc.stdin is not None  # start_child asks for a pipe
                proc.stdin.write(b"go\n")
                proc.stdin.close()
            assert proc.stdout is not None  # start_child asks for a pipe
            reader = resource_limits.PipeReader(proc.stdout, cap=output_cap)
            try:
                status = session.wait_exit(time.monotonic() + timeout)
            except resource_limits.ChildReaped:
                # Named, never signalled: make's freed id anchors nothing.
                _alive, leftovers = session.settled()
                listed = resource_limits.session_members(proc.pid) is not None
                output = _make_text(reader, grace)
                raise MakeReaped(
                    output, leftovers, listed=listed, holders=reader.holders
                ) from None
            if status is None:
                session.end()
                output = _make_text(reader, grace)
                raise TimedOut(cmd, timeout, output, reader.holders)
            alive, leftovers = session.settled()
            if alive:
                # Listed before they are ended, so the report can name them.
                ended = session.held()
                session.end()
                output = _make_text(reader, grace)
                raise LeftRunning(
                    status, output, leftovers, reader.holders, ended=ended
                )
            output = _make_text(reader, grace)
            if reader.holders is not None:
                raise OutputHeld(status, output, reader.holders)
            if reader.over:
                raise ValueError("its output exceeded %d bytes" % output_cap)
            return status, output
        except (subprocess.TimeoutExpired, LeftRunning, OutputHeld, MakeReaped):
            raise
        except BaseException:
            # Any exception leaves make's session with no owner: end it, then
            # let the exception carry on to the caller.
            session.end()
            raise
        finally:
            if held and session.proc is not None and session.proc.stdin is not None:
                session.proc.stdin.close()
            if reader is not None:
                reader.finish(0)


def limit_fault(key: tuple[str, str], value: object) -> str | None:
    """None when *value* is a limit the scripts/config_loader.py KEYS row for
    *key* (one of LIMIT_KEYS) accepts, else what that row accepts, worded as
    the loader words it."""
    (row,) = config_loader.rows(key)
    check, text = config_loader.TYPES[row.type]
    assert row.accepts is not None, "a gate limit's row states its bound"
    bound, bound_text = row.accepts
    if check(value) and bound(value):
        return None
    return "%s with %s" % (text, bound_text)


def shown_value(value: object) -> str:
    """*value* for a message, cut short: a 400-digit number is a mistype, and
    its digits would bury the line."""
    text = repr(value)
    return text if len(text) <= 24 else "%s... (%d characters)" % (text[:12], len(text))


def gate_limits(
    manifest: Mapping[str, Any], timeout: int | None = None, grace: int | None = None
) -> tuple[int, int]:
    """(timeout, grace) in seconds: each given value, else its LIMIT_KEYS row
    resolved from *manifest* (config/project.json, parsed) by
    scripts/config_loader.py, which announces a default it uses. Raises
    config_loader.ConfigError (WrongValue for a value out of its row's bound)
    and ValueError for a given value outside that bound."""
    for key, given in zip(LIMIT_KEYS, (timeout, grace), strict=True):
        fault = None if given is None else limit_fault(key, given)
        if fault is not None:
            raise ValueError(
                "%s must be %s seconds, not %s"
                % (".".join(key), fault, shown_value(given))
            )
    if timeout is not None and grace is not None:
        return timeout, grace
    values = config_loader.resolve(
        manifest, config_loader.rows(*LIMIT_KEYS), config_loader.CONFIG_FILE
    )
    return (
        values[LIMIT_KEYS[0]] if timeout is None else timeout,
        values[LIMIT_KEYS[1]] if grace is None else grace,
    )


def _end_hint(escaped: Sequence[str]) -> str:
    """What to do about the processes outside make's session that
    run_target's ``escaped`` names ("<pid> <command>", or "(unlisted)" when
    /proc did not show them): the kill command, else how to find them."""
    pids = [entry.split()[0] for entry in escaped if entry[:1].isdigit()]
    if not pids:
        return (
            "find the process holding make's output (`ps -eo pid,sid,args`) and end it"
        )
    return "end %s with `kill %s`" % (
        "it" if len(pids) == 1 else "them",
        " ".join(pids),
    )


class ConfigRefusal(str):
    """A refusal's reason that main reports as ExitCode.CONFIG, not USAGE: the
    request is well formed and names something this project cannot run."""

    __slots__ = ()


def _resolve_program(value: str, root: str) -> str | None:
    """The file make's shell would run for `value`: a name with a slash is
    taken from the project root, a bare name is looked up on the PATH make is
    given. A path is not checked here: the probe is what finds it missing. None
    when a bare name matches no executable file on that PATH."""
    if "/" in value:
        return os.path.join(root, value)
    return shutil.which(
        value, path=child_env.build_child_env(root=root).get("PATH", "")
    )


def _probe_python(
    path: str, root: str, *, grace: int | None = None
) -> tuple[tuple[int, int, int], str]:
    """(version, executable) that `path` reports for itself, from one run with
    the fixed _PROBE_ARGS under the allowlisted environment. ValueError when it
    does not exit 0 with exactly that one JSON line, or does not answer in
    _PROBE_TIMEOUT_SECONDS. The gate's supervisor ends its session on interruption
    or timeout and refuses leaked processes and output above _PROBE_OUTPUT_BYTES.
    *grace* is the gate's stop grace; a direct call reads it through gate_limits."""
    if grace is None:
        _, grace = gate_limits(config_loader.read(root))
    try:
        code, stdout = _default_runner(
            [path, *_PROBE_ARGS],
            root,
            _PROBE_TIMEOUT_SECONDS,
            grace,
            output_cap=_PROBE_OUTPUT_BYTES,
        )
    except OSError as exc:
        raise ValueError("it could not be started (%s)" % exc.strerror) from None
    except TimedOut as exc:
        raise ValueError(
            "it did not answer in %d s%s"
            % (_PROBE_TIMEOUT_SECONDS, _probe_holders(exc.holders))
        ) from None
    except LeftRunning as exc:
        raise ValueError(
            "it leaked processes (%s); %s%s"
            % (
                "; ".join("%d %s" % pair for pair in exc.leftovers) or "unlisted",
                "they were ended" if exc.ended else "they may still run",
                _probe_holders(exc.holders),
            )
        ) from None
    except OutputHeld as exc:
        raise ValueError(_probe_holders(exc.holders).lstrip("; ")) from None
    except MakeReaped as exc:
        leftovers = ["%d %s" % pair for pair in exc.leftovers] or ["(unlisted)"]
        raise ValueError(
            "another waiter reaped it; its status is unknown; processes may still "
            "run: %s; %s%s"
            % ("; ".join(leftovers), _end_hint(leftovers), _probe_holders(exc.holders))
        ) from None
    if code != 0:
        raise ValueError("it exited %d instead of reporting its version" % code)
    try:
        data = json.loads(stdout)
        config_loader.check_json_depth(data)
        version, executable = data
        parts = tuple(int(n) for n in version)
        if len(parts) != 3 or not isinstance(executable, str):
            raise TypeError
    except (ValueError, TypeError, RecursionError):
        raise ValueError("it did not report a version and an executable") from None
    return (parts[0], parts[1], parts[2]), executable


def _probe_holders(holders: Sequence[tuple[int, str]] | None) -> str:
    """The probe's escaped output holders and how to end them, or no suffix."""
    if holders is None:
        return ""
    escaped = ["%d %s" % pair for pair in holders] or ["(unlisted)"]
    return "; processes outside its session still hold its output: %s; %s" % (
        "; ".join(escaped),
        _end_hint(escaped),
    )


def interpreter_fault(
    root: str,
    extra: Sequence[str],
    environ: Mapping[str, str] | None = None,
    *,
    grace: int | None = None,
) -> str | None:
    """Why a caller's interpreter variable is not a Python this project can use,
    or None. Each `_INTERPRETER_VARS` name set in `extra` (the last one wins)
    or, failing that, in `environ`, is resolved, run once with the fixed probe
    arguments, and must report a version at or above the floor
    check_python_version.required_min reads from pyproject.toml (or its 3.10
    fallback), and an executable whose real path is the resolved candidate's.
    A program that exits 0 without running Python (`/usr/bin/true`) reports
    nothing and fails the first test; one that prints an answer for a Python
    it is not fails the second. A candidate that lies on purpose is out of scope: the probe
    identifies, it does not authenticate. The message names the variable,
    never its value."""
    given: dict[str, str] = {}
    for arg in extra:
        name, _, value = arg.partition("=")
        given[name] = value
    floor = check_python_version.required_min(root)
    for name in _INTERPRETER_VARS:
        value = given.get(name, (environ or {}).get(name))
        if not value:
            continue
        path = _resolve_program(value, root)
        if path is None:
            return "`%s` names no executable file (value not shown)" % name
        try:
            version, executable = _probe_python(path, root, grace=grace)
        except ValueError as exc:
            return "`%s` is not a Python this gate can identify: %s" % (name, exc)
        if version[:2] < floor:
            return (
                "`%s` is Python %d.%d, below the %d.%d floor read by scripts/check_python_version.py"
                % ((name,) + version[:2] + floor)
            )
        if os.path.realpath(executable) != os.path.realpath(path):
            return (
                "`%s` reports an executable that is not itself (a wrapper or shim "
                "that starts another Python); name the interpreter it starts" % name
            )
    return None


def _refusal(target: str, why: str, effects: Sequence[str] = ()) -> dict[str, object]:
    return {
        "target": target,
        "ok": False,
        "returncode": None,
        "output": "run_make_target: refused `make %s`: %s\n" % (target, why),
        "effects": list(effects),
        "changed": [],
        "refused": why,
        "timed_out": False,
        "leaked": [],
        "escaped": [],
        "reaped": False,
    }


def _policy(
    root: str,
) -> tuple[dict[str, Any], dict[str, object] | None, str | None]:
    """(manifest, policy, None), or ({}, None, why) when the policy is unknown."""
    path = os.path.join(root, _MANIFEST)
    if not os.path.isfile(path):
        return (
            {},
            None,
            "%s is absent, so the make_targets policy is unknown" % _MANIFEST,
        )
    try:
        manifest = config_loader.read(root, _MANIFEST)
    except config_loader.ConfigError as exc:
        return (
            {},
            None,
            "%s, so the make_targets policy is unknown" % "; ".join(exc.lines),
        )
    policy, errs = check_structure.make_targets_policy(manifest)
    if errs:
        return {}, None, "%s: %s" % (_MANIFEST, "; ".join(errs))
    return manifest, policy, None


def _admission_env_policy(root: str) -> child_env.Policy:
    """The child-environment policy of the project at *root*, once the
    environment make and git will get has been built from it. Raises
    ChildEnvError for an allowlist that cannot be read or that would copy a
    credential. Only the policy comes back, so no environment value reaches
    the caller."""
    child_env.build_child_env(root=root)
    return child_env.load_policy(root=root)


def run_target(
    target: str,
    cwd: str | None = None,
    timeout: int | None = None,
    extra: Sequence[str] | None = None,
    runner: Runner | None = None,
    snapshot: Snapshot | None = None,
    grace: int | None = None,
) -> dict[str, object]:
    """Run ``make <target>`` as a read-only gate and return a structured result.

    The result holds target, ok, returncode, output, effects (the target's
    closed-over label), changed (sorted paths and readable tree-identity labels
    whose snapshot state differs after the run), refused (None, or why the run
    never started) and timed_out
    (True when make ran past ``timeout``), leaked ("<pid> <command>" of each
    process left in make's session after it exited; any makes ok False) and
    escaped ("<pid> <command>" of each process outside make's session still
    holding its output, never signalled; any makes ok False) and reaped (True
    when another waiter in this process reaped make, so its status is unknown:
    returncode is None and ok False). A refusal never calls the runner, and
    the default runner refuses a SIGCHLD the caller ignores off the main
    thread before make starts.
    ``timeout`` and ``grace`` are seconds; each left None is read through
    gate_limits, and a limit config/project.json gets wrong is a refusal.
    Past the timeout, or on an interrupt, make's session is ended: every
    process in it, whatever its process group (SIGTERM, then SIGKILL after
    ``grace``); a process that left the session (`setsid`) is not signalled.
    An interrupt is then re-raised. ``extra`` are NAME=VALUE make variables, each named
    in ``make_targets.gate_vars`` with a one-word path-like value; a gate
    variable set in this process's environment and not in ``extra`` is
    forwarded the same way (make itself gets the allowlisted environment from
    scripts/child_env.py, never this one). The gate-runner variable is appended
    last, so a caller cannot unset it.
    ``runner`` and ``snapshot`` are injected for testing.
    Raises ValueError on a target name that is not a plain token.
    """
    if not is_safe_target(target):
        raise ValueError("unsafe make target: %r" % target)
    root = os.path.abspath(cwd or os.getcwd())
    extra = list(extra or [])
    for arg in extra:
        if not _VARIABLE_ARG.fullmatch(arg):
            # Syntax refusal precedes credential detection, so only a validated
            # variable name before `=` may be shown; a bare token could be a secret.
            name = arg.split("=", 1)[0]
            label = (
                "`%s`" % name
                if "=" in arg and _VARIABLE_ARG.fullmatch(name + "=")
                else "argument"
            )
            return _refusal(
                target,
                "%s is not a NAME=VALUE make variable (value not shown) -- a gate run passes only "
                "variables, never a flag (`-f`/`-C` would run a makefile whose "
                "labels were never read) or another goal" % label,
            )
    manifest, policy, why = _policy(root)
    if policy is None:
        return _refusal(target, str(why))
    try:
        timeout, grace = gate_limits(manifest, timeout, grace)
    except config_loader.ConfigError as exc:
        return _refusal(
            target, "%s, so the gate's time limit is unknown" % "; ".join(exc.lines)
        )
    # Built once here so a malformed allowlist is a refusal before the tree is
    # touched; make and git rebuild it from the same file a moment later. It
    # runs before the gate variables are forwarded because a gate variable is
    # allowlisted: one whose value carries a credential must be refused by name
    # before the one-word rule below could quote the value back, or forwarding
    # could put it on make's command line. The policy is read once, beside it,
    # so a gate value is judged by the same credential_value_patterns and
    # login_name_schemes the allowlist applies.
    try:
        env_policy = _admission_env_policy(root)
    except child_env.ChildEnvError as exc:
        return _refusal(
            target,
            "cannot start make or git without an allowlisted environment -- %s" % exc,
        )
    allowed = list(policy["gate_vars"])  # type: ignore[call-overload]
    # A gate variable the caller's make set reaches this process only through the
    # environment; make's own child gets the allowlist, so it is forwarded here,
    # on the command line, under the same one-word rule. An explicit one wins.
    given = {arg.split("=", 1)[0] for arg in extra}
    for name in sorted(allowed):
        if name in given or name not in os.environ:
            continue
        if not _GATE_VALUE.fullmatch(os.environ[name]):
            # The value is never quoted: a credential in a form no rule
            # recognises would otherwise reach the caller's log.
            return _refusal(
                target,
                "the environment variable %s is not one path-like word (value not "
                "shown) -- forwarded to make it would be expanded into a shell "
                "line, where spaces, `;`, `$` or quotes could run a target whose "
                "label nobody read" % name,
            )
        extra.append("%s=%s" % (name, os.environ[name]))
    for arg in extra:
        name, value = arg.split("=", 1)
        if name not in allowed:
            return _refusal(
                target,
                "`%s` is not one of make_targets.gate_vars [%s] -- a gate run sets "
                "no make control variable, guard or unattended variable, which could "
                "run what no label declares" % (name, ",".join(allowed)),
            )
        # Judged even when child_env.credentialed_values opts the variable in:
        # that lets a child's environment carry it, but make hands its command
        # line to every recipe through MAKEFLAGS, and `ps` shows it.
        label = child_env.carries_credential(name, value, env_policy)
        if label is not None:
            return _refusal(
                target,
                "`%s`'s value carries a credential (matched: %s; value not shown) "
                "-- a gate variable names a program or path, and make's command "
                "line reaches every recipe and any `ps`; pass the program without "
                "the credential" % (name, label),
            )
        if not _GATE_VALUE.fullmatch(value):
            return _refusal(
                target,
                "`%s`'s value is not one path-like word (value not shown) -- a "
                "recipe expands it into a shell line, where spaces, `;`, `$` or "
                "quotes could run a target whose label nobody read" % name,
            )
    effects, diagnostics = check_structure.target_effects(root)
    if diagnostics:
        return _refusal(target, "cannot judge make target: " + diagnostics[0])
    if target not in effects:
        return _refusal(
            target, "no rule named `%s` in this project's makefiles" % target
        )
    labels, why = effects[target]
    if labels is None:
        return _refusal(target, "cannot prove `make %s` read-only: %s" % (target, why))
    gate = list(policy["gate_effects"])  # type: ignore[call-overload]
    wider = [w for w in labels if w not in gate]
    if wider:
        return _refusal(
            target,
            "`make %s` is labelled [%s] (closed over what it runs), outside "
            "make_targets.gate_effects [%s] -- a gate run only runs what leaves the "
            "tree and shared state alone" % (target, ",".join(labels), ",".join(gate)),
            labels,
        )
    snap = snapshot or tree_snapshot
    try:
        before = snap(root)
    except NoGitError as exc:
        return _refusal(
            target,
            "cannot prove a read-only run without git -- %s is not a git work tree "
            "(%s)" % (root, exc),
            labels,
        )
    except GitFailedError as exc:
        return _refusal(
            target,
            "cannot prove a read-only run: git could not list the tree at %s (%s)"
            % (root, exc),
            labels,
        )
    cmd = ["make", target, *extra, "%s=1" % policy["gate_runner_var"]]
    # Looked up at call time, so a test that replaces _default_runner is used.
    run = runner or functools.partial(_default_runner, grace=grace)
    timed_out = False
    reaped = False
    leaked: list[str] = []
    holders: list[tuple[int, str]] | None = None
    refused: ConfigRefusal | None = None
    code: int | None
    try:
        # A caller-named probe is a gate child too: admission and the first
        # snapshot must precede it, and even its refusal needs the second one.
        not_python = interpreter_fault(root, extra, grace=grace)
        if not_python is not None:
            refused = ConfigRefusal(
                "%s -- a recipe run through it would pass without running Python"
                % not_python
            )
            code, output = None, str(_refusal(target, refused)["output"])
        else:
            code, output = run(cmd, root, timeout)
    except ChildSignalIgnored as exc:
        return _refusal(target, str(exc), labels)
    except MakeReaped as exc:
        reaped, code, holders = True, None, exc.holders
        leaked = ["%d %s" % pair for pair in exc.leftovers]
        if not exc.listed:
            left = (
                "what make left in its session could not be listed (no /proc) and "
                "may still run: find it with `ps -eo pid,sid,args`"
            )
        elif leaked:
            left = (
                "%s still running in its session, not ended, because the runner "
                "signals nothing once make's id is free: %s; check each with "
                "`ps -o pid,sid,args -p <pid>` before ending it"
                % (
                    "a process was" if len(leaked) == 1 else "processes were",
                    "; ".join(leaked),
                )
            )
        else:
            left = "nothing was left in its session"
        output = (
            "%srun_make_target: `make %s` exited, but another waiter in this "
            "process reaped it first, so its exit status is unknown and the run is "
            "not a verdict; %s; run the gate from a process where nothing else "
            "waits on its children\n" % (exc.output, target, left)
        )
    except OutputHeld as exc:
        code, output, holders = exc.returncode, exc.output, exc.holders
    except LeftRunning as exc:
        code, holders = exc.returncode, exc.holders
        leaked = ["%d %s" % pair for pair in exc.leftovers]
        if exc.ended:
            fate = "they were ended (SIGTERM, then SIGKILL after %d s)" % grace
        else:
            fate = (
                "they may still be running, because make's id is no longer held "
                "to signal: without os.waitid, polling reaps make; without /proc, "
                "make is reaped after settling to probe its group again: %s"
                % (
                    _end_hint(leaked)
                    if leaked
                    else "find the processes make left (`ps -eo pid,sid,args`) "
                    "and end them"
                )
            )
        output = (
            "%srun_make_target: `make %s` leaked %s: %s still running in its "
            "session after make exited, so %s; a gate target must stop every "
            "process it starts\n"
            % (
                exc.output,
                target,
                "a process" if len(leaked) == 1 else "processes",
                "; ".join(leaked) or "(the members could not be listed)",
                fate,
            )
        )
        if not leaked:
            leaked = ["(unlisted)"]
    except subprocess.TimeoutExpired as exc:
        timed_out = True
        holders = exc.holders if isinstance(exc, TimedOut) else None
        partial = exc.output if isinstance(exc.output, str) else ""
        code, output = (
            None,
            "%srun_make_target: `make %s` did not complete within %d s, so every "
            "process in its session was ended (SIGTERM, then SIGKILL after %d s)\n"
            % (partial, target, timeout, grace),
        )
    except (OSError, child_env.ChildEnvError, spawn_env.ChildEnvError) as exc:
        code, output = (
            None,
            "run_make_target: `make %s` did not complete: %s\n"
            % (
                target,
                exc,
            ),
        )
    escaped = (
        []
        if holders is None
        else ["%d %s" % pair for pair in holders] or ["(unlisted)"]
    )
    if escaped:
        output = (
            "%srun_make_target: `make %s` left %s outside its session "
            "holding its output open: %s; the runner signals nothing outside make's "
            "session, so %s still running: %s, and make the target stop every "
            "process it starts\n"
            % (
                output,
                target,
                "a process" if len(escaped) == 1 else "processes",
                "; ".join(escaped),
                "it is" if len(escaped) == 1 else "they are",
                _end_hint(escaped),
            )
        )
    try:
        after = snap(root)
    except (NoGitError, GitFailedError, child_env.ChildEnvError) as exc:
        # The run may have broken git or the allowlist itself; either way its
        # read-only claim is unproven, so the verdict is red, never a crash.
        return {
            "target": target,
            "ok": False,
            "returncode": code,
            "output": "%s\nrun_make_target: cannot re-read the tree after `make %s`, "
            "so the run is not proven read-only: %s\n" % (output, target, exc),
            "effects": list(labels),
            "changed": [],
            "refused": refused,
            "timed_out": timed_out,
            "leaked": leaked,
            "escaped": escaped,
            "reaped": reaped,
        }
    changed = snapshot_changes(before, after)
    if changed:
        output = (
            "%s\nrun_make_target: `make %s` changed the tree (what git lists): %s\n"
            % (
                output,
                target,
                ", ".join(changed),
            )
        )
    return {
        "target": target,
        "ok": code == 0 and not changed and not leaked and not escaped,
        "returncode": code,
        "output": output,
        "effects": list(labels),
        "changed": changed,
        "refused": refused,
        "timed_out": timed_out,
        "leaked": leaked,
        "escaped": escaped,
        "reaped": reaped,
    }


@child_env_errors
def main(argv: Sequence[str] | None = None) -> int:
    """CLI: exit 0 green, 1 red, timed out or the tree changed, 2 refused (never
    run), 14 a time limit config/project.json gets wrong or a PY that is not a
    usable Python, 130 interrupted."""
    ap = argparse.ArgumentParser(
        description="Run a read-only make target as a gate and report pass/fail."
    )
    ap.add_argument("target", help="make target (e.g. verify, check, lint, test)")
    ap.add_argument("--json", action="store_true", help="emit the result as JSON")
    ap.add_argument("--dir", default=None, help="run in this directory (default: cwd)")
    ap.add_argument(
        "--timeout",
        type=int,
        help="seconds before make's session is ended, every process in it "
        "whatever its group; one that left the session (setsid) is not "
        "signalled (default: config/project.json "
        "make_targets.gate_timeout_seconds)",
    )
    ap.add_argument(
        "--make-arg",
        action="append",
        default=[],
        dest="make_args",
        metavar="NAME=VALUE",
        help="extra make variable, repeatable (e.g. PY=.venv/bin/python)",
    )
    args = ap.parse_args(argv)

    if not is_safe_target(args.target):
        return report(
            ExitCode.USAGE,
            "run_make_target: not a make target token",
            repr(args.target),
            "name one target `make help` lists",
        )
    fault = None if args.timeout is None else limit_fault(LIMIT_KEYS[0], args.timeout)
    if fault is not None:
        return report(
            ExitCode.USAGE,
            "run_make_target: --timeout must be %s seconds" % fault,
            "--timeout %s" % shown_value(args.timeout),
            "pass a whole number of seconds in that range, or leave it out to use "
            "config/project.json make_targets.gate_timeout_seconds",
        )
    root = os.path.abspath(args.dir or os.getcwd())
    timeout: int | None = args.timeout
    grace: int | None = None
    try:
        timeout, grace = gate_limits(config_loader.read(root, _MANIFEST), timeout)
    except (config_loader.WrongValue, config_loader.NotSet):
        # resolve has written one stderr line per key at fault.
        return report(
            ExitCode.CONFIG,
            "run_make_target: the gate's time limit cannot be used",
            "config/project.json make_targets",
            "correct each key the lines above name, then run it again",
        )
    except config_loader.ConfigAbsent:  # noqa: DROP001 -- run_target retains the original absent-policy refusal before make can run
        pass
    except config_loader.ConfigUnreadable as exc:
        return report(
            ExitCode.USAGE if config_loader.is_conflict(exc) else ExitCode.CONFIG,
            "run_make_target: the manifest cannot be used",
            "; ".join(exc.lines),
            "repair config/project.json, resolving any hunk, then rerun",
        )
    try:
        result = run_target(
            args.target,
            cwd=root,
            timeout=timeout,
            extra=args.make_args,
            grace=grace,
        )
    except KeyboardInterrupt:
        return report(
            ExitCode.INTERRUPTED,
            "run_make_target: interrupted",
            "`make %s`, whose processes were ended" % args.target,
            "run the gate again; a partial run is not a verdict",
        )
    if args.json:
        json.dump(result, sys.stdout, indent=2, sort_keys=True)
        sys.stdout.write("\n")
    else:
        sys.stdout.write(str(result["output"]))
        verdict = (
            "REFUSED" if result["refused"] else ("PASS" if result["ok"] else "FAIL")
        )
        sys.stdout.write(
            "\nrun_make_target: `make %s` [%s] -> %s (rc=%s)\n"
            % (
                result["target"],
                ",".join(result["effects"]),  # type: ignore[arg-type]
                verdict,
                result["returncode"],
            )
        )
    if result["refused"]:
        return report(
            ExitCode.CONFIG
            if isinstance(result["refused"], ConfigRefusal)
            else ExitCode.USAGE,
            "run_make_target: refused, and make was never run",
            "`make %s`: %s" % (result["target"], result["refused"]),
            "name a Python this project can run in PY, or leave PY out"
            if isinstance(result["refused"], ConfigRefusal)
            else "run a target config/project.json `make_targets.gate_effects` allows",
        )
    if result["ok"]:
        return ExitCode.OK
    if result["escaped"]:
        # First: these still run, so whatever else went wrong, a person has
        # to end them.
        return report(
            ExitCode.FAILED,
            "run_make_target: the gate is red because a process outside make's "
            "session still holds its output",
            "`make %s`%s left %s running"
            % (
                result["target"],
                " timed out and" if result["timed_out"] else "",
                "; ".join(result["escaped"]),  # type: ignore[arg-type]
            ),
            "%s (the runner signals nothing outside make's session), then make "
            "the recipe stop every process it starts" % _end_hint(result["escaped"]),  # type: ignore[arg-type]
        )
    if result["reaped"]:
        return report(
            ExitCode.FAILED,
            "run_make_target: the gate is red because make's exit status is unknown",
            "`make %s` was reaped by another waiter in this process, not the "
            "runner, so its status is unknown" % result["target"],
            "run the gate again from a process where nothing else waits on its "
            "children; the output above names anything make left, which the "
            "runner did not signal",
        )
    if result["timed_out"]:
        return report(
            ExitCode.FAILED,
            "run_make_target: the gate timed out, and every process in make's "
            "session was ended",
            "`make %s` after %d s (--timeout, else config/project.json "
            "make_targets.gate_timeout_seconds)" % (result["target"], timeout or 0),
            "if the output above was still progressing, raise --timeout or "
            "make_targets.gate_timeout_seconds; otherwise find the step that hung "
            "in the output above",
        )
    if result["leaked"] and result["returncode"] == 0 and not result["changed"]:
        return report(
            ExitCode.FAILED,
            "run_make_target: the gate is red because the target leaked a process",
            "`make %s` exited 0 and left %s running"
            % (result["target"], "; ".join(result["leaked"])),  # type: ignore[arg-type]
            "make the target stop every process it starts before it exits; the "
            "output above says whether the runner ended these",
        )
    return report(
        ExitCode.FAILED,
        "run_make_target: the gate is red",
        "`make %s` (rc=%s%s)"
        % (
            result["target"],
            result["returncode"],
            ", and it changed the tree" if result["changed"] else "",
        ),
        "read the output above, fix what it names and run it again",
    )


if __name__ == "__main__":
    finish(main())
