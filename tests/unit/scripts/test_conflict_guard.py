"""
title: Unit — conflict_guard (a job never runs over a conflicted file it reads)
kind: tests
layer: n/a
summary: scripts/jobs/conflict_guard.py pinned. The grammar: a hunk is an opening marker line, then a separator line, then a closing marker line, labels allowed on the outer two and a diff3 base section between; a lone separator (a Markdown setext underline), marker characters inside a line, and an opening marker with no close are not conflicts. `conflicted_imports` follows `import` and `from ... import` (packages, submodules and relative imports included) from an entry file through every module it resolves under the root, terminates on a cycle, ignores what resolves outside the root or nowhere (the standard library), and returns each conflicted file with the line of each hunk. `exit_if_conflicted` is silent over a clean closure and otherwise names the job, the files and lines and the command to rerun on stderr and exits 2, with no traceback. Beyond the imports, each module in that closure may declare the fixed project files it reads in a module-level `PROJECT_READS` tuple of root-relative POSIX literals: the guard collects those by AST, never by import, names a conflicted one with its hunk line, skips an absent one, and refuses a declaration it cannot read (a name, an absolute or `..` path, a backslash) as a GuardConfigError naming the module and line. Under an update the rerun is the finish command, `<python> scripts/jobs/finish_update.py`, shell-quoted.
"""

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts" / "jobs"))

import conflict_guard  # noqa: E402

pytestmark = pytest.mark.unit

# Spelled as repetitions so this file holds no marker text: the leftover-marker
# tree scans read it too.
_OPEN, _BASE, _SPLIT, _CLOSE = "<" * 7, "|" * 7, "=" * 7, ">" * 7


def _merge(*, label=True):
    o = _OPEN + (" before updating" if label else "")
    c = _CLOSE + (" after updating" if label else "")
    return "a\n%s\nours\n%s\ntheirs\n%s\nz\n" % (o, _SPLIT, c)


def _diff3():
    return (
        "a\n%s before updating\nours\n%s last update\nbase\n%s\ntheirs\n%s "
        % (
            _OPEN,
            _BASE,
            _SPLIT,
            _CLOSE,
        )
        + "after updating\n"
    )


def test_has_conflict_grammar():
    assert conflict_guard.has_conflict(_merge())
    assert conflict_guard.has_conflict(_merge(label=False))
    assert conflict_guard.has_conflict(_diff3())
    assert conflict_guard.has_conflict(_merge().replace("\n", "\r\n"))
    assert conflict_guard.conflict_line(_merge()) == 2
    assert conflict_guard.conflict_lines(_merge() + _merge()) == [2, 9]

    setext = "Title\n%s\n\nBody\n" % _SPLIT
    assert not conflict_guard.has_conflict(setext)
    inline = "x = '%s'\n%s\ny\n%s\n" % (_OPEN, _SPLIT, _CLOSE)
    assert not conflict_guard.has_conflict(inline)
    glued = "%sx\nours\n%s\ntheirs\n%s\n" % (_OPEN, _SPLIT, _CLOSE)
    assert not conflict_guard.has_conflict(glued)
    no_close = "%s ours\nours\n%s\ntheirs\n" % (_OPEN, _SPLIT)
    assert not conflict_guard.has_conflict(no_close)
    assert conflict_guard.conflict_line(no_close) is None
    assert not conflict_guard.has_conflict("")


def _incoming_opener_merge():
    # Verbatim git merge-file output for ours="ours\\n", base="base\\n",
    # theirs="<opening marker> data\\ntheirs\\n", with copier's three labels.
    return (
        f"{_OPEN} before updating\nours\n{_SPLIT}\n"
        f"{_OPEN} data\ntheirs\n{_CLOSE} after updating\n"
    )


