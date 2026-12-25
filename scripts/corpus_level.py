"""
title: corpus_level — the levels a file states, read the way the corpus build reads them, and the checkout a corpus is read in
kind: script
layer: n/a
summary: The one reader of the visibility a file states on disk. `split_frontmatter` and `docstring_meta` are the corpus build's frontmatter and module-docstring grammars; `opens_frontmatter` is the one test of whether a text opens a frontmatter block (its first line is exactly three dashes after trailing whitespace), which the four block readers (`split_frontmatter`, `frontmatter_keys`, `top_level_values`, `quoted_top_level_keys`) and scripts/jobs/stamp_docs.py all ask. `read_readme` is the one read of the level a README.md states, a README that cannot be read standing for UNREADABLE_README, whose UNREADABLE_VISIBILITY is a value outside CONVENTIONS §1's vocabulary. `readmes_upward` names each README.md from a directory up to the root, and `readme_chain` is the chain a file takes its level from: its walked directory's, then, for a symlink to a file elsewhere in the root, its real directory's. `served_chain(path, root, walked)` adds the chain of every other path the walk reaches the same real file by (`walked_paths` of a `sorted_tree` walk, or of the gate's own), the chain build_corpus ranks a node by and a reader that checks a file now must take too. scripts/check_structure.py re-exports these, so check_A and scripts/jobs/build_corpus.py, which ranks a node over check_structure served_chain, judge a README.md by the same reader. `content_state(path)` is the digest or the distinct non-reading state of a name, the key a reader of the live tree keeps what it derived from a file under. `stated_now(root, relpath, walked)` reads the file at *relpath* again and returns its own level followed by each README.md's on its readme_chain (its served_chain when *walked* is given), or None when the file cannot be read, is a Markdown file with no frontmatter, a Python file that does not parse or has no docstring, or any other kind of file, so a reader that checks a node's file now (CONVENTIONS §1 lists them) decides with `config_loader.is_served_now` on the level the file states now as well as the corpus's. `CORPUS_PATH` is where a checkout keeps its corpus, and `checkout(root, corpus, default, name)` is every corpus reader's one way to name what it reads: it derives the corpus from a root, or the root from a corpus at some directory's CORPUS_PATH (*default* when neither is given), and raises NotACheckout, a ValueError carrying report()'s three parts, for both given, an empty root, or a corpus anywhere else, since no rule can tell a stale copy or another project from the real checkout by the files it holds, and for a corpus named that does not exist, so only a root, given or the default, can name a checkout with no corpus yet. Callers must pass `config_loader.checkout_name` as the required `name` callback so every refusal names the checkout folder without its host path; the rule is passed in to keep this module free of project imports, and it never changes the paths read. `shape_fault(corpus)` is the one shape definition for retrieval, showcase exporters and index-enforcer counts, naming the first malformed field and node before consumers proceed. `ChainWalkRefused` names an existing directory that cannot be listed; absent and non-directory paths are skipped; chain_walk refuses the entire incomplete chain. `chain_walk(root, leave_out)` is the one walk that ranks a file by its README.md chain: scripts/check_structure.py `walked_paths` (the corpus build's) and every live reader of the chain take it with the same set of left-out directories, and a reader that cannot ask for the set (it sits below scripts/, and git is the judge) takes it from the corpus: `leave_out_record` writes the real left-out directories under a root as sorted root-relative `/` paths (one outside the root, or the root itself, cannot change a walk of it and is not written) and `leave_out_from_record` reads them back as real paths, or raises ValueError, naming no path and no value, for anything that is not such a list. `stated_in` is `stated_now` for the bytes its caller already read, so a reader judges one read of the file and serves that read; `decode_text` is the one decoding of those bytes and `content_state_of` their digest, the state `content_state` reports for a file that reads. Its only project import is scripts/module_identity.py register_module, which makes the module reached as `corpus_level` and as `scripts.corpus_level` one object; ranking the levels is scripts/config_loader.py's. Stdlib-only and 3.6-safe; it reads files and writes none.
effect: read-only
"""

# NB: stdlib only, no `from __future__ import annotations`, no f-strings, no
# walrus, no `list[str]` or `X | None` annotations: it sits in the bottom
# import layer, which the 3.6 hook interpreter runs
# (tests/integration/test_gate_scope.py `_bottom_import_layer`).

import ast
import hashlib
import io
import os
from typing import (
    TYPE_CHECKING,
    Callable,
    Collection,
    Dict,
    Iterable,
    Iterator,
    List,
    Optional,
    Set,
    Tuple,
)

if TYPE_CHECKING or __package__:
    from .module_identity import register_module
else:
    from module_identity import register_module

