"""
title: Unit — keep_edited_retired (the rule that says a retired file was edited)
kind: tests
layer: n/a
summary: The pure half of scripts/jobs/keep_edited_retired.py, pinned: `is_edited` calls a project's copy unedited only when it differs from the template's blob in nothing but the frontmatter `updated:` value, read through review_docs' `updated_span` (the stamp the restamp writer moves on every update). Any other byte is an edit -- an `owner:` change, a body line that happens to read `updated:`, a CRLF conversion, a stamp added or removed -- and so is a file that is not UTF-8 and differs at all. scripts/audit_project.py's `retired` group shares this byte comparison; the guard separately compares HEAD and template git modes. `carry` moves a kept file to its new name only on the verdict "the project edited it and the template retired it", that verdict being the third field of a kept entry, only from a directory not reached through a link, only onto a regular file HEAD holds no entry of any kind for and which differs, in nothing but the frontmatter `updated:` value, from what the template at HEAD of the --template checkout renders there (its blob, or its `.jinja` twin rendered with the answers, a twin that will not render or a missing path being unjudged) or from the carried file, which is compared first (the only bytes of the target a carry removes that neither of the two holds are that stamp value), and with one atomic publication; a deleted carry source is read from HEAD straight into the new name, and interruptions before publication or a failed write leave the old name deleted so a retry still judges it; any other kept file is refused and stays at its old name, and an OSError from the move is a failure message that says the file is at its old name. `prune` restores missing direct labels from HEAD for a surviving top-level directory without replacing occupied paths or inventing labels absent from HEAD; restorations retain bytes and mode, report failures and retry safely. Labels are removed after every other removal succeeds, and a failed removal retains or restores them; removable labels alone do not retain a directory. A carry is a three-way merge over the old render: a line both changed keeps both sides between copier's markers, the stamp never conflicts, a target that is neither the template's, the merge nor the project's text is refused, and so is a pair git cannot merge.
"""

import errno
import os
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts" / "jobs"))
sys.path.insert(0, str(_ROOT / "scripts"))

import config_loader  # noqa: E402
import conflict_guard  # noqa: E402
import keep_edited_retired as ker  # noqa: E402
from exit_codes import ExitCode  # noqa: E402

pytestmark = pytest.mark.unit

_DOC = "---\ntitle: t\nowner: TBD\nupdated: 2026-08-05\n---\n\n# t\n\nbody\n"


def _b(text):
    return text.encode("utf-8")


@pytest.mark.parametrize(
    "head, edited",
    [
        (_DOC, False),
        (_DOC.replace("2026-08-05", "2026-10-07"), False),
        (_DOC.replace("updated: 2026-08-05", "updated:   2026-10-07"), True),
        (_DOC.replace("owner: TBD", "owner: jarvis"), True),
        (_DOC.replace("body\n", "body\nupdated: 2026-08-05\n"), True),
        (_DOC.replace("\n", "\r\n"), True),
        (_DOC.replace("updated: 2026-08-05\n", ""), True),
        (_DOC + "\n", True),
    ],
    ids=[
        "identical",
        "stamp-only",
        "stamp-spacing",
        "owner-edit",
        "body-updated-line",
        "crlf",
        "stamp-removed",
        "trailing-newline",
    ],
)
def test_is_edited_ignores_only_the_frontmatter_stamp(head, edited):
    assert ker.is_edited(_b(head), _b(_DOC)) is edited


def test_is_edited_on_bytes_that_are_not_utf8():
    """A binary or non-UTF-8 file has no stamp to discount: equal bytes are
    unedited, any difference is an edit."""
    blob = b"\xff\xfe\x00binary"
    assert ker.is_edited(blob, blob) is False
    assert ker.is_edited(blob + b"x", blob) is True


def test_a_body_without_frontmatter_is_compared_whole():
    assert ker.is_edited(b"plain\n", b"plain\n") is False
    assert ker.is_edited(b"updated: 1\n", b"updated: 2\n") is True


def test_parent_escape(escaped, monkeypatch):
    root, outside = escaped
    sentinel = outside / "adapter.yml"
    before = b"unedited adapter\n"
    sentinel.write_bytes(before)
    monkeypatch.setattr(ker, "deleted_paths", lambda root: [])
    monkeypatch.setattr(ker, "_resolve", lambda *args: "base")
    monkeypatch.setattr(ker, "_tree", lambda *args, **kwargs: {})
    monkeypatch.setattr(ker, "_successors", lambda *args: {})
    monkeypatch.setattr(ker, "_keel_render", lambda *args: (before, None))
    with pytest.raises(ker.PathEscape, match="path leaves its root"):
        ker.judge(str(root), str(root), "base", retire={"linked/adapter.yml": "ci"})
    assert sentinel.read_bytes() == before


def test_restoration_parent_escape(escaped):
    root, outside = escaped
    sentinel = outside / "sentinel"
    sentinel.write_bytes(b"unchanged")
    with pytest.raises(ker.PathEscape, match="path leaves its root"):
        ker._restore(str(root), "linked/restored.md", "100644", b"restored")
    assert sentinel.read_bytes() == b"unchanged"
    assert not (outside / "restored.md").exists()


@pytest.mark.parametrize("linked", [False, True])
def test_missing_target_created(tmp_path, linked):
    root = tmp_path / "project"
    target = root / "real"
    target.mkdir(parents=True)
    if linked:
        (root / "alias").symlink_to(target, target_is_directory=True)
    parent = "alias" if linked else "real"
    ker._restore(str(root), parent + "/restored.md", "100755", b"restored")
    assert (target / "restored.md").read_bytes() == b"restored"
    assert (target / "restored.md").stat().st_mode & 0o111


