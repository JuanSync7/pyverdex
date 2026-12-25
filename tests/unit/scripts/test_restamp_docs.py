"""
title: Unit — restamp_docs (the writer that keeps `updated:` true)
kind: tests
layer: n/a
summary: The pure half of scripts/jobs/restamp_docs.py, pinned: only the ten date bytes of the `updated:` value change, CRLF and a trailing comment survive; a BOM is refused, a stamp is never moved backwards, a non-date stamp is a loud error that leaves the file alone while the other documents are still restamped, the date comes from --today then SOURCE_DATE_EPOCH (UTC) then the local clock, `--check` writes nothing, and the no-git walk skips exactly check_structure's IGNORE_DIRS. Measured before it existed: a project generated from keel and committed the same day had 112 of 112 governed documents stale.
"""

import datetime
import difflib
import os
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts" / "jobs"))
sys.path.insert(0, str(_ROOT / "scripts"))

import check_structure  # noqa: E402
import child_env  # noqa: E402
import config_loader  # noqa: E402
import conflict_guard  # noqa: E402
import restamp_docs  # noqa: E402
import review_docs  # noqa: E402
from exit_codes import ExitCode  # noqa: E402

import hermetic_git  # noqa: E402

pytestmark = pytest.mark.unit

TODAY = datetime.date(2026, 9, 2)


def _doc(stamp: str, newline: str = "\n", tail: str = "") -> str:
    lines = [
        "---",
        "title: A document",
        "updated: %s%s" % (stamp, tail),
        "---",
        "",
        "# A document",
        "",
        "Body text with `updated: 1999-01-01` quoted in prose.",
        "",
    ]
    return newline.join(lines)


def test_an_older_stamp_becomes_today_and_no_other_byte_changes():
    """The whole contract of a writer that edits someone else's prose: the value
    span, and nothing else — not the line ending, not the comment after it."""
    before = _doc("2026-01-01", newline="\r\n", tail="  # note")
    after = restamp_docs.restamp_text(before, TODAY)
    assert after == before.replace("2026-01-01", "2026-09-02", 1)
    changed = [
        ln
        for ln in difflib.ndiff(
            before.splitlines(keepends=True), after.splitlines(keepends=True)
        )
        if ln.startswith(("- ", "+ "))
    ]
    assert changed == [
        "- updated: 2026-01-01  # note\r\n",
        "+ updated: 2026-09-02  # note\r\n",
    ]


def test_a_stamp_on_or_after_today_is_never_moved():
    assert restamp_docs.restamp_text(_doc("2026-09-02"), TODAY) is None
    assert restamp_docs.restamp_text(_doc("2027-01-01"), TODAY) is None


def test_a_bom_prefixed_doc_is_refused():
    with pytest.raises(restamp_docs.RestampError, match="byte-order mark"):
        restamp_docs.restamp_text("\ufeff" + _doc("2026-01-01"), TODAY)


def test_a_non_date_stamp_is_a_loud_error_not_a_rewrite(tmp_path, capsys):
    with pytest.raises(restamp_docs.RestampError) as err:
        restamp_docs.restamp_text(_doc("soon"), TODAY)
    assert "soon" in str(err.value)
    # A quoted date is not a date either: the judge (review_docs) says so too,
    # and the writer must agree with the judge rather than guess.
    with pytest.raises(restamp_docs.RestampError):
        restamp_docs.restamp_text(_doc('"2026-01-01"'), TODAY)

    bad, good = tmp_path / "bad.md", tmp_path / "good.md"
    bad.write_text(_doc("soon"), encoding="utf-8")
    good.write_text(_doc("2026-01-01"), encoding="utf-8")
    bad_before = bad.read_bytes()
    rc = restamp_docs.main(["--root", str(tmp_path), "--today", "2026-09-02"])
    assert rc == 1
    assert bad.read_bytes() == bad_before
    assert "updated: 2026-09-02" in good.read_text(encoding="utf-8")
    assert "bad.md" in capsys.readouterr().err


@pytest.mark.parametrize(
    "stamp",
    ["2026-02-31", "2026-1-1", "\uff12\uff10\uff12\uff16-\uff10\uff19-\uff10\uff12"],
    ids=["impossible", "short", "fullwidth"],
)
def test_a_stamp_no_calendar_holds_is_refused_by_the_writer(stamp):
    with pytest.raises(restamp_docs.RestampError):
        restamp_docs.restamp_text(_doc(stamp), TODAY)
    with pytest.raises(restamp_docs.RestampError, match="calendar date"):
        restamp_docs.target_date(TODAY, stamp)


def test_docs_without_frontmatter_or_without_updated_are_left_alone():
    assert restamp_docs.restamp_text("# Plain\n\nupdated: 2026-01-01\n", TODAY) is None
    assert restamp_docs.restamp_text("---\ntitle: x\n---\n# x\n", TODAY) is None
    body_only = "---\ntitle: x\n---\n\nupdated: 2026-01-01\n"
    assert restamp_docs.restamp_text(body_only, TODAY) is None
    nested = "---\nmeta:\n  updated: 2026-01-01\n---\n"
    assert restamp_docs.restamp_text(nested, TODAY) is None
    # An empty value must not borrow the next line's token as its date.
    empty = "---\nupdated:\ntitle: 2026-01-01\n---\n"
    assert restamp_docs.restamp_text(empty, TODAY) is None


def test_today_resolution_order():
    env = {"SOURCE_DATE_EPOCH": "86400"}
    assert restamp_docs.resolve_today("2030-05-06", env) == datetime.date(2030, 5, 6)
    assert restamp_docs.resolve_today(None, env) == datetime.date(1970, 1, 2)
    # UTC, not local: one second before midnight UTC is still the first day.
    assert restamp_docs.resolve_today(None, {"SOURCE_DATE_EPOCH": "86399"}) == (
        datetime.date(1970, 1, 1)
    )
    assert restamp_docs.resolve_today(None, {}) == datetime.date.today()
    # "99999999999999" is digits past datetime's year 9999: it used to escape
    # as a ValueError traceback (exit 1, which `--check` uses for "would restamp").
    for bad in ("tomorrow", "", "1.5", "99999999999999"):
        with pytest.raises(restamp_docs.RestampError):
            restamp_docs.resolve_today(None, {"SOURCE_DATE_EPOCH": bad})
    with pytest.raises(restamp_docs.RestampError):
        restamp_docs.resolve_today("2026-9-2", {})


def test_a_bad_date_source_exits_2(tmp_path, monkeypatch):
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "not-a-number")
    assert restamp_docs.main(["--root", str(tmp_path)]) == 2
    monkeypatch.setenv("SOURCE_DATE_EPOCH", "99999999999999")
    assert restamp_docs.main(["--root", str(tmp_path), "--check"]) == 2
    monkeypatch.delenv("SOURCE_DATE_EPOCH")
    assert restamp_docs.main(["--root", str(tmp_path), "--today", "soon"]) == 2


