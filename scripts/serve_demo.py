#!/usr/bin/env python3
"""
title: serve_demo — start the pyverdex web app on the bundled demo project
summary: Syncs the Python environment with uv, builds the web app when src/pyverdex/server/dist/index.html is absent and npm is on PATH (without npm it says the API is served alone), then serves demo/sample_app on --host and --port (default 127.0.0.1:8000) until stopped: the launcher is replaced by the server, so stopping it stops the server and its exit status is the server's. Every child gets the allowlisted environment of scripts/child_env.py, and the server alone also gets the model adapter's credential variables; PYVERDEX_* settings variables are not passed on, so a configured run is `pyverdex serve` itself. uv is looked for on PATH and then in ~/.local/bin; without it it is exit 11 before anything runs; a failed sync or build ends it with that step's status; a host or port that is not one is exit 2; a child environment that cannot be built from config/project.json is exit 14, before anything starts.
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
import config_loader  # noqa: E402
from child_env import ChildEnvError, build_child_env  # noqa: E402
from child_env_entry import child_env_errors  # noqa: E402
from exit_codes import ExitCode, finish, passthrough, report  # noqa: E402

del sys.path[0]

__all__ = ["main"]

_APP = os.path.join("src", "frontend", "react-vite")
_BUILT = os.path.join("src", "pyverdex", "server", "dist", "index.html")
_PROJECT = "demo/sample_app"
# The adapter of config/project.json models.credential_env whose variables the
# server needs to call the model; the sync and the build get none.
_MODEL_ADAPTER = "claude-code-headless"
_HOST = "127.0.0.1"
_PORT = 8000
_MAX_PORT = 65535
_USAGE = "usage: serve_demo.py [--host HOST] [--port PORT]"


class _Refused(Exception):
    """An argument that cannot be used."""


class _Parser(argparse.ArgumentParser):
    def error(self, message):
        raise _Refused(message)


def _run(argv, cwd, adapter=None):
    """Run *argv* in *cwd* under the allowlisted environment, its output on
    this terminal; *adapter* names the model adapter whose credential
    variables the child also gets. -> its status."""
    return subprocess.run(
        argv, cwd=cwd, env=build_child_env(adapter), check=False
    ).returncode


def _serve(argv, cwd, adapter):
    """Replace this process with *argv*, run in *cwd* under the allowlisted
    environment plus *adapter*'s credential variables. It does not return:
    the server is then the one process there is to stop, where a launcher
    that waited on it would leave it running when only the launcher is
    stopped."""
    env = build_child_env(adapter)
    os.chdir(cwd)
    sys.stdout.flush()
    sys.stderr.flush()
    os.execvpe(argv[0], argv, env)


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


@child_env_errors
def main(argv=None, root=None, run=_run, which=shutil.which, serve=_serve):
    """Sync, build when needed, then serve the demo project."""
    root = _ROOT if root is None else root
    try:
        host, port = _arguments(sys.argv[1:] if argv is None else list(argv))
    except _Refused as refused:
        return report(ExitCode.USAGE, "serve_demo: bad arguments", str(refused), _USAGE)
    # Before anything is looked for or started: without a readable allowlist
    # no child may start, and that refusal should not depend on what this
    # machine has installed.
    try:
        build_child_env()
    except ChildEnvError as exc:
        # a merge-conflict hunk is finished by resolving the update: USAGE
        conflicted = config_loader.is_conflict(exc.__cause__ or exc)
        return report(
            ExitCode.USAGE if conflicted else ExitCode.CONFIG,
            "the child environment is refused",
            str(exc),
            "correct the named environment variable or config/project.json "
            "child_env policy, then rerun",
        )
    # uv's installer puts it in ~/.local/bin, which PATH may not hold yet
    uv = (
        "uv"
        if which("uv")
        else which("uv", path=os.path.join(os.path.expanduser("~"), ".local", "bin"))
    )
    if uv is None:
        return report(
            ExitCode.BACKEND_ABSENT,
            "serve_demo: uv is not installed",
            "no uv on PATH or in ~/.local/bin",
            "install uv (https://docs.astral.sh/uv/), then run this again",
        )

    sys.stderr.write("[pyverdex demo] syncing the Python environment\n")
    status = run([uv, "sync"], root)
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
    command = [
        uv,
        "run",
        "pyverdex",
        "serve",
        _PROJECT,
        "--host",
        host,
        "--port",
        port,
    ]
    return passthrough(serve(command, root, _MODEL_ADAPTER))


if __name__ == "__main__":
    finish(main())