@pytest.mark.parametrize(
    "text, expected",
    [
        pytest.param(
            f"a\n{_OPEN} before updating\nours\n{_SPLIT}\ntheirs\n{_CLOSE} after updating\nz\n",
            [2],
            id="merge-labelled",
        ),
        pytest.param(
            f"a\n{_OPEN}\nours\n{_SPLIT}\ntheirs\n{_CLOSE}\nz\n", [2], id="merge-bare"
        ),
        pytest.param(
            f"a\n{_OPEN} before updating\nours\n{_BASE} last update\nbase\n{_SPLIT}\ntheirs\n{_CLOSE} after updating\n",
            [2],
            id="diff3",
        ),
        pytest.param(
            f"a\r\n{_OPEN}\r\nours\r\n{_SPLIT}\r\ntheirs\r\n{_CLOSE}\r\n",
            [2],
            id="crlf",
        ),
        pytest.param(
            f"{_OPEN} before updating\nours\n{_OPEN} data\nmore ours\n{_SPLIT}\ntheirs\n{_CLOSE} after updating\n",
            [3],
            id="opener-in-ours",
        ),
        pytest.param(_incoming_opener_merge(), [1], id="merge-file-incoming-opener"),
        pytest.param(
            f"{_OPEN} before updating\nours\n{_BASE} last update\nbase\n{_OPEN} data\nmore base\n{_SPLIT}\ntheirs\n{_CLOSE} after updating\n",
            [5],
            id="opener-in-diff3-base",
        ),
        pytest.param(f"{_OPEN} stray\ntext\n", [], id="stray-opener"),
        pytest.param(
            f"{_OPEN} stray\ntext\n{_OPEN} before updating\nours\n{_SPLIT}\ntheirs\n{_CLOSE} after updating\n",
            [3],
            id="stray-before-real-hunk",
        ),
        pytest.param(
            f"{_OPEN} one\nours\n{_SPLIT}\ntheirs\n{_CLOSE} one\n{_OPEN} two\nours\n{_SPLIT}\ntheirs\n{_CLOSE} two\n",
            [1, 6],
            id="two-hunks",
        ),
        pytest.param(
            f"{_OPEN} before updating\nours\n{_SPLIT}\n{_OPEN} data\ntheirs\n{_CLOSE} after updating\n{_OPEN} two\nours\n{_SPLIT}\ntheirs\n{_CLOSE} two\n",
            [1, 7],
            id="incoming-opener-then-hunk",
        ),
        pytest.param(f"Title\n{_SPLIT}\n\nBody\n", [], id="setext"),
        pytest.param(f"x = '{_OPEN}'\n{_SPLIT}\ny\n{_CLOSE}\n", [], id="inline-marker"),
        pytest.param(
            f"{_OPEN}x\nours\n{_SPLIT}\ntheirs\n{_CLOSE}\n", [], id="glued-opener"
        ),
        pytest.param(f"{_OPEN} ours\nours\n{_SPLIT}\ntheirs\n", [], id="missing-close"),
        pytest.param("", [], id="empty"),
    ],
)
def test_conflict_lines_candidates(text, expected):
    assert conflict_guard.conflict_lines(text) == expected
    assert conflict_guard.conflict_line(text) == (expected[0] if expected else None)
    assert conflict_guard.has_conflict(text) is bool(expected)


def _write(root, rel, text):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    return path


def test_conflicted_imports_transitive(tmp_path):
    root = tmp_path / "proj"
    outside = tmp_path / "elsewhere"
    entry = _write(root, "entry.py", "import os\nimport a\nimport far\n")
    _write(root, "a.py", "import json\nimport entry\nfrom b import thing\n")
    _write(root, "b/__init__.py", "x = 1\ny = 2\nz = 3\n" + _merge(label=True))
    _write(outside, "far.py", _merge())
    _write(root, "unrelated.py", _merge())
    found = conflict_guard.conflicted_imports(
        str(entry), str(root), search_path=[str(root), str(outside)]
    )
    assert found == [("b/__init__.py", 5)]


def test_conflicted_imports_follows_submodules_and_relative_imports(tmp_path):
    root = tmp_path / "proj"
    entry = _write(root, "entry.py", "from pkg import sub\nimport pkg.deep.leaf\n")
    _write(root, "pkg/__init__.py", "from . import sibling\n")
    _write(root, "pkg/sibling.py", "from .inner import x\n")
    _write(root, "pkg/inner.py", _merge())
    _write(root, "pkg/sub.py", _merge())
    _write(root, "pkg/deep/__init__.py", "")
    _write(root, "pkg/deep/leaf.py", "\n" + _merge())
    found = conflict_guard.conflicted_imports(str(entry), str(root))
    assert found == [
        ("pkg/deep/leaf.py", 3),
        ("pkg/inner.py", 2),
        ("pkg/sub.py", 2),
    ]


