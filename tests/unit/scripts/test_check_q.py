"""
title: Unit — check_structure check_Q (references and changelog grammar)
kind: tests
layer: n/a
summary: check_Q errors when a document's outbound reference names nothing — a relative Markdown link (file, directory, or `#anchor`) whose target does not exist, or a `§N` section citation that no numbered heading answers. The configured changelog grammar requires one title, release headings and category headings; missing history and deeper headings fail. Rendered template text and generated-project settings pass. Links inside fenced or inline code are syntax illustrations, not references, and are not checked. A path that is a dangling symlink is no inventory entry for checks Q, R and T: it fails as a missing target and is reported once as a dangling symlink however many of them walk it. A line that opens or closes a merge conflict is an error naming its file and line in every text file a commit could carry (a document body, front matter, a source file, an untracked file, a file under a directory the walks skip), a half-resolved hunk included; a setext underline, a marker inside a line, a binary file, an ignored file and a symlink are not.
"""

import copy
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))
sys.path.insert(0, str(_ROOT / "tests"))

import check_structure as cs  # noqa: E402

import hermetic_git  # noqa: E402

pytestmark = pytest.mark.unit

# The section sign, spelled as an escape: check_Q reads this file's SOURCE too,
# and a literal sign inside a fixture would be a citation the real tree must answer.
_S = "\u00a7"

_CONVENTIONS = "# Conventions\n\n## 1. Frontmatter\n\ntext\n\n## 2. Taxonomy\n\ntext\n"


def _tree_of(files):
    """Every path a walk would see: the files plus each ancestor directory."""
    tree = set()
    for relpath in files:
        tree.add(relpath)
        parts = relpath.split("/")
        for i in range(1, len(parts)):
            tree.add("/".join(parts[:i]))
    return tree


def _find(files, extra_paths=()):
    """files: {relpath: text}. extra_paths: non-text entries (dirs, binaries) the
    tree also holds. -> check_Q's error strings."""
    return cs._crossref_findings(files, _tree_of(files) | set(extra_paths))


def test_numbered_heading_refuses_overlong_number_with_source(monkeypatch):
    monkeypatch.setattr(cs, "errors", [])
    findings = _find(
        {
            "docs/target.md": "\n## " + "9" * 5000 + ". Title\n",
            "use.md": "see docs/target.md " + _S + "1\n",
        }
    )
    assert any("docs/target.md:2:" in e for e in findings + cs.errors)


def test_citation_refuses_overlong_number_with_source():
    findings = _find(
        {"use.md": "\nsee " + _S + "9" * 5000 + "\n", "CONVENTIONS.md": _CONVENTIONS}
    )
    assert len(findings) == 1, findings
    assert "use.md:2:" in findings[0] and "section" in findings[0]


def test_four_digit_section_numbers_still_resolve():
    assert (
        _find({"doc.md": "## 9999. Title\n", "use.md": "doc.md " + _S + "9999\n"}) == []
    )


def test_five_digit_citation_is_not_truncated_to_four_digits():
    findings = _find(
        {"doc.md": "## 1234. Title\n", "use.md": "doc.md " + _S + "12345\n"}
    )
    assert len(findings) == 1 and "use.md:1:" in findings[0], findings


# --- relative links -----------------------------------------------------------


def test_a_link_to_an_existing_sibling_passes():
    assert _find({"docs/a.md": "see [b](b.md)\n", "docs/b.md": "# B\n"}) == []


def test_a_link_to_a_missing_file_errors_with_the_resolved_path():
    errs = _find({"docs/a.md": "see [b](../guides/b.md)\n"})
    assert len(errs) == 1, errs
    assert "docs/a.md:1" in errs[0] and "../guides/b.md" in errs[0]
    assert (
        "guides/b.md" in errs[0]
    )  # the resolved path, so the reader need not compute it


def test_a_link_to_a_directory_passes_when_the_directory_exists():
    files = {"docs/a.md": "see [pkg](../src/backend/pkg/)\n"}
    assert _find(files, extra_paths={"src", "src/backend", "src/backend/pkg"}) == []


def test_a_root_relative_link_resolves_from_the_repository_root():
    assert (
        _find({"docs/deep/a.md": "[c](/CONVENTIONS.md)\n", "CONVENTIONS.md": "x\n"})
        == []
    )


def test_a_link_that_escapes_the_repository_errors():
    errs = _find({"a.md": "[x](../../etc/passwd)\n"})
    assert len(errs) == 1 and "escapes" in errs[0], errs


def test_an_image_link_is_a_link():
    errs = _find({"a.md": "![diagram](img/arch.png)\n"})
    assert len(errs) == 1 and "img/arch.png" in errs[0], errs


def test_a_link_title_and_angle_brackets_are_not_part_of_the_target():
    files = {"a.md": '[b](<b.md> "the B doc")\n', "b.md": "x\n"}
    assert _find(files) == []


@pytest.mark.parametrize(
    "target",
    ["https://example.org/x.md", "http://h/", "mailto:a@b.c", "ftp://h/f"],
)
def test_urls_are_not_relative_links(target):
    assert _find({"a.md": "[x](%s)\n" % target}) == []


def test_every_dead_link_is_reported_with_its_own_line():
    errs = _find({"a.md": "[x](one.md)\n\n[y](two.md)\n"})
    assert sorted(e.split(":")[1] for e in errs) == ["1", "3"]


# --- anchors -----------------------------------------------------------------


