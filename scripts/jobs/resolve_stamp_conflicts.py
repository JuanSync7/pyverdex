#!/usr/bin/env python3
"""
title: resolve_stamp_conflicts — resolves an isolated document date or schema stamp conflict
kind: script
layer: n/a
summary: Resolves an unmerged Markdown document only when its sole hunk is a complete updated: calendar-date line per side, or the template adds one leading schema: line to the base beside an edited first key. Rebuilt project and template bytes must equal git merge-file -p --ours and --theirs outputs from stages 2/1/3, retaining clean changes from both sides; an absent stage 1 refuses both rules. Checkout conversion mismatches are refused. One line reader admits LF/CRLF only, and a leading UTF-8 BOM is kept as it is, for check_A and the restamp to report. Date lines require matching horizontal spacing and ASCII digits; the later calendar date wins verbatim. Schema resolution requires no schema key in the project frontmatter and uses stage 1. Every refusal preserves the file and index stages and names its reason on stderr. A second run changes nothing. Git/write failures exit 2; unusable configuration exits 14. The conflict guard precedes project imports and outputs are confined to the project root.
effect: writes
rerun: fixed-point
rerun_proof: test:tests/integration/test_stamp_conflicts.py
"""

# 3.6-safe and stdlib-only on purpose: copier runs this under its own
# interpreter in a project that may have no virtualenv yet, and the host
# python3 here is 3.6.
import argparse
import datetime
import os
import re
import stat
import subprocess
import sys
import tempfile

_JOBS = os.path.dirname(os.path.abspath(__file__))
_SCRIPTS = os.path.dirname(_JOBS)
for _dir in (_JOBS, _SCRIPTS):
    if _dir not in sys.path:
        sys.path.insert(0, _dir)
# copier runs this inside a project it has just written; importing the
# siblings below would otherwise leave __pycache__/*.pyc in it (the reason
# restamp_docs.py sets the same flag). Only when run as a script.
if __name__ == "__main__":
    sys.dont_write_bytecode = True

import conflict_guard  # noqa: E402

# Before every import below: copier runs this in a project mid-update,
# where a module it imports may hold conflict markers, and that import
# would die on a SyntaxError traceback naming neither the file nor the
# remedy. Only when run as a script: an importer's imports are its own.
if __name__ == "__main__":
    conflict_guard.exit_if_conflicted(
        __file__,
        os.path.dirname(_SCRIPTS),
        "resolve_stamp_conflicts",
        conflict_guard.job_rerun(
            __file__,
            os.path.dirname(_SCRIPTS),
            sys.argv[1:],
            conflict_guard.finish_with_arg(sys.argv[1:]),
        ),
        search_path=(_JOBS, _SCRIPTS),
    )

import atomic_write  # noqa: E402
import child_env  # noqa: E402
import config_loader  # noqa: E402
import corpus_level  # noqa: E402
import review_docs  # noqa: E402
from exit_codes import ExitCode, finish, report  # noqa: E402
from git_tree import PathEscape, confined_path  # noqa: E402

# The closed vocabulary of outcomes. RESOLVED is the only one that writes.
RESOLVED = "resolved"
# Refusals of the two rules: neither permits a rewrite.
NOT_UTF8 = "not UTF-8"
UNBALANCED = "unbalanced markers"
NO_HUNK = "no conflict hunk"
MORE_THAN_ONE_HUNK = "more than one hunk"
SIDE_NOT_ONE_LINE = "a side is not one line"
LINE_ENDINGS_DIFFER = "line endings differ"
NO_FIELD = "no updated: field"
NOT_THE_STAMP_LINE = "the hunk is not the updated: line"
DIFFERS_OUTSIDE_STAMP = "differs outside the stamp"
UNPARSABLE_DATE = "unparsable date"
SIDE_MISMATCH = "rebuilt sides differ from git stages"
UNSUPPORTED_SEPARATOR = "unsupported line separator"
NO_BASE = "no base side"
NOT_SCHEMA_INSERTION = "not a leading schema insertion"
REFUSALS = (
    "duplicate updated: key; keep one",
    "quoted updated: key; write it bare",
    NOT_UTF8,
    UNBALANCED,
    NO_HUNK,
    MORE_THAN_ONE_HUNK,
    SIDE_NOT_ONE_LINE,
    LINE_ENDINGS_DIFFER,
    NO_FIELD,
    NOT_THE_STAMP_LINE,
    DIFFERS_OUTSIDE_STAMP,
    UNPARSABLE_DATE,
    SIDE_MISMATCH,
    UNSUPPORTED_SEPARATOR,
    NO_BASE,
    NOT_SCHEMA_INSERTION,
)
# Skips of a path whose bytes are never read.
NOT_MARKDOWN = "not a Markdown document"
NO_PROJECT_SIDE = "no project side"
NO_TEMPLATE_SIDE = "no template side"
ABSENT = "absent from the work tree"
SYMLINK = "a symlink"
NOT_A_FILE = "not a regular file"
SKIPS = (NOT_MARKDOWN, NO_PROJECT_SIDE, NO_TEMPLATE_SIDE, ABSENT, SYMLINK, NOT_A_FILE)
REASONS = (RESOLVED,) + REFUSALS + SKIPS

