#!/usr/bin/env python3
"""
title: doctor — one line per thing this machine needs, marked ok, warning or problem
kind: script
layer: n/a
summary: `make doctor`'s doer. Judges the interpreter that runs it, .venv, the packages pyproject.toml declares, the git repository and its first commit, the commit hooks, the secret scanner's record, the shell tools and, for each frontend app named on the command line, Node, the npm packages and the journey's browser, and prints every item on its own line, never only the first failure. Each verdict is another module's (check_python_version, check_venv, git_tree, commit_hooks, scan_secrets, shell_gate, check_toolchain, preflight, the Makefile's `fe-installed`), whose last stderr line, the one naming the fix, becomes the item's text; an item that cannot be judged until another is fixed is a problem that says so. OK when no item is a problem, warnings included; CONFIG when a config value the loader refuses stopped an item; otherwise FAILED naming the items. It installs nothing: scripts/setup_machine.py does. Stdlib-only and 3.6-safe, because it runs before any venv exists.
effect: read-only
"""

import collections
import contextlib
import io
import os
import subprocess
import sys

_SCRIPTS = os.path.dirname(os.path.abspath(__file__))
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

import check_python_version  # noqa: E402
import check_toolchain  # noqa: E402
import commit_hooks  # noqa: E402
import config_loader  # noqa: E402
import git_tree  # noqa: E402
import scan_secrets  # noqa: E402
import shell_gate  # noqa: E402
from child_env import ChildEnvError, build_child_env  # noqa: E402
from child_env_entry import child_env_errors  # noqa: E402
from exit_codes import ExitCode, finish, report  # noqa: E402

__all__ = [
    "OK",
    "PROBLEM",
    "VENV",
    "WARNING",
    "Item",
    "browser",
    "hooks",
    "judge",
    "main",
    "npm_packages",
    "packages",
    "repository",
    "scanner",
    "venv_fault",
    "venv_python",
]

ROOT = os.path.dirname(_SCRIPTS)
VENV = ".venv"
OK, WARNING, PROBLEM = "ok", "warning", "problem"
_ROW = "%-8s %-22s %s\n"
_FIRST_COMMIT = 'git add -A && git commit -m "chore: generate project"'

# state: OK, WARNING or PROBLEM; detail: one line, naming the fix for a problem;
# code: the ExitCode the verdict came with.
Item = collections.namedtuple("Item", ("name", "state", "detail", "code"))


def _is_make_error(line):
    """Whether *line* is make's own `make: *** ` or `make[<level>]: *** `."""
    who, stars, _rest = line.partition(": *** ")
    level = who[len("make[") : -1]
    nested = who == "make[%s]" % level and level.isdecimal()
    return bool(stars) and (who == "make" or nested)


def _last_line(text):
    """The last non-blank line of *text* that is not make's own `Error N`: where
    every keel check ends a refusal (scripts/exit_codes.py `report`)."""
    lines = [
        line.strip()
        for line in text.splitlines()
        if line.strip() and not _is_make_error(line)
    ]
    return lines[-1] if lines else ""


def _child(root, argv):
    """(status, last output line) of the check *argv* run from *root*. A child,
    where the check's imports need the project floor or make holds the check."""
    done = subprocess.run(
        argv,
        cwd=root,
        env=build_child_env(root=root),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        universal_newlines=True,
    )
    return done.returncode, _last_line(done.stderr) or _last_line(done.stdout)


def _ask(check):
    """(status, last line) of *check*, a callable that returns an ExitCode and
    writes its refusal to stderr, or that returns a (status, line) pair."""
    said = io.StringIO()
    # The checks' success lines and the loader's default lines are dropped: the
    # item's own text replaces the first, and every gate prints the second.
    with contextlib.redirect_stdout(io.StringIO()), contextlib.redirect_stderr(said):
        answer = check()
    if isinstance(answer, tuple):
        return answer
    return answer, _last_line(said.getvalue())