__all__ = [
    "CORPUS_PATH",
    "DOC_FORMAT_FAMILY",
    "DOC_FORMAT_KEY",
    "DOC_FORMAT_VERSIONS",
    "IMPORT_STUB_NAME",
    "IMPORT_STUB_TEXT",
    "NotACheckout",
    "ChainWalkRefused",
    "UNREADABLE_README",
    "UNREADABLE_VISIBILITY",
    "WALK_SKIP_DIRS",
    "CONTENT_ABSENT",
    "CONTENT_DANGLING",
    "CONTENT_DIRECTORY",
    "CONTENT_READ",
    "CONTENT_UNREADABLE",
    "chain_walk",
    "checkout",
    "content_state",
    "content_state_of",
    "decode_text",
    "doc_stamp",
    "docstring_meta",
    "duplicate_frontmatter_keys",
    "frontmatter_keys",
    "frontmatter_key_lines",
    "is_governed",
    "is_import_stub",
    "is_leave_out_dir",
    "is_left_out",
    "leave_out_from_record",
    "leave_out_record",
    "opens_frontmatter",
    "quoted_top_level_keys",
    "read_readme",
    "readme_chain",
    "readmes_upward",
    "served_chain",
    "shape_fault",
    "sorted_tree",
    "split_frontmatter",
    "stated_in",
    "stated_now",
    "top_level_values",
    "walk_markdown",
    "walked_paths",
]

# File names this module compares a path's basename with and never opens at a
# fixed place: the copier jobs that import it (scripts/jobs/stamp_docs.py) must
# not be refused over a root README.md that holds a conflict hunk on their
# behalf, since they open it only if the walk finds it.
PROJECT_PATHS_NOT_READ = (
    ("AGENTS.md", "a label-file basename the governed-document rule compares"),
    ("CLAUDE.md", "a label-file basename the governed-document rule compares"),
    ("README.md", "a label-file basename the governed-document rule compares"),
)

# The one-line file that stands in for the agent-rules file for the one agent
# tool that reads it by that name: CLAUDE.md holds this text and nothing else, so
# it has no frontmatter, no date and no place in the corpus. check_I judges its
# bytes; every walker of Markdown asks is_import_stub to leave it out.
IMPORT_STUB_NAME = "CLAUDE.md"
IMPORT_STUB_TEXT = "@AGENTS.md\n"

# The directories no walk descends into: check_structure's IGNORE_DIRS, so a
# writer's notion of "the tree" and the gate's agree;
# tests/unit/scripts/test_restamp_docs.py pins the two equal. Not review_docs'
# list: that one also drops `wiki/` and every dot-dir, and governed documents
# live there. A copy, not an import: conflict_guard refuses a job over every
# file a module it imports reads, and importing check_structure for two
# constants made a conflicted Makefile stop the restamp (measured).
WALK_SKIP_DIRS = {
    ".git",
    "__pycache__",
    "node_modules",
    ".venv",
    "venv",
    "dist",
    "build",
    ".astro",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
    ".nox",
    ".eggs",
    "htmlcov",
}

# The ways a file on disk can fail to be read: ValueError covers
# UnicodeDecodeError. scripts/check_structure.py UNREADABLE is the same set.
_UNREADABLE = (OSError, ValueError)

# The visibility a README.md that cannot be read passes on. It is outside
# scripts/config_loader.py VISIBILITY_ORDER on purpose, so it outranks every
# level and check_corpus refuses each node it reaches.
UNREADABLE_VISIBILITY = "unreadable-readme"
# The frontmatter a README.md that cannot be read stands for. Matched by
# identity, so a README that writes `visibility: unreadable-readme` is still
# a readable README with an invalid level, for check_A to refuse.
UNREADABLE_README = {"visibility": UNREADABLE_VISIBILITY}

# Where a checkout keeps its corpus. No rule can tell a stale copy or a
# sibling project from the real checkout by the files it holds, so a reader
# never pairs a corpus with a root chosen beside it: checkout derives one
# from the other.
CORPUS_PATH = os.path.join("wiki", "corpus.json")


class NotACheckout(ValueError):
    """A corpus path and root that do not name one checkout's corpus, as
    report()'s three parts."""

    def __init__(self, what: str, on: str, next_step: str) -> None:
        super().__init__("%s: %s; %s" % (what, on, next_step))
        self.parts = (what, on, next_step)


class ChainWalkRefused(OSError):
    """A directory could not be listed, so its visibility chain is unknown.

    The directory is relative to the walked root, never a host path.
    """

    def __init__(self, directory: str) -> None:
        super().__init__("cannot list visibility-chain directory: %s" % directory)
        self.directory = directory