def test_an_anchor_to_a_heading_in_the_target_passes():
    files = {
        "a.md": "[b](b.md#the-second-part)\n",
        "b.md": "# B\n\n## The second part\n",
    }
    assert _find(files) == []


def test_an_anchor_to_a_missing_heading_errors():
    errs = _find({"a.md": "[b](b.md#nope)\n", "b.md": "# B\n"})
    assert len(errs) == 1 and "#nope" in errs[0] and "b.md" in errs[0], errs


def test_a_same_document_anchor_resolves_against_its_own_headings():
    assert _find({"a.md": "## Setup\n\n[up](#setup)\n"}) == []
    errs = _find({"a.md": "## Setup\n\n[up](#teardown)\n"})
    assert len(errs) == 1 and "#teardown" in errs[0], errs


@pytest.mark.parametrize(
    "heading, anchor",
    [
        ("## [Unreleased]", "unreleased"),
        ("## [0.1.0] — 2026-09-02", "010--2026-09-02"),
        (
            "## The `__init__.py` boundary rule (the important one)",
            "the-__init__py-boundary-rule-the-important-one",
        ),
        ("## 3. Triggers vs doers", "3-triggers-vs-doers"),
        ("## Closing hashes ##", "closing-hashes"),
    ],
)
def test_anchors_follow_the_renderers_slug_rule(heading, anchor):
    """GitHub's rule: lowercase, drop everything but word characters, spaces and
    hyphens, then spaces become hyphens. Backticks and brackets vanish."""
    assert cs._heading_slug(heading) == anchor


def test_duplicate_headings_get_numbered_anchors():
    files = {"a.md": "[x](b.md#notes-1)\n", "b.md": "## Notes\n\n## Notes\n"}
    assert _find(files) == []


def test_a_heading_inside_a_code_fence_is_not_an_anchor():
    files = {"a.md": "[x](b.md#fake)\n", "b.md": "```\n## Fake\n```\n"}
    errs = _find(files)
    assert len(errs) == 1 and "#fake" in errs[0], errs


# --- what is NOT a reference -------------------------------------------------


def test_a_link_inside_a_fenced_code_block_is_an_illustration():
    files = {"a.md": "```md\n[x](nowhere.md)\n```\n\n~~~\n[y](nowhere.md)\n~~~\n"}
    assert _find(files) == []


@pytest.mark.parametrize("start", ["<details>", "<x-panel>"])
def test_a_link_after_blank_line_html_is_checked(start):
    files = {"a.md": start + "\n```\n\n[x](gone.md)"}
    assert len(files) == 1
    errs = _find(files)
    assert len(errs) == 1, errs
    assert "a.md:4" in errs[0] and "gone.md" in errs[0], errs


def test_a_link_inside_an_inline_code_span_is_an_illustration():
    assert _find({"a.md": "write `[text](path.md)` to link\n"}) == []


def test_link_text_that_is_itself_code_still_leaves_the_target_checked():
    """`[`b.md`](b.md)` is the house style for a path link: the span is the
    text, the target is outside it and must resolve."""
    errs = _find({"a.md": "[`b.md`](b.md)\n"})
    assert len(errs) == 1 and "b.md" in errs[0], errs


def test_jinja_twins_are_not_scanned_for_links():
    """A twin's rendered links are the generation tests' business; unrendered
    `{% if %}` blocks around a pruned doc are not dead links."""
    assert _find({"README.md.jinja": "{% if x %}[g](docs/g.md){% endif %}\n"}) == []


# --- section citations ---------------------------------------------------------


def test_a_section_citation_that_conventions_answers_passes():
    files = {
        "CONVENTIONS.md": _CONVENTIONS,
        "docs/a.md": "see CONVENTIONS " + _S + "2 and (" + _S + "1)\n",
    }
    assert _find(files) == []


def test_a_section_citation_nothing_answers_errors_naming_what_exists():
    files = {"CONVENTIONS.md": _CONVENTIONS, "docs/a.md": "see " + _S + "7\n"}
    errs = _find(files)
    assert len(errs) == 1, errs
    assert "docs/a.md:1" in errs[0] and _S + "7" in errs[0] and "1, 2" in errs[0]


def test_citations_are_checked_in_code_and_config_not_only_prose():
    """A section citation in a docstring or a Makefile help string rots exactly as one in
    a guide does — and check_structure's own docstring cites sections."""
    files = {
        "CONVENTIONS.md": _CONVENTIONS,
        "src/a.py": '"""\ntitle: x\nsummary: y (' + _S + '9)\n"""\n',
        "Makefile": "advise: ## smells (CONVENTIONS " + _S + "8)\n",
        "config/x.example.yaml": "# " + _S + "2 is fine\n",
    }
    errs = _find(files)
    assert sorted(e.split(":")[0] for e in errs) == ["Makefile", "src/a.py"], errs


def test_a_citation_naming_another_document_resolves_against_that_document():
    files = {
        "CONVENTIONS.md": _CONVENTIONS,
        "docs/style.md": "## 1. Names\n\n## 2. Layout\n\n## 3. Errors\n",
        "docs/a.md": "as docs/style.md " + _S + "3 says\n",
    }
    assert _find(files) == []
    files["docs/a.md"] = "as docs/style.md " + _S + "4 says\n"
    errs = _find(files)
    assert len(errs) == 1 and "docs/style.md" in errs[0] and _S + "4" in errs[0], errs


