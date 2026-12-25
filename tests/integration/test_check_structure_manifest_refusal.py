"""
title: Integration — a manifest the loader refuses fails `make check` with one finding
kind: tests
layer: n/a
summary: scripts/check_structure.py reads config/project.json through scripts/config_loader.py, so a key written twice, a merge-conflict hunk, bytes that are not UTF-8, an empty file and a top level that is not an object each give exactly one error that names the file and the fault, and run_checks returns that finding; the CLI refuses either project or practices input with one stderr line and exit 14 (2 for a hunk). Practices sections fully match [0-9]{1,4} and section faults exit CONFIG without exposing an @ payload; malformed source proof sections stay one FAILED finding. Repeated runs reset section and loader-refusal provenance. Section cases take a baseline only when they compare findings or exit status against it. Before this the last duplicate value won in silence (exit 0) and a hunk at line 1 broke every check into dozens of findings. The registry config/practices.json is read the same way. A case that reads the gate's findings takes them on its own copy before its plant and counts only those the gate adds after it (a multiset difference), and the source-proof case counts its copy's errors before its plant and expects one more after it, so a finding the same copy reported before the plant is not counted as the plant's; a tree whose own config/project.json or config/practices.json is refused, or whose registry has a section fault of its own, still fails cases here, because they plant into those two files. test_the_populated_tree_starts_clean stays absolute. A walk over zero planted faults is a failure.
"""

import collections
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))
sys.path.insert(0, str(_ROOT / "tests" / "integration"))

import changed_cache  # noqa: E402
import check_structure as cs  # noqa: E402
from child_env import build_child_env  # noqa: E402
from test_scratch_root_gate import child_timeout  # noqa: E402

pytestmark = pytest.mark.integration

_OPEN, _SPLIT, _CLOSE = "<" * 7, "=" * 7, ">" * 7

# fault -> (bytes written to config/project.json, what the one finding says)
_FAULTS = {
    "a key written twice": (b'{"zz": 1, "zz": 2}', "appears twice"),
    "a nested key written twice": (b'{"a": {"zz": 1, "zz": 2}}', "appears twice"),
    "a merge-conflict hunk": (
        ("%s ours\n{}\n%s\n{}\n%s theirs\n" % (_OPEN, _SPLIT, _CLOSE)).encode(),
        "merge-conflict hunk at line 1",
    ),
    "bytes that are not UTF-8": (b'{"a": "\xff"}', "not UTF-8"),
    "a UTF-8 BOM": (b"\xef\xbb\xbf{}", "cannot be read as JSON"),
    "NaN": (b'{"a": NaN}', "cannot be read as JSON"),
    "null": (b"null", "top level"),
    "an empty file": (b"", "cannot be read as JSON"),
    "a top level that is not an object": (b"[]", "top level"),
    "permission denied": (None, "cannot be read ("),
}


def _copy_tree(destination):
    """Copy the checkout to `destination` as a clean git work tree and return it.

    Two halves, each with its own job. The copy leaves out every directory the
    one reader returns for the real checkout (`left_out_trees`), so a vendored
    tree or a build output is not copied into every test's temporary tree and
    the copy holds what a fresh clone holds. The copy is then made a git work
    tree with nothing staged: the reader honours a declared `excluded_trees`
    entry only inside one, the copy brings `.gitignore` and so git ignores the
    declared path, and it tracks nothing, so the entry is accepted. A rule that
    ignores a tree only outside the committed files (`.git/info/exclude`) is
    refused in the copy, as in a fresh clone.
    """
    left_out = set(changed_cache.left_out_trees(str(_ROOT)).dirs)
    names = shutil.ignore_patterns(*cs.IGNORE_DIRS, ".codex-review")

    def ignore(directory, entries):
        skipped = set(names(directory, entries))
        skipped.update(
            entry for entry in entries if os.path.join(directory, entry) in left_out
        )
        return skipped

    copy = Path(shutil.copytree(_ROOT, destination, symlinks=True, ignore=ignore))
    subprocess.run(
        ["git", "init", "--quiet"],
        cwd=copy,
        env=build_child_env(),
        check=True,
        capture_output=True,
        timeout=child_timeout(),
    )
    return copy