@pytest.mark.parametrize("kind", ["file", "directory", "link", "dangling-link"])
def test_restoration_refuses_an_occupied_path(tmp_path: Path, kind: str) -> None:
    target = tmp_path / "restored"
    if kind == "file":
        target.write_bytes(b"project's own file")
    elif kind == "directory":
        target.mkdir()
    else:
        referent = tmp_path / "referent"
        if kind == "link":
            referent.write_bytes(b"project's own file")
        target.symlink_to(referent)

    with pytest.raises(ker.GuardError, match="the path is taken"):
        ker._restore(str(tmp_path), "restored", "100644", b"restored")

    assert os.path.lexists(target)
    assert not list(tmp_path.glob(".restored.*.tmp"))
    if kind == "file":
        assert target.read_bytes() == b"project's own file"
    elif kind in ("link", "dangling-link"):
        assert target.is_symlink()


@pytest.mark.parametrize("mode,expected", [("100644", 0o644), ("100755", 0o755)])
@pytest.mark.parametrize("replace", [False, True])
def test_restoration_fsyncs_and_applies_git_mode_under_a_restrictive_umask(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    mode: str,
    expected: int,
    *,
    replace: bool,
) -> None:
    target = tmp_path / "restored"
    data = b"complete file"
    if replace:
        target.write_bytes(data)
        target.chmod(0o600)
    synced: list[int] = []
    real_fsync, real_replace = os.fsync, os.replace

    def sync(fd: int) -> None:
        assert os.fstat(fd).st_mode & 0o777 == expected
        assert os.fstat(fd).st_size == len(data)
        real_fsync(fd)
        synced.append(fd)

    def publish(source: str, destination: str) -> None:
        assert synced
        real_replace(source, destination)

    monkeypatch.setattr(os, "fsync", sync)
    monkeypatch.setattr(os, "replace", publish)
    previous_umask = os.umask(0o077)
    try:
        ker._restore(str(tmp_path), "restored", mode, data, replace=replace)
    finally:
        os.umask(previous_umask)
    assert target.read_bytes() == data
    assert target.stat().st_mode & 0o777 == expected


@pytest.mark.parametrize("cleanup", ["removed", "missing", "refused"])
def test_a_failed_restore_keeps_the_write_error_and_names_a_leftover(
    tmp_path, monkeypatch, cleanup
):
    original = OSError(errno.ENOSPC, "No space left on device")
    real_unlink = os.unlink

    def fail_write(_src, _dst):
        raise original

    def unlink(path, *args, **kwargs):
        if Path(path).name.startswith(".restored.md."):
            if cleanup == "refused":
                raise PermissionError(errno.EACCES, "Permission denied")
            real_unlink(path, *args, **kwargs)
            if cleanup == "missing":
                raise FileNotFoundError(errno.ENOENT, "No such file")
            return None
        return real_unlink(path, *args, **kwargs)

    monkeypatch.setattr(ker.os, "replace", fail_write)
    monkeypatch.setattr(ker.os, "unlink", unlink)
    with pytest.raises(OSError) as caught:
        ker._restore(str(tmp_path), "restored.md", "100644", b"restored")

    assert not (tmp_path / "restored.md").exists()
    left = list(tmp_path.glob(".restored.md.*.tmp"))
    if cleanup == "refused":
        assert len(left) == 1
        assert str(caught.value).startswith(str(original))
        assert left[0].name in str(caught.value)
        assert "could not be removed" in str(caught.value)
        assert caught.value.__cause__ is original
    else:
        assert caught.value is original
        assert left == []


@pytest.mark.parametrize(
    "finish", [None, "/opt/py 3/bin/python"], ids=["plain", "under-update"]
)
@pytest.mark.parametrize("case", ["manifest", "judge", "failed"])
def test_a_refusal_names_the_finish_command_under_an_update(
    tmp_path, monkeypatch, capsys, case, finish
):
    """Under an update the next step is the finish command, because copier
    stops at the first failed migration; elsewhere it is the job's own words."""
    monkeypatch.chdir(tmp_path)
    if case == "failed":
        monkeypatch.setattr(
            ker,
            "judge",
            lambda *a, **k: {"x": ("failed", ["could not restore x"], False)},
        )
    else:

        def refuse(*args, **kwargs):
            if case == "manifest":
                cause = config_loader.ConfigError("config/project.json", ["unreadable"])
                raise ker.GuardError("cannot judge") from cause
            raise ker.GuardError("cannot judge")

        monkeypatch.setattr(ker, "judge", refuse)
    flags = ["--finish-with", finish] if finish else []

    status = ker.main(["--template", str(tmp_path), "--from", "HEAD", *flags])

    err = capsys.readouterr().err
    assert status != ExitCode.OK
    if finish:
        assert conflict_guard.finish_rerun(finish) in err, err
    else:
        assert "finish_update" not in err, err


def _carry_project(tmp_path):
    project = tmp_path / "project"
    (project / "a").mkdir(parents=True)
    (project / "a/AGENT.md").write_text("old\n")
    (project / "a/AGENTS.md").write_text("new\n")
    return project


