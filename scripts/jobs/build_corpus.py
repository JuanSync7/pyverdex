#!/usr/bin/env python3
"""
title: Build corpus job
kind: script
layer: n/a
summary: First step of `make site-data`: walks the repository and writes wiki/corpus.json, the index of the documents and Python modules that search and the agents read. Deterministic and no model.
effect: writes
rerun: fixed-point
rerun_proof: make:check-corpus

A generated summary is kept on a rebuild only while its file's path, title and
excerpt are unchanged and its level is no stricter than before. The folders the walk
left out are recorded (`leave_out`), so a reader that checks a file now walks the
same tree.

A source it cannot read is CONFIG and an output outside the project is USAGE, both
before anything is written. An absolute output path authorizes its own folder.
"""

from __future__ import annotations

import argparse
import ast
import json
import os
import re
import sys

ROOT = os.path.dirname(os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
SCHEMA_VERSION = 1

# The walk scope is check_structure's, IMPORTED, never re-typed: the private
# copy here never carried `runtimes` (from the initial commit onward), so six
# modules were invisible to every corpus query while `make verify` stayed green
# (ADR-K-0008). check_structure is 3.6-safe stdlib by contract, so importing it is
# free under any interpreter this job runs on; the reverse import would not be.
_SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)
from urllib.parse import unquote  # noqa: E402

import config_loader  # noqa: E402
from atomic_write import write_if_changed  # noqa: E402
from check_structure import (  # noqa: E402
    _MD_LINK,
    _SECTION_CITE,
    _URL_SCHEME,
    CODE_ROOTS,
    _heading_slug,
    _link_document,
    _markdown_headings,
    _prose_lines,
    _resolve_link,
    _unfenced_lines,
    code_spans,
    kept_markdown,
    left_out_dirs,
    markdown_paragraphs,
    served_chain,
    walked_paths,
)
from corpus_level import (  # noqa: E402
    UNREADABLE_README,
    ChainWalkRefused,
    docstring_meta,
    is_import_stub,
    leave_out_record,
    read_readme,
    readmes_upward,
    shape_fault,
    sorted_tree,
    split_frontmatter,
)
from exit_codes import ExitCode, finish, report  # noqa: E402
from git_tree import PathEscape, confined_entry, confined_path  # noqa: E402

# A backticked span that is a repository path, not a phrase: slashes or a code
# or doc suffix, no spaces. `docs/guides/x.md`, `scripts/`, `src/thing.py`.
_MENTION_RE = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_./-]*$")
_NUMBERED_TITLE = re.compile(r"^(\d+)\.\s")

# Owner markers use the same token + grammar in both worlds, but a STRUCTURED
# form so prose mentioning "owner:" is never mistaken for a marker: a section
# uses an HTML comment under the heading; a symbol uses a full `owner:` line.
_SECTION_OWNER_RE = re.compile(r"<!--\s*owner:\s*([A-Za-z0-9._@-]+)\s*-->")
_SYMBOL_OWNER_RE = re.compile(r"(?m)^\s*owner:\s*([A-Za-z0-9._@-]+)\s*$")
_HEADING_RE = re.compile(r"^(#{2,3})\s+(.+?)\s*$")
_ACRONYM_RE = re.compile(r"\b([A-Z][A-Z0-9]{1,})\b")  # AXI, DMA, RAG, ...
_WORD_RE = re.compile(r"[A-Za-z][A-Za-z0-9_]{2,}")
_STOP = {
    "the",
    "and",
    "for",
    "with",
    "that",
    "this",
    "from",
    "into",
    "are",
    "was",
    "not",
    "but",
    "you",
    "your",
    "use",
    "used",
    "uses",
    "via",
    "per",
    "its",
    "all",
    "any",
    "one",
    "two",
    "how",
    "what",
    "when",
    "where",
    "which",
    "who",
    "doc",
    "docs",
    "file",
    "files",
    "code",
    "line",
    "lines",
    "see",
    "etc",
}


