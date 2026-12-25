"""
title: Engine state
summary: Defines the LangGraph state as a partial-update TypedDict whose log and errors accumulate and whose other keys are last-write-wins.

The LangGraph engine state.

A ``TypedDict`` (total=False) so every node returns a partial update that
LangGraph merges in. ``log`` and ``errors`` accumulate across nodes via an
``operator.add`` reducer; every other key is last-write-wins.

Payloads (lint report, coverage report, gap report, …) are stored as plain
dicts — the JSON the tools emit or the ``model_dump()`` of an engine model —
so the whole state stays JSON/checkpoint serialisable.
"""

from __future__ import annotations

from typing import Annotated, Any, Optional, TypedDict

from langgraph.graph.state import CompiledStateGraph


def _accumulate(left: list[str], right: list[str]) -> list[str]:
    """Reducer for log/errors that is safe across nested subgraphs.

    A plain ``operator.add`` double-counts here: a compiled subgraph shares
    these channels, so it returns the *cumulative* list (inherited + its own
    additions), which the parent would then add again. This reducer detects
    that case — when ``right`` already starts with ``left`` it is a cumulative
    subgraph output (take it as-is); otherwise ``right`` is a plain node delta
    (append it).
    """
    left = left or []
    right = right or []
    if right[: len(left)] == left:
        return list(right)
    return [*left, *right]


class EngineState(TypedDict, total=False):
    # --- inputs / context -------------------------------------------------
    """State passed between engine nodes: project paths, per-stage report payloads as plain dicts, loop bookkeeping, and the accumulating log and errors."""

    project_root: str
    source_root: str
    test_root: str

    # --- per-stage artifacts (dicts) -------------------------------------
    lint_report: dict[str, Any]
    fix_report: dict[str, Any]
    coverage_report: dict[str, Any]  # CoverageReport (line gaps)
    coverage_totals: dict[str, Any]  # whole-codebase line/branch totals (coverage.py)
    edge_report: dict[str, Any]  # EdgeCoverageReport (cross-package module edges)
    edge_coverage: dict[str, Any]  # function->function call-edge coverage (Phase F)
    branch_map: dict[str, Any]
    boundary_report: dict[str, Any]
    test_attribution: dict[
        str, Any
    ]  # per-test boundary attribution via contexts (Phase H)
    realness_report: dict[
        str, Any
    ]  # per-test mock/fake/in_process/real tiers (Phase H2)
    # files the last audit could not read: {path, stage, reason} each
    skipped_inputs: list[dict[str, str]]
    failure_path_report: Optional[
        dict[str, Any]
    ]  # boundary except-handler coverage (Phase I)
    boot_report: Optional[
        dict[str, Any]
    ]  # app-factory executed-by-test signal (Phase I)
    assertion_report: dict[str, Any]
    log_contract_report: dict[str, Any]
    smoke_report: dict[str, Any]  # import-sweep health {total, imported, failures}
    audit_gap_report: dict[str, Any]  # AuditGapReport
    coverage_state: dict[str, Any]  # CoverageState
    integration_strategies: list[dict[str, Any]]
    generated: list[dict[str, Any]]  # finalized per-gap generation results
    gen_pending: list[dict[str, Any]]  # this cycle's authored-but-not-applied tests
    int_pending: list[dict[str, Any]]  # integrate's drafted-but-not-applied proposals
    gen_handled: list[str]  # "module::fn" already authored (don't re-author in loop)

    # --- unified output ---------------------------------------------------
    unified_coverage: dict[str, Any]  # UnifiedCoverageReport
    report_path: Optional[str]

    # --- loop / control ---------------------------------------------------
    cycle: int  # audit→generate loop counter
    coverage_met: bool  # set by audit when targets satisfied
    loop_exhausted: bool  # set by generate when it has no further work this run
    pending_gate: Optional[dict[str, Any]]  # interrupt payload awaiting approval
    approvals: dict[str, Any]  # stage -> decision

    # --- accumulators -----------------------------------------------------
    log: Annotated[list[str], _accumulate]
    errors: Annotated[list[str], _accumulate]


__all__ = ["EngineState"]


# What every stage builder and the engine builder return: a compiled graph whose
# state, input and output are all EngineState, with no run context.
EngineGraph = CompiledStateGraph[EngineState, None, EngineState, EngineState]
