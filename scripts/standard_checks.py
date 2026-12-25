#!/usr/bin/env python3
"""
title: standard_checks — vault code standards that run on any repository
kind: script
layer: n/a
summary: Judges a repository's Python against the owner's code rules with no config/project.json in it, so a repository not made from keel is held to the same rule keel holds itself. The one rule today is R-CODE-12, a package's public names are one literal `__all__`; `judge_init` reads an `__init__.py` from its syntax tree, never by substring, and finds no `__all__`, one that is not a list or tuple literal of string literals, a name listed twice, and a listed name the module does not bind. It gives each listed name one of three verdicts and no more. Bound: an import, def, class or assignment with a value binds it in the module body or in an if, try or with block there (an optional import and `if TYPE_CHECKING:` included), or a module-level `__getattr__` serves it, and nothing can unbind it. Unbound: no statement anywhere in the module binds it and nothing adds names. Cannot be judged, a finding that says to bind the name by a plain top-level statement or remove it from `__all__`: the name is bound only inside a loop or a match, by a walrus or by a function that says `global`, or it is the target of a del or of `except ... as`, or only a star import may supply it. That last case is a note that fails nothing: check_C warns and the runner prints it with `note: `. Two kinds of hidden operation are told apart by what they can do. One that can only add a name (a star import, a module `__getattr__`) leaves a plainly bound name bound. One that can edit the namespace arbitrarily (any reference to exec, eval, globals, vars or locals at any depth, in a def or class body too since a called function runs at import, and a store, delete or method call on sys.modules or a module taken from it, a setattr or a delattr on the module, or one that names a listed export on an object the syntax does not identify) can remove a name, so with one anywhere in the module every listed name cannot be judged, plainly bound or not, with the line of the operation and the fix "remove the dynamic namespace edit, or keep this package's __init__.py free of it". A namespace expression (this module object from sys.modules[__name__], its namespace dict, globals(), vars(module), or a tracked alias) is allowed only as the whole value of an assignment, annotated assignment or walrus to plain names outside a class or as a receiver, size operand, membership container or iterable that the existing edit checks judge; every other occurrence escapes and cannot be judged. `__all__` itself is judged only when the name occurs exactly once in the module at any depth, as the one top-level assignment; any other occurrence (a read, a method call, a class body, a function, a lambda or comprehension, a parameter or local of that name, a global or nonlocal line, an import or def of it) cannot be judged and is reported at its line, so a local named `__all__` is also unjudgeable and is not told from the module's; a submodule file or folder beside the `__init__.py` counts as bound. check_structure check_C calls the same function, so keel's own gate and this runner cannot disagree. `--root DIR` names the repository (default the working directory) and `--roots DIR...` the code roots under it (default the repository root itself), each walked without following a link and without a directory whose name starts with a dot or is __pycache__. A run that finds no Python file exits 13 with its own message, and so does a run that finds Python but no `__init__.py`, since a pass over nothing is not a pass; a folder or an `__init__.py` it cannot read is printed with its path and ends the run at 13 too (a finding elsewhere still exits 1), since unknown is not a pass. Findings go to stdout as path:line: message, then one stderr line; exit 1 when any, 2 for a root that is missing or leaves the repository. Not for a package that has no `__init__.py` (keel's check_C reports that under src/) and not for the names a package should export (R-CODE-12's other half, a private import, is check_D). Stdlib-only and Python 3.6-safe because check_structure imports it under the hook interpreter; its skipped-directory rule is a constant here and not a config key because a repository it judges has no config.
effect: read-only
"""

import argparse
import ast
import os
import sys
from typing import Iterator, List, Optional, Sequence, Set, Tuple

_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

import exit_codes as _helper  # noqa: E402

__all__ = [
    "RULE",
    "find_inits",
    "judge_init",
    "judge_roots",
    "main",
    "python_files",
]

RULE = "R-CODE-12"

_PRUNED_NAME = "__pycache__"
_DEFINITIONS = (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)


def _string_of(node):
    """The str a literal node holds, else None (3.6 ast.Str and 3.8+ Constant)."""
    kind = node.__class__.__name__
    if kind == "Str":
        return node.s
    if kind == "Constant" and isinstance(node.value, str):
        return node.value
    return None


def _target_names(target, out):
    if isinstance(target, ast.Name):
        out.add(target.id)
    elif isinstance(target, (ast.Tuple, ast.List)):
        for item in target.elts:
            _target_names(item, out)
    elif isinstance(target, ast.Starred):
        _target_names(target.value, out)


