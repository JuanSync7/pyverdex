"""
title: Integration — a process ends only through the exit helper, and the exit-code table is the enum
kind: tests
layer: n/a
summary: Gates that make every Python and shell script end through the exit helper, so its last line names the exit code and the reason. They also hold the exit-code table to the enum and fail a shared module that ends the process.

docs/guides/limits-and-troubleshooting.md states which exits are accepted. The one
accepted `os._exit` is a call inside the child branch of a fork. A nested def with its
own `pid` is refused on purpose. Argparse's own usage exit is accepted only while
ExitCode.USAGE is 2.

An assignment that catches a status-returning call is judged without following the order
of the code, so the entry line is `finish(main())`: a result copied to a second name
first counts as dropped. Catching SystemExit, or handing it to pytest's `raises`, is not
an exit.

Only an entry point ends the process. config/project.json
`import_layers.may_end_the_process` names a shared module that may, with a reason.

The gate cannot see, in Python:

- an uncaught exception, or a bound status overwritten before `finish` reads it
- a dynamic getattr name, or a signal target computed at run time
- a parser that a factory returns, an attribute holds or a parameter receives, and
  `self.error()` in a subclass
- a `python -c` string in a makefile, or a status dropped through another callable, such
  as `asyncio.run(main())`

And in a shell script:

- `set -e`, what a `trap` runs, `exec`, `kill` or an `sh -c` string
- a pathname or brace expansion in a command name
- a script that falls off its end after some other ending

A shell command named by an expansion, or an `eval`, is a finding because the gate
cannot judge it. So is a file it cannot read to its end. `shell.enabled` switches the
shell tools only, never these findings.

Findings go to scripts/expiring_tier.py as `exit-helper` and `exit-shared-module`: red
in the template, a warning in a generated project while its baseline records them.
`exit-held-status` only ever warns, because the rule still flags ordinary scripts.
test_exit_gate_proof.py plants each fault and stays in the template.
"""

import ast
import collections
import contextlib
import copy
import io
import os
import re
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))
sys.path.insert(0, str(_ROOT / "tests"))

import check_structure as cs  # noqa: E402
import exit_code_table as et  # noqa: E402
import expiring_tier  # noqa: E402
import git_tree  # noqa: E402
import shell_gate  # noqa: E402

import source_tree as st  # noqa: E402

pytestmark = pytest.mark.integration

# The attribute names that end a process when called: `sys.exit`, `os._exit`,
# and an argparse parser's own `exit`. Only `os._exit` in the child branch of a
# fork is accepted, and only by the shape _child_exit_calls reads.
_EXIT_ATTRIBUTES = ("exit", "_exit")
# The builtins the `site` module adds for the interactive prompt.
_EXIT_BUILTINS = ("exit", "quit")
_EXIT_EXCEPTION = "SystemExit"
# {module: names} whose import under any name is an exit the walk would not
# otherwise recognise at its call.
_EXIT_IMPORTS = {
    "sys": ("exit",),
    "os": ("_exit", "abort"),
    "builtins": (*_EXIT_BUILTINS, _EXIT_EXCEPTION),
}
# The module whose attributes are the builtins, and the name every module
# already holds it under without importing it.
_BUILTINS_MODULE = "builtins"
_BUILTINS_GLOBAL = "__builtins__"
# (module, function): the one call that, handed SystemExit, asserts on an exit
# instead of causing one.
_EXPECTING_CALL = ("pytest", "raises")
# `report(code, what, on, next_step)` and `fail(...)`: the parts after the code.
_MESSAGE_PARTS = ("what", "on", "next_step")
_MESSAGE_CALLS = ("report", "fail")
_FINISH = "finish"
# The helper is one module under one import name; this is the other spelling.
_SECOND_NAME = "scripts." + et.HELPER_MODULE


def _builtins_names(tree):
    """The names under which *tree* can reach the builtins module."""
    names = {_BUILTINS_GLOBAL}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            names.update(
                alias.asname or alias.name
                for alias in node.names
                if alias.name == _BUILTINS_MODULE
            )
    return names


def _is_exit_exception(node, builtins_names):
    """True when *node* is `SystemExit`, bare or as an attribute of builtins."""
    if isinstance(node, ast.Name):
        return node.id == _EXIT_EXCEPTION
    return (
        isinstance(node, ast.Attribute)
        and node.attr == _EXIT_EXCEPTION
        and isinstance(node.value, ast.Name)
        and node.value.id in builtins_names
    )


def _expecting_call(tree):
    """A predicate: is this call the test library's `raises`? It is when the
    callee is `<name>.raises` and `<name>` is that library imported, or a bare
    name that `from <library> import raises` binds. A function a module
    defines under the same name is not."""
    library, function = _EXPECTING_CALL
    modules, names = set(), set()
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            modules.update(
                alias.asname or alias.name
                for alias in node.names
                if alias.name == library
            )
        elif (
            isinstance(node, ast.ImportFrom)
            and node.level == 0
            and node.module == library
        ):
            names.update(
                alias.asname or alias.name
                for alias in node.names
                if alias.name == function
            )

    def expecting(func):
        if isinstance(func, ast.Name):
            return func.id in names
        return (
            isinstance(func, ast.Attribute)
            and func.attr == function
            and isinstance(func.value, ast.Name)
            and func.value.id in modules
        )

    return expecting


def _caught_or_expected(tree, builtins_names):
    """The ids of the SystemExit references that catch or expect an exit: the
    type of an `except` clause, or an argument of the test library's `raises`,
    in either place the exception itself or a tuple that holds it. A
    SystemExit any deeper in such an expression is being called or raised
    there, and is not allowed."""
    allowed = set()
    expecting = _expecting_call(tree)
    for node in ast.walk(tree):
        holders = []
        if isinstance(node, ast.ExceptHandler) and node.type is not None:
            holders.append(node.type)
        elif isinstance(node, ast.Call) and expecting(node.func):
            holders.extend(node.args)
            holders.extend(kw.value for kw in node.keywords)
        for holder in holders:
            items = holder.elts if isinstance(holder, ast.Tuple) else [holder]
            for item in items:
                if _is_exit_exception(item, builtins_names):
                    allowed.add(id(item))
                    # The `builtins` in `builtins.SystemExit` is no exit.
                    allowed.update(id(n) for n in ast.walk(item))
    return allowed


# The one way a process may end without the helper: os._exit called in the child
# branch of a fork. The os documentation says os._exit "should normally only be
# used in the child process after a fork()"; finish(main()) there would run the
# parent's cleanup handlers in the child. The rule is by shape, not by a
# per-line reason: os._exit is accepted only as a call inside the child branch of
# a fork (see _child_exit_calls). The argument is not judged. Each row is
# (module, attribute), read through the names _module_names resolves: a name
# only module-scope plain imports bind, so a def's own import or a star import
# never lends one.
_FORK_CALLS = (("os", "fork"), ("os", "forkpty"), ("pty", "fork"))
_CHILD_EXIT = (("os", "_exit"),)
_SCOPE_DEFS = (ast.FunctionDef, ast.AsyncFunctionDef)
# A def, lambda or class inside a branch is a new scope: its code is not the branch's.
_NEW_SCOPES = (*_SCOPE_DEFS, ast.Lambda, ast.ClassDef)
# (comparison operator, pid on the left) rows of the tests that name a branch.
_CHILD_COMPARES = ((ast.Eq, True), (ast.Eq, False))
_PARENT_COMPARES = (
    (ast.NotEq, True),
    (ast.NotEq, False),
    (ast.Gt, True),
    (ast.Lt, False),
)


def _bound_names(node):
    """The (name, module) pairs *node* binds: module is the module a plain
    `import` gives the name, and None for any other binding."""
    if isinstance(node, ast.Import):
        for alias in node.names:
            if alias.asname:
                yield alias.asname, alias.name
            else:
                head = alias.name.split(".")[0]
                yield head, head
    elif isinstance(node, ast.ImportFrom):
        for alias in node.names:
            yield alias.asname or alias.name, None
    elif isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
        yield node.id, None
    elif isinstance(node, ast.arg):
        yield node.arg, None
    elif isinstance(node, (*_SCOPE_DEFS, ast.ClassDef)):
        yield node.name, None
    elif isinstance(node, (ast.ExceptHandler, ast.MatchAs, ast.MatchStar)):
        if node.name:
            yield node.name, None
    elif isinstance(node, ast.MatchMapping) and node.rest:
        yield node.rest, None
    elif isinstance(node, (ast.Global, ast.Nonlocal)):
        for name in node.names:
            yield name, None


def _walk_scope(roots):
    """Each node under *roots* that belongs to their scope: a nested def, lambda or
    class is yielded, for the name it binds, and not entered."""
    todo = list(roots)
    while todo:
        node = todo.pop()
        yield node
        if not isinstance(node, _NEW_SCOPES):
            todo.extend(ast.iter_child_nodes(node))


# The statement kinds an import may sit under and still count as module scope. It
# is a list of what is allowed and not of what is refused: a list of refusals
# fails open on any syntax it does not name (a `match` arm was one), and a
# list of allowances fails closed on it.
_MODULE_SCOPE_STATEMENTS = tuple(
    kind
    for kind in (
        ast.If,
        ast.Try,
        getattr(ast, "TryStar", None),
        ast.With,
        ast.For,
        ast.While,
    )
    if kind is not None
)


def _module_scope_statements(body):
    """Each statement of the module body, and each one nested there only under a
    kind of `_MODULE_SCOPE_STATEMENTS`, in any of its bodies."""
    todo = list(body)
    while todo:
        node = todo.pop()
        yield node
        if isinstance(node, _MODULE_SCOPE_STATEMENTS):
            for field in ("body", "orelse", "handlers", "finalbody"):
                for child in getattr(node, field, ()):
                    if isinstance(child, ast.ExceptHandler):
                        todo.extend(child.body)
                    else:
                        todo.append(child)


def _module_names(tree, module):
    """The names that mean *module* in *tree*: a name whose every binding anywhere
    in the module is a plain import of that module made in the module's own
    scope (the module body, or nested there only in if, try, with, for or while,
    never in a def, lambda, class or any other statement kind, `match` included).
    A `from ... import *` anywhere in the module could rebind any name, so it
    leaves none."""
    if any(
        isinstance(n, ast.ImportFrom) and any(a.name == "*" for a in n.names)
        for n in ast.walk(tree)
    ):
        return set()
    module_scope = {id(n) for n in _module_scope_statements(tree.body)}
    good, bad = set(), set()
    for node in ast.walk(tree):
        for name, bound in _bound_names(node):
            (good if bound == module and id(node) in module_scope else bad).add(name)
    return good - bad


