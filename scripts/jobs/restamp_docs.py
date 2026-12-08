#!/usr/bin/env python3
"""
title: restamp_docs — the writer that keeps `updated:` true
kind: script
layer: n/a
summary: Sets the frontmatter `updated:` of every governed Markdown document that needs it to the date the judge will demand, and changes no other byte. scripts/jobs/review_docs.py is the judge of the freshness rule; this is the writer that clears its findings, reading the stamp through the judge's own `updated_span` and today through the judge's own `resolve_today` (`--today`, else SOURCE_DATE_EPOCH read in UTC, else the date of the gate run this process is part of, else the local clock), so the two cannot disagree on what a stamp is or what day it is. The worklist in a git work tree is what git would commit: the untracked documents, the ones changed against HEAD (every tracked one before the first commit, else review_docs' `modified_paths`, which reads `git --no-optional-locks status` and so never rewrites .git/index), and the ones already committed stale; with no git it is every Markdown file outside check_structure's IGNORE_DIRS (a copy, `WALK_SKIP_DIRS`, that its unit test pins equal). Both branches leave out the declared `tests.cache_dir` and each accepted `structure.excluded_trees` entry the gate's walk also leaves out (scripts/changed_cache.py `left_out_trees`, applied through scripts/corpus_level.py `is_left_out`, so git's list of an untracked or changed file in a cache that is not ignored is cut by the rule the walk uses). The target is today, raised to the author date of the document's last commit when that is later, because the judge reads that date from git, not from a clock. A document's template twin (`<doc>.jinja`, check_N's suffix) is restamped with it, so the parity gate never sees the two stamps differ. A stamp is never moved backwards, and a stamp that is not an ISO date, or a document that cannot be read or written, is named on stderr and left alone (exit 1) while the rest are still written; a malformed date source exits 2. `--check` lists and writes nothing, the index included; `pending` is the same list as data (path, current stamp, target), for a caller such as scripts/audit_project.py. A document git lists as unmerged, or one whose text holds a conflict hunk (scripts/jobs/conflict_guard.py's grammar), is left for the merge with its twin and named on stderr, and the exit code is unchanged: rewriting the project's stamp inside an unresolved conflict would decide half of it. Run as a script, it first refuses, exit 2 naming each file and `make restamp-docs`, when a module it imports from the project holds a conflict hunk. A config/project.json an update left conflicted gives no child an allowlist, so no git may start: scripts/jobs/conflict_guard.py refuses the run over it (and over any other fixed project file a module it imports declares reading in `PROJECT_READS`), naming each file, its hunk's line and `make restamp-docs`, or under an update (`--finish-with`) the command that finishes it, and exits 2, listing and writing nothing; a manifest it cannot read for another reason is named the same way. A document the playbook lock records is left out of the worklist (a byte-exact copy is never restamped), and a lock that cannot be read refuses the run. It imports nothing from check_structure, so a conflict in that module, or in a file only the checks read (the Makefile, pyproject.toml), never stops it: the guard refuses a job over every read of each module it imports. Run by `make restamp-docs`, by copier's `_tasks` on every render (copy, and the scratch renders an update diffs), and by the last `after` migration on update. Outputs are confined to the project root; an escape exits USAGE before mutation. Internal links and missing targets are allowed. Checks judge paths at call time, not a link swapped before writing.
effect: writes
rerun: fixed-point
rerun_proof: test:tests/integration/test_idempotence.py
"""

# 3.6-safe and stdlib-only on purpose: copier runs this under its own
# interpreter in a project that may have no virtualenv yet, and the host
# python3 here is 3.6.
import argparse
import datetime
import os
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Dict, List, Tuple

_JOBS = os.path.dirname(os.path.abspath(__file__))
_SCRIPTS = os.path.dirname(_JOBS)
for _dir in (_JOBS, _SCRIPTS):
    if _dir not in sys.path:
        sys.path.insert(0, _dir)
# copier runs this inside a project it has just written; importing the two
# siblings below would otherwise leave scripts/__pycache__/*.pyc in it, which
# made two generations with the same answers differ (measured). Only when run
# as a script: an importer's own bytecode policy is not this module's to change.
if __name__ == "__main__":
    sys.dont_write_bytecode = True