@pytest.fixture
def populated_tree(tmp_path):
    """Keep the real owned documents, twins and rosters that expose fallbacks."""
    return _copy_tree(tmp_path / "repo")


def _errors(root):
    """Return the gate's error messages for `root`, as it reports them.

    The checks a project declares in `structure.project_checks` are not run.
    """
    return [
        m
        for _letter, tier, m in cs.run_checks(str(root), project_checks=False)
        if tier == "error"
    ]


def _new_findings(found, baseline):
    """Return the findings in `found` that `baseline` does not account for.

    `baseline` is what the same copy reported before the plant. A multiset
    difference in `found`'s order: a finding that appears twice where the
    baseline has it once counts once. A baseline finding missing
    from `found` is not reported, because a refused manifest can make the gate
    drop one.
    """
    unspent = collections.Counter(baseline)
    new = []
    for finding in found:
        if unspent[finding] > 0:
            unspent[finding] -= 1
        else:
            new.append(finding)
    return new


def test_both_new_findings_are_returned():
    assert _new_findings(["a", "b"], []) == ["a", "b"]


def test_a_refusal_found_twice_over_a_baseline_of_one_is_one_new_finding():
    assert _new_findings(["r", "x", "r"], ["r", "x"]) == ["r"]


def test_nothing_new_is_empty():
    assert _new_findings(["x", "y"], ["y", "x"]) == []


def test_a_baseline_finding_missing_from_found_is_not_new():
    assert _new_findings(["r"], ["x", "y"]) == ["r"]


def test_a_tree_with_an_error_of_its_own_still_shows_one_refusal(populated_tree):
    """The class: the plant is judged against the copy's own errors, not zero."""
    before = _errors(populated_tree)
    # A package whose __init__.py cannot be read: the gate reports an error the
    # copy did not have, so the plant below is judged against a non-empty list.
    package = populated_tree / "src" / "zz_own"
    package.mkdir()
    (package / "module.py").write_text("")
    (package / "__init__.py").symlink_to(package / "absent.py")
    own = _errors(populated_tree)
    added = _new_findings(own, before)
    init_findings = [f for f in added if "src/zz_own/__init__.py:" in f]
    assert len(init_findings) == 1, added
    assert "is a dangling symlink" in init_findings[0], init_findings
    path = populated_tree / "config" / "project.json"
    path.write_bytes(b'{"zz": 1, "zz": 2}')
    new = _new_findings(_errors(populated_tree), own)
    assert len(new) == 1, new
    assert "config/project.json" in new[0] and "appears twice" in new[0], new


def test_the_table_plants_a_fault():
    assert len(_FAULTS) > 0
    assert _SECTIONS


def test_the_populated_tree_starts_clean(populated_tree):
    assert _errors(populated_tree) == [], (
        "these are this tree's own structure errors; scripts/check_structure.py "
        "(make check) reports them. The cases in this file that read the gate's "
        "findings count only what a plant adds over the same copy, so an error "
        "listed here does not fail them unless it sits in config/project.json "
        "or config/practices.json, which they plant into."
    )


@pytest.mark.parametrize("filename", cs.JSON_CONFIGS)
def test_a_config_directory_in_a_populated_tree_is_one_refusal(
    populated_tree, filename
):
    before = _errors(populated_tree)
    path = populated_tree / filename
    path.unlink()
    path.mkdir()
    found = _new_findings(_errors(populated_tree), before)
    assert len(found) == 1, found
    assert filename in found[0], found
    assert "cannot be read (" in found[0], found


