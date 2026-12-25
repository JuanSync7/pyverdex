"""
title: Unit — stamp_docs (the writer of the frontmatter format stamp)
kind: tests
layer: n/a
summary: scripts/jobs/stamp_docs.py pinned. `stamp_text` inserts `schema: keel-doc/1` as the first frontmatter key, in the document's own line ending, changes no other byte, leaves a document that already carries it alone, refuses one that carries another value (reported, never overwritten), and writes nothing into a text with no frontmatter, one whose block never closes or one that starts with a BOM (the gate reports the mark; a property test holds the job's stamping to the gate's reader over openers, line endings, a BOM and unterminated shapes). A run stamps the documents check_A governs, selected by scripts/corpus_level.py `is_governed` (the parity test sets the run beside check_A's own judged set on one tree), and a governed document's `.md.jinja` twin with it; leaves an ungoverned Markdown file byte for byte; stamps a link and its target once and keeps the link a link; skips a document that holds a conflict hunk; exits 1 and names the file when a stamp holds another value while the rest are still stamped; a second run changes no byte; `--check` lists and writes nothing; a link that leaves the root exits 2 before any write; and a root with no governed document fails.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts" / "jobs"))
sys.path.insert(0, str(_ROOT / "scripts"))

import check_structure as cs  # noqa: E402
import config_loader  # noqa: E402
import conflict_guard  # noqa: E402
import corpus_level  # noqa: E402
import stamp_docs  # noqa: E402
from child_env import build_child_env  # noqa: E402
from exit_codes import ExitCode  # noqa: E402

pytestmark = pytest.mark.unit

STAMP = corpus_level.doc_stamp()
LINE = "%s: %s" % (corpus_level.DOC_FORMAT_KEY, STAMP)
_FM = "---\ntitle: T\nkind: rules\nupdated: 2026-01-01\n---\n# T\n"
# Spelled as repetitions so this file holds no marker text: the leftover-marker
# tree scans read it too.
_OPEN = "<" * 7
_MID = "=" * 7
_CLOSE = ">" * 7
_BOM = chr(0xFEFF)


def _write(root, rel, text):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def _tree(root):
    """Every file under *root* with its bytes, links by target."""
    out = {}
    for dirpath, _dirs, names in os.walk(str(root)):
        for name in names:
            full = os.path.join(dirpath, name)
            rel = os.path.relpath(full, str(root))
            out[rel] = (
                os.readlink(full) if os.path.islink(full) else Path(full).read_bytes()
            )
    return out


def _run(root, *flags):
    return stamp_docs.main(["--root", str(root), *flags])


def _second_line(path):
    return path.read_text(encoding="utf-8").splitlines()[1]


def test_the_stamp_is_the_first_key_and_no_other_byte_moves():
    assert stamp_docs.stamp_text(_FM, STAMP) == "---\n%s\n%s" % (LINE, _FM[4:])


def test_planning_needs_only_the_root_and_reports_whether_a_document_was_seen(tmp_path):
    assert stamp_docs._plan(str(tmp_path)) == ([], [], False, False)
    doc = _write(tmp_path, "docs/a.md", _FM)

    rows, notes, failed, seen = stamp_docs._plan(str(tmp_path))

    assert rows == [("docs/a.md", str(doc), stamp_docs.stamp_text(_FM, STAMP))]
    assert notes == [] and not failed and seen
    assert doc.read_text(encoding="utf-8") == _FM


@pytest.mark.parametrize("adjacent", [True, False], ids=["adjacent", "separated"])
def test_an_updated_edit_conflicts_with_a_stamp_only_when_adjacent(tmp_path, adjacent):
    """Git merges a stamp beside an edited first key as one conflict, keeping
    the complete project and template sides for the project to resolve."""
    keys = ["updated: 2026-01-01\n", "title: T\n", "kind: rules\n"]
    if not adjacent:
        keys = keys[1:] + keys[:1]
    base = "---\n" + "".join(keys) + "---\n# T\nproject body\n"
    project = base.replace("2026-01-01", "2026-02-02")
    template = stamp_docs.stamp_text(base, STAMP)
    paths = [
        _write(tmp_path, name, text)
        for name, text in [("project", project), ("base", base), ("template", template)]
    ]
    timeout = config_loader.resolve(
        config_loader.read(str(_ROOT)),
        config_loader.rows(("tests", "child_timeout_seconds")),
        config_loader.CONFIG_FILE,
    )[("tests", "child_timeout_seconds")]

    merged = subprocess.run(
        [
            "git",
            "merge-file",
            "-p",
            "-L",
            "project",
            "-L",
            "base",
            "-L",
            "template",
            *map(str, paths),
        ],
        env=build_child_env(),
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )

    assert merged.stderr == ""
    if adjacent:
        assert merged.returncode == 1
        assert merged.stdout == (
            "---\n"
            + _OPEN
            + " project\nupdated: 2026-02-02\n"
            + _MID
            + "\n"
            + LINE
            + "\nupdated: 2026-01-01\n"
            + _CLOSE
            + " template\n"
            + "".join(keys[1:])
            + "---\n# T\nproject body\n"
        )
    else:
        assert merged.returncode == 0
        assert merged.stdout == stamp_docs.stamp_text(project, STAMP)
    assert [path.read_text(encoding="utf-8") for path in paths] == [
        project,
        base,
        template,
    ]


def test_an_in_root_link_and_its_target_are_written_once(tmp_path, monkeypatch, capsys):
    target = _write(tmp_path, "docs/target.md", _FM)
    link = tmp_path / "docs" / "alias.md"
    link.symlink_to("target.md")
    writes = []
    real_write = stamp_docs.atomic_write.write_atomic

    def write(path, data, **kwargs):
        writes.append(path)
        real_write(path, data, **kwargs)

    monkeypatch.setattr(stamp_docs.atomic_write, "write_atomic", write)

    assert _run(tmp_path) == ExitCode.OK
    assert writes == [str(target)]
    assert link.is_symlink() and os.readlink(link) == "target.md"
    assert target.read_text(encoding="utf-8") == stamp_docs.stamp_text(_FM, STAMP)
    assert capsys.readouterr().out.splitlines() == ["docs/alias.md"]
    before = _tree(tmp_path)
    assert _run(tmp_path) == ExitCode.OK
    assert writes == [str(target)] and _tree(tmp_path) == before


def test_the_stamp_keeps_the_documents_line_ending():
    crlf = _FM.replace("\n", "\r\n")
    assert stamp_docs.stamp_text(crlf, STAMP) == "---\r\n%s\r\n%s" % (LINE, crlf[5:])


def test_a_text_that_starts_with_a_bom_has_no_block_as_the_gate_reads_it():
    """check_A opens its file as plain UTF-8, so the mark is the first character
    and the first line is not `---`; the writer judges the same text."""
    with pytest.raises(stamp_docs.NotStampable):
        stamp_docs.stamp_text(_BOM + _FM, STAMP)
    assert corpus_level.frontmatter_keys(_BOM + _FM) is None


def test_a_document_that_already_carries_the_stamp_is_left_alone():
    done = stamp_docs.stamp_text(_FM, STAMP)
    assert stamp_docs.stamp_text(done, STAMP) is None


@pytest.mark.parametrize("other", ["keel-doc/2", "other/1", "1", "'keel-doc/1'"])
def test_a_document_with_another_value_is_refused_not_overwritten(other):
    text = _FM.replace("kind: rules", "kind: rules\nschema: %s" % other)
    with pytest.raises(stamp_docs.ForeignStamp) as caught:
        stamp_docs.stamp_text(text, STAMP)
    assert other in str(caught.value)


def test_an_indented_or_body_schema_line_is_not_the_key():
    nested = _FM.replace("kind: rules", "kind: rules\ncdm:\n  schema: x")
    assert stamp_docs.stamp_text(nested, STAMP) is not None
    body = _FM + "schema: in prose\n"
    assert stamp_docs.stamp_text(body, STAMP) is not None


@pytest.mark.parametrize("text", ["# Title\n", "---\ntitle: T\nkind: rules\n", ""])
def test_no_frontmatter_or_an_unclosed_block_is_not_stampable(text):
    with pytest.raises(stamp_docs.NotStampable):
        stamp_docs.stamp_text(text, STAMP)


def test_a_governed_document_gets_the_stamp_and_an_ungoverned_one_does_not(tmp_path):
    _write(tmp_path, "README.md", _FM)
    _write(tmp_path, "docs/guide.md", _FM)
    _write(tmp_path, "agents/t/x.tool.md", _FM)
    _write(tmp_path, "src/page.md", _FM.replace("rules", "doc"))
    ungoverned = _write(tmp_path, "src/notes.md", _FM)
    prose = _write(tmp_path, "CHANGELOG.md", "# Changes\n")
    before = {p: p.read_bytes() for p in (ungoverned, prose)}

    assert _run(tmp_path) == ExitCode.OK

    for rel in ("README.md", "docs/guide.md", "agents/t/x.tool.md", "src/page.md"):
        assert _second_line(tmp_path / rel) == LINE, rel
    assert {p: p.read_bytes() for p in before} == before


def test_the_twin_of_a_governed_document_is_stamped_with_it(tmp_path):
    _write(tmp_path, "README.md", _FM)
    twin = _write(tmp_path, "README.md.jinja", _FM + "{{ project_name }}\n")

    assert _run(tmp_path) == ExitCode.OK

    assert _second_line(twin) == LINE


def test_the_import_file_is_never_stamped_and_its_rules_file_is_stamped_once(tmp_path):
    target = _write(tmp_path, "AGENTS.md", _FM)
    stub = _write(tmp_path, "CLAUDE.md", "@AGENTS.md\n")
    _write(tmp_path, "docs/CLAUDE.md", "@AGENTS.md\n")

    assert _run(tmp_path) == ExitCode.OK

    assert not stub.is_symlink()
    assert stub.read_bytes() == b"@AGENTS.md\n"
    assert (tmp_path / "docs/CLAUDE.md").read_bytes() == b"@AGENTS.md\n"
    assert target.read_text(encoding="utf-8").count(LINE) == 1


@pytest.mark.parametrize("suffix", [".md", ".md.jinja"])
def test_a_document_with_another_schema_value_fails_the_run_and_is_not_written(
    tmp_path, capsys, suffix
):
    if suffix == ".md.jinja":
        _write(tmp_path, "docs/odd.md", _FM)
    odd = _write(
        tmp_path,
        "docs/odd" + suffix,
        _FM.replace("kind: rules", "kind: rules\nschema: keel-doc/9"),
    )
    fine = _write(tmp_path, "docs/fine.md", _FM)
    odd_before = odd.read_bytes()

    assert _run(tmp_path) == ExitCode.FAILED

    err = capsys.readouterr().err
    assert "docs/odd" + suffix in err and "keel-doc/9" in err, err
    assert odd.read_bytes() == odd_before
    assert _second_line(fine) == LINE


def test_a_second_run_changes_no_byte(tmp_path):
    _write(tmp_path, "README.md", _FM)
    _write(tmp_path, "README.md.jinja", _FM)
    _write(tmp_path, "docs/a.md", _FM)
    _write(tmp_path, "CLAUDE.md", "@AGENTS.md\n")
    assert _run(tmp_path) == ExitCode.OK
    once = _tree(tmp_path)

    assert _run(tmp_path) == ExitCode.OK

    assert _tree(tmp_path) == once


def test_a_document_without_frontmatter_or_with_an_unclosed_block_is_not_written(
    tmp_path, capsys
):
    bare = _write(tmp_path, "docs/bare.md", "# No block\n")
    unclosed = _write(tmp_path, "docs/open.md", "---\ntitle: T\n# never closed\n")
    _write(tmp_path, "docs/fine.md", _FM)
    before = (bare.read_bytes(), unclosed.read_bytes())

    assert _run(tmp_path) == ExitCode.OK

    assert (bare.read_bytes(), unclosed.read_bytes()) == before
    err = capsys.readouterr().err
    assert "docs/bare.md" in err and "docs/open.md" in err, err


def test_a_document_that_holds_a_conflict_hunk_is_left_for_the_merge(tmp_path, capsys):
    text = _FM.replace(
        "updated: 2026-01-01",
        "%s mine\nupdated: 2026-01-01\n%s\nupdated: 2026-02-02\n%s theirs"
        % (_OPEN, _MID, _CLOSE),
    )
    held = _write(tmp_path, "docs/held.md", text)
    _write(tmp_path, "docs/fine.md", _FM)

    assert _run(tmp_path) == ExitCode.OK

    assert held.read_text(encoding="utf-8") == text
    assert "docs/held.md" in capsys.readouterr().err


def test_check_lists_what_a_run_would_stamp_and_writes_nothing(tmp_path, capsys):
    _write(tmp_path, "docs/a.md", _FM)
    before = _tree(tmp_path)

    assert _run(tmp_path, "--check") == ExitCode.FAILED

    assert _tree(tmp_path) == before
    assert "docs/a.md" in capsys.readouterr().out
    assert _run(tmp_path) == ExitCode.OK
    assert _run(tmp_path, "--check") == ExitCode.OK


def test_a_link_that_leaves_the_root_is_refused_before_any_write(tmp_path):
    outside = _write(tmp_path / "outside", "target.md", _FM)
    root = tmp_path / "root"
    _write(root, "docs/a.md", _FM)
    os.symlink(str(outside), str(root / "docs" / "leak.md"))
    before = (_tree(root), outside.read_bytes())

    assert _run(root) == ExitCode.USAGE

    assert (_tree(root), outside.read_bytes()) == before


def test_a_root_with_no_governed_document_fails(tmp_path):
    _write(tmp_path, "src/notes.md", _FM)

    assert _run(tmp_path) == ExitCode.FAILED


def test_the_walk_skips_the_directories_no_writer_descends_into(tmp_path):
    _write(tmp_path, "README.md", _FM)
    skipped = _write(tmp_path, "node_modules/docs/a.md", _FM)
    before = skipped.read_bytes()

    assert _run(tmp_path) == ExitCode.OK

    assert skipped.read_bytes() == before


def test_the_run_stamps_exactly_the_documents_check_a_judges(tmp_path, monkeypatch):
    """The selection is one rule: the files check_A validates on a tree are the
    files a run stamps, links resolved to the file they name."""
    monkeypatch.setattr(cs, "ROOT", str(tmp_path))
    monkeypatch.setattr(cs, "errors", [])
    monkeypatch.setattr(cs, "warnings", [])
    monkeypatch.setattr(cs, "GOVERNED", [])
    for rel in (
        "README.md",
        "AGENTS.md",
        "docs/a.md",
        "docs/sub/b.md",
        "test-docs/c.md",
        "agents/t/x.tool.md",
        "agents/t/prompt.md",
        "src/notes.md",
        "CHANGELOG.md",
    ):
        _write(tmp_path, rel, _FM)
    _write(tmp_path, "src/page.md", _FM.replace("kind: rules", "kind: doc"))
    _write(tmp_path, "src/form.md", _FM.replace("kind: rules", "form: guide"))
    _write(tmp_path, "CLAUDE.md", "@AGENTS.md\n")

    cs.check_A()
    judged = {os.path.realpath(str(tmp_path / rel)) for rel, _k, _o in cs.GOVERNED}

    assert _run(tmp_path) == ExitCode.OK
    stamped = {
        os.path.realpath(str(p))
        for p in tmp_path.rglob("*.md")
        if LINE in p.read_text(encoding="utf-8")
    }
    assert stamped == judged
    assert len(judged) >= 8


@pytest.mark.parametrize(
    "first,second",
    [
        ("keel-doc/1", "alien/99"),
        ("alien/99", "keel-doc/1"),
        ("keel-doc/1", "keel-doc/1"),
    ],
    ids=["known-then-alien", "alien-then-known", "same-twice"],
)
@pytest.mark.parametrize("flags", [(), ("--check",)], ids=["write", "check"])
@pytest.mark.parametrize("suffix", [".md", ".md.jinja"])
def test_a_block_with_two_schema_keys_is_refused_and_not_written(
    tmp_path, capsys, first, second, flags, suffix
):
    """The gate keeps the last of two keys and a first-match reader keeps the
    first, so a block holding two is judged by neither: both refuse it."""
    text = "---\nschema: %s\nschema: %s\ntitle: T\nupdated: 2026-01-01\n---\n# T\n" % (
        first,
        second,
    )
    if suffix == ".md.jinja":
        _write(tmp_path, "README.md", _FM)
    doubled = _write(tmp_path, "README" + suffix, text)
    other = _write(tmp_path, "docs/a.md", _FM)

    assert _run(tmp_path, *flags) == ExitCode.FAILED

    assert doubled.read_text(encoding="utf-8") == text
    assert "README" + suffix in capsys.readouterr().err
    if flags:
        assert other.read_text(encoding="utf-8") == _FM
    else:
        assert LINE in other.read_text(encoding="utf-8")


_QUOTED_BLOCKS = {
    "double-alone": '"schema": keel-doc/1\n',
    "single-alone": "'schema': keel-doc/1\n",
    "bare-then-quoted": 'schema: keel-doc/1\n"schema": keel-doc/1\n',
    "quoted-then-bare": "'schema': keel-doc/1\nschema: keel-doc/1\n",
}


@pytest.mark.parametrize("name", sorted(_QUOTED_BLOCKS))
def test_stamp_text_refuses_a_quoted_stamp_key(name):
    text = "---\n" + _QUOTED_BLOCKS[name] + "title: T\nupdated: 2026-01-01\n---\n# T\n"
    with pytest.raises(stamp_docs.QuotedStamp):
        stamp_docs.stamp_text(text, STAMP)


@pytest.mark.parametrize("suffix", [".md", ".md.jinja"])
@pytest.mark.parametrize("name", sorted(_QUOTED_BLOCKS))
@pytest.mark.parametrize("flags", [(), ("--check",)], ids=["write", "check"])
def test_a_quoted_stamp_key_fails_the_run_names_the_file_and_writes_no_byte(
    tmp_path, capsys, suffix, name, flags
):
    """YAML reads `"schema":` as the stamp key and the line readers do not, so
    inserting a bare key would make a second one: the document is named and
    left, and the other documents are still stamped."""
    quoted = (
        "---\n"
        + _QUOTED_BLOCKS[name]
        + "title: T\nkind: doc\nupdated: 2026-01-01\n---\n# T\n"
    )
    refused = _write(tmp_path, "docs/a" + suffix, quoted)
    other = _write(tmp_path, "docs/b.md", _FM)

    assert _run(tmp_path, *flags) == ExitCode.FAILED

    assert refused.read_text(encoding="utf-8") == quoted
    err = capsys.readouterr().err
    assert "docs/a" + suffix in err and "quoted" in err, err
    if flags:
        assert other.read_text(encoding="utf-8") == _FM
    else:
        assert LINE in other.read_text(encoding="utf-8")


def _declare_cache(root, folder):
    _write(root, "config/project.json", '{"tests": {"cache_dir": "%s"}}\n' % folder)


def _ignore_in_new_repo(root, line):
    """Make *root* a git work tree whose .gitignore holds *line*: a declared
    cache is left out of the walk only while git ignores it."""
    _write(root, ".gitignore", line + "\n")
    subprocess.run(
        ["git", "init", "-q"], cwd=str(root), env=build_child_env(), check=True
    )


def test_the_loop_cache_the_gate_leaves_out_is_not_stamped(tmp_path):
    """check_structure's walk never enters a declared cache git ignores, so the
    writer must not rewrite what the gate does not judge; a folder of the same
    name elsewhere is still walked, since the gate matches the real path."""
    _declare_cache(tmp_path, "loop-cache")
    _ignore_in_new_repo(tmp_path, "/loop-cache/")
    _write(tmp_path, "README.md", _FM)
    cached = _write(tmp_path, "loop-cache/README.md", _FM)
    elsewhere = _write(tmp_path, "pkg/loop-cache/README.md", _FM)
    before = cached.read_bytes()

    assert _run(tmp_path) == ExitCode.OK

    assert cached.read_bytes() == before
    assert LINE in elsewhere.read_text(encoding="utf-8")
    assert LINE in (tmp_path / "README.md").read_text(encoding="utf-8")


def test_a_declared_cache_with_no_git_to_judge_it_is_walked(tmp_path):
    """Nothing shows a declared cache is ignored, so the gate's walk enters it
    and the writer stamps what the gate would judge."""
    _declare_cache(tmp_path, "loop-cache")
    cached = _write(tmp_path, "loop-cache/README.md", _FM)

    assert _run(tmp_path) == ExitCode.OK

    assert LINE in cached.read_text(encoding="utf-8")


def test_a_declared_cache_git_tracks_files_in_is_walked(tmp_path):
    """A cache naming a directory with tracked files is refused, so it is
    judged like any other directory."""
    _declare_cache(tmp_path, "loop-cache")
    _ignore_in_new_repo(tmp_path, "/other/")
    cached = _write(tmp_path, "loop-cache/README.md", _FM)
    subprocess.run(
        ["git", "add", "-A"], cwd=str(tmp_path), env=build_child_env(), check=True
    )

    assert _run(tmp_path) == ExitCode.OK

    assert LINE in cached.read_text(encoding="utf-8")


def test_a_cache_the_manifest_does_not_declare_is_walked(tmp_path):
    """The default names no folder to leave out: only a declared cache is
    skipped, as in the gate."""
    _write(tmp_path, "README.md", _FM)
    default = _write(tmp_path, "loop-cache/README.md", _FM)

    assert _run(tmp_path) == ExitCode.OK

    assert LINE in default.read_text(encoding="utf-8")


_FINISH_PY = "/opt/py 3/bin/python"


def _fail_write_of(monkeypatch, stage, name):
    """Make the write of the document called *name* fail with an OSError at
    *stage*, and every other write succeed. chmod cannot stand for this: a
    read-only directory does not stop root."""
    if stage == "replace":
        real = stamp_docs.os.replace

        def boom(src, dst):
            if os.path.basename(dst) == name:
                raise PermissionError(13, "Permission denied", dst)
            return real(src, dst)

        monkeypatch.setattr(stamp_docs.os, "replace", boom)
    else:
        real_write = stamp_docs.atomic_write.write_atomic

        def refuse_creation(path, data, **kwargs):
            if os.path.basename(path) == name:
                raise PermissionError(13, "Permission denied", path)
            return real_write(path, data, **kwargs)

        monkeypatch.setattr(stamp_docs.atomic_write, "write_atomic", refuse_creation)


@pytest.mark.parametrize("finish", [None, _FINISH_PY], ids=["plain", "under-update"])
@pytest.mark.parametrize("stage", ["replace", "create"])
def test_a_write_that_fails_is_reported_and_leaves_no_temporary_file(
    tmp_path, capsys, monkeypatch, stage, finish
):
    """An OSError from the write is one report naming the file, never a
    traceback, and the temporary beside the document is gone. The other
    document is still stamped and listed; the failed one is not listed. The
    next step is a rerun that is safe (the job is a fixed point: a document
    already stamped is left alone), and under an update it is the finish
    command."""
    locked = _write(tmp_path, "docs/a.md", _FM)
    fine = _write(tmp_path, "docs/b.md", _FM)
    before = locked.read_bytes()
    _fail_write_of(monkeypatch, stage, "a.md")
    flags = ["--finish-with", finish] if finish else []

    status = _run(tmp_path, *flags)

    out = capsys.readouterr()
    assert status == ExitCode.FAILED
    assert "Traceback" not in out.out + out.err
    assert "docs/a.md" in out.err and "Permission denied" in out.err, out.err
    assert locked.read_bytes() == before
    assert not [p for p in _tree(tmp_path) if p.endswith(".tmp")]
    assert _second_line(fine) == LINE
    assert out.out.split() == ["docs/b.md"], out.out
    finish_line = conflict_guard.finish_rerun(finish) if finish else None
    if finish:
        assert finish_line in out.err, out.err
    else:
        assert "run the job again" in out.err and "finish_update" not in out.err
    monkeypatch.undo()
    assert _run(tmp_path) == ExitCode.OK
    assert _second_line(locked) == LINE


@pytest.mark.parametrize("finish", [None, _FINISH_PY], ids=["plain", "under-update"])
def test_an_unwritable_and_an_unstampable_document_in_one_run_are_both_reported(
    tmp_path, capsys, monkeypatch, finish
):
    """Each failure kind is reported and neither message claims that the
    documents of the other were written: a document the plan refused was never
    tried, and one whose write failed was not stamped. The good document is
    stamped; both bad ones are as they were."""
    locked = _write(tmp_path, "docs/a.md", _FM)
    doubled = _write(tmp_path, "docs/b.md", _two_stamps())
    fine = _write(tmp_path, "docs/c.md", _FM)
    before = (locked.read_bytes(), doubled.read_bytes())
    _fail_write_of(monkeypatch, "create", "a.md")
    flags = ["--finish-with", finish] if finish else []

    status = _run(tmp_path, *flags)

    err = capsys.readouterr().err
    assert status == ExitCode.FAILED
    assert "could not be written" in err and "could not be stamped" in err, err
    assert "others were written" not in err and "were written" not in err, err
    assert "docs/a.md" in err and "docs/b.md" in err, err
    assert (locked.read_bytes(), doubled.read_bytes()) == before
    assert _second_line(fine) == LINE
    if finish:
        assert conflict_guard.finish_rerun(finish) in err, err
    else:
        assert "finish_update" not in err, err
    monkeypatch.undo()
    doubled.write_text(_FM, encoding="utf-8")
    assert _run(tmp_path) == ExitCode.OK


_OPENERS = ["---", "--- ", "---\t", "----", "--- x"]
_MIDDLE = "title: T\nkind: rules\nupdated: 2026-01-01\n"


def _doc_text(opener, eol, bom, shape):
    """A document whose first line is *opener*, in line ending *eol*: a closed
    block, one whose last line never closes it, or the opener alone."""
    if shape == "only-opener":
        return bom + opener
    closing = "---" + eol if shape == "closed" else ""
    return bom + opener + eol + _MIDDLE.replace("\n", eol) + closing + "# T" + eol


@pytest.mark.parametrize("shape", ["closed", "unterminated", "only-opener"])
@pytest.mark.parametrize("bom", ["", _BOM], ids=["no-bom", "bom"])
@pytest.mark.parametrize("eol", ["\n", "\r\n", "\r"], ids=["lf", "crlf", "cr"])
@pytest.mark.parametrize("opener", _OPENERS)
def test_the_job_stamps_a_document_if_and_only_if_the_gate_reads_a_block_in_it(
    tmp_path, capsys, opener, eol, bom, shape
):
    """A valid unmarked block is stamped once; a BOM is selected but refused."""
    text = _doc_text(opener, eol, bom, shape)
    doc = tmp_path / "docs" / "a.md"
    doc.parent.mkdir(parents=True)
    doc.write_bytes(text.encode("utf-8"))
    gate_reads_a_block = not bom and cs.parse_frontmatter(str(doc)) is not None

    assert _run(tmp_path, "--quiet") == (
        ExitCode.FAILED
        if bom and opener.rstrip() == "---" and eol != "\r" and shape == "closed"
        else ExitCode.OK
    )

    after = doc.read_bytes().decode("utf-8")
    assert (after != text) == gate_reads_a_block, (opener, eol, bom, shape)
    if gate_reads_a_block:
        first = opener + eol
        assert after == first + LINE + eol + text[len(first) :]
        assert cs.parse_frontmatter(str(doc))[corpus_level.DOC_FORMAT_KEY] == STAMP
        assert _run(tmp_path, "--quiet") == ExitCode.OK
        assert doc.read_bytes().decode("utf-8") == after
    else:
        assert "not stamped" in capsys.readouterr().err


@pytest.mark.parametrize("opener", ["--", " ---", "", "#"])
@pytest.mark.parametrize("bom", ["", _BOM], ids=["no-bom", "bom"])
def test_a_block_the_gates_reader_does_not_open_stays_not_stamped(
    tmp_path, capsys, opener, bom
):
    text = bom + opener + "\n" + _MIDDLE + "---\n# T\n"
    doc = tmp_path / "docs" / "a.md"
    doc.parent.mkdir(parents=True)
    doc.write_bytes(text.encode("utf-8"))
    assert cs.parse_frontmatter(str(doc)) is None

    assert _run(tmp_path) == ExitCode.OK

    assert doc.read_bytes().decode("utf-8") == text
    assert "not stamped" in capsys.readouterr().err


def _two_stamps():
    """A block with the format key twice: the one document the job cannot stamp."""
    key = corpus_level.DOC_FORMAT_KEY
    return "---\ntitle: T\nkind: rules\n%s: a\n%s: b\n---\n# T\n" % (key, key)


@pytest.mark.parametrize("finish", [None, _FINISH_PY], ids=["plain", "under-update"])
@pytest.mark.parametrize(
    "case",
    ["manifest", "unstampable", "check", "root", "escape", "no-document"],
)
def test_a_refusal_names_the_finish_command_under_an_update(
    tmp_path, capsys, monkeypatch, case, finish
):
    """copier stops at the first failed migration, so a next step that says
    "rerun" under an update would leave the migrations after this one unrun:
    it names the finish command there, and the plain words elsewhere."""
    if case != "no-document":
        _write(
            tmp_path,
            "docs/a.md",
            _two_stamps() if case == "unstampable" else _FM,
        )
    if case == "manifest":
        _write(tmp_path, "config/project.json", "{not json")
    if case == "escape":

        def refuse(*_args, **_kwargs):
            raise stamp_docs.PathEscape("escapes")

        monkeypatch.setattr(stamp_docs, "_plan", refuse)
    flags = ["--check"] if case == "check" else []
    if finish:
        flags += ["--finish-with", finish]

    status = _run(tmp_path / "missing" if case == "root" else tmp_path, *flags)

    err = capsys.readouterr().err
    assert status != ExitCode.OK
    if finish:
        assert conflict_guard.finish_rerun(finish) in err, err
    else:
        assert "finish_update" not in err, err


def test_a_document_removed_after_planning_is_not_recreated(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    doc = tmp_path / "missing.md"
    assert not stamp_docs._write_one("missing.md", str(doc), _FM)
    assert "cannot be written" in capsys.readouterr().err
    assert list(tmp_path.iterdir()) == []


def _keep_every_temporary(monkeypatch):
    """Make removing a temporary file fail, as it does when the directory went
    read-only after the temporary was made; every other removal still works."""
    real = os.unlink

    def refuse(path, *args, **kwargs):
        if str(path).endswith(".tmp"):
            raise PermissionError(13, "Permission denied", str(path))
        return real(path, *args, **kwargs)

    monkeypatch.setattr(stamp_docs.os, "unlink", refuse)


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

    monkeypatch.setattr(stamp_docs.os, "replace", refuse)
    _keep_every_temporary(monkeypatch)

    with pytest.raises(OSError) as caught:
        stamp_docs.atomic_write.write_atomic(str(doc), b"new")

    left = [p.name for p in tmp_path.iterdir() if p.name.endswith(".tmp")]
    assert len(left) == 1, left
    message = str(caught.value)
    assert message.startswith("[Errno 28] No space left on device"), message
    assert left[0] in message and "could not be removed" in message, message
    assert isinstance(caught.value.__cause__, OSError)
    assert caught.value.__cause__.errno == 28
    assert doc.read_bytes() == b"old"


def test_a_leftover_temporary_is_named_in_the_report_and_the_run_still_fails(
    tmp_path, capsys, monkeypatch
):
    """Through main: the report names the temporary the cleanup could not
    remove, after the write's own error, and exits 1."""
    locked = _write(tmp_path, "docs/a.md", _FM)
    before = locked.read_bytes()
    _fail_write_of(monkeypatch, "replace", "a.md")
    _keep_every_temporary(monkeypatch)

    status = _run(tmp_path)

    err = capsys.readouterr().err
    assert status == ExitCode.FAILED
    left = [p for p in _tree(tmp_path) if p.endswith(".tmp")]
    assert len(left) == 1, left
    assert "Permission denied" in err and os.path.basename(left[0]) in err, err
    assert "could not be removed" in err, err
    assert locked.read_bytes() == before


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

    monkeypatch.setattr(stamp_docs.os, "replace", refuse)
    monkeypatch.setattr(stamp_docs.os.path, "exists", blind)
    monkeypatch.setattr(stamp_docs.os, "unlink", unlink)
    with pytest.raises(OSError) as caught:
        stamp_docs.atomic_write.write_atomic(str(doc), b"new")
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


