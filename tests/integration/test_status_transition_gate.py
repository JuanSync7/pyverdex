"""
title: Integration — document statuses respect every ancestor of their id
kind: tests
layer: n/a
summary: Refuses reopening retired documents and undoing accepted ADRs, following ids across moves within the project root and outside declared excluded trees. History is read in one log with pinned options and one deduplicated cat-file batch, bounded by tests.child_timeout_seconds. Unreadable historical blobs and missing ids are counted, not judged; check_A owns unreadable current documents. Reasoned status_transitions.exempt entries excuse only ids with findings. Ships to generated projects; no git, no repository, no commit, shallow history and no committed governed documents are stated skips.

Plan: reproduce review findings in temporary repositories, pin history scope
and format, align exclusions and empty-history handling, then verify both runtimes.
Full-run cost on this repository (2026-12-23, Python 3.11): 1.683 s,
4,169 unique blobs, 3,189 past documents and 3,246 status comparisons.
"""

import json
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

from hermetic_git import git_env_vars  # noqa: E402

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


@pytest.fixture
def toy(tmp_path: Path) -> Any:
    env = child_env.build_child_env(
        extra=cast(Callable[[Path], dict[str, str]], git_env_vars)(tmp_path)
    )
    timeout = config_loader.resolve(
        config_loader.read(str(_ROOT)),
        config_loader.rows(("tests", "child_timeout_seconds")),
        config_loader.CONFIG_FILE,
    )[("tests", "child_timeout_seconds")]

    def git(*args: str) -> bytes:
        proc = subprocess.run(
            cast(Callable[..., list[str]], git_tree.read_only_argv)(
                str(tmp_path), *args, filter_drivers=()
            ),
            cwd=tmp_path,
            env=child_env.build_child_env(extra=env),
            capture_output=True,
            timeout=timeout,
        )
        assert proc.returncode == 0, "toy git failed: " + " ".join(args)
        return proc.stdout

    git("init", "-q")
    (tmp_path / "config").mkdir()
    (tmp_path / "config/project.json").write_text(
        json.dumps(
            {
                "status_transitions": {"exempt": {}},
                "tests": {"child_timeout_seconds": timeout},
            }
        ),
        encoding="utf-8",
    )
    (tmp_path / "docs").mkdir()

    def write(
        status: str,
        kind: str = "adr",
        name: str = "record.md",
        identity: str = "decision",
    ) -> Path:
        path = tmp_path / "docs" / name
        path.write_text(
            "---\nid: %s\nkind: %s\nstatus: %s\n---\n" % (identity, kind, status),
            encoding="utf-8",
        )
        return path

    def commit() -> None:
        git("add", ".")
        git("commit", "-q", "-m", "test: record document")

    return tmp_path, git, write, commit


def test_committed_rollback_stays_red_and_correction_goes_green(toy: Any) -> None:
    root, _git, write, commit = toy
    write("accepted")
    commit()
    write("proposed")
    commit()
    assert status_findings(root)["findings"]
    write("accepted")
    assert status_findings(root)["findings"] == []


def test_document_status_history() -> None:
    result = status_findings(_ROOT)
    print("document status history:", result)  # noqa: T201 -- report ignored-history counts and scan cost.
    if result["skip"]:
        pytest.skip(result["skip"])
    assert not result["findings"], "\n".join(result["findings"])


@pytest.mark.parametrize("kind", ["adr", "doc"])
@pytest.mark.parametrize("before", sorted(_STATUSES))
@pytest.mark.parametrize("after", sorted(_STATUSES))
def test_each_vocabulary_move(toy: Any, kind: str, before: str, after: str) -> None:
    root, _git, write, commit = toy
    write(before, kind)
    commit()
    write(after, kind)
    result = status_findings(root)
    refused = {
        "superseded": {"draft", "stable", "template", "proposed", "accepted"},
        "deprecated": {"draft", "stable", "template", "proposed", "accepted"},
    }
    if kind == "adr":
        refused["accepted"] = {"draft", "stable", "template", "proposed"}
    assert bool(result["findings"]) == (after in refused.get(before, set()))
    assert result["skip"] is None


