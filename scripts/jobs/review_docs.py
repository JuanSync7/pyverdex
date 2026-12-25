#!/usr/bin/env python3
"""
title: review_docs — the deterministic documentation review
kind: script
layer: n/a
summary: The deterministic documentation review, the doc reviewer's first tool. Reports documentation facts a rule can decide but check_structure does not gate. Freshness (gated elsewhere): a governed document's `updated:` is never earlier than the author date (`%as`) of its last commit, and a document modified in the working tree carries today's date or later; this is the judge, and scripts/jobs/restamp_docs.py is the writer that clears a finding, reading the stamp through the same `updated_span` grammar. Report tier (always exit 0) under `make advise`; `--strict` exits 1 on stale stamps, which is how tests/integration/test_doc_freshness.py turns the same rule into a gate. Today is `--today`, else SOURCE_DATE_EPOCH read in UTC, else the date of the gate run this process is part of (the variable config/project.json `evidence.run_date.env` names, set by scripts/gate_evidence.py and checked by scripts/run_date.py against the clock and `evidence.run_date.max_age_days`), else the local clock, through `resolve_today`, the one clock the writer also reads; a malformed or refused source exits 2, a config/project.json the run date cannot use for a reason other than a conflict an update left exits 14 (ExitCode.CONFIG) with the loader's line, and neither is replaced by the clock. Document walks derive skipped directory names from scripts/corpus_level.py `WALK_SKIP_DIRS`, also leaving out `wiki` and hidden directories. A document under the declared `tests.cache_dir` the gate's walk leaves out has no record (scripts/corpus_level.py `is_left_out`), and a manifest that cannot be read raises config_loader.ConfigError from `collect` for the caller's main to report. Changed paths come from `modified_paths`, which reads `git --no-optional-locks status` and strips the root's prefix: read-only against the repository it judges (`git diff HEAD` and plain `git status` rewrite .git/index, measured), and a root below the repository top is judged on its own documents. Freshness listings, status and log go through scripts/git_tree.py `read_only_git`; `git_argv` is the compatibility wrapper over its `read_only_argv`, which switches off each command a repository's own config can make a read run (fsmonitor, every configured clean/smudge/process filter driver, the `log.showSignature` verifier), so judging another project's tree runs none of them; freshness collection checks head_commit, compares the git top-level with repository_directory, then lists files; it lists filter drivers once per invocation and retains those overrides on every read including `git log`; when git will not list the filter drivers the call is not made. Also the advisories that stay advisory: a backticked repository path that resolves to nothing (most are bare basenames used as nouns, hence never a gate), and a thought in a shipped document (any Markdown file or `.md.jinja` twin outside config/project.json `doc_drift.history_paths`: a paragraph, list item, heading, quote, table cell or sentence, fences left out, the period after a step's number quoted or parenthesised in prose, the "2." of `("2. Now run X")`, ends no sentence, and a heading's or a table cell's own number, as in `## 3. Removed checks`, is not its first word) that opens with a `change_comments.phrases` phrase as a whole word, read through scripts/config_loader.py; a past participle or "now" at an opener is as often a present claim as a report, so it is an `OPENER` line `--strict` never fails on, and with no config/project.json in the judged tree it is a stated "unchecked" (JSON null), never a clean count. Every git call takes its allowlist from this checkout's own config/project.json (scripts/child_env.py), so a checkout without a usable one exits 14 (ExitCode.CONFIG) naming that file before any git runs. A manifest or an opener list the loader refuses exits 14 (ExitCode.CONFIG), and one an update left holding a merge-conflict hunk exits 2, with `--today` or without it, by scripts/config_loader.py `is_conflict`. Fences, HTML blocks and comments are left out by scripts/markdown_reader.py, the grammar check_structure reads through too; check_structure itself is not imported, since that would add its reads to the conflict guard of each job that imports this module. And, with --json, every roster row, for the agent to judge. No model, no network; git is the only tool it shells to, and no git is a stated skip, while a git that fails inside a repository (a corrupt index, a directory git refuses as unsafe) exits 2 (ExitCode.USAGE) naming git's own message, never the skip.
"""

# 3.6-safe on purpose: `make advise` runs this under $(PY), but the rule it
# states is one a pre-commit hook may one day want, and the cost is nil.
import argparse
import datetime
import errno
import json
import os
import re
import shutil
import sys

_SCRIPTS = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if _SCRIPTS not in sys.path:
    sys.path.insert(0, _SCRIPTS)

