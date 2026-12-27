"""
title: Integration — shipped documents say nothing true of one host or one moment
kind: tests
layer: n/a
summary: Fails a shipped document that is true only of one machine or one moment, or that has fallen behind the code: a work id, a local port, a check that does not exist, or a missing row in the limits guide.

A shipped document is any Markdown file, or its `.md.jinja` twin, outside
config/project.json `doc_drift.history_paths`. Code spans and fences are illustrations
and are exempt from the prose rules. Every expected set is derived from what it
describes, and a scan over zero documents fails.

Jinja sources are read without rendering answers, and a definition whose
name a Jinja tag touches is not read. The port scan names a file that is not valid
UTF-8, with its byte offset, even when it found every port.

The cases that plant each fault are in test_doc_drift_proof.py, which stays in the
template.
"""

import ast
import bisect
import io
import json
import os
import posixpath
import re
import shutil
import subprocess
import sys
import unicodedata
from pathlib import Path
from typing import Any

import pytest

import isolation_guard
import optional_deps
from bounded_cache import bounded

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))
sys.path.insert(0, str(_ROOT / "scripts" / "jobs"))

import check_structure as cs  # noqa: E402
import config_loader  # noqa: E402
import exit_code_table  # noqa: E402
import review_docs  # noqa: E402
import traceability  # noqa: E402
from child_env import build_child_env  # noqa: E402
from exit_codes import ExitCode  # noqa: E402
from scripts.bounded_match import match_spans  # noqa: E402
from test_e2e_coverage import EXEMPT_KEY  # noqa: E402

pytestmark = pytest.mark.integration

_BLOCK = "doc_drift"
_CHECK_NAME_GUIDE = (_BLOCK, "check_name_guide")
_TWIN_SUFFIX = ".jinja"
_DOC_SUFFIXES = (".md", ".md" + _TWIN_SUFFIX)
# A loopback URL's port. Raw text is scanned, fences and code spans included:
# a port a reader is told to open is a claim wherever it is written.
_LOOPBACK_PORT = re.compile(r"\b(?:localhost|127\.0\.0\.1):([0-9]{2,5})\b")
# A single capital names CHECKS; every longer identifier names Python code.
# Qualified attributes and keyword arguments belong to the library being used.
# The name after the prefix is read by _word, Python's identifier grammar, and
# _continues_name reads the character before it by the same grammar.
_CHECK_START = re.compile(r"check_")
_KEYWORD_ARGUMENT = re.compile(r"\s*=(?!=)")
_LETTER = r"[A-Z](?![\w'])"
_CHECK_PROSE = re.compile(
    r"\b[Cc]hecks?\s+(%s(?:(?:\s*[–-]\s*|\s+to\s+)%s)?"
    r"(?:(?:,\s*(?:(?:and|or)\s+)?|\s+(?:and|or)\s+)%s"
    r"(?:(?:\s*[–-]\s*|\s+to\s+)%s)?)*)" % ((_LETTER,) * 4)
)
# copier.yml's `_exclude` entries carry jinja conditionals; an entry with one
# is answer-driven, an entry without one never ships.
_JINJA_TAG = re.compile(r"\{%.*?%\}")
_DEF_GAP = re.compile(r"(?:[ \t\f]|\\\r?\n)+")
_PYTHON_JINJA_TAG = re.compile(r"\{%.*?%\}|\{\{.*?\}\}|\{#.*?#\}", re.DOTALL)
# A definition's keyword and name token, matched from the node's column.
# The condition of one such entry's `{% if <condition> %}` tag.
_JINJA_IF = re.compile(r"\{%-?\s*if\s+(.*?)\s*-?%\}")
# One entry of the README's layout tree: a box-drawing branch, then a name
# with a trailing slash (a directory; files carry none).
_TREE_DIR = re.compile(r"^[├└]── (\S+)/")
# A waiver pragma as a checker's own module-level `re.compile` spells it in
# source: `#\s*<word>-ok`. Read over source text, so the `\s*` is literal.
_PRAGMA = re.compile(r"#\\s\*([a-z]+(?:-[a-z]+)*-ok)")
# The checkers whose module-level regexes may declare a pragma.
_CHECKER_GLOB = "scripts/check_*.py"
# check_practices.py runs a practice whose status starts with this; any other
# status is a way to switch one off, so it is a waiver.
_ACTIVE_STATUS = "on"
# The tables the two guides are read through, found by their columns so a
# heading can be reworded without blinding the gate.
_EXIT_TABLE = ("Script", "Exit")
_PASSES_THROUGH = "passes through"
# The key whose prefixes exempt a document from this gate: a waiver too.
_HISTORY_KEY = "history_paths"
_HISTORY_PATH = (_BLOCK, _HISTORY_KEY)
_PHRASES_PATH = (_BLOCK, "forbidden_phrases")
# The child-process allowlist module and the names of its config block and of
# the tuple of keys it reads; every key there widens or narrows what a child
# inherits, so each is a lever the limits guide names.
_CHILD_ENV = "scripts/child_env.py"
_CHILD_ENV_NAMES = ("_BLOCK", "_BLOCK_KEYS")


class DocDriftConfigError(AssertionError):
    """The gate cannot judge: the manifest or a block it reads is missing or
    malformed. Raised, never skipped."""


# --- config ---------------------------------------------------------------


def load_manifest(root):
    try:
        manifest = config_loader.read(str(root))
    except config_loader.ConfigError as exc:
        raise DocDriftConfigError(str(exc)) from None
    return manifest


def drift_policy(manifest: dict[str, Any]) -> dict[str, Any]:
    """The `doc_drift` keys this file reads, validated. The loader judges the
    block against its `KEYS` rows; a refusal, or a reason that is not a
    non-empty string, raises DocDriftConfigError naming the key, so a typo
    cannot fall back to nothing."""
    try:
        values = config_loader.resolve(
            manifest,
            config_loader.rows(_HISTORY_PATH, _PHRASES_PATH),
            config_loader.CONFIG_FILE,
            environ={},
            stream=io.StringIO(),
        )
    except config_loader.ConfigError as exc:
        raise DocDriftConfigError(str(exc)) from None
    compiled = []
    for pattern, reason in sorted(values[_PHRASES_PATH].items()):
        if not isinstance(reason, str) or not reason.strip():
            raise DocDriftConfigError(
                "config/project.json: `%s.forbidden_phrases` has an entry without "
                "a reason; correct each reason to a non-empty string" % _BLOCK
            )
        try:
            regex = config_loader.compile_pattern(
                pattern, "%s.forbidden_phrases" % _BLOCK, "config/project.json"
            )
        except config_loader.ConfigError as exc:
            raise DocDriftConfigError(str(exc)) from None
        compiled.append((regex, reason))
    return {_HISTORY_KEY: tuple(values[_HISTORY_PATH]), "forbidden_phrases": compiled}


