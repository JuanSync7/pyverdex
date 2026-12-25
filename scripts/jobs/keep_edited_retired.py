#!/usr/bin/env python3
"""
title: keep_edited_retired — puts back a file the template retired but the project edited
kind: script
layer: n/a
summary: Copier's first `after` migration on update. copier's `_remove_old_files` deletes every file the old render had and the new one lacks before any migration runs, whether the project edited it or not (measured on copier 9.17), so an edit to a file the template retired or moved -- an ADR that became docs/adr/keel/K-NNNN-<slug>.md -- would be lost without a word. This job lists the files the update deleted (`git diff-index --name-only --diff-filter=D HEAD` in the project, read-only: plumbing that writes no index, `--no-optional-locks`, filters off through review_docs' `git_argv`) and compares each one's HEAD bytes and git mode with the template's render at `--from` (the commit the project was generated from). `is_edited` calls a copy unedited only when the two differ in nothing but the frontmatter `updated:` value, read through review_docs' `updated_span`; an edited copy is put back from HEAD with HEAD's mode (an executable, a symlink) and named on stderr with its successor in the template where a rename says so. A file the template renders from `<path>.jinja` is judged against that twin rendered (jinja2's sandbox, strict undefined) with the answers file HEAD holds (`--answers`); one that will not render is put back and named, and so is a path the template does not hold at `--from`. Each `--retire NAME:PATH` is a CI adapter the `ci_pipeline` answer declines, judged in the same run by the same verdict, so one file never gets two: removed when its bytes and HEAD's git mode match keel's render (discounting the frontmatter `updated:` value), else kept with one stderr line that says whether it carries the `--marker` line filled with NAME (or that it is not a regular file), why it is kept, and that CI runs it beside the chosen adapter until `git rm PATH`. Each `--carry OLD:NEW` is a file the template renamed. A kept regular copy named OLD that the job judged edited and retired (that verdict is the third field of a kept entry, not a match on the reason text) is read from HEAD, never restored at OLD first, and merged into NEW beside it: `git merge-file`, the merge copier runs, takes what `--from` rendered at OLD as the base, HEAD's OLD as the project's side and what the `--template` checkout's HEAD (the revision being applied) renders at NEW's path as the template's (its blob, or its `.jinja` twin rendered with the `--answers` file HEAD holds). A hunk both changed keeps both sides between the conflict markers copier writes; the frontmatter `updated:` value never conflicts, the latest is taken. The merge is written atomically straight to NEW with OLD's mode. It is carried only when OLD's directory is not reached through a link (its resolved path is its lexical path under the resolved project root), NEW is a regular file on disk, HEAD holds no entry of any kind at NEW's path (a NEW the project committed as a file, a link, a submodule or a directory is its own), and NEW on disk is, but for the `updated:` value (`is_edited`), that render, the merge itself or OLD's text; the last two are a carry already done, and NEW keeps its bytes (a second run is a fixed point). Any other NEW is refused, an untracked one included, and so is one the template holds no file for, one whose twin will not render and a pair git cannot merge (binary bytes). Any other kept copy stays at OLD and its `kept` line says why it was not carried and that the hand step is to move its text into NEW and remove OLD; that is not a failure and the exit status is as without `--carry`. An OSError from the carry is a failure (exit 2) that names the bytes at OLD or HEAD and the same hand step; a failed write from HEAD leaves OLD deleted so the next run judges and retries it. `--list-carried` changes nothing: it names on stderr each file the `--carry` pairs moved in this update and whether it still holds a conflict, read back from HEAD and the tree, so copier.yml can say it again after the lines of every other job. Which adapters the old render held is read from the `--answer-key` value in HEAD's answers file (copier commits nothing before the migrations run, so HEAD holds the old answer; `--answer-all` names the value that chose every adapter): a path copier did not delete whose adapter that value did not choose is the project's own file and is neither removed nor named, even byte-equal to keel's; the kept line says the answer "no longer chooses" NAME only when copier deleted the path or the old value chose it, and "does not choose" it when the answers cannot say. The index is never written. A failed restoration preserves the write error; a cleanup that also fails names its leftover temporary and chains the write error as its cause. An unresolvable `--from` or a git failure puts back deleted files and exits 2; regular carry sources stay deleted with their bytes named at HEAD so a rerun still judges and carries them. Each path has one outcome, kept, left deleted or failed, so judged is their sum; a failed carry counts as failed rather than kept even when its old copy remains on disk. Prune counts likewise assign one outcome per path, including a failed label removal or restoration. scripts/audit_project.py's `retired` group shares the `is_edited` byte comparison; its audit does not judge mode-only edits. Each `--prune PATH` is a file or directory an answer retires, and the one way a retirement removes anything; a run given `--prune` and neither `--retire` nor `--carry` judges only those paths, not the files copier deleted, because the first migration judged them and a second judgement would put back an edited file it had carried: a file under it is removed only when its bytes (`is_edited`, discounting `updated:`) and HEAD's git mode match what the template at `--from` would render (a `.jinja` twin rendered with `--answers` takes precedence over a plain sibling), a directory loses those files one by one and then the directories they leave empty, and every other file (one with differing bytes or mode, one the template did not hold, one whose twin will not render, one HEAD holds no blob for) is kept and named on stderr with the reason and `git rm PATH`. A top-level directory is judged before any removal. Its direct `README.md`, `AGENTS.md` and `CLAUDE.md` labels are removed last, only after every other file and child-directory removal succeeds. Whenever a file stays, including an edited label, link or unreadable file, the job retains present labels and restores missing labels that HEAD holds, with HEAD's bytes and mode through `_restore`, without replacing any occupied path. Each restored label is named with its reason; a label HEAD lacks is not invented, and a restoration failure is reported with exit 2. A directory holding only removable labels is removed whole. Nested paths retain per-file pruning, and a rerun preserves the tree. Old exclusions are not evaluated: an identical project-made file is removed too and can be restored from the template. Directory listing errors fail and name the directory; a nonempty parent after a failed child listing is reported too. A link, at the path or inside a directory, is kept and never followed, a path whose directory is reached through a link is kept, an empty value prunes nothing, a path that is absolute or holds a `.` or `..` part exits 2, and an unresolvable `--from` removes nothing and exits 2. It runs before the restamp, which stays last. Run as a script, it first asks scripts/jobs/conflict_guard.py whether a module it imports from the project, or a fixed project file those modules declare reading in `PROJECT_READS`, holds a conflict hunk, and if one does it names each file and the rerun command (run as a migration with `--finish-with`, the command that finishes the update) and exits 2 instead of dying on the import or the read. Outputs are confined to the project root; an escape exits USAGE before mutation. Internal links and missing targets are allowed. Checks judge paths at call time, not a link swapped before writing.
effect: writes
rerun: fixed-point
rerun_proof: test:tests/integration/test_edited_retired_files.py
"""

# 3.6-safe and stdlib-only on purpose: copier runs this under its own
# interpreter in a project that may have no virtualenv yet, and the host
# python3 here is 3.6.
import argparse
import errno
import os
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
        "keep_edited_retired",
        conflict_guard.job_rerun(
            __file__,
            os.path.dirname(_SCRIPTS),
            sys.argv[1:],
            conflict_guard.finish_with_arg(sys.argv[1:]),
        ),
        search_path=(_JOBS, _SCRIPTS),
    )

