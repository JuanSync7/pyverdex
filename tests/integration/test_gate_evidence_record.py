"""
title: Integration — the gate's evidence record, written by a real gate run
kind: tests
layer: n/a
summary: A scratch git repository carrying the evidence writer, its siblings, keel's own config/project.json, schema and `test` recipe, and every script named by that copied recipe with its transitive imports, with a conftest that declares `--keel-full-gate` as keel's does, runs a real reduced gate through scripts/gate_evidence.py with real make, pytest and git. Two runs on the same tree exit 0 and write byte-identical records naming HEAD, a clean tree and pytest's own counts, with no absolute path, host or user in them, and leave what git lists unchanged (the writer's rerun_proof). A planted failing test keeps make's real exit code and leaves a red record naming the dirty tree; under `make -i` the exit is 0, as -i asks, and the record is still red (tests-failed). `make -n` runs nothing and writes nothing. The record validates against config/evidence/gate-record.schema.json and each fault twin (missing field, wrong type, extra field, unknown version) is rejected. keel and its template both ignore config/project.json `evidence.dir`; a generated project, which has no template twin, judges its own tree only. docs/guides/deterministic-checks.md's section on the record names the schema's fields and reasons and the verify recipe's goals, read back and held equal to those owners. Every document but an accepted ADR that lists most of verify's goals, as a `+`, comma, `and` or `or` list of make targets in a code line, table row, list item or prose paragraph that names verify, names exactly the Makefile's goals in its order; the reader is shown on each form, and on an example of a few goals and a unit that does not name verify, which it leaves alone. Every quote of verify's recipe line is the Makefile's line word for word, and the `gate_evidence.py` roster row of scripts/README.md and its template twin each carries one.
@covers scripts/gate_evidence.py
"""

import datetime
import getpass
import json
import os
import re
import shutil
import socket
import subprocess
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))
sys.path.insert(0, str(_ROOT / "tests"))

import check_structure as cs  # noqa: E402
import gate_evidence  # noqa: E402
import git_tree  # noqa: E402

import hermetic_git  # noqa: E402
import optional_deps  # noqa: E402
import script_copy  # noqa: E402

pytestmark = pytest.mark.integration

_MANIFEST = json.loads((_ROOT / "config" / "project.json").read_text("utf-8"))
_EVIDENCE = _MANIFEST["evidence"]
# The writer is an entry file; script_copy derives every imported module.
_SCRIPTS = ("gate_evidence.py",)
# A test run under the gate runner carries the outer make's state; a scratch make
# must start from none of it.
_MAKE_INHERITANCE = ("MAKEFLAGS", "MFLAGS", "MAKELEVEL", "MAKEOVERRIDES", "RALPH")

_TEST_OK = """def test_one():
    assert 1 + 1 == 2


def test_two():
    assert "a".upper() == "A"
"""


# keel's `test` recipe runs the selection guard and passes --keel-full-gate, so
# the scratch gate ships the guard and a conftest that declares the option and
# hands it to the guard as tests/conftest.py does; the rest of keel's conftest
# (scratch root, isolation) has no part in a two-test gate.
_CONFTEST = """import os

import pytest

import selection_guard


def pytest_addoption(parser):
    parser.addoption("--keel-full-gate", action="store_true")


def pytest_configure(config):
    if config.getoption("--keel-full-gate") and selection_guard.check_full_gate(
        config.invocation_params.args, os.environ.get("PYTEST_ADDOPTS", "")
    ):
        raise pytest.UsageError("full gate refused a narrowed run")
"""


def _keel_rule(name):
    """keel's own rule for *name*, as makefile text: the line make reads, so the
    scratch gate runs the recipe keel ships, not a retyped copy."""
    text = (_ROOT / "Makefile").read_text("utf-8")
    (rule,) = [r for r in cs.make_target_rules(text) if r.target == name]
    return "%s: %s\n%s\n" % (
        name,
        " ".join(rule.prereqs),
        "".join("\t%s\n" % line for line in rule.recipe),
    )


# The goals the scratch gate runs in place of keel's: one that passes without a
# test report, and keel's real `test` recipe.
_SCRATCH_GOALS = ("ok", "test")


def _keel_verify():
    """keel's `verify` rule and the goals its one `$(MAKE)` line names."""
    text = (_ROOT / "Makefile").read_text("utf-8")
    (rule,) = [r for r in cs.make_target_rules(text) if r.target == "verify"]
    return rule


def _scratch_verify():
    """keel's own verify recipe with its `$(MAKE)` goals swapped for the scratch
    goals, so the scratch gate runs the driver line keel ships."""
    rule = _keel_verify()
    (cmd,) = rule.recipe
    goals, unresolved = cs._recursions(cmd)
    assert goals and not unresolved, (cmd, unresolved)
    tail = " ".join(goals)
    assert cmd.endswith(tail), cmd
    return "verify:\n\t%s%s\n" % (cmd[: -len(tail)], " ".join(_SCRATCH_GOALS))