def test_check_mode_lists_and_writes_nothing(tmp_path, capsys):
    doc = tmp_path / "docs" / "a.md"
    doc.parent.mkdir()
    doc.write_text(_doc("2026-01-01"), encoding="utf-8")
    before = doc.read_bytes()
    argv = ["--root", str(tmp_path), "--today", "2026-09-02"]

    assert restamp_docs.main(argv + ["--check"]) == 1
    assert "docs/a.md" in capsys.readouterr().out
    assert doc.read_bytes() == before

    assert restamp_docs.main(argv) == 0
    assert doc.read_bytes() != before
    capsys.readouterr()
    assert restamp_docs.main(argv + ["--check"]) == 0
    assert capsys.readouterr().out == ""


def test_the_no_git_walk_includes_wiki_and_dot_dirs_and_skips_ignore_dirs(
    tmp_path, monkeypatch
):
    """review_docs' own walk drops `wiki/` and every dot-dir; three of keel's
    governed documents live there, so the writer walks check_structure's
    IGNORE_DIRS instead — a copy, pinned equal here, so the two lists cannot
    drift apart (an import made the guard refuse the restamp over every file
    the checks read)."""
    assert restamp_docs.WALK_SKIP_DIRS == check_structure.IGNORE_DIRS
    monkeypatch.setattr(restamp_docs, "_inside_work_tree", lambda root: False)
    kept = ["wiki/README.md", ".claude/README.md", "README.md"]
    skipped = ["node_modules/pkg/README.md", ".venv/lib/README.md"]
    for rel in kept + skipped:
        p = tmp_path / rel
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_text(_doc("2026-01-01"), encoding="utf-8")
    link = tmp_path / "linked.md"
    link.symlink_to(tmp_path / "README.md")

    assert restamp_docs.main(["--root", str(tmp_path), "--today", "2026-09-02"]) == 0
    for rel in kept:
        assert "2026-09-02" in (tmp_path / rel).read_text(encoding="utf-8"), rel
    for rel in skipped:
        assert "2026-01-01" in (tmp_path / rel).read_text(encoding="utf-8"), rel
    assert link.is_symlink(), "the writer replaced a symlink with a regular file"


def test_the_no_git_walk_keeps_the_declared_loop_cache_in_view(tmp_path, monkeypatch):
    """Without git nothing shows the declared cache is ignored and tracks no
    file, so the gate's walk enters it (changed_cache.left_out_trees) and the
    writer restamps a document in it as the gate would judge it."""
    monkeypatch.setattr(restamp_docs, "_inside_work_tree", lambda root: False)
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "project.json").write_text(
        '{"tests": {"cache_dir": "loop-cache"}}\n', encoding="utf-8"
    )
    cached = tmp_path / "loop-cache" / "README.md"
    cached.parent.mkdir()
    cached.write_text(_doc("2026-01-01"), encoding="utf-8")
    kept = tmp_path / "README.md"
    kept.write_text(_doc("2026-01-01"), encoding="utf-8")

    assert restamp_docs.main(["--root", str(tmp_path), "--today", "2026-09-02"]) == 0

    assert "2026-09-02" in cached.read_text(encoding="utf-8")
    assert "2026-09-02" in kept.read_text(encoding="utf-8")


def test_the_writer_and_the_judge_read_the_same_bytes():
    """One grammar: the span the writer rewrites is the value the judge reads."""
    text = _doc("2026-01-01", newline="\r\n", tail="  # c")
    start, end = review_docs.updated_span(text)
    assert text[start:end] == "2026-01-01"
    after = restamp_docs.restamp_text(text, TODAY)
    start, end = review_docs.updated_span(after)
    assert after[start:end] == "2026-09-02"


def test_a_write_keeps_the_file_mode(tmp_path):
    doc = tmp_path / "a.md"
    doc.write_text(_doc("2026-01-01"), encoding="utf-8")
    doc.chmod(0o640)
    assert restamp_docs.main(["--root", str(tmp_path), "--today", "2026-09-02"]) == 0
    assert doc.stat().st_mode & 0o777 == 0o640
    assert not [p.name for p in tmp_path.iterdir() if p.name != "a.md"], (
        "the atomic write left its temporary file behind"
    )


def test_a_template_twin_moves_with_its_document(tmp_path, monkeypatch, capsys):
    """check_N requires every non-templated line of a parity twin to appear in
    its plain file, and `updated:` is such a line. A writer that moved only the
    plain stamp turned keel's own gate red on its first dogfood run (measured),
    so the twin, found by the gate's own suffix, moves in the same run."""
    monkeypatch.setattr(restamp_docs, "_inside_work_tree", lambda root: False)
    plain = tmp_path / "README.md"
    twin = tmp_path / ("README.md" + restamp_docs.TWIN_SUFFIX)
    plain.write_text(_doc("2026-01-01"), encoding="utf-8")
    twin.write_text(
        _doc("2026-01-01", tail="").replace("A document", "{{ t }}"), "utf-8"
    )
    argv = ["--root", str(tmp_path), "--today", "2026-09-02"]

    assert restamp_docs.main(argv + ["--check"]) == 1
    listed = capsys.readouterr().out.split()
    assert listed == ["README.md", "README.md" + restamp_docs.TWIN_SUFFIX]

    assert restamp_docs.main(argv) == 0
    for path in (plain, twin):
        assert "updated: 2026-09-02\n" in path.read_text(encoding="utf-8"), path
    assert "{{ t }}" in twin.read_text(encoding="utf-8")
    capsys.readouterr()
    assert restamp_docs.main(argv + ["--check"]) == 0


def test_the_writer_stamps_the_gate_runs_date_the_judge_reads(monkeypatch):
    """A `make restamp-docs` started inside a gate run stamps the run's date,
    the one the judge of that run holds a document to."""
    import run_date

    assert review_docs.run_date is run_date, "the pin below would not reach the judge"
    shipped = run_date.load(review_docs.ROOT)
    # One read of the clock serves every resolver below. Without the pin, a
    # clock that passes midnight between building a stamp and resolving it
    # ages the stamp by a day, and a stamp already max_age_days old is then
    # refused. The bound is raised to at least one day because only a run
    # date older than the clock shows that the variable, not the clock, was
    # read; a project may ship a bound of 0, and the bound has its own tests.
    now = datetime.date.today()
    bound = max(1, shipped.max_age_days)
    checked = run_date.today
    monkeypatch.setattr(
        run_date,
        "today",
        lambda environ, policy, clock=None, root=None: checked(
            environ, policy._replace(max_age_days=bound), lambda: now
        ),
    )
    for age in range(bound + 1):
        stamp = now - datetime.timedelta(days=age)
        env = {shipped.env: stamp.isoformat()}
        got = restamp_docs.resolve_today(None, env)
        assert got == review_docs.resolve_today(None, env) == stamp
    with pytest.raises(restamp_docs.RestampError) as caught:
        restamp_docs.resolve_today(None, {shipped.env: "not-a-date"})
    assert shipped.env in str(caught.value)


