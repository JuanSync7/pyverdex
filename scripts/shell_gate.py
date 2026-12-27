#!/usr/bin/env python3
"""
title: shell_gate — the shell scripts' lint, format and test gates
kind: script
layer: n/a
summary: Lints, formats and tests the project's shell scripts: `make lint-sh`, `fmt-check-sh`, `fmt-sh` and `test-sh` run it. The tools are the ones config/project.json `shell` names; each needs an adapter here (shellcheck, shfmt and bats have one).
effect: writes
rerun: fixed-point
rerun_proof: make:fmt-check-sh

The files judged are the shell scripts and tests a commit could carry. The generated
scripts/exit_codes.sh, a `.jinja` source and a `shell.excluded_paths` entry are left
out; an entry that covers no file is CONFIG. `kind` and `classify` are public, so
another gate imports the rule rather than copies it.

A missing tool is BACKEND_ABSENT, never a skip; the running interpreter's directory
is searched before PATH. A finding ends with the tool's own status. Shell scripts
with no test, or a runner that counts zero, are NOTHING_JUDGED, because a pass over
zero tests proves nothing.

A project with no shell scripts states why in `shell.no_scripts` and exits 0; the
reason is CONFIG once a script exists, so it cannot outlive its truth. With
`shell.enabled` false every mode says so and exits 0.
"""

import argparse
import collections
import os
import shlex
import shutil
import subprocess
import sys

_SCRIPTS = os.path.dirname(os.path.abspath(__file__))
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

import config_loader  # noqa: E402
import git_tree  # noqa: E402
from child_env import ChildEnvError, build_child_env  # noqa: E402
from exit_codes import ExitCode, finish, passthrough, report  # noqa: E402

__all__ = [
    "HELPER_SH",
    "INSTALL_ADVICE",
    "SCRIPT",
    "TEST",
    "Classified",
    "classify",
    "check_install",
    "excluded_by",
    "kind",
    "settings",
    "shebang_interpreter",
]

ROOT = os.path.dirname(_SCRIPTS)
SCRIPT, TEST = "script", "test"
# The shell twin of scripts/exit_codes.py, which scripts/exit_code_table.py
# generates: the gates' own output, never a script of the project's.
HELPER_SH = "scripts/exit_codes.sh"
# copier.yml `_templates_suffix`: a file ending in it is a template's source,
# whose Jinja no shell tool can read. copier.yml is absent in a generated
# project, so the suffix is fixed here as check_structure's _TWIN_SUFFIX is.
_TEMPLATE_SUFFIX = ".jinja"
_BLOCK = ("shell",)
_FIELDS = (
    "enabled",
    "excluded_paths",
    "formatter",
    "linter",
    "no_scripts",
    "script_suffixes",
    "shebang_shells",
    "test_runner",
    "test_suffixes",
)
_LINT, _FORMAT_CHECK, _FORMAT, _TEST = "lint", "format-check", "format", "test"
_ROLE = {
    _LINT: "linter",
    _FORMAT_CHECK: "formatter",
    _FORMAT: "formatter",
    _TEST: "test_runner",
}
# Per role, per adapter name, the flags each mode hands the tool before the
# files. These are the tools' own flags, which is why a name outside this table
# is refused rather than run with a guess.
_ADAPTERS = {
    "linter": {"shellcheck": {_LINT: ("-x", "--source-path=SCRIPTDIR")}},
    # -d prints a diff and exits 1 when a file would change; -w rewrites in place.
    "formatter": {"shfmt": {_FORMAT_CHECK: ("-d",), _FORMAT: ("-w",)}},
    "test_runner": {"bats": {_TEST: ()}},
}
# The test runner's flag that prints the number of tests and runs none.
_COUNT_FLAG = {"bats": "--count"}
# How to install each adapter's tool, for the BACKEND_ABSENT next step.
INSTALL_ADVICE = {
    "shellcheck": "install ShellCheck (a distribution package, or the "
    "shellcheck-py wheel into this virtual environment)",
    "shfmt": "install shfmt (a distribution package, or the shfmt-py wheel into "
    "this virtual environment)",
    "bats": "install bats-core (a distribution package, or its npm package) so "
    "`bats` is on PATH",
}
_WHERE = "config/project.json shell"
# `env` options that take the next word as their argument, so that word is not
# the interpreter (GNU coreutils env: --unset, --chdir, --argv0; BSD env: -P).
_ENV_ARG_OPTIONS = frozenset(("-u", "--unset", "-C", "--chdir", "-a", "--argv0", "-P"))
# A shebang line longer than this is no interpreter line the kernel would run.
_SHEBANG_MAX = 256
_NAMED_MAX = 5