def _makefile():
    return (
        "PY ?= python3\n"
        "PYTHONPATH ?= src:.\n"
        ".PHONY: verify test check-python ok\n"
        + _scratch_verify()
        + "check-python: ; @true\n"
        "ok: ; @true\n" + _keel_rule("test")
    )


def _env(work):
    env = {k: v for k, v in os.environ.items() if k not in _MAKE_INHERITANCE}
    env.update(hermetic_git.git_env_vars(work))
    return env


def _run(cwd, env, *argv):
    return subprocess.run(
        list(argv),
        cwd=str(cwd),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        universal_newlines=True,
    )


def _build(base):
    """A committed scratch repository holding a reduced gate; (repo, env)."""
    work = base / "work"
    work.mkdir()
    env = _env(work)
    repo = base / "repo"
    (repo / "scripts").mkdir(parents=True)
    makefile = _makefile()
    script_copy.copy_with_imports(
        repo, _ROOT, ["scripts/" + n for n in _SCRIPTS], recipes=[makefile]
    )
    (repo / "config").mkdir()
    shutil.copy(
        str(_ROOT / "config" / "project.json"), str(repo / "config" / "project.json")
    )
    schema = repo / _EVIDENCE["schema"]
    schema.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy(str(_ROOT / _EVIDENCE["schema"]), str(schema))
    (repo / ".gitignore").write_text(
        "%s/\n.pytest_cache/\n__pycache__/\n" % _EVIDENCE["dir"], encoding="utf-8"
    )
    (repo / "Makefile").write_text(makefile, encoding="utf-8")
    (repo / "tests" / "conftest.py").write_text(_CONFTEST, encoding="utf-8")
    (repo / "tests" / "test_ok.py").write_text(_TEST_OK, encoding="utf-8")
    for argv in (("init", "-q"), ("add", "-A"), ("commit", "-q", "-m", "init")):
        out = _run(repo, env, "git", *argv)
        assert out.returncode == 0, out.stdout
    return repo, env


def _verify(repo, env, *flags):
    return _run(repo, env, "make", *flags, "PY=" + sys.executable, "verify")


def _record_path(repo):
    return repo / _EVIDENCE["dir"] / "verify.json"


@pytest.fixture(scope="module")
def gate(tmp_path_factory):
    """The scratch gate run twice on one committed tree."""
    repo, env = _build(tmp_path_factory.mktemp("gate"))
    runs = []
    for _ in range(2):
        out = _verify(repo, env)
        status = _run(repo, env, "git", "status", "--porcelain").stdout
        runs.append((out, _record_path(repo).read_bytes(), status))
    return repo, env, runs


def test_a_real_gate_writes_byte_identical_records_on_a_rerun(gate):
    repo, env, runs = gate
    for out, _data, status in runs:
        assert out.returncode == 0, out.stdout
        assert status == "", status
    (_o1, first, _s1), (_o2, second, _s2) = runs
    assert first and first == second
    text = first.decode("utf-8")
    rec = json.loads(text)
    head = _run(repo, env, "git", "rev-parse", "HEAD").stdout.strip()
    assert rec["result"] == "pass" and rec["reasons"] == [], rec
    assert rec["tests"] == {"passed": 2, "failed": 0, "skipped": 0, "errors": 0}
    assert rec["source"]["commit"] == head
    assert rec["source"]["dirty"] is False
    assert rec["source"]["tree_changed"] is False
    assert [t["name"] for t in rec["targets"]] == list(_SCRATCH_GOALS)
    assert sorted(c[0] for c in cs.CHECKS) == sorted(
        k for k in rec["checks"] if not k.startswith("project:")
    )
    for leak in (str(repo), os.path.realpath(str(repo)), socket.gethostname()):
        assert leak not in text, leak
    assert '"%s"' % getpass.getuser() not in text
    assert text == json.dumps(rec, indent=2, sort_keys=True) + "\n"


def test_evidence_comparison_detects_a_clean_head_move(tmp_path, monkeypatch):
    repo, env = _build(tmp_path)
    for key, value in hermetic_git.git_env_vars(tmp_path / "work").items():
        monkeypatch.setenv(key, value)
    before, source = gate_evidence._source(str(repo))
    assert source["dirty"] is False
    assert gate_evidence._changed(str(repo), before) is False
    out = _run(repo, env, "git", "commit", "--allow-empty", "-qm", "move HEAD")
    assert out.returncode == 0, out.stdout
    after, moved = gate_evidence._source(str(repo))
    assert moved["dirty"] is False
    assert moved["commit"] != source["commit"]
    assert after != before
    assert gate_evidence._changed(str(repo), before) is True