def test_a_run_date_config_fault_is_answered_with_the_config_fix(
    monkeypatch, capsys, tmp_path
):
    """The writer reports the same next step as the judge for a fault in the
    config, not the one for a date it could be handed instead."""
    root = tmp_path / "project"
    (root / "config").mkdir(parents=True)
    (root / "config" / "project.json").write_text(
        '{"evidence": {"run_date": {"env": "A_RUN_DATE", "max_age_days": 1}},'
        ' "child_env": {"names": ["PATH"]}}',
        encoding="utf-8",
    )
    monkeypatch.setattr(review_docs, "ROOT", str(root))
    monkeypatch.delenv("SOURCE_DATE_EPOCH", raising=False)
    assert restamp_docs.main(["--root", str(root), "--check"]) == 2
    line = capsys.readouterr().err.strip().splitlines()[-1]
    next_step = line.rsplit("; ", 1)[1]
    assert "child_env.names" in next_step and "A_RUN_DATE" in next_step, line
    assert "--today" not in next_step, line


def test_the_twin_suffix_is_the_parity_gates_own():
    assert restamp_docs.TWIN_SUFFIX == check_structure._TWIN_SUFFIX


def test_the_writer_and_the_judge_share_one_clock():
    """Two resolvers drifted once: the writer read SOURCE_DATE_EPOCH and the
    judge did not, so `make restamp-docs` wrote nothing while the judge it
    answers to stayed red (measured)."""
    for env in ({}, {"SOURCE_DATE_EPOCH": "86400"}):
        assert restamp_docs.resolve_today(None, env) == review_docs.resolve_today(
            None, env
        )


def test_the_target_is_never_earlier_than_the_last_commit():
    """The judge's first rule is `updated:` >= the author date of the file's
    last commit, read from git, not from the writer's clock. A writer that
    stamped only its own today left a committed-stale document stale whenever
    that today was behind the commit (a pinned SOURCE_DATE_EPOCH, or an author
    timezone ahead of UTC), and `--check` then passed a red gate (measured)."""
    today = datetime.date(2026, 1, 1)
    assert restamp_docs.target_date(today, None) == today
    assert restamp_docs.target_date(today, "2025-12-31") == today
    assert restamp_docs.target_date(today, "2026-10-06") == datetime.date(2026, 10, 6)
    with pytest.raises(restamp_docs.RestampError):
        restamp_docs.target_date(today, "last tuesday")


# --- read-only git: --check and pending() must not rewrite .git/index ----------
#
# `git diff HEAD` rewrites .git/index whenever a stat refresh is due (measured on
# git 2.43.5, GIT_OPTIONAL_LOCKS=0 included); the worklist reads changed paths
# through review_docs.modified_paths instead, so `--check` is read-only against
# another project's repository too.


def _git(cwd, *argv):
    proc = subprocess.run(
        ["git"] + list(argv),
        cwd=str(cwd),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        universal_newlines=True,
        env=dict(
            os.environ,
            GIT_AUTHOR_DATE="2026-01-01T12:00:00+0000",
            GIT_COMMITTER_DATE="2026-01-01T12:00:00+0000",
        ),
    )
    assert proc.returncode == 0, proc.stderr
    return proc.stdout


@pytest.mark.parametrize("check", [["--check"], []], ids=["check", "write"])
def test_a_document_whose_name_is_not_utf8_is_listed_with_an_escape(
    tmp_path, capfd, check
):
    (tmp_path / "note-\udcff.md").write_text(_doc("2026-01-01"), encoding="utf-8")
    restamp_docs.main([*check, "--root", str(tmp_path), "--today", "2026-09-02"])
    assert r"note-\xff.md" in capfd.readouterr().out.splitlines()


def test_check_mode_leaves_the_git_index_untouched(tmp_path, monkeypatch, capsys):
    work = tmp_path / "gitwork"
    work.mkdir()
    for key, value in hermetic_git.git_env_vars(work).items():
        monkeypatch.setenv(key, value)
    repo = tmp_path / "repo"
    (repo / "docs").mkdir(parents=True)
    stale = repo / "docs" / "a.md"
    stale.write_text(_doc("2026-01-01"), encoding="utf-8")
    other = repo / "docs" / "b.md"
    other.write_text(_doc("2026-01-01"), encoding="utf-8")
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "init")
    stale.write_text(_doc("2026-01-01", tail="  # edited"), encoding="utf-8")
    # An unmodified tracked file with a moved mtime: a stat refresh is due, so
    # any index-refreshing git command would rewrite .git/index here.
    later = other.stat().st_mtime + 120
    os.utime(str(other), (later, later))
    index = repo / ".git" / "index"
    before = (index.read_bytes(), index.stat().st_mtime_ns, stale.read_bytes())

    argv = ["--check", "--root", str(repo), "--today", "2026-09-02"]
    assert restamp_docs.main(argv) == 1
    assert capsys.readouterr().out.splitlines() == ["docs/a.md"]
    assert (index.read_bytes(), index.stat().st_mtime_ns, stale.read_bytes()) == before
    assert restamp_docs.pending(str(repo), TODAY) == [
        ("docs/a.md", "2026-01-01", "2026-09-02")
    ]

    assert (index.read_bytes(), index.stat().st_mtime_ns, stale.read_bytes()) == before


@pytest.mark.skipif(
    hasattr(os, "geteuid") and os.geteuid() == 0, reason="root reads mode-000 files"
)
def test_an_unreadable_document_is_named_and_the_rest_still_listed_or_written(
    tmp_path, capsys
):
    """A governed doc the reader cannot open is an error the run names, as a
    non-date stamp is, never a traceback that hides the rest of the worklist:
    `pending` records it and lists the others, `--check` and a write run name it
    on stderr and exit 1 while the readable document is still listed or written."""
    (tmp_path / "docs").mkdir()
    locked = tmp_path / "docs" / "a.md"
    locked.write_text(_doc("2026-01-01"), encoding="utf-8")
    stale = tmp_path / "docs" / "b.md"
    stale.write_text(_doc("2026-01-01"), encoding="utf-8")
    locked.chmod(0)
    try:
        errors = []
        rows = restamp_docs.pending(str(tmp_path), TODAY, errors)
        argv = ["--root", str(tmp_path), "--today", TODAY.isoformat()]
        check = restamp_docs.main(argv + ["--check"])
        check_out = capsys.readouterr()
        run = restamp_docs.main(argv)
        run_out = capsys.readouterr()
    finally:
        locked.chmod(0o644)
    assert rows == [("docs/b.md", "2026-01-01", "2026-09-02")]
    assert [path for path, _reason in errors] == ["docs/a.md"]
    assert "cannot read" in errors[0][1]
    assert check == 1 and check_out.out.splitlines() == ["docs/b.md"]
    assert "docs/a.md: cannot read" in check_out.err
    assert run == 1 and run_out.out.splitlines() == ["docs/b.md"]
    assert "docs/a.md: cannot read" in run_out.err
    assert "updated: 2026-09-02" in stale.read_text(encoding="utf-8")
    assert "updated: 2026-01-01" in locked.read_text(encoding="utf-8")