def _parse(argv):
    parser = argparse.ArgumentParser(
        prog="scripts/shell_gate.py",
        description="Lint, format-check, format or test the project's shell "
        "scripts with the tools config/project.json shell names.",
    )
    parser.add_argument(
        "mode",
        choices=(_LINT, _FORMAT_CHECK, _FORMAT, _TEST),
        help="lint, check the formatting of, format in place, or run the tests "
        "of the shell scripts",
    )
    return parser.parse_args(argv)


def settings(root, loaded=None, stream=None):
    """The `shell` block of *root*'s config/project.json, by field name,
    resolved through scripts/config_loader.py (ConfigError when refused).
    *loaded* is that file already parsed, for a caller that read it, and
    *stream* takes the loader's lines in place of stderr."""
    keys = config_loader.rows(*[_BLOCK + (field,) for field in _FIELDS])
    if loaded is None:
        loaded = config_loader.read(root)
    values = config_loader.resolve(
        loaded, keys, config_loader.CONFIG_FILE, stream=stream
    )
    return {field: values[_BLOCK + (field,)] for field in _FIELDS}


def _unknown_adapter(cfg):
    """The (role, name) of the first configured tool with no adapter, or None."""
    for role in sorted(_ADAPTERS):
        if cfg[role] not in _ADAPTERS[role]:
            return role, cfg[role]
    return None


def shebang_interpreter(path):
    """The interpreter name a file's `#!` line runs, `env` and its options
    stepped over, or None for no shebang."""
    with open(path, "rb") as fh:
        first = fh.readline(_SHEBANG_MAX)
    if not first.startswith(b"#!"):
        return None
    words = first[2:].decode("latin-1").split()
    if not words:
        return None
    if os.path.basename(words[0]) != "env":
        return os.path.basename(words[0])
    rest = words[1:]
    while rest:
        word = rest.pop(0)
        split_at = -1
        if word.startswith("-") and not word.startswith("--"):
            for index, option in enumerate(word[1:], 1):
                if option == "S":
                    split_at = index
                    break
                if "-" + option in _ENV_ARG_OPTIONS:
                    if index == len(word) - 1:
                        rest = rest[1:]
                    break
        if (
            word.startswith("--split-string=")
            or word == "--split-string"
            or split_at > 0
        ):
            attached = (
                word.partition("=")[2]
                if word.startswith("--")
                else word[split_at + 1 :]
            )
            try:
                rest = shlex.split(" ".join([attached] + rest))
            except ValueError:  # noqa: DROP001 -- env refuses an unclosed quote, so this line runs no interpreter
                return None
            continue
        if word == "--":
            return os.path.basename(rest[0]) if rest else None
        if word in _ENV_ARG_OPTIONS and word.startswith("--"):
            rest = rest[1:]
        elif word.startswith("-") or "=" in word:
            continue
        else:
            return os.path.basename(word)
    return None


def excluded_by(rel, excluded):
    """The `shell.excluded_paths` entry that covers *rel* (itself or a
    directory above it, whole parts only), or None."""
    parts = rel.split("/")
    for entry in excluded:
        entry_parts = entry.split("/")
        if parts[: len(entry_parts)] == entry_parts:
            return entry
    return None


Classified = collections.namedtuple(
    "Classified", ("scripts", "tests", "stale_exclusions")
)


def kind(rel, path, cfg):
    """SCRIPT, TEST or None for the regular file at *path*, whose
    repo-relative name is *rel*, under the `shell` settings *cfg*."""
    if rel.endswith(_TEMPLATE_SUFFIX):
        return None
    if rel.endswith(tuple(cfg["test_suffixes"])):
        return TEST
    if rel.endswith(tuple(cfg["script_suffixes"])):
        return SCRIPT
    if shebang_interpreter(path) in frozenset(cfg["shebang_shells"]):
        return SCRIPT
    return None


