"""
title: Audit subgraph
summary: Collects coverage and snapshots line, edge, branch, boundary, assertion-quality and log-path data, scores gaps against targets, and emits the audit gap report.

`audit` subgraph — the multi-dimensional measurement core (deterministic).

Mirrors the test-audit SKILL.md flowchart, condensed to the dimensions that
have a *real* vendored tool behind them:

``[COLLECT] -> [SNAPSHOT] -> [SCORE] -> [EMIT]``

- COLLECT: run the target test suite under coverage.py (best-effort) to make
  a ``.coverage`` data file.
- SNAPSHOT: line gaps (coverage_analyzer), cross-package call-graph edges
  (coverage_analyzer --edges), structural branches (branch_mapper), boundary
  classification (boundary_classifier), assertion quality (assertion_quality),
  log-path coverage (log_contract_validator).
- SCORE: derive actionable gaps + tiers, decide whether coverage targets are
  met (drives the audit⇄generate loop), rank modules by priority.

The original skill also referenced critical_scorer / gaming_detector /
dep_vulnerability tools that were never implemented upstream; those dimensions
are intentionally omitted rather than faked.
"""

from __future__ import annotations

from datetime import datetime, timezone
from pathlib import Path
from typing import Any

from langgraph.graph import END, START, StateGraph

from ..config import Config
from ..models import AuditGapReport, CoverageGapRecord, CoverageState, ModuleCoverage
from ..procenv import declare_passthrough
from ..state import EngineGraph, EngineState
from ..tools import adapters
from . import _boot, _contexts, _edges, _failpaths, _realness, _skips


