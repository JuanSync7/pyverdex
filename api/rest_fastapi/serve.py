"""
title: Serve the REST API
kind: script
layer: backend
summary: The REST transport's entry, run by `make run-api`. It caps its address space at config/project.json `transports.serve.memory_cap_mb` (scripts/resource_limits.py cap_memory) and serves the app under uvicorn, which drains the connections in flight for `transports.serve.shutdown_grace_seconds` on the first SIGTERM or SIGINT; scripts/resource_limits.py shutdown_owner, installed around it, takes the signal uvicorn raises again once it has stopped, so a stop exits 0 with `REST server: stopping on <signal>` on stderr rather than dying by the signal. Under --reload uvicorn's reload supervisor owns the signals instead and the owner line is not written. A manifest hunk is USAGE (2); other loader refusals, a refused `transports.rest.cors_origins` included, and IdentityUnreadable are CONFIG (14), checked before the server or reload supervisor starts.
"""

import argparse
import os
import runpy
import sys
from pathlib import Path

_HERE = str(Path(__file__).resolve().parent)
_ROOT = os.path.dirname(os.path.dirname(_HERE))
# The repository root, so the shared limits import as `scripts.resource_limits`,
# and the scripts directory, so the exit helper imports as `exit_codes`, as
# export_openapi.py imports it.
_imports = runpy.run_path(str(Path(_ROOT) / "scripts" / "import_paths.py"))
project_imports = _imports["project_imports"]
with project_imports(str(_ROOT)):
    import optional_import
    from exit_codes import ExitCode, finish, report
    from scripts import config_loader, resource_limits

    from backend.shared import IdentityUnreadable, project_identity

_LIMITS = "config/project.json transports.serve"


def main(argv=None):
    """Serve api.rest_fastapi.app:app from the root on --host/--port."""
    parser = argparse.ArgumentParser(description="Serve the REST API under uvicorn.")
    parser.add_argument("--host", default="127.0.0.1", help="the address to bind")
    parser.add_argument("--port", type=int, required=True, help="the TCP port")
    parser.add_argument(
        "--reload", action="store_true", help="restart on a source change (development)"
    )
    args = parser.parse_args(argv)
    try:
        memory_cap, grace = resource_limits.serve_limits()
    except config_loader.ConfigError as exc:
        return report(
            ExitCode.USAGE if config_loader.is_conflict(exc) else ExitCode.CONFIG,
            "the REST server's limits are refused",
            "; ".join(exc.lines),
            "set %s inside its bound" % _LIMITS,
        )
    try:
        # The reload supervisor imports the app in a child, beyond this entry's
        # exit helper; preflight the same domain reader before starting it.
        project_identity(_ROOT)
    except IdentityUnreadable as exc:
        return report(
            ExitCode.CONFIG,
            "the REST server's identity is refused",
            str(exc),
            "repair config/project.json, then run again",
        )
    try:
        config_loader.cors_origins(_ROOT)
    except config_loader.ConfigError as exc:
        return report(
            ExitCode.USAGE if config_loader.is_conflict(exc) else ExitCode.CONFIG,
            "the REST server's cross-origin list is refused",
            "; ".join(exc.lines),
            "list origins in config/project.json transports.rest.cors_origins",
        )
    try:
        import uvicorn
    except ImportError as exc:
        # Absent is the module `uvicorn` itself missing; uvicorn present with one
        # of its own dependencies gone is a broken install, and "not installed"
        # would send the operator to reinstall what is there.
        if optional_import.absent_module(exc, ("uvicorn",)) is None:
            return report(
                ExitCode.FAILED,
                "uvicorn is installed but failed to import",
                "%s: %s (raised at %s)"
                % (type(exc).__name__, exc, optional_import.failure_site(exc, _ROOT)),
                "repair that installation (api/rest_fastapi/requirements.txt lists "
                "what it needs)",
            )
        return report(
            ExitCode.BACKEND_ABSENT,
            "uvicorn is not installed",
            sys.executable,
            "install the REST transport's requirements (api/rest_fastapi/requirements.txt)",
        )
    sys.stderr.write(resource_limits.cap_memory(memory_cap) + "\n")
    with project_imports(_ROOT), resource_limits.shutdown_owner("REST server"):
        uvicorn.run(
            "api.rest_fastapi.app:app",
            app_dir=_ROOT,
            host=args.host,
            port=args.port,
            reload=args.reload,
            timeout_graceful_shutdown=grace,
        )
    return ExitCode.OK


if __name__ == "__main__":
    finish(main())
