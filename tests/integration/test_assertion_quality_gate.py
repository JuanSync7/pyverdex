"""
title: Integration — every test function shows it can fail
kind: tests
layer: n/a
summary: Fails a test function that cannot fail: one with no assertion, with an assertion that is always true, or with a handler that swallows the exception. config/project.json `test_quality.assertions` sets the folders, the helper depth and the excused tests.

tests/assertion_quality.py holds the rules, and tests/unit/test_assertion_quality.py
checks each one in a temporary tree. An excuse whose test the gate does not fail is red,
and so is a run that reads no test.
"""

import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "tests"))

import config_loader  # noqa: E402

import assertion_quality as aq  # noqa: E402
import source_tree as st  # noqa: E402

pytestmark = pytest.mark.integration


def test_every_test_function_shows_it_can_fail():
    root = str(_ROOT)
    try:
        policy = aq.policy(root)
    except config_loader.ConfigError as exc:
        raise st.SourceTreeError("; ".join(exc.lines)) from exc
    count, findings = aq.scan(
        root,
        aq.test_files(root, policy.roots),
        policy.roots,
        policy.helper_depth,
        st.import_layers(root)["search_roots"],
        settings=policy,
    )
    failures = aq.verdict(count, findings, policy.exempt, policy.roots)
    assert failures == [], (
        "%d of %d test functions cannot show they fail; assert the observable "
        "result, or give the reason it has none in config/project.json %s:\n%s"
        % (len(failures), count, ".".join(aq.EXEMPT), "\n".join(failures))
    )
