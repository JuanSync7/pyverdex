"""
title: Document kind homes and lifecycle vocabularies
kind: script
layer: n/a
summary: The registry of document kinds: which folders each may live in, its allowed statuses and the headings it must have. A project adds a kind through config/project.json `document_kinds.extra`, never by editing this file.
effect: read-only

A home includes its subfolders; `.` means files at the root only and `**` every
folder. A nested tuple of headings is a group in either order. The ADR headings
apply after the template-only cutoff. 3.6-safe.
"""

from typing import Any, Dict

__all__ = ["DOCUMENT_KINDS"]

# The readme row names what any project's root README needs, never a section
# about keel itself: a generated project rewrites its README.
_GENERAL = ("draft", "stable", "deprecated", "template")

DOCUMENT_KINDS: Dict[str, Dict[str, Any]] = {
    "readme": {
        "homes": ("**",),
        "statuses": _GENERAL,
        "defence_record": False,
        "headings": (
            "Who it is for",
            "Prerequisites",
            "Quickstart",
            "Top-level layout",
            "Where to read next",
        ),
    },
    "rules": {"homes": ("**",), "statuses": _GENERAL, "defence_record": False},
    "package": {
        "homes": ("src", "runtimes"),
        "statuses": _GENERAL,
        "defence_record": False,
    },
    "module": {
        "homes": ("src", "runtimes"),
        "statuses": _GENERAL,
        "defence_record": False,
    },
    "tests": {"homes": ("tests",), "statuses": _GENERAL, "defence_record": False},
    "test-doc": {
        "homes": ("test-docs",),
        "statuses": _GENERAL,
        "defence_record": False,
    },
    # Every folder: a directory a project declares in structure.extra_toplevel
    # needs a kind for a plain document without a config row for it.
    "doc": {
        "homes": ("**",),
        "statuses": _GENERAL,
        "defence_record": False,
    },
    "spec": {
        "homes": ("docs/specs",),
        "statuses": _GENERAL,
        "defence_record": True,
    },
    "design": {
        "homes": ("docs/design",),
        "statuses": _GENERAL,
        "defence_record": True,
    },
    "adr": {
        "homes": ("docs/adr",),
        "statuses": ("proposed", "accepted", "superseded"),
        # A nested tuple is a group in either order: accepted ADRs hold both.
        "headings": (
            "Context",
            "Decision",
            ("Consequences", "Alternatives considered"),
        ),
        "defence_record": False,
    },
    "config": {
        "homes": ("config", ".claude"),
        "statuses": _GENERAL,
        "defence_record": False,
    },
    "script": {"homes": ("scripts",), "statuses": _GENERAL, "defence_record": False},
    "agent": {"homes": ("agents",), "statuses": _GENERAL, "defence_record": False},
    "mcp": {"homes": ("mcp",), "statuses": _GENERAL, "defence_record": False},
    "api": {"homes": ("api",), "statuses": _GENERAL, "defence_record": False},
    "wiki": {"homes": ("wiki",), "statuses": _GENERAL, "defence_record": False},
    "demo": {"homes": ("demo",), "statuses": _GENERAL, "defence_record": False},
    "model": {"homes": ("models",), "statuses": _GENERAL, "defence_record": False},
    "eval": {"homes": ("evals",), "statuses": _GENERAL, "defence_record": False},
    "container": {
        "homes": ("containers",),
        "statuses": _GENERAL,
        "defence_record": False,
    },
    "ops": {"homes": ("ops",), "statuses": _GENERAL, "defence_record": False},
    "tool": {
        "homes": ("agents/tools",),
        "statuses": _GENERAL,
        "defence_record": False,
    },
}
