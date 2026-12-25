"""
title: Unit — traceability (the requirement-id grammar, the spec reader, the verdicts and the matrix)
kind: tests
layer: n/a
summary: parse_id accepts `<prefix><digits>` and `<prefix><digits>#AC-<n>` only under the config/project.json `traceability.id_prefixes` registry and refuses a trailing newline, a leading zero, a wrong digit count, a non-ASCII digit, an unlisted prefix and a goal id; the longest listed prefix wins with no fallback, and dropping a registry row refuses every id of that prefix. load_policy refuses a missing, unknown or mistyped key by its dotted name, derived by deleting each key of the shipped block. read_specs defines a requirement from a heading and a criterion from a `- AC-<n>: <text>` line in a `kind: spec` document, skipping fenced blocks, comments and frontmatter, and refuses a malformed heading or criterion, a criterion written as any other list item, an id on an indented or wrapped heading or anywhere but a heading's first word, a line of only `=` or `-` directly under text, a fenced block never closed, a document of another kind that reads as a spec, a duplicate, a missing frontmatter block and a symlink that leaves the specs root. scan_tests reads no file below a directory pytest does not enter. judge gives every unit exactly one verdict: a bare id never discharges a numbered criterion, a gap row excuses only an unnamed unit, dropping a gap row is exactly one more uncovered finding, and zero requirements is a finding unless declared. The matrix is canonical JSON holding no criterion text, and its vocabularies equal the schema's.
"""

import json
import os
import random
import re
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "tests"))
sys.path.insert(0, str(_ROOT / "scripts"))

import traceability as tr  # noqa: E402

import optional_deps  # noqa: E402

pytestmark = pytest.mark.unit

_GAPS_WHERE = "%s %s" % (tr.MANIFEST, tr.GAPS_KEY)


def _shipped():
    manifest = json.loads((_ROOT / tr.MANIFEST).read_text(encoding="utf-8"))
    return manifest[tr.BLOCK]


def _row(prefix, digits, family="requirement", source="self"):
    return {"prefix": prefix, "family": family, "digits": digits, "source": source}


def _policy(rows=None, **changes):
    block = dict(_shipped(), **changes)
    if rows is not None:
        block["id_prefixes"] = rows
    return tr.load_policy({tr.BLOCK: block})


_ROWS = [_row("REQ-", 4), _row("GOAL-", 4, family="goal")]
_TWO = [_row("REQ-", 4), _row("REQ-X-", 3)]


def _prefixes(rows=_ROWS):
    return _policy(rows).prefixes


# ----------------------------------------------------------------- the parser

_ACCEPTED = ["REQ-0001", "REQ-9999", "REQ-0001#AC-1", "REQ-0001#AC-12"]
_REJECTED = [
    "REQ-0001\n",
    "REQ-0001\r",
    "REQ-0001#AC-1\n",
    "REQ-0001#AC-01",
    "REQ-0001#AC-0",
    "REQ-0001#AC-",
    "REQ-0001#AC-1 ",
    "REQ-0001#AC--1",
    "REQ-0001#ac-1",
    "REQ-001",
    "REQ-00001",
    "REQ-000a",
    " REQ-0001",
    "req-0001",
    "FOO-0001",
    "REQ-0001#AC-1#AC-2",
    "REQ-000١",
    "REQ-0001#AC-١",
    "REQ-0001:",
    "",
    "GOAL-0001",
]


@pytest.mark.parametrize("text", _ACCEPTED)
def test_an_id_parses_only_under_the_registry(text):
    parsed = tr.parse_id(text, _prefixes())
    assert str(parsed) == text
    assert parsed.req == text.split(tr.AC_SEP)[0]
    assert (parsed.ac is None) is (tr.AC_SEP not in text)


@pytest.mark.parametrize("text", _REJECTED, ids=ascii)
def test_an_id_outside_the_grammar_is_refused(text):
    with pytest.raises(tr.TraceError):
        tr.parse_id(text, _prefixes())


def test_the_criterion_number_is_an_integer():
    assert tr.parse_id("REQ-0001#AC-12", _prefixes()) == tr.TraceId("REQ-0001", 12)
    assert tr.parse_id("REQ-0001", _prefixes()) == tr.TraceId("REQ-0001", None)


def test_the_longest_listed_prefix_wins_and_never_falls_back():
    for rows in (_TWO, list(reversed(_TWO))):
        prefixes = _prefixes(rows)
        assert tr.parse_id("REQ-X-001", prefixes).req == "REQ-X-001"
        assert tr.parse_id("REQ-0001", prefixes).req == "REQ-0001"
        # Four digits would parse under `REQ-` only by dropping the longer match.
        with pytest.raises(tr.TraceError):
            tr.parse_id("REQ-X-0001", prefixes)


def test_dropping_a_registry_row_refuses_every_id_of_that_prefix():
    ids = {"REQ-": ["REQ-0001", "REQ-0002#AC-3"], "REQ-X-": ["REQ-X-001"]}
    full = _prefixes(_TWO)
    for texts in ids.values():
        for text in texts:
            assert str(tr.parse_id(text, full)) == text
    for dropped in _TWO:
        kept = [row for row in _TWO if row is not dropped]
        prefixes = _prefixes(kept)
        for text in ids[dropped["prefix"]]:
            with pytest.raises(tr.TraceError):
                tr.parse_id(text, prefixes)
        for row in kept:
            for text in ids[row["prefix"]]:
                assert str(tr.parse_id(text, prefixes)) == text
    with pytest.raises(tr.TraceError, match=r"traceability\.id_prefixes"):
        _policy([])


@pytest.mark.parametrize(
    "text, shaped",
    [
        ("REQ-", True),
        ("REQ-SELF-", True),
        ("R2-D2-", True),
        ("REQ", False),
        ("req-", False),
        ("REQ--", False),
        ("-REQ-", False),
        ("2R-", False),
        ("REQ-\n", False),
        ("RÉQ-", False),
        ("", False),
    ],
    ids=ascii,
)
def test_a_prefix_is_upper_case_ascii_words_ending_in_a_dash(text, shaped):
    assert tr.is_prefix_shape(text) is shaped


# ------------------------------------------------------------------ the policy


def test_the_shipped_block_loads():
    policy = tr.load_policy({tr.BLOCK: _shipped()})
    assert [p.prefix for p in policy.prefixes] == [
        row["prefix"] for row in _shipped()["id_prefixes"]
    ]
    assert policy.specs_root == _shipped()["specs_root"]
    assert "kind_evidence" not in _shipped()


def _refused(block, key):
    with pytest.raises(tr.TraceError) as caught:
        tr.load_policy({tr.BLOCK: block})
    assert "%s.%s" % (tr.BLOCK, key) in str(caught.value), caught.value


def test_a_malformed_traceability_block_fails_closed():
    shipped = _shipped()
    for manifest in ({}, {tr.BLOCK: None}, {tr.BLOCK: []}, []):
        with pytest.raises(tr.TraceError, match=tr.BLOCK):
            tr.load_policy(manifest)
    keys = [k for k in shipped if k != "_comment"]
    assert len(keys) >= 8, keys
    for key in keys:
        _refused({k: v for k, v in shipped.items() if k != key}, key)
    _refused(dict(shipped, kind_evidence={}), "kind_evidence")

    row = shipped["id_prefixes"][0]
    for bad_row in (
        {k: v for k, v in row.items() if k != "digits"},
        dict(row, extra=1),
        dict(row, family="epic"),
        dict(row, source="ledger"),
        dict(row, digits=0),
        dict(row, digits=-1),
        dict(row, digits=True),
        dict(row, digits="4"),
        dict(row, prefix="REQ"),
        dict(row, prefix="req-"),
        dict(row, prefix="REQ-\n"),
        "REQ-",
    ):
        _refused(dict(shipped, id_prefixes=[bad_row]), "id_prefixes[0]")
    _refused(dict(shipped, id_prefixes=[row, dict(row)]), "id_prefixes")
    _refused(dict(shipped, id_prefixes={}), "id_prefixes")

    for key in ("specs_root", "tests_root", "matrix_path", "matrix_schema"):
        for bad in ("/abs/path", "../out", "a/../../b", "", 3, None) + (
            "docs/specs ",
            " docs/specs",
            "docs/ specs",
            "docs/\tspecs",
        ):
            _refused(dict(shipped, **{key: bad}), key)
    for bad in ("not-a-name", "1x", "", "class", None):
        _refused(dict(shipped, marker=bad), "marker")
    for bad in ("", "  ", 3, None):
        _refused(dict(shipped, gaps={"REQ-0001": bad}), "gaps")
    _refused(dict(shipped, gaps=[]), "gaps")
    for bad in ("", " \n", 0, False):
        _refused(dict(shipped, no_requirements=bad), "no_requirements")


