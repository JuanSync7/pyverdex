#!/usr/bin/env python3
"""
title: Coding-practices advisor
kind: script
layer: n/a
summary: Read-only advisory. Flags coding-practice SMELLS - a concrete backend constructed inline instead of injected, a long isinstance chain that wants singledispatch, a hot-path class without __slots__, a resource acquired outside a context manager. Judgment calls that over/under-flag, so advisory only: a smell never fails the build. It reads config/practices.json and config/project.json `practices.profiles` through scripts/config_loader.py, and a config file it cannot use exits CONFIG (scripts/exit_codes.py) naming the file, rather than reporting no smells over an empty registry; `make advise` ignores its status. Stdlib only; runs on Python 3.6+.
"""

import argparse
import ast
import io
import json
import os
import re
import sys
import tokenize

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

import changed_cache  # noqa: E402
import config_loader  # noqa: E402
from exit_codes import ExitCode, finish, report  # noqa: E402

# The doer/domain code an advisory should look at. Transport adapters (api/, mcp/)
# and tests/ are intentionally excluded - speaking a framework's dialect there is
# correct, and test code is not a boundary.
SCAN_ROOTS = ["src", "agents"]

IGNORE_DIRS = {
    ".git",
    "node_modules",
    ".venv",
    "__pycache__",
    "dist",
    "build",
    ".mypy_cache",
    ".ruff_cache",
    ".pytest_cache",
}

_PRAGMA_RE = re.compile(r"^#\s*practice-ok\b\s*:?\s*(.*)$")
_HOTPATH_MARKER = "hot-path"


# --- io helpers (stdlib, 3.6-safe) --------------------------------------------


def _read(path):
    try:
        with io.open(path, encoding="utf-8-sig") as fh:  # strips a BOM if present
            return fh.read()
    except (OSError, UnicodeDecodeError):  # noqa: DROP001 -- a file it cannot read is skipped; check_structure and ruff report it
        return None


def _parse(text):
    try:
        return ast.parse(text)
    except (SyntaxError, ValueError):  # noqa: DROP001 -- a file that does not parse is ruff's finding; this check judges what parses
        return None


def _rel(path):
    return os.path.relpath(path, ROOT).replace(os.sep, "/")


def _py_files(base):
    out = []
    # The trees the checkout declares left out (changed_cache.left_out_trees),
    # asked once per walk, as check_structure's walk leaves them out.
    left_out = changed_cache.left_out_trees(ROOT).dirs
    if os.path.realpath(base) in left_out:
        return out
    for dirpath, dirnames, filenames in os.walk(base):
        dirnames[:] = [
            d
            for d in dirnames
            if d not in IGNORE_DIRS
            and not d.startswith(".")
            and os.path.realpath(os.path.join(dirpath, d)) not in left_out
        ]
        # Stays INSIDE the walk loop: hoisting it out would drop the prune above.
        out.extend(os.path.join(dirpath, fn) for fn in filenames if fn.endswith(".py"))
    return out


def _comment_lines(text, needle):
    """Line numbers of `# ...<needle>...` comments (tokenize, so a `#` inside a
    string is never mistaken for a comment)."""
    out = set()
    try:
        for tok in tokenize.generate_tokens(io.StringIO(text).readline):
            if tok.type == tokenize.COMMENT and needle in tok.string:
                out.add(tok.start[0])
    except (tokenize.TokenError, IndentationError, SyntaxError, ValueError):  # noqa: DROP001 -- every caller passes text ast.parse accepted, and such text tokenizes
        pass
    return out


def _pragma_lines(text):
    """line number -> reason for every `# practice-ok[: reason]` comment."""
    out = {}
    try:
        for tok in tokenize.generate_tokens(io.StringIO(text).readline):
            if tok.type == tokenize.COMMENT:
                m = _PRAGMA_RE.fullmatch(tok.string.strip())
                if m:
                    out[tok.start[0]] = m.group(1).strip()
    except (tokenize.TokenError, IndentationError, SyntaxError, ValueError):  # noqa: DROP001 -- every caller passes text ast.parse accepted, and such text tokenizes
        pass
    return out


def _suppressed(line, pragma):
    return line in pragma


# --- config -------------------------------------------------------------------


def load_registry():
    """The vendor-neutral practices registry (config/practices.json), read
    through scripts/config_loader.py; raises its ConfigError when the file is
    absent or cannot be used, so no registry is never read as an empty one."""
    return config_loader.read(ROOT, config_loader.PRACTICES_FILE)


