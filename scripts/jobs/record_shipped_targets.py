#!/usr/bin/env python3
"""
title: record_shipped_targets — what keel shipped behind each make target, so a project re-proves only what it changed
kind: script
layer: n/a
summary: Writes config/shipped-targets.json into a generated project, and tells tests/integration/test_make_target_effects.py which make targets are still as keel shipped them. A copier task runs it in every render with the template's own checkout, so the record is a function of the template version alone.
effect: writes
rerun: fixed-point
rerun_proof: template-test:tests/integration/test_copier_minimal_project.py

The record holds a digest for each target's rule and recipe, one for each Makefile
statement outside a rule, and one for each program a recipe reaches. A program is
reached when a recipe, or a program already reached, imports it or names its path or
dotted module in a string.

`changed_targets` compares a project with the record and names, for each target, the
reason it must run again, or None. It fails closed: no record, one it cannot read, an
added statement that could reach a shipped recipe, and a program the record lacks each
give a reason.

Not seen, and stated in docs/guides/deterministic-checks.md: a path a program builds
at run time, a program removed while nothing that names it changed, a data file, and
the project's own code, which a test tier runs. A target whose effect a config file
decides is in ALWAYS and is never compared.
"""

# Stdlib-only on purpose, like restamp_docs.py: copier runs this
# under its own interpreter in a project that may have no virtualenv yet.
import argparse
import ast
import hashlib
import json
import os
import posixpath
import sys

_JOBS = os.path.dirname(os.path.abspath(__file__))
_SCRIPTS = os.path.dirname(_JOBS)
for _dir in (_JOBS, _SCRIPTS):
    if _dir not in sys.path:
        sys.path.insert(0, _dir)
# Bytecode left in the project would make two generations differ, as in
# restamp_docs.py. Only when run as a script.
if __name__ == "__main__":
    sys.dont_write_bytecode = True

import conflict_guard  # noqa: E402

if __name__ == "__main__":
    conflict_guard.exit_if_conflicted(
        __file__,
        os.path.dirname(_SCRIPTS),
        "record_shipped_targets",
        "copier update",
        search_path=(_JOBS, _SCRIPTS),
    )

import atomic_write  # noqa: E402
from exit_codes import ExitCode, finish, report  # noqa: E402

ROOT = os.path.dirname(_SCRIPTS)
RECORD = "config/shipped-targets.json"
# The project files this job opens, for conflict_guard.py: the record alone, which
# atomic_write compares. Every other path here is read in the template checkout.
PROJECT_READS = ("config/shipped-targets.json",)
PROJECT_PATHS_NOT_READ = (
    ("Makefile", "read in the template checkout"),
    ("scripts/check_structure.py", "read in the template checkout"),
    ("tests/conftest.py", "read in the template checkout"),
)
SCHEMA = "keel-shipped-targets/1"
# A config file (config/project.json, pyproject.toml) decides where each of these
# writes, or which code of the project it runs, and a project edits both daily.
ALWAYS = frozenset(
    (
        "demo",
        "eval",
        "fmt-check",
        "lint-py",
        "run",
        "site-data",
        "site-static",
        "trace",
        "typecheck-py",
    )
)
# Where a program's import or a path in a string can resolve: its own directory
# first, then each directory a recipe or a program puts on sys.path.
_MODULE = (".py", "/__init__.py", "/__main__.py")
_SEARCH = ("", "scripts", "scripts/jobs", "src", "tests", "api/rest_fastapi")
_CONFTEST = "tests/conftest.py"
_GATE = "scripts/check_structure.py"
# A string that holds one of these is a message or a pattern, not a path.
_PROSE = frozenset(" \n\t`:*()")


def _digest(text):
    return hashlib.sha256(text.encode("utf-8")).hexdigest()[:16]


def _read(root, rel):
    with open(os.path.join(root, *rel.split("/")), encoding="utf-8") as fh:
        return fh.read()


def _rule_names(line):
    """The targets a logical line opens a rule for, or None: not a rule, or one
    whose name make computes."""
    head = line.split("#")[0]
    names, colon, rest = head.partition(":")
    if not colon or "=" in names or rest.lstrip(":").startswith("="):
        return None
    if "$" in names or "%" in names or names.startswith("."):
        return None
    return names.replace("&", " ").split()


