"""
title: Interpreter floor parsing
summary: The shared version guard uses the highest lower bound, independently of clause order, and ignores upper bounds and exclusions.
"""

import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))

from check_python_version import required_min

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    ("requirement", "floor"),
    [
        ("<4,>=3.10", (3, 10)),
        ("<4.0,>=3.10", (3, 10)),
        (">=3.10,<4", (3, 10)),
        (">=3.10,>=3.12", (3, 12)),
        (">=3.12,>=3.10", (3, 12)),
        ("!=3.13,~=3.11.2", (3, 11)),
        ("~=3.11.2,!=3.13", (3, 11)),
        ("<=4,>3.11", (3, 11)),
        (">3.11,<=4", (3, 11)),
        ("<4,==3.12.*", (3, 12)),
        ("==3.12.*,<4", (3, 12)),
        (">= 3.12, <4", (3, 12)),
        (">=4", (4, 0)),
        (">=3", (3, 10)),
        (">=3.9", (3, 10)),
        (">=3.12.0rc1", (3, 12)),
        (">=3.12.dev0", (3, 12)),
        (">=3.11.0.1", (3, 11)),
        ("<4,>=3.12.0rc1", (3, 12)),
        (">=3.12.dev0,<4", (3, 12)),
        ("<4", (3, 10)),
        ("!=3.12", (3, 10)),
        ("", (3, 10)),
    ],
)
def test_highest_lower_bound(tmp_path, requirement, floor):
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nrequires-python = "%s"\n' % requirement, encoding="utf-8"
    )
    assert required_min(str(tmp_path)) == floor


def test_missing_metadata_uses_the_template_floor(tmp_path):
    assert required_min(str(tmp_path)) == (3, 10)


@pytest.mark.parametrize("part", ["major", "minor"])
def test_overlong_floor_is_unreadable(tmp_path, part):
    from optional_import import required_min as declared_min

    version = "9" * 5000 + ".1" if part == "major" else "3." + "9" * 5000
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nrequires-python = ">=' + version + '"\n', encoding="utf-8"
    )
    assert declared_min(str(tmp_path)) is None
    assert required_min(str(tmp_path)) == (3, 10)
