"""
title: Generate the AAD JSON Schema
kind: script
layer: backend
summary: Emit the JSON Schema at config/project.json agent_surface.schema from the AadDescriptor model through atomic_write.write_if_changed; a failed write preserves the previous bytes and identical content leaves the file untouched.
An explicit absolute --out authorizes its parent directory; relative outputs are confined to the project root and escapes return USAGE. Checks judge paths at call time; a link swapped before the write is not caught.
effect: writes
rerun: fixed-point
rerun_proof: make:check-aad
"""

# NB: no `from __future__ import annotations` here on purpose — the pre-commit
# --check hook may run under an old `python3`, and this file must still parse
# so the graceful skip below can fire. Keep annotations 3.x-safe.
import argparse
import json
import os
import sys

_ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
sys.path.insert(0, os.path.join(_ROOT, "scripts"))

import config_loader  # noqa: E402
import optional_import  # noqa: E402
from atomic_write import write_if_changed  # noqa: E402
from exit_codes import ExitCode, finish, report  # noqa: E402
from git_tree import PathEscape, confined_entry  # noqa: E402

# These are the only two environment gaps the check recognises: one of these
# third-party modules is absent (the import system proves it; the adapter's
# router needs fastapi, its model pydantic), or the host interpreter is older
# than the project's declared floor and cannot parse the adapter (the documented
# old pre-commit `python3`). Neither is a pass: nothing was compared, so
# scripts/optional_import.py unrun_lines words the line non-zero. Anything else
# means the check RAN and the model is broken (`make agent-surface-schema` would
# fail too, and so does an ImportError or SyntaxError raised by the project's own
# files) and must not be laundered into a green --check. See
# docs/guides/deterministic-checks.md (adding a check).
_OPTIONAL_MODULES = ("fastapi", "pydantic")


def _schema() -> dict:
    """Build the JSON Schema from the pydantic AadDescriptor model."""
    sys.path.insert(0, os.path.join(_ROOT, "api", "rest_fastapi"))
    from aad import AAD_VERSION, AadDescriptor  # imported here so --help needs no deps

    schema = AadDescriptor.model_json_schema()
    schema["$comment"] = (
        "GENERATED from api/rest_fastapi/aad (descriptor.py); AAD v%s. "
        "Do not hand-edit — run scripts/agent_surface/generate_aad_schema.py."
        % AAD_VERSION
    )
    return schema


def main(argv=None) -> int:
    """Write (or --check) the committed AAD JSON Schema.

    Requires pydantic (run under the project interpreter, not a bare 3.6). The
    committed schema is the contract the conformance test validates against —
    keep it generated, never hand-maintained.
    """
    ap = argparse.ArgumentParser(
        description="Generate the AAD JSON Schema from the model"
    )
    ap.add_argument(
        "--out", default=None, help="output path (default: agent_surface.schema)"
    )
    ap.add_argument(
        "--check",
        action="store_true",
        help="exit 1 if the committed schema is stale (CI / pre-commit)",
    )
    opts = ap.parse_args(argv)

    try:
        text = json.dumps(_schema(), indent=2, sort_keys=True) + "\n"
    except Exception as exc:  # noqa: BLE001 — judged below, never swallowed
        gap = optional_import.environment_gap(exc, _OPTIONAL_MODULES, _ROOT)
        if gap is None:
            # The environment DID run it and building the schema failed, so the
            # committed contract is unverifiable. Reporting 0 here would make the
            # drift guard green while checking nothing; report the failure in BOTH
            # modes instead. Deliberately broad: any new pydantic/model failure
            # mode must land in this branch, never in the skip below.
            return report(
                ExitCode.FAILED,
                "AAD schema cannot be built from the model",
                "%s: %s (raised at %s)"
                % (type(exc).__name__, exc, optional_import.failure_site(exc, _ROOT)),
                "fix the model in api/rest_fastapi/aad; do not edit the schema",
            )
        # This host cannot run the check at all (old interpreter / pydantic
        # absent). That is not a pass: nothing was compared, so the status is
        # never 0 (scripts/optional_import.py unrun_lines says which).
        if opts.check:
            verdict, what, on, nxt = optional_import.unrun_lines(
                "the AAD schema check", gap, _ROOT, "rest"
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
            "AAD schema cannot be generated",
            gap,
            "run it under the project interpreter, with the project's "
            "dependencies installed",
        )
    if opts.out is None:
        try:
            manifest = config_loader.read(_ROOT)
            key = ("agent_surface", "schema")
            opts.out = config_loader.resolve(
                manifest,
                config_loader.rows(key),
                config_loader.CONFIG_FILE,
            )[key]
        except config_loader.ConfigError as exc:
            return report(
                ExitCode.CONFIG,
                "the AAD schema path cannot be read",
                "; ".join(exc.lines),
                "repair agent_surface.schema in config/project.json",
            )
    try:
        boundary = os.path.dirname(opts.out) if os.path.isabs(opts.out) else _ROOT
        path = confined_entry(boundary, opts.out, refuse_link=True)
    except PathEscape as exc:
        return report(
            ExitCode.USAGE,
            "the schema output escapes its root",
            config_loader.shown(str(exc), bare=True),
            "keep relative --out inside the project or choose an explicit absolute output",
        )
    if opts.check:
        try:
            with open(path, encoding="utf-8") as fh:
                current = fh.read()
        except FileNotFoundError:  # noqa: DROP001 -- an absent schema differs from any text, so --check reports it stale
            current = ""
        if current != text:
            return report(
                ExitCode.FAILED,
                "AAD schema is stale",
                opts.out,
                "regenerate with `python scripts/agent_surface/generate_aad_schema.py`",
            )
        print("AAD schema up to date")
        return ExitCode.OK

    write_if_changed(path, text)
    print("wrote", opts.out)
    return ExitCode.OK


if __name__ == "__main__":
    finish(main())