def test_conventions_own_citations_resolve_against_itself():
    conv = _CONVENTIONS + "\nsee " + _S + "1 above and " + _S + "2\n"
    assert _find({"CONVENTIONS.md": conv}) == []


def test_a_citation_with_no_conventions_file_at_all_errors():
    """Absent is not silent here: a citation TO a file is broken when the file
    is gone, and CONVENTIONS.md ships verbatim into every generated project."""
    errs = _find({"docs/a.md": "see " + _S + "2\n"})
    assert len(errs) == 1 and "CONVENTIONS.md" in errs[0], errs


def test_a_section_sign_without_a_number_is_prose():
    files = {
        "CONVENTIONS.md": _CONVENTIONS,
        "docs/a.md": "write `" + _S + "N` after the rule\n",
    }
    assert _find(files) == []


def test_a_bare_tree_with_no_references_is_silent():
    assert _find({"README.md": "hello\n", "src/a.py": "X = 1\n"}) == []


# --- review round: the citation grammar as the house actually writes it -------


def test_a_named_citation_with_the_path_in_backticks_targets_that_document():
    """A backticked path and then section 4: the house puts paths in code spans, so the name and
    the sign are separated by a backtick. Silently falling back to CONVENTIONS
    here would be a green that checked the wrong file."""
    files = {
        "CONVENTIONS.md": _CONVENTIONS,
        "docs/style.md": "## 1. A\n",
        "docs/a.md": "see `docs/style.md` " + _S + "4\n",
    }
    errs = _find(files)
    assert len(errs) == 1 and "docs/style.md" in errs[0] and _S + "4" in errs[0], errs


def test_a_named_citation_with_a_comma_targets_that_document():
    files = {
        "CONVENTIONS.md": _CONVENTIONS,
        "docs/style.md": "## 1. A\n",
        "docs/a.md": "see docs/style.md, " + _S + "4\n",
    }
    assert len(_find(files)) == 1


def test_a_named_citation_wrapped_across_a_line_break_keeps_its_document():
    files = {
        "CONVENTIONS.md": _CONVENTIONS,
        "docs/style.md": "## 1. A\n",
        "docs/a.md": "as docs/style.md\n" + _S + "4 says\n",
    }
    errs = _find(files)
    assert len(errs) == 1 and "docs/style.md" in errs[0] and "docs/a.md:2" in errs[0], (
        errs
    )


def test_a_citation_to_a_document_with_no_numbered_headings_says_so():
    files = {
        "CONVENTIONS.md": "# Conventions\n\nno numbers here\n",
        "docs/a.md": "see " + _S + "2\n",
    }
    errs = _find(files)
    assert (
        len(errs) == 1
        and "no numbered heading" in errs[0]
        and "present:" not in errs[0]
    ), errs


def test_a_named_citation_to_a_document_that_does_not_exist_names_both_places_tried():
    files = {
        "CONVENTIONS.md": _CONVENTIONS,
        "docs/a.md": "see docs/nope.md " + _S + "1\n",
    }
    errs = _find(files)
    assert (
        len(errs) == 1
        and "docs/nope.md" in errs[0]
        and "root" in errs[0]
        and "docs/" in errs[0]
    ), errs


# --- review round: fences, comments, encodings, anchors --------------------------


def test_a_longer_fence_is_not_closed_by_a_shorter_one_inside_it():
    """CommonMark: a ```` block closes only on four or more backticks, so the ```
    shown inside it is content — and links inside are still illustrations."""
    text = "````md\n```\n[x](nowhere.md)\n```\n````\n\n[y](gone.md)\n"
    errs = _find({"a.md": text})
    assert len(errs) == 1 and "gone.md" in errs[0] and "a.md:7" in errs[0], errs


def test_a_link_inside_an_html_comment_is_not_a_link():
    assert _find({"a.md": "<!-- [x](nowhere.md) -->\n<!--\n[y](gone.md)\n-->\n"}) == []


def test_a_percent_encoded_target_resolves_to_the_decoded_path():
    assert _find({"a.md": "[x](my%20doc.md)\n", "my doc.md": "x\n"}) == []


def test_an_angle_bracket_target_may_contain_a_space():
    assert _find({"a.md": "[x](<my doc.md>)\n", "my doc.md": "x\n"}) == []


def test_a_single_quoted_link_title_is_not_part_of_the_target():
    assert _find({"a.md": "[b](b.md 'the B doc')\n", "b.md": "x\n"}) == []


@pytest.mark.parametrize(
    "heading, anchor",
    [
        ("## _Private_ things", "private-things"),
        ("## [Setup](setup.md) first", "setup-first"),
        ("## Keep `snake_case` here", "keep-snake_case-here"),
    ],
)
def test_anchors_see_the_rendered_heading_not_its_markup(heading, anchor):
    assert cs._heading_slug(heading) == anchor


def test_an_explicit_html_anchor_is_an_anchor():
    files = {"a.md": "[x](b.md#custom)\n", "b.md": '<a id="custom"></a>\n\n# B\n'}
    assert _find(files) == []


def test_a_setext_heading_is_an_anchor():
    files = {"a.md": "[x](b.md#the-title)\n", "b.md": "The title\n=========\n\ntext\n"}
    assert _find(files) == []


