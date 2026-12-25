#!/usr/bin/env python3
"""
title: declare_no_app — a project whose composition root is gone stays green across copier update
kind: script
layer: n/a
summary: A copier `after` migration on `copier update`. A project generated before config/project.json carried `layers.app`, and that deleted src/app as the template then advised, receives `"app": {"path": "src/app", ...}` from the update, and check_H errors on a path that does not exist. When the declared path is absent from the tree and the pre-update manifest (`git cat-file blob HEAD:./config/project.json`, read-only, through review_docs' `git_argv` and the allowlisted environment) had no `layers.app`, this job makes the three edits src/app/README.md names for a project with no composition root: `layers.app` becomes null; each bare marker of the smoke test that needs the composition root (tests/smoke/test_app_runs.py `pytestmark`) is declared in `make_targets.empty_test_selections`; each literal Makefile target whose recipe runs scripts/run_app.py is added to `make_targets.effect_proof_skip`. Rule heads join odd trailing backslashes, but recipe comments are checked on each physical line and a final continued line is read. Nested `$(...)` and `${...}` expansions stay whole; a standalone function call does not replace the current targets. An app runner target holding an expansion is named with its Makefile line and "cannot be declared, name it by hand": the job exits 1 before writing anything, so unchanged retries refuse again. A smoke test this Python cannot parse is named with the edit to make by hand, exit 1, and nothing is written. Unescaped single-character references also require expansion; paired dollars stay literal. It names what it did on stderr. config/project.json is edited as text, so no other byte moves, and an edit that does not parse back to exactly the intended manifest is refused: nothing is written, the edits are named on stderr, exit 1; a write of the manifest that fails with an OSError is reported, exit 1, and leaves the manifest's bytes as they were, since the new text replaces it in one rename (a temporary that could not be removed is named in the report). A project that declared `layers.app` itself is left to check_H. A manifest that holds a conflict hunk is refused with conflict_guard's line, exit 2, and any other unusable manifest is refused with exit CONFIG (14); an absent manifest is left untouched; a git failure exits 2. Run as a script, it first asks scripts/jobs/conflict_guard.py whether a module it imports from the project, or a fixed project file those modules declare reading in `PROJECT_READS`, holds a conflict hunk, and if one does it names each file and the rerun command (run as a migration with `--finish-with`, the command that finishes the update) and exits 2 instead of dying on the import or the read. Outputs are confined to the project root; an escape exits USAGE before mutation. Internal links are allowed; a rewrite refuses a missing target at publication entry. Checks judge paths at call time, not a link swapped before writing.
effect: writes
rerun: fixed-point
rerun_proof: test:tests/integration/test_update_without_app.py
"""

# 3.6-safe and stdlib-only on purpose, like keep_edited_retired.py: copier runs
# this under its own interpreter in a project that may have no virtualenv yet.
import argparse
import ast
import copy
import json
import os
import re
import stat
import subprocess
import sys
from typing import List, Optional, Set, Tuple

_JOBS = os.path.dirname(os.path.abspath(__file__))
_SCRIPTS = os.path.dirname(_JOBS)
for _dir in (_JOBS, _SCRIPTS):
    if _dir not in sys.path:
        sys.path.insert(0, _dir)
# copier runs this inside a project it has just written; importing the
# siblings below would otherwise leave __pycache__/*.pyc in it.
if __name__ == "__main__":
    sys.dont_write_bytecode = True

import conflict_guard  # noqa: E402

# Before every import below: copier runs this in a project mid-update,
# where a module it imports may hold conflict markers, and that import
# would die on a SyntaxError traceback naming neither the file nor the
# remedy. Only when run as a script: an importer's imports are its own.
if __name__ == "__main__":
    conflict_guard.exit_if_conflicted(
        __file__,
        os.path.dirname(_SCRIPTS),
        "declare_no_app",
        conflict_guard.job_rerun(
            __file__,
            os.path.dirname(_SCRIPTS),
            sys.argv[1:],
            conflict_guard.finish_with_arg(sys.argv[1:]),
        ),
        search_path=(_JOBS, _SCRIPTS),
    )

import atomic_write  # noqa: E402
import child_env  # noqa: E402
import config_loader  # noqa: E402
import review_docs  # noqa: E402
from exit_codes import ExitCode, finish, report  # noqa: E402
from git_tree import PathEscape, confined_entry  # noqa: E402