def test_pending_reports_a_twin_and_skips_what_is_current(tmp_path):
    """pending() is the public read of what `--check` would list: the document,
    its template twin, and nothing already on or after the target."""
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "a.md").write_text(_doc("2026-01-01"), encoding="utf-8")
    (tmp_path / "docs" / "a.md.jinja").write_text(_doc("2026-01-01"), encoding="utf-8")
    (tmp_path / "docs" / "c.md").write_text(_doc("2026-09-02"), encoding="utf-8")
    assert restamp_docs.pending(str(tmp_path), TODAY) == [
        ("docs/a.md", "2026-01-01", "2026-09-02"),
        ("docs/a.md.jinja", "2026-01-01", "2026-09-02"),
    ]


# --- a conflicted document is left for the merge ------------------------------
#
# copier's inline update leaves a conflicted document with markers in the work
# tree and stages 1, 2 and 3 in the index. Restamping it rewrote the project
# side's stamp inside the hunk (the CMP-3.S2 residual risk); a skip is named on
# stderr and is not a failure, so an ordinary content conflict does not fail
# the update.

# Spelled as repetitions so this file holds no marker text: the leftover-marker
# tree scans read it too.
_OPEN, _SPLIT, _CLOSE = "<" * 7, "=" * 7, ">" * 7


def _unmerge(repo, sides, rel, base, theirs):
    """Merge *base* -> *theirs* into the committed *rel* as copier does, and
    record stages 1, 2 and 3 as copier does."""
    stem = rel.replace("/", "__")
    base_path, theirs_path = sides / (stem + ".base"), sides / (stem + ".theirs")
    base_path.write_text(base, encoding="utf-8")
    theirs_path.write_text(theirs, encoding="utf-8")
    labels = ["-L", "before updating", "-L", "last update", "-L", "after updating"]
    proc = subprocess.run(
        ["git", "merge-file"] + labels + [rel, str(base_path), str(theirs_path)],
        cwd=str(repo),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )
    assert proc.returncode > 0, proc.stderr
    mode, sha = _git(repo, "ls-files", "--stage", "--", rel).split()[:2]
    lines = ["0 %s\t%s" % ("0" * 40, rel), "%s %s 2\t%s" % (mode, sha, rel)]
    for stage, path in ((1, base_path), (3, theirs_path)):
        blob = _git(repo, "hash-object", "-w", str(path)).strip()
        lines.append("%s %s %d\t%s" % (mode, blob, stage, rel))
    subprocess.run(
        ["git", "update-index", "--index-info"],
        cwd=str(repo),
        input="\n".join(lines) + "\n",
        universal_newlines=True,
        check=True,
    )


def _tree_bytes(root):
    state = {}
    for dirpath, dirnames, filenames in os.walk(str(root)):
        dirnames[:] = sorted(d for d in dirnames if d != ".git")
        for name in sorted(filenames):
            full = os.path.join(dirpath, name)
            with open(full, "rb") as fh:
                state[os.path.relpath(full, str(root))] = fh.read()
    return state


def test_conflicted_doc_left_for_merge(tmp_path, monkeypatch, capsys):
    work = tmp_path / "gitwork"
    work.mkdir()
    for key, value in hermetic_git.git_env_vars(work).items():
        monkeypatch.setenv(key, value)
    repo, sides = tmp_path / "repo", tmp_path / "sides"
    (repo / "docs").mkdir(parents=True)
    sides.mkdir()
    x, twin, y = (
        repo / "docs" / "x.md",
        repo / "docs" / ("x.md" + restamp_docs.TWIN_SUFFIX),
        repo / "docs" / "y.md",
    )
    x.write_text(_doc("2026-01-01", tail=""), encoding="utf-8")
    twin.write_text(_doc("2026-01-01"), encoding="utf-8")
    y.write_text(_doc("2026-01-01"), encoding="utf-8")
    z = repo / "docs" / "z.md"
    z.write_text(_doc("2026-01-01"), encoding="utf-8")
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "init")
    # A content conflict far from the stamp; both sides keep the stale stamp,
    # so a restamp that did not skip would rewrite it inside the document.
    ours = _doc("2026-01-01").replace("Body text", "Body text, ours,")
    x.write_text(ours, encoding="utf-8")
    z.write_text(ours, encoding="utf-8")
    _git(repo, "commit", "-q", "-am", "ours")
    _unmerge(
        repo,
        sides,
        "docs/x.md",
        _doc("2026-01-01"),
        _doc("2026-01-01").replace("Body text", "Body text, theirs,"),
    )
    # z's merge is open in the index but its markers are already edited out:
    # only the index says the merge is not finished, so only it can skip z.
    _unmerge(
        repo,
        sides,
        "docs/z.md",
        _doc("2026-01-01"),
        _doc("2026-01-01").replace("Body text", "Body text, theirs,"),
    )
    z.write_text(ours, encoding="utf-8")
    y.write_text(_doc("2026-01-01", tail="  # edited"), encoding="utf-8")
    assert _OPEN in x.read_text(encoding="utf-8")
    x_before, twin_before, z_before = x.read_bytes(), twin.read_bytes(), z.read_bytes()

    assert restamp_docs.pending(str(repo), TODAY) == [
        ("docs/y.md", "2026-01-01", "2026-09-02")
    ]
    argv = ["--root", str(repo), "--today", TODAY.isoformat()]
    assert restamp_docs.main(argv) == 0
    out = capsys.readouterr()
    assert out.out.splitlines() == ["docs/y.md"]
    assert "restamp_docs: docs/x.md: conflicted" in out.err
    assert "restamp_docs: docs/z.md: conflicted" in out.err
    assert "docs/x.md%s" % restamp_docs.TWIN_SUFFIX in out.err
    assert (x.read_bytes(), twin.read_bytes()) == (x_before, twin_before)
    assert z.read_bytes() == z_before
    assert "updated: 2026-09-02" in y.read_text(encoding="utf-8")

    first = _tree_bytes(repo)
    assert restamp_docs.main(argv + ["--quiet"]) == 0
    assert _tree_bytes(repo) == first
    assert "docs/x.md: conflicted" in capsys.readouterr().err


def _repo_of(tmp_path, monkeypatch, **docs):
    work = tmp_path / "gitwork"
    work.mkdir()
    for key, value in hermetic_git.git_env_vars(work).items():
        monkeypatch.setenv(key, value)
    repo = tmp_path / "repo"
    repo.mkdir()
    for stem, text in docs.items():
        (repo / (stem + ".md")).write_text(text, encoding="utf-8")
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "init")
    return repo


