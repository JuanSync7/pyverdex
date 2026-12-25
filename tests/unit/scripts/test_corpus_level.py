"""
title: Unit — the level a file states on disk, read the corpus build's way
kind: tests
layer: n/a
summary: scripts/corpus_level.py `stated_now` reads a Markdown file's frontmatter or a Python module's docstring again and returns its own level followed by each README.md's on its chain, the list build_corpus ranks; it returns None, never a level, for no path, a missing file, bytes that are not UTF-8, a Markdown file with no frontmatter, a module that does not parse or has no docstring, and any other kind of file. A README that cannot be read passes on UNREADABLE_VISIBILITY. A symlinked doc also takes the README.md chain of the directory it really is in, so it is not served once that README turns confidential, and a doc and a README.md saved with a UTF-8 byte-order mark state their levels. build_corpus gives a node config_loader.chain_level of the same list, so the build and a reader that checks a file now cannot disagree on a file's level. Checkout callers must supply the naming rule; both-selector refusals name the absolute corpus checkout or the caller's directory for relative and bare paths without a host path.
"""

import json
import os
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))
sys.path.insert(0, str(_ROOT / "scripts" / "jobs"))

import build_corpus  # noqa: E402
import config_loader  # noqa: E402
import corpus_level  # noqa: E402

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("fault", [FileNotFoundError, NotADirectoryError])
def test_vanished_directory_is_absent_from_the_walk(tmp_path, monkeypatch, fault):
    gone = tmp_path / "gone"
    gone.mkdir()
    _write(tmp_path, "kept/doc.md", "body")
    scandir = os.scandir

    def listing(path):
        if os.fspath(path) == str(gone):
            raise fault(2, "directory disappeared", str(gone))
        return scandir(path)

    monkeypatch.setattr(os, "scandir", listing)
    walked = corpus_level.chain_walk(str(tmp_path), ())
    assert list(walked) == [str(tmp_path / "kept/doc.md")]


def test_unlistable_chain_is_a_named_refusal(tmp_path, monkeypatch):
    blocked = tmp_path / "aliases"
    blocked.mkdir()
    scandir = os.scandir

    def listing(path):
        if os.fspath(path) == str(blocked):
            raise PermissionError(13, "listing refused", str(blocked))
        return scandir(path)

    monkeypatch.setattr(os, "scandir", listing)
    with pytest.raises(OSError, match="aliases") as raised:
        corpus_level.chain_walk(str(tmp_path), ())
    assert type(raised.value).__name__ == "ChainWalkRefused"


def _write(root, rel, text):
    f = root / rel
    f.parent.mkdir(parents=True, exist_ok=True)
    f.write_text(text, encoding="utf-8")


def test_a_left_out_tree_is_recorded_root_relative_and_read_back(tmp_path):
    (tmp_path / "a" / "b").mkdir(parents=True)
    (tmp_path / "c").mkdir()
    real = os.path.realpath(str(tmp_path))
    dirs = [os.path.join(real, "c"), os.path.join(real, "a", "b")]
    record = corpus_level.leave_out_record(str(tmp_path), dirs)
    assert record == ["a/b", "c"]
    assert corpus_level.leave_out_from_record(str(tmp_path), record) == (
        os.path.join(real, "a", "b"),
        os.path.join(real, "c"),
    )
    assert corpus_level.leave_out_record(str(tmp_path), []) == []
    assert corpus_level.leave_out_from_record(str(tmp_path), []) == ()


def test_a_left_out_tree_that_cannot_change_a_walk_of_the_root_is_not_recorded(
    tmp_path,
):
    root = tmp_path / "root"
    (root / "in").mkdir(parents=True)
    real = os.path.realpath(str(root))
    outside = os.path.realpath(str(tmp_path)) + "/elsewhere"
    record = corpus_level.leave_out_record(
        str(root), [outside, real, os.path.join(real, "in")]
    )
    assert record == ["in"]


@pytest.mark.parametrize(
    "record",
    [
        "a",
        ["/a"],
        ["../a"],
        ["a/../b"],
        ["./a"],
        ["a//b"],
        [""],
        [1],
        ["b", "a"],
        ["a", "a"],
        None,
    ],
)
def test_a_record_that_is_not_a_sorted_list_of_relative_paths_is_refused(
    tmp_path, record
):
    with pytest.raises(ValueError):
        corpus_level.leave_out_from_record(str(tmp_path), record)


