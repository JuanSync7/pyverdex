#!/usr/bin/env python3
"""
title: stamp_docs — the writer that gives every governed document its format stamp
kind: script
layer: n/a
summary: A `copier update` migration that adds the format stamp `schema: keel-doc/1` as the first frontmatter line of each document that lacks it, and changes nothing else. `--check` only lists.
effect: writes
rerun: fixed-point
rerun_proof: template-test:tests/integration/test_idempotence_keel.py

The stamp comes first so that it and a project's own edit to `updated:` are two
hunks git can merge apart. scripts/jobs/resolve_stamp_conflicts.py settles the case
where they still meet. It judges the documents check_A judges, and a `.md.jinja`
twin is stamped with its document.

A document that carries the stamp, or an older known one, is left alone; a file
moves to a new version when it is next edited. One with an unknown, quoted or
duplicate `schema:` key, with no closed frontmatter, or that cannot be written is
named and exits 1 while the rest are stamped. A document with a conflict hunk is
left for the merge. A manifest it cannot use exits 14, or 2 for a conflict hunk,
before any write.

It imports nothing from check_structure, so a conflict in the checks never stops it.
"""

# 3.6-safe and stdlib-only on purpose: copier runs this under its own
# interpreter in a project that may have no virtualenv yet, and the host
# python3 here is 3.6.
import argparse
import os
import stat
import sys

_JOBS = os.path.dirname(os.path.abspath(__file__))
_SCRIPTS = os.path.dirname(_JOBS)
for _dir in (_JOBS, _SCRIPTS):
    if _dir not in sys.path:
        sys.path.insert(0, _dir)
# copier runs this inside a project mid-update; importing the siblings below
# would otherwise leave scripts/__pycache__/*.pyc in it (the reason
# restamp_docs.py sets the same flag). Only when run as a script.
if __name__ == "__main__":
    sys.dont_write_bytecode = True

import conflict_guard  # noqa: E402

# Before every import below: copier runs this in a project mid-update, where a
# module it imports may hold conflict markers, and that import would die on a
# SyntaxError traceback naming neither the file nor the remedy.
if __name__ == "__main__":
    conflict_guard.exit_if_conflicted(
        __file__,
        os.path.dirname(_SCRIPTS),
        "stamp_docs",
        conflict_guard.job_rerun(
            __file__,
            os.path.dirname(_SCRIPTS),
            sys.argv[1:],
            conflict_guard.finish_with_arg(sys.argv[1:]),
        ),
        search_path=(_JOBS, _SCRIPTS),
    )

import atomic_write  # noqa: E402
import changed_cache  # noqa: E402
import config_loader  # noqa: E402
import corpus_level  # noqa: E402
import review_docs  # noqa: E402
from exit_codes import ExitCode, finish, report  # noqa: E402
from git_tree import PathEscape, confined_path  # noqa: E402

ROOT = os.path.dirname(_SCRIPTS)
# check_A's twin suffix (check_N's `_TWIN_SUFFIX`), restated: importing
# restamp_docs for one constant would make this job a reader of the manifest.
_TWIN = ".jinja"
_TWIN_MD = ".md" + _TWIN


class NotStampable(Exception):
    """The text has no frontmatter block, or one that never closes."""


class DuplicateStamp(Exception):
    """The block duplicates a schema or updated key; the message names its repair."""


class QuotedStamp(Exception):
    """The block spells the stamp key quoted, `"schema":` or `'schema':`. YAML
    reads that as the key and the line readers do not, so a bare key inserted
    beside it would make two; the message is how many quoted lines it holds."""


class ForeignStamp(Exception):
    """The block already has a `schema:` key whose value is not a known stamp.
    The message is that value, so the report names what it found."""


