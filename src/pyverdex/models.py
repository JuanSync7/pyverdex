"""
title: Cross-stage data models
summary: Pydantic contracts for engine artifacts passed between stages and for the unified multi-dimensional coverage report.

Cross-stage pydantic contracts for the pyverdex verification engine.

Two groups of models live here:

1. **Engine artifacts** ported from the juansync-synapse ``test-evaluate``
   schema (the source-of-truth cross-skill shapes): ``CoverageState``,
   ``AuditGapReport``, ``IntegrationStrategy`` and friends. These flow between
   LangGraph subgraphs as the hand-off payloads.
2. **Unified coverage** models — the merged, multi-dimensional view
   (line + branch + edge/call-graph + mutation + assertion-quality) that the
   ``report`` node emits. This is the "proper test coverage" output the tool
   exists to produce.

Per-tool output schemas (LintReport, CoverageReport, EdgeCoverageReport, …)
remain alongside each vendored tool under ``tools/vendored/<tool>/schemas.py``
and are imported directly by the adapters.
"""

from __future__ import annotations

from datetime import datetime
from enum import Enum
from typing import Any, Optional

from pydantic import BaseModel, ConfigDict, Field

# ---------------------------------------------------------------------------
# Engine artifact enums (fixed vocabularies)
# ---------------------------------------------------------------------------


class BoundaryTier(str, Enum):
    """How a function is exposed as a boundary: runtime, logical or internal."""

    runtime = "runtime"
    logical = "logical"
    internal = "internal"


class BoundaryCategory(str, Enum):
    """The kind of external system a boundary talks to: db, api, queue, file or cli."""

    db = "db"
    api = "api"
    queue = "queue"
    file = "file"
    cli = "cli"


class LifecyclePattern(str, Enum):
    """How a real-service test sets up and tears down its dependency, such as transaction rollback, vcrpy or tmp_path."""

    transaction_rollback = "transaction-rollback"
    schema_per_test = "schema-per-test"
    vcrpy = "vcrpy"
    ephemeral_container = "ephemeral-container"
    workflow_environment = "workflow-environment"
    celery_test_harness = "celery-test-harness"
    tmp_path = "tmp_path"
    real_fs = "real-fs"
    subprocess_capture = "subprocess-capture"


class ExclusionReason(str, Enum):
    """Why a mock-replacement candidate was left out of the integration plan."""

    low_marginal_gain = "low-marginal-gain"
    low_failure_mode_risk = "low-failure-mode-risk"
    cost_exceeds_budget = "cost-exceeds-budget"
    over_mocking_warning = "over_mocking_warning"
    wrapper_coupling = "wrapper-coupling"
    already_covered = "already-covered"
    unsupported_category = "unsupported-category"


class TestLevel(str, Enum):
    """The *kind* of test a stage produces (orthogonal to coverage tiers).

    - ``smoke``: does the codebase import and does the existing suite pass
      (the ``audit`` import-sweep + suite-run; no test authoring).
    - ``unit``: an in-process test for one function's gap (``generate``).
    - ``integration``: a real-service test for a boundary seam (``integrate``).
    - ``e2e``: reserved end-to-end level (no dedicated harness yet; ``--level
      e2e`` currently runs the integration pipeline — see ADR 0002).
    """

    __test__ = False  # the ``Test`` prefix would otherwise trip pytest collection

    smoke = "smoke"
    unit = "unit"
    integration = "integration"
    e2e = "e2e"


# ---------------------------------------------------------------------------
# IntegrationStrategy and supporting models (test-evaluate output)
# ---------------------------------------------------------------------------


class BoundarySummary(BaseModel):
    """Counts and name lists of the runtime, logical and internal boundary functions found."""

    model_config = ConfigDict(extra="forbid")

    runtime_count: int = Field(default=0, ge=0)
    logical_count: int = Field(default=0, ge=0)
    internal_count: int = Field(default=0, ge=0)
    runtime_list: list[str] = Field(default_factory=list)
    logical_list: list[str] = Field(default_factory=list)
    internal_list: list[str] = Field(default_factory=list)


class ReplacementCandidate(BaseModel):
    """A ranked mock that a real-service test could replace, with its boundary function, tier, category and risk."""

    model_config = ConfigDict(extra="forbid")

    rank: int = Field(ge=1)
    mock_target: str
    boundary_fn: str
    tier: BoundaryTier
    category: BoundaryCategory
    risk: int = Field(ge=1, le=5)
    tier_weight: int = Field(ge=0, le=3)
    risk_weight: int = Field(ge=1, le=5)
    gap: float = Field(ge=0.0, le=1.0)
    score: float = Field(ge=0.0)
    pattern: LifecyclePattern
    pattern_rationale: str
    lifecycle_notes: Optional[str] = None


class ExcludedCandidate(BaseModel):
    """A candidate left out of the plan, with the reason it was excluded."""

    model_config = ConfigDict(extra="forbid")

    candidate: str
    exclusion_reason: ExclusionReason