import changed_cache  # noqa: E402
import child_env  # noqa: E402
import config_loader  # noqa: E402
import corpus_level  # noqa: E402
import git_tree  # noqa: E402
import run_date  # noqa: E402
from child_env_entry import child_env_errors  # noqa: E402
from exit_codes import ExitCode, finish, report  # noqa: E402
from markdown_reader import INLINE_CODE, unfenced_lines  # noqa: E402

ROOT = os.path.dirname(_SCRIPTS)
# Every file this judge reads is found at run time (the Markdown walk); the
# one path literal is a basename it looks for in each directory.
PROJECT_PATHS_NOT_READ = (("README.md", "a worklist basename, not a fixed read"),)
# `[ \t]*`, not `\s*`: `\s` spans the newline, so an empty `updated:` read the
# NEXT line's first token as its date.
_UPDATED = re.compile(r"^updated:[ \t]*(\S+)", re.MULTILINE)
_EPOCH = re.compile(r"^[0-9]+$")


# What a refused date source is answered with. The run date's variable is not
# named here: config names it, and the refusal's own text carries the name.
_DATE_REMEDY = (
    "pass --today YYYY-MM-DD, or correct SOURCE_DATE_EPOCH, or unset the gate "
    "run's date variable the message names"
)


class DateSourceError(ValueError):
    """A date source (`--today`, SOURCE_DATE_EPOCH, the gate run's date) this
    script refuses to guess about. A ValueError so a caller that only knows the
    stdlib still catches it. *remedy* is the next step a caller reports: a
    fault in config/project.json carries its own, since no other date clears
    it."""

    def __init__(self, message, remedy=_DATE_REMEDY):
        ValueError.__init__(self, message)
        self.remedy = remedy


def resolve_today(argv_today, environ=None, root=None, clock=datetime.date.today):
    """The date the freshness rule calls today: *argv_today* when given, else
    SOURCE_DATE_EPOCH read in UTC (the reproducible-builds convention, so a
    pinned build agrees with itself on every host), else the date of the gate
    run this process is part of, else the local clock. The run's date is read
    by scripts/run_date.py from the variable <root>/config/project.json
    `evidence.run_date.env` names (*root* defaults to this checkout), so every
    check of one `make verify` judges by the day the run began; it comes after
    the two pins because each is a caller's explicit choice of day and the
    run's date only stands in for the clock. The one clock:
    scripts/jobs/restamp_docs.py calls this too, because a writer and a judge
    on two clocks disagree about what "fresh" means (measured). A malformed or
    refused source raises DateSourceError, never a silent fallback. *clock*
    stands in for datetime.date.today. With no mapping, SOURCE_DATE_EPOCH
    comes from the process and `run_date.today` reads its declared variable
    through the config loader."""
    if argv_today is not None:
        if not config_loader.is_iso_date(argv_today):
            raise DateSourceError(
                "--today %r is not a calendar date written YYYY-MM-DD" % argv_today
            )
        return datetime.datetime.strptime(argv_today, "%Y-%m-%d").date()
    raw = (
        os.environ.get("SOURCE_DATE_EPOCH")
        if environ is None
        else environ.get("SOURCE_DATE_EPOCH")
    )
    if raw is not None:
        if not _EPOCH.fullmatch(raw):
            raise DateSourceError(
                "SOURCE_DATE_EPOCH=%r is not a whole number of seconds" % raw
            )
        try:
            moment = datetime.datetime.fromtimestamp(int(raw), datetime.timezone.utc)
        except (ValueError, OverflowError, OSError) as exc:
            # Digits past datetime's year 9999 (or the platform's time_t).
            raise DateSourceError(
                "SOURCE_DATE_EPOCH=%r is not a representable date" % raw
            ) from exc
        return moment.date()
    try:
        return run_date.today(
            environ, run_date.load(root or ROOT), clock, root=root or ROOT
        )
    except run_date.RunDateConfigError as exc:
        raise DateSourceError(str(exc), exc.remedy) from exc
    except run_date.RunDateError as exc:
        raise DateSourceError(str(exc)) from exc


# Compatibility names for callers that build argv through this module.
GIT_READ_ONLY = git_tree.GIT_READ_ONLY
GitConfigError = git_tree.GitConfigError


def git_argv(root, *args, filter_drivers=None):
    """Build read-only git argv; raise OSError for a git that cannot be started."""
    try:
        return git_tree.read_only_argv(root, *args, filter_drivers=filter_drivers)
    except git_tree.NoGitError as exc:
        raise FileNotFoundError(errno.ENOENT, "git is not installed", "git") from exc
    except git_tree.GitFailedError as exc:
        if exc.returncode is not None:
            raise
        # The spawn failed for another reason; its message says which.
        raise OSError("git could not be started: %s" % exc.stderr) from exc


