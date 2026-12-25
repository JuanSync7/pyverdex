"""
title: git_tree — what git lists, and a digest of it
kind: script
layer: n/a
summary: The one definition of "what git lists" in a work tree. tree_snapshot records HEAD's commit and branch. It records the index entries of paths `git status` lists, alongside their status, working content and mode, and nested repository identity, and the working mode of every tracked path whatever its status (a clean gitlink holds its nested repository's snapshot digest instead). changed_paths returns its sorted path keys without tree-identity keys. snapshot_changes names differences between snapshots with paths and readable identity labels. snapshot_digest reduces the whole snapshot to one `sha256:` value over its canonical JSON. candidate_files lists what a commit could carry (every tracked or staged path and every untracked path git does not ignore, sorted), the one definition of that set, and staged_blob gives the bytes the index holds for one path, or None for no entry, a submodule or a symlink, whose blob is its target's path and not file content. tracked_at_or_under and ignored_among answer, for a list of paths in one git child each, which hold a tracked file at or under them and which git ignores (a name ending in `/` asked as a directory). staged_paths lists what the index stages for the next commit, deletions left out as pre-commit leaves them out, and with repo_context=True reads the index a hook's GIT_INDEX_FILE names. is_ignored answers whether git would list a path that may not exist yet, tracked answers which of the given paths git tracks, and head_commit names HEAD's sha or None when there is no commit. in_head says whether HEAD's commit holds a path, so a file deleted from the work tree or the index still counts as committed. log_commits lists the commits `git log` walks for a list of options, so a scan of that range can tell it walked none. A git command that does not answer has three causes, and only two of them mean "no git": NoGitError is raised when git is not installed (the spawn finds no program) or when no repository exists at or above the directory, with NoRepositoryError (a NoGitError subclass) identifying confirmed repository absence, and GitFailedError, which is not a NoGitError, when git ran and failed for any other reason or could not be started, carrying git's exit status and its stderr cut to STDERR_MAX characters. git exits 128 for "not a git repository" and for a repository it cannot read alike, so the two are told apart on disk, never by the text of stderr: repository_kind answers WORK_TREE, BARE or NO_REPOSITORY: it first checks the starting directory for a bare repository's own files (HEAD, objects, refs and no `.git`), then walks up from the directory for a `.git` entry (a work tree) and stops where git's own discovery stops (a directory GIT_CEILING_DIRECTORIES names, and a filesystem boundary), and with none found asks git `rev-parse --is-bare-repository`; git refusing a directory that holds a bare repository's own files (HEAD, objects, refs) is a GitFailedError, never none. inside_a_repository is true for either repository kind, and a caller that needs a work tree asks repository_kind and refuses a bare repository (BareRepositoryError, a GitFailedError). head_commit is None for a HEAD that names a branch which does not exist (`symbolic-ref`, then `show-ref --verify`) and raises GitFailedError for every other failure, because `rev-parse --verify -q` exits 1 silently for an unreadable object store as it does for no commit. A caller that treats NoGitError as "nothing is tracked here" must let GitFailedError stop it: an unreadable repository is unknown, not absent. through_symlink names the project-relative paths that reach their file through a symlink, which needs no git and lets a caller reject every symlink, including internal ones. git runs with the allowlisted environment from scripts/child_env.py, git's repository context left out except where staged_paths is asked for it, and with the developer's global excludes file switched off for the listing calls; read_only_argv keeps it. Stdlib and 3.6-safe, so scripts/gate_evidence.py can import it under the old interpreter. read_only_git returns text stdout through read_only_argv, the one home of GIT_READ_ONLY and the overrides for configured clean/smudge/process filters; a failed read raises GitFailedError, while configured_filter_drivers accepts exit 1 only as no matching key. repository_directory returns the nearest directory with a .git entry within the discovery limits, even when that entry is corrupt. It decides nothing about which gates run or pass (scripts/run_make_target.py and scripts/gate_evidence.py do), and it writes nothing. confined_path resolves targets and every existing parent with lstat/readlink, permits internal symlinks and missing destinations, and raises PathEscape for escapes, loops or unreadable ancestors. confined_entry resolves only the parent and keeps the last component as spelled, the operand for a delete, a replace or a write, because confined_path follows a link in the last component and so confines a different entry than the one acted on; it refuses the root itself and a last component of `.` or `..`, and with refuse_link a link as the last component. Both judge the path at call time; a link swapped before the write is not caught.
"""

# NB: stdlib only, no `from __future__ import annotations`, no f-strings, no walrus,
# no `list[str]` or `X | None` annotations. scripts/gate_evidence.py imports this
# module, and a `make verify` whose PY is older than requires-python must still run
# that writer so the record it leaves is red rather than an earlier green one
# (tests/integration/test_gate_scope.py `_old_python_safe`).
# subprocess.run and child_env.build_child_env are looked up on their modules at
# call time on purpose: tests/unit/scripts/test_run_make_target.py patches both
# through run_make_target's module attributes, which are these same modules.

