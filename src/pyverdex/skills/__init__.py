"""
title: Skills package
summary: Holds the stage subgraphs of the engine, and exports the measurement helpers that the tests and other packages use by name.
"""

from . import _boot as boot
from . import _contexts as contexts
from . import _detect as detect
from . import _failpaths as failpaths
from . import _lines as lines
from . import _realness as realness
from . import _skips as skips
from ._detect import detect_boundary, detect_framework
from ._edges import build_function_edges, compute_edge_coverage, edge_coverage
from ._testrun import green_run

__all__ = [
    "build_function_edges",
    "compute_edge_coverage",
    "boot",
    "contexts",
    "detect",
    "failpaths",
    "lines",
    "detect_boundary",
    "detect_framework",
    "edge_coverage",
    "green_run",
    "realness",
    "skips",
]
