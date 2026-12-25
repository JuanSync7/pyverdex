"""
title: Checkpointer implementations
layer: backend
public_api: no
summary: In-memory and JSON-file Checkpointer backends share completed-effect save fallback: an unsaved result attempts a refusal marker with this run's context; fallback read and save failures preserve the original error. If storage rejects the marker too, the older snapshot remains and permits replay. Unsafe or oversized file keys raise ValueError. FileCheckpointer.hold gives a key to one run at a time through a kernel lock on the empty <key>.lock beside the snapshot: a second run is refused as RunBusy, and the lock goes with the process that held it, so a crashed run blocks nobody.
effect: writes
rerun: fixed-point
rerun_proof: test:tests/integration/test_runtime_durability.py
"""

from __future__ import annotations

import contextlib
import copy
import json
import os
import string
from typing import Iterator, Optional

from scripts import atomic_write

from .contracts import MODEL_CALL, WRITES, Checkpointer, ResumeRefused, RunBusy

__all__ = ["MemoryCheckpointer", "FileCheckpointer"]

# A key is its file name, so it must be one a second key cannot also produce.
# Rewriting an unsafe character made "a b" and "a_b" one file; refusing it keeps
# every key's file its own, on every filesystem, with no path separator in it.
# Lower case only: "Job" and "job" are one file on a case-insensitive filesystem.
_SAFE = frozenset(string.ascii_lowercase + string.digits + "._-")
# A file name is at most 255 bytes on the common filesystems; the key plus its
# suffix must fit, with room left for a longer one, so an oversized key is
# refused here by name rather than failing later with an OS error.
MAX_KEY_LENGTH = 128


def initial_context(state):
    """Keep the initial public JSON state for a marker with no prior snapshot.

    Capture it before bodies can mutate nested values. An initial state JSON
    cannot hold contributes no context; it must not prevent a step from running.
    """
    try:
        return json.loads(json.dumps(state))
    except (TypeError, ValueError, OverflowError, RecursionError):  # noqa: DROP001 -- an unserializable initial state cannot be marker context
        return {}


def save_boundary(
    checkpointer,
    key,
    step,
    snapshot,
    initial_state,
    *,
    executed,
    prior_in_run,
    error=None,
):
    """Save a boundary; on failure mark a finished authorized effect as unsafe.

    Only a failed result save reads prior context, and only when this invocation
    saved or resumed it. Otherwise a leftover snapshot could lend another run's
    approval flags to the marker. Healthy boundaries add no read or write.
    If both saves fail the previous snapshot remains, allowing replay.
    Process interrupts during storage operations propagate directly.
    """
    effect_ran = executed and step.effect in (WRITES, MODEL_CALL)
    try:
        checkpointer.save(key, snapshot)
    except Exception as save_error:
        original = save_error if error is None else error
        failures = [save_error]
        if effect_ran:
            previous = None
            if prior_in_run:
                try:
                    previous = checkpointer.load(key)
                except Exception as load_error:  # noqa: BLE001 -- fallback reads must not replace the original error or prevent the marker attempt
                    failures.insert(0, load_error)
            context = (
                previous
                if previous is not None
                else {"state": initial_state, "trace": []}
            )
            marker = {
                "cursor": step.name,
                "result_not_saved": True,
                "state": context["state"],
                "trace": context["trace"],
            }
            try:
                checkpointer.save(key, marker)
            except Exception as marker_error:  # noqa: BLE001 -- marker failures must be chained to the original error
                failures.insert(0, marker_error)
        # Append to each existing explicit cause chain rather than replacing an
        # encoder's or predicate's own cause. A store can raise the same object
        # twice; linking it to itself would make the traceback cyclic.
        for failure in failures:
            tail = original
            seen = {id(tail)}
            while tail.__cause__ is not None and id(tail.__cause__) not in seen:
                tail = tail.__cause__
                seen.add(id(tail))
            candidate = failure
            linked = set()
            while candidate is not None and id(candidate) not in linked:
                linked.add(id(candidate))
                candidate = candidate.__cause__
            if not seen.intersection(linked):
                tail.__cause__ = failure
        if error is None:
            raise
        raise original  # noqa: B904 -- causes are linked above; an explicit re-raise cause would replace them


def save_step_done(
    checkpointer,
    key,
    step,
    state,
    trace,
    routing_error,
    initial_state,
    *,
    executed,
    prior_in_run,
):
    """Save a finished result for a routing retry through the boundary fallback."""
    save_boundary(
        checkpointer,
        key,
        step,
        {"cursor": step.name, "step_done": True, "state": state, "trace": trace},
        initial_state,
        executed=executed,
        prior_in_run=prior_in_run,
        error=routing_error,
    )


