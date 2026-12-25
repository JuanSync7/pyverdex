"""
title: pytest markers read from source — which collected tests a marker call applies to
kind: script
layer: n/a
summary: The one reader of `pytest.mark.<name>(...)` calls, and of `mark.<name>(...)` after `from pytest import mark`, from a test file's syntax tree, shared by the end-to-end coverage gate (tests/integration/test_e2e_coverage.py) and requirement traceability (scripts/traceability.py). collection_rule and full_rule read the names pytest collects from a running session's ini, and collection_rule_from_ini reads the same four ini values (python_functions, python_classes, python_files, norecursedirs) outside a session by starting pytest in process with collection switched off, so nothing under the tests root is imported; it raises MarkerError when pytest is absent, exits with a usage error, or reads an ini file from outside the project. attached_markers derives from marked_tests and includes only calls that apply to at least one collected test; marked_tests says which collected tests each call applies to, including tests inherited through earlier unrebound direct same-file bases in MRO order and known unittest TestCase bases; unresolved bases supply no inherited tests, while a class retains its own methods; imported/assigned test-like bindings supply no collected tests or placeholder names, and an empty list means none; both count a definition only when pytest would collect it: its name matches, it is neither a fixture nor a property, no later def, class, assignment, import, exception or match capture, or `del` of the same name replaces it (bare annotations and comprehension targets do not replace a value; walruses do), its `__test__` is not false, and a plain pytest class inherits neither a constructor nor a false `__test__`. dir_recursed says whether pytest enters a directory (`norecursedirs`, a virtual environment, `__pycache__`); marker_ids returns a call's string-literal arguments or the reason they cannot be read. It judges by name, never by importing a test, so marked_tests and nonrunning_tests share one inventory of proven tests, including skipped tests (nonrunning_tests identifies source-visible unconditional or literal conditional skips and first applicable unconditional or literal-true conditional xfail marks with a false literal run, including literal parameter cases and empty sets, augmented pytestmark, module-level pytest.skip, unittest.skip, literal unittest.skipIf/skipUnless and earlier unrebound direct same-file bases, resolving skip names through module import bindings; unittest class skips require TestCase; imported, aliased, conditional or rebound bases supply no inherited tests; a class retains its own methods; runtime changes are not visible (docs/guides/limits-and-troubleshooting.md)), a marker reached through any other name is not seen, and a conftest's `collect_ignore` is not seen either; tests/integration/test_requirement_traceability.py compares the reading with pytest's own collection. It writes nothing and is never run.
"""

from __future__ import annotations

import ast
import contextlib
import fnmatch
import io
import os
from typing import TYPE_CHECKING, NamedTuple

if TYPE_CHECKING or __package__:
    from .module_identity import register_module
else:
    from module_identity import register_module

__all__ = [
    "CollectionRule",
    "MarkerError",
    "attached_markers",
    "collected",
    "collection_rule",
    "collection_rule_from_ini",
    "dir_recursed",
    "file_collected",
    "full_rule",
    "is_marker",
    "marked_tests",
    "marker_ids",
    "nonrunning_tests",
]

# pytest's exit codes for "ran, with or without failures or tests": anything
# else means it never got as far as reading the ini (a usage or internal error).
_PYTEST_RAN = (0, 1, 5)


class MarkerError(Exception):
    """The collection rule could not be read: pytest is not importable, did not
    configure, or took its ini from outside the project."""


class CollectionRule(NamedTuple):
    """The four ini values that decide what pytest collects as a test:
    `python_functions`, `python_classes`, `python_files` and `norecursedirs`."""

    functions: tuple[str, ...]
    classes: tuple[str, ...]
    files: tuple[str, ...]
    norecurse: tuple[str, ...]


def is_marker(node, marker):
    """True when *node* is the attribute chain `<anything>.mark.<marker>`, or
    `mark.<marker>` on the bare name `from pytest import mark` binds."""
    if not (isinstance(node, ast.Attribute) and node.attr == marker):
        return False
    base = node.value
    return (isinstance(base, ast.Attribute) and base.attr == "mark") or (
        isinstance(base, ast.Name) and base.id == "mark"
    )


def collected(name, patterns):
    """True when pytest collects *name* under *patterns*: each is a prefix, or
    a glob when it holds a glob character, as pytest's own matcher reads it."""
    return any(
        name.startswith(p) or (any(c in p for c in "*?[") and fnmatch.fnmatch(name, p))
        for p in patterns
    )