def _names_call(func, calls, modules):
    """True when *func* is `<name>.<attr>` for a (module, attr) row of *calls* and
    <name> is one of the names *modules* gives that module."""
    return (
        isinstance(func, ast.Attribute)
        and isinstance(func.value, ast.Name)
        and any(
            func.attr == attr and func.value.id in modules[module]
            for module, attr in calls
        )
    )


def _fork_pid(node, modules):
    """The name that holds the child's pid when *node* assigns a fork call:
    the target, or the first of a pair of names; else None."""
    if isinstance(node, ast.Assign) and len(node.targets) == 1:
        target = node.targets[0]
    elif isinstance(node, ast.AnnAssign) and node.value is not None:
        target = node.target
    else:
        return None
    if not (
        isinstance(node.value, ast.Call)
        and _names_call(node.value.func, _FORK_CALLS, modules)
    ):
        return None
    if isinstance(target, ast.Name):
        return target.id
    if (
        isinstance(target, ast.Tuple)
        and len(target.elts) == 2
        and all(isinstance(e, ast.Name) for e in target.elts)
    ):
        return target.elts[0].id
    return None


def _is_name(node, name):
    return isinstance(node, ast.Name) and node.id == name


def _is_zero(node):
    # A bool is an int in Python; `pid == False` is not the written zero.
    return (
        isinstance(node, ast.Constant) and type(node.value) is int and node.value == 0
    )


def _compares_to_zero(test, pid, rows):
    """True when *test* is one single comparison of *pid* with 0 that *rows* lists."""
    if not (isinstance(test, ast.Compare) and len(test.ops) == 1):
        return False
    left, right = test.left, test.comparators[0]
    return any(
        isinstance(test.ops[0], op)
        and (
            (_is_name(left, pid) and _is_zero(right))
            if pid_left
            else (_is_zero(left) and _is_name(right, pid))
        )
        for op, pid_left in rows
    )


def _child_branch(node, pid):
    """The statements of the if *node* that run in the forked child, by its test
    alone: the body of `pid == 0`, `0 == pid` or `not pid`; the else of `pid`,
    `pid != 0`, `0 != pid`, `pid > 0` or `0 < pid`. Any other test names none."""
    test = node.test
    if _compares_to_zero(test, pid, _CHILD_COMPARES) or (
        isinstance(test, ast.UnaryOp)
        and isinstance(test.op, ast.Not)
        and _is_name(test.operand, pid)
    ):
        return node.body
    if node.orelse and (
        _is_name(test, pid) or _compares_to_zero(test, pid, _PARENT_COMPARES)
    ):
        return node.orelse
    return []


def _child_exit_calls(tree):
    """The ids of the `os._exit` attributes the rule accepts: os._exit is accepted
    only as a call inside the child branch of a fork. Every one of these holds:
    the call's os is a name only a plain `import os` binds; the call is in the
    child branch (_child_branch) of an if that follows, in the same scope, an
    assignment of os.fork, os.forkpty or pty.fork to a pid name; and the scope
    binds that pid name nowhere else."""
    modules = {m: _module_names(tree, m) for m, _ in (*_FORK_CALLS, *_CHILD_EXIT)}
    accepted = set()
    scopes = [tree, *(n for n in ast.walk(tree) if isinstance(n, _SCOPE_DEFS))]
    for scope in scopes:
        roots = scope.body
        if isinstance(scope, _SCOPE_DEFS):
            roots = [scope.args, *roots]
        nodes = list(_walk_scope(roots))
        for fork in nodes:
            pid = _fork_pid(fork, modules)
            if pid is None:
                continue
            # Every binding of pid counts, nested scopes included: a nested def,
            # lambda or class (with its defaults, decorators and bases) could
            # rebind it through nonlocal, global or a walrus, and one that only
            # has its own local of that name is refused too, on purpose.
            bindings = sum(
                1
                for root in roots
                for n in ast.walk(root)
                for name, _ in _bound_names(n)
                if name == pid
            )
            if bindings != 1:
                continue
            for node in nodes:
                if isinstance(node, ast.If) and node.lineno > fork.lineno:
                    accepted.update(
                        id(inner.func)
                        for inner in _walk_scope(_child_branch(node, pid))
                        if isinstance(inner, ast.Call)
                        and _names_call(inner.func, _CHILD_EXIT, modules)
                    )
    return accepted


def _exit_imports(tree: ast.AST) -> dict[str, str]:
    """The spellings of exit-related modules and their imported symbols."""
    names = {_BUILTINS_GLOBAL: _BUILTINS_MODULE, "getattr": "builtins.getattr"}
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            for alias in node.names:
                head = alias.name.split(".")[0]
                if head in (*_EXIT_IMPORTS, "argparse", "signal"):
                    names[alias.asname or head] = alias.name if alias.asname else head
        elif (
            isinstance(node, ast.ImportFrom)
            and node.level == 0
            and node.module is not None
            and node.module in (*_EXIT_IMPORTS, "argparse", "signal")
        ):
            for alias in node.names:
                names[alias.asname or alias.name] = node.module + "." + alias.name
    return names


def _exit_symbol(node: ast.AST, imports: dict[str, str]) -> str:
    """The imported symbol *node* names, or an empty string."""
    if isinstance(node, ast.Name):
        return imports.get(node.id, "")
    if isinstance(node, ast.Attribute):
        base = _exit_symbol(node.value, imports)
        return base + "." + node.attr if base else ""
    return ""


def _parser_names(tree: ast.AST, imports: dict[str, str]) -> tuple[set[str], set[str]]:
    """Parser instance and constructor names, following local aliases and bases."""
    nodes = list(ast.walk(tree))
    constructors = {
        name for name, symbol in imports.items() if symbol == "argparse.ArgumentParser"
    }
    parsers: set[str] = set()

    def constructor(node: ast.AST) -> bool:
        return _exit_symbol(node, imports) == "argparse.ArgumentParser" or (
            isinstance(node, ast.Name) and node.id in constructors
        )

    while True:
        before = len(constructors), len(parsers)
        for node in nodes:
            if isinstance(node, ast.ClassDef) and any(
                constructor(base) for base in node.bases
            ):
                constructors.add(node.name)
            elif isinstance(node, (ast.Assign, ast.AnnAssign)):
                value = node.value
                if value is None:
                    continue
                targets = (
                    node.targets if isinstance(node, ast.Assign) else [node.target]
                )
                names = {
                    target.id for target in targets if isinstance(target, ast.Name)
                }
                if constructor(value):
                    constructors.update(names)
                elif (
                    isinstance(value, ast.Call)
                    and constructor(value.func)
                    or isinstance(value, ast.Name)
                    and value.id in parsers
                ):
                    parsers.update(names)
        if before == (len(constructors), len(parsers)):
            return parsers, constructors


def _replays_a_signal(
    call: ast.Call, tree: ast.AST, relpath: str, imports: dict[str, str]
) -> bool:
    """Whether os.kill(os.getpid(), ...) sends on a received signal: a
    parameter without a default of the enclosing function, or the target of
    an enclosing for loop whose iterable contains no literal signal. Under
    tests/ only, an imported named signal other than SIGKILL is also accepted.
    A process-group target is never accepted by this exception."""
    if not (
        len(call.args) >= 2
        and _exit_symbol(call.func, imports) == "os.kill"
        and isinstance(call.args[0], ast.Call)
        and _exit_symbol(call.args[0].func, imports) == "os.getpid"
    ):
        return False
    sent = call.args[1]
    if isinstance(sent, ast.Name):
        parents = {
            child: parent
            for parent in ast.walk(tree)
            for child in ast.iter_child_nodes(parent)
        }
        node: ast.AST = call
        while node in parents:
            node = parents[node]
            if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
                args = node.args
                positional = [*args.posonlyargs, *args.args]
                required = positional[: len(positional) - len(args.defaults)]
                required.extend(
                    arg
                    for arg, default in zip(
                        args.kwonlyargs, args.kw_defaults, strict=True
                    )
                    if default is None
                )
                if any(arg.arg == sent.id for arg in required):
                    return True
                break
            if isinstance(node, ast.ClassDef):
                break
            if isinstance(node, ast.For) and _is_name(node.target, sent.id):
                return not any(
                    isinstance(value, ast.Constant)
                    and isinstance(value.value, int)
                    or _exit_symbol(value, imports).startswith("signal.SIG")
                    for value in ast.walk(node.iter)
                )
    symbol = _exit_symbol(sent, imports)
    return (
        relpath.startswith("tests/")
        and symbol.startswith("signal.SIG")
        and symbol != "signal.SIGKILL"
    )