# The node fields retrieval and showcase exports read, by their shared shape.
_TEXT_FIELDS = ("title", "summary", "text_excerpt", "kind", "summary_source")
_TEXT_OR_NULL_FIELDS = ("path", "parent", "owner", "owner_source", "anchor")
_STRING_LIST_FIELDS = ("tags", "children")


def shape_fault(corpus: object) -> str:
    """The first way *corpus* is not the shape corpus readers use, or "" when
    it is: `nodes` is a list of objects, each with a string
    `node_id`, and every other field it reads, when present, of the type it
    reads (served_now, rank, config_loader.cut_hidden)."""
    if not isinstance(corpus, dict):
        return "it is not a JSON object"
    nodes = corpus.get("nodes")
    if not isinstance(nodes, list):
        return "`nodes` is not a list"
    for index, node in enumerate(nodes):
        fault = _node_fault(node)
        if fault:
            return "in `nodes`, node %d %s" % (index, fault)
    return ""


def _node_fault(node: object) -> str:
    """The first way one corpus *node* is not the shape corpus readers use,
    or ""."""
    if not isinstance(node, dict):
        return "is not an object"
    if not isinstance(node.get("node_id"), str):
        return "`node_id` is not a string"
    for field in _TEXT_FIELDS:
        if field in node and not isinstance(node[field], str):
            return "`%s` is not a string" % field
    for field in _TEXT_OR_NULL_FIELDS:
        if node.get(field) is not None and not isinstance(node[field], str):
            return "`%s` is not a string or null" % field
    for field in _STRING_LIST_FIELDS:
        value = node.get(field, [])
        if not isinstance(value, list) or not all(isinstance(v, str) for v in value):
            return "`%s` is not a list of strings" % field
    lineno = node.get("lineno")
    if lineno is not None and type(lineno) is not int:  # a bool is an int too
        return "`lineno` is not an integer or null"
    links = node.get("links", [])
    if not isinstance(links, list) or not all(
        isinstance(link, dict) and isinstance(link.get("to"), str) for link in links
    ):
        return "`links` is not a list of objects each with a string `to`"
    return ""


def checkout(
    root: Optional[str],
    corpus: Optional[str],
    default: str,
    name: Callable[[str, str], str],
) -> Tuple[str, str]:
    """(the checkout, its corpus), both absolute, a relative path taken from
    the caller's directory and no symlink resolved, so a wiki/ linked into
    another checkout is the linking checkout's. A corpus lives at
    `<checkout>/CORPUS_PATH`, so
    *corpus* gives the checkout and *root* gives the corpus; with neither,
    *default* is the checkout. Raises NotACheckout for both given, since two
    choices could pair one checkout's corpus with another's files, for an
    empty root, for a corpus that is not at some directory's CORPUS_PATH,
    and for a corpus named that does not exist. *name* formats a checkout
    and relative path in refusals only; it never changes the read paths."""
    if root is not None and corpus is not None:
        raise NotACheckout(
            "give a root or a corpus, not both",
            "root %s, corpus %s"
            % (
                name(root, ""),
                name(
                    os.path.dirname(os.path.dirname(corpus)),
                    os.path.join(
                        os.path.basename(os.path.dirname(corpus)),
                        os.path.basename(corpus),
                    ),
                ),
            ),
            "pass the checkout as the root, or its %s as the corpus" % CORPUS_PATH,
        )
    if root == "":
        # abspath("") is the caller's directory and `"" or default` the
        # default: either would read a checkout the caller did not name.
        raise NotACheckout(
            "the root named is empty",
            "root ''",
            "pass the checkout's path, or leave the root out for %s"
            % name(default, ""),
        )
    if corpus is None:
        root = os.path.abspath(default if root is None else root)
        return root, os.path.join(root, CORPUS_PATH)
    corpus = os.path.abspath(corpus)
    root = corpus
    for _ in CORPUS_PATH.split(os.sep):
        root = os.path.dirname(root)
    if os.path.join(root, CORPUS_PATH) != corpus:
        raise NotACheckout(
            "a corpus is read only in the checkout that keeps it",
            name(os.path.dirname(corpus), os.path.basename(corpus)),
            "move it to its checkout's %s, or pass that checkout as the root"
            % CORPUS_PATH,
        )
    # A named corpus that is not there is a mistyped path more often than a
    # checkout with no corpus yet, and an empty answer would hide it; a root
    # keeps that empty answer for its reader to give.
    if not os.path.exists(corpus):
        raise NotACheckout(
            "the corpus named does not exist",
            name(root, CORPUS_PATH),
            "run `make site-data` in its checkout, or name a corpus that exists",
        )
    return root, corpus


