"""
title: Integration — each transport's requirements.txt lists the packages of its extra
kind: tests
layer: n/a
summary: Holds each transport's requirements.txt equal to the extra in pyproject.toml that installs the same packages. One serves an install outside the project and the other serves the gate.

A transport whose file has no extra fails, because scripts/check_venv.py would never
judge it. Zero files judged fails. The tests of check_venv.py itself stay in the
template.
"""

import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))

import check_venv  # noqa: E402
import config_loader  # noqa: E402

pytestmark = pytest.mark.integration


def _requirement_lines(path):
    return [
        ln.strip()
        for ln in path.read_text(encoding="utf-8").splitlines()
        if ln.strip() and not ln.startswith("#")
    ]


def _findings(root, transports, extras):
    """(transports judged, faults) over each requirements.txt under *root*."""
    judged, faults = 0, []
    for name, directory in sorted(transports["available"].items()):
        path = root / directory / "requirements.txt"
        if not path.is_file():
            continue
        judged += 1
        shown = "%s/requirements.txt" % directory
        extra = transports["extras"].get(name)
        if not extra:
            faults.append(
                "%s: transports.extras names no extra for `%s`" % (shown, name)
            )
        elif sorted(extras[extra]) != sorted(_requirement_lines(path)):
            faults.append(
                "%s: its packages differ from pyproject.toml extra `%s`; make the "
                "two lists equal" % (shown, extra)
            )
    return judged, faults


def test_every_transport_with_a_requirements_file_names_an_equal_extra():
    project = check_venv.read_project(str(_ROOT))
    judged, faults = _findings(
        _ROOT,
        config_loader.read(str(_ROOT))["transports"],
        project["optional-dependencies"],
    )
    assert judged, "no transport directory holds a requirements.txt -- zero items"
    assert not faults, "\n".join(faults)


@pytest.mark.parametrize(
    "extras, listed, fault",
    [
        ({"rest": "transport"}, "fastapi\n# note\n", None),
        ({"rest": "transport"}, "fastapi\nflask\n", "differ"),
        ({}, "fastapi\n", "names no extra"),
    ],
)
def test_a_drifted_or_unnamed_list_is_one_fault(tmp_path, extras, listed, fault):
    (tmp_path / "api").mkdir()
    (tmp_path / "api/requirements.txt").write_text(listed, encoding="utf-8")
    transports = {"available": {"rest": "api", "none": "gone"}, "extras": extras}
    judged, faults = _findings(tmp_path, transports, {"transport": ["fastapi"]})
    assert judged == 1
    assert len(faults) == (fault is not None), faults
    assert fault is None or fault in faults[0]