import conflict_guard  # noqa: E402

# Before every import below: copier runs this in a project mid-update,
# where a module it imports may hold conflict markers, and that import
# would die on a SyntaxError traceback naming neither the file nor the
# remedy. Only when run as a script: an importer's imports are its own.
# The make target reruns the task; under an update (`--finish-with`, which
# copier.yml passes the migration) the rerun is the step that finishes it.
_RERUN = "make restamp-docs"


def rerun(finish_with):
    """The command a refusal names: the finish command under an update."""
    return conflict_guard.finish_rerun(finish_with) if finish_with else _RERUN


if __name__ == "__main__":
    conflict_guard.exit_if_conflicted(
        __file__,
        os.path.dirname(_SCRIPTS),
        "restamp_docs",
        rerun(conflict_guard.finish_with_arg(sys.argv[1:])),
        search_path=(_JOBS, _SCRIPTS),
    )

import changed_cache  # noqa: E402
import child_env  # noqa: E402
import config_loader  # noqa: E402
import corpus_level  # noqa: E402
import playbook_lock  # noqa: E402
import review_docs  # noqa: E402
from exit_codes import ExitCode, finish, report  # noqa: E402
from git_tree import PathEscape, confined_path  # noqa: E402

ROOT = os.path.dirname(_SCRIPTS)
# The fixed project file this job reads itself (to name its hunk), declared
# for conflict_guard; child_env declares it too, for the git it starts.
PROJECT_READS = ("config/project.json",)
# The directories no walk descends into live in corpus_level, beside the walk
# both writers share; tests/unit/scripts/test_restamp_docs.py pins them equal
# to check_structure's IGNORE_DIRS.
WALK_SKIP_DIRS = corpus_level.WALK_SKIP_DIRS
# A document's template twin is `<doc>` plus this suffix: check_N's own
# `_TWIN_SUFFIX` (pinned equal by the same test), so the writer moves exactly
# the twins the parity gate compares.
TWIN_SUFFIX = ".jinja"
_EPOCH = re.compile(r"^[0-9]+$")


class RestampError(Exception):
    """A stamp or a date source this writer refuses to guess about. *remedy*,
    when set, is the next step a caller reports in place of its own."""

    def __init__(self, message, remedy=None):
        Exception.__init__(self, message)
        self.remedy = remedy


def restamp_text(text, today):
    """*text* with its frontmatter `updated:` value set to *today* (a date), or
    None when there is nothing to do: no governed stamp, or a stamp already on or
    after *today*. Only the value's own characters change. Raises RestampError
    when the stamp is not an ISO date, because the judge reports that and a
    writer that overwrote it would hide what the author meant."""
    span = review_docs.updated_span(text)
    if span is None:
        return None
    start, end = span
    value = text[start:end]
    if not review_docs.ISO_DATE.match(value):
        raise RestampError("`updated: %s` is not an ISO date (YYYY-MM-DD)" % value)
    stamp = today.isoformat()
    if value >= stamp:
        return None
    return text[:start] + stamp + text[end:]


def resolve_today(argv_today, environ):
    """The writer's today: the judge's own resolver (scripts/jobs/review_docs.py
    `resolve_today` — `--today`, else SOURCE_DATE_EPOCH in UTC, else the gate
    run's date, else the local clock), so the two can never stand on different
    days. A malformed or refused source is a RestampError, never a silent
    fallback to the clock."""
    try:
        return review_docs.resolve_today(argv_today, environ)
    except review_docs.DateSourceError as exc:
        raise RestampError(str(exc), exc.remedy) from exc


def target_date(today, last_commit):
    """The date a stamp must reach: *today*, or the ISO author date of the file's last
    commit when that is later. The judge's first rule reads the author date from
    git, not from any clock, so a writer that stamped only its own today left a
    committed-stale document stale whenever today was behind the commit (a
    pinned SOURCE_DATE_EPOCH, or an author timezone ahead of UTC)."""
    if last_commit is None:
        return today
    if not review_docs.ISO_DATE.match(last_commit):
        raise RestampError("git author date %r is not an ISO date" % last_commit)
    try:
        committed = datetime.datetime.strptime(last_commit, "%Y-%m-%d").date()
    except ValueError as exc:
        raise RestampError(
            "git author date %r is not a calendar date" % last_commit
        ) from exc
    return max(today, committed)


