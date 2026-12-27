#!/usr/bin/env python3
"""
title: doc_review — thin CLI over the doc reviewer agent
kind: script
layer: n/a
summary: Reviews the documentation with the doc reviewer agent. The default dry run writes nothing and calls no model; `--execute` asks a model for edits and keeps each one only if the gate stays green. `make doc-review` runs the dry run.

`--execute` needs an approved bound: `--max-chunks` over `agents.max_model_calls`,
or negative, is refused before the agent runs. Every call is counted, and the call
past the bound is never made.

Exit 2: that refusal, a saved run made for another request or needing more calls, a
refused or empty style-rule retrieval, or an empty `--root`. Exit 1: a tool ended at
its limit, an unreadable tool report, an incomplete reply, or a call past the bound.
Exit 14: a setting the config cannot give. An unavailable model is a stated skip at
exit 0.

The report lists each finding never sent to the model as `withheld <id>: <why>`, and
counts the chunks the model declined apart from the skipped ones.
"""

from __future__ import annotations

import argparse
import json
import os
import sys
from typing import TYPE_CHECKING

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, ROOT)  # make top-level `agents`/`models` importable
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import config_loader  # noqa: E402
import corpus_level  # noqa: E402
import exit_codes  # noqa: E402
import model_budget  # noqa: E402
from agents.doc_reviewer import (  # noqa: E402
    RulesRefused,
    ToolReportUnreadable,
    review,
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
        "baseline_green": report.baseline_green,
        "stale": report.stale,
        "unresolved": report.unresolved,
        "rosters": report.rosters,
        "change_openers": None
        if report.change_openers is None
        else [
            {"path": path, "line": line, "phrase": phrase}
            for path, line, phrase in report.change_openers
        ],
        "candidates": list(report.candidates),
        "applied": list(report.applied),
        "skipped": list(report.skipped),
        "declined": [{"id": cid, "path": path} for cid, path in report.declined],
        "withheld": [{"id": cid, "why": why} for cid, why in report.withheld],
        "preview": report.preview,
        "dry_run": report.dry_run,
    }