def work_mention(manifest):
    """The `work_naming` mention regex: finds any campaign or slice id in prose,
    with or without a `<project>:` prefix."""
    policy, errs = cs.work_naming_policy(manifest)
    if policy is None:
        raise DocDriftConfigError("config/project.json: " + "; ".join(errs))
    return cs.id_grammar(policy)["mention"]


def _nonempty_str(block, key):
    value = block.get(key)
    if not isinstance(value, str) or not value.strip():
        raise DocDriftConfigError(
            "config/project.json: `%s.%s` must be a non-empty string" % (_BLOCK, key)
        )
    return value


def entry_policy(manifest):
    """The `doc_drift` keys the entry-document, guide-audience, limits-guide
    and upgrade-guide rules read, validated the way `drift_policy` validates
    its own: a missing or mistyped key raises naming it."""
    block = manifest.get(_BLOCK)
    if not isinstance(block, dict):
        raise DocDriftConfigError(
            "config/project.json: `%s` is missing or not an object" % _BLOCK
        )
    one_hop = block.get("one_hop")
    if (
        not isinstance(one_hop, dict)
        or not one_hop
        or not all(
            isinstance(doc, str)
            and doc.strip()
            and isinstance(targets, list)
            and targets
            and all(isinstance(t, str) and t.strip() for t in targets)
            for doc, targets in one_hop.items()
        )
    ):
        raise DocDriftConfigError(
            "config/project.json: `%s.one_hop` must map each entry document to a "
            "non-empty list of the documents it links to" % _BLOCK
        )
    audiences = block.get("audiences")
    if (
        not isinstance(audiences, list)
        or not audiences
        or not all(isinstance(a, str) and a.strip() for a in audiences)
        or len(set(audiences)) != len(audiences)
    ):
        raise DocDriftConfigError(
            "config/project.json: `%s.audiences` must be a non-empty list of "
            "distinct names, in the order a cell lists them" % _BLOCK
        )
    policy = {"one_hop": {d: tuple(t) for d, t in sorted(one_hop.items())}}
    policy["audiences"] = tuple(audiences)
    for key in ("layout_heading", "roster", "limits_guide", "upgrade_guide"):
        policy[key] = _nonempty_str(block, key)
    policy["gate_target"] = _nonempty_str(block, "gate_target")
    policy["settings_reference"] = _nonempty_str(block, "settings_reference")
    policy["features_reference"] = _nonempty_str(block, "features_reference")
    return policy


# --- the documents --------------------------------------------------------


def _untwinned(relpath):
    return relpath.removesuffix(_TWIN_SUFFIX)


def shipped_docs(root, history_paths):
    """[(relpath, text)] for every shipped Markdown document under *root* and
    every `.md.jinja` twin, sorted. A path (twin suffix stripped) under a
    history prefix is history and is left out; a symlink is read under its
    target's name, as `cs._markdown_texts` does."""
    out = []
    for dirpath, _dirs, files in cs.walk(str(root)):
        for name in files:
            full = os.path.join(dirpath, name)
            if not name.endswith(_DOC_SUFFIXES) or os.path.islink(full):
                continue
            relpath = os.path.relpath(full, str(root)).replace(os.sep, "/")
            if _untwinned(relpath).startswith(history_paths):
                continue
            with open(full, encoding="utf-8") as fh:
                out.append((relpath, fh.read()))
    return sorted(out)


def _git_listed(root, *, untracked=True):
    """Files git would hand a commit: tracked plus, with *untracked*,
    untracked-and-unignored. None when *root* is not a git work tree. Ignored
    files are generated views (wiki/corpus.json, llms-full.txt) that copy
    Markdown text verbatim, so reading them would let a doc declare its own
    port."""
    if shutil.which("git") is None:
        return None
    env = build_child_env()
    probe = subprocess.run(
        review_docs.git_argv(str(root), "rev-parse", "--is-inside-work-tree"),
        cwd=str(root),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        universal_newlines=True,
        env=env,
    )
    if probe.returncode != 0 or probe.stdout.strip() != "true":
        return None
    which = (
        ["--cached", "--others", "--exclude-standard"] if untracked else ["--cached"]
    )
    listed = subprocess.run(
        review_docs.git_argv(str(root), "ls-files", "-z", *which),
        cwd=str(root),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        env=env,
        check=True,
    )
    return sorted(p for p in listed.stdout.decode("utf-8").split("\0") if p)


def _non_markdown_files(root):
    listed = _git_listed(root)
    if listed is None:
        listed = []
        for dirpath, _dirs, files in cs.walk(str(root)):
            for name in files:
                full = os.path.join(dirpath, name)
                listed.append(os.path.relpath(full, str(root)).replace(os.sep, "/"))
    return [p for p in listed if not p.endswith(_DOC_SUFFIXES)]


def declared_ports(root, wanted):
    """Declared port strings and named UTF-8 findings in non-Markdown files.

    NUL-containing binaries follow shipped_sources' binary rule. Every text
    file is decoded strictly, even after all ports have been found, because
    discarding bytes can manufacture a declaration that the source never held.
    """
    found = set()
    findings = []
    pattern = (
        re.compile(
            r"(?<![0-9])(%s)(?![0-9])" % "|".join(sorted(map(re.escape, wanted)))
        )
        if wanted
        else None
    )
    for relpath in _non_markdown_files(root):
        full = Path(root) / relpath
        if full.is_symlink() or not full.is_file():
            continue
        try:
            data = full.read_bytes()
        except OSError:  # noqa: DROP001 -- an unreadable file holds no pattern to find
            continue
        if b"\0" in data:
            continue
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError as exc:
            findings.append(
                "%s: byte offset %d: not UTF-8 (%s)" % (relpath, exc.start, exc.reason)
            )
            continue
        if pattern is not None:
            found.update(pattern.findall(text))
    return found, findings