# `git merge-file` markers, any label: conflict_guard owns the grammar, so the
# guard that refuses a conflicted import and this resolver read one marker set.
_OPEN = conflict_guard.OPEN
_BASE = conflict_guard.BASE
_SPLIT = conflict_guard.SPLIT
_CLOSE = conflict_guard.CLOSE
_MD = ".md"
_DATE_FORMAT = "%Y-%m-%d"
ISO_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}\Z")
_SCHEMA = re.compile(r"schema:[ \t]+[A-Za-z0-9][A-Za-z0-9_./-]*[ \t]*\r?\n\Z")
_NULL_SHA = "0" * 40


class JobError(Exception):
    """git failed, or a resolved file could not be written."""


_marker = conflict_guard.marker


def _eol(line):
    if line.endswith("\r\n"):
        return "\r\n"
    return "\n" if line.endswith("\n") else ""


def _lines(text):
    """Lines retaining their bytes, or None for a separator other than LF/CRLF.
    The hunk and frontmatter readers share this one boundary rule."""
    lines = text.splitlines(keepends=True)
    for line in lines:
        eol = _eol(line)
        body = line[: -len(eol)] if eol else line
        if any(ch in body for ch in "\r\v\f\x1c\x1d\x1e\x85\u2028\u2029"):
            return None
    return lines


def _frontmatter(text):
    """The lines inside a closed frontmatter block, or None."""
    lines = _lines(text)
    if not lines or not corpus_level.opens_frontmatter(text.lstrip("\ufeff")):
        return None
    for at, line in enumerate(lines[1:], 1):
        if corpus_level.opens_frontmatter(line):
            return lines[1:at]
    return None


def _hunks(lines):
    """(prefix, hunk, suffix) for exactly one balanced hunk in *lines*.
    The hunk is (ours_lines, base_lines_or_None, theirs_lines); otherwise a
    refusal reason is returned. A `=======` line
    outside a hunk is content (a Markdown setext underline); inside the
    template's side it is ambiguous, so unbalanced."""
    out_lines = []
    hunks = []
    state = None
    ours = base = theirs = None
    for line in lines:
        if state is None:
            if _marker(line, _OPEN):
                state, ours, theirs = "ours", [], []
                base = None
            elif _marker(line, _CLOSE):
                return UNBALANCED
            else:
                out_lines.append(line)
        elif state == "ours":
            if _marker(line, _BASE):
                state = "base"
                base = []
            elif _marker(line, _SPLIT):
                state = "theirs"
            elif _marker(line, _OPEN) or _marker(line, _CLOSE):
                return UNBALANCED
            else:
                ours.append(line)
        elif state == "base":
            if _marker(line, _SPLIT):
                state = "theirs"
            elif _marker(line, _OPEN) or _marker(line, _BASE) or _marker(line, _CLOSE):
                return UNBALANCED
            else:
                base.append(line)
        else:
            if _marker(line, _CLOSE):
                state = None
                hunks.append((len(out_lines), ours, base, theirs))
            elif _marker(line, _OPEN) or _marker(line, _BASE) or _marker(line, _SPLIT):
                return UNBALANCED
            else:
                theirs.append(line)
    if state is not None:
        return UNBALANCED
    if not hunks:
        return NO_HUNK
    if len(hunks) > 1:
        return MORE_THAN_ONE_HUNK
    at, ours, base, theirs = hunks[0]
    return "".join(out_lines[:at]), (ours, base, theirs), "".join(out_lines[at:])


def _date(value):
    """*value* as a date, or None when it is not an ISO calendar date."""
    if not ISO_DATE.match(value):
        return None
    try:
        return datetime.datetime.strptime(value, _DATE_FORMAT).date()
    except ValueError:  # noqa: DROP001 -- None when it is not an ISO calendar date, as documented
        return None


