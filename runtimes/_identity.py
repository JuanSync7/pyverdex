"""
title: Request identity of a durable run
layer: backend
public_api: no
summary: What binds a resume to the request that made the snapshot, shared by every engine: identity_record turns the request fields an agent declares into canonical JSON plus a SHA-256 digest of it, stamp makes a checkpointer record it in every snapshot it saves, and check_resume refuses a resume, as ResumeRefused naming the differing field, when the snapshot's identity differs from the resuming request's, when the snapshot records none (an old snapshot is refused, not trusted), or when the resume names none.
"""

from __future__ import annotations

import hashlib
import json
from typing import Mapping, Optional

from .contracts import Checkpointer, ResumeRefused

__all__ = ["identity_record", "stamp", "check_resume"]

_NOT_RECORDED = "<not recorded>"


def identity_record(identity: Mapping[str, object]) -> dict:
    """The canonical form of a request identity: its fields as JSON values
    (a tuple is a list, key order is irrelevant) and the SHA-256 of their
    sorted compact JSON. A value JSON cannot hold raises TypeError, so an
    identity never silently compares by a lossy string."""
    fields = json.loads(json.dumps(dict(identity), sort_keys=True))
    canonical = json.dumps(fields, sort_keys=True, separators=(",", ":"))
    return {
        "digest": hashlib.sha256(canonical.encode("utf-8")).hexdigest(),
        "fields": fields,
    }


class _Stamped(Checkpointer):
    """The checkpointer *inner*, saving each snapshot with the run's identity."""

    def __init__(self, inner: Checkpointer, record: dict) -> None:
        self._inner = inner
        self._record = record

    def save(self, key, snapshot):
        self._inner.save(key, dict(snapshot, identity=self._record))

    def load(self, key):
        return self._inner.load(key)

    def clear(self, key):
        self._inner.clear(key)

    def where(self, key):
        return self._inner.where(key)

    def hold(self, key):
        return self._inner.hold(key)


def stamp(
    checkpointer: Optional[Checkpointer], identity: Optional[Mapping[str, object]]
):
    """*checkpointer*, recording *identity* in every snapshot it saves; itself
    when there is no checkpointer or no identity to record."""
    if checkpointer is None or identity is None:
        return checkpointer
    return _Stamped(checkpointer, identity_record(identity))


def _shown(fields: Mapping[str, object], name: str) -> str:
    return repr(fields[name]) if name in fields else _NOT_RECORDED


def check_resume(
    snapshot: Mapping[str, object], identity: Optional[Mapping[str, object]], where: str
) -> None:
    """Pass a resume of the snapshot (kept at *where*) made for the request
    *identity*. Raises ResumeRefused when the resume names no identity, when
    the snapshot records none, or when the two differ, naming each differing
    field with its saved and its asked value."""
    start = "remove %s to start afresh" % where
    if identity is None:
        raise ResumeRefused(
            "a resume names no request identity, so it cannot be tied to the saved run",
            where,
            "pass the identity of the request that resumes (run(..., identity=...)), or "
            + start,
        )
    saved = snapshot.get("identity")
    if (
        not isinstance(saved, dict)
        or not isinstance(saved.get("fields"), dict)
        or "digest" not in saved
    ):
        raise ResumeRefused(
            "the saved run records no request identity, so it cannot be tied to this request",
            where,
            start,
        )
    asked = identity_record(identity)
    if saved["digest"] == asked["digest"]:
        return
    was, now = saved["fields"], asked["fields"]
    differing = sorted(
        name
        for name in set(was) | set(now)
        if was.get(name, _NOT_RECORDED) != now.get(name, _NOT_RECORDED)
        or (name in was) != (name in now)
    )
    detail = [
        "%s was %s in the saved run and is %s in this request"
        % (name, _shown(was, name), _shown(now, name))
        for name in differing
    ] or ["its identity digest differs though no field does"]
    raise ResumeRefused(
        "the saved run was made for another request: " + "; ".join(detail),
        where,
        "run again with the saved request to resume it, or " + start,
    )
