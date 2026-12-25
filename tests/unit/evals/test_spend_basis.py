"""
title: Unit — adapter spend declarations and measured eval usage
kind: tests
layer: n/a
summary: The loader defaults an undeclared adapter's spend basis to unknown, accepts exactly billed, notional and unknown per adapter, and refuses other values even for an unused adapter. Reports name the basis and call count, state that spend and tokens were not measured, and contain no invented amounts.
"""

import json
from collections.abc import Mapping
from pathlib import Path

import pytest
from evals import ConfigError, EvalConfig, Report, parse_config, render

pytestmark = pytest.mark.unit
_ROOT = Path(__file__).resolve().parents[3]


def _config(bases: object = None, *, declared: bool = True) -> EvalConfig:
    block: dict[str, object] = {
        "case_schema": "config/evals/eval-case.schema.json",
        "report_schema": "config/evals/eval-report.schema.json",
        "dataset_dir": "evals/datasets",
        "report_dir": ".evidence/evals",
        "threshold": 1.0,
        "live": {"model": "adapter-a", "max_calls": 3, "model_options": {}},
    }
    if declared:
        block["spend_basis"] = bases
    return parse_config(
        {"evals": block},
        lambda _rel: {"properties": {"schema_version": {"const": 1}}},
    )


@pytest.mark.parametrize("basis", ["billed", "notional", "unknown"])
def test_spend_basis_is_declared_per_adapter(basis: str) -> None:
    cfg = _config({"adapter-a": basis, "adapter-b": "unknown"})
    assert cfg.live_spend_basis == basis


def test_the_report_schema_lists_the_bases_the_config_accepts() -> None:
    schema = json.loads(
        (_ROOT / "config/evals/eval-report.schema.json").read_text(encoding="utf-8")
    )
    assert schema["properties"]["spend_basis"]["enum"] == [
        "billed",
        "notional",
        "unknown",
    ]


def test_an_undeclared_adapter_has_unknown_spend_basis() -> None:
    assert _config(declared=False).live_spend_basis == "unknown"
    assert _config({"adapter-b": "billed"}).live_spend_basis == "unknown"
    assert _config({}).live_spend_basis == "unknown"


@pytest.mark.parametrize("adapter", ["adapter-a", "unused-adapter"])
@pytest.mark.parametrize("value", ["estimated", "BILLED", "", None, 1, [], {}])
def test_spend_basis_outside_the_vocabulary_is_a_config_refusal(
    adapter: str, value: object
) -> None:
    with pytest.raises(ConfigError, match="evals.spend_basis") as refused:
        _config({adapter: value})
    assert refused.value.in_config


@pytest.mark.parametrize(
    "bases", [None, "billed", [], 1, {"": "billed"}, {"*": "billed"}]
)
def test_spend_basis_requires_an_adapter_mapping(bases: object) -> None:
    with pytest.raises(ConfigError, match="evals.spend_basis"):
        _config(bases)


@pytest.mark.parametrize("basis", ["billed", "notional", "unknown"])
def test_report_records_basis_and_calls_without_inventing_amounts(basis: str) -> None:
    report = Report(
        schema="config/evals/eval-report.schema.json",
        schema_version=1,
        mode="live",
        model="adapter-a",
        threshold=1.0,
        calls=3,
        result="pass",
        reasons=[],
        detail=None,
        spend_basis=basis,
    )
    rendered = render(report)
    data: Mapping[str, object] = json.loads(rendered)
    assert data["spend_basis"] == basis
    assert data["calls"] == 3
    assert rendered == render(report)
    assert (
        not {"spend", "cost", "tokens", "input_tokens", "output_tokens"} & data.keys()
    )


def test_report_defaults_to_unknown_basis() -> None:
    report = Report("schema.json", 1, "replay", None, 1.0, 0, "pass", [], None)
    assert json.loads(render(report))["spend_basis"] == "unknown"