def test_a_goal_or_spine_row_is_a_valid_registry_row():
    """The row shape is shared with a project that lists other families, so
    the loader accepts them; only what an id may then name is narrower."""
    policy = _policy(
        [_row("REQ-", 3, source="spine"), _row("GOAL-SELF-", 4, family="goal")]
    )
    assert [(p.family, p.source) for p in policy.prefixes] == [
        ("requirement", "spine"),
        ("goal", "self"),
    ]


# ------------------------------------------------------------ the spec reader

_FRONT = "---\ntitle: T\nkind: %s\n---\n"


def _spec(root, name, body, kind="spec"):
    path = root / "docs" / "specs" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_FRONT % kind + body, encoding="utf-8")
    return path


_GOOD = (
    "# Feature\n"
    "\n"
    "## REQ-0001 A thing is made\n"
    "\n"
    "- AC-1: first.\n"
    "- AC-2: second.\n"
    "\n"
    "### Notes\n"
    "\n"
    "- AC-10: still inside the requirement.\n"
    "\n"
    "## REQ-0002\n"
    "\n"
    "No criteria here.\n"
    "\n"
    "## Appendix\n"
    "\n"
    "```\n"
    "## REQ-0003 fenced\n"
    "- AC-1: fenced\n"
    "```\n"
    "<!-- ## REQ-0004 commented\n"
    "- AC-1: commented -->\n"
    "- ACME is not a criterion, and neither is AC-3 in a sentence.\n"
)


def test_a_spec_defines_requirements_and_criteria_by_structure(tmp_path):
    _spec(tmp_path, "feature.md", _GOOD)
    _spec(
        tmp_path,
        "notes.md",
        "```\n## REQ-0009 an example in a document of another kind\n- AC-1: x\n```\n"
        "| REQ-0001 | a table row mentions an id and defines nothing |\n"
        "\nREQ-0001 opens a paragraph and defines nothing.\n",
        kind="doc",
    )
    _spec(tmp_path, "sub/deeper.md", "## REQ-0005 nested file\n")
    (tmp_path / "docs" / "specs" / "plain.txt").write_text("## REQ-0007 x\n")
    catalogue = tr.read_specs(str(tmp_path), _policy(_ROWS))
    reqs = catalogue.requirements
    assert sorted(reqs) == ["REQ-0001", "REQ-0002", "REQ-0005"]
    assert reqs["REQ-0001"].where == "docs/specs/feature.md:7"
    assert reqs["REQ-0001"].criteria == {
        1: "docs/specs/feature.md:9",
        2: "docs/specs/feature.md:10",
        10: "docs/specs/feature.md:14",
    }
    assert reqs["REQ-0002"].criteria == {}
    assert reqs["REQ-0005"].where == "docs/specs/sub/deeper.md:5"
    assert catalogue.units() == [
        "REQ-0001#AC-1",
        "REQ-0001#AC-2",
        "REQ-0001#AC-10",
        "REQ-0002",
        "REQ-0005",
    ]


def test_frontmatter_lines_define_nothing(tmp_path):
    path = tmp_path / "docs" / "specs" / "a.md"
    path.parent.mkdir(parents=True)
    path.write_text(
        "---\ntitle: T\nkind: spec\n# REQ-0009 a yaml comment\nnotes:\n"
        "- AC-1: a yaml list item\n---\n\n## REQ-0001 real\n",
        encoding="utf-8",
    )
    reqs = tr.read_specs(str(tmp_path), _policy(_ROWS)).requirements
    assert sorted(reqs) == ["REQ-0001"]
    assert reqs["REQ-0001"].where == "docs/specs/a.md:9"
    assert reqs["REQ-0001"].criteria == {}


@pytest.mark.parametrize(
    "body",
    [
        "## X-ray *notes* and `code`\n",
        "## REQ-0002 Supersedes REQ-0001\n",
        "## GOAL-0001 An outcome that REQ-0001 serves\n",
        "| REQ-0003 | a table row |\n| --- | --- |\n",
        "REQ-0003 opens a paragraph.\n",
        "A paragraph that ends a section.\n\n---\n",
        "Title\n\n=====\n\nSub title\n\n---------\n",
        "1. A first step\n2) A second\n- [ ] a task\n- **bold** item\n> - quoted\n",
        "- AC/DC is not a criterion\n- an AC-1 inside an item\n",
        "    ## REQ-0003 four spaces is a code block\n",
        "```\n## REQ-0003 fenced\n```\n~~~~\n```\n~~~~\n",
    ],
    ids=lambda v: ascii(v)[:40],
)
def test_text_that_only_mentions_an_id_defines_nothing_and_is_not_refused(
    tmp_path, body
):
    _spec(tmp_path, "ok.md", "## REQ-0001 x\n\n" + body)
    found = sorted(tr.read_specs(str(tmp_path), _policy(_ROWS)).requirements)
    assert "REQ-0001" in found and "REQ-0003" not in found, found


@pytest.mark.parametrize(
    "body, said",
    [
        ("## REQ-0009 a requirement\n", "REQ-0009"),
        ("## REQ-0009 a requirement\n- AC-1: x\n", "REQ-0009"),
        ("- AC-1: a criterion with no requirement\n", "criterion"),
        ("## REQ-09 a malformed id\n", "REQ-09"),
        ("## **REQ-0009** wrapped\n", "REQ-0009"),
    ],
    ids=lambda v: ascii(v)[:40],
)
def test_a_document_of_another_kind_that_reads_as_a_spec_is_refused(
    tmp_path, body, said
):
    """Left alone it would define a requirement no run ever judges."""
    _spec(tmp_path, "real.md", "## REQ-0001 x\n")
    _spec(tmp_path, "notes.md", body, kind="doc")
    with pytest.raises(tr.TraceError) as caught:
        tr.read_specs(str(tmp_path), _policy(_ROWS))
    message = str(caught.value)
    assert "docs/specs/notes.md:5" in message, message
    assert said in message and "kind 'doc'" in message, message
    assert "kind: spec" in message, message


def test_a_goal_heading_defines_no_requirement(tmp_path):
    _spec(tmp_path, "g.md", "## GOAL-0001 An outcome\n\n## REQ-0001 A thing\n")
    assert sorted(tr.read_specs(str(tmp_path), _policy(_ROWS)).requirements) == [
        "REQ-0001"
    ]


@pytest.mark.parametrize(
    "body, line",
    [
        ("## REQ-0001: Title\n", 5),
        ("## REQ-01 short\n", 5),
        ("## REQ-00001 long\n", 5),
        ("## FOO-0001 unlisted\n", 5),
        ("## UTF-8 handling\n", 5),
        ("## REQ-0001#AC-1 a criterion as a heading\n", 5),
        ("## REQ-0001 x\n- AC-01: leading zero\n", 6),
        ("## REQ-0001 x\n- AC-0: zero\n", 6),
        ("## REQ-0001 x\n- AC-1 no colon\n", 6),
        ("## REQ-0001 x\n- AC-1:no space\n", 6),
        ("## REQ-0001 x\n- AC-1: \n", 6),
        ("## REQ-0001 x\n- AC-1:\n", 6),
        ("## REQ-0001 x\n- AC-x: text\n", 6),
        ("## REQ-0001 x\n  - AC-1: indented\n", 6),
        ("## REQ-0001 x\n* AC-1: another bullet\n", 6),
        ("## REQ-0001 x\n+ AC-1: another bullet\n", 6),
        ("## REQ-0001 x\n- AC-\u0661: text\n", 6),
        ("## REQ-0001 x\n-  AC-1: two spaces\n", 6),
        ("## REQ-0001 x\n-\tAC-1: a tab\n", 6),
        ("## REQ-0001 x\n1. AC-1: ordered\n", 6),
        ("## REQ-0001 x\n12) AC-1: ordered\n", 6),
        ("## REQ-0001 x\n- [ ] AC-1: a task\n", 6),
        ("## REQ-0001 x\n- [x] AC-1: a done task\n", 6),
        ("## REQ-0001 x\n- **AC-1**: bold\n", 6),
        ("## REQ-0001 x\n- _AC-1_: emphasis\n", 6),
        ("## REQ-0001 x\n- `AC-1`: code\n", 6),
        ("## REQ-0001 x\n> - AC-1: quoted\n", 6),
        ("## REQ-0001 x\n>- AC-1: quoted\n", 6),
        ("## REQ-0001 x\n- AC-1: a\n---\n\n- AC-1: again\n", 7),
        (" ## REQ-0003 one space\n", 5),
        ("   ## REQ-0003 three spaces\n", 5),
        ("REQ-0003 underlined\n-------\n", 6),
        ("REQ-0003 underlined\n=======\n", 6),
        ("**REQ-0003** underlined\n---\n", 6),
        ("## **REQ-0003** bold\n", 5),
        ("## `REQ-0003` code\n", 5),
        ("## [REQ-0003] bracketed\n", 5),
        ("## _REQ-0003_ emphasis\n", 5),
        ("## Requirement REQ-0003 worded\n", 5),
        ("## 3. REQ-0003 numbered\n", 5),
        ("## About `REQ-0003`:\n", 5),
        ("```text\nnever closed\n\n## REQ-0003 below it\n", 5),
        ("````\nfour\n```\n## REQ-0003 below it\n", 5),
        ("~~~\n```\n## REQ-0003 below it\n", 5),
        ("## REQ-0001 x\n- AC-1: a\n- AC-1: again\n", 7),
        ("- AC-1: before any requirement\n", 5),
        ("## REQ-0001 x\n## Other\n- AC-1: after the section closed\n", 7),
        ("## REQ-0001 x\n## REQ-0001 twice\n", 6),
        ("## REQ-0001 x\n### REQ-0002 nested\n", 6),
    ],
    ids=lambda v: ascii(v)[:40] if isinstance(v, str) else None,
)
def test_a_malformed_spec_is_refused_by_line(tmp_path, body, line):
    _spec(tmp_path, "bad.md", body)
    with pytest.raises(tr.TraceError) as caught:
        tr.read_specs(str(tmp_path), _policy(_ROWS))
    assert "docs/specs/bad.md:%d" % line in str(caught.value), caught.value