def classify(root, cfg):
    """The shell scripts and shell tests a commit could carry under *root*,
    less the generated helper HELPER_SH, and the `shell.excluded_paths`
    entries that covered no file, each a sorted list. Raises git_tree's
    NoGitError or GitFailedError, or OSError."""
    found = {SCRIPT: [], TEST: []}
    excluded = sorted(cfg["excluded_paths"])
    used = set()
    for rel in git_tree.candidate_files(root):
        if rel == HELPER_SH:
            # Generated and judged by `make check-exit-codes`, so turning shell
            # on needs no exclusion entry for it.
            continue
        entry = excluded_by(rel, excluded)
        if entry is not None:
            used.add(entry)
            continue
        path = os.path.join(root, rel)
        # A symlink is judged at its target, which is itself a candidate when
        # the project carries it; a deleted tracked path has nothing to judge.
        if os.path.islink(path) or not os.path.isfile(path):
            continue
        judged_as = kind(rel, path, cfg)
        if judged_as is not None:
            found[judged_as].append(rel)
    return Classified(
        sorted(found[SCRIPT]),
        sorted(found[TEST]),
        [e for e in excluded if e not in used],
    )


def _interpreter_dir():
    """The running interpreter's directory, where a virtual environment puts
    the tools a wheel installed, or None."""
    return os.path.dirname(sys.executable) or None


def _find(name):
    """The tool's path: the interpreter's directory first, then PATH."""
    here = _interpreter_dir()
    return (here and shutil.which(name, path=here)) or shutil.which(name)


def _missing_tool(cfg, role):
    name = cfg[role]
    return report(
        ExitCode.BACKEND_ABSENT,
        "the %s %s (shell.%s) is not installed" % (role.replace("_", " "), name, role),
        "the interpreter's directory and PATH",
        INSTALL_ADVICE[name] + ", then rerun",
    )


def check_install(root, cfg):
    """Check tools needed by shell gates, without counting or running tests."""
    if not cfg["enabled"]:
        return ExitCode.OK
    unknown = _unknown_adapter(cfg)
    if unknown is not None:
        role, name = unknown
        return report(
            ExitCode.CONFIG,
            "unknown shell adapter %s" % config_loader.quoted(name),
            "%s.%s" % (_WHERE, role),
            "configure an adapted shell tool",
        )
    scripts, tests, _stale = classify(root, cfg)
    roles = (["linter", "formatter"] if scripts else []) + (
        ["test_runner"] if tests else []
    )
    for role in roles:
        if _find(cfg[role]) is None:
            return _missing_tool(cfg, role)
    return ExitCode.OK


def _operands(paths):
    # A path that starts with `-` would read as an option, and not every
    # adapted tool takes `--` to end its options.
    return ["./" + p if p.startswith("-") else p for p in paths]


def _named(paths):
    shown = ", ".join(paths[:_NAMED_MAX])
    if len(paths) > _NAMED_MAX:
        shown += " and %d more" % (len(paths) - _NAMED_MAX)
    return shown


def _say(text):
    sys.stdout.write("shell_gate: %s\n" % text)
    sys.stdout.flush()


def _count_tests(exe, name, tests, root):
    """The number of tests the runner finds in *tests*, or None with why not."""
    proc = subprocess.run(
        [exe, _COUNT_FLAG[name]] + _operands(tests),
        cwd=root,
        env=build_child_env(root=root),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        universal_newlines=True,
    )
    text = proc.stdout.strip()
    if proc.returncode != 0:
        return None, "exited %d while counting (%s)" % (
            proc.returncode,
            proc.stderr.strip()[:200] or "no stderr",
        )
    if not text or text.strip("0123456789"):
        return None, "printed %r where a test count belongs" % text[:80]
    return int(text), None