def test_exit_if_conflicted_message(tmp_path, capsys):
    root = tmp_path / "proj"
    entry = _write(root, "scripts/jobs/job.py", "import dep\n")
    _write(root, "scripts/dep.py", "import os\n" + _merge())
    search = [str(root / "scripts" / "jobs"), str(root / "scripts")]

    with pytest.raises(SystemExit) as stop:
        conflict_guard.exit_if_conflicted(
            str(entry), str(root), "job", "make job", search_path=search
        )
    assert stop.value.code == 2
    err = capsys.readouterr().err
    assert err.startswith("job: ")
    assert "scripts/dep.py (line 3)" in err
    assert "`make job`" in err
    assert "Traceback" not in err

    _write(root, "scripts/dep.py", "import os\n")
    assert (
        conflict_guard.exit_if_conflicted(
            str(entry), str(root), "job", "make job", search_path=search
        )
        is None
    )
    assert capsys.readouterr() == ("", "")


def test_a_refusal_survives_an_exit_helper_that_cannot_be_imported(
    tmp_path, capsys, monkeypatch
):
    """The exit helper is a project file and can be the conflicted one. The
    guard still names the files and the remedy in a line `read_refusals`
    parses; the import error then ends the process, so the status is 1."""
    root = tmp_path / "proj"
    entry = _write(root, "scripts/jobs/job.py", "import dep\n")
    _write(root, "scripts/dep.py", "import os\n" + _merge())
    search = [str(root / "scripts" / "jobs"), str(root / "scripts")]
    # None in sys.modules makes `import exit_codes` raise ImportError.
    monkeypatch.setitem(sys.modules, "exit_codes", None)

    with pytest.raises(ImportError):
        conflict_guard.exit_if_conflicted(
            str(entry), str(root), "job", "make job", search_path=search
        )
    refusals = conflict_guard.read_refusals(capsys.readouterr().err)
    assert refusals == [("job", [("scripts/dep.py", 3)], "make job")]


@pytest.mark.parametrize(
    "job, rerun",
    [
        ("restamp_docs", "`make restamp-docs`"),
        ("resolve_stamp_conflicts", "scripts/jobs/resolve_stamp_conflicts.py --quiet"),
        ("keep_edited_retired", "scripts/jobs/keep_edited_retired.py --quiet"),
        ("declare_no_app", "scripts/jobs/declare_no_app.py --quiet"),
    ],
)
@pytest.mark.parametrize(
    "hunk",
    [
        pytest.param(_merge(label=True), id="ordinary-hunk"),
        pytest.param(_incoming_opener_merge(), id="incoming-opener"),
    ],
)
def test_every_after_migration_job_refuses_a_conflicted_import(
    tmp_path, job, rerun, hunk
):
    """Each `after` migration in copier.yml imports review_docs; a conflict there
    stops the job before the import, exit 2, naming the file and the rerun."""
    proj = tmp_path / "proj"
    shutil.copytree(
        str(_ROOT / "scripts"),
        str(proj / "scripts"),
        ignore=shutil.ignore_patterns("__pycache__"),
    )
    target = proj / "scripts" / "jobs" / "review_docs.py"
    target.write_text(target.read_text(encoding="utf-8") + hunk, encoding="utf-8")
    proc = subprocess.run(
        [sys.executable, "scripts/jobs/%s.py" % job, "--quiet"],
        cwd=str(proj),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        universal_newlines=True,
    )
    assert proc.returncode == 2, proc.stdout + proc.stderr
    assert proc.stderr.startswith(job + ": "), proc.stderr
    assert "scripts/jobs/review_docs.py (line" in proc.stderr
    assert rerun in proc.stderr
    assert "Traceback" not in proc.stderr and "SyntaxError" not in proc.stderr
    # The audit reads this very line back (scripts/audit_project.py), so each
    # real job's refusal must parse to its job, its file and its rerun.
    (refusal,) = conflict_guard.read_refusals(proc.stderr)
    assert refusal[0] == job
    assert [path for path, _line in refusal[1]] == ["scripts/jobs/review_docs.py"]
    assert "`%s`" % refusal[2] in proc.stderr


def _refusal_text(tmp_path, capsys, dep_text):
    """What exit_if_conflicted writes for a job whose one import holds *dep_text*."""
    root = tmp_path / "proj"
    entry = _write(root, "scripts/jobs/job.py", "import dep\n")
    _write(root, "scripts/dep.py", dep_text)
    search = [str(root / "scripts" / "jobs"), str(root / "scripts")]
    with pytest.raises(SystemExit):
        conflict_guard.exit_if_conflicted(
            str(entry), str(root), "job", "make job", search_path=search
        )
    return capsys.readouterr().err