def resolve_stamp_conflict(data, project, template, base=None):
    """Resolve a sole date or leading-schema hunk in *data*, or return a refusal.

    *project* and *template* are git's --ours and --theirs merge outputs from
    stages 2/1/3, including clean changes from both sides. A schema hunk
    without an embedded base requires the stage-1 *base* blob. Returns
    (bytes, RESOLVED) or (None, a member of REFUSALS). Pure: no I/O.
    """
    try:
        text = data.decode("utf-8")
    except UnicodeDecodeError:  # noqa: DROP001 -- NOT_UTF8 is a refusal the caller reports while leaving the conflict untouched
        return None, NOT_UTF8
    lines = _lines(text)
    if lines is None:
        return None, UNSUPPORTED_SEPARATOR
    parsed = _hunks(lines)
    if not isinstance(parsed, tuple):
        return None, parsed
    prefix, (ours, ancestor, theirs), suffix = parsed
    o_text = prefix + "".join(ours) + suffix
    t_text = prefix + "".join(theirs) + suffix
    # Marker-looking project content can masquerade as diff3's base. Bind
    # both interpretations to git's merge outputs before permitting a rewrite.
    # Byte comparison deliberately refuses checkout filters/EOL conversion.
    if o_text.encode("utf-8") != project or t_text.encode("utf-8") != template:
        return None, SIDE_MISMATCH
    for side in (o_text, t_text):
        # The merge changes no opener: check_A and the restamp report the mark.
        fault = review_docs.updated_fault(side.lstrip("\ufeff"))
        if fault:
            return None, fault
    if theirs and _SCHEMA.match(theirs[0]):
        return _resolve_schema(prefix, ours, ancestor, theirs, suffix, base)
    return _resolve_stamp(prefix, ours, theirs, suffix)


def _resolve_schema(prefix, ours, ancestor, theirs, suffix, base):
    """Resolve only the template's one leading schema line over a first-key edit."""
    if (
        not corpus_level.opens_frontmatter(prefix.lstrip("\ufeff"))
        or len(prefix.splitlines()) != 1
    ):
        return None, NOT_SCHEMA_INSERTION
    project = prefix + "".join(ours) + suffix
    fields = _frontmatter(project)
    template_fields = _frontmatter(prefix + "".join(theirs) + suffix)
    if fields is None or template_fields is None or not ours:
        return None, NOT_SCHEMA_INSERTION
    for line in fields:
        key, sep, _value = line.partition(":")
        if sep and key.strip().strip("\"'") == "schema":
            return None, NOT_SCHEMA_INSERTION
    # The entire hunk must stay inside the block, including its first key.
    if ours != fields[: len(ours)] or theirs != template_fields[: len(theirs)]:
        return None, NOT_SCHEMA_INSERTION
    if base is not None:
        try:
            base_text = base.decode("utf-8")
        except UnicodeDecodeError:  # noqa: DROP001 -- a non-text base refuses schema resolution without changing the path
            return None, NOT_UTF8
        if _lines(base_text) is None:
            return None, UNSUPPORTED_SEPARATOR
        base_fields = _frontmatter(base_text)
        if not base_text.startswith(prefix) or base_fields is None:
            return None, NOT_SCHEMA_INSERTION
        # The suffix already includes clean changes from either side. Only
        # the leading base lines covered by this hunk establish the insertion.
        ancestor = base_fields[: len(theirs) - 1]
    elif ancestor is None:
        return None, NO_BASE
    if theirs[1:] != ancestor:
        return None, NOT_SCHEMA_INSERTION
    return (prefix + theirs[0] + "".join(ours) + suffix).encode("utf-8"), RESOLVED