def test_rename_follows_id_not_path(toy: Any) -> None:
    root, git, write, commit = toy
    write("accepted")
    commit()
    git("mv", "docs/record.md", "docs/moved.md")
    write("proposed", name="moved.md")
    assert "docs/moved.md" in "\n".join(status_findings(root)["findings"])


@pytest.mark.parametrize(
    ("name", "judged"),
    [("build/record.md", False), ("nested/build/record.md", False), ("build.md", True)],
)
def test_walk_skip_scope_matches_history_and_current(
    toy: Any, name: str, *, judged: bool
) -> None:
    root, git, write, commit = toy
    write("stable", kind="doc", name="anchor.md", identity="anchor")
    (root / "docs" / name).parent.mkdir(parents=True, exist_ok=True)
    write("accepted", name=name)
    commit()
    write("proposed", name=name)
    assert bool(status_findings(root)["findings"]) == judged
    git("mv", "docs/" + name, "docs/record.md")
    result = status_findings(root)
    assert bool(result["findings"]) == judged
    assert result["past_documents"] == 1 + judged


def test_blob_replacement_cannot_hide_a_rollback(toy: Any) -> None:
    root, git, write, commit = toy
    write("accepted")
    commit()
    old_blob = git("rev-parse", "HEAD:docs/record.md").decode("ascii").strip()
    write("proposed")
    expected = status_findings(root)["findings"]
    assert expected
    replacement = git("hash-object", "-w", "docs/record.md").decode("ascii").strip()
    git("replace", old_blob, replacement)
    assert status_findings(root)["findings"] == expected


def test_new_and_deleted_documents_have_no_transition(toy: Any) -> None:
    root, git, write, commit = toy
    write("superseded")
    commit()
    git("mv", "docs/record.md", "docs/record.txt")
    write("draft", name="new.md", identity="new-document")
    assert status_findings(root)["findings"] == []


@pytest.mark.parametrize(
    "data", [b"not frontmatter", b"---\nstatus: accepted\n---\n", b"\xff"]
)
def test_unreadable_history_is_counted_not_judged(toy: Any, data: bytes) -> None:
    root, _git, write, commit = toy
    path = write("accepted")
    path.write_bytes(data)
    commit()
    write("proposed")
    commit()
    result = status_findings(root)
    assert result["findings"] == []
    assert result["ignored_blobs"] == 1


def test_unreadable_current_document_belongs_to_check_a(toy: Any) -> None:
    root, _git, write, commit = toy
    path = write("accepted")
    commit()
    path.write_bytes(b"\xff")
    result = status_findings(root)
    assert result["findings"] == [] and result["comparisons"] == 0


def test_no_commit_is_stated_skip(toy: Any) -> None:
    root, _git, write, _commit = toy
    write("accepted")
    assert "no commit" in status_findings(root)["skip"]


def test_history_children_use_house_timeout(
    toy: Any, monkeypatch: pytest.MonkeyPatch
) -> None:
    root, _git, write, commit = toy
    write("accepted")
    commit()
    timeout = config_loader.resolve(
        config_loader.read(str(_ROOT)),
        config_loader.rows(("tests", "child_timeout_seconds")),
        config_loader.CONFIG_FILE,
    )[("tests", "child_timeout_seconds")]
    observed = []
    run = subprocess.run

    def measured(*args: Any, **kwargs: Any) -> subprocess.CompletedProcess[bytes]:
        observed.append(kwargs["timeout"])
        return run(*args, **kwargs)

    monkeypatch.setattr(subprocess, "run", measured)
    assert status_findings(root)["findings"] == []
    assert observed and all(bound == timeout for bound in observed)