def _git(root, *args):
    """git's stdout at *root*, or None when git is absent or the call fails."""
    if shutil.which("git") is None:
        return None
    try:
        # The judge's read-only argv: no index write-back, and no command the
        # repository's own config names (fsmonitor, filters, gpg).
        argv = review_docs.git_argv(root, *args)
    except review_docs.GitConfigError:  # noqa: DROP001 -- None when git is absent or fails, as documented
        return None
    proc = subprocess.run(
        argv,
        cwd=root,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        universal_newlines=True,
        env=child_env.build_child_env(),
    )
    return proc.stdout if proc.returncode == 0 else None


def _split(out):
    return [p for p in (out or "").split("\0") if p]


def _inside_work_tree(root):
    out = _git(root, "rev-parse", "--is-inside-work-tree")
    return out is not None and out.strip() == "true"


# Why a document is left out of the run; the remedy is the job's own target.
CONFLICTED = "conflicted; left for the merge, run `make restamp-docs` after resolving"
TWIN_OF_CONFLICTED = "its twin is conflicted; left with it for the merge"


def conflicted_paths(root):
    """The root-relative paths git records as unmerged at *root* (`git ls-files
    -u`, read-only), as a set; empty outside a work tree."""
    paths = set()
    for entry in _split(_git(root, "ls-files", "-u", "-z")):
        path = entry.partition("\t")[2]
        if path:
            paths.add(path)
    return paths


def _holds_conflict(full):
    """True when the file at *full* holds a conflict hunk. A file that cannot be
    read or decoded is not judged here: the restamp names an unreadable one."""
    if os.path.islink(full) or not os.path.isfile(full):
        return False
    try:
        with open(full, "rb") as fh:
            return conflict_guard.has_conflict(fh.read().decode("utf-8"))
    except (OSError, ValueError):  # noqa: DROP001 -- a file that cannot be read is judged by the read that follows it
        return False


def _confined_targets(
    root: str, rows: List[Tuple[str, datetime.date]]
) -> Dict[str, str]:
    """Checked destinations for a batch, retaining the leaf-symlink skip rule."""
    targets = {}
    for rel, _day in rows:
        for target in (rel, rel + TWIN_SUFFIX):
            full = os.path.join(root, target)
            parent = confined_path(root, os.path.dirname(full))
            targets[target] = (
                os.path.join(parent, os.path.basename(full))
                if os.path.islink(full)
                else confined_path(root, full)
            )
    return targets


def _drop_conflicted(root, rows, skipped):
    """*rows* without each document that, or whose twin, is unmerged in the
    index or holds a conflict hunk in the work tree: a stamp inside a merge is
    the merge's to settle, and restamping one side of it turned a stamp-only
    conflict into one with two identical sides (measured). Each one left out is
    appended to *skipped* (a list, or None) as (path, reason)."""
    unmerged = conflicted_paths(root)
    _confined_targets(root, rows)
    kept = []
    for rel, target_day in rows:
        pair = (rel, rel + TWIN_SUFFIX)
        hit = [
            p for p in pair if p in unmerged or _holds_conflict(os.path.join(root, p))
        ]
        if not hit:
            kept.append((rel, target_day))
            continue
        if skipped is not None:
            for p in pair:
                if p in hit:
                    skipped.append((p, CONFLICTED))
                elif os.path.lexists(os.path.join(root, p)):
                    skipped.append((p, TWIN_OF_CONFLICTED))
    return kept


