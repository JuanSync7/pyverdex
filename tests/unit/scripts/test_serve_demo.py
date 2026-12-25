"""
title: Unit — scripts/serve_demo.py starts the web app on the demo project
kind: tests
layer: n/a
summary: serve_demo syncs the Python environment, builds the web app only when it has not been built and npm is present, then serves demo/sample_app and passes the server's exit status on. Without uv it refuses with BACKEND_ABSENT before anything runs, a failed sync or build stops it with that step's status, and a host or port that is not one is a USAGE refusal. Only the server is started with the model adapter's credentials; the sync and the build get none.
"""

import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))

import serve_demo  # noqa: E402
from exit_codes import ExitCode, PassedThrough  # noqa: E402

pytestmark = pytest.mark.unit


class _Runner:
    def __init__(self, statuses=None):
        self.calls = []
        self.adapters = []
        self.served = None
        self._statuses = statuses or {}

    def serve(self, argv, cwd, adapter):
        """Stands in for the step that replaces the launcher with the server."""
        self.served = (list(argv), str(cwd), adapter)
        return self(argv, cwd, adapter)

    def __call__(self, argv, cwd, adapter=None):
        self.calls.append((list(argv), str(cwd)))
        self.adapters.append(adapter)
        return self._statuses.get(argv[1] if argv[0] != "npm" else "npm", 0)


def _which(present, in_home=()):
    def which(name, path=None):
        if path is None:
            return ("/bin/" + name) if name in present else None
        return (path + "/" + name) if name in in_home else None

    return which


def _built(root: Path) -> None:
    dist = root / "src" / "pyverdex" / "server" / "dist"
    dist.mkdir(parents=True)
    (dist / "index.html").write_text("<html>", encoding="utf-8")


def test_a_built_app_is_synced_and_served(tmp_path):
    _built(tmp_path)
    run = _Runner()
    result = serve_demo.main(
        ["--port", "9000"],
        root=str(tmp_path),
        run=run,
        serve=run.serve,
        which=_which({"uv", "npm"}),
    )
    assert isinstance(result, PassedThrough) and int(result) == 0
    assert [c[0] for c in run.calls] == [
        ["uv", "sync"],
        [
            "uv",
            "run",
            "pyverdex",
            "serve",
            "demo/sample_app",
            "--host",
            "127.0.0.1",
            "--port",
            "9000",
        ],
    ]


def test_an_unbuilt_app_is_built_first_when_npm_is_present(tmp_path):
    run = _Runner()
    serve_demo.main(
        [], root=str(tmp_path), run=run, serve=run.serve, which=_which({"uv", "npm"})
    )
    assert [c[0][:2] for c in run.calls] == [
        ["uv", "sync"],
        ["npm", "install"],
        ["npm", "run"],
        ["uv", "run"],
    ]
    assert run.calls[1][1].endswith("src/frontend/react-vite")


def test_without_npm_the_api_is_served_and_the_gap_is_said(tmp_path, capsys):
    run = _Runner()
    serve_demo.main(
        [], root=str(tmp_path), run=run, serve=run.serve, which=_which({"uv"})
    )
    assert [c[0][:2] for c in run.calls] == [["uv", "sync"], ["uv", "run"]]
    assert "npm" in capsys.readouterr().err


def test_the_servers_status_is_passed_on(tmp_path):
    _built(tmp_path)
    run = _Runner({"run": 3})
    result = serve_demo.main(
        [], root=str(tmp_path), run=run, serve=run.serve, which=_which({"uv"})
    )
    assert isinstance(result, PassedThrough) and int(result) == 3


def test_a_failed_sync_stops_before_the_server(tmp_path):
    _built(tmp_path)
    run = _Runner({"sync": 2})
    result = serve_demo.main(
        [], root=str(tmp_path), run=run, serve=run.serve, which=_which({"uv"})
    )
    assert isinstance(result, PassedThrough) and int(result) == 2
    assert len(run.calls) == 1


