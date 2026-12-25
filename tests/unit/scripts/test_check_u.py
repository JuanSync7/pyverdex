"""
title: Unit — check_structure check_U (policy documents are reachable)
kind: tests
layer: n/a
summary: A practice whose enforcement IS a document is unenforceable if no agent ever reads that document. check_U holds every `doc:` mechanism in config/practices.json to one hop from the root AGENTS.md, the file always in an agent's context: named there, or named in a document named there. Measured before the rule landed: python-style.md was named directly and coding-practices.md at one hop, while docs/guides/doc-style.md — the canonical statement of how documentation is written, cited by four practices — was reachable from nothing an agent reads automatically.
"""

import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))

import check_structure as cs  # noqa: E402
import config_loader  # noqa: E402

pytestmark = pytest.mark.unit

_S = "§"  # spelled as an escape: check_Q reads this file's source too


def _registry(*refs):
    return {
        "practices": [{"id": "p%d" % i, "enforced_by": [r]} for i, r in enumerate(refs)]
    }


def _find(registry, docs):
    return cs._policy_reachability_findings(registry, docs)


# --- reachability ---------------------------------------------------------------


def test_a_policy_named_directly_in_the_agent_rules_passes():
    docs = {
        "AGENTS.md": "Write to `docs/guides/style.md`.\n",
        "docs/guides/style.md": "# S\n",
    }
    assert _find(_registry("doc:docs/guides/style.md"), docs) == []


def test_a_policy_named_one_hop_away_passes():
    """AGENTS.md names python-style.md, which names its twin. An agent told to open
    the first is handed the second."""
    docs = {
        "AGENTS.md": "Write Python to `docs/guides/python-style.md`.\n",
        "docs/guides/python-style.md": "Its twin is `docs/guides/doc-style.md`.\n",
        "docs/guides/doc-style.md": "# D\n",
    }
    assert _find(_registry("doc:docs/guides/doc-style.md"), docs) == []


def test_a_policy_two_hops_away_errors():
    """Two hops is not discoverable: nothing an agent reads by default leads there."""
    docs = {
        "AGENTS.md": "See `docs/guides/a.md`.\n",
        "docs/guides/a.md": "See `docs/guides/b.md`.\n",
        "docs/guides/b.md": "See `docs/guides/c.md`.\n",
        "docs/guides/c.md": "# C\n",
    }
    errs = _find(_registry("doc:docs/guides/c.md"), docs)
    assert (
        len(errs) == 1 and "docs/guides/c.md" in errs[0] and "AGENTS.md" in errs[0]
    ), errs


def test_a_policy_nothing_names_errors_naming_the_practice_and_the_remedy():
    docs = {"AGENTS.md": "Nothing here.\n", "docs/guides/doc-style.md": "# D\n"}
    errs = _find(_registry("doc:docs/guides/doc-style.md"), docs)
    assert len(errs) == 1
    assert "p0" in errs[0] and "docs/guides/doc-style.md" in errs[0] and "--" in errs[0]


@pytest.mark.parametrize("path", ["x.md", "policy guide.md"])
def test_a_leading_space_preserves_the_unreachable_policy_finding(path):
    docs = {"AGENTS.md": "Nothing here.\n", path: "# Policy\n"}
    expected = _find(_registry("doc:" + path), docs)
    assert len(expected) == 1 and path in expected[0], expected
    assert _find(_registry("doc:  " + path), docs) == expected


@pytest.mark.parametrize("path", ["x.md", "policy guide.md"])
def test_a_reachable_leading_space_policy_passes(path):
    docs = {"AGENTS.md": "Read [policy](<" + path + ">).\n", path: "# Policy\n"}
    assert path in cs._document_references("AGENTS.md", docs["AGENTS.md"], set(docs))
    assert _find(_registry("doc:  " + path), docs) == []


@pytest.mark.parametrize("path", ["x.md", "policy guide.md"])
def test_check_t_and_u_resolve_the_same_whitespace_and_section_path(path):
    docs = {"AGENTS.md": "Nothing here.\n", path: "## 4. Policy\n"}
    ref = "doc:  " + path + " " + _S + "4\t"
    read_paths = []

    def sections_of(document):
        read_paths.append(document)
        return {4}

    assert (
        cs._mechanism_findings(_registry(ref), set(), set(docs), set(), sections_of)
        == []
    )
    assert read_paths == [path]
    expected = _find(_registry("doc:" + path), docs)
    assert len(expected) == 1 and path in expected[0], expected
    assert _find(_registry(ref), docs) == expected