def _item(name, check, ok):
    """The Item for one check: *ok* is its text when the check passes. A fault
    that stops the check is that item's problem, never the end of the run."""
    try:
        code, line = _ask(check)
    except config_loader.ConfigError as exc:
        return Item(
            name,
            PROBLEM,
            "%s; fix config/project.json, then rerun" % "; ".join(exc.lines),
            ExitCode.CONFIG,
        )
    except (
        ChildEnvError,
        git_tree.GitFailedError,
        git_tree.NoGitError,
        git_tree.PathEscape,
        OSError,
        subprocess.SubprocessError,
    ) as exc:
        why = " ".join(config_loader.shown(str(exc), bare=True).split())
        return Item(
            name,
            PROBLEM,
            "cannot be judged (%s: %s); fix that, then rerun `make doctor`"
            % (type(exc).__name__, why),
            ExitCode.USAGE,
        )
    if code == ExitCode.OK:
        return Item(name, OK, ok, ExitCode.OK)
    return Item(name, PROBLEM, line or "exited %d; run it alone" % code, code)


def _waits(name, on, command):
    """The Item for a check that cannot run until item *on* is fixed."""
    return Item(
        name,
        PROBLEM,
        "not judged until `%s` above is fixed; then run `%s`" % (on, command),
        ExitCode.USAGE,
    )


def venv_python(root):
    """Where a venv at *root* keeps its interpreter, whether or not it exists."""
    return os.path.join(root, VENV, "bin", "python")


def _in_venv(root):
    return os.path.realpath(sys.prefix) == os.path.realpath(os.path.join(root, VENV))


def venv_fault(root):
    """Why the .venv at *root* cannot be used, naming the command that rebuilds
    it, or None. The caller has seen that .venv exists."""
    floor = check_python_version.required_min(root)
    builder = sys.executable
    if sys.version_info[:2] < floor or _in_venv(root):
        # Neither an old interpreter nor the venv itself can rebuild it.
        builder = "python%d.%d" % floor
    rebuild = "run `%s -m venv --clear %s`" % (builder, VENV)
    script = os.path.join(root, "scripts", "check_python_version.py")
    try:
        code, line = _child(root, [venv_python(root), script])
    except OSError as exc:
        return "its interpreter does not start (%s); %s" % (exc.strerror, rebuild)
    if code != ExitCode.OK:
        return "%s; %s" % (line.split(";")[0], rebuild)
    return None


def packages(root, python):
    """Whether *python* holds every requirement the gate needs."""
    script = os.path.join(root, "scripts", "check_venv.py")
    return _item(
        "python packages",
        lambda: _child(root, [python, script]),
        "every requirement pyproject.toml declares for the gate",
    )


def _venv_check(root):
    fault = venv_fault(root)
    if fault is None:
        return ExitCode.OK, ""
    return ExitCode.FAILED, fault + ", then `make setup`"


def _venv(root, held):
    """The .venv item; *held* is whether the running interpreter already holds
    the packages, as CI's own interpreter does without a .venv."""
    if not os.path.lexists(os.path.join(root, VENV)):
        if held:
            return Item(
                VENV,
                WARNING,
                "absent, and %s holds the packages instead; `make setup` "
                "creates one" % sys.executable,
                ExitCode.OK,
            )
        return Item(VENV, PROBLEM, "absent; run `make setup`", ExitCode.FAILED)
    item = _item(VENV, lambda: _venv_check(root), venv_python(root))
    if item.state == OK and not _in_venv(root):
        return item._replace(
            state=WARNING,
            detail="present, but %s was judged instead; run `make doctor` "
            "without PY" % sys.executable,
        )
    return item


def _repository_check(root):
    if git_tree.repository_kind(root) != git_tree.WORK_TREE:
        return report(
            ExitCode.FAILED,
            "no git repository",
            root,
            "run `git init && %s`" % _FIRST_COMMIT,
        )
    if git_tree.head_commit(root) is None:
        return report(
            ExitCode.FAILED,
            "no commit git can read",
            root,
            "run `%s`" % _FIRST_COMMIT,
        )
    return ExitCode.OK


def repository(root):
    """Whether *root* is in a git work tree with a commit; a WARNING when the
    repository belongs to a directory above it."""
    item = _item("git repository", lambda: _repository_check(root), "has a commit")
    if item.state == OK and not os.path.lexists(os.path.join(root, ".git")):
        return item._replace(
            state=WARNING,
            detail="belongs to a directory above this project, so commit hooks "
            "are that repository's; for one of its own, run `git init && %s`"
            % _FIRST_COMMIT,
        )
    return item


def hooks(root):
    """Whether every commit hook the project declares is installed."""
    return _item(
        "commit hooks",
        lambda: commit_hooks.check_install(root),
        "every declared hook type is installed",
    )


def scanner(root):
    """Whether the secret scanner config pins is recorded and unchanged."""
    return _item(
        "secret scanner",
        lambda: scan_secrets.check_install(root, scan_secrets.settings(root)),
        "the pinned release is recorded",
    )