import child_env  # noqa: E402
import config_loader  # noqa: E402
import review_docs  # noqa: E402
from atomic_write import write_atomic  # noqa: E402
from exit_codes import ExitCode, finish, report  # noqa: E402
from git_tree import PathEscape, confined_path  # noqa: E402

# git tree modes this job can put back. Any other mode (a submodule, 160000)
# is not a file the template ships, so it is a stated failure, never a guess.
_MODE_FILE = "100644"
_MODE_EXEC = "100755"
_MODE_LINK = "120000"
_RESTORABLE = (_MODE_FILE, _MODE_EXEC, _MODE_LINK)
# check_N's twin suffix, restated rather than imported: this job must not
# import check_structure, whose copy in a project mid-update may be conflicted.
_TEMPLATE_SUFFIX = ".jinja"
# The labels copier's own inline conflicts carry, so a carried conflict reads
# like every other one the update leaves (conflict_guard owns the grammar).
_MERGE_LABELS = ("before updating", "last update", "after updating")
# `git merge-file` exits with the number of conflicts, 127 at most; anything
# above is an error (a binary side, for one).
_MERGE_MAX_CONFLICTS = 127
# check_B requires labels on top-level directories that still hold project files.
_DIRECTORY_LABELS = ("README.md", "AGENTS.md", "CLAUDE.md")
# The labels name files of the pruned directory, not the root files of the same
# name. A carry onto the root AGENTS.md compares its bytes: one with a conflict
# hunk differs from the template's and is kept, so it need not stop this job.
PROJECT_PATHS_NOT_READ = (
    ("README.md", "a label's basename in a pruned directory, not the root file"),
    (
        "AGENTS.md",
        "a label's basename; a --carry onto the root file compares bytes only",
    ),
    ("CLAUDE.md", "a label's basename in a pruned directory, not the root file"),
)


class GuardError(Exception):
    """git failed, or a path cannot be judged or put back."""


def is_edited(head_bytes, template_bytes):
    """True when *head_bytes* (the project's copy) differs from *template_bytes*
    (the template's blob it was generated from) in anything but the frontmatter
    `updated:` value. That value alone is discounted because the restamp writer
    moves it on every update; a byte outside it is the project's edit. Bytes
    that are not UTF-8, or a side with no unambiguous stamp (including duplicate
    updated keys), are compared whole."""
    if head_bytes == template_bytes:
        return False
    try:
        head = head_bytes.decode("utf-8")
        tmpl = template_bytes.decode("utf-8")
    except UnicodeDecodeError:  # noqa: DROP001 -- bytes that do not decode are not template text, so the copy counts as edited
        return True
    head_span = review_docs.updated_span(head)
    tmpl_span = review_docs.updated_span(tmpl)
    if head_span is None or tmpl_span is None:
        return True
    return (
        head[: head_span[0]] + head[head_span[1] :]
        != tmpl[: tmpl_span[0]] + tmpl[tmpl_span[1] :]
    )


def _git(root, *args):
    """git's stdout (bytes) at *root*, read-only and with filters off. Raises
    GuardError on any failure, naming the command."""
    try:
        argv = review_docs.git_argv(root, "--literal-pathspecs", *args)
        env = child_env.build_child_env()
    except (review_docs.GitConfigError, child_env.ChildEnvError) as e:
        raise GuardError("git %s: %s" % (args[0], e)) from e
    try:
        proc = subprocess.run(
            argv,
            cwd=root,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
        )
    except OSError as e:
        raise GuardError("git %s: %s" % (args[0], e)) from e
    if proc.returncode != 0:
        raise GuardError(
            "git %s: %s"
            % (" ".join(args), os.fsdecode(proc.stderr).strip() or "failed")
        )
    return proc.stdout


def _z(out):
    """The NUL-separated entries of a `-z` listing, as str paths."""
    return [os.fsdecode(e) for e in out.split(b"\0") if e]


def deleted_paths(project):
    """The files the update deleted from the work tree, relative to *project*,
    sorted. The plumbing `diff-index`, not porcelain `diff`: `git diff HEAD`
    refreshes and rewrites .git/index even under --no-optional-locks (measured
    by tests/integration/test_edited_retired_files.py), and this job never
    writes the project's index."""
    out = _git(
        project,
        "diff-index",
        "--no-renames",
        "--relative",
        "--name-only",
        "--diff-filter=D",
        "-z",
        "HEAD",
    )
    return sorted(_z(out))


def _tree(root, rev, paths, full_tree):
    """{path: (mode, sha)} for each of *paths* that *rev* holds as a blob."""
    if not paths:
        return {}
    args = ["ls-tree", "-r", "-z"]
    if full_tree:
        args.append("--full-tree")
    out = _git(root, *(args + [rev, "--"] + list(paths)))
    found = {}
    for entry in _z(out):
        meta, _, path = entry.partition("\t")
        mode, kind, sha = meta.split(" ")
        if kind == "blob":
            found[path] = (mode, sha)
    return found


def _blob(root, sha):
    return _git(root, "cat-file", "blob", sha)


def _resolve(src, ref):
    """The commit *ref* names in *src*. A ref that reads as an option is refused
    before git sees it."""
    if not ref or ref.startswith("-"):
        raise GuardError("--from %r is not a ref this job will resolve" % ref)
    out = _git(src, "rev-parse", "--verify", "--quiet", ref + "^{commit}")
    return os.fsdecode(out).strip()


def _successors(src, base):
    """{old path: new path} for every rename in *src* between *base* and its
    HEAD, the template revision being applied. Best effort: a failure here only
    costs the `(now ...)` clause, so it returns {} rather than failing."""
    try:
        out = _git(src, "diff", "-M", "--name-status", "-z", base, "HEAD")
    except GuardError:  # noqa: DROP001 -- no renames when git cannot diff; the guard keeps the file at its old path
        return {}
    fields = _z(out)
    found = {}
    i = 0
    while i < len(fields):
        status = fields[i]
        if status.startswith(("R", "C")):
            if status.startswith("R"):
                found[fields[i + 1]] = fields[i + 2]
            i += 3
        else:
            i += 2
    return found


def _restore(project, rel, mode, data, *, replace=False):
    """Put *rel* back with HEAD's *data* and *mode*. Writes through a temporary
    file and os.replace, so a reader never sees half a file. With *replace*,
    overwrite a carry target that the caller has judged safe. A failed cleanup
    names the leftover after the write's own error and preserves its cause."""
    full = os.path.join(project, *rel.split("/"))
    confined_path(project, os.path.dirname(full))
    if os.path.lexists(full) and not replace:
        raise GuardError("cannot put back %s: the path is taken" % rel)
    full = confined_path(project, full)
    if mode not in _RESTORABLE:
        raise GuardError("cannot put back %s: git mode %s" % (rel, mode))
    parent = os.path.dirname(full)
    os.makedirs(parent, exist_ok=True)
    if mode == _MODE_LINK:
        os.symlink(os.fsdecode(data), full)
        return
    write_atomic(full, data, mode=0o755 if mode == _MODE_EXEC else 0o644)