class OverMockingWarning(BaseModel):
    """A test that mocks an internal function, naming the mock target, the test file and the function."""

    model_config = ConfigDict(extra="forbid")

    mock_target: str
    test_file: str
    internal_fn: str


class IntegrationStrategy(BaseModel):
    """Per-module integration strategy emitted by the ``evaluate`` subgraph."""

    model_config = ConfigDict(extra="forbid")

    module_path: str
    module_category: BoundaryCategory
    evaluate_run_id: str
    source_hash: str
    timestamp: datetime
    boundary_summary: BoundarySummary
    candidates_recommended: list[ReplacementCandidate] = Field(default_factory=list)
    candidates_excluded: list[ExcludedCandidate] = Field(default_factory=list)
    over_mocking_warnings: list[OverMockingWarning] = Field(default_factory=list)
    out_of_scope_libs: list[str] = Field(default_factory=list)
    already_real_modules: list[str] = Field(default_factory=list)


# ---------------------------------------------------------------------------
# CoverageState + AuditGapReport (shared cross-stage state)
# ---------------------------------------------------------------------------


class ModuleCoverage(BaseModel):
    """Per-module integration-test status: whether mocked or real integration tests exist, its criticality and source hash."""

    model_config = ConfigDict(extra="forbid")

    module_path: str
    has_mocked_integration_tests: bool = False
    has_real_integration_tests: bool = False
    criticality_score: float = Field(default=0.0, ge=0.0)
    source_hash: Optional[str] = None
    integration_strategy_path: Optional[str] = None
    boundary_classification: Optional[BoundarySummary] = None
    evaluate_run_id: Optional[str] = None


class CoverageGapRecord(BaseModel):
    """One actionable gap fed into the ``generate`` subgraph."""

    model_config = ConfigDict(extra="forbid")

    module: str
    function_name: str
    line_start: int
    line_end: int
    coverage_pct: float = Field(ge=0.0, le=100.0)
    missing_lines: list[int] = Field(default_factory=list)
    is_boundary: bool = False
    tier: str = "standard"  # critical | standard | cold
    reason: str = ""  # why this is a gap (below-target line / uncovered branch / …)


class AuditGapReport(BaseModel):
    """Gap report emitted by the ``audit`` subgraph; consumed by generate/evaluate."""

    model_config = ConfigDict(extra="forbid")

    priority_ranking: list[str] = Field(default_factory=list)
    critical_modules: list[str] = Field(default_factory=list)
    gaps: list[CoverageGapRecord] = Field(default_factory=list)


class CoverageState(BaseModel):
    """Engine-wide coverage state persisted at COVERAGE_STATE.yaml."""

    model_config = ConfigDict(extra="forbid")

    schema_version: str = "1"
    generated_at: datetime
    project_root: str
    modules: dict[str, ModuleCoverage] = Field(default_factory=dict)
    audit_gap_report: Optional[AuditGapReport] = None
    last_evaluate_run_id: Optional[str] = None


# ---------------------------------------------------------------------------
# Unified multi-dimensional coverage report (the report node's output)
# ---------------------------------------------------------------------------


class DimensionStatus(str, Enum):
    """Verdict of one coverage dimension: pass, warn, fail, not_run or unknown."""

    passed = "pass"
    warn = "warn"
    failed = "fail"
    not_run = "not_run"
    unknown = "unknown"


class FunctionCoverage(BaseModel):
    """All coverage dimensions for a single function, merged into one record."""

    module: str
    function_name: str
    line_start: int = 0
    line_end: int = 0
    tier: str = "standard"  # critical | standard | cold
    is_boundary: bool = False

    # line dimension (coverage.py via coverage_analyzer)
    line_coverage_pct: Optional[float] = None
    missing_lines: list[int] = Field(default_factory=list)

    # branch dimension (branch_mapper — structural enumeration)
    branch_count: Optional[int] = None

    # mutation dimension (mutation_runner — on-demand, may be None)
    mutation_kill_rate: Optional[float] = None
    mutation_survivors: Optional[int] = None

    # the level of the test authored for this function, when one was (unit for
    # generate; boundary/integration tests are counted in the integration dim)
    test_level: Optional[TestLevel] = None

    line_target: Optional[float] = None
    line_status: DimensionStatus = DimensionStatus.not_run


class EdgeRecord(BaseModel):
    """One call edge between modules, with the line of the call site when known."""

    caller_module: str
    callee_module: str
    call_site_line: Optional[int] = None


class TestQualityRecord(BaseModel):
    """Assertion-quality result for one test: its score, assertion count and issues."""

    test_id: str
    score: float
    assertion_count: int = 0
    issues: list[str] = Field(default_factory=list)


class DimensionRollup(BaseModel):
    """Summary of one coverage dimension: name, status, headline and detail."""

    name: str
    status: DimensionStatus
    headline: str
    detail: dict[str, Any] = Field(default_factory=dict)


class SkippedInput(BaseModel):
    """A file a scan could not read: the measurements leave it out."""

    path: str
    stage: str
    reason: str