def check_result_saved(snapshot, where, plan):
    """Refuse an unsaved result before steps or predicates."""
    if snapshot.get("result_not_saved"):
        raise ResumeRefused(
            "step %r in plan %r finished but its result could not be saved"
            % (snapshot["cursor"], plan),
            where,
            "inspect what the step wrote or spent and reconcile its effects; "
            "clearing the checkpoint starts again from the first step and "
            "repeats the earlier steps too",
        )


class MemoryCheckpointer(Checkpointer):
    """Process-local checkpointer: keeps snapshots in a dict (deep-copied).

    Good for tests and single-process pauses. Holds arbitrary Python state (no
    JSON constraint), but does not survive process exit -- use FileCheckpointer
    for crash recovery across processes.
    """

    def __init__(self):
        self._store = {}

    def save(self, key, snapshot):
        """Store a deep copy of ``snapshot`` so later state mutation can't bleed in."""
        self._store[key] = copy.deepcopy(snapshot)

    def load(self, key):
        """Return a deep copy of the snapshot under ``key`` (or None)."""
        snap = self._store.get(key)
        return copy.deepcopy(snap) if snap is not None else None

    def clear(self, key):
        """Drop the snapshot under ``key`` if present."""
        self._store.pop(key, None)


def _open_lock(path: str) -> int:
    """Open the lock file *path*, made if absent. It holds no data, so its mode
    is the umask's; one another user made may be read-only to this one, which
    is enough to lock it on a local filesystem (NFS wants it writable)."""
    flags = os.O_CREAT | os.O_CLOEXEC | os.O_NOFOLLOW
    try:
        return os.open(path, os.O_RDWR | flags, 0o666)
    except PermissionError:
        return os.open(path, os.O_RDONLY | flags, 0o666)


class FileCheckpointer(Checkpointer):
    """JSON-file checkpointer for cross-process crash recovery.

    Each ``key`` is a ``<key>.json`` file under a directory; a key holding a
    character outside ``a-z0-9._-``, an empty key or one longer than
    ``MAX_KEY_LENGTH`` characters raises ValueError, so no two keys can name one
    file, on a case-insensitive filesystem too. State must be
    JSON-serialisable (the price of surviving a process exit). Writes are atomic
    (temp file + rename) so a crash mid-write can't corrupt the snapshot.
    """

    def __init__(self, directory: str):
        self.directory = directory
        os.makedirs(directory, exist_ok=True)

    def _path(self, key):
        if (
            not isinstance(key, str)
            or not key
            or len(key) > MAX_KEY_LENGTH
            or not set(key) <= _SAFE
        ):
            suggestion = (
                "".join(c if c in _SAFE else "_" for c in str(key).lower())[
                    :MAX_KEY_LENGTH
                ]
                or "run"
            )
            raise ValueError(
                "checkpoint key %r is not a file name of its own: a key is "
                "1 to %d lower-case letters, digits, '.', '_' and '-' only "
                "(a-z0-9._-); pass a key such as %r" % (key, MAX_KEY_LENGTH, suggestion)
            )
        return os.path.join(self.directory, key + ".json")

    def where(self, key):
        """The snapshot file under ``key``, which a user removes to start afresh."""
        return self._path(key)

    @contextlib.contextmanager
    def hold(self, key) -> Iterator[None]:
        """Hold ``key`` until the block ends, or raise RunBusy at once while
        another run does. The lock file stays: removing it would let a run that
        already opened it and one that makes a new one both hold the key."""
        import fcntl  # POSIX only, and only a run that holds a key needs it

        where = self._path(key)
        fd = _open_lock(where[: -len(".json")] + ".lock")
        try:
            try:
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except BlockingIOError as exc:
                raise RunBusy(
                    "another run is working from this checkpoint",
                    where,
                    "wait for that run to end, or stop it, then run again; "
                    "a run that crashed holds nothing",
                ) from exc
            yield
        finally:
            os.close(fd)

    def save(self, key, snapshot):
        """Atomically write ``snapshot`` as JSON (scripts/atomic_write.py)."""
        text = json.dumps(snapshot, sort_keys=True)
        atomic_write.write_atomic(self._path(key), text, mode=0o600)

    def load(self, key) -> Optional[dict]:
        """Return the JSON snapshot under ``key``, or None if absent."""
        path = self._path(key)
        if not os.path.exists(path):
            return None
        with open(path, encoding="utf-8") as fh:
            return json.load(fh)

    def clear(self, key):
        """Remove the snapshot file under ``key`` if present."""
        path = self._path(key)
        if os.path.exists(path):
            os.remove(path)