# The frontmatter stamp that names the version of the document format a file is
# written in (CONVENTIONS section 1): one value, `family/n`. A version number moves
# only when the format's fields change, and a file moves to a new version when it
# is next edited, so a gate holds the SET of versions it knows, the newest last,
# and the writer of the stamp (scripts/jobs/stamp_docs.py) puts the newest.
DOC_FORMAT_KEY = "schema"
DOC_FORMAT_FAMILY = "keel-doc"
DOC_FORMAT_VERSIONS = (1,)


def _checked_leave_out(leave_out: Collection[str]) -> Collection[str]:
    """*leave_out* when it is a collection of real paths; TypeError for a bare
    string, which `in` would read as a substring test and so leave out the
    wrong directories."""
    if isinstance(leave_out, str):
        raise TypeError(
            "leave_out is a collection of real directory paths, not one string"
        )
    return leave_out


def is_leave_out_dir(path: str, leave_out: Collection[str]) -> bool:
    """True when the directory at *path* is one of *leave_out*, the real paths
    of the directories a walk never enters: the name matches first, so a walk
    does not resolve every directory it meets, and then the real path, so
    another folder of the same name is still walked. Pure but for the path
    lookup."""
    left_out = _checked_leave_out(leave_out)
    name = os.path.basename(path)
    return any(os.path.basename(one) == name for one in left_out) and (
        os.path.realpath(path) in left_out
    )


def is_left_out(root: str, rel: str, leave_out: Collection[str]) -> bool:
    """True when the file *rel* (a path below *root*, as git lists it) is one
    `walk_markdown` would not list because *root* or one of its directories on
    the way to the file is in *leave_out*. A caller that learns its paths from
    git, which lists a cache that is not ignored, applies this to the same
    set the gate's walk leaves out."""
    left_out = _checked_leave_out(leave_out)
    if not left_out:
        return False
    if os.path.realpath(root) in left_out:
        return True
    parts = rel.split("/")[:-1]
    return any(
        is_leave_out_dir(os.path.join(root, *parts[: at + 1]), left_out)
        for at in range(len(parts))
    )


def walk_markdown(
    root: str,
    suffixes: Tuple[str, ...] = (".md",),
    leave_out: Collection[str] = (),
) -> List[str]:
    """Root-relative paths of the files under *root* that end in one of
    *suffixes*, outside WALK_SKIP_DIRS; a link to a file is listed as a file.
    *leave_out* holds the real paths of more directories the walk never enters,
    the ones check_structure's walk leaves out (scripts/changed_cache.py
    `left_out_trees` names them, and a caller passes its `dirs`): a writer
    that walked one would rewrite what the gate never judges. A directory is
    matched by its real path, not its name, so another folder of the same name
    is still walked. The caller asks once; this module imports nothing of the
    project. The CLAUDE.md import file (is_import_stub) is never listed."""
    left_out = _checked_leave_out(leave_out)
    if os.path.realpath(root) in left_out:
        return []
    found = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(
            d
            for d in dirnames
            if d not in WALK_SKIP_DIRS
            and not is_leave_out_dir(os.path.join(dirpath, d), left_out)
        )
        for name in filenames:
            if name.endswith(suffixes) and not is_import_stub(name):
                rel = os.path.relpath(os.path.join(dirpath, name), root)
                found.append(rel.replace(os.sep, "/"))
    return found


def doc_stamp() -> str:
    """The stamp a document written to the newest known format carries."""
    return "%s/%d" % (DOC_FORMAT_FAMILY, max(DOC_FORMAT_VERSIONS))


# The module-docstring keys the corpus reads; any other `key:` line is prose.
_DOCSTRING_KEYS = ("title", "summary", "layer", "public_api", "owner", "visibility")


def opens_frontmatter(text: str) -> bool:
    """True when the first line is exactly three dashes after trailing whitespace.
    A BOM, indentation or another character refuses the opener. Pure."""
    return bool(text) and text.split("\n", 1)[0].rstrip() == "---"


