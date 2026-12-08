"""
title: Unit — keep_edited_retired (the rule that says a retired file was edited)
kind: tests
layer: n/a
summary: The pure half of scripts/jobs/keep_edited_retired.py, pinned: `is_edited` calls a project's copy unedited only when it differs from the template's blob in nothing but the frontmatter `updated:` value, read through review_docs' `updated_span` (the stamp the restamp writer moves on every update). Any other byte is an edit -- an `owner:` change, a body line that happens to read `updated:`, a CRLF conversion, a stamp added or removed -- and so is a file that is not UTF-8 and differs at all. scripts/audit_project.py's `retired` group imports this same function, so the guard and the audit cannot disagree.
"""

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
            ker, "judge", lambda *a, **k: ([], [], ["could not restore x"])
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
    assert status != ExitCode.SUCCESS
    if finish:
        assert conflict_guard.finish_rerun(finish) in err, err
    else:
        assert "finish_update" not in err, err
