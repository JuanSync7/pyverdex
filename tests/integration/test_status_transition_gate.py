"""
title: Integration — document statuses respect every ancestor of their id
kind: tests
layer: n/a
summary: Reads the git history and fails a document whose status went backwards: a retired document reopened, or an accepted decision undone. A document is followed by its id, so moving the file does not hide the change.

`status_transitions.exempt` excuses an id with a reason, and only while it has a
finding. Old versions that cannot be read, or have no id, are counted but not judged;
check_A owns unreadable current documents. No git, no commit, a shallow history or no
governed document is a stated skip. The cases that plant each fault are in
test_status_transition_gate_proof.py, which stays in the template.

Plan: reproduce review findings in temporary repositories, pin history scope
and format, align exclusions and empty-history handling, then verify both runtimes.
Full-run cost on this repository (2026-12-23, Python 3.11): 1.683 s,
4,169 unique blobs, 3,189 past documents and 3,246 status comparisons.
"""

import os
import subprocess
import sys
import time
from pathlib import Path
from typing import Any, Callable, Collection, Iterator, Mapping, cast

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))

import changed_cache  # noqa: E402
import child_env  # noqa: E402
import config_loader  # noqa: E402
import corpus_level  # noqa: E402
import git_tree  # noqa: E402
from document_kinds_data import DOCUMENT_KINDS  # noqa: E402

pytestmark = pytest.mark.integration

_STATUSES = {status for row in DOCUMENT_KINDS.values() for status in row["statuses"]}


# CONVENTIONS section 1 declares vocabularies, not a total order. Only these
# lifecycle commitments refuse moves; draft/stable/template remain unordered.
_RETIRED = frozenset({"superseded", "deprecated"})
_ADR_AFTER_ACCEPTED = _RETIRED | {"accepted"}


def _refused(before: str, after: str, kind: str) -> bool:
    return (before in _RETIRED and after not in _RETIRED) or (
        kind == "adr" and before == "accepted" and after not in _ADR_AFTER_ACCEPTED
    )


def _git(
    root: Path,
    timeout: float,
    *args: str,
    data: bytes | None = None,
    env: Mapping[str, str] | None = None,
) -> subprocess.CompletedProcess[bytes]:
    """One bounded git read, with no configured filters executed."""
    return subprocess.run(
        cast(Callable[..., list[str]], git_tree.read_only_argv)(
            str(root), "--no-replace-objects", *args, filter_drivers=()
        ),
        cwd=root,
        env=child_env.build_child_env(extra=env),
        input=data,
        capture_output=True,
        timeout=timeout,
    )


def _metadata(data: bytes) -> dict[str, str] | None:
    try:
        return corpus_level.frontmatter_keys(data.decode("utf-8-sig"))
    except UnicodeError:  # noqa: DROP001 -- bytes that are no UTF-8 text hold no front matter, so no status
        return None


def _governed(path: str, meta: dict[str, str] | None) -> bool:
    return bool(corpus_level.is_governed(path.split("/")[0], Path(path).name, meta))


def _in_scope(root: Path, path: str, leave_out: Collection[str]) -> bool:
    """Apply the same directory exclusions to historical and current paths."""
    return not any(
        part in corpus_level.WALK_SKIP_DIRS for part in path.split("/")[:-1]
    ) and not corpus_level.is_left_out(str(root), path, leave_out)


def _history_objects(raw: bytes) -> dict[str, dict[str, str]]:
    """Map unique blob ids to their historical paths and witness commits."""
    objects: dict[str, dict[str, str]] = {}
    commit = ""
    fields = iter(raw.split(b"\0"))
    for field in fields:
        field = field.lstrip(b"\n")
        if field.startswith(b"commit "):
            commit = field[7:].decode("ascii")
        elif field.startswith(b":"):
            parts = field.split()
            assert len(parts) == 5, "malformed git log raw record"
            path = next(fields).decode("utf-8", "surrogateescape")
            oid = parts[3].decode("ascii")
            if parts[1] in (b"100644", b"100755") and oid.strip("0"):
                objects.setdefault(oid, {})[path] = commit
    return objects


def _batch_blobs(
    root: Path,
    timeout: float,
    objects: dict[str, dict[str, str]],
    env: Mapping[str, str] | None,
) -> Iterator[tuple[str, bytes]]:
    """Read each unique historical blob once through a single child."""
    proc = _git(
        root,
        timeout,
        "cat-file",
        "--batch",
        data="".join(oid + "\n" for oid in objects).encode("ascii"),
        env=env,
    )
    assert proc.returncode == 0, "git cat-file failed; repair the object store"
    offset = 0
    for oid in objects:
        end = proc.stdout.index(b"\n", offset)
        header = proc.stdout[offset:end].split()
        assert len(header) == 3 and header[:2] == [oid.encode(), b"blob"], (
            "missing history blob"
        )
        size = int(header[2])
        offset = end + 1
        yield oid, proc.stdout[offset : offset + size]
        offset += size
        assert proc.stdout[offset : offset + 1] == b"\n", "truncated history blob"
        offset += 1
    assert offset == len(proc.stdout), "unexpected history batch output"