def recorded_copies(root):
    """The root-relative paths the playbook lock records, as a set: byte-exact
    copies that no job may rewrite, keyed to the lock's records and never to a
    directory prefix. A root with no manifest configures no copies, so none are
    recorded; a lock that cannot be trusted is a RestampError, never a guess."""
    try:
        return set(playbook_lock.recorded_paths(root))
    except config_loader.ConfigAbsent:  # noqa: DROP001 -- a root with no manifest configures no playbook copies
        return set()
    except (playbook_lock.LockUnreadable, config_loader.ConfigError) as exc:
        raise RestampError(
            "the playbook lock cannot be trusted: %s" % exc,
            "repair it with the playbook sync, or restore it from git",
        ) from exc


def worklist(root, today, skipped=None):
    """(root-relative path, target date) for each Markdown file that may need a
    stamp, sorted by path. A document that is conflicted, or whose twin is, is
    left out and, when *skipped* is a list, named in it as (path, reason).

    With no git work tree it is every Markdown file outside WALK_SKIP_DIRS. In a
    work tree it is what git would commit: the untracked files (not ignored),
    the files changed against HEAD (or, before the first commit, every tracked
    one), and the ones the judge already finds committed stale — that last set
    is what makes the judge's remedy ("run `make restamp-docs`") true. The
    target is never earlier than the author date of the file's last commit (`target_date`)."""
    held = recorded_copies(root)
    leave_out = changed_cache.left_out_trees(root).dirs
    if not _inside_work_tree(root):
        rows = [
            (rel, today)
            for rel in sorted(
                set(corpus_level.walk_markdown(root, (".md",), leave_out))
            )
            if rel not in held
        ]
        return _drop_conflicted(root, rows, skipped)
    paths = set(
        _split(_git(root, "ls-files", "-o", "--exclude-standard", "-z", "--", "*.md"))
    )
    if _git(root, "rev-parse", "--verify", "-q", "HEAD") is None:
        paths.update(_split(_git(root, "ls-files", "-z", "--", "*.md")))
    else:
        # The judge's reader, root-relative below the repository top and
        # read-only: `git diff HEAD` would rewrite .git/index (measured).
        paths.update(
            p for p in review_docs.modified_paths(root) or () if p.endswith(".md")
        )
    records = review_docs.collect(root) or []
    floors = {relpath: last_commit for relpath, _u, last_commit, _m in records}
    for finding in review_docs.stale_findings(records, today.isoformat()):
        paths.add(finding["path"])
    rows = [
        (rel, target_date(today, floors.get(rel)))
        for rel in sorted(paths)
        if rel not in held and not corpus_level.is_left_out(root, rel, leave_out)
    ]
    return _drop_conflicted(root, rows, skipped)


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
    or a crash never sees half a document. A write that fails removes its temporary; one that cannot be removed is named in the TemporaryLeft raised, after the write's own error."""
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


class UnreadableError(Exception):
    """A governed file exists but cannot be read; the message says why."""


def _read_stamp(full):
    """(text, current stamp) of a governed file, or None when there is nothing
    to judge: a symlink, a missing path, undecodable text, or no stamp. Raises
    UnreadableError when the file exists and cannot be opened or read."""
    if os.path.islink(full) or not os.path.isfile(full):
        return None
    try:
        with open(full, "rb") as fh:
            raw = fh.read()
    except OSError as exc:
        raise UnreadableError("cannot read (%s)" % (exc.strerror or exc)) from exc
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError:  # noqa: DROP001 -- None when there is no text to stamp, as documented
        return None
    span = review_docs.updated_span(text)
    if span is None:
        return None
    return text, text[span[0] : span[1]]


def pending(root, today, errors=None, skipped=None):
    """What a run would rewrite, written nowhere: a sorted list of (root-relative
    path, current stamp, target stamp), a document's template twin included.
    A stamp that is not an ISO date, or a file that cannot be read, is not
    listed; when *errors* is a list, (path, reason) is appended to it instead.
    A conflicted document and its twin are not listed either; when *skipped*
    is a list, (path, reason) is appended to it. Raises RestampError on a
    malformed author date, as a run would."""
    rows = []
    work = worklist(root, today, skipped)
    targets = _confined_targets(root, work)
    held = playbook_lock.real_paths(root, frozenset(recorded_copies(root)))
    for rel, target_day in work:
        for target in (rel, rel + TWIN_SUFFIX):
            if os.path.realpath(targets[target]) in held:
                continue
            try:
                read = _read_stamp(targets[target])
            except UnreadableError as exc:
                if errors is not None:
                    errors.append((target, str(exc)))
                continue
            if read is None:
                continue
            text, current = read
            try:
                new = restamp_text(text, target_day)
            except RestampError as exc:
                if errors is not None:
                    errors.append((target, str(exc)))
                continue
            if new is not None:
                rows.append((target, current, target_day.isoformat()))
    return sorted(rows)


