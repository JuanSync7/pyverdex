"""
title: Read the paths a playbook lock records
kind: script
layer: n/a
summary: The one reader of the playbook lock file for every gate and job that must leave a recorded copy alone, and of the `playbook_copies` block of config/project.json. It also holds the strict JSON decode and the plain-relative-path predicate that scripts/playbook_copies.py shares, so the two cannot judge a lock differently. `read_lock` is the one on-disk rule for the lock and each path it records: every part is judged by lstat, only a path that does not exist is quiet, and a link, a non-directory parent, a non-regular leaf or a folder that cannot be searched is a refusal. It reads no vault and ends no process; stdlib-only and 3.6-safe because copier runs the document jobs under its own interpreter in a generated project, which scripts/playbook_copies.py cannot do.
effect: read-only
"""

# 3.6-safe and stdlib-only on purpose: scripts/jobs/restamp_docs.py and
# scripts/jobs/stamp_docs.py import this module and copier runs them under its
# own interpreter, where the host python3 may be 3.6.
import json
import os
import re
import stat
from typing import Any, Dict, FrozenSet, List, Tuple

import config_loader

__all__ = [
    "LOCK_SCHEMA",
    "LockUnreadable",
    "configured",
    "decode",
    "plain_relative",
    "read_lock",
    "real_paths",
    "recorded_paths",
]

# The shape scripts/playbook_copies.py writes: {schema, playbooks: {id: {digest,
# files: {root-relative path: sha256}}}}.
LOCK_SCHEMA = "keel-playbook-copies/1"
_BLOCK = "playbook_copies"
# The same three patterns scripts/playbook_copies.py holds a lock to; it is not
# imported here because that module needs a newer interpreter than copier's.
_HEX = re.compile(r"[0-9a-fA-F]{64}\Z")
_ID = re.compile(r"[A-Za-z0-9_-][A-Za-z0-9._-]*\Z")
_KEYS = (
    (_BLOCK, "copies_dir"),
    (_BLOCK, "lock"),
    (_BLOCK, "pins"),
)


class LockUnreadable(Exception):
    """The lock cannot be read, parsed or trusted; the message says why."""


def configured(root: str) -> Tuple[str, str, Dict[str, Any]]:
    """The copies directory, the lock path and the pins of *root*'s
    `playbook_copies` block, through scripts/config_loader.py. Raises
    config_loader.ConfigError for a manifest or value it refuses."""
    values = config_loader.resolve(
        config_loader.read(root),
        config_loader.rows(*_KEYS),
        config_loader.CONFIG_FILE,
    )
    return values[_KEYS[0]], values[_KEYS[1]], values[_KEYS[2]]


def plain_relative(path: object) -> bool:
    """True for a str that is a plain relative path and nothing else: no NUL,
    strictly encodable as UTF-8, no backslash, no empty, "." or ".." segment.

    This runs before any file system call, in the lock reader and in
    scripts/playbook_copies.py alike. The strict encoding is the point for a
    lone surrogate: U+D800 makes a call raise, but U+DC80 to U+DCFF is what the
    interpreter hands back for an undecodable byte and a call accepts it, so
    catching the error at the call would let the second range through."""
    if not isinstance(path, str) or not path or "\\" in path or "\x00" in path:
        return False
    try:
        path.encode("utf-8")
    except UnicodeEncodeError:  # noqa: DROP001 -- a path that cannot be encoded is the refusal this predicate returns
        return False
    return not any(part in ("", ".", "..") for part in path.split("/"))


def _inside(path: object, copies_dir: str) -> bool:
    # The prefix is the whole rule: a recorded path is skipped by a gate, so a
    # stray entry must never name a file outside the copies directory.
    return plain_relative(path) and str(path).startswith(copies_dir.rstrip("/") + "/")


def _no_duplicate(pairs: List[Tuple[str, Any]]) -> Dict[str, Any]:
    # json keeps the last of two equal member names, so the first would vanish
    # from a file a reviewer read.
    found = {}  # type: Dict[str, Any]
    for key, value in pairs:
        if key in found:
            raise ValueError("a member name appears twice")
        found[key] = value
    return found


def decode(data: bytes, shown: str) -> Any:
    """The JSON value of *data*, read strictly: UTF-8 only, a member name that
    appears twice at any depth refused, and nesting past the decoder's limit
    refused. Raises LockUnreadable naming *shown*, never another exception."""
    try:
        return json.loads(data.decode("utf-8"), object_pairs_hook=_no_duplicate)
    # RecursionError: the decoder recurses once per nesting level, so a file of
    # nothing but opening brackets would otherwise end the run in a traceback.
    except RecursionError as exc:
        raise LockUnreadable("%s nests too deep to read" % shown) from exc
    except ValueError as exc:  # JSONDecodeError and UnicodeError are ValueErrors
        raise LockUnreadable(
            "%s cannot be read as UTF-8 JSON (%s)" % (shown, exc)
        ) from exc