def _no_repository(root):
    """True when *root* is no directory or lies in no repository: the one case
    where a failing git call means "nothing to ask". The filesystem decides
    (scripts/git_tree.py `repository_kind`), because git exits 128 alike for
    "not a repository" and for one it cannot read. Raises
    git_tree.BareRepositoryError for a bare repository, which is a repository
    with no work tree to read, not an absent one."""
    if not os.path.isdir(root):
        return True
    kind = git_tree.repository_kind(root)
    if kind == git_tree.BARE:
        raise git_tree.BareRepositoryError(root)
    return kind == git_tree.NO_REPOSITORY


def git_output(root, *args, filter_drivers=None):
    """git's stdout at *root*, read-only (`git_argv`), or None when there is no
    git to ask: git is not installed, or *root* is in no repository. Raises
    git_tree.GitFailedError (`GitConfigError` among its kinds) when a
    repository is there and git still did not answer (a corrupt index, a
    directory git refuses as unsafe, a config it cannot read): that is
    unknown, never "absent", and a caller that reads it as absent skips a
    check it could not run. Raises git_tree.BareRepositoryError for a bare
    repository, which has no work tree to read."""
    if shutil.which("git") is None or _no_repository(root):
        return None
    try:
        return git_tree.read_only_git(root, *args, filter_drivers=filter_drivers)
    except git_tree.NoGitError:  # noqa: DROP001 -- None is the documented absence answer, never a failed read
        return None


def printable(path):
    """*path* for a line of output: a byte that is not UTF-8 is written as an
    escape, since stdout refuses the surrogate os.fsdecode holds it as."""
    return path.encode("utf-8", "surrogateescape").decode("utf-8", "backslashreplace")


def updated_fault(text):
    """The refusal for a malformed stamped block, or None, regardless of governance.
    A stamped block carries a top-level updated key in plain or quoted spelling."""
    unmarked = text.lstrip("\ufeff")
    values = corpus_level.top_level_values(unmarked, "updated") or ()
    quoted = corpus_level.quoted_top_level_keys(unmarked, "updated")
    if not values and not quoted:
        return None
    if text.startswith("\ufeff"):
        return "leading byte-order mark; remove the mark"
    if len(values) + len(quoted) > 1:
        return "duplicate updated: key; keep one"
    if quoted:
        return "quoted updated: key; write it bare"
    return None


class UpdatedFault(str):
    """Stands in a record where the date would be: why the stamp has none.
    A record, not an exception, so that one malformed document neither hides
    the others nor stops a job that would leave it out (a conflicted one)."""

    __slots__ = ()


def updated_span(text):
    """The (start, end) offsets of the frontmatter `updated:` value in *text*, or
    None when there is no frontmatter block or no top-level `updated:` with a
    value in it (then the document is not governed here).

    The one grammar the judge (this module) and the writer
    (scripts/jobs/restamp_docs.py) share: the writer replaces exactly
    `text[start:end]`, so what it rewrites is by construction what is judged.
    A BOM or duplicate updated key has no writable span."""
    if not corpus_level.opens_frontmatter(text):
        return None
    if (
        corpus_level.quoted_top_level_keys(text, "updated")
        or len(corpus_level.top_level_values(text, "updated") or ()) > 1
    ):
        return None
    lines = text.split("\n")
    offset = len(lines[0]) + 1
    span = None
    for line in lines[1:]:
        if corpus_level.opens_frontmatter(line):
            return span
        match = _UPDATED.match(line)
        if match:
            start, end = match.span(1)
            span = (offset + start, offset + end)
        offset += len(line) + 1
    return None


def _frontmatter_updated(path):
    """The frontmatter `updated:` value of a Markdown file, or None when it is
    not stamped (see `updated_span`), or an UpdatedFault when the block is
    malformed."""
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
    except (OSError, ValueError):  # noqa: DROP001 -- None when there is no readable stamp, as documented
        return None
    fault = updated_fault(text)
    if fault:
        return UpdatedFault(fault)
    span = updated_span(text)
    return text[span[0] : span[1]] if span else None