def _resolve_stamp(prefix, ours, theirs, suffix):
    """Resolve one complete updated: line per side to the later calendar date."""
    if len(ours) != 1 or len(theirs) != 1:
        return None, SIDE_NOT_ONE_LINE
    if _eol(ours[0]) != _eol(theirs[0]):
        return None, LINE_ENDINGS_DIFFER
    # A closed block keeps a body date from becoming a writable stamp.
    if not corpus_level.opens_frontmatter(prefix.lstrip("\ufeff")):
        return None, NO_FIELD
    if _frontmatter(prefix) is not None:
        return None, NOT_THE_STAMP_LINE
    sides = []
    for line in (ours[0], theirs[0]):
        whole = prefix + line + suffix
        if _frontmatter(whole) is None:
            return None, NO_FIELD
        span = review_docs.updated_span(whole.lstrip("\ufeff"))
        if span is not None and whole.startswith("\ufeff"):
            span = (span[0] + 1, span[1] + 1)
        if span is None:
            return None, NO_FIELD
        if not (len(prefix) <= span[0] and span[1] <= len(prefix) + len(line)):
            return None, NOT_THE_STAMP_LINE
        # A date token is insufficient: comments, other text and non-git line
        # separators must stay with a person, even when both sides share them.
        before = line[: span[0] - len(prefix)]
        after = line[span[1] - len(prefix) :]
        eol = _eol(line)
        if (
            not eol
            or not before.startswith("updated:")
            or not before[len("updated:") :]
            or before[len("updated:") :].strip(" \t")
            or after[: -len(eol)].strip(" \t")
        ):
            return None, NOT_THE_STAMP_LINE
        sides.append((whole, span))
    (o_text, o_span), (t_text, t_span) = sides
    if o_text[: o_span[0]] + o_text[o_span[1] :] != (
        t_text[: t_span[0]] + t_text[t_span[1] :]
    ):
        return None, DIFFERS_OUTSIDE_STAMP
    o_date = _date(o_text[o_span[0] : o_span[1]])
    t_date = _date(t_text[t_span[0] : t_span[1]])
    if o_date is None or t_date is None:
        return None, UNPARSABLE_DATE
    # strftime's year padding is platform dependent for years below 1000;
    # the winning side already contains the validated ISO spelling.
    out = t_text if t_date > o_date else o_text
    return out.encode("utf-8"), RESOLVED


def _git(root, args, stdin=None):
    """git's stdout (bytes) at *root*, filters off. Raises JobError naming the
    command on any failure."""
    try:
        argv = review_docs.git_argv(root, *args)
        env = child_env.build_child_env()
    except (review_docs.GitConfigError, child_env.ChildEnvError) as e:
        raise JobError("git %s: %s" % (args[0], e)) from e
    try:
        proc = subprocess.run(
            argv,
            cwd=root,
            input=stdin,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
        )
    except OSError as e:
        raise JobError("git %s: %s" % (args[0], e)) from e
    if proc.returncode != 0:
        raise JobError(
            "git %s: %s"
            % (" ".join(args), os.fsdecode(proc.stderr).strip() or "failed")
        )
    return proc.stdout


def unmerged(root):
    """{path: {stage: (mode, sha)}} for every path `git ls-files -u` lists."""
    found = {}
    out = _git(root, ["ls-files", "-u", "-z"])
    for entry in out.split(b"\0"):
        if not entry:
            continue
        meta, _, path = os.fsdecode(entry).partition("\t")
        mode, sha, stage = meta.split(" ")
        found.setdefault(path, {})[stage] = (mode, sha)
    return found


def _merged_sides(root, project, base, template):
    """Git's conflict choices with the clean changes from both sides retained."""
    with tempfile.TemporaryDirectory(prefix="keel-stamp-") as scratch:
        paths = []
        for name, blob in (("ours", project), ("base", base), ("theirs", template)):
            path = os.path.join(scratch, name)
            with open(path, "wb") as fh:
                fh.write(blob)
            paths.append(path)
        ours = _git(root, ["merge-file", "-p", "--ours"] + paths)
        theirs = _git(root, ["merge-file", "-p", "--theirs"] + paths)
    return ours, theirs


def _skip(root, rel, stages):
    """A SKIPS reason when *rel* must not be read, else None."""
    if not rel.endswith(_MD):
        return NOT_MARKDOWN
    if "2" not in stages:
        return NO_PROJECT_SIDE
    if "3" not in stages:
        return NO_TEMPLATE_SIDE
    full = os.path.join(root, *rel.split("/"))
    if os.path.islink(full):
        return SYMLINK
    if not os.path.lexists(full):
        return ABSENT
    if not os.path.isfile(full):
        return NOT_A_FILE
    return None