# --- the rules ------------------------------------------------------------


@bounded(str(_ROOT))
def python_names(root):
    """Python module stems and function/class definitions, including twins.

    Jinja tags are removed from twins, preserving newlines so syntax errors
    name their source line. A definition whose name token has an expression
    or statement tag at its edge or inside it is not returned, since its
    rendered name is unknown; a comment tag renders to nothing, so removing
    it is the rendering. A name is returned as Python binds it (NFKC).
    Unparseable Python, twin or plain, is never skipped.
    """
    names = set()
    for dirpath, _dirs, files in cs.walk(str(root)):
        for name in files:
            stem = name.removesuffix(_TWIN_SUFFIX)
            full = Path(dirpath) / name
            if not stem.endswith(".py") or full.is_symlink():
                continue
            names.add(stem[:-3])
            source, cuts = full.read_text(encoding="utf-8"), set()
            if name.endswith(_TWIN_SUFFIX):
                source, cuts = _strip_jinja(source)
            tree = ast.parse(source, filename=str(full))
            starts = [0] + [n + 1 for n, c in enumerate(source) if c == "\n"]
            for node in ast.walk(tree):
                if not isinstance(
                    node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
                ):
                    continue
                token = _definition_token(source, starts, node)
                if token is None:
                    raise AssertionError(
                        "%s:%d: no definition token for %r"
                        % (full, node.lineno, node.name)
                    )
                if not any(token[0] <= cut <= token[1] for cut in cuts):
                    names.add(node.name)
    return names


def _definition_token(source, starts, node):
    """(start, end) of *node*'s name token in *source*, whose line *n* starts
    at offset ``starts[n - 1]``, or None when the text at its column is no
    definition naming it."""
    line_start = starts[node.lineno - 1]
    line_end = source.find("\n", line_start)
    line = source[line_start : None if line_end < 0 else line_end]
    # ast columns count UTF-8 bytes; the slices below count characters.
    column = len(line.encode("utf-8")[: node.col_offset].decode("utf-8"))
    start, end = _word(source, line_start + column)
    if source[start:end] == "async":
        start, end = _word(source, _past_gap(source, end))
    if source[start:end] not in ("def", "class"):
        return None
    start, end = _word(source, _past_gap(source, end))
    if unicodedata.normalize("NFKC", source[start:end]) != node.name:
        return None
    return start, end


def _past_gap(source, at):
    """The offset past the blanks and backslash continuations at *at*."""
    gap = _DEF_GAP.match(source, at)
    return gap.end() if gap else at


def _word(source, at):
    """(at, end) of the longest identifier in *source* that starts at *at*."""
    end = at
    # str.isidentifier is Python's own XID grammar, which a regex \w is not.
    while end < len(source) and source[at : end + 1].isidentifier():
        end += 1
    return at, end


def _continues_name(source, at):
    """Whether the character before *at* continues an identifier or is an
    attribute's dot, so a name starting at *at* is part of a longer one."""
    # A regex \w misses a combining mark and a middle dot, which Python's
    # XID_Continue grammar counts.
    return at > 0 and (source[at - 1] == "." or ("_" + source[at - 1]).isidentifier())


def _strip_jinja(source):
    """Source with Jinja tags removed, newlines kept, and the offsets in the
    result where an expression or statement tag was removed."""
    out, cuts, last = [], set(), 0
    for match in _PYTHON_JINJA_TAG.finditer(source):
        out += [source[last : match.start()], "\n" * match[0].count("\n")]
        if not match[0].startswith("{#"):
            cuts.add(sum(map(len, out)))
        last = match.end()
    return "".join(out) + source[last:], cuts


def _prose_letters(citation):
    letters = []
    for part in re.split(r",|\band\b|\bor\b", citation):
        ends = re.findall(r"[A-Z]", part)
        if len(ends) == 2:
            low, high = ends
            if low > high:
                letters.append(low + "–" + high)
            else:
                letters.extend(chr(c) for c in range(ord(low), ord(high) + 1))
        else:
            letters.extend(ends)
    return letters


def check_citation_findings(docs, letters, names):
    """Unknown check names with their document and line; fences are examples.

    Inline code cites checks as prose does: names, letters, lists and ranges
    are read inside code spans too. CHECKS decides whether a letter runs, even
    if a retired function remains defined in Python.
    """
    findings = []
    for relpath, text in docs:
        unfenced = "\n".join(cs._unfenced_lines(text))
        for match in _CHECK_START.finditer(unfenced):
            if _continues_name(unfenced, match.start()):
                continue
            start, end = _word(unfenced, match.start())
            if end == match.end() or _KEYWORD_ARGUMENT.match(unfenced, end):
                continue
            name = unicodedata.normalize("NFKC", unfenced[start:end])
            suffix = name[len("check_") :]
            is_letter = re.fullmatch(r"[A-Z]", suffix) is not None
            if is_letter and suffix not in letters:
                reason = "check_structure.CHECKS has no check " + suffix
            elif not is_letter and name not in names:
                reason = "no Python file is or defines " + name
            else:
                continue
            line_number = unfenced.count("\n", 0, match.start()) + 1
            findings.append(
                "%s:%d: cites %s, but %s -- name a check that exists"
                % (relpath, line_number, name, reason)
            )
        # Only the span delimiters are blanked, to spaces of the same width, so
        # `check Q` is read like prose and line numbers are kept.
        prose = cs._INLINE_CODE.sub(
            lambda m: " " * len(m[1]) + m[2] + " " * len(m[1]), unfenced
        )
        for match in _CHECK_PROSE.finditer(prose):
            unknown = [c for c in _prose_letters(match[1]) if c not in letters]
            if unknown:
                line_number = prose.count("\n", 0, match.start()) + 1
                findings.append(
                    "%s:%d: cites %s, but check_structure.CHECKS lacks %s -- "
                    "name a check that runs"
                    % (relpath, line_number, match[0], ", ".join(unknown))
                )
    return sorted(findings)


_paragraphs = cs.markdown_paragraphs
_blank_code_spans = cs.blank_code_spans
_WHITESPACE_RUN = re.compile(r"\s+")