MANIFEST = os.path.join("config", "project.json")
# The runner `make run` calls and the test that needs a composition root: the
# two files that decide which target and which marker a project without one
# must declare. The names inside them are read, never restated here.
RUNNER = "scripts/run_app.py"
SMOKE_TEST = os.path.join("tests", "smoke", "test_app_runs.py")
# The fixed project files this job reads, declared for conflict_guard, which
# refuses the job when an update leaves one conflicted. The runner is only a
# recipe token it matches, so it is named here and never read.
PROJECT_READS = ("config/project.json", "Makefile", "tests/smoke/test_app_runs.py")
PROJECT_PATHS_NOT_READ = (
    ("scripts/run_app.py", "a recipe token it matches, never opened"),
)
# The reasons src/app/README.md gives a project to write.
SMOKE_REASON = "no composition root to smoke (layers.app is null)"
RUN_REASON = "no composition root (layers.app is null)"

_APP = re.compile(r'"app"\s*:\s*(\{[^{}]*\})')


class SettleError(Exception):
    """The manifest cannot be edited so that it parses to the intended one."""


class GitError(Exception):
    """git failed at the project."""


def _rule_head(line: str) -> Optional[Tuple[List[str], Optional[str]]]:
    """(target words, rest) outside nested make expansions, or None for a
    non-rule. A standalone expansion is returned with no rest."""
    words: List[str] = []
    closers: List[str] = []
    start = 0
    pos = 0
    while pos < len(line):
        char = line[pos]
        if line[pos : pos + 2] == "$$":
            pos += 2
            continue
        if line[pos : pos + 2] in ("$(", "${"):
            closers.append(")" if line[pos + 1] == "(" else "}")
            pos += 2
            continue
        if closers:
            if char == closers[-1]:
                closers.pop()
            elif (char, closers[-1]) in (("(", ")"), ("{", "}")):
                closers.append(closers[-1])
        elif char in "=#":
            return None
        elif char == ":":
            if line[pos:].lstrip(":").startswith("="):
                return None
            # The `&` of a grouped rule (`a b &:`) is make syntax, not a target.
            last = line[start:pos].removesuffix("&")
            if last:
                words.append(last)
            return words, line[pos + 1 :]
        elif char.isspace():
            if pos > start:
                words.append(line[start:pos])
            start = pos + 1
        pos += 1
    stripped = line.strip()
    if not closers and not words and stripped.startswith(("$(", "${")):
        return [stripped], None
    return None


def _runner_rules(makefile_text: str) -> List[Tuple[str, int]]:
    """The (target, head line) pairs whose recipes run RUNNER, without
    evaluating make variables. Only non-recipe lines are joined."""
    found: Set[Tuple[str, int]] = set()
    targets: List[str] = []
    pending = ""
    pending_line = 0
    head_line = 0
    recipe_continued = False
    for number, line in enumerate(makefile_text.splitlines() + [""], 1):
        continued = (len(line) - len(line.rstrip("\\"))) % 2
        if not pending and (line.startswith("\t") or recipe_continued):
            if not line.lstrip().startswith("#") and RUNNER in line:
                found.update((target, head_line) for target in targets)
            recipe_continued = bool(continued)
            continue
        if not pending:
            pending_line = number
        pending += line
        head = _rule_head(pending)
        inline = (
            head is not None
            and head[1] is not None
            and ";" in head[1]
            and "#" not in head[1].partition(";")[0]
        )
        if continued and not inline:
            pending = pending[:-1] + " "
            continue
        recipe_continued = bool(continued) and inline
        line, pending = pending, ""
        stripped = line.strip()
        if (
            not stripped
            or stripped.startswith("#")
            or re.match(r"(?:ifeq|ifneq|ifdef|ifndef|else|endif)(?:\s|\(|$)", stripped)
        ):
            continue
        if head is None:
            targets = []
            continue
        names, rest = head
        if rest is None:
            continue
        targets = names
        head_line = pending_line
        prerequisites, _, recipe = rest.partition(";")
        if (
            "#" not in prerequisites
            and not recipe.lstrip().startswith("#")
            and RUNNER in recipe
        ):
            found.update((target, head_line) for target in targets)
    return sorted(found)


