#!/usr/bin/env python3
"""
title: Run evals — replay the eval suites, or run them live under the spend cap, and write the report
kind: script
layer: n/a
summary: `make eval` replays the recorded model answers through the current code and scores them; no model is called. `make eval-live` asks the configured model, within the approved number of calls. Both write a JSON report.
effect: writes
rerun: fixed-point
rerun_proof: test:tests/integration/test_evals_gate.py

Exit 0 when every suite passed, 1 on any fail, and 2 when the run was refused: the
dataset or a schema, the call cap, an unknown model, a git that failed, or a report
folder that is linked or that git does not ignore. A setting it cannot use is CONFIG
and an absent live backend is BACKEND_ABSENT.

A red placeholder report is written first, so a crash never leaves an earlier green
one. A live run writes its answers under `<evals.report_dir>/live-candidates/` and
never edits the tracked dataset. When the `evals` block itself is refused, the earlier
report is removed, if git ignores it, so it cannot stand beside a refused run.
"""

from __future__ import annotations

import argparse
import contextlib
import json
import os
import shutil
import sys
from collections.abc import Sequence

_HERE = os.path.dirname(os.path.abspath(__file__))
_REPO = os.path.dirname(_HERE)
sys.path.insert(0, _HERE)
sys.path.insert(0, _REPO)

import config_loader  # noqa: E402
import exit_codes  # noqa: E402 -- The module, not its names: `report` here is the eval report.
import git_tree  # noqa: E402 — the one definition of what git ignores
from atomic_write import write_if_changed  # noqa: E402
from child_env_entry import child_env_errors  # noqa: E402
from evals import (  # noqa: E402
    ConfigError,
    DatasetError,
    EvalConfig,
    Report,
    SpendCapExceeded,
    SuiteResult,
    aggregate,
    load_config,
    load_suites,
    render,
    replay,
    run_live,
)

# The live run's candidate lines go here, under evals.report_dir, so they share
# its ignore rule; the directory is rebuilt whole each live run.
_CANDIDATES = "live-candidates"


def _write(root: str, rel: str, text: str) -> None:
    write_if_changed(os.path.join(root, rel), text)


def _report(
    cfg: EvalConfig,
    mode: str,
    result: str,
    reasons: Sequence[str],
    *,
    calls: int = 0,
    detail: str | None = None,
    suites: Sequence[SuiteResult] = (),
) -> Report:
    return Report(
        schema=cfg.report_schema,
        schema_version=cfg.report_schema_version,
        mode=mode,
        model=cfg.live_model if mode == "live" else None,
        threshold=cfg.threshold,
        calls=calls,
        spend_basis=cfg.live_spend_basis if mode == "live" else "unknown",
        result=result,
        reasons=sorted(set(reasons)),
        detail=detail,
        suites=list(suites),
    )


def _shown(text: str) -> str:
    """A path under `evals.report_dir`, or git's text that may quote one, as a
    message shows it (scripts/config_loader.py `shown`)."""
    return config_loader.shown(text, bare=True)


def _refuse_symlinks(report_dir: str, linked: Sequence[str]) -> None:
    print(
        "run_evals: config/project.json `evals.report_dir` %s reaches %s through "
        "a symlink; a report or a delete there could land outside the project, "
        "so nothing was written or removed"
        % (config_loader.quoted(report_dir), config_loader.joined(linked)),
        file=sys.stderr,
    )


def _unignored(root: str, paths: Sequence[str]) -> list[str]:
    try:
        return [p for p in paths if not git_tree.is_ignored(root, p)]
    except git_tree.NoGitError:  # noqa: DROP001 -- no git is no tracked tree to dirty; a git that fails reaches the caller
        # git is not installed, or there is no repository: no tracked tree to
        # dirty. This guard is only about dirtying the tree; staying inside the
        # project is git_tree.through_symlink's, which needs no git and has
        # already run. A git that ran and failed is not caught here on purpose:
        # git_tree.GitFailedError reaches the caller, which refuses.
        return []


def _candidate_lines(lines: Sequence[dict[str, object]]) -> str:
    return "".join(
        json.dumps(c, sort_keys=True, separators=(",", ":"), ensure_ascii=False) + "\n"
        for c in lines
    )


def _summary(rel: str, report: Report) -> None:
    for s in sorted(report.suites, key=lambda s: s.name):
        reasons = " (%s)" % ", ".join(s.reasons) if s.reasons else ""
        print(
            "eval %s: %d/%d passed, %s%s"
            % (s.name, s.passed, s.total, s.result, reasons)
        )
    if report.detail:
        print("eval: %s" % report.detail)
    print("eval %s: %s -> %s" % (report.mode, report.result, rel))


def _name_kept(root: str, stale: Sequence[str]) -> None:
    for rel in stale:
        if os.path.lexists(os.path.join(root, rel)):
            print(
                "run_evals: %s is from an earlier run and was kept; it is not "
                "this run's result" % config_loader.quoted(rel),
                file=sys.stderr,
            )


