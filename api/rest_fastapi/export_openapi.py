"""
title: Export OpenAPI schema
kind: script
layer: backend
summary: Emit api/rest_fastapi/openapi.json from the live FastAPI app through atomic_write; failed publication preserves the earlier contract and identical output leaves the file untouched. The app reads config/project.json when it is imported, so a value the loader refuses there is CONFIG naming the file, never a broken app.
effect: writes
rerun: fixed-point
rerun_proof: make:check-openapi
"""

# No `from __future__ import annotations`: the --check hook may run under an old
# python3 that lacks FastAPI; this file must still parse so the graceful skip
# below can fire (the same shape as scripts/agent_surface/generate_aad_schema.py,
# including its environment-vs-defect split).
import argparse
import json
import os
import runpy
import sys

_HERE = os.path.dirname(os.path.abspath(__file__))
_OUT = os.path.join(_HERE, "openapi.json")
_CODE_ROOT = os.path.dirname(os.path.dirname(_HERE))
_imports = runpy.run_path(os.path.join(_CODE_ROOT, "scripts", "import_paths.py"))
with _imports["project_imports"](_CODE_ROOT):
    import config_loader
    import optional_import
    from atomic_write import write_if_changed
    from exit_codes import ExitCode, finish, report

# These are the only two environment gaps the check recognises: one of these
# third-party modules is absent (the import system proves it), or the host
# interpreter is older than the project's declared floor and cannot parse the
# app (the documented old pre-commit `python3`). Neither is a pass: nothing was
# compared, so scripts/optional_import.py unrun_lines words the line non-zero.
# Anything else means the check RAN and the app is broken, an ImportError or
# SyntaxError raised by the project's own files included, and the committed
# contract is unverifiable. Laundering either into a green `--check` is the
# silent-green class: this sits inside `make verify` and ships verbatim into
# every generated project.
_OPTIONAL_MODULES = ("fastapi", "pydantic")
_ROOT = os.path.dirname(os.path.dirname(_HERE))


def _spec() -> dict:
    """Return the live OpenAPI document from the FastAPI app."""
    with _imports["project_imports"](_CODE_ROOT):
        module = _imports["load_module"](
            os.path.join(_HERE, "app.py"), "_keel_rest_app"
        )
    return module.app.openapi()


def main(argv=None) -> int:
    """Write (or --check) the committed openapi.json contract snapshot.

    The committed file is the published REST contract; keep it generated from
    the live app so it cannot silently drift from the routes (api/ rules).
    Requires FastAPI (the project interpreter); --check exits non-zero when it cannot run.
    """
    ap = argparse.ArgumentParser(
        description="Export the FastAPI OpenAPI schema to openapi.json"
    )
    ap.add_argument(
        "--out", default=_OUT, help="output path (default: openapi.json next to app.py)"
    )
    ap.add_argument(
        "--check",
        action="store_true",
        help="exit 1 if the committed openapi.json is stale (CI / pre-commit)",
    )
    opts = ap.parse_args(argv)

    try:
        text = json.dumps(_spec(), indent=2, sort_keys=True) + "\n"
    except config_loader.ConfigError as exc:
        return report(
            ExitCode.USAGE if config_loader.is_conflict(exc) else ExitCode.CONFIG,
            "OpenAPI cannot be generated: a setting the app reads is refused",
            "; ".join(exc.lines),
            "correct config/project.json; do not edit openapi.json",
        )
    except Exception as exc:  # noqa: BLE001 — judged below, never swallowed
        gap = optional_import.environment_gap(exc, _OPTIONAL_MODULES, _ROOT)
        if gap is None:
            # The environment DID run it and building the spec failed, so the
            # committed contract is unverifiable. Reporting 0 here would make the
            # drift guard report success while checking nothing.
            return report(
                ExitCode.FAILED,
                "OpenAPI cannot be generated from the live app, so the contract "
                "is unverifiable",
                "%s: %s (raised at %s)"
                % (type(exc).__name__, exc, optional_import.failure_site(exc, _ROOT)),
                "fix the app; do not edit openapi.json",
            )
        # This host cannot run the check at all (old interpreter / FastAPI
        # absent). That is not a pass: nothing was compared, so the status is
        # never 0 (scripts/optional_import.py unrun_lines says which).
        if opts.check:
            verdict, what, on, nxt = optional_import.unrun_lines(
                "the OpenAPI check", gap, _ROOT, "rest"
            )
            return report(
                ExitCode.NOTHING_JUDGED
                if verdict == "nothing_judged"
                else ExitCode.CONFIG
                if verdict == "config"
                else ExitCode.FAILED,
                what,
                on,
                nxt,
            )
        return report(
            ExitCode.FAILED,
            "OpenAPI cannot be generated",
            gap,
            "run it under the project interpreter, with the project's "
            "dependencies installed",
        )

    if opts.check:
        try:
            with open(opts.out, encoding="utf-8") as fh:
                current = fh.read()
        except FileNotFoundError:
            # No contract committed yet — a real state, not a drift. `openapi.json`
            # is a GENERATED VIEW of the live app, so keel does not ship its own
            # into a new project: keel's names keel and lists the showcase routes,
            # which is stale in any project with a different name or without the
            # showcase, and `make check-all` would be red on arrival through no act
            # of the user's. Distinguishing "none yet" from "drifted" is what lets
            # the check be honest in both projects. Say so loudly; do not create it
            # here, because a check that writes is not a check.
            sys.stderr.write(
                "no committed openapi.json yet — publish this project's REST "
                "contract with `python %s`\n" % os.path.relpath(__file__)
            )
            return ExitCode.OK
        if current != text:
            return report(
                ExitCode.FAILED,
                "openapi.json is stale",
                opts.out,
                "regenerate with `make openapi`",
            )
        print("openapi.json up to date")
        return ExitCode.OK

    write_if_changed(opts.out, text)
    print("wrote", opts.out)
    return ExitCode.OK


if __name__ == "__main__":
    finish(main())
