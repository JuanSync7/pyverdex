"""
title: Unit — resolve_stamp_conflicts date and schema accept-lists
kind: tests
layer: n/a
summary: Pins complete ASCII calendar-date lines and the exact leading schema insertion over a base, with Git merge-output equality, LF/CRLF boundaries and kept byte-order marks. Refuses other separators, existing schema keys, template schema-hunk edits, body hunks and invalid dates; covers confinement and write failures.
"""

import os
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts" / "jobs"))
sys.path.insert(0, str(_ROOT / "scripts"))

import config_loader  # noqa: E402
import conflict_guard  # noqa: E402
import resolve_stamp_conflicts as rsc  # noqa: E402
from exit_codes import ExitCode  # noqa: E402

pytestmark = pytest.mark.unit

# copier 9.x passes these labels to `git merge-file -L`; the job must not rely
# on them, which test_marker_labels_are_not_hardcoded holds it to.
# Spelled as repetitions so this file holds no marker text, which a tree scan
# for leftover conflicts (test_copier_update.py's) would read as one.
_LT, _BAR, _EQ, _GT = ("<" * 7, "|" * 7, "=" * 7, ">" * 7)
_OURS = _LT + " before updating\n"
_BASE = _BAR + " last update\n"
_SPLIT = _EQ + "\n"
_THEIRS = _GT + " after updating\n"

_HEAD = "---\ntitle: t\nowner: TBD\n"
_TAIL = "---\n\n# t\n\nbody line\n\nmore body\n"


def _doc(date):
    return _HEAD + "updated: %s\n" % date + _TAIL


def _hunk(ours, theirs, base=None):
    """One conflict hunk, each side a list of lines (with their newlines)."""
    out = _OURS + "".join(ours)
    if base is not None:
        out += _BASE + "".join(base)
    return out + _SPLIT + "".join(theirs) + _THEIRS


def _stamp_conflict(ours, theirs, base=None):
    return (
        _HEAD
        + _hunk(
            ["updated: %s\n" % ours],
            ["updated: %s\n" % theirs],
            None if base is None else ["updated: %s\n" % base],
        )
        + _TAIL
    )


def _b(text):
    return text.encode("utf-8")


def _run(text, *, base=None, project=None, template=None):
    data = text if isinstance(text, bytes) else _b(text)
    # Fixture reconstruction is independent of the production parser. The
    # integration cases bind these bytes to actual git merge outputs from index stages.
    sides = {"ours": [], "theirs": []}
    state = None
    for line in data.decode("utf-8", errors="replace").splitlines(keepends=True):
        if line.startswith(_LT) and state is None:
            state = "ours"
        elif line.startswith(_BAR) and state == "ours":
            state = "base"
        elif line.startswith(_EQ) and state is not None:
            state = "theirs"
        elif line.startswith(_GT) and state is not None:
            state = None
        elif state in sides:
            sides[state].append(line)
        elif state is None:
            for content in sides.values():
                content.append(line)
    project = _b("".join(sides["ours"])) if project is None else project
    template = _b("".join(sides["theirs"])) if template is None else template
    return rsc.resolve_stamp_conflict(data, project, template, base)


@pytest.mark.parametrize(
    "ours, theirs",
    [("2026-03-03", "2026-02-02"), ("2026-02-02", "2026-03-03")],
    ids=["ours_later", "theirs_later"],
)
def test_a_lone_stamp_hunk_resolves_to_the_later_date(ours, theirs):
    out, reason = _run(_stamp_conflict(ours, theirs))
    assert reason == rsc.RESOLVED
    assert out == _b(_doc("2026-03-03"))


def test_equal_dates_resolve_to_that_date():
    """The identical-sides shape a restamp inside a conflicted document left in
    the 7f0a68b rehearsal: no reader can pick a side, but both say the same."""
    out, reason = _run(_stamp_conflict("2026-10-08", "2026-10-08"))
    assert reason == rsc.RESOLVED
    assert out == _b(_doc("2026-10-08"))


