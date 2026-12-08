#!/usr/bin/env python3
"""
title: stamp_docs — the writer that gives every governed document its format stamp
kind: script
layer: n/a
summary: Inserts `schema: keel-doc/1` as the FIRST frontmatter key of every Markdown document check_A governs that has none, and changes no other byte (the document's own line ending is kept). The selection is scripts/corpus_level.py `is_governed`, the rule check_A itself asks, applied to the files scripts/corpus_level.py `walk_markdown` lists, which leaves out the declared `tests.cache_dir` and each accepted `structure.excluded_trees` entry the gate's walk leaves out (scripts/changed_cache.py `left_out_trees`); a link and the file it names are one document, stamped once through the file, and a governed document's `.md.jinja` twin is stamped with it, so the template and the page it renders say the same. The stamp is the first key, so the template's stamp and a project's own edit to `updated:` are two hunks that git can merge apart when the lines between them are unchanged (scripts/jobs/resolve_stamp_conflicts.py settles the case where they still meet). A document that already carries the stamp is left alone; one that carries `schema:` with another value, or a quoted `"schema":` or `'schema':` key (YAML reads it as the key and the line readers do not, so a bare key beside it would make two), or more than one top-level `schema:` key (the gate's reader keeps the last, a first-match reader the first, so neither speaks for the block), is named on stderr and not written (exit 1), while the rest are still stamped; one with no frontmatter, a block that never closes, or a leading byte order mark (check_A reads its file as plain UTF-8, so the mark keeps the first line from being `---` and the gate reports no block) is named and not written, since check_A owns that finding; one that holds a conflict hunk is named and left for the merge; a write that fails with an OSError is named and exits 1 with that document as it was (a temporary file that could not be removed is named too), and the other writes that succeed are still made, while a document refused at planning is named and not written. A copy the playbook lock records is never stamped, and a lock that cannot be read refuses the run (exit 2) before any write, as does a manifest it cannot use (exit 14, or 2 for a conflict hunk). A root with no governed document exits 1. `--check` lists what a run would stamp and writes nothing, exit 1 when any document needs it or is foreign. It imports nothing from check_structure, so a conflict in the checks never stops it. Run by copier's `after` migration on update, so a project's own governed documents gain the stamp the template ships with; the render ships stamped documents already, so it has no `_tasks` entry. Outputs are confined to the project root; an escape exits USAGE before mutation. Internal links and missing targets are allowed. Checks judge paths at call time, not a link swapped before writing.
effect: writes
rerun: fixed-point
rerun_proof: test:tests/integration/test_idempotence.py
"""

# 3.6-safe and stdlib-only on purpose: copier runs this under its own
# interpreter in a project that may have no virtualenv yet, and the host
# python3 here is 3.6.
import argparse
import os
import shutil
import sys
import tempfile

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

import changed_cache  # noqa: E402
import config_loader  # noqa: E402
import corpus_level  # noqa: E402
import playbook_lock  # noqa: E402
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
    """The block has more than one top-level `schema:` key. The gate's reader
    keeps the last and a first-match reader the first, so neither speaks for
    the block; the message is how many it holds."""


class QuotedStamp(Exception):
    """The block spells the stamp key quoted, `"schema":` or `'schema':`. YAML
    reads that as the key and the line readers do not, so a bare key inserted
    beside it would make two; the message is how many quoted lines it holds."""


class ForeignStamp(Exception):
    """The block already has a `schema:` key whose value is not the stamp.
    The message is that value, so the report names what it found."""


class TemporaryLeft(OSError):
    """A write failed and so did the removal of its temporary file, which stays
    beside the target. The message is the write's own error, then the leftover."""


def _discard(tmp):
    """None when *tmp* is gone, else the OSError that kept it. The removal is
    tried directly: a stat answers "absent" when it is itself refused, and a
    leftover would then go unnamed; only FileNotFoundError means gone."""
    try:
        os.unlink(tmp)
    except FileNotFoundError:  # noqa: DROP001 -- an absent temporary leaves no leftover to name
        return None
    except OSError as exc:  # noqa: DROP001 -- returned to the writer, which reports it with the write's error
        return exc
    return None


def _write_atomic(path, data):
    """Replace *path* with *data* in one rename, keeping its mode, so a reader
    or a crash never sees half a document; a temporary that cannot be removed
    after a failure is named in the TemporaryLeft raised, after the write's own
    error. The temporary is named `.<doc>.<x>.tmp`,
    the shape scripts/jobs/restamp_docs.py and the open-trace test allow beside
    the document; restated so this job does not import restamp_docs, which
    reads the manifest."""
    fd, tmp = tempfile.mkstemp(
        dir=os.path.dirname(path),
        prefix="." + os.path.basename(path) + ".",
        suffix=".tmp",
    )
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
        shutil.copymode(path, tmp)
        os.replace(tmp, path)
    except BaseException as exc:
        left = _discard(tmp)
        if left is not None and isinstance(exc, OSError):
            # The write's own error stays the cause, first in the message: the
            # leftover is a second fault the reader must also act on.
            raise TemporaryLeft(
                "%s; its temporary file %s could not be removed (%s), delete it"
                % (exc, os.path.basename(tmp), left)
            ) from exc
        raise