@pytest.mark.parametrize("filename", cs.JSON_CONFIGS)
@pytest.mark.parametrize("fault", sorted(_FAULTS))
def test_a_manifest_the_loader_refuses_is_one_finding_naming_the_file(
    populated_tree, fault, filename
):
    before = _errors(populated_tree)
    body, says = _FAULTS[fault]
    path = populated_tree / filename
    mode = path.stat().st_mode
    if body is None:
        if not hasattr(os, "geteuid") or os.geteuid() == 0:
            pytest.skip(
                "chmod 000 cannot prove permission denial on this platform/user"
            )
        try:
            path.chmod(0)
        except (OSError, NotImplementedError) as exc:
            pytest.skip("chmod 000 is unavailable: %s" % exc)
        try:
            path.read_bytes()
        except PermissionError as exc:
            assert exc.filename == str(path)
        else:
            path.chmod(mode)
            pytest.skip("this filesystem permits reading after chmod 000")
    else:
        path.write_bytes(body)
    try:
        found = _new_findings(_errors(populated_tree), before)
    finally:
        path.chmod(mode)
    assert len(found) == 1, found
    assert filename in found[0], found
    assert says in found[0], found


def test_a_key_written_twice_in_the_manifest_fails_check(populated_tree):
    root = populated_tree
    own = (_ROOT / "config" / "project.json").read_text(encoding="utf-8")
    assert own.rstrip().endswith("}")
    (root / "config" / "project.json").write_text(
        own.rstrip()[:-1].rstrip() + ',\n  "zz": 1,\n  "zz": 2\n}\n', encoding="utf-8"
    )
    done = subprocess.run(
        [
            sys.executable,
            "-B",
            str(_ROOT / "scripts" / "check_structure.py"),
            "--root",
            str(root),
        ],
        capture_output=True,
        text=True,
        env=build_child_env(),
        timeout=child_timeout(),
    )
    assert done.returncode == 14, done.stdout + done.stderr
    assert "appears twice" in done.stderr, done.stderr
    assert len(done.stderr.splitlines()) == 1
    assert done.stdout == ""


@pytest.mark.parametrize("filename", cs.JSON_CONFIGS)
@pytest.mark.parametrize(
    "fault, expected", [("a key written twice", 14), ("a merge-conflict hunk", 2)]
)
def test_main_refuses_either_config_with_the_named_exit(
    populated_tree, capsys, filename, fault, expected
):
    body, says = _FAULTS[fault]
    (populated_tree / filename).write_bytes(body)
    assert cs.main(["--root", str(populated_tree)]) == expected
    out, err = capsys.readouterr()
    assert out == "" and filename in err and says in err, (out, err)
    assert "Traceback" not in err and len(err.splitlines()) == 1, err


_SECTIONS = [
    (i, j)
    for i, entry in enumerate(
        json.loads((_ROOT / "config/practices.json").read_text())["practices"]
    )
    for j, ref in enumerate(entry["enforced_by"])
    if " §" in ref
]


def _plant_section_fault(populated_tree, position):
    path = populated_tree / "config/practices.json"
    registry = json.loads(path.read_text())
    i, j = position
    registry["practices"][i]["enforced_by"][j] += "@private-payload"
    path.write_text(json.dumps(registry))


@pytest.mark.parametrize("position", _SECTIONS)
def test_each_practice_section_fault_remains_one_redacted_finding(
    populated_tree, position
):
    """Control: the base already reports these faults without a traceback."""
    before = _errors(populated_tree)
    _plant_section_fault(populated_tree, position)
    found = _new_findings(_errors(populated_tree), before)
    assert len(found) == 1 and "section" in found[0], found
    assert "private-payload" not in found[0]


@pytest.mark.parametrize("position", _SECTIONS)
def test_each_practice_section_fault_is_config_without_payload(
    populated_tree, capsys, position
):
    _plant_section_fault(populated_tree, position)
    assert cs.main(["--root", str(populated_tree)]) == 14
    i, j = position
    assert set(cs._PRACTICE_SECTION_FAULTS) == {("config/practices.json", i, j)}
    out, err = capsys.readouterr()
    assert "config/practices.json" in err and "private-payload" not in out + err
    assert "Traceback" not in out + err