def _beside(package_dir, name):
    """True when *name* is a submodule file or package folder of *package_dir*."""
    if not package_dir or not name.isidentifier():
        return False
    return os.path.isfile(os.path.join(package_dir, name + ".py")) or os.path.isfile(
        os.path.join(package_dir, name, "__init__.py")
    )


def _is_all(node):
    return isinstance(node, ast.Name) and node.id == "__all__"


# a reference to any of these can edit the module's names, so any reference counts
_EDITORS = frozenset(("exec", "eval", "globals", "vars", "locals"))
_NAMESPACE_EDITS = frozenset(
    ("update", "setdefault", "pop", "popitem", "clear", "__setitem__", "__delitem__")
)
# the module attributes with two leading underscores whose value is not a way to edit
_READ_DUNDERS = frozenset(
    ("__dict__", "__name__", "__doc__", "__file__", "__path__", "__spec__")
    + ("__package__", "__version__", "__all__")
)
# calls that read their first argument; setattr and delattr are judged as edits
_READ_CALLS = frozenset(
    ("len", "vars", "setattr", "delattr", "hasattr", "dir")
    + ("list", "tuple", "set", "sorted", "dict")
)
_SYS_ESCAPES = frozenset(("__dict__", "__getattribute__"))
_COMPREHENSIONS = (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)
_NAMED_EXPR = getattr(ast, "NamedExpr", ())
_ALIAS_ASSIGNMENTS = (ast.Assign, ast.AnnAssign) + (
    (_NAMED_EXPR,) if _NAMED_EXPR else ()
)


def _outer_parts(node):
    """The children of a def, class, lambda or comprehension that run in the scope
    around it (decorators, defaults, bases, the first iterable, and any walrus,
    which binds in the enclosing scope), or None for any other node."""
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)):
        args = node.args
        found = list(getattr(node, "decorator_list", ())) + list(args.defaults)
        found += [d for d in args.kw_defaults if d is not None]
        found += [
            a.annotation
            for a in ast.walk(args)
            if isinstance(a, ast.arg) and a.annotation
        ]
        returns = getattr(node, "returns", None)
        return found + ([returns] if returns is not None else [])
    if isinstance(node, ast.ClassDef):
        return (
            list(node.decorator_list)
            + list(node.bases)
            + [k.value for k in node.keywords]
        )
    if isinstance(node, _COMPREHENSIONS):
        walrus = list(_comprehension_walruses(node))
        return [node.generators[0].iter] + walrus
    return None


def _comprehension_walruses(node):
    """Walrus expressions belonging to the comprehension's containing scope.

    A nested comprehension shares that containing scope; a lambda body owns
    its locals, while the lambda's defaults still run in the containing scope.
    """
    if isinstance(node, _NAMED_EXPR):
        yield node
    parts = _outer_parts(node) if isinstance(node, ast.Lambda) else None
    for child in ast.iter_child_nodes(node) if parts is None else parts:
        yield from _comprehension_walruses(child)


def _module_nodes(node):
    """Every node in one lexical scope, including outer parts of child scopes.

    Comprehension targets stay local even when the compiler inlines them
    (PEP 709, Python 3.12); their walruses bind in the containing scope.
    """
    yield node
    parts = _outer_parts(node)
    for child in ast.iter_child_nodes(node) if parts is None else parts:
        yield from _module_nodes(child)


def _declared(node):
    """The names a statement binds by its own syntax rather than by a Name target:
    an import, a def or class, an except handler, a match capture."""
    if isinstance(node, ast.Import):
        return {a.asname or a.name.split(".")[0] for a in node.names}
    if isinstance(node, ast.ImportFrom):
        return {a.asname or a.name for a in node.names if a.name != "*"}
    kind = node.__class__.__name__
    if kind in ("MatchAs", "MatchStar", "ExceptHandler") or isinstance(
        node, _DEFINITIONS
    ):
        return {node.name} if node.name else set()
    if kind == "MatchMapping" and node.rest:
        return {node.rest}
    return set()


def _plain_binds(stmt):
    """The names an unconditional statement directly in the module body binds."""
    if isinstance(stmt, ast.Assign):
        out = set()
        for target in stmt.targets:
            _target_names(target, out)
        return out
    if isinstance(stmt, ast.AnnAssign) and stmt.value is not None:
        out = set()
        _target_names(stmt.target, out)
        return out
    if isinstance(stmt, (ast.Import, ast.ImportFrom) + _DEFINITIONS):
        return _declared(stmt)
    return set()