import hashlib
import json
import os
import stat
import subprocess
from typing import Optional, Set

import child_env

__all__ = [
    "STDERR_MAX",
    "GIT_READ_ONLY",
    "BARE",
    "NO_REPOSITORY",
    "WORK_TREE",
    "BareRepositoryError",
    "GitFailedError",
    "GitConfigError",
    "NoGitError",
    "NoRepositoryError",
    "PathEscape",
    "candidate_files",
    "changed_paths",
    "confined_entry",
    "confined_path",
    "configured_filter_drivers",
    "head_commit",
    "ignored_among",
    "in_head",
    "inside_a_repository",
    "is_ignored",
    "log_commits",
    "read_only_argv",
    "read_only_git",
    "repository_directory",
    "repository_kind",
    "snapshot_changes",
    "snapshot_digest",
    "staged_blob",
    "staged_paths",
    "through_symlink",
    "tracked",
    "tracked_at_or_under",
    "tree_snapshot",
]


# How much of git's stderr a GitFailedError carries: enough for git's own
# sentence, short enough that a caller's one-line message stays one line a
# terminal shows.
STDERR_MAX = 400
# git's own names for the two limits on its search for a repository
# (git(1), ENVIRONMENT VARIABLES).
_CEILINGS = "GIT_CEILING_DIRECTORIES"
_CROSS_FILESYSTEM = "GIT_DISCOVERY_ACROSS_FILESYSTEM"
# NUL cannot occur in a repository path, so identity keys cannot shadow files.
_IDENTITY_PREFIX = "\0"
_HEAD_KEY = _IDENTITY_PREFIX + "HEAD"
_BRANCH_KEY = _IDENTITY_PREFIX + "HEAD branch"
# One key per tracked path, whatever git status says of it: its working mode, or
# for a gitlink the nested repository's own snapshot digest. Under the identity
# prefix, so changed_paths never lists a clean path; snapshot_changes names it.
_MODE_PREFIX = _IDENTITY_PREFIX + "mode "
_GITLINK_MODE = "160000"


class NoGitError(Exception):
    """There is no git to ask: git is not installed, or no repository exists at
    or above the directory. No before/after comparison of what git lists is
    possible and a read-only claim is unproven."""


class NoRepositoryError(NoGitError):
    """Git ran, but no repository exists where its discovery would search.

    A NoGitError subclass so existing no-git callers keep their behaviour;
    callers that require confirmed repository absence can catch this alone.
    """


class PathEscape(ValueError):
    """A path leaves its authorized root, loops or cannot be resolved."""


def _resolved_path(
    path: str, boundary: Optional[str] = None, active: Optional[Set[str]] = None
) -> str:
    if active is None:
        active = set()
    if not os.path.isabs(path):
        path = os.path.join(os.getcwd(), path)
    drive, tail = os.path.splitdrive(path)
    current = drive + os.sep
    entered = boundary == current
    for part in tail.split(os.sep):
        if part in ("", "."):
            continue
        candidate = os.path.normpath(os.path.join(current, part))
        try:
            mode = os.lstat(candidate).st_mode
        except FileNotFoundError:  # noqa: DROP001 -- a missing suffix is judged by its resolved existing parent
            mode = 0
        if stat.S_ISLNK(mode):
            if candidate in active or len(active) >= 40:
                raise PathEscape("symlink loop or excessive link depth: %s" % path)
            active.add(candidate)
            target = os.readlink(candidate)
            candidate = _resolved_path(os.path.join(current, target), boundary, active)
            active.remove(os.path.normpath(os.path.join(current, part)))
        if boundary is not None:
            inside = os.path.commonpath([candidate, boundary]) == boundary
            ancestor = os.path.commonpath([candidate, boundary]) == candidate
            if not inside and (entered or not ancestor):
                raise PathEscape("path leaves its root: %s" % path)
            entered = entered or inside
        current = candidate
    if boundary is not None and os.path.commonpath([current, boundary]) != boundary:
        raise PathEscape("path leaves its root: %s" % path)
    return current


def confined_path(root: str, path: str) -> str:
    """Return the resolved path inside root, allowing internal links and missing
    targets; raise PathEscape for escapes, loops or unreadable ancestors.

    Judges the path at call time; a link swapped before the write is not caught.
    """
    try:
        boundary = _resolved_path(os.fspath(root))
        target = os.fspath(path)
        spelling = os.path.abspath(root)
        if not os.path.isabs(target):
            target = os.path.join(boundary, target)
        elif target == spelling or target.startswith(spelling + os.sep):
            # The authorized root may itself be reached through linked parents;
            # its uncollapsed suffix still needs the component-by-component walk.
            target = boundary + target[len(spelling) :]
        return _resolved_path(target, boundary)
    except (OSError, ValueError) as exc:
        raise PathEscape(str(exc)) from exc


