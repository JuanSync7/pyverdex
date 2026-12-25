"""
title: Unit — structure-check export reader grammar
summary: The export reader refuses a second occurrence of __all__ at any depth instead of presenting a partial export list to check_E.
"""

import ast
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))

import check_structure as cs  # noqa: E402

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "tail",
    [
        "if True:\n    __all__.extend(['undocumented'])\n",
        "def f():\n    __all__.clear()\n",
        "__all__ = ['second']\n",
        "exports = __all__\n",
    ],
)
def test_export_reader_refuses_all_with_another_occurrence(tail):
    tree = ast.parse("__all__ = ['first']\n" + tail)
    assert cs._exported_names(tree) == []


def test_export_reader_accepts_one_plain_assignment():
    assert cs._exported_names(ast.parse("__all__ = ['first', 'second']")) == [
        "first",
        "second",
    ]