def profiles_on():
    """Set of domain profiles config/project.json `practices.profiles` enables,
    resolved through scripts/config_loader.py: an absent key is its declared
    default, no profile, and a value of the wrong type raises ConfigError."""
    path = ("practices", "profiles")
    prof = config_loader.resolve(
        config_loader.read(ROOT), config_loader.rows(path), config_loader.CONFIG_FILE
    )[path]
    return {k for k, v in prof.items() if v is True and not k.startswith("_")}


# --- smell detectors (pure: take an AST, return findings) ---------------------


def _callee_name(func):
    if isinstance(func, ast.Name):
        return func.id
    if isinstance(func, ast.Attribute):
        return func.attr
    return None


def _is_true(node):
    if isinstance(node, ast.Constant):  # 3.8+
        return node.value is True
    return (
        node.__class__.__name__ == "NameConstant"
        and getattr(node, "value", None) is True
    )


def find_di_inline(tree, provider_names):
    """A registered provider constructor called anywhere (not passed in)."""
    prov = set(provider_names or [])
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Call):
            name = _callee_name(node.func)
            if name and name in prov:
                out.append(
                    {
                        "kind": "dependency-injection",
                        "line": getattr(node, "lineno", 0),
                        "message": "provider '%s' constructed inline; "
                        "inject it via a parameter instead" % name,
                    }
                )
    return out


def _isinstance_subject(test):
    """The dumped first-arg of an ``isinstance(x, ...)`` test, else None."""
    if (
        isinstance(test, ast.Call)
        and _callee_name(test.func) == "isinstance"
        and test.args
    ):
        return ast.dump(test.args[0])
    return None


def find_isinstance_chains(tree, min_branches=3):
    """An if/elif chain with >= min_branches isinstance tests on ONE subject."""
    out = []
    consumed = set()
    for node in ast.walk(tree):
        if not isinstance(node, ast.If) or id(node) in consumed:
            continue
        subj = _isinstance_subject(node.test)
        if subj is None:
            continue
        count, cur = 1, node
        while (
            len(cur.orelse) == 1
            and isinstance(cur.orelse[0], ast.If)
            and _isinstance_subject(cur.orelse[0].test) == subj
        ):
            cur = cur.orelse[0]
            consumed.add(id(cur))
            count += 1
        if count >= min_branches:
            out.append(
                {
                    "kind": "singledispatch-over-isinstance",
                    "line": getattr(node, "lineno", 0),
                    "message": "%d isinstance branches on one value; "
                    "consider functools.singledispatch" % count,
                }
            )
    return out


def _has_slots(cls):
    for stmt in cls.body:
        if isinstance(stmt, ast.Assign):
            targets = stmt.targets
        elif isinstance(stmt, ast.AnnAssign):
            targets = [stmt.target]
        else:
            continue
        if any(isinstance(t, ast.Name) and t.id == "__slots__" for t in targets):
            return True
    return False


def _dataclass_slots(cls):
    for dec in cls.decorator_list:
        if isinstance(dec, ast.Call) and _callee_name(dec.func) == "dataclass":
            for kw in dec.keywords:
                if kw.arg == "slots" and _is_true(kw.value):
                    return True
    return False


def find_hotpath_no_slots(tree, marker_lines):
    """A class tagged `# hot-path` that declares neither __slots__ nor
    dataclass(slots=True)."""
    out = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        start = getattr(node, "lineno", 0)
        dec_lines = [getattr(d, "lineno", start) for d in node.decorator_list]
        top = min([start] + dec_lines)
        marked = any(top - 2 <= ln <= start for ln in marker_lines)
        if not marked or _has_slots(node) or _dataclass_slots(node):
            continue
        out.append(
            {
                "kind": "slots-hot-path",
                "line": start,
                "message": "class '%s' is marked hot-path but has no "
                "__slots__ / dataclass(slots=True)" % node.name,
            }
        )
    return out


def find_acquire_no_cm(tree, acquire_names):
    """A resource-acquiring call bound by a plain assignment (not a ``with``)."""
    acq = {n.split(".")[-1] for n in (acquire_names or [])}
    out = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Assign) and isinstance(node.value, ast.Call):
            name = _callee_name(node.value.func)
            if name and name in acq:
                out.append(
                    {
                        "kind": "resource-context-manager",
                        "line": getattr(node, "lineno", 0),
                        "message": "'%s' acquired outside a `with`; "
                        "use a context manager" % name,
                    }
                )
    return out