def test_an_early_calendar_year_keeps_its_iso_spelling():
    out, reason = _run(_stamp_conflict("0001-01-01", "0002-02-02"))
    assert reason == rsc.RESOLVED
    assert out == _b(_doc("0002-02-02"))


@pytest.mark.parametrize("eol", ["\n", "\r\n"])
def test_a_byte_order_mark_is_preserved(eol):
    text = "\ufeff" + _stamp_conflict("2026-02-02", "2026-03-03")
    out, reason = _run(text.replace("\n", eol))
    assert reason == rsc.RESOLVED
    assert out == _b(("\ufeff" + _doc("2026-03-03")).replace("\n", eol))


@pytest.mark.parametrize("side", ["ours", "theirs", "both"])
@pytest.mark.parametrize("digits", ["٠١٢٣٤٥٦٧٨٩", "０１２３４５６７８９"])
@pytest.mark.parametrize("whole", [False, True])
def test_only_ascii_digits_are_dates(side, digits, whole):
    translate = str.maketrans("0123456789", digits)
    ours, theirs = "2026-02-22", "2026-03-23"
    if side != "theirs":
        ours = (
            ours.translate(translate)
            if whole
            else ours[:-1] + ours[-1].translate(translate)
        )
    if side != "ours":
        theirs = (
            theirs.translate(translate)
            if whole
            else theirs[:-1] + theirs[-1].translate(translate)
        )
    out, reason = _run(_stamp_conflict(ours, theirs))
    assert out is None
    assert reason == rsc.UNPARSABLE_DATE


@pytest.mark.parametrize("extra", [" # comment", " owner: other", " [extra]"])
@pytest.mark.parametrize("side", ["ours", "theirs", "both"])
def test_text_after_the_date_is_not_a_stamp_line(extra, side):
    ours = "2026-02-02" + (extra if side != "theirs" else "")
    theirs = "2026-03-03" + (extra if side != "ours" else "")
    text = _stamp_conflict(ours, theirs)
    out, reason = _run(text)
    assert out is None
    assert reason in rsc.REFUSALS


@pytest.mark.parametrize("delimiter", ["---extra", "----", "--- # comment"])
@pytest.mark.parametrize("side", ["opening", "closing"])
def test_a_delimiter_prefix_does_not_make_frontmatter(delimiter, side):
    text = _stamp_conflict("2026-02-02", "2026-03-03")
    if side == "opening":
        text = text.replace("---\n", delimiter + "\n", 1)
    else:
        text = text.replace(_TAIL, delimiter + "\nbody\n")
    out, reason = _run(text)
    assert out is None
    assert reason in rsc.REFUSALS


@pytest.mark.parametrize("separator", ["\r", "\x0b", "\x85", "\u2028"])
def test_a_stamp_after_a_frontmatter_close_is_body_even_without_lf(separator):
    text = _HEAD + "---" + separator + _STAMP + _TAIL
    out, reason = _run(text)
    assert out is None
    assert reason in rsc.REFUSALS


@pytest.mark.parametrize("separator", ["\r", "\x0b", "\x85", "\u2028"])
def test_a_stamp_side_without_a_git_line_ending_is_left(separator):
    text = (
        _HEAD
        + _hunk(
            ["updated: 2026-02-02" + separator],
            ["updated: 2026-03-03" + separator],
        )
        + _TAIL
    )
    out, reason = _run(text)
    assert out is None
    assert reason in rsc.REFUSALS


def test_a_key_without_yaml_value_spacing_is_left():
    text = _stamp_conflict("2026-02-02", "2026-03-03").replace("updated: ", "updated:")
    out, reason = _run(text)
    assert out is None
    assert reason in rsc.REFUSALS