def _repository_top(root, *, filter_drivers=None):
    """Git's top-level directory, checked against filesystem discovery."""
    top = git_output(
        root, "rev-parse", "--show-toplevel", filter_drivers=filter_drivers
    )
    if top is None:
        return None
    # Git can skip a corrupt nested .git and answer from its parent.
    expected = git_tree.repository_directory(root)
    if top.endswith("\n"):  # noqa: FURB188 -- removesuffix needs Python 3.9; this module supports 3.6
        top = top[:-1]
    if os.path.realpath(top) != expected:
        raise git_tree.GitFailedError(
            None,
            "repository directory %s differs from git top-level %s" % (expected, top),
            message="git repository discovery mismatch",
        )
    return top


def modified_paths(root, *, filter_drivers=None):
    """The root-relative paths whose index or working-tree copy differs from
    HEAD (untracked files excluded), or None when *root* is in no git work tree.
    Raises git_tree.GitFailedError when a repository is there and git failed.

    Read through `git --no-optional-locks status`, which never rewrites
    .git/index; `git diff HEAD` refreshes and rewrites it. Porcelain names
    every path from the repository top, so the root's own prefix (`rev-parse
    --show-prefix`) is kept and stripped: a project below the top (`--root
    sub`) matches its own documents (measured)."""
    if _repository_top(root, filter_drivers=filter_drivers) is None:
        return None
    prefix = git_output(
        root, "rev-parse", "--show-prefix", filter_drivers=filter_drivers
    )
    if prefix is None:
        return None
    if prefix.endswith("\n"):  # noqa: FURB188 -- removesuffix needs Python 3.9; this module supports 3.6
        prefix = prefix[:-1]
    out = git_output(
        root,
        "status",
        "--porcelain=v1",
        "-z",
        "--untracked-files=no",
        "--no-renames",
        # A submodule's status runs in its own repository, whose filter drivers
        # git_argv did not list; a gitlink is never a governed document.
        "--ignore-submodules=all",
        "--",
        ".",
        filter_drivers=filter_drivers,
    )
    if out is None:
        return None
    found = set()
    for entry in out.split("\0"):
        # `XY path`: two status letters and a space, then the top-relative path.
        path = entry[3:]
        if entry and path.startswith(prefix):
            found.add(path[len(prefix) :])
    return found


def collect(root):
    """One record per governed Markdown file: (relpath, updated, last_commit,
    modified). Governed = git-tracked, not a symlink, frontmatter carries
    `updated:`. `last_commit` is the ISO author date of the file's newest commit
    (None for a file never committed); `modified` says the working tree differs
    from HEAD. A document the gate's walk leaves out, a file under the declared
    `tests.cache_dir` or a `structure.excluded_trees` entry (scripts/changed_cache.py
    `left_out_trees`), has no record, since git lists a cache that is not ignored and the gate never judges it.
    Returns None when there is no git repository to ask, and raises
    git_tree.GitFailedError when there is one and git failed (unknown, not
    absent: a caller must not read it as "no git"). Raises
    config_loader.ConfigError when the manifest exists and cannot be read; the
    callers' main wrappers (review_docs, audit_project, restamp_docs) report it.
    HEAD is checked before the discovered directory is compared with git's
    top-level, then files are listed; an unreadable nested .git cannot silently
    make the parent repository supply the answer."""
    if shutil.which("git") is None or _no_repository(root):
        return None
    unborn = git_tree.head_commit(root) is None
    # One collection shares a config snapshot; a later collection lists it anew.
    filter_drivers = git_tree.configured_filter_drivers(root)
    if _repository_top(root, filter_drivers=filter_drivers) is None:
        return None
    listed = git_output(
        root, "ls-files", "-z", "--", "*.md", filter_drivers=filter_drivers
    )
    if listed is None:
        return None
    tracked = [p for p in listed.split("\0") if p]
    if unborn:
        # Before the first commit every tracked file is a change being made.
        modified = set(tracked)
    else:
        modified = modified_paths(root, filter_drivers=filter_drivers)
        if modified is None:
            return None  # git listed the files but would not say what changed
    leave_out = changed_cache.left_out_trees(root).dirs
    records = []
    for relpath in sorted(tracked):
        if corpus_level.is_left_out(root, relpath, leave_out):
            continue
        full = os.path.join(root, relpath)
        if os.path.islink(full) or corpus_level.is_import_stub(
            os.path.basename(relpath)
        ):
            continue  # a link's target carries the date; the CLAUDE.md import file has none
        updated = _frontmatter_updated(full)
        if updated is None:
            continue
        # `git log` fails with no commit to walk: that is "never committed".
        stamp = (
            None
            if unborn
            else git_output(
                root,
                "log",
                "-1",
                "--format=%as",
                "--",
                relpath,
                filter_drivers=filter_drivers,
            )
        )
        last_commit = stamp.strip() if stamp and stamp.strip() else None
        records.append((relpath, updated, last_commit, relpath in modified))
    return records