def test_a_spine_sourced_prefix_cannot_be_defined_here(tmp_path):
    _spec(tmp_path, "s.md", "## REQ-001 from elsewhere\n")
    with pytest.raises(tr.TraceError, match="source"):
        tr.read_specs(str(tmp_path), _policy([_row("REQ-", 3, source="spine")]))


def test_an_unreadable_specs_tree_is_refused(tmp_path):
    policy = _policy(_ROWS)
    with pytest.raises(tr.TraceError, match=r"traceability\.specs_root"):
        tr.read_specs(str(tmp_path), policy)
    _spec(tmp_path, "a.md", "## REQ-0001 x\n")
    _spec(tmp_path, "b.md", "## REQ-0001 same id, other file\n")
    with pytest.raises(tr.TraceError, match="REQ-0001"):
        tr.read_specs(str(tmp_path), policy)
    (tmp_path / "docs" / "specs" / "b.md").write_text("# no frontmatter\n")
    with pytest.raises(tr.TraceError, match="frontmatter"):
        tr.read_specs(str(tmp_path), policy)
    (tmp_path / "docs" / "specs" / "b.md").write_text("---\nkind: spec\n# open\n")
    with pytest.raises(tr.TraceError, match="frontmatter"):
        tr.read_specs(str(tmp_path), policy)
    (tmp_path / "docs" / "specs" / "b.md").write_bytes(b"---\nkind: spec\n---\n\xff\n")
    with pytest.raises(tr.TraceError, match="b.md"):
        tr.read_specs(str(tmp_path), policy)


def test_a_symlink_out_of_the_specs_root_is_refused(tmp_path):
    policy = _policy(_ROWS)
    root = tmp_path / "proj"
    _spec(root, "a.md", "## REQ-0001 x\n")
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "o.md").write_text(_FRONT % "spec" + "## REQ-0002 outside\n")
    specs = root / "docs" / "specs"

    # An alias of a file the walk already reads is the directory's own
    # agent-rules link; it defines nothing twice.
    (specs / "alias.md").symlink_to("a.md")
    assert sorted(tr.read_specs(str(root), policy).requirements) == ["REQ-0001"]

    (specs / "link.md").symlink_to(outside / "o.md")
    with pytest.raises(tr.TraceError, match="link.md"):
        tr.read_specs(str(root), policy)
    (specs / "link.md").unlink()
    (specs / "linked-dir").symlink_to(outside, target_is_directory=True)
    with pytest.raises(tr.TraceError, match="linked-dir"):
        tr.read_specs(str(root), policy)


# ---------------------------------------------------------------- the verdicts


def _catalogue():
    """One requirement with three criteria, one with none."""
    return tr.Catalogue(
        {
            "REQ-0001": tr.Requirement(
                "REQ-0001", "s.md:5", {1: "s.md:6", 2: "s.md:7", 3: "s.md:8"}
            ),
            "REQ-0002": tr.Requirement("REQ-0002", "s.md:10", {}),
        }
    )


def _cite(*ids, test="tests/test_x.py::test_a", where="tests/test_x.py:3"):
    return tr.Citation(tuple(ids), (test,), where)


_ALL = _cite("REQ-0001#AC-1", "REQ-0001#AC-2", "REQ-0001#AC-3", "REQ-0002")


def _judge(citations, **changes):
    changes.setdefault("gaps", {})
    return tr.judge(_catalogue(), citations, _policy(_ROWS, **changes))


def _kinds(judgement):
    return sorted((f["kind"], f["id"]) for f in judgement.findings)


def _verdicts(judgement):
    return {u.id: u.verdict for u in judgement.units}


def test_each_unit_gets_exactly_one_verdict():
    green = _judge([_ALL])
    assert [u.id for u in green.units] == _catalogue().units()
    assert set(_verdicts(green).values()) == {"covered"}
    assert green.findings == [] and green.result == "pass"
    assert green.counts == {"covered": 4, "gap": 0, "uncovered": 0}
    assert all(u.verdict in tr.VERDICTS for u in green.units)

    two = _judge([_cite("REQ-0001#AC-1", "REQ-0001#AC-3", "REQ-0002")])
    assert _kinds(two) == [("uncovered", "REQ-0001#AC-2")]
    assert two.findings[0]["where"] == "s.md:7"
    assert _verdicts(two)["REQ-0001#AC-2"] == "uncovered" and two.result == "fail"

    gapped = _judge(
        [_cite("REQ-0001#AC-1", "REQ-0001#AC-3", "REQ-0002")],
        gaps={"REQ-0001#AC-2": "waits for the store"},
    )
    assert gapped.findings == []
    unit = {u.id: u for u in gapped.units}["REQ-0001#AC-2"]
    assert (unit.verdict, unit.gap, unit.tests) == ("gap", "waits for the store", ())
    assert gapped.counts == {"covered": 3, "gap": 1, "uncovered": 0}


def test_a_bare_id_never_discharges_a_numbered_criterion():
    judged = _judge([_cite("REQ-0001", "REQ-0002")])
    assert _kinds(judged) == [
        ("uncovered", "REQ-0001#AC-1"),
        ("uncovered", "REQ-0001#AC-2"),
        ("uncovered", "REQ-0001#AC-3"),
    ]
    assert _verdicts(judged)["REQ-0002"] == "covered"
    # The bare citation is reported beside the requirement, not dropped.
    assert judged.whole == {"REQ-0001": ("tests/test_x.py::test_a",)}


def test_a_test_wins_over_a_gap_and_the_gap_is_then_redundant():
    judged = _judge([_ALL], gaps={"REQ-0002": "r", "REQ-0001#AC-1": "r"})
    assert _kinds(judged) == [
        ("gap-redundant", "REQ-0001#AC-1"),
        ("gap-redundant", "REQ-0002"),
    ]
    assert set(_verdicts(judged).values()) == {"covered"}
    assert all(f["where"] == _GAPS_WHERE for f in judged.findings)
    assert all(u.gap is None for u in judged.units)


@pytest.mark.parametrize(
    "cited, kind",
    [
        ("REQ-0002#AC-1", "marker-undefined-id"),
        ("REQ-0001#AC-9", "marker-undefined-id"),
        ("REQ-0404", "marker-undefined-id"),
        ("REQ-0404#AC-1", "marker-undefined-id"),
        ("FOO-0001", "marker-malformed-id"),
        ("REQ-0001#AC-01", "marker-malformed-id"),
        ("GOAL-0001", "marker-malformed-id"),
    ],
)
def test_a_marker_naming_no_unit_is_a_finding(cited, kind):
    judged = _judge([_ALL, _cite(cited, where="tests/test_y.py:9")])
    assert judged.findings == [
        {"kind": kind, "where": "tests/test_y.py:9", "id": cited}
    ]