def frontmatter_key_lines(
    text: str, *, template: bool = False
) -> Iterator[Tuple[int, Optional[str], str]]:
    """Line number, key and value inside frontmatter; None keys mark if/elif/else/endif
    statements only when *template* names a Jinja document.
    Comments, sequence items, indentation and template expressions are not keys.
    Quoted keys keep doubled single quotes and double-quoted backslash escapes.
    Only LF and CRLF delimit lines. An unclosed block yields what was read. Pure.
    """
    if not opens_frontmatter(text):
        return
    raw = False
    for number, line in enumerate(text.split("\n")[1:], 2):
        if opens_frontmatter(line):
            return
        statement = line.strip()
        if template and statement.startswith("{%") and statement.endswith("%}"):
            words = statement[2:-2].strip().strip("-").strip().split()
            if words and words[0] == "endraw":
                raw = False
            elif words and words[0] == "raw":
                raw = True
            elif not raw and words and words[0] in ("if", "elif", "else", "endif"):
                yield number, None, words[0]
            continue
        if (
            not line
            or line[:1].isspace()
            or line.startswith(("#", "- ", "-\t", "{", "["))
        ):
            continue
        # A colon between the quotes belongs to the key; escaped quotes cannot
        # close it. An unpaired quote is read as the bare text it is.
        close = 0
        if line[0] in "\"'":
            quote = line[0]
            index = 1
            while index < len(line):
                if (quote == '"' and line[index] == "\\") or (
                    quote == "'" and line[index : index + 2] == "''"
                ):
                    index += 2
                elif line[index] == quote:
                    close = index + 1
                    break
                else:
                    index += 1
        key, colon, value = line[close:].partition(":")
        key = (line[:close] + key).strip()
        if colon and key:
            yield number, key, value.strip()


def duplicate_frontmatter_keys(
    text: str, *, template: bool = False
) -> List[Tuple[int, str]]:
    """Duplicate keys with line numbers, allowing alternative Jinja if branches.
    Keys outside an if block count against every branch and its following keys.
    Nested branches retain the enclosing branch's keys. Pure."""
    seen: Set[str] = set()
    branches: List[Tuple[Set[str], Set[str]]] = []
    duplicates: List[Tuple[int, str]] = []
    for number, key, value in frontmatter_key_lines(text, template=template):
        if key is None:
            if value == "if":
                branches.append((seen.copy(), set()))
            elif value in ("else", "elif") and branches:
                before, completed = branches[-1]
                completed.update(seen)
                seen = before.copy()
            elif value == "endif" and branches:
                before, completed = branches.pop()
                seen.update(before | completed)
            continue
        bare = (
            key[1:-1] if len(key) > 2 and key[0] == key[-1] and key[0] in "\"'" else key
        )
        if bare in seen:
            duplicates.append((number, bare))
        seen.add(bare)
    return duplicates


def split_frontmatter(text: str) -> Tuple[Optional[Dict[str, str]], str]:
    """(frontmatter dict or None, body after the closing `---`) of a document's
    *text*: None when it does not open with `---`, and every top-level
    `key: value` up to the end of the text when the block never closes. The
    corpus's parse, which build_corpus reads every document by. Pure."""
    if not opens_frontmatter(text):
        return None, text
    lines = text.replace("\r\n", "\n").split("\n")
    if lines[-1] == "":
        lines.pop()
    data = {}  # type: Dict[str, str]
    body_start = len(lines)
    for i in range(1, len(lines)):
        if opens_frontmatter(lines[i]):
            body_start = i + 1
            break
        line = lines[i]
        if line[:1] in (" ", "\t"):
            continue
        if ":" in line:
            k, _, v = line.partition(":")
            data[k.strip()] = v.strip()
    return data, "\n".join(lines[body_start:])


def frontmatter_keys(text: str) -> Optional[Dict[str, str]]:
    """Top-level pairs in a closed frontmatter block, or None. Pure."""
    if not opens_frontmatter(text) or not any(
        opens_frontmatter(line) for line in text.split("\n")[1:]
    ):
        return None
    return {
        key: value
        for _number, key, value in frontmatter_key_lines(text)
        if key is not None
    }


def top_level_values(text: str, key: str) -> Optional[List[str]]:
    """Every value of *key* in a closed frontmatter block, or None. Pure."""
    if frontmatter_keys(text) is None:
        return None
    return [
        value for _number, name, value in frontmatter_key_lines(text) if name == key
    ]


def quoted_top_level_keys(text: str, key: Optional[str] = None) -> List[str]:
    """Quoted top-level spellings in a closed block, optionally of *key*. Pure."""
    if frontmatter_keys(text) is None:
        return []
    return [
        name
        for _number, name, _value in frontmatter_key_lines(text)
        if name is not None
        and len(name) > 2
        and name[0] == name[-1]
        and name[0] in "\"'"
        and (key is None or name[1:-1] == key)
    ]


def is_import_stub(name: str) -> bool:
    """True when the file basename *name* is the one-line import file
    (IMPORT_STUB_NAME): a Markdown walker that reads frontmatter, stamps, indexes
    or publishes skips it, since its whole content is IMPORT_STUB_TEXT. The one
    place the rule is written. Pure."""
    return name == IMPORT_STUB_NAME