def test_the_chain_walk_never_enters_a_left_out_tree(tmp_path):
    _write(tmp_path, "docs/a.md", "---\ntitle: A\n---\n")
    _write(tmp_path, "ex/README.md", "---\ntitle: E\n---\n")
    left = (os.path.join(os.path.realpath(str(tmp_path)), "ex"),)
    every = corpus_level.chain_walk(str(tmp_path), ())
    kept = corpus_level.chain_walk(str(tmp_path), left)
    assert {os.path.relpath(p, str(tmp_path)) for v in every.values() for p in v} == {
        "docs/a.md",
        "ex/README.md",
    }
    assert [os.path.relpath(p, str(tmp_path)) for v in kept.values() for p in v] == [
        "docs/a.md"
    ]


def test_a_doc_states_its_own_level_then_each_readme_upward(tmp_path):
    _write(tmp_path, "README.md", "---\ntitle: R\nvisibility: internal\n---\n")
    _write(tmp_path, "docs/README.md", "---\ntitle: D\n---\n")
    _write(tmp_path, "docs/a.md", "---\ntitle: A\nvisibility: public\n---\n# A\n")
    assert corpus_level.stated_now(str(tmp_path), "docs/a.md") == [
        "public",
        None,
        "internal",
    ]


def test_a_module_states_its_level_in_its_docstring(tmp_path):
    _write(tmp_path, "src/m.py", '"""\ntitle: M\nvisibility: restricted\n"""\n')
    assert corpus_level.stated_now(str(tmp_path), "src/m.py") == ["restricted"]


def test_an_unreadable_readme_passes_on_the_marker(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "README.md").write_bytes(b"---\n\xff\n")
    _write(tmp_path, "docs/a.md", "---\ntitle: A\nvisibility: public\n---\n")
    got = corpus_level.stated_now(str(tmp_path), "docs/a.md")
    assert got == ["public", corpus_level.UNREADABLE_VISIBILITY]


@pytest.mark.parametrize(
    "rel, data",
    [
        ("", None),
        ("docs/gone.md", None),
        ("docs/a.md", b"---\ntitle: A\n---\n\xff\xfe"),
        ("docs/a.md", b"# A, no frontmatter\n"),
        ("src/m.py", b"def broken(:\n"),
        ("src/m.py", b"x = 1\n"),
        ("src/m.py", b'"""a\x00b"""\n'),
        ("data/a.json", b'{"visibility": "public"}\n'),
    ],
    ids=[
        "no-path",
        "missing",
        "not-utf8",
        "no-frontmatter",
        "syntax-error",
        "no-docstring",
        "nul-byte",
        "other-kind",
    ],
)
def test_no_level_that_can_be_read_is_none_never_a_level(tmp_path, rel, data):
    if data is not None:
        f = tmp_path / rel
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_bytes(data)
    assert corpus_level.stated_now(str(tmp_path), rel) is None


def test_the_build_and_the_disk_reader_agree_on_each_level(tmp_path):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "project.json").write_text(json.dumps({}))
    _write(tmp_path, "docs/README.md", "---\ntitle: D\nvisibility: confidential\n---\n")
    _write(
        tmp_path, "docs/a.md", "---\ntitle: A\nid: a\nvisibility: public\n---\n# A\n"
    )
    _write(
        tmp_path, "src/m.py", '"""\ntitle: M\nsummary: s.\nvisibility: public\n"""\n'
    )
    nodes = build_corpus.build_corpus(str(tmp_path))["nodes"]
    for path in ("docs/a.md", "src/m.py"):
        built = {n["visibility"] for n in nodes if n.get("path") == path}
        now = config_loader.chain_level(corpus_level.stated_now(str(tmp_path), path))
        assert built == {now}, path


_SERVED = frozenset({"public", "internal"})


def test_a_symlinked_doc_takes_its_real_directorys_readme_too(tmp_path):
    """A doc reached by a symlink in an open directory is ranked by the
    README.md chain of the directory it really is in as well, so it stops
    being served once that README turns confidential."""
    _write(tmp_path, "open/README.md", "---\ntitle: O\nvisibility: public\n---\n")
    _write(tmp_path, "secret/README.md", "---\ntitle: S\nvisibility: public\n---\n")
    _write(tmp_path, "secret/real.md", "---\ntitle: R\nvisibility: public\n---\n")
    (tmp_path / "open" / "link.md").symlink_to(tmp_path / "secret" / "real.md")
    node = {"visibility": "public"}

    def now():
        return corpus_level.stated_now(str(tmp_path), "open/link.md")

    assert now() == ["public", "public", "public"]
    assert config_loader.is_served_now(node, _SERVED, now())
    _write(
        tmp_path, "secret/README.md", "---\ntitle: S\nvisibility: confidential\n---\n"
    )
    assert now() == ["public", "public", "confidential"]
    assert not config_loader.is_served_now(node, _SERVED, now())