@pytest.mark.parametrize(
    "gap, kind",
    [
        ("REQ-0001", "gap-undefined-id"),
        ("REQ-0002#AC-1", "gap-undefined-id"),
        ("REQ-0001#AC-9", "gap-undefined-id"),
        ("REQ-0404", "gap-undefined-id"),
        ("FOO-0001", "gap-malformed-id"),
        ("REQ-0001#AC-01", "gap-malformed-id"),
    ],
)
def test_a_gap_naming_no_unit_excuses_nothing(gap, kind):
    judged = _judge([_ALL], gaps={gap: "a reason"})
    assert judged.findings == [{"kind": kind, "where": _GAPS_WHERE, "id": gap}]
    bare = _judge([_cite("REQ-0002")], gaps={"REQ-0001": "all of it"})
    assert ("gap-undefined-id", "REQ-0001") in _kinds(bare)
    assert [v for k, v in _verdicts(bare).items() if k.startswith("REQ-0001")] == [
        "uncovered"
    ] * 3


def test_dropping_any_one_gap_row_is_exactly_one_more_uncovered_finding():
    gaps = {unit: "reason for %s" % unit for unit in _catalogue().units()}
    assert len(gaps) == 4
    green = _judge([], gaps=gaps)
    assert green.findings == []
    assert green.counts == {"covered": 0, "gap": 4, "uncovered": 0}
    for dropped in gaps:
        kept = {k: v for k, v in gaps.items() if k != dropped}
        assert _kinds(_judge([], gaps=kept)) == [("uncovered", dropped)]


def test_the_same_test_named_twice_is_listed_once():
    judged = _judge(
        [_ALL, _cite("REQ-0002", "REQ-0002"), _cite("REQ-0002", test="t::b")]
    )
    unit = {u.id: u for u in judged.units}["REQ-0002"]
    assert unit.tests == ("t::b", "tests/test_x.py::test_a")


def test_findings_from_the_scan_are_kept_and_sorted():
    scan = [{"kind": "marker-unattached", "where": "tests/t.py:4", "id": "REQ-0002"}]
    judged = tr.judge(
        _catalogue(),
        [_cite("REQ-0001#AC-1", "REQ-0001#AC-2", "REQ-0001#AC-3")],
        _policy(_ROWS, gaps={}),
        scan,
    )
    assert _kinds(judged) == [
        ("marker-unattached", "REQ-0002"),
        ("uncovered", "REQ-0002"),
    ]


def test_zero_requirements_is_a_stated_state_never_a_pass():
    empty = tr.Catalogue({})
    where = "%s %s" % (tr.MANIFEST, tr.EMPTY_KEY)
    undeclared = tr.judge(empty, [], _policy(_ROWS, gaps={}))
    assert undeclared.findings == [
        {"kind": "no-requirements", "where": where, "id": None}
    ]
    assert undeclared.state == "no-requirements" and undeclared.result == "fail"
    assert undeclared.counts == {"covered": None, "gap": None, "uncovered": None}

    declared = _policy(_ROWS, gaps={}, no_requirements="nothing specified yet")
    stated = tr.judge(empty, [], declared)
    assert stated.findings == [] and stated.result == "pass"
    assert stated.state == "no-requirements"
    assert stated.counts == {"covered": None, "gap": None, "uncovered": None}

    with_marker = tr.judge(empty, [_cite("REQ-0002")], declared)
    assert ("stale-no-requirements", None) in _kinds(with_marker)
    with_requirement = tr.judge(_catalogue(), [_ALL], declared)
    assert _kinds(with_requirement) == [("stale-no-requirements", None)]
    assert with_requirement.state == "traced" and with_requirement.result == "fail"


# ------------------------------------------------------------------ the matrix


def _schema():
    path = _ROOT / _shipped()["matrix_schema"]
    return json.loads(path.read_text(encoding="utf-8"))


def test_the_vocabularies_equal_the_schemas():
    schema = _schema()
    props = schema["properties"]
    unit = props["requirements"]["items"]["properties"]["units"]["items"]
    assert unit["properties"]["verdict"]["enum"] == list(tr.VERDICTS)
    finding = props["findings"]["items"]["properties"]
    assert finding["kind"]["enum"] == list(tr.FINDING_KINDS)
    assert props["state"]["enum"] == list(tr.STATES)
    assert props["result"]["enum"] == list(tr.RESULTS)
    bounds = tr.read_bounds(schema)
    assert bounds.schema_version == props["schema_version"]["const"]
    assert bounds.reason_max > 0 and bounds.id_max > 0


@pytest.mark.parametrize(
    "damage",
    [
        lambda s: s["properties"].pop("schema_version"),
        lambda s: s["properties"]["schema_version"].update(const="1"),
        lambda s: s["properties"]["schema_version"].update(const=True),
        lambda s: s["properties"]["schema_version"].update(const=0),
        lambda s: s["$defs"]["reason"].pop("maxLength"),
        lambda s: s["$defs"]["cited_id"].update(maxLength=0),
        lambda s: s.pop("$defs"),
    ],
)
def test_a_schema_that_states_no_version_or_bound_is_refused(damage):
    schema = _schema()
    damage(schema)
    with pytest.raises(tr.TraceError):
        tr.read_bounds(schema)
    with pytest.raises(tr.TraceError):
        tr.read_bounds([])


def test_the_matrix_is_canonical_and_holds_no_outside_text():
    bounds = tr.read_bounds(_schema())
    long_reason = "r" * (bounds.reason_max + 50)
    long_id = "FOO-" + "9" * (bounds.id_max + 50)
    citations = [
        _cite("REQ-0001#AC-1", "REQ-0001#AC-3", test="tests/b.py::test_b"),
        _cite("REQ-0001#AC-1", "REQ-0001", test="tests/a.py::test_a"),
        _cite(long_id, where="tests/z.py:1"),
        _cite("FOO-1", where="tests/a.py:1"),
    ]
    gaps = {"REQ-0002": long_reason, "REQ-0001#AC-2": "short"}
    policy = _policy(_ROWS, gaps=gaps)
    texts = set()
    for seed in range(5):
        shuffled = list(citations)
        random.Random(seed).shuffle(shuffled)
        reqs = list(_catalogue().requirements.items())
        random.Random(seed).shuffle(reqs)
        catalogue = tr.Catalogue(dict(reqs))
        judged = tr.judge(catalogue, shuffled, policy)
        texts.add(tr.render(tr.build_matrix(policy, bounds, catalogue, judged)))
    assert len(texts) == 1
    (text,) = texts
    assert text.endswith("}\n") and not text.endswith("\n\n")
    matrix = json.loads(text)
    assert text == json.dumps(matrix, indent=2, sort_keys=True) + "\n"

    assert matrix["schema"] == policy.matrix_schema
    assert matrix["schema_version"] == bounds.schema_version
    assert (matrix["state"], matrix["result"]) == ("traced", "fail")
    assert matrix["counts"] == {"covered": 2, "gap": 2, "uncovered": 0}
    assert [r["id"] for r in matrix["requirements"]] == ["REQ-0001", "REQ-0002"]
    first = matrix["requirements"][0]
    assert first["spec"] == "s.md:5"
    assert first["whole_requirement_tests"] == ["tests/a.py::test_a"]
    assert [(u["id"], u["criterion"], u["verdict"]) for u in first["units"]] == [
        ("REQ-0001#AC-1", 1, "covered"),
        ("REQ-0001#AC-2", 2, "gap"),
        ("REQ-0001#AC-3", 3, "covered"),
    ]
    assert first["units"][0]["tests"] == ["tests/a.py::test_a", "tests/b.py::test_b"]
    second = matrix["requirements"][1]["units"][0]
    assert (second["id"], second["criterion"]) == ("REQ-0002", None)
    assert second["gap"] == long_reason[: bounds.reason_max]
    assert matrix["findings"] == [
        {"kind": "marker-malformed-id", "where": "tests/a.py:1", "id": "FOO-1"},
        {
            "kind": "marker-malformed-id",
            "where": "tests/z.py:1",
            "id": long_id[: bounds.id_max],
        },
    ]
    assert str(_ROOT) not in text


