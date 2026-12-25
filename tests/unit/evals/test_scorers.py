"""
title: Unit — eval scorers, the closed registry
kind: tests
layer: n/a
summary: Every scorer in evals.SCORERS has a passing and a failing twin in one table held equal to the registry, so a scorer added without both twins, or a score() that always passes, is red; json_fields compares canonical JSON (true is not 1, 1 is not 1.0) and fails a response that is not a JSON object instead of raising; check_params refuses an unknown key, a missing key, an uncompilable or empty pattern, an empty substring, an expected value with surrounding whitespace or of the wrong type, and an empty field object.
"""

import subprocess
import sys
import time
from pathlib import Path
from typing import Any

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT))

from evals import SCORERS  # noqa: E402
from scripts import config_loader  # noqa: E402

pytestmark = pytest.mark.unit

THREE = "line one\nline two\nline three"
TWO = "line one\nline two"
LINES = r"\A[^\n]+\n[^\n]+\n[^\n]+\Z"

# name -> (passing (response, params), failing (response, params)). The set of
# names is held equal to SCORERS below, so a new scorer needs both twins here.
TWINS = {
    "exact": (("ACK\n", {"expected": "ACK"}), ("ACK.", {"expected": "ACK"})),
    "contains": (
        ("disk full", {"substring": "disk"}),
        ("Disk", {"substring": "disk"}),
    ),
    "regex": ((THREE, {"pattern": LINES}), (TWO, {"pattern": LINES})),
    "json_fields": (
        ('{"severity":"high"}', {"fields": {"severity": "high"}}),
        ('{"severity":"low"}', {"fields": {"severity": "high"}}),
    ),
}


def test_the_twin_table_covers_exactly_the_registry():
    assert set(TWINS) == set(SCORERS)
    for name, scorer in SCORERS.items():
        assert scorer.name == name


@pytest.mark.parametrize("name", sorted(TWINS))
def test_each_scorer_has_a_pass_and_a_fail_twin(name):
    scorer = SCORERS[name]
    (good, good_params), (bad, bad_params) = TWINS[name]
    scorer.check_params(good_params)
    scorer.check_params(bad_params)
    passed, detail = scorer.score(good, good_params)
    assert passed is True, detail
    failed, detail = scorer.score(bad, bad_params)
    assert failed is False, detail
    assert isinstance(detail, str) and detail


def test_regex_searches_so_anchoring_is_the_patterns_job():
    # re.search, not re.fullmatch: a pattern matches anywhere unless the case
    # anchors it, as the shipped three-line case does with \A and \Z.
    scorer = SCORERS["regex"]
    passed, detail = scorer.score("the disk is full", {"pattern": "disk"})
    assert passed is True, detail
    passed, detail = scorer.score("the disk is full", {"pattern": r"\Adisk"})
    assert passed is False, detail


@pytest.mark.parametrize(
    "response, fields, expected",
    [
        ('{"n": true}', {"n": 1}, False),
        ('{"n": 1.0}', {"n": 1}, False),
        ('{"n": 1}', {"n": 1}, True),
        ('{"m": 1}', {"n": 1}, False),
        ("[1]", {"n": 1}, False),
        ("not json", {"n": 1}, False),
        ("", {"n": 1}, False),
        ('{"n": 1, "n": 2}', {"n": 2}, False),
        ('{"n": 1, "extra": "kept"}', {"n": 1}, True),
        ('  {"o": {"b": 1, "a": 2}}\n', {"o": {"a": 2, "b": 1}}, True),
    ],
)
def test_json_fields_is_type_strict_and_fails_non_objects(response, fields, expected):
    passed, detail = SCORERS["json_fields"].score(response, {"fields": fields})
    assert passed is expected, detail


@pytest.mark.parametrize(
    "name, params",
    [
        ("exact", {"expected": "ACK", "flags": "i"}),
        ("exact", {}),
        ("exact", {"expected": " ACK"}),
        ("exact", {"expected": ""}),
        ("exact", {"expected": 1}),
        ("contains", {"substring": ""}),
        ("contains", {"substring": None}),
        ("regex", {"pattern": "("}),
        ("regex", {"pattern": ""}),
        ("json_fields", {"fields": {}}),
        ("json_fields", {"fields": ["severity"]}),
    ],
)
def test_check_params_refuses_bad_params(name, params):
    with pytest.raises(ValueError):
        SCORERS[name].check_params(params)


def test_the_registry_is_read_only():
    with pytest.raises(TypeError):
        SCORERS["always"] = SCORERS["exact"]


def test_regex_timeout_refuses_instead_of_scoring_false(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    run = subprocess.run

    def short_deadline(*args: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        kwargs["timeout"] = 0.2
        return run(*args, **kwargs)

    monkeypatch.setattr(subprocess, "run", short_deadline)
    scorer = SCORERS["regex"]
    params = {"pattern": "(a+)+$"}
    scorer.check_params(params)
    started = time.monotonic()
    with pytest.raises(ValueError, match="regex.pattern.*timeout"):
        scorer.score("a" * 25 + "b", params)
    assert time.monotonic() - started < 5


def test_regex_child_failure_refuses_instead_of_scoring_false(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def broken_child(*args: Any, **kwargs: Any) -> subprocess.CompletedProcess[str]:
        return subprocess.CompletedProcess(args[0], 1, "", "private")

    monkeypatch.setattr(subprocess, "run", broken_child)
    with pytest.raises(ValueError, match="regex.pattern.*nonzero"):
        SCORERS["regex"].score("a response", {"pattern": "response"})


@pytest.mark.parametrize(
    "response",
    [
        '{"n":NaN}',
        '{"n":Infinity}',
        '{"n":-Infinity}',
        '{"n":1,"extra":NaN}',
        '{"n":1,"extra":Infinity}',
        '{"n":1,"extra":-Infinity}',
    ],
)
def test_json_fields_refuses_non_json_constants(response):
    passed, detail = SCORERS["json_fields"].score(response, {"fields": {"n": 1}})
    assert passed is False
    assert "not JSON" in detail


@pytest.mark.parametrize(
    "pattern", ["a{99999999999999999999}", "(" * 1000 + "a" + ")" * 1000]
)
def test_regex_compile_resource_errors_are_parameter_errors(pattern):
    with pytest.raises(ValueError, match="regex.*pattern"):
        SCORERS["regex"].check_params({"pattern": pattern})


@pytest.mark.parametrize("depth", [101, 1000])
def test_json_fields_refuses_excessive_depth(depth):
    response = '{"n":1,"extra":' + "[" * depth + "0" + "]" * depth + "}"
    passed, detail = SCORERS["json_fields"].score(response, {"fields": {"n": 1}})
    assert passed is False
    assert "not JSON" in detail


@pytest.mark.parametrize("extra", [0, 1])
def test_json_fields_depth_limit_includes_the_outer_object(extra):
    depth = config_loader.JSON_MAX_DEPTH - 1 + extra
    response = '{"n":1,"extra":' + "[" * depth + "0" + "]" * depth + "}"
    passed, detail = SCORERS["json_fields"].score(response, {"fields": {"n": 1}})
    assert passed is (extra == 0)
    assert ("not JSON" in detail) is (extra == 1)