def test_a_conflict_over_the_stamp_itself_is_left_for_the_merge(
    tmp_path, monkeypatch, capsys
):
    """Both dates sit in the hunk, so the frontmatter holds two updated keys.
    The judge must not call that a malformed document: the update ends 0."""
    sides = tmp_path / "sides"
    sides.mkdir()
    repo = _repo_of(tmp_path, monkeypatch, x=_doc("2026-01-02"), y=_doc("2026-01-01"))
    _unmerge(repo, sides, "x.md", _doc("2026-01-01"), _doc("2026-01-03"))
    (repo / "y.md").write_text(_doc("2026-01-01", tail="  # edited"), encoding="utf-8")
    before = (repo / "x.md").read_bytes()
    assert before.count(b"\nupdated:") == 2

    argv = ["--root", str(repo), "--today", TODAY.isoformat()]
    assert restamp_docs.main(argv) == 0
    out = capsys.readouterr()
    assert out.out.splitlines() == ["y.md"]
    assert "restamp_docs: x.md: conflicted" in out.err
    assert (repo / "x.md").read_bytes() == before


def test_a_malformed_stamp_is_named_and_the_other_documents_are_restamped(
    tmp_path, monkeypatch, capsys
):
    twice = _doc("2026-01-01").replace(
        "updated: 2026-01-01\n", "updated: 2026-01-01\nupdated: 2026-01-02\n"
    )
    repo = _repo_of(tmp_path, monkeypatch, x=twice, y=_doc("2026-01-01"))
    (repo / "y.md").write_text(_doc("2026-01-01", tail="  # edited"), encoding="utf-8")

    argv = ["--root", str(repo), "--today", TODAY.isoformat()]
    assert restamp_docs.main(argv) == 1
    out = capsys.readouterr()
    assert out.out.splitlines() == ["y.md"]
    assert "restamp_docs: x.md: duplicate" in out.err
    assert (repo / "x.md").read_text(encoding="utf-8") == twice


def test_a_doc_with_markers_is_skipped_without_git(tmp_path, monkeypatch, capsys):
    """No index to ask, so the text scan alone decides; a setext underline is
    not a conflict and its document is still restamped."""
    monkeypatch.setattr(restamp_docs, "_inside_work_tree", lambda root: False)
    hunk = "%s ours\na\n%s\nb\n%s theirs\n" % (_OPEN, _SPLIT, _CLOSE)
    marked = tmp_path / "marked.md"
    marked.write_text(_doc("2026-01-01") + hunk, encoding="utf-8")
    setext = tmp_path / "setext.md"
    setext.write_text(_doc("2026-01-01") + "Title\n%s\n" % _SPLIT, encoding="utf-8")
    before = marked.read_bytes()
    argv = ["--root", str(tmp_path), "--today", TODAY.isoformat()]
    assert restamp_docs.main(argv) == 0
    out = capsys.readouterr()
    assert out.out.splitlines() == ["setext.md"]
    assert "restamp_docs: marked.md: conflicted" in out.err
    assert marked.read_bytes() == before


def test_conflicted_import_exits_2_cleanly(tmp_path):
    """copier runs the restamp last, in a project where a module it imports
    may itself be conflicted: a SyntaxError traceback named neither the file
    nor what to do. The job refuses before the import, exit 2, naming both."""
    proj = tmp_path / "proj"
    shutil.copytree(
        str(_ROOT / "scripts"),
        str(proj / "scripts"),
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    (proj / "docs").mkdir()
    doc = proj / "docs" / "a.md"
    doc.write_text(_doc("2026-01-01"), encoding="utf-8")
    target = proj / "scripts" / "jobs" / "review_docs.py"
    target.write_text(
        target.read_text(encoding="utf-8")
        + "%s ours\nX = 1\n%s\nX = 2\n%s theirs\n" % (_OPEN, _SPLIT, _CLOSE),
        encoding="utf-8",
    )
    proc = subprocess.run(
        [sys.executable, str(proj / "scripts" / "jobs" / "restamp_docs.py")]
        + ["--root", str(proj), "--today", TODAY.isoformat()],
        cwd=str(proj),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        universal_newlines=True,
    )
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert "scripts/jobs/review_docs.py (line" in proc.stderr
    assert "`make restamp-docs`" in proc.stderr
    assert "Traceback" not in proc.stderr and "SyntaxError" not in proc.stderr
    assert "updated: 2026-01-01" in doc.read_text(encoding="utf-8")


def _conflict_at_line_2(path):
    lines = path.read_text(encoding="utf-8").split("\n")
    hunk = "%s ours\n%s\n%s theirs" % (_OPEN, _SPLIT, _CLOSE)
    path.write_text("\n".join(lines[:1] + [hunk] + lines[1:]), encoding="utf-8")


def test_a_conflict_in_a_file_the_restamp_never_reads_does_not_stop_it(tmp_path):
    """The restamp refuses over the files it reads, not over every file a
    module it once imported for two constants reads. It imported
    check_structure for IGNORE_DIRS and the twin suffix, so the guard refused
    it over check_structure's own source and over each file the checks open
    (a conflicted Makefile stopped the last migration of an update that used
    to finish, measured). Each such file, conflicted, now leaves the restamp
    to run: the stale document is restamped, a conflicted Markdown file is
    left alone as any conflicted document is, and the exit is 0."""
    proj = tmp_path / "proj"
    shutil.copytree(
        str(_ROOT / "scripts"),
        str(proj / "scripts"),
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    (proj / "config").mkdir()
    shutil.copy2(
        str(_ROOT / "config" / "project.json"), str(proj / "config" / "project.json")
    )
    # child_env reads through the loader, whose code the restamp runs, so each
    # file the loader declares is one the restamp may read.
    own = (
        set(restamp_docs.PROJECT_READS)
        | set(child_env.PROJECT_READS)
        | set(config_loader.PROJECT_READS)
    )
    unread = ["scripts/check_structure.py"] + [
        rel for rel in check_structure.PROJECT_READS if rel not in own
    ]
    assert len(unread) > 1, "check_structure declares no read the restamp lacks"
    before = {}
    for rel in unread:
        target = proj / rel
        if not target.exists():
            target.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(str(_ROOT / rel), str(target))
        _conflict_at_line_2(target)
        before[rel] = target.read_bytes()
    doc = proj / "docs" / "a.md"
    doc.parent.mkdir(exist_ok=True)
    doc.write_text(_doc("2026-01-01"), encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, str(proj / "scripts" / "jobs" / "restamp_docs.py")]
        + ["--root", str(proj), "--today", TODAY.isoformat()],
        cwd=str(proj),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        universal_newlines=True,
    )
    assert conflict_guard.read_refusals(proc.stderr) == [], proc.stderr
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "Traceback" not in proc.stderr, proc.stderr
    assert "updated: %s" % TODAY.isoformat() in doc.read_text(encoding="utf-8")
    for rel, data in sorted(before.items()):
        assert (proj / rel).read_bytes() == data, rel


@pytest.mark.parametrize("check", [False, True], ids=["write", "check"])
def test_conflicted_manifest_exits_2_cleanly(tmp_path, check):
    """A project whose config/project.json is conflicted has no allowlist, so
    the job may start no git; that raised a ChildEnvError traceback out of the
    worklist. It now refuses with conflict_guard's one line, naming the
    manifest, the hunk's line and the rerun command, exit 2, and writes
    nothing."""
    proj = tmp_path / "proj"
    shutil.copytree(
        str(_ROOT / "scripts"),
        str(proj / "scripts"),
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    (proj / "config").mkdir()
    manifest = (_ROOT / "config" / "project.json").read_text(encoding="utf-8")
    head, sep, tail = manifest.partition("\n")
    (proj / "config" / "project.json").write_text(
        head
        + sep
        + '%s ours\n  "x": 1,\n%s\n  "x": 2,\n%s theirs\n' % (_OPEN, _SPLIT, _CLOSE)
        + tail,
        encoding="utf-8",
    )
    (proj / "docs").mkdir()
    doc = proj / "docs" / "a.md"
    doc.write_text(_doc("2026-01-01"), encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, str(proj / "scripts" / "jobs" / "restamp_docs.py")]
        + ["--root", str(proj), "--today", TODAY.isoformat()]
        + (["--check"] if check else []),
        cwd=str(proj),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        universal_newlines=True,
    )
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert conflict_guard.read_refusals(proc.stderr) == [
        ("restamp_docs", [("config/project.json", 2)], "make restamp-docs")
    ], proc.stderr
    assert "Traceback" not in proc.stderr, proc.stderr
    assert "updated: 2026-01-01" in doc.read_text(encoding="utf-8")


def test_parent_escape(escaped, monkeypatch):
    root, outside = escaped
    sentinel = outside / "a.md"
    before = b"---\nupdated: 2020-01-01\n---\n"
    sentinel.write_bytes(before)
    monkeypatch.setattr(
        restamp_docs,
        "worklist",
        lambda *args, **kwargs: [("linked/a.md", datetime.date(2026, 11, 7))],
    )
    rc = restamp_docs.main(["--root", str(root), "--today", "2026-11-07"])
    assert sentinel.read_bytes() == before
    assert rc == ExitCode.USAGE


def test_escape_aborts_run_before_any_write(escaped, monkeypatch):
    root, outside = escaped
    before = b"---\nupdated: 2020-01-01\n---\n"
    (root / "a.md").write_bytes(before)
    (outside / "z.md").write_bytes(before)
    monkeypatch.setattr(
        restamp_docs,
        "worklist",
        lambda *args, **kwargs: [
            (p, datetime.date(2026, 11, 7)) for p in ("a.md", "linked/z.md")
        ],
    )
    rc = restamp_docs.main(["--root", str(root), "--today", "2026-11-07"])
    assert (outside / "z.md").read_bytes() == before
    assert (root / "a.md").read_bytes() == before
    assert rc == ExitCode.USAGE


def test_internal_parent_link(tmp_path, monkeypatch):
    root = tmp_path / "project"
    real = root / "real"
    real.mkdir(parents=True)
    (root / "alias").symlink_to(real, target_is_directory=True)
    doc = real / "a.md"
    doc.write_bytes(b"---\nupdated: 2020-01-01\n---\n")
    monkeypatch.setattr(
        restamp_docs,
        "worklist",
        lambda *args, **kwargs: [("alias/a.md", datetime.date(2026, 11, 7))],
    )
    assert (
        restamp_docs.main(["--root", str(root), "--today", "2026-11-07"]) == ExitCode.OK
    )
    assert b"updated: 2026-11-07" in doc.read_bytes()


def _cache_repo(
    tmp_path,
    monkeypatch,
    manifest='{"tests": {"cache_dir": "loop-cache"}}\n',
    ignore="",
):
    """A committed repository whose manifest declares loop-cache; *ignore* is
    its .gitignore, empty by default, so git lists what is in the cache and the
    gate walks it (a cache is left out only while git ignores it)."""
    work = tmp_path / "gitwork"
    work.mkdir()
    for key, value in hermetic_git.git_env_vars(work).items():
        monkeypatch.setenv(key, value)
    repo = tmp_path / "repo"
    (repo / "config").mkdir(parents=True)
    (repo / "config" / "project.json").write_text(manifest, encoding="utf-8")
    (repo / "README.md").write_text(_doc("2026-01-01"), encoding="utf-8")
    (repo / ".gitignore").write_text(ignore, encoding="utf-8")
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "init")
    return repo


