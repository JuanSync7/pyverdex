"""
title: Integration — every CI adapter runs exactly config/project.json ci_pipeline.steps, in order
kind: tests
layer: n/a
summary: Fails a CI file (GitHub or GitLab) that does not run exactly the steps in config/project.json `ci_pipeline.steps`, in order. It also checks that every workflow limits its permissions and pins external actions.

tests/ci_adapters.py holds the rules and says what a project may change. In a project,
the `ci_pipeline` answer in .copier-answers.yml picks which files are judged. The cases
that plant each fault are in test_ci_pipeline_gate_proof.py, which stays in the
template.
"""

from pathlib import Path

import pytest

import ci_adapters

_ROOT = Path(__file__).resolve().parents[2]

pytestmark = pytest.mark.integration


def test_every_adapter_present_runs_the_configured_steps_in_order():
    faults = ci_adapters.parity_faults(_ROOT)
    assert faults == [], "\n".join(faults)


def test_every_workflow_limits_permissions_and_pins_external_actions() -> None:
    faults = ci_adapters.workflow_faults(_ROOT)
    assert faults == [], "\n".join(faults)


def test_the_gitlab_rule_reads_the_same_in_the_module_and_both_docs():
    """The rule is stated once in each of three places, in the same words,
    and names every key of the module's closed vocabularies."""
    words = " ".join(ci_adapters.__doc__.split())
    start = words.index("The GitLab judge guards whether")
    rule = words[start : words.index('equals `"0"`.', start) + len('equals `"0"`.')]
    for doc in ("docs/reference/features.md", "docs/guides/deterministic-checks.md"):
        assert rule in " ".join((_ROOT / doc).read_text("utf-8").split()), doc
    for key in ci_adapters.GITLAB_GLOBAL_KEYS | ci_adapters.GITLAB_PLACEMENT_KEYS:
        assert "`%s`" % key in rule, key