def _restamp_file(full, today, check):
    """Restamp one file in place (or only report it, under *check*). Returns
    (rewritten, error): *rewritten* when it was, or would be, rewritten, and
    *error* the reason a stamp could not be read or the file written, leaving the file alone. A symlink, a missing path and non-UTF-8 text
    are skipped: a symlink's target carries the date, a deletion has none, and
    the judge cannot read undecodable text either, so it is not governed."""
    try:
        read = _read_stamp(full)
    except UnreadableError as exc:
        return False, str(exc)
    if read is None:
        return False, None
    text = read[0]
    try:
        new = restamp_text(text, today)
    except RestampError as exc:
        return False, str(exc)
    if new is None:
        return False, None
    if not check:
        try:
            _write_atomic(full, new.encode("utf-8"))
        except OSError as exc:  # noqa: DROP001 -- returned as the file's error, which main names and fails on
            return False, "cannot be written: %s" % exc
    return True, None


def _no_allowlist(exc, root, command):
    """Write the stderr line for a ChildEnvError and return its exit code: no child may start, so no git runs
    and nothing is listed or written. A manifest an update left conflicted is
    the likely cause; then the line is conflict_guard's refusal, naming the
    manifest and its hunk's line, so an audit reads it as the guard's own."""
    manifest = os.path.join("config", "project.json")
    try:
        with open(os.path.join(root, manifest), "rb") as fh:
            line = conflict_guard.conflict_line(fh.read().decode("utf-8"))
    except (OSError, ValueError):  # noqa: DROP001 -- the ChildEnvError itself says the manifest is unreadable
        line = None  # the ChildEnvError itself already says it is unreadable
    if line is not None:
        found = [(manifest.replace(os.sep, "/"), line)]
        what, on, next_step = conflict_guard.refusal_parts(
            "restamp_docs", found, command
        )
    else:
        what, on, next_step = (
            "restamp_docs: cannot start git",
            str(exc),
            "resolve it, then run `%s`" % command,
        )
    return report(ExitCode.USAGE, what, on, next_step)


def _unusable_manifest(exc):
    """The loader refusal behind *exc* when the manifest exists and cannot be
    used, else None: an absent manifest takes the path the job took before it
    read the manifest at all."""
    refusal = config_loader.refusal_cause(exc)
    if isinstance(refusal, config_loader.ConfigAbsent):
        return None
    return refusal


def _manifest_refused(refusal, finish_with=None):
    """The line a run over an unusable manifest ends on, and its exit code; its
    next step names the finish command under an update."""
    return report(
        ExitCode.USAGE if config_loader.is_conflict(refusal) else ExitCode.CONFIG,
        "restamp_docs: the manifest cannot be used",
        "; ".join(refusal.lines),
        "repair config/project.json, resolving any hunk, then %s"
        % conflict_guard.next_run(finish_with, "rerun"),
    )