@pytest.mark.parametrize("underline", ["---", "==="])
@pytest.mark.parametrize("anchor, valid", [("first-second", True), ("second", False)])
def test_setext_anchor_uses_the_complete_paragraph(underline, anchor, valid):
    files = {"a.md": "first\nsecond\n" + underline + "\n\n[x](#" + anchor + ")\n"}
    assert bool(_find(files)) is not valid


@pytest.mark.parametrize(
    "block",
    [
        "| row |",
        "- item",
        "1. item",
        "> quote",
        "    code",
        "\tcode",
        "```\nfenced\n```",
        "<div>\nhtml\n</div>",
        "[ref]: target.md",
        "- item\n  continued",
        "> quote\nlazy continuation",
    ],
)
def test_dashes_after_a_nonparagraph_do_not_make_a_heading(block):
    assert not cs._anchors("\n" + block + "\n---\n")


def test_setext_paragraph_keeps_its_first_line_and_depth():
    lines = ["", "first", "second", "---"]
    assert list(cs._markdown_headings(lines)) == [(2, 2, "first second")]


@pytest.mark.parametrize(
    "definition",
    [
        "[ref]: target.md",
        "[ref]: <target.md>",
        '[ref]: target.md "title"',
        "[ref]: target.md 'title'",
        "[ref]: target.md (title)",
        "[ref]: a(b(c))",
        r"[ref]: a\(b",
        "[ref]:\n  <target.md>",
        '[ref]: target.md\n  "title"',
        "[ref]: target.md\n  'title'",
        "[ref]: target.md\n  (title)",
        '[ref]: <target.md> "multi\nline title"',
    ],
)
def test_complete_reference_definitions_are_not_setext_headings(definition):
    assert not cs._anchors("\n" + definition + "\n---\n")
    assert cs._anchors("\n" + definition + "\nprose\n---\n") == {"prose"}


@pytest.mark.parametrize(
    "prose",
    [
        "[note]: this is prose",
        "[ref]: <target.md> trailing",
        '[ref]: target.md "title" trailing',
        "[ref]: target.md 'title' trailing",
        "[ref]: target.md (title) trailing",
        "[ref]: <not closed",
        "[ref]: unbalanced(open",
        "[ref]:",
        "[ref]: <bad<angle>>",
        "[]: target.md",
        "[ ]: target.md",
    ],
)
def test_reference_like_prose_keeps_its_setext_anchor(prose):
    anchor = cs._heading_slug(prose)
    assert cs._anchors("\n" + prose + "\n---\n") == {anchor}
    assert _find({"a.md": "\n" + prose + "\n---\n\n[ok](#" + anchor + ")"}) == []


@pytest.mark.parametrize("row", ["one | two", "one | two |", "one \\| two | three"])
def test_table_rows_without_outer_pipes_are_not_setext_headings(row):
    assert not cs._anchors("\nhead | head\n--- | ---\n" + row + "\n---\n")


@pytest.mark.parametrize(
    "table",
    [
        "a | b\n--|--",
        "| a | b |\n|---|---|",
        "a \\| b | c\n--|--",
        "| a \\| b | c |\n|---|---|",
        "a \\\\| b\n--|--",
        "| a |\n|---|",
        "a | b \\|\n--|--",
    ],
)
@pytest.mark.parametrize("underline", ["===", "---"])
def test_table_block_keeps_rows_without_pipes(table, underline):
    assert cs._anchors(table + "\nbar\n" + underline) == set()


@pytest.mark.parametrize("table", ["a | b\n--|--", "| a | b |\n|---|---|"])
@pytest.mark.parametrize(
    "following",
    [
        "\n\nreal\n---",
        "\n# real",
        "\n2. real\n   ---",
        "\n> real\n> ---",
        "\n---\nreal\n===",
        "\n> quote\n\nreal\n---",
        "\n- item\n\nreal\n---",
        "\n2. item\n\nreal\n---",
        "\n```\ncode\n```\nreal\n---",
        "\n<div>\nhtml\n</div>\n\nreal\n---",
    ],
)
def test_table_ends_before_a_blank_line_or_new_block(table, following):
    assert cs._anchors(table + "\nbar" + following) == {"real"}


@pytest.mark.parametrize(
    "text, anchor",
    [
        ("a | b | c\n--|--\nbar\n===", "a--b--c------bar"),
        ("a \\| b | c\n--|--|--\nbar\n===", "a--b--c--------bar"),
        ("| a | b |\n|---|\nbar\n===", "bar"),
    ],
)
def test_unequal_header_and_delimiter_cell_counts_are_not_tables(text, anchor):
    assert cs._anchors(text) == {anchor}


@pytest.mark.parametrize("marker", ["2.", "9)", "123."])
def test_noninitial_ordered_marker_stays_in_a_setext_paragraph(marker):
    assert cs._anchors("foo\n" + marker + " bar\n---") == {
        cs._heading_slug("foo " + marker + " bar")
    }


def test_a_pipe_in_ordinary_prose_keeps_its_setext_anchor():
    assert cs._anchors("\none | two\n---\n") == {"one--two"}


@pytest.mark.parametrize("indent", ["    ", "\t"])
def test_indented_code_cannot_start_a_table_that_hides_a_later_heading(indent):
    text = "\n" + indent + "head | head\n" + indent + "--- | ---\nprose | row\n---\n"
    assert cs._anchors(text) == {"prose--row"}


@pytest.mark.parametrize("last", ["*second*", "+second", "-second", "#second"])
def test_setext_final_line_can_start_with_inline_punctuation(last):
    heading = "first\n" + last + "\n---\n"
    assert list(cs._markdown_headings(heading.splitlines())) == [
        (1, 2, "first " + last)
    ]