# --- scan ---------------------------------------------------------------------


def _enabled(registry):
    """{practice_id: status_string} for the advisory practices in the registry."""
    status = {}
    for p in registry.get("practices") or []:
        # A docs-subject practice is prose, not an AST smell: review_docs reads it.
        if (
            isinstance(p, dict)
            and p.get("tier") == "advisory"
            and p.get("subject", "code") == "code"
        ):
            status[p.get("id")] = str(p.get("status", ""))
    return status


def scan(registry, on_profiles):
    """Walk SCAN_ROOTS and return (findings, empty_pragmas).

    A practice runs only when its registry status starts with 'on'; a domain
    practice additionally requires its profile to be enabled."""
    tokens = registry.get("tokens") or {}
    providers = tokens.get("provider_constructors") or []
    acquire = tokens.get("acquire_apis") or []
    status = _enabled(registry)

    def on(pid):
        return status.get(pid, "").startswith("on")

    cm = next(
        (
            p
            for p in registry.get("practices") or []
            if isinstance(p, dict) and p.get("id") == "resource-context-manager"
        ),
        {},
    )
    cm_active = on("resource-context-manager") and cm.get("profile") in on_profiles

    findings, empty_pragmas = [], []
    for base_name in SCAN_ROOTS:
        base = os.path.join(ROOT, base_name)
        if not os.path.isdir(base):
            continue
        for path in _py_files(base):
            text = _read(path)
            if text is None:
                continue
            tree = _parse(text)
            if tree is None:
                continue
            rel, pragma = _rel(path), _pragma_lines(text)
            for ln, reason in pragma.items():
                if reason == "":
                    empty_pragmas.append("%s:%d" % (rel, ln))
            raw = []
            if on("dependency-injection"):
                raw += find_di_inline(tree, providers)
            if on("singledispatch-over-isinstance"):
                raw += find_isinstance_chains(tree)
            if on("slots-hot-path"):
                raw += find_hotpath_no_slots(
                    tree, _comment_lines(text, _HOTPATH_MARKER)
                )
            if cm_active:
                raw += find_acquire_no_cm(tree, acquire)
            for f in raw:
                # PERF401 suppressed: an extend+genexp of a 4-key dict literal
                # built from `f` reads worse, and this list is single-digit.
                # The suppression rides the CALL, not the dict literal: ruff reports
                # PERF401 at the append, and `ruff format` exploding the argument
                # onto its own line silently carried the pragma off that line.
                findings.append(  # noqa: PERF401
                    {
                        "kind": f["kind"],
                        "loc": "%s:%d" % (rel, f["line"]),
                        "message": f["message"],
                        "suppressed": _suppressed(f["line"], pragma),
                    }
                )
    return findings, empty_pragmas


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Advisory: flag coding-practice smells (DI-inline, isinstance "
        "chains, hot-path without __slots__, ...). Never fails the build."
    )
    ap.add_argument("--json", action="store_true", help="emit active findings as JSON")
    args = ap.parse_args(argv)

    try:
        registry, profiles = load_registry(), profiles_on()
    except config_loader.ConfigError as exc:
        return report(
            ExitCode.USAGE if config_loader.is_conflict(exc) else ExitCode.CONFIG,
            "coding-practices: refused before any file was scanned",
            str(exc),
            "correct the config file it names, then run `make advise` again",
        )
    findings, empty_pragmas = scan(registry, profiles)
    active = [f for f in findings if not f["suppressed"]]

    if args.json:
        json.dump(active, sys.stdout, indent=2, sort_keys=True)
        sys.stdout.write("\n")
        return ExitCode.SUCCESS

    for loc in empty_pragmas:
        print("coding-practices: suppression with no reason at %s" % loc)

    if not active:
        print("coding-practices: no smells found.  (advisory)")
        return ExitCode.SUCCESS

    print(
        "coding-practices: scanning for practice smells "
        "(advisory; never fails the build)"
    )
    for f in sorted(active, key=lambda x: (x["kind"], x["loc"])):
        print("  [%s] %s" % (f["kind"], f["loc"]))
        print("      %s" % f["message"])
        print("      fix: apply the practice, or add `# practice-ok: <reason>`")
    print(
        "coding-practices: %d smell(s); %d suppressed.  "
        "(advisory - review, don't obey)" % (len(active), len(findings) - len(active))
    )
    return ExitCode.SUCCESS


if __name__ == "__main__":
    finish(main())