def _remove_stale(root: str, report_dir: str | None, mode: str) -> None:
    # A refused evals block cannot say how to write a report (the schema and
    # its version are part of what was refused), so the earlier report goes
    # rather than stand green beside a refused run. Only an ignored path is
    # touched: git's ignore rule is what makes it ours to delete.
    if report_dir is None:
        print(
            "run_evals: `evals.report_dir` is unusable, so an earlier report "
            "may still stand; trust this exit code, not that file",
            file=sys.stderr,
        )
        return
    stale = ["%s/%s.json" % (report_dir, mode)]
    if mode == "live":
        stale.append("%s/%s" % (report_dir, _CANDIDATES))
    linked = git_tree.through_symlink(root, stale)
    if linked:
        _refuse_symlinks(report_dir, linked)
        _name_kept(root, stale)
        return
    probes = [p if p.endswith(".json") else p + "/x.jsonl" for p in stale]
    try:
        loose = _unignored(root, probes)
    except git_tree.GitFailedError as exc:
        print(
            "run_evals: git could not say whether `evals.report_dir` %s is "
            "ignored (%s), so an earlier report was not removed and may still "
            "stand; trust this exit code, not that file"
            % (config_loader.quoted(report_dir), _shown(str(exc))),
            file=sys.stderr,
        )
        _name_kept(root, stale)
        return
    if loose:
        # git tracks or lists it, so it is the project's file and not ours to
        # delete; it still must not pass for this run's result.
        _name_kept(root, stale)
        return
    for rel in stale:
        path = os.path.join(root, rel)
        if os.path.isdir(path):
            shutil.rmtree(path)
        elif os.path.exists(path):
            os.remove(path)
        else:
            continue
        print("run_evals: removed the earlier %s" % _shown(rel), file=sys.stderr)


@child_env_errors
def main(argv: Sequence[str] | None = None) -> int:
    """Run the eval suites in the requested mode; the exit code is the verdict."""
    parser = argparse.ArgumentParser(
        description="Replay the eval suites or run them live under the spend cap, and write the report."
    )
    parser.add_argument("--mode", choices=("replay", "live"), default="replay")
    parser.add_argument(
        "--root", default=None, help="project root (default: this file's repo)"
    )
    args = parser.parse_args(argv)
    root = os.path.abspath(args.root or _REPO)
    if not os.path.isdir(root):
        return exit_codes.report(
            exit_codes.ExitCode.USAGE,
            "run_evals: the root is not an existing directory",
            config_loader.checkout_name(root),
            "pass --root a checkout directory that exists, then rerun",
        )
    mode = args.mode
    try:
        cfg = load_config(root)
    except ConfigError as exc:
        absent = isinstance(
            config_loader.refusal_cause(exc), config_loader.ConfigAbsent
        )
        if exc.report_dir is not None or absent:
            _remove_stale(root, exc.report_dir, mode)
        if exc.in_config:
            return exit_codes.report(
                exit_codes.ExitCode.USAGE
                if exc.conflict
                else exit_codes.ExitCode.CONFIG,
                "run_evals: the evals config was refused; an earlier report may still stand"
                if exc.report_dir is None and not absent
                else "run_evals: the evals config was refused",
                str(exc),
                "resolve the hunk, then finish the update"
                if exc.conflict
                else "correct config/project.json `evals` and run it again",
            )
        return exit_codes.report(
            exit_codes.ExitCode.USAGE,
            "run_evals: a schema the evals config names was refused",
            str(exc),
            "correct the schema file it names and run it again",
        )

    try:
        return _run(root, cfg, mode)
    except BrokenPipeError:
        # The reader of stdout went away: no report file is at fault.
        raise
    except OSError as exc:
        path = exc.filename2 or exc.filename
        return exit_codes.report(
            exit_codes.ExitCode.USAGE,
            "run_evals: a report or candidate file could not be accessed",
            "%s (%s: %s)"
            % (
                _shown(os.path.relpath(path, root) if path else cfg.report_dir),
                type(exc).__name__,
                _shown(exc.strerror or "no reason given"),
            ),
            "make the file and its directory readable and writable, then run it again",
        )