def _slug(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", "-", text.lower()).strip("-") or "node"


def _path_id(rel: str) -> str:
    """Path-derived id preserving separators and underscores. Other punctuation
    can still collide; main refuses duplicate ids before publishing."""
    parts = [p for p in rel.replace("\\", "/").split("/") if p]
    return (
        "/".join(
            re.sub(r"[^a-z0-9_]+", "-", p.lower()).strip("-") or "node" for p in parts
        )
        or "node"
    )


def _rel(path: str, root: str) -> str:
    return os.path.relpath(path, root)


def _real_owner(value):
    """A frontmatter/marker owner counts only if it is one token of
    config_loader.OWNER_GRAMMAR and neither the TBD placeholder, in any letter
    case, nor a null spelling: check_F's reading of a tool or agent owner."""
    if (
        config_loader.is_null_spelling(value)
        or not config_loader.is_owner_token(value)
        or config_loader.is_unowned(value)
    ):
        return None
    return value


# A node's resolved owner: (owner, owner_source, owner_origin).
_UNOWNED = ("", "none", None)
# The owner of a node below a README.md that cannot be read: unknown, not
# `none`, because that README may name a real owner; scripts/
# accountability_report.py counts it in its unknown bucket.
_UNKNOWN_OWNER = (None, None, None)

_DEFAULT_OWNER_KEY = ("accountability", "default_owner")


def _says_tbd(value):
    return bool(value) and config_loader.is_unowned(value)


def _resolve_owner(own, own_source, own_where, parent, default):
    """(owner, owner_source, owner_origin) for a node whose own declaration is
    *own* (frontmatter or marker, written at *own_where*) under *parent*'s
    resolution. Finest-wins, then inherit (CONVENTIONS §12): a real owner of
    its own, then a real owner above it. The default fills only what would
    otherwise be `none` and only because a TBD says so: the node's own TBD
    (origin: where it stands), else a parent that took the default (its origin).
    With no real owner of its own, a node under an unknown owner is unknown."""
    real = _real_owner(own)
    if real:
        return real, own_source, own_where
    p_owner, p_source, p_origin = parent
    if p_source is None:
        # Under an unknown owner a node's own TBD cannot take the default: the
        # real owner the unreadable README may name would beat it.
        return _UNKNOWN_OWNER
    if p_source not in ("none", "default"):
        return p_owner, "inherited", p_origin
    if default and _says_tbd(own):
        return default, "default", own_where
    if p_source == "default":
        return p_owner, "default", p_origin
    return _UNOWNED


def _default_owner(root):
    """config/project.json `accountability.default_owner` of *root*, through
    scripts/config_loader.py; None when it is null, absent, or there is no
    config file. Raises config_loader.ConfigError for an unreadable file or a
    refused value."""
    try:
        loaded = config_loader.read(root)
    except config_loader.ConfigAbsent:  # noqa: DROP001 -- a tree with no config has no default owner, so every TBD stays none
        # A tree with no config (a fixture, a bare checkout) has no default
        # owner, so every TBD stays `none`: the outcome that claims nothing.
        loaded = {}
    values = config_loader.resolve(
        loaded, config_loader.rows(_DEFAULT_OWNER_KEY), config_loader.CONFIG_FILE
    )
    return values[_DEFAULT_OWNER_KEY]


def config_fault(exc: config_loader.ConfigError, who: str, again: str) -> tuple:
    """(what failed, on which input, what to do next) for `report`, when
    *who* could not use an input. resolve has already written a
    refused value's own line, so that line is not repeated; a file that
    cannot be read is named with the reason, since nothing was written."""
    if isinstance(exc, config_loader.ConfigUnreadable):
        return (
            "%s: %s cannot be used" % (who, exc.path),
            "; ".join(exc.lines),
            "repair the file the line names, then %s" % again,
        )
    return (
        "%s: the default owner a TBD node answers to is refused" % who,
        "accountability.default_owner in %s, as the line above says"
        % (exc.path or config_loader.CONFIG_FILE),
        "set it to one owner token or null, then %s" % again,
    )


def _keywords(*texts: str) -> list:
    """Lowercased significant words + preserved ACRONYMS, deduped, capped."""
    out = []
    seen = set()
    for t in texts:
        for ac in _ACRONYM_RE.findall(t or ""):
            if ac not in seen:
                seen.add(ac)
                out.append(ac)
    for t in texts:
        for w in _WORD_RE.findall((t or "").lower()):
            # skip stopwords, already-seen words, and the lowercase form of an
            # acronym we already emitted in cased form (AXI -> don't re-add axi).
            if w in _STOP or w in seen or w.upper() in seen:
                continue
            seen.add(w)
            out.append(w)
    return out[:12]


def _parse_tags(raw) -> list:
    if not raw:
        return []
    raw = raw.strip()
    if raw.startswith("[") and raw.endswith("]"):
        raw = raw[1:-1]
    return [t.strip() for t in raw.split(",") if t.strip()]


def _first_sentence(text: str) -> str:
    text = " ".join(text.split())
    if not text:
        return ""
    m = re.match(r"(.+?[.!?])(\s|$)", text)
    return (m.group(1) if m else text)[:240]


def _is_header_line(line: str) -> bool:
    """True for `key: value` or `key:`, the key in lower-case letters and `_`."""
    key, colon, value = line.partition(":")
    letters = key.replace("_", "a")
    return bool(
        colon
        and letters.isascii()
        and letters.isalpha()
        and letters.islower()
        and (not value or value[0].isspace())
    )


def _docstring_body(doc: str) -> str:
    """The prose of module docstring *doc*: all of it below the `key: value`
    lines it opens with, on one line. Whole, not an excerpt: a summary moved
    down here is searched as far as it goes."""
    lines = doc.splitlines()
    while lines and _is_header_line(lines[0]):
        del lines[0]
    return " ".join(" ".join(lines).split())


# --------------------------------------------------------------------------- #
# node builders
# --------------------------------------------------------------------------- #
def _raw_references(text: str, rel: str) -> list:
    """Every reference `text` (written at `rel`) makes, unresolved: a list of
    (kind, via, spec). Computed with check_Q's own grammar, imported, so the
    graph and the gate can never disagree about what a reference is:
      link      — a relative Markdown link in prose; spec = (doc path, fragment)
      citation  — a `§N`; spec = (named doc or CONVENTIONS.md, base dir, N)
      mention   — a backticked repository path; spec = the path
    Fenced and inline code hide links (illustrations); a mention IS the inline
    code; a citation is read everywhere, as the gate reads it."""
    refs = []
    base = os.path.dirname(rel).replace(os.sep, "/")
    # A link may wrap onto the next line, so links are read on the paragraph,
    # as check_Q reads them.
    prose = [(rel, i, line) for i, line in enumerate(_prose_lines(text), 1)]
    for _rel, _first, paragraph, _starts in markdown_paragraphs(prose):
        for m in _MD_LINK.finditer(paragraph):
            target = m.group(1) if m.group(1) is not None else m.group(2)
            if _URL_SCHEME.match(target):
                continue
            path, _, fragment = target.partition("#")
            doc = _resolve_link(base, unquote(path)) if path else rel
            if doc is None:
                continue
            refs.append(("link", target, (doc, unquote(fragment))))
    refs.extend(
        (
            "citation",
            " ".join(m.group(0).split()),
            (m.group(1) or "CONVENTIONS.md", base, int(m.group(2))),
        )
        for m in _SECTION_CITE.finditer(text)
    )
    # A span may wrap onto the next line, so spans are read on the joined
    # paragraph by the rule the drift scans use (check_structure.code_spans);
    # a line break inside a span is not a path character.
    numbered = [(rel, i, line) for i, line in enumerate(_unfenced_lines(text), 1)]
    for _rel, _first, paragraph, _starts in markdown_paragraphs(numbered):
        for start, end, width in code_spans(paragraph):
            span = paragraph[start + width : end - width].strip(" ")
            looks_like_path = "/" in span or span.endswith((".py", ".md"))
            if looks_like_path and _MENTION_RE.fullmatch(span):
                refs.append(("mention", span, span.rstrip("/")))
    return refs


def _attach_reference_edges(nodes: list, refs: list, by_rendered: dict) -> None:
    """Resolve raw references to node ids and append them as edges: `to`, the
    text as written in `via`, score 1.0, `kind` link/citation/mention, source
    deterministic. What does not resolve leaves no edge (a dead link is check_Q's
    finding, not the corpus's); a reference to the writing node itself is not an
    edge; one edge per (kind, target); deterministic order."""
    by_path = {}
    by_anchor, numbered = {}, {}
    for n in nodes:
        if n["kind"] in ("doc", "module"):
            by_path[n["path"]] = n["node_id"]
        elif n["kind"] == "section":
            by_anchor[(n["path"], n["anchor"])] = n["node_id"]
            m = _NUMBERED_TITLE.match(n["title"])
            if m:
                numbered.setdefault((n["path"], int(m.group(1))), n["node_id"])

    def node_at(path):
        return by_path.get(_link_document(path, by_path))

    edges = {}
    for source_id, kind, via, spec in refs:
        target = None
        if kind == "link":
            doc, fragment = spec
            target = node_at(doc)
            if target and fragment:
                doc = _link_document(doc, by_path)
                target = (
                    by_rendered.get((doc, fragment))
                    or by_anchor.get((doc, fragment))
                    or target
                )
        elif kind == "citation":
            named, base, number = spec
            doc = (
                named
                if named in by_path
                else os.path.normpath(os.path.join(base, named)).replace(os.sep, "/")
            )
            target = numbered.get((doc, number))
        else:
            target = node_at(spec)
        if target and target != source_id:
            edges.setdefault(source_id, {})[(kind, target)] = via
    by_id = {n["node_id"]: n for n in nodes}
    for source_id, found in edges.items():
        by_id[source_id]["links"] = [
            {
                "to": to,
                "via": found[(kind, to)],
                "score": 1.0,
                "kind": kind,
                "source": "deterministic",
            }
            for kind, to in sorted(found)
        ]


def _doc_and_sections(
    path: str, root: str, walked: dict, nodes: list, refs: list, default, rendered: dict
):
    rel = _rel(path, root)
    try:
        # utf-8-sig, like every .py read here: read as plain utf-8 a BOM'd file
        # keeps its U+FEFF, so split_frontmatter never sees a leading `---` and
        # the doc drops out of the corpus silently — the ADR-K-0008 drop class,
        # for the node kind that dominates the graph. Byte-identical otherwise.
        with open(confined_path(root, path), encoding="utf-8-sig") as fh:
            text = fh.read()
    except (OSError, ValueError, PathEscape) as exc:
        raise config_loader.ConfigUnreadable(
            rel,
            [
                "%s: corpus source cannot be read as confined UTF-8; repair the source or its link"
                % rel
            ],
        ) from exc
    fm, body = split_frontmatter(text)
    if fm is None:
        return  # only frontmatter-bearing markdown is a corpus doc
    doc_id = fm.get("id") or _path_id(rel)
    doc_res = _resolve_owner(fm.get("owner"), "frontmatter", rel, _UNOWNED, default)
    visibility = _chain_visibility(
        fm.get("visibility"), _visibility_readmes(path, root, walked)
    )
    title = fm.get("title") or rel
    summary = fm.get("summary") or ""
    tags = _parse_tags(fm.get("tags")) + _keywords(title, summary)
    nodes.append(
        {
            "node_id": doc_id,
            "kind": "doc",
            "title": title,
            "path": rel,
            "anchor": None,
            "lineno": None,
            "summary": summary,
            "summary_source": "authored" if summary else "",
            "text_excerpt": " ".join(body.split())[:400],
            "owner": doc_res[0],
            "owner_source": doc_res[1],
            "owner_origin": doc_res[2],
            "tags": sorted(set(tags)),
            "visibility": visibility,
            "updated": fm.get("updated") or "",
            "parent": None,
            "children": [],
            "links": [],
        }
    )
    first_section = len(nodes)
    _sections(body, doc_id, rel, doc_res, visibility, nodes, refs, default)
    by_line = {n["lineno"]: n["node_id"] for n in nodes[first_section:]}
    counts = {}
    # Every rendered heading consumes a suffix, even one without a section node.
    for line, _depth, heading in _markdown_headings(
        _unfenced_lines(body), skip_frontmatter=False
    ):
        slug = _heading_slug(heading)
        count = counts.get(slug, 0)
        counts[slug] = count + 1
        anchor = slug if count == 0 else "%s-%d" % (slug, count)
        rendered.setdefault((rel, anchor), by_line.get(line, doc_id))


def _mask_owner_markers(body: str) -> str:
    """*body* with the delimiters of each visible owner marker blanked.

    Owner comments are declarations here, while other HTML comments stay
    hidden. Blanking the delimiters lets the shared scanner judge fences
    without erasing a real marker; line numbering stays intact. A marker that
    already stands in a comment or a fence is left alone, because its closing
    delimiter is the one that ends the comment around it."""
    masked = body
    for match in _SECTION_OWNER_RE.finditer(body):
        start, end = match.span()
        if _unfenced_lines(masked[:start] + "owner")[-1].endswith("owner"):
            shown = match.group().replace("<", " ").replace(">", " ")
            masked = masked[:start] + shown + masked[end:]
    return masked


def _sections(body, doc_id, rel, doc_res, doc_visibility, nodes, refs, default):
    lines = body.splitlines()
    visible = _unfenced_lines(_mask_owner_markers(body))
    h1_lines = {
        line
        for line, depth, _title in _markdown_headings(visible, skip_frontmatter=False)
        if depth == 1
    }
    blocks = []
    cur = None
    preamble = []  # the doc's own prose before its first section
    for i, line in enumerate(lines):
        prose = visible[i]
        m = _HEADING_RE.fullmatch(prose)
        if m or i + 1 in h1_lines:
            if cur:
                blocks.append(cur)
            cur = {
                "level": len(m.group(1)) if m else 1,
                "title": line[len(m.group(1)) :].strip() if m else line,
                "lineno": i + 1,
                "body": [],
                "markers": [],
            }
        elif cur is not None:
            cur["body"].append(line)
            cur["markers"].append(line if prose.strip() else "")
        else:
            preamble.append(line)
    if cur:
        blocks.append(cur)
    for kind, via, spec in _raw_references("\n".join(preamble), rel):
        refs.append((doc_id, kind, via, spec))

    last_h2 = None
    last_h2_res = doc_res
    seen_anchors = set()
    for b in blocks:
        if b["level"] == 1:
            last_h2 = None
            last_h2_res = doc_res
            for kind, via, spec in _raw_references(
                b["title"] + "\n" + "\n".join(b["body"]), rel
            ):
                refs.append((doc_id, kind, via, spec))
            continue
        base = _slug(b["title"])
        # A suffix can itself be another heading's base slug.
        anchor = base
        n = 1
        while anchor in seen_anchors:
            n += 1
            anchor = "%s-%d" % (base, n)
        seen_anchors.add(anchor)
        sec_id = "%s#%s" % (doc_id, anchor)
        btext = "\n".join(b["body"])
        marker = _SECTION_OWNER_RE.search("\n".join(b["markers"][:3]))
        owner, osrc, oorigin = _resolve_owner(
            marker.group(1) if marker else None,
            "marker",
            "%s#%s" % (rel, anchor),
            last_h2_res if b["level"] == 3 else doc_res,
            default,
        )
        parent = doc_id if b["level"] == 2 else (last_h2 or doc_id)
        if b["level"] == 2:
            last_h2 = sec_id
            last_h2_res = owner, osrc, oorigin
        summ = _first_sentence(btext)
        # A heading cannot open a body fence, HTML block or multiline code span.
        for source in ("#" * b["level"] + " " + b["title"], btext):
            for kind, via, spec in _raw_references(source, rel):
                refs.append((sec_id, kind, via, spec))
        nodes.append(
            {
                "node_id": sec_id,
                "kind": "section",
                "title": b["title"],
                "path": rel,
                "anchor": anchor,
                "lineno": b["lineno"],
                "summary": summ,
                "summary_source": "authored" if summ else "",
                "text_excerpt": " ".join(btext.split())[:400],
                "owner": owner,
                "owner_source": osrc,
                "owner_origin": oorigin,
                "tags": sorted(set(_keywords(b["title"], btext))),
                "visibility": doc_visibility,  # inherit the doc's visibility (no leaks)
                "updated": "",
                "parent": parent,
                "children": [],
                "links": [],
            }
        )


def _readme_pairs(readmes, root):
    """(path relative to *root*, frontmatter dict) for each README.md in
    *readmes*, in order, read by scripts/corpus_level.py read_readme, the
    reader check_A judges a README.md by, skipping one that is not there."""
    for readme in readmes:
        try:
            confined_path(root, readme)
        except PathEscape as exc:
            rel = _rel(readme, root)
            raise config_loader.ConfigUnreadable(
                rel, ["%s: corpus source README is not confined; repair its link" % rel]
            ) from exc
        fm, _ = read_readme(readme)
        if fm is not None:
            # An unreadable README may state any level and name any owner.
            # It passes on a visibility no level ranks above, so check_corpus
            # refuses each node below it rather than serve it at a looser
            # level, and _nearest_readme stops the owner walk at it, so each
            # node below it has an unknown owner.
            yield _rel(readme, root), fm


def _readmes_upward(dirpath: str, root: str):
    """Yield (path relative to *root*, frontmatter dict) for each README.md
    from *dirpath* up to *root*, nearest first."""
    return _readme_pairs(readmes_upward(dirpath, root), root)


def _visibility_readmes(path, root, walked):
    """The (rel path, frontmatter) pairs of scripts/check_structure.py
    served_chain for a node at *path*, every path in *walked* to the same
    real file included: the chain check_A judges the same file by."""
    return list(_readme_pairs(served_chain(path, root, walked), root))


def _chain_visibility(own, readmes):
    """The visibility a node takes: the most restrictive of its *own* stated
    visibility and every README's in *readmes* (rel path, frontmatter) pairs,
    else `internal`. Fails closed: a README that states none passes on what is
    stated above it, and a child stating a looser level than an ancestor
    still comes out at the ancestor's, so confidentiality cannot leak through
    a child; to publish a child, lower the README above it."""
    # The rule is scripts/config_loader.py chain_level, which a reader that
    # re-reads a file's level on disk (scripts/corpus_level.py stated_now)
    # ranks by too, so the build and that reader cannot disagree.
    return config_loader.chain_level(
        [own] + [fm.get("visibility") for _, fm in readmes]
    )


def _nearest_readme(readmes, default):
    """The owner resolution a module inherits from *readmes*, its package
    READMEs as (rel path, frontmatter) pairs, nearest first: the nearest
    README's real owner. The walk goes past a README that names none (TBD,
    absent, malformed), and only with no real owner up to the root does the
    nearest TBD README hand on *default*. A README that cannot be read stops
    the walk at an unknown owner: it may name the real owner that beats what
    lies above it and the default."""
    nearest_tbd = None
    for where, fm in readmes:
        if fm is UNREADABLE_README:
            return _UNKNOWN_OWNER
        owner = _real_owner(fm.get("owner"))
        if owner:
            return owner, "frontmatter", where
        if nearest_tbd is None and _says_tbd(fm.get("owner")):
            nearest_tbd = where
    if default and nearest_tbd:
        return default, "default", nearest_tbd
    return _UNOWNED


def _module_and_symbols(path: str, root: str, walked: dict, nodes: list, default):
    rel = _rel(path, root)
    try:
        # utf-8-sig: keep BOM'd (valid, importable) modules indexable — the
        # twin read in check_structure does the same (ADR-K-0008 review).
        with open(confined_path(root, path), encoding="utf-8-sig") as fh:
            src = fh.read()
    except (OSError, ValueError, PathEscape) as exc:
        raise config_loader.ConfigUnreadable(
            rel,
            [
                "%s: corpus source cannot be read as confined UTF-8; repair the source or its link"
                % rel
            ],
        ) from exc
    try:
        tree = ast.parse(src, filename=path)
    except (ValueError, SyntaxError):  # noqa: DROP001 -- syntax validation belongs to ruff; only parseable documented modules have corpus nodes
        return  # not parseable -> not a corpus module
    doc = ast.get_docstring(tree)
    if not doc:
        return  # only documented modules are corpus nodes
    meta, first = docstring_meta(doc)
    mod_id = _path_id(rel)
    title = meta.get("title") or rel
    summary = meta.get("summary") or first
    # owner + visibility: own docstring owner is the module's "frontmatter"; else
    # inherit the nearest package README (owner_source 'inherited').
    readmes = list(_readmes_upward(os.path.dirname(path), root))
    readme_res = _nearest_readme(readmes, default)
    mod_res = _resolve_owner(meta.get("owner"), "frontmatter", rel, readme_res, default)
    visibility = _chain_visibility(
        meta.get("visibility"), _visibility_readmes(path, root, walked)
    )
    nodes.append(
        {
            "node_id": mod_id,
            "kind": "module",
            "title": title,
            "path": rel,
            "anchor": None,
            "lineno": 1,
            "summary": summary,
            "summary_source": "authored" if summary else "",
            "text_excerpt": " ".join(doc.split())[:400],
            "body": _docstring_body(doc),
            "owner": mod_res[0],
            "owner_source": mod_res[1],
            "owner_origin": mod_res[2],
            "tags": sorted(set(_keywords(title, summary))),
            "visibility": visibility,
            "updated": "",
            "parent": None,
            "children": [],
            "links": [],
        }
    )
    exported = _exported_names(tree)
    defs = {
        n.name: n
        for n in tree.body
        if isinstance(n, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
    }
    for name in sorted(exported):
        nd = defs.get(name)
        if nd is None:
            continue  # re-exported from elsewhere; indexed where it is defined
        sdoc = ast.get_docstring(nd) or ""
        marker = _SYMBOL_OWNER_RE.search(sdoc)
        owner, so, oo = _resolve_owner(
            marker.group(1) if marker else None,
            "marker",
            "%s::%s" % (rel, name),
            mod_res,
            default,
        )
        summ = _first_sentence(sdoc)
        nodes.append(
            {
                "node_id": "%s::%s" % (mod_id, name),
                "kind": "symbol",
                "title": name,
                "path": rel,
                "anchor": name,
                "lineno": getattr(nd, "lineno", None),
                "summary": summ,
                "summary_source": "authored" if summ else "",
                "text_excerpt": " ".join(sdoc.split())[:400],
                "owner": owner,
                "owner_source": so,
                "owner_origin": oo,
                "tags": sorted(set(_keywords(name, summ))),
                "visibility": visibility,  # symbols inherit the module's visibility
                "updated": "",
                "parent": mod_id,
                "children": [],
                "links": [],
            }
        )


def _exported_names(tree) -> list:
    out = []
    for node in tree.body:
        # An annotated `__all__: list[str] = [...]` is an AnnAssign, not an
        # Assign — matching only Assign made annotated exports invisible to
        # this reader (and identically to its twin), found by a mutation check
        # in the ADR-K-0008 pass. Both readers changed together; the parity is
        # pinned by tests/unit/scripts/test_check_corpus.py::
        # test_exported_names_parity_with_the_corpus_reader. Deliberately a
        # top-level LITERAL reader: `__all__ +=` / .extend / conditional forms
        # are invisible (zero occurrences in-tree; recorded as deferred in the
        # hardening plan).
        targets = []
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            targets = [node.target]
        for t in targets:
            if (
                isinstance(t, ast.Name)
                and t.id == "__all__"
                and isinstance(node.value, (ast.List, ast.Tuple))
            ):
                out.extend(
                    elt.value
                    for elt in node.value.elts
                    if isinstance(elt, ast.Constant) and isinstance(elt.value, str)
                )
    return out


def build_corpus(root: str) -> dict:
    """Walk the repo and return the corpus dict: nodes, tree edges, and the
    AUTHORED reference edges (link / citation / mention) each document's text
    makes. Keyword edges are link_corpus's.

    Pure + deterministic: authored docstrings/frontmatter become canonical
    summaries; nodes with none are emitted with summary_source == "" (a gap the
    index_enforcer fills later, marking it "generated"). No model is ever called.
    """
    root = os.path.abspath(root)
    nodes = []
    refs = []  # (writing node, kind, via, spec) — resolved once every node exists
    rendered = {}
    default = _default_owner(root)
    walked = walked_paths(root)
    kept = kept_markdown(walked)
    for dirpath, _, filenames in sorted_tree(root, left_out_dirs(root)):
        top = _rel(dirpath, root).split(os.sep)[0]
        for f in filenames:
            full = os.path.join(dirpath, f)
            if f.endswith(".md"):
                # Any frontmatter-bearing markdown is a corpus doc (the "one
                # brain" ingests every labeled doc, not just README/AGENTS). The
                # CLAUDE.md import file is none: it holds one line and no
                # frontmatter. One file reached by several paths is one doc,
                # under the path kept_markdown keeps, which check_A judges.
                if is_import_stub(f) or kept[os.path.realpath(full)] != full:
                    continue
                _doc_and_sections(full, root, walked, nodes, refs, default, rendered)
            elif f.endswith(".py") and top in CODE_ROOTS:
                _module_and_symbols(full, root, walked, nodes, default)

    # denormalize children from parent edges
    by_id = {n["node_id"]: n for n in nodes}
    for n in nodes:
        p = n["parent"]
        if p and p in by_id:
            by_id[p]["children"].append(n["node_id"])
    for n in nodes:
        n["children"].sort()
    _attach_reference_edges(nodes, refs, rendered)
    nodes.sort(key=lambda n: n["node_id"])
    # The directories the walk above left out, which a reader that checks a
    # file now cannot ask git for: it walks the tree the same way from this
    # record, so it ranks a file by the chain the build did.
    return {
        "schema_version": SCHEMA_VERSION,
        "root": ".",
        "leave_out": leave_out_record(root, left_out_dirs(root)),
        "nodes": nodes,
    }


def _duplicate_ids(nodes):
    seen, dups = set(), set()
    for n in nodes:
        nid = n["node_id"]
        if nid in seen:
            dups.add(nid)
        seen.add(nid)
    return sorted(dups)


def _keep_generated(corpus: dict, out: str) -> None:
    """Keep generated summaries of unchanged nodes from a readable old output.

    Unknown or previously stricter visibility cannot authorize reuse at the
    rebuilt level, and a blank summary is a gap, never kept. Authored
    summaries always win, and only summaries transfer:
    every other field comes from the current source tree.
    """
    try:
        with open(out, encoding="utf-8") as fh:
            previous = json.load(fh)
        config_loader.check_json_depth(previous)
    except (OSError, ValueError, RecursionError):  # noqa: DROP001 -- an unavailable old output authorizes no summary reuse; rebuild solely from sources
        return
    if shape_fault(previous) or _duplicate_ids(previous["nodes"]):
        return
    by_id = {n["node_id"]: n for n in previous["nodes"]}
    for node in corpus["nodes"]:
        old = by_id.get(node["node_id"])
        if (
            node["summary_source"]
            or old is None
            or old.get("summary_source") != "generated"
            or not isinstance(old.get("summary"), str)
            or not old["summary"].strip()
            or any(
                old.get(key) != node[key] for key in ("path", "title", "text_excerpt")
            )
        ):
            continue
        before, now = old.get("visibility"), node["visibility"]
        if (
            before not in config_loader.VISIBILITY_ORDER
            or now not in config_loader.VISIBILITY_ORDER
            or config_loader.strictest_visibility([before, now]) != now
        ):
            continue
        node["summary"] = old["summary"]
        node["summary_source"] = "generated"


def main(argv=None) -> int:
    ap = argparse.ArgumentParser(
        description="Build wiki/corpus.json from the repo (deterministic)."
    )
    ap.add_argument("--root", default=ROOT, help="tree to index (default: repo root)")
    ap.add_argument(
        "--out",
        default=os.path.join("wiki", "corpus.json"),
        help="output path (default: wiki/corpus.json)",
    )
    args = ap.parse_args(argv)
    args.root = os.path.abspath(args.root)
    if not os.path.isdir(args.root):
        return report(
            ExitCode.USAGE,
            "build_corpus: the root is not an existing directory",
            config_loader.checkout_name(args.root),
            "pass --root a checkout directory that exists, then rerun",
        )
    try:
        corpus = build_corpus(args.root)
    except ChainWalkRefused as exc:
        return report(
            ExitCode.CONFIG,
            "build_corpus: visibility chain cannot be walked",
            exc.directory,
            "restore directory listing access, then build again; nothing was written",
        )
    except config_loader.ConfigError as exc:
        what, where, then = config_fault(
            exc, "build_corpus", "build again; nothing was written"
        )
        return report(
            ExitCode.USAGE if config_loader.is_conflict(exc) else ExitCode.CONFIG,
            what,
            where,
            then,
        )
    dups = _duplicate_ids(corpus["nodes"])
    if dups:  # node_id is the corpus primary key — fail loudly, never silently collapse
        sources = {}
        for node in corpus["nodes"]:
            if node["node_id"] in dups:
                sources.setdefault(node["node_id"], set()).add(node["path"])
        return report(
            ExitCode.FAILED,
            "build_corpus: two nodes share a node_id, the corpus's primary key",
            ", ".join(
                "%s (%s)" % (nid, ", ".join(sorted(sources[nid]))) for nid in dups
            ),
            "give each its own id, then build again; nothing was written",
        )
    out = args.out if os.path.isabs(args.out) else os.path.join(args.root, args.out)
    try:
        boundary = os.path.dirname(out) if os.path.isabs(args.out) else args.root
        out = confined_entry(boundary, out, refuse_link=True)
    except PathEscape as exc:
        return report(
            ExitCode.USAGE,
            "build_corpus: output escapes its root",
            config_loader.shown(str(exc), bare=True),
            "keep relative --out inside --root or choose an explicit absolute output",
        )
    _keep_generated(corpus, out)
    os.makedirs(os.path.dirname(out), exist_ok=True)
    write_if_changed(
        out, (json.dumps(corpus, indent=2, sort_keys=True) + "\n").encode("utf-8")
    )
    gaps = sum(1 for n in corpus["nodes"] if not n["summary_source"])
    unowned = sum(1 for n in corpus["nodes"] if n["owner_source"] == "none")
    defaulted = sum(1 for n in corpus["nodes"] if n["owner_source"] == "default")
    print(
        "wrote %s: %d nodes (%d summary gaps, %d unowned, %d on the default owner)"
        % (_rel(out, args.root), len(corpus["nodes"]), gaps, unowned, defaulted)
    )
    return ExitCode.OK


if __name__ == "__main__":
    finish(main())