def test_the_git_worklist_leaves_out_an_ignored_document_in_the_declared_cache(
    tmp_path, monkeypatch
):
    """The walk leaves an ignored tests.cache_dir out; the worklist must not
    list what the gate never judges, even when git is made to list it."""
    repo = _cache_repo(tmp_path, monkeypatch, ignore="/loop-cache/\n")
    for rel in ("loop-cache/README.md", "pkg/loop-cache/README.md"):
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(_doc("2026-01-01"), encoding="utf-8")

    paths = [rel for rel, _day in restamp_docs.worklist(str(repo), TODAY)]

    assert paths == ["pkg/loop-cache/README.md"]


def test_the_git_worklist_lists_a_document_in_a_cache_git_does_not_ignore(
    tmp_path, monkeypatch
):
    """A cache that git does not ignore is refused by the one judgement every
    walk shares, so its documents are judged and so restamped."""
    repo = _cache_repo(tmp_path, monkeypatch)
    for rel in ("loop-cache/README.md", "pkg/loop-cache/README.md"):
        (repo / rel).parent.mkdir(parents=True, exist_ok=True)
        (repo / rel).write_text(_doc("2026-01-01"), encoding="utf-8")

    paths = [rel for rel, _day in restamp_docs.worklist(str(repo), TODAY)]

    assert paths == ["loop-cache/README.md", "pkg/loop-cache/README.md"]


def test_the_git_worklist_lists_a_tracked_changed_document_in_the_cache(
    tmp_path, monkeypatch
):
    repo = _cache_repo(tmp_path, monkeypatch)
    cached = repo / "loop-cache" / "README.md"
    cached.parent.mkdir()
    cached.write_text(_doc("2025-01-01"), encoding="utf-8")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "cache doc")
    # Committed stale (stamped before its commit) and changed since: both the
    # judge's finding and the changed-path source name it.
    cached.write_text(_doc("2025-01-01", tail="  # edited"), encoding="utf-8")

    assert [rel for rel, _day in restamp_docs.worklist(str(repo), TODAY)] == [
        "loop-cache/README.md"
    ]


def test_a_refused_manifest_ends_the_git_worklist_as_a_config_fault_not_a_traceback(
    tmp_path, monkeypatch, capsys
):
    repo = _cache_repo(tmp_path, monkeypatch, manifest="{not json")
    for extra in ([], ["--check"]):
        code = restamp_docs.main(
            ["--root", str(repo), "--today", TODAY.isoformat()] + extra
        )
        assert code == ExitCode.CONFIG, extra
        assert "the manifest cannot be used" in capsys.readouterr().err


