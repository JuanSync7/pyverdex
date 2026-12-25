"""
title: Test helper — a private copy of the example project
kind: tests
layer: n/a
summary: copy_sample copies the tracked files of examples/sample_project into a scratch directory through tests/script_copy.py, and refuses when the list it holds no longer matches the folder on disk. It lives outside conftest.py because tests/integration/test_script_copy.py imports the module that holds a copy by its file name, and importing a second conftest runs its start-up code again.
effect: writes
rerun: fixed-point
rerun_proof: test:tests/integration/test_script_copy.py
"""

from pathlib import Path

import script_copy

REPO = Path(__file__).resolve().parents[1]
SAMPLE = REPO / "examples" / "sample_project"

__all__ = ["copy_sample"]

# What a run leaves in the project it audits; never part of the example.
_SAMPLE_LEFTOVERS = {".coverage", "project", "__pycache__", ".pytest_cache"}


def copy_sample(dest: Path) -> Path:
    """A private copy of the example project's files under *dest*, at their
    repository path. -> the copied project's root. A run writes into the
    project it audits (`.coverage`, the coverage rcfile, `project/`), so a
    test that runs one gets a copy and the tracked tree stays as it was.

    tests/integration/test_script_copy.py reads the list of files as written
    in the call, so it is kept by hand there; a list the tree on disk has
    moved away from is refused."""
    written = script_copy.copy_with_imports(
        dest,
        REPO,
        [
            "examples/sample_project/pytest.ini",
            "examples/sample_project/src/sample/__init__.py",
            "examples/sample_project/src/sample/calc.py",
            "examples/sample_project/tests/test_calc.py",
        ],
    )
    on_disk = sorted(
        path.relative_to(REPO).as_posix()
        for path in SAMPLE.rglob("*")
        if path.is_file()
        and not _SAMPLE_LEFTOVERS.intersection(path.relative_to(SAMPLE).parts)
        and not path.name.startswith(".pyverdex-covrc-")
    )
    assert on_disk == written, (
        "tests/sample_copy.py copy_sample no longer lists the example project: "
        "on disk %s, copied %s" % (on_disk, written)
    )
    return dest / SAMPLE.relative_to(REPO)