def _carry_map(values):
    """{old basename: new basename} from each `--carry OLD:NEW`; GuardError for
    a value that is not two distinct bare file names."""
    pairs = {}
    for value in values:
        old, sep, new = value.partition(":")
        names = (old, new)
        if not sep or old == new or not all(names) or any("/" in n for n in names):
            raise GuardError(
                "--carry %r is not OLD:NEW with two different bare file names" % value
            )
        pairs[old] = new
    return pairs


def _head_holds_entry(project, rel):
    """True when HEAD holds any entry at *rel*: a file, a link, a submodule or a
    directory. `_tree` keeps only blobs, which would let a carry replace a
    path the project committed as anything else. Relative to *project*, as
    `_tree` with full_tree=False reads it, so a project below the git top
    level works."""
    return bool(_git(project, "ls-tree", "-z", "HEAD", "--", rel))


def _through_a_link(project, full):
    """True when the directory of *full* is reached through a link: its resolved
    path differs from its lexical path joined under the resolved project root.
    Both sides resolve the root the same way, so a root that itself sits behind
    a link does not count."""
    root = confined_path(project, project)
    lexical = os.path.normpath(
        os.path.join(root, os.path.relpath(os.path.dirname(full), project))
    )
    return confined_path(project, os.path.dirname(full)) != lexical


def _head_answers(project, answers_rel):
    """The answers HEAD holds at *answers_rel* as a dict, or None; the same
    reading `judge` renders a `.jinja` twin with."""
    if not answers_rel:
        return None
    entry = _tree(project, "HEAD", [answers_rel], full_tree=False).get(answers_rel)
    return _answers(project, entry)


def _not_the_templates(project, src, full, target, newrel, answers_rel, data=None):
    """Why a carry may not replace the bytes at *target*, or None when it may:
    they differ in nothing but the frontmatter `updated:` value (`is_edited`)
    from what the template at HEAD of *src* renders at *newrel* (its blob, or
    its `.jinja` twin rendered with the answers at *answers_rel*), or from the
    supplied *data* or bytes at *full*, the file being carried (a rerun after a carry; the
    update's last migration restamps the carried text). The carried file is
    compared first, so a target that matches it is carried where the template
    holds no such file or its twin will not render. The only bytes of the
    target a carry removes that neither of the two holds are that stamp
    value."""
    with open(target, "rb") as fh:
        have = fh.read()
    if data is None:
        with open(full, "rb") as fh:
            data = fh.read()
    if not is_edited(have, data):
        return None
    tree = _tree(src, "HEAD", [newrel, newrel + _TEMPLATE_SUFFIX], full_tree=True)
    keel, why = _keel_render(src, tree, newrel, _head_answers(project, answers_rel))
    if why == "absent":
        return (
            "the template being applied holds no %s, so %s cannot be judged to "
            "be the template's" % (newrel, newrel)
        )
    if why == "twin":
        return (
            "the template renders %s from %s, which would not render with the "
            "project's answers, so %s cannot be judged to be the template's"
            % (newrel, newrel + _TEMPLATE_SUFFIX, newrel)
        )
    if is_edited(have, keel):  # the restamp task rewrites the stamp at copy time
        return (
            "%s is not what the template wrote there (if it already holds your "
            "merge of the two, only the removal is left)" % newrel
        )
    return None


def _one_stamp(*texts):
    """*texts* (bytes), each with its frontmatter `updated:` value set to the
    latest of them, or as they came when one has no ISO stamp. The restamp
    writer moves that value on every update, so left alone it would be a
    conflict in every carried document that says nothing."""
    parts = []
    for data in texts:
        try:
            text = data.decode("utf-8")
        except UnicodeDecodeError:  # noqa: DROP001 -- no stamp to read; the merge judges the bytes whole
            return texts
        span = review_docs.updated_span(text)
        if span is None or not config_loader.is_iso_date(text[span[0] : span[1]]):
            return texts
        parts.append((text[: span[0]], text[span[0] : span[1]], text[span[1] :]))
    latest = max(value for _head, value, _tail in parts)
    return tuple((head + latest + tail).encode("utf-8") for head, _old, tail in parts)


def merge(ours, base, theirs):
    """The three-way merge of the project's edits (*base* to
    *ours*) with the template's (*base* to *theirs*), by `git merge-file`, the
    merge copier runs; a hunk both changed keeps both sides between conflict
    markers. The frontmatter `updated:` value never conflicts (_one_stamp).
    GuardError when git cannot merge them, as for binary bytes."""
    with tempfile.TemporaryDirectory(prefix="keep_edited_retired.") as scratch:
        names = ("0-ours", "1-base", "2-theirs")
        for i, data in enumerate(_one_stamp(ours, base, theirs)):
            with open(os.path.join(scratch, names[i]), "wb") as fh:
                fh.write(data)
        # The style is pinned: a user's diff3 setting would add a base section.
        argv = ["git", "-c", "merge.conflictStyle=merge", "merge-file", "-p", "-q"]
        for label in _MERGE_LABELS:
            argv.extend(("-L", label))
        try:
            proc = subprocess.run(
                argv + list(names),
                cwd=scratch,
                stdout=subprocess.PIPE,
                stderr=subprocess.PIPE,
                env=child_env.build_child_env(),
            )
        except (OSError, child_env.ChildEnvError) as e:
            raise GuardError("git merge-file: %s" % e) from e
    if not 0 <= proc.returncode <= _MERGE_MAX_CONFLICTS:
        raise GuardError(
            "git merge-file: %s" % (os.fsdecode(proc.stderr).strip() or "failed")
        )
    return proc.stdout


def _merged(project, src, ref, rel, newrel, ours, answers_rel):
    """(bytes, None): *ours*, the project's text of the renamed *rel*, merged
    with the file the template at HEAD of *src* renders at *newrel*, over what
    *ref* rendered at *rel*; or (*ours*, why) when the two cannot be merged."""
    try:
        base, _why = _keel_render(
            src,
            _tree(
                src, _resolve(src, ref), [rel, rel + _TEMPLATE_SUFFIX], full_tree=True
            ),
            rel,
            _head_answers(project, answers_rel),
        )
        theirs, _why = _keel_render(
            src,
            _tree(src, "HEAD", [newrel, newrel + _TEMPLATE_SUFFIX], full_tree=True),
            newrel,
            _head_answers(project, answers_rel),
        )
        if base is None or theirs is None:
            return ours, "the template's text of one of the two cannot be read"
        return merge(ours, base, theirs), None
    except GuardError as e:
        return ours, "the two cannot be merged (%s)" % e


def _refusal(project, full, target, newrel, src, answers_rel, data=None):
    """Why the file at *full* may not be carried to *target* (relative path
    *newrel*), or None when it may. *data* is a regular file's HEAD bytes when
    the old name is still deleted. Reads only; raises GuardError when git
    cannot say what HEAD holds."""
    if _through_a_link(project, full):
        return "its directory is reached through a link"
    if data is None and (os.path.islink(full) or not os.path.isfile(full)):
        return "it is not a regular file"
    if os.path.islink(target) or not os.path.isfile(target):
        return "%s is not a regular file on disk" % newrel
    if _head_holds_entry(project, newrel):
        return "the project already holds its own %s" % newrel
    return _not_the_templates(project, src, full, target, newrel, answers_rel, data)