def _gate(mode, root, cfg):
    role = _ROLE[mode]
    name = cfg[role]
    scripts, tests, stale = classify(root, cfg)
    if stale:
        return report(
            ExitCode.CONFIG,
            "shell.excluded_paths names %d path(s) that cover no file a commit "
            "could carry (%s)"
            % (len(stale), _named([config_loader.shown(p, bare=True) for p in stale])),
            "%s.excluded_paths" % _WHERE,
            "remove those entries, or correct their paths, then rerun",
        )
    reason = cfg["no_scripts"]
    if reason is not None and (scripts or tests):
        found = scripts + tests
        return report(
            ExitCode.CONFIG,
            "shell.no_scripts gives a reason for having no shell file, and %d "
            "exist (%s)" % (len(found), _named(found)),
            "%s.no_scripts" % _WHERE,
            "set shell.no_scripts to null, so the shell gates judge them, then rerun",
        )
    if not scripts and not tests:
        if reason is None:
            return report(
                ExitCode.NOTHING_JUDGED,
                "no shell script and no shell test in what a commit could carry, "
                "and shell.no_scripts gives no reason",
                root,
                "add a shell file, set shell.no_scripts to the reason the project "
                "has none, or set shell.enabled to false",
            )
        _say(
            "no shell file in what a commit could carry, and shell.no_scripts "
            "says why (%s), so %s ran no tool"
            % (config_loader.shown(reason, bare=True), mode)
        )
        return ExitCode.OK
    judged = tests if mode == _TEST else scripts
    if not judged:
        if mode == _TEST and scripts:
            return report(
                ExitCode.NOTHING_JUDGED,
                "%d shell script(s) (%s) and no shell test to run"
                % (len(scripts), _named(scripts)),
                root,
                "add a test file ending in %s for them, or set shell.enabled to "
                "false" % " or ".join(cfg["test_suffixes"]),
            )
        _say(
            "no shell %s in what a commit could carry, so %s ran no tool"
            % ("test" if mode == _TEST else "script", mode)
        )
        return ExitCode.OK
    exe = _find(name)
    if exe is None:
        return _missing_tool(cfg, role)
    if mode == _TEST:
        count, why = _count_tests(exe, name, judged, root)
        if count is None:
            return report(
                ExitCode.BACKEND_ABSENT,
                "the test runner %s gave no verdict: it %s" % (name, why),
                _named(judged),
                "run `%s %s` on those files by hand and fix the runner"
                % (name, _COUNT_FLAG[name]),
            )
        if count == 0:
            return report(
                ExitCode.NOTHING_JUDGED,
                "the shell test files hold 0 tests",
                _named(judged),
                "add a test to them, or remove the empty files",
            )
    flags = list(_ADAPTERS[role][name][mode])
    _say("%s (shell.%s) %s over %d file(s)" % (name, role, mode, len(judged)))
    proc = subprocess.run(
        [exe] + flags + _operands(judged), cwd=root, env=build_child_env(root=root)
    )
    return passthrough(proc.returncode)


def main(argv=None, root=None):
    try:
        args = _parse(sys.argv[1:] if argv is None else argv)
    except SystemExit as exc:
        # argparse ends the process itself: status 0 after --help, and a usage
        # error it has already written to stderr otherwise.
        if not exc.code:
            return ExitCode.OK
        return report(
            ExitCode.USAGE,
            "argparse refused the arguments above",
            "the command line",
            "call it with one of lint, format-check, format or test",
        )
    root = os.path.abspath(ROOT if root is None else root)
    try:
        cfg = settings(root)
        unknown = _unknown_adapter(cfg)
        if unknown is not None:
            role, name = unknown
            return report(
                ExitCode.CONFIG,
                "shell.%s is %s, and scripts/shell_gate.py has adapters for %s only"
                % (
                    role,
                    config_loader.quoted(name),
                    ", ".join(sorted(_ADAPTERS[role])),
                ),
                "%s.%s" % (_WHERE, role),
                "name one of those, or add an adapter for that tool first",
            )
        if not cfg["enabled"]:
            _say(
                "shell.enabled is false in config/project.json, so %s ran no tool"
                % args.mode
            )
            return ExitCode.OK
        return _gate(args.mode, root, cfg)
    except config_loader.ConfigError as exc:
        return report(
            ExitCode.USAGE if config_loader.is_conflict(exc) else ExitCode.CONFIG,
            "the shell settings are refused",
            "; ".join(exc.lines),
            "fix the shell block of config/project.json, then rerun",
        )
    except ChildEnvError as exc:
        return report(
            ExitCode.CONFIG,
            "the shell tool's environment cannot be built (%s)" % exc,
            "config/project.json child_env",
            "fix the child_env block, then rerun",
        )
    except git_tree.NoGitError as exc:
        return report(
            ExitCode.NOTHING_JUDGED,
            "there is no git repository to list the shell scripts from (%s)" % exc,
            root,
            "run `git init` and add the project's files, then rerun",
        )
    except git_tree.GitFailedError as exc:
        return report(
            ExitCode.USAGE,
            "git failed (%s)" % exc,
            root,
            "fix the repository git cannot read, then rerun",
        )
    except OSError as exc:
        return report(
            ExitCode.USAGE,
            "a file could not be read (%s)" % exc,
            root,
            "make the file readable, or remove it, then rerun",
        )


if __name__ == "__main__":
    finish(main())