def statements(text):
    """[(target names or None, text)] for each makefile statement: a rule with its
    recipe, or a line outside one. Comments and `.PHONY` lines are left out."""
    out, joined, defines = [], "", 0
    for raw in text.split("\n"):
        joined += raw
        if (len(raw) - len(raw.rstrip("\\"))) % 2:
            joined += "\n"
            continue
        line, joined = joined, ""
        words = line.split()
        recipe = line.startswith("\t") or defines
        if not recipe and (not words or words[0][0] == "#" or words[0] == ".PHONY:"):
            continue
        if not line.startswith("\t"):
            defines += "define" in words[:2]
            defines -= words[:1] == ["endef"]
        if recipe and out:
            out[-1] = (out[-1][0], out[-1][1] + "\n" + line)
        else:
            out.append((None if defines else _rule_names(line), line))
    return out


def _words(text):
    kept = "".join(c if c.isalnum() or c in "_./-" else " " for c in text)
    return [w.removeprefix("./") for w in kept.split()]


def _places(root, own, stem, suffixes):
    """Every file *stem* can name from a program in the directory *own*."""
    for base in {own} | set(_SEARCH):
        for suffix in suffixes:
            rel = posixpath.normpath(posixpath.join(base, stem + suffix))
            if not rel.startswith("..") and os.path.isfile(
                os.path.join(root, *rel.split("/"))
            ):
                yield rel


def _module(root, own, dotted):
    """The files importing *dotted* runs: its module and each package above it.
    Empty when the project holds no such module."""
    parts = dotted.split(".")
    found = set(_places(root, own, "/".join(parts), _MODULE))
    for end in range(1, len(parts) if found else 0):
        found.update(_places(root, own, "/".join(parts[:end]), _MODULE[1:2]))
    return found


def _named(root, own, text):
    """The programs *text*, a recipe or a string, names by path or module."""
    before = ""
    for word in _words(text):
        if word.endswith((".py", ".sh")) and not word.startswith("/"):
            yield from _places(root, own, word, ("",))
        elif before == "-m" or "." in word.strip(".") and "/" not in word:
            yield from _module(root, own, word.strip("."))
            if word == "pytest":
                yield from _places(root, "", _CONFTEST, ("",))
        before = word


def _reads(root, rel):
    """The programs the program *rel* imports or names in a string."""
    text, own = _read(root, rel), posixpath.dirname(rel)
    if not rel.endswith(".py"):
        return set(_named(root, own, text))
    try:
        tree = ast.parse(text)
    except SyntaxError:  # noqa: DROP001 -- the file digest still differs from the record, so a target that reaches it runs and reports the error
        return set()
    found, prose = set(), set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Expr):
            prose.add(id(node.value))  # a docstring runs nothing
        elif isinstance(node, ast.Import):
            for alias in node.names:
                found.update(_module(root, own, alias.name))
        elif isinstance(node, ast.ImportFrom):
            above = "/".join([".."] * (node.level - 1)) if node.level else ""
            base = posixpath.join(own, above) if node.level else own
            for alias in node.names:
                name = "%s.%s" % (node.module, alias.name)
                found.update(_module(root, base, name if node.module else alias.name))
            if node.module:
                found.update(_module(root, base, node.module))
        elif (
            isinstance(node, ast.Constant)
            and isinstance(node.value, str)
            and id(node) not in prose
            and not set(node.value) & _PROSE
        ):
            found.update(_named(root, own, node.value))
    return found


class _Programs:
    """The programs reached from a text, with each file read once."""

    def __init__(self, root):
        self.root, self.edges, self.digests = root, {}, {}

    def reached(self, text):
        todo, seen = set(_named(self.root, "", text)), set()
        while todo:
            rel = todo.pop()
            seen.add(rel)
            if rel not in self.edges:
                self.edges[rel] = _reads(self.root, rel)
                self.digests[rel] = _digest(_read(self.root, rel))
            todo |= self.edges[rel] - seen
        return seen


def _split(parts):
    """({target: its statements' text}, [each statement outside a rule])."""
    rules, shared = {}, []
    for names, text in parts:
        if names is None:
            shared.append(text)
        for name in names or ():
            rules[name] = rules[name] + "\n" + text if name in rules else text
    return rules, shared


def shipped(root):
    """The record of the template checkout *root*."""
    text = _read(root, "Makefile")
    rules, shared = _split(statements(text))
    programs = _Programs(root)
    programs.reached("\n".join(shared + sorted(rules.values())))
    return {
        "schema": SCHEMA,
        "programs": programs.digests,
        "shared": [_digest(line) for line in shared],
        "targets": {name: _digest(rule) for name, rule in rules.items()},
    }