def _scan_text(text: str) -> tuple[str, list[int]]:
    """A paragraph as the phrase scan reads it: code spans blanked, then every
    whitespace run one space, so a hard wrap or a doubled space cannot split a
    literal-space phrase; with, for each character of that text, its offset in
    *text*, so a finding still names the line the match is on."""
    blanked = _blank_code_spans(text)
    pieces: list[str] = []
    origin: list[int] = []
    last = 0
    for run in _WHITESPACE_RUN.finditer(blanked):
        pieces.append(blanked[last : run.start()] + " ")
        origin.extend(range(last, run.start()))
        origin.append(run.start())
        last = run.end()
    pieces.append(blanked[last:])
    origin.extend(range(last, len(blanked)))
    return "".join(pieces), origin


def _line_of(
    scanned: str, origin: list[int], span: tuple[int, int], starts: list[int]
) -> int:
    """The 0-based line, within its paragraph, of the first non-space
    character of the match at *span* in the scanned text. A pattern may open on
    the whitespace before its word, and in a joined paragraph that whitespace
    can be the previous line's break."""
    matched = scanned[span[0] : span[1]]
    first = span[0] + len(matched) - len(matched.lstrip())
    if not origin:
        return 0
    offset = origin[min(first, len(origin) - 1)]
    return bisect.bisect_right(starts, offset) - 1


def moment_and_host_findings(
    docs: list[tuple[str, str]],
    policy: dict[str, Any],
    mention: re.Pattern[str],
    port_root: Path,
    *,
    timeout: float | None = None,
) -> list[str]:
    """Findings for rule (a) over *docs*: a concrete work id or a forbidden
    phrase in prose, or a loopback port in raw text that no non-Markdown file
    under *port_root* declares. Each finding is `relpath:line: message`."""
    findings: list[str] = []
    ports: dict[str, list[tuple[str, int, str]]] = {}
    prose = []
    for relpath, text in docs:
        for i, line in enumerate(cs._unfenced_lines(text), 1):
            # A code span may wrap onto the next line, so the paragraph keeps
            # its code and blanks it joined, for the work id and the phrases.
            prose.append((relpath, i, line))
        for i, line in enumerate(text.split("\n"), 1):
            for m in _LOOPBACK_PORT.finditer(line):
                ports.setdefault(m.group(1), []).append((relpath, i, m.group(0)))
    paragraphs = [
        (relpath, first, starts, *_scan_text(text))
        for relpath, first, text, starts in _paragraphs(prose)
    ]
    for relpath, first, starts, scanned, origin in paragraphs:
        # The same blanked text as the phrase scan, so one definition of a code
        # span exempts both and a match is reported on the line it starts on.
        findings.extend(
            "%s:%d: names the work id %r in prose -- a slice id is history; "
            "say what is true now, or move the text under doc_drift."
            "history_paths"
            % (
                relpath,
                first + _line_of(scanned, origin, m.span(), starts),
                m.group(0),
            )
            for m in mention.finditer(scanned)
        )
    for regex, reason in policy["forbidden_phrases"]:
        # The bounded child enumerates every match, so no configured pattern
        # runs here. A paragraph holds many lines, so every match is a finding:
        # stopping at the first would hide a second report beside it.
        spans = match_spans(
            regex.pattern,
            "doc_drift.forbidden_phrases",
            [scanned for _path, _number, _starts, scanned, _origin in paragraphs],
            timeout=timeout,
        )
        for (relpath, first, starts, scanned, origin), hits in zip(
            paragraphs, spans, strict=True
        ):
            findings.extend(
                "%s:%d: %r -- %s"
                % (
                    relpath,
                    first + _line_of(scanned, origin, hit, starts),
                    " ".join(scanned[hit[0] : hit[1]].split()),
                    reason,
                )
                for hit in hits
            )
    declared, decode_findings = declared_ports(port_root, set(ports))
    findings.extend(decode_findings)
    for port in sorted(set(ports) - declared):
        for relpath, i, url in ports[port]:
            findings.append(
                "%s:%d: names %s, but no non-Markdown file declares port %s -- "
                "a port from one machine" % (relpath, i, url, port)
            )
    return sorted(findings)


def _unconditional_exclusions(root):
    """Read unconditional Copier patterns, one a line as copier splits them and
    in its order, since a `!` line takes back an earlier one; or None outside
    the template."""
    copier_yml = Path(root) / "copier.yml"
    if not copier_yml.is_file():
        return None
    yaml = optional_deps.importorskip("yaml", extra="template")
    cfg = yaml.safe_load(copier_yml.read_text(encoding="utf-8"))
    entries = cfg.get("_exclude") if isinstance(cfg, dict) else None
    if not isinstance(entries, list) or not all(
        isinstance(e, str) and e.strip() for e in entries
    ):
        raise DocDriftConfigError("copier.yml: `_exclude` must list nonblank strings")
    return [ln for e in entries if "{%" not in e for ln in e.splitlines() if ln]


def shipped_sources(
    root: Path, files: list[str] | None = None
) -> tuple[list[tuple[str, str]], int]:
    """Return shipped source texts and the number of NUL-containing binaries.

    Plain sources replaced by template twins do not ship; twins are read raw.
    """
    from test_copier_shipping import _matcher

    files = _git_listed(root) if files is None else files
    if files is None:
        raise DocDriftConfigError("cannot list shipped sources with git")
    excluded = _unconditional_exclusions(root)
    if excluded is None:
        raise DocDriftConfigError("copier.yml: cannot derive shipped sources")
    match = _matcher(excluded)
    sources = []
    binary_count = 0
    shipped_count = 0
    for path in files:
        destination = _untwinned(path)
        if match(destination) or (
            not path.endswith(_TWIN_SUFFIX) and path + _TWIN_SUFFIX in files
        ):
            continue
        data = (Path(root) / path).read_bytes()
        shipped_count += 1
        if b"\0" in data:
            binary_count += 1
            continue
        sources.append((path, data.decode("utf-8")))
    if not shipped_count:
        raise DocDriftConfigError("zero shipped files")
    return sources, binary_count


# --- rule (b): a newcomer reaches every guide, and the tree is true --------