def confined_entry(root: str, path: str, *, refuse_link: bool = False) -> str:
    """Return the directory entry *path* names: its parent resolved and
    confined to root, its last component kept as spelled.

    Use this, not confined_path, as the operand of a delete, a replace or a
    write: confined_path follows a link in the last component, so it proves a
    different directory entry inside root than the one acted on. The root
    itself, a last component of `.` or `..`, and a path with no last
    component name no entry and raise PathEscape. With *refuse_link* a last
    component that is a link raises PathEscape too, for a caller that removes
    a directory tree or writes through the entry. Judges the path at call
    time; a link swapped before the act is not caught.
    """
    target = os.fspath(path)
    stripped = target.rstrip(os.sep)
    parent, leaf = os.path.split(stripped)
    if not stripped or leaf in ("", ".", ".."):
        raise PathEscape("path names no directory entry of its own: %s" % target)
    entry = os.path.join(confined_path(root, parent or os.curdir), leaf)
    if refuse_link and os.path.islink(entry):
        raise PathEscape("path is a link, which is not acted on: %s" % target)
    return entry


class GitFailedError(Exception):
    """git was there and a repository was there, and git still did not answer.

    Not a NoGitError on purpose: a caller that reads "no git" as "nothing is
    tracked, so nothing needs protecting" must not read an unreadable
    repository that way. *returncode* is git's exit status, or None when no failed status exists
    (a spawn failure or a repository discovery mismatch); *stderr* is what git wrote, one line, cut to
    STDERR_MAX characters. An explicit message names a discovery mismatch
    without claiming a successful git status was a failure."""

    def __init__(self, returncode, stderr, *, message=None):
        self.returncode = returncode
        self.stderr = " ".join(stderr.split())[:STDERR_MAX]
        if message is not None:
            message = "%s: %s" % (message, self.stderr)
        elif returncode is None:
            message = "git could not be started: %s" % self.stderr
        else:
            message = "git exited %d: %s" % (returncode, self.stderr or "(no stderr)")
        Exception.__init__(self, message)


# The three answers repository_kind gives.
WORK_TREE = "work-tree"
BARE = "bare"
NO_REPOSITORY = "none"


class BareRepositoryError(GitFailedError):
    """The directory is a bare repository: it holds history and no work tree, so
    nothing that reads a project's files or its changes can run there. A
    GitFailedError, never NoGitError: a repository is there."""

    def __init__(self, root):
        self.returncode = None
        self.stderr = ""
        Exception.__init__(
            self,
            "%s is a bare repository, which has no work tree; name a checkout" % root,
        )


def inside_a_repository(root, env=None):
    """True when *root* is in a repository of either kind (work tree or bare):
    `repository_kind` is not NO_REPOSITORY. A caller that needs a work tree asks
    `repository_kind` and refuses a bare repository. It does not say the
    repository is readable: that is what a GitFailedError reports."""
    return repository_kind(root, env) != NO_REPOSITORY


def _bare_signature(directory):
    """True when *directory* holds the files a bare repository keeps at its root."""
    return (
        os.path.isfile(os.path.join(directory, "HEAD"))
        and os.path.isdir(os.path.join(directory, "objects"))
        and os.path.isdir(os.path.join(directory, "refs"))
    )


def repository_kind(root, env=None):
    """WORK_TREE, BARE or NO_REPOSITORY for the directory git, started in *root*
    with *env*, would search. A `.git` entry at *root* or at a directory above
    it that git would reach (the walk stops below a directory
    GIT_CEILING_DIRECTORIES names, never *root* itself, and at a filesystem
    boundary unless GIT_DISCOVERY_ACROSS_FILESYSTEM is set) is a WORK_TREE. A
    bare repository's own files at *root* (HEAD, objects, refs and no `.git`)
    are checked before walking up. With those files or no `.git` found, git is asked
    (`rev-parse --is-bare-repository`): "true" is BARE. git's refusal is
    NO_REPOSITORY, except where the directory holds a bare repository's own
    files (HEAD, objects, refs): git refusing those is a repository it cannot
    read, a GitFailedError, never "none". git not being installed is
    NO_REPOSITORY here, as the walk needs no git. *env* defaults to the
    allowlisted environment git is given here. It does not say the repository
    is readable: that is what a GitFailedError reports."""
    if env is None:
        env = child_env.build_child_env()
    current = os.path.realpath(root)
    if not os.path.lexists(os.path.join(current, ".git")) and _bare_signature(current):
        return _bare_or_none(root, env)
    if repository_directory(root, env) is not None:
        return WORK_TREE
    return _bare_or_none(root, env)