class UnifiedCoverageReport(BaseModel):
    """The merged, multi-dimensional coverage view — the tool's headline output."""

    project_root: str
    source_root: str
    test_root: str
    generated_at: datetime

    # variables the run added to the allowlisted environment of its child
    # processes (config child_env_passthrough); names only, never values
    env_passthrough: list[str] = Field(default_factory=list)
    # files the audit could not read; empty means every file was read
    skipped_inputs: list[SkippedInput] = Field(default_factory=list)

    functions: list[FunctionCoverage] = Field(default_factory=list)
    edges: list[EdgeRecord] = Field(default_factory=list)
    test_quality: list[TestQualityRecord] = Field(default_factory=list)

    dimensions: list[DimensionRollup] = Field(default_factory=list)

    # headline metrics
    total_functions: int = 0
    functions_with_line_gaps: int = 0
    boundary_gaps: int = 0
    # whole-codebase coverage (coverage.py over the full source tree) — the honest
    # headline number; counts every line/branch including never-imported files.
    whole_line_coverage_pct: Optional[float] = None
    whole_branch_coverage_pct: Optional[float] = None
    covered_lines: Optional[int] = None
    executable_lines: Optional[int] = None
    # legacy: average line % over *gap functions only* — NOT whole-codebase
    # coverage; retained for backward-compatible consumers. Prefer
    # ``whole_line_coverage_pct`` for the real number.
    overall_line_coverage_pct: Optional[float] = None
    cross_package_edges: int = 0
    # function->function call-edge coverage (call-site-covered); pct None when
    # there is no .coverage numerator (edges still mapped as function_edges_total)
    edge_coverage_pct: Optional[float] = None
    function_edges_total: int = 0
    # None (not 0) when there is no .coverage numerator — distinguishes "no data"
    # from "zero edges exercised"
    function_edges_exercised: Optional[int] = None
    mutation_kill_rate: Optional[float] = None
    weak_tests: int = 0
    # real-service integration tests written by the integrate apply path
    integration_tests_written: int = 0
    integration_tests_passed: int = 0
    # system coverage: detected external boundaries exercised by an asserting
    # test — ANY test via per-test coverage contexts, engine-written tests via
    # the integrate gate (pct None when no boundaries were detected / boundary
    # stage not run). "executed_only" = some test ran the boundary's lines but
    # none made a meaningful assertion (execution is not verification).
    boundary_coverage_pct: Optional[float] = None
    boundaries_total: int = 0
    boundaries_covered: int = 0
    boundaries_executed_only: int = 0
    # realness grading of covered boundaries (Phase H2): real_covered = best
    # covering test tier in {in_process, real} or unreplaced-deps (unknown);
    # mock_only = only ever covered against a replaced dependency. pct None
    # when the classifier or contexts were unavailable (never fake zeros).
    boundaries_real_covered: int = 0
    boundaries_mock_only: int = 0
    boundary_realness_pct: Optional[float] = None
    # failure-path coverage (Phase I): handled boundaries whose except-handler
    # bodies executed under some test; unprotected = boundaries with NO error
    # handling at all (excluded from the ratio, surfaced as a worklist).
    # pct None when unmeasured (no .coverage) — mapped is not measured.
    failure_path_coverage_pct: Optional[float] = None
    failure_paths_total: int = 0
    # None = not measured (unknown), never a fake zero
    failure_paths_covered: Optional[int] = None
    # handled boundaries with no line a test run can prove; the percentage
    # is over failure_paths_total minus this
    failure_paths_unmeasurable: Optional[int] = None
    boundaries_unprotected: int = 0
    # boot smoke (Phase I): composition-root factories executed by any test.
    # executed None (not 0) when there is no coverage data.
    app_factories_total: int = 0
    app_factories_executed: Optional[int] = None
    # log-path coverage (fraction of branch nodes that emit a log) — surfaced from
    # the log_contract_validator report; None when that report is absent
    log_path_coverage_pct: Optional[float] = None
    # count of authored/proposed tests by TestLevel value ("unit"/"integration"/…)
    tests_by_level: dict[str, int] = Field(default_factory=dict)
    # smoke import-sweep: source modules that import cleanly / total (None if not run)
    smoke_modules_imported: Optional[int] = None
    smoke_modules_total: Optional[int] = None

    overall_status: DimensionStatus = DimensionStatus.unknown


__all__ = [
    "SkippedInput",
    "BoundaryTier",
    "BoundaryCategory",
    "LifecyclePattern",
    "ExclusionReason",
    "TestLevel",
    "BoundarySummary",
    "ReplacementCandidate",
    "ExcludedCandidate",
    "OverMockingWarning",
    "IntegrationStrategy",
    "ModuleCoverage",
    "CoverageGapRecord",
    "AuditGapReport",
    "CoverageState",
    "DimensionStatus",
    "FunctionCoverage",
    "EdgeRecord",
    "TestQualityRecord",
    "DimensionRollup",
    "UnifiedCoverageReport",
]