def one_hop_findings(one_hop, texts, known):
    """*one_hop*: {entry doc: [targets]}; *texts*: {relpath: text} for every
    Markdown file; *known*: every Markdown path. An entry doc that is absent,
    a target that does not exist, or a target the doc does not name by link or
    path, is one finding each."""
    findings = []
    for doc, targets in sorted(one_hop.items()):
        if doc not in texts:
            findings.append("%s: the entry document does not exist" % doc)
            continue
        if not targets:
            findings.append("%s: names no one-hop target -- zero items" % doc)
        reached = cs._document_references(doc, texts[doc], known)
        for target in targets:
            if target not in known:
                findings.append("%s: one-hop target %s does not exist" % (doc, target))
            elif target not in reached:
                findings.append(
                    "%s: does not link to %s, so a newcomer cannot reach it in one "
                    "hop" % (doc, target)
                )
    return findings


def roster_reach_findings(roster, texts, known):
    """Every Markdown document beside *roster* (its directory's members) must be
    named from it, so the README's hop to the roster reaches each guide."""
    if roster not in texts:
        return ["%s: the roster does not exist" % roster]
    base = posixpath.dirname(roster)
    members = sorted(p for p in known if posixpath.dirname(p) == base and p != roster)
    if not members:
        return ["%s: its directory holds no other document -- zero items" % roster]
    reached = cs._document_references(roster, texts[roster], known)
    return [
        "%s: does not name %s, so no entry document reaches it" % (roster, m)
        for m in members
        if m not in reached
    ]


def layout_tree(text, heading):
    """The directory names in the first fenced block under `## <heading>`, or
    None when there is no such heading or no fence under it."""
    lines = text.split("\n")
    target = "## " + heading
    try:
        start = next(i for i, ln in enumerate(lines) if ln.strip() == target)
    except StopIteration:  # noqa: DROP001 -- None when the heading is absent, as documented
        return None
    names, fenced = [], False
    for line in lines[start + 1 :]:
        if line.startswith("```"):
            if fenced:
                return names
            fenced = True
            continue
        if not fenced and line.startswith("## "):
            return None
        if fenced:
            m = _TREE_DIR.match(line)
            if m:
                names.append(m.group(1))
    return names if fenced else None


def taxonomy_findings(text, taxonomy, extra=()):
    """Require every gate taxonomy name and allow declared project rows."""
    heading = re.search(r"(?m)^## 2\. Directory taxonomy[ \t]*$", text)
    if heading is None:
        return ["CONVENTIONS.md: no section 2 directory taxonomy"]
    section = re.split(r"(?m)^## ", text[heading.end() :], maxsplit=1)[0]
    table = cs._pipe_table(section, ("Dir", "kind", "What goes in", "What does NOT"))
    if table is None or not table[1]:
        return ["CONVENTIONS.md: no non-empty directory taxonomy table in section 2"]
    header, rows = table
    names = set()
    for row in rows:
        cell = row[header.index("dir")]
        path = re.fullmatch(r"`([^`/\\]+(?:/[^`/\\]+)*)`", cell)
        if path is None or any(
            part in (".", "..") for part in path.group(1).split("/")
        ):
            return ["CONVENTIONS.md: invalid directory taxonomy cell %r" % cell]
        names.add(path.group(1).split("/", 1)[0])
    expected = set(taxonomy)
    table_only = names - expected - set(extra)
    gate_only = expected - names
    return (
        [
            "CONVENTIONS.md: taxonomy table and check_structure.TAXONOMY disagree: "
            "table only %s; gate only %s" % (sorted(table_only), sorted(gate_only))
        ]
        if table_only or gate_only
        else []
    )


def shipping_toplevel_dirs(root, manifest):
    """The top-level directories a reader of this tree meets: every taxonomy
    directory present, every `structure.extra_toplevel` name, and every
    top-level dot-directory git tracks (without a git work tree: every one
    present outside IGNORE_DIRS). An untracked dot-directory, such as an
    editor's settings, is local state and ships nowhere."""
    root = Path(root)
    extra = (manifest.get("structure") or {}).get("extra_toplevel")
    if not isinstance(extra, list):
        raise DocDriftConfigError(
            "config/project.json: `structure.extra_toplevel` is missing or not a list"
        )
    expected = {d for d in cs.TAXONOMY if (root / d).is_dir()} | set(extra)
    listed = _git_listed(root, untracked=False)
    if listed is None:
        dots = {
            p.name
            for p in root.iterdir()
            if p.name.startswith(".") and p.is_dir() and p.name not in cs.IGNORE_DIRS
        }
    else:
        dots = {p.split("/", 1)[0] for p in listed if p.startswith(".") and "/" in p}
    return expected | dots


def layout_findings(doc, text, heading, expected, root):
    """The layout tree under `## <heading>` in *doc* lists every *expected*
    directory, and every directory it lists exists under *root*."""
    listed = layout_tree(text, heading)
    if listed is None:
        return ["%s: no fenced tree under `## %s`" % (doc, heading)]
    if not listed:
        return ["%s: the tree under `## %s` lists no directory" % (doc, heading)]
    if not expected:
        return ["no shipping top-level directory derived -- zero items"]
    findings = [
        "%s: the layout tree omits %s/, which ships at the top level" % (doc, d)
        for d in sorted(set(expected) - set(listed))
    ]
    findings.extend(
        "%s: the layout tree lists %s/, which does not exist" % (doc, d)
        for d in listed
        if not (Path(root) / d).is_dir()
    )
    return findings


def audience_findings(roster, text, audiences):
    """The roster's `## What ships here` table carries an Audience column, and
    each row's cell is a non-empty comma-joined subset of *audiences*, in
    their order."""
    table = cs._roster_table(text)
    if not table or not table[0]:
        return ["%s: no `## What ships here` table" % roster]
    header, rows = table
    if "audience" not in header:
        return ["%s: the roster has no Audience column" % roster]
    col = header.index("audience")
    if not rows:
        return ["%s: the roster has no rows -- zero items" % roster]
    findings = []
    for row in rows:
        member = row[0] if row else "?"
        cell = row[col] if col < len(row) else ""
        names = [a.strip() for a in cell.split(",")] if cell.strip() else []
        order = [audiences.index(a) for a in names if a in audiences]
        if not names:
            findings.append("%s: %s names no audience" % (roster, member))
        elif len(order) != len(names) or order != sorted(set(order)):
            findings.append(
                "%s: %s names %r -- each audience must be one of %s, listed once "
                "and in that order" % (roster, member, cell, ", ".join(audiences))
            )
    return findings