def repository_directory(root, env=None):
    """The nearest directory with a `.git` entry, even an unreadable one.

    Return None where the discovery ceilings or filesystem boundary stop the
    walk. Bare roots are classified by repository_kind, not by this walk.
    """
    if env is None:
        env = child_env.build_child_env()
    ceilings = {
        os.path.realpath(entry)
        for entry in env.get(_CEILINGS, "").split(os.pathsep)
        if entry
    }
    current = os.path.realpath(root)
    device = os.stat(current).st_dev
    while True:
        if os.path.lexists(os.path.join(current, ".git")):
            return current
        parent = os.path.dirname(current)
        if (
            parent == current
            or parent in ceilings
            or (os.stat(parent).st_dev != device and not env.get(_CROSS_FILESYSTEM))
        ):
            return None
        current = parent


def _bare_or_none(root, env):
    """BARE when git says *root*'s repository is bare, else NO_REPOSITORY."""
    # Only the two variables that bound git's discovery are carried over, so git
    # looks where the walk looked.
    discovery = {n: env[n] for n in (_CEILINGS, _CROSS_FILESYSTEM) if n in env}
    try:
        proc = _run(root, ("rev-parse", "--is-bare-repository"), extra_env=discovery)
    except NoGitError:  # noqa: DROP001 -- documented: no git installed answers "none", as the walk needs none
        return NO_REPOSITORY
    if proc.returncode != 0:
        if _bare_signature(os.path.realpath(root)):
            raise GitFailedError(
                proc.returncode, proc.stderr.decode("utf-8", "replace")
            )
        return NO_REPOSITORY
    # "false" is a work tree the walk above was told not to climb to (a ceiling
    # or a filesystem boundary git itself respects): none for this directory.
    if proc.stdout.decode("ascii", "replace").strip() == "true":
        return BARE
    return NO_REPOSITORY


def _run(
    root,
    argv,
    *,
    repo_context=False,
    stdin=None,
    extra_env=None,
    command=None,
):
    # Default listing calls ignore global excludes: a personal ignore must not
    # hide a change from the snapshot. Explicit commands keep their own policy.
    # The keyword is passed only when set, so a caller that patches
    # build_child_env with a no-argument stand-in still works.
    if extra_env:
        env = child_env.build_child_env(extra=extra_env)
    elif repo_context:
        env = child_env.build_child_env(repo_context=True)
    else:
        env = child_env.build_child_env()
    try:
        return subprocess.run(  # noqa: S603 — argv list, never a shell string
            command
            if command is not None
            else ["git", "-c", "core.excludesFile=" + os.devnull] + list(argv),
            cwd=root,
            input=stdin,
            universal_newlines=False,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            env=env,
        )
    except FileNotFoundError as exc:
        # The spawn reports a missing program and a missing working directory
        # with the same error; only the first is "git is not installed".
        if os.path.isdir(root):
            raise NoGitError("git is not installed (%s)" % exc) from exc
        raise GitFailedError(None, str(exc)) from exc
    except OSError as exc:
        raise GitFailedError(None, str(exc)) from exc


def _failed(proc, root):
    """Why a git that ran did not answer: NoRepositoryError when *root* is in no
    repository, else GitFailedError. The filesystem decides, because git's exit
    status is the same for both."""
    stderr = proc.stderr
    if isinstance(stderr, bytes):
        stderr = stderr.decode("utf-8", "replace")
    if not inside_a_repository(root):
        return NoRepositoryError(stderr.strip() or "git exited %d" % proc.returncode)
    return GitFailedError(proc.returncode, stderr)


def _git(root, *argv, repo_context=False):
    proc = _run(root, argv, repo_context=repo_context)
    if proc.returncode != 0:
        raise _failed(proc, root)
    return proc.stdout


# The read-only prefix: `--no-optional-locks` means a status that may not
# take the index lock does not write the refreshed index back (measured on git
# 2.43.5; GIT_OPTIONAL_LOCKS=0 does not stop `git diff HEAD` doing so). The
# rest stop a command the judged repository's own config names from running:
# `core.fsmonitor` on status, and the signature verifier (`gpg.program`) that
# `log.showSignature` makes `git log` run. Filter drivers have no wildcard
# switch, so `read_only_argv` adds one override per configured driver.
GIT_READ_ONLY = (
    "--no-optional-locks",
    "-c",
    "core.fsmonitor=false",
    "-c",
    "log.showSignature=false",
)
_FILTER_PREFIX = "filter."
_FILTER_COMMANDS = ("clean", "smudge", "process")


class GitConfigError(GitFailedError):
    """git would not list the filter drivers its config names at a root, so a
    call there could run one: the caller treats the root as one git refused.
    A GitFailedError, so a caller that reports a failed git read catches this
    one with it."""