def is_governed(top: str, name: str, fm: Optional[Dict[str, str]]) -> bool:
    """True when check_A judges the file *name* under the top-level directory
    *top* ("" at the root; the first segment of its relative path otherwise):
    a README.md or AGENTS.md anywhere (never the CLAUDE.md import file, which
    is_import_stub names), any `.md` under docs/ or
    test-docs/, an `agents/` tool spec, and any other `.md` or `.md.jinja`
    whose frontmatter *fm* (None when it has no closed block) says `kind: doc`
    or carries a `form` key. The one place the rule is written: check_A and the
    stamp writer both ask it. Pure."""
    if is_import_stub(name):
        return False
    if name in ("README.md", "AGENTS.md"):
        return True
    if top in ("docs", "test-docs") and name.endswith(".md"):
        return True
    if top == "agents" and name.endswith(".tool.md"):
        return True
    if not name.endswith((".md", ".md.jinja")):
        return False
    if not fm:
        return False  # no closed block, or one with no keys
    return fm.get("kind") == "doc" or "form" in fm


def docstring_meta(doc: str) -> Tuple[Dict[str, str], str]:
    """(the title:/summary:/layer:/public_api:/owner:/visibility: lines of
    module docstring *doc*, its first other non-blank line)."""
    meta = {}  # type: Dict[str, str]
    first = ""
    for line in doc.splitlines():
        s = line.strip()
        if not s:
            continue
        if ":" in s and s.split(":", 1)[0] in _DOCSTRING_KEYS:
            k, _, v = s.partition(":")
            meta[k.strip()] = v.strip()
        elif not first:
            first = s
    return meta, first


def read_readme(path: str) -> Tuple[Optional[Dict[str, str]], Optional[Exception]]:
    """(frontmatter, fault) of the README.md at *path*, the one read of the
    level a README states: build_corpus ranks a node by it and check_A judges
    a README.md the walk skips by it, so the two cannot disagree. (None, None)
    when no name is at *path*; ({}, None) for a file with no frontmatter
    block. A name that is there but cannot be read (a dangling or looping
    link, a directory, a permission or decode fault) is (UNREADABLE_README,
    the fault): it may state any level, so it is never absent. utf-8-sig, so
    a BOM-saved README states the level it shows."""
    if not os.path.lexists(path):
        return None, None
    try:
        with open(path, encoding="utf-8-sig") as fh:
            fm, _ = split_frontmatter(fh.read())
    except _UNREADABLE as e:
        return UNREADABLE_README, e
    return fm or {}, None


def readmes_upward(dirpath: str, root: str) -> List[str]:
    """The README.md path of each directory from *dirpath* up to *root*,
    nearest first, each joined the way *dirpath* is and whether or not it
    exists; a caller keeps the ones it can find. Pure."""
    chain = []
    d = dirpath
    while True:
        chain.append(os.path.join(d, "README.md"))
        if os.path.abspath(d) == os.path.abspath(root):
            return chain
        parent = os.path.dirname(d)
        if parent == d:
            return chain
        d = parent


def readme_chain(path: str, root: str) -> List[str]:
    """The README.md paths a node at *path* takes its visibility from,
    nearest first: readmes_upward of the path the walk reached it by, then,
    when *path* is a symlink to a file elsewhere inside *root*, readmes_upward
    of the file it really is, each spelled under *root* as given.
    build_corpus ranks a node by this chain and check_A judges a file by it,
    so the two cannot disagree. A link into an open directory therefore
    cannot publish a confidential file; a target outside *root* adds nothing,
    so the walk never climbs out of the tree."""
    chain = readmes_upward(os.path.dirname(path), root)
    real_root = os.path.realpath(root)
    real_dir = os.path.dirname(os.path.realpath(path))
    walked_dir = os.path.realpath(os.path.dirname(path))
    # A target in the root directory itself adds nothing: the root README.md
    # ends every walked chain already.
    if real_dir != walked_dir and real_dir.startswith(real_root + os.sep):
        under_root = os.path.join(root, os.path.relpath(real_dir, real_root))
        chain += readmes_upward(under_root, root)
    return chain


# The states content_state tells apart. Only CONTENT_READ carries a digest.
CONTENT_READ = "read"
CONTENT_ABSENT = "absent"
CONTENT_DIRECTORY = "directory"
CONTENT_DANGLING = "dangling"
CONTENT_UNREADABLE = "unreadable"


