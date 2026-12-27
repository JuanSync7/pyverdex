"""
title: Realness data — the libraries and fixtures that replace a dependency
summary: The tables that say which libraries, class names and pytest fixtures replace a real dependency, and how strongly. tests/realness.py reads them to judge whether an end-to-end test drives the real thing.

An import is matched by its longest dotted prefix, so `unittest.mock.patch` is a mock
and `unittest.TestCase` is nothing. A fixture mapped to None is a control such as
`tmp_path`, which never lowers a test's tier. Anything absent from every table adds
nothing. The tables come from pyverdex's static realness classifier.
"""

from typing import Dict, Optional

__all__ = ["LIBRARIES", "NAMES", "PLUGIN_FIXTURES", "RANKS"]

# Lowest first: a test's tier is the lowest among its signals.
RANKS: Dict[str, int] = {"mock": 0, "fake": 1, "in_process": 2, "real": 3}

LIBRARIES: Dict[str, str] = {
    "aioresponses": "mock",
    "django.test": "in_process",
    "docker": "real",
    "fakeredis": "fake",
    "fastapi.testclient": "in_process",
    "flask.testing": "in_process",
    "httpretty": "mock",
    "mock": "mock",
    "mongomock": "fake",
    "moto": "fake",
    "pyfakefs": "fake",
    "pytest_mock": "mock",
    "requests_mock": "mock",
    "respx": "mock",
    "responses": "mock",
    "starlette.testclient": "in_process",
    "testcontainers": "real",
    "unittest.mock": "mock",
    "vcr": "mock",
}

NAMES: Dict[str, str] = {
    "ASGITransport": "in_process",
    "TestClient": "in_process",
}

# None is listed, not left out, so a reader sees the control signals were
# judged neutral rather than forgotten.
PLUGIN_FIXTURES: Dict[str, Optional[str]] = {
    "caplog": None,
    "capfd": None,
    "capfdbinary": None,
    "capsys": None,
    "freezer": None,
    "httpx_mock": "mock",
    "mocker": "mock",
    "monkeypatch": "mock",
    "recwarn": None,
    "request": None,
    "requests_mock": "mock",
    "responses": "mock",
    "time_machine": None,
    "tmp_path": None,
    "tmp_path_factory": None,
    "tmpdir": None,
}
