"""
title: format_owners — one owner file per format, or a written reason there is none
kind: script
layer: n/a
summary: The pure judge behind tests/integration/test_format_owners_gate.py. config/project.json `format_owners` lists the eight formats CMP-29.S3 names (`FORMATS`, a closed vocabulary) in two maps: `owners` maps a format to the dotted config key that holds its owner file's path, and `reasons` maps a format to why it has no owner file yet and where its definition lives now. `judge(manifest, read)` returns one line per fault: a format in both maps or in neither, an id outside the list, a reason that is not a written sentence, an owner key the manifest does not hold or whose value is not a repo-relative path, a file `read` cannot use, a path whose real location is outside the root, and two formats that share one file (the same device and inode, so a symlink or hard link counts); an empty block fails every format, so a pass over zero items cannot happen. `load` gives the two maps through scripts/config_loader.py's KEYS rows, and `check` is `judge` over this tree with the loader's own `read`. It judges where a format's definition lives, never what the file says: each owner file's own reader does that. It starts no process and writes nothing.
effect: read-only
"""

# 3.6-safe and stdlib plus config_loader only, like the loader it reads through.

import io
import os
import posixpath
from typing import Any, Callable, Dict, List, Tuple

import config_loader

__all__ = ["FORMATS", "check", "judge", "load"]

# The closed vocabulary of formats whose definition must live in one file
# (issue 39). A new format is a decision, so it is added here and in
# config/project.json `format_owners` together; the gate refuses either alone.
FORMATS = (
    "agent-surface",
    "document-frontmatter",
    "eval-case",
    "eval-report",
    "gate-record",
    "module-header",
    "tool-spec",
    "traceability-matrix",
)

_BLOCK = ("format_owners",)
_OWNERS = ("format_owners", "owners")
_REASONS = ("format_owners", "reasons")
_WHERE = "config/project.json"


def _maps(manifest: Dict[str, Any]) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """The two maps of `format_owners`, typed by the loader's rows. Raises
    config_loader.ConfigError (NotSet or WrongValue) naming the key."""
    values = config_loader.resolve(
        manifest,
        config_loader.rows(_BLOCK, _OWNERS, _REASONS),
        _WHERE,
        environ={},
        stream=io.StringIO(),
    )
    return values[_OWNERS], values[_REASONS]


def _dotted(manifest: Dict[str, Any], key: str) -> Any:
    """The value at a dotted key of the manifest, or None when any step is absent."""
    node = manifest  # type: Any
    for part in key.split("."):
        if not isinstance(node, dict) or part not in node:
            return None
        node = node[part]
    return node


def _repo_path(value: Any) -> str:
    """The normalised repo-relative path, or "" when *value* is not one. What
    makes a value a repo path is the loader's rule (config_loader.is_repo_path);
    only the spelling is settled here, so "./a" and "a" read as one name, and a
    path that names no file ("." ) is refused."""
    if not config_loader.is_repo_path(value):
        return ""
    norm = posixpath.normpath(str(value))
    return "" if norm == "." else norm


def _identity(root: str) -> Callable[[str], Any]:
    """A function from a repo-relative path to the identity of the file it
    reaches: its device and inode, so a symlink or a hard link to another
    format's file is that file. A path whose real location is outside *root*
    raises config_loader.ConfigUnreadable: the gate fails closed on it."""
    top = os.path.realpath(root)

    def identify(rel: str) -> Any:
        if "\0" in rel:
            raise config_loader.ConfigUnreadable(
                repr(rel), ["%r holds a NUL, so it names no file" % rel]
            )
        real = os.path.realpath(os.path.join(root, rel))
        if real != top and not real.startswith(top + os.sep):
            raise config_loader.ConfigUnreadable(
                rel, ["%s resolves outside the repository root" % rel]
            )
        try:
            seen = os.stat(real)
        except OSError:
            return real  # unreadable: the reader reports why
        return (seen.st_dev, seen.st_ino)

    return identify


def judge(
    manifest: Dict[str, Any],
    read: Callable[[str], Any],
    identity: Callable[[str], Any] = lambda rel: rel,
) -> List[str]:
    """Every fault in the manifest's `format_owners` block, in a fixed order.

    *read* takes a repo-relative path and returns the parsed owner file, or
    raises config_loader.ConfigError when it cannot be used. *identity* maps a
    path to what makes two paths one file; the default, the path itself, is for
    a caller with no disk, and `check` passes the file's own identity."""
    owners, reasons = _maps(manifest)
    found = [
        "format_owners: %r is not one of the closed list of formats (%s)"
        % (name, ", ".join(FORMATS))
        for name in sorted(set(owners) | set(reasons))
        if name not in FORMATS
    ]
    shared = {}  # type: Dict[Any, List[str]]
    shown = {}  # type: Dict[Any, str]
    for name in FORMATS:
        owned, excused = name in owners, name in reasons
        if owned and excused:
            found.append(
                "format_owners: %s is listed in both owners and reasons; keep the "
                "owner file when there is one, the reason when there is not" % name
            )
            continue
        if not owned and not excused:
            found.append(
                "format_owners: %s is listed in neither owners nor reasons; give "
                "it the config key of its owner file or the reason it has none" % name
            )
            continue
        if excused:
            if (
                name == "agent-surface"
                and _dotted(manifest, "agent_surface.schema") is not None
            ):
                found.append(
                    "format_owners: agent-surface has agent_surface.schema; list it in owners"
                )
            reason = reasons[name]
            if not isinstance(reason, str) or not reason.strip():
                found.append(
                    "format_owners: the reason for %s is not a written sentence" % name
                )
            continue
        key = owners[name]
        if not isinstance(key, str) or not key.strip():
            found.append("format_owners: the owner of %s is not a config key" % name)
            continue
        value = _dotted(manifest, key)
        path = _repo_path(value)
        if not path:
            found.append(
                "format_owners: %s names config key %s, which does not hold a "
                "repo-relative file path in %s" % (name, key, _WHERE)
            )
            continue
        try:
            file_id = identity(path)
            read(path)
        except config_loader.ConfigError as exc:
            found.append(
                "format_owners: %s names config key %s and file %s, which cannot "
                "be used: %s" % (name, key, path, "; ".join(exc.lines))
            )
            continue
        shared.setdefault(file_id, []).append(name)
        shown.setdefault(file_id, path)
    found.extend(
        "format_owners: %s share one owner file, %s; each format needs its own"
        % (", ".join(shared[file_id]), shown[file_id])
        for file_id in sorted(shared, key=lambda k: shown[k])
        if len(shared[file_id]) > 1
    )
    return found


def load(root: str) -> Tuple[Dict[str, Any], Dict[str, Any]]:
    """The `owners` and `reasons` maps of *root*'s config/project.json."""
    return _maps(config_loader.read(root, _WHERE))


def check(root: str) -> List[str]:
    """`judge` over the manifest and owner files under *root*."""
    manifest = config_loader.read(root, _WHERE)
    return judge(manifest, lambda rel: config_loader.read(root, rel), _identity(root))