def test_a_file_saved_with_a_byte_order_mark_states_its_level(tmp_path):
    """A doc and a README.md saved with a UTF-8 BOM state their levels, as the
    corpus build reads them, rather than being read as having none."""
    bom = "﻿"
    _write(
        tmp_path, "docs/README.md", bom + "---\ntitle: D\nvisibility: restricted\n---\n"
    )
    _write(tmp_path, "docs/a.md", bom + "---\ntitle: A\nvisibility: public\n---\n# A\n")
    assert corpus_level.stated_now(str(tmp_path), "docs/a.md") == [
        "public",
        "restricted",
    ]


# ---- a corpus and the checkout its files are read in -----------------------


def test_a_root_gives_its_own_corpus_and_a_corpus_its_own_checkout(
    tmp_path, monkeypatch
):
    """The one is derived from the other, absolute, a relative one taken from
    the caller's directory; neither given is the default checkout's corpus."""
    monkeypatch.chdir(tmp_path)
    own = str(tmp_path / "b" / "wiki" / "corpus.json")
    (tmp_path / "b" / "wiki").mkdir(parents=True)
    Path(own).write_text("{}")
    assert corpus_level.checkout("b", None, "/x", name=config_loader.checkout_name) == (
        str(tmp_path / "b"),
        own,
    )
    assert corpus_level.checkout(
        None, "b/wiki/corpus.json", "/x", name=config_loader.checkout_name
    ) == (
        str(tmp_path / "b"),
        own,
    )
    assert corpus_level.checkout(
        None, None, str(tmp_path / "b"), name=config_loader.checkout_name
    ) == (
        str(tmp_path / "b"),
        own,
    )
    assert corpus_level.CORPUS_PATH == "wiki/corpus.json"


@pytest.mark.parametrize(
    "corpus",
    ["corpus.json", "b/corpus.json", "b/wiki/other.json", "b/docs/corpus.json"],
)
def test_a_corpus_outside_a_checkouts_wiki_is_refused(tmp_path, monkeypatch, corpus):
    """A corpus is read only where a checkout keeps it, so one anywhere else
    has no checkout to read its files in and is refused, naming the path and
    where a corpus lives."""
    monkeypatch.chdir(tmp_path)
    with pytest.raises(corpus_level.NotACheckout) as raised:
        corpus_level.checkout(None, corpus, "/x", name=config_loader.checkout_name)
    what, on, next_step = raised.value.parts
    assert on == f"{(tmp_path / corpus).parent.name}/{Path(corpus).name}"
    assert str(tmp_path) not in str(raised.value)
    assert "wiki/corpus.json" in next_step
    assert isinstance(raised.value, ValueError)