@pytest.mark.parametrize(
    "finish", [None, "/opt/py 3/bin/python"], ids=["plain", "under-update"]
)
def test_a_write_that_fails_is_reported_and_leaves_no_temporary_file(
    tmp_path, capsys, monkeypatch, finish
):
    """An OSError from the write is named on stderr and fails the run, with no
    traceback and no temporary beside the document; the other document is still
    restamped and listed. Under an update the next step is the finish command."""
    (tmp_path / "docs").mkdir()
    locked = tmp_path / "docs" / "a.md"
    locked.write_text(_doc("2026-01-01"), encoding="utf-8")
    fine = tmp_path / "docs" / "b.md"
    fine.write_text(_doc("2026-01-01"), encoding="utf-8")
    before = locked.read_bytes()
    real = restamp_docs.os.replace

    def refuse(src, dst):
        if os.path.basename(dst) == "a.md":
            raise PermissionError(13, "Permission denied", dst)
        return real(src, dst)

    monkeypatch.setattr(restamp_docs.os, "replace", refuse)
    flags = ["--finish-with", finish] if finish else []

    status = restamp_docs.main(
        ["--root", str(tmp_path), "--today", TODAY.isoformat(), *flags]
    )

    out = capsys.readouterr()
    assert status == ExitCode.FAILED
    assert "Traceback" not in out.out + out.err
    assert "docs/a.md" in out.err and "Permission denied" in out.err, out.err
    assert locked.read_bytes() == before
    assert not [p for p in os.listdir(str(tmp_path / "docs")) if p.endswith(".tmp")]
    assert out.out.split() == ["docs/b.md"], out.out
    assert "updated: 2026-09-02" in fine.read_text(encoding="utf-8")
    if finish:
        assert conflict_guard.finish_rerun(finish) in out.err, out.err
    else:
        assert "finish_update" not in out.err


@pytest.mark.parametrize(
    "finish", [None, "/opt/py 3/bin/python"], ids=["plain", "under-update"]
)
@pytest.mark.parametrize(
    "case",
    ["root", "manifest", "check", "bad-today", "refused", "refused-check"],
)
def test_a_refusal_names_the_finish_command_under_an_update(
    tmp_path, capsys, monkeypatch, case, finish
):
    """Under an update the next step is the finish command, because copier
    stops at the first failed migration; elsewhere it is the job's own words."""
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "a.md").write_text(_doc("2026-01-01"), encoding="utf-8")
    if case == "manifest":
        (tmp_path / "config").mkdir()
        (tmp_path / "config" / "project.json").write_text("{not json", encoding="utf-8")
    if case.startswith("refused"):

        def refuse(*_args, **_kwargs):
            raise restamp_docs.RestampError("cannot judge")

        monkeypatch.setattr(
            restamp_docs, "pending" if case == "refused-check" else "worklist", refuse
        )
    root = tmp_path / "missing" if case == "root" else tmp_path
    flags = ["--check"] if case in ("check", "refused-check") else []
    if finish:
        flags += ["--finish-with", finish]
    today = "not-a-day" if case == "bad-today" else TODAY.isoformat()

    status = restamp_docs.main(["--root", str(root), "--today", today, *flags])

    err = capsys.readouterr().err
    assert status != ExitCode.OK
    if finish:
        assert conflict_guard.finish_rerun(finish) in err, err
    else:
        assert "finish_update" not in err, err


def test_a_document_removed_after_reading_is_not_recreated(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    doc = tmp_path / "missing.md"
    doc.write_text(_doc("2026-01-01"), encoding="utf-8")
    restamp = restamp_docs.restamp_text

    def disappear(text: str, today: datetime.date, **kwargs: Any) -> Any:
        doc.unlink()
        return restamp(text, today, **kwargs)

    monkeypatch.setattr(restamp_docs, "restamp_text", disappear)
    changed, error = restamp_docs._restamp_file(str(doc), TODAY, check=False)
    assert not changed
    assert "cannot be written" in error
    assert list(tmp_path.iterdir()) == []


def _keep_every_temporary(monkeypatch):
    """Make removing a temporary file fail, as it does when the directory went
    read-only after the temporary was made; every other removal still works."""
    real = os.unlink

    def refuse(path, *args, **kwargs):
        if str(path).endswith(".tmp"):
            raise PermissionError(13, "Permission denied", str(path))
        return real(path, *args, **kwargs)

    monkeypatch.setattr(restamp_docs.os, "unlink", refuse)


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

    monkeypatch.setattr(restamp_docs.os, "replace", refuse)
    _keep_every_temporary(monkeypatch)

    with pytest.raises(OSError) as caught:
        restamp_docs.atomic_write.write_atomic(str(doc), b"new")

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

    monkeypatch.setattr(restamp_docs.os, "replace", refuse)
    monkeypatch.setattr(restamp_docs.os.path, "exists", blind)
    monkeypatch.setattr(restamp_docs.os, "unlink", unlink)
    with pytest.raises(OSError) as caught:
        restamp_docs.atomic_write.write_atomic(str(doc), b"new")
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


def test_the_no_git_walk_never_restamps_the_import_file(tmp_path, monkeypatch):
    monkeypatch.setattr(restamp_docs, "_inside_work_tree", lambda root: False)
    (tmp_path / "README.md").write_text(_doc("2026-01-01"), encoding="utf-8")
    stub = tmp_path / "CLAUDE.md"
    stub.write_text("@AGENTS.md\n", encoding="utf-8")

    assert restamp_docs.main(["--root", str(tmp_path), "--today", "2026-09-02"]) == 0
    assert stub.read_bytes() == b"@AGENTS.md\n"
    assert "2026-09-02" in (tmp_path / "README.md").read_text(encoding="utf-8")


def _forget_head_commit(repo):
    """Delete the loose object HEAD's commit lives in: the ref stays and its
    commit is unreadable, the state in which `rev-parse --verify -q` exits 1,
    silently, as it does for no commit at all. Built in the test's own tmp tree."""
    sha = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=str(repo),
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    os.remove(str(repo / ".git" / "objects" / sha[:2] / sha[2:]))


@pytest.mark.parametrize("mode", [[], ["--check"]])
def test_an_unreadable_object_store_is_refused_not_read_as_an_unborn_head(
    tmp_path, monkeypatch, capsys, mode
):
    """Read as unborn, every committed document counted as modified and was
    restamped: the object store git cannot read must stop the writer first."""
    work = tmp_path / "gitwork"
    work.mkdir()
    for key, value in hermetic_git.git_env_vars(work).items():
        monkeypatch.setenv(key, value)
    repo = tmp_path / "repo"
    (repo / "docs").mkdir(parents=True)
    doc = repo / "docs" / "a.md"
    doc.write_text(_doc("2026-01-01"), encoding="utf-8")
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "init")
    _forget_head_commit(repo)
    before = doc.read_bytes()

    rc = restamp_docs.main(mode + ["--root", str(repo), "--today", "2026-09-02"])

    err = capsys.readouterr().err
    assert rc == ExitCode.USAGE, err
    assert doc.read_bytes() == before


