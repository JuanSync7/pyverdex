"""
title: Scoped checkout imports
summary: project_imports prepends missing checkout roots for an explicit dependency block and restores the original sys.path on success or failure; load_module executes a file under a unique name, restoring that module-cache entry on failure. Stdlib-only and Python 3.6-safe. Writes nothing.
"""

import importlib.util
import os
import sys
from contextlib import contextmanager
from types import ModuleType
from typing import Iterator

__all__ = ["project_imports", "load_module"]


@contextmanager
def project_imports(root: str) -> Iterator[None]:
    """Supply checkout dependencies and restore the caller's search path."""
    before = sys.path[:]
    try:
        paths = (root, os.path.join(root, "scripts"), os.path.join(root, "src"))
        sys.path[:0] = [path for path in paths if path not in sys.path]
        yield
    finally:
        sys.path[:] = before


def load_module(path: str, name: str) -> ModuleType:
    """Execute a file with its own module identity, independent of bare imports."""
    spec = importlib.util.spec_from_file_location(name, path)
    if spec is None or spec.loader is None:
        raise ImportError("cannot load module at %s" % path)
    module = importlib.util.module_from_spec(spec)
    previous = sys.modules.get(name)
    sys.modules[name] = module
    try:
        spec.loader.exec_module(module)
    except BaseException:
        if previous is None:
            sys.modules.pop(name, None)
        else:
            sys.modules[name] = previous
        raise
    return module