def exit_form_findings(
    tree: ast.Module, relpath: str, usage_code: int | None = 2
) -> list[str]:
    """Each place *tree* ends the process, or names the means to, without the
    helper: `relpath:line: what`."""
    out: list[str] = []
    builtins_names = _builtins_names(tree)
    allowed = _caught_or_expected(tree, builtins_names) | _child_exit_calls(tree)
    imports = _exit_imports(tree)
    parsers, constructors = _parser_names(tree, imports)

    def finding(node: ast.stmt | ast.expr, what: str) -> None:
        out.append(
            "%s:%d: %s -- end the process through `finish(main())` (%s)"
            % (relpath, node.lineno, what, et.HELPER)
        )

    for node in ast.walk(tree):
        if id(node) in allowed:
            continue
        if isinstance(node, ast.Call):
            symbol = _exit_symbol(node.func, imports)
            if symbol == "builtins.getattr" and len(node.args) >= 2:
                module = _exit_symbol(node.args[0], imports)
                name = node.args[1]
                if isinstance(name, ast.Constant) and name.value in _EXIT_IMPORTS.get(
                    module, ()
                ):
                    finding(
                        node, "`getattr(%s, %r)` names an exit" % (module, name.value)
                    )
            elif symbol in ("os.kill", "os.killpg") and node.args:
                target = node.args[0]
                if _is_zero(target) or (
                    isinstance(target, ast.Call)
                    and _exit_symbol(target.func, imports)
                    in ("os.getpid", "os.getpgrp")
                ):
                    if _replays_a_signal(node, tree, relpath, imports):
                        continue
                    finding(node, "`%s` targets this process or its group" % symbol)
            elif usage_code != 2 and (
                symbol == "argparse.ArgumentParser"
                or isinstance(node.func, ast.Name)
                and node.func.id in constructors
            ):
                finding(
                    node, "`ArgumentParser` uses exit 2, which is not ExitCode.USAGE"
                )
            elif (
                isinstance(node.func, ast.Attribute)
                and node.func.attr == "error"
                and (
                    isinstance(node.func.value, ast.Name)
                    and node.func.value.id in parsers
                    or isinstance(node.func.value, ast.Call)
                    and (
                        _exit_symbol(node.func.value.func, imports)
                        == "argparse.ArgumentParser"
                        or isinstance(node.func.value.func, ast.Name)
                        and node.func.value.func.id in constructors
                    )
                )
            ):
                finding(node, "`parser.error` ends the process here")
        if (
            isinstance(node, ast.Attribute)
            and _exit_symbol(node, imports) == "os.abort"
        ):
            finding(node, "`os.abort` ends the process here")
        elif isinstance(node, ast.Attribute) and node.attr in _EXIT_ATTRIBUTES:
            finding(node, "`.%s` ends the process here" % node.attr)
        elif (
            isinstance(node, ast.Attribute)
            and node.attr in _EXIT_IMPORTS[_BUILTINS_MODULE]
            and isinstance(node.value, ast.Name)
            and node.value.id in builtins_names
        ):
            finding(node, "`%s.%s` ends the process here" % (node.value.id, node.attr))
        elif isinstance(node, ast.Name) and node.id in _EXIT_BUILTINS:
            finding(node, "the builtin `%s` ends the process here" % node.id)
        elif isinstance(node, ast.Name) and node.id == _EXIT_EXCEPTION:
            finding(node, "`%s` is raised or named here" % _EXIT_EXCEPTION)
        elif isinstance(node, ast.ImportFrom) and node.level == 0:
            for alias in node.names:
                if alias.name in _EXIT_IMPORTS.get(node.module or "", ()):
                    finding(node, "imports `%s.%s`" % (node.module, alias.name))
                if "%s.%s" % (node.module, alias.name) == _SECOND_NAME:
                    finding(node, "imports the helper as `%s`" % _SECOND_NAME)
            if node.module == _SECOND_NAME:
                finding(node, "imports the helper as `%s`" % _SECOND_NAME)
        elif isinstance(node, ast.Import):
            for alias in node.names:
                if alias.name == _SECOND_NAME:
                    finding(node, "imports the helper as `%s`" % _SECOND_NAME)
    return sorted(out)


def _blank_literal(node):
    """True when *node* is a string literal with nothing in it but space."""
    return (
        isinstance(node, ast.Constant)
        and isinstance(node.value, str)
        and not node.value.strip()
    )


def message_findings(tree, relpath):
    """Each `report` or `fail` call of the helper in *tree* that does not carry
    its three message parts, or carries a blank literal one. A starred or
    `**` argument is a finding: the parts could not be counted."""
    out = []
    bindings = et.helper_bindings(tree)
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        symbol = et.helper_symbol(node.func, bindings)
        if symbol not in _MESSAGE_CALLS:
            continue
        where = "%s:%d: `%s`" % (relpath, node.lineno, symbol)
        if any(isinstance(a, ast.Starred) for a in node.args) or any(
            kw.arg is None for kw in node.keywords
        ):
            out.append(
                "%s is called with a starred argument, so its message parts "
                "cannot be counted -- name each part" % where
            )
            continue
        given = dict(zip(_MESSAGE_PARTS, node.args[1:], strict=False))
        given.update({kw.arg: kw.value for kw in node.keywords})
        for part in _MESSAGE_PARTS:
            if part not in given:
                out.append(
                    "%s has no `%s` part -- say what failed, on which input "
                    "and what to do next" % (where, part)
                )
            elif _blank_literal(given[part]) or _is_none(given[part]):
                out.append("%s has a blank `%s` part" % (where, part))
    return sorted(out)


def _is_none(node):
    return isinstance(node, ast.Constant) and node.value is None


def _target_structure(target):
    """The structure of a binding target, independent of load/store context."""
    target = copy.deepcopy(target)
    for node in ast.walk(target):
        if hasattr(node, "ctx"):
            node.ctx = ast.Load()
    return ast.dump(target)


class _EntryBindings(ast.NodeTransformer):
    """Present structured entry targets as names to the status reader."""

    def __init__(self, targets, augmented):
        self.targets = targets
        self.augmented = augmented

    def visit_Attribute(self, node):
        name = self.targets.get(_target_structure(node))
        if name is not None:
            return ast.copy_location(ast.Name(id=name, ctx=node.ctx), node)
        return self.generic_visit(node)

    visit_Subscript = visit_Attribute

    def visit_AugAssign(self, node):
        node = self.generic_visit(node)
        if id(node) in self.augmented:
            return ast.copy_location(
                ast.Assign(targets=[node.target], value=node.value), node
            )
        return node


def _entry_binding_tree(tree):
    """A copy with attribute, subscript and augmented call bindings as names,
    and each synthetic name mapped to the source spelling it stands for."""
    functions = {n.name for n in tree.body if isinstance(n, ast.FunctionDef)}
    candidates = [
        node
        for block in et.entry_blocks(tree)
        for node in ast.walk(block)
        if isinstance(node, (ast.Assign, ast.AnnAssign, ast.AugAssign))
        and isinstance(node.value, ast.Call)
        and isinstance(node.value.func, ast.Name)
        and node.value.func.id in functions
    ]
    if not candidates:
        return tree, {}
    # Copy together so candidates still refer to nodes in the copied tree.
    tree, candidates = copy.deepcopy((tree, candidates))
    targets, augmented, spellings = {}, set(), {}
    for node in candidates:
        if isinstance(node, ast.AugAssign):
            augmented.add(id(node))
        bound = node.targets if isinstance(node, ast.Assign) else [node.target]
        for target in bound:
            for item in ast.walk(target):
                if isinstance(item, (ast.Attribute, ast.Subscript)) and isinstance(
                    item.ctx, ast.Store
                ):
                    key = _target_structure(item)
                    # A spelling no real name can have avoids aliasing a local.
                    name = targets.setdefault(key, "<exit-target-%d>" % len(targets))
                    spellings.setdefault(name, ast.unparse(item))
    normalizer = _EntryBindings(targets, augmented)
    for block in et.entry_blocks(tree):
        normalizer.visit(block)
    return tree, spellings


def entry_findings(tree, relpath, quiet_names, *, exercises_helper=False):
    """Each way *tree*'s entry block fails to end through the helper: a
    `finish` call outside the block, every return `read_tree` cannot follow to
    a member, an entry block that hands `finish` nothing while the module
    binds the helper, and any result a call of a module function drops.
    *exercises_helper* is the helper's own unit test, which calls `finish` to
    assert on it."""
    # Keep the shared reader's status grammar and the baseline finding text.
    tree, spellings = _entry_binding_tree(tree)
    out = []
    bindings = et.helper_bindings(tree)
    blocks = et.entry_blocks(tree)
    handed = et.finish_calls(tree, bindings)
    covered_main_drops = set()
    in_block = {id(call) for call in handed}
    for node in ast.walk(tree):
        if (
            isinstance(node, ast.Call)
            and et.helper_symbol(node.func, bindings) == _FINISH
            and id(node) not in in_block
            and not exercises_helper
        ):
            out.append(  # noqa: PERF401 -- one finding per line reads plainer
                '%s:%d: `finish` is called outside the `if __name__ == "__main__":` '
                "block -- return the member to `main`'s caller, or call `fail`"
                % (relpath, node.lineno)
            )
    if handed:
        out.extend(et.read_tree(tree, relpath, quiet_names).findings)
    elif blocks and (bindings[0] or bindings[1]):
        out.append(
            "%s:%d: the entry block hands nothing to `finish`, so the status "
            "`main` returns is dropped -- write `finish(main())` (%s)"
            % (relpath, blocks[0].lineno, et.HELPER)
        )
        # The older finding already covers main's dropped status in this block;
        # keeping its text and emitting it once preserves project baselines.
        covered_main_drops = {id(node) for node in ast.walk(blocks[0])}
    out.extend(
        "%s:%d: the entry block drops what `%s` returns, so the process "
        "exits 0 whatever it found -- write `finish(%s())` with `%s` "
        "returning members (%s), or return nothing from it"
        % (relpath, node.lineno, name, name, name, et.HELPER)
        for node, name in et.dropped_results(tree)
        if name != "main" or id(node) not in covered_main_drops
    )
    # A finding names what the author wrote, never a synthetic target name.
    for name, spelling in spellings.items():
        out = [finding.replace(name, spelling) for finding in out]
    return sorted(out)


def _mirror_test(relpath):
    """The unit test that mirrors the script at *relpath* (tests/AGENTS.md)."""
    directory, name = os.path.split(relpath)
    return "tests/unit/%s/test_%s" % (directory, name)


def helper_findings(root):
    """Every finding of the first gate over the tree at *root*, with the count
    of files walked and of entry blocks judged. Raises st.SourceTreeError when there
    is nothing to walk."""
    files = st.python_files(root)
    if not files:
        raise st.SourceTreeError("%s: no Python file to judge -- zero items" % root)
    members = et.read_members(str(root))
    quiet = frozenset(m.name for m in members if m.value == 0)
    known = {m.name for m in members}
    usage_code = next((m.value for m in members if m.name == "USAGE"), None)
    findings, entries = [], 0
    for relpath in files:
        tree = st.parse(root, relpath)
        if relpath != et.HELPER:
            findings.extend(exit_form_findings(tree, relpath, usage_code))
        # The helper's mirror unit test calls it with bad arguments on purpose.
        exercises = relpath == _mirror_test(et.HELPER)
        if not exercises:
            findings.extend(message_findings(tree, relpath))
            findings.extend(et.code_findings(tree, relpath, quiet))
        findings.extend(
            entry_findings(tree, relpath, quiet, exercises_helper=exercises)
        )
        entries += len(et.entry_blocks(tree))
        bindings = et.helper_bindings(tree)
        findings.extend(
            "%s:%d: names %s.%s, which %s does not define"
            % (relpath, node.lineno, et.ENUM, node.attr, et.HELPER)
            for node in ast.walk(tree)
            if isinstance(node, ast.Attribute)
            and et.helper_symbol(node.value, bindings) == et.ENUM
            and node.attr not in known
            # `ExitCode.__members__` reads the class, it names no member.
            and not node.attr.startswith("__")
        )
    # `read_tree` and `code_findings` both judge the code of a call an entry
    # function reaches; one line per defect.
    findings = sorted(set(findings))
    return {"files": len(files), "entries": entries, "findings": findings}