def test_a_planted_failing_test_keeps_the_real_exit_and_writes_a_red_record(
    tmp_path,
):
    repo, env = _build(tmp_path)
    assert _verify(repo, env).returncode == 0
    clean = json.loads(_record_path(repo).read_text("utf-8"))
    (repo / "tests" / "test_bad.py").write_text(
        "def test_bad():\n    assert False\n", encoding="utf-8"
    )
    out = _verify(repo, env)
    # make's own code for a failed recipe, passed through the driver and the
    # outer make unchanged.
    assert out.returncode == 2, out.stdout
    rec = json.loads(_record_path(repo).read_text("utf-8"))
    assert rec["result"] == "fail" and "target-failed" in rec["reasons"], rec
    test = [t for t in rec["targets"] if t["name"] == "test"][0]
    assert test["result"] == "fail" and test["returncode"] == 2
    assert rec["tests"]["failed"] == 1 and rec["tests"]["passed"] == 2
    assert rec["source"]["dirty"] is True
    assert rec["source"]["tree_digest"] != clean["source"]["tree_digest"]


def test_make_i_verify_over_a_failing_test_still_writes_a_red_record(tmp_path):
    """`make -i` ignores every recipe's exit, so the `test` goal exits 0 over a
    failing test and the outer make exits 0 too: make's own semantics, no greener
    than before the record. The record judges pytest's counts, not only the goal's
    exit, so it is red and names the failure."""
    repo, env = _build(tmp_path)
    (repo / "tests" / "test_bad.py").write_text(
        "def test_bad():\n    assert False\n", encoding="utf-8"
    )
    out = _verify(repo, env, "-i")
    assert "(ignored)" in out.stdout, out.stdout
    rec = json.loads(_record_path(repo).read_text("utf-8"))
    assert rec["result"] == "fail", rec
    assert rec["reasons"] == ["tests-failed"], rec
    test = [t for t in rec["targets"] if t["name"] == "test"][0]
    assert test["result"] == "pass" and test["returncode"] == 0, test
    assert rec["tests"]["failed"] == 1, rec


def test_make_n_verify_runs_nothing_and_writes_nothing(tmp_path):
    repo, env = _build(tmp_path)
    out = _verify(repo, env, "-n")
    assert out.returncode == 0, out.stdout
    assert "--junitxml=" in out.stdout, out.stdout
    assert not (repo / _EVIDENCE["dir"]).exists()
    assert not (repo / ".pytest_cache").exists()


def test_the_record_validates_and_each_fault_twin_is_rejected(gate):
    jsonschema = optional_deps.importorskip("jsonschema", extra="dev")
    schema = json.loads((_ROOT / _EVIDENCE["schema"]).read_text("utf-8"))
    validator = jsonschema.Draft202012Validator(schema)
    _repo, _env, runs = gate
    rec = json.loads(runs[0][1].decode("utf-8"))
    validator.validate(rec)

    def twin(edit):
        bad = json.loads(json.dumps(rec))
        edit(bad)
        return bad

    twins = {
        "missing field": twin(lambda r: r.pop("gate")),
        "wrong type": twin(lambda r: r["tests"].__setitem__("passed", "2")),
        "extra field": twin(lambda r: r.__setitem__("host", "box")),
        "unknown version": twin(lambda r: r.__setitem__("schema_version", 2)),
    }
    for name, bad in twins.items():
        with pytest.raises(jsonschema.ValidationError):
            validator.validate(bad)
        assert name


def test_evidence_dir_is_ignored_in_keel_and_its_template(tmp_path):
    """Real git judges each ignore file this checkout ships: its own
    `.gitignore` and, in keel, the template's `.gitignore.jinja` twin. Each is
    judged alone in a fresh scratch repository, because the copier suite runs a
    generated project's tests before that project is a git work tree, and
    because a checkout's own `.git/info/exclude` must not be able to pass it."""
    rel = _EVIDENCE["dir"] + "/verify.json"
    files = [f for f in (".gitignore", ".gitignore.jinja") if (_ROOT / f).exists()]
    assert ".gitignore" in files, "no .gitignore to judge"
    work = tmp_path / "work"
    work.mkdir()
    env = _env(work)
    for name in files:
        proj = tmp_path / name.lstrip(".")
        proj.mkdir()
        shutil.copy(str(_ROOT / name), str(proj / ".gitignore"))
        assert _run(proj, env, "git", "init", "-q").returncode == 0
        assert git_tree.is_ignored(str(proj), rel), (name, rel)