_DEFS = (ast.FunctionDef, ast.AsyncFunctionDef)
# A class that defines either is one pytest refuses to collect, with a warning.
_CONSTRUCTORS = ("__init__", "__new__")
# The attribute pytest reads on a module, class or function: false means
# "not a test".
_SWITCH = "__test__"


def _bound(stmt):
    """The names *stmt* binds or deletes in its own scope: a def, a class, an
    import, an assignment target, exception or pattern capture, and the same
    inside a block, where whether it runs cannot be read from source. A bare
    annotation binds no value; comprehension targets belong to their own scope,
    while walruses bind here. A nested def or class binds only its own name."""
    names, stack = set(), [stmt]
    while stack:
        node = stack.pop()
        if isinstance(node, _DEFS + (ast.ClassDef,)):
            names.add(node.name)
        elif isinstance(node, (ast.Import, ast.ImportFrom)):
            names.update(a.asname or a.name.split(".")[0] for a in node.names)
        elif isinstance(node, ast.Lambda) or (
            isinstance(node, ast.AnnAssign) and node.value is None
        ):
            pass
        elif isinstance(node, ast.comprehension):
            # Iteration targets are local even when Python inlines the
            # comprehension (PEP 709); walruses in its expressions are not.
            stack.extend([node.iter] + node.ifs)
        else:
            kind = node.__class__.__name__
            if kind in ("ExceptHandler", "MatchAs", "MatchStar") and node.name:
                names.add(node.name)
            elif kind == "MatchMapping" and node.rest:
                names.add(node.rest)
            if isinstance(node, ast.Name) and isinstance(
                node.ctx, (ast.Store, ast.Del)
            ):
                names.add(node.id)
            stack.extend(ast.iter_child_nodes(node))
    return names


def _plain_assignments(stmt):
    """(target, value) for each target of `<target> = <value>` and of
    `<target>: <type> = <value>`; nothing for any other statement."""
    if isinstance(stmt, ast.Assign):
        return [(target, stmt.value) for target in stmt.targets]
    if isinstance(stmt, ast.AnnAssign) and stmt.value is not None:
        return [(stmt.target, stmt.value)]
    return []


def _on(value):
    # Only a constant can be read from source; anything computed is taken as
    # "off", so the marker under it is reported rather than counted.
    return isinstance(value, ast.Constant) and bool(value.value)


def _scope(body):
    """(live, off, bound) for the statements of one module or class body.
    *live* holds id() of each statement that is still what one of its names
    holds when the scope ends: a later statement that binds or deletes the
    same name replaces an earlier one, and pytest collects only what the
    name holds last. *off* holds each name given a `__test__` that is not a
    true constant, by `<name>.__test__ = ...` or, for the scope itself, under
    the name `__test__`. *bound* is every name the scope binds."""
    last, off = {}, set()
    for stmt in body:
        bound = _bound(stmt)
        for name in bound:
            last[name] = stmt
        for target, value in _plain_assignments(stmt):
            if isinstance(target, ast.Name):
                switched, named = target.id, target.id
            elif isinstance(target, ast.Attribute) and isinstance(
                target.value, ast.Name
            ):
                switched, named = target.value.id, target.attr
            else:
                continue
            if named != _SWITCH:
                continue
            if _on(value):
                off.discard(switched)
            else:
                off.add(switched)
            bound.discard(_SWITCH)
        if _SWITCH in bound:
            # Bound by unpacking or inside a block: its value cannot be read
            # from source, so it is taken as off.
            off.add(_SWITCH)
    return {id(stmt) for stmt in last.values()}, off, set(last)


def _mark_items(stmt):
    value = stmt.value
    return value.elts if isinstance(value, (ast.List, ast.Tuple)) else [value]


def attached_markers(tree, marker, rule):
    """ids of calls marked_tests maps to at least one collected test.

    Function and class decorators and module- or class-level `pytestmark`
    items count only with a nonempty mapping. Skips are judged separately by
    nonrunning_tests.
    """
    return {call for call, tests in marked_tests(tree, marker, rule).items() if tests}


def collection_rule(config):
    """(python_functions, python_classes): the names pytest collects as tests,
    read from the running session's ini so a project that renames them is
    judged by its own rule."""
    return (
        tuple(config.getini("python_functions")),
        tuple(config.getini("python_classes")),
    )


def full_rule(config):
    """The CollectionRule of a pytest *config*: collection_rule plus the
    `python_files` patterns that decide which files are test modules and the
    `norecursedirs` patterns that decide which directories are never entered."""
    functions, classes = collection_rule(config)
    return CollectionRule(
        functions,
        classes,
        tuple(config.getini("python_files")),
        tuple(config.getini("norecursedirs")),
    )