@pytest.mark.parametrize("mode", ["100644", "100755"])
@pytest.mark.parametrize(
    "stop", ["before-carry", "publish", "published", "write-error", "judge-error"]
)
def test_interrupted_carry_retries_from_head_without_restoring_old_first(
    tmp_path, monkeypatch, capsys, mode, stop
):
    project = tmp_path / "project"
    project.mkdir()
    target = project / "AGENTS.md"
    target.write_bytes(b"template\n")
    old = project / "AGENT.md"
    monkeypatch.chdir(project)
    monkeypatch.setattr(
        ker, "deleted_paths", lambda *a: [] if old.exists() else [old.name]
    )
    monkeypatch.setattr(ker, "_resolve", lambda *a: "base")
    monkeypatch.setattr(ker, "_successors", lambda *a: {old.name: target.name})
    monkeypatch.setattr(ker, "_head_holds_entry", lambda *a: False)

    def tree(root, ref, *args, **kwargs):
        if root != str(project):
            name = old.name if ref == "base" else target.name
            return {name: ("100644", "template")}
        return {old.name: (mode, "project")}

    monkeypatch.setattr(ker, "_tree", tree)
    monkeypatch.setattr(
        ker,
        "_blob",
        lambda root, sha: b"project\n" if sha == "project" else b"template\n",
    )
    flags = [
        "--template",
        "template",
        "--from",
        "base",
        "--carry",
        "AGENT.md:AGENTS.md",
    ]
    replace = os.replace

    def interrupted(*args, **kwargs):
        if stop == "published":
            replace(*args, **kwargs)
        if stop == "write-error":
            raise OSError("cannot publish the carry")
        raise KeyboardInterrupt

    with monkeypatch.context() as patch:
        if stop == "judge-error":

            def refuse_git(*args, **kwargs):
                raise ker.GuardError("git cannot judge this time")

            patch.setattr(ker, "_successors", refuse_git)
            assert ker.main(flags) == ExitCode.USAGE
            captured = capsys.readouterr()
            assert "git cannot judge this time" in captured.err
            assert "left deleted for carry retry" in captured.err
            assert "HEAD:AGENT.md" in captured.err
        elif stop == "before-carry":
            patch.setattr(ker, "carry", interrupted)
        else:
            patch.setattr(os, "replace", interrupted)
        if stop == "write-error":
            assert ker.main(flags) == ExitCode.USAGE
            captured = capsys.readouterr()
            assert "HEAD:AGENT.md" in captured.err
            assert "kept AGENT.md" not in captured.err
            assert "1 judged, 0 kept, 0 left deleted, 1 failed" in captured.out
        elif stop != "judge-error":
            with pytest.raises(KeyboardInterrupt):
                ker.main(flags)

    assert not old.exists()
    assert ker.main(flags) == ExitCode.OK, capsys.readouterr().err
    assert target.read_bytes() == b"project\n"
    assert target.stat().st_mode & 0o777 == (0o755 if mode == "100755" else 0o644)
    assert not old.exists()
    before = target.read_bytes(), target.stat().st_mode
    assert ker.main(flags) == ExitCode.OK, capsys.readouterr().err
    assert (target.read_bytes(), target.stat().st_mode) == before
    assert not old.exists()


@pytest.mark.parametrize("reason", ["tracked", "edited-target", "missing-target"])
def test_a_deferred_carry_refusal_restores_head_at_the_old_name(
    tmp_path, monkeypatch, reason
):
    old = tmp_path / "AGENT.md"
    target = tmp_path / "AGENTS.md"
    if reason != "missing-target":
        target.write_bytes(b"target\n")
    monkeypatch.setattr(ker, "_tree", lambda *a, **k: {old.name: ("100755", "sha")})
    monkeypatch.setattr(ker, "_blob", lambda *a: b"project\n")
    monkeypatch.setattr(ker, "_head_holds_entry", lambda *a: reason == "tracked")
    monkeypatch.setattr(ker, "_not_the_templates", lambda *a: "the target was edited")

    result = ker.carry(
        str(tmp_path),
        [(old.name, "edited and retired", True)],
        {old.name: target.name},
        str(tmp_path),
    )

    carried, refused, failed = result
    assert carried == [] and failed == {}
    assert refused[old.name][0] == target.name
    assert old.read_bytes() == b"project\n"
    assert old.stat().st_mode & 0o777 == 0o755
    if reason != "missing-target":
        assert target.read_bytes() == b"target\n"
    else:
        assert not target.exists()
    assert (
        ker.carry(
            str(tmp_path),
            [(old.name, "edited and retired", True)],
            {old.name: target.name},
            str(tmp_path),
        )
        == result
    )


@pytest.mark.parametrize("edited", [True, False], ids=["edited", "not-judged"])
def test_carry_moves_only_a_file_judged_edited_and_retired(
    tmp_path, monkeypatch, edited
):
    project = _carry_project(tmp_path)
    monkeypatch.setattr(ker, "_head_holds_entry", lambda *a, **k: False)
    monkeypatch.setattr(ker, "_not_the_templates", lambda *a, **k: None)

    carried, refused, failures = ker.carry(
        str(project),
        [("a/AGENT.md", "why", edited)],
        {"AGENT.md": "AGENTS.md"},
        str(project),
    )

    assert failures == {}
    if edited:
        assert carried == [("a/AGENT.md", "a/AGENTS.md")] and refused == {}
        assert (project / "a/AGENTS.md").read_text() == "old\n"
        assert not (project / "a/AGENT.md").exists()
    else:
        assert carried == [] and list(refused) == ["a/AGENT.md"]
        assert refused["a/AGENT.md"][0] == "a/AGENTS.md"
        assert (project / "a/AGENT.md").read_text() == "old\n"
        assert (project / "a/AGENTS.md").read_text() == "new\n"


_STAMPED = "---\ntitle: t\nupdated: %s\n---\none\ntwo\nthree\nfour\n%s\n"


def test_a_merge_never_conflicts_on_the_stamp_alone():
    merged = ker.merge(
        _b(_STAMPED % ("2026-03-03", "ours")),
        _b(_STAMPED % ("2026-01-01", "base")),
        _b((_STAMPED % ("2026-02-02", "base")).replace("one", "theirs")),
    )
    assert merged == _b((_STAMPED % ("2026-03-03", "ours")).replace("one", "theirs"))