def _block_binds(stmts):
    """The names a plain statement binds in *stmts*, or in an if, try or with
    block at any depth among them. The syntax cannot tell which branch runs, so
    a name one branch binds counts: an optional import, a version switch and
    `if TYPE_CHECKING:` are static declarations of the name."""
    found = set()
    for stmt in stmts:
        found |= _plain_binds(stmt)
        if stmt.__class__.__name__ not in ("If", "Try", "TryStar", "With"):
            continue
        for field in ("body", "orelse", "finalbody"):
            found |= _block_binds(getattr(stmt, field, ()))
        for handler in getattr(stmt, "handlers", ()):
            found |= _block_binds(handler.body)
    return found


def _scope_binds(nodes):
    """Names stored, deleted, annotated or declared in one lexical scope."""
    found = set()
    for node in nodes:
        found |= _declared(node)
        if isinstance(node, ast.Name) and isinstance(node.ctx, (ast.Store, ast.Del)):
            found.add(node.id)
    return found


def _global_changes(tree):
    """Module names a nested function or class explicitly declares and changes."""
    found = set()
    for scope in ast.walk(tree):
        if not isinstance(scope, _DEFINITIONS):
            continue
        nodes = [node for stmt in scope.body for node in _module_nodes(stmt)]
        declared = {
            name
            for node in nodes
            if isinstance(node, ast.Global)
            for name in node.names
        }
        found |= declared & _scope_binds(nodes)
    return found


def _is_namespace(node, bindings):
    """True for sys.modules, a module taken from it and that module's __dict__:
    the objects, besides globals(), through which a module's names are edited."""
    if isinstance(node, _NAMED_EXPR):
        return _is_namespace(node.value, bindings)
    if isinstance(node, ast.Subscript):
        node = node.value
    if isinstance(node, ast.Name):
        return bindings.get(node.id) in ("modules", "namespace")
    if not isinstance(node, ast.Attribute):
        return False
    if node.attr == "__dict__":
        return _is_namespace(node.value, bindings)
    if node.attr != "modules":
        return False
    owner = node.value
    if isinstance(owner, ast.Name):
        return bindings.get(owner.id) == "sys"
    return isinstance(owner, ast.Call) or (
        isinstance(owner, ast.Attribute) and owner.attr == "sys"
    )


def _is_own_name(node):
    """Whether an expression is the module's own __name__."""
    return isinstance(node, ast.Name) and node.id == "__name__"


def _namespace_value(node, bindings):
    """Whether an expression yields a module namespace rather than sys itself
    or the sys.modules registry."""
    if isinstance(node, ast.Name):
        return isinstance(node.ctx, ast.Load) and bindings.get(node.id) == "namespace"
    if isinstance(node, _NAMED_EXPR):
        return _namespace_value(node.value, bindings)
    if isinstance(node, ast.Subscript):
        key = node.slice
        if key.__class__.__name__ == "Index":
            key = getattr(key, "value", key)
        return (
            _is_namespace(node.value, bindings)
            and not _namespace_value(node.value, bindings)
            and _is_own_name(key)
        )
    if isinstance(node, ast.Attribute) and node.attr == "__dict__":
        return _namespace_value(node.value, bindings)
    if isinstance(node, ast.Call) and node.args and _is_own_name(node.args[0]):
        called = getattr(node.func, "attr", getattr(node.func, "id", None))
        if called == "import_module":
            return True
        if (
            called == "get"
            and isinstance(node.func, ast.Attribute)
            and _registry_value(node.func.value, bindings)
        ):
            return True
    if isinstance(node, ast.Call) and isinstance(node.func, ast.Name):
        return node.func.id == "globals" or (
            node.func.id == "vars"
            and len(node.args) == 1
            and _namespace_value(node.args[0], bindings)
        )
    return False


def _sys_value(node, bindings):
    """Whether an expression is the sys module by a name bound to it."""
    if isinstance(node, _NAMED_EXPR):
        return _sys_value(node.value, bindings)
    return (
        isinstance(node, ast.Name)
        and isinstance(node.ctx, ast.Load)
        and bindings.get(node.id) == "sys"
    )


