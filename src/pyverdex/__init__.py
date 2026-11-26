"""
title: pyverdex package root
summary: Package entry point; exports a trivial greeting function.
"""

__all__ = ["hello"]


def hello() -> str:
    """Return the greeting string "Hello from pyverdex!"."""
    return "Hello from pyverdex!"