def runner_targets(makefile_text: str) -> List[str]:
    """The sorted targets whose recipes run RUNNER; expansions stay literal."""
    return sorted({target for target, _line in _runner_rules(makefile_text)})


def _mark_name(node):
    """`name` for a bare `pytest.mark.name`, else None (a call such as
    `pytest.mark.skipif(...)` selects nothing)."""
    if (
        isinstance(node, ast.Attribute)
        and isinstance(node.value, ast.Attribute)
        and node.value.attr == "mark"
        and isinstance(node.value.value, ast.Name)
        and node.value.value.id == "pytest"
    ):
        return node.attr
    return None


def module_markers(test_text):
    """The bare marks of a test module's module-level `pytestmark`, sorted."""
    found = set()
    for node in ast.parse(test_text).body:
        if not isinstance(node, ast.Assign):
            continue
        if not any(
            isinstance(t, ast.Name) and t.id == "pytestmark" for t in node.targets
        ):
            continue
        values = (
            node.value.elts
            if isinstance(node.value, (ast.List, ast.Tuple))
            else [node.value]
        )
        for value in values:
            name = _mark_name(value)
            if name is not None:
                found.add(name)
    return sorted(found)


def _layers_app(manifest):
    """(present, value) of `layers.app` in a parsed manifest."""
    layers = manifest.get("layers") if isinstance(manifest, dict) else None
    if not isinstance(layers, dict) or "app" not in layers:
        return False, None
    return True, layers["app"]


def needs_settling(manifest, head_manifest, root):
    """True when `layers.app` names a path absent under *root* and the
    pre-update *head_manifest* (None: no manifest at HEAD) had no `layers.app`."""
    present, app = _layers_app(manifest)
    if not present or not isinstance(app, dict):
        return False
    path = app.get("path")
    if not isinstance(path, str) or not path.strip("/"):
        return False  # malformed: check_H names it
    parts = [p for p in path.split("/") if p]
    if os.path.lexists(os.path.join(root, *parts)):
        return False
    return not _layers_app(head_manifest)[0]


def _insert(text, key, entries):
    """*text* with *entries* ([(name, reason)]) added first in the one object
    keyed *key*; raises SettleError when that object is not found once."""
    if not entries:
        return text
    pattern = re.compile(r'^([ \t]*)"%s"\s*:\s*\{' % re.escape(key), re.MULTILINE)
    matches = list(pattern.finditer(text))
    if len(matches) != 1:
        raise SettleError("found %d objects keyed %r" % (len(matches), key))
    match = matches[0]
    indent = match.group(1)
    lines = [
        "%s  %s: %s" % (indent, json.dumps(name), json.dumps(reason))
        for name, reason in entries
    ]
    rest = text[match.end() :]
    empty = re.match(r"\s*\}", rest)
    if empty:
        body = "\n" + ",\n".join(lines) + "\n" + indent + "}"
        return text[: match.end()] + body + rest[empty.end() :]
    return text[: match.end()] + "\n" + ",\n".join(lines) + "," + rest


def settle(text, markers, targets):
    """*text* (config/project.json) with `layers.app` null, each of *markers*
    declared in `make_targets.empty_test_selections` and each of *targets* in
    `make_targets.effect_proof_skip`; an entry already present is kept. Raises
    SettleError unless the result parses to exactly that manifest."""
    try:
        manifest = json.loads(text)
        config_loader.check_json_depth(manifest)
    except (ValueError, RecursionError) as e:
        raise SettleError(
            "config/project.json cannot be decoded; repair its JSON and nesting"
        ) from e
    present, app = _layers_app(manifest)
    make_targets = manifest.get("make_targets") if present else None
    if not isinstance(make_targets, dict):
        raise SettleError("no layers.app or no make_targets object")
    expected = copy.deepcopy(manifest)
    expected["layers"]["app"] = None
    edits = []
    for key, names, reason in (
        ("empty_test_selections", markers, SMOKE_REASON),
        ("effect_proof_skip", targets, RUN_REASON),
    ):
        block = make_targets.get(key)
        if not isinstance(block, dict):
            raise SettleError("make_targets.%s is not an object" % key)
        new = [(n, reason) for n in sorted(names) if n not in block]
        expected["make_targets"][key].update(new)
        edits.append((key, new))
    out = text
    if app is not None:
        try:
            spans = []
            for match in _APP.finditer(out):
                candidate = json.loads(match.group(1))
                config_loader.check_json_depth(candidate)
                if candidate == app:
                    spans.append(match.span(1))
        except (ValueError, RecursionError) as e:
            raise SettleError(
                "config/project.json app objects cannot be decoded; repair layers.app by hand"
            ) from e
        if len(spans) != 1:
            raise SettleError("found %d objects equal to layers.app" % len(spans))
        start, end = spans[0]
        out = out[:start] + "null" + out[end:]
    for key, new in edits:
        out = _insert(out, key, new)
    try:
        result = json.loads(out)
        config_loader.check_json_depth(result)
    except (ValueError, RecursionError) as e:
        raise SettleError(
            "config/project.json edit cannot be decoded; repair the manifest by hand"
        ) from e
    if result != expected:
        raise SettleError("the edit does not parse to the intended manifest")
    return out


