"""
title: Integration — no error is swallowed without a stated reason
kind: tests
layer: n/a
summary: Fails code that catches an error and throws it away without a stated reason, because the caller then reads a failure as a success. It covers bare and broad `except`, narrow handlers that only drop the error, and calls told to ignore errors.

A suppression is accepted only with a reason after its codes: `BLE001` or `E722` for a
broad handler, `DROP001` for a narrow one, `DROP002` for `contextlib.suppress`,
`DROP003` for an ignore-errors argument or an error callback that returns a fixed value.
ruff honours a suppression without a reason, so this gate is what asks for one.
pyproject.toml lists the DROP codes as `external` so that ruff keeps them.

The narrow and call checks run through scripts/expiring_tier.py: keel is red at once,
and a generated project warns until `expiring_tier.expires`. A walk with no Python file
or no handler to judge fails.

It cannot see a handler that does some work but never looks at the error. The cases that
plant each fault are in test_swallowed_error_gate_proof.py, which stays in the template.
"""

import ast
import sys
from collections import Counter
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "tests"))
sys.path.insert(0, str(_ROOT / "scripts"))

import expiring_tier  # noqa: E402

import source_tree as st  # noqa: E402

try:
    import tomllib
except ModuleNotFoundError:  # before 3.11; pytest itself depends on tomli there
    import tomli as tomllib

pytestmark = pytest.mark.integration

# The exception types that catch every error, so a handler of one that drops
# the error drops any failure at all.
_BROAD = ("Exception", "BaseException")
_CONSTRUCTORS = ("dict", "list", "set", "tuple", "str")
# ruff's codes for a blind `except Exception` and a bare `except:`.
_CODES = ("BLE001", "E722")
# The codes this gate owns, for the drops ruff is not asked to judge: the
# maintainer ruled on 2026-11-03 that one gate holds a dropped error, so a
# generated project meets these through the expiring tier rather than red at
# once from ruff's S110 and S112. pyproject.toml declares them ruff `external`,
# so ruff keeps their suppressions.
_NARROW_CODE = "DROP001"
_SUPPRESS_CODE = "DROP002"
# Calls can discard errors through a flag or through an inert error callback.
_IGNORE_CODE = "DROP003"
# Every code whose suppression must say why the error may be dropped.
_OWNED = _CODES + (_NARROW_CODE, _SUPPRESS_CODE, _IGNORE_CODE)
_FIX = (
    "raise, return the failure, or give the reason after the code: "
    "`# noqa: %s -- <why the error may be dropped>`"
)


def _type_names(node):
    """The names an `except` clause's type expression catches."""
    items = node.elts if isinstance(node, ast.Tuple) else [node]
    out = []
    for item in items:
        if isinstance(item, ast.Name):
            out.append(item.id)
        elif isinstance(item, ast.Attribute):
            out.append(item.attr)
    return out


def _fixed(node, bindings=None):
    """True for a value independent of the error: literals and their containers,
    placeholder-free f-strings, builtin constructors over fixed inputs, or a
    module name bound once to a fixed value. Shadowed names are not fixed."""
    if bindings is None:
        bindings = dict.fromkeys(_CONSTRUCTORS, "constructor")
    if isinstance(node, ast.Constant):
        return True
    if isinstance(node, ast.Name):
        return bindings.get(node.id) == "fixed"
    if isinstance(node, ast.UnaryOp):
        return _fixed(node.operand, bindings)
    if isinstance(node, ast.JoinedStr):
        return all(isinstance(item, ast.Constant) for item in node.values)
    if isinstance(node, (ast.List, ast.Tuple, ast.Set)):
        return all(_fixed(item, bindings) for item in node.elts)
    if isinstance(node, ast.Dict):
        # Unpacking reads a value rather than spelling the container out.
        return all(
            key is not None and _fixed(key, bindings) and _fixed(value, bindings)
            for key, value in zip(node.keys, node.values, strict=True)
        )
    if isinstance(node, ast.Call):
        return (
            isinstance(node.func, ast.Name)
            and bindings.get(node.func.id) == "constructor"
            and all(_fixed(item, bindings) for item in node.args)
            and all(_fixed(keyword.value, bindings) for keyword in node.keywords)
        )
    return False