def test_a_line_both_changed_keeps_both_sides_between_copiers_markers(
    tmp_path, monkeypatch
):
    """Whatever conflict style the user's git config asks for."""
    (tmp_path / ".gitconfig").write_text("[merge]\n\tconflictStyle = diff3\n")
    monkeypatch.setenv("HOME", str(tmp_path))
    assert ker.merge(b"ours\n", b"base\n", b"theirs\n").decode().splitlines() == [
        "<" * 7 + " before updating",
        "ours",
        "=" * 7,
        "theirs",
        ">" * 7 + " after updating",
    ]


@pytest.mark.parametrize("target", ["theirs", "merged", "ours", "foreign"])
def test_a_carry_merges_over_the_old_render_and_replaces_only_known_text(
    tmp_path, monkeypatch, target
):
    base = b"one\ntwo\nthree\nfour\n"
    ours, theirs = base.replace(b"four", b"4"), base.replace(b"one", b"1")
    merged = ours.replace(b"one", b"1")
    disk = {"theirs": theirs, "merged": merged, "ours": ours, "foreign": b"x\n"}
    (tmp_path / "AGENTS.md").write_bytes(disk[target])
    monkeypatch.setattr(ker, "_resolve", lambda *a: "base")
    monkeypatch.setattr(ker, "_head_holds_entry", lambda *a: False)

    def tree(root, ref, paths, full_tree):
        if not full_tree:
            return {"AGENT.md": ("100755", "ours")}
        return {paths[0]: ("100644", "base" if ref == "base" else "theirs")}

    blobs = {"ours": ours, "base": base, "theirs": theirs}
    monkeypatch.setattr(ker, "_tree", tree)
    monkeypatch.setattr(ker, "_blob", lambda root, sha: blobs[sha])

    carried, refused, failures = ker.carry(
        str(tmp_path),
        [("AGENT.md", "why", True)],
        {"AGENT.md": "AGENTS.md"},
        "template",
        None,
        "v1",
    )

    assert failures == {}
    new = tmp_path / "AGENTS.md"
    if target == "foreign":
        assert carried == [] and "not what the template" in refused["AGENT.md"][1]
        assert new.read_bytes() == b"x\n"
        assert (tmp_path / "AGENT.md").read_bytes() == ours
        return
    assert carried == [("AGENT.md", "AGENTS.md")] and refused == {}
    assert new.read_bytes() == (ours if target == "ours" else merged)
    assert new.stat().st_mode & 0o777 == 0o755
    assert not (tmp_path / "AGENT.md").exists()


def test_a_pair_git_cannot_merge_is_put_back_and_named(tmp_path, monkeypatch):
    (tmp_path / "AGENTS.md").write_bytes(b"\0theirs")
    monkeypatch.setattr(ker, "_resolve", lambda *a: "base")
    monkeypatch.setattr(ker, "_head_holds_entry", lambda *a: False)
    monkeypatch.setattr(
        ker, "_tree", lambda root, ref, paths, **k: {paths[0]: ("100644", ref)}
    )
    monkeypatch.setattr(
        ker,
        "_blob",
        lambda root, sha: (
            {"base": b"\0base", "HEAD": b"\0theirs"}[sha]
            if root == "template"
            else b"\0ours"
        ),
    )
    carried, refused, failures = ker.carry(
        str(tmp_path),
        [("AGENT.md", "why", True)],
        {"AGENT.md": "AGENTS.md"},
        "template",
        None,
        "v1",
    )
    assert carried == [] and failures == {}
    assert "cannot be merged" in refused["AGENT.md"][1]
    assert (tmp_path / "AGENT.md").read_bytes() == b"\0ours"
    assert (tmp_path / "AGENTS.md").read_bytes() == b"\0theirs"


def test_carry_refuses_a_target_that_head_holds(tmp_path, monkeypatch):
    project = _carry_project(tmp_path)
    monkeypatch.setattr(ker, "_head_holds_entry", lambda *a, **k: True)

    carried, refused, failures = ker.carry(
        str(project),
        [("a/AGENT.md", "why", True)],
        {"AGENT.md": "AGENTS.md"},
        str(project),
    )

    assert carried == [] and failures == {}
    destination, why = refused["a/AGENT.md"]
    assert destination == "a/AGENTS.md"
    assert "already holds" in why
    assert (project / "a/AGENTS.md").read_text() == "new\n"


def test_carry_refuses_a_target_the_template_did_not_write(tmp_path, monkeypatch):
    project = _carry_project(tmp_path)
    monkeypatch.setattr(ker, "_head_holds_entry", lambda *a, **k: False)
    monkeypatch.setattr(
        ker,
        "_not_the_templates",
        lambda *a, **k: "a/AGENTS.md is not what the template",
    )

    carried, refused, failures = ker.carry(
        str(project),
        [("a/AGENT.md", "why", True)],
        {"AGENT.md": "AGENTS.md"},
        str(project),
    )

    assert carried == [] and failures == {}
    assert refused["a/AGENT.md"] == (
        "a/AGENTS.md",
        "a/AGENTS.md is not what the template",
    )
    assert (project / "a/AGENTS.md").read_text() == "new\n"
    assert (project / "a/AGENT.md").read_text() == "old\n"


def test_the_template_check_passes_a_blob_a_rendered_twin_and_the_carried_bytes(
    tmp_path, monkeypatch
):
    project = _carry_project(tmp_path)
    full, target = str(project / "a/AGENT.md"), str(project / "a/AGENTS.md")
    blob = {"a/AGENTS.md": ("100644", "sha")}
    twin = {"a/AGENTS.md.jinja": ("100644", "sha")}
    monkeypatch.setattr(ker, "_head_answers", lambda *a: {"who": "new"})
    monkeypatch.setattr(
        ker, "_blob", lambda root, sha: b"new\n" if root == "T" else b""
    )

    def check():
        return ker._not_the_templates(
            str(project), "T", full, target, "a/AGENTS.md", "x"
        )

    monkeypatch.setattr(ker, "_tree", lambda *a, **k: blob)
    assert check() is None
    monkeypatch.setattr(ker, "_blob", lambda root, sha: b"{{ who }}\n")
    monkeypatch.setattr(ker, "_tree", lambda *a, **k: twin)
    assert check() is None
    monkeypatch.setattr(ker, "_blob", lambda root, sha: b"{{ nobody }}\n")
    assert "would not render" in check()
    monkeypatch.setattr(ker, "_tree", lambda *a, **k: {})
    assert "holds no a/AGENTS.md" in check()
    monkeypatch.setattr(ker, "_blob", lambda root, sha: b"other\n")
    monkeypatch.setattr(ker, "_tree", lambda *a, **k: blob)
    assert "is not what the template wrote" in check()
    (project / "a/AGENTS.md").write_text("old\n")
    assert check() is None