def configured_filter_drivers(root):
    """Every filter driver name git's config (all levels, includes followed)
    gives a clean, smudge or process command at *root*. `git config` reads and
    runs nothing. Exit 1 is git's "no key matched"; any other failure raises."""
    proc = _run(
        root,
        (),
        command=["git"]
        + list(GIT_READ_ONLY)
        + ["config", "-z", "--get-regexp", r"^filter\..*\.(clean|smudge|process)$"],
    )
    if proc.returncode == 1 and not proc.stdout:
        return []
    if proc.returncode != 0:
        raise GitConfigError(proc.returncode, os.fsdecode(proc.stderr))
    names = set()
    for entry in os.fsdecode(proc.stdout).split("\0"):
        # A driver name may itself hold dots, so the command is the last part.
        driver, _, command = entry.split("\n", 1)[0].rpartition(".")
        name = driver[len(_FILTER_PREFIX) :]
        if driver.startswith(_FILTER_PREFIX) and name and command in _FILTER_COMMANDS:
            names.add(name)
    return sorted(names)


def read_only_argv(root, *args, filter_drivers=None):
    """The argv of a read-only git call at *root*: GIT_READ_ONLY, then an empty
    clean, smudge and process command and `required=false` for every filter
    driver the config names there (git runs no command for an empty one,
    measured on git 2.43.5), then *args*. Status re-hashes a stat-dirty file
    through its clean filter, so without these a judge pointed at another
    project's tree would run that project's filter (measured: 366 runs in one
    audit). *filter_drivers*, when supplied, is the listing for this collection;
    otherwise the config is read here. The cost: a filtered file whose stat
    data is stale is compared by its raw bytes. Raises GitConfigError when the
    drivers cannot be listed. Global excludes retain git's configured policy."""
    argv = ["git"] + list(GIT_READ_ONLY)
    if filter_drivers is None:
        filter_drivers = configured_filter_drivers(root)
    for name in filter_drivers:
        for key, value in (
            ("clean", ""),
            ("smudge", ""),
            ("process", ""),
            ("required", "false"),
        ):
            argv += ["-c", "filter.%s.%s=%s" % (name, key, value)]
    return argv + list(args)


def read_only_git(root, *args, filter_drivers=None):
    """Return filesystem-decoded stdout, preserving path bytes and newlines.

    Raise NoGitError for an absent git or repository, BareRepositoryError for
    a bare root, and GitFailedError for any failed read. Only filter discovery
    accepts exit 1 (no key matched); callers handle unborn HEAD via head_commit.
    """
    if os.path.isdir(root) and repository_kind(root) == BARE:
        raise BareRepositoryError(root)
    proc = _run(
        root,
        (),
        command=read_only_argv(root, *args, filter_drivers=filter_drivers),
    )
    if proc.returncode != 0:
        raise _failed(proc, root)
    return os.fsdecode(proc.stdout)


def _digest(path):
    if os.path.islink(path):
        return "link:" + os.readlink(path)
    if os.path.isfile(path):
        sha = hashlib.sha256()
        with open(path, "rb") as fh:
            for chunk in iter(lambda: fh.read(1 << 16), b""):
                sha.update(chunk)
        return "sha:" + sha.hexdigest()
    if os.path.isdir(path):
        if os.path.lexists(os.path.join(path, ".git")):
            return "repo:" + snapshot_digest(tree_snapshot(path))
        return "dir"
    return "absent"


def _working_state(path):
    content = _digest(path)
    if content == "absent":
        return content
    return "%s|mode:%o" % (content, os.lstat(path).st_mode)


def _lstat_mode(path):
    try:
        return "mode:%o" % os.lstat(path).st_mode
    except (FileNotFoundError, NotADirectoryError):  # noqa: DROP001 -- tree_snapshot records a missing tracked entry as absent so its deletion changes the snapshot
        return "absent"