def _registry_value(node, bindings):
    """Whether an expression is sys.modules itself, not an entry of it."""
    if isinstance(node, _NAMED_EXPR):
        return _registry_value(node.value, bindings)
    if isinstance(node, ast.Name):
        return isinstance(node.ctx, ast.Load) and bindings.get(node.id) == "modules"
    return (
        isinstance(node, ast.Attribute)
        and node.attr == "modules"
        and _is_namespace(node, bindings)
    )


def _reads_attribute(name):
    """Whether taking attribute *name* of a namespace can only read it: a bound
    edit method can be kept and called later, so taking one is not a read."""
    if name is None or name in _NAMESPACE_EDITS:
        return False
    dunder = name.startswith("__") and name.endswith("__")
    return not dunder or name in _READ_DUNDERS


def _namespace_read(node, parent):
    """The explicit receiver, size, membership, identity and iteration positions
    that read a namespace, or sys.modules, without handing it to unknown code."""
    if isinstance(parent, ast.Attribute):
        return _reads_attribute(parent.attr)
    if isinstance(parent, ast.Subscript):
        return parent.value is node
    if isinstance(parent, (ast.For, ast.AsyncFor, ast.comprehension)):
        return parent.iter is node
    if isinstance(parent, ast.Compare):
        # The left side of a membership test is handed to the container's own
        # __contains__, which is unknown code; the right side is only read.
        operands = [parent.left] + parent.comparators
        return all(
            isinstance(op, (ast.Is, ast.IsNot))
            or (isinstance(op, (ast.In, ast.NotIn)) and operands[at] is not node)
            for at, op in enumerate(parent.ops)
        )
    if isinstance(parent, ast.Call) and isinstance(parent.func, ast.Name):
        if not parent.args or parent.args[0] is not node:
            return False
        if parent.func.id == "getattr" and len(parent.args) > 1:
            name = _literal_text(parent.args[1])
            return name != "__dict__" and _reads_attribute(name)
        return parent.func.id in _READ_CALLS
    return isinstance(node, _NAMED_EXPR) and isinstance(parent, ast.Expr)


def _sys_read(node, parent):
    """The positions that use sys without giving it a name nothing follows."""
    if isinstance(parent, ast.Attribute):
        return parent.attr not in _SYS_ESCAPES
    if isinstance(parent, ast.Call) and isinstance(parent.func, ast.Name):
        if parent.func.id == "getattr" and len(parent.args) > 1:
            name = _literal_text(parent.args[1])
            return name is not None and name not in _SYS_ESCAPES | {"modules"}
        return parent.func.id in ("hasattr", "dir")
    return isinstance(node, _NAMED_EXPR) and isinstance(parent, ast.Expr)


def _other_object(node, bindings):
    """Whether syntax proves this object is distinct from the current module."""
    if isinstance(node, ast.Name):
        return bindings.get(node.id) == "other"
    if isinstance(node, ast.Attribute) and node.attr == "__dict__":
        return _other_object(node.value, bindings)
    return isinstance(node, (ast.List, ast.Tuple, ast.Dict, ast.Set)) or (
        node.__class__.__name__ in ("Constant", "Str", "Num", "NameConstant", "Bytes")
    )


def _literal_text(node):
    """The text of a string literal or of a subscript holding one, else None."""
    if node.__class__.__name__ == "Index":  # the subscript wrapper before 3.9
        node = node.value
    if node.__class__.__name__ == "Str":  # the string literal before 3.8
        return node.s
    text = getattr(node, "value", None)
    return text if isinstance(text, str) else None


def _may_edit_listed(target, name, bindings, listed):
    """Whether an edit of *name* on *target* can touch a listed export: the
    target is not known, so only a listed name counts against it."""
    return name in listed and not _other_object(target, bindings)