def test_keels_verify_recipe_runs_the_driver_over_the_goals_check_w_reads():
    """The goals moved from prerequisites into the driver's `$(MAKE)` line, so a
    failing goal still lets the driver write a red record; check_W reads that
    line, so the label closure is the same as before."""
    rule = _keel_verify()
    assert rule.prereqs == [], rule.prereqs
    (cmd,) = rule.recipe
    assert cmd.startswith("$(PY) scripts/gate_evidence.py --gate $@ -- $(MAKE) "), cmd
    goals, unresolved = cs._recursions(cmd)
    assert goals == [
        "preflight",
        "check-all",
        "secret-scan",
        "lint",
        "typecheck",
        "test",
        "trace",
        "eval",
        "test-fe",
        "test-sh",
    ], goals
    assert unresolved == [], unresolved
    assert rule.recursions == goals, rule.recursions
    assert cs.target_effects(str(_ROOT))[0]["verify"] == (("local",), None)
    (test_rule,) = [
        r
        for r in cs.make_target_rules((_ROOT / "Makefile").read_text("utf-8"))
        if r.target == "test"
    ]
    assert any("$(JUNIT_XML)" in line for line in test_rule.recipe), test_rule.recipe


# What a document's goal list is made of. A list item is one make target, bare or
# backticked (`make lint` too); a separator is `+`, a comma, `and` or `or`, so the
# `+`-joined code comment, a table cell's comma list and a prose sentence read
# the same way. A target name that is also an English word ("test", "lint") is
# only an item beside a separator, so a sentence names a list only where it
# joins two targets.
_LIST_SEP = r"(?:\s*\+\s*|\s*,\s*(?:(?:and|or)\s+)?|\s+(?:and|or)\s+)"
# A unit of text names verify when it says `make verify`, `` `verify` `` or
# verify's recipe or goals; only a list in such a unit is a claim about verify.
_NAMES_VERIFY = re.compile(r"make verify\b|`verify`|\bverify(?:'s)? (?:recipe|goals)\b")
# A quote of verify's recipe line: one backticked span that runs the driver
# over `$(MAKE)` goals; it must be the Makefile's line, word for word.
_RECIPE_QUOTE = re.compile(r"`([^`]*scripts/gate_evidence\.py[^`]*\$\(MAKE\)[^`]*)`")
_FENCE = "```"


def _make_targets():
    """Every plain target keel's Makefile defines (no pattern or variable rule)."""
    text = (_ROOT / "Makefile").read_text("utf-8")
    return sorted(
        {
            r.target
            for r in cs.make_target_rules(text)
            if re.fullmatch(r"[\w-]+", r.target)
        }
    )


def _text_units(text):
    """Yield `(line, text)` for each unit a list cannot cross: a table row, a line
    of a fenced block, a list item, or a prose paragraph joined across its line
    breaks and numbered by its first line. Blank lines, fences, rows and item
    markers end a paragraph."""
    para, start, fenced = [], 0, False
    for number, raw in enumerate(text.split("\n"), 1):
        line = raw.strip()
        item = bool(re.match(r"(?:[-*]|\d+\.)\s", line))
        ends = fenced or item or not line or line.startswith((_FENCE, "|"))
        if ends and para:
            yield start, " ".join(para)
            para = []
        if line.startswith(_FENCE):
            fenced = not fenced
        elif line and (fenced or line.startswith("|")):
            yield number, line
        elif line:
            if not para:
                start = number
            para.append(line)
    if para:
        yield start, " ".join(para)


# The form a list takes right after `make verify (` or `make verify #`: its place
# says it is verify's list, so it is judged at any length and any `+`-joined word
# is an item, a renamed goal or a tool name included (the a7f6760 reader's form).
_ANCHORED_LIST = re.compile(
    r"make verify`?[ \t]*(?:\(|#)\s*(`?[\w-]+`?(?:\s*\+\s*`?[\w-]+`?)+)"
)


def _verify_goal_lists(text, targets, goals):
    """Yield `(line, named)` for each list of make targets in `text` that sits in
    a unit naming verify and claims to be verify's list. A list right after
    `make verify (` or `make verify #` claims it by its place, at any length.
    Elsewhere a list claims it by naming more than half of verify's goals, so a
    stale one, missing a goal or two, is still read, while an example of a few
    (`such as a, b or c`) is not. A backticked word is an item whether or not a
    target has its name, so a list carrying a renamed goal is read whole; a bare
    word is an item only when it names a target, so English prose is not a
    list."""
    names = "|".join(re.escape(t) for t in sorted(targets, key=len, reverse=True))
    item = r"(?:`(?:make )?[\w-]+`|(?<![\w`/.-])(?:%s)(?![\w`/-]))" % names
    run = re.compile(r"%s(?:%s%s)+" % (item, _LIST_SEP, item))
    for line, unit in _text_units(text):
        if not _NAMES_VERIFY.search(unit):
            continue
        anchored = []
        for m in _ANCHORED_LIST.finditer(unit):
            anchored.append(m.span(1))
            yield line, [n.strip("`") for n in re.split(r"\s*\+\s*", m.group(1))]
        for m in run.finditer(unit):
            if any(a < m.end() and m.start() < b for a, b in anchored):
                continue
            named = [
                n.strip("`").replace("make ", "", 1)
                for n in re.findall(item, m.group(0))
            ]
            if 2 * len(set(named) & set(goals)) > len(goals):
                yield line, named