def tree_snapshot(root):
    """Map HEAD identity and every path git status lists to their states.

    Path states contain the two-letter status, working content and lstat mode,
    and the index entries of paths git status lists (mode, blob id and stage).
    A path marked `--assume-unchanged` or `--skip-worktree` is not seen.
    A nested repository or gitlink with a work tree carries its own snapshot
    digest, including HEAD's commit and branch and listed state.
    An uninitialised gitlink retains its index identity when git status lists its path.
    Every tracked path also has a key `\\0mode <path>` holding its lstat mode
    whatever git status says of it (a clean file going 0644 to 0600 is no change
    git can name, and core.filemode=false hides the executable bit), so
    changed_paths leaves it out and snapshot_changes names the path. A clean
    gitlink holds its nested repository's own snapshot digest there instead:
    its HEAD, its branch, its listed state and its tracked modes.
    Ignored paths are excluded. Identity keys start with NUL,
    which no repository path can contain: `\\0HEAD` names HEAD's commit or the
    explicit `unborn` marker.
    `\\0HEAD branch` records the branch.head value from the same status read.
    changed_paths returns only the sorted path keys. snapshot_changes names
    differences with paths and readable identity labels `(HEAD commit)` and
    `(HEAD branch)`. Each repository visited takes three git calls: its root,
    status with HEAD, and the whole index in one call.
    The lstat mode check is stricter than git's core.filemode and fails closed.

    Raises NoGitError when there is no git or no repository, and
    GitFailedError when git ran and failed for another reason or status omitted
    the branch.oid header."""
    top = os.fsdecode(_git(root, "rev-parse", "--show-toplevel"))
    if top.endswith("\n"):  # noqa: FURB188 -- removesuffix needs Python 3.9; this module supports 3.6
        top = top[:-1]
    raw = _git(
        top,
        "status",
        "--porcelain=v2",
        "--branch",
        "-z",
        "--untracked-files=all",
        "--ignore-submodules=none",
    )
    fields = raw.decode("utf-8", "surrogateescape").split("\0")
    snap = {}
    codes = {}
    i = 0
    while i < len(fields):
        entry = fields[i]
        i += 1
        if entry.startswith("# branch.oid "):
            oid = entry[len("# branch.oid ") :]
            snap[_HEAD_KEY] = "unborn" if oid == "(initial)" else oid
            continue
        if entry.startswith("# branch.head "):
            snap[_BRANCH_KEY] = entry[len("# branch.head ") :]
            continue
        if entry.startswith("? "):
            codes[entry[2:]] = "??"
            continue
        # Porcelain v2 gives each record kind a set number of fields, so splitting at
        # that count keeps spaces, tabs and newlines inside a path name.
        kind = entry[:1]
        widths = {"1": 8, "2": 9, "u": 10}
        if kind not in widths:
            continue
        parts = entry.split(" ", widths[kind])
        code, path = parts[1].replace(".", " "), parts[-1]
        codes[path] = code
        if kind == "2":
            codes[fields[i]] = code + "<"
            i += 1
    if _HEAD_KEY not in snap:
        raise GitFailedError(
            0, "git status omitted # branch.oid; HEAD identity is unknown"
        )
    index = {}
    tracked_modes = {}
    raw_index = _git(top, "ls-files", "--stage", "-z")
    for entry in raw_index.decode("utf-8", "surrogateescape").split("\0"):
        state, tab, path = entry.partition("\t")
        if not tab:
            continue
        if path in codes:
            index.setdefault(path, []).append(state)
        tracked_modes[path] = state.split(" ", 1)[0]
    for path, mode in sorted(tracked_modes.items()):
        full = os.path.join(top, path)
        if mode == _GITLINK_MODE:
            # A gitlink git status lists already carries this state in its own key.
            if path not in codes:
                snap[_MODE_PREFIX + path] = "gitlink|" + _working_state(full)
        else:
            snap[_MODE_PREFIX + path] = _lstat_mode(full)
    for path in sorted(codes):
        snap[path] = "%s|%s|index:%s" % (
            codes[path],
            _working_state(os.path.join(top, path)),
            ",".join(sorted(index.get(path, []))),
        )
    return snap


def changed_paths(snap):
    """The sorted path keys in a snapshot, excluding tree-identity keys."""
    return sorted(path for path in snap if not path.startswith(_IDENTITY_PREFIX))


def snapshot_changes(before, after):
    """Sorted changed paths and readable tree-identity labels, without the NUL prefix.

    Identity labels are (HEAD commit) and (HEAD branch). Path names are kept as
    written; a path whose mode key and listed state both differ is named once.
    """
    keys = set(before) | set(after)
    changed = (key for key in keys if before.get(key) != after.get(key))
    labels = {_HEAD_KEY: "(HEAD commit)", _BRANCH_KEY: "(HEAD branch)"}
    named = set()
    for key in changed:
        # str.removeprefix is 3.9; this module must import under 3.6.
        head, sep, rest = key.partition(_MODE_PREFIX)
        if sep and not head:
            key = rest
        named.add(labels.get(key, key))
    return sorted(named)


def snapshot_digest(snap):
    """`sha256:<hex>` over the canonical JSON of a tree_snapshot result: one value
    that names the tree identity and listed state, equal for equal snapshots."""
    text = json.dumps(snap, sort_keys=True, separators=(",", ":"))
    return (
        "sha256:" + hashlib.sha256(text.encode("utf-8", "surrogateescape")).hexdigest()
    )