def stale_findings(records, today):
    """The freshness rule over collected records. Pure.

    A document's `updated:` must be an ISO date; it must not be earlier than its
    last commit's author date (a commit that did not restamp it); and a file
    modified in the working tree must carry `today` or later (the change being
    made is a touch). `today` is an ISO date string, injected so the rule is
    testable and the report reproducible."""
    findings = []
    for relpath, updated, last_commit, modified in records:
        if isinstance(updated, UpdatedFault):
            findings.append(
                {
                    "path": relpath,
                    "updated": None,
                    "expected": "one bare `updated:` key and no byte-order mark",
                    "reason": str(updated),
                }
            )
            continue
        if not config_loader.is_iso_date(updated):
            findings.append(
                {
                    "path": relpath,
                    "updated": updated,
                    "expected": "an ISO date (YYYY-MM-DD)",
                    "reason": "`updated:` is not a date",
                }
            )
            continue
        if last_commit and updated < last_commit:
            findings.append(
                {
                    "path": relpath,
                    "updated": updated,
                    "expected": last_commit,
                    "reason": "last committed %s but stamped %s -- a change landed "
                    "without restamping `updated:`; run `make restamp-docs`"
                    % (last_commit, updated),
                }
            )
        elif modified and updated < today:
            findings.append(
                {
                    "path": relpath,
                    "updated": updated,
                    "expected": today,
                    "reason": "modified in the working tree but stamped %s -- set "
                    "`updated: %s` in the same change (`make restamp-docs` "
                    "does it)" % (updated, today),
                }
            )
    return findings


_MENTION = re.compile(r"`([A-Za-z0-9_][A-Za-z0-9_./-]*)`")
_SKIP_DIRS = corpus_level.WALK_SKIP_DIRS | {"wiki"}


def _walked(root):
    """os.walk of *root* with each directory's names sorted, never entering a
    _SKIP_DIRS directory, a hidden one, or one the checkout leaves out
    (scripts/changed_cache.py `left_out_trees`, asked once per walk): the one
    walk the document readers below share."""
    left_out = changed_cache.left_out_trees(root).dirs
    if os.path.realpath(root) in left_out:
        return
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = sorted(
            d
            for d in dirnames
            if d not in _SKIP_DIRS
            and not d.startswith(".")
            and not corpus_level.is_leave_out_dir(os.path.join(dirpath, d), left_out)
        )
        yield dirpath, dirnames, filenames


def unresolved_mentions(root):
    """[(relpath, lineno, mention)] for every backticked span in a Markdown file
    that looks like a repository path (a slash, or a .py/.md suffix) yet names no
    file or directory, root-relative or beside the citing file. Advisory: a bare
    basename used as a noun (`check_structure.py`) is prose the graph cannot
    follow, not an error."""
    out = []
    for dirpath, _dirnames, filenames in _walked(root):
        for name in sorted(filenames):
            if not name.endswith(".md") or corpus_level.is_import_stub(name):
                continue
            full = os.path.join(dirpath, name)
            if os.path.islink(full):
                continue
            try:
                with open(full, encoding="utf-8") as fh:
                    lines = fh.read().split("\n")
            except (OSError, ValueError):  # noqa: DROP001 -- an advisory review: a document it cannot read gives it nothing to judge
                continue
            relpath = os.path.relpath(full, root).replace(os.sep, "/")
            base = os.path.dirname(full)
            for lineno, line in enumerate(lines, 1):
                for m in _MENTION.finditer(line):
                    span = m.group(1)
                    if not ("/" in span or span.endswith((".py", ".md"))):
                        continue
                    candidate = span.rstrip("/")
                    if os.path.exists(os.path.join(root, candidate)) or os.path.exists(
                        os.path.join(base, candidate)
                    ):
                        continue
                    out.append((relpath, lineno, span))
    return out