def test_the_section_suffix_is_not_part_of_the_path():
    docs = {
        "AGENTS.md": "Read `docs/guides/style.md`.\n",
        "docs/guides/style.md": "# S\n",
    }
    assert _find(_registry("doc:docs/guides/style.md " + _S + "4"), docs) == []


def test_every_unreachable_policy_is_reported_once_not_once_per_practice():
    """Four practices cite doc-style.md sections; the fix is one edit, so it is
    one finding."""
    docs = {"AGENTS.md": "\n", "docs/guides/d.md": "# D\n"}
    reg = _registry(*["doc:docs/guides/d.md " + _S + str(n) for n in (2, 4, 5, 6)])
    errs = _find(reg, docs)
    assert len(errs) == 1 and "p0, p1, p2, p3" in errs[0], errs


# --- what counts as naming a document -------------------------------------------


def test_a_markdown_link_counts_as_a_reference():
    docs = {
        "AGENTS.md": "See [the guide](docs/guides/style.md).\n",
        "docs/guides/style.md": "# S\n",
    }
    assert _find(_registry("doc:docs/guides/style.md"), docs) == []


def test_a_relative_link_from_a_guide_resolves_to_its_target():
    docs = {
        "AGENTS.md": "Read `docs/guides/python-style.md`.\n",
        "docs/guides/python-style.md": "and [its twin](doc-style.md)\n",
        "docs/guides/doc-style.md": "# D\n",
    }
    assert _find(_registry("doc:docs/guides/doc-style.md"), docs) == []


def test_a_reference_inside_a_fenced_block_is_an_illustration_and_does_not_count():
    docs = {
        "AGENTS.md": "```\nsee docs/guides/style.md\n```\n",
        "docs/guides/style.md": "# S\n",
    }
    errs = _find(_registry("doc:docs/guides/style.md"), docs)
    assert len(errs) == 1, errs


# --- what the check does not police ---------------------------------------------


@pytest.mark.parametrize(
    "ref",
    [
        "check:CHECK-O",
        "script:scripts/x.py",
        "test:tests/x.py",
        "make:verify",
        "ruff:B904",
    ],
)
def test_only_doc_mechanisms_are_held_to_reachability(ref):
    assert _find(_registry(ref), {"AGENTS.md": "\n"}) == []


def test_a_policy_document_that_does_not_exist_is_check_ts_business_not_this_one():
    """check_T already errors on a doc: path that is not in the tree; reporting it
    twice would make one edit look like two defects."""
    assert _find(_registry("doc:docs/guides/gone.md"), {"AGENTS.md": "\n"}) == []


# --- absent is not broken --------------------------------------------------------


def test_no_practices_registry_is_silent():
    assert _find({}, {"AGENTS.md": "\n"}) == []


def test_no_agent_rules_file_is_silent():
    """A tree with no root AGENTS.md has no always-in-context surface to hold
    anything to; check_I and check_B own that absence."""
    assert (
        _find(_registry("doc:docs/guides/style.md"), {"docs/guides/style.md": "# S\n"})
        == []
    )


@pytest.mark.parametrize("has_policy", [False, True])
def test_a_nonstring_ref_gets_a_grammar_finding_before_prefix_or_path(has_policy):
    member = []
    for _ in range(config_loader.JSON_MAX_DEPTH + 1):
        member = [member]
    assert config_loader.quoted(member) == "<hidden: nested too deep to show>"
    docs = {"AGENTS.md": ""}
    if has_policy:
        docs["docs/guides/style.md"] = "# S\n"
    errs = _find(_registry(member), docs)
    assert len(errs) == 1 and "grammar" in errs[0], errs


def test_a_nonstring_id_gets_a_grammar_finding_before_collection():
    member = []
    for _ in range(config_loader.JSON_MAX_DEPTH + 1):
        member = [member]
    assert config_loader.quoted(member) == "<hidden: nested too deep to show>"
    reg = {"practices": [{"id": member, "enforced_by": ["doc:d.md"]}]}
    errs = _find(reg, {"AGENTS.md": "", "d.md": "# D\n"})
    assert len(errs) == 1 and "id" in errs[0] and "grammar" in errs[0], errs


def test_a_nonlist_enforced_by_is_owned_by_check_t():
    reg = {"practices": [{"id": "p", "enforced_by": 1}]}
    assert _find(reg, {"AGENTS.md": ""}) == []
    errs = cs._mechanism_findings(reg, set(), set(), set(), lambda _: None)
    assert len(errs) == 1 and "list" in errs[0], errs


def test_a_section_fault_does_not_also_report_an_unreachable_policy():
    assert _find(_registry("doc:d.md " + _S + "x"), {"AGENTS.md": "", "d.md": ""}) == []