def _frozen_record(frontmatter):
    """Whether a document is a decided ADR, whose text records a past recipe."""
    return frontmatter.get("kind") == "adr" and frontmatter.get("status") in {
        "accepted",
        "superseded",
        "deprecated",
    }


def _documents():
    """Yield `(path, text)` for each document a goal list can sit in, walked as
    check_structure walks the tree, not listed by git: a generated project runs
    this suite before it has a repository. A decided ADR (accepted, superseded
    or deprecated) is left out: its decision text is never edited
    (docs/guides/doc-style.md §8), so a goal list in it records the recipe on
    the day it was decided. A proposed ADR is still read."""
    for dirpath, _dirs, files in sorted(cs.walk(str(_ROOT))):
        for name in sorted(files):
            if not name.endswith((".md", ".md.jinja")):
                continue
            path = Path(dirpath) / name
            if _frozen_record(cs.parse_frontmatter(str(path)) or {}):
                continue
            yield path, path.read_text("utf-8")


def test_every_document_that_spells_the_verify_goals_spells_the_makefiles():
    """CMP-4.S5 added `test-fe` to verify while CONVENTIONS.md and two guides
    still listed four goals, and KEEL-SHELL-1 added `test-sh` while the
    dev-loops full-gate row, a comma list no `+` reader saw, kept eight. Every
    list of make targets that sits in a table row, a code line, a list item or
    a prose paragraph naming verify, and either follows `make verify (` or
    `make verify #` or names most of verify's goals, must name exactly the
    goals keel's recipe runs, in its order; every quote of the recipe line must
    be the Makefile's line."""
    recipe = _keel_verify().recipe[0]
    goals, _unresolved = cs._recursions(recipe)
    targets = _make_targets()
    seen, quotes, stale = 0, 0, []
    for path, text in _documents():
        where = path.relative_to(_ROOT)
        for line, named in _verify_goal_lists(text, targets, goals):
            seen += 1
            if named != goals:
                stale.append("%s:%d lists %s" % (where, line, named))
        for m in _RECIPE_QUOTE.finditer(text):
            quotes += 1
            if " ".join(m.group(1).split()) != recipe:
                line = text.count("\n", 0, m.start()) + 1
                stale.append("%s:%d quotes %r" % (where, line, m.group(1)))
    assert seen, "no document spells verify's goals: the reader matches nothing"
    assert quotes, "no document quotes verify's recipe line: the reader matches nothing"
    assert stale == [], "verify runs %r, but\n%s" % (recipe, "\n".join(stale))


_GOALS = ["check-all", "lint", "test", "trace", "eval"]
_TARGETS = _GOALS + ["fmt", "secrets-install"]


@pytest.mark.parametrize(
    "text, expected",
    [
        ("make verify   # check-all + lint + test + trace + eval", [(1, _GOALS)]),
        ("make verify   # check-all + lint + test + trace", [(1, _GOALS[:4])]),
        ("make verify (check-all + lint + test + trace + eval)", [(1, _GOALS)]),
        (
            "| Full gate | `make verify` | `check-all`, `lint`, `test` and `trace` |",
            [(1, _GOALS[:4])],
        ),
        (
            "intro\n\nThe `verify` recipe runs each goal (`check-all`,\n"
            "`lint`, `test`, `trace` or `eval`) in order.",
            [(3, _GOALS)],
        ),
        (
            "- `make verify` runs `make check-all`, `make lint` and `make test`.",
            [(1, _GOALS[:3])],
        ),
        ("A goal such as `trace` or `eval` reports no counts to `make verify`.", []),
        ("CI runs `check-all`, `lint`, `test` and `trace` as separate steps.", []),
        ("`make verify` runs\n\n`check-all`, `lint`, `test` and `trace`.", []),
        ("`make verify`\n```\ncheck-all, lint, test, trace\n```", []),
        ("make verify: lint, types and tests, then fmt and secrets-install.", []),
        ("Run make verify (lint + test) first.", [(1, ["lint", "test"])]),
        ("make verify   # check-all + lint", [(1, ["check-all", "lint"])]),
        (
            "make verify   # check-all + pytest + lint + test + trace + eval",
            [(1, ["check-all", "pytest", "lint", "test", "trace", "eval"])],
        ),
        (
            "| Full gate | `make verify` | `check-all`, `pytest`, `lint` and `test` |",
            [(1, ["check-all", "pytest", "lint", "test"])],
        ),
    ],
    ids=[
        "plus-comment",
        "stale-plus-comment",
        "bare-in-parentheses",
        "table-row",
        "prose-across-lines",
        "list-item-make-prefixed",
        "an-example-of-a-few",
        "a-paragraph-not-naming-verify",
        "a-list-past-a-blank-line",
        "a-fenced-line-not-naming-verify",
        "english-words-not-a-list",
        "a-short-list-in-verifys-parentheses",
        "a-short-list-in-verifys-comment",
        "a-comment-list-with-a-word-no-target-is",
        "a-backticked-list-with-a-word-no-target-is",
    ],
)
def test_the_goal_list_reader_reads_a_list_in_any_form_beside_verify(text, expected):
    """The reader the drift test relies on: a `+`, comma, `and` or `or` list
    reads the same in a code line, a table row, a list item and a paragraph
    across a line break, and a stale list (one goal short) is still read; a
    list in verify's parentheses or comment is read at any length, and a list
    carrying a word no target has is read whole; an example of a few goals, a
    list in a unit that does not name verify, and English words that share a
    target's name are not."""
    assert list(_verify_goal_lists(text, _TARGETS, _GOALS)) == expected


