"""
title: Gate state — what scripts/check_structure.py's run_checks leaves behind, saved and put back around each test
summary: Saves the global state that check_structure.run_checks changes and puts it back after a test. Without this, a test that judges a temporary tree would hand that tree's root and config to every later test.

The names are read from run_checks' own `global` statements, so a global added later is
covered with no list to keep in step. A module whose names cannot be read is refused.
Containers are copied one level deep, so an in-place append is undone too.
"""

import ast
import copy
import inspect
import textwrap
from types import ModuleType
from typing import Dict, FrozenSet

# Keyed by module identity: the source is read once per imported module, not
# once per test, because the fixture runs around every test in the suite.
_NAMES: Dict[int, FrozenSet[str]] = {}


class GateStateError(Exception):
    """run_checks could not be read for the globals it rebinds."""


def rebound_names(module: ModuleType) -> FrozenSet[str]:
    """The globals *module*.run_checks declares with `global`; raises
    GateStateError when it has no run_checks or declares none."""
    key = id(module)
    if key in _NAMES:
        return _NAMES[key]
    func = getattr(module, "run_checks", None)
    if func is None:
        raise GateStateError("%s has no run_checks to read" % module.__name__)
    try:
        source = inspect.getsource(func)
    except (OSError, TypeError) as exc:
        raise GateStateError(
            "cannot read %s.run_checks for the globals it rebinds: %s"
            % (module.__name__, exc)
        ) from exc
    tree = ast.parse(textwrap.dedent(source))
    names = frozenset(
        name
        for node in ast.walk(tree)
        if isinstance(node, ast.Global)
        for name in node.names
    )
    if not names:
        # An empty set would restore nothing and pass every test: refuse it.
        raise GateStateError(
            "%s.run_checks declares no global; the state guard would restore"
            " nothing" % module.__name__
        )
    _NAMES[key] = names
    return names


def snapshot(module: ModuleType) -> Dict[str, object]:
    """Each rebound global of *module* by name, containers copied."""
    return {name: copy.copy(getattr(module, name)) for name in rebound_names(module)}


def restore(module: ModuleType, saved: Dict[str, object]) -> None:
    """Put back every global *saved* holds."""
    for name, value in saved.items():
        setattr(module, name, value)