def test_corrupt_head_is_not_an_empty_history_skip(toy: Any) -> None:
    root, _git, write, commit = toy
    write("accepted")
    commit()
    (root / ".git/refs/heads/main").write_text("broken ref\n", encoding="utf-8")
    with pytest.raises(AssertionError, match="HEAD|branch"):
        status_findings(root)


def test_no_repository_is_stated_skip(
    toy: Any, tmp_path_factory: pytest.TempPathFactory
) -> None:
    root, _git, _write, _commit = toy
    outside = tmp_path_factory.mktemp("outside")
    (outside / "config").mkdir()
    (outside / "config/project.json").write_bytes(
        (root / "config/project.json").read_bytes()
    )
    result = status_findings(outside)
    assert "no git repository" in result["skip"]


def test_no_git_is_stated_skip(toy: Any) -> None:
    root, _git, write, commit = toy
    write("accepted")
    commit()
    assert (
        "no git on PATH"
        in status_findings(root, env={"PATH": str(root / "absent")})["skip"]
    )


def test_shallow_history_is_stated_skip(toy: Any) -> None:
    root, git, write, commit = toy
    write("accepted")
    commit()
    (root / ".git/shallow").write_bytes(git("rev-parse", "HEAD"))
    assert "shallow history" in status_findings(root)["skip"]


def test_zero_past_documents_is_a_finding(toy: Any) -> None:
    root, _git, write, commit = toy
    path = write("accepted")
    path.write_text("no readable past document\n", encoding="utf-8")
    commit()
    write("proposed")
    result = status_findings(root)
    assert "zero past governed documents" in "\n".join(result["findings"])
    assert result["ignored_blobs"] == 1


@pytest.mark.parametrize("reason", ["", " ", 3])
def test_exempt_requires_a_reason(toy: Any, reason: Any) -> None:
    root, _git, _write, _commit = toy
    (root / "config/project.json").write_text(
        json.dumps({"status_transitions": {"exempt": {"decision": reason}}}),
        encoding="utf-8",
    )
    with pytest.raises(config_loader.ConfigError, match="status_transitions.exempt"):
        status_findings(root)


def test_exemption_excuses_only_a_real_finding(toy: Any) -> None:
    root, _git, write, commit = toy
    write("accepted")
    commit()
    write("proposed")
    config = root / "config/project.json"
    policy = config_loader.read(str(root))
    policy["status_transitions"] = {
        "exempt": {"decision": "Mistaken acceptance in branch history."}
    }
    config.write_text(
        json.dumps(policy),
        encoding="utf-8",
    )
    assert status_findings(root)["findings"] == []
    write("accepted")
    assert "excuses nothing" in "\n".join(status_findings(root)["findings"])


def test_identical_blobs_are_read_once(toy: Any) -> None:
    root, _git, write, commit = toy
    write("accepted")
    commit()
    write("accepted", name="copy.md")
    commit()
    result = status_findings(root)
    assert result["blobs"] == 1 and result["past_documents"] == 1


def test_other_branch_is_not_an_ancestor(toy: Any) -> None:
    root, git, write, commit = toy
    write("proposed")
    commit()
    git("checkout", "-q", "-b", "other")
    write("accepted")
    commit()
    git("checkout", "-q", "main")
    assert status_findings(root)["findings"] == []