def test_read_refusals_inverts_exit_if_conflicted(tmp_path, capsys):
    """The parser reads back exactly what the guard writes: the audit tells a
    migration's refusal from any other copier failure by this round trip."""
    err = _refusal_text(tmp_path, capsys, "import os\n" + _merge())
    assert conflict_guard.REFUSAL in err
    assert conflict_guard.read_refusals(err) == [
        ("job", [("scripts/dep.py", 3)], "make job")
    ]
    # Inside copier's own output, one line among others.
    noisy = "left x.py: not a Markdown document\n" + err + "Task [...] returned 2.\n"
    assert conflict_guard.read_refusals(noisy) == [
        ("job", [("scripts/dep.py", 3)], "make job")
    ]


def test_read_refusals_reads_every_hunk_in_order(tmp_path, capsys):
    err = _refusal_text(tmp_path, capsys, "import os\n" + _merge() + _merge())
    assert conflict_guard.read_refusals(err) == [
        ("job", [("scripts/dep.py", 3), ("scripts/dep.py", 10)], "make job")
    ]
    line = (
        "restamp_docs: %s: a.py (line 4), a.py (line 95), b.py (line 2); resolve "
        "them, then run `make restamp-docs`\n" % conflict_guard.REFUSAL
    )
    assert conflict_guard.read_refusals(line) == [
        ("restamp_docs", [("a.py", 4), ("a.py", 95), ("b.py", 2)], "make restamp-docs")
    ]


@pytest.mark.parametrize(
    "text",
    [
        "copier update failed: something else entirely\n",
        # restamp_docs's other refusal (a conflicted manifest): not this grammar.
        "restamp_docs: cannot start git: config/project.json line 3; resolve it, "
        "then run `make restamp-docs`\n",
        # An item without its line: the whole line is not a refusal.
        "job: %s: scripts/dep.py; resolve them, then run `make job`\n"
        % conflict_guard.REFUSAL,
        "job: %s: a.py (line 3), b.py; resolve them, then run `make job`\n"
        % conflict_guard.REFUSAL,
        "",
    ],
    ids=["noise", "manifest-refusal", "no-line", "one-item-without-line", "empty"],
)
def test_read_refusals_ignores_lines_that_are_not_a_refusal(text):
    assert conflict_guard.read_refusals(text) == []


def test_a_refusal_item_must_consume_its_whole_value():
    text = "job: %s: a.py (line 3)\n; resolve them, then run `make job`\n" % (
        conflict_guard.REFUSAL,
    )
    assert conflict_guard.read_refusals(text) == []


def test_a_conflicted_declared_read_is_named_with_its_line(tmp_path, capsys):
    """A data file the job's module declares reading is guarded like an
    import: a hunk in it refuses the job by file and line."""
    root = tmp_path / "proj"
    entry = _write(
        root, "scripts/jobs/job.py", "PROJECT_READS = ('config/project.json',)\n"
    )
    _write(root, "config/project.json", '{\n  "a": 1,\n' + _merge()[2:] + "}\n")
    found = conflict_guard.conflicted_inputs(str(entry), str(root))
    assert found == [("config/project.json", 3)]

    with pytest.raises(SystemExit) as stop:
        conflict_guard.exit_if_conflicted(str(entry), str(root), "job", "make job")
    assert stop.value.code == 2
    err = capsys.readouterr().err
    assert err.count("\n") == 1, err
    assert conflict_guard.read_refusals(err) == [
        ("job", [("config/project.json", 3)], "make job")
    ]

    # A setext underline is not a hunk, so a Markdown-shaped read passes.
    _write(root, "config/project.json", "Title\n%s\n\nBody\n" % _SPLIT)
    assert conflict_guard.conflicted_inputs(str(entry), str(root)) == []
    # An absent declared read cannot be conflicted: not reported, not an error.
    (root / "config" / "project.json").unlink()
    assert conflict_guard.conflicted_inputs(str(entry), str(root)) == []
    assert (
        conflict_guard.exit_if_conflicted(str(entry), str(root), "job", "make job")
        is None
    )


def test_a_declared_read_that_is_not_utf8_is_still_scanned(tmp_path):
    """The marker grammar is ASCII, so a read that does not decode is scanned
    as bytes rather than skipped or crashed on."""
    root = tmp_path / "proj"
    entry = _write(root, "job.py", "PROJECT_READS = ('data.bin',)\n")
    (root / "data.bin").write_bytes(b"\xff\xfe\n" + _merge().encode("ascii"))
    assert conflict_guard.conflicted_inputs(str(entry), str(root)) == [("data.bin", 3)]