def carry(project, kept, pairs, src, answers_rel=None, ref=None):
    """(carried, refused, failures) for the kept files whose name is a key of
    *pairs*. A kept entry is (path, reason, edited_retired). One that the job
    judged edited-and-retired moves to the value's name beside it, replacing the
    file of that name, with one os.replace, preserving its mode. A deleted
    source is read from HEAD, merged with the template's new file over what *ref*
    rendered at the old name (`_merged`; with no *ref* there is no base and the
    text moves whole), and written atomically straight to the new name;
    no restoration at the old name can hide it from a retry. A target that already
    holds the merge or the project's text keeps its bytes and takes the mode. It is *refused*,
    {path: (destination path, why)}, and restored at the old name when
    it was not judged edited-and-retired, when
    its directory is reached through a link, when it or the target is not a
    regular file, when HEAD holds an entry of any kind at the target (the
    project's own), or when the target differs, in more than the frontmatter
    `updated:` value, from what the template at HEAD of *src* renders there
    (its blob, or its `.jinja` twin rendered with the answers at *answers_rel*;
    a template that holds no such file, or a twin that will not render, counts
    as differing) and from the bytes being carried. The only bytes of the
    target a carry removes that neither of the two holds are that stamp
    value. A refusal is not a failure. *failures* maps each old path to the
    message for a move or a read of HEAD that failed; each names the old path
    or HEAD as the place its bytes remain."""
    carried, refused, failures = [], {}, {}
    for rel, _reason, edited in kept:
        new = pairs.get(os.path.basename(rel))
        if new is None:
            continue
        full = os.path.join(project, *rel.split("/"))
        newrel = _beside(rel, new)
        data, mode = None, None
        try:
            parent = confined_path(project, os.path.dirname(full))
            target = os.path.join(parent, new)
            if not edited:
                refused[rel] = (
                    newrel,
                    "the job could not judge that the project edited it",
                )
                continue
            if not os.path.lexists(full):
                entry = _tree(project, "HEAD", [rel], full_tree=False).get(rel)
                if entry is None:
                    raise GuardError("HEAD holds no blob at %s" % rel)
                mode, sha = entry
                data = _blob(project, sha)
            unmerged, text = None, data
            if mode is not None and mode not in (_MODE_FILE, _MODE_EXEC):
                why = "it is not a regular file"
            else:
                why = _refusal(project, full, target, newrel, src, answers_rel, data)
                if data is not None and ref is not None:
                    text, unmerged = _merged(
                        project, src, ref, rel, newrel, data, answers_rel
                    )
                    if why is not None and unmerged is None:
                        # The target may be the merge an earlier run wrote.
                        why = _refusal(
                            project, full, target, newrel, src, answers_rel, text
                        )
            if why is None and text is not None:
                with open(target, "rb") as fh:
                    have = fh.read()
                if ref is not None and not (
                    is_edited(have, data) and is_edited(have, text)
                ):
                    text = have
                else:
                    why = unmerged
            if why is not None:
                if data is not None:
                    _restore(project, rel, mode, data)
                refused[rel] = (newrel, why)
                continue
            if data is None:
                os.replace(os.path.join(parent, os.path.basename(full)), target)
            else:
                _restore(project, newrel, mode, text, replace=True)
        except (GuardError, OSError, PathEscape) as e:
            location = rel if os.path.lexists(full) else "HEAD:" + rel
            failures[rel] = (
                "%s: cannot carry it to %s: %s; it is at %s, so move its text "
                "into %s by hand, then remove %s"
                % (rel, newrel, e, location, newrel, rel)
            )
            continue
        carried.append((rel, newrel))
    return carried, refused, failures


def _beside(rel, new):
    """The path of the file named *new* in the directory of *rel*."""
    return rel.rsplit("/", 1)[0] + "/" + new if "/" in rel else new


def carried_files(project, src, ref, pairs, answers_rel=None):
    """[(old path, new path, conflicted)], sorted: every edited file this update
    carried to a new name, read back from the tree and written nowhere. One is
    a file the update deleted whose name is a key of *pairs*, whose HEAD copy
    the project had edited since *ref*, and whose new name is a regular file
    HEAD holds no entry for. *conflicted* says that file still holds a conflict
    hunk. Raises GuardError when git cannot answer."""
    paths = [p for p in deleted_paths(project) if os.path.basename(p) in pairs]
    if not paths:
        return []
    asked = []
    for p in paths:
        asked.extend((p, p + _TEMPLATE_SUFFIX))
    template = _tree(src, _resolve(src, ref), asked, full_tree=True)
    heads = _tree(project, "HEAD", paths, full_tree=False)
    answers = _head_answers(project, answers_rel)
    found = []
    for rel in paths:
        newrel = _beside(rel, pairs[os.path.basename(rel)])
        full = os.path.join(project, *newrel.split("/"))
        if os.path.islink(full) or not os.path.isfile(full) or rel not in heads:
            continue
        keel, _why = _keel_render(src, template, rel, answers)
        if keel is None or _head_holds_entry(project, newrel):
            continue
        if not is_edited(_blob(project, heads[rel][1]), keel) and not _mode_reason(
            template, rel, heads[rel]
        ):
            continue
        found.append((rel, newrel, _holds_conflict(project, newrel)))
    return found


def _restore_all(project, paths, pairs):
    """Put back *paths* from HEAD; messages name those left deleted. Regular
    carry sources stay in HEAD so a retry still sees them as deleted."""
    failed = []
    try:
        heads = _tree(project, "HEAD", paths, full_tree=False)
    except GuardError as e:
        return ["%s: %s" % (p, e) for p in paths]
    for rel in paths:
        entry = heads.get(rel)
        try:
            if entry is None:
                raise GuardError("HEAD holds no blob at %s" % rel)
            if os.path.basename(rel) in pairs and entry[0] in (_MODE_FILE, _MODE_EXEC):
                failed.append(
                    "%s: left deleted for carry retry; its bytes remain at HEAD:%s"
                    % (rel, rel)
                )
                continue
            _restore(project, rel, entry[0], _blob(project, entry[1]))
        except (GuardError, OSError) as e:
            failed.append("%s: %s" % (rel, e))
    return failed