def test_nested_project_uses_project_relative_history(toy: Any) -> None:
    root, _git, write, commit = toy
    write("accepted")
    project = root / "proj"
    project.mkdir()
    (root / "config").rename(project / "config")
    (root / "docs").rename(project / "docs")
    commit()
    (project / "docs/record.md").write_text(
        "---\nid: decision\nkind: adr\nstatus: proposed\n---\n", encoding="utf-8"
    )
    result = status_findings(project)
    assert result["past_documents"] == 1
    assert "docs/record.md (decision): accepted -> proposed" in "\n".join(
        result["findings"]
    )


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("log.showRoot", "false"),
        ("log.diffMerges", "combined"),
        ("log.follow", "true"),
        ("log.showSignature", "true"),
        ("log.abbrevCommit", "true"),
        ("log.decorate", "full"),
        ("log.mailmap", "true"),
        ("i18n.logOutputEncoding", "UTF-16"),
        ("diff.relative", "true"),
        ("core.quotePath", "false"),
        ("diff.orderFile", "missing-order-file"),
        ("diff.ignoreSubmodules", "all"),
        ("diff.renames", "copies"),
        ("color.ui", "always"),
        ("diff.external", "missing-diff-command"),
    ],
)
def test_hostile_git_config_does_not_change_findings(
    toy: Any, key: str, value: str
) -> None:
    root, git, write, commit = toy
    write("accepted")
    commit()
    write("proposed")
    expected = status_findings(root)["findings"]
    git("config", key, value)
    assert status_findings(root)["findings"] == expected
    git("config", "--unset", key)
    git("checkout", "-q", "-b", "other")
    write("superseded")
    commit()
    git("checkout", "-q", "main")
    write("deprecated")
    commit()
    git("merge", "-q", "--no-commit", "-s", "ours", "other")
    write("proposed")
    commit()
    expected = status_findings(root)["findings"]
    assert expected
    git("config", key, value)
    assert status_findings(root)["findings"] == expected


@pytest.mark.parametrize("historical_copy", [False, True])
def test_excluded_tree_is_not_judged_in_either_version(
    toy: Any, *, historical_copy: bool
) -> None:
    root, git, write, commit = toy
    path = write("stable" if historical_copy else "superseded", kind="doc")
    commit()
    git("mv", "docs/record.md", "docs/record.txt")
    (root / "copies").mkdir()
    copy = root / "copies/record.md"
    copy.write_text(path.with_suffix(".txt").read_text(), encoding="utf-8")
    copy.write_text(
        copy.read_text().replace(
            "stable" if historical_copy else "superseded",
            "superseded" if historical_copy else "proposed",
        ),
        encoding="utf-8",
    )
    (root / ".gitignore").write_text("copies/\n", encoding="utf-8")
    config = config_loader.read(str(root))
    config["structure"] = {"excluded_trees": {"copies": "Ignored copy."}}
    (root / "config/project.json").write_text(
        json.dumps(config),
        encoding="utf-8",
    )
    if not historical_copy:
        assert status_findings(root)["findings"] == []
        return
    # A formerly tracked copy must not impose its lifecycle on a live document.
    git("add", "-f", "copies/record.md")
    git("commit", "-q", "-m", "test: historical copy")
    git("rm", "--cached", "copies/record.md")
    commit()
    write("stable", kind="doc")
    result = status_findings(root)
    assert result["findings"] == []
    assert result["past_documents"] == 1


@pytest.mark.parametrize("stale_exemption", [False, True])
def test_no_committed_governed_documents_is_stated_skip(
    toy: Any, *, stale_exemption: bool
) -> None:
    root, git, write, _commit = toy
    (root / "x.txt").write_text("Only a text file.\n", encoding="utf-8")
    git("add", "x.txt")
    git("commit", "-q", "-m", "test: text only")
    write("proposed")
    if stale_exemption:
        config = config_loader.read(str(root))
        config["status_transitions"] = {"exempt": {"decision": "No past status."}}
        (root / "config/project.json").write_text(json.dumps(config), encoding="utf-8")
    result = status_findings(root)
    if stale_exemption:
        assert result["skip"] is None
        assert "excuses nothing" in "\n".join(result["findings"])
        return
    assert result["findings"] == []
    assert "no committed governed documents" in result["skip"]


def test_second_merge_parent_lifecycle_is_judged(toy: Any) -> None:
    root, git, write, commit = toy
    write("proposed")
    commit()
    git("checkout", "-q", "-b", "other")
    write("accepted")
    commit()
    git("checkout", "-q", "main")
    (root / "x.txt").write_text("First parent.\n", encoding="utf-8")
    commit()
    git("merge", "-q", "--no-ff", "-s", "ours", "other", "-m", "test: merge")
    assert "accepted -> proposed" in "\n".join(status_findings(root)["findings"])