def status_findings(root: Path, env: Mapping[str, str] | None = None) -> dict[str, Any]:
    """Judge current documents against every status recorded for their id."""
    started = time.monotonic()
    policy = config_loader.resolve(
        config_loader.read(str(root)),
        config_loader.rows(
            ("status_transitions", "exempt"),
            ("tests", "child_timeout_seconds"),
            ("document_kinds", "extra"),
            ("document_kinds", "extra_homes"),
        ),
        config_loader.CONFIG_FILE,
        environ={},
    )
    exempt = policy[("status_transitions", "exempt")]
    timeout = policy[("tests", "child_timeout_seconds")]
    # A project kind may leave a retired status for one only that kind has.
    statuses = _STATUSES.union(
        *(row["statuses"] for row in policy[("document_kinds", "extra")].values())
    )
    # The kinds a project may keep outside the usual governed folders, by the
    # rule test_document_kinds_gate.py judges homes with.
    widened = {
        *policy[("document_kinds", "extra")],
        *policy[("document_kinds", "extra_homes")],
    }

    def judged(path: str, meta: dict[str, str] | None) -> bool:
        return _governed(path, meta) or bool(meta and meta.get("kind") in widened)

    result: dict[str, Any] = {
        "skip": None,
        "findings": [],
        "past_documents": 0,
        "ignored_blobs": 0,
        "blobs": 0,
        "comparisons": 0,
    }
    try:
        if (
            cast(Callable[..., str | None], git_tree.repository_directory)(
                str(root), env=child_env.build_child_env(extra=env)
            )
            is None
        ):
            result["skip"] = "no git repository; document history unavailable"
            return result
        head = _git(root, timeout, "rev-parse", "--verify", "-q", "HEAD", env=env)
    except FileNotFoundError:
        result["skip"] = "no git on PATH; document history unavailable"
        return result
    if head.returncode == 1:
        # git_tree.head_commit distinguishes unborn HEAD this way; keep these
        # reads bounded too, so corruption cannot masquerade as absent history.
        branch = _git(root, timeout, "symbolic-ref", "-q", "HEAD", env=env)
        assert branch.returncode == 0, "cannot resolve HEAD branch; repair git history"
        ref = _git(
            root,
            timeout,
            "show-ref",
            "--verify",
            "-q",
            branch.stdout.decode("utf-8", "surrogateescape").strip(),
            env=env,
        )
        if ref.returncode == 1:
            result["skip"] = "no commit; document history unavailable"
            return result
        raise AssertionError("HEAD branch is unreadable; repair git history")
    assert head.returncode == 0, "cannot resolve HEAD; repair git history"
    shallow = _git(root, timeout, "rev-parse", "--is-shallow-repository", env=env)
    assert shallow.returncode == 0, "cannot determine whether history is shallow"
    if shallow.stdout.strip() == b"true":
        result["skip"] = (
            "shallow history; fetch full history (fetch-depth 0 / GIT_DEPTH 0)"
        )
        return result
    log = _git(
        root,
        timeout,
        "-c",
        "log.follow=false",
        "-c",
        "core.quotePath=false",
        "log",
        "--encoding=UTF-8",
        "HEAD",
        "--root",
        "--full-history",
        "--diff-merges=separate",
        "--relative",
        "--raw",
        "-z",
        "--no-abbrev",
        "--no-abbrev-commit",
        "--no-renames",
        "--no-color",
        "--no-show-signature",
        "--no-ext-diff",
        "--no-textconv",
        "--no-mailmap",
        "--no-decorate",
        "--no-notes",
        "--ignore-submodules=all",
        "-O" + os.devnull,
        "--format=%x00commit %H%x00",
        "--",
        ":(glob)**/*.md",
        ":(glob)**/*.md.jinja",
        env=env,
    )
    assert log.returncode == 0, "cannot list document history; repair git history"
    objects = _history_objects(log.stdout)
    result["blobs"] = len(objects)
    leave_out = cast(Callable[..., Any], changed_cache.left_out_trees)(str(root)).dirs
    past: dict[str, set[tuple[str, str, str]]] = {}
    governed_history = False
    for oid, data in _batch_blobs(root, timeout, objects, env):
        meta = _metadata(data)
        if not any(
            _in_scope(root, path, leave_out) and judged(path, meta)
            for path in objects[oid]
        ):
            continue
        governed_history = True
        if not meta or not meta.get("id") or meta.get("status") not in statuses:
            result["ignored_blobs"] += 1
            continue
        result["past_documents"] += 1
        past.setdefault(meta["id"], set()).add(
            (meta["status"], meta.get("kind", ""), next(iter(objects[oid].values())))
        )
    findings = result["findings"]
    if not result["past_documents"]:
        if governed_history:
            findings.append(
                "zero past governed documents; document history judged nothing"
            )
        elif not exempt:
            result["skip"] = (
                "no committed governed documents; no status history to judge"
            )
            return result
    refused_ids = set()
    for path in corpus_level.walk_markdown(
        str(root), (".md", ".md.jinja"), leave_out=leave_out
    ):
        if not _in_scope(root, path, leave_out):
            continue
        try:
            meta = _metadata((Path(root) / path).read_bytes())
        except OSError:  # noqa: DROP001 -- check_A owns a current document nobody can read
            continue
        if not meta or not judged(path, meta) or meta.get("status") not in statuses:
            continue
        identity = meta.get("id")
        for before, kind, commit in sorted(past.get(identity or "", ())):
            result["comparisons"] += 1
            if _refused(before, meta["status"], kind):
                refused_ids.add(identity)
                if identity not in exempt:
                    findings.append(
                        "%s (%s): %s -> %s refused from ancestor %s; restore the status or explain status_transitions.exempt"
                        % (path, identity, before, meta["status"], commit[:12])
                    )
    for identity in sorted(set(exempt) - refused_ids):
        findings.append(
            "status_transitions.exempt: %s excuses nothing; remove it" % identity
        )
    result["seconds"] = round(time.monotonic() - started, 3)
    return result


def test_document_status_history() -> None:
    result = status_findings(_ROOT)
    print("document status history:", result)  # noqa: T201 -- report ignored-history counts and scan cost.
    if result["skip"]:
        pytest.skip(result["skip"])
    assert not result["findings"], "\n".join(result["findings"])