_TWIN = ".jinja"
_OPENER_KEYS = (("change_comments", "phrases"), ("doc_drift", "history_paths"))
# What opens a block of prose: a list item (a task box included), an ordered
# item, a heading or a quote marker.
_BLOCK_MARK = re.compile(r"^\s*(?:[-*+]\s+(?:\[[ xX]\]\s+)?|\d+[.)]\s+|#{1,6}\s+|>\s*)")
# A line that ends a sentence, closing emphasis, brackets or quotes allowed.
_SENTENCE_END = re.compile(r"[.!?][*_)\"'\u201d]*$")
# The same stop inside a line, with the blanks before the next sentence.
_SENTENCE_BREAK = re.compile(r"[.!?][*_)\"'\u201d]*\s+")
# A table row's cell border: a pipe that an odd run of backslashes does not
# escape, as GitHub's table grammar reads it.
_CELL_BORDER = re.compile(r"(?<!\\)(?:\\\\)*\|")
# A step's number quoted or parenthesised in prose ("2. Now run X") is not a
# sentence end: on this tree every reported opener was the "Now" after one,
# measured. Only that shape: a sentence that ends in a number ("added in
# 2024.", "the count is 2.") still ends there.
_STEP_NUMBER_END = re.compile(r"[(\"'\u201c\u2018]\d+\.$")
# A heading's or a cell's own number ("## 3. Removed checks"), stripped before
# its first word as _BLOCK_MARK strips an ordered item's.
_OWN_NUMBER = re.compile(r"^\d+[.)]\s+")
# Markup a thought may open with before its first word.
_OPENING_MARKUP = "*_[(\"' "
# A code span stands in as a word, so "`x` changed" opens with `x`, not with
# "changed".
_SPAN_WORD = "CODE"


def thought_openers(text):
    """[(line, segment)] for every place a thought opens in *text*'s prose: a
    paragraph's first line, a list item, a heading, a quote, a table cell, a
    line after one that ends a sentence, and a sentence after `.`, `!` or `?`
    in a line; the period after a quoted or parenthesised step's number ends
    none, and a heading's or a cell's own number is not its first word. Fences
    are left out; a code span is read as one word."""
    out = []
    previous = None
    for i, raw in enumerate(unfenced_lines(text), 1):
        line = INLINE_CODE.sub(_SPAN_WORD, raw)
        if not line.strip():
            previous = None
            continue
        if line.lstrip().startswith("|"):
            for cell in table_cells(line):
                out.extend(
                    (i, s) for s in _sentences(_OWN_NUMBER.sub("", cell.strip()))
                )
            previous = None
            continue
        mark = _BLOCK_MARK.match(line)
        body = _OWN_NUMBER.sub("", line[mark.end() :] if mark else line.strip())
        sentences = _sentences(body)
        if mark or previous is None or _breaks_before(previous, body):
            out.append((i, body))
        out.extend((i, s) for s in sentences[1:])
        previous = line.rstrip()
    return out


def table_cells(row):
    """The cells of the table *row*, split at each unescaped pipe, the outer
    border's empty ends left out."""
    text = row.strip()
    cells, last = [], 0
    for border in _CELL_BORDER.finditer(text):
        cells.append(text[last : border.end() - 1])
        last = border.end()
    cells.append(text[last:])
    if text.startswith("|"):
        cells = cells[1:]
    if cells and not cells[-1].strip() and len(cells) > 1:
        cells = cells[:-1]
    return cells


def _sentences(text):
    """*text* split where one sentence ends and the next opens (see
    _breaks_before)."""
    sentences, last = [], 0
    for stop in _SENTENCE_BREAK.finditer(text):
        head = text[last : stop.end()].rstrip()
        if _breaks_before(head, text[stop.end() :]):
            sentences.append(head)
            last = stop.end()
    return [*sentences, text[last:]]


def _breaks_before(head, rest):
    """Whether a sentence ends after *head* and *rest* opens the next: *head*
    ends in `.`, `!` or `?` (closing markup allowed) that is not the period
    after a quoted or parenthesised step's number, and *rest* does not open in
    lower case, which a period after "e.g." or "i.e." is followed by."""
    return (
        bool(_SENTENCE_END.search(head))
        and not _STEP_NUMBER_END.search(head)
        and not rest.lstrip(_OPENING_MARKUP)[:1].islower()
    )


def _opening_phrase(segment, phrases):
    """The phrase of *phrases* (lowercased) *segment* opens with as a whole
    word, else None."""
    body = segment.lstrip(_OPENING_MARKUP).lower()
    for phrase in phrases:
        if body.startswith(phrase):
            rest = body[len(phrase) :]
            if not rest or not rest[0].isalnum():
                return phrase
    return None


