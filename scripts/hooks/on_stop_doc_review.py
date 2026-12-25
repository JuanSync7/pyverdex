#!/usr/bin/env python3
"""
title: on-stop doc review hook
kind: script
layer: n/a
summary: A public models.IncompleteReply or ModelStartError escaping the agent is reported at exit 1 with its reason and no traceback. Thin event-hook doer — runs the doc reviewer's dry-run (deterministic; no model) when a session or turn ends, and prints the one-line report, which counts the findings withheld from the model because the corpus does not place their file at a corpus.served_visibilities level. A dry run never blocks the event: exit 0, an unavailable model included, unless a setting it reads is refused. A style-rule retrieval scripts/query_corpus.py refuses (agents.doc_reviewer RulesRefused), is one `on_stop_doc_review:` line on stderr naming the root and what to do, at exit 0 in a dry run, and with `--execute` is refused (exit 2) through the exit helper, as scripts/doc_review.py refuses it, before any model call; so is no rule at all on an execute run, the line saying to run `make site-data`. An unreadable tool report, including blank, non-JSON, deeply nested or wrong-shaped style rules (agents.doc_reviewer ToolReportUnreadable from scripts/tool_reports.py), is that one line at exit 0 in a dry run and a failure (exit 1) with `--execute`. A setting the model or the runtime reads once the review starts (models.timeout_seconds, models.max_reply_bytes, runtimes.max_steps, agents.tool_timeout_seconds, agents.tool_max_output_bytes) that scripts/config_loader.py refuses is exit 14 naming the key, in either mode, never a traceback, except that a merge-conflict hunk in config/project.json under `--execute` is exit 2 (USAGE) as for every other manifest reader; a triggered dry run ends a hunk at 14 too, because a trigger may read exit 2 as a request to block its event; a tool child the agent runs that is ended at agents.tool_timeout_seconds or agents.tool_max_output_bytes (scripts/resource_limits.py run_tool) is a failure (exit 1) naming the key. `--execute` is first held to config/project.json `agents.max_model_calls` (scripts/model_budget.py): a --max-chunks over the cap, or a negative one that bounds nothing, is refused (exit 2) and a cap the config cannot give is exit 14, both before the review; with no --model it names on stderr the registry default it will use. The run is then held to that bound as it goes: every model call is counted (models.CountedModel), and the call past it is never made, a failure (exit 1) naming the count; a saved run under wiki/.runtime/ that would resume on another model or with more calls left than the bound is refused (exit 2) naming the snapshot to remove. A saved run made for another request (its root, gate and bound, or the execute flag) is refused the same way, naming the field. The report names each model-declined chunk id and file and counts declines apart from accepted edits; JSON commands expose them as a declined list.
"""

from __future__ import annotations

import argparse
import os
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, ROOT)  # make top-level `agents`/`models` importable
sys.path.insert(0, os.path.join(ROOT, "scripts"))

import config_loader  # noqa: E402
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


def _said(what, on, next_step):
    """A dry run never blocks the event: a refusal is said, not raised."""
    sys.stderr.write("on_stop_doc_review: %s: %s; %s\n" % (what, on, next_step))
    return exit_codes.ExitCode.OK