def content_state(path: str) -> Tuple[str, str]:
    """(state, digest) of the name at *path*, read now: (CONTENT_READ, the
    SHA-256 of its bytes) when it reads, else a state with no digest:
    CONTENT_ABSENT when no name is there, CONTENT_DIRECTORY for a directory,
    CONTENT_DANGLING for a link whose target is missing or loops, and
    CONTENT_UNREADABLE for anything else that fails to open or read. A reader
    that keeps what it derived from a file keys it on this, never on the
    file's size or times (a rewrite of the same length inside one timestamp
    tick, which coarse and network filesystems allow, leaves those as they
    were), and serves what it kept only for a state that reads cleanly: the
    other four are distinct so a name that appears, turns into a directory
    or a link, or stops reading is never mistaken for the one that was
    there. Reads the whole file; it parses nothing."""
    if not os.path.lexists(path):
        return (CONTENT_ABSENT, "")
    if os.path.isdir(path):
        return (CONTENT_DIRECTORY, "")
    try:
        with open(path, "rb") as fh:
            data = fh.read()
    except OSError:  # noqa: DROP001 -- the failure is the answer: a state that serves nothing
        if os.path.exists(path):
            return (CONTENT_UNREADABLE, "")
        return (CONTENT_DANGLING, "")
    return content_state_of(data)


def content_state_of(data: bytes) -> Tuple[str, str]:
    """The state content_state reports for a name whose bytes are *data*:
    (CONTENT_READ, their SHA-256), so a reader that already holds the bytes
    keys what it derives on the digest of the bytes it holds, never on a second
    read of the name."""
    return (CONTENT_READ, hashlib.sha256(data).hexdigest())


def decode_text(data: bytes) -> str:
    """*data* as text the way every reader of a level reads a file: UTF-8 with
    a byte-order mark taken off and line ends read as `\n`, as open() in text
    mode reads it. Raises ValueError (UnicodeDecodeError) for bytes that are
    not UTF-8."""
    with io.TextIOWrapper(io.BytesIO(data), encoding="utf-8-sig") as fh:
        return fh.read()


def sorted_tree(
    root: str, leave_out: Collection[str] = ()
) -> Iterator[Tuple[str, List[str], List[str]]]:
    """os.walk of *root* outside WALK_SKIP_DIRS and *leave_out* (the real
    paths walk_markdown takes), directories and file names sorted, so a
    reader that keeps the first path to a file keeps the same one on every
    host and filesystem. This module cannot read the checkout's
    configuration, so the caller hands it the left-out set: a walk made with
    another set reaches other files, and so ranks a file by another chain.
    An existing directory that cannot be listed raises ChainWalkRefused;
    a missing path or one that is no directory is absent from the walk,
    matching check_structure's onerror rule."""
    left_out = _checked_leave_out(leave_out)
    if os.path.realpath(root) in left_out:
        return

    def refuse(exc: OSError) -> None:
        if isinstance(exc, (FileNotFoundError, NotADirectoryError)):
            return
        directory = os.path.relpath(exc.filename or root, root).replace(os.sep, "/")
        raise ChainWalkRefused(directory) from exc

    for dirpath, dirnames, filenames in os.walk(root, onerror=refuse):
        dirnames[:] = sorted(
            d
            for d in dirnames
            if d not in WALK_SKIP_DIRS
            and not is_leave_out_dir(os.path.join(dirpath, d), left_out)
        )
        yield dirpath, dirnames, sorted(filenames)


def chain_walk(root: str, leave_out: Collection[str]) -> Dict[str, List[str]]:
    """walked_paths of sorted_tree of *root* outside *leave_out*: the one walk
    whose paths served_chain ranks a file by. The corpus build asks it (through
    scripts/check_structure.py walked_paths) with the checkout's left-out
    directories, and a reader that checks a file now asks it with the set the
    corpus recorded (leave_out_from_record), so both rank a file by the same
    chain."""
    return walked_paths(sorted_tree(root, leave_out))


def leave_out_record(root: str, leave_out: Collection[str]) -> List[str]:
    """The directories of *leave_out* (real paths, as sorted_tree takes them)
    that lie below the real path of *root*, as sorted root-relative paths
    joined by `/`: what a corpus records of the walk that built it. One outside
    *root*, or *root* itself, cannot change a walk of *root* and is left out of
    the record."""
    real = os.path.realpath(root)
    record = set()  # type: set[str]
    for path in _checked_leave_out(leave_out):
        rel = os.path.relpath(path, real).replace(os.sep, "/")
        if rel == "." or rel == ".." or rel.startswith("../"):
            continue
        record.add(rel)
    return sorted(record)