# The helper calls that end the process. `passthrough` only marks a wrapped
# tool's status for `finish` and returns it, so a module may call it anywhere.
_ENDING_CALLS = ("fail", "finish")
_TESTS = "tests/"


def library_findings(root):
    """Every call that ends the process in a module another project module
    imports, outside that module's entry block, with the count of such
    modules judged. Tests importing a module do not make it shared: a test
    imports scripts to drive their `main`. config/project.json
    `import_layers.may_end_the_process` names a module that may, with its
    reason; an entry that names no shared module calling the helper is
    stale and a finding."""
    files = st.python_files(root)
    if not files:
        raise st.SourceTreeError("%s: no Python file to judge -- zero items" % root)
    policy = st.import_layers(root)
    exempt = policy["may_end_the_process"]
    importers = {}
    for importer, _lineno, imported in st.import_edges(
        root, files, policy["search_roots"]
    ):
        if not importer.startswith(_TESTS) and imported != et.HELPER:
            importers.setdefault(imported, importer)
    findings, enders = [], set()
    for relpath in sorted(importers):
        tree = st.parse(root, relpath)
        bindings = et.helper_bindings(tree)
        entry = {id(n) for block in et.entry_blocks(tree) for n in ast.walk(block)}
        for node in ast.walk(tree):
            if not isinstance(node, ast.Call) or id(node) in entry:
                continue
            name = et.helper_symbol(node.func, bindings)
            if name not in _ENDING_CALLS:
                continue
            enders.add(relpath)
            if relpath in exempt:
                continue
            findings.append(
                "%s:%d: %s is imported by %s, so it must raise or return, never end "
                "the process; return to the entry point and let it call finish"
                % (relpath, node.lineno, name, importers[relpath])
            )
    findings.extend(
        "config/project.json: import_layers.may_end_the_process names `%s`, which "
        "is no shared module that ends the process; delete the entry" % relpath
        for relpath in sorted(exempt)
        if relpath not in enders
    )
    return {"modules": len(importers), "findings": sorted(findings)}


# --- shell scripts -----------------------------------------------------------------

# The words that open or close a compound command and never name a command.
_SH_RESERVED = frozenset(
    ("!", "{", "}", "if", "then", "else", "elif", "fi", "do", "done", "while")
    + ("until", "case", "esac", "time")
)
# Where the reader is in a `case`: after `case`, after its subject, among
# the patterns of a clause, and in a clause's body.
_SH_CASE_SUBJECT, _SH_CASE_IN = "subject", "in"
_SH_CASE_PATTERN, _SH_CASE_BODY = "pattern", "body"
_SH_EXIT, _SH_FAIL, _SH_PASS = "exit", "exit_fail", "exit_passthrough"
_SH_ENDINGS = (_SH_EXIT, _SH_FAIL, _SH_PASS)
_SH_RETURN = "return"
_SH_EVAL = "eval"
_SH_TRAP = "trap"
# How the action of a script's own EXIT trap starts: the helper's line first.
_SH_TRAP_LINE = 'exit_line "$?"'
# The escapes bash decodes inside `$'...'`: a letter or quote, an octal,
# `\xHH`, `\uHHHH`, `\UHHHHHHHH` and `\cX`.
_SH_ANSI_C_ESCAPE = re.compile(
    r"\\(?:([abeEfnrtv\\'\"?])|([0-7]{1,3})|x([0-9A-Fa-f]{1,2})"
    r"|u([0-9A-Fa-f]{1,4})|U([0-9A-Fa-f]{1,8})|c(.))",
    re.DOTALL,
)
_SH_ANSI_C_SIMPLE = {
    "a": "\a",
    "b": "\b",
    "e": "\x1b",
    "E": "\x1b",
    "f": "\f",
    "n": "\n",
    "r": "\r",
    "t": "\t",
    "v": "\v",
    "\\": "\\",
    "'": "'",
    '"': '"',
    "?": "?",
}
_SH_SOURCE = (".", "source")
# Words that run the command after them as it is, so `command exit 3` is an
# exit; `command -v` and `-V` only describe it.
_SH_PREFIXES = ("command", "builtin")
_SH_DESCRIBE = ("-v", "-V")
# The commands whose `name=value` arguments assign as a plain assignment does.
_SH_DECLARE = ("local", "export", "readonly", "declare", "typeset")
_SH_HELPER_NAME = os.path.basename(et.HELPER_SH)
# An assignment word, `name=value` or the append `name+=value`.
_SH_ASSIGNMENT = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\+?=")
# A word so far that a `(` turns into an array assignment, `a=(...)` or
# `a+=(...)`.
_SH_ARRAY_START = re.compile(r"[A-Za-z_][A-Za-z0-9_]*\+?=\Z")
# `$EXIT_NAME` or `${EXIT_NAME}`, bare or inside one pair of double quotes.
_SH_MEMBER = re.compile(r'(")?\$(?:EXIT_([A-Z0-9_]+)|\{EXIT_([A-Z0-9_]+)\})(?(1)")\Z')
_SH_NUMBER = re.compile(r"""(["']?)[0-9]+\1\Z""")
# `$?` or `${?}`, bare or inside one pair of double quotes.
_SH_LAST_STATUS = re.compile(r'(")?\$(?:\?|\{\?\})(?(1)")\Z')
# `$name` or `${name}`, bare or inside one pair of double quotes.
_SH_NAME_REF = re.compile(
    r'(")?\$(?:([A-Za-z_][A-Za-z0-9_]*)|\{([A-Za-z_][A-Za-z0-9_]*)\})(?(1)")\Z'
)
# A carriage return that ends a line, as a CRLF file writes every one.
_SH_CRLF = re.compile(r"\r(?=\n|\Z)")
# The places _ShellReader records, where a carriage return is no part of a
# word; a span of commands, inside `$(...)` or backquotes, is place None.
_SH_IN_COMMENT, _SH_IN_QUOTE = "comment", "quote"
_SH_IN_BODY, _SH_IN_COMMANDS = "body", None
# What a carriage return that ends a line does where it sits, and what to do.
_SH_LF = "save the file with LF line endings"
_SH_CR_WHERE = {
    _SH_IN_COMMANDS: ", which the shell reads as part of its last word; " + _SH_LF,
    _SH_IN_COMMENT: " inside a comment; " + _SH_LF,
    _SH_IN_QUOTE: (
        " inside a quoted string, which keeps it as a character of the string; "
        + _SH_LF
    ),
    _SH_IN_BODY: (
        " inside a here-document body, which writes it out with the text; "
        + _SH_LF
        + ", and if the document must carry CRLF, add the carriage returns as "
        + """it is written: awk '{ printf "%s\\r\\n", $0 }' <<'EOF'"""
    ),
}
_SH_BLANK = re.compile(r"""(["'])\s*\1\Z""")
# The characters that end a here-document's delimiter word.
_SH_DELIMITER_ENDS = " \t\n;&|<>()"
_SH_ENDS_WELL = 'exit "$EXIT_<NAME>" from %s' % et.HELPER_SH
# How deep `$(...)`, `${...}`, double quotes and backquotes may nest. A script
# a person writes nests a handful deep; the reader spends up to three Python
# frames a level, so 100 levels stay far under the default recursion limit of
# 1000 with pytest's own frames on the stack.
_SH_MAX_DEPTH = 100
_SH_HANDS_ON = (
    'hand it "$?", or a name a bare name=$? statement binds before it and that '
    'is read only as "$name"'
)
# Which uses of a name an `exit_passthrough` or `return` hands on keep it the
# wrapped tool's status. Only a bare assignment statement binds it: the word
# `name=$?` (`"$?"` or `${?}` too), alone or after `local` and its kin, as a
# whole simple command in the main shell, earlier in the text than the ending.
# Every other mention of the name, by _SH_NAMING's rule, outside a comment
# and a quoted here-document body, must be the plain read `$name` or
# `${name}`; any other is a finding at its line, because the gate cannot show
# it leaves the status alone, and so is a `name=$?` that binds nothing.
_SH_BINDING = re.compile(r'([A-Za-z_][A-Za-z0-9_]*)=(")?\$(?:\?|\{\?\})(?(2)")\Z')
# A mention is a word that names the variable, so where a held name sits
# decides it. Each word of a command whose arguments can name a variable it
# writes or tests is a mention: the commands below, `printf -v`, a command
# named by an expansion and a function the script defines. So is a command
# name, unless it is a path, and the name part of an assignment word. An
# argument of any other command, a redirection target, a `case` word, an
# assigned value and the text of an unquoted here-document body are none.
# A `${...}`, `$((...))`, `((...))`, `$[...]` and `{name}>` holds a mention
# wherever it sits, and so does an unquoted here-document body with a
# substitution or an expansion other than `${name}` in it. Text no word
# holds is a mention: what the reader cannot place fails closed.
_SH_NAMING = frozenset(
    ("read", "mapfile", "readarray", "unset", "let", "getopts", "wait", "eval")
    + ("for", "select", "coproc", "[[", "trap", "function")
    + _SH_DECLARE
)
_SH_PRINTF, _SH_PRINTF_VAR = "printf", "-v"
_SH_FD_NAME = re.compile(r"\{[A-Za-z_][A-Za-z0-9_]*\}\Z")
_SH_FUNCTION = re.compile(
    r"(?:^|[\s;&|(){}])(?:function[ \t]+([^\s(){};&|<>]+)"
    r"|([A-Za-z_][A-Za-z0-9_.:-]*)[ \t]*\([ \t]*\))"
)
_SH_BODY_EXPANDS = re.compile(r"\$\(|`|\$\[|\$\{(?![A-Za-z_][A-Za-z0-9_]*\})")


class ShellScanError(Exception):
    """A shell file the reader cannot read to its end, at *line*."""

    def __init__(self, line, reason):
        super().__init__(reason)
        self.line, self.reason = line, reason