def file_collected(rel, patterns):
    """True when pytest collects the file at POSIX path *rel* as a test module:
    a pattern with no `/` is matched against the file name; a relative pattern
    containing `/` matches the path's suffix, as pytest's fnmatch_ex does for
    the absolute paths its collector supplies."""
    name = rel.rsplit("/", 1)[-1]
    return any(
        fnmatch.fnmatch("/" + rel, "*/" + p) if "/" in p else fnmatch.fnmatch(name, p)
        for p in patterns
    )


def dir_recursed(path, rel, patterns):
    """True when pytest enters the directory at *path* (POSIX path *rel* below
    the project root) while collecting. It never enters `__pycache__`, the root
    of a virtual environment (a `pyvenv.cfg`, or a `conda-meta/history`), or a
    directory a `norecursedirs` pattern in *patterns* matches: a pattern with
    no `/` against the directory's name, any other against the end of its path,
    as pytest's own matcher does."""
    name = rel.rsplit("/", 1)[-1]
    if name == "__pycache__":
        return False
    if os.path.isfile(os.path.join(path, "pyvenv.cfg")) or os.path.isfile(
        os.path.join(path, "conda-meta", "history")
    ):
        return False
    return not any(
        fnmatch.fnmatch("/" + rel, "*/" + p) if "/" in p else fnmatch.fnmatch(name, p)
        for p in patterns
    )


def _is_pytestmark(stmt):
    if isinstance(stmt, ast.AnnAssign):
        return (
            isinstance(stmt.target, ast.Name)
            and stmt.target.id == "pytestmark"
            and stmt.value is not None
        )
    return isinstance(stmt, ast.Assign) and any(
        isinstance(t, ast.Name) and t.id == "pytestmark" for t in stmt.targets
    )


def _class_definitions(body, outer):
    bindings: dict[str, list[ast.stmt]] = {}
    for stmt in body:
        for name in _bound(stmt):
            bindings.setdefault(name, []).append(stmt)
    definitions = dict(outer)
    for name, statements in bindings.items():
        definitions.pop(name, None)
        if len(statements) == 1 and isinstance(statements[0], ast.ClassDef):
            definitions[name] = statements[0]
    return definitions


def _class_mro(stmt, definitions, resolve, seen=frozenset()):
    """The C3 order of proven bases, or None for unresolved/invalid inheritance."""
    if id(stmt) in seen:
        return None
    parents, orders = [], []
    for base in stmt.bases:
        origin = resolve(base)
        if origin in _TESTCASES or (isinstance(base, ast.Name) and base.id == "object"):
            parent = origin or "object"
            order = [parent, "object"] if origin in _TESTCASES else [parent]
        else:
            parent = definitions.get(base.id) if isinstance(base, ast.Name) else None
            if parent is None or parent.lineno >= stmt.lineno:
                return None
            order = _class_mro(parent, definitions, resolve, seen | {id(stmt)})
            if order is None:
                return None
        parents.append(parent)
        orders.append(list(order))
    if len(set(parents)) != len(parents):
        return None
    orders.append(parents)
    result = [stmt]
    while any(orders):
        orders = [order for order in orders if order]
        head = next(
            (
                order[0]
                for order in orders
                if all(order[0] not in other[1:] for other in orders)
            ),
            None,
        )
        if head is None:
            return None
        result.append(head)
        for order in orders:
            if order[0] == head:
                order.pop(0)
    return result


