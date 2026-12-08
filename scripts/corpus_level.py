"""
title: corpus_level — the levels a file states, read the way the corpus build reads them, and the checkout a corpus is read in
kind: script
layer: n/a
summary: The one reader of the visibility a file states on disk. `split_frontmatter` and `docstring_meta` are the corpus build's frontmatter and module-docstring grammars; `opens_frontmatter` is the one test of whether a text opens a frontmatter block (it starts with three dashes, whatever else the first line holds), which the four block readers (`split_frontmatter`, `frontmatter_keys`, `top_level_values`, `quoted_top_level_keys`) and scripts/jobs/stamp_docs.py all ask. `read_readme` is the one read of the level a README.md states, a README that cannot be read standing for UNREADABLE_README, whose UNREADABLE_VISIBILITY is a value outside CONVENTIONS §1's vocabulary. `readmes_upward` names each README.md from a directory up to the root, and `readme_chain` is the chain a file takes its level from: its walked directory's, then, for a symlink to a file elsewhere in the root, its real directory's. scripts/check_structure.py re-exports these, so check_A and scripts/jobs/build_corpus.py, which ranks a node over check_structure served_chain, judge a README.md by the same reader. `stated_now(root, relpath)` reads the file at *relpath* again and returns its own level followed by each README.md's on its readme_chain, or None when the file cannot be read, is a Markdown file with no frontmatter, a Python file that does not parse or has no docstring, or any other kind of file, so a reader that checks a node's file now (CONVENTIONS §1 lists them) decides with `config_loader.is_served_now` on the level the file states now as well as the corpus's. `CORPUS_PATH` is where a checkout keeps its corpus, and `checkout(root, corpus, default, name)` is every corpus reader's one way to name what it reads: it derives the corpus from a root, or the root from a corpus at some directory's CORPUS_PATH (*default* when neither is given), and raises NotACheckout, a ValueError carrying report()'s three parts, for both given, an empty root, or a corpus anywhere else, since no rule can tell a stale copy or another project from the real checkout by the files it holds, and for a corpus named that does not exist, so only a root, given or the default, can name a checkout with no corpus yet. Callers must pass `config_loader.checkout_name` as the required `name` callback so every refusal names the checkout folder without its host path; the rule is passed in to keep this module free of project imports, and it never changes the paths read. It imports nothing of the project, so the module reached as `corpus_level` and as `scripts.corpus_level` holds the same pure functions; ranking the levels is scripts/config_loader.py's. Stdlib-only and 3.6-safe; it reads files and writes none.
effect: read-only
"""

# NB: stdlib only, no `from __future__ import annotations`, no f-strings, no
# walrus, no `list[str]` or `X | None` annotations: it sits in the bottom
# import layer, which the 3.6 hook interpreter runs
# (tests/integration/test_gate_scope.py `_bottom_import_layer`).

import ast
import os
from typing import TYPE_CHECKING, Callable, Collection, Dict, List, Optional, Tuple

if TYPE_CHECKING or __package__:
    from .module_identity import register_module
else:
    from module_identity import register_module

__all__ = [
    "CORPUS_PATH",
    "DOC_FORMAT_FAMILY",
    "DOC_FORMAT_KEY",
    "DOC_FORMAT_VERSIONS",
    "NotACheckout",
    "UNREADABLE_README",
    "UNREADABLE_VISIBILITY",
    "WALK_SKIP_DIRS",
    "checkout",
    "doc_stamp",
    "docstring_meta",
    "frontmatter_keys",
    "is_governed",
    "is_leave_out_dir",
    "is_left_out",
    "opens_frontmatter",
    "quoted_top_level_keys",
    "read_readme",
    "readme_chain",
    "readmes_upward",
    "split_frontmatter",
    "stated_now",
    "top_level_values",
    "walk_markdown",
]