class _ShellReader:
    """Splits POSIX shell text into its simple commands, each (line, words,
    main), main false where the command cannot end the script: inside
    `$(...)`, backquotes, a process substitution or `( ... )`, or ended by a
    `|` or `|&` that pipes it on or a `&` that runs it in the background.
    `&&`, `||`, `;`, `;&`, `;;&` and the redirections `&>`, `&>>`, `>&` and
    `<&` leave a command in the main shell.

    A word keeps its quotes, so `"$EXIT_USAGE"` and `exit` stay tellable
    apart. A comment, a quoted span and a here-document body are no command;
    the inside of `$(...)` and of backquotes is read as commands too, inside
    double quotes as well, because the shell runs it there, and so is the
    inside of a process substitution `<(...)` or `>(...)`. A
    redirection and its target are no word, and neither is a `case` header
    or pattern, which never names a command; the elements of an array
    assignment `a=(...)` are part of its word. A `$'...'` is read to its
    closing quote, a backslash escaping the next character, as bash reads
    it. It does not read a command a string later runs (`trap`, `eval`,
    `sh -c`)."""

    def __init__(self, text, line=1, depth=0, offset=0, sub=0):
        self.text, self.i, self.line, self.depth = text, 0, line, depth
        # How many substitutions and `( ... )` subshells enclose i.
        self.sub, self.paren = sub, 0
        self.commands, self._heredocs = [], []
        # (start, end) in the whole file's text of each comment and quoted
        # here-document body: text no command reads.
        self.offset, self.unread = offset, []
        # (start, end, place) in the whole file's text of each comment, quoted
        # string, here-document body and span of commands.
        self.places = []
        # [state, line it opened on] of each open `case`, innermost last; the
        # state is _SH_CASE_SUBJECT, _SH_CASE_IN, _SH_CASE_PATTERN or
        # _SH_CASE_BODY. pattern_open says a pattern has begun since the last
        # clause ended, so an `esac` there is a pattern word, not the end.
        self.cases, self.pattern_open = [], False
        self.words, self.word, self.word_line = [], None, line
        # The offsets in the whole file's text where each of words starts and
        # ends, and where the word being read starts.
        self.starts, self.ends, self.word_at = [], [], offset
        # (start, end, red_before, zone) in the whole file's text of each
        # word whose role the reader alone settles and each span that holds
        # a mention wherever it sits; _sh_name_uses reads them.
        self.marks = []
        self.start, self.skip = line, False

    def _add(self, chars):
        if self.word is None:
            self.word, self.word_line = [], self.line
            self.word_at = self.offset + self.i
        self.word.append(chars)

    def _end_word(self):
        if self.word is None:
            return
        word, self.word = "".join(self.word), None
        at, end = self.word_at, self.offset + self.i
        if "$[" in word:
            self.marks.append((at, end, end, True))
        if self.skip:
            self.skip = False
            self.marks.append((at, end, at, False))
        elif self._case_word(word):
            self.marks.append((at, end, at, False))
        else:
            if not self.words:
                self.start = self.word_line
            self.words.append(word)
            self.starts.append(at)
            self.ends.append(end)
            # `function f` is a whole definition head: the `{` after it on
            # the same line opens the body, whose commands are read as such.
            if self.words[-2:-1] == ["function"] and all(
                w in _SH_RESERVED for w in self.words[:-2]
            ):
                self._end_command()

    def _case_state(self):
        return self.cases[-1][0] if self.cases else None

    def _case_word(self, word):
        """Whether *word* belongs to a `case` header or pattern, which names
        no command; reading it moves the case state on."""
        state = self._case_state()
        at_command = all(w in _SH_RESERVED for w in self.words)
        if state == _SH_CASE_SUBJECT:
            self.cases[-1][0] = _SH_CASE_IN
        elif state == _SH_CASE_IN:
            if word != "in":
                raise ShellScanError(self.line, "a `case` names no `in`")
            self.cases[-1][0], self.pattern_open = _SH_CASE_PATTERN, False
        elif state == _SH_CASE_PATTERN:
            if word == "esac" and not self.pattern_open:
                self.cases.pop()
            self.pattern_open = True
        elif word == "case" and at_command:
            self.cases.append([_SH_CASE_SUBJECT, self.word_line])
        elif word == "esac" and at_command and state == _SH_CASE_BODY:
            self.cases.pop()
        else:
            return False
        return True

    def _case_mark(self, c):
        """Read the mark *c* at i if it belongs to a `case` clause: a `(` or
        `|` inside a pattern, the `)` that ends one, or the `;;`, `;&` or
        `;;&` that ends a clause body. Returns whether it did."""
        self._end_word()
        state, t = self._case_state(), self.text
        if state == _SH_CASE_PATTERN and c in "(|":
            self.pattern_open = True
            self.i += 1
        elif state == _SH_CASE_PATTERN and c == ")":
            self.cases[-1][0] = _SH_CASE_BODY
            self.i += 1
        elif state == _SH_CASE_BODY and t.startswith((";;", ";&"), self.i):
            self._end_command()
            self.i += 3 if t.startswith(";;&", self.i) else 2
            self.cases[-1][0], self.pattern_open = _SH_CASE_PATTERN, False
        else:
            return False
        return True

    def _open_case(self):
        """Fail on a `case` still open where the text being read ends."""
        if self.cases:
            raise ShellScanError(
                self.cases[-1][1], "a `case` is never closed by `esac`"
            )

    def _end_command(self, *, alone=True):
        """End the command being read; *alone* is false when a `|`, `|&`
        or background `&` ends it, which runs it in a subshell."""
        self._end_word()
        if self.skip:
            raise ShellScanError(self.line, "a redirection names no target")
        if self.words:
            main = alone and not self.sub and not self.paren
            self.commands.append((self.start, self.words, main, self.starts, self.ends))
        self.words, self.starts, self.ends = [], [], []

    def _span(self, end, what):
        """Add text[i:end+1] to the word, counting its lines."""
        if end < 0:
            raise ShellScanError(self.line, "%s is never closed" % what)
        chunk = self.text[self.i : end + 1]
        self._add(chunk)
        self.line += chunk.count("\n")
        self.i = end + 1

    def _arithmetic(self):
        """`$((...))`: one part of a word, a span that holds a mention."""
        begin = self.offset + self.i
        self._span(self._matching(self.i + 1, "(", ")"), "a `$((`")
        end = self.offset + self.i
        self.marks.append((begin, end, end, True))

    def _quote_span(self, end, what):
        """A single-quoted or `$'...'` span to *end*, recorded as a place."""
        begin = self.offset + self.i
        self._span(end, what)
        self.places.append((begin, self.offset + self.i, _SH_IN_QUOTE))

    def _comment(self):
        """A comment, from the `#` at i to the end of its line: text no
        command reads."""
        newline = self.text.find("\n", self.i)
        end = len(self.text) if newline < 0 else newline
        span = (self.offset + self.i, self.offset + end)
        self.unread.append(span)
        self.places.append(span + (_SH_IN_COMMENT,))
        self.i = end

    def _closing(self, j, quote):
        """The index of the *quote* that closes the span from j, a backslash
        escaping the next character, or -1."""
        t = self.text
        while j < len(t) and t[j] != quote:
            j += 2 if t[j] == "\\" else 1
        return j if j < len(t) else -1

    def _matching(self, j, opener, closer):
        """The index of the *closer* that balances the *opener* at j, or -1."""
        depth = 0
        for k in range(j, len(self.text)):
            if self.text[k] == opener:
                depth += 1
            elif self.text[k] == closer:
                depth -= 1
                if depth == 0:
                    return k
        return -1

    @contextlib.contextmanager
    def _level(self):
        """One more level of nesting for the span read inside it; past
        _SH_MAX_DEPTH the read stops with a finding, never a RecursionError."""
        self.depth += 1
        if self.depth > _SH_MAX_DEPTH:
            raise ShellScanError(
                self.line, "it nests deeper than %d levels" % _SH_MAX_DEPTH
            )
        try:
            yield
        finally:
            self.depth -= 1

    def _double_quote(self):
        """A double-quoted span: one part of a word, to the `"` that closes
        it. A `$(...)` or backquote inside it is read as commands, because
        the shell runs it there too."""
        with self._level():
            t, opened, begin = self.text, self.line, self.offset + self.i
            self._add('"')
            self.i += 1
            while self.i < len(t):
                c = t[self.i]
                if c == '"':
                    self._add(c)
                    self.i += 1
                    self.places.append((begin, self.offset + self.i, _SH_IN_QUOTE))
                    return
                if c == "\\":
                    self._span(self.i + 1, "a double quote")
                elif c == "`":
                    self._backquote()
                elif t.startswith("$((", self.i):
                    self._arithmetic()
                elif t.startswith("$(", self.i):
                    self._substitution()
                elif t.startswith("${", self.i):
                    self._expansion(quoted=True)
                else:
                    self._span(self.i, "a double quote")
            raise ShellScanError(opened, "a double quote is never closed")

    def _expansion(self, quoted):
        """`${...}`: one part of a word, to the unquoted `}` that closes it.
        A quote, a nested expansion or a substitution inside is read as the
        shell reads it, so a quoted `}` closes nothing. Inside double quotes
        a `'` is literal, as POSIX reads it (`bash --posix` agrees; plain
        bash does not)."""
        with self._level():
            t, opened, begin = self.text, self.line, self.offset + self.i
            self._add("${")
            self.i += 2
            while self.i < len(t):
                c = t[self.i]
                if c == "}":
                    self._add(c)
                    self.i += 1
                    end = self.offset + self.i
                    self.marks.append((begin, end, end, True))
                    return
                if c == "\\":
                    self._span(self.i + 1, "a `${`")
                elif c == "'" and not quoted:
                    self._quote_span(t.find("'", self.i + 1), "a single quote")
                elif t.startswith("$'", self.i) and not quoted:
                    self._quote_span(self._closing(self.i + 2, "'"), "an ANSI-C quote")
                elif c == '"':
                    self._double_quote()
                elif c == "`":
                    self._backquote()
                elif t.startswith("$((", self.i):
                    self._arithmetic()
                elif t.startswith("$(", self.i):
                    self._substitution()
                elif t.startswith("${", self.i):
                    self._expansion(quoted)
                else:
                    self._span(self.i, "a `${`")
            raise ShellScanError(opened, "a `${` is never closed")

    def _substitution(self):
        """`$(...)`, or the process substitution `<(...)` or `>(...)`: its
        commands are read; the whole is one part of a word."""
        with self._level():
            begin, line = self.i, self.line
            saved = (self.words, self.word, self.word_line, self.start, self.skip)
            nested = (self.cases, self.pattern_open, self.paren)
            starts = (self.starts, self.ends, self.word_at)
            self.words, self.word, self.skip = [], None, False
            self.starts, self.ends = [], []
            self.cases, self.paren = [], 0
            self.sub += 1
            self.i += 2
            self.run(closer=")")
            self.sub -= 1
            raw = self.text[begin : self.i]
            span = (self.offset + begin, self.offset + self.i, _SH_IN_COMMANDS)
            self.places.append(span)
            self.words, self.word, self.word_line, self.start, self.skip = saved
            self.cases, self.pattern_open, self.paren = nested
            self.starts, self.ends, self.word_at = starts
            if self.word is None:
                self.word, self.word_line = [], line
                self.word_at = self.offset + begin
            self.word.append(raw)

    def _backquote(self):
        with self._level():
            end = self._closing(self.i + 1, "`")
            if end < 0:
                raise ShellScanError(self.line, "a backquote is never closed")
            inner = _ShellReader(
                self.text[self.i + 1 : end],
                self.line,
                self.depth,
                self.offset + self.i + 1,
                self.sub + 1,
            )
            inner.run()
            self.commands.extend(inner.commands)
            self.unread.extend(inner.unread)
            self.places.extend(inner.places)
            self.marks.extend(inner.marks)
            span = (self.offset + self.i, self.offset + end + 1, _SH_IN_COMMANDS)
            self.places.append(span)
            self._span(end, "a backquote")

    def _array(self):
        """`name=( ... )`: the elements of an array assignment, one part of
        the assignment word, to the unquoted `)` that closes them. No element
        is a command; a substitution inside one is read as commands, and a
        `#` that opens an element opens a comment, as bash reads them."""
        with self._level():
            t, opened = self.text, self.line
            self._add("(")
            self.i += 1
            while self.i < len(t):
                c = t[self.i]
                if c == ")":
                    self._add(c)
                    self.i += 1
                    return
                if c == "#" and t[self.i - 1] in " \t\n(":
                    self._comment()
                elif c == "\\":
                    self._span(self.i + 1, "an array")
                elif c == "'":
                    self._quote_span(t.find("'", self.i + 1), "a single quote")
                elif t.startswith("$'", self.i):
                    self._quote_span(self._closing(self.i + 2, "'"), "an ANSI-C quote")
                elif c == '"':
                    self._double_quote()
                elif c == "`":
                    self._backquote()
                elif t.startswith("$((", self.i):
                    self._arithmetic()
                elif t.startswith("$(", self.i):
                    self._substitution()
                elif t.startswith("${", self.i):
                    self._expansion(quoted=False)
                else:
                    self._span(self.i, "an array")
            raise ShellScanError(opened, "an array is never closed")

    def _redirect(self):
        t = self.text
        # A descriptor number written against the operator belongs to it;
        # `&>` and `&>>` take none, so `echo 1&>f` echoes 1.
        word = None if self.word is None else "".join(self.word)
        if t[self.i] != "&" and word is not None and word.isdigit():
            self.word = None
        else:
            if word is not None and _SH_FD_NAME.match(word):
                # `{name}>` stores the descriptor it opens in name.
                end = self.offset + self.i
                self.marks.append((self.word_at, end, end, True))
            self._end_word()
        if t.startswith("<<", self.i) and not t.startswith("<<<", self.i):
            self.i += 2
            strip = t.startswith("-", self.i)
            self.i += strip
            self._heredoc_delimiter(strip)
            return
        while self.i < len(t) and t[self.i] in "<>&|":
            self.i += 1
        if t.startswith("-", self.i):
            # `>&-` closes a descriptor and names no target.
            self.i += 1
            return
        self.skip = True

    def _heredoc_delimiter(self, strip):
        t = self.text
        while self.i < len(t) and t[self.i] in " \t":
            self.i += 1
        parts, quoted = [], False
        while self.i < len(t) and t[self.i] not in _SH_DELIMITER_ENDS:
            c = t[self.i]
            quoted = quoted or c in "'\"\\"
            if c in "'\"":
                end = t.find(c, self.i + 1)
                if end < 0:
                    raise ShellScanError(self.line, "a quote is never closed")
                parts.append(t[self.i + 1 : end])
                self.i = end + 1
            elif c == "\\":
                parts.append(t[self.i + 1 : self.i + 2])
                self.i += 2
            else:
                parts.append(c)
                self.i += 1
        if not parts:
            raise ShellScanError(self.line, "a here-document names no delimiter")
        self._heredocs.append(("".join(parts), strip, self.line, quoted))

    def _heredoc_bodies(self):
        t = self.text
        while self._heredocs:
            delimiter, strip, opened, quoted = self._heredocs.pop(0)
            begin = self.offset + self.i
            while True:
                if self.i >= len(t):
                    raise ShellScanError(
                        opened, "a here-document is never closed by %s" % delimiter
                    )
                newline = t.find("\n", self.i)
                end = len(t) if newline < 0 else newline
                body = t[self.i : end]
                self.i, self.line = end + 1, self.line + 1
                if (body.lstrip("\t") if strip else body) == delimiter:
                    break
            end = self.offset + self.i
            if quoted:
                self.unread.append((begin, end))
            else:
                expands = _SH_BODY_EXPANDS.search(
                    self.text, begin - self.offset, self.i
                )
                self.marks.append((begin, end, end if expands else begin, False))
            self.places.append((begin, end, _SH_IN_BODY))

    def run(self, closer=None):
        """Read from i to the end, or to the unbalanced *closer*."""
        t = self.text
        while self.i < len(t):
            c = t[self.i]
            if c == "#" and self.word is None:
                self._comment()
            elif c == "\\" and t.startswith("\\\n", self.i):
                self.i, self.line = self.i + 2, self.line + 1
            elif c == "\\":
                self._add(t[self.i : self.i + 2])
                self.i += 2
            elif c == "'":
                self._quote_span(t.find("'", self.i + 1), "a single quote")
            elif t.startswith("$'", self.i):
                self._quote_span(self._closing(self.i + 2, "'"), "an ANSI-C quote")
            elif c == '"':
                self._double_quote()
            elif c == "`":
                self._backquote()
            elif t.startswith("$((", self.i):
                self._arithmetic()
            elif t.startswith("$(", self.i):
                self._substitution()
            elif t.startswith("${", self.i):
                self._expansion(quoted=False)
            elif c == "\n":
                self._end_command()
                self.i, self.line = self.i + 1, self.line + 1
                self._heredoc_bodies()
            elif c == "(" and _SH_ARRAY_START.match("".join(self.word or ())):
                self._array()
            elif t.startswith("&>", self.i):
                # `&>` and `&>>` redirect both outputs; no background `&`.
                self._redirect()
            elif c in ";&|()":
                if self._case_mark(c):
                    continue
                # A doubled `||` or `&&` runs its left side in this shell.
                pair = (t[self.i - 1 : self.i], t[self.i + 1 : self.i + 2])
                if c == "(" and pair[1] == "(" and pair[0] != "(":
                    # `((...))` is arithmetic: a span that holds a mention.
                    close = self._matching(self.i, "(", ")")
                    if close >= 0:
                        end = self.offset + close + 1
                        self.marks.append((self.offset + self.i, end, end, True))
                self._end_command(alone=c not in "|&" or c in pair)
                self.i += 1
                if c == "(":
                    self.paren += 1
                elif c == ")" and self.paren:
                    self.paren -= 1
                elif c == ")" and closer:
                    self._open_case()
                    return
            elif t.startswith(("<(", ">("), self.i):
                self._substitution()
            elif c in "<>":
                self._redirect()
            elif c in " \t":
                self._end_word()
                self.i += 1
            else:
                self._add(c)
                self.i += 1
        if closer:
            raise ShellScanError(self.line, "a `$(` is never closed")
        self._end_command()
        self._open_case()
        if self._heredocs:
            _delimiter, _strip, opened, _quoted = self._heredocs[0]
            raise ShellScanError(opened, "a here-document has no body")


