"""
title: Skipped inputs
summary: Records a file a scan could not read as a path, a stage and a reason, so the audit can carry it into the state, the log and the report.
layer: n/a

A scan that meets an unreadable or unparseable file goes on with the rest,
but the file is named: a report over part of a project must say which part
it left out.
"""

from __future__ import annotations

from pathlib import Path
from typing import Optional

Skipped = list[dict[str, str]]


def note(skipped: Optional[Skipped], path: Path, stage: str, exc: Exception) -> None:
    """Append *path* to *skipped* with the stage that met it and why."""
    if skipped is None:
        return
    reason = f"{type(exc).__name__}: {exc}"
    skipped.append({"path": str(path), "stage": stage, "reason": reason[:200]})


def merge(into: Skipped, more: Optional[Skipped]) -> None:
    """Add *more* to *into*, each (path, stage) pair once."""
    seen = {(s["path"], s["stage"]) for s in into}
    for item in more or []:
        if (item["path"], item["stage"]) not in seen:
            seen.add((item["path"], item["stage"]))
            into.append(item)
