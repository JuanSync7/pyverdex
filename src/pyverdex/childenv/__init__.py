"""
title: Packaged child environment
layer: n/a
summary: The allowlisted child environment, written here by keel (scripts/child_env_copy.py). Import build_child_env from this package and pass it as env= to every process the product starts; do not edit the files under it.
"""

from .scripts.child_env import ChildEnvError, build_child_env

__all__ = ["ChildEnvError", "build_child_env"]
