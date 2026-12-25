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
"""

from __future__ import annotations

import os
from collections.abc import Iterable

_declared: tuple[str, ...] = ()


def declare_passthrough(names: Iterable[str]) -> None:
    """Replace the declared pass-through names with *names*."""
    global _declared
    _declared = tuple(dict.fromkeys(names))


def passthrough_names() -> list[str]:
    """The declared names, in the order written."""
    return list(_declared)


def passthrough() -> dict[str, str]:
    """Each declared name the parent holds, with its value. A name the parent
    lacks stays absent, never empty."""
    return {name: os.environ[name] for name in _declared if name in os.environ}
