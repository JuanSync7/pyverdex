"""
title: Unit — generic-solution advisor literal collection
kind: tests
layer: n/a
summary: Assertion operands that are expressions contribute no literal answer keys; supported literal values are collected through the Python AST.
"""

import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))

import check_generic as cg  # noqa: E402

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("parent", ["ordinary", "data", "fixtures"])
def test_data_classification_depends_only_on_the_checkout(
    tmp_path, monkeypatch, parent
):
    root = tmp_path / parent / "checkout"
    monkeypatch.setattr(cg, "ROOT", str(root))

    assert not cg._is_data_module(str(root / "src" / "logic.py"))
    assert cg._is_data_module(str(root / "src" / "data" / "values.py"))
    assert cg._is_data_module(str(root / "src" / "fixtures" / "values.py"))
    assert cg._is_data_module(str(root / "src" / "values_data.py"))


@pytest.mark.parametrize(
    "source",
    [
        "assert actual == expected\n",
        "assert actual.value == expected[0]\n",
        "self.assertEqual(actual(), expected)\n",
    ],
)
def test_nonliteral_assertion_operands_are_not_answer_keys(tmp_path, source):
    (tmp_path / "test_example.py").write_text(source, encoding="utf-8")

    assert cg.collect_expected(str(tmp_path)) == {}


@pytest.mark.parametrize(
    "expression, expected",
    [
        ('"answer/key-42"', {"answer/key-42"}),
        ("42", {42}),
        ("4.25", {4.25}),
        ("True", set()),
        ("None", set()),
        ("b'bytes'", set()),
        ("...", set()),
        ("2j", set()),
    ],
)
def test_assertions_collect_only_supported_literals(
    tmp_path, monkeypatch, expression, expected
):
    monkeypatch.setattr(cg, "ROOT", str(tmp_path))
    (tmp_path / "test_example.py").write_text(
        "assert actual == " + expression + "\n", encoding="utf-8"
    )

    assert cg.collect_expected(str(tmp_path)) == {
        value: {"test_example.py:1"} for value in expected
    }