@pytest.mark.parametrize(
    "section, expected", [("x", 14), ("0_3", 14), ("٣", 14), ("9999", 1), ("3", 0)]
)
def test_an_existing_adr_section_uses_the_grammar(
    populated_tree, capsys, section, expected
):
    if not expected:
        before = _errors(populated_tree)
        exit_before = cs.main(["--root", str(populated_tree)])
        capsys.readouterr()
    path = populated_tree / "config/practices.json"
    registry = json.loads(path.read_text())
    adr = next((populated_tree / "docs/adr/keel").glob("*.md"))
    adr.write_text(adr.read_text() + "\n## 3. Section\n")
    relative = adr.relative_to(populated_tree).as_posix()
    with (populated_tree / "AGENTS.md").open("a") as rules:
        rules.write("\nRead `" + relative + "`.\n")
    registry["practices"].append(
        {
            "id": "section-control",
            "enforced_by": ["doc:" + relative + " \u00a7" + section],
        }
    )
    path.write_text(json.dumps(registry))
    if not expected:
        # A valid section adds nothing, so the gate answers as it did before.
        expected = exit_before
        assert _new_findings(_errors(populated_tree), before) == []
    assert cs.main(["--root", str(populated_tree)]) == expected
    out, err = capsys.readouterr()
    assert "Traceback" not in out + err
    if expected and section != "3":
        assert "config/practices.json" in out + err


@pytest.mark.parametrize("shell", [False, True])
def test_source_proof_section_fault_stays_failure(
    populated_tree, capsys, monkeypatch, shell
):
    fields = "title: T\nsummary: S\neffect: writes\nrerun: fixed-point\nrerun_proof: doc:docs/guides/idempotency.md \u00a7x\n"
    source = (
        "#!/bin/sh\n" + "".join("# " + line + "\n" for line in fields.splitlines())
        if shell
        else '"""\n' + fields + '"""\nopen(p, "w")\n'
    )
    path = populated_tree / "scripts" / ("proof.sh" if shell else "proof.py")
    monkeypatch.setattr(cs, "CHECKS", (("V", cs.check_V),))
    # Count arithmetic is right here and nowhere else: the plant is a new script,
    # so it adds one finding and refuses no manifest that could drop another.
    # Counted as main counts, project checks included.
    before = sum(
        1 for _letter, tier, _m in cs.run_checks(str(populated_tree)) if tier == "error"
    )
    path.write_text(source)
    assert cs.main(["--root", str(populated_tree)]) == 1
    out, err = capsys.readouterr()
    assert "rerun_proof" in out and "Traceback" not in out + err
    assert "%d error(s)" % (before + 1) in out, out


@pytest.mark.parametrize("fault", ["section", "duplicate", "conflict"])
def test_run_checks_resets_section_and_refusal_provenance(
    populated_tree, capsys, fault
):
    before = _errors(populated_tree)
    exit_before = cs.main(["--root", str(populated_tree)])
    capsys.readouterr()
    path = populated_tree / "config/practices.json"
    own = path.read_bytes()
    if fault == "section":
        registry = json.loads(own)
        i, j = _SECTIONS[0]
        registry["practices"][i]["enforced_by"][j] += "@private"
        path.write_text(json.dumps(registry))
    else:
        name = (
            "a key written twice" if fault == "duplicate" else "a merge-conflict hunk"
        )
        path.write_bytes(_FAULTS[name][0])
    assert cs.main(["--root", str(populated_tree)]) == (
        2 if fault == "conflict" else 14
    )
    capsys.readouterr()
    assert len(_new_findings(_errors(populated_tree), before)) == 1
    if fault == "section":
        assert cs._PRACTICE_SECTION_FAULTS and not cs._CONFIG_REFUSALS
    else:
        assert cs._CONFIG_REFUSALS and not cs._PRACTICE_SECTION_FAULTS
    path.write_bytes(own)
    assert _new_findings(_errors(populated_tree), before) == []
    assert cs._PRACTICE_SECTION_FAULTS == {} and cs._CONFIG_REFUSALS == {}
    assert cs.main(["--root", str(populated_tree)]) == exit_before
    out, err = capsys.readouterr()
    assert "Traceback" not in out + err
