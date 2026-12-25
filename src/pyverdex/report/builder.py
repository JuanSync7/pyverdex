"""
title: Unified coverage report builder
summary: Merges line, branch, edge, mutation, assertion-quality and boundary data from the engine state into one per-function report with dimension rollups and an overall verdict, and writes it as JSON and HTML.

Build the unified, multi-dimensional coverage report from engine state.

This is the "proper test coverage" output: it merges every dimension that has
real data — line (coverage.py), branch (branch_mapper), edge/call-graph
(coverage_analyzer --edges), mutation kill-rate (mutation_runner, when the
generate stage ran it), and assertion-quality (assertion_quality) — into a
single per-function table plus dimension rollups and an overall verdict.
"""

from __future__ import annotations

import contextlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape

from ..config import Config
from ..models import (
    DimensionRollup,
    DimensionStatus,
    EdgeRecord,
    FunctionCoverage,
    SkippedInput,
    TestLevel,
    TestQualityRecord,
    UnifiedCoverageReport,
)
from ..state import EngineState

_TEMPLATES = Path(__file__).resolve().parent / "templates"


def _key(module: str, fn: str) -> str:
    return f"{module}::{fn}"


def build_unified_report(state: EngineState, config: Config) -> UnifiedCoverageReport:
    """Build the UnifiedCoverageReport from the engine state using the configured thresholds."""
    thresholds = config.thresholds
    coverage = state.get("coverage_report") or {}
    edges_data = state.get("edge_report") or {}
    branch = state.get("branch_map") or {}
    assertion = state.get("assertion_report") or {}
    generated = state.get("generated") or []

    funcs: dict[str, FunctionCoverage] = {}

    # --- line dimension (gaps only list functions below 100%) -------------
    for g in coverage.get("gaps", []):
        is_boundary = bool(g.get("is_boundary"))
        tier = thresholds.tier_for(is_boundary=is_boundary, module=g.get("module", ""))
        target = thresholds.line_target(tier)
        pct = float(g.get("coverage_pct", 0.0))
        k = _key(g.get("module", "?"), g.get("function_name", "?"))
        funcs[k] = FunctionCoverage(
            module=g.get("module", "?"),
            function_name=g.get("function_name", "?"),
            line_start=int(g.get("line_start", 0)),
            line_end=int(g.get("line_end", 0)),
            tier=tier,
            is_boundary=is_boundary,
            line_coverage_pct=pct,
            missing_lines=list(g.get("missing_lines", [])),
            line_target=target,
            line_status=DimensionStatus.failed
            if pct < target
            else DimensionStatus.warn,
        )

    # --- branch dimension (structural enumeration per function) ----------
    for f in branch.get("functions", []):
        mod = f.get("module") or branch.get("source_root", "?")
        name = f.get("function_name", "?")
        branches = f.get("branches")
        count = f.get("total_branch_count")
        if count is None and isinstance(branches, list):
            count = len(branches)
        k = _key(mod, name)
        if k in funcs:
            funcs[k].branch_count = count
        else:
            funcs[k] = FunctionCoverage(
                module=mod,
                function_name=name,
                branch_count=count,
                line_start=int(f.get("line_start", 0)),
                line_end=int(f.get("line_end", 0)),
            )

    # --- mutation + test-level dimensions (from generate stage, if any) --
    for rec in generated:
        mod = rec.get("module", "?")
        name = rec.get("function_name") or rec.get("function", "?")
        k = _key(mod, name)
        if k not in funcs:
            continue
        kr = rec.get("mutation_kill_rate")
        if kr is not None:
            funcs[k].mutation_kill_rate = kr
            funcs[k].mutation_survivors = rec.get("mutation_survivors")
        lvl = rec.get("test_level")
        if lvl and funcs[k].test_level is None:
            # assignment skips validation, so coerce the str to the enum; an
            # unrecognised level in state leaves the function untagged
            with contextlib.suppress(ValueError):  # noqa: DROP002 -- an unknown level leaves the function untagged, which the report shows as untagged
                funcs[k].test_level = TestLevel(lvl)

    # --- assertion / test-quality dimension ------------------------------
    test_quality: list[TestQualityRecord] = []
    for t in assertion.get("scores", []):
        tid = (
            f"{t.get('test_file')}::{t.get('test_function')}"
            if t.get("test_function")
            else t.get("test_id", "?")
        )
        test_quality.append(
            TestQualityRecord(
                test_id=tid,
                score=float(t.get("quality_score", t.get("score", 0.0))),
                assertion_count=int(t.get("assertion_count", 0)),
                issues=[
                    i.get("kind", str(i)) if isinstance(i, dict) else str(i)
                    for i in (t.get("issues") or [])
                ],
            )
        )

    edges = [
        EdgeRecord(
            caller_module=e.get("caller_module", "?"),
            callee_module=e.get("callee_module", "?"),
            call_site_line=e.get("call_site_line"),
        )
        for e in edges_data.get("edges", [])
    ]

    # --- headline metrics + dimension rollups ----------------------------
    # whole-codebase coverage (the honest number) comes from coverage.py totals;
    # the gap-function average below is a secondary, clearly-labelled stat.
    totals = state.get("coverage_totals") or {}
    totals_line = totals.get("line") or {}
    totals_branch = totals.get("branch") or {}
    whole_line = totals_line.get("pct")
    whole_branch = totals_branch.get("pct")
    covered_lines = totals_line.get("covered")
    executable_lines = totals_line.get("executable")

    line_pcts = [
        f.line_coverage_pct for f in funcs.values() if f.line_coverage_pct is not None
    ]
    overall_line = round(sum(line_pcts) / len(line_pcts), 2) if line_pcts else None
    line_gaps = sum(
        1
        for f in funcs.values()
        if f.line_status in (DimensionStatus.failed, DimensionStatus.warn)
    )
    boundary_gaps = sum(
        1
        for f in funcs.values()
        if f.is_boundary and f.line_status == DimensionStatus.failed
    )
    kill_rates = [
        f.mutation_kill_rate for f in funcs.values() if f.mutation_kill_rate is not None
    ]
    overall_kill = round(sum(kill_rates) / len(kill_rates), 3) if kill_rates else None
    weak_tests = sum(1 for t in test_quality if t.score < thresholds.assertion_score)

    dims: list[DimensionRollup] = []
    if coverage:
        below = sum(
            1 for f in funcs.values() if f.line_status == DimensionStatus.failed
        )
        if whole_line is not None:
            head = (
                f"{whole_line}% line coverage (whole codebase); "
                f"{below} below tier target"
            )
        elif overall_line is not None:
            head = f"{overall_line}% avg over gap functions; {below} below tier target"
        else:
            head = "no line data"
        dims.append(
            DimensionRollup(
                name="line",
                status=DimensionStatus.failed if below else DimensionStatus.passed,
                headline=head,
                detail={
                    "whole_codebase_pct": whole_line,
                    "gap_function_avg_pct": overall_line,
                    "functions_with_gaps": line_gaps,
                    "boundary_gaps": boundary_gaps,
                },
            )
        )
    else:
        dims.append(
            DimensionRollup(
                name="line",
                status=DimensionStatus.not_run,
                headline="no .coverage data (target had no runnable tests?)",
            )
        )

    # edge dimension: lead with function->function coverage %, keep the vendored
    # cross-package module map as supporting detail.
    fe = state.get("edge_coverage") or {}
    fe_total = fe.get("total")
    fe_exercised = fe.get("exercised")
    fe_pct = fe.get("pct")
    if fe_total:
        head = (
            f"{fe_pct}% function→function edge coverage "
            f"({fe_exercised}/{fe_total} internal call edges exercised)"
            if fe_pct is not None
            else f"{fe_total} internal call edges mapped (no coverage numerator)"
        )
        edge_status = DimensionStatus.passed
    elif edges:
        head = f"{len(edges)} cross-package call edges mapped"
        edge_status = DimensionStatus.passed
    else:
        head = "no call edges mapped"
        edge_status = DimensionStatus.not_run
    dims.append(
        DimensionRollup(
            name="edge (function-to-function)",
            status=edge_status,
            headline=head,
            detail={
                "function_edges_total": fe_total or 0,
                "function_edges_exercised": fe_exercised,
                "edge_coverage_pct": fe_pct,
                "uncovered_total": fe.get("uncovered_total", 0),
                # a short "what to test next" worklist of unexercised edges
                "uncovered_sample": [
                    f"{e['caller_module']}.{e['caller_function']} → "
                    f"{e['callee_module']}.{e['callee_function']}"
                    for e in fe.get("uncovered", [])[:10]
                ],
                "cross_package_edges": len(edges),
                "new_cross_package_edges": len(edges_data.get("new_edges", [])),
            },
        )
    )
    branch_mapped = len(branch.get("functions", []))
    dims.append(
        DimensionRollup(
            name="branch",
            status=(
                DimensionStatus.passed
                if (whole_branch is not None or branch_mapped)
                else DimensionStatus.not_run
            ),
            headline=(
                f"{whole_branch}% branch coverage (whole codebase); "
                f"{branch_mapped} functions branch-mapped"
                if whole_branch is not None
                else f"{branch_mapped} functions branch-mapped"
            ),
            detail={
                "whole_codebase_pct": whole_branch,
                "functions_branch_mapped": branch_mapped,
            },
        )
    )
    dims.append(
        DimensionRollup(
            name="mutation",
            status=(
                DimensionStatus.not_run
                if overall_kill is None
                else DimensionStatus.passed
                if overall_kill >= thresholds.mutation_kill_rate
                else DimensionStatus.failed
            ),
            headline=(
                "not run (generate stage produces this)"
                if overall_kill is None
                else f"{overall_kill:.0%} kill-rate over {len(kill_rates)} functions"
            ),
        )
    )
    dims.append(
        DimensionRollup(
            name="assertion-quality",
            status=(
                DimensionStatus.not_run
                if not test_quality
                else DimensionStatus.failed
                if weak_tests
                else DimensionStatus.passed
            ),
            headline=(
                f"{weak_tests}/{len(test_quality)} tests below {thresholds.assertion_score}"
                if test_quality
                else "not run"
            ),
        )
    )
    # --- integration dimension (real-service tests written by integrate apply) --
    int_records = [r for r in generated if "boundary_fn" in r and r.get("test_path")]
    int_written = len(int_records)
    int_passed = sum(1 for r in int_records if r.get("gate") == "pass")
    if int_records:
        by_gate: dict[str, int] = {}
        for r in int_records:
            g = r.get("gate", "unknown")
            by_gate[g] = by_gate.get(g, 0) + 1
        failed = int_written - int_passed
        # list every non-pass outcome (secret-found / secret-scan-error / red / flaky / …)
        problems = ", ".join(
            f"{n} {g}" for g, n in sorted(by_gate.items()) if g != "pass"
        )
        dims.append(
            DimensionRollup(
                name="integration (real-service)",
                status=DimensionStatus.passed
                if failed == 0
                else DimensionStatus.failed,
                headline=(
                    f"{int_passed}/{int_written} real-service tests pass"
                    + (f"; {problems}" if problems else "")
                ),
                detail={
                    "written": int_written,
                    "passed": int_passed,
                    "by_gate": by_gate,
                },
            )
        )

    # --- system coverage: are detected boundaries exercised by tests? ---------
    # Numerator (Phase H): Σ over ALL tests via per-test coverage contexts
    # (state["test_attribution"]) joined with assertion quality — a covering
    # test only lifts a boundary past "executed only" when it makes a
    # meaningful assertion. Falls back to the Phase G engine-written-only join
    # when the .coverage DB carries no contexts.
    boundary = state.get("boundary_report") or {}
    bnd_list = boundary.get("boundaries", [])
    attribution = state.get("test_attribution") or {}
    have_ctx = bool(attribution.get("have_contexts"))
    boundary_pct: float | None = None
    boundaries_total = 0
    boundaries_covered = 0
    boundaries_executed_only = 0
    boundaries_real_covered = 0
    boundaries_mock_only = 0
    realness_pct: float | None = None
    if bnd_list:
        # (module, fn) of every boundary the engine has a PASSING integration test for
        engine_keys = {
            (r.get("module"), r.get("boundary_fn"))
            for r in generated
            if r.get("boundary_fn") and r.get("test_path") and r.get("gate") == "pass"
        }
        # covering tests per boundary from dynamic contexts (hand-written + engine)
        covering: dict[tuple[Any, Any], list[str]] = {
            (b.get("module"), b.get("function_name")): b.get("covering_tests", [])
            for b in attribution.get("boundaries", [])
        }
        # tests with a meaningful assertion, keyed to match a context label's
        # last two segments (test module import name is layout-dependent —
        # "tests.test_x.test_ok" vs "test_x.test_ok" — so join on stem+fn)
        asserting = {
            (Path(s.get("test_file", "")).stem, s.get("test_function"))
            for s in assertion.get("scores", [])
            if s.get("has_meaningful_assertion")
        }

        def _label_key(label: str) -> tuple[str, str]:
            parts = label.rsplit(".", 2)
            return (parts[-2], parts[-1]) if len(parts) >= 2 else ("", label)

        # test tiers from the realness classifier (Phase H2), keyed like labels.
        # Grading needs contexts (else the fallback must stay Phase G exact).
        realness = state.get("realness_report") or {}
        tiers_by_key: dict[tuple[str, str], str] = {}
        for t in realness.get("tests", []):
            stem, _, fn = str(t.get("test_id", "")).rpartition(".")
            if stem:
                tiers_by_key[(stem, fn)] = t.get("tier", "unknown")
        grade = have_ctx and bool(tiers_by_key)

        def _tier_rank(tier: str) -> int:
            # unknown = real-equivalent: no dependency-replacing signal means
            # the dependencies ran UNREPLACED — demotion to mock_only needs
            # positive evidence of replacement (ADR 0007)
            return {"mock": 0, "fake": 1, "in_process": 2, "real": 3}.get(tier, 2)

        # dedupe on (module, function_name): the classifier emits one entry per
        # function (strict priority), but keep the denominator robust to any
        # repeat so it can't diverge from the set-based numerators below. On a
        # repeat, the FIRST boundary_type wins (classifier priority order).
        detected: list[tuple[Any, Any, Any]] = []
        seen_bnd: set[tuple[Any, Any]] = set()
        for b in bnd_list:
            key = (b.get("module"), b.get("function_name"))
            if key in seen_bnd:
                continue
            seen_bnd.add(key)
            detected.append(
                (b.get("module"), b.get("function_name"), b.get("boundary_type", "?"))
            )
        boundaries_total = len(detected)

        verdicts: dict[tuple[Any, Any], str] = {}
        for m, fn, _bt in detected:
            key = (m, fn)
            tests = covering.get(key, []) if have_ctx else []
            asserting_tests = [t for t in tests if _label_key(t) in asserting]
            if key in engine_keys or asserting_tests:
                # asserted-on (or engine-gated) execution; grade by the BEST
                # covering tier when the realness classifier ran. Engine-lifted
                # boundaries with no attributed asserting test stay ungraded
                # "covered" (no data is not mock evidence).
                verdict = "covered"
                if grade and asserting_tests:
                    best = max(
                        _tier_rank(tiers_by_key.get(_label_key(t), "unknown"))
                        for t in asserting_tests
                    )
                    verdict = "real_covered" if best >= 2 else "mock_only"
                verdicts[key] = verdict
            elif tests:
                verdicts[key] = "executed_only"  # ran, but nothing asserted
            else:
                verdicts[key] = "uncovered"
        _covered_verdicts = {"covered", "real_covered", "mock_only"}
        boundaries_covered = sum(1 for v in verdicts.values() if v in _covered_verdicts)
        boundaries_real_covered = sum(
            1 for v in verdicts.values() if v == "real_covered"
        )
        boundaries_mock_only = sum(1 for v in verdicts.values() if v == "mock_only")
        boundaries_executed_only = sum(
            1 for v in verdicts.values() if v == "executed_only"
        )
        boundary_pct = round(boundaries_covered / boundaries_total * 100.0, 2)
        untested = [d for d in detected if verdicts[(d[0], d[1])] == "uncovered"]
        exec_only = [d for d in detected if verdicts[(d[0], d[1])] == "executed_only"]
        mock_only = [d for d in detected if verdicts[(d[0], d[1])] == "mock_only"]

        # graded data exists when some boundary actually got a tier verdict —
        # a report where every covered boundary is an ungraded engine-lift must
        # NOT claim "0% real" (no data is not a zero); all-uncovered is an
        # honest 0 and keeps the realness headline.
        graded_data = (
            boundaries_real_covered + boundaries_mock_only > 0
            or boundaries_covered == 0
        )
        if grade and graded_data:
            realness_pct = round(boundaries_real_covered / boundaries_total * 100.0, 2)
            extras = (
                [f"{boundaries_mock_only} mock-only"] if boundaries_mock_only else []
            )
            if boundaries_executed_only:
                extras.append(f"{boundaries_executed_only} executed-only")
            headline = (
                f"{realness_pct}% of external boundaries are real-tested "
                f"({boundaries_real_covered}/{boundaries_total}"
                + (f"; {', '.join(extras)}" if extras else "")
                + ")"
            )
        elif have_ctx:
            headline = (
                f"{boundary_pct}% of external boundaries are exercised by "
                f"an asserting test ({boundaries_covered}/{boundaries_total}"
                + (
                    f"; {boundaries_executed_only} executed-only"
                    if boundaries_executed_only
                    else ""
                )
                + ")"
            )
        else:  # Phase G fallback: engine-written integration tests only
            headline = (
                f"{boundary_pct}% of external boundaries have a passing "
                f"integration test ({boundaries_covered}/{boundaries_total})"
            )
        dims.append(
            DimensionRollup(
                name="system (boundary coverage)",
                # warn (not fail) when boundaries are untested: measure-only runs on a
                # suite without boundary tests shouldn't red the gate.
                status=(
                    DimensionStatus.passed
                    if boundaries_covered == boundaries_total
                    else DimensionStatus.warn
                ),
                headline=headline,
                detail={
                    "boundaries_total": boundaries_total,
                    "boundaries_covered": boundaries_covered,
                    "boundaries_executed_only": boundaries_executed_only,
                    "boundaries_real_covered": boundaries_real_covered,
                    "boundaries_mock_only": boundaries_mock_only,
                    "boundary_coverage_pct": boundary_pct,
                    "boundary_realness_pct": realness_pct,
                    "attribution": (
                        "contexts+realness"
                        if grade
                        else "contexts"
                        if have_ctx
                        else "engine-only"
                    ),
                    # loop-closure sub-stat: boundaries with an engine-written pass
                    "engine_covered": sum(
                        1 for d in detected if (d[0], d[1]) in engine_keys
                    ),
                    # the "what to test next" worklists
                    "untested_sample": [
                        f"{m}.{fn} ({bt})" for m, fn, bt in untested[:10]
                    ],
                    "executed_only_sample": [
                        f"{m}.{fn} ({bt})" for m, fn, bt in exec_only[:10]
                    ],
                    # covered, but only ever against a replaced dependency
                    "mock_only_sample": [
                        f"{m}.{fn} ({bt})" for m, fn, bt in mock_only[:10]
                    ],
                },
            )
        )

    # --- failure-path coverage: are boundary except-handlers exercised? --------
    fp = state.get("failure_path_report") or {}
    failure_paths_total = 0
    # None until measured: "no test forced one" is a finding, "not measured"
    # is not, and a 0 would read as the finding
    failure_paths_covered: int | None = None
    failure_paths_unmeasurable: int | None = None
    boundaries_unprotected = 0
    failure_path_pct: float | None = None
    if fp:
        failure_paths_total = int(fp.get("total") or 0)
        boundaries_unprotected = int(fp.get("unprotected_total") or 0)
        fp_bnds = fp.get("boundaries", [])
        unprotected_sample = [
            f"{u['module']}.{u['function_name']}"
            for u in fp.get("unprotected", [])[:10]
        ]
        if fp.get("have_coverage") and not failure_paths_total:
            failure_paths_covered = 0
            failure_paths_unmeasurable = 0
            if boundaries_unprotected:
                # measured, but no boundary has a handler: no ratio to take,
                # the worklist of unprotected boundaries is the whole signal
                dims.append(
                    DimensionRollup(
                        name="failure-path",
                        status=DimensionStatus.warn,
                        headline=(
                            f"no boundary has error handling; "
                            f"{boundaries_unprotected} boundaries unprotected"
                        ),
                        detail={
                            "failure_paths_total": 0,
                            "failure_paths_covered": 0,
                            "failure_path_coverage_pct": None,
                            "boundaries_unprotected": boundaries_unprotected,
                            "uncovered_sample": [],
                            "unprotected_sample": unprotected_sample,
                        },
                    )
                )
        elif fp.get("have_coverage") and not any(
            b.get("covered") is not None for b in fp_bnds
        ):
            # handled boundaries exist but none has a line that can be
            # measured: unknown, never a measured zero
            failure_paths_unmeasurable = failure_paths_total
            dims.append(
                DimensionRollup(
                    name="failure-path",
                    status=DimensionStatus.not_run,
                    headline=(
                        f"{failure_paths_total} handled boundaries mapped; "
                        "none can be measured by line"
                    ),
                    detail={
                        "failure_paths_total": failure_paths_total,
                        "boundaries_unprotected": boundaries_unprotected,
                        "unmeasurable_sample": [
                            f"{b['module']}.{b['function_name']}" for b in fp_bnds[:10]
                        ],
                        "unprotected_sample": unprotected_sample,
                    },
                )
            )
        elif fp.get("have_coverage"):
            failure_paths_covered = int(fp.get("covered") or 0)
            fp_unknown = [b for b in fp_bnds if b.get("covered") is None]
            # the ratio is over what could be measured
            failure_paths_unmeasurable = len(fp_unknown)
            fp_measurable = failure_paths_total - failure_paths_unmeasurable
            failure_path_pct = round(failure_paths_covered / fp_measurable * 100.0, 2)
            unhit = [b for b in fp_bnds if b.get("covered") is False]
            dims.append(
                DimensionRollup(
                    name="failure-path",
                    # advisory: unexercised error handling warns, never fails
                    status=(
                        DimensionStatus.passed
                        if failure_paths_covered == failure_paths_total
                        else DimensionStatus.warn
                    ),
                    # the fraction has the percentage's denominator: with one
                    # of two unmeasurable, "100% (1/2)" contradicts itself
                    headline=(
                        f"{failure_path_pct}% of "
                        + ("measurable " if fp_unknown else "")
                        + "handled boundaries have an "
                        f"exercised failure path ({failure_paths_covered}/"
                        f"{fp_measurable})"
                        + (f"; {len(fp_unknown)} not measurable" if fp_unknown else "")
                        + (
                            f"; {boundaries_unprotected} boundaries unprotected"
                            if boundaries_unprotected
                            else ""
                        )
                    ),
                    detail={
                        "unmeasurable_sample": [
                            f"{b['module']}.{b['function_name']}"
                            for b in fp_unknown[:10]
                        ],
                        "failure_paths_total": failure_paths_total,
                        "failure_paths_covered": failure_paths_covered,
                        "failure_paths_unmeasurable": failure_paths_unmeasurable,
                        "failure_path_coverage_pct": failure_path_pct,
                        "boundaries_unprotected": boundaries_unprotected,
                        # worklists: force these exception paths next / add handling
                        "uncovered_sample": [
                            f"{b['module']}.{b['function_name']}" for b in unhit[:10]
                        ],
                        "unprotected_sample": unprotected_sample,
                    },
                )
            )
        elif failure_paths_total or boundaries_unprotected:
            # mapped but not measured (no per-test coverage data) — honest
            # not_run, no zeros
            dims.append(
                DimensionRollup(
                    name="failure-path",
                    status=DimensionStatus.not_run,
                    headline=(
                        f"{failure_paths_total} handled boundaries mapped "
                        "(no per-test coverage data)"
                        + (
                            f"; {boundaries_unprotected} unprotected"
                            if boundaries_unprotected
                            else ""
                        )
                    ),
                    detail={
                        "failure_paths_total": failure_paths_total,
                        "boundaries_unprotected": boundaries_unprotected,
                        "unprotected_sample": unprotected_sample,
                    },
                )
            )

    # --- boot smoke: is the composition root constructed by any test? ---------
    boot = state.get("boot_report") or {}
    app_factories_total = 0
    app_factories_executed: int | None = None
    if boot.get("total"):
        app_factories_total = int(boot["total"])
        boot_facs = boot.get("factories", [])
        boot_unknown = [f for f in boot_facs if f.get("executed") is None]
        boot_unknown_sample = [
            f"{f['module']}.{f['function_name']}" for f in boot_unknown[:10]
        ]
        boot_measurable = app_factories_total - len(boot_unknown)
        if boot.get("have_coverage") and boot_measurable <= 0:
            # factories exist but none has a line that can be measured:
            # unknown, never a measured zero
            dims.append(
                DimensionRollup(
                    name="boot (composition root)",
                    status=DimensionStatus.not_run,
                    headline=(
                        f"{app_factories_total} app factories mapped; "
                        "none can be measured by line"
                    ),
                    detail={
                        "app_factories_total": app_factories_total,
                        "unmeasurable_sample": boot_unknown_sample,
                    },
                )
            )
        elif boot.get("have_coverage"):
            app_factories_executed = int(boot.get("executed") or 0)
            unrun = [f for f in boot_facs if f.get("executed") is False]
            dims.append(
                DimensionRollup(
                    name="boot (composition root)",
                    # advisory: an untested factory warns, never fails
                    status=(
                        DimensionStatus.passed
                        if app_factories_executed == app_factories_total
                        else DimensionStatus.warn
                    ),
                    headline=(
                        f"{app_factories_executed}/{boot_measurable} app "
                        "factories executed by tests"
                        + (
                            f"; {len(boot_unknown)} not measurable"
                            if boot_unknown
                            else ""
                        )
                    ),
                    detail={
                        "app_factories_total": app_factories_total,
                        "app_factories_executed": app_factories_executed,
                        "unexecuted_sample": [
                            f"{f['module']}.{f['function_name']}" for f in unrun[:10]
                        ],
                        "unmeasurable_sample": boot_unknown_sample,
                    },
                )
            )
        else:
            dims.append(
                DimensionRollup(
                    name="boot (composition root)",
                    status=DimensionStatus.not_run,
                    headline=(
                        f"{app_factories_total} app factories mapped "
                        "(no per-test coverage data)"
                    ),
                    detail={"app_factories_total": app_factories_total},
                )
            )

    # --- log-path coverage (collected by audit, previously never surfaced) -----
    logc = state.get("log_contract_report") or {}
    log_path_pct: float | None = None
    if logc:
        lp = logc.get("log_path_coverage")
        log_path_pct = round(lp * 100.0, 2) if isinstance(lp, (int, float)) else None
        violations = logc.get("violations", [])
        dims.append(
            DimensionRollup(
                name="log-path",
                # advisory: violations warn (don't fail the overall gate)
                status=DimensionStatus.warn if violations else DimensionStatus.passed,
                headline=(
                    f"{log_path_pct}% log-path coverage "
                    f"({logc.get('branches_with_log')}/{logc.get('total_branches')} "
                    "branches log)"
                    + (f"; {len(violations)} violation(s)" if violations else "")
                ),
                detail={
                    "log_path_coverage_pct": log_path_pct,
                    "total_branches": logc.get("total_branches"),
                    "branches_with_log": logc.get("branches_with_log"),
                    "violations": len(violations),
                },
            )
        )

    # --- smoke dimension (import sweep from audit) -----------------------
    smoke = state.get("smoke_report") or {}
    smoke_total = smoke.get("total")
    smoke_imported = smoke.get("imported")
    if smoke:
        failures = smoke.get("failures", [])
        dims.append(
            DimensionRollup(
                name="smoke (imports)",
                status=DimensionStatus.passed
                if not failures
                else DimensionStatus.failed,
                headline=(
                    f"{smoke_imported}/{smoke_total} source modules import cleanly"
                    + (f"; {len(failures)} fail to import" if failures else "")
                ),
                detail={
                    "total": smoke_total,
                    "imported": smoke_imported,
                    "failures": [f.get("module") for f in failures][:20],
                },
            )
        )

    # --- test-levels dimension (by-level counts of authored/proposed tests) --
    tests_by_level: dict[str, int] = {}
    for rec in generated:
        lvl = rec.get("test_level")
        if lvl:
            tests_by_level[lvl] = tests_by_level.get(lvl, 0) + 1
    if tests_by_level:
        summary = ", ".join(f"{n} {lvl}" for lvl, n in sorted(tests_by_level.items()))
        dims.append(
            DimensionRollup(
                name="test-levels",
                status=DimensionStatus.passed,  # informational rollup, not a gate
                headline=f"{summary} test(s)",
                detail={"by_level": tests_by_level},
            )
        )

    if state.get("lint_report"):
        lr = state["lint_report"]
        dims.append(
            DimensionRollup(
                name="lint/static",
                status=DimensionStatus.failed
                if lr.get("total_errors")
                else DimensionStatus.passed,
                headline=f"{lr.get('total_issues', 0)} issues, {lr.get('total_errors', 0)} errors",
            )
        )

    # overall: fail if any dimension failed, warn if any not_run, else pass
    statuses = [d.status for d in dims]
    if DimensionStatus.failed in statuses:
        overall = DimensionStatus.failed
    elif all(s == DimensionStatus.not_run for s in statuses):
        overall = DimensionStatus.unknown
    elif DimensionStatus.not_run in statuses:
        overall = DimensionStatus.warn
    else:
        overall = DimensionStatus.passed

    return UnifiedCoverageReport(
        project_root=state["project_root"],
        source_root=state["source_root"],
        test_root=state["test_root"],
        generated_at=datetime.now(tz=timezone.utc),
        env_passthrough=list(config.child_env_passthrough),
        skipped_inputs=[SkippedInput(**s) for s in state.get("skipped_inputs") or []],
        functions=sorted(
            funcs.values(), key=lambda f: (f.line_coverage_pct or 101, f.module)
        ),
        edges=edges,
        test_quality=test_quality,
        dimensions=dims,
        total_functions=coverage.get("total_functions", len(funcs)),
        functions_with_line_gaps=line_gaps,
        boundary_gaps=boundary_gaps,
        whole_line_coverage_pct=whole_line,
        whole_branch_coverage_pct=whole_branch,
        covered_lines=covered_lines,
        executable_lines=executable_lines,
        overall_line_coverage_pct=overall_line,
        cross_package_edges=len(edges),
        edge_coverage_pct=fe_pct,
        function_edges_total=fe_total or 0,
        function_edges_exercised=fe_exercised,
        boundary_coverage_pct=boundary_pct,
        boundaries_total=boundaries_total,
        boundaries_covered=boundaries_covered,
        boundaries_executed_only=boundaries_executed_only,
        boundaries_real_covered=boundaries_real_covered,
        boundaries_mock_only=boundaries_mock_only,
        boundary_realness_pct=realness_pct,
        failure_path_coverage_pct=failure_path_pct,
        failure_paths_total=failure_paths_total,
        failure_paths_covered=failure_paths_covered,
        failure_paths_unmeasurable=failure_paths_unmeasurable,
        boundaries_unprotected=boundaries_unprotected,
        app_factories_total=app_factories_total,
        app_factories_executed=app_factories_executed,
        log_path_coverage_pct=log_path_pct,
        integration_tests_written=int_written,
        integration_tests_passed=int_passed,
        tests_by_level=tests_by_level,
        smoke_modules_imported=smoke_imported,
        smoke_modules_total=smoke_total,
        mutation_kill_rate=overall_kill,
        weak_tests=weak_tests,
        overall_status=overall,
    )


def render_html(report: UnifiedCoverageReport) -> str:
    """Render a UnifiedCoverageReport to an HTML string with the report template."""
    env = Environment(
        loader=FileSystemLoader(str(_TEMPLATES)),
        # The template is report.html.j2: without "html.j2" here escaping was
        # off, and the report prints names taken from the audited project.
        autoescape=select_autoescape(["html", "html.j2"]),
    )
    return env.get_template("report.html.j2").render(r=report)


def write_report(report: UnifiedCoverageReport, report_dir: Path) -> dict[str, str]:
    """Write the report as coverage-report.json and coverage-report.html in a directory and return both paths."""
    report_dir.mkdir(parents=True, exist_ok=True)
    json_path = report_dir / "coverage-report.json"
    html_path = report_dir / "coverage-report.html"
    json_path.write_text(report.model_dump_json(indent=2), encoding="utf-8")
    html_path.write_text(render_html(report), encoding="utf-8")
    return {"json": str(json_path), "html": str(html_path)}


__all__ = ["build_unified_report", "render_html", "write_report"]
