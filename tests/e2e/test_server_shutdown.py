"""
title: E2E — server shutdown and harness parent death
kind: tests
layer: backend
summary: Each server entry point is started as a real process on loopback or its own stdio, sent SIGTERM while it serves, and must exit 0 with its shutdown owner's `<name>: stopping on SIGTERM` line and its memory-cap line on stderr - the REST transport through api/rest_fastapi/serve.py on a port the OS picks, and the MCP action server after one JSON-RPC exchange with its stdin still open. The live-server harness is also driven through startup and serving with a minimal child module: SIGKILL of its runner stops the child even with a second server suspended, and a completed launching thread leaves its server alive and answering. tests/integration/test_live_server_launcher.py covers the launcher itself with a stub server. The gRPC owner has no scenario here, since no gate generates its stubs; tests/unit/api/test_grpc_server.py drives it against a fake server.
"""

import json
import os
import signal
import subprocess
import sys
import tempfile
import time
import urllib.error
from concurrent.futures import ThreadPoolExecutor
from contextlib import suppress
from pathlib import Path

import pytest

import live_server
import optional_deps
import process_state
from child_read import read_child

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT))

from scripts.child_env import build_child_env  # noqa: E402

pytestmark = pytest.mark.e2e


def _end_group(proc):
    """Teardown for a server the scenario failed to stop: a vanished group is
    the expected case."""
    with suppress(ProcessLookupError):  # noqa: DROP002 -- teardown: a process already gone is the end state it wants
        os.killpg(proc.pid, signal.SIGKILL)
    proc.wait()


def _wait_for_probe(proc, url, config, log):
    opener = live_server.loopback_opener()
    deadline = time.monotonic() + config["ready_timeout_s"]
    while time.monotonic() < deadline:
        assert proc.poll() is None, "the server exited early:\n%s" % _read(log)
        try:
            with opener.open(url, timeout=config["request_timeout_s"]) as resp:
                if resp.status == 200:
                    return
        except (urllib.error.URLError, OSError):  # noqa: DROP001 -- not listening yet: keep polling until the deadline
            pass
        time.sleep(config["probe_interval_s"])
    pytest.fail(
        "%s did not answer within %ss:\n%s"
        % (url, config["ready_timeout_s"], _read(log))
    )


def _read(log):
    log.flush()
    log.seek(0)
    return log.read().decode("utf-8", "replace")