@pytest.mark.parametrize(
    "declaration, needle",
    [
        ("WHERE = 'x'\nPROJECT_READS = (WHERE,)\n", "not a string literal"),
        ("PROJECT_READS = ('/etc/passwd',)\n", "absolute"),
        ("PROJECT_READS = ('config/../../x.json',)\n", ".."),
        ("PROJECT_READS = ('config\\\\project.json',)\n", "backslash"),
        ("PROJECT_READS = ('',)\n", "empty"),
        ("PROJECT_READS = sorted(['a'])\n", "tuple of string literals"),
    ],
    ids=["name", "absolute", "dotdot", "backslash", "empty", "call"],
)
def test_a_declaration_the_guard_cannot_read_fails_closed(
    tmp_path, capsys, declaration, needle
):
    """A declaration the guard cannot read is a bug, never a silent skip: it
    raises naming the module and the line, and the job refuses, exit 2."""
    root = tmp_path / "proj"
    entry = _write(root, "job.py", "import os\n" + declaration)
    with pytest.raises(conflict_guard.GuardConfigError) as bad:
        conflict_guard.conflicted_inputs(str(entry), str(root))
    message = str(bad.value)
    assert "job.py" in message and needle in message, message
    line = declaration.count("\n") + 1
    assert ":%d:" % line in message, message

    with pytest.raises(SystemExit) as stop:
        conflict_guard.exit_if_conflicted(str(entry), str(root), "job", "make job")
    assert stop.value.code == 2
    err = capsys.readouterr().err
    assert err.startswith("job: ") and "job.py" in err
    assert "Traceback" not in err


def test_a_read_declared_by_an_imported_module_guards_the_job(tmp_path, capsys):
    """The declaration is collected along the import walk: the entry does not
    read the file itself, its helper does, and the refusal names the file."""
    root = tmp_path / "proj"
    entry = _write(root, "scripts/jobs/job.py", "import helper\n")
    _write(root, "scripts/helper.py", "PROJECT_READS = ('Makefile',)\n")
    _write(root, "Makefile", "all:\n" + _merge())
    search = [str(root / "scripts" / "jobs"), str(root / "scripts")]
    assert conflict_guard.job_closure(str(entry), str(root), search) == [
        ("scripts/helper.py", str((root / "scripts" / "helper.py").resolve())),
        ("scripts/jobs/job.py", str(entry.resolve())),
    ]
    with pytest.raises(SystemExit):
        conflict_guard.exit_if_conflicted(
            str(entry), str(root), "job", "make job", search_path=search
        )
    ((job, files, rerun),) = conflict_guard.read_refusals(capsys.readouterr().err)
    assert (job, files, rerun) == ("job", [("Makefile", 3)], "make job")
    # The import-only view still sees no conflicted module.
    assert conflict_guard.conflicted_imports(str(entry), str(root), search) == []


def test_an_unreadable_declared_file_other_than_the_manifest_keeps_usage(
    tmp_path, capsys
):
    """Only manifest refusals use CONFIG; other unreadable reads keep USAGE."""
    entry = _write(tmp_path, "job.py", "PROJECT_READS = ('data.json',)\n")
    (tmp_path / "data.json").mkdir()
    with pytest.raises(conflict_guard.GuardConfigError):
        conflict_guard.conflicted_inputs(str(entry), str(tmp_path))
    assert capsys.readouterr().err == ""
    with pytest.raises(SystemExit) as stopped:
        conflict_guard.exit_if_conflicted(str(entry), str(tmp_path), "job", "make job")
    assert stopped.value.code == 2
    err = capsys.readouterr().err
    assert len(err.splitlines()) == 1 and "data.json" in err
    assert "Traceback" not in err


def test_an_unopenable_manifest_is_config_without_the_loader(
    tmp_path, capsys, monkeypatch
):
    """A manifest that exists and cannot be opened holds no hunk, so it ends as
    CONFIG with one line; the loader is never imported, since it may be the
    conflicted module or off the path."""
    monkeypatch.setitem(sys.modules, "config_loader", None)
    entry = _write(tmp_path, "job.py", "PROJECT_READS = ('config/project.json',)\n")
    (tmp_path / "config" / "project.json").mkdir(parents=True)
    with pytest.raises(SystemExit) as stopped:
        conflict_guard.exit_if_conflicted(str(entry), str(tmp_path), "job", "make job")
    assert stopped.value.code == 14
    err = capsys.readouterr().err
    assert len(err.splitlines()) == 1 and "config/project.json" in err
    assert "Traceback" not in err