def _test_inventory(tree, rule):
    """(name, definition, outer marks, unittest class skip) for proven tests.

    Both marker placement and skip detection consume the effective namespace:
    an earlier MRO binding shadows later bases even when it is not a test.
    Unknown bases supply no inherited methods; a class retains its own tests.
    """
    resolve = _import_resolver(tree)
    out = []

    def visit(
        bodies,
        prefix,
        definitions,
        marks,
        skipped,
        *,
        testcase=False,
        off_classes=frozenset(),
        switched_off=frozenset(),
    ):
        namespace, disabled = {}, set()
        for index, body in enumerate(bodies):
            _, off, _ = _scope(body)
            if _SWITCH not in namespace and (_SWITCH in off or index in switched_off):
                return
            for name in off:
                if name not in namespace:
                    disabled.add(name)
            last = {}
            for stmt in body:
                for name in _bound(stmt):
                    last[name] = stmt
            for name, stmt in last.items():
                namespace.setdefault(name, stmt)
        functions = ("test",) if testcase else rule[0]
        found = [
            (name, stmt)
            for name, stmt in namespace.items()
            if name not in disabled
            and isinstance(stmt, _DEFS)
            and collected(name, functions)
            and not _fixture_or_property(stmt, resolve)
        ]
        if testcase and not found:
            fallback = namespace.get("runTest")
            if isinstance(fallback, _DEFS):
                found = [("runTest", fallback)]
        for name, stmt in found:
            out.append((prefix + name, stmt, marks, skipped))
        if testcase:
            return
        definitions = _class_definitions(bodies[0], definitions)
        off_classes = off_classes | {
            id(definition)
            for name, definition in definitions.items()
            if name in disabled
        }
        for name, stmt in namespace.items():
            if name in disabled or not isinstance(stmt, ast.ClassDef):
                continue
            lineage = _class_mro(stmt, definitions, resolve)
            if lineage is None:
                # Pytest still collects methods the class defines itself. Only
                # inherited methods and switches require a resolved lineage.
                lineage = [stmt]
            case = any(isinstance(base, str) and base in _TESTCASES for base in lineage)
            if not case and not collected(name, rule[1]):
                continue
            local = [base for base in lineage if isinstance(base, ast.ClassDef)]
            class_bodies = [base.body for base in local]
            if not case and any(
                _scope(body)[2].intersection(_CONSTRUCTORS) for body in class_bodies
            ):
                continue
            inherited_marks = [
                mark
                for base in reversed(local)
                for mark in _scope_marks(base.body, base.decorator_list)
            ]
            class_skip = case and any(
                _unittest_skip(base.decorator_list, resolve) for base in local
            )
            visit(
                class_bodies,
                prefix + name + "::",
                definitions,
                inherited_marks + marks,
                skipped or class_skip,
                testcase=case,
                off_classes=off_classes,
                switched_off={
                    index for index, base in enumerate(local) if id(base) in off_classes
                },
            )

    visit([tree.body], "", {}, _scope_marks(tree.body), skipped=False)
    return out


def marked_tests(tree, marker, rule):
    """{id(call): [test, ...]} for every `<marker>(...)` call in *tree* that
    sits where pytest reads a marker: the collected tests it applies to, each
    as `function` or `Class::method`, sorted. A decorator on a collected
    function names that function; on a collected class, every collected test
    under it; an item of a module- or class-level `pytestmark`, every collected
    test in that scope. An empty list means the call applies to no test pytest
    collects: it decorates a helper, a definition a later statement replaces or
    a class pytest does not collect, or its scope holds no proven collected
    test. Direct same-file bases supply inherited tests in MRO order;
    unittest TestCase bases are known. Unresolved bases supply no inherited
    tests; a class retains its own methods. Imported or assigned test-like
    bindings provide no credit. Fixtures and properties are not tests. Skips are judged separately by
    nonrunning_tests using the same inventory. A call anywhere else (a function
    body, an argument of another call) has no entry."""
    out = {}

    def take(nodes, tests):
        for node in nodes:
            if isinstance(node, ast.Call) and is_marker(node.func, marker):
                out[id(node)] = sorted(set(out.get(id(node), [])) | set(tests))

    def visit_dead(body):
        for stmt in body:
            if _is_pytestmark(stmt) or (
                isinstance(stmt, ast.AugAssign)
                and isinstance(stmt.target, ast.Name)
                and stmt.target.id == "pytestmark"
            ):
                take(_mark_items(stmt), [])
            elif isinstance(stmt, _DEFS + (ast.ClassDef,)):
                take(stmt.decorator_list, [])
                if isinstance(stmt, ast.ClassDef):
                    visit_dead(stmt.body)

    visit_dead(tree.body)
    for name, stmt, marks, _ in _test_inventory(tree, rule):
        take(stmt.decorator_list + marks, [name])
    return out


def marker_ids(call):
    """(ids, None) when every argument of the marker *call* is a positional
    string literal and there is at least one; ([], reason) otherwise. An
    f-string, a name, a keyword or a non-string constant cannot be read from
    source, so it is an error rather than a guess."""
    if call.keywords:
        return [], "takes no keyword argument"
    if not call.args:
        return [], "names no id"
    ids = []
    for arg in call.args:
        if not (isinstance(arg, ast.Constant) and isinstance(arg.value, str)):
            return [], "takes string literals only"
        ids.append(arg.value)
    return ids, None