def opener_policy(root):
    """(phrases lowercased, history_paths) from *root*'s config/project.json
    `change_comments.phrases` and `doc_drift.history_paths`, read through
    scripts/config_loader.py; None when *root* has no config/project.json.
    Raises config_loader.ConfigError for a manifest or a value it refuses."""
    try:
        loaded = config_loader.read(root)
    except config_loader.ConfigAbsent:  # noqa: DROP001 -- None is the stated unchecked result, reported as null
        return None
    values = config_loader.resolve(
        loaded, config_loader.rows(*_OPENER_KEYS), config_loader.CONFIG_FILE
    )
    phrases = tuple(p.lower() for p in values[_OPENER_KEYS[0]])
    return phrases, tuple(values[_OPENER_KEYS[1]])


def shipped_markdown(root, history_paths):
    """[(relpath, text)] for every Markdown file and `.md.jinja` twin under
    *root* whose path, twin suffix stripped, starts with none of
    *history_paths*, sorted; a symlink and an unreadable file are left out, as
    unresolved_mentions leaves them."""
    out = []
    for dirpath, _dirnames, filenames in _walked(root):
        for name in sorted(filenames):
            if not name.endswith((".md", ".md" + _TWIN)) or (
                corpus_level.is_import_stub(name)
            ):
                continue
            full = os.path.join(dirpath, name)
            relpath = os.path.relpath(full, root).replace(os.sep, "/")
            # A slice, not str.removesuffix: this module stays 3.6-safe.
            untwinned = relpath[: -len(_TWIN)] if name.endswith(_TWIN) else relpath
            if os.path.islink(full) or untwinned.startswith(history_paths):
                continue
            try:
                with open(full, encoding="utf-8") as fh:
                    out.append((relpath, fh.read()))
            except (OSError, ValueError):  # noqa: DROP001 -- an advisory review: a document it cannot read gives it nothing to judge
                continue
    return sorted(out)


def change_openers(docs, phrases):
    """[(relpath, line, phrase)] for each thought in *docs* that opens with a
    phrase of *phrases* as a whole word, sorted. Advisory: "Now runs X"
    reports a change, which the changelog carries, but a past participle or
    "now" at an opener is as often a present claim ("Removed entries are
    reported", "2. Now run `make verify`"), so a reader judges each one."""
    out = []
    for relpath, text in docs:
        for line, segment in thought_openers(text):
            phrase = _opening_phrase(segment, phrases)
            if phrase:
                out.append((relpath, line, phrase))
    return sorted(out)


_ROSTER_HEADING = "## What ships here"


def roster_rows(root):
    """[{path, member, line, not_for}] for every row of every `## What ships here`
    table: the facts the doc reviewer judges (is the `Not for` cell true?). The
    table is the first pipe table under the heading, before the next `## `."""
    out = []
    for dirpath, _dirnames, filenames in _walked(root):
        if "README.md" not in filenames:
            continue
        full = os.path.join(dirpath, "README.md")
        try:
            with open(full, encoding="utf-8") as fh:
                lines = fh.read().split("\n")
        except (OSError, ValueError):  # noqa: DROP001 -- an advisory review: a README it cannot read gives it nothing to judge
            continue
        relpath = os.path.relpath(full, root).replace(os.sep, "/")
        if _ROSTER_HEADING not in lines:
            continue
        start = lines.index(_ROSTER_HEADING)
        header, not_for = None, None
        for i in range(start + 1, len(lines)):
            line = lines[i]
            if line.startswith("## "):
                break
            if not line.startswith("|"):
                if header is not None and line.strip() == "":
                    break
                continue
            cells = [c.strip() for c in table_cells(line)]
            if header is None:
                header = [c.lower() for c in cells]
                not_for = header.index("not for") if "not for" in header else None
                continue
            if set(line.replace("|", "").strip()) <= set("-: "):
                continue  # the rule line
            member = cells[0].strip("`").rstrip("/") if cells else ""
            out.append(
                {
                    "path": relpath,
                    "member": member,
                    "line": i + 1,
                    "not_for": cells[not_for]
                    if not_for is not None and len(cells) > not_for
                    else "",
                }
            )
    return out