def _git(root, *args):
    """git's stdout (bytes) at *root*, read-only; raises GitError."""
    try:
        argv = review_docs.git_argv(root, *args)
        env = child_env.build_child_env()
    except (review_docs.GitConfigError, child_env.ChildEnvError) as e:
        raise GitError("git %s: %s" % (args[0], e)) from e
    try:
        proc = subprocess.run(
            argv, cwd=root, stdout=subprocess.PIPE, stderr=subprocess.PIPE, env=env
        )
    except OSError as e:
        raise GitError("git %s: %s" % (args[0], e)) from e
    if proc.returncode != 0:
        raise GitError(
            "git %s: %s"
            % (" ".join(args), os.fsdecode(proc.stderr).strip() or "failed")
        )
    return proc.stdout


def head_manifest(root):
    """The manifest at the project's HEAD (the commit before the update), or
    None when HEAD holds none; one that is not JSON reads as None too, since
    it cannot have declared anything a reader could check."""
    _git(root, "rev-parse", "--verify", "--quiet", "HEAD^{commit}")
    listed = _git(root, "ls-tree", "--name-only", "HEAD", "--", "config/project.json")
    if not listed.strip():
        return None
    blob = _git(root, "cat-file", "blob", "HEAD:./config/project.json")
    try:
        manifest = json.loads(blob.decode("utf-8"))
        config_loader.check_json_depth(manifest)
        return manifest
    except RecursionError as e:
        raise GitError(
            "HEAD:config/project.json is nested too deeply; repair the committed manifest"
        ) from e
    except ValueError:  # noqa: DROP001 -- None when HEAD holds no manifest it can read, as documented
        return None


def _read(root, rel):
    path = os.path.join(root, rel)
    if not os.path.isfile(path):
        return ""
    with open(path, encoding="utf-8") as fh:
        return fh.read()


def _say(message):
    sys.stderr.write("declare_no_app: %s\n" % message)