@pytest.mark.parametrize("space", [" ", "\t", " \t "])
@pytest.mark.parametrize("eol", ["\n", "\r\n"])
def test_horizontal_space_around_the_date_is_kept(space, eol):
    text = _stamp_conflict("2026-02-02", "2026-03-03")
    text = text.replace("updated: ", "updated:" + space)
    text = text.replace("2026-02-02\n", "2026-02-02" + space + "\n")
    text = text.replace("2026-03-03\n", "2026-03-03" + space + "\n")
    expected = _HEAD + "updated:" + space + "2026-03-03" + space + "\n" + _TAIL
    out, reason = _run(text.replace("\n", eol))
    assert reason == rsc.RESOLVED
    assert out == _b(expected.replace("\n", eol))


@pytest.mark.parametrize(
    "base",
    [
        ["updated: 2026-01-01\n"],
        # zdiff3 moves common lines out of the hunk but keeps the whole base.
        ["owner: TBD\n", "updated: 2026-01-01\n", "---\n"],
        [],
    ],
    ids=["diff3", "zdiff3", "empty_base"],
)
def test_the_diff3_base_section_is_ignored(base):
    plain, _ = _run(_stamp_conflict("2026-02-02", "2026-03-03"))
    text = (
        _HEAD
        + _hunk(["updated: 2026-02-02\n"], ["updated: 2026-03-03\n"], base)
        + _TAIL
    )
    out, reason = _run(text)
    assert reason == rsc.RESOLVED
    assert out == plain


def test_crlf_on_both_sides_keeps_crlf():
    text = _stamp_conflict("2026-02-02", "2026-03-03").replace("\n", "\r\n")
    out, reason = _run(text)
    assert reason == rsc.RESOLVED
    assert out == _b(_doc("2026-03-03").replace("\n", "\r\n"))
    lines = out.split(b"\n")
    assert all(line.endswith(b"\r") for line in lines[:-1]), lines
    assert lines[-1] == b""


@pytest.mark.parametrize(
    "labels",
    [
        (_LT + " ours\n", _BAR + " base\n", _GT + " theirs\n"),
        (_LT + "\n", _BAR + "\n", _GT + "\n"),
    ],
    ids=["other_labels", "no_labels"],
)
def test_marker_labels_are_not_hardcoded(labels):
    """The markers are read as `git merge-file` writes them with any label (or
    none): copier's 'before updating' / 'after updating' are its choice."""
    open_, base, close = labels
    text = (
        _HEAD
        + open_
        + "updated: 2026-02-02\n"
        + base
        + "updated: 2026-01-01\n"
        + _SPLIT
        + "updated: 2026-03-03\n"
        + close
        + _TAIL
    )
    out, reason = _run(text)
    assert reason == rsc.RESOLVED
    assert out == _b(_doc("2026-03-03"))


def test_a_setext_underline_outside_the_hunk_is_content():
    """A Markdown heading underlined with exactly seven `=` is a line of the
    document, not a marker, when no hunk is open."""
    tail = "---\n\nTitle\n" + _EQ + "\n\nbody\n"
    text = _HEAD + _hunk(["updated: 2026-02-02\n"], ["updated: 2026-03-03\n"]) + tail
    out, reason = _run(text)
    assert reason == rsc.RESOLVED
    assert out == _b(_HEAD + "updated: 2026-03-03\n" + tail)


_STAMP = _hunk(["updated: 2026-02-02\n"], ["updated: 2026-03-03\n"])
_CONTENT = _hunk(["body line ours\n"], ["body line theirs\n"])