def _edit_reason(node, bindings, listed):
    """What an arbitrary namespace edit is, when the node is one that can remove
    a module name, else None. Any reference to exec, eval, globals(), vars() or
    locals() counts, read or not, because telling a read from an edit is flow.
    An edit of an object that syntax does not identify counts only when it
    names one of *listed*, the names __all__ holds: a delete from a local dict
    or an attribute set on self is ordinary code."""
    if isinstance(node, ast.Name) and node.id in _EDITORS:
        return "a reference to %s" % node.id
    if isinstance(node, ast.Call):
        func = node.func
        setting = isinstance(func, ast.Name) and func.id in ("setattr", "delattr")
        if setting and node.args:
            name = _literal_text(node.args[1]) if len(node.args) > 1 else None
            if _is_namespace(node.args[0], bindings):
                return "a %s on the module" % func.id
            if _may_edit_listed(node.args[0], name, bindings, listed):
                return "a %s of %r on an object that may be the module" % (
                    func.id,
                    name,
                )
        edits = isinstance(func, ast.Attribute) and func.attr in _NAMESPACE_EDITS
        if edits and _is_namespace(func.value, bindings):
            return "an edit of sys.modules"
    stores = isinstance(node, (ast.Subscript, ast.Attribute)) and isinstance(
        node.ctx, (ast.Store, ast.Del)
    )
    if stores and _is_namespace(node.value, bindings):
        return "a store into or a delete from sys.modules"
    if stores and isinstance(node.ctx, ast.Del):
        owner, name = node.value, getattr(node, "attr", None)
        if isinstance(node, ast.Subscript):
            if not (isinstance(owner, ast.Attribute) and owner.attr == "__dict__"):
                return None
            name = _literal_text(node.slice)
        if _may_edit_listed(owner, name, bindings, listed):
            return "a delete of %r from an object that may be the module" % name
    return None


def _first_edit(tree, listed):
    """(line, reason) of the first arbitrary namespace edit anywhere in the
    module, in a def or a class body too since a called function runs at
    import, or None."""
    found = []
    alias_values = set()
    shared = {
        name
        for node in ast.walk(tree)
        if isinstance(node, (ast.Global, ast.Nonlocal))
        for name in node.names
    }

    def visit_scope(scope, inherited):
        nodes = [node for statement in scope.body for node in _module_nodes(statement)]
        bindings = dict(inherited)
        for name in _scope_binds(nodes):
            bindings.pop(name, None)
        if isinstance(scope, (ast.FunctionDef, ast.AsyncFunctionDef)):
            for arg in ast.walk(scope.args):
                if isinstance(arg, ast.arg):
                    bindings.pop(arg.arg, None)
        counts = {}
        for node in nodes:
            for name in _declared(node):
                counts[name] = counts.get(name, 0) + 1
            if isinstance(node, ast.Name) and isinstance(
                node.ctx, (ast.Store, ast.Del)
            ):
                counts[node.id] = counts.get(node.id, 0) + 1
        for node in nodes:
            if (
                isinstance(node, ast.ClassDef)
                and not node.bases
                and not node.keywords
                and not node.decorator_list
                and counts[node.name] == 1
                and node.name not in shared
            ):
                bindings[node.name] = "other"
            elif isinstance(node, ast.Import):
                for alias in node.names:
                    if alias.name == "sys":
                        bindings[alias.asname or alias.name] = "sys"
            elif (
                isinstance(node, ast.ImportFrom)
                and node.level == 0
                and node.module == "sys"
            ):
                for alias in node.names:
                    if alias.name == "modules":
                        bindings[alias.asname or alias.name] = "modules"
            elif isinstance(node, ast.ImportFrom):
                for alias in node.names:
                    if alias.name == "sys":
                        bindings[alias.asname or alias.name] = "sys"
            elif isinstance(node, _ALIAS_ASSIGNMENTS) and node.value is not None:
                kind = isinstance(node.value, ast.Name) and bindings.get(node.value.id)
                if _namespace_value(node.value, bindings):
                    kind = "namespace"
                elif _is_namespace(node.value, bindings):
                    kind = "modules"
                targets = (
                    node.targets if isinstance(node, ast.Assign) else [node.target]
                )
                for target in targets:
                    if kind in ("sys", "modules", "namespace") and isinstance(
                        target, ast.Name
                    ):
                        bindings[target.id] = kind
                if not isinstance(scope, ast.ClassDef) and all(
                    isinstance(target, ast.Name) and target.id not in shared
                    for target in targets
                ):
                    alias_values.add(node.value)
        closure = inherited if isinstance(scope, ast.ClassDef) else None
        for statement in scope.body:
            visit(statement, bindings, closure)

    def visit(node, bindings, closure=None, parent=None):
        if isinstance(node, _NAMED_EXPR) and _namespace_value(node.value, bindings):
            bindings[node.target.id] = "namespace"
        reason = _edit_reason(node, bindings, listed)
        if reason is None and node not in alias_values:
            held = _namespace_value(node, bindings) or _registry_value(node, bindings)
            if (held and not _namespace_read(node, parent)) or (
                _sys_value(node, bindings) and not _sys_read(node, parent)
            ):
                reason = "sys.modules or the module used where it cannot be followed"
        if reason:
            line = (
                node.iter.lineno if isinstance(node, ast.comprehension) else node.lineno
            )
            found.append((line, reason))
        if isinstance(node, _DEFINITIONS):
            for outer in _outer_parts(node):
                visit(outer, bindings, closure, node)
            visit_scope(node, bindings if closure is None else closure)
            return
        if isinstance(node, ast.Lambda):
            for outer in _outer_parts(node):
                visit(outer, bindings, parent=node)
            local = dict(bindings if closure is None else closure)
            for arg in ast.walk(node.args):
                if isinstance(arg, ast.arg):
                    local.pop(arg.arg, None)
            alias_values.update(
                part.value
                for part in _module_nodes(node.body)
                if isinstance(part, _NAMED_EXPR)
            )
            visit(node.body, local, parent=node)
            return
        if isinstance(node, _COMPREHENSIONS):
            # The first iterable runs outside the implicit comprehension scope;
            # its targets and a class namespace cannot hide that expression.
            visit(node.generators[0].iter, bindings, closure, node.generators[0])
            local = dict(bindings if closure is None else closure)
            for index, generator in enumerate(node.generators):
                if index:
                    visit(generator.iter, local, parent=generator)
                visit(generator.target, local, parent=generator)
                for name in ast.walk(generator.target):
                    if isinstance(name, ast.Name):
                        local.pop(name.id, None)
                for condition in generator.ifs:
                    visit(condition, local, parent=generator)
            for field in ("elt", "key", "value"):
                expression = getattr(node, field, None)
                if expression is not None:
                    visit(expression, local, parent=node)
            return
        for child in ast.iter_child_nodes(node):
            visit(child, bindings, closure, node)

    visit_scope(tree, {})
    return min(found) if found else None


