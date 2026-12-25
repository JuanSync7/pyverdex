#!/usr/bin/env python3
"""
title: serve_demo — start the pyverdex web app on the bundled demo project
summary: Syncs the Python environment with uv, builds the web app when src/pyverdex/server/dist/index.html is absent and npm is on PATH (without npm it says the API is served alone), then serves demo/sample_app on --host and --port (default 127.0.0.1:8000) until stopped, and exits with the server's status. Every child gets the allowlisted environment of scripts/child_env.py. Without uv it is exit 11 before anything runs; a failed sync or build ends it with that step's status; a host or port that is not one is exit 2.
effect: writes
rerun: unsafe
"""

import argparse
import os
import shutil
import subprocess
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_ROOT = os.path.dirname(_HERE)

sys.path.insert(0, _HERE)
from child_env import build_child_env  # noqa: E402
from exit_codes import ExitCode, finish, passthrough, report  # noqa: E402

del sys.path[0]

__all__ = ["main"]

_APP = os.path.join("src", "frontend", "react-vite")
_BUILT = os.path.join("src", "pyverdex", "server", "dist", "index.html")
_PROJECT = "demo/sample_app"
_HOST = "127.0.0.1"
_PORT = 8000
_MAX_PORT = 65535
_USAGE = "usage: serve_demo.py [--host HOST] [--port PORT]"


class _Refused(Exception):
    """An argument that cannot be used."""


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise _Refused(message)


def _run(argv, cwd):
    """Run *argv* in *cwd* under the allowlisted environment, its output on
    this terminal. -> its status."""
    return subprocess.run(argv, cwd=cwd, env=build_child_env(), check=False).returncode


def _arguments(argv):
    parser = _Parser(prog="serve_demo.py", add_help=True)
    parser.add_argument("--host", default=_HOST)
    parser.add_argument("--port", default=str(_PORT))
    args = parser.parse_args(argv)
    if not args.host:
        raise _Refused("--host is empty")
    if not args.port.isdigit() or not 0 < int(args.port) <= _MAX_PORT:
        raise _Refused("--port %r is not a port number" % args.port)
    return args.host, args.port


def main(argv=None, root=None, run=_run, which=shutil.which):
    """Sync, build when needed, then serve the demo project."""
    root = _ROOT if root is None else root
    try:
        host, port = _arguments(sys.argv[1:] if argv is None else list(argv))
    except _Refused as refused:
        return report(ExitCode.USAGE, "serve_demo: bad arguments", str(refused), _USAGE)
    if which("uv") is None:
        return report(
            ExitCode.BACKEND_ABSENT,
            "serve_demo: uv is not installed",
            "no uv on PATH",
            "install uv (https://docs.astral.sh/uv/), then run this again",
        )

    sys.stderr.write("[pyverdex demo] syncing the Python environment\n")
    status = run(["uv", "sync"], root)
    if status != 0:
        return passthrough(status)

    if not os.path.isfile(os.path.join(root, _BUILT)):
        if which("npm") is None:
            sys.stderr.write(
                "[pyverdex demo] the web app is not built and npm is not "
                "installed: serving the API only\n"
            )
        else:
            sys.stderr.write("[pyverdex demo] building the web app\n")
            app = os.path.join(root, _APP)
            for step in (
                ["npm", "install", "--no-fund", "--no-audit"],
                ["npm", "run", "build"],
            ):
                status = run(step, app)
                if status != 0:
                    return passthrough(status)

    sys.stderr.write(
        "[pyverdex demo] http://%s:%s (project: %s)\n" % (host, port, _PROJECT)
    )
    serve = ["uv", "run", "pyverdex", "serve", _PROJECT, "--host", host, "--port", port]
    return passthrough(run(serve, root))


if __name__ == "__main__":
    finish(main())