def _sh_ansi_c(body):
    """The text bash makes of *body*, the inside of `$'...'`: each escape
    _SH_ANSI_C_ESCAPE matches decoded, any other backslash kept as written."""

    def decode(match):
        simple, octal, byte, short, long, control = match.groups()
        if simple is not None:
            return _SH_ANSI_C_SIMPLE[simple]
        if control is not None:
            return chr(ord(control) & 0x1F)
        number = int(octal, 8) if octal else int(byte or short or long, 16)
        return chr(number) if number <= sys.maxunicode else match.group(0)

    return _SH_ANSI_C_ESCAPE.sub(decode, body)


def _sh_unquoted(word):
    """*word* as the shell reads a command name: its quotes and backslashes
    removed and `$'...'` decoded as bash decodes it, or None when it holds an
    expansion, whose name is known only when the script runs."""
    out, i = [], 0
    while i < len(word):
        c = word[i]
        if word.startswith("$'", i):
            end = i + 2
            while word[end] != "'":
                end += 2 if word[end] == "\\" else 1
            out.append(_sh_ansi_c(word[i + 2 : end]))
            i = end + 1
        elif c in "$`":
            return None
        elif c == "\\":
            out.append(word[i + 1 : i + 2])
            i += 2
        elif c == "'":
            end = word.index("'", i + 1)
            out.append(word[i + 1 : end])
            i = end + 1
        elif c == '"':
            i += 1
            while word[i] != '"':
                if word[i] in "$`":
                    return None
                if word[i] == "\\" and word[i + 1 : i + 2] in ('"', "\\", "$", "`"):
                    i += 1
                out.append(word[i])
                i += 1
            i += 1
        else:
            out.append(c)
            i += 1
    return "".join(out)