def test_refuses_duplicate_updated_before_stamping():
    text = _FM.replace("---\n", "---\nupdated: 2020-01-01\nupdated: 2021-01-01\n", 1)
    with pytest.raises(stamp_docs.DuplicateStamp):
        stamp_docs.stamp_text(text, STAMP)


@pytest.mark.parametrize("flags", [(), ("--check",)])
def test_run_refuses_duplicate_updated_and_names_it(tmp_path, capsys, flags):
    text = _FM.replace("---\n", "---\nupdated: 2020-01-01\nupdated: 2021-01-01\n", 1)
    doc = _write(tmp_path, "README.md", text)
    assert _run(tmp_path, *flags) == ExitCode.FAILED
    assert doc.read_text(encoding="utf-8") == text
    message = capsys.readouterr().err
    assert "README.md" in message and "duplicate updated" in message
    assert "schema:" not in message


@pytest.mark.parametrize("name", ["README.md", "CONVENTIONS.md"])
@pytest.mark.parametrize(
    "fault,reason",
    [("bom", "byte-order"), ("quoted", "quoted"), ("duplicate", "duplicate")],
)
@pytest.mark.parametrize("flags", [(), ("--check",)])
def test_any_stamped_document_names_stamp_fault(
    tmp_path, capsys, name, fault, reason, flags
):
    text = "---\nupdated: 2026-01-01\n---\n"
    if fault == "bom":
        text = "\ufeff" + text
    elif fault == "quoted":
        text = text.replace("updated:", '"updated":')
    else:
        text = text.replace("updated:", "updated: 2025-01-01\nupdated:")
    doc = _write(tmp_path, name, text)
    assert _run(tmp_path, *flags) == ExitCode.FAILED
    assert doc.read_text(encoding="utf-8") == text
    message = capsys.readouterr().err
    assert name in message and reason in message
