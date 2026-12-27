"""
title: The runtime an agent runs on a given checkout
layer: backend
public_api: yes
summary: Builds the engine an agent runs on from the settings of the checkout it works on, so `runtimes.max_steps` counts where it was set and not where the agent's code sits. Every agent that runs a plan over a root starts here.

A checkout with no config/project.json takes this one's settings. One that is there
and refused raises config_loader.ConfigError.
"""

from __future__ import annotations

import os

from runtimes import Runtime, get_runtime
from scripts import config_loader

__all__ = ["runtime_for"]


def runtime_for(name: str | None, root: str) -> Runtime:
    """The engine *name* (None is the default) under *root*'s settings, or this
    checkout's when *root* has no manifest: a tree without one still gets the
    tools' own report of what it lacks."""
    manifest = os.path.join(root, config_loader.CONFIG_FILE)
    return get_runtime(name, root=root if os.path.lexists(manifest) else None)