def test_a_stopped_run_writes_a_red_matrix_with_unknown_counts():
    bounds = tr.read_bounds(_schema())
    policy = _policy(_ROWS, gaps={}, no_requirements=None)
    for state in ("incomplete", "refused"):
        matrix = tr.stopped_matrix(policy, bounds, state)
        assert (matrix["state"], matrix["result"]) == (state, state)
        assert matrix["counts"] == {"covered": None, "gap": None, "uncovered": None}
        assert matrix["requirements"] == [] and matrix["findings"] == []
    with pytest.raises(ValueError, match="traced"):
        tr.stopped_matrix(policy, bounds, "traced")


def test_every_matrix_shape_validates_against_the_schema():
    jsonschema = optional_deps.importorskip("jsonschema", extra="dev")
    schema = _schema()
    validator = jsonschema.Draft202012Validator(schema)
    jsonschema.Draft202012Validator.check_schema(schema)
    bounds = tr.read_bounds(schema)
    policy = _policy(_ROWS, gaps={"REQ-0002": "later"})
    judged = tr.judge(_catalogue(), [_cite("REQ-0001#AC-1", "REQ-0001", "X")], policy)
    validator.validate(tr.build_matrix(policy, bounds, _catalogue(), judged))
    declared = _policy(_ROWS, gaps={}, no_requirements="none yet")
    empty = tr.Catalogue({})
    validator.validate(
        tr.build_matrix(declared, bounds, empty, tr.judge(empty, [], declared))
    )
    validator.validate(tr.stopped_matrix(policy, bounds, "refused"))
    broken = tr.stopped_matrix(policy, bounds, "incomplete")
    broken["host"] = "somewhere"
    assert list(validator.iter_errors(broken))


# -------------------------------------------------------------- the test scan


def _tests(root, files):
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


_RULE = (("test",), ("Test",), ("test_*.py",), ("build", ".*"))
_MARKED = (
    "import pytest\n"
    "\n"
    "@pytest.mark.req('REQ-0001#AC-1', 'REQ-0002')\n"
    "def test_a():\n"
    "    pass\n"
    "\n"
    "@pytest.mark.req('REQ-0002')\n"
    "def helper():\n"
    "    pass\n"
    "\n"
    "@pytest.mark.req(name)\n"
    "def test_b():\n"
    "    pass\n"
    "\n"
    "@pytest.mark.req\n"
    "def test_c():\n"
    "    pass\n"
    "\n"
    "@pytest.mark.other('REQ-0002')\n"
    "def test_d():\n"
    "    pass\n"
)


def test_the_scan_reads_markers_only_from_files_pytest_collects(tmp_path):
    _tests(
        tmp_path,
        {
            "tests/unit/test_one.py": _MARKED,
            "tests/helpers.py": "import pytest\n@pytest.mark.req('REQ-0002')\ndef test_x(): pass\n",
            "tests/fixtures/broken.py": "def (:\n",
            "tests/conftest.py": "",
            # pytest enters none of these, so a marker below them names
            # nothing that runs: a file that does not parse proves it is unread.
            "tests/build/test_built.py": "def (:\n",
            "tests/unit/.cache/test_hidden.py": "def (:\n",
            "tests/env/pyvenv.cfg": "",
            "tests/env/lib/test_vendored.py": "def (:\n",
            "tests/unit/__pycache__/test_cached.py": "def (:\n",
        },
    )
    citations, findings = tr.scan_tests(str(tmp_path), _policy(_ROWS), _RULE)
    assert citations == [
        tr.Citation(
            ("REQ-0001#AC-1", "REQ-0002"),
            ("tests/unit/test_one.py::test_a",),
            "tests/unit/test_one.py:3",
        )
    ]
    assert findings == [
        {
            "kind": "marker-unattached",
            "where": "tests/unit/test_one.py:7",
            "id": "REQ-0002",
        },
        {"kind": "marker-unreadable", "where": "tests/unit/test_one.py:11", "id": None},
        {"kind": "marker-unreadable", "where": "tests/unit/test_one.py:15", "id": None},
    ]


def test_a_test_file_that_does_not_parse_is_refused_not_skipped(tmp_path):
    _tests(tmp_path, {"tests/test_bad.py": "def (:\n"})
    with pytest.raises(tr.TraceError, match=r"tests/test_bad\.py"):
        tr.scan_tests(str(tmp_path), _policy(_ROWS), _RULE)
    with pytest.raises(tr.TraceError, match=r"traceability\.tests_root"):
        tr.scan_tests(str(tmp_path / "absent"), _policy(_ROWS), _RULE)


@pytest.mark.parametrize("base", ["docs/specs", "tests"])
def test_an_unreadable_subtree_refuses_the_scan(tmp_path, monkeypatch, base):
    blocked = tmp_path / base / "blocked"
    blocked.mkdir(parents=True)
    scandir = os.scandir

    def unreadable(path):
        if os.fspath(path) == str(blocked):
            raise PermissionError(13, "cannot enumerate", str(blocked))
        return scandir(path)

    monkeypatch.setattr(os, "scandir", unreadable)
    with pytest.raises(tr.TraceError, match=base + "/blocked"):
        if base == "docs/specs":
            tr.read_specs(str(tmp_path), _policy(_ROWS))
        else:
            tr.scan_tests(str(tmp_path), _policy(_ROWS), _RULE)


@pytest.mark.skipif(os.geteuid() == 0, reason="root can stat mode-000 directories")
@pytest.mark.parametrize("base", ["docs/specs", "tests"])
@pytest.mark.parametrize("dangling", [False, True])
def test_an_unstatable_symlink_refuses_the_scan(tmp_path, base, dangling):
    top = tmp_path / base
    top.mkdir(parents=True)
    hidden = tmp_path / "hidden"
    hidden.mkdir()
    target = hidden / "target"
    if not dangling:
        target.mkdir()
    name = "alias.py" if base == "tests" else "alias.md"
    (top / name).symlink_to(target, target_is_directory=True)
    hidden.chmod(0o700 if dangling else 0)
    try:
        with pytest.raises(tr.TraceError, match=base + "/" + name):
            if base == "docs/specs":
                tr.read_specs(str(tmp_path), _policy(_ROWS))
            else:
                tr.scan_tests(str(tmp_path), _policy(_ROWS), _RULE)
    finally:
        hidden.chmod(0o700)


def test_a_link_to_a_declared_excluded_tree_is_not_read(tmp_path, monkeypatch):
    tests = tmp_path / "tests"
    tests.mkdir()
    excluded = tmp_path / "vendor"
    excluded.mkdir()
    (excluded / "test_bad.py").write_text("def (:\n", encoding="utf-8")
    (tests / "link").symlink_to(excluded, target_is_directory=True)
    left_out = tr.changed_cache.left_out_trees(str(tmp_path))
    monkeypatch.setattr(
        tr.changed_cache,
        "left_out_trees",
        lambda root: left_out._replace(dirs=frozenset({str(excluded)})),
    )
    assert tr.scan_tests(str(tmp_path), _policy(_ROWS), _RULE) == ([], [])


@pytest.mark.parametrize("name", ["notes.txt", "alias", ".#test_a.py"])
@pytest.mark.parametrize("dangling", [False, True])
def test_links_the_test_scan_would_not_read_are_ignored(tmp_path, name, dangling):
    tests = tmp_path / "tests"
    tests.mkdir()
    outside = tmp_path / "outside"
    if not dangling:
        outside.write_text("def (:\n", encoding="utf-8")
    (tests / name).symlink_to(outside)
    assert tr.scan_tests(str(tmp_path), _policy(_ROWS), _RULE) == ([], [])


def test_a_regular_dot_prefixed_spec_is_still_read(tmp_path):
    _spec(tmp_path, ".draft.md", _GOOD)
    assert tr.read_specs(str(tmp_path), _policy(_ROWS)).requirements


