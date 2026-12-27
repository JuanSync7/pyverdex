#!/usr/bin/env python3
"""
title: Mirror-test scaffolding
summary: Creates tests/unit/<pkg>/test_<mod>.py for SOURCE=src/<pkg>/<mod>.py with a failing placeholder; refuses invalid paths, existing tests and colliding pytest import names before writing.
effect: writes
rerun: fixed-point
rerun_proof: template-test:tests/unit/scripts/test_new_test.py
"""

import fnmatch
import os
import shlex
import sys
import tomllib
from pathlib import Path

from exit_codes import ExitCode, finish, report

__all__ = ["main"]

_ROOT = Path(__file__).resolve().parents[1]
_USAGE = "usage: new_test.py src/<pkg>/<mod>.py\nCreates a failing mirror test; refuses overwrites and colliding pytest import names.\n"
_DEFAULT_NORECURSEDIRS = (
    "*.egg",
    ".*",
    "_darcs",
    "build",
    "CVS",
    "dist",
    "node_modules",
    "venv",
    "{arch}",
)


class _CollectionRefused(ValueError):
    """The collection scope cannot be read or cannot collect the mirror."""


class _CollisionRefused(ValueError):
    """A collected test already uses the mirror's import name."""


def _collected_tests(root: Path, target: Path) -> list[Path]:
    """List pytest's test files and refuse a mirror outside its collection scope."""
    project = root / "pyproject.toml"
    config = (
        tomllib.loads(project.read_text(encoding="utf-8")) if project.exists() else {}
    )
    options = config.get("tool", {}).get("pytest", {}).get("ini_options", {})

    def patterns(key: str, default: tuple[str, ...]) -> list[str]:
        value = options.get(key, default)
        if isinstance(value, str):
            return shlex.split(value)
        if not isinstance(value, (list, tuple)) or not all(
            isinstance(item, str) for item in value
        ):
            raise _CollectionRefused(
                "pyproject.toml pytest " + key + " must list strings"
            )
        return list(value)

    starts = [root / path for path in patterns("testpaths", ())] or [root]
    excluded = patterns("norecursedirs", _DEFAULT_NORECURSEDIRS)
    filenames = patterns("python_files", ("test_*.py", "*_test.py"))
    reachable = False
    reason = "mirror destination is outside pytest testpaths: " + str(target.parent)
    files = []

    def unreadable(error: OSError) -> None:
        raise _CollectionRefused(
            "cannot list pytest collection directory: " + str(error)
        )

    for start in starts:
        if target.is_relative_to(start):
            ignored = next(
                (
                    part
                    for part in target.relative_to(start).parts[:-1]
                    if any(fnmatch.fnmatch(part, pattern) for pattern in excluded)
                ),
                None,
            )
            if ignored is None:
                reachable = True
            else:
                reason = "pytest norecursedirs excludes mirror directory " + ignored
        if start.is_file():
            files.append(start)
            continue
        if not start.exists():
            continue
        for directory, dirs, names in os.walk(
            start, followlinks=True, onerror=unreadable
        ):
            current = Path(directory)
            # Keep aliases on independent branches: their package chains may differ.
            if any(
                current.resolve() == parent.resolve()
                for parent in current.parents
                if parent.is_relative_to(start)
            ):
                dirs[:] = []
                continue
            dirs[:] = sorted(
                name
                for name in dirs
                if not any(fnmatch.fnmatch(name, pattern) for pattern in excluded)
            )
            files.extend(
                current / name
                for name in sorted(names)
                if any(fnmatch.fnmatch(name, pattern) for pattern in filenames)
            )
    if not reachable:
        raise _CollectionRefused(reason)
    if not any(fnmatch.fnmatch(target.name, pattern) for pattern in filenames):
        raise _CollectionRefused(
            "pytest python_files excludes mirror file " + target.name
        )
    return files