_NOT_STAMP_ONLY = [
    (
        "stamp_plus_content_hunk",
        _HEAD + _STAMP + "---\n\n# t\n\n" + _CONTENT + "\nmore body\n",
        rsc.MORE_THAN_ONE_HUNK,
    ),
    (
        "two_hunks",
        _doc("2026-01-01")
        .replace("body line\n", _CONTENT)
        .replace("more body\n", _hunk(["more ours\n"], ["more theirs\n"])),
        rsc.MORE_THAN_ONE_HUNK,
    ),
    (
        "stamp_and_adjacent_line",
        "---\ntitle: t\n"
        + _hunk(
            ["owner: us\n", "updated: 2026-02-02\n"],
            ["owner: TBD\n", "updated: 2026-03-03\n"],
        )
        + _TAIL,
        rsc.SIDE_NOT_ONE_LINE,
    ),
    (
        "empty_side",
        _HEAD + _hunk([], ["updated: 2026-03-03\n"]) + _TAIL,
        rsc.SIDE_NOT_ONE_LINE,
    ),
    (
        "multi_line_side",
        _HEAD
        + _hunk(
            ["updated: 2026-02-02\n"],
            ["updated: 2026-03-03\n", "status: draft\n", "tags: [x]\n"],
        )
        + _TAIL,
        rsc.SIDE_NOT_ONE_LINE,
    ),
    (
        "body_updated_line",
        _HEAD
        + "updated: 2026-01-01\n---\n\n# t\n\n"
        + _hunk(["updated: 2026-02-02\n"], ["updated: 2026-03-03\n"])
        + "\nmore body\n",
        rsc.NOT_THE_STAMP_LINE,
    ),
    (
        "one_line_content_hunk",
        _doc("2026-01-01").replace("body line\n", _CONTENT),
        rsc.NOT_THE_STAMP_LINE,
    ),
    (
        "stamp_spacing",
        _HEAD + _hunk(["updated:   2026-02-02\n"], ["updated: 2026-03-03\n"]) + _TAIL,
        rsc.DIFFERS_OUTSIDE_STAMP,
    ),
    (
        "crlf_one_side",
        _HEAD + _hunk(["updated: 2026-02-02\r\n"], ["updated: 2026-03-03\n"]) + _TAIL,
        rsc.LINE_ENDINGS_DIFFER,
    ),
    (
        "unbalanced_markers",
        _HEAD
        + _OURS
        + "updated: 2026-02-02\n"
        + _SPLIT
        + "updated: 2026-03-03\n"
        + _TAIL,
        rsc.UNBALANCED,
    ),
    (
        "stray_close_marker",
        _doc("2026-01-01") + _THEIRS,
        rsc.UNBALANCED,
    ),
    (
        "non_utf8",
        _b(_stamp_conflict("2026-02-02", "2026-03-03")).replace(
            b"body line", b"body \xff line"
        ),
        rsc.NOT_UTF8,
    ),
    ("no_markers", _doc("2026-01-01"), rsc.NO_HUNK),
    (
        "no_frontmatter",
        _hunk(["updated: 2026-02-02\n"], ["updated: 2026-03-03\n"]) + "body\n",
        rsc.NO_FIELD,
    ),
    (
        "bare_updated_key",
        _HEAD + _hunk(["updated:\n"], ["updated: 2026-03-03\n"]) + _TAIL,
        rsc.NO_FIELD,
    ),
]


@pytest.mark.parametrize(
    "text, reason",
    [(t, r) for _, t, r in _NOT_STAMP_ONLY],
    ids=[i for i, _, _ in _NOT_STAMP_ONLY],
)
def test_a_conflict_that_is_not_stamp_only_is_left(text, reason):
    out, got = _run(text)
    assert out is None
    assert got == reason
    assert got in rsc.REFUSALS


@pytest.mark.parametrize("side", ["ours", "theirs"])
@pytest.mark.parametrize(
    "bad",
    ["2026-13-40", "TBD", "2026-02-30", '""'],
    ids=["2026-13-40", "TBD", "2026-02-30", "empty"],
)
def test_a_malformed_date_is_left_and_named(bad, side):
    """Never the parsable side: a stamp that is not a date is the operator's.
    2026-02-30 passes ISO_DATE and fails the calendar, so the check is not the
    regex alone."""
    good = "2026-03-03"
    ours, theirs = (bad, good) if side == "ours" else (good, bad)
    out, reason = _run(_stamp_conflict(ours, theirs))
    assert out is None
    assert reason == rsc.UNPARSABLE_DATE