def stamp_text(text, stamp):
    """*text* with `schema: *stamp*` as its first frontmatter key, or None when the
    block already carries that stamp or an older one check_A still knows (a file
    moves to a new version when it is next edited, never in a sweep).
    Raises NotStampable for no block
    or an unclosed one, QuotedStamp for a quoted `"schema":` key, ForeignStamp for another `schema:` value, DuplicateStamp
    for more than one `schema:` key. Only the one line is added: the document's
    line ending is kept. The writer refuses a leading byte-order mark with NotStampable; check_A selects that document by its unmarked keys and reports the mark. A key is top-level when its line is not
    indented, as check_A reads it."""
    fault = review_docs.updated_fault(text)
    if fault:
        if fault.startswith("duplicate"):
            raise DuplicateStamp(fault)
        raise NotStampable(fault)
    # Only an exact delimiter authorizes a rewrite; check_A names a BOM separately.
    if not corpus_level.opens_frontmatter(text):
        raise NotStampable("no frontmatter block")
    lines = text.splitlines(keepends=True)
    # The first line's real terminator, whatever follows the three dashes.
    first = lines[0]
    eol = first[len(first.splitlines()[0]) :]
    key = corpus_level.DOC_FORMAT_KEY
    values = corpus_level.top_level_values(text, key)
    if values is None:
        raise NotStampable("the frontmatter block never closes")
    if (
        len(corpus_level.top_level_values(text, "updated") or ())
        + len(corpus_level.quoted_top_level_keys(text, "updated"))
        > 1
    ):
        raise DuplicateStamp("duplicate updated: key; keep one")
    quoted = corpus_level.quoted_top_level_keys(text, key)
    if quoted:
        raise QuotedStamp(len(quoted))
    if len(values) > 1:
        raise DuplicateStamp("has %d `%s:` keys; keep one" % (len(values), key))
    if values:
        if values[0] == stamp or values[0] in corpus_level.known_doc_stamps():
            return None
        raise ForeignStamp(values[0])
    lines.insert(1, "%s: %s%s" % (key, stamp, eol))
    return "".join(lines)


def _write_one(rel, real, new):
    """True when *new* replaced *real*; a failed write is named on stderr and
    leaves the document as it was."""
    try:
        atomic_write.write_atomic(
            real, new.encode("utf-8"), mode=stat.S_IMODE(os.stat(real).st_mode)
        )
    except OSError as exc:  # noqa: DROP001 -- named on stderr here and failed by the caller
        print("stamp_docs: %s: cannot be written: %s" % (rel, exc), file=sys.stderr)
        return False
    return True


def _write_rows(rows):
    """(the rows that were written, whether one was not): every row is tried, so
    one document that cannot be written does not leave the others unstamped."""
    done = [row for row in rows if _write_one(*row)]
    return done, len(done) != len(rows)


def _selected(root):
    """Governed documents, twins and malformed stamped documents in walk order.
    Root-relative paths include links; malformed stamps are selected even when
    check_A does not govern the file."""
    found = []
    leave_out = changed_cache.left_out_trees(root).dirs
    for rel in sorted(corpus_level.walk_markdown(root, (".md", _TWIN_MD), leave_out)):
        full = os.path.join(root, rel)
        fault = None
        try:
            with open(full, "rb") as fh:
                text = fh.read().decode("utf-8")
                fm = corpus_level.frontmatter_keys(text.lstrip("\ufeff"))
                fault = review_docs.updated_fault(text)
        except (OSError, ValueError):  # noqa: DROP001 -- an unreadable file is named by the read that follows, in the plan
            fm = None
        top = rel.split("/")[0] if "/" in rel else ""
        if fault or corpus_level.is_governed(top, os.path.basename(rel), fm):
            found.append(rel)
    return found