def build_audit_graph(config: Config) -> EngineGraph:
    """Build the audit stage subgraph that measures coverage and emits the gap report, using the configured thresholds."""
    declare_passthrough(config.child_env_passthrough)
    thresholds = config.thresholds

    def collect(state: EngineState) -> dict[str, Any]:
        root = Path(state["project_root"])
        source = Path(state["source_root"])
        test = Path(state["test_root"])
        if not test.exists():
            return {
                "log": [
                    f"audit/collect: no test root at {test}; "
                    "line coverage will be unavailable"
                ]
            }
        res = adapters.collect_coverage(
            root,
            source,
            test,
            runner=adapters.get_runner(config.runner),
            dynamic_contexts=config.audit.test_contexts,
        )
        msg = (
            f"audit/collect: coverage run rc={res.returncode}"
            + (" (timed out)" if res.timed_out else "")
            + (" [per-test contexts]" if config.audit.test_contexts else "")
        )
        return {"log": [msg]}

    def snapshot(state: EngineState) -> dict[str, Any]:
        source = Path(state["source_root"])
        root = Path(state["project_root"])
        test = Path(state["test_root"])
        out: dict[str, Any] = {"log": []}

        # smoke: does every source module import? (the fast, no-LLM 'smoke' signal)
        if config.audit.import_smoke and source.exists():
            sm = adapters.run_import_smoke(
                source, root, timeout=config.audit.import_smoke_timeout
            )
            if sm.ok and sm.data is not None:
                out["smoke_report"] = sm.data
                out["log"].append(
                    f"audit/snapshot: import smoke {sm.data.get('imported')}/"
                    f"{sm.data.get('total')} modules import cleanly"
                )
            else:
                out["log"].append(
                    "audit/snapshot: import smoke unavailable "
                    f"({sm.stderr[:120] or sm.parse_error})"
                )

        gaps = adapters.run_coverage_gaps(root, source)
        if gaps.ok and gaps.data is not None:
            out["coverage_report"] = gaps.data
            out["log"].append(
                f"audit/snapshot: line coverage on {gaps.data.get('total_functions', 0)} "
                f"functions, {gaps.data.get('functions_with_gaps', 0)} with gaps"
            )
        else:
            out["log"].append(
                "audit/snapshot: line coverage unavailable "
                f"({gaps.stderr[:120] or gaps.parse_error})"
            )

        totals = adapters.coverage_totals(root, source)
        if totals.ok and totals.data is not None:
            out["coverage_totals"] = totals.data
            line = totals.data.get("line", {})
            branch = totals.data.get("branch")
            msg = (
                f"audit/snapshot: whole-codebase line {line.get('pct')}% "
                f"({line.get('covered')}/{line.get('executable')} lines)"
            )
            if branch:
                msg += f", branch {branch.get('pct')}% ({branch.get('covered')}/{branch.get('total')})"
            out["log"].append(msg)

        edges = adapters.run_edges(source, test_path=str(test))
        if edges.ok and edges.data is not None:
            out["edge_report"] = edges.data
            out["log"].append(
                f"audit/snapshot: {len(edges.data.get('edges', []))} cross-package edges"
            )

        # function->function call-edge coverage (call-site-covered numerator)
        if config.audit.edge_coverage and source.exists():
            ec = _edges.edge_coverage(root, source)
            out["edge_coverage"] = ec
            if ec.get("pct") is not None:
                out["log"].append(
                    f"audit/snapshot: function-edge coverage {ec['pct']}% "
                    f"({ec['exercised']}/{ec['total']} internal call edges exercised)"
                )
            else:
                out["log"].append(
                    f"audit/snapshot: {ec['total']} internal call edges mapped "
                    "(no coverage data for numerator)"
                )

        bm = adapters.run_branch_map(source)
        if bm.ok and bm.data is not None:
            out["branch_map"] = bm.data

        bd = adapters.run_boundary(source)
        if bd.ok and bd.data is not None:
            out["boundary_report"] = bd.data

        # per-test boundary attribution from dynamic contexts (Phase H): which
        # tests — hand-written OR engine-written — actually execute each boundary
        if config.audit.test_contexts and source.exists():
            ta = _contexts.test_attribution(
                root, source, (out.get("boundary_report") or {}).get("boundaries")
            )
            out["test_attribution"] = ta
            if ta["have_contexts"]:
                executed = sum(1 for b in ta["boundaries"] if b["covering_tests"])
                out["log"].append(
                    f"audit/snapshot: test attribution — {executed}/"
                    f"{len(ta['boundaries'])} boundaries executed by some test "
                    f"({ta['tests_seen']} tests seen)"
                )
            else:
                out["log"].append(
                    "audit/snapshot: no per-test contexts in .coverage "
                    "(attribution unavailable)"
                )

        # failure-path coverage: are boundary except-handlers ever exercised?
        # Both Phase I keys are always written, None when off or nothing was
        # mapped: audit is re-entered and a key left out keeps its old value.
        out["failure_path_report"] = None
        out["boot_report"] = None
        # kept apart from the two reports: a file that could not be read may be
        # the very reason nothing was mapped, and then no report is written
        unread: _skips.Skipped = []
        if config.audit.failure_paths and source.exists():
            fp = _failpaths.failure_path_report(
                root, source, (out.get("boundary_report") or {}).get("boundaries")
            )
            _skips.merge(unread, fp.get("skipped_files"))
            # only when something was mapped -> report + dimension (like boot)
            if fp["total"] or fp["unprotected_total"]:
                out["failure_path_report"] = fp
                if fp["have_coverage"]:
                    out["log"].append(
                        f"audit/snapshot: failure paths {fp['covered']}/{fp['total']} "
                        f"handled boundaries exercised; {fp['unprotected_total']} "
                        "boundaries have no error handling"
                    )
                else:
                    out["log"].append(
                        f"audit/snapshot: {fp['total']} handled boundaries mapped "
                        "(no per-test coverage data for failure paths)"
                    )

        # boot smoke: is the composition root constructed by any test?
        if config.audit.boot_smoke and source.exists():
            br = _boot.boot_report(root, source)
            _skips.merge(unread, br.get("skipped_files"))
            if br["total"]:
                out["boot_report"] = br
                if br["have_coverage"]:
                    out["log"].append(
                        f"audit/snapshot: boot — {br['executed']}/{br['total']} "
                        "app factories executed by tests"
                    )
                else:
                    out["log"].append(
                        f"audit/snapshot: {br['total']} app factories mapped "
                        "(no per-test coverage data)"
                    )

        if test.exists():
            aq = adapters.run_assertion_quality(
                test,
                threshold=thresholds.assertion_score,
                min_assertions=thresholds.assertion_min,
            )
            if aq.data is not None:
                out["assertion_report"] = aq.data

            # mock/fake/in_process/real test tiering (Phase H2): grades the
            # system dimension's covered verdicts by what kind of test covered
            if config.audit.realness:
                rr = _realness.classify_tests(test, root)
                out["realness_report"] = rr
                counts = rr.get("counts", {})
                if counts:
                    summary = ", ".join(f"{n} {t}" for t, n in sorted(counts.items()))
                    out["log"].append(f"audit/snapshot: test realness — {summary}")

            lc = adapters.run_log_contract(source)
            if lc.ok and lc.data is not None:
                out["log_contract_report"] = lc.data

        # every file a scan could not read, named once per stage: a report over
        # part of a project says which part it left out
        skipped: _skips.Skipped = []
        for key in ("edge_coverage", "test_attribution", "realness_report"):
            _skips.merge(skipped, (out.get(key) or {}).get("skipped_files"))
        _skips.merge(skipped, unread)
        out["skipped_inputs"] = skipped
        for item in skipped:
            out["log"].append(
                f"audit/snapshot: skipped {item['path']} "
                f"({item['stage']}: {item['reason']})"
            )
        return out

    def score(state: EngineState) -> dict[str, Any]:
        report = state.get("coverage_report") or {}
        raw_gaps = report.get("gaps", [])
        records: list[CoverageGapRecord] = []
        below_target = 0
        module_worst: dict[str, float] = {}
        critical_modules: set[str] = set()

        for g in raw_gaps:
            is_boundary = bool(g.get("is_boundary"))
            tier = thresholds.tier_for(
                is_boundary=is_boundary, module=g.get("module", "")
            )
            target = thresholds.line_target(tier)
            pct = float(g.get("coverage_pct", 0.0))
            is_below = pct < target
            reason = (
                f"line {pct:.0f}% < {target:.0f}% ({tier})"
                if is_below
                else "uncovered lines in covered function"
            )
            if is_below:
                below_target += 1
            records.append(
                CoverageGapRecord(
                    module=g.get("module", "?"),
                    function_name=g.get("function_name", "?"),
                    line_start=int(g.get("line_start", 0)),
                    line_end=int(g.get("line_end", 0)),
                    coverage_pct=pct,
                    missing_lines=list(g.get("missing_lines", [])),
                    is_boundary=is_boundary,
                    tier=tier,
                    reason=reason,
                )
            )
            mod = g.get("module", "?")
            module_worst[mod] = min(module_worst.get(mod, 100.0), pct)
            if is_boundary and is_below:
                critical_modules.add(mod)

        ranking = [m for m, _ in sorted(module_worst.items(), key=lambda kv: kv[1])]
        gap_report = AuditGapReport(
            priority_ranking=ranking,
            critical_modules=sorted(critical_modules),
            gaps=records,
        )

        # Loop control: targets are "met" when nothing is below its tier target.
        # If there is no line data at all, we cannot drive the loop, so we
        # treat it as met (and the report node will mark the dimension not_run).
        has_line_data = bool(report)
        coverage_met = below_target == 0

        cov_state = CoverageState(
            generated_at=datetime.now(tz=timezone.utc),
            project_root=state["project_root"],
            modules={
                m: ModuleCoverage(
                    module_path=m,
                    criticality_score=1.0 if m in critical_modules else 0.0,
                )
                for m in module_worst
            },
            audit_gap_report=gap_report,
        )
        return {
            "audit_gap_report": gap_report.model_dump(mode="json"),
            "coverage_state": cov_state.model_dump(mode="json"),
            "coverage_met": coverage_met,
            "log": [
                f"audit/score: {len(records)} gaps, {below_target} below target, "
                f"{len(critical_modules)} critical modules, "
                f"targets_met={coverage_met}, line_data={has_line_data}"
            ],
        }

    g = StateGraph(EngineState)
    g.add_node("collect", collect)
    g.add_node("snapshot", snapshot)
    g.add_node("score", score)
    g.add_edge(START, "collect")
    g.add_edge("collect", "snapshot")
    g.add_edge("snapshot", "score")
    g.add_edge("score", END)
    return g.compile()


__all__ = ["build_audit_graph"]