@pytest.mark.parametrize("text", [">     code\n> ---", "-     code\n  ---"])
def test_container_indented_code_cannot_be_a_setext_heading(text):
    assert not cs._anchors(text)


def test_a_long_link_list_is_read_once_per_definition(monkeypatch):
    """Rereading earlier definitions for each later line made the scan cubic."""
    calls = []
    real = cs._reference_definition_lines

    def counted(lines):
        calls.append(len(lines))
        return real(lines)

    monkeypatch.setattr(cs.markdown_reader, "_reference_definition_lines", counted)
    total = 60
    lines = ["[l%d]: /url/%d" % (i, i) for i in range(total)]
    assert list(cs._markdown_headings([*lines, "Heading", "---"])) == [
        (total + 1, 2, "Heading")
    ]
    assert calls
    assert sum(calls) <= 5 * total


def test_a_wrapped_definition_title_is_not_settled_before_it_closes():
    lines = ["[a]: /url", '"first', 'second"', "Heading", "---"]
    assert list(cs._markdown_headings(lines)) == [(4, 2, "Heading")]


def test_a_frontmatter_closer_is_not_a_setext_heading():
    fm = "---\ntitle: T\n---\n\n# B\n"
    assert "title-t" not in cs._anchors(fm)


# --- review round: symlinked twins ----------------------------------------------


def test_a_dead_anchor_reached_through_a_symlinked_twin_is_still_dead():
    """ALIAS.md -> AGENTS.md: the text is scanned once (as AGENTS.md), but a link
    TO ALIAS.md#nope must still be checked against that same text."""
    files = {
        "AGENTS.md": "# Rules\n",
        "ALIAS.md": "# Rules\n",
        "docs/a.md": "[r](../ALIAS.md#nope)\n",
    }
    errs = cs._crossref_findings(
        files, _tree_of(files), scan={"AGENTS.md", "docs/a.md"}
    )
    assert len(errs) == 1 and "#nope" in errs[0], errs


def test_dead_link_and_anchor_messages_carry_a_remedy_and_the_anchors_that_exist():
    errs = _find(
        {"a.md": "[b](b.md#nope)\n[c](c.md)\n", "b.md": "## Setup\n\n## Teardown\n"}
    )
    anchor = [e for e in errs if "#nope" in e][0]
    assert "setup" in anchor and "teardown" in anchor and "--" in anchor, anchor
    assert all("--" in e for e in errs), errs


def test_vendored_trees_are_ignored_directories():
    assert {".tox", ".nox", "htmlcov", ".eggs"} <= cs.IGNORE_DIRS


def test_a_link_inside_a_wrapped_code_span_is_not_a_reference():
    # Per line, "`a" and "[l](dead.md)`" each held one backtick and paired with
    # none, so the dead link inside the wrapped span was read as a reference.
    assert _find({"a.md": "Lead `a\nb [l](dead.md)` c.\n"}) == []


def test_a_link_after_a_wrapped_code_span_is_still_checked():
    errs = _find({"a.md": "Lead `a\nb` then [l](dead.md).\n"})
    assert errs and "dead.md" in errs[0], errs


# --- changelog heading grammar ------------------------------------------------


def _changelog_check(tmp_path, monkeypatch, text, change=None):
    manifest = copy.deepcopy(cs.config_loader.read(str(_ROOT)))
    if change:
        change(manifest)
    (tmp_path / "config").mkdir()
    (tmp_path / "config/project.json").write_text(json.dumps(manifest))
    if text is not None:
        (tmp_path / "CHANGELOG.md").write_text(text)
    monkeypatch.setattr(cs, "ROOT", str(tmp_path))
    monkeypatch.setattr(cs, "_CONFIG_READ", {})
    monkeypatch.setattr(cs, "errors", [])
    cs.check_Q()
    return cs.errors


def test_changelog_reports_each_unknown_category(tmp_path, monkeypatch):
    errors = _changelog_check(
        tmp_path, monkeypatch, "# History\n\n### Surprise\n\n### Other\n"
    )
    assert len(errors) == 2, errors
    assert "CHANGELOG.md:3:" in errors[0]
    assert "CHANGELOG.md:5:" in errors[1]


@pytest.mark.parametrize(
    "heading",
    ["## Something", "#### Fixed", "##### Added", "###### Security", "   #### Fixed"],
)
def test_changelog_refuses_release_labels_and_deep_headings(
    tmp_path, monkeypatch, heading
):
    errors = _changelog_check(tmp_path, monkeypatch, "# History\n\n" + heading)
    assert len(errors) == 1 and "CHANGELOG.md:3:" in errors[0], errors


@pytest.mark.parametrize("text", [None, "", "Plain text\n", "## [Unreleased]\n"])
def test_changelog_requires_file_and_one_title(tmp_path, monkeypatch, text):
    errors = _changelog_check(tmp_path, monkeypatch, text)
    assert errors and all("CHANGELOG.md:" in error for error in errors), errors


def _drop_changelog_block(manifest):
    del manifest["changelog"]


def test_changelog_rule_is_owed_only_where_declared_or_kept(tmp_path, monkeypatch):
    # A tree with neither the block nor the file (a test's toy tree) owes
    # nothing, as check_Z is silent with neither a work_naming block nor a
    # plan doc.
    assert _changelog_check(tmp_path, monkeypatch, None, _drop_changelog_block) == []