@pytest.mark.skipif(os.name != "posix", reason="POSIX pipe and process groups")
@pytest.mark.parametrize(
    "ready, second",
    [(False, False), (True, False), (True, True)],
    ids=["starting", "serving", "second-server"],
)
def test_a_sigkilled_harness_leaves_no_live_server(tmp_path, ready, second):
    config = live_server.load_server_config(str(_ROOT))
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "project.json").write_text(
        json.dumps(live_server.config_loader.read(str(_ROOT))), encoding="utf-8"
    )
    listening = tmp_path / "listening"
    # A module with uvicorn's lifetime but no socket isolates the harness's
    # parent-death contract from web framework startup and network policy.
    (tmp_path / "uvicorn.py").write_text(
        "import time\nfrom pathlib import Path\n"
        "Path(%r).touch()\ntime.sleep(60)\n" % str(listening),
        encoding="utf-8",
    )
    record = tmp_path / "server.json"
    script = (
        "import json, sys, time\n"
        "from pathlib import Path\n"
        "sys.path.insert(0, %r)\n"
        "import live_server\n"
        "live_server.free_port = lambda host: 0\n"
        "def wait_ready(*args):\n"
        "    deadline = time.monotonic() + 10\n"
        "    while not Path(%r).exists():\n"
        "        if time.monotonic() >= deadline: raise RuntimeError('child not ready')\n"
        "        time.sleep(0.01)\n"
        "live_server._wait_ready = wait_ready\n"
        "def record(info):\n"
        "    Path(%r).write_text(json.dumps(info), encoding='utf-8')\n"
        "    time.sleep(60)\n"
        "with live_server.live_server(%r, %r, on_start=%s) as server:\n"
        "    if %r:\n"
        "        with live_server.live_server(%r, %r) as other:\n"
        "            record({'pid': server.pid, 'port': server.port, 'other_pid': other.pid})\n"
        "    else:\n"
        "        record({'pid': server.pid, 'port': server.port})\n"
        % (
            str(_ROOT / "tests"),
            str(listening),
            str(record),
            str(tmp_path),
            str(tmp_path),
            "None" if ready else "record",
            second,
            str(tmp_path),
            str(tmp_path),
        )
    )
    with tempfile.TemporaryFile() as log:
        runner = subprocess.Popen(
            [sys.executable, "-c", script],
            cwd=str(tmp_path),
            env=build_child_env(root=str(_ROOT)),
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        pid = other_pid = None
        try:
            deadline = time.monotonic() + config["ready_timeout_s"]
            while not record.exists():
                assert runner.poll() is None, _read(log)
                assert time.monotonic() < deadline, _read(log)
                time.sleep(config["probe_interval_s"])
            info = json.loads(record.read_text(encoding="utf-8"))
            pid = info["pid"]
            other_pid = info.get("other_pid")
            if other_pid is not None:
                # Freeze the second server so its own parent-death cleanup
                # cannot hide an inherited write end keeping the first alive.
                os.kill(other_pid, signal.SIGSTOP)
            assert process_state.alive(pid), (
                "the child exited before the harness was killed"
            )
            runner.kill()
            assert runner.wait(timeout=config["stop_timeout_s"]) == -signal.SIGKILL
            deadline = time.monotonic() + config["stop_timeout_s"]
            while process_state.alive(pid) and time.monotonic() < deadline:
                time.sleep(config["probe_interval_s"])
            assert not process_state.alive(pid), "the harness left its server running"
        finally:
            _end_group(runner)
            for server_pid in (pid, other_pid):
                if server_pid is not None:
                    with suppress(ProcessLookupError):  # noqa: DROP002 -- teardown: an already stopped server is the expected state
                        os.killpg(server_pid, signal.SIGKILL)


def test_pipe_closed_before_watcher_start_still_stops_the_server(tmp_path):
    (tmp_path / "uvicorn.py").write_text(
        "import time\ntime.sleep(60)\n", encoding="utf-8"
    )
    config = live_server.load_server_config(str(_ROOT))
    parent_read, parent_write = os.pipe()
    os.close(parent_write)
    try:
        proc = subprocess.Popen(
            [sys.executable, "-", str(parent_read)],
            stdin=subprocess.PIPE,
            cwd=str(tmp_path),
            env=build_child_env(root=str(_ROOT)),
            close_fds=True,
            pass_fds=(parent_read,),
            start_new_session=True,
        )
    finally:
        os.close(parent_read)
    try:
        proc.communicate(
            input=live_server._SERVER_LAUNCHER.encode("utf-8"),
            timeout=config["stop_timeout_s"],
        )
        assert proc.returncode == -signal.SIGKILL
    finally:
        _end_group(proc)


def test_a_server_outlives_the_thread_that_started_it():
    optional_deps.importorskip("uvicorn", extra="transport")
    optional_deps.importorskip("fastapi", extra="transport")
    context = live_server.live_server(str(_ROOT), live_server.rest_dir(str(_ROOT)))
    config = live_server.load_server_config(str(_ROOT))
    with ThreadPoolExecutor(max_workers=1) as pool:
        server = pool.submit(context.__enter__).result(
            timeout=config["ready_timeout_s"]
        )
    try:
        status, _headers, _body = server.request("GET", config["probe_path"])
        assert status == 200
    finally:
        context.__exit__(None, None, None)


def test_the_rest_server_exits_zero_on_sigterm():
    optional_deps.importorskip("uvicorn", extra="transport")
    optional_deps.importorskip("fastapi", extra="transport")
    config = live_server.load_server_config(str(_ROOT))
    host = config["host"]
    port = live_server.free_port(host)
    serve = Path(live_server.rest_dir(str(_ROOT))) / "serve.py"
    with tempfile.TemporaryFile() as log:
        proc = subprocess.Popen(
            [sys.executable, str(serve), "--host", host, "--port", str(port)],
            cwd=str(_ROOT),
            env=build_child_env(root=str(_ROOT)),
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        try:
            _wait_for_probe(
                proc, "http://%s:%d%s" % (host, port, config["probe_path"]), config, log
            )
            proc.send_signal(signal.SIGTERM)
            code = proc.wait(timeout=config["stop_timeout_s"])
        finally:
            _end_group(proc)
        output = _read(log)
    assert code == 0, output
    assert "REST server: stopping on SIGTERM" in output
    assert "memory cap: 4096 MiB of address space" in output


def test_the_mcp_server_exits_zero_on_sigterm_with_its_stdin_open():
    timeout, extra = live_server.load_mcp_config(str(_ROOT))
    _e2e, manifest = live_server.load_e2e_config(str(_ROOT))
    server = _ROOT / manifest["transports"]["available"]["mcp"] / "action_server.py"
    proc = subprocess.Popen(
        [sys.executable, str(server)],
        cwd=str(_ROOT),
        env=build_child_env(root=str(_ROOT), extra=extra),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        start_new_session=True,
    )
    try:
        proc.stdin.write(
            json.dumps({"jsonrpc": "2.0", "id": 1, "method": "initialize"}) + "\n"
        )
        proc.stdin.flush()
        # One answered request: the server is up and waiting for the next line.
        reply = json.loads(read_child(proc.stdout, timeout, line=True))
        proc.send_signal(signal.SIGTERM)
        code = proc.wait(timeout=timeout)
        err = read_child(proc.stderr, timeout).decode("utf-8", "replace")
    finally:
        _end_group(proc)
        for stream in (proc.stdin, proc.stdout, proc.stderr):
            stream.close()
    assert reply["id"] == 1
    assert code == 0, err
    assert "MCP server keel-actions: stopping on SIGTERM" in err, err
    assert "memory cap: 4096 MiB of address space" in err