def _run(root: str, cfg: EvalConfig, mode: str) -> int:
    """Guard the output paths, judge suites and publish this run's artifacts."""
    rel = "%s/%s.json" % (cfg.report_dir, mode)
    candidates_dir = "%s/%s" % (cfg.report_dir, _CANDIDATES)
    earlier = (
        "; any earlier report at %s is from an earlier run, not this run's result"
        % config_loader.quoted(rel)
    )
    guarded = [rel]
    linked = git_tree.through_symlink(
        root, guarded + ([candidates_dir] if mode == "live" else [])
    )
    if linked:
        return exit_codes.report(
            exit_codes.ExitCode.USAGE,
            "run_evals: config/project.json `evals.report_dir` reaches its files "
            "through a symlink; a report or a delete there could land outside "
            "the project, so nothing was written or removed",
            "%s reaches %s%s"
            % (
                config_loader.quoted(cfg.report_dir),
                config_loader.joined(linked),
                earlier,
            ),
            "point config/project.json `evals.report_dir` at a real directory "
            "inside the project",
        )
    if mode == "live":
        guarded.append(candidates_dir + "/x.jsonl")
    try:
        loose = _unignored(root, guarded)
    except git_tree.GitFailedError as exc:
        return exit_codes.report(
            exit_codes.ExitCode.USAGE,
            "run_evals: git could not say whether config/project.json "
            "`evals.report_dir` is ignored, and a failure is not an answer, so "
            "nothing was written",
            "%s (%s)%s"
            % (config_loader.quoted(cfg.report_dir), _shown(str(exc)), earlier),
            "repair the repository git reads here and run it again",
        )
    if loose:
        return exit_codes.report(
            exit_codes.ExitCode.USAGE,
            "run_evals: config/project.json `evals.report_dir` is not git-ignored, "
            "and a report there would dirty the tree, so nothing was written",
            "%s (%s)%s"
            % (
                config_loader.quoted(cfg.report_dir),
                config_loader.joined(loose),
                earlier,
            ),
            "add the directory to .gitignore, or name an ignored one",
        )

    placeholder = _report(
        cfg, mode, "incomplete", ["incomplete"], detail="the run did not finish"
    )
    try:
        _write(root, rel, render(placeholder))
    except OSError:
        # A failed atomic replacement must not leave the previous run green.
        with contextlib.suppress(FileNotFoundError):  # noqa: DROP002 -- no previous report remains to invalidate
            os.unlink(os.path.join(root, rel))
        raise
    if mode == "live" and os.path.isdir(os.path.join(root, candidates_dir)):
        # Candidates are one run's output: an earlier run's must not sit beside
        # this one's, or a refused run would leave old lines looking current.
        shutil.rmtree(os.path.join(root, candidates_dir))

    try:
        suites = load_suites(cfg, root)
    except DatasetError as exc:
        report = _report(cfg, mode, "refused", ["refused"], detail=str(exc))
        _write(root, rel, render(report))
        _summary(rel, report)
        return exit_codes.report(
            exit_codes.ExitCode.USAGE,
            "run_evals: a dataset was refused",
            str(exc),
            "correct the dataset and run it again",
        )

    if mode == "replay":
        results = replay(suites, cfg.threshold)
        calls = 0
    else:
        try:
            run = run_live(suites, cfg)
        except ConfigError as exc:
            report = _report(cfg, mode, "refused", ["refused"], detail=str(exc))
            _write(root, rel, render(report))
            _summary(rel, report)
            return exit_codes.report(
                exit_codes.ExitCode.USAGE,
                "run_evals: the live run was refused",
                str(exc),
                "correct config/project.json `evals` and run it again",
            )
        except config_loader.ConfigError as exc:
            # A setting the model reads (models.timeout_seconds,
            # models.max_reply_bytes) refused when the backend is built or
            # called; the loader has written its lines to stderr already.
            detail = "; ".join(exc.lines)
            report = _report(cfg, mode, "refused", ["refused"], detail=detail)
            _write(root, rel, render(report))
            _summary(rel, report)
            return exit_codes.report(
                exit_codes.ExitCode.CONFIG,
                "run_evals: a setting the live model reads is refused",
                detail,
                "set each key the line names inside its bound",
            )
        except SpendCapExceeded as exc:
            report = _report(
                cfg, mode, "refused", ["cap-exceeded"], calls=exc.calls, detail=str(exc)
            )
            _write(root, rel, render(report))
            _summary(rel, report)
            return exit_codes.report(
                exit_codes.ExitCode.USAGE,
                "run_evals: the live run would exceed its call cap",
                str(exc),
                "raise config/project.json `evals.live.max_calls` on purpose, or "
                "run fewer cases",
            )
        results, calls = run.results, run.calls
        for suite_name, lines in run.candidates:
            _write(
                root,
                "%s/%s.jsonl" % (candidates_dir, suite_name),
                _candidate_lines(lines),
            )

    result, reasons = aggregate(results)
    report = _report(cfg, mode, result, reasons, calls=calls, suites=results)
    _write(root, rel, render(report))
    _summary(rel, report)
    if result == "pass":
        return exit_codes.ExitCode.OK
    reasons_text = ", ".join(report.reasons) or result
    if result == "fail":
        return exit_codes.report(
            exit_codes.ExitCode.FAILED,
            "run_evals: a suite scored below the threshold",
            "%s (%s)" % (rel, reasons_text),
            "read the suite lines above and the report, then fix the capability "
            "or the dataset",
        )
    if result == "absent":
        return exit_codes.report(
            exit_codes.ExitCode.BACKEND_ABSENT,
            "run_evals: the live backend is absent, so nothing was judged",
            "%s (%s)" % (rel, reasons_text),
            "configure the model config/project.json `evals` names, then run it again",
        )
    return exit_codes.report(
        exit_codes.ExitCode.USAGE,
        "run_evals: the run was refused",
        "%s (%s)" % (rel, reasons_text),
        "read the report's detail, correct what it names and run it again",
    )


if __name__ == "__main__":
    exit_codes.finish(main())