@pytest.mark.parametrize(
    "marker, counts",
    [
        ("pytest.mark.skip", False),
        ('pytest.mark.skip(reason="disabled")', False),
        ("pytest.mark.xfail(run=False)", False),
        ('mark.xfail(run=False, reason="disabled")', False),
        ("pytest.mark.skipif(True, reason='always')", False),
        ("pytest.mark.skipif(CONDITION, reason='conditional')", True),
        ("pytest.mark.skipif(False, reason='conditional')", True),
        ("pytest.mark.xfail", True),
        ("pytest.mark.xfail(run=True)", True),
        ("pytest.mark.xfail(False, run=False)", True),
        ("pytest.mark.xfail(condition=True, run=False)", False),
        ("pytest.mark.xfail(True, run=False)", False),
        ("pytest.mark.xfail(CONDITION, run=False)", True),
        ("pytest.mark.xfail('False', run=False)", True),
        ("pytest.mark.xfail(condition='FLAG', run=False)", True),
        ("pytest.mark.xfail(**options, run=False)", True),
        ("mark.skip", False),
        ("mark.skip()", False),
    ],
)
@pytest.mark.parametrize("scope", ["function", "class", "module", "annotated"])
def test_only_tests_without_unconditional_nonrunning_markers_cover_requirements(
    tmp_path, marker, counts, scope
):
    req = '@pytest.mark.req("REQ-0002")\n'
    if scope == "function":
        source = "@%s\n%sdef test_one(): pass\n" % (marker, req)
    elif scope == "class":
        source = "@%s\n%sclass TestBox:\n    def test_one(self): pass\n" % (
            marker,
            req,
        )
    elif scope == "module":
        source = (
            "pytestmark = [%s, pytest.mark.req('REQ-0002')]\ndef test_one(): pass\n"
            % marker
        )
    else:
        source = (
            "pytestmark: list = [%s, pytest.mark.req('REQ-0002')]\n"
            "class TestBox:\n    def test_one(self): pass\n" % marker
        )
    _tests(
        tmp_path,
        {"tests/test_one.py": "import pytest\nfrom pytest import mark\n" + source},
    )
    policy = _policy(_ROWS)
    citations, findings = tr.scan_tests(str(tmp_path), policy, _RULE)
    judged = tr.judge(_catalogue(), citations, policy, findings)
    unit = next(unit for unit in judged.units if unit.id == "REQ-0002")
    assert unit.verdict == ("covered" if counts else "uncovered")
    assert any(
        f["kind"] == "uncovered" and f["id"] == unit.id for f in judged.findings
    ) is (not counts)
    assert bool(unit.tests) is counts


def test_a_skip_on_one_method_preserves_the_other_methods_evidence(tmp_path):
    _tests(
        tmp_path,
        {
            "tests/test_one.py": (
                "import pytest\n"
                '@pytest.mark.req("REQ-0002")\n'
                "class TestBox:\n"
                "    @pytest.mark.skip\n"
                "    def test_skipped(self): pass\n"
                "    def test_live(self): pass\n"
            )
        },
    )
    citations, findings = tr.scan_tests(str(tmp_path), _policy(_ROWS), _RULE)
    assert not findings
    assert citations[0].tests == ("tests/test_one.py::TestBox::test_live",)


def test_skipped_tests_still_validate_ids_and_do_not_make_a_gap_redundant(tmp_path):
    _tests(
        tmp_path,
        {
            "tests/test_one.py": (
                "import pytest\n"
                "pytestmark = pytest.mark.skip\n"
                '@pytest.mark.req("REQ-0002", "REQ-9999")\n'
                "def test_one(): pass\n"
            )
        },
    )
    policy = _policy(_ROWS, gaps={"REQ-0002": "Evidence is pending."})
    citations, findings = tr.scan_tests(str(tmp_path), policy, _RULE)
    judged = tr.judge(_catalogue(), citations, policy, findings)
    assert next(u for u in judged.units if u.id == "REQ-0002").verdict == "gap"
    assert any(
        f["kind"] == "marker-undefined-id" and f["id"] == "REQ-9999"
        for f in judged.findings
    )
    assert not any(f["kind"] == "gap-redundant" for f in judged.findings)


# ------------------------------------------------------ the requirement fields

_STATEMENTS = {
    "ubiquitous": "The parser shall return a Thing.",
    "event-driven": "When a name is given, the parser shall return a Thing.",
    "state-driven": "While the parser is closed, the parser shall refuse input.",
    "unwanted-behaviour": "If the name is empty, then the parser shall raise an error.",
    "optional-feature": "Where a value is given, the parser shall store it.",
}


def _fields(
    ears=_STATEMENTS["ubiquitous"], status="implemented", why="Callers need it."
):
    """The three field lines of a requirement; a None leaves that line out."""
    out = ""
    for label, text in (("EARS", ears), ("Status", status), ("Rationale", why)):
        if text is not None:
            out += "- %s: %s\n" % (label, text)
    return out


def _checked(tmp_path, body):
    """Write one requirement under a spec and run the field check on it."""
    _spec(tmp_path, "f.md", "## REQ-0001 A thing\n\n" + body)
    policy = _policy(_ROWS)
    tr.check_fields(tr.read_specs(str(tmp_path), policy), policy)


def test_the_shipped_patterns_are_the_five_ears_patterns():
    names = [p.name for p in _policy(_ROWS).ears]
    assert sorted(names) == sorted(_STATEMENTS), names


@pytest.mark.parametrize("name", sorted(_STATEMENTS))
def test_each_ears_pattern_is_accepted(tmp_path, name):
    _checked(tmp_path, _fields(ears=_STATEMENTS[name]) + "- AC-1: x.\n")
    policy = _policy(_ROWS)
    assert tr.ears_pattern(_STATEMENTS[name], policy) == name


def test_the_reader_keeps_each_field_with_its_requirement(tmp_path):
    _spec(tmp_path, "f.md", "## REQ-0001 A thing\n\n" + _fields() + "- AC-1: x.\n")
    req = tr.read_specs(str(tmp_path), _policy(_ROWS)).requirements["REQ-0001"]
    assert dict(req.fields) == {
        "EARS": _STATEMENTS["ubiquitous"],
        "Status": "implemented",
        "Rationale": "Callers need it.",
    }
    assert list(req.criteria) == [1]


@pytest.mark.parametrize("label", ["EARS", "Status", "Rationale"])
def test_a_requirement_without_a_field_is_refused_and_told_what_to_write(
    tmp_path, label
):
    kwargs = {"EARS": "ears", "Status": "status", "Rationale": "why"}
    with pytest.raises(tr.TraceError) as caught:
        _checked(tmp_path, _fields(**{kwargs[label]: None}))
    text = str(caught.value)
    assert "REQ-0001" in text and "docs/specs/f.md:" in text, text
    assert "- %s: " % label in text, text
    assert "no " in text, text


def _command_tree(tmp_path):
    import config_loader

    manifest = config_loader.read(str(_ROOT), tr.MANIFEST)
    block = manifest[tr.BLOCK]
    config = tmp_path / tr.MANIFEST
    config.parent.mkdir(parents=True)
    config.write_text(json.dumps(manifest), encoding="utf-8")
    schema = tmp_path / block["matrix_schema"]
    schema.parent.mkdir(parents=True, exist_ok=True)
    schema.write_text(json.dumps(_schema()), encoding="utf-8")
    (tmp_path / ".gitignore").write_text(
        block["matrix_path"] + "\n" + block["matrix_path"] + ".tmp\n",
        encoding="utf-8",
    )
    (tmp_path / "pytest.ini").write_text("[pytest]\n", encoding="utf-8")
    _spec(tmp_path, "f.md", "# Feature\n")
    _tests(tmp_path, {"tests/test_other.py": "def test_other():\n    assert True\n"})
    return block


@pytest.mark.skipif(
    not (_ROOT / "copier.yml").is_file(),
    reason="the unnamed-requirement fixture belongs to the copier template",
)
def test_the_unnamed_requirement_fixture_produces_an_uncovered_matrix(tmp_path):
    import trace_requirements

    from requirement_fixture import unnamed_requirement

    block = _command_tree(tmp_path)
    planted = unnamed_requirement(tmp_path, block)
    status = trace_requirements.main(["--root", str(tmp_path)])
    matrix = json.loads((tmp_path / block["matrix_path"]).read_text("utf-8"))
    assert matrix["result"] == "fail", matrix
    assert status == trace_requirements.ExitCode.FAILED
    assert [
        (u["id"], u["verdict"]) for r in matrix["requirements"] for u in r["units"]
    ] == [(planted, "uncovered")]


def test_a_requirement_without_fields_produces_a_refused_matrix(tmp_path, capsys):
    import trace_requirements

    block = _command_tree(tmp_path)
    _spec(tmp_path, "f.md", "## REQ-0001 A thing\n\nPlanted.\n")
    status = trace_requirements.main(["--root", str(tmp_path)])
    matrix = json.loads((tmp_path / block["matrix_path"]).read_text("utf-8"))
    assert status == trace_requirements.ExitCode.USAGE
    assert matrix["result"] == "refused", matrix
    assert matrix["requirements"] == [] and matrix["findings"] == [], matrix
    stderr = capsys.readouterr().err
    assert "REQ-0001" in stderr, stderr
    for label in ("EARS", "Status", "Rationale"):
        assert "no `- %s:" % label in stderr, stderr


