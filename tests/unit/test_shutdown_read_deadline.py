"""
title: Unit — a silent server cannot block the shutdown scenario before cleanup
kind: tests
layer: n/a
summary: A silent stub server proves the MCP shutdown scenario reaches cleanup through its pipe deadline.
"""

import subprocess
import sys
import threading
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "e2e"))

import test_server_shutdown as shutdown

import live_server

pytestmark = pytest.mark.unit


def test_a_silent_mcp_server_cannot_hold_the_shutdown_probe(tmp_path, monkeypatch):
    server = tmp_path / "action_server.py"
    server.write_text("import time\ntime.sleep(60)\n", encoding="utf-8")
    monkeypatch.setattr(live_server, "load_mcp_config", lambda root: (0.1, {}))
    monkeypatch.setattr(
        live_server,
        "load_e2e_config",
        lambda root: ({}, {"transports": {"available": {"mcp": str(tmp_path)}}}),
    )
    spawn = subprocess.Popen
    children, errors = [], []

    def record(*args, **kwargs):
        child = spawn(*args, **kwargs)
        children.append(child)
        return child

    def probe():
        try:
            shutdown.test_the_mcp_server_exits_zero_on_sigterm_with_its_stdin_open()
        except Exception as exc:  # noqa: BLE001 -- thread boundary: relay the scenario's failure to the asserting thread
            errors.append(exc)

    monkeypatch.setattr(subprocess, "Popen", record)
    worker = threading.Thread(target=probe)
    worker.start()
    try:
        worker.join(timeout=2)
        assert not worker.is_alive(), "silent child blocked before cleanup"
        assert len(errors) == 1 and isinstance(errors[0], TimeoutError)
    finally:
        for child in children:
            shutdown._end_group(child)
        worker.join(timeout=2)