@pytest.mark.parametrize("mode", [[], ["--check"]])
def test_a_repository_git_cannot_read_is_refused_not_read_as_empty(
    tmp_path, monkeypatch, capsys, mode
):
    """A corrupt index used to give an empty worklist (exit 0) or, through the
    no-git walk, a restamp of every file."""
    work = tmp_path / "gitwork"
    work.mkdir()
    for key, value in hermetic_git.git_env_vars(work).items():
        monkeypatch.setenv(key, value)
    repo = tmp_path / "repo"
    (repo / "docs").mkdir(parents=True)
    doc = repo / "docs" / "a.md"
    doc.write_text(_doc("2026-01-01"), encoding="utf-8")
    _git(repo, "init", "-q")
    _git(repo, "add", "-A")
    _git(repo, "commit", "-q", "-m", "init")
    doc.write_text(_doc("2026-01-01", tail="  # edited"), encoding="utf-8")
    (repo / ".git" / "index").write_bytes(b"not an index\n")
    before = doc.read_bytes()

    rc = restamp_docs.main(mode + ["--root", str(repo), "--today", "2026-09-02"])

    err = capsys.readouterr().err
    assert rc == ExitCode.USAGE, err
    assert "git could not be read" in err
    assert doc.read_bytes() == before


@pytest.mark.parametrize(
    "extra",
    ["updated: 2020-01-01\n", '"custom": value\n', "custom: one\ncustom: two\n"],
)
def test_refuses_ambiguous_frontmatter(extra):
    text = _doc("2026-01-01").replace("---\n", "---\n" + extra, 1)
    with pytest.raises(restamp_docs.RestampError):
        restamp_docs.restamp_text(text, TODAY)


@pytest.mark.parametrize("key", ["'owner''s:team'", r'"owner\"s:team"'])
def test_governed_restamp_refuses_a_key_with_an_escaped_quote(key: str) -> None:
    text = _doc("2026-01-01").replace("---\n", "---\n" + key + ": ops\n", 1)
    with pytest.raises(restamp_docs.RestampError, match="quoted top-level key"):
        restamp_docs.restamp_text(text, TODAY)


@pytest.mark.parametrize("mode", [[], ["--check"]])
@pytest.mark.parametrize("fault", ["bom", "duplicate", "quoted"])
def test_run_names_refused_frontmatter_and_keeps_bytes(tmp_path, capsys, mode, fault):
    text = _doc("2026-01-01")
    if fault == "bom":
        text = "\ufeff" + text
    else:
        extra = "updated: 2020-01-01\n" if fault == "duplicate" else '"custom": value\n'
        text = text.replace("---\n", "---\n" + extra, 1)
    path = tmp_path / "README.md"
    path.write_text(text, encoding="utf-8")
    assert (
        restamp_docs.main(["--root", str(tmp_path), "--today", "2026-09-02"] + mode)
        != 0
    )
    assert path.read_text(encoding="utf-8") == text
    assert "README.md" in capsys.readouterr().err


@pytest.mark.parametrize(
    "extra",
    [
        "# owner: x\n# owner: y\n",
        "items:\n- name: x\n- name: y\n",
        "{% if choice %}\nbranch_key: x\n{% else %}\nbranch_key: y\n{% endif %}\n",
        "  {% if choice %}\nbranch_key: x\n  {% else %}\nbranch_key: y\n  {% endif %}\n",
        "nested:\n  name: x\n  name: y\n",
    ],
)
def test_non_key_lines_and_template_branches_are_not_duplicate_keys(extra):
    text = _doc("2026-01-01").replace("---\n", "---\n" + extra, 1)
    assert restamp_docs.restamp_text(text, TODAY, template=True) == text.replace(
        "2026-01-01", "2026-09-02"
    )


@pytest.mark.parametrize(
    "name,text",
    [
        ("notes.md", "\ufeffPersonal notes\n"),
        ("skill.md", '---\n"title": Skill\nupdated: 2026-01-01\n---\n'),
    ],
)
@pytest.mark.parametrize("mode", [[], ["--check"]])
def test_ungoverned_frontmatter_faults_are_skipped(tmp_path, capsys, name, text, mode):
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    assert restamp_docs.main(
        ["--root", str(tmp_path), "--today", "2026-09-02"] + mode
    ) == (ExitCode.FAILED if mode and name == "skill.md" else ExitCode.OK)
    expected = text if mode else text.replace("2026-01-01", "2026-09-02")
    assert path.read_text(encoding="utf-8") == expected
    error = capsys.readouterr().err
    assert "quoted" not in error and "byte-order" not in error
    if mode and name == "skill.md":
        assert "0 unreadable" in error
    else:
        assert error == ""


@pytest.mark.parametrize(
    "name",
    [
        "README.md",
        "CONVENTIONS.md",
        "CONTRIBUTING.md",
        "agents/demo/tools.md",
        "changed.md",
    ],
)
@pytest.mark.parametrize(
    "fault,reason",
    [("bom", "byte-order"), ("quoted", "quoted"), ("duplicate", "duplicate")],
)
@pytest.mark.parametrize("mode", [[], ["--check"]])
def test_any_stamped_document_names_stamp_fault(
    tmp_path, capsys, name, fault, reason, mode
):
    text = "---\nupdated: 2026-01-01\n---\n"
    if fault == "bom":
        text = "\ufeff" + text
    elif fault == "quoted":
        text = text.replace("updated:", '"updated":')
    else:
        text = text.replace("updated:", "updated: 2025-01-01\nupdated:")
    path = tmp_path / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    assert (
        restamp_docs.main(["--root", str(tmp_path), "--today", "2026-09-02"] + mode)
        == ExitCode.FAILED
    )
    assert path.read_text(encoding="utf-8") == text
    message = capsys.readouterr().err
    assert name in message and reason in message


@pytest.mark.parametrize(
    "name,fields,refused",
    [
        ("README.md", "custom: one\n{% if a %}\ncustom: two\n{% endif %}\n", True),
        (
            "README.md.jinja",
            "custom: one\n{% raw %}\ncustom: two\n{% endraw %}\n",
            True,
        ),
        (
            "README.md.jinja",
            "{% if a %}\ncustom: one\n{% else %}\ncustom: two\n{% endif %}\n",
            False,
        ),
        (
            "README.md.jinja",
            "custom: one\n{% if a %}\ncustom: two\n{% endif %}\n",
            True,
        ),
        (
            "README.md.jinja",
            "custom: one\n{% if a %}\nother: two\n{% endif %}\ncustom: three\n",
            True,
        ),
        (
            "README.md.jinja",
            "{% if a %}\n{% if b %}\ncustom: one\n{% else %}\ncustom: two\n{% endif %}\n{% else %}\ncustom: three\n{% endif %}\n",
            False,
        ),
    ],
)
def test_restamp_duplicate_keys_follow_file_branch_scope(
    tmp_path, name, fields, refused
):
    text = "---\nkind: doc\nform: guide\n" + fields + "updated: 2026-01-01\n---\n"
    path = tmp_path / name
    path.write_text(text, encoding="utf-8")
    changed, error = restamp_docs._restamp_file(str(path), TODAY, check=False)
    assert changed is not refused
    assert bool(error) is refused
    if refused:
        assert "duplicate" in error
        assert path.read_text(encoding="utf-8") == text