def _sh_run_words(words):
    """(dynamic, [command name, argument words...]) as the shell runs *words*:
    `command` / `builtin` stepped over and the name unquoted, or kept as
    written and dynamic true when it holds an expansion; None for a
    `command -v` / `-V` that only describes the command."""
    raw, rest = words[0], words[1:]
    name = _sh_unquoted(raw)
    while name in _SH_PREFIXES and rest:
        while name == "command" and len(rest) > 1 and rest[0].startswith("-"):
            if rest[0] in _SH_DESCRIBE:
                return None
            rest = rest[1:]
        raw, rest = rest[0], rest[1:]
        name = _sh_unquoted(raw)
    return name is None, [raw if name is None else name] + rest


def _sh_word_marks(words, starts, ends, functions):
    """The (start, end, red_before, zone) mark of each of one command's
    *words*, by the roles _SH_NAMING states: a held name that starts before
    red_before in a word is a mention."""
    k = 0
    while k < len(words) and words[k] in _SH_RESERVED:
        k += 1
    j = k
    while j < len(words) and _SH_ASSIGNMENT.match(words[j]):
        j += 1
    read = _sh_run_words(words[j:]) if j < len(words) else None
    naming = read is not None and (
        read[0]
        or read[1][0] in _SH_NAMING
        or read[1][0] in functions
        or (
            read[1][0] == _SH_PRINTF
            and any(w.startswith(_SH_PRINTF_VAR) for w in read[1][1:])
        )
    )
    marks = []
    for n, (word, at, end) in enumerate(zip(words, starts, ends, strict=True)):
        if naming:
            red_before = end
        elif k <= n < j:
            red_before = at + word.index("=")
        elif n == j and "/" not in word:
            red_before = end
        else:
            red_before = at
        marks.append((at, end, red_before, False))
    return marks


def shell_commands(text):
    """([(line, [command name, argument words...], dynamic, main, at)],
    [(start, end)], {at: name}, [(start, end, red_before, zone)]) for
    *text*: each simple command, the assignments and reserved words before
    it stepped over and its name read by _sh_run_words, whether that name
    holds an expansion, whether the command could end the script
    (_ShellReader's main) and the offset its name starts at; the span of
    each comment and quoted here-document body, in text order; the offset of
    each `name=$?` word a bare assignment statement binds, by _SH_BINDING's
    rule; and each word's and span's mark by _SH_NAMING's rule, ordered so
    an enclosing mark comes before the marks it holds. Raises ShellScanError
    when the text cannot be read to its end."""
    reader = _ShellReader(text)
    reader.run()
    functions = {a or b for a, b in _SH_FUNCTION.findall(text)}
    commands, bindings, marks = [], {}, list(reader.marks)
    for line, words, main, starts, ends in sorted(reader.commands, key=lambda c: c[0]):
        marks.extend(_sh_word_marks(words, starts, ends, functions))
        k = 0
        while k < len(words) and words[k] in _SH_RESERVED:
            k += 1
        statement = words[k:]
        binding = _SH_BINDING.match(statement[-1]) if statement else None
        bare = len(statement) == 1 or (
            len(statement) == 2 and statement[0] in _SH_DECLARE
        )
        if main and binding and bare:
            bindings[starts[-1]] = binding.group(1)
        while k < len(words) and _SH_ASSIGNMENT.match(words[k]):
            k += 1
        read = _sh_run_words(words[k:]) if k < len(words) else None
        if read is not None:
            dynamic, run = read
            commands.append((line, run, dynamic, main, starts[k]))
    marks.sort(key=lambda m: (m[0], -m[1]))
    return commands, sorted(reader.unread), bindings, marks


def _sh_name_uses(text, unread, name, bindings, marks):
    """([offset of each `name=$?` in *bindings*], [line of each mention of
    *name* that is no plain read]) in *text*, outside the *unread* spans, by
    the rules _SH_BINDING and _SH_NAMING state; *unread* and *marks* are in
    shell_commands' order."""
    bound, other = [], []
    pattern = re.compile(r"(?<![A-Za-z0-9_])%s(?![A-Za-z0-9_])" % re.escape(name))
    # The matches come in text order, so one pass over the spans, the marks
    # and the newlines between matches keeps the scan linear: a script with
    # 25k comments and 25k reads took 31 s when each match walked every span.
    # The marks nest, so the open ones form a stack whose top is the
    # innermost, and zones counts the open marks that are zones.
    k, m, line, counted, stack, zones = 0, 0, 1, 0, [], 0
    for match in pattern.finditer(text):
        start, end = match.span()
        while k < len(unread) and unread[k][1] <= start:
            k += 1
        if k < len(unread) and unread[k][0] <= start:
            continue
        line, counted = line + text.count("\n", counted, start), start
        before = text[start - 1 : start]
        braced = text[start - 2 : start] == "${" and text[end : end + 1] == "}"
        if before == "$" or braced:
            continue
        if bindings.get(start) == name:
            bound.append(start)
            continue
        while m < len(marks) and marks[m][0] <= start:
            mark = marks[m]
            m += 1
            while stack and stack[-1][1] <= mark[0]:
                zones -= stack.pop()[3]
            stack.append(mark)
            zones += mark[3]
        while stack and stack[-1][1] <= start:
            zones -= stack.pop()[3]
        if zones or not stack or stack[-1][0] > start or start < stack[-1][2]:
            other.append(line)
    return bound, other


def _sh_handed_name(word):
    """The name *word* reads as `$name` or `${name}`, bare or inside one pair
    of double quotes, or None."""
    match = _SH_NAME_REF.match(word)
    return None if match is None else (match.group(2) or match.group(3))


def _sh_hands_on(word, held):
    """Whether *word* is the last command's status: `$?`, or, when *held*
    says the ending's name is bound before it or its every other use is
    judged at its own line, `$name` or `${name}`."""
    if _SH_LAST_STATUS.match(word):
        return True
    return held and _sh_handed_name(word) is not None


def _sh_member(word):
    """The member name `$EXIT_<NAME>` in *word* names, or None."""
    match = _SH_MEMBER.match(word)
    return None if match is None else (match.group(2) or match.group(3))


def _sh_ending_findings(head, args, known, quiet, held):
    """What is wrong with one `exit`, `exit_fail`, `exit_passthrough` or
    `return`; *held* is _sh_hands_on's."""
    said = " ".join([head] + args)
    member = _sh_member(args[0]) if args else None
    if member is not None and member not in known:
        return [
            "`%s` names EXIT_%s, which %s does not set" % (said, member, et.HELPER_SH)
        ]
    if head == _SH_RETURN:
        return _sh_return_findings(said, args, member, held)
    if head == _SH_EXIT:
        if not args:
            return [
                "`exit` with no status ends on the last command's; end with %s, "
                'or exit_passthrough "$?" for a wrapped tool\'s status' % _SH_ENDS_WELL
            ]
        if len(args) == 1 and member is not None:
            return []
        if len(args) == 1 and _SH_NUMBER.match(args[0]):
            return ["`%s` writes a number; end with %s" % (said, _SH_ENDS_WELL)]
        return [
            '`%s` is not a member; end with %s, or exit_passthrough "$?" for a '
            "wrapped tool's status" % (said, _SH_ENDS_WELL)
        ]
    if head == _SH_FAIL:
        if len(args) != 4:
            return ["`%s` takes CODE WHAT ON NEXT, four arguments" % said]
        out = []
        if member is None or member in quiet:
            out.append(
                '`%s` takes "$EXIT_<NAME>" of a member other than OK first' % said
            )
        if any(_SH_BLANK.match(part) for part in args[1:]):
            out.append(
                "`%s` has a blank message part; say what failed, on which input and "
                "what to do next" % said
            )
        return out
    if len(args) != 1:
        return ["`%s` takes one argument, the wrapped tool's status" % said]
    if member is not None or _SH_NUMBER.match(args[0]):
        return [
            "`%s` hands the script's own status, not a wrapped tool's; end with %s"
            % (said, _SH_ENDS_WELL)
        ]
    if not _sh_hands_on(args[0], held):
        return ["`%s` renames a wrapped tool's status; %s" % (said, _SH_HANDS_ON)]
    return []


def _sh_return_findings(said, args, member, held):
    """What is wrong with one `return`: it carries a member, as `exit` does,
    or hands on the last command's status, as `exit_passthrough` does."""
    if not args:
        return [
            '`return` with no status returns the last command\'s; write return "$?" '
            'to hand it on, or return "$EXIT_<NAME>"'
        ]
    if len(args) == 1 and (member is not None or _sh_hands_on(args[0], held)):
        return []
    if len(args) == 1 and _SH_NAME_REF.match(args[0]):
        return ["`%s` renames a status; %s" % (said, _SH_HANDS_ON)]
    return [
        '`%s` is not a member; return "$EXIT_<NAME>" from %s, or %s'
        % (said, et.HELPER_SH, _SH_HANDS_ON)
    ]


def _sh_unjudged(head, args, dynamic):
    """The finding at a command that could end the script but whose ending
    the gate cannot see: one named by an expansion, or an `eval`."""
    said = " ".join([head] + args)
    if dynamic:
        return (
            "`%s` runs a command named by %s, which is known only when the script "
            "runs, so the gate cannot judge whether it ends the script; name the "
            "command, or run it in a subshell `( ... )` and hand on its status "
            'with exit_passthrough "$?"' % (said, head)
        )
    return (
        "`%s` runs a string the gate cannot read, so it cannot judge whether it "
        "ends the script; run the command itself" % said
    )


def _sh_trap_finding(args):
    """The finding at a `trap` that takes the EXIT trap from the helper, which
    prints the script's last line there, or None. A trap on another signal, a
    query, and an action that starts with `exit_line "$?"` are none."""
    said = " ".join([_SH_TRAP] + args)
    if args and args[0] in ("-l", "-p", "-P"):
        return None
    args = args[1:] if args and args[0] == "--" else args
    # One operand, or a number first, resets every signal it names.
    resets = len(args) == 1 or bool(args and _SH_NUMBER.match(args[0]))
    signals = [_sh_unquoted(word) for word in (args if resets else args[1:])]
    if None in signals:
        return (
            "`%s` names a signal the gate cannot read, so it cannot judge whether it "
            "takes the EXIT trap; write the signal's name" % said
        )
    if not {s.upper().replace("SIG", "", 1) for s in signals} & {"0", "EXIT"}:
        return None
    action = None if resets else _sh_unquoted(args[0])
    if action is not None and action.startswith(_SH_TRAP_LINE):
        after = action[len(_SH_TRAP_LINE) :].lstrip(" \t")
        if not after or after[0] in ";\n":
            return None
    return (
        "`%s` takes the EXIT trap %s prints the script's last line from; start its "
        'action with the line, as trap \'exit_line "$?"; rm -f "$tmp"\' EXIT'
        % (said, et.HELPER_SH)
    )