def test_the_refusal_says_the_status_words_and_the_ears_forms(tmp_path):
    policy = _policy(_ROWS)
    with pytest.raises(tr.TraceError) as caught:
        _checked(tmp_path, _fields(ears=None, status=None))
    text = str(caught.value)
    for word in policy.statuses:
        assert word in text, text
    for pattern in policy.ears:
        assert pattern.opener in text, text


def test_a_status_outside_the_vocabulary_is_refused(tmp_path):
    with pytest.raises(tr.TraceError) as caught:
        _checked(tmp_path, _fields(status="finished"))
    text = str(caught.value)
    assert "REQ-0001" in text and "Status" in text and "'finished'" in text, text
    for word in _policy(_ROWS).statuses:
        assert word in text, text


@pytest.mark.parametrize(
    "sentence",
    [
        "The parser returns a Thing.",
        "the parser shall return a Thing.",
        "Parser shall return a Thing.",
        "The  shall return a Thing.",
        "The parser shall ",
        "When a name is given the parser shall return a Thing.",
        "When , the parser shall return a Thing.",
        "When a name is given, the parser should return a Thing.",
        "If the name is empty, the parser shall raise an error.",
        "While the parser is closed, then the parser shall refuse input.",
        "Whenever a name is given, the parser shall return a Thing.",
        "Unless the name is empty, the parser shall return a Thing.",
    ],
    ids=ascii,
)
def test_a_sentence_that_matches_no_ears_pattern_is_refused(tmp_path, sentence):
    with pytest.raises(tr.TraceError) as caught:
        _checked(tmp_path, _fields(ears=sentence))
    text = str(caught.value)
    assert "REQ-0001" in text and "EARS" in text and "matches no" in text, text


def test_every_faulty_requirement_is_named_in_one_refusal(tmp_path):
    _spec(
        tmp_path,
        "f.md",
        "## REQ-0001 A\n\n"
        + _fields(status="x")
        + "\n## REQ-0002 B\n\n"
        + _fields(why=None),
    )
    policy = _policy(_ROWS)
    with pytest.raises(tr.TraceError) as caught:
        tr.check_fields(tr.read_specs(str(tmp_path), policy), policy)
    text = str(caught.value)
    assert "REQ-0001" in text and "REQ-0002" in text, text


@pytest.mark.parametrize(
    "body, what",
    [
        (_fields() + "- Status: accepted\n", "defined twice"),
        ("- EARS:\n", "no text"),
        ("- Rationale:no space\n", "no text"),
    ],
)
def test_a_malformed_field_line_is_refused_with_its_line(tmp_path, body, what):
    _spec(tmp_path, "f.md", "## REQ-0001 A thing\n\n" + body)
    with pytest.raises(tr.TraceError) as caught:
        tr.read_specs(str(tmp_path), _policy(_ROWS))
    assert "docs/specs/f.md:" in str(caught.value), caught.value
    assert what in str(caught.value), caught.value


def test_a_field_line_outside_a_requirement_defines_nothing(tmp_path):
    _spec(
        tmp_path, "f.md", "- Status: not a field here\n\n## REQ-0001 A\n\n" + _fields()
    )
    policy = _policy(_ROWS)
    catalogue = tr.read_specs(str(tmp_path), policy)
    tr.check_fields(catalogue, policy)
    assert list(catalogue.requirements) == ["REQ-0001"]
    assert catalogue.requirements["REQ-0001"].fields["Status"] == "implemented"


def test_a_fenced_field_line_defines_nothing(tmp_path):
    with pytest.raises(tr.TraceError, match="Rationale"):
        _checked(tmp_path, _fields(why=None) + "```\n- Rationale: fenced\n```\n")


def test_the_field_vocabularies_are_refused_by_their_dotted_key_when_wrong():
    shipped = _shipped()
    row = shipped["ears_patterns"][0]
    for bad in ([], "x", [""], ["a", "a"], ["a b"], [3], None):
        _refused(dict(shipped, statuses=bad), "statuses")
    for bad in (
        [],
        {},
        [row, dict(row)],
        [dict(row, opener="")],
        [dict(row, opener="A B")],
        [dict(row, separator="")],
        [dict(row, separator=3)],
        [{k: v for k, v in row.items() if k != "opener"}],
        [dict(row, extra=1)],
        [dict(row, pattern="")],
        ["x"],
    ):
        _refused(dict(shipped, ears_patterns=bad), "ears_patterns")
    for bad in ("", " ", "two words", 3, None):
        _refused(dict(shipped, ears_modal=bad), "ears_modal")


# ------------------------------------------- the review's reproductions


def test_an_empty_field_line_outside_a_requirement_is_not_judged(tmp_path):
    _spec(
        tmp_path,
        "f.md",
        "# Background\n\n- Status:\n- EARS:\n- Rationale:x\n\n"
        "## REQ-0001 A\n\n" + _fields(),
    )
    policy = _policy(_ROWS)
    catalogue = tr.read_specs(str(tmp_path), policy)
    tr.check_fields(catalogue, policy)
    assert catalogue.requirements["REQ-0001"].fields == {
        "EARS": _STATEMENTS["ubiquitous"],
        "Status": "implemented",
        "Rationale": "Callers need it.",
    }


def test_an_empty_field_line_after_a_requirement_closed_is_not_judged(tmp_path):
    _spec(
        tmp_path,
        "f.md",
        "## REQ-0001 A\n\n" + _fields() + "\n## Notes\n\n- Status:\n",
    )
    policy = _policy(_ROWS)
    catalogue = tr.read_specs(str(tmp_path), policy)
    tr.check_fields(catalogue, policy)
    assert catalogue.requirements["REQ-0001"].fields["Status"] == "implemented"


@pytest.mark.parametrize(
    "heading",
    ["  ## Notes", "# Notes", "## Notes", "##"],
    ids=ascii,
)
@pytest.mark.parametrize("line", ["- Rationale: why", "- AC-1: moved."])
def test_a_sibling_heading_of_any_form_closes_the_open_requirement(
    tmp_path, heading, line
):
    body = _fields(why=None) + "\n" + heading + "\n\n" + line + "\n"
    _spec(tmp_path, "f.md", "## REQ-0001 A thing\n\n" + body)
    policy = _policy(_ROWS)
    if line.startswith("- AC-"):
        with pytest.raises(tr.TraceError, match="outside any requirement"):
            tr.read_specs(str(tmp_path), policy)
        return
    catalogue = tr.read_specs(str(tmp_path), policy)
    assert "Rationale" not in catalogue.requirements["REQ-0001"].fields
    with pytest.raises(tr.TraceError, match="no `- Rationale:"):
        tr.check_fields(catalogue, policy)


def test_a_deeper_heading_of_any_form_stays_inside_the_requirement(tmp_path):
    for heading in ("  ### Notes", "### Notes"):
        body = _fields(why=None) + "\n" + heading + "\n\n- Rationale: why\n"
        _spec(tmp_path, "f.md", "## REQ-0001 A thing\n\n" + body)
        policy = _policy(_ROWS)
        catalogue = tr.read_specs(str(tmp_path), policy)
        tr.check_fields(catalogue, policy)
        assert catalogue.requirements["REQ-0001"].fields["Rationale"] == "why"


# ------------------------------------------- the review's three reproductions


@pytest.mark.parametrize(
    "sentence",
    [
        "While enabled, when input arrives, the parser shall respond.",
        "When a name is given, if the name is empty, the parser shall respond.",
        "Where a value is given, while the parser is closed, the parser shall refuse.",
        "While when input arrives, the parser shall respond.",
        "If the name is empty, where a value is given, then the parser shall raise.",
    ],
    ids=ascii,
)
def test_a_sentence_that_combines_two_patterns_matches_none(sentence):
    assert tr.ears_pattern(sentence, _policy(_ROWS)) is None


def test_the_combined_rule_comes_from_the_configured_openers():
    # With the event row gone, "when" opens nothing, so it is only a word.
    shipped = _shipped()
    rows = [r for r in shipped["ears_patterns"] if r["pattern"] != "event-driven"]
    policy = _policy(_ROWS, ears_patterns=rows)
    sentence = "While enabled, when input arrives, the parser shall respond."
    assert tr.ears_pattern(sentence, policy) == "state-driven"


@pytest.mark.parametrize(
    "sentence",
    [
        "When the user asks if it is on, the parser shall respond.",
        "While the door is open, the parser is idle, the parser shall wait.",
        "When the name is given, the parser shall return a Thing, if it can.",
    ],
    ids=ascii,
)
def test_an_opener_word_inside_a_condition_is_not_a_second_pattern(sentence):
    assert tr.ears_pattern(sentence, _policy(_ROWS)) is not None


