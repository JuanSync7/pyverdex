#!/usr/bin/env python3
"""
title: Refactor toward a named practice (LLM-doer entrypoint)
kind: script
layer: n/a
summary: Refactors existing code toward one named practice from config/practices.json with the practice_refactor agent. The default dry run shows the candidates; `--execute` asks a model for edits and keeps each one only if `make verify` stays green.

`--root` or `--corpus` names the checkout, never both. `--execute` needs an approved
bound: `--max-nodes` over `agents.max_model_calls`, or negative, is refused before
the agent runs. Every call is counted, and the call past the bound is never made.

Exit 2: that refusal, a saved run made for another request or needing more calls, a
refused corpus walk, or a wrong checkout. Exit 1: a tool ended at its limit, an
unreadable tool report, an incomplete reply, or a call past the bound. Exit 14: a
setting the config cannot give.

The report counts the chunks the model declined apart from the skipped ones.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import TYPE_CHECKING

# A *doer* invoked by some trigger (the practice-refactor skill, a CI step, a
# hook). The trigger is a thin adapter that only says "run this"; the reasoning
# lives in agents/, the model in models/ — no provider name here.
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)  # make top-level `agents`/`models`/`runtimes` importable
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import config_loader  # noqa: E402
import corpus_level  # noqa: E402
import exit_codes  # noqa: E402
import model_budget  # noqa: E402
import tool_reports  # noqa: E402
from agents.practice_refactor import (  # noqa: E402  (after sys.path setup)
    WalkRefused,
    refactor,
)
from child_env_entry import child_env_errors  # noqa: E402
from models import (  # noqa: E402
    CallCapReached,
    IncompleteReply,
    ModelStartError,
    ModelUnavailable,
    RunNotApproved,
)
from runtimes import ResumeRefused  # noqa: E402
from scripts.resource_limits import (  # noqa: E402
    ChildOutputTooLarge,
    ChildTimedOut,
)

if TYPE_CHECKING or __package__:
    from .module_identity import register_module
else:
    from module_identity import register_module


def _as_dict(report):
    return {
        "practice": report.practice,
        "baseline_green": report.baseline_green,
        "candidates": list(report.candidates),
        "refactored": list(report.refactored),
        "skipped": list(report.skipped),
        "declined": [{"id": cid, "path": path} for cid, path in report.declined],
        "dry_run": report.dry_run,
    }


@child_env_errors
def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Review one coding practice across the corpus; preview by default."
    )
    ap.add_argument("practice", help="the config/practices.json practice id to apply")
    ap.add_argument(
        "--execute",
        action="store_true",
        help="actually propose + apply gated edits (default: dry-run preview)",
    )
    ap.add_argument(
        "--model", default=None, help="model name from the models/ registry"
    )
    ap.add_argument(
        "--gate",
        default="verify",
        help="make target every edit is gated on (default: verify)",
    )
    ap.add_argument(
        "--max-nodes",
        type=int,
        default=8,
        help="KG neighbourhood budget (chunks to walk)",
    )
    ap.add_argument(
        "--corpus",
        default=None,
        help="the corpus, read only at its checkout's %s, which is the "
        "checkout refactored; not with --root" % corpus_level.CORPUS_PATH,
    )
    ap.add_argument(
        "--root",
        default=None,
        help="the checkout to refactor, whose %s is walked (default: this "
        "repo); not with --corpus" % corpus_level.CORPUS_PATH,
    )
    ap.add_argument(
        "--runtime", default=None, help="runtime engine name (default: inprocess)"
    )
    ap.add_argument("--json", action="store_true", help="emit the report as JSON")
    args = ap.parse_args(argv)
    try:
        root, _ = corpus_level.checkout(
            args.root, args.corpus, ROOT, name=config_loader.checkout_name
        )
    except corpus_level.NotACheckout as exc:
        what, on, next_step = exc.parts
        return exit_codes.report(
            exit_codes.ExitCode.USAGE, "refactor_practice: " + what, on, next_step
        )
    if not os.path.isdir(root):
        return exit_codes.report(
            exit_codes.ExitCode.USAGE,
            "refactor_practice: the root is not an existing directory",
            config_loader.checkout_name(root),
            "pass --root a checkout directory that exists, then rerun",
        )
    if args.execute:
        # Held to the cap before the agent runs, so a refused run calls no
        # model and writes nothing; a dry run calls none, so it is never held.
        try:
            model_budget.approve(args.max_nodes, model_budget.cap(root), "--max-nodes")
        except config_loader.ConfigError as exc:
            return exit_codes.report(
                exit_codes.ExitCode.USAGE
                if config_loader.is_conflict(exc)
                else exit_codes.ExitCode.CONFIG,
                "refactor_practice: the model-call cap cannot be read",
                "config/project.json agents.max_model_calls"
                if isinstance(exc, config_loader.ConfigAbsent)
                else "; ".join(exc.lines),
                "set it to a whole number of 0 or more, as the line above says",
            )
        except model_budget.SpendRefused as exc:
            return exit_codes.report(
                exit_codes.ExitCode.USAGE,
                "refactor_practice: " + exc.what,
                exc.on,
                exc.next_step,
            )
        chosen = model_budget.announce("refactor_practice", args.model)
        if chosen is not None:
            sys.stderr.write(chosen + "\n")

    try:
        report = refactor(
            args.practice,
            execute=args.execute,
            model=args.model,
            gate=args.gate,
            max_nodes=args.max_nodes,
            root=root,
            runtime=args.runtime,
            max_model_calls=args.max_nodes if args.execute else None,
        )
    except (RunNotApproved, ResumeRefused, WalkRefused) as exc:
        what, on, next_step = exc.parts
        return exit_codes.report(
            exit_codes.ExitCode.USAGE, "refactor_practice: " + what, on, next_step
        )
    except tool_reports.ToolReportUnreadable as exc:
        what, on, next_step = exc.parts
        return exit_codes.report(
            exit_codes.ExitCode.FAILED, "refactor_practice: " + what, on, next_step
        )
    except CallCapReached as exc:
        what, on, next_step = model_budget.stopped(exc, "--max-nodes")
        return exit_codes.report(
            exit_codes.ExitCode.FAILED, "refactor_practice: " + what, on, next_step
        )
    except (ChildTimedOut, ChildOutputTooLarge) as exc:
        # A tool the agent runs (a gate, a corpus query, the gated apply) was
        # ended at its configured limit; the message names the key.
        return exit_codes.report(
            exit_codes.ExitCode.FAILED,
            "refactor_practice: a tool the agent runs was ended at its limit",
            str(exc),
            "find why the tool hung or flooded its output, or raise the key the "
            "message names",
        )
    except config_loader.ConfigError as exc:
        # A limit the model, the runtime or a tool child reads once the
        # agent starts (models.timeout_seconds, models.max_reply_bytes,
        # runtimes.max_steps, agents.tool_timeout_seconds,
        # agents.tool_max_output_bytes): refused before that call starts.
        return exit_codes.report(
            exit_codes.ExitCode.USAGE
            if config_loader.is_conflict(exc)
            else exit_codes.ExitCode.CONFIG,
            "refactor_practice: a setting the model or the runtime reads is refused",
            "; ".join(exc.lines),
            "set each key the line names inside its bound",
        )
    except (IncompleteReply, ModelStartError) as exc:
        return exit_codes.report(
            exit_codes.ExitCode.FAILED,
            "refactor_practice: model call failed",
            str(exc),
            "correct the model request or backend, then rerun",
        )
    except ModelUnavailable as exc:
        # Absent, not broken: say so, write nothing, exit 0. A present model
        # that fails still raises -- that is a defect, not a missing tool.
        sys.stdout.write("refactor_practice: model unavailable (%s); skipping\n" % exc)
        return exit_codes.ExitCode.OK

    if args.json:
        json.dump(_as_dict(report), sys.stdout, indent=2, sort_keys=True)
        sys.stdout.write("\n")
    else:
        mode = "dry-run" if report.dry_run else "executed"
        sys.stdout.write(
            "refactor_practice: [%s] %s | baseline %s | %d candidate(s), "
            "%d refactored, %d skipped, %d declined by the model\n"
            % (
                report.practice,
                mode,
                "green" if report.baseline_green else "red",
                len(report.candidates),
                len(report.refactored),
                len(report.skipped) - len(report.declined),
                len(report.declined),
            )
        )
        for cid, path in report.declined:
            sys.stdout.write("  model declined %s (%s)\n" % (cid, path))
        if not report.candidates:
            sys.stdout.write(
                "  (no corpus nodes matched — is the practice id right and the "
                "corpus built? try `make site-data`)\n"
            )
    return exit_codes.ExitCode.OK


register_module(__name__, __file__)

if __name__ == "__main__":
    exit_codes.finish(main())