# --- rule (c): the limits guide names every waiver and every exit code ------


def derived_waivers(root):
    """Every way this tree lets a project switch a rule off, read from the
    code and registry that grant it: a pragma a checker compiles at module
    level, a gate-runner policy key, the mypy kill switch, a dict-valued
    ruleset key in config/practices.json, a practice status that is not the
    active one, every key of the child-process allowlist's block, the
    history prefixes this gate exempts, the end-to-end gate's endpoint
    exemptions (tests/integration/test_e2e_coverage.py `EXEMPT_KEY`, by leaf),
    the two keys that excuse a requirement or a whole project from
    requirement traceability (scripts/traceability.py `GAPS_KEY` and
    `EMPTY_KEY`, by leaf), and the keys that let a test reach past the
    strictest isolation rule (tests/isolation_guard.py `WAIVERS`, whole: the
    leaf `exempt` is the end-to-end gate's too)."""
    root = Path(root)
    found = set()
    checkers = sorted(root.glob(_CHECKER_GLOB))
    if not checkers:
        raise DocDriftConfigError("no %s found -- zero items" % _CHECKER_GLOB)
    for path in checkers:
        source = path.read_text(encoding="utf-8")
        for node in ast.parse(source).body:
            if (
                isinstance(node, ast.Assign)
                and isinstance(node.value, ast.Call)
                and isinstance(node.value.func, ast.Attribute)
                and node.value.func.attr == "compile"
            ):
                found.update(
                    _PRAGMA.findall(ast.get_source_segment(source, node) or "")
                )
    found.update(cs._POLICY_KEYS)
    found.add(cs._OVERRIDE_KILL_SWITCH)
    found.update(child_env_keys(root))
    found.add("%s.%s" % (_BLOCK, _HISTORY_KEY))
    found.add(EXEMPT_KEY.rsplit(".", 1)[-1])
    for key in (traceability.GAPS_KEY, traceability.EMPTY_KEY):
        found.add(key.rsplit(".", 1)[-1])
    found.update(isolation_guard.WAIVERS)
    registry_path = root / "config" / "practices.json"
    if not registry_path.is_file():
        raise DocDriftConfigError("config/practices.json is missing")
    registry = json.loads(registry_path.read_text(encoding="utf-8"))
    rulesets = registry.get("rulesets")
    practices = registry.get("practices")
    if not isinstance(rulesets, dict) or not isinstance(practices, list):
        raise DocDriftConfigError(
            "config/practices.json: `rulesets` or `practices` is missing or mistyped"
        )
    for tool, rules in sorted(rulesets.items()):
        if not isinstance(rules, dict):
            continue  # `_comment`: a string, not a tool
        found.update(
            "rulesets.%s.%s" % (tool, key)
            for key, value in rules.items()
            if isinstance(value, dict)
        )
    found.update(
        p["status"]
        for p in practices
        if isinstance(p, dict)
        and isinstance(p.get("status"), str)
        and not p["status"].startswith(_ACTIVE_STATUS)
    )
    return sorted(found)


def child_env_keys(root):
    """`<block>.<key>` for every key the child-process allowlist reads, from
    the module's own `_BLOCK` and `_BLOCK_KEYS` literals. A module without
    them is a finding, never an empty set."""
    path = Path(root) / _CHILD_ENV
    if not path.is_file():
        raise DocDriftConfigError("%s is missing" % _CHILD_ENV)
    values = {}
    for node in ast.parse(path.read_text(encoding="utf-8")).body:
        if isinstance(node, ast.Assign) and len(node.targets) == 1:
            target = node.targets[0]
            if isinstance(target, ast.Name) and target.id in _CHILD_ENV_NAMES:
                values[target.id] = ast.literal_eval(node.value)
    block, keys = (values.get(n) for n in _CHILD_ENV_NAMES)
    if not isinstance(block, str) or not isinstance(keys, tuple) or not keys:
        raise DocDriftConfigError(
            "%s: no %s literal -- zero items"
            % (_CHILD_ENV, " or ".join(_CHILD_ENV_NAMES))
        )
    return sorted("%s.%s" % (block, k) for k in keys if not k.startswith("_"))


def _backticked(text):
    """Every inline-code span outside fenced code, whole and split on
    whitespace, so `rm -rf src/frontend` names `src/frontend`."""
    spans = set()
    for line in cs._unfenced_lines(text):
        for span in cs._BACKTICKED.findall(line):
            spans.add(span.strip())
            spans.update(span.split())
    return spans


# The header of the limits guide's waiver table, whose first cell names a waiver.
_WAIVER_HEADER = "| Waiver |"


def waiver_rows(text):
    """The code spans of the first cell of each row of the waiver table: a
    waiver named only in prose elsewhere in the guide has no row."""
    named = set()
    in_table = False
    for line in cs._unfenced_lines(text):
        if line.startswith(_WAIVER_HEADER):
            in_table = True
            continue
        if in_table and not line.startswith("|"):
            in_table = False
        if in_table:
            named.update(_backticked(line.split("|")[1]))
    return named


def waiver_findings(guide, text, waivers):
    if not waivers:
        return ["no waiver derived -- zero items"]
    named = waiver_rows(text)
    if not named:
        return ["%s: holds no `%s` table" % (guide, _WAIVER_HEADER)]
    return [
        "%s: the waiver table has no row for `%s`" % (guide, w)
        for w in waivers
        if w not in named
    ]


def exit_codes(path, root=_ROOT):
    """(codes, passes_through) for the script at *path*, by the ExitCode enum
    of *root*. scripts/exit_code_table.py is the one reader of what a script
    can exit with; this gate and the generated table share it."""
    return exit_code_table.exit_codes(path, root)


def gate_scripts(root, target):
    """Every `*.py` a recipe reachable from make *target* runs. A makefile
    the reader cannot read fully is a finding, never a smaller set."""
    try:
        return exit_code_table.gate_scripts(root, target)
    except exit_code_table.TableError as exc:
        raise DocDriftConfigError(str(exc)) from exc


