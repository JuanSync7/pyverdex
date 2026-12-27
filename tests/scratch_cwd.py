"""
title: scratch_cwd — run a test file's tests from a scratch working folder
summary: An autouse fixture a test file takes by importing it, so its tests run from their own temporary folder. Tests that read coverage data need it to pass the isolation guard.
"""

# Coverage opens its data file by a `file:` name. The isolation guard cannot
# see that the name is a URI, so it also reads it as a file in the working
# folder; from the checkout that is outside scratch and the test is refused.
# From the test's own temporary folder both readings are in scratch.

import pytest

__all__ = ["scratch_cwd"]


@pytest.fixture(autouse=True)
def scratch_cwd(tmp_path, monkeypatch):
    """The working folder of each test in the importing file is its tmp_path."""
    monkeypatch.chdir(tmp_path)