def judge(
    project,
    src,
    ref,
    retire=None,
    marker=None,
    answers_rel=None,
    answer_key=None,
    answer_all=None,
    carry_pairs=None,
):
    """{path: (outcome, reason, edited_retired)} for each judged path.
    The outcome is kept, gone (left deleted or removed), or failed. A kept
    reason is a string; a failed reason is a list of diagnostic messages so
    several errors on one path still count once. The last
    field is True only for "the project edited it and the template retired it".
    The paths judged
    are the ones the update deleted plus each path of *retire* ({path: adapter
    name}, the files the answers retire) still on disk, less one whose adapter
    the old answer (*answer_key* in HEAD's answers) provably did not choose;
    *marker* is the line format keel's adapter carries and the answers file a
    `.jinja` twin renders with (*answers_rel*, read from HEAD), and
    *answer_all* the answer value that chose every adapter. Edited regular
    files named in *carry_pairs* stay deleted until `carry` writes their HEAD
    bytes straight to the new name, or restores them on refusal. Raises GuardError
    when the worklist cannot be read;
    when *ref* cannot be resolved or git fails while judging, deleted
    paths still missing are put back except regular carry sources, which stay
    deleted for a retry with their bytes at HEAD; then GuardError is raised."""
    retire = retire or {}
    paths = deleted_paths(project)
    for rel in sorted(set(paths) | set(retire)):
        full = os.path.join(project, *rel.split("/"))
        confined_path(project, os.path.dirname(full))
        if not os.path.islink(full):
            confined_path(project, full)
    on_disk = [
        p
        for p in sorted(retire)
        if p not in paths and os.path.lexists(os.path.join(project, *p.split("/")))
    ]
    if not paths and not on_disk:
        return {}
    try:
        return _judge(
            project,
            src,
            ref,
            paths,
            on_disk,
            retire,
            marker,
            answers_rel,
            (answer_key, answer_all),
            carry_pairs or {},
        )
    except GuardError as e:
        missing = [
            p
            for p in paths
            if not os.path.lexists(os.path.join(project, *p.split("/")))
        ]
        failed = _restore_all(project, missing, carry_pairs or {})
        raise GuardError(
            "%s; every deleted file was put back%s"
            % (e, "" if not failed else " except: " + "; ".join(failed))
        ) from e


def _prune_paths(values):
    """The sorted, distinct paths of each `--prune PATH`; an empty value, the
    form copier renders when an answer prunes nothing, is skipped. GuardError
    for a path that is not written below the project root (absolute, or with an
    empty, `.` or `..` part)."""
    found = set()
    for value in values:
        if not value:
            continue
        parts = value.split("/")
        if value.startswith("/") or any(p in ("", ".", "..") for p in parts):
            raise GuardError(
                "--prune %r is not a path below the project root, written as "
                "a/b without a leading or trailing slash" % value
            )
        found.add(value)
    return sorted(found)


def _walk_files(full, rel):
    """([(path, rel path)] of each file or link under the directory *full*
    (relative path *rel*), sorted; [rel path of each directory] including it;
    [(rel path, listing error)]). A directory link is never entered."""
    entries, dirs, errors = [], [], []

    def onerror(error):
        path = os.path.relpath(error.filename or full, full).replace(os.sep, "/")
        errors.append((rel if path == "." else rel + "/" + path, error))

    for dirpath, dirnames, filenames in os.walk(full, onerror=onerror):
        here = rel
        if dirpath != full:
            here = rel + "/" + os.path.relpath(dirpath, full).replace(os.sep, "/")
        dirs.append(here)
        entries.extend(
            (os.path.join(dirpath, name), here + "/" + name)
            for name in dirnames
            if os.path.islink(os.path.join(dirpath, name))
        )
        dirnames[:] = [
            d for d in dirnames if not os.path.islink(os.path.join(dirpath, d))
        ]
        entries.extend(
            (os.path.join(dirpath, name), here + "/" + name) for name in filenames
        )
    return sorted(entries, key=lambda e: e[1]), dirs, errors


def _prune_reason(rel, ref, keel, why):
    """Why a file under a pruned path stays: absent from the template, a
    render that cannot be judged, or differing bytes."""
    if why == "absent":
        reason = "the template held no %s at %s, so keel did not write it" % (rel, ref)
    elif why == "twin":
        reason = (
            "the template renders it from %s, which would not render with the "
            "project's answers, so whether the project edited it cannot be "
            "judged" % (rel + _TEMPLATE_SUFFIX)
        )
    else:
        # Labels an earlier update kept go stale when the template changes them,
        # so differing bytes alone do not prove the project's edit.
        reason = "the project edited it, or an earlier update kept an older render"
    return "%s; it stays until you remove it (`git rm %s`)" % (reason, rel)


def _judge_prune_one(project, src, ref, template, heads, answers, rel, outcomes):
    """Whether *rel* matches the template's render in bytes and HEAD git mode.
    Record other files as kept with their reason and read errors as failed.
    Remove nothing."""
    full = os.path.join(project, *rel.split("/"))
    if os.path.islink(full) or not os.path.isfile(full):
        outcomes[rel] = (
            "kept",
            "it is a link or not a regular file, so it is not keel's; it "
            "stays until you remove it (`git rm %s`)" % rel,
            False,
        )
        return False
    try:
        with open(full, "rb") as fh:
            data = fh.read()
    except OSError as e:
        outcomes[rel] = ("failed", ["%s: cannot read it: %s" % (rel, e)], False)
        return False
    keel, why = _keel_render(src, template, rel, answers)
    mode_reason = _mode_reason(template, rel, heads.get(rel))
    if keel is None or is_edited(data, keel) or mode_reason:
        reason = _prune_reason(rel, ref, keel, why)
        if mode_reason:
            reason = "%s; it stays until you remove it (`git rm %s`)" % (
                mode_reason,
                rel,
            )
        outcomes[rel] = ("kept", reason, False)
        return False
    return True


def _remove_pruned(project, rel, outcomes):
    """Remove a file already judged removable; record its removal or error."""
    full = os.path.join(project, *rel.split("/"))
    try:
        os.unlink(full)
    except OSError as e:
        outcomes[rel] = ("failed", ["%s: cannot remove it: %s" % (rel, e)], False)
        return
    outcomes[rel] = ("gone", "", False)


def _rmdir(project, rel, *, listing_failed=False):
    """None when *rel* is removed, absent, or nonempty without a listing
    failure below it; otherwise the OSError's message."""
    try:
        os.rmdir(os.path.join(project, *rel.split("/")))
    except OSError as e:
        if e.errno == errno.ENOENT or (
            e.errno in (errno.ENOTEMPTY, errno.EEXIST) and not listing_failed
        ):
            return None
        return "%s: cannot remove the directory: %s" % (rel, e)
    return None


def _remove_emptied(project, dirs, outcomes, unreadable=()):
    """rmdir each of *dirs* (relative paths) that is now empty, deepest first;
    a nonempty directory is a failure too after a listing failure below it."""
    for rel in sorted(dirs, key=lambda d: -d.count("/")):
        problem = _rmdir(
            project,
            rel,
            listing_failed=any(p == rel or p.startswith(rel + "/") for p in unreadable),
        )
        if problem is not None:
            # A listing error and its cleanup error concern the same path.
            previous = outcomes.get(rel)
            messages = previous[1] + [problem] if previous else [problem]
            outcomes[rel] = ("failed", messages, False)


def _keep_pruned_labels(project, rel, heads, labels, outcomes, removal_failed):
    """Keep direct labels for a surviving directory, restoring missing HEAD blobs."""
    reason = (
        "a removal failed and the directory still holds other files"
        if removal_failed
        else "the directory still holds other files"
    )
    reason += (
        " and check_B needs its labels (restore the `%s/` line in README.md's "
        "layout tree and its docs/README.md rows)" % rel
    )
    for name in _DIRECTORY_LABELS:
        sub = rel + "/" + name
        full = os.path.join(project, *sub.split("/"))
        restored = False
        if not os.path.lexists(full) and sub in heads:
            mode, sha = heads[sub]
            try:
                _restore(project, sub, mode, _blob(project, sha))
            except (GuardError, OSError) as e:
                previous = outcomes.get(sub)
                messages = ["%s: cannot restore label from HEAD: %s" % (sub, e)]
                if previous is not None and previous[0] == "failed":
                    messages = previous[1] + messages
                outcomes[sub] = ("failed", messages, False)
                continue
            restored = True
        if restored or sub in labels:
            # Retaining a label cannot erase a failed removal of that path.
            if sub in outcomes and outcomes[sub][0] == "failed":
                continue
            outcomes[sub] = (
                "kept",
                ("restored from HEAD because " if restored else "")
                + reason
                + "; it stays until you remove it (`git rm %s`)" % sub,
                False,
            )