@child_env_errors
def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Review documentation findings; preview by default, apply with --execute."
    )
    ap.add_argument(
        "--execute",
        action="store_true",
        help="propose + apply gated edits (default: dry-run)",
    )
    ap.add_argument(
        "--model", default=None, help="model name from the models/ registry"
    )
    ap.add_argument(
        "--gate",
        default="check-docs",
        help="make target every edit is gated on (default: check-docs)",
    )
    ap.add_argument(
        "--max-chunks", type=int, default=8, help="chunks to review per run"
    )
    ap.add_argument(
        "--root", default=None, help="repo root to review (default: this repo)"
    )
    ap.add_argument("--json", action="store_true", help="emit the report as JSON")
    args = ap.parse_args(argv)
    try:
        root, _ = corpus_level.checkout(
            args.root, None, ROOT, name=config_loader.checkout_name
        )
    except corpus_level.NotACheckout as exc:
        what, on, next_step = exc.parts
        return exit_codes.report(
            exit_codes.ExitCode.USAGE, "doc_review: " + what, on, next_step
        )
    if not os.path.isdir(root):
        return exit_codes.report(
            exit_codes.ExitCode.USAGE,
            "doc_review: the root is not an existing directory",
            config_loader.checkout_name(root),
            "pass --root a checkout directory that exists, then rerun",
        )
    if args.execute:
        # Held to the cap before the agent runs, so a refused run calls no
        # model and writes nothing; a dry run calls none, so it is never held.
        try:
            model_budget.approve(
                args.max_chunks, model_budget.cap(root), "--max-chunks"
            )
        except config_loader.ConfigError as exc:
            return exit_codes.report(
                exit_codes.ExitCode.USAGE
                if config_loader.is_conflict(exc)
                else exit_codes.ExitCode.CONFIG,
                "doc_review: the model-call cap cannot be read",
                "config/project.json agents.max_model_calls"
                if isinstance(exc, config_loader.ConfigAbsent)
                else "; ".join(exc.lines),
                "set it to a whole number of 0 or more, as the line above says",
            )
        except model_budget.SpendRefused as exc:
            return exit_codes.report(
                exit_codes.ExitCode.USAGE,
                "doc_review: " + exc.what,
                exc.on,
                exc.next_step,
            )
        chosen = model_budget.announce("doc_review", args.model)
        if chosen is not None:
            sys.stderr.write(chosen + "\n")
    try:
        report = review(
            execute=args.execute,
            model=args.model,
            gate=args.gate,
            max_chunks=args.max_chunks,
            root=root,
            max_model_calls=args.max_chunks if args.execute else None,
        )
    except (RunNotApproved, ResumeRefused, RulesRefused) as exc:
        what, on, next_step = exc.parts
        return exit_codes.report(
            exit_codes.ExitCode.USAGE, "doc_review: " + what, on, next_step
        )
    except ToolReportUnreadable as exc:
        what, on, next_step = exc.parts
        return exit_codes.report(
            exit_codes.ExitCode.FAILED, "doc_review: " + what, on, next_step
        )
    except CallCapReached as exc:
        what, on, next_step = model_budget.stopped(exc, "--max-chunks")
        return exit_codes.report(
            exit_codes.ExitCode.FAILED, "doc_review: " + what, on, next_step
        )
    except (ChildTimedOut, ChildOutputTooLarge) as exc:
        # A tool the agent runs (a gate, a corpus query, the gated apply) was
        # ended at its configured limit; the message names the key.
        return exit_codes.report(
            exit_codes.ExitCode.FAILED,
            "doc_review: a tool the agent runs was ended at its limit",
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
            "doc_review: a setting the model or the runtime reads is refused",
            "; ".join(exc.lines),
            "set each key the line names inside its bound",
        )
    except (IncompleteReply, ModelStartError) as exc:
        return exit_codes.report(
            exit_codes.ExitCode.FAILED,
            "doc_review: model call failed",
            str(exc),
            "correct the model request or backend, then rerun",
        )
    except ModelUnavailable as exc:
        # Absent, not broken: say so, write nothing, exit 0.
        sys.stdout.write("doc_review: model unavailable (%s); skipping\n" % exc)
        return exit_codes.ExitCode.OK
    if args.json:
        json.dump(_as_dict(report), sys.stdout, indent=2, sort_keys=True)
        sys.stdout.write("\n")
    else:
        mode = "dry-run" if report.dry_run else "executed"
        sys.stdout.write(
            "doc_review: [%s] baseline %s | %d stale, %d unresolved mention(s), %d roster row(s) | "
            "%d chunk(s) queued, %d applied, %d skipped, %d declined by the model\n"
            % (
                mode,
                "green" if report.baseline_green else "red",
                report.stale,
                report.unresolved,
                report.rosters,
                len(report.candidates),
                len(report.applied),
                len(report.skipped) - len(report.declined),
                len(report.declined),
            )
        )
        for cid, path in report.declined:
            sys.stdout.write("  model declined %s (%s)\n" % (cid, path))
        for path, line, phrase in report.change_openers or ():
            sys.stdout.write(
                "OPENER %s:%d: opens a thought with %r; a change report belongs "
                "in the changelog, a present claim stays (advisory)\n"
                % (path, line, phrase)
            )
        for cid, why in report.withheld:
            sys.stdout.write("  withheld %s: %s\n" % (cid, why))
        if report.dry_run and report.candidates:
            sys.stdout.write(
                "  next: `make doc-review-apply` (or `--execute`) to propose and apply gated edits\n"
            )
    return exit_codes.ExitCode.OK


register_module(__name__, __file__)

if __name__ == "__main__":
    exit_codes.finish(main())