# File names this module compares a path's basename with and never opens at a
# fixed place: the copier jobs that import it (scripts/jobs/stamp_docs.py) must
# not be refused over a root README.md that holds a conflict hunk on their
# behalf, since they open it only if the walk finds it.
PROJECT_PATHS_NOT_READ = (
    ("AGENT.md", "a label-file basename the governed-document rule compares"),
    ("CLAUDE.md", "a label-file basename the governed-document rule compares"),
    ("README.md", "a label-file basename the governed-document rule compares"),
)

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
    project."""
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
            if name.endswith(suffixes):
                rel = os.path.relpath(os.path.join(dirpath, name), root)
                found.append(rel.replace(os.sep, "/"))
    return found


def doc_stamp() -> str:
    """The stamp a document written to the newest known format carries."""
    return "%s/%d" % (DOC_FORMAT_FAMILY, max(DOC_FORMAT_VERSIONS))


# The module-docstring keys the corpus reads; any other `key:` line is prose.
_DOCSTRING_KEYS = ("title", "summary", "layer", "public_api", "owner", "visibility")


def opens_frontmatter(text: str) -> bool:
    """True when *text* opens a frontmatter block: it starts with `---`, however
    the first line goes on. The one test every block reader here asks, and the
    one a writer that edits a block must ask too, so the writer and the gate
    cannot disagree on whether a block starts. It does not strip a BOM and does
    not look at the rest of the line (`----` and `--- ` open a block). Pure."""
    return text.startswith("---")


def split_frontmatter(text: str) -> Tuple[Optional[Dict[str, str]], str]:
    """(frontmatter dict or None, body after the closing `---`) of a document's
    *text*: None when it does not open with `---`, and every top-level
    `key: value` up to the end of the text when the block never closes. The
    corpus's parse, which build_corpus reads every document by. Pure."""
    if not opens_frontmatter(text):
        return None, text
    lines = text.splitlines()
    data = {}  # type: Dict[str, str]
    body_start = len(lines)
    for i in range(1, len(lines)):
        if lines[i].strip() == "---":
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
    """The top-level `key: value` pairs of *text*'s closed frontmatter block, or
    None when it does not open with `---` or the block never closes. check_A's
    parse (scripts/check_structure.py parse_frontmatter reads a file through
    it), which differs from `split_frontmatter` on a block that never closes:
    that one keeps what it read, this one refuses the document. Pure."""
    if not opens_frontmatter(text):
        return None
    data = {}  # type: Dict[str, str]
    for line in text.splitlines()[1:]:
        if line.strip() == "---":
            return data
        if line[:1] in (" ", "\t"):
            continue  # a nested key (cdm: sub-keys), not a top-level one
        if ":" in line:
            k, _, v = line.partition(":")
            data[k.strip()] = v.strip()
    return None


def top_level_values(text: str, key: str) -> Optional[List[str]]:
    """The value of every top-level `key:` line in *text*'s closed frontmatter
    block, in order, or None when it does not open with `---` or never closes.
    `frontmatter_keys` keeps one value per key, the last, so a block that writes
    a key twice reads as one there; this is how a reader that must refuse the
    block sees both. A key is top-level and its line is read as
    `frontmatter_keys` reads it. Pure."""
    if not opens_frontmatter(text):
        return None
    found = []  # type: List[str]
    for line in text.splitlines()[1:]:
        if line.strip() == "---":
            return found
        if line[:1] in (" ", "\t"):
            continue
        if ":" in line:
            k, _, v = line.partition(":")
            if k.strip() == key:
                found.append(v.strip())
    return None


def quoted_top_level_keys(text: str, key: str) -> List[str]:
    """Each top-level key of *text*'s closed frontmatter block whose name is
    *key* once one pair of matching quotes (`"` or `'`) is taken off, as it is
    written, in order; empty when the block is not closed or no key is.
    CONVENTIONS section 1 calls the block YAML, where `"schema":` and `schema:`
    are one key, but `top_level_values` and `frontmatter_keys` read a line up to
    its first colon and see two. A writer or a gate that must not guess which
    reading is meant refuses the quoted spelling with this. A line is read as
    `top_level_values` reads it: an indented line, a line inside a block scalar
    or a list, a quote that has no partner, two pairs of quotes and a value that
    holds the word are not reported. Pure."""
    if not opens_frontmatter(text):
        return []
    found = []  # type: List[str]
    for line in text.splitlines()[1:]:
        if line.strip() == "---":
            return found
        if line[:1] in (" ", "\t"):
            continue
        if ":" in line:
            name = line.partition(":")[0].strip()
            quoted = len(name) > 2 and name[0] == name[-1] and name[0] in "\"'"
            if quoted and name[1:-1] == key:
                found.append(name)
    return []


def is_governed(top: str, name: str, fm: Optional[Dict[str, str]]) -> bool:
    """True when check_A judges the file *name* under the top-level directory
    *top* ("" at the root; the first segment of its relative path otherwise):
    a README.md, AGENT.md or CLAUDE.md anywhere, any `.md` under docs/ or
    test-docs/, an `agents/` tool spec, and any other `.md` or `.md.jinja`
    whose frontmatter *fm* (None when it has no closed block) says `kind: doc`
    or carries a `form` key. The one place the rule is written: check_A and the
    stamp writer both ask it. Pure."""
    if name in ("README.md", "AGENT.md", "CLAUDE.md"):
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


def stated_now(root: str, relpath: Optional[str]) -> Optional[List[Optional[str]]]:
    """The level the file at *relpath* under *root* states itself on disk
    now (None for none), followed by the level each README.md on its
    readme_chain states, read by read_readme and nearest first, or None when
    no level can be read: no path, a file that cannot be read or decoded, a
    Markdown file with no frontmatter, a Python file that does not parse or
    has no docstring, or a file of any other kind. None is never a level, so
    a reader that gets it serves nothing. The corpus also ranks a node by the
    chain of every other path the walk reaches its file by (check_structure
    served_chain); this reads the one path the corpus keeps."""
    if not relpath:
        return None
    path = os.path.join(root, relpath)
    try:
        # utf-8-sig, as the corpus build reads: a BOM'd file states its level.
        with open(path, encoding="utf-8-sig") as fh:
            text = fh.read()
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
    for readme in readme_chain(path, root):
        fm, _ = read_readme(readme)
        if fm is not None:
            levels.append(fm.get("visibility"))
    return levels


register_module(__name__, __file__)