def prune(project, src, ref, paths, answers_rel=None):
    """{path: (outcome, reason, edited_retired)} as `judge` returns, for *paths*
    (a file or a directory, relative
    to *project*) that is on disk. A file is removed only when its bytes
    (discounting the frontmatter `updated:` value) and HEAD git mode match what
    *ref* of *src* would render. A `.jinja` twin rendered with HEAD's answers
    takes precedence over a plain sibling. Old exclusions are not evaluated:
    an identical project-made file is removed too. A directory loses each such
    file and the directories they leave empty. A top-level directory that keeps
    any file also keeps its direct labels, restoring missing labels from HEAD's
    bytes and mode without replacing an occupied path, recorded as kept with why.
    Labels are removed last, only after all other removals succeed.
    Every other file is kept, and a link is kept and never followed. Reading errors,
    listing errors and nonempty parents above them are failures. Raises
    GuardError when *ref* cannot be resolved or git fails, with nothing removed."""
    outcomes = {}
    present = []
    for rel in paths:
        full = os.path.join(project, *rel.split("/"))
        confined_path(project, os.path.dirname(full))
        if not os.path.lexists(full):
            continue
        if _through_a_link(project, full):
            outcomes[rel] = (
                "kept",
                "its directory is reached through a link, so it is not "
                "keel's; it stays until you remove it (`git rm %s`)" % rel,
                False,
            )
            continue
        present.append(rel)
    if not present:
        return outcomes
    base = _resolve(src, ref)
    answers = _head_answers(project, answers_rel)
    asked = []
    for rel in present:
        asked.extend((rel, rel + _TEMPLATE_SUFFIX))
    template = _tree(src, base, asked, full_tree=True)
    heads = _tree(project, "HEAD", present, full_tree=False)
    for rel in present:
        full = os.path.join(project, *rel.split("/"))
        if os.path.islink(full) or not os.path.isdir(full):
            if _judge_prune_one(
                project, src, ref, template, heads, answers, rel, outcomes
            ):
                _remove_pruned(project, rel, outcomes)
            continue
        entries, dirs, errors = _walk_files(full, rel)
        directory_outcomes = {
            sub: ("failed", ["%s: cannot list the directory: %s" % (sub, error)], False)
            for sub, error in errors
        }
        removable = []
        top_level = "/" not in rel
        for _path, sub in entries:
            if _judge_prune_one(
                project, src, ref, template, heads, answers, sub, directory_outcomes
            ):
                if top_level:
                    removable.append(sub)
                else:
                    _remove_pruned(project, sub, directory_outcomes)
        labels = [sub for sub in removable if sub[len(rel) + 1 :] in _DIRECTORY_LABELS]
        for sub in removable:
            if sub not in labels:
                _remove_pruned(project, sub, directory_outcomes)
        unreadable = [p for p, _error in errors]
        if top_level:
            # Child directory failures must be known before any label is removed.
            _remove_emptied(
                project, [d for d in dirs if d != rel], directory_outcomes, unreadable
            )
            removal_failed = any(v[0] == "failed" for v in directory_outcomes.values())
            if not errors and len(removable) == len(entries) and not removal_failed:
                for sub in labels:
                    _remove_pruned(project, sub, directory_outcomes)
                    if directory_outcomes[sub][0] == "failed":
                        removal_failed = True
                        break
            if errors or len(removable) < len(entries) or removal_failed:
                _keep_pruned_labels(
                    project,
                    rel,
                    heads,
                    labels,
                    directory_outcomes,
                    removal_failed,
                )
        _remove_emptied(
            project, [rel] if top_level else dirs, directory_outcomes, unreadable
        )
        outcomes.update(directory_outcomes)
    return outcomes


def _answers(project, entry):
    """The answers *entry* (HEAD's (mode, sha) of the answers file) records, as
    a dict, or None when there is none or it cannot be read: yaml is copier's
    own dependency, so it is imported only here, and its absence only leaves a
    twin unjudged."""
    if entry is None:
        return None
    try:
        import yaml
    except ImportError:  # noqa: DROP001 -- no yaml means no answers to render with; the caller keeps the file
        return None
    try:
        found = yaml.safe_load(_blob(project, entry[1]).decode("utf-8"))
    except (yaml.YAMLError, UnicodeDecodeError):  # noqa: DROP001 -- None when the answers do not load, as documented; the caller keeps the file
        return None
    return found if isinstance(found, dict) else None


def _old_choice(answers, choice, name):
    """Whether the answer HEAD records chose adapter *name*: True or False when
    *answers* records *choice*'s key (key, the value choosing every adapter) as
    a string, None when it cannot say (no answers, no such key, another type).
    HEAD's answers are the ones the project was last rendered with, because
    copier commits nothing before the migrations run."""
    key, every = choice
    value = answers.get(key) if answers is not None and key else None
    if not isinstance(value, str):
        return None
    return value == name or (every is not None and value == every)


def _render(data, answers):
    """*data*, a `.jinja` blob, rendered with *answers* the way copier renders
    a file (jinja2's sandbox, the trailing newline kept, an undefined name an
    error), or None when it cannot be: no answers, no jinja2, or a template
    error. None only ever keeps a file, never removes one."""
    if answers is None:
        return None
    try:
        from jinja2 import StrictUndefined, TemplateError
        from jinja2.sandbox import SandboxedEnvironment
    except ImportError:  # noqa: DROP001 -- no jinja2 means no render; the caller keeps the file
        return None
    env = SandboxedEnvironment(keep_trailing_newline=True, undefined=StrictUndefined)
    try:
        return env.from_string(data.decode("utf-8")).render(answers).encode("utf-8")
    except (TemplateError, UnicodeDecodeError, TypeError):  # noqa: DROP001 -- a blob that does not render is not the template's; the caller keeps the file
        return None


def _keel_render(src, template, rel, answers):
    """(the bytes keel rendered at *rel* at the base, why not): the template's
    blob, or its `.jinja` twin rendered with the project's answers; None with
    "absent" when the template held neither, "twin" when the twin would not
    render."""
    if rel + _TEMPLATE_SUFFIX in template:
        rendered = _render(_blob(src, template[rel + _TEMPLATE_SUFFIX][1]), answers)
        return rendered, None if rendered is not None else "twin"
    if rel in template:
        return _blob(src, template[rel][1]), None
    return None, "absent"


def _mode_reason(template, rel, head):
    """Why HEAD's mode cannot match the render's git mode, else None.
    Copier skips a plain sibling when a template twin exists."""
    entry = template.get(rel + _TEMPLATE_SUFFIX) or template.get(rel)
    if entry is None:
        return None
    if head is None:
        return "HEAD holds no blob there, so its git mode cannot be judged"
    if head[0] != entry[0]:
        return "the project changed its git mode from %s to %s" % (entry[0], head[0])
    return None


