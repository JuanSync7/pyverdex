"""
title: Child environment pass-through
summary: Holds the variable names the user declared in child_env_passthrough and returns their current values, which each process start adds to the allowlisted environment.
layer: n/a

Every process the engine starts gets the environment
``pyverdex.childenv.build_child_env`` builds: the allowlist and nothing
else. A project whose tests need one more variable (a database address, say)
names it in ``child_env_passthrough``; the engine declares that list here
when it builds a graph, each start passes ``extra=passthrough()``, and the
report names the list. The list is empty by default.

The list is the operator's: it comes from an explicit config file or the
``PYVERDEX_CHILD_ENV_PASSTHROUGH`` variable, never from the project being
audited (discovery.py drops the key from a project's own settings), since the
code under test must not choose which of the operator's variables it receives.
It is held per context, so two runs in one server process, each on its own
thread, do not see each other's list.
"""

from __future__ import annotations

import os
from collections.abc import Iterable
from contextvars import ContextVar

_declared: ContextVar[tuple[str, ...]] = ContextVar(
    "pyverdex_child_env_passthrough", default=()
)


def declare_passthrough(names: Iterable[str]) -> None:
    """Replace this context's declared pass-through names with *names*."""
    _declared.set(tuple(dict.fromkeys(names)))


def passthrough() -> dict[str, str]:
    """Each declared name the parent holds, with its value. A name the parent
    lacks stays absent, never empty."""
    return {name: os.environ[name] for name in _declared.get() if name in os.environ}
