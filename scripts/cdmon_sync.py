#!/usr/bin/env python3
"""
title: cdmon adapter
kind: script
layer: n/a
summary: Thin wrapper that invokes cdmon with the allowlisted environment. An absent config opts out with exit 0 and one stderr line explaining how to enable the unrun drift check. An unreadable or dangling config refuses with USAGE; an opted-in project without cdmon refuses with BACKEND_ABSENT. A failing tool reports failure and keeps its status. No tool logic lives here.
"""

# NB: no `from __future__ import annotations` here on purpose, and annotations
# stay 3.x-safe — .pre-commit-config.yaml runs this as a bare `python3`, which
# on a `language: system` hook is whatever the committing shell has (this host's
# is 3.6.8). The file must PARSE there so opt-outs and refusals can be reported.
# Same rule and same reason as generate_aad_schema.py / export_openapi.py; see
# docs/guides/deterministic-checks.md ("Adding a new deterministic check").
import argparse
import os
import shutil
import subprocess
import sys
from typing import Optional, Sequence

import child_env
import config_loader
from child_env_entry import child_env_errors
from exit_codes import ExitCode, finish, passthrough, report

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
DEFAULT_CONFIG = os.path.join("config", "cdmon", "cdmon.yaml")


@child_env_errors
def main(argv: Optional[Sequence[str]] = None) -> int:
    ap = argparse.ArgumentParser(description="Run cdmon over the repo (thin adapter).")
    ap.add_argument(
        "mode",
        nargs="?",
        default="lint",
        choices=["lint", "heal", "build"],
        help="cdmon subcommand to run",
    )
    ap.add_argument(
        "--check", action="store_true", help="alias for `lint` (used by pre-commit)"
    )
    ap.add_argument("--config", default=DEFAULT_CONFIG)
    args = ap.parse_args(argv)

    config = os.path.join(ROOT, args.config)
    try:
        try:
            # lstat distinguishes absence from a dangling opt-in link.
            os.lstat(config)
        except FileNotFoundError:
            print(
                "cdmon drift check did not run: config %s is absent; "
                "create it to enable the check"
                % config_loader.shown(args.config, bare=True),
                file=sys.stderr,
            )
            return ExitCode.OK
        with open(config, "rb") as stream:
            stream.read(1)
    except OSError:
        return report(
            ExitCode.USAGE,
            "cdmon config cannot be read",
            config_loader.shown(args.config, bare=True),
            "repair the config file and its permissions, then rerun",
        )
    if shutil.which("cdmon") is None:
        return report(
            ExitCode.BACKEND_ABSENT,
            "cdmon not installed for the opted-in drift check",
            "cdmon on PATH",
            "install cdmon, then rerun",
        )

    try:
        env = child_env.build_child_env()
    except child_env.ChildEnvError as exc:
        if isinstance(config_loader.refusal_cause(exc), config_loader.ConfigAbsent):
            raise
        return report(
            ExitCode.USAGE
            if config_loader.is_conflict(exc.__cause__ or exc)
            else ExitCode.CONFIG,
            "cdmon: the child environment cannot be built",
            str(exc),
            "repair config/project.json, resolving any hunk, then rerun",
        )
    mode = "lint" if args.check else args.mode
    # cdmon's own status is the answer: this wrapper adds no judgement to it.
    result = subprocess.run(
        ["cdmon", mode, "--config", args.config],
        cwd=ROOT,
        env=env,
    )
    if result.returncode:
        print(
            "cdmon drift check failed (exit %d): %s; "
            "repair the reported failure, then rerun"
            % (result.returncode, config_loader.shown(args.config, bare=True)),
            file=sys.stderr,
        )
    return passthrough(result.returncode)


if __name__ == "__main__":
    finish(main())