def test_a_kept_changelog_with_no_declared_grammar_is_refused(tmp_path, monkeypatch):
    errors = _changelog_check(
        tmp_path, monkeypatch, "# History\n", _drop_changelog_block
    )
    assert errors and all("changelog.headings" in e for e in errors), errors


@pytest.mark.parametrize(
    "text",
    [
        "# History\n\n## [Unreleased]\n\n### Added\n\n"
        "## [1.2.3] — 2030-01-02\n\n### Security\n",
        "# History\n\n```md\n### Unknown\n#### Deep\n```\n",
        "History\n=======\n\n[Unreleased]\n------------\n",
        "# History ###\n\n## [Unreleased] ##\n\n### Added ###\n",
        "   # History\n\n  ## [Unreleased]\n\n ### Added\n",
    ],
)
def test_changelog_valid_controls(tmp_path, monkeypatch, text):
    assert _changelog_check(tmp_path, monkeypatch, text) == []


def test_changelog_rendered_template_passes(tmp_path, monkeypatch):
    source = _ROOT / "CHANGELOG.md.jinja"
    if not source.exists():
        source = _ROOT / "CHANGELOG.md"
    rendered = source.read_text().replace("{{ project_title }}", "Example")
    assert _changelog_check(tmp_path, monkeypatch, rendered) == []


@pytest.mark.parametrize("heading", ["# Second", "Second\n======", "Bad release\n---"])
def test_changelog_judges_setext_depth_and_duplicate_title(
    tmp_path, monkeypatch, heading
):
    errors = _changelog_check(tmp_path, monkeypatch, "# History\n\n" + heading)
    assert len(errors) == 1 and "CHANGELOG.md:3:" in errors[0], errors


def test_changelog_vocabulary_and_release_shape_come_from_config(tmp_path, monkeypatch):
    def change(manifest):
        manifest["changelog"] = {
            "headings": {
                "categories": ["Custom"],
                "unreleased": "Next",
                "release_pattern": r"Version ([0-9]+)",
            }
        }

    assert (
        _changelog_check(
            tmp_path,
            monkeypatch,
            "# History\n\n## Next\n\n## Version 42\n\n### Custom\n",
            change,
        )
        == []
    )


@pytest.mark.parametrize(
    "block",
    [None, {}, {"categories": []}, {"categories": "Added"}],
)
def test_changelog_malformed_grammar_names_key(tmp_path, monkeypatch, block):
    def change(manifest):
        manifest["changelog"] = {"headings": block}

    errors = _changelog_check(tmp_path, monkeypatch, "# History\n", change)
    assert errors and all("changelog.headings" in error for error in errors), errors


@pytest.mark.parametrize(
    "key, value",
    [
        ("categories", []),
        ("categories", ["Added", "added"]),
        ("categories", [" Added"]),
        ("categories", ["Added\nFixed"]),
        ("unreleased", "\n"),
        ("release_pattern", "["),
        ("release_pattern", "release without capture"),
        ("release_pattern", "(two)(captures)"),
    ],
)
def test_changelog_invalid_grammar_value_names_key(tmp_path, monkeypatch, key, value):
    def change(manifest):
        manifest["changelog"]["headings"][key] = value

    errors = _changelog_check(tmp_path, monkeypatch, "# History\n", change)
    assert errors and all("changelog.headings." + key in error for error in errors)


def test_changelog_fragment_folders_belong_to_heading_vocabulary(tmp_path):
    import assemble_fragments

    manifest = copy.deepcopy(cs.config_loader.read(str(_ROOT)))
    headings = manifest["changelog"]["headings"]["categories"]
    assert all(
        name.casefold() in {heading.casefold() for heading in headings}
        for name in manifest["changelog_fragments"]["categories"]
    )
    manifest["changelog_fragments"]["categories"].append("stray")
    manifest["changelog_fragments"]["folder"] = "changelog.d"
    manifest["changelog_fragments"]["unsectioned"] = "general"
    for name in ["general", *manifest["changelog_fragments"]["categories"]]:
        (tmp_path / "changelog.d" / name).mkdir(parents=True)
    (tmp_path / "CHANGELOG.md").write_text("# History\n\n## [Unreleased]\n")
    (tmp_path / "config").mkdir()
    (tmp_path / "config/project.json").write_text(json.dumps(manifest))
    with pytest.raises(
        assemble_fragments.FragmentError, match="changelog_fragments.categories"
    ):
        assemble_fragments.changelog_plan(tmp_path, None, None)


def test_assembler_reads_configured_release_pattern_for_replay(tmp_path):
    import assemble_fragments

    manifest = copy.deepcopy(cs.config_loader.read(str(_ROOT)))
    manifest["changelog"]["headings"]["release_pattern"] = r"Version ([0-9]+)"
    manifest["changelog_fragments"] = {
        "folder": "changelog.d",
        "categories": ["fixed"],
        "unsectioned": "general",
    }
    (tmp_path / "config").mkdir()
    (tmp_path / "config/project.json").write_text(json.dumps(manifest))
    (tmp_path / "changelog.d/general").mkdir(parents=True)
    folder = tmp_path / "changelog.d/fixed"
    folder.mkdir()
    (folder / ("000001-" + "a" * 32 + ".part")).write_text("- published\n")
    (tmp_path / "CHANGELOG.md").write_text(
        "# History\n\n## [Unreleased]\n\n## Version 42\n\n- published\n"
    )
    with pytest.raises(
        assemble_fragments.FragmentError, match="already released in version 42"
    ):
        assemble_fragments.changelog_plan(tmp_path, None, None)