def test_without_uv_nothing_runs(tmp_path, capsys):
    run = _Runner()
    result = serve_demo.main(
        [], root=str(tmp_path), run=run, serve=run.serve, which=_which(set())
    )
    assert result is ExitCode.BACKEND_ABSENT
    assert run.calls == [] and "uv" in capsys.readouterr().err


@pytest.mark.parametrize(
    "argv", [["--port", "http"], ["--port", "70000"], ["--host", ""], ["extra"]]
)
def test_a_bad_argument_is_a_usage_refusal(tmp_path, argv, capsys):
    run = _Runner()
    assert (
        serve_demo.main(
            argv, root=str(tmp_path), run=run, serve=run.serve, which=_which({"uv"})
        )
        is ExitCode.USAGE
    )
    assert run.calls == [] and "serve_demo" in capsys.readouterr().err


def test_only_the_server_gets_the_model_credentials(tmp_path):
    run = _Runner()
    serve_demo.main(
        [], root=str(tmp_path), run=run, serve=run.serve, which=_which({"uv", "npm"})
    )
    assert [c[0][:2] for c in run.calls][-1] == ["uv", "run"]
    assert run.adapters == [None, None, None, "claude-code-headless"]
    assert run.served is not None and run.served[2] == "claude-code-headless"


def test_the_server_replaces_the_launcher_so_stopping_it_stops_the_server(tmp_path):
    """A launcher that waited on the server would leave it running when the
    launcher alone is stopped; replaced, there is one process to stop."""
    import signal
    import subprocess
    import time

    marker = tmp_path / "pid.txt"
    child = (
        "import os, sys, time; open(sys.argv[1], 'w').write(str(os.getpid()));"
        " time.sleep(60)"
    )
    launcher = (
        "import sys; sys.path.insert(0, %r); import serve_demo;"
        " serve_demo._serve([sys.executable, '-c', %r, %r], %r, None)"
    ) % (str(_ROOT / "scripts"), child, str(marker), str(tmp_path))
    proc = subprocess.Popen([sys.executable, "-c", launcher])  # noqa: S603
    try:
        for _ in range(100):
            if marker.exists() and marker.read_text(encoding="utf-8"):
                break
            time.sleep(0.1)
        assert int(marker.read_text(encoding="utf-8")) == proc.pid
    finally:
        proc.send_signal(signal.SIGTERM)
        proc.wait(timeout=10)
    assert proc.returncode == -signal.SIGTERM


def test_the_real_runner_hands_the_server_the_model_key_and_nothing_undeclared(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("ANTHROPIC_API_KEY", "placeholder")
    monkeypatch.setenv("UNDECLARED_FOR_THIS_TEST", "1")
    out = tmp_path / "env.txt"
    show = [
        sys.executable,
        "-c",
        "import os,sys; open(sys.argv[1],'w').write('\\n'.join(sorted(os.environ)))",
        str(out),
    ]
    assert serve_demo._run(show, str(tmp_path), "claude-code-headless") == 0
    with_adapter = out.read_text(encoding="utf-8").split("\n")
    assert serve_demo._run(show, str(tmp_path)) == 0
    without = out.read_text(encoding="utf-8").split("\n")
    assert "ANTHROPIC_API_KEY" in with_adapter
    assert "ANTHROPIC_API_KEY" not in without
    assert "UNDECLARED_FOR_THIS_TEST" not in with_adapter


def test_uv_installed_only_under_the_home_directory_is_found(tmp_path, monkeypatch):
    """uv's installer puts it in ~/.local/bin, which a fresh shell's PATH may
    not hold yet; the shell script this replaces looked there too."""
    monkeypatch.setenv("HOME", "/home/demo")
    _built(tmp_path)
    run = _Runner()
    result = serve_demo.main(
        [], root=str(tmp_path), run=run, serve=run.serve, which=_which(set(), {"uv"})
    )
    assert isinstance(result, PassedThrough)
    assert [c[0][0] for c in run.calls] == ["/home/demo/.local/bin/uv"] * 2