def run(root):
    """(resolved, left, failed): the paths resolved, (path, reason) for each
    one left, and failure messages. Raises JobError when the worklist cannot be
    read."""
    resolved, left, failed = [], [], []
    staged = []
    work = sorted(unmerged(root).items())
    destinations = {}
    for rel, _stages in work:
        full = os.path.join(root, *rel.split("/"))
        parent = confined_path(root, os.path.dirname(full))
        destinations[rel] = (
            os.path.join(parent, os.path.basename(full))
            if os.path.islink(full)
            else confined_path(root, full)
        )
    for rel, stages in work:
        reason = _skip(root, rel, stages)
        if reason is not None:
            left.append((rel, reason))
            continue
        if "1" not in stages:
            left.append((rel, NO_BASE))
            continue
        full = destinations[rel]
        try:
            with open(full, "rb") as fh:
                data = fh.read()
        except OSError as e:
            failed.append("%s: %s" % (rel, e))
            continue
        try:
            project = _git(root, ["cat-file", "blob", stages["2"][1]])
            template = _git(root, ["cat-file", "blob", stages["3"][1]])
            base = _git(root, ["cat-file", "blob", stages["1"][1]])
            project, template = _merged_sides(root, project, base, template)
        except (JobError, OSError) as e:
            failed.append("%s: %s" % (rel, e))
            continue
        out, reason = resolve_stamp_conflict(data, project, template, base)
        if out is None:
            left.append((rel, reason))
            continue
        try:
            atomic_write.write_atomic(
                full, out, mode=stat.S_IMODE(os.stat(full).st_mode)
            )
        except OSError as e:
            failed.append("%s: %s" % (rel, e))
            continue
        mode, sha = stages["2"]
        staged.append("0 %s\t%s\0%s %s 0\t%s\0" % (_NULL_SHA, rel, mode, sha, rel))
        resolved.append(rel)
    if staged:
        # One call, mode-0 removal before the stage-0 entry, as copier records
        # the stages itself; -z so no path needs quoting.
        try:
            _git(
                root,
                ["update-index", "-z", "--index-info"],
                os.fsencode("".join(staged)),
            )
        except JobError as e:
            failed.append(
                "%s; the markers are gone from %s but the index still lists "
                "them unmerged" % (e, ", ".join(resolved))
            )
            resolved = []
    return resolved, left, failed


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Resolve each copier conflict whose only hunk is a "
        "document's updated: date or a leading schema: insertion. Every other "
        "conflict is left as copier wrote it and named."
    )
    parser.add_argument(
        "--root", default=None, help="the project (default: the current directory)"
    )
    parser.add_argument(
        "--quiet", action="store_true", help="no resolved count; left paths still named"
    )
    parser.add_argument(
        conflict_guard.FINISH_FLAG,
        dest="finish_with",
        metavar="PYTHON",
        default=None,
        help="run as a copier update migration: a refusal names the command "
        "that finishes the update under this interpreter",
    )
    args = parser.parse_args(argv)
    root = os.path.abspath(args.root or os.getcwd())
    if not os.path.isdir(root):
        return report(
            ExitCode.USAGE,
            "resolve_stamp_conflicts: the root is not an existing directory",
            config_loader.checkout_name(root),
            "pass --root a checkout directory that exists, then %s"
            % conflict_guard.next_run(args.finish_with, "rerun"),
        )
    try:
        resolved, left, failed = run(root)
    except (JobError, PathEscape) as e:
        refusal = config_loader.refusal_cause(e)
        if refusal is not None and not isinstance(refusal, config_loader.ConfigAbsent):
            return report(
                ExitCode.USAGE
                if config_loader.is_conflict(refusal)
                else ExitCode.CONFIG,
                "resolve_stamp_conflicts: the manifest cannot be used",
                "; ".join(refusal.lines),
                "repair config/project.json, resolving any hunk, then %s"
                % conflict_guard.next_run(args.finish_with, "rerun"),
            )
        return report(
            ExitCode.USAGE,
            "resolve_stamp_conflicts: cannot read the update's conflicts",
            str(e),
            "fix what it names, then %s"
            % conflict_guard.next_run(args.finish_with, "finish the update"),
        )
    if not args.quiet and (resolved or left or failed):
        sys.stderr.write("resolved %d stamp-only conflict(s)\n" % len(resolved))
    for rel, reason in left:
        sys.stderr.write("left %s: %s\n" % (rel, reason))
    for message in failed:
        sys.stderr.write("resolve_stamp_conflicts: %s\n" % message)
    if not failed:
        return ExitCode.OK
    return report(
        ExitCode.USAGE,
        "resolve_stamp_conflicts: a stamp-only conflict could not be resolved",
        "%d file(s), each named above" % len(failed),
        "resolve each by hand, then %s"
        % conflict_guard.next_run(args.finish_with, "finish the update"),
    )


if __name__ == "__main__":
    finish(main())
