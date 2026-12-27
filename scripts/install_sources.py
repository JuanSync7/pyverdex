#!/usr/bin/env python3
"""
title: install_sources — which extras an install takes, and the configured mirror for one source
kind: script
layer: n/a
summary: Prints the company mirror config/project.json `install_sources` sets for pip, npm or the browser download, for the install command to use. It prints nothing when none is set, so the tool's own configuration holds.

`wanted_extras` and `python_index` say which extras a Python install takes and from
where. scripts/check_venv.py judges by them and scripts/setup_machine.py installs by
them, so the two never differ. The scanner's mirror is
`secrets.scanner.release_url`, which scripts/install_scanner.py reads itself.

A URL that is not https or carries a user part, query or fragment is CONFIG, and the
user part is never printed. An unknown source is USAGE. 3.6-safe, because the
Makefile may run it under an old interpreter.
"""

import argparse
import os
import sys
from typing import Any, List, Mapping, Optional, cast

_SCRIPTS = os.path.dirname(os.path.abspath(__file__))
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

import config_loader  # noqa: E402
from exit_codes import ExitCode, finish, report  # noqa: E402

__all__ = ["SOURCES", "main", "python_index", "wanted_extras"]

ROOT = os.path.dirname(_SCRIPTS)
_BLOCK = "install_sources"
# The closed list, one entry per scripts/config_loader.py `install_sources` row
# (tests/unit/scripts/test_install_sources.py holds the two equal).
SOURCES = ("browser_download_host", "npm_registry", "python_index")

_GATE_EXTRAS = ("venv", "extras")
_ENABLED = ("transports", "enabled")
_TRANSPORT_EXTRAS = ("transports", "extras")
_INDEX = (_BLOCK, "python_index")


def wanted_extras(loaded: Mapping[str, Any]) -> List[str]:
    """The extras the gate needs: config `venv.extras`, then the extra each
    enabled transport names, in that order and each once. Raises the loader's
    ConfigError for a value it refuses."""
    values = config_loader.resolve(
        loaded,
        config_loader.rows(_GATE_EXTRAS, _ENABLED, _TRANSPORT_EXTRAS),
        config_loader.CONFIG_FILE,
    )
    out: List[str] = []
    by_transport = values[_TRANSPORT_EXTRAS]
    named = list(values[_GATE_EXTRAS]) + [
        by_transport[t] for t in values[_ENABLED] if t in by_transport
    ]
    for extra in named:
        if extra not in out:
            out.append(extra)
    return out


def python_index(loaded: Mapping[str, Any]) -> Optional[str]:
    """pip's configured index, or None so pip's own configuration holds. Raises
    the loader's ConfigError for a value it refuses."""
    values = config_loader.resolve(
        loaded, config_loader.rows(_INDEX), config_loader.CONFIG_FILE
    )
    return cast(Optional[str], values[_INDEX])


def _parse(argv: List[str]) -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        prog="scripts/install_sources.py",
        description="Print the mirror config/project.json install_sources sets "
        "for one source, or nothing when it is null.",
    )
    parser.add_argument(
        "source",
        choices=SOURCES,
        help="the install source whose configured URL to print",
    )
    return parser.parse_args(argv)


def main(
    argv: Optional[List[str]] = None, loaded: Optional[Mapping[str, Any]] = None
) -> ExitCode:
    """Print the configured URL for one source; CONFIG when it is refused."""
    try:
        args = _parse(sys.argv[1:] if argv is None else argv)
    except SystemExit as exc:
        # argparse ends the process itself: status 0 after --help, and a usage
        # error it has already written to stderr otherwise.
        if not exc.code:
            return ExitCode.OK
        return report(
            ExitCode.USAGE,
            "argparse refused the arguments above",
            "the command line",
            "call it as `install_sources.py <%s>`" % "|".join(SOURCES),
        )
    path = (_BLOCK, args.source)
    try:
        if loaded is None:
            loaded = config_loader.read(ROOT)
        values = config_loader.resolve(
            loaded, config_loader.rows(path), config_loader.CONFIG_FILE
        )
    except config_loader.ConfigError as exc:
        # The loader hides any value that holds an @, so its lines are safe to join.
        return report(
            ExitCode.USAGE if config_loader.is_conflict(exc) else ExitCode.CONFIG,
            "the install source %s.%s is refused" % path,
            "; ".join(exc.lines),
            "set it to a bare https mirror URL with no `@`, `?`, `#` or "
            "backslash, or to null for the tool's own setting, then rerun",
        )
    url = values[path]
    if url is not None:
        sys.stdout.write(url + "\n")
    return ExitCode.OK


if __name__ == "__main__":
    finish(main())