def _sh_held_status_findings(text, unread, bindings, marks, commands, relpath):
    """([finding], held) for the names an `exit_passthrough` or `return` of
    *commands* hands on: a finding at each line that uses one other than as
    _SH_BINDING allows, and the offsets of the endings whose name is held:
    bound before the ending, or used other than so, which those findings
    judge instead."""
    handed = {}
    for line, (head, *args), _dynamic, _main, offset in commands:
        name = _sh_handed_name(args[0]) if len(args) == 1 else None
        if head in (_SH_PASS, _SH_RETURN) and name is not None:
            handed.setdefault(name, []).append((offset, line, " ".join([head] + args)))
    findings, held = [], set()
    for name, endings in sorted(handed.items()):
        bound, other = _sh_name_uses(text, unread, name, bindings, marks)
        held.update(
            offset
            for offset, _line, _said in endings
            if other or any(b < offset for b in bound)
        )
        _offset, at, said = endings[0]
        findings.extend(
            "%s:%d: line %d hands `%s` on as a wrapped tool's status (`%s`), and "
            "this line uses `%s` other than as %s=$?, $%s or ${%s}, so the gate "
            "cannot show it still holds that status; assign it only as %s=$? and "
            'read it only as "$%s"' % ((relpath, line, at, name, said) + (name,) * 6)
            for line in sorted(set(other))
        )
    return findings, held


def _sh_carriage_return_finding(text, relpath):
    """The finding at the first line of *text* that ends with a carriage
    return, saying where the CR sits, or None when no line does."""
    crlf = _SH_CRLF.search(text)
    if crlf is None:
        return None
    at = crlf.start()
    line = text.count("\n", 0, at) + 1
    said = "%s:%d: the line ends with a carriage return (CRLF)" % (relpath, line)
    if line == 1 and text.startswith("#!"):
        return (
            "%s in the `#!` line, which the system reads as part of the "
            "interpreter's name; %s" % (said, _SH_LF)
        )
    reader = _ShellReader(text)
    try:
        reader.run()
    except ShellScanError:
        # The CR is the file's one finding either way; where the text cannot
        # be read, the finding claims no place for it.
        return "%s; %s" % (said, _SH_LF)
    around = [span for span in reader.places if span[0] <= at < span[1]]
    place = min(around, key=lambda span: span[1] - span[0])[2] if around else None
    return said + _SH_CR_WHERE[place]


def shell_file_tiers(text, relpath, known, quiet):
    """(shell_file_findings, the held-status findings among them), so the
    gate can hand the second to the warn-only check `exit-held-status`."""
    crlf = _sh_carriage_return_finding(text, relpath)
    if crlf is not None:
        return [crlf], []
    try:
        commands, unread, bindings, marks = shell_commands(text)
    except ShellScanError as exc:
        return [
            "%s:%d: cannot be read to its end: %s; close it so the exit gate can "
            "judge the script" % (relpath, exc.line, exc.reason)
        ], []
    held_status, held = _sh_held_status_findings(
        text, unread, bindings, marks, commands, relpath
    )
    findings = list(held_status)
    sourced, ends, needs = None, 0, []
    for line, (head, *args), dynamic, main, offset in commands:
        if main and (dynamic or head == _SH_EVAL):
            findings.append(
                "%s:%d: %s" % (relpath, line, _sh_unjudged(head, args, dynamic))
            )
        if main and head == _SH_TRAP:
            finding = _sh_trap_finding(args)
            if finding is not None:
                findings.append("%s:%d: %s" % (relpath, line, finding))
            elif any("exit_line" in word for word in args):
                needs.append((line, " ".join([head] + args)))
        if head in _SH_SOURCE and args and sourced is None:
            target = args[0].replace('"', "").replace("'", "")
            if target.endswith("/" + _SH_HELPER_NAME):
                sourced = line
        if head in _SH_ENDINGS or head == _SH_RETURN:
            ends += head != _SH_RETURN
            if head != _SH_RETURN or (args and _sh_member(args[0])):
                needs.append((line, " ".join([head] + args)))
            findings.extend(
                "%s:%d: %s" % (relpath, line, finding)
                for finding in _sh_ending_findings(
                    head, args, known, quiet, offset in held
                )
            )
    # The helper's names are set only from the line that sources it on, and
    # the text order is the one this reader can see.
    findings.extend(
        "%s:%d: `%s` comes before line %d, which sources %s, so its names are "
        "unset there; source the helper first"
        % (relpath, line, said, sourced, et.HELPER_SH)
        for line, said in needs
        if sourced is not None and line < sourced
    )
    if sourced is None:
        findings.append(
            "%s:1: does not source %s, so it cannot end through it; add "
            '`. "$(dirname "$0")/%s"` after the child_env re-exec line and before any ending'
            % (relpath, et.HELPER_SH, _SH_HELPER_NAME)
        )
    elif not ends:
        findings.append(
            "%s:1: never ends through %s, so it exits on its last command's "
            "status; end it with %s" % (relpath, et.HELPER_SH, _SH_ENDS_WELL)
        )
    return findings, held_status


def _walked_shell_scripts(root, cfg):
    """The shell scripts under *root* by scripts/shell_gate.py's rule, from
    the structure walk rather than git, as
    tests/integration/test_committed_secrets_gate.py `candidates` falls back:
    regular files, not symlinks, never shell_gate.HELPER_SH, none
    `shell.excluded_paths` covers."""
    excluded = sorted(cfg["excluded_paths"])
    out = []
    for dirpath, _dirs, files in cs.walk(str(root)):
        for name in files:
            full = os.path.join(dirpath, name)
            relpath = os.path.relpath(full, str(root)).replace(os.sep, "/")
            if os.path.islink(full) or not os.path.isfile(full):
                continue
            if relpath == shell_gate.HELPER_SH:
                continue
            if shell_gate.excluded_by(relpath, excluded) is not None:
                continue
            if shell_gate.kind(relpath, full, cfg) == shell_gate.SCRIPT:
                out.append(relpath)
    return sorted(out)


def shell_findings(root):
    """Every finding of the exit gate over the shell scripts of *root*: the
    files scripts/shell_gate.py `classify` calls scripts, so the shell tools
    and this gate judge the same files, which never include the helper. `shell.enabled`
    switches the shell tools only, so every script is judged whatever it
    says; a tree with none is a finding unless config/project.json
    `shell.no_scripts` gives the reason or `shell.enabled` is false. With no
    repository, as in a project generated a moment ago, it judges every
    shell script the structure walk reaches instead. Raises
    config_loader.ConfigError, git_tree.GitFailedError and OSError rather
    than judging nothing."""
    cfg = shell_gate.settings(str(root), stream=io.StringIO())
    try:
        scripts = shell_gate.classify(str(root), cfg).scripts
    except git_tree.NoGitError:
        scripts = _walked_shell_scripts(root, cfg)
    members = et.read_members(str(root))
    known = {m.name for m in members}
    quiet = {m.name for m in members if m.value == 0}
    findings, held_status = [], []
    for relpath in scripts:
        # newline="" keeps a CR the shell would read, which universal newlines
        # would drop.
        with open(Path(root) / relpath, encoding="utf-8", newline="") as handle:
            text = handle.read()
        every, held = shell_file_tiers(text, relpath, known, quiet)
        findings.extend(every)
        held_status.extend(held)
    # Off, a project with no shell script is the expected case, so the
    # switch is the reason; it never excuses a script that exists.
    stated = (cfg["no_scripts"] or "") if cfg["enabled"] else "shell.enabled is false"
    if not scripts and not stated.strip():
        findings.append(
            "config/project.json:1: no shell script to judge and shell.no_scripts "
            "gives no reason -- zero items; add a script or state the reason"
        )
    return {
        "files": len(scripts),
        "findings": sorted(findings),
        "held_status": sorted(held_status),
    }


def exit_helper_red(python_findings, shell, root):
    """The red lines of the exit gate's first check over *python_findings*
    and *shell* (shell_findings' result) in the tree at *root*. The
    held-status findings go to scripts/expiring_tier.py as `exit-held-status`,
    which warns and never fails (scripts/expiring_tier_data.py `WARN_ONLY`);
    every other finding goes as `exit-helper`, in its own tier."""
    held = collections.Counter(shell["held_status"])
    rest = sorted((collections.Counter(shell["findings"]) - held).elements())
    red = expiring_tier.apply("exit-held-status", shell["held_status"], root)
    return red + expiring_tier.apply("exit-helper", python_findings + rest, root)


def test_no_process_in_the_tree_ends_outside_the_helper():
    result = helper_findings(_ROOT)
    assert result["entries"] > 0, "no entry block was judged -- zero items"
    # A shell script is held by the same check, so one baseline covers both.
    shell = shell_findings(_ROOT)
    red = exit_helper_red(result["findings"], shell, str(_ROOT))
    assert not red, "\n".join(red)


def test_the_exit_code_table_is_what_the_enum_and_the_gate_scripts_say():
    assert et.read_members(str(_ROOT)), "the enum has no member -- zero items"
    assert not et.table_findings(str(_ROOT)), "\n".join(et.table_findings(str(_ROOT)))


def test_every_member_is_named_by_a_row_and_every_row_by_a_member():
    """The two directions, read from the guide by the repo's table reader and
    not by comparing against what the generator would write."""
    guide, _target = et.load_policy(str(_ROOT))
    text = (_ROOT / guide).read_text(encoding="utf-8")
    region = et.split_region(text, guide)[1]
    table = cs._pipe_table(region, et.MEMBER_COLUMNS)
    assert table is not None, "%s: no member table in the region" % guide
    named = {(row[0], row[1].strip("`")) for row in table[1]}
    backed = {(str(m.value), m.name) for m in et.read_members(str(_ROOT))}
    assert backed, "zero members"
    assert named == backed


def test_a_shared_module_never_ends_the_process():
    result = library_findings(_ROOT)
    assert result["modules"] > 0, "no shared module was judged -- zero items"
    red = expiring_tier.apply("exit-shared-module", result["findings"], str(_ROOT))
    assert not red, "\n".join(red)