def test_the_guide_quotes_the_configured_changelog_headings():
    """deterministic-checks.md names the categories and unreleased text config declares."""
    import io

    import config_loader

    categories, unreleased, _release = config_loader.changelog_headings(
        config_loader.read(str(_ROOT)), stream=io.StringIO()
    )
    guide = (_ROOT / "docs/guides/deterministic-checks.md").read_text("utf-8")
    prose = " ".join(guide.split())
    quoted = ", ".join("`%s`" % name for name in categories[:-1])
    quoted += " and `%s`" % categories[-1]
    assert "`changelog.headings.categories`: %s." % quoted in prose
    assert "The shipped release texts are `%s` and" % unreleased in prose


# --- an inventory entry is a file that exists, not a link to nothing ------------


@pytest.fixture
def _tree_state(monkeypatch):
    """run_checks rebinds module state; monkeypatch restores keel's afterwards."""
    for name in ("ROOT", "errors", "warnings", "GOVERNED"):
        monkeypatch.setattr(cs, name, getattr(cs, name))
    monkeypatch.setattr(cs, "_CONFIG_READ", dict(cs._CONFIG_READ))
    monkeypatch.setattr(cs, "_READ_REPORTED", set(cs._READ_REPORTED))
    monkeypatch.setattr(cs, "_PARSE_REPORTED", set(cs._PARSE_REPORTED))
    monkeypatch.setattr(cs, "_CONFIG_REFUSALS", {})


_CATALOGUE = "| Script | Gate? |\n|---|---|\n| `scripts/probe.py` | report |\n"


def _inventory_tree(tmp_path, dangling):
    """A tree whose README links to docs/probe.md, whose practice names
    scripts/probe.py and whose catalogue lists scripts/probe.py; each of those
    paths is a dangling symlink when *dangling*, else a real file."""
    for name in ("docs", "scripts", "config"):
        (tmp_path / name).mkdir()
    (tmp_path / "README.md").write_text("[probe](docs/probe.md)\n", encoding="utf-8")
    (tmp_path / "docs" / "guides").mkdir()
    (tmp_path / "docs" / "guides" / "deterministic-checks.md").write_text(
        _CATALOGUE, encoding="utf-8"
    )
    (tmp_path / "config" / "practices.json").write_text(
        json.dumps(
            {"practices": [{"id": "p", "enforced_by": ["script:scripts/probe.py"]}]}
        ),
        encoding="utf-8",
    )
    for rel in ("docs/probe.md", "scripts/probe.py"):
        path = tmp_path / rel
        if dangling:
            os.symlink(str(tmp_path / "nowhere" / rel), str(path))
        else:
            path.write_text("", encoding="utf-8")


def _messages(tmp_path, monkeypatch, letters):
    checks = {"Q": cs.check_Q, "R": cs.check_R, "T": cs.check_T}
    monkeypatch.setattr(cs, "CHECKS", tuple((c, checks[c]) for c in letters))
    return [m for _l, _t, m in cs.run_checks(str(tmp_path), project_checks=False)]


def test_files_that_exist_are_inventory(tmp_path, monkeypatch, _tree_state):
    _inventory_tree(tmp_path, dangling=False)
    found = _messages(tmp_path, monkeypatch, "QRT")
    assert not [m for m in found if "probe" in m], found


@pytest.mark.parametrize(
    "letter, needle",
    [
        ("Q", "docs/probe.md"),
        ("R", "scripts/probe.py"),
        ("T", "scripts/probe.py"),
    ],
)
def test_a_dangling_symlink_is_no_inventory_entry(
    tmp_path, monkeypatch, _tree_state, letter, needle
):
    _inventory_tree(tmp_path, dangling=True)
    found = [m for m in _messages(tmp_path, monkeypatch, letter) if "probe" in m]
    assert any(
        "does not exist" in m or "dead link" in m or "no such" in m for m in found
    ), found


def test_a_dangling_symlink_is_reported_once_across_the_checks_that_walk_it(
    tmp_path, monkeypatch, _tree_state
):
    _inventory_tree(tmp_path, dangling=True)
    found = _messages(tmp_path, monkeypatch, "QRT")
    mine = [m for m in found if "dangling symlink" in m and "probe.py" in m]
    assert len(mine) == 1, found


@pytest.mark.parametrize("release", [False, True])
def test_assembler_uses_configured_changelog_headings(tmp_path, monkeypatch, release):
    import assemble_fragments

    manifest = copy.deepcopy(cs.config_loader.read(str(_ROOT)))
    manifest["changelog"]["headings"]["unreleased"] = "[Pending]"
    manifest["changelog"]["headings"]["categories"] = ["API"]
    manifest["changelog_fragments"] = {
        "folder": "changelog.d",
        "categories": ["api"],
        "unsectioned": "general",
    }
    (tmp_path / "config").mkdir()
    (tmp_path / "config/project.json").write_text(json.dumps(manifest))
    (tmp_path / "changelog.d/general").mkdir(parents=True)
    folder = tmp_path / "changelog.d/api"
    folder.mkdir()
    (folder / ("000001-" + "b" * 32 + ".part")).write_text("- public interface\n")
    (tmp_path / "CHANGELOG.md").write_text("# History\n\n## [Pending]\n")
    writes, _ = assemble_fragments.changelog_plan(
        tmp_path, "1.2.3" if release else None, "2026-12-22" if release else None
    )
    output, text = writes[0]
    assert "### API\n" in text
    output.write_text(text)
    monkeypatch.setattr(cs, "ROOT", str(tmp_path))
    monkeypatch.setattr(cs, "_CONFIG_READ", {})
    monkeypatch.setattr(cs, "errors", [])
    cs.check_Q()
    assert cs.errors == []