def _shell_tools(root):
    enabled = []

    def check():
        cfg = shell_gate.settings(root)
        enabled.append(cfg["enabled"])
        return shell_gate.check_install(root, cfg)

    item = _item("shell tools", check, "each tool the shell scripts need is installed")
    if enabled == [False]:
        return item._replace(detail="skipped (shell.enabled is false)")
    return item


def npm_packages(root, app):
    """Whether *app*'s npm install finished, by the Makefile's own guard."""
    return _item(
        "npm packages",
        lambda: _child(
            root,
            ["make", "--no-print-directory", "-s", "fe-installed", "FE_APPS=" + app],
        ),
        app,
    )


def browser(root, app):
    """Whether the browser *app*'s journey drives is installed."""
    script = os.path.join(root, "scripts", "preflight.py")
    return _item(
        "journey browser",
        lambda: _child(root, [sys.executable, script, "--browsers", app]),
        app,
    )


def _frontend(root, apps):
    if not apps:
        return [Item("frontend", OK, "skipped (no frontend app)", ExitCode.OK)]
    out = [
        _item("node", lambda: check_toolchain.main(["node"]), "the configured major")
    ]
    for app in apps:
        installed = npm_packages(root, app)
        out.append(installed)
        if installed.state == OK:
            out.append(browser(root, app))
        else:
            out.append(_waits("journey browser", installed.name, "make fe-browsers"))
    return out


def judge(root, apps):
    """Every Item for the project at *root*, in the order setup fixes them."""
    python = _item(
        "python",
        check_python_version.main,
        "%s is %d.%d" % ((sys.executable,) + tuple(sys.version_info[:2])),
    )
    if python.state == OK:
        held = packages(root, sys.executable)
    else:
        held = _waits("python packages", python.name, "make setup")
    venv = _venv(root, held.state == OK)
    if held.state == PROBLEM and python.state == OK and venv.state == PROBLEM:
        # check_venv's advice installs into the interpreter it judged, which
        # here is the host's own.
        held = _waits(held.name, venv.name, "make setup")
    git = repository(root)
    if git.state == OK:
        commit = hooks(root)
    elif git.state == WARNING:
        commit = Item(
            "commit hooks",
            WARNING,
            "not judged: the repository is a directory above this project",
            ExitCode.OK,
        )
    else:
        commit = _waits("commit hooks", git.name, "make setup")
    # Which files are shell scripts is read from git's list of them.
    shell = (
        _waits("shell tools", git.name, "make doctor")
        if git.state == PROBLEM
        else _shell_tools(root)
    )
    return [python, venv, held, git, commit, scanner(root), shell] + (
        _frontend(root, apps)
    )


@child_env_errors
def main(argv=None):
    """Print every item, then answer: OK, or a refusal naming the problems."""
    apps = sys.argv[1:] if argv is None else argv
    if apps == ["--help"]:
        sys.stdout.write(
            "Say what this machine is missing, one line per item; arguments are "
            "frontend app directories. Installs nothing.\n"
        )
        return ExitCode.OK
    try:
        config_loader.read(ROOT)
    except config_loader.ConfigError as exc:
        # No child may start without the manifest's allowlist, so every item
        # would repeat this one line.
        return report(
            ExitCode.USAGE if config_loader.is_conflict(exc) else ExitCode.CONFIG,
            "doctor: no item can be judged",
            "; ".join(exc.lines),
            "fix config/project.json, then rerun `make doctor`",
        )
    items = judge(ROOT, apps)
    for item in items:
        sys.stdout.write(_ROW % (item.state, item.name, item.detail))
    sys.stdout.flush()
    bad = [item for item in items if item.state == PROBLEM]
    if not bad:
        warned = sum(item.state == WARNING for item in items)
        sys.stdout.write(
            "doctor: no problem in %d items (%d warning%s)\n"
            % (len(items), warned, "" if warned == 1 else "s")
        )
        return ExitCode.OK
    names = [item.name for item in items]
    refused = any(item.code == ExitCode.CONFIG for item in bad)
    return report(
        ExitCode.CONFIG if refused else ExitCode.FAILED,
        "doctor: %d of %d items have a problem" % (len(bad), len(items)),
        ", ".join(sorted({item.name for item in bad}, key=names.index)),
        "run `make setup`, which fixes what it can, or the command each line names",
    )


if __name__ == "__main__":
    finish(main())