def test_the_field_is_read_through_review_docs(monkeypatch):
    """The field grammar is review_docs' `updated_span`, the reader the restamp
    writer and check_Q share; the job carries no regex of its own for it."""
    monkeypatch.setattr(rsc.review_docs, "updated_span", lambda text: None)
    out, reason = _run(_stamp_conflict("2026-02-02", "2026-03-03"))
    assert out is None
    assert reason == rsc.NO_FIELD


def test_the_reasons_are_a_closed_vocabulary():
    """Every reason the job can print is a member of REASONS, once."""
    assert isinstance(rsc.REASONS, tuple)
    assert len(set(rsc.REASONS)) == len(rsc.REASONS)
    assert rsc.RESOLVED in rsc.REASONS
    assert set(rsc.REFUSALS) | set(rsc.SKIPS) | {rsc.RESOLVED} == set(rsc.REASONS)
    used = {r for _, _, r in _NOT_STAMP_ONLY} | {
        rsc.UNPARSABLE_DATE,
        rsc.SIDE_MISMATCH,
        rsc.UNSUPPORTED_SEPARATOR,
        rsc.NO_BASE,
        rsc.NOT_SCHEMA_INSERTION,
        "duplicate updated: key; keep one",
        "quoted updated: key; write it bare",
    }
    assert used == set(rsc.REFUSALS), "a refusal no test reaches"


@pytest.mark.parametrize(
    "first", [False, True], ids=["parent_escape", "abort_before_write"]
)
def test_parent_escape(escaped, monkeypatch, first):
    root, outside = escaped
    before = (
        "---\n"
        + "<" * 7
        + " ours\nupdated: 2020-01-01\n"
        + "=" * 7
        + "\nupdated: 2021-01-01\n"
        + ">" * 7
        + " theirs\n---\n"
    ).encode()
    sentinel = outside / "z.md"
    sentinel.write_bytes(before)
    paths = ["linked/z.md"]
    if first:
        (root / "a.md").write_bytes(before)
        paths.insert(0, "a.md")
    monkeypatch.setattr(
        rsc,
        "unmerged",
        lambda root: {
            p: {"2": ("100644", "a" * 40), "3": ("100644", "b" * 40)} for p in paths
        },
    )
    monkeypatch.setattr(rsc, "_git", lambda *args: b"")
    rc = rsc.main(["--root", str(root)])
    assert sentinel.read_bytes() == before
    if first:
        assert (root / "a.md").read_bytes() == before
    assert rc == ExitCode.USAGE


@pytest.mark.parametrize("removed", [False, True])
def test_internal_parent_link(tmp_path, monkeypatch, removed):
    root = tmp_path / "project"
    real = root / "real"
    real.mkdir(parents=True)
    (root / "alias").symlink_to(real, target_is_directory=True)
    before = (
        "---\n"
        + "<" * 7
        + " ours\nupdated: 2020-01-01\n"
        + "=" * 7
        + "\nupdated: 2021-01-01\n"
        + ">" * 7
        + " theirs\n---\n"
    ).encode()
    doc = real / "a.md"
    doc.write_bytes(before)
    monkeypatch.setattr(
        rsc,
        "unmerged",
        lambda root: {
            "alias/a.md": {
                "1": ("100644", "c" * 40),
                "2": ("100644", "a" * 40),
                "3": ("100644", "b" * 40),
            }
        },
    )

    def git(_root, args, stdin=None):
        if args[:2] == ["cat-file", "blob"]:
            date = "2020-01-01" if args[2] == "a" * 40 else "2021-01-01"
            return ("---\nupdated: " + date + "\n---\n").encode()
        return b""

    monkeypatch.setattr(rsc, "_git", git)

    def merged(
        root: str, project: bytes, base: bytes, template: bytes
    ) -> tuple[bytes, bytes]:
        if removed:
            doc.unlink()
        return project, template

    monkeypatch.setattr(rsc, "_merged_sides", merged)
    status = rsc.main(["--root", str(root)])
    if removed:
        assert status == ExitCode.USAGE
        assert list(real.iterdir()) == []
    else:
        assert status == ExitCode.OK
        assert doc.read_bytes() == b"---\nupdated: 2021-01-01\n---\n"