def _quiet(statement, bindings=None):
    """True for a statement that does nothing with an error: `pass`,
    `continue`, `break`, a `return` of a fixed value or of nothing, an
    assignment of a fixed value (a sentinel the code after the `try` reads),
    or a bare constant (`...`, a string)."""
    if isinstance(statement, (ast.Pass, ast.Continue, ast.Break)):
        return True
    if isinstance(statement, ast.Return):
        return statement.value is None or _fixed(statement.value, bindings)
    if isinstance(statement, (ast.Assign, ast.AnnAssign)):
        return statement.value is not None and _fixed(statement.value, bindings)
    return isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Constant)


def _swallows(handler, bindings=None):
    """What *handler* catches when it throws the error away, else None."""
    if handler.type is None:
        return "a bare `except:`"
    caught = [name for name in _type_names(handler.type) if name in _BROAD]
    if not caught:
        return None
    if any(isinstance(n, ast.Raise) for s in handler.body for n in ast.walk(s)):
        return None
    if all(_quiet(statement, bindings) for statement in handler.body):
        return "`except %s` that only drops the error" % caught[0]
    return None


def _drops(statement):
    """True for a statement that does nothing at all with an error: `pass`,
    `continue`, `break`, or a bare constant (`...`, a string)."""
    if isinstance(statement, (ast.Pass, ast.Continue, ast.Break)):
        return True
    return isinstance(statement, ast.Expr) and isinstance(statement.value, ast.Constant)


def _narrow_drop(handler, bindings=None):
    """What a narrow *handler* catches when its body only drops the error or
    puts a fixed value in its place, else None; a bare or broad handler is
    `_swallows`'s to judge."""
    if handler.type is None or set(_type_names(handler.type)) & set(_BROAD):
        return None
    caught = "`except %s`" % ast.unparse(handler.type)
    if all(_drops(statement) for statement in handler.body):
        return caught + " that only drops the error"
    if all(_quiet(statement, bindings) for statement in handler.body):
        return caught + " that puts a fixed value in place of the error"
    return None


def _clause_lines(handler):
    """The lines of the `except` clause itself, before its body."""
    last = max(handler.lineno, handler.body[0].lineno - 1)
    return range(handler.lineno, last + 1)


def _call_lines(call):
    """Every line the call spans, so a reason after its closing bracket counts."""
    return range(call.lineno, call.end_lineno + 1)


def _reasoned(reasons, lines, owned):
    """True when one of *lines* carries a suppression of a code in *owned*
    with a non-blank reason."""
    for lineno in lines:
        codes, reason = reasons.get(lineno, ((), ""))
        if set(codes) & set(owned) and not st.blank(reason):
            return True
    return False


def _suppress_binding(node, bindings):
    """The contextlib binding an expression refers to, or None."""
    if isinstance(node, ast.Name):
        return bindings.get(node.id)
    if (
        isinstance(node, ast.Attribute)
        and node.attr == "suppress"
        and isinstance(node.value, ast.Name)
        and bindings.get(node.value.id) == "contextlib"
    ):
        return "suppress"
    return None


def _scope_nodes(node):
    """Nodes in one lexical scope, excluding the bodies of nested scopes."""
    yield node
    if isinstance(
        node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)
    ):
        return
    for child in ast.iter_child_nodes(node):
        yield from _scope_nodes(child)


def _binding_names(node):
    """Names bound or deleted in one scope, including imports and parameters."""
    for item in _scope_nodes(node):
        if isinstance(item, ast.Name) and isinstance(item.ctx, (ast.Store, ast.Del)):
            yield item.id
        elif isinstance(item, ast.arg):
            yield item.arg
        elif isinstance(item, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            yield item.name
        elif isinstance(item, (ast.Import, ast.ImportFrom)):
            for alias in item.names:
                yield alias.asname or alias.name.split(".")[0]
        elif isinstance(item, ast.ExceptHandler) and item.name:
            yield item.name


def _fixed_contexts(tree):
    """Fixed module values and unshadowed constructors visible at each node.

    A binding must occur once at module level; function locals, imports,
    rebinding and augmented assignment cannot masquerade as a fixed sentinel.
    """
    counts = Counter(_binding_names(tree))
    bindings = {name: "constructor" for name in _CONSTRUCTORS if not counts[name]}
    candidates = {}
    for statement in _scope_nodes(tree):
        if isinstance(statement, (ast.Assign, ast.AnnAssign)):
            targets = (
                statement.targets
                if isinstance(statement, ast.Assign)
                else [statement.target]
            )
            for target in targets:
                for name in _binding_names(target):
                    if counts[name] == 1:
                        candidates[name] = statement.value
    while True:
        resolved = {
            name: "fixed"
            for name, value in candidates.items()
            if name not in bindings and _fixed(value, bindings)
        }
        if not resolved:
            break
        bindings.update(resolved)
    contexts = {}

    def visit(node, visible):
        contexts[node] = visible
        if isinstance(
            node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)
        ):
            local_names = {
                name
                for child in ast.iter_child_nodes(node)
                for name in _binding_names(child)
            }
            visible = {
                name: kind for name, kind in visible.items() if name not in local_names
            }
        for child in ast.iter_child_nodes(node):
            visit(child, visible)

    visit(tree, bindings)
    return contexts


