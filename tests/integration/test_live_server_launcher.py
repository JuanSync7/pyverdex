"""
title: Integration — the live-server launcher starts its child as python -m would
kind: tests
layer: n/a
summary: The e2e harness launcher (tests/live_server.py), driven with a stub `uvicorn` module in a temporary project instead of a real server, so neither case is end-to-end evidence. The child stays alive and answers after the thread that launched it has ended, and it sees the module search path, arguments and imported modules that `python -m uvicorn` gives it. tests/e2e/test_server_shutdown.py drives the same harness with real servers.
"""

import json
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "tests"))
sys.path.insert(0, str(_ROOT))

from scripts.child_env import build_child_env  # noqa: E402

import live_server  # noqa: E402
import process_state  # noqa: E402

pytestmark = pytest.mark.integration


def test_a_child_outlives_its_launching_thread(tmp_path, monkeypatch):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "project.json").write_text(
        json.dumps(live_server.config_loader.read(str(_ROOT))), encoding="utf-8"
    )
    ready, request, answer = (
        tmp_path / name for name in ("ready", "request", "answer")
    )
    (tmp_path / "uvicorn.py").write_text(
        "import os, time\nwith open(%r, 'w'): pass\n"
        "while not os.path.exists(%r): time.sleep(0.01)\n"
        "with open(%r, 'w'): pass\ntime.sleep(60)\n"
        % (str(ready), str(request), str(answer)),
        encoding="utf-8",
    )
    config = live_server.load_server_config(str(_ROOT))

    def wait_ready(proc, *args):
        deadline = time.monotonic() + config["ready_timeout_s"]
        while not ready.exists():
            assert proc.poll() is None
            assert time.monotonic() < deadline
            time.sleep(config["probe_interval_s"])

    monkeypatch.setattr(live_server, "free_port", lambda host: 0)
    monkeypatch.setattr(live_server, "_wait_ready", wait_ready)
    context = live_server.live_server(str(tmp_path), str(tmp_path))
    with ThreadPoolExecutor(max_workers=1) as pool:
        server = pool.submit(context.__enter__).result(
            timeout=config["ready_timeout_s"]
        )
    try:
        # Executor shutdown joins the OS thread; ask for a reply afterwards,
        # so a signal pending delivery cannot look like a surviving server.
        request.touch()
        deadline = time.monotonic() + config["ready_timeout_s"]
        while not answer.exists():
            assert process_state.alive(server.pid)
            assert time.monotonic() < deadline
            time.sleep(config["probe_interval_s"])
    finally:
        context.__exit__(None, None, None)


def test_the_launcher_preserves_module_search_and_import_state(tmp_path, monkeypatch):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "project.json").write_text(
        json.dumps(live_server.config_loader.read(str(_ROOT))), encoding="utf-8"
    )
    record = tmp_path / "imports.json"
    (tmp_path / "uvicorn.py").write_text(
        "import sys, json\n"
        "with open(%r, 'w') as stream:\n"
        "    json.dump({'path': sys.path, 'argv': sys.argv, 'modules': {name: getattr(module, '__file__', None) "
        "for name, module in sys.modules.copy().items()}}, stream)\n" % str(record),
        encoding="utf-8",
    )
    config = live_server.load_server_config(str(_ROOT))
    timeout = config["ready_timeout_s"]
    args = [
        "unused:app",
        "--app-dir",
        str(tmp_path),
        "--host",
        config["host"],
        "--port",
        "0",
    ]
    subprocess.run(
        [sys.executable, "-m", "uvicorn", *args],
        cwd=str(tmp_path),
        env=build_child_env(root=str(_ROOT)),
        check=True,
        timeout=timeout,
    )
    expected = json.loads(record.read_text(encoding="utf-8"))
    record.write_text("null", encoding="utf-8")

    def wait_ready(proc, *args):
        assert proc.wait(timeout=timeout) == 0

    monkeypatch.setattr(live_server, "free_port", lambda host: 0)
    monkeypatch.setattr(live_server, "_wait_ready", wait_ready)
    with live_server.live_server(str(tmp_path), str(tmp_path), app="unused:app"):
        actual = json.loads(record.read_text(encoding="utf-8"))
    assert actual["path"] == expected["path"]
    assert actual["argv"] == expected["argv"]
    assert actual["modules"] == expected["modules"], {
        "extra": sorted(set(actual["modules"]) - set(expected["modules"])),
        "missing": sorted(set(expected["modules"]) - set(actual["modules"])),
        "different": sorted(
            name
            for name in set(actual["modules"]) & set(expected["modules"])
            if actual["modules"][name] != expected["modules"][name]
        ),
    }