def _destination(root: Path, source: str) -> Path:
    path = Path(source)
    if (
        path.is_absolute()
        or len(path.parts) < 3
        or path.parts[0] != "src"
        or path.suffix != ".py"
        or not all(part.isidentifier() for part in path.parts[1:-1])
        or not path.stem.isidentifier()
    ):
        raise ValueError("SOURCE must be a relative src/<pkg>/<mod>.py path")
    source_path = root / path
    if not source_path.resolve().is_relative_to(root / "src"):
        raise ValueError("SOURCE must stay inside src, including through links")
    if not source_path.is_file():
        raise ValueError("SOURCE must name an existing Python module")
    unit_root = root / "tests" / "unit"
    target = unit_root.joinpath(*path.parts[1:-1], "test_" + path.name)
    if not target.resolve().is_relative_to(unit_root):
        raise ValueError("the mirror destination must stay inside tests/unit")
    return target


def _import_name(path: Path) -> str:
    parts = [path.stem]
    parent = path.parent
    # Prepend mode qualifies only the contiguous regular-package ancestors.
    while parent.name.isidentifier() and (parent / "__init__.py").is_file():
        parts.insert(0, parent.name)
        parent = parent.parent
    return ".".join(parts)


def _refuse_collision(root: Path, target: Path) -> None:
    if target.exists():
        raise FileExistsError(str(target))
    name = _import_name(target)
    for existing in _collected_tests(root, target):
        if existing.name == target.name and _import_name(existing) == name:
            raise _CollisionRefused(
                "pytest import name "
                + name
                + " is already used by "
                + existing.relative_to(root).as_posix()
            )


def main(argv: list[str] | None = None, root: Path | None = None) -> ExitCode:
    """Create a failing mirror test, refusing overwrites and import collisions."""
    args = sys.argv[1:] if argv is None else list(argv)
    if args in (["-h"], ["--help"]):
        sys.stdout.write(_USAGE)
        return ExitCode.OK
    if len(args) != 1 or not args[0]:
        return report(
            ExitCode.USAGE,
            "new-test needs one source module",
            "the command line",
            "run make new-test SOURCE=src/<pkg>/<mod>.py",
        )
    base = (_ROOT if root is None else root).resolve()
    try:
        target = _destination(base, args[0])
        _refuse_collision(base, target)
        content = (
            '"""\n'
            "title: Unit test scaffold\n"
            "summary: Failing placeholder for the source module's behavior.\n"
            '"""\n\n'
            "import pytest\n\n"
            "pytestmark = pytest.mark.unit\n\n\n"
            "def test_behavior():\n"
            '    pytest.fail("Implement the source module behavior test")\n'
        )
        target.parent.mkdir(parents=True, exist_ok=True)
        # Exclusive creation protects authored tests even when two callers race.
        with open(target, "x", encoding="utf-8") as stream:
            stream.write(content)
    except FileExistsError:
        return report(
            ExitCode.USAGE,
            "new-test refuses to overwrite an existing test",
            "the mirror destination",
            "edit the existing test to cover the source behavior",
        )
    except _CollisionRefused as exc:
        return report(
            ExitCode.USAGE,
            "new-test refused a pytest import collision",
            str(exc),
            "rename the colliding test or the source module to give the mirror a distinct pytest import name, then retry",
        )
    except ValueError as exc:
        return report(
            ExitCode.USAGE,
            "new-test refused SOURCE",
            str(exc),
            "correct SOURCE or the pytest collection settings, then run make new-test SOURCE=src/<pkg>/<mod>.py inside the project",
        )
    except (OSError, RuntimeError) as exc:
        return report(
            ExitCode.FAILED,
            "new-test could not create the mirror test",
            str(exc),
            "check the source and destination permissions and links, then retry",
        )
    sys.stdout.write("created " + target.relative_to(base).as_posix() + "\n")
    return ExitCode.OK


if __name__ == "__main__":
    finish(main())