@pytest.mark.parametrize(
    "frontmatter, frozen",
    [
        ({"kind": "adr", "status": "accepted"}, True),
        ({"kind": "adr", "status": "superseded"}, True),
        ({"kind": "adr", "status": "deprecated"}, True),
        ({"kind": "adr", "status": "proposed"}, False),
        ({"kind": "adr", "status": "draft"}, False),
        ({"kind": "adr", "status": "template"}, False),
        ({"kind": "design", "status": "accepted"}, False),
        ({"kind": "guide", "status": "stable"}, False),
    ],
    ids=lambda v: v if isinstance(v, bool) else "%(kind)s-%(status)s" % v,
)
def test_only_a_decided_adr_is_left_out_of_the_goal_list_check(frontmatter, frozen):
    """An ADR's decision text is never edited once accepted
    (docs/guides/doc-style.md §8), and a superseded or deprecated one was
    retired, not rewritten, so their goal lists and recipe quotes record a past
    recipe. A proposed or draft ADR is still being written and is held to the
    Makefile like every other document."""
    assert _frozen_record(frontmatter) is frozen


def test_the_evidence_writers_roster_row_quotes_verifys_recipe_line():
    """The `gate_evidence.py` row of scripts/README.md and its template twin
    quotes verify's recipe line, which named seven goals after `secret-scan`
    and `test-sh` joined it; each row must quote the Makefile's line, so it
    names every goal. A generated project has no twin and judges its own."""
    recipe = _keel_verify().recipe[0]
    judged = []
    for name in ("scripts/README.md", "scripts/README.md.jinja"):
        path = _ROOT / name
        if not path.is_file():
            continue
        rows = [
            r
            for r in path.read_text("utf-8").splitlines()
            if r.startswith("| `gate_evidence.py` |")
        ]
        assert len(rows) == 1, "%s: %d gate_evidence.py rows" % (name, len(rows))
        quoted = [" ".join(q.split()) for q in _RECIPE_QUOTE.findall(rows[0])]
        assert quoted == [recipe], "%s: the row quotes %s" % (name, quoted)
        judged.append(name)
    assert "scripts/README.md" in judged, judged


def _goal(name, counts):
    return {"name": name, "result": "pass", "returncode": 0, "tests": counts}


def test_a_goal_without_a_report_adds_no_counts_and_no_red():
    """`make verify` runs the frontend suites as their own goal, which writes no
    junit report, so its `tests` is null. That null adds nothing to the counts
    and is not by itself `no-test-report` while pytest's goal reported; with
    pytest's report missing the record is still red. A change that read a null
    as zeros would turn that red reason into `zero-tests` and fail here."""
    counts = {"passed": 5, "failed": 0, "skipped": 1, "errors": 0}
    targets = [_goal("test", counts), _goal("test-fe", None)]
    tests = gate_evidence._sum_counts(targets)
    assert tests == counts, tests
    assert gate_evidence.overall(
        targets, tests, tree_changed=False, checks_ok=True
    ) == ("pass", [])

    targets = [_goal("test", None), _goal("test-fe", None)]
    tests = gate_evidence._sum_counts(targets)
    assert tests is None, tests
    assert gate_evidence.overall(
        targets, tests, tree_changed=False, checks_ok=True
    ) == (
        "fail",
        ["no-test-report"],
    )