def stamp_text(text, stamp):
    """*text* with `schema: *stamp*` as its first frontmatter key, or None when the
    block already carries exactly that stamp. Raises NotStampable for no block
    or an unclosed one, QuotedStamp for a quoted `"schema":` key, ForeignStamp for another `schema:` value, DuplicateStamp
    for more than one `schema:` key. Only the one line is added: the document's
    line ending is kept. The text is judged exactly as check_A judges the file it reads (check_structure `parse_frontmatter` opens it as plain UTF-8 and asks `corpus_level.frontmatter_keys`), so a text that starts with a byte order mark has no block here either and raises NotStampable. A key is top-level when its line is not
    indented, as check_A reads it."""
    # The gate's own test of whether a block starts, on the text as the gate
    # reads it, so the writer and the gate cannot disagree: a first line of
    # `--- ` or `----` opens one for both and a leading BOM opens none for both.
    if not corpus_level.opens_frontmatter(text):
        raise NotStampable("no frontmatter block")
    lines = text.splitlines(keepends=True)
    # The first line's real terminator, whatever follows the three dashes.
    first = lines[0]
    eol = first[len(first.splitlines()[0]) :]
    key = corpus_level.DOC_FORMAT_KEY
    # The gate's own reading of where the block ends and what it holds (the
    # first later line that is `---` once stripped), so the two agree.
    values = corpus_level.top_level_values(text, key)
    if values is None:
        raise NotStampable("the frontmatter block never closes")
    quoted = corpus_level.quoted_top_level_keys(text, key)
    if quoted:
        raise QuotedStamp(len(quoted))
    if len(values) > 1:
        raise DuplicateStamp(len(values))
    if values:
        if values[0] == stamp:
            return None
        raise ForeignStamp(values[0])
    lines.insert(1, "%s: %s%s" % (key, stamp, eol))
    return "".join(lines)


def _write_one(rel, real, new):
    """True when *new* replaced *real*; a failed write is named on stderr and
    leaves the document as it was."""
    try:
        _write_atomic(real, new.encode("utf-8"))
    except OSError as exc:  # noqa: DROP001 -- named on stderr here and failed by the caller
        print("stamp_docs: %s: cannot be written: %s" % (rel, exc), file=sys.stderr)
        return False
    return True


def _write_rows(rows):
    """(the rows that were written, whether one was not): every row is tried, so
    one document that cannot be written does not leave the others unstamped."""
    done = [row for row in rows if _write_one(*row)]
    return done, len(done) != len(rows)


def _recorded_copies(root):
    """The paths the playbook lock records; a root with no manifest configures
    no copies. A lock that cannot be read raises, so no write follows a guess."""
    try:
        return playbook_lock.recorded_paths(root)
    except config_loader.ConfigAbsent:  # noqa: DROP001 -- a root with no manifest configures no playbook copies
        return frozenset()


def _selected(root):
    """Root-relative paths of the governed documents and their twins, links
    included, in walk order: check_A's rule over corpus_level's walk."""
    found = []
    held = _recorded_copies(root)
    leave_out = changed_cache.left_out_trees(root).dirs
    for rel in sorted(corpus_level.walk_markdown(root, (".md", _TWIN_MD), leave_out)):
        if rel in held:
            continue
        full = os.path.join(root, rel)
        try:
            with open(full, "rb") as fh:
                fm = corpus_level.frontmatter_keys(fh.read().decode("utf-8"))
        except (OSError, ValueError):  # noqa: DROP001 -- an unreadable file is named by the read that follows, in the plan
            fm = None
        top = rel.split("/")[0] if "/" in rel else ""
        if corpus_level.is_governed(top, os.path.basename(rel), fm):
            found.append(rel)
    return found


def _plan(root, check):
    """(rows, notes, failed) where rows is [(root-relative name, confined real
    path, new text)] for each file to write; notes are stderr lines; failed is
    True when a document cannot be stamped as it stands. Raises PathEscape
    before anything is written."""
    stamp = corpus_level.doc_stamp()
    held = playbook_lock.real_paths(root, _recorded_copies(root))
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
        # Checked on the real path: a link, or a plain name's template twin,
        # can lead to a recorded copy that _selected never saw by name.
        if real in held or real in seen:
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
            notes.append("%s: not stamped, %s (check_A reports it)" % (rel, exc))
            continue
        except QuotedStamp as exc:
            notes.append(
                "%s: has %s quoted `%s` key line(s); a quoted key is refused, left as it is"
                % (rel, exc, corpus_level.DOC_FORMAT_KEY)
            )
            failed = True
            continue
        except DuplicateStamp as exc:
            notes.append(
                "%s: has %s `%s:` keys, one allowed; left as it is"
                % (rel, exc, corpus_level.DOC_FORMAT_KEY)
            )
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
        rows, notes, failed, any_governed = _plan(root, args.check)
    except playbook_lock.LockUnreadable as exc:
        return report(
            ExitCode.USAGE,
            "stamp_docs: refused",
            "the playbook lock cannot be trusted: %s" % exc,
            "repair it with the playbook sync, or restore it from git, then %s"
            % conflict_guard.next_run(args.finish_with, "run the job again"),
        )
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
            ExitCode.FAILURE,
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
                "keep one `%s:` line in each unstampable one or make it readable"
                % corpus_level.DOC_FORMAT_KEY
            )
        return report(
            ExitCode.FAILURE,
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
            ExitCode.FAILURE,
            "stamp_docs: a governed document has no format stamp",
            "%d listed above" % len(rows),
            conflict_guard.next_run(
                args.finish_with, "run `python3 scripts/jobs/stamp_docs.py`"
            ),
        )
    return ExitCode.SUCCESS


if __name__ == "__main__":
    finish(main())