def _suppress_calls(tree):
    """Calls of contextlib.suppress through imports, star imports or local
    assignment aliases, with bindings kept within their lexical scope."""
    calls = set()

    def visit(node, bindings):
        if isinstance(
            node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef, ast.Lambda)
        ):
            local = bindings.copy()
            for child in ast.iter_child_nodes(node):
                for name in _binding_names(child):
                    local.pop(name, None)
            for child in ast.iter_child_nodes(node):
                visit(child, local)
            if not isinstance(node, ast.Lambda):
                bindings.pop(node.name, None)
            return
        if isinstance(node, ast.ImportFrom):
            for alias in node.names:
                if node.module == "contextlib" and alias.name in {"suppress", "*"}:
                    bindings[alias.asname or "suppress"] = "suppress"
                elif alias.name == "*":
                    # An unknown star import can replace any visible alias.
                    bindings.clear()
                else:
                    bindings[alias.asname or alias.name] = None
        elif isinstance(node, ast.Import):
            for alias in node.names:
                bindings[alias.asname or alias.name] = (
                    "contextlib" if alias.name == "contextlib" else None
                )
        elif isinstance(node, (ast.Assign, ast.AnnAssign)):
            value = _suppress_binding(node.value, bindings)
            if node.value is not None:
                visit(node.value, bindings)
            targets = node.targets if isinstance(node, ast.Assign) else [node.target]
            for target in targets:
                visit(target, bindings)
                if isinstance(target, ast.Name):
                    bindings[target.id] = value
            if isinstance(node, ast.AnnAssign):
                visit(node.annotation, bindings)
            return
        elif (
            isinstance(node, ast.Call)
            and _suppress_binding(node.func, bindings) == "suppress"
        ):
            calls.add(node)
        for child in ast.iter_child_nodes(node):
            visit(child, bindings)

    visit(tree, {})
    return calls


def _literal_keywords(node):
    """Known string keys and their expressions in a literal keyword dict."""
    values = {}
    if not isinstance(node, ast.Dict):
        return values
    for key, value in zip(node.keys, node.values, strict=True):
        if key is None:
            values.update(_literal_keywords(value))
        elif isinstance(key, ast.Constant) and isinstance(key.value, str):
            values[key.value] = value
    return values


def _call_keywords(call):
    """Keyword expressions, including keys supplied through literal `**` dicts."""
    values = {}
    for keyword in call.keywords:
        if keyword.arg is None:
            values.update(_literal_keywords(keyword.value))
        else:
            values[keyword.arg] = keyword.value
    return values


def _truthy_literal(node):
    """True when a literal expression has a truthy value; unknowns stay unknown."""
    try:
        return bool(ast.literal_eval(node))
    except (ValueError, TypeError):  # noqa: DROP001 -- dynamic expressions do not prove an error is dropped
        return False


def _ignores_errors(call):
    """Describe a keyword asking a call to ignore errors, cleanup included,
    given a truthy literal directly or through a literal `**` dict."""
    for name, value in _call_keywords(call).items():
        if name in {"ignore_errors", "ignore_cleanup_errors"} and _truthy_literal(
            value
        ):
            return "`%s=%s`" % (name, ast.unparse(value))
    return None


def _drops_callback(call, contexts):
    """Describe an error callback whose lambda body only returns a fixed value,
    directly or through literal keyword unpacking; active callbacks stay out."""
    for name, value in _call_keywords(call).items():
        if (
            name in {"onerror", "onexc"}
            and isinstance(value, ast.Lambda)
            and _fixed(value.body, contexts[value.body])
        ):
            return "`%s` callback that only drops the error" % name
    return None