def _has_star_import(tree):
    """Whether the module holds a star import, which can add any name."""
    return any(
        isinstance(n, ast.ImportFrom) and any(a.name == "*" for a in n.names)
        for n in ast.walk(tree)
    )


def _all_occurrences(tree):
    """The statement and target of the one plain top-level assignment of
    `__all__` (None when there is not exactly one), and the sorted lines of every
    other occurrence of the name at any depth: a Name, a parameter, a global or
    nonlocal statement, an import or def of it. A def, class or lambda body that
    reads, mutates or rebinds it runs at import or when called, so none is
    followed; a local of that name is not told from the module's."""
    targets = []
    for stmt in tree.body:
        if isinstance(stmt, ast.Assign):
            targets.extend((t, stmt) for t in stmt.targets if _is_all(t))
        elif isinstance(stmt, ast.AnnAssign) and stmt.value is not None:
            targets.extend([(stmt.target, stmt)] if _is_all(stmt.target) else [])
    allowed, owner = targets[0] if len(targets) == 1 else (None, None)
    lines = set()
    for n in ast.walk(tree):
        if n is allowed:
            continue
        named = _is_all(n) or (isinstance(n, ast.arg) and n.arg == "__all__")
        names = n.names if isinstance(n, (ast.Global, ast.Nonlocal)) else ()
        if named or "__all__" in names or "__all__" in _declared(n):
            lines.add(n.lineno)
    return owner, sorted(lines)


def _cannot(line, text, why):
    return (
        line,
        "__all__ lists %r, which cannot be judged: %s; bind %r by a plain "
        "top-level statement, or remove it from __all__" % (text, why, text),
    )


def _edited(line, text, edit):
    where, reason = edit
    return (
        line,
        "__all__ lists %r, which cannot be judged: line %d holds %s, which can "
        "remove a name at run time; remove the dynamic namespace edit, or keep "
        "this package's __init__.py free of it" % (text, where, reason),
    )