def test_carry_refuses_a_directory_reached_through_a_link_and_a_root_behind_one_is_fine(
    tmp_path, monkeypatch
):
    project = tmp_path / "project"
    (project / "real").mkdir(parents=True)
    (project / "real/AGENT.md").write_text("old\n")
    (project / "real/AGENTS.md").write_text("new\n")
    (project / "x").mkdir()
    (project / "x/AGENT.md").write_text("old\n")
    (project / "x/AGENTS.md").write_text("new\n")
    os.symlink("real", str(project / "a"))
    door = tmp_path / "door"
    os.symlink(str(project), str(door))
    monkeypatch.setattr(ker, "_head_holds_entry", lambda *a, **k: False)
    monkeypatch.setattr(ker, "_not_the_templates", lambda *a, **k: None)
    kept = [("a/AGENT.md", "why", True), ("x/AGENT.md", "why", True)]

    carried, refused, failures = ker.carry(
        str(door), kept, {"AGENT.md": "AGENTS.md"}, str(door)
    )

    assert failures == {}
    assert carried == [("x/AGENT.md", "x/AGENTS.md")]
    assert refused == {
        "a/AGENT.md": ("a/AGENTS.md", "its directory is reached through a link")
    }
    assert (project / "real/AGENTS.md").read_text() == "new\n"


def test_a_failed_move_leaves_the_file_and_the_report_says_where_it_is(
    tmp_path, monkeypatch, capsys
):
    project = _carry_project(tmp_path)
    monkeypatch.setattr(ker, "_head_holds_entry", lambda *a, **k: False)
    monkeypatch.setattr(ker, "_not_the_templates", lambda *a, **k: None)

    def broken(src, dst):
        raise OSError("disk says no")

    monkeypatch.setattr(ker.os, "replace", broken)

    carried, refused, failures = ker.carry(
        str(project),
        [("a/AGENT.md", "why", True)],
        {"AGENT.md": "AGENTS.md"},
        str(project),
    )

    assert carried == [] and refused == {}
    assert len(failures) == 1
    assert "disk says no" in failures["a/AGENT.md"]
    assert "cannot carry it to a/AGENTS.md" in failures["a/AGENT.md"]
    assert (
        "it is at a/AGENT.md" in failures["a/AGENT.md"]
        and "by hand" in failures["a/AGENT.md"]
    )
    assert (project / "a/AGENT.md").read_text() == "old\n"
    assert (project / "a/AGENTS.md").read_text() == "new\n"
    monkeypatch.chdir(project)
    monkeypatch.setattr(
        ker, "judge", lambda *a, **k: {"a/AGENT.md": ("kept", "why", True)}
    )
    assert (
        ker.main(
            [
                "--template",
                str(project),
                "--from",
                "HEAD",
                "--carry",
                "AGENT.md:AGENTS.md",
            ]
        )
        == ExitCode.USAGE
    )
    captured = capsys.readouterr()
    assert "kept a/AGENT.md" not in captured.err
    assert "1 judged, 0 kept, 0 left deleted, 1 failed" in captured.out


@pytest.mark.parametrize("count", [1, 3])
@pytest.mark.parametrize("finish", [None, "/opt/py 3/bin/python"])
def test_summary_counts_a_failed_carry_once(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    count: int,
    finish: str | None,
) -> None:
    paths = ["dir:%d/AGENT.md" % i for i in range(count)]
    for rel in paths:
        path = tmp_path / rel
        path.parent.mkdir()
        path.write_bytes(b"project\n")
        (path.parent / "AGENTS.md").write_bytes(b"template\n")
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        ker, "judge", lambda *a, **k: dict.fromkeys(paths, ("kept", "edited", True))
    )
    monkeypatch.setattr(ker, "_head_holds_entry", lambda *a: False)
    monkeypatch.setattr(ker, "_not_the_templates", lambda *a, **k: None)
    replace = os.replace

    def blocked(source: str, destination: str) -> None:
        if source == str(tmp_path / paths[0]):
            raise OSError("cannot publish carry")
        replace(source, destination)

    monkeypatch.setattr(ker.os, "replace", blocked)
    flags = ["--finish-with", finish] if finish else []
    status = ker.main(
        ["--template", ".", "--from", "HEAD", "--carry", "AGENT.md:AGENTS.md", *flags]
    )
    captured = capsys.readouterr()
    assert status == ExitCode.USAGE
    assert (
        "%d judged, %d kept, 0 left deleted, 1 failed" % (count, count - 1)
        in captured.out
    )
    assert paths[0] + ": cannot carry it" in captured.err
    assert (tmp_path / paths[0]).read_bytes() == b"project\n"
    assert (tmp_path / paths[0]).with_name("AGENTS.md").read_bytes() == b"template\n"
    for rel in paths[1:]:
        assert not (tmp_path / rel).exists()
        assert (tmp_path / rel).with_name("AGENTS.md").read_bytes() == b"project\n"
    if finish:
        assert conflict_guard.finish_rerun(finish) in captured.err


