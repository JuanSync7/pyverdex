#!/usr/bin/env python3
"""
title: setup_machine — take a generated and committed project to a clean `make doctor`
kind: script
layer: n/a
summary: `make setup`'s doer. In order: the interpreter meets the floor, the settings are readable, the project has a git repository and a commit (it never commits for the user; without one it is USAGE naming the command), .venv exists, the venv holds the extras config/project.json `venv.extras` and `transports.extras` name, the commit hooks are installed, the secret scanner is recorded and, for each frontend app named on the command line, its npm packages and journey browser are installed; then it runs scripts/doctor.py and passes its status on. Each step first asks the doctor's own check and runs only when that says no, so a second run installs nothing, and a run cut short is finished by the next. An existing .venv is never recreated: one that cannot be used is FAILED naming the command that clears it. A hook file another tool wrote is left alone. A failed venv or package step ends the run; a later one is named and the rest still run, because none needs another. The interpreter that runs this script creates .venv, and .venv's own runs everything after. The scanner, npm packages and browser come from the existing make targets, so their pins, mirrors and refusals hold here. Stdlib-only and 3.6-safe, so an old interpreter is told the floor.
effect: writes
rerun: fixed-point
rerun_proof: test:tests/integration/test_setup_and_doctor.py
"""

import os
import shlex
import shutil
import subprocess
import sys

_SCRIPTS = os.path.dirname(os.path.abspath(__file__))
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

import check_python_version  # noqa: E402
import commit_hooks  # noqa: E402
import config_loader  # noqa: E402
import doctor  # noqa: E402
import install_sources  # noqa: E402
from child_env import build_child_env  # noqa: E402
from child_env_entry import child_env_errors  # noqa: E402
from exit_codes import ExitCode, finish, passthrough, report  # noqa: E402

ROOT = os.path.dirname(_SCRIPTS)


def _say(text):
    sys.stdout.write("setup: %s\n" % text)
    sys.stdout.flush()


def _typed(argv):
    """*argv* as a person would paste it into a shell."""
    return " ".join(shlex.quote(word) for word in argv)


def _run(root, argv):
    """The status of *argv* run from *root*, or None when it does not start. Its
    output is shown as it comes: an install can take minutes, and a silent one
    reads as a hang."""
    _say("running `%s`" % _typed(argv))
    try:
        return subprocess.run(argv, cwd=root, env=build_child_env(root=root)).returncode
    except OSError as exc:
        _say("%s does not start (%s)" % (argv[0], exc.strerror))
        return None


def _failed_step(argv):
    return report(
        ExitCode.FAILED,
        "setup: a step failed, so the later steps did not run",
        _typed(argv),
        "fix what its output above names, then rerun `make setup`",
    )


def _create_venv(root):
    """Create .venv with the running interpreter; the argv that failed, or None.
    A venv that was only half made is removed: a later run would otherwise find
    a .venv it must not touch."""
    argv = [sys.executable, "-m", "venv", doctor.VENV]
    made = False
    try:
        made = _run(root, argv) == 0
    finally:
        if not made:
            shutil.rmtree(os.path.join(root, doctor.VENV), ignore_errors=True)  # noqa: DROP003 -- the failed step is what is reported; a leftover is named by the next run
    return None if made else argv


def _install_packages(root, python, extras, index):
    """Install the project and *extras* into the venv; the argv that failed, or
    None, also when the packages were already there."""
    if doctor.packages(root, python).state == doctor.OK:
        _say("python packages: already installed")
        return None
    argv = [python, "-m", "pip", "install", "-e", ".[%s]" % ",".join(extras)]
    if index is not None:
        argv += ["--index-url", index]
    return None if _run(root, argv) == 0 else argv


def _make(target, python):
    # PY, because this run began under the interpreter that created the venv.
    return ["make", "--no-print-directory", target, "PY=" + python]