@pytest.mark.parametrize("side", ["project", "template"])
def test_reconstructed_sides_must_match_the_git_merge_outputs(side):
    text = _stamp_conflict("2026-02-02", "2026-03-03")
    out, reason = _run(text, **{side: b"different git blob\n"})
    assert (out, reason) == (None, rsc.SIDE_MISMATCH)


@pytest.mark.parametrize(
    "separator", ["\r", "\v", "\f", "\x1c", "\x1d", "\x1e", "\x85", "\u2028", "\u2029"]
)
@pytest.mark.parametrize("schema", [False, True])
def test_one_line_reader_refuses_non_git_separators(separator, schema):
    if schema:
        text = (
            "---\n"
            + _hunk(
                ["title: mine\n"], ["schema: doc/1\n", "title: old\n"], ["title: old\n"]
            )
            + _TAIL
        )
    else:
        text = _stamp_conflict("2026-02-02", "2026-03-03")
    text = text.replace("body line\n\n", "body line" + separator + "following text\n\n")
    assert _run(text) == (None, rsc.UNSUPPORTED_SEPARATOR)


def test_schema_merge_style_requires_a_base():
    text = (
        "---\n" + _hunk(["title: mine\n"], ["schema: doc/1\n", "title: old\n"]) + _TAIL
    )
    assert _run(text) == (None, rsc.NO_BASE)
    out, reason = _run(text, base=_b("---\ntitle: old\n" + _TAIL))
    assert (out, reason) == (
        _b("---\nschema: doc/1\ntitle: mine\n" + _TAIL),
        rsc.RESOLVED,
    )


@pytest.mark.parametrize(
    "prefix, ours, theirs, base, tail",
    [
        (
            "---\nowner: t\n",
            "title: mine\n",
            "schema: doc/1\ntitle: old\n",
            "title: old\n",
            _TAIL,
        ),
        (
            "---\n",
            "title: mine\n",
            "schema: doc/1\ntitle: changed\n",
            "title: old\n",
            _TAIL,
        ),
        (
            "---\n",
            "title: mine\n",
            "schema: doc/1\nowner: other\ntitle: old\n",
            "title: old\n",
            _TAIL,
        ),
        (
            "---\n",
            "title: mine\n",
            "schema: doc/1\ntitle: old\n",
            "title: old\n",
            "schema: old/1\n" + _TAIL,
        ),
        (
            "---\n",
            "title: mine\n",
            "schema: doc/1\ntitle: old\n",
            "title: old\n",
            "'schema': old/1\n" + _TAIL,
        ),
        (
            "---\n",
            "title: mine\n",
            "schema: doc/1\ntitle: old\n",
            "title: old\n",
            "  schema: nested/1\n" + _TAIL,
        ),
        (
            "---\n",
            "title: mine\n---\nbody: project\n",
            "schema: doc/1\ntitle: old\n---\nbody: base\n",
            "title: old\n---\nbody: base\n",
            "",
        ),
        (
            "---\n",
            "title: mine\n",
            "schema: doc/1\ntitle: old\n",
            "title: old\n",
            "body without closing delimiter\n",
        ),
    ],
    ids=[
        "not-first",
        "template-edit",
        "extra-key",
        "existing-schema",
        "quoted-schema",
        "nested-schema",
        "crosses-close",
        "unclosed",
    ],
)
def test_schema_insertion_accepts_only_the_ruled_shape(
    prefix, ours, theirs, base, tail
):
    text = prefix + _hunk([ours], [theirs], [base]) + tail
    assert _run(text) == (None, rsc.NOT_SCHEMA_INSERTION)