def test_summary_counts_a_failed_restoration_once(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(ker, "deleted_paths", lambda *a: ["missing.md"])
    monkeypatch.setattr(ker, "_resolve", lambda *a: "base")
    monkeypatch.setattr(
        ker, "_tree", lambda *a, **k: {"missing.md": ("100644", "blob")}
    )
    monkeypatch.setattr(ker, "_blob", lambda *a: b"project\n")
    monkeypatch.setattr(ker, "_keel_render", lambda *a: (b"template\n", None))
    monkeypatch.setattr(ker, "_successors", lambda *a: {})

    def blocked(*args: object, **kwargs: object) -> None:
        raise OSError("cannot restore")

    monkeypatch.setattr(ker, "_restore", blocked)
    assert ker.main(["--template", ".", "--from", "HEAD"]) == ExitCode.USAGE
    captured = capsys.readouterr()
    assert "1 judged, 0 kept, 0 left deleted, 1 failed" in captured.out
    assert "missing.md: cannot restore" in captured.err
    assert not (tmp_path / "missing.md").exists()


def test_a_failed_carry_exits_2_and_its_next_step_is_the_move_not_a_git_restore(
    tmp_path, monkeypatch, capsys
):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(
        ker, "judge", lambda *a, **k: {"a/AGENT.md": ("kept", "why", True)}
    )
    monkeypatch.setattr(
        ker,
        "carry",
        lambda *a, **k: ([], {}, {"a/AGENT.md": "a/AGENT.md: cannot carry it"}),
    )

    status = ker.main(
        ["--template", str(tmp_path), "--from", "HEAD", "--carry", "AGENT.md:AGENTS.md"]
    )

    err = capsys.readouterr().err
    assert status != ExitCode.OK
    assert "restore each" not in err, err
    assert "move the text of each file named as not carried" in err, err


@pytest.mark.parametrize("nested", [False, True], ids=["root", "child"])
def test_a_prune_listing_error_fails_and_names_the_directory(
    tmp_path, monkeypatch, capsys, nested
):
    directory = tmp_path / "d"
    blocked = directory / "blocked" if nested else directory
    blocked.mkdir(parents=True)
    (blocked / "keep.txt").write_text("unread\n")
    scandir = os.scandir

    def unreadable(path):
        if os.fspath(path) == str(blocked):
            raise PermissionError(errno.EACCES, "cannot list", str(blocked))
        return scandir(path)

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(ker.os, "scandir", unreadable)
    monkeypatch.setattr(ker, "_resolve", lambda *a: "base")
    monkeypatch.setattr(ker, "_tree", lambda *a, **k: {})
    monkeypatch.setattr(ker, "_head_answers", lambda *a: None)
    status = ker.main(["--template", str(tmp_path), "--from", "HEAD", "--prune", "d"])
    captured = capsys.readouterr()
    err = captured.err
    assert status != ExitCode.OK, err
    assert ("d/blocked" if nested else "d") + ": cannot list" in err, err
    if nested:
        assert "d: cannot remove the directory" in err, err
        assert "not empty" in err.lower(), err
    else:
        # Listing and cleanup fail on the same path, with both errors retained.
        assert "d: cannot remove the directory" in err, err
    assert (
        "0 pruned, 0 kept under --prune, %d failed" % (2 if nested else 1)
        in captured.out
    )
    assert (blocked / "keep.txt").read_text() == "unread\n"


@pytest.mark.parametrize("error_type", [PermissionError, OSError])
def test_a_prune_read_error_fails_and_names_the_finish_command(
    tmp_path, monkeypatch, capsys, error_type
):
    directory = tmp_path / "d"
    directory.mkdir()
    removable = directory / "a-removable.txt"
    blocked = directory / "z-unreadable.txt"
    removable.write_bytes(b"template\n")
    blocked.write_bytes(b"unread\n")
    open_file = open

    def unreadable(path, *args, **kwargs):
        if os.fspath(path) == str(blocked):
            raise error_type(errno.EIO, "cannot read", str(blocked))
        return open_file(path, *args, **kwargs)

    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(ker, "open", unreadable, raising=False)
    monkeypatch.setattr(ker, "_resolve", lambda *a: "base")
    monkeypatch.setattr(ker, "_tree", lambda *a, **k: {})
    monkeypatch.setattr(ker, "_head_answers", lambda *a: None)
    monkeypatch.setattr(ker, "_keel_render", lambda *a: (b"template\n", None))
    monkeypatch.setattr(ker, "_mode_reason", lambda *a: None)
    finish = "/opt/py 3/bin/python"

    status = ker.main(
        [
            "--template",
            str(tmp_path),
            "--from",
            "HEAD",
            "--prune",
            "d",
            "--finish-with",
            finish,
        ]
    )

    captured = capsys.readouterr()
    assert status == ExitCode.USAGE, captured.err
    assert "keep_edited_retired: d/z-unreadable.txt: cannot read" in captured.err
    assert conflict_guard.finish_rerun(finish) in captured.err
    assert "1 pruned, 0 kept under --prune, 1 failed" in captured.out
    assert not removable.exists()
    assert blocked.read_bytes() == b"unread\n"


@pytest.mark.parametrize("obstruction", ["read", "listing"])
def test_prune_keeps_top_level_labels_when_a_file_cannot_be_judged(
    tmp_path, monkeypatch, obstruction
):
    directory = tmp_path / "containers"
    directory.mkdir()
    labels = ("README.md", "AGENTS.md", "CLAUDE.md")
    for name in (*labels, ".keep"):
        (directory / name).write_bytes(b"template\n")
    blocked = directory / "blocked"
    if obstruction == "listing":
        blocked.mkdir()
        (blocked / "file").write_bytes(b"unread\n")
    else:
        blocked.write_bytes(b"unread\n")
    open_file, scandir = open, os.scandir

    def unreadable(path, *args, **kwargs):
        if os.fspath(path) == str(blocked) and obstruction == "read":
            raise PermissionError(errno.EACCES, "cannot read", str(blocked))
        return open_file(path, *args, **kwargs)

    def unlistable(path):
        if os.fspath(path) == str(blocked) and obstruction == "listing":
            raise PermissionError(errno.EACCES, "cannot list", str(blocked))
        return scandir(path)

    monkeypatch.setattr(ker, "open", unreadable, raising=False)
    monkeypatch.setattr(ker.os, "scandir", unlistable)
    monkeypatch.setattr(ker, "_resolve", lambda *a: "base")
    monkeypatch.setattr(ker, "_tree", lambda *a, **k: {})
    monkeypatch.setattr(ker, "_head_answers", lambda *a: None)
    monkeypatch.setattr(ker, "_keel_render", lambda *a: (b"template\n", None))
    monkeypatch.setattr(ker, "_mode_reason", lambda *a: None)

    def prune():
        return ker.prune(str(tmp_path), "template", "base", ["containers"])

    outcomes = prune()
    assert {rel for rel, v in outcomes.items() if v[0] == "kept"} == {
        "containers/" + name for name in labels
    }
    assert all(
        "check_B needs its labels" in v[1] for v in outcomes.values() if v[0] == "kept"
    )
    assert outcomes["containers/.keep"][0] == "gone"
    assert outcomes["containers/blocked"][0] == "failed"
    assert "containers/blocked: cannot" in outcomes["containers/blocked"][1][0]
    for name in labels:
        assert (directory / name).read_bytes() == b"template\n"
    again = prune()
    assert again == {rel: v for rel, v in outcomes.items() if v[0] != "gone"}


def _prune_label_head(tmp_path, monkeypatch, missing=()):
    """A retired directory whose HEAD labels copier may already have removed."""
    directory = tmp_path / "containers"
    directory.mkdir()
    records = {
        "containers/README.md": ("100755", b"Container notes\n"),
        "containers/AGENTS.md": ("100644", b"Container rules\n"),
        "containers/CLAUDE.md": ("120000", b"AGENTS.md"),
        "containers/sub/f": ("100644", b"template\n"),
    }
    heads = {
        rel: (mode, rel)
        for rel, (mode, _data) in records.items()
        if rel.rsplit("/", 1)[-1] not in missing
    }
    monkeypatch.setattr(ker, "_resolve", lambda *a: "base")
    monkeypatch.setattr(ker, "_tree", lambda *a, **k: heads)
    monkeypatch.setattr(ker, "_head_answers", lambda *a: None)
    monkeypatch.setattr(ker, "_blob", lambda root, sha: records[sha][1])
    monkeypatch.setattr(
        ker, "_keel_render", lambda src, template, rel, answers: (records[rel][1], None)
    )
    return directory, records


@pytest.mark.parametrize("missing", [(), ("AGENTS.md",), tuple(ker._DIRECTORY_LABELS)])
def test_prune_restores_only_missing_head_labels_with_saved_bytes_and_modes(
    tmp_path, monkeypatch, missing
):
    directory, records = _prune_label_head(tmp_path, monkeypatch, missing)
    (directory / "Dockerfile").write_bytes(b"FROM scratch\n")
    # This file is the project's own, so it survives without a template blob.
    render = ker._keel_render
    monkeypatch.setattr(
        ker,
        "_keel_render",
        lambda src, template, rel, answers: (
            (None, "absent")
            if rel.endswith("/Dockerfile")
            else render(src, template, rel, answers)
        ),
    )

    outcomes = ker.prune(str(tmp_path), "template", "base", ["containers"])

    assert all(v[0] == "kept" for v in outcomes.values())
    expected = set(ker._DIRECTORY_LABELS) - set(missing)
    assert {p.name for p in directory.iterdir()} == expected | {"Dockerfile"}
    for name in expected:
        mode, data = records["containers/" + name]
        path = directory / name
        if mode == "120000":
            assert os.readlink(path) == os.fsdecode(data)
        else:
            assert path.read_bytes() == data
            assert path.stat().st_mode & 0o777 == (0o755 if mode == "100755" else 0o644)
        outcome, why, _edited = outcomes["containers/" + name]
        assert outcome == "kept"
        assert "restored from HEAD" in why and "check_B needs its labels" in why
    again = ker.prune(str(tmp_path), "template", "base", ["containers"])
    assert all(v[0] == "kept" for v in again.values())
    assert not any("restored from HEAD" in v[1] for v in again.values())
    assert {p.name for p in directory.iterdir()} == expected | {"Dockerfile"}


@pytest.mark.parametrize("occupied", ["file", "link", "directory"])
def test_prune_restores_labels_beside_an_occupied_label_without_overwriting_it(
    tmp_path, monkeypatch, occupied
):
    directory, _ = _prune_label_head(tmp_path, monkeypatch)
    path = directory / "README.md"
    if occupied == "link":
        path.symlink_to("missing")
    elif occupied == "directory":
        path.mkdir()
        (path / "notes").write_bytes(b"project\n")
    else:
        path.write_bytes(b"project\n")
    render = ker._keel_render
    monkeypatch.setattr(
        ker,
        "_keel_render",
        lambda src, template, rel, answers: (
            (None, "absent")
            if rel.endswith("/notes")
            else render(src, template, rel, answers)
        ),
    )

    outcomes = ker.prune(str(tmp_path), "template", "base", ["containers"])

    assert all(v[0] == "kept" for v in outcomes.values())
    assert (directory / "AGENTS.md").read_bytes() == b"Container rules\n"
    assert (directory / "CLAUDE.md").is_symlink()
    assert not any(
        rel == "containers/README.md" and "restored" in v[1]
        for rel, v in outcomes.items()
    )
    if occupied == "link":
        assert os.readlink(path) == "missing"
        assert not (directory / "missing").exists()
    elif occupied == "directory":
        assert (path / "notes").read_bytes() == b"project\n"
    else:
        assert path.read_bytes() == b"project\n"


@pytest.mark.parametrize("failure", ["unlink", "rmdir", "label"])
def test_prune_removes_labels_last_and_keeps_them_after_other_removal_fails(
    tmp_path, monkeypatch, capsys, failure
):
    directory, records = _prune_label_head(tmp_path, monkeypatch)
    for rel, (mode, data) in records.items():
        ker._restore(str(tmp_path), rel, mode, data)
    # A regular label is removable; a symlink label would itself keep the directory.
    (directory / "CLAUDE.md").unlink()
    records["containers/CLAUDE.md"] = ("100644", b"@AGENTS.md\n")
    (directory / "CLAUDE.md").write_bytes(b"@AGENTS.md\n")
    monkeypatch.setattr(ker, "_mode_reason", lambda *a: None)
    operation = "rmdir" if failure == "rmdir" else "unlink"
    remove = getattr(os, operation)

    def blocked(path, *args, **kwargs):
        target = (
            directory
            / {"unlink": "sub/f", "rmdir": "sub", "label": "CLAUDE.md"}[failure]
        )
        if os.fspath(path) == str(target):
            raise PermissionError(errno.EACCES, "cannot remove", str(target))
        return remove(path, *args, **kwargs)

    monkeypatch.setattr(ker.os, operation, blocked)
    outcomes = ker.prune(str(tmp_path), "template", "base", ["containers"])

    failed_path = "containers/CLAUDE.md" if failure == "label" else "containers/sub"
    failed = {p: v for p, v in outcomes.items() if v[0] == "failed"}
    assert len(failed) == 1
    assert failed_path in next(iter(failed.values()))[1][0]
    assert not any(
        rel.rsplit("/", 1)[-1] in ker._DIRECTORY_LABELS
        for rel, v in outcomes.items()
        if v[0] == "gone"
    )
    for name in ker._DIRECTORY_LABELS:
        assert (directory / name).read_bytes() == records["containers/" + name][1]
        outcome, why, _edited = outcomes["containers/" + name]
        if failure == "label" and name == "CLAUDE.md":
            assert outcome == "failed"
        else:
            assert outcome == "kept" and "removal failed" in why

    monkeypatch.chdir(tmp_path)
    assert (
        ker.main(["--template", "template", "--from", "base", "--prune", "containers"])
        == ExitCode.USAGE
    )
    captured = capsys.readouterr()
    expected_kept = 2 if failure == "label" else 3
    assert "0 pruned, %d kept under --prune, 1 failed" % expected_kept in captured.out


@pytest.mark.parametrize("error_type", [OSError, ker.GuardError])
def test_prune_reports_a_failed_label_restoration_and_retries(
    tmp_path, monkeypatch, capsys, error_type
):
    directory, _ = _prune_label_head(tmp_path, monkeypatch)
    (directory / "README.md").write_bytes(b"project notes\n")
    restore = ker._restore

    def blocked(project, rel, mode, data):
        if rel == "containers/AGENTS.md":
            raise error_type("cannot publish label")
        restore(project, rel, mode, data)

    monkeypatch.setattr(ker, "_restore", blocked)
    monkeypatch.chdir(tmp_path)
    args = ["--template", "template", "--from", "base", "--prune", "containers"]
    assert ker.main(args) == ExitCode.USAGE
    captured = capsys.readouterr()
    err = captured.err
    assert "0 pruned, 2 kept under --prune, 1 failed" in captured.out
    assert "containers/AGENTS.md: cannot restore label from HEAD" in err
    assert "cannot publish label" in err
    assert "restore each missing directory label from HEAD" in err
    assert "kept containers/CLAUDE.md:" in err and "restored from HEAD" in err
    assert (directory / "README.md").read_bytes() == b"project notes\n"
    monkeypatch.setattr(ker, "_restore", restore)
    assert ker.main(args) == ExitCode.OK
    assert (directory / "AGENTS.md").read_bytes() == b"Container rules\n"


def test_prune_removes_a_top_level_directory_holding_only_removable_labels(
    tmp_path, monkeypatch
):
    directory, records = _prune_label_head(tmp_path, monkeypatch)
    records["containers/CLAUDE.md"] = ("100644", b"@AGENTS.md\n")
    monkeypatch.setattr(ker, "_mode_reason", lambda *a: None)
    for name in ker._DIRECTORY_LABELS:
        mode, data = records["containers/" + name]
        ker._restore(str(tmp_path), "containers/" + name, mode, data)

    outcomes = ker.prune(str(tmp_path), "template", "base", ["containers"])

    assert outcomes == {
        "containers/" + name: ("gone", "", False) for name in ker._DIRECTORY_LABELS
    }
    assert not directory.exists()
    assert ker.prune(str(tmp_path), "template", "base", ["containers"]) == {}


def test_duplicate_updated_is_compared_whole():
    text = _DOC.replace("---\n", "---\nupdated: 2020-01-01\n", 1)
    assert ker.is_edited(_b(text), _b(text.replace("2020-01-01", "2021-01-01")))


def test_a_carry_never_spreads_a_stamp_no_calendar_holds():
    """The latest stamp goes into every side of the merge, so an impossible one
    would replace the two real dates beside it."""
    real = b"---\nupdated: 2026-01-01\n---\n"
    later = b"---\nupdated: 2026-01-02\n---\n"
    impossible = b"---\nupdated: 2026-02-31\n---\n"
    assert ker._one_stamp(real, later) == (later, later)
    assert ker._one_stamp(real, impossible) == (real, impossible)
