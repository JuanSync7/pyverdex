#!/usr/bin/env python3
"""
title: sync_vendor — copy the vendored tools and knowledge documents in from a juansync-synapse checkout
summary: Replaces src/pyverdex/tools/vendored/ and src/pyverdex/knowledge/ with copies from the checkout given as the one argument (the checkout itself, or the folder that holds a juansync-synapse folder). Both trees are git-ignored and never committed. It checks that the checkout holds every tool and skill before it writes anything, so a refusal leaves the trees as they were; no checkout named, or a folder that is not one, is exit 2, and a checkout missing a tool or a skill is exit 1 naming it.
effect: writes
rerun: fixed-point
rerun_proof: test:tests/unit/scripts/test_sync_vendor.py
"""

import os
import shutil
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)

sys.path.insert(0, _HERE)
from exit_codes import ExitCode, finish, report  # noqa: E402

del sys.path[0]

__all__ = ["SKILLS", "TOOLS", "main"]

TOOLS = (
    "assertion_quality",
    "boundary_classifier",
    "branch_mapper",
    "coverage_analyzer",
    "flakiness_checker",
    "hypothesis_strategy_generator",
    "lint_reporter",
    "log_contract_validator",
    "mutation_runner",
    "secret_scanner",
)
SKILLS = (
    "test-lint",
    "test-fix",
    "test-audit",
    "test-generate",
    "test-evaluate",
    "test-integrate",
    "test-runner",
)
_TOOLS_IN = os.path.join("src", "tools", "testing")
_SKILLS_IN = os.path.join("src", "skills", "code")
_PROTOCOLS_IN = os.path.join("src", "protocols", "delivery")
_NESTED = "juansync-synapse"
_USAGE = "usage: sync_vendor.py <juansync-synapse checkout>"


def _checkout(given):
    """*given*, or the juansync-synapse folder inside it, whichever holds the
    tools; None when neither does."""
    for candidate in (given, os.path.join(given, _NESTED)):
        if os.path.isdir(os.path.join(candidate, _TOOLS_IN)):
            return candidate
    return None


def _replace_tree(src, dst):
    if os.path.isdir(dst):
        shutil.rmtree(dst)
    shutil.copytree(src, dst, ignore=shutil.ignore_patterns("__pycache__"))


def main(argv=None, root=None):
    """Copy the trees from the checkout *argv* names into the project at *root*."""
    root = _ROOT if root is None else root
    argv = sys.argv[1:] if argv is None else list(argv)
    if len(argv) != 1 or argv[0] in ("-h", "--help") or not argv[0]:
        return report(
            ExitCode.USAGE,
            "sync_vendor: one argument is needed",
            "got %d" % len(argv),
            _USAGE,
        )
    src = _checkout(argv[0])
    if src is None:
        return report(
            ExitCode.USAGE,
            "sync_vendor: not a juansync-synapse checkout",
            "no src/tools/testing under %s" % argv[0],
            _USAGE,
        )
    missing = [
        os.path.join(_TOOLS_IN, t)
        for t in TOOLS
        if not os.path.isdir(os.path.join(src, _TOOLS_IN, t))
    ] + [
        os.path.join(_SKILLS_IN, s)
        for s in SKILLS
        if not os.path.isdir(os.path.join(src, _SKILLS_IN, s))
    ]
    if missing:
        return report(
            ExitCode.FAILED,
            "sync_vendor: the checkout lacks what the engine vendors",
            ", ".join(missing),
            "update the checkout at %s, then run this again" % src,
        )

    dst = os.path.join(root, "src", "pyverdex")
    vendored = os.path.join(dst, "tools", "vendored")
    knowledge = os.path.join(dst, "knowledge")
    for folder in (
        vendored,
        *(os.path.join(knowledge, k) for k in ("skills", "protocols", "tools")),
    ):
        os.makedirs(folder, exist_ok=True)
    with open(os.path.join(vendored, "__init__.py"), "w", encoding="utf-8"):
        pass
    for tool in TOOLS:
        _replace_tree(os.path.join(src, _TOOLS_IN, tool), os.path.join(vendored, tool))
        about = os.path.join(src, _TOOLS_IN, tool, "TOOL.md")
        if os.path.isfile(about):
            shutil.copy(about, os.path.join(knowledge, "tools", tool + ".md"))
    for skill in SKILLS:
        _replace_tree(
            os.path.join(src, _SKILLS_IN, skill),
            os.path.join(knowledge, "skills", skill),
        )
    protocols = os.path.join(src, _PROTOCOLS_IN)
    if os.path.isdir(protocols):
        for name in sorted(os.listdir(protocols)):
            if name.endswith(".md"):
                shutil.copy(
                    os.path.join(protocols, name),
                    os.path.join(knowledge, "protocols", name),
                )
    sys.stdout.write(
        "synced %d tools and %d skills from %s\n" % (len(TOOLS), len(SKILLS), src)
    )
    return ExitCode.OK


if __name__ == "__main__":
    finish(main())