def candidate_files(root):
    """The sorted root-relative paths a commit made from *root* could carry:
    every tracked or staged path (one deleted from the work tree included) and
    every untracked path git does not ignore. A force-added ignored file is
    tracked, so it is listed. Raises NoGitError when there is no git or no
    repository, and GitFailedError when git ran and failed for another
    reason."""
    raw = _git(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard")
    paths = raw.decode("utf-8", "surrogateescape").split("\0")
    # A path both staged and modified is listed once per index stage; a set
    # keeps one.
    return sorted({p for p in paths if p})


# pre-commit's own filter for the files a commit stages (pre_commit/git.py
# get_staged_files): every change but a deletion, so the two agree on when a
# staged hook has something to judge.
_STAGED_FILTER = "--diff-filter=ACMRTUXB"


def staged_paths(root, *, repo_context=False):
    """The sorted root-relative paths the index stages for the next commit,
    deletions left out. With *repo_context* the index is the one a hook's
    GIT_INDEX_FILE names, which `git commit -a` and `git commit <path>` fill
    in place of the default one. Raises NoGitError when there is no git or no
    repository, and GitFailedError when git ran and failed for another
    reason."""
    raw = _git(
        root,
        "diff",
        "--cached",
        "--name-only",
        "--no-renames",
        "-z",
        _STAGED_FILTER,
        repo_context=repo_context,
    )
    return sorted({p for p in raw.decode("utf-8", "surrogateescape").split("\0") if p})


# The index's modes whose object is no file's content: a submodule's entry
# names a commit, and a symlink's blob is the path the link points at.
_GITLINK = "160000"
_SYMLINK = "120000"
_NOT_CONTENT = (_GITLINK, _SYMLINK)


def staged_blob(root, rel):
    """The bytes the index holds for the root-relative path *rel*, which a
    commit would carry whatever the work tree holds now, or None when the
    index holds no file content for it (untracked, a submodule, or a symlink,
    whose blob is its target's path and which a reader judges at the target's
    own path). A path in conflict
    gives its first stage. Raises NoGitError when there is no git or no
    repository, and GitFailedError when git ran and failed for another
    reason."""
    # Literal, so a `*` or `[` in a file name is that name and not a pattern.
    raw = _git(root, "--literal-pathspecs", "ls-files", "-s", "-z", "--", rel)
    for entry in raw.decode("utf-8", "surrogateescape").split("\0"):
        # `<mode> <object> <stage>\t<path>`; a directory's pathspec also lists
        # the files under it, so only the entry for *rel* itself counts.
        fields, _tab, path = entry.partition("\t")
        if path != rel:
            continue
        mode, sha = fields.split(" ")[:2]
        if mode in _NOT_CONTENT:
            return None
        return _git(root, "cat-file", "blob", sha)
    return None


def hook_path(root, hook):
    """The absolute path git runs *hook* from in *root*'s repository, which
    `core.hooksPath` or a linked worktree's shared directory may move. The file
    need not exist. Raises as `is_ignored` does."""
    out = _git(root, "rev-parse", "--git-path", "hooks/" + hook)
    return os.path.join(os.path.realpath(root), os.fsdecode(out).rstrip("\n"))


def is_ignored(root, rel):
    """True when git ignores the repo-relative path *rel* (which need not exist
    yet), False when it would list it. A tracked path is never ignored. Raises
    NoGitError when there is no git or no repository, and GitFailedError when
    git ran and failed for another reason."""
    proc = _run(root, ("check-ignore", "-q", "--", rel))
    # check-ignore answers with its exit code: 0 ignored, 1 not; anything else
    # is git failing, which must not read as "not ignored".
    if proc.returncode in (0, 1):
        return proc.returncode == 0
    raise _failed(proc, root)


def tracked(root, rels):
    """The set of the *root*-relative paths *rels* that git tracks (committed
    or staged). An untracked, ignored or absent path is not in it, and nor is
    anything under `.git`, which git never tracks. Each name is matched
    literally, so a `*` in a name stands for itself. Raises NoGitError when
    there is no git or no repository, and GitFailedError when git ran and
    failed for another reason."""
    rels = list(rels)
    if not rels:
        return set()
    raw = _git(root, "--literal-pathspecs", "ls-files", "-z", "--", *rels)
    listed = set(raw.decode("utf-8", "surrogateescape").split("\0"))
    return {rel for rel in rels if rel in listed}


def tracked_at_or_under(root, rels):
    """The set of the *root*-relative paths *rels* that git tracks something at
    or under: the path itself when it is a tracked file, or any tracked file
    below it when it is a directory. One `git ls-files` answers for every
    name, however many there are, and each name is matched literally. An
    untracked, ignored or absent path is not in the set. Raises NoGitError when
    there is no git or no repository, and GitFailedError when git ran and
    failed for another reason."""
    rels = list(rels)
    if not rels:
        return set()
    raw = _git(root, "--literal-pathspecs", "ls-files", "-z", "--", *rels)
    listed = [p for p in raw.decode("utf-8", "surrogateescape").split("\0") if p]
    return {
        rel
        for rel in rels
        if any(path == rel or path.startswith(rel + "/") for path in listed)
    }


def ignored_among(root, rels):
    """The set of the repo-relative paths *rels* that git ignores, asked once
    for all of them: the answer `is_ignored` gives one path at a time, and
    spelled as it takes it (a name ending in `/` is asked as a directory, so a
    directory pattern matches an absent one). A tracked path is never ignored.
    Raises NoGitError when there is no git or no repository, and
    GitFailedError when git ran and failed for another reason."""
    rels = list(rels)
    if not rels:
        return set()
    stdin = "".join(rel + "\0" for rel in rels).encode("utf-8", "surrogateescape")
    proc = _run(root, ("check-ignore", "-z", "--stdin"), stdin=stdin)
    # Exit 0: at least one path is ignored; 1: none is. Anything else is git
    # failing, which must not read as "nothing is ignored".
    if proc.returncode not in (0, 1):
        raise _failed(proc, root)
    answered = proc.stdout.decode("utf-8", "surrogateescape").split("\0")
    return {rel for rel in rels if rel in set(answered)}


def head_commit(root):
    """The full sha HEAD names, or None when there is none: no commit yet, no
    git or no repository. Raises GitFailedError when git ran and failed for
    another reason: a commit git could not read is unknown, not absent."""
    try:
        proc = _run(root, ("rev-parse", "--verify", "-q", "HEAD^{commit}"))
        if proc.returncode == 1:
            # `--verify -q` exits 1, silently, for a HEAD that names no commit
            # and for an object store git cannot read alike, so the status is no
            # proof of "no commit yet": only a HEAD that names a branch which
            # does not exist is unborn.
            if _head_is_unborn(root):
                return None
            raise GitFailedError(
                1, "HEAD names no commit git can read, and is not an unborn branch"
            )
        if proc.returncode != 0:
            raise _failed(proc, root)
    except NoGitError:  # noqa: DROP001 -- None when there is no git or no repository, as documented
        return None
    return proc.stdout.decode("ascii", "replace").strip() or None


def _head_is_unborn(root):
    """True when HEAD names a branch (`symbolic-ref`) and that ref does not
    exist (`show-ref --verify` exits 1). A detached HEAD, a ref that exists, and
    any other git failure are not unborn: the failures raise."""
    named = _run(root, ("symbolic-ref", "-q", "HEAD"))
    if named.returncode == 1:
        return False  # detached: a HEAD with no branch cannot be unborn
    if named.returncode != 0:
        raise _failed(named, root)
    ref = named.stdout.decode("utf-8", "surrogateescape").strip()
    shown = _run(root, ("show-ref", "--verify", "-q", ref))
    if shown.returncode == 1:
        return True
    if shown.returncode != 0:
        raise _failed(shown, root)
    return False


def in_head(root, rel):
    """True when the commit HEAD names holds the *root*-relative path *rel*,
    matched literally; False when it does not, or when there is no commit yet.
    A path deleted from the work tree or the index is still in HEAD. Raises
    NoGitError when there is no git or no repository, and GitFailedError when
    git ran and failed for another reason."""
    # tracked() raises NoGitError where head_commit() would read "no git" as
    # "no commit", and a caller must not take that for "not in HEAD".
    tracked(root, [rel])
    if head_commit(root) is None:
        return False
    raw = _git(
        root, "--literal-pathspecs", "ls-tree", "--name-only", "-z", "HEAD", "--", rel
    )
    return rel in raw.decode("utf-8", "surrogateescape").split("\0")


# The lengths of a full object name, sha1 and sha256, in lowercase hex.
_OBJECT_NAME_LENGTHS = (40, 64)
_HEX = frozenset("0123456789abcdef")


def log_commits(root, options):
    """The full shas of the commits `git log <options>` walks, newest first,
    which is the range a history scan handed those options judges. An option
    after ours that asks for a patch or another format can add lines, so only
    a line that is a whole object name counts. Raises NoGitError when there is
    no git or no repository, and GitFailedError when git ran and failed,
    an option it refuses included: a range git could not walk is unknown,
    not empty."""
    raw = _git(root, "log", "--no-patch", "--format=%H", *options)
    return [
        line
        for line in raw.decode("ascii", "replace").split("\n")
        if len(line) in _OBJECT_NAME_LENGTHS and set(line) <= _HEX
    ]


def through_symlink(root, paths):
    """The project-relative POSIX *paths* that do not resolve to themselves
    under *root*: some component, or the path itself, is a symlink, wherever it
    points. A path that does not exist yet resolves to itself, and *root* itself
    may be reached through a link. Needs no git."""
    real_root = os.path.realpath(root)
    return [
        p
        for p in paths
        if os.path.realpath(os.path.join(root, p))
        != os.path.join(
            real_root, *[part for part in p.split("/") if part not in ("", ".")]
        )
    ]