@pytest.mark.parametrize("link", ["wiki", "corpus"])
def test_a_symlinked_corpus_is_the_checkout_that_holds_the_link(
    tmp_path, monkeypatch, link
):
    """The checkout is worked out from the path as written, never with links
    resolved: `e/wiki` linked to a's wiki/, or `e/wiki/corpus.json` linked to
    a's corpus, is e's corpus, read with e's files, so a wiki/ linked to
    scratch stays its checkout's."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "a" / "wiki").mkdir(parents=True)
    (tmp_path / "a" / "wiki" / "corpus.json").write_text("{}")
    (tmp_path / "e").mkdir()
    if link == "wiki":
        (tmp_path / "e" / "wiki").symlink_to(tmp_path / "a" / "wiki")
    else:
        (tmp_path / "e" / "wiki").mkdir()
        (tmp_path / "e" / "wiki" / "corpus.json").symlink_to(
            tmp_path / "a" / "wiki" / "corpus.json"
        )
    assert corpus_level.checkout(
        None, "e/wiki/corpus.json", "/x", name=config_loader.checkout_name
    ) == (
        str(tmp_path / "e"),
        str(tmp_path / "e" / "wiki" / "corpus.json"),
    )


def test_an_empty_root_is_refused_not_read_as_the_default():
    """`root=""` is a root given blank, not a root left out, so it is refused
    rather than read as the default checkout."""
    with pytest.raises(corpus_level.NotACheckout) as raised:
        corpus_level.checkout("", None, "/x", name=config_loader.checkout_name)
    assert all(part.strip() for part in raised.value.parts)


def test_a_named_corpus_that_does_not_exist_is_refused(tmp_path, monkeypatch):
    """A corpus named in a folder that keeps none would answer from nothing
    with no sign, so it is refused, naming the path and how to build it; a
    root with no corpus yet still names its own."""
    monkeypatch.chdir(tmp_path)
    (tmp_path / "d").mkdir()
    with pytest.raises(corpus_level.NotACheckout) as raised:
        corpus_level.checkout(
            None, "d/wiki/corpus.json", "/x", name=config_loader.checkout_name
        )
    what, on, next_step = raised.value.parts
    assert on == "d/wiki/corpus.json"
    assert str(tmp_path) not in str(raised.value)
    assert "make site-data" in next_step
    assert corpus_level.checkout("d", None, "/x", name=config_loader.checkout_name) == (
        str(tmp_path / "d"),
        str(tmp_path / "d" / "wiki" / "corpus.json"),
    )


@pytest.mark.parametrize(
    "selection", ["absolute", "relative", "bare", "deeper", "other"]
)
def test_both_selectors_refusal_names_the_checkout(tmp_path, monkeypatch, selection):
    caller = tmp_path / "caller-checkout"
    caller.mkdir()
    monkeypatch.chdir(caller)
    corpus, expected = {
        "absolute": (
            str(tmp_path / "read-checkout" / "wiki" / "corpus.json"),
            "root reviewed-checkout, corpus read-checkout/wiki/corpus.json",
        ),
        "relative": (
            "wiki/corpus.json",
            "root reviewed-checkout, corpus caller-checkout/wiki/corpus.json",
        ),
        "bare": (
            "corpus.json",
            "root reviewed-checkout, corpus caller-checkout/corpus.json",
        ),
        "deeper": (
            "a/b/wiki/corpus.json",
            "root reviewed-checkout, corpus b/wiki/corpus.json",
        ),
        "other": (
            str(tmp_path / "read-checkout" / "wiki" / "other.json"),
            "root reviewed-checkout, corpus read-checkout/wiki/other.json",
        ),
    }[selection]
    with pytest.raises(corpus_level.NotACheckout) as raised:
        corpus_level.checkout(
            str(tmp_path / "reviewed-checkout"),
            corpus,
            "/x",
            name=config_loader.checkout_name,
        )
    what, on, next_step = raised.value.parts
    assert "not both" in what
    assert on == expected
    assert str(tmp_path) not in str(raised.value)
    assert "wiki/corpus.json" in next_step


def test_checkout_requires_the_naming_rule():
    """A new caller must supply the naming rule so it cannot leave it out
    and print a host path in a refusal."""
    with pytest.raises(TypeError, match="name"):
        corpus_level.checkout(None, None, "/x")


# --- the governed-document selection and the format stamp -------------------


@pytest.mark.parametrize(
    "text, expected",
    [
        ("---\ntitle: T\nkind: doc\n---\nbody\n", {"title": "T", "kind": "doc"}),
        ("---\ntitle: T\n  nested: x\n---\n", {"title": "T"}),
        ("no block\n", None),
        ("---\ntitle: T\n", None),
        ("---\n---\n", {}),
    ],
    ids=["keys", "nested-skipped", "no-block", "unclosed", "empty-block"],
)
def test_frontmatter_keys_is_none_without_a_closed_block(text, expected):
    assert corpus_level.frontmatter_keys(text) == expected


@pytest.mark.parametrize(
    "top, name, fm, governed",
    [
        ("", "README.md", None, True),
        ("src", "AGENTS.md", None, True),
        ("a/b", "CLAUDE.md", None, False),
        ("docs", "CLAUDE.md", None, False),
        ("test-docs", "CLAUDE.md", {"kind": "doc"}, False),
        ("docs", "any.md", None, True),
        ("test-docs", "any.md", {}, True),
        ("docs", "any.md.jinja", {"kind": "rules"}, False),
        ("agents", "x.tool.md", None, True),
        ("src", "x.tool.md", None, False),
        ("src", "notes.md", None, False),
        ("src", "notes.md", {"kind": "rules"}, False),
        ("src", "notes.md", {"kind": "doc"}, True),
        ("src", "notes.md", {"form": "guide"}, True),
        ("src", "notes.md.jinja", {"kind": "doc"}, True),
        ("docs", "image.png", {"kind": "doc"}, False),
        ("src", "mod.py", {"kind": "doc"}, False),
    ],
)
def test_is_governed_is_check_as_selection(top, name, fm, governed):
    assert corpus_level.is_governed(top, name, fm) is governed


def _block(*lines):
    return "---\n" + "".join(line + "\n" for line in lines) + "---\nbody\n"


@pytest.mark.parametrize(
    "text, expected",
    [
        (_block('"schema": keel-doc/1'), ['"schema"']),
        (_block("'schema': keel-doc/1"), ["'schema'"]),
        (_block('"schema" : keel-doc/1'), ['"schema"']),
        (_block("schema: keel-doc/1", '"schema": keel-doc/1'), ['"schema"']),
        (_block('"schema": keel-doc/1', "schema: keel-doc/1"), ['"schema"']),
        (_block('"schema": a', "'schema': b"), ['"schema"', "'schema'"]),
        (_block("schema: keel-doc/1"), []),
        (_block('  "schema": nested'), []),
        (_block("tags:", '  - "schema": x'), []),
        (_block("summary: |", '  "schema": in a block scalar'), []),
        (_block("\"schema': mismatched"), []),
        (_block('"schema: unterminated'), []),
        (_block('""schema"": twice'), []),
        (_block('"schemas": other'), []),
        (_block('title: the "schema": word'), []),
        ("no block\n", []),
        ('---\n"schema": keel-doc/1\n', []),
    ],
    ids=[
        "double",
        "single",
        "space-before-colon",
        "bare-then-quoted",
        "quoted-then-bare",
        "both-spellings",
        "bare-only",
        "indented",
        "list-item",
        "block-scalar-line",
        "mismatched-pair",
        "no-closing-quote",
        "two-pairs",
        "other-key",
        "value-holds-the-word",
        "no-block",
        "unclosed-block",
    ],
)
def test_quoted_top_level_keys_reports_the_keys_a_yaml_reader_reads_as_the_wanted_one(
    text, expected
):
    """The spelling a line-based reader does not see as the key but a YAML
    reader does: one pair of matching quotes removed, the line read as
    top_level_values reads it. The wanted key written bare is not reported."""
    assert corpus_level.quoted_top_level_keys(text, "schema") == expected


def test_quoted_top_level_keys_asks_for_the_key_it_is_given():
    text = _block('"title": T', "'schema': keel-doc/1")
    assert corpus_level.quoted_top_level_keys(text, "title") == ['"title"']
    assert corpus_level.quoted_top_level_keys(text, "schema") == ["'schema'"]


def test_a_quoted_key_that_holds_a_colon_is_one_key():
    text = _block('"custom:key": v', "'a:b' : w", '"open: x', "url: 'a:b'")
    assert list(corpus_level.frontmatter_key_lines(text)) == [
        (2, '"custom:key"', "v"),
        (3, "'a:b'", "w"),
        (4, '"open', "x"),
        (5, "url", "'a:b'"),
    ]
    assert corpus_level.quoted_top_level_keys(text) == ['"custom:key"', "'a:b'"]


@pytest.mark.parametrize(
    "key",
    ["'owner''s:team'", r'"owner\"s:team"', r'"owner\\\"s:team"'],
)
def test_escaped_quotes_do_not_end_a_quoted_frontmatter_key(key: str) -> None:
    text = "---\n" + key + ": ops\n---\n"
    assert list(corpus_level.frontmatter_key_lines(text)) == [(2, key, "ops")]
    assert corpus_level.quoted_top_level_keys(text) == [key]


def test_the_stamp_names_one_family_and_its_known_versions():
    assert corpus_level.DOC_FORMAT_FAMILY == "keel-doc"
    assert corpus_level.DOC_FORMAT_VERSIONS == (1,)
    assert corpus_level.doc_stamp() == "keel-doc/1"


def test_walk_markdown_lists_the_suffixes_it_is_given_outside_the_skipped_dirs(
    tmp_path,
):
    for rel in ("a.md", "d/b.md", "d/c.md.jinja", "d/e.txt", "node_modules/x.md"):
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x", encoding="utf-8")

    assert sorted(corpus_level.walk_markdown(str(tmp_path))) == ["a.md", "d/b.md"]
    assert sorted(corpus_level.walk_markdown(str(tmp_path), (".md.jinja",))) == [
        "d/c.md.jinja"
    ]


def test_walk_markdown_lists_a_link_to_a_file_as_a_file(tmp_path):
    (tmp_path / "real.md").write_text("x", encoding="utf-8")
    (tmp_path / "link.md").symlink_to(tmp_path / "real.md")

    assert sorted(corpus_level.walk_markdown(str(tmp_path))) == ["link.md", "real.md"]


def test_walk_markdown_leaves_out_the_one_directory_it_is_told_to(tmp_path):
    (tmp_path / "cache").mkdir()
    (tmp_path / "cache" / "a.md").write_text("x")
    (tmp_path / "pkg" / "cache").mkdir(parents=True)
    (tmp_path / "pkg" / "cache" / "b.md").write_text("x")
    (tmp_path / "c.md").write_text("x")
    leave_out = (os.path.realpath(str(tmp_path / "cache")),)

    walked = sorted(corpus_level.walk_markdown(str(tmp_path), (".md",), leave_out))

    assert walked == ["c.md", "pkg/cache/b.md"]
    assert corpus_level.walk_markdown(str(tmp_path), (".md",), ()) != walked


def test_walk_markdown_leaves_out_every_directory_it_is_told_to(tmp_path):
    for rel in ("one/a.md", "two/b.md", "keep/c.md"):
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x")
    leave_out = tuple(os.path.realpath(str(tmp_path / n)) for n in ("one", "two"))

    walked = corpus_level.walk_markdown(str(tmp_path), (".md",), leave_out)

    assert walked == ["keep/c.md"]


@pytest.mark.parametrize("call", ["walk_markdown", "is_left_out", "is_leave_out_dir"])
def test_a_bare_string_is_refused_as_the_collection_it_is_not(tmp_path, call):
    """`in` on a string is a substring test, which would leave out the wrong
    directories without a word."""
    leave_out = os.path.realpath(str(tmp_path))
    args = {
        "walk_markdown": (str(tmp_path), (".md",), leave_out),
        "is_left_out": (str(tmp_path), "a.md", leave_out),
        "is_leave_out_dir": (str(tmp_path), leave_out),
    }[call]
    with pytest.raises(TypeError):
        getattr(corpus_level, call)(*args)


def test_walk_markdown_of_the_left_out_directory_itself_lists_nothing(tmp_path):
    (tmp_path / "a.md").write_text("x")
    leave_out = (os.path.realpath(str(tmp_path)),)

    assert corpus_level.walk_markdown(str(tmp_path), (".md",), leave_out) == []


def _cache_tree(tmp_path):
    for rel in ("loop-cache/a.md", "pkg/loop-cache/a.md", "docs/a.md"):
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("x\n", encoding="utf-8")
    return (os.path.realpath(str(tmp_path / "loop-cache")),)


def test_is_left_out_agrees_with_what_walk_markdown_lists(tmp_path):
    """One rule for the walk and for a path git names: every file the walk
    lists is kept, and every file it does not list but the tree holds is out."""
    leave_out = _cache_tree(tmp_path)
    root = str(tmp_path)
    listed = set(corpus_level.walk_markdown(root, (".md",), leave_out))
    held = {"loop-cache/a.md", "pkg/loop-cache/a.md", "docs/a.md"}
    for rel in sorted(held):
        assert corpus_level.is_left_out(root, rel, leave_out) is (rel not in listed), (
            rel
        )
    assert listed == {"pkg/loop-cache/a.md", "docs/a.md"}


def test_is_left_out_is_false_with_nothing_declared(tmp_path):
    _cache_tree(tmp_path)
    assert corpus_level.is_left_out(str(tmp_path), "loop-cache/a.md", ()) is False


def test_is_left_out_follows_a_link_to_the_cache_by_real_path(tmp_path):
    leave_out = _cache_tree(tmp_path)
    (tmp_path / "alias").symlink_to(tmp_path / "loop-cache")
    # A link under another name is not the cache by name, and the walk does not
    # enter a link, so a path through it is a path git never lists as a file.
    assert corpus_level.is_leave_out_dir(str(tmp_path / "alias"), leave_out) is False
    assert corpus_level.is_leave_out_dir(str(tmp_path / "loop-cache"), leave_out)


def test_is_left_out_is_true_for_everything_when_the_root_is_the_cache(tmp_path):
    leave_out = _cache_tree(tmp_path)
    assert corpus_level.is_left_out(leave_out[0], "a.md", leave_out) is True


@pytest.mark.parametrize(
    "text, opens",
    [
        ("---\nk: v\n---\n", True),
        ("--- \nk: v\n---\n", True),
        ("---\t\nk: v\n---\n", True),
        ("----\nk: v\n---\n", False),
        ("---\r\nk: v\r\n---\r\n", True),
        ("--\nk: v\n---\n", False),
        (" ---\nk: v\n---\n", False),
        ("\n---\nk: v\n---\n", False),
        ("# T\n", False),
        ("", False),
    ],
)
def test_opens_frontmatter_is_the_one_rule_every_block_reader_uses(text, opens):
    """The four block readers answer from this predicate, so a writer that asks
    it cannot drift from the gate: each reader finds a block exactly when it says
    one opens (a closed block, here)."""
    assert corpus_level.opens_frontmatter(text) is opens
    assert (corpus_level.frontmatter_keys(text) is not None) is opens
    assert (corpus_level.top_level_values(text, "k") is not None) is opens
    assert (corpus_level.split_frontmatter(text)[0] is not None) is opens
    assert (corpus_level.quoted_top_level_keys(text, "k") == []) is True


def test_only_the_claude_md_file_is_the_import_stub():
    assert corpus_level.IMPORT_STUB_NAME == "CLAUDE.md"
    assert corpus_level.IMPORT_STUB_TEXT == "@AGENTS.md\n"
    assert corpus_level.is_import_stub("CLAUDE.md")
    for name in ("AGENTS.md", "README.md", "claude.md", "CLAUDE.md.jinja", "x.md"):
        assert not corpus_level.is_import_stub(name), name


def test_walk_markdown_never_lists_the_import_file(tmp_path):
    for rel in ("CLAUDE.md", "d/CLAUDE.md", "d/AGENTS.md"):
        path = tmp_path / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("@AGENTS.md\n", encoding="utf-8")

    assert corpus_level.walk_markdown(str(tmp_path)) == ["d/AGENTS.md"]


def test_the_corpus_has_no_node_for_the_import_file(tmp_path):
    (tmp_path / "AGENTS.md").write_text(
        "---\ntitle: Rules\nkind: rules\nsummary: s\n---\n# Rules\n",
        encoding="utf-8",
    )
    (tmp_path / "CLAUDE.md").write_text("@AGENTS.md\n", encoding="utf-8")

    ids = [n["node_id"] for n in build_corpus.build_corpus(str(tmp_path))["nodes"]]

    assert ids and not any("CLAUDE" in i for i in ids), ids


def test_served_chain_adds_the_readme_of_every_directory_a_link_reaches_the_file_by(
    tmp_path,
):
    _write(tmp_path, "a/doc.md", "---\ntitle: D\nvisibility: public\n---\n# D\n")
    _write(tmp_path, "z/README.md", "---\ntitle: Z\nvisibility: confidential\n---\n")
    os.symlink(str(tmp_path / "a" / "doc.md"), str(tmp_path / "z" / "alias.md"))
    root = str(tmp_path)
    walked = corpus_level.walked_paths(corpus_level.sorted_tree(root))
    chain = corpus_level.served_chain(os.path.join(root, "a", "doc.md"), root, walked)
    assert os.path.join(root, "z", "README.md") in chain
    assert os.path.join(root, "a", "README.md") in chain
    assert len(chain) == len(set(chain))
    own = corpus_level.readme_chain(os.path.join(root, "a", "doc.md"), root)
    assert os.path.join(root, "z", "README.md") not in own


def test_sorted_tree_sorts_and_never_enters_a_skipped_directory(tmp_path):
    for rel in ("b/two.md", "a/one.md", ".git/x.md", "node_modules/y.md", "top.md"):
        _write(tmp_path, rel, "x\n")
    seen = [
        (os.path.relpath(d, str(tmp_path)), names)
        for d, _, names in corpus_level.sorted_tree(str(tmp_path))
    ]
    assert seen == [(".", ["top.md"]), ("a", ["one.md"]), ("b", ["two.md"])]


def test_the_gate_and_the_live_reader_take_the_served_chain_from_one_function():
    import check_structure

    assert check_structure.served_chain is corpus_level.served_chain


def test_content_state_tells_a_clean_read_from_each_state_that_serves_nothing(tmp_path):
    _write(tmp_path, "a.md", "public\n")
    _write(tmp_path, "b.md", "secret\n")
    os.mkdir(str(tmp_path / "dir"))
    os.symlink(str(tmp_path / "nothing"), str(tmp_path / "dangling"))
    os.symlink("loop", str(tmp_path / "loop"))
    read = corpus_level.content_state(str(tmp_path / "a.md"))
    assert read[0] == corpus_level.CONTENT_READ and len(read[1]) == 64
    assert corpus_level.content_state(str(tmp_path / "b.md"))[1] != read[1]
    assert corpus_level.content_state(str(tmp_path / "a.md")) == read
    assert corpus_level.content_state(str(tmp_path / "gone")) == (
        corpus_level.CONTENT_ABSENT,
        "",
    )
    assert corpus_level.content_state(str(tmp_path / "dir")) == (
        corpus_level.CONTENT_DIRECTORY,
        "",
    )
    for name in ("dangling", "loop"):
        assert corpus_level.content_state(str(tmp_path / name)) == (
            corpus_level.CONTENT_DANGLING,
            "",
        ), name


@pytest.mark.skipif(os.geteuid() == 0, reason="root reads a file whatever its mode")
def test_content_state_names_a_file_it_may_not_read_unreadable(tmp_path):
    _write(tmp_path, "locked.md", "x\n")
    os.chmod(str(tmp_path / "locked.md"), 0)
    assert corpus_level.content_state(str(tmp_path / "locked.md")) == (
        corpus_level.CONTENT_UNREADABLE,
        "",
    )


def test_content_state_follows_the_bytes_not_the_times(tmp_path):
    """A rewrite of the same length with the modification time set back leaves
    size and mtime as they were; the digest still moves."""
    _write(tmp_path, "a.md", "visibility: public\n")
    path = str(tmp_path / "a.md")
    seen = os.stat(path)
    before = corpus_level.content_state(path)
    _write(tmp_path, "a.md", "visibility: secret\n")
    os.utime(path, ns=(seen.st_atime_ns, seen.st_mtime_ns))
    now = os.stat(path)
    assert (now.st_size, now.st_mtime_ns) == (seen.st_size, seen.st_mtime_ns)
    assert corpus_level.content_state(path) != before


def test_stated_now_given_the_walked_paths_reads_the_readme_of_a_linking_directory(
    tmp_path,
):
    _write(tmp_path, "a/doc.md", "---\ntitle: D\nvisibility: public\n---\n# D\n")
    _write(tmp_path, "z/README.md", "---\ntitle: Z\nvisibility: confidential\n---\n")
    os.symlink(str(tmp_path / "a" / "doc.md"), str(tmp_path / "z" / "alias.md"))
    root = str(tmp_path)
    walked = corpus_level.walked_paths(corpus_level.sorted_tree(root))
    assert corpus_level.stated_now(root, "a/doc.md") == ["public"]
    assert corpus_level.stated_now(root, "a/doc.md", walked) == [
        "public",
        "confidential",
    ]
    # The build ranks the node by this chain, so the two agree.
    nodes = build_corpus.build_corpus(root)["nodes"]
    guide = next(n for n in nodes if n["path"] == "a/doc.md")
    assert guide["visibility"] == "confidential"


@pytest.mark.parametrize(
    "opener,expected",
    [
        ("---", True),
        ("--- ", True),
        ("---\t", True),
        ("----", False),
        ("---x", False),
        (" ---", False),
    ],
)
def test_exact_frontmatter_opener(opener, expected):
    text = opener + "\nkind: doc\n---\n"
    assert corpus_level.opens_frontmatter(text) is expected
    assert (corpus_level.frontmatter_keys(text) is not None) is expected


def test_indented_and_prefix_closers_are_content():
    text = "---\n  ---\n---x\nkind: doc\n--- \n"
    assert corpus_level.frontmatter_keys(text)["kind"] == "doc"


@pytest.mark.parametrize("separator", ["\f", "\v", "\u2028", "\u2029", "\r"])
def test_frontmatter_opener_does_not_split_on_non_line_endings(separator):
    text = "---" + separator + "title: T\n---\n"
    assert not corpus_level.opens_frontmatter(text)
    assert corpus_level.frontmatter_keys(text) is None


@pytest.mark.parametrize(
    "template,fields,expected",
    [
        (False, "owner: one\n{% raw %}\nowner: two\n", [(4, "owner")]),
        (True, "owner: one\n{% raw %}\nowner: two\n{% endraw %}\n", [(4, "owner")]),
        (True, "{% if a %}\nowner: one\n{% else %}\nowner: two\n{% endif %}\n", []),
        (True, "owner: one\n{% if a %}\nowner: two\n{% endif %}\n", [(4, "owner")]),
        (
            True,
            "owner: one\n{% if a %}\ncustom: two\n{% endif %}\nowner: three\n",
            [(6, "owner")],
        ),
        (
            True,
            "{% if a %}\n{% if b %}\nowner: one\n{% else %}\nowner: two\n{% endif %}\n{% else %}\nowner: three\n{% endif %}\n",
            [],
        ),
        (
            True,
            "{% if a %}\nowner: one\n{% if b %}\nowner: two\n{% endif %}\n{% endif %}\n",
            [(5, "owner")],
        ),
    ],
)
def test_duplicate_frontmatter_keys_follow_branch_scope(template, fields, expected):
    assert (
        corpus_level.duplicate_frontmatter_keys(
            "---\n" + fields + "---\n", template=template
        )
        == expected
    )


def test_raw_template_content_cannot_reset_an_enclosing_branch():
    text = "---\n{% if a %}\nowner: one\n{% raw %}\n{% else %}\nowner: two\n{% endraw %}\n{% endif %}\n---\n"
    assert corpus_level.duplicate_frontmatter_keys(text, template=True) == [
        (6, "owner")
    ]