@pytest.mark.parametrize(
    "finish", [None, "/opt/py 3/bin/python"], ids=["plain", "under-update"]
)
@pytest.mark.parametrize("case", ["root", "manifest", "cannot-read", "failed"])
def test_a_refusal_names_the_finish_command_under_an_update(
    tmp_path, monkeypatch, capsys, case, finish
):
    """Under an update the next step is the finish command, because copier
    stops at the first failed migration; elsewhere it is the job's own words."""
    root = tmp_path / "missing" if case == "root" else tmp_path
    if case == "failed":
        monkeypatch.setattr(rsc, "run", lambda _root: ([], [], ["docs/a.md"]))
    elif case != "root":

        def refuse(_root):
            if case == "manifest":
                cause = config_loader.ConfigError("config/project.json", ["unreadable"])
                raise rsc.JobError("cannot read") from cause
            raise rsc.JobError("cannot read")

        monkeypatch.setattr(rsc, "run", refuse)
    flags = ["--finish-with", finish] if finish else []

    status = rsc.main(["--root", str(root), *flags])

    err = capsys.readouterr().err
    assert status != ExitCode.OK
    if finish:
        assert conflict_guard.finish_rerun(finish) in err, err
    else:
        assert "finish_update" not in err, err


def _keep_every_temporary(monkeypatch):
    """Make removing a temporary file fail, as it does when the directory went
    read-only after the temporary was made; every other removal still works."""
    real = os.unlink

    def refuse(path, *args, **kwargs):
        if str(path).endswith(".tmp"):
            raise PermissionError(13, "Permission denied", str(path))
        return real(path, *args, **kwargs)

    monkeypatch.setattr(rsc.os, "unlink", refuse)


def test_a_temporary_that_cannot_be_removed_is_named_beside_the_write_error(
    tmp_path, monkeypatch
):
    """The write fails and so does the cleanup: the error raised keeps the
    write's own cause, names the temporary left behind, and the target is as it
    was."""
    doc = tmp_path / "a.md"
    doc.write_bytes(b"old")

    def refuse(_src, _dst):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(rsc.os, "replace", refuse)
    _keep_every_temporary(monkeypatch)

    with pytest.raises(OSError) as caught:
        rsc.atomic_write.write_atomic(str(doc), b"new")

    left = [p.name for p in tmp_path.iterdir() if p.name.endswith(".tmp")]
    assert len(left) == 1, left
    message = str(caught.value)
    assert message.startswith("[Errno 28] No space left on device"), message
    assert left[0] in message and "could not be removed" in message, message
    assert isinstance(caught.value.__cause__, OSError)
    assert caught.value.__cause__.errno == 28
    assert doc.read_bytes() == b"old"


def _unlink_cleanup_case(monkeypatch, tmp_path, unlink_error):
    """Fail the write after the temporary exists, make os.path.exists answer
    False for it (a refused stat does), and make the removal raise
    *unlink_error*; returns the target and the error _write_atomic raises."""
    doc = tmp_path / "a.md"
    doc.write_bytes(b"old")

    def refuse(_src, _dst):
        raise OSError(28, "No space left on device")

    real_exists = os.path.exists
    real_unlink = os.unlink

    def blind(path):
        return False if str(path).endswith(".tmp") else real_exists(path)

    def unlink(path, *args, **kwargs):
        if str(path).endswith(".tmp"):
            raise unlink_error
        return real_unlink(path, *args, **kwargs)

    monkeypatch.setattr(rsc.os, "replace", refuse)
    monkeypatch.setattr(rsc.os.path, "exists", blind)
    monkeypatch.setattr(rsc.os, "unlink", unlink)
    with pytest.raises(OSError) as caught:
        rsc.atomic_write.write_atomic(str(doc), b"new")
    return doc, caught.value