def test_assembler_refuses_release_outside_configured_pattern(tmp_path):
    import assemble_fragments

    manifest = copy.deepcopy(cs.config_loader.read(str(_ROOT)))
    manifest["changelog"]["headings"]["release_pattern"] = r"Version ([0-9]+)"
    manifest["changelog_fragments"] = {
        "folder": "changelog.d",
        "categories": ["fixed"],
        "unsectioned": "general",
    }
    (tmp_path / "config").mkdir()
    (tmp_path / "config/project.json").write_text(json.dumps(manifest))
    (tmp_path / "changelog.d/general").mkdir(parents=True)
    folder = tmp_path / "changelog.d/fixed"
    folder.mkdir()
    (folder / ("000001-" + "c" * 32 + ".part")).write_text("- repair\n")
    (tmp_path / "CHANGELOG.md").write_text("# History\n\n## [Unreleased]\n")
    with pytest.raises(assemble_fragments.FragmentError, match="release_pattern"):
        assemble_fragments.changelog_plan(tmp_path, "1.2.3", "2026-12-22")


# Spelled as repetitions, so this file holds no line the rule refuses.
_OPEN, _SPLIT, _CLOSE = "<" * 7, "=" * 7, ">" * 7
_HUNK = "%s before updating\nours\n%s\ntheirs\n%s after updating\n" % (
    _OPEN,
    _SPLIT,
    _CLOSE,
)


def _repo(tmp_path, files, *, git=True):
    for name, content in files.items():
        path = tmp_path / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(content if isinstance(content, bytes) else content.encode())
    if git:
        work = tmp_path.parent / (tmp_path.name + "-git")
        work.mkdir()
        env = hermetic_git.git_env(work)
        subprocess.run(["git", "init", "-q"], cwd=tmp_path, env=env, check=True)
    return tmp_path


def _markers(root, monkeypatch):
    return [m for m in _messages(root, monkeypatch, "Q") if "merge-conflict" in m]


@pytest.mark.parametrize(
    "name, text, line",
    [
        ("README.md", "# Title\n\nBody.\n" + _HUNK, 4),
        ("src/pkg/README.md", "---\ntitle: T\n" + _HUNK + "---\n\n# T\n", 3),
        ("src/pkg/mod.py", '"""Doc."""\n' + _HUNK, 2),
        ("notes.txt", _HUNK.replace("\n", "\r\n"), 1),
        ("Makefile", "all:\n" + _HUNK, 2),
        # Half resolved: the opener and the separator are gone, or the closer is.
        ("docs/half.md", "ours\ntheirs\n%s after updating\n" % _CLOSE, 3),
        ("docs/half2.md", "%s before updating\nours\n" % _OPEN, 1),
        (".hidden/config.yml", _HUNK, 1),
        ("latin.txt", b"caf\xe9\n" + _HUNK.encode(), 2),
    ],
)
def test_a_leftover_conflict_marker_names_its_file_and_line(
    tmp_path, monkeypatch, _tree_state, name, text, line
):
    root = _repo(tmp_path / "t", {"clean.md": "# Clean\n", name: text})
    found = _markers(root, monkeypatch)
    assert len(found) == 1, found
    assert found[0].startswith("%s:%d: " % (name, line)), found


@pytest.mark.parametrize(
    "name, text",
    [
        ("setext.md", "Title\n%s\n\nBody\n" % _SPLIT),
        ("quoted.py", 'M = "%s before\\n%s\\n%s after"\n' % (_OPEN, _SPLIT, _CLOSE)),
        ("indented.md", "    " + _HUNK.replace("\n", "\n    ")),
        ("glued.txt", "%sx\n%s\n%sy\n" % (_OPEN, _SPLIT, _CLOSE)),
        ("longer.txt", "%s<\n%s>\n" % (_OPEN, _CLOSE)),
        ("image.bin", b"\x89PNG\x00\n" + _HUNK.encode()),
    ],
)
def test_marker_characters_that_are_no_marker_pass(
    tmp_path, monkeypatch, _tree_state, name, text
):
    assert _markers(_repo(tmp_path / "t", {name: text}), monkeypatch) == []


def test_a_file_no_commit_carries_is_not_judged(tmp_path, monkeypatch, _tree_state):
    root = _repo(
        tmp_path / "t", {".gitignore": "out/\n", "out/log.txt": _HUNK, "real.md": "x\n"}
    )
    os.symlink(str(root / "out" / "log.txt"), str(root / "link.txt"))
    assert _markers(root, monkeypatch) == []


def test_conflict_markers_are_judged_before_git_init(
    tmp_path, monkeypatch, _tree_state
):
    root = _repo(tmp_path / "t", {"docs/a.md": _HUNK}, git=False)
    found = _markers(root, monkeypatch)
    assert len(found) == 1, found
    assert found[0].startswith("docs/a.md:1: "), found
