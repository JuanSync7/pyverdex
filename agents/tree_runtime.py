"""
title: The runtime an agent runs on a given checkout
layer: backend
public_api: yes
summary: runtime_for builds the named runtimes engine from the config of the checkout an agent works on, so `runtimes.max_steps` caps the run where it was set and not in the checkout the agent's code sits in. A checkout with no config/project.json takes this one's settings; a manifest that is there and refused raises config_loader.ConfigError. Every agent that runs a Plan over a root starts it here.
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