def _main(argv=None):
    ap = argparse.ArgumentParser(
        description="Report documentation freshness, prose advisories and roster rows."
    )
    ap.add_argument(
        "--root", default=ROOT, help="repository root (default: this checkout)"
    )
    ap.add_argument("--json", action="store_true", help="emit findings as JSON")
    ap.add_argument(
        "--strict",
        action="store_true",
        help="exit 1 when there is any finding (gate mode)",
    )
    ap.add_argument(
        "--today",
        default=None,
        help="the date a modified file must carry "
        "(default: SOURCE_DATE_EPOCH in UTC, else the gate run's date, else "
        "today; tests pin it)",
    )
    args = ap.parse_args(argv)
    if not os.path.isdir(args.root):
        return report(
            ExitCode.USAGE,
            "review_docs: the root is not an existing directory",
            config_loader.checkout_name(args.root),
            "pass --root a checkout directory that exists, then rerun",
        )
    try:
        today = resolve_today(args.today).isoformat()
    except DateSourceError as exc:
        refusal = config_loader.refusal_cause(exc)
        if refusal is not None and not isinstance(refusal, config_loader.ConfigAbsent):
            return report(
                ExitCode.USAGE
                if config_loader.is_conflict(refusal)
                else ExitCode.CONFIG,
                "review_docs: the manifest cannot be used",
                "; ".join(refusal.lines),
                "repair config/project.json, resolving any hunk, then rerun",
            )
        return report(
            ExitCode.USAGE,
            "review_docs: cannot tell what today is",
            str(exc),
            exc.remedy,
        )
    try:
        policy = opener_policy(args.root)
    except config_loader.ConfigError as exc:
        return report(
            ExitCode.USAGE if config_loader.is_conflict(exc) else ExitCode.CONFIG,
            "review_docs: the change-opener lists cannot be used",
            "; ".join(exc.lines),
            "correct config/project.json `change_comments.phrases` and "
            "`doc_drift.history_paths`",
        )
    try:
        records = collect(args.root)
    except git_tree.GitFailedError as exc:
        return report(
            ExitCode.USAGE,
            "review_docs: git could not be read, so freshness is unknown (%s)" % exc,
            config_loader.checkout_name(args.root),
            "repair the repository (or mark the directory safe) and run again",
        )
    if records is None:
        # Absent, not broken: no git, or not a repository. Say so, exit 0.
        print("review_docs: no git repository to compare against; freshness unverified")
        return ExitCode.OK
    findings = stale_findings(records, today)
    mentions = unresolved_mentions(args.root)
    openers = (
        None
        if policy is None
        else change_openers(shipped_markdown(args.root, policy[1]), policy[0])
    )
    if args.json:
        print(
            json.dumps(
                {
                    "checked": len(records),
                    "findings": findings,
                    "unresolved_mentions": [
                        {"path": p, "line": n, "mention": m} for p, n, m in mentions
                    ],
                    "rosters": roster_rows(args.root),
                    # null, not []: no manifest means unchecked, not clean.
                    "change_openers": None
                    if openers is None
                    else [{"path": p, "line": n, "phrase": ph} for p, n, ph in openers],
                },
                indent=2,
            )
        )
    else:
        for f in findings:
            print("STALE %s: %s" % (printable(f["path"]), f["reason"]))
        for p, n, m in mentions:
            print(
                "MENTION %s:%d: `%s` resolves to nothing (advisory)"
                % (printable(p), n, m)
            )
        for p, n, ph in openers or ():
            print(
                "OPENER %s:%d: opens a thought with %r; a change report belongs "
                "in CHANGELOG.md, a present claim stays (advisory)"
                % (printable(p), n, ph)
            )
        print(
            "review_docs: %d governed document(s), %d stale; %d unresolved mention(s) (advisory); %s"
            % (
                len(records),
                len(findings),
                len(mentions),
                "change openers unchecked: no config/project.json"
                if openers is None
                else "%d change opener(s) (advisory)" % len(openers),
            )
        )
    # --strict gates freshness only; mentions and openers are advisory in
    # every mode.
    if not (args.strict and findings):
        return ExitCode.OK
    return report(
        ExitCode.FAILED,
        "review_docs: a governed document changed without its `updated:` stamp",
        "%d stale document(s), each a STALE line above" % len(findings),
        "run `make restamp-docs`",
    )


@child_env_errors
def main(argv=None):
    """Report a manifest refusal from any read made during this invocation."""
    try:
        return _main(argv)
    except (config_loader.ConfigError, child_env.ChildEnvError) as exc:
        refusal = config_loader.refusal_cause(exc)
        if refusal is None or isinstance(refusal, config_loader.ConfigAbsent):
            raise
        return report(
            ExitCode.USAGE if config_loader.is_conflict(refusal) else ExitCode.CONFIG,
            "review_docs: the manifest cannot be used",
            "; ".join(refusal.lines),
            "repair config/project.json, resolving any hunk, then rerun",
        )


if __name__ == "__main__":
    finish(main())