def _finding(relpath, lineno, what, code):
    return (
        "%s:%d: %s swallows the error, so the caller reads a failure as a "
        "success; %s" % (relpath, lineno, what, _FIX % code)
    )


def swallow_findings(root):
    """{files, handlers, findings, narrow, calls, blank}: one finding per
    handler or call that drops an error with no reasoned suppression, sorted
    by rule (a broad handler, a narrow handler, a call), and one per
    suppression of a code the gate owns whose reason is blank."""
    files = st.python_files(root)
    if not files:
        raise st.SourceTreeError("%s: no Python file to judge -- zero items" % root)
    handlers, findings, narrow, calls, blank = 0, [], [], [], []
    for relpath in files:
        tree = st.parse(root, relpath)
        reasons = st.noqa_reasons(root, relpath)
        for lineno, (codes, reason) in sorted(reasons.items()):
            used = [code for code in codes if code in _OWNED]
            if used and st.blank(reason):
                blank.append(
                    "%s:%d: `# noqa: %s` gives no reason; say after the codes why "
                    "the error may be dropped, or handle it"
                    % (relpath, lineno, ", ".join(used))
                )
        suppress_calls = _suppress_calls(tree)
        contexts = _fixed_contexts(tree)
        for node in ast.walk(tree):
            if isinstance(node, ast.ExceptHandler):
                handlers += 1
                lines = _clause_lines(node)
                what = _swallows(node, contexts[node])
                if what and not _reasoned(reasons, lines, _CODES):
                    code = "E722" if node.type is None else "BLE001"
                    findings.append(_finding(relpath, node.lineno, what, code))
                what = _narrow_drop(node, contexts[node])
                if what and not _reasoned(reasons, lines, (_NARROW_CODE,)):
                    narrow.append(_finding(relpath, node.lineno, what, _NARROW_CODE))
            elif isinstance(node, ast.Call):
                if node in suppress_calls:
                    what, code = "`contextlib.suppress(...)`", _SUPPRESS_CODE
                elif ignored := _ignores_errors(node):
                    what, code = ignored, _IGNORE_CODE
                elif callback := _drops_callback(node, contexts):
                    what, code = callback, _IGNORE_CODE
                else:
                    continue
                if not _reasoned(reasons, _call_lines(node), (code,)):
                    calls.append(_finding(relpath, node.lineno, what, code))
    if not handlers:
        raise st.SourceTreeError("%s: no except handler to judge -- zero items" % root)
    return {
        "files": len(files),
        "handlers": handlers,
        "findings": sorted(findings),
        "narrow": sorted(narrow),
        "calls": sorted(calls),
        "blank": sorted(blank),
    }


# --- the tree itself -------------------------------------------------------------

_RESULT = {}


def _tree_result():
    if not _RESULT:
        _RESULT.update(swallow_findings(_ROOT))
    return _RESULT


def test_no_handler_in_the_tree_swallows_an_error():
    findings = _tree_result()["findings"]
    assert not findings, "\n".join(findings)


def test_no_narrow_handler_in_the_tree_only_drops_an_error():
    red = expiring_tier.apply(
        "dropped-error-narrow", _tree_result()["narrow"], str(_ROOT)
    )
    assert not red, "\n".join(red)


def test_no_call_in_the_tree_drops_an_error():
    red = expiring_tier.apply("dropped-error-call", _tree_result()["calls"], str(_ROOT))
    assert not red, "\n".join(red)


def test_every_blind_except_suppression_gives_a_reason():
    blank = _tree_result()["blank"]
    assert not blank, "\n".join(blank)


def test_ruff_keeps_the_suppressions_of_the_codes_the_gate_owns():
    """ruff's RUF100 would delete a `# noqa: DROP001` as an unknown code unless
    the code is declared `external`. pyproject.toml.jinja's ruff tables are held
    equal to these by tests/integration/test_copier_generation.py."""
    text = (_ROOT / "pyproject.toml").read_text(encoding="utf-8")
    lint = tomllib.loads(text)["tool"]["ruff"]["lint"]
    assert "external" in lint, "pyproject.toml [tool.ruff.lint] has no `external`"
    owned = (_NARROW_CODE, _SUPPRESS_CODE, _IGNORE_CODE)
    assert set(owned) <= set(lint["external"]), lint["external"]