def leave_out_from_record(root: str, record: object) -> Tuple[str, ...]:
    """The real paths under *root* that a corpus's `leave_out` *record* names,
    the set sorted_tree takes. ValueError, naming no path and no value, when
    *record* is not a list of strings that are each a relative `/`-joined path
    with no empty, `.` or `..` part, sorted and each once: the form
    leave_out_record writes, so a record in any other form was not written by a
    build and is not trusted."""
    if not isinstance(record, list):
        raise ValueError("the record is not a list")
    for entry in record:
        if not isinstance(entry, str) or any(
            part in ("", ".", "..") for part in entry.split("/")
        ):
            raise ValueError("a record entry is not a relative path of plain parts")
    if record != sorted(set(record)):
        raise ValueError("the record is not sorted, each entry once")
    real = os.path.realpath(root)
    return tuple(os.path.join(real, *entry.split("/")) for entry in record)


def walked_paths(
    walk: Iterable[Tuple[str, List[str], List[str]]],
) -> Dict[str, List[str]]:
    """{real path: every path *walk* reaches it by, in walk order} for every
    file in *walk*, an iterable of os.walk triples (sorted_tree, or the gate's
    sorted walk): the paths served_chain ranks one real file by."""
    walked = {}  # type: Dict[str, List[str]]
    for dirpath, _, filenames in walk:
        for f in filenames:
            full = os.path.join(dirpath, f)
            walked.setdefault(os.path.realpath(full), []).append(full)
    return walked


def served_chain(path: str, root: str, walked: Dict[str, List[str]]) -> List[str]:
    """The README.md paths a file at *path* is served by: readme_chain of
    every path in *walked* (walked_paths of *root*) to the same real file,
    and of *path* itself, in walk order, each once. Each readme_chain holds
    the real file's own chain too, so the strictest level on this chain is
    the strictest of every chain that reaches the file: no directory name,
    and so no sort order, decides which chain is left out. build_corpus
    ranks a node by it, check_A judges the file by it, and a reader that
    checks a node's file now (stated_now's callers) must take the same chain,
    so a README.md that reaches the file only through a link still counts."""
    chain = []  # type: List[str]
    for reached in walked.get(os.path.realpath(path), []) + [path]:
        for readme in readme_chain(reached, root):
            if readme not in chain:
                chain.append(readme)
    return chain


def stated_now(
    root: str,
    relpath: Optional[str],
    walked: Optional[Dict[str, List[str]]] = None,
) -> Optional[List[Optional[str]]]:
    """The level the file at *relpath* under *root* states itself on disk
    now (None for none), followed by the level each README.md on its
    readme_chain states, read by read_readme and nearest first, or None when
    no level can be read: no path, a file that cannot be read or decoded, a
    Markdown file with no frontmatter, a Python file that does not parse or
    has no docstring, or a file of any other kind. None is never a level, so
    a reader that gets it serves nothing. The corpus also ranks a node by the
    chain of every other path the walk reaches its file by (served_chain):
    given *walked* (walked_paths of *root*), so does this; without it this
    reads the one path the corpus keeps, and a README.md that reaches the
    file only through a link is not read."""
    if not relpath:
        return None
    try:
        with open(os.path.join(root, relpath), "rb") as fh:
            data = fh.read()
    except _UNREADABLE:  # noqa: DROP001 -- None when the file states no level it can read, as documented
        return None
    return stated_in(root, relpath, data, walked)


def stated_in(
    root: str,
    relpath: Optional[str],
    data: bytes,
    walked: Optional[Dict[str, List[str]]] = None,
) -> Optional[List[Optional[str]]]:
    """stated_now for a file whose bytes the caller has read: *data* are the
    bytes of the file at *relpath* under *root*, judged as they are, so a
    reader that serves them serves what it judged and never opens the path
    again. The README.md files on the chain are still read here, one by one;
    a judgement is a snapshot, and one that tightens after it is seen by the
    next. Decoded as the corpus build reads (decode_text): a BOM'd file states
    its level."""
    if not relpath:
        return None
    path = os.path.join(root, relpath)
    try:
        text = decode_text(data)
    except _UNREADABLE:  # noqa: DROP001 -- None when the file states no level it can read, as documented
        return None
    if relpath.endswith(".md"):
        fm, _ = split_frontmatter(text)
        if fm is None:
            return None
        own = fm.get("visibility")
    elif relpath.endswith(".py"):
        try:
            doc = ast.get_docstring(ast.parse(text, filename=path))
        except (ValueError, SyntaxError):  # noqa: DROP001 -- None when the file states no level it can read, as documented (NUL byte / bad syntax)
            return None
        if not doc:
            return None
        own = docstring_meta(doc)[0].get("visibility")
    else:
        return None
    levels = [own]  # type: List[Optional[str]]
    if walked is None:
        chain = readme_chain(path, root)
    else:
        chain = served_chain(path, root, walked)
    for readme in chain:
        fm, _ = read_readme(readme)
        if fm is not None:
            levels.append(fm.get("visibility"))
    return levels


register_module(__name__, __file__)