def test_a_temporary_whose_stat_is_refused_is_still_named(tmp_path, monkeypatch):
    """os.path.exists answers False when the stat itself is refused, so the
    cleanup must try the removal directly: the failed removal is named after
    the write's own error, which stays the cause."""
    doc, error = _unlink_cleanup_case(
        monkeypatch, tmp_path, PermissionError(13, "Permission denied", "x.tmp")
    )

    message = str(error)
    left = [p.name for p in tmp_path.iterdir() if p.name.endswith(".tmp")]
    assert len(left) == 1, left
    assert message.startswith("[Errno 28] No space left on device"), message
    assert left[0] in message and "could not be removed" in message, message
    assert error.__cause__.errno == 28
    assert doc.read_bytes() == b"old"


def test_a_temporary_already_gone_leaves_no_leftover_to_name(tmp_path, monkeypatch):
    """A removal that finds the temporary missing is a clean cleanup: the
    write's own error is raised unchanged."""
    _doc, error = _unlink_cleanup_case(
        monkeypatch, tmp_path, FileNotFoundError(2, "No such file", "x.tmp")
    )

    assert str(error) == "[Errno 28] No space left on device"
    assert "could not be removed" not in str(error)


def test_duplicate_updated_is_refused():
    conflict = _stamp_conflict("2026-01-01", "2026-02-01")
    extra = "updated: 2020-01-01\n"
    conflict = conflict.replace(_HEAD, _HEAD + extra)
    project = (_HEAD + extra + "updated: 2026-01-01\n" + _TAIL).encode()
    template = (_HEAD + extra + "updated: 2026-02-01\n" + _TAIL).encode()
    result, why = rsc.resolve_stamp_conflict(conflict.encode(), project, template)
    assert result is None and "duplicate updated" in why


@pytest.mark.parametrize("governed", [False, True])
@pytest.mark.parametrize(
    "fault,reason",
    [("quoted", "quoted"), ("duplicate", "duplicate")],
)
def test_any_stamped_document_refuses_stamp_fault(governed, fault, reason):
    text = _stamp_conflict("2026-01-01", "2026-02-01")
    if governed:
        text = text.replace("title: t\n", "title: t\nkind: doc\nform: guide\n")
    if fault == "quoted":
        text = text.replace("updated:", '"updated":')
    else:
        text = text.replace("owner: TBD\n", "owner: TBD\nupdated: 2025-01-01\n")
    result, why = _run(text)
    assert result is None and reason in why


@pytest.mark.parametrize("name", ["README.md", "CONVENTIONS.md"])
@pytest.mark.parametrize(
    "fault,reason",
    [("quoted", "quoted"), ("duplicate", "duplicate")],
)
def test_run_names_any_stamped_document_fault(
    tmp_path, monkeypatch, capsys, name, fault, reason
):
    text = _stamp_conflict("2026-01-01", "2026-02-01")
    project = _doc("2026-01-01")
    template = _doc("2026-02-01")

    def malformed(value):
        if fault == "quoted":
            return value.replace("updated:", '"updated":')
        return value.replace("owner: TBD\n", "owner: TBD\nupdated: 2025-01-01\n")

    text, project, template = map(malformed, (text, project, template))
    doc = tmp_path / name
    doc.write_text(text, encoding="utf-8")
    monkeypatch.setattr(
        rsc,
        "unmerged",
        lambda root: {
            name: {
                "1": ("100644", "c" * 40),
                "2": ("100644", "a" * 40),
                "3": ("100644", "b" * 40),
            }
        },
    )

    def git(root, args, stdin=None):
        if args[:2] == ["cat-file", "blob"]:
            return (project if args[2] == "a" * 40 else template).encode()
        return b""

    monkeypatch.setattr(rsc, "_git", git)
    monkeypatch.setattr(
        rsc, "_merged_sides", lambda *args: (project.encode(), template.encode())
    )
    assert rsc.main(["--root", str(tmp_path)]) == ExitCode.OK
    message = capsys.readouterr().err
    assert name in message and reason in message
    assert doc.read_text(encoding="utf-8") == text