def _verdicts(tree, nodes, names, package_dir, notes):
    """A finding per listed name that is not bound. With an arbitrary namespace
    edit anywhere in the module every name cannot be judged, since the edit can
    remove a plainly bound one. Otherwise a name is bound when _block_binds finds
    it, or a module `__getattr__` serves it, and nothing can unbind it; and
    unbound when nothing in the module binds it and nothing adds names; any
    other name cannot be judged, and says why. One only a star import may supply
    goes to *notes*."""
    edit = _first_edit(tree, {text for _line, text in names})
    if edit:
        return [_edited(line, text, edit) for line, text in names]
    declared = _block_binds(tree.body)
    unbinds = {
        n.id for n in nodes if isinstance(n, ast.Name) and isinstance(n.ctx, ast.Del)
    }
    unbinds |= {n.name for n in nodes if isinstance(n, ast.ExceptHandler) and n.name}
    bound_somewhere = _global_changes(tree)
    unbinds |= bound_somewhere
    bound_somewhere |= _scope_binds(nodes)
    lazy = "__getattr__" in declared
    star = _has_star_import(tree)
    found = []
    for line, text in names:
        if (text in declared or lazy) and text not in unbinds:
            continue
        if _beside(package_dir, text):
            continue
        if text in unbinds:
            why = "a del, an except-as or a function's global can unbind it"
        elif star:
            notes.append(_cannot(line, text, "a star import may supply it at run time"))
            continue
        elif text in bound_somewhere:
            why = (
                "no plain top-level statement binds it (a bare annotation binds "
                "nothing; a loop, a match, a walrus or a function may)"
            )
        else:
            found.append(
                (line, "__all__ lists %r, which this module does not bind" % text)
            )
            continue
        found.append(_cannot(line, text, why))
    return found


def judge_init(source, package_dir=None, notes=None):
    """Judge one `__init__.py` against R-CODE-12 and return (line, message) pairs.

    *source* is the file's text; *package_dir*, when given, is its folder, so a
    listed submodule counts as bound. A listed name only a star import may supply
    is no fault the tree shows: its pair is appended to *notes* when a list is
    given, and is a finding for a caller that gives no place for it. Raises SyntaxError or ValueError for text
    that does not parse: a caller reports that its own way."""
    tree = ast.parse(source)
    # ast.parse accepts a module-level return or nonlocal; the compiler rejects
    # those contexts without executing the module or supplying binding facts.
    compile(tree, "<__init__>", "exec", dont_inherit=True)
    nodes = list(_module_nodes(tree))
    stmt, lines = _all_occurrences(tree)
    if stmt is None and not lines:
        return [(1, "defines no __all__ (public API surface)")]
    if lines:
        return [
            (
                line,
                "__all__ cannot be judged: it is referenced here other than by its "
                "one assignment, a plain top-level list or tuple of strings; write "
                "it once there and take the other reference out",
            )
            for line in lines
        ]
    value = stmt.value
    if not isinstance(value, (ast.List, ast.Tuple)):
        return [(stmt.lineno, "__all__ is not a list or tuple literal")]
    found: List[Tuple[int, str]] = []
    names = []
    for elt in value.elts:
        text = _string_of(elt)
        if text is None:
            found.append(
                (elt.lineno, "__all__ holds an element that is not a string literal")
            )
        else:
            names.append((elt.lineno, text))
    seen: Set[str] = set()
    for line, text in names:
        if text in seen:
            found.append((line, "__all__ lists %r twice" % text))
        seen.add(text)
    found.extend(
        _verdicts(tree, nodes, names, package_dir, found if notes is None else notes)
    )
    return sorted(found)


def python_files(base, unreadable=None):
    """Every .py file under *base*, sorted, without following a link into a
    folder and without a folder whose name starts with a dot or is __pycache__.

    A folder the walk cannot list is appended to *unreadable* as (path, error)
    when a list is given, because a folder that vanishes from the scan would let
    the run read as a pass over code nobody judged."""

    def _note(exc):
        if unreadable is not None:
            unreadable.append((exc.filename or base, exc))

    out = []
    for dirpath, dirnames, filenames in os.walk(base, onerror=_note):
        dirnames[:] = sorted(
            d for d in dirnames if not d.startswith(".") and d != _PRUNED_NAME
        )
        out.extend(
            os.path.join(dirpath, f) for f in sorted(filenames) if f.endswith(".py")
        )
    return out


def find_inits(files):
    """The `__init__.py` files among *files*."""
    return [f for f in files if os.path.basename(f) == "__init__.py"]


def _rel(path, root):
    return os.path.relpath(path, root).replace(os.sep, "/")


def _findings_for(path, root, notes):
    """(findings, unjudged) for one `__init__.py`: a file that cannot be read
    is unjudged, since nothing was learned about it; one that cannot be parsed
    is a finding. What judge_init only notes is appended to *notes*."""
    rel = _rel(path, root)
    noted: List[Tuple[int, str]] = []
    try:
        with open(path, encoding="utf-8-sig") as fh:
            source = fh.read()
    except (OSError, UnicodeDecodeError) as exc:
        return [], [(rel, "could not read (%s)" % exc)]
    try:
        pairs = judge_init(source, os.path.dirname(path), noted)
    except (SyntaxError, ValueError) as exc:
        return [(rel, 1, "cannot parse (%s)" % exc)], []
    notes.extend((rel, line, message) for line, message in noted)
    return [(rel, line, message) for line, message in pairs], []