def _refused(on, next_step=None, finish_with=None):
    """The line a run that could not judge ends on, and its exit code. Under an
    update *finish_with* makes the next step name the finish command: a
    *next_step* a shared module wrote (its own "then rerun") gets it appended,
    since that module cannot know it ran under an update."""
    if next_step is None:
        next_step = "correct it and %s" % conflict_guard.next_run(
            finish_with, "run the job again"
        )
    elif finish_with:
        next_step = "%s (under this update: %s)" % (
            next_step,
            "run `%s`" % conflict_guard.finish_rerun(finish_with),
        )
    return report(ExitCode.USAGE, "restamp_docs: refused", on, next_step)


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Set a stale frontmatter `updated:` to today; change nothing else."
    )
    ap.add_argument(
        "--root", default=ROOT, help="repository root (default: this checkout)"
    )
    ap.add_argument(
        "--today",
        default=None,
        help="the date to stamp (default: SOURCE_DATE_EPOCH in UTC, else the gate "
        "run's date, else today)",
    )
    ap.add_argument(
        "--check",
        action="store_true",
        help="list what would be restamped, write nothing, exit 1 if anything would be",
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
    try:
        today = resolve_today(args.today, os.environ)
    except RestampError as exc:
        refusal = _unusable_manifest(exc)
        if refusal is not None:
            return _manifest_refused(refusal, args.finish_with)
        return _refused(str(exc), exc.remedy, args.finish_with)
    root = os.path.abspath(args.root)
    if not os.path.isdir(root):
        return _refused(
            "--root %s is not a directory" % config_loader.checkout_name(root),
            "name the project's directory",
            args.finish_with,
        )
    # A skip is named, never a failure: an ordinary content conflict in a
    # governed document must not fail the `copier update` that left it.
    skipped = []
    if args.check:
        errors = []
        try:
            rows = pending(root, today, errors, skipped)
        except (RestampError, PathEscape) as exc:
            refusal = _unusable_manifest(exc)
            if refusal is not None:
                return _manifest_refused(refusal, args.finish_with)
            return _refused(str(exc), finish_with=args.finish_with)
        except child_env.ChildEnvError as exc:
            refusal = _unusable_manifest(exc)
            if refusal is not None:
                return _manifest_refused(refusal, args.finish_with)
            return _no_allowlist(exc, root, rerun(args.finish_with))
        for target, reason in skipped:
            print("restamp_docs: %s: %s" % (target, reason), file=sys.stderr)
        for target, reason in errors:
            print("restamp_docs: %s: %s" % (target, reason), file=sys.stderr)
        for target, _current, _target_day in rows:
            print(target)
        if not errors and not rows:
            return ExitCode.SUCCESS
        return report(
            ExitCode.FAILURE,
            "restamp_docs: a document's `updated:` stamp is stale or unreadable",
            "%d to restamp, %d unreadable, each named above" % (len(rows), len(errors)),
            "run `%s`" % rerun(args.finish_with),
        )
    try:
        work = worklist(root, today, skipped)
        targets = _confined_targets(root, work)
        held = playbook_lock.real_paths(root, frozenset(recorded_copies(root)))
    except (RestampError, PathEscape) as exc:
        refusal = _unusable_manifest(exc)
        if refusal is not None:
            return _manifest_refused(refusal, args.finish_with)
        return _refused(str(exc), finish_with=args.finish_with)
    except child_env.ChildEnvError as exc:
        refusal = _unusable_manifest(exc)
        if refusal is not None:
            return _manifest_refused(refusal, args.finish_with)
        return _no_allowlist(exc, root, rerun(args.finish_with))
    for target, reason in skipped:
        print("restamp_docs: %s: %s" % (target, reason), file=sys.stderr)
    changed, failed = [], False
    for rel, target_day in work:
        # The twin rides with its document: it is never in the worklist itself
        # (it is not `*.md`), and check_N fails a parity twin whose stamp line
        # the plain file no longer carries.
        for target in (rel, rel + TWIN_SUFFIX):
            # The real path, because the twin's name is built here from the
            # plain name and worklist filtered only the plain one.
            if os.path.realpath(targets[target]) in held:
                continue
            rewritten, error = _restamp_file(targets[target], target_day, args.check)
            if error is not None:
                print("restamp_docs: %s: %s" % (target, error), file=sys.stderr)
                failed = True
            elif rewritten:
                changed.append(target)
    if args.check or not args.quiet:
        for rel in changed:
            print(rel)
    if not failed:
        return ExitCode.SUCCESS
    return report(
        ExitCode.FAILURE,
        "restamp_docs: a document could not be restamped",
        "each is named above",
        "make it writable, then run `%s`" % rerun(args.finish_with),
    )


if __name__ == "__main__":
    finish(main())