# A writer that crashes, planted into the scratch copy: the check pass inside the
# driver raising, and the renderer itself raising. Each must leave the gate red and
# replace the green record a clean run left.
_CRASHES = {
    "checks": (
        "check_structure.py",
        "\n\ndef run_checks(root):\n    raise RuntimeError('planted')\n",
        "checks-unavailable",
    ),
    "writer": (
        "gate_evidence.py",
        "\n\ndef render(record):\n    raise RuntimeError('planted')\n",
        "writer-error",
    ),
}


@pytest.mark.parametrize("where", sorted(_CRASHES))
def test_a_crashing_writer_keeps_the_gate_red_and_replaces_the_green_record(
    tmp_path, where
):
    repo, env = _build(tmp_path)
    assert _verify(repo, env).returncode == 0
    green = json.loads(_record_path(repo).read_text("utf-8"))
    assert green["result"] == "pass", green
    script, plant, reason = _CRASHES[where]
    path = repo / "scripts" / script
    text = path.read_text("utf-8")
    main_guard = 'if __name__ == "__main__":'
    if main_guard in text:
        head, tail = text.rsplit(main_guard, 1)
        text = head + plant.lstrip("\n") + "\n\n" + main_guard + tail
    else:
        text += plant
    path.write_text(text, encoding="utf-8")
    out = _verify(repo, env)
    # The driver exits RED_RECORD (every goal passed, the evidence is red); make reports
    # its failed recipe as 2. Never 0.
    assert out.returncode == 2, out.stdout
    assert "planted" in out.stdout, out.stdout
    rec = json.loads(_record_path(repo).read_text("utf-8"))
    assert rec["result"] == "fail" and reason in rec["reasons"], rec


def test_the_test_policy_variable_reaches_the_goal_through_the_driver(tmp_path):
    """tests/optional_deps.py turns a skip into a failure when its variable names
    the surface. The driver hands each goal the allowlisted environment, so the
    variable must be on the allowlist, or `make verify` would quietly skip what
    the caller declared required: a gate greener than the caller asked for."""
    repo, env = _build(tmp_path)
    name = optional_deps.ENV_VAR
    (repo / "tests" / "test_policy.py").write_text(
        "import os\n\n\ndef test_policy():\n"
        "    assert os.environ.get(%r) == 'dev'\n" % name,
        encoding="utf-8",
    )
    env = dict(env)
    env[name] = "dev"
    out = _verify(repo, env)
    assert out.returncode == 0, out.stdout
    rec = json.loads(_record_path(repo).read_text("utf-8"))
    assert rec["tests"]["passed"] == 3, rec


# --- a record path through a symlink ------------------------------------------


def _listing(path):
    return sorted(
        (str(p.relative_to(path)), p.read_bytes() if p.is_file() else None)
        for p in path.rglob("*")
    )


@pytest.mark.parametrize("where", ["outside-the-tree", "inside-the-tree"])
def test_a_real_gate_refuses_an_evidence_dir_that_is_a_symlink(tmp_path, where):
    """`evidence.dir` is checked as text and against git's ignore rule, and a
    symlink there points the record and the report a goal's stale copy is
    deleted from at a directory neither looked at. The real driver, started by
    the real recipe, writes and removes nothing and no goal runs."""
    repo, env = _build(tmp_path)
    target = tmp_path / "elsewhere" if where == "outside-the-tree" else repo / "kept"
    (target / "junit").mkdir(parents=True)
    (target / "verify.json").write_text('{"result": "pass"}\n', encoding="utf-8")
    (target / "junit" / "test.xml").write_text("<stale/>\n", encoding="utf-8")
    before = _listing(target)
    (repo / _EVIDENCE["dir"]).symlink_to(target, target_is_directory=True)
    out = _verify(repo, env)
    assert out.returncode != 0, out.stdout
    assert "evidence.dir" in out.stdout and "symlink" in out.stdout, out.stdout
    assert "refused before any goal ran" in out.stdout, out.stdout
    assert "passed" not in out.stdout, out.stdout
    assert _listing(target) == before
    assert (repo / _EVIDENCE["dir"]).is_symlink()
    assert not (repo / ".pytest_cache").exists()


# --- one date for every goal of a run -----------------------------------------

_RUN_DATE = _EVIDENCE.get("run_date", {})
_DAY = datetime.timedelta(days=1)

# A goal's test writes the date it was handed where the run leaves it: pytest's
# own environment is the last link of driver -> make -> recipe -> pytest.
_TEST_SEES_THE_DATE = """import os


def test_the_run_date_reached_this_goal():
    with open("seen-run-date.txt", "w") as fh:
        fh.write(os.environ.get(%r, "<unset>"))
"""