def _has_line(data, line):
    try:
        return line in data.decode("utf-8").splitlines()
    except UnicodeDecodeError:  # noqa: DROP001 -- bytes that do not decode hold no text line
        return False


def _retired_reason(rel, ref, data, keel, why, name, marker, key, chose):
    """Why an answer-retired file is kept, and what the user must do, in one
    clause pair: whether it still carries keel's marker line (or, for *why*
    "irregular", that it is not a regular file), and that the adapter it is
    keeps running until the user removes it. The answer *key* "no longer
    chooses" the adapter only when *chose* says the old answer did; when that
    is unknown it "does not choose" it, which is all the answers can say."""
    line = marker.format(adapter=name)
    if why == "irregular":
        reason = "it is not a regular file, so it is not keel's"
    elif why == "absent":
        reason = "the template held no %s at %s, so keel did not write it" % (rel, ref)
    elif why == "twin":
        reason = (
            "the template renders it from %s, which would not render with the "
            "project's answers, so whether the project edited it cannot be "
            "judged" % (rel + _TEMPLATE_SUFFIX)
        )
    elif _has_line(data, line):
        reason = (
            "it carries the line `%s`, so keel wrote it, and the project edited it"
            % line
        )
    elif _has_line(keel, line):
        reason = (
            "it has no line `%s`, so the project wrote it or removed that line" % line
        )
    else:
        reason = (
            "it has no line `%s` because keel wrote it before that line "
            "existed, and the project edited it" % line
        )
    return (
        "%s; %s %s %s, so CI runs this file's %s steps beside the job of the "
        "adapter it chooses now until you remove it (`git rm %s`)"
        % (
            reason,
            key,
            "no longer chooses" if chose else "does not choose",
            name,
            name,
            rel,
        )
    )


def _judge(
    project, src, ref, paths, on_disk, retire, marker, answers_rel, choice, pairs
):
    base = _resolve(src, ref)
    heads = _tree(
        project,
        "HEAD",
        sorted(set(paths) | set(on_disk)) + ([answers_rel] if answers_rel else []),
        full_tree=False,
    )
    answers = _answers(project, heads.get(answers_rel)) if answers_rel else None
    chose = {p: _old_choice(answers, choice, retire[p]) for p in on_disk}
    # An adapter the old answer did not choose was never in keel's render, and
    # copier did not delete it: the project wrote it, so it is not judged.
    on_disk = [p for p in on_disk if chose[p] is not False]
    worklist = sorted(set(paths) | set(on_disk))
    if not worklist:
        return {}
    asked = []
    for p in worklist:
        asked.extend((p, p + _TEMPLATE_SUFFIX))
    template = _tree(src, base, asked, full_tree=True)
    successors = _successors(src, base)
    outcomes = {}
    for rel in worklist:
        edited_retired = False
        full = os.path.join(project, *rel.split("/"))
        parent = confined_path(project, os.path.dirname(full))
        full = (
            os.path.join(parent, os.path.basename(full))
            if os.path.islink(full)
            else confined_path(project, full)
        )
        if rel in on_disk:
            # Still on disk (copier did not delete it), so its own bytes are
            # what a removal would lose.
            if os.path.islink(full) or not os.path.isfile(full):
                outcomes[rel] = (
                    "kept",
                    _retired_reason(
                        rel,
                        ref,
                        None,
                        None,
                        "irregular",
                        retire[rel],
                        marker,
                        choice[0],
                        chose[rel],
                    ),
                    False,
                )
                continue
            with open(full, "rb") as fh:
                data = fh.read()
            head = None
        else:
            head = heads.get(rel)
            if head is None:
                outcomes[rel] = (
                    "failed",
                    ["%s: HEAD holds no blob there" % rel],
                    False,
                )
                continue
            data = _blob(project, head[1])
        keel, why = _keel_render(src, template, rel, answers)
        mode_reason = _mode_reason(template, rel, heads.get(rel))
        if keel is not None and not is_edited(data, keel) and not mode_reason:
            if head is None:
                try:
                    os.unlink(full)
                except OSError as e:
                    outcomes[rel] = (
                        "failed",
                        ["%s: cannot remove it: %s" % (rel, e)],
                        False,
                    )
                    continue
            outcomes[rel] = ("gone", "", False)
            continue
        if rel in retire:
            # A path copier deleted was in the old render, so the old answer
            # chose it whatever the answers file says.
            reason = _retired_reason(
                rel,
                ref,
                data,
                keel,
                why,
                retire[rel],
                marker,
                choice[0],
                True if head is not None else chose[rel],
            )
        elif why == "absent":
            reason = (
                "the template holds no %s at %s, so whether the project "
                "edited it cannot be judged" % (rel, ref)
            )
        elif why == "twin":
            reason = (
                "the template renders it from %s, so whether the project "
                "edited it cannot be judged" % (rel + _TEMPLATE_SUFFIX)
            )
        else:
            edited_retired = True
            new = successors.get(rel)
            reason = "the project edited it and the template retired it%s" % (
                " (now %s)" % new if new else ""
            )
        if mode_reason:
            reason = mode_reason + "; " + reason
        # A carry must leave the old name deleted until its atomic write to
        # the new name succeeds; otherwise a retry no longer judges this path.
        if head is not None and not (
            edited_retired
            and os.path.basename(rel) in pairs
            and head[0] in (_MODE_FILE, _MODE_EXEC)
        ):
            try:
                _restore(project, rel, head[0], data)
            except (GuardError, OSError) as e:
                outcomes[rel] = ("failed", ["%s: %s" % (rel, e)], False)
                continue
        outcomes[rel] = ("kept", reason, edited_retired)
    return outcomes


def _retire_map(values, marker, answer_key):
    """{path: adapter name} from each `--retire NAME:PATH`; an empty value, the
    form copier renders when the answer retires nothing, is skipped. Raises
    GuardError on a value that is not NAME:PATH, or on one given without
    `--marker` or `--answer-key`."""
    found = {}
    for value in values:
        if not value:
            continue
        name, sep, path = value.partition(":")
        if not sep or not name or not path:
            raise GuardError("--retire %r is not NAME:PATH" % value)
        found[path] = name
    if found and not marker:
        raise GuardError("--retire needs --marker, the line keel's adapter carries")
    if found and not answer_key:
        raise GuardError("--retire needs --answer-key, the answer choosing adapters")
    return found


def _holds_conflict(project, rel):
    """Whether the file at *rel* holds a conflict hunk."""
    with open(os.path.join(project, *rel.split("/")), "rb") as fh:
        return conflict_guard.has_conflict(fh.read().decode("utf-8", "replace"))