def _scope_marks(body, decorators=()):
    marks = []
    for stmt in body:
        if _is_pytestmark(stmt):
            marks = _mark_items(stmt)
        elif (
            isinstance(stmt, ast.AugAssign)
            and isinstance(stmt.target, ast.Name)
            and stmt.target.id == "pytestmark"
            and isinstance(stmt.op, ast.Add)
        ):
            marks = marks + _mark_items(stmt)
        elif "pytestmark" in _bound(stmt):
            marks = []
    # Pytest appends decorators, innermost first, to a class's own pytestmark.
    return marks + list(reversed(decorators))


def _unconditional(node: ast.AST) -> bool:
    return not isinstance(node, ast.Call) or (
        not node.args and not any(k.arg in ("condition", None) for k in node.keywords)
    )


# The classes unittest exports that make a class a TestCase; pytest collects both.
_TESTCASES = frozenset({"unittest.TestCase", "unittest.IsolatedAsyncioTestCase"})


def _import_resolver(tree):
    """Resolve names and attributes through this module's direct imports.

    Assignments and imports in blocks do not establish an import binding;
    rebinding a name discards its import origin rather than guessing its value.
    """
    bindings: dict[str, str] = {}
    for stmt in tree.body:
        for name in _bound(stmt):
            bindings.pop(name, None)
        if isinstance(stmt, ast.Import):
            for alias in stmt.names:
                bindings[alias.asname or alias.name.split(".")[0]] = (
                    alias.name if alias.asname else alias.name.split(".")[0]
                )
        elif isinstance(stmt, ast.ImportFrom) and stmt.level == 0 and stmt.module:
            for alias in stmt.names:
                bindings[alias.asname or alias.name] = stmt.module + "." + alias.name

    def public(name):
        # unittest re-exports these from the modules that define them.
        for private in ("unittest.case.", "unittest.async_case."):
            if name.startswith(private):
                return "unittest." + name[len(private) :]
        return name

    def resolve(node):
        if isinstance(node, ast.Call):
            return resolve(node.func)
        if isinstance(node, ast.Name):
            return public(bindings.get(node.id, ""))
        if isinstance(node, ast.Attribute):
            base = resolve(node.value)
            return public(base + "." + node.attr) if base else ""
        return ""

    return resolve


def _fixture_or_property(stmt, resolve):
    return any(
        resolve(node)
        in ("pytest.fixture", "pytest_asyncio.fixture", "builtins.property")
        or (isinstance(node, ast.Name) and node.id == "property")
        for node in stmt.decorator_list
    )


def _literal_skipif(node: ast.AST) -> bool:
    if _unconditional(node):
        return True
    assert isinstance(node, ast.Call)
    keyword = next((k.value for k in node.keywords if k.arg == "condition"), None)
    conditions = [keyword] if keyword is not None else list(node.args)
    # Pytest evaluates strings as expressions, so their truth value is not the
    # string's truth value. Nonliteral conditions require executing test code.
    return any(
        isinstance(value, ast.Constant)
        and not isinstance(value.value, str)
        and bool(value.value)
        for value in conditions
    )


def _nonrunning_marks(marks, resolve):
    xfail_decided = False
    for node in marks:
        name = resolve(node)
        if name == "pytest.mark.skip" or (
            name == "pytest.mark.skipif" and _literal_skipif(node)
        ):
            return True
        if name != "pytest.mark.xfail" or xfail_decided:
            continue
        conditions = (
            list(node.args) + [k.value for k in node.keywords if k.arg == "condition"]
            if isinstance(node, ast.Call)
            else []
        )
        if conditions and all(
            isinstance(value, ast.Constant) and not value.value for value in conditions
        ):
            # Pytest moves past false conditions to the next applicable mark.
            continue
        cannot_run = isinstance(node, ast.Call) and any(
            k.arg == "run" and isinstance(k.value, ast.Constant) and not k.value.value
            for k in node.keywords
        )
        applies = _literal_skipif(node)
        if not applies and cannot_run:
            # Either this conditional mark disables execution or pytest tries
            # the next mark; a later unconditional false run closes both paths.
            continue
        xfail_decided = True
        if applies and cannot_run:
            return True
    return False


def _unittest_skip(decorators, resolve):
    for node in decorators:
        name = resolve(node)
        if name == "unittest.skip":
            return True
        if name not in ("unittest.skipIf", "unittest.skipUnless") or not isinstance(
            node, ast.Call
        ):
            continue
        condition = (
            node.args[0]
            if node.args
            else next((k.value for k in node.keywords if k.arg == "condition"), None)
        )
        if isinstance(condition, ast.Constant) and bool(condition.value) == (
            name == "unittest.skipIf"
        ):
            return True
    return False