def _hook_step(root, python):
    """The argv that installs the hooks, or None when there is nothing to do."""
    if doctor.repository(root).state != doctor.OK:
        _say("commit hooks: left alone, the repository is a directory above")
        return None
    if doctor.hooks(root).state == doctor.OK:
        _say("commit hooks: already installed")
        return None
    other = commit_hooks.foreign(root)
    if other:
        _say("commit hooks: %s is another tool's, left alone" % ", ".join(other))
        return None
    return [python, "-m"] + list(commit_hooks.INSTALL_MODULE)


def _missing(root, apps, check, name):
    """Whether *check* says no for any of *apps*; says so when none does."""
    if any(check(root, app).state != doctor.OK for app in apps):
        return True
    _say("%s: already installed" % name)
    return False


def _finish_steps(root, python, apps):
    """Run each step after the packages that has something to do; the commands
    that failed."""
    failed = []

    def step(argv):
        if argv is not None and _run(root, argv) != 0:
            failed.append(_typed(argv))

    step(_hook_step(root, python))
    if doctor.scanner(root).state == doctor.OK:
        _say("secret scanner: already recorded")
    else:
        step(_make("secrets-install", python))
    if apps:
        if _missing(root, apps, doctor.npm_packages, "npm packages"):
            # Setup never rewrites a committed lockfile.
            step(_make("fe-install", python) + ["FE_INSTALL_FLAGS=--no-save"])
        if any(doctor.npm_packages(root, app).state != doctor.OK for app in apps):
            # The browser runner is one of the packages that did not install.
            _say("journey browser: skipped, the npm packages are missing")
        elif _missing(root, apps, doctor.browser, "journey browser"):
            step(_make("fe-browsers", python))
    return failed


@child_env_errors
def main(argv=None):
    """Install what is missing, then answer with the doctor's status."""
    apps = sys.argv[1:] if argv is None else argv
    if apps == ["--help"]:
        sys.stdout.write(
            "Install what this machine is missing, then run the doctor; arguments "
            "are frontend app directories.\n"
        )
        return ExitCode.OK
    root = ROOT
    old = check_python_version.fault(root)
    if old is not None:
        return report(
            ExitCode.FAILED,
            old[0],
            old[1],
            "run `make setup PY=python%d.%d`, or name any newer interpreter"
            % check_python_version.required_min(root),
        )
    try:
        loaded = config_loader.read(root)
        extras = install_sources.wanted_extras(loaded)
        index = install_sources.python_index(loaded)
    except config_loader.ConfigError as exc:
        return report(
            ExitCode.USAGE if config_loader.is_conflict(exc) else ExitCode.CONFIG,
            "setup: the project settings are refused",
            "; ".join(exc.lines),
            "fix config/project.json, then rerun `make setup`",
        )
    git = doctor.repository(root)
    if git.state == doctor.PROBLEM:
        return report(
            ExitCode.USAGE,
            "setup: the project needs a git repository and a first commit",
            git.detail,
            "then rerun `make setup`",
        )
    if os.path.lexists(os.path.join(root, doctor.VENV)):
        fault = doctor.venv_fault(root)
        if fault is not None:
            return report(
                ExitCode.FAILED,
                "setup: %s exists, cannot be used and is never overwritten"
                % doctor.VENV,
                fault,
                "then rerun `make setup`",
            )
        _say("%s: already there" % doctor.VENV)
    else:
        broken = _create_venv(root)
        if broken is not None:
            return _failed_step(broken)
    python = doctor.venv_python(root)
    broken = _install_packages(root, python, extras, index)
    if broken is not None:
        return _failed_step(broken)
    failed = _finish_steps(root, python, apps)
    checked = _run(root, [python, os.path.join("scripts", "doctor.py")] + list(apps))
    if checked is None:
        return report(
            ExitCode.FAILED,
            "setup: the doctor did not start",
            python,
            "rebuild %s with the command `make doctor` names" % doctor.VENV,
        )
    if checked == 0 and failed:
        return report(
            ExitCode.FAILED,
            "setup: the doctor finds no problem, but a step failed",
            "; ".join(failed),
            "read its output above, then rerun `make setup`",
        )
    return passthrough(checked)


if __name__ == "__main__":
    finish(main())