def test_swapped_ids_follow_identity(toy: Any) -> None:
    root, _git, write, commit = toy
    write("accepted", identity="first")
    write("proposed", name="second.md", identity="second")
    commit()
    write("accepted", identity="second")
    write("proposed", name="second.md", identity="first")
    findings = status_findings(root)["findings"]
    assert len(findings) == 1
    assert "docs/second.md (first): accepted -> proposed" in findings[0]


@pytest.mark.parametrize("name", ["tab\tfile.md", "line\nfile.md", "byte\udcff.md"])
def test_odd_paths_preserve_identity(toy: Any, name: str) -> None:
    root, _git, write, commit = toy
    write("accepted", name=name)
    commit()
    write("proposed", name=name)
    findings = status_findings(root)["findings"]
    assert len(findings) == 1
    assert "docs/" + name + " (decision): accepted -> proposed" in findings[0]


def test_undeclared_status_belongs_to_check_a(toy: Any) -> None:
    root, _git, write, commit = toy
    write("accepted")
    commit()
    write("undeclared")
    result = status_findings(root)
    assert result["findings"] == [] and result["comparisons"] == 0
    commit()
    write("accepted")
    result = status_findings(root)
    assert result["findings"] == [] and result["ignored_blobs"] == 1


def test_a_project_kind_cannot_reopen_a_retired_document(toy: Any) -> None:
    root, _git, write, commit = toy
    config = json.loads((root / "config/project.json").read_text(encoding="utf-8"))
    config["document_kinds"] = {
        "extra": {"note": {"homes": ["docs"], "statuses": ["deprecated", "open"]}}
    }
    (root / "config/project.json").write_text(json.dumps(config), encoding="utf-8")
    write("deprecated", kind="note")
    commit()
    write("open", kind="note")
    assert "deprecated -> open" in "\n".join(status_findings(root)["findings"])


@pytest.mark.parametrize(
    "kinds,kind,after",
    [
        (
            {
                "extra": {
                    "note": {"homes": ["notes"], "statuses": ["deprecated", "open"]}
                }
            },
            "note",
            "open",
        ),
        ({"extra_homes": {"design": ["notes"]}}, "design", "draft"),
    ],
)
def test_a_retired_document_in_an_added_folder_stays_retired(
    toy: Any, kinds: Any, kind: str, after: str
) -> None:
    root, git, write, commit = toy
    config = json.loads((root / "config/project.json").read_text(encoding="utf-8"))
    config["document_kinds"] = kinds
    (root / "config/project.json").write_text(json.dumps(config), encoding="utf-8")
    write("stable")
    text = "---\nid: n\nkind: %s\nstatus: %s\n---\n# N\n"
    note = root / "notes/a.md"
    note.parent.mkdir()
    note.write_text(text % (kind, "deprecated"), encoding="utf-8")
    commit()
    note.write_text(text % (kind, after), encoding="utf-8")
    assert "notes/a.md (n): deprecated -> %s" % after in "\n".join(
        status_findings(root)["findings"]
    )


def test_a_status_written_only_in_a_merge_commit_is_judged(toy: Any) -> None:
    root, git, write, commit = toy
    write("draft", kind="doc")
    commit()
    git("checkout", "-q", "-b", "other")
    (root / "y.txt").write_text("Second parent.\n", encoding="utf-8")
    commit()
    git("checkout", "-q", "main")
    (root / "x.txt").write_text("First parent.\n", encoding="utf-8")
    commit()
    git("merge", "-q", "--no-commit", "other")
    write("deprecated", kind="doc")
    commit()
    write("draft", kind="doc")
    assert "deprecated -> draft" in "\n".join(status_findings(root)["findings"])