def _parameters_nonrunning(decorators, outer_marks, resolve):
    own = list(reversed(decorators))
    cases: list[list[ast.expr]] = [[]]
    for node in own + outer_marks:
        if not (
            isinstance(node, ast.Call) and resolve(node) == "pytest.mark.parametrize"
        ):
            continue
        values = (
            node.args[1]
            if len(node.args) > 1
            else next((k.value for k in node.keywords if k.arg == "argvalues"), None)
        )
        if not isinstance(values, (ast.List, ast.Tuple)):
            continue
        if not values.elts:
            return True
        dimension = []
        for value in values.elts:
            param_marks = []
            if isinstance(value, ast.Call) and resolve(value) == "pytest.param":
                for keyword in value.keywords:
                    if keyword.arg == "marks":
                        param_marks = _mark_items(keyword)
            dimension.append(param_marks)
        cases = [case + marks for case in cases for marks in dimension]
    # Pytest puts parameter marks after function marks but before class/module.
    return all(_nonrunning_marks(own + marks + outer_marks, resolve) for marks in cases)


def nonrunning_tests(tree, rule):
    """Test names disabled by supported syntax, without importing tests.

    One resolver follows direct module imports of pytest and unittest, with
    aliases. Read unconditional skips and literal skipif/skipIf/skipUnless,
    and the first applicable unconditional or literal-true conditional xfail
    with a false literal run, literal parameter lists (including empty lists),
    pytestmark +=, module-level pytest.skip and unittest.skip. Class-level
    unittest skips apply only to TestCase subclasses. Same-file bases must be
    earlier direct definitions with no rebinding; unresolved bases provide no
    inherited tests, while a class retains its own methods. Dynamic marks and
    nonliteral conditional skips remain limits
    (limits-and-troubleshooting.md).
    """
    out = set()
    resolve = _import_resolver(tree)
    module_skip = any(
        isinstance(stmt, ast.Expr)
        and isinstance(stmt.value, ast.Call)
        and resolve(stmt.value) == "pytest.skip"
        and any(
            k.arg == "allow_module_level" and _on(k.value) for k in stmt.value.keywords
        )
        for stmt in tree.body
    )

    for name, stmt, marks, skipped in _test_inventory(tree, rule):
        if (
            module_skip
            or skipped
            or _unittest_skip(stmt.decorator_list, resolve)
            or _parameters_nonrunning(stmt.decorator_list, marks, resolve)
        ):
            out.add(name)
    return out


class _Probe:
    """A pytest plugin that records the collection rule once pytest has read
    its ini, then reports collection as already done so no test file is read."""

    rule = None
    inipath = None

    def pytest_configure(self, config):
        self.rule = full_rule(config)
        self.inipath = config.inipath

    def pytest_collection(self, session):
        return True


def collection_rule_from_ini(root, tests_root):
    """The CollectionRule pytest would use for the tests under
    *root*/*tests_root*, read without a running session: pytest starts in
    process, reads its ini as it would for that directory, and collects
    nothing. Raises MarkerError when pytest is not importable, did not
    configure, or found its ini outside *root* (a parent directory's file would
    judge this project by another project's rule)."""
    try:
        import pytest
    except ImportError as exc:
        raise MarkerError(
            "pytest is not importable (%s); install the `dev` extra" % exc
        ) from None
    probe = _Probe()
    sink = io.StringIO()
    with contextlib.redirect_stdout(sink), contextlib.redirect_stderr(sink):
        code = pytest.main(
            [
                "--collect-only",
                "-q",
                "--noconftest",
                "-p",
                "no:cacheprovider",
                "--rootdir",
                str(root),
                os.path.join(str(root), tests_root),
            ],
            plugins=[probe],
        )
    if probe.rule is None or int(code) not in _PYTEST_RAN:
        raise MarkerError(
            "pytest could not read its collection rule for %s (exit %d)"
            % (tests_root, int(code))
        )
    if probe.inipath is not None:
        real_root = os.path.realpath(str(root))
        ini = os.path.realpath(str(probe.inipath))
        if os.path.commonpath([real_root, ini]) != real_root:
            raise MarkerError(
                "pytest read its ini from outside the project (%s); give the "
                "project its own [tool.pytest.ini_options]" % os.path.basename(ini)
            )
    return probe.rule


register_module(__name__, __file__)
