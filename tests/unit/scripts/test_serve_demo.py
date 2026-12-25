"""
title: Unit — scripts/serve_demo.py starts the web app on the demo project
kind: tests
layer: n/a
summary: serve_demo syncs the Python environment, builds the web app only when it has not been built and npm is present, then serves demo/sample_app and passes the server's exit status on. Without uv it refuses with BACKEND_ABSENT before anything runs, a failed sync or build stops it with that step's status, and a host or port that is not one is a USAGE refusal.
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
        self._statuses = statuses or {}

    def __call__(self, argv, cwd):
        self.calls.append((list(argv), str(cwd)))
        return self._statuses.get(argv[1] if argv[0] != "npm" else "npm", 0)


def _which(present):
    return lambda name: ("/bin/" + name) if name in present else None


def _built(root: Path) -> None:
    dist = root / "src" / "pyverdex" / "server" / "dist"
    dist.mkdir(parents=True)
    (dist / "index.html").write_text("<html>", encoding="utf-8")


def test_a_built_app_is_synced_and_served(tmp_path):
    _built(tmp_path)
    run = _Runner()
    result = serve_demo.main(
        ["--port", "9000"], root=str(tmp_path), run=run, which=_which({"uv", "npm"})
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
    serve_demo.main([], root=str(tmp_path), run=run, which=_which({"uv", "npm"}))
    assert [c[0][:2] for c in run.calls] == [
        ["uv", "sync"],
        ["npm", "install"],
        ["npm", "run"],
        ["uv", "run"],
    ]
    assert run.calls[1][1].endswith("src/frontend/react-vite")


def test_without_npm_the_api_is_served_and_the_gap_is_said(tmp_path, capsys):
    run = _Runner()
    serve_demo.main([], root=str(tmp_path), run=run, which=_which({"uv"}))
    assert [c[0][:2] for c in run.calls] == [["uv", "sync"], ["uv", "run"]]
    assert "npm" in capsys.readouterr().err


def test_the_servers_status_is_passed_on(tmp_path):
    _built(tmp_path)
    run = _Runner({"run": 3})
    result = serve_demo.main([], root=str(tmp_path), run=run, which=_which({"uv"}))
    assert isinstance(result, PassedThrough) and int(result) == 3


def test_a_failed_sync_stops_before_the_server(tmp_path):
    _built(tmp_path)
    run = _Runner({"sync": 2})
    result = serve_demo.main([], root=str(tmp_path), run=run, which=_which({"uv"}))
    assert isinstance(result, PassedThrough) and int(result) == 2
    assert len(run.calls) == 1


def test_without_uv_nothing_runs(tmp_path, capsys):
    run = _Runner()
    result = serve_demo.main([], root=str(tmp_path), run=run, which=_which(set()))
    assert result is ExitCode.BACKEND_ABSENT
    assert run.calls == [] and "uv" in capsys.readouterr().err


@pytest.mark.parametrize(
    "argv", [["--port", "http"], ["--port", "70000"], ["--host", ""], ["extra"]]
)
def test_a_bad_argument_is_a_usage_refusal(tmp_path, argv, capsys):
    run = _Runner()
    assert (
        serve_demo.main(argv, root=str(tmp_path), run=run, which=_which({"uv"}))
        is ExitCode.USAGE
    )
    assert run.calls == [] and "serve_demo" in capsys.readouterr().err