# ------------------------------------------- where a requirement's section ends
#
# Headings in a spec are ATX only, so the boundary is a line of `#` marks and
# nothing else. A line that could underline a paragraph (only `=` or only `-`)
# directly under a text line is refused rather than read, so no Markdown
# renderer can disagree with the gate about where a section ends.

_CLOSES = [
    "## Notes",
    "# Notes",
    "  ## Notes",
    "   ## Notes",
    "## Notes ##",
    "##",
    "# ",
    "##\t",
    "##  ",
    "  ##",
    "## ##",
    "##\tNotes",
]
_STAYS = [
    # a deeper heading is inside the section
    "### Notes",
    "  ### Notes",
    # not a heading at all
    "#hashtag",
    "####### seven",
    "    ## Notes",
    "\t## Notes",
    "```\n## Notes\n```",
    "```\ntext\n```\n---",
    "<!-- ## Notes -->",
    "> ## Notes",
    "> Notes\n> ---",
    "> ## Notes\n> ---",
    "- # Item",
    "> > # Item",
    # a break under a blank line, and the lines that are not underlines
    "Notes\n\n---",
    "Notes\n\n===",
    "Notes\n    ---",
    "Notes\n- - -",
    "Notes\n***",
    "Notes\n___",
    "| a |\n|---|\n| b |",
    "a | b\n--- | ---\nc | d",
    "---",
    "***",
    "___",
    "- - -",
    "* * *",
    "===",
    "=====",
]
# Each would be a setext heading or a break depending on the renderer, so the
# gate refuses it, whatever sits above it (the review's inputs among them).
_REFUSED = [
    "Notes\n---",
    "Notes\n===",
    "Notes\n--",
    "Notes\n-",
    "Notes\n=",
    "Notes\n---   ",
    "Notes\n  ---",
    "Notes\n   ===",
    "Line one\nLine two\n---",
    "Notes\n    more\n---",
    "Notes\n===\n---",
    "### Notes\n---",
    "### Notes\n===",
    ">\nNotes\n---",
    "- # Item\nNotes\n---",
    "> > # Item\nNotes\n---",
    "> Notes\n---",
    "- Notes\n---",
    "* Notes\n===",
    "1. Notes\n---",
    "- Notes\nmore\n---",
    "| a | b |\n---",
    "| a |\n|---|\n---",
    "a | b\n---",
    "  Notes\n---",
    "    code\n---",
    "[ref]: http://example.invalid\n---",
    "Notes\n> quote\n---",
    "Notes\n- item\n---",
    "- one\n-",
]


def _owner_of_rationale(tmp_path, block, gap="\n"):
    """REQ-0001 when its section still holds the Rationale line written under
    *block*, else None; the document must read either way."""
    body = _fields(why=None) + gap + block + "\n\n- Rationale: why\n"
    _spec(tmp_path, "f.md", "## REQ-0001 A thing\n\n" + body)
    found = tr.read_specs(str(tmp_path), _policy(_ROWS)).requirements["REQ-0001"]
    return "REQ-0001" if "Rationale" in found.fields else None


@pytest.mark.parametrize("block", _CLOSES, ids=ascii)
def test_a_heading_closes_the_requirement_section(tmp_path, block):
    assert _owner_of_rationale(tmp_path, block) is None


@pytest.mark.parametrize("block", _STAYS, ids=ascii)
def test_a_block_that_is_no_heading_leaves_the_requirement_section_open(
    tmp_path, block
):
    assert _owner_of_rationale(tmp_path, block) == "REQ-0001"


@pytest.mark.parametrize("block", _REFUSED, ids=ascii)
def test_a_line_that_could_underline_text_is_refused_with_its_fix(tmp_path, block):
    body = "## REQ-0001 A thing\n\n" + _fields(why=None) + "\n" + block + "\n\n"
    _spec(tmp_path, "f.md", body + "- Rationale: borrowed\n")
    with pytest.raises(tr.TraceError) as caught:
        tr.read_specs(str(tmp_path), _policy(_ROWS))
    said = str(caught.value)
    lines = body.split("\n")
    first = next(
        i
        for i, line in enumerate(lines)
        if i and lines[i - 1] and re.fullmatch(r" {0,3}(?:=+|-+) *", line)
    )
    # The frontmatter is four lines, and line numbers count from one.
    assert "docs/specs/f.md:%d" % (4 + first + 1) in said, said
    assert "ATX heading (## Title)" in said and "blank line" in said, said


def test_the_review_inputs_no_longer_merge_silently(tmp_path):
    # An underlined requirement heading was unreported and its criteria went to
    # the requirement above; now the underline is refused where it stands.
    for block in (">\nNotes\n---", "- # Item\nNotes\n---", "> > # Item\nNotes\n---"):
        body = "## REQ-0001 A thing\n\n" + _fields() + "\n" + block + "\n"
        _spec(tmp_path, "f.md", body + "\nREQ-0002 Other\n---\n\n- AC-1: x.\n")
        with pytest.raises(tr.TraceError, match="ATX heading"):
            tr.read_specs(str(tmp_path), _policy(_ROWS))


def test_a_document_of_another_kind_is_not_held_to_the_heading_grammar(tmp_path):
    _spec(tmp_path, "notes.md", "Notes\n---\n\ntext\n", kind="guide")
    _spec(tmp_path, "f.md", "## REQ-0001 A thing\n\n" + _fields())
    assert "REQ-0001" in tr.read_specs(str(tmp_path), _policy(_ROWS)).requirements


def test_a_criterion_under_an_empty_heading_is_outside_every_requirement(tmp_path):
    _spec(
        tmp_path, "f.md", "## REQ-0001 A thing\n\n" + _fields() + "\n##\n\n- AC-1: x.\n"
    )
    with pytest.raises(tr.TraceError, match="outside any requirement"):
        tr.read_specs(str(tmp_path), _policy(_ROWS))


def test_the_underlined_requirement_heading_is_refused(tmp_path):
    _spec(tmp_path, "f.md", "REQ-0001 A thing\n---\n\n" + _fields())
    with pytest.raises(tr.TraceError, match="ATX heading"):
        tr.read_specs(str(tmp_path), _policy(_ROWS))


def test_the_frontmatter_closing_rule_is_not_an_underline(tmp_path):
    # The spec's frontmatter ends `kind: spec` then `---`: read as an
    # underline it would be refused. The body below it is read, and it is the
    # body's first line that sits right under the closing rule.
    _spec(tmp_path, "f.md", "## REQ-0001 A thing\n\n" + _fields())
    policy = _policy(_ROWS)
    found = tr.read_specs(str(tmp_path), policy)
    assert list(found.requirements) == ["REQ-0001"]
    tr.check_fields(found, policy)


@pytest.mark.parametrize("rule", ["---", "===", "-"])
def test_a_rule_as_the_first_body_line_has_no_text_above_it(tmp_path, rule):
    # Directly under the frontmatter's closing rule, whose line above is the
    # frontmatter's last key: that is no text line of the body.
    _spec(tmp_path, "f.md", rule + "\n\n## REQ-0001 A thing\n\n" + _fields())
    found = tr.read_specs(str(tmp_path), _policy(_ROWS))
    assert list(found.requirements) == ["REQ-0001"]


# ------------------------------------------- the loader declares the new keys


@pytest.mark.parametrize(
    "key,type_",
    [
        ("statuses", "list_of_str"),
        ("ears_patterns", "list_of_object"),
        ("ears_modal", "nonempty_str"),
    ],
)
def test_a_field_vocabulary_has_a_required_keys_row_the_shipped_value_meets(key, type_):
    # load_policy stays the validator of what a vocabulary holds; the row says
    # the key exists, its JSON type, and that it has no default.
    import config_loader

    rows = {row.path: row for row in config_loader.KEYS}
    row = rows[("traceability", key)]
    assert row.type == type_ and row.required, row
    assert config_loader.TYPES[row.type][0](_shipped()[key])


def test_policy_paths_are_declared_and_resolved_by_the_loader(monkeypatch):
    import config_loader

    expected = {(tr.BLOCK, name) for name in tr._BLOCK_KEYS}
    assert expected <= {row.path for row in config_loader.KEYS}
    original = config_loader.resolve
    seen = []

    def resolve(*args, **kwargs):
        seen.extend(row.path for row in args[1])
        return original(*args, **kwargs)

    monkeypatch.setattr(config_loader, "resolve", resolve)
    tr.load_policy({tr.BLOCK: _shipped()})
    assert expected <= set(seen)