def _say_carried(found):
    """Name each carried file (carried_files), and exit 0: a carry is no fault."""
    for rel, new, conflicted in found:
        sys.stderr.write(
            "this update carried %s to %s: %s\n"
            % (
                rel,
                new,
                "it holds a conflict; resolve it before you commit"
                if conflicted
                else "it holds your edits and the update's; review it",
            )
        )
    return ExitCode.OK


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="Put back each file a copier update deleted that the "
        "project had edited. Run from the project root."
    )
    parser.add_argument("--template", required=True, help="the template checkout")
    parser.add_argument(
        "--from",
        dest="ref",
        required=True,
        help="the ref the project was generated from",
    )
    parser.add_argument("--quiet", action="store_true", help="no summary on stdout")
    parser.add_argument(
        "--retire",
        action="append",
        default=[],
        metavar="NAME:PATH",
        help="a CI adapter the answers no longer choose: removed when unedited, "
        "else kept and named; an empty value retires nothing",
    )
    parser.add_argument(
        "--marker",
        default=None,
        help="the line keel's adapter carries, with {adapter} for its name",
    )
    parser.add_argument(
        "--answers",
        default=None,
        help="the answers file a `.jinja` twin renders with, read from HEAD",
    )
    parser.add_argument(
        "--answer-key",
        default=None,
        help="the answer choosing the --retire adapters; one its HEAD value "
        "did not choose is the project's own file and is not judged",
    )
    parser.add_argument(
        "--answer-all",
        default=None,
        help="the --answer-key value that chooses every adapter",
    )
    parser.add_argument(
        "--carry",
        action="append",
        default=[],
        metavar="OLD:NEW",
        help="a file the template renamed: a copy named OLD that the job "
        "judged edited and retired is merged into NEW beside it, the project's "
        "edits with the template's, a hunk both changed left between conflict "
        "markers, when OLD's directory is not reached through a link, NEW is a "
        "regular file the project's HEAD holds no entry for, and NEW is, but "
        "for the frontmatter updated: value, what the --template checkout's "
        "HEAD renders there (a .jinja twin rendered with --answers) or a text "
        "a carry left; any other copy stays at OLD, named with the hand step",
    )
    parser.add_argument(
        "--list-carried",
        action="store_true",
        help="change nothing: name on stderr each file a --carry of this update "
        "moved, and whether it still holds a conflict; it judges, keeps and "
        "prunes nothing",
    )
    parser.add_argument(
        "--prune",
        action="append",
        default=[],
        metavar="PATH",
        help="a path (file or directory) the answers retire: each file under it "
        "is removed only when its bytes (discounting updated:) and HEAD git mode "
        "match what the template at --from would render (a .jinja twin with "
        "--answers takes precedence over a plain sibling); old exclusions are "
        "not evaluated, so an identical project-made file is removed too and "
        "can be restored from the template; every other file is kept and "
        "named, a link is never followed, and a directory loses the empty "
        "directories its removals leave; an empty value prunes nothing; given with "
        "neither --retire nor --carry, the files copier deleted are not judged again",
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
    project = os.getcwd()
    src = os.path.abspath(args.template)
    try:
        retire = _retire_map(args.retire, args.marker, args.answer_key)
        pairs = _carry_map(args.carry)
        if args.list_carried:
            return _say_carried(
                carried_files(project, src, args.ref, pairs, args.answers)
            )
        prunes = _prune_paths(args.prune)
        # A run that only prunes does not judge the files copier deleted: the
        # first migration did, and a second judgement would put back an edited
        # file it had carried to its new name.
        outcomes = {}
        if retire or pairs or not prunes:
            outcomes = judge(
                project,
                src,
                args.ref,
                retire,
                args.marker,
                args.answers,
                args.answer_key,
                args.answer_all,
                pairs,
            )
        pruned = prune(project, src, args.ref, prunes, args.answers)
    except (GuardError, PathEscape) as e:
        refusal = config_loader.refusal_cause(e)
        if refusal is not None and not isinstance(refusal, config_loader.ConfigAbsent):
            return report(
                ExitCode.USAGE
                if config_loader.is_conflict(refusal)
                else ExitCode.CONFIG,
                "keep_edited_retired: the manifest cannot be used",
                "; ".join(refusal.lines),
                "repair config/project.json, resolving any hunk, then %s"
                % conflict_guard.next_run(args.finish_with, "rerun"),
            )
        return report(
            ExitCode.USAGE,
            "keep_edited_retired: cannot judge the files the update deleted",
            str(e),
            "fix what it names, then %s"
            % conflict_guard.next_run(args.finish_with, "finish the update"),
        )
    kept = [
        (rel, reason, edited)
        for rel, (outcome, reason, edited) in outcomes.items()
        if outcome == "kept"
    ]
    failed = {p for p, v in outcomes.items() if v[0] == "failed"}
    carried, refused, carry_failed = carry(
        project, kept, pairs, src, args.answers, args.ref
    )
    moved = dict(carried)
    for rel, message in carry_failed.items():
        outcomes[rel] = ("failed", [message], False)
    for rel, (outcome, reason, _edited) in outcomes.items():
        if outcome != "kept":
            continue
        if rel in refused:
            destination, why = refused[rel]
            reason = (
                "%s; not carried to %s: %s; move its text into %s by hand, "
                "then remove %s" % (reason, destination, why, destination, rel)
            )
        if rel in moved:
            sys.stderr.write(
                "carried %s to %s: the project edited it, so its edits are merged "
                "with what the update changed there; %s\n"
                % (
                    rel,
                    moved[rel],
                    "both changed the same lines, so resolve each conflict in "
                    + moved[rel]
                    if _holds_conflict(project, moved[rel])
                    else "no line conflicts, so review it as one change",
                )
            )
            continue
        sys.stderr.write("kept %s: %s\n" % (rel, reason))
    for rel, (outcome, reason, _edited) in pruned.items():
        if outcome == "kept":
            sys.stderr.write("kept %s: %s\n" % (rel, reason))
    for results in (outcomes, pruned):
        for outcome, messages, _edited in results.values():
            if outcome == "failed":
                for message in messages:
                    sys.stderr.write("keep_edited_retired: %s\n" % message)
    pruned_failed = {p for p, v in pruned.items() if v[0] == "failed"}
    if not args.quiet:
        sys.stdout.write(
            "keep_edited_retired: %d judged, %d kept, %d left deleted, "
            "%d failed\n"
            % (
                len(outcomes),
                sum(v[0] == "kept" for v in outcomes.values()),
                sum(v[0] == "gone" for v in outcomes.values()),
                sum(v[0] == "failed" for v in outcomes.values()),
            )
        )
        if prunes:
            sys.stdout.write(
                "keep_edited_retired: %d pruned, %d kept under --prune, "
                "%d failed\n"
                % (
                    sum(v[0] == "gone" for v in pruned.values()),
                    sum(v[0] == "kept" for v in pruned.values()),
                    len(pruned_failed),
                )
            )
    if not failed and not carry_failed and not pruned_failed:
        return ExitCode.OK
    steps = []
    if failed:
        steps.append("restore each file named as not put back from git by hand")
    if carry_failed:
        steps.append(
            "move the text of each file named as not carried into its new name "
            "by hand (read it from the location named above) and remove any old copy"
        )
    if pruned_failed:
        steps.append(
            "remove each pruned path named as not removed and restore each missing "
            "directory label from HEAD by hand"
        )
    return report(
        ExitCode.USAGE,
        "keep_edited_retired: an edited file the update deleted was not put back, "
        "not carried or not pruned",
        "%d file(s), each named above"
        % len(failed | set(carry_failed) | pruned_failed),
        "%s, then %s"
        % (
            "; ".join(steps),
            conflict_guard.next_run(args.finish_with, "finish the update"),
        ),
    )


if __name__ == "__main__":
    finish(main())