def _date_gate(base):
    assert _RUN_DATE, "config/project.json has no evidence.run_date"
    repo, env = _build(base)
    (repo / "tests" / "test_date.py").write_text(
        _TEST_SEES_THE_DATE % _RUN_DATE["env"], encoding="utf-8"
    )
    with (repo / ".gitignore").open("a", encoding="utf-8") as fh:
        fh.write("seen-run-date.txt\n")
    for argv in (("add", "-A"), ("commit", "-q", "-m", "date")):
        assert _run(repo, env, "git", *argv).returncode == 0
    env = dict(env)
    env.pop(_RUN_DATE["env"], None)
    return repo, env


def test_every_goal_of_a_run_is_handed_the_date_the_driver_read(tmp_path):
    repo, env = _date_gate(tmp_path)
    seen = repo / "seen-run-date.txt"
    for _attempt in range(2):
        before = datetime.date.today()
        out = _verify(repo, env)
        if datetime.date.today() == before:
            break
    assert out.returncode == 0, out.stdout
    assert seen.read_text("utf-8") == before.isoformat()
    # A run started inside an outer run keeps the outer run's date: it began
    # yesterday and is still going.
    outer = (datetime.date.today() - _DAY * _RUN_DATE["max_age_days"]).isoformat()
    out = _verify(repo, dict(env, **{_RUN_DATE["env"]: outer}))
    assert out.returncode == 0, out.stdout
    assert seen.read_text("utf-8") == outer


@pytest.mark.parametrize(
    "supplied",
    ["too-old", "tomorrow", "not-a-date", ""],
)
def test_a_real_gate_refuses_a_supplied_date_before_any_goal(tmp_path, supplied):
    """The bound is config's, so the oldest refused date is computed from it; a
    day of slack either side keeps the case true if the clock passes midnight
    between this line and the driver's read."""
    repo, env = _date_gate(tmp_path)
    today = datetime.date.today()
    value = {
        "too-old": (today - _DAY * (_RUN_DATE["max_age_days"] + 2)).isoformat(),
        "tomorrow": (today + _DAY * 2).isoformat(),
    }.get(supplied, supplied)
    out = _verify(repo, dict(env, **{_RUN_DATE["env"]: value}))
    assert out.returncode != 0, out.stdout
    assert "refused before any goal ran" in out.stdout, out.stdout
    assert _RUN_DATE["env"] in out.stdout, out.stdout
    assert not (repo / "seen-run-date.txt").exists()
    assert not (repo / _EVIDENCE["dir"]).exists()


# --- the guide's section on the record, held equal to the files that own it ----

_GUIDE = _ROOT / "docs" / "guides" / "deterministic-checks.md"
_SECTION = "## The gate's evidence record"


def _guide_section():
    text = _GUIDE.read_text("utf-8")
    assert _SECTION in text, "%s lost its section %r" % (_GUIDE.name, _SECTION)
    body = text.split(_SECTION, 1)[1]
    return re.split(r"(?m)^## ", body, maxsplit=1)[0]


def _table_rows(section):
    """{first-cell text: second-cell text} for each body row of the field table."""
    rows = {}
    for line in section.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if line.startswith("|") and len(cells) == 2 and "`" in cells[0]:
            rows[cells[0]] = cells[1]
    return rows


def _ticked(text):
    return re.findall(r"`([^`]+)`", text)


def test_the_guide_names_the_record_as_the_schema_and_the_makefile_define_it():
    """docs/guides/deterministic-checks.md describes the record's fields, its
    closed reasons vocabulary and the goals `make verify` runs. The schema owns
    the first two and keel's verify recipe the third, so each copy in the guide
    is read back and held equal to its owner: a rename in either one fails here
    until the guide follows."""
    schema = json.loads((_ROOT / _EVIDENCE["schema"]).read_text("utf-8"))
    section = _guide_section()
    rows = _table_rows(section)
    fields = sorted(f for cell in rows for f in _ticked(cell))
    assert fields == sorted(schema["properties"]), fields
    (reasons_row,) = [v for k, v in rows.items() if "`reasons`" in k]
    assert "closed vocabulary:" in reasons_row, reasons_row
    named = _ticked(reasons_row.split("closed vocabulary:", 1)[1])
    assert sorted(named) == sorted(schema["$defs"]["reason"]["enum"]), named
    for key, owner in (
        ("`source`", schema["properties"]["source"]["properties"]),
        ("`tests`", schema["$defs"]["counts"]["properties"]),
    ):
        missing = sorted(set(owner) - set(_ticked(rows[key])))
        assert not missing, (key, missing)
    target_results = schema["$defs"]["target"]["properties"]["result"]["enum"]
    missing = sorted(set(target_results) - set(_ticked(rows["`targets`"])))
    assert not missing, missing
    goals = re.search(r"runs each goal \(([^)]*)\)", section)
    assert goals, "the guide no longer lists the goals verify runs"
    (cmd,) = _keel_verify().recipe
    assert _ticked(goals.group(1)) == cs._recursions(cmd)[0], goals.group(1)