def _recorded(root):
    """The project's record, or None when this module cannot use it."""
    try:
        record = json.loads(_read(root, RECORD))
    except (OSError, ValueError):  # noqa: DROP001 -- no record means every target runs, and the sweep prints that reason
        return None
    if not isinstance(record, dict) or record.get("schema") != SCHEMA:
        return None
    if not isinstance(record.get("shared"), list):
        return None
    if not all(isinstance(record.get(key), dict) for key in ("programs", "targets")):
        return None
    return record


def _harmless(line, taken):
    """True when an added statement cannot reach a shipped recipe: an include,
    whose own statements are judged here too, or a variable make expands only on
    use, whose name nothing in *taken* spells."""
    words = line.split()
    if words[0] in ("include", "-include", "sinclude"):
        return True
    name, equals, value = line.partition("=")
    lazy = "$" not in value or not name.rstrip().endswith((":", "+"))
    name = name.rstrip(" ?:+")
    return bool(
        equals
        and lazy
        and name.replace("_", "a").isalnum()
        and not name.startswith("MAKE")
        and name not in taken
    )


def _shared_fault(record, shared, rules, exported):
    """Why the lines outside a rule may change any shipped recipe, or None."""
    left, added = list(record["shared"]), []
    for line in shared:
        if left and _digest(line) == left[0]:
            left.pop(0)
        else:
            added.append(line)
    if left:
        return "a line keel shipped outside any rule changed or is gone"
    own = [line for line in shared if line not in added]
    own += [text for name, text in rules.items() if name in record["targets"]]
    # make passes a variable that is in its environment on to every recipe.
    taken = set(_words(" ".join(own))) | set(exported) | {"SHELL"}
    for line in added:
        if not _harmless(line, taken):
            return "the project added `%s` outside a rule" % line.split("\n")[0]
    return None


def changed_targets(root, makefiles, own_checks=None, exported=()):
    """{target: why it must run again, or None while it is as keel shipped it},
    for each rule of *makefiles*, the text of every makefile the project reads.
    *own_checks* is the directory of checks the project adds to the structure gate,
    and *exported* names the environment make runs under."""
    parts = [part for text in makefiles for part in statements(text)]
    rules, shared = _split(parts)
    record = _recorded(root)
    if record is None:
        why = "%s is absent or cannot be used" % RECORD
        return dict.fromkeys(rules, why)
    makefile = os.path.join(root, "Makefile")
    for name in ("GNUmakefile", "makefile"):
        first = os.path.join(root, name)
        # On a case-insensitive disk `makefile` is the Makefile itself.
        if os.path.exists(first) and not os.path.samefile(first, makefile):
            return dict.fromkeys(rules, "make reads %s in place of Makefile" % name)
    fault = _shared_fault(record, shared, rules, exported)
    if fault:
        return dict.fromkeys(rules, fault)
    programs = _Programs(root)
    outside = programs.reached("\n".join(shared))

    def own_reason(name):
        if name not in record["targets"]:
            return "the project added it"
        if record["targets"][name] != _digest(rules[name]):
            return "its rule changed"
        reached = programs.reached(rules[name]) | outside
        if own_checks and _GATE in reached:
            return "it runs the project's own checks in %s" % own_checks
        for rel in sorted(reached):
            if record["programs"].get(rel) != programs.digests[rel]:
                return "it reaches %s, which is not as keel shipped it" % rel
        return None

    own = {name: own_reason(name) for name in rules}
    calls = {}
    for name, text in rules.items():
        head = text.split("\n")[0].split("#")[0].partition(":")[2]
        called = text if "MAKE" in text else head
        calls[name] = set(called.replace("$(MAKE)", " ").split()) & set(rules)
    out = {}
    for name in rules:
        todo, seen = [name], set()
        out[name] = own[name]
        while todo and out[name] is None:
            at = todo.pop()
            seen.add(at)
            if own[at]:
                out[name] = "it runs `%s`: %s" % (at, own[at])
            todo.extend(calls[at] - seen)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Record what keel shipped behind each make target."
    )
    ap.add_argument("--template", required=True, help="the template checkout")
    args = ap.parse_args(argv)
    try:
        text = json.dumps(shipped(args.template), indent=1, sort_keys=True) + "\n"
        atomic_write.write_if_changed(os.path.join(ROOT, *RECORD.split("/")), text)
    except (OSError, UnicodeDecodeError) as exc:  # noqa: DROP001 -- reported below as the failure it is
        return report(
            ExitCode.FAILED,
            "record_shipped_targets: %s was not written" % RECORD,
            str(exc),
            "make the named file readable or writable, then generate or update again",
        )
    return ExitCode.OK


if __name__ == "__main__":
    finish(main())