def judge_roots(root, roots, notes=None):
    """Walk each of *roots* (paths under *root*) and judge every `__init__.py`.

    Return (python file count, `__init__.py` count, findings as (path, line,
    message), unjudged as (path, reason)). A folder or file the run could not
    read is unjudged, never absent. A listed name only a star import may supply
    is appended to *notes* as (path, line, message), or is a finding when no
    list is given."""
    files: List[str] = []
    unreadable: List[Tuple[str, BaseException]] = []
    for base in roots:
        files.extend(python_files(base, unreadable))
    inits = find_inits(sorted(set(files)))
    findings = []
    unjudged = [
        (_rel(path, root), "could not read (%s)" % exc) for path, exc in unreadable
    ]
    for path in inits:
        found, skipped = _findings_for(path, root, findings if notes is None else notes)
        findings.extend(found)
        unjudged.extend(skipped)
    return len(set(files)), len(inits), findings, sorted(set(unjudged))


def _resolve_roots(root, names):
    """The absolute code roots, or an error sentence. A root must be a folder
    inside *root*."""
    real = os.path.realpath(root)
    out = []
    for name in names:
        full = os.path.realpath(os.path.join(real, name))
        if full != real and not full.startswith(real + os.sep):
            return None, "%s leaves the repository" % name
        if not os.path.isdir(full):
            return None, "%s is not a folder" % name
        out.append(full)
    return out, ""


def _iter_lines(findings) -> Iterator[str]:
    for path, line, message in findings:
        yield "%s:%d: %s" % (path, line, message)


def main(argv: Optional[Sequence[str]] = None):
    """Run the standards over one repository and return an ExitCode member."""
    ap = argparse.ArgumentParser(
        description="Judge a repository's Python against the vault code standards "
        "(R-CODE-12: a package's public names are one literal __all__). Needs no "
        "config/project.json."
    )
    ap.add_argument(
        "--root",
        default=".",
        help="the repository to judge (default: the working directory)",
    )
    ap.add_argument(
        "--roots",
        nargs="+",
        default=["."],
        help="the code roots under --root (default: the repository root itself)",
    )
    args = ap.parse_args(argv)
    root = os.path.realpath(args.root)
    if not os.path.isdir(root):
        return _helper.report(
            _helper.ExitCode.USAGE,
            "standard_checks: the repository is not a folder",
            args.root,
            "pass --root a folder",
        )
    bases, problem = _resolve_roots(root, args.roots)
    if bases is None:
        return _helper.report(
            _helper.ExitCode.USAGE,
            "standard_checks: a code root cannot be used",
            problem,
            "pass --roots folders inside --root",
        )
    notes: List[Tuple[str, int, str]] = []
    python_count, init_count, findings, unjudged = judge_roots(root, bases, notes)
    for text in _iter_lines(notes):
        print("note: %s" % text)
    for text in _iter_lines(findings):
        print(text)
    for path, reason in unjudged:
        print("%s: %s" % (path, reason))
    if findings:
        return _helper.report(
            _helper.ExitCode.FAILED,
            "standard_checks: %s failed" % RULE,
            "%d finding(s) in %d __init__.py file(s), and %d path(s) could not be read"
            % (len(findings), init_count, len(unjudged)),
            "fix each line printed above, then run it again",
        )
    if unjudged:
        return _helper.report(
            _helper.ExitCode.NOTHING_JUDGED,
            "standard_checks: could not judge %d path(s)" % len(unjudged),
            "the folders and files printed above could not be read",
            "make them readable by this user, then run it again",
        )
    if python_count == 0:
        return _helper.report(
            _helper.ExitCode.NOTHING_JUDGED,
            "standard_checks: no Python file found",
            "under %s" % " ".join(args.roots),
            "pass --roots the folders that hold the code",
        )
    if init_count == 0:
        return _helper.report(
            _helper.ExitCode.NOTHING_JUDGED,
            "standard_checks: %d Python file(s) but no __init__.py to judge"
            % python_count,
            "under %s" % " ".join(args.roots),
            "pass --roots the folders that hold the packages",
        )
    print("%s: %d __init__.py file(s) judged, none failing" % (RULE, init_count))
    return _helper.ExitCode.OK


if __name__ == "__main__":
    _helper.finish(main())