def _code_cell_findings(guide, cell, script, codes, passes):
    missing = [
        str(c) for c in sorted(codes) if not re.search(r"(?<!\d)%d(?!\d)" % c, cell)
    ]
    findings = []
    if missing:
        findings.append(
            "%s: the row for `%s` omits exit code(s) %s"
            % (guide, script, ", ".join(missing))
        )
    if passes and _PASSES_THROUGH not in cell.lower():
        findings.append(
            "%s: the row for `%s` does not say it %s a child's code"
            % (guide, script, _PASSES_THROUGH)
        )
    return findings


def _rows_naming(table, column, item):
    header, rows = table
    col = header.index(column.lower())
    return [
        row
        for row in rows
        if col < len(row)
        and item in {s.strip() for s in cs._BACKTICKED.findall(row[col])}
    ]


def exit_code_findings(guide, text, root, scripts):
    """Each gate script has a row in the guide's Script/Exit table whose Exit
    cell names every code the script can exit with."""
    if not scripts:
        return ["no gate script derived -- zero items"]
    table = cs._pipe_table(text, _EXIT_TABLE)
    if table is None:
        return ["%s: no table with the columns %s" % (guide, ", ".join(_EXIT_TABLE))]
    exit_col = table[0].index("exit")
    findings = []
    for script in scripts:
        path = Path(root) / script
        if not path.is_file():
            findings.append(
                "%s: the gate runs %s, which does not exist" % (guide, script)
            )
            continue
        codes, passes = exit_codes(path, root)
        if not codes and not passes:
            findings.append("%s: no exit code derived -- zero items" % script)
            continue
        rows = _rows_naming(table, "Script", script)
        if not rows:
            findings.append("%s: no exit-code row names `%s`" % (guide, script))
        for row in rows:
            cell = row[exit_col] if exit_col < len(row) else ""
            findings.extend(_code_cell_findings(guide, cell, script, codes, passes))
    return findings


# --- rule (d): the upgrade guide names what copier does to a project --------


def _command_items(command):
    """(scripts, removed paths) one `_tasks`/`_migrations` command names: a
    list command runs its `.py` and removes the paths each `--prune` names; a string command is `rm` over the paths after
    its flags (yaml folds a multi-line string, so whitespace splits it)."""
    if isinstance(command, dict):
        command = command.get("command")
    if isinstance(command, list):
        # `--prune PATH` is how keep_edited_retired.py retires a path; the path
        # is a removed path even when it ends in `.py`, never a script.
        pruned = [
            command[i + 1]
            for i, c in enumerate(command[:-1])
            if c == "--prune" and isinstance(command[i + 1], str)
        ]
        scripts = [
            c
            for c in command
            if isinstance(c, str) and c.endswith(".py") and c not in pruned
        ]
        if scripts:
            return scripts, pruned
    if isinstance(command, str):
        words = command.split()
        if words and words[0] == "rm":
            return [], [w for w in words[1:] if not w.startswith("-")]
    raise DocDriftConfigError(
        "copier.yml: a task or migration this gate cannot read: %r" % (command,)
    )


def _exclude_condition(entry):
    """The jinja condition an `_exclude` entry ships under: "" for an entry
    with no tag, the `if` conditions joined by ` and ` otherwise. An entry
    carrying a tag that is not an `if`/`endif` cannot be read, so it raises."""
    tags = _JINJA_TAG.findall(entry)
    conditions = [m.group(1) for m in map(_JINJA_IF.match, tags) if m]
    other = [t for t in tags if not _JINJA_IF.match(t) and "endif" not in t]
    if other or (tags and not conditions):
        raise DocDriftConfigError(
            "copier.yml: an `_exclude` entry this gate cannot read: %r" % (entry,)
        )
    return " and ".join(conditions)


def copier_inventory(root):
    """{"scripts", "checklist", "steps", "exclusions", "exclude_conditions",
    "migration_conditions", "min_copier_version"} read from copier.yml, or
    None when *root* is not the template: the scripts the tasks and
    migrations run, those plus every path a migration removes, every task
    then every migration as (kind, items) in the order copier runs them,
    every `_exclude` entry with its jinja stripped, that entry mapped to its
    raw jinja condition ("" when it never ships), every path a migration
    removes mapped to its raw `when` text, and the copier version floor."""
    copier_yml = Path(root) / "copier.yml"
    if not copier_yml.is_file():
        return None
    yaml = optional_deps.importorskip("yaml", extra="template")
    cfg = yaml.safe_load(copier_yml.read_text(encoding="utf-8"))
    if not isinstance(cfg, dict):
        raise DocDriftConfigError("copier.yml: top level is not a mapping")
    scripts, removed, steps, migration_conditions = [], [], [], {}
    # Every migration here is an `after` one, and copier runs `_tasks` while
    # it renders, before them: so tasks first, then migrations in file order.
    for key, kind in (("_tasks", "task"), ("_migrations", "migration")):
        entries = cfg.get(key)
        if not isinstance(entries, list) or not entries:
            raise DocDriftConfigError("copier.yml: `%s` is missing or empty" % key)
        for entry in entries:
            ran, gone = _command_items(entry)
            scripts.extend(ran)
            removed.extend(gone)
            steps.append((kind, tuple(ran + gone)))
            when = entry.get("when", "") if isinstance(entry, dict) else ""
            for path in gone:
                migration_conditions[path] = str(when)
    excludes = cfg.get("_exclude")
    if not isinstance(excludes, list) or not excludes:
        raise DocDriftConfigError("copier.yml: `_exclude` is missing or empty")
    # An entry of several lines is named by its first; the rest are negations.
    named = [
        (_JINJA_TAG.sub("", e).strip().partition("\n")[0], e)
        for e in excludes
        if isinstance(e, str)
    ]
    exclusions = [path for path, _entry in named]
    exclude_conditions = {path: _exclude_condition(e) for path, e in named if path}
    floor = cfg.get("_min_copier_version")
    if not isinstance(floor, str) or not floor.strip():
        raise DocDriftConfigError("copier.yml: `_min_copier_version` is missing")
    return {
        "scripts": scripts,
        "checklist": scripts + removed,
        "steps": steps,
        "exclusions": [e for e in exclusions if e],
        "exclude_conditions": exclude_conditions,
        "migration_conditions": migration_conditions,
        "min_copier_version": floor.strip(),
    }