def _chain(root: str, relpath: str, subject: str, leaf: str) -> bool:
    """Raise LockUnreadable unless each existing folder from *root* to
    *relpath* is a real directory and an existing leaf is a regular file; False
    when the path does not exist, True when it is sound.

    One rule for the lock and for each path it records, because a gate skips
    what the lock records: a recorded link would take its target, which may sit
    anywhere in the tree, out of the gate's reach, a recorded directory would
    take a whole tree, and a lock under a linked folder is a lock the copy tool
    refuses. Everything is judged by lstat and nothing is opened: opening a fifo
    blocks. A path that does not exist is the copy check's finding, not this
    reader's, so only "does not exist" ends the walk quietly; any other error
    (a folder that cannot be searched) is a refusal, never "no lock".
    *subject* names what is judged in a refusal; *leaf* says what the last
    part must be."""
    current = root
    parts = relpath.split("/")
    for index, part in enumerate(parts):
        current = os.path.join(current, part)
        try:
            mode = os.lstat(current).st_mode
        except FileNotFoundError:  # noqa: DROP001 -- a path not on disk is the copy check's finding and not a link, so the walk ends
            return False
        except OSError as exc:
            raise LockUnreadable(
                "%s cannot be inspected (%s)"
                % (subject, exc.strerror or type(exc).__name__)
            ) from exc
        if stat.S_ISLNK(mode):
            raise LockUnreadable("%s is or lies under a symlink" % subject)
        if index < len(parts) - 1 and not stat.S_ISDIR(mode):
            raise LockUnreadable(
                "%s lies under something that is not a directory" % subject
            )
        if index == len(parts) - 1 and not stat.S_ISREG(mode):
            raise LockUnreadable("%s is not a regular %s" % (subject, leaf))
    return True


def _hash(value: object) -> bool:
    return isinstance(value, str) and _HEX.match(value) is not None


def read_lock(root: str, copies_dir: str, lock: str) -> FrozenSet[str]:
    """The root-relative paths the lock at *lock* records, as a set; empty when
    the lock does not exist. The whole reading of a lock as one function of its
    three inputs, so that no other reader can judge it differently.

    Raises LockUnreadable for a lock that is not under real directories, is a
    link or is not a file, cannot be inspected, read or parsed, is not the shape
    scripts/playbook_copies.py writes, records a path outside its playbook's
    folder of *copies_dir*, or records a path that is or lies under a link or is
    not a regular file."""
    for path in (copies_dir, lock):
        if not plain_relative(path):
            raise LockUnreadable(
                "the configured path %r is not a plain relative path" % (path,)
            )
    # A lock at an unsearchable place cannot be told from no lock by its
    # absence, so the walk refuses it; lstat before open also keeps a fifo shut.
    if not _chain(root, lock, "%s" % lock, "file"):
        return frozenset()
    try:
        with open(os.path.join(root, lock), "rb") as fh:
            data = fh.read()
    # strerror and not the exception text: an OSError's text carries the
    # absolute path of the checkout.
    except OSError as exc:
        raise LockUnreadable(
            "%s cannot be read (%s)" % (lock, exc.strerror or type(exc).__name__)
        ) from exc
    value = decode(data, lock)
    if not isinstance(value, dict) or value.get("schema") != LOCK_SCHEMA:
        raise LockUnreadable("%s is not a %s lock" % (lock, LOCK_SCHEMA))
    rows = value.get("playbooks")
    if set(value) != {"schema", "playbooks"} or not isinstance(rows, dict):
        raise LockUnreadable("%s has no playbooks table" % lock)
    found = set()
    for name, row in rows.items():
        if not isinstance(name, str) or _ID.match(name) is None:
            raise LockUnreadable(
                "%s: playbook id %r is not a plain name" % (lock, name)
            )
        files = row.get("files") if isinstance(row, dict) else None
        if (
            set(row if isinstance(row, dict) else ()) != {"digest", "files"}
            or not _hash(row["digest"])
            or not isinstance(files, dict)
        ):
            raise LockUnreadable(
                "%s: playbook %r needs a sha256 digest and a files table" % (lock, name)
            )
        folder = copies_dir.rstrip("/") + "/" + name + "/"
        for path, digest in files.items():
            if not _inside(path, copies_dir) or not path.startswith(folder):
                raise LockUnreadable(
                    "%s records %r, which is outside the folder %s of playbook %r"
                    % (lock, path, folder, name)
                )
            if not _hash(digest):
                raise LockUnreadable(
                    "%s: %r needs a sha256 hex string as its hash" % (lock, path)
                )
            found.add(path)
    for path in sorted(found):
        _chain(root, path, "%s records %r, which" % (lock, path), "file")
    return frozenset(found)


def recorded_paths(root: str) -> FrozenSet[str]:
    """The paths the configured lock of *root* records (see read_lock); raises
    config_loader.ConfigError for a config it refuses."""
    copies_dir, lock, _pins = configured(root)
    return read_lock(root, copies_dir, lock)


def real_paths(root: str, recorded: FrozenSet[str]) -> FrozenSet[str]:
    """The real path of each of *recorded*, for a writer to compare with the
    real path of a file it is about to write. A name is no proof of what a
    write reaches: an unrecorded link, or the plain name of a recorded template
    twin, can lead to a recorded copy."""
    return frozenset(os.path.realpath(os.path.join(root, path)) for path in recorded)