def main(argv=None):
    parser = argparse.ArgumentParser(
        description=(
            "Copier migration: when config/project.json layers.app names a path "
            "the project does not have and the pre-update manifest had no "
            "layers.app, set it null and declare the smoke marker and the run "
            "target a project with no composition root needs."
        )
    )
    parser.add_argument("--root", default=".", help="the project (default: .)")
    parser.add_argument(
        conflict_guard.FINISH_FLAG,
        dest="finish_with",
        metavar="PYTHON",
        default=None,
        help="run as a copier update migration: a refusal names the command "
        "that finishes the update under this interpreter",
    )
    args = parser.parse_args(argv)
    root = os.path.abspath(args.root)
    if not os.path.isdir(root):
        return report(
            ExitCode.USAGE,
            "declare_no_app: the root is not an existing directory",
            config_loader.checkout_name(root),
            "pass --root a checkout directory that exists, then %s"
            % conflict_guard.next_run(args.finish_with, "rerun"),
        )
    try:
        manifest = config_loader.read(root, MANIFEST)
    except config_loader.ConfigAbsent:
        return ExitCode.OK
    except config_loader.ConfigError as exc:
        return report(
            ExitCode.USAGE if config_loader.is_conflict(exc) else ExitCode.CONFIG,
            "declare_no_app: the manifest cannot be used",
            "; ".join(exc.lines),
            "resolve the hunk, then run `%s`"
            % conflict_guard.job_rerun(
                __file__,
                os.path.dirname(_SCRIPTS),
                sys.argv[1:] if argv is None else argv,
                args.finish_with,
            )
            if config_loader.is_conflict(exc)
            else "repair config/project.json, then %s"
            % conflict_guard.next_run(args.finish_with, "run the job again"),
        )
    try:
        before = head_manifest(root)
    except GitError as e:
        return report(
            ExitCode.USAGE,
            "declare_no_app: git could not show the manifest before the update",
            str(e),
            "repair the repository, then %s"
            % conflict_guard.next_run(args.finish_with, "run the job again"),
        )
    if not needs_settling(manifest, before, root):
        return ExitCode.OK
    path = manifest["layers"]["app"]["path"]
    text = _read(root, MANIFEST)
    rules = _runner_rules(_read(root, "Makefile"))
    try:
        markers = module_markers(_read(root, SMOKE_TEST))
    except (SyntaxError, ValueError, RecursionError) as e:
        # Its syntax may be newer than the interpreter copier runs under.
        return report(
            ExitCode.FAILED,
            "declare_no_app: %s is absent and this update introduced layers.app, "
            "but the smoke test that names the marker to declare cannot be parsed"
            % path,
            "%s: %s" % (SMOKE_TEST.replace(os.sep, "/"), e),
            "repair that file or, when its syntax is only newer than this Python, "
            "edit config/project.json by hand: set layers.app to null, declare "
            "each marker of the file's pytestmark in "
            "make_targets.empty_test_selections and add %s to "
            "make_targets.effect_proof_skip; then %s"
            % (
                sorted({name for name, _line in rules}) or "no target",
                conflict_guard.next_run(args.finish_with, "run the job again"),
            ),
        )
    unresolved = [
        (name, line)
        for name, line in rules
        if re.search(r"\$.", name.replace("$$", ""))
    ]
    targets = sorted({name for name, _line in rules} - {name for name, _ in unresolved})
    if unresolved:
        for name, line in unresolved:
            _say("Makefile:%d: %s cannot be declared, name it by hand" % (line, name))
        return report(
            ExitCode.FAILED,
            "declare_no_app: app runner target names need expansion",
            "Makefile",
            "add the names each expands to under make_targets.effect_proof_skip in "
            "config/project.json and replace variable runner targets with literal names in Makefile, then %s"
            % conflict_guard.next_run(args.finish_with, "run the job again"),
        )
    try:
        out = settle(text, markers, targets)
    except SettleError as e:
        return report(
            ExitCode.FAILED,
            "declare_no_app: %s is absent and this update introduced layers.app, "
            "but config/project.json could not be edited" % path,
            str(e),
            "edit it by hand: set layers.app to null, declare %s in "
            "make_targets.empty_test_selections and add %s to "
            "make_targets.effect_proof_skip, then %s"
            % (
                markers or "no marker",
                targets or "no target",
                conflict_guard.next_run(args.finish_with, "run the job again"),
            ),
        )
    if out != text:
        try:
            destination = confined_entry(
                root, os.path.join(root, MANIFEST), refuse_link=True
            )
        except PathEscape as exc:
            return report(
                ExitCode.USAGE,
                "declare_no_app: manifest escapes its root",
                config_loader.shown(str(exc), bare=True),
                "keep config/project.json inside the project without escaping "
                "links, then %s"
                % conflict_guard.next_run(args.finish_with, "run the job again"),
            )
        try:
            atomic_write.write_atomic(
                destination, out, mode=stat.S_IMODE(os.stat(destination).st_mode)
            )
        except OSError as exc:  # noqa: DROP001 -- reported below as the failure it is
            return report(
                ExitCode.FAILED,
                "declare_no_app: config/project.json cannot be written",
                str(exc),
                "make it writable, then %s (the job is a fixed point, so a "
                "rerun is safe)"
                % conflict_guard.next_run(args.finish_with, "run the job again"),
            )
        _say(
            "%s is absent and this update introduced layers.app: set it null, "
            "declared %s in make_targets.empty_test_selections and added %s to "
            "make_targets.effect_proof_skip (no composition root)"
            % (path, markers, targets)
        )
    return ExitCode.OK


if __name__ == "__main__":
    finish(main())