@pytest.mark.parametrize("read", ["config/project.json", "Makefile"])
def test_a_dangling_link_at_a_read_is_absent(tmp_path, monkeypatch, read):
    """A declared read that is a link to nothing holds no hunk and is absent
    to open(), as it is to the loader, so the guard skips it like a missing
    file instead of refusing the job."""
    monkeypatch.setitem(sys.modules, "config_loader", None)
    entry = _write(tmp_path, "job.py", "PROJECT_READS = (%r,)\n" % read)
    link = tmp_path / read
    link.parent.mkdir(parents=True, exist_ok=True)
    link.symlink_to("missing.json")
    assert conflict_guard.conflicted_inputs(str(entry), str(tmp_path)) == []
    conflict_guard.exit_if_conflicted(str(entry), str(tmp_path), "job", "make job")


def test_a_hunk_in_the_closure_wins_over_an_unopenable_manifest(
    tmp_path, capsys, monkeypatch
):
    """A conflicted module is named, exit 2, before the manifest is judged:
    resolving the update comes first, and the loader may be that module."""
    monkeypatch.setitem(sys.modules, "config_loader", None)
    entry = _write(
        tmp_path, "job.py", "import loader\nPROJECT_READS = ('config/project.json',)\n"
    )
    _write(tmp_path, "loader.py", _merge())
    (tmp_path / "config" / "project.json").mkdir(parents=True)
    with pytest.raises(SystemExit) as stopped:
        conflict_guard.exit_if_conflicted(
            str(entry), str(tmp_path), "job", "make job", search_path=[str(tmp_path)]
        )
    assert stopped.value.code == 2
    ((job, files, _rerun),) = conflict_guard.read_refusals(capsys.readouterr().err)
    assert job == "job" and [path for path, _line in files] == ["loader.py"]


def test_under_an_update_the_rerun_is_the_finish_command(tmp_path):
    """Copier stops at the first failed migration, so under an update the
    command a refusal names finishes the update rather than rerunning one job."""
    root = tmp_path / "proj"
    entry = _write(root, "scripts/jobs/job.py", "")
    argv = ["--quiet", "--from", "v1"]
    finish = conflict_guard.job_rerun(
        str(entry), str(root), argv, finish_with="/opt/py 3/bin/python"
    )
    assert finish == "'/opt/py 3/bin/python' scripts/jobs/finish_update.py"
    assert finish == conflict_guard.finish_rerun("/opt/py 3/bin/python")
    assert conflict_guard.job_rerun(str(entry), str(root), argv) == (
        conflict_guard.rerun_command(str(entry), str(root), argv)
    )
    # The flag is read before argparse runs, in both spellings.
    assert (
        conflict_guard.finish_with_arg(["--quiet", "--finish-with", "/p y"]) == "/p y"
    )
    assert conflict_guard.finish_with_arg(["--finish-with=/py"]) == "/py"
    assert conflict_guard.finish_with_arg(["--quiet"]) is None


def test_next_run_names_the_finish_command_only_under_an_update():
    finish = conflict_guard.next_run("/opt/py 3/bin/python", "run the job again")
    assert finish == "run `%s`" % conflict_guard.finish_rerun("/opt/py 3/bin/python")
    assert conflict_guard.next_run(None, "run the job again") == "run the job again"
    assert conflict_guard.next_run("", "rerun") == "rerun"


def test_outer_marker_lines_names_each_opener_and_closer():
    """What a gate over a whole tree asks: any line that opens or closes a hunk,
    so a half-resolved one counts, and a separator, alone or not, never does."""
    assert conflict_guard.outer_marker_lines(_merge()) == [2, 6]
    assert conflict_guard.outer_marker_lines(_diff3()) == [2, 8]
    assert conflict_guard.outer_marker_lines("x\n%s\n" % _CLOSE) == [2]
    assert conflict_guard.outer_marker_lines("Title\n%s\n\nBody\n" % _SPLIT) == []
    assert conflict_guard.outer_marker_lines("%sx\n '%s'\n" % (_OPEN, _CLOSE)) == []