# --- fixtures -------------------------------------------------------------


@pytest.fixture(scope="module")
def manifest():
    return load_manifest(_ROOT)


@pytest.fixture(scope="module")
def policy(manifest):
    return drift_policy(manifest)


@pytest.fixture(scope="module")
def entry(manifest):
    return entry_policy(manifest)


@pytest.fixture(scope="module")
def markdown():
    """{relpath: text} for every Markdown file, history included: an entry
    document may link into docs/adr/."""
    found = dict(cs._markdown_texts(str(_ROOT)))
    assert found, "no Markdown file found -- a scan over zero docs"
    return found


@pytest.fixture(scope="module")
def docs(policy):
    found = shipped_docs(_ROOT, policy["history_paths"])
    assert found, "no shipped Markdown document found -- a scan over zero docs"
    return found


# --- rule (a): no moment, no host ------------------------------------------


def test_no_shipped_doc_cites_a_work_id_or_a_host_specific_string(
    manifest, policy, docs
):
    findings = moment_and_host_findings(docs, policy, work_mention(manifest), _ROOT)
    names = python_names(_ROOT)
    assert "check_structure" in names, "no Python check module found"
    letters = {letter for letter, _fn in cs.CHECKS}
    assert letters, "check_structure.CHECKS is empty"
    findings.extend(check_citation_findings(docs, letters, names))
    assert not findings, "\n".join(findings)


def _assert_check_name_sentence(text):
    sentences = re.findall(r"^For check-name citations, (.+)$", text, re.MULTILINE)
    assert len(sentences) == 1, "the guide must state one check-name sentence"
    claims = re.findall(
        r"`([^`]+)` (before|after) a name (is read|is not read) "
        r"(with or without spaces|only without spaces)",
        sentences[0],
    )
    assert len(claims) == 3 and {c[0] for c in claims} == {".", "=", "=="}
    names = python_names(_ROOT)
    assert "check_structure" in names, "no Python check module found"
    letters = {letter for letter, _fn in cs.CHECKS}
    assert letters, "check_structure.CHECKS is empty"
    for mark, side, effect, spaces in claims:
        for gap in ("", " "):
            token = (
                "module%s%s%scheck_missing_probe" % (gap, mark, gap)
                if side == "before"
                else "check_missing_probe%s%s%s1" % (gap, mark, gap)
            )
            expected = effect == "is read"
            if gap and spaces == "only without spaces":
                expected = not expected
            actual = bool(
                check_citation_findings([("probe.md", token)], letters, names)
            )
            assert actual == expected, "guide mark %r disagrees on %r" % (mark, token)


def test_the_guide_says_which_check_names_are_read(manifest):
    values = config_loader.resolve(
        manifest, config_loader.rows(_CHECK_NAME_GUIDE), config_loader.CONFIG_FILE
    )
    guide = _ROOT / values[_CHECK_NAME_GUIDE]
    _assert_check_name_sentence(guide.read_text(encoding="utf-8"))


# --- rule (b): entry documents, the layout tree, guide audiences -----------


def test_the_entry_docs_reach_their_one_hop_targets(entry, markdown):
    known = set(markdown)
    findings = one_hop_findings(entry["one_hop"], markdown, known)
    findings += roster_reach_findings(entry["roster"], markdown, known)
    assert not findings, "\n".join(findings)


def test_the_readme_layout_tree_lists_every_shipping_top_level_directory(
    manifest, entry, markdown
):
    expected = shipping_toplevel_dirs(_ROOT, manifest)
    assert expected, "no shipping top-level directory derived -- zero items"
    findings = layout_findings(
        "README.md", markdown["README.md"], entry["layout_heading"], expected, _ROOT
    )
    assert not findings, "\n".join(findings)


def test_the_conventions_taxonomy_matches_the_gate(markdown, manifest):
    findings = taxonomy_findings(
        markdown["CONVENTIONS.md"],
        cs.TAXONOMY,
        manifest["structure"]["extra_toplevel"],
    )
    assert not findings, "\n".join(findings)


def test_every_guide_roster_row_names_its_audience(entry, markdown):
    roster = entry["roster"]
    assert roster in markdown, "%s does not exist" % roster
    findings = audience_findings(roster, markdown[roster], entry["audiences"])
    assert not findings, "\n".join(findings)


# --- rule (c): the limits guide ------------------------------------------------


def test_the_limits_guide_names_every_waiver(entry, markdown):
    guide = entry["limits_guide"]
    assert guide in markdown, "%s does not exist" % guide
    waivers = derived_waivers(_ROOT)
    assert waivers, "no waiver derived -- zero items"
    findings = waiver_findings(guide, markdown[guide], waivers)
    assert not findings, "\n".join(findings)


def test_the_openapi_guide_states_the_status_when_fastapi_is_absent(markdown):
    text = markdown["docs/guides/deterministic-checks.md"]
    section = text.split("### 3. OpenAPI drift", 1)[1].split("### 4.", 1)[0]
    assert "exit 0" not in section
    for status in (ExitCode.FAILED, ExitCode.NOTHING_JUDGED, ExitCode.CONFIG):
        assert "%s (exit %d)" % (status.name, status.value) in section


def test_the_limits_guide_names_every_gate_exit_code(entry, markdown):
    guide = entry["limits_guide"]
    assert guide in markdown, "%s does not exist" % guide
    scripts = gate_scripts(_ROOT, entry["gate_target"])
    assert scripts, "make %s runs no script -- zero items" % entry["gate_target"]
    findings = exit_code_findings(guide, markdown[guide], _ROOT, scripts)
    assert not findings, "\n".join(findings)


def test_gate_interpreter_usage_stays_out_of_the_accepted_adr() -> None:
    """The interpreter rule is usage guidance added after the accepted decision."""
    adr = (_ROOT / "docs/adr/keel/K-0011-make-target-effect-labels.md").read_text(
        encoding="utf-8"
    )
    decision = adr.split("## Decision\n", 1)[1].split("## Consequences\n", 1)[0]
    assert "requires-python" not in decision
    guide = (_ROOT / "docs/guides/dev-loops.md").read_text(encoding="utf-8")
    assert "requires-python" in guide and "-I -S -c" in guide