def _plan(root):
    """(rows, notes, failed, seen) where rows is [(root-relative name, confined real
    path, new text)] for each file to write; notes are stderr lines; failed is
    True when a document cannot be stamped as it stands; seen is True when a
    governed document was encountered. Raises PathEscape
    before anything is written."""
    stamp = corpus_level.doc_stamp()
    notes, rows, seen = [], [], set()
    failed = False
    names = []
    for rel in _selected(root):
        names.append(rel)
        if rel.endswith(".md") and os.path.lexists(os.path.join(root, rel + _TWIN)):
            names.append(rel + _TWIN)
    for rel in sorted(set(names)):
        full = os.path.join(root, rel)
        # A link is stamped through the file it names, once.
        real = confined_path(root, full)
        if real in seen:
            continue
        seen.add(real)
        try:
            with open(real, "rb") as fh:
                text = fh.read().decode("utf-8")
        except (OSError, ValueError) as exc:  # noqa: DROP001 -- reported below as the failure it is
            notes.append("%s: cannot be read: %s" % (rel, exc))
            failed = True
            continue
        if conflict_guard.has_conflict(text):
            notes.append("%s: holds a conflict hunk; left for the merge" % rel)
            continue
        try:
            new = stamp_text(text, stamp)
        except NotStampable as exc:
            # check_A judges governed documents only; a malformed stamp is
            # refused in any document, so that refusal does not name check_A.
            malformed = review_docs.updated_fault(text) is not None
            where = "" if malformed else " (check_A reports it)"
            notes.append("%s: not stamped, %s%s" % (rel, exc, where))
            failed = failed or malformed
            continue
        except QuotedStamp as exc:
            notes.append(
                "%s: has %s quoted `%s` key line(s); a quoted key is refused, left as it is"
                % (rel, exc, corpus_level.DOC_FORMAT_KEY)
            )
            failed = True
            continue
        except DuplicateStamp as exc:
            notes.append("%s: %s; left as it is" % (rel, exc))
            failed = True
            continue
        except ForeignStamp as exc:
            notes.append(
                "%s: has `%s:` %s, not `%s`; left as it is"
                % (rel, corpus_level.DOC_FORMAT_KEY, exc, stamp)
            )
            failed = True
            continue
        if new is not None:
            rows.append((rel, real, new))
    return rows, notes, failed, bool(seen)


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Insert the format stamp as the first frontmatter key of "
        "each governed document that has none; change nothing else."
    )
    ap.add_argument(
        "--root", default=ROOT, help="repository root (default: this checkout)"
    )
    ap.add_argument(
        "--check",
        action="store_true",
        help="list what would be stamped, write nothing, exit 1 if anything would be",
    )
    ap.add_argument(
        "--quiet", action="store_true", help="do not list the files written"
    )
    ap.add_argument(
        conflict_guard.FINISH_FLAG,
        dest="finish_with",
        metavar="PYTHON",
        default=None,
        help="run as a copier update migration: a refusal names the command "
        "that finishes the update under this interpreter",
    )
    args = ap.parse_args(argv)
    root = os.path.abspath(args.root)
    if not os.path.isdir(root):
        return report(
            ExitCode.USAGE,
            "stamp_docs: refused",
            "--root %s is not a directory" % config_loader.checkout_name(root),
            "name the project's directory, then %s"
            % conflict_guard.next_run(args.finish_with, "run the job again"),
        )
    try:
        rows, notes, failed, any_governed = _plan(root)
    except config_loader.ConfigError as exc:
        refusal = config_loader.refusal_cause(exc)
        if refusal is None:
            raise
        return report(
            ExitCode.USAGE if config_loader.is_conflict(refusal) else ExitCode.CONFIG,
            "stamp_docs: the manifest cannot be used",
            "; ".join(refusal.lines),
            "repair config/project.json, resolving any hunk, then %s"
            % conflict_guard.next_run(args.finish_with, "rerun"),
        )
    except PathEscape as exc:
        return report(
            ExitCode.USAGE,
            "stamp_docs: refused",
            str(exc),
            "a governed document links outside the root; point it inside or "
            "remove it, then %s"
            % conflict_guard.next_run(args.finish_with, "run the job again"),
        )
    for note in notes:
        print("stamp_docs: %s" % note, file=sys.stderr)
    unwritten = False
    if not args.check:
        rows, unwritten = _write_rows(rows)
    if args.check or not args.quiet:
        for rel, _real, _new in rows:
            print(rel)
    if not any_governed:
        return report(
            ExitCode.FAILED,
            "stamp_docs: no governed document under the root",
            root,
            "run it at the project root, or pass --root%s"
            % (
                ", then %s" % conflict_guard.next_run(args.finish_with, "")
                if args.finish_with
                else ""
            ),
        )
    if unwritten or failed:
        # One report for both kinds: a run can hit both, and neither may say
        # anything about which documents the other kind left stamped.
        what, remedy = [], []
        if unwritten:
            what.append("a document could not be written")
            remedy.append("make each unwritable one writable")
        if failed:
            what.append("a document could not be stamped")
            remedy.append(
                "repair each named frontmatter key or make the document readable"
            )
        return report(
            ExitCode.FAILED,
            "stamp_docs: %s" % " and ".join(what),
            "each is named above",
            "%s, then %s%s"
            % (
                "; ".join(remedy),
                conflict_guard.next_run(args.finish_with, "run the job again"),
                " (a document already stamped is left alone, so a rerun is safe)"
                if unwritten
                else "",
            ),
        )
    if args.check and rows:
        return report(
            ExitCode.FAILED,
            "stamp_docs: a governed document has no format stamp",
            "%d listed above" % len(rows),
            conflict_guard.next_run(
                args.finish_with, "run `python3 scripts/jobs/stamp_docs.py`"
            ),
        )
    return ExitCode.OK


if __name__ == "__main__":
    finish(main())
