#!/usr/bin/env python3
"""
title: Fast test tier — collect the suite and exclude its configured ship set
summary: Runs pytest over the collected modules outside tests.ship_set, refusing an empty ship set, missing or uncollected entries, and an empty complement. Generated projects declare no ship set and must use make test. Pytest arguments pass through; --help describes this tier. Writes no gate evidence.
effect: read-only
"""

import sys
from pathlib import Path

import config_loader
import pytest
from exit_codes import ExitCode, PassedThrough, finish, passthrough, report

__all__ = ["main", "pytest_collection_modifyitems"]

_ROOT = Path(__file__).resolve().parents[1]
_SHIP_SET = ("tests", "ship_set")


def _ship_modules(root: Path) -> set[str]:
    loaded = config_loader.read(str(root))
    ship_set = set(
        config_loader.resolve(
            loaded, config_loader.rows(_SHIP_SET), config_loader.CONFIG_FILE
        )[_SHIP_SET]
    )
    if not ship_set:
        raise ValueError("tests.ship_set is empty; generated projects have no ship set")
    missing = sorted(path for path in ship_set if not (root / path).is_file())
    if missing:
        raise ValueError("tests.ship_set modules do not exist: " + ", ".join(missing))
    return ship_set


@pytest.hookimpl(trylast=True)
def pytest_collection_modifyitems(
    config: pytest.Config, items: list[pytest.Item]
) -> None:
    """Keep the ship-set complement in each collecting process, including workers."""
    root = config.rootpath
    try:
        ship_set = _ship_modules(root)
    except (config_loader.ConfigError, ValueError) as exc:
        raise pytest.UsageError("test-fast: " + str(exc)) from exc
    modules = {item.path.relative_to(root).as_posix() for item in items}
    missing = ship_set - modules
    if missing:
        raise pytest.UsageError(
            "test-fast: tests.ship_set modules gave no tests: "
            + ", ".join(sorted(missing))
            + "; arguments or PYTEST_ADDOPTS narrowed the run, or a module was "
            "skipped at import: run test-fast without them"
        )
    selected = []
    deselected = []
    for item in items:
        if item.path.relative_to(root).as_posix() in ship_set:
            deselected.append(item)
        else:
            selected.append(item)
    if not selected:
        raise pytest.UsageError(
            "test-fast: selection is empty after excluding tests.ship_set; "
            "use make test to run the whole suite"
        )
    config.hook.pytest_deselected(items=deselected)
    items[:] = selected


def main(argv: list[str] | None = None) -> ExitCode | PassedThrough:
    """Run the collected ship-set complement and pass pytest's status through."""
    args = list(sys.argv[1:] if argv is None else argv)
    if args and args[0] in ("-h", "--help"):
        sys.stdout.write(
            "test-fast [pytest arguments]: collect the Python suite and exclude "
            "tests.ship_set. Refuses an empty ship set, missing or uncollected "
            "ship modules, and an empty complement. Generated projects declare "
            "no ship set; use make test there. Run before make test-ship in "
            "every fix round; make verify remains the full gate.\n"
        )
        return ExitCode.OK
    try:
        _ship_modules(_ROOT)
    except (config_loader.ConfigError, ValueError) as exc:
        return report(
            ExitCode.USAGE
            if isinstance(exc, config_loader.ConfigError)
            and config_loader.is_conflict(exc)
            else ExitCode.CONFIG,
            "test-fast: cannot select the ship-set complement",
            str(exc),
            "configure existing renderer modules in tests.ship_set; "
            "use make test in a project without a ship set",
        )
    # An importable -p plugin reaches xdist's worker interpreters; a plugin
    # instance passed only to pytest.main would filter the controller alone.
    return passthrough(int(pytest.main(args + ["-p", "fast_tests"])))


if __name__ == "__main__":
    finish(main())