@child_env_errors
def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Review documentation when a session ends; preview by default."
    )
    ap.add_argument(
        "payload",
        nargs="?",
        default="-",
        help="event payload, or '-' to read stdin (ignored: the review is of the tree)",
    )
    ap.add_argument(
        "--execute",
        action="store_true",
        help="also propose + apply gated edits (default: dry-run)",
    )
    ap.add_argument(
        "--model", default=None, help="model name from the models/ registry"
    )
    ap.add_argument(
        "--max-chunks", type=int, default=8, help="chunks to review per run"
    )
    args = ap.parse_args(argv)
    if args.execute:
        # Held to the cap before the agent runs, so a refused run calls no
        # model and writes nothing; a dry run calls none, so it is never held.
        try:
            model_budget.approve(
                args.max_chunks, model_budget.cap(ROOT), "--max-chunks"
            )
        except config_loader.ConfigError as exc:
            return exit_codes.report(
                exit_codes.ExitCode.USAGE
                if config_loader.is_conflict(exc)
                else exit_codes.ExitCode.CONFIG,
                "on_stop_doc_review: the model-call cap cannot be read",
                "config/project.json agents.max_model_calls"
                if isinstance(exc, config_loader.ConfigAbsent)
                else "; ".join(exc.lines),
                "set it to a whole number of 0 or more, as the line above says",
            )
        except model_budget.SpendRefused as exc:
            return exit_codes.report(
                exit_codes.ExitCode.USAGE,
                "on_stop_doc_review: " + exc.what,
                exc.on,
                exc.next_step,
            )
        chosen = model_budget.announce("on_stop_doc_review", args.model)
        if chosen is not None:
            sys.stderr.write(chosen + "\n")
    if args.payload == "-" and not sys.stdin.isatty():
        sys.stdin.read()  # the trigger's payload; the review reads the tree, not the event
    try:
        report = review(
            execute=args.execute,
            model=args.model,
            max_chunks=args.max_chunks,
            max_model_calls=args.max_chunks if args.execute else None,
        )
    except (RunNotApproved, ResumeRefused) as exc:
        what, on, next_step = exc.parts
        return exit_codes.report(
            exit_codes.ExitCode.USAGE, "on_stop_doc_review: " + what, on, next_step
        )
    except CallCapReached as exc:
        what, on, next_step = model_budget.stopped(exc, "--max-chunks")
        return exit_codes.report(
            exit_codes.ExitCode.FAILED, "on_stop_doc_review: " + what, on, next_step
        )
    except (ChildTimedOut, ChildOutputTooLarge) as exc:
        # A tool the agent runs (a gate, a corpus query, the gated apply) was
        # ended at its configured limit; the message names the key.
        return exit_codes.report(
            exit_codes.ExitCode.FAILED,
            "on_stop_doc_review: a tool the agent runs was ended at its limit",
            str(exc),
            "find why the tool hung or flooded its output, or raise the key the "
            "message names",
        )
    except config_loader.ConfigError as exc:
        # A limit the model, the runtime or a tool child reads once the
        # agent starts (models.timeout_seconds, models.max_reply_bytes,
        # runtimes.max_steps, agents.tool_timeout_seconds,
        # agents.tool_max_output_bytes): refused before that call starts.
        # A trigger may read exit 2 as "block the event", so only a run a
        # person asked for (--execute) ends a hunk at USAGE.
        return exit_codes.report(
            exit_codes.ExitCode.USAGE
            if args.execute and config_loader.is_conflict(exc)
            else exit_codes.ExitCode.CONFIG,
            "on_stop_doc_review: a setting the model or the runtime reads is refused",
            "; ".join(exc.lines),
            "set each key the line names inside its bound",
        )
    except RulesRefused as exc:
        what, on, next_step = exc.parts
        if args.execute:
            return exit_codes.report(
                exit_codes.ExitCode.USAGE, "on_stop_doc_review: " + what, on, next_step
            )
        return _said(what, on, next_step)
    except ToolReportUnreadable as exc:
        what, on, next_step = exc.parts
        if args.execute:
            return exit_codes.report(
                exit_codes.ExitCode.FAILED,
                "on_stop_doc_review: " + what,
                on,
                next_step,
            )
        return _said(what, on, next_step)
    except (IncompleteReply, ModelStartError) as exc:
        return exit_codes.report(
            exit_codes.ExitCode.FAILED,
            "on_stop_doc_review: model call failed",
            str(exc),
            "correct the model request or backend, then rerun",
        )
    except ModelUnavailable as exc:
        print("on_stop_doc_review: model unavailable (%s); skipping" % exc)
        return exit_codes.ExitCode.OK
    print(
        "on_stop_doc_review: %d stale stamp(s), %d unresolved mention(s), %d roster row(s); "
        "%d chunk(s) queued, %d withheld from the model, %d declined by the model%s"
        % (
            report.stale,
            report.unresolved,
            report.rosters,
            len(report.candidates),
            len(report.withheld),
            len(report.declined),
            "" if report.dry_run else "; %d applied" % len(report.applied),
        )
    )
    for cid, path in report.declined:
        print("  model declined %s (%s)" % (cid, path))
    if report.dry_run and (report.stale or report.unresolved):
        print(
            "  next: `make doc-review` for the list, `make advise` for every advisory"
        )
    return exit_codes.ExitCode.OK


if __name__ == "__main__":
    exit_codes.finish(main())
