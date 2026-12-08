"""
title: Changed-tests cache and left-out trees — path shape and git refusals
summary: Resolves tests.cache_dir through config_loader. shape_of_tree_path is the one shape rule of that path and of every structure.excluded_trees entry (relative spelling, checkout confinement, a directory when present, no git). cache_shape applies it for check_structure; cache_path also refuses tracked or unignored paths before changed_tests writes; left_out_trees is the one answer every walk of the source tree reads for the directories it leaves out: the declared valid cache plus each excluded_trees entry that git tracks nothing under and ignores (absent allowed), asked in two git children for all entries, and the refused entries with why, none of which is left out. An empty mapping reads no git. Stdlib-only and Python 3.6-safe for the evidence writer. Raises without ending a process and writes nothing.
"""

# The evidence writer reaches this module through check_structure even under
# an interpreter older than the project's floor; keep pytest in its caller.
import collections
import ntpath
import os

import child_env
import config_loader
import git_tree

__all__ = [
    "LeftOut",
    "cache_path",
    "cache_shape",
    "left_out_trees",
    "shape_of_tree_path",
]

_CACHE_KEY = ("tests", "cache_dir")
_TREES_KEY = ("structure", "excluded_trees")
_TREES_NAME = "structure.excluded_trees"

# The directories a walk of a checkout leaves out, as absolute confined paths,
# and each declared tree a walk refused with the reason: an entry in *refused*
# leaves nothing out.
LeftOut = collections.namedtuple("LeftOut", ["dirs", "refused"])


def shape_of_tree_path(root, path, label):
    """Return the confined absolute directory the checkout-relative *path* names,
    or raise ValueError saying *label* is wrong.

    The one shape rule of tests.cache_dir and of every structure.excluded_trees
    entry: relative to the checkout, forward slashes, no empty, . or .. part,
    and every link on the way staying inside the checkout. A path that exists must
    be a directory. It reads no git.
    """
    if (
        not isinstance(path, str)
        or ntpath.isabs(path)
        or ntpath.splitdrive(path)[0]
        or "\\" in path
        or any(part in ("", ".", "..") for part in path.split("/"))
    ):
        raise ValueError(
            "%s must be a relative checkout path without empty, . or .. parts" % label
        )
    confined = git_tree.confined_path(root, path)
    if os.path.exists(confined) and not os.path.isdir(confined):
        raise ValueError("%s names a file, not a directory" % label)
    return confined


def _cache_parts(root, manifest):
    if manifest is None:
        manifest = config_loader.read(root)
    path = config_loader.resolve(
        manifest, config_loader.rows(_CACHE_KEY), config_loader.CONFIG_FILE
    )[_CACHE_KEY]
    return path, shape_of_tree_path(root, path, "tests.cache_dir")


def cache_shape(root, manifest=None):
    """Return the confined absolute tests.cache_dir without consulting git.

    The configured name is relative to the checkout, with no empty, . or ..
    component. Existing links must remain inside the checkout.
    """
    return _cache_parts(root, manifest)[1]


def _declared_cache(root, manifest):
    """The confined tests.cache_dir *manifest* declares, or None: only a
    declared one (the default names no folder to skip) and only one whose
    shape is valid, since check_H reports an invalid one and a walker must keep
    it visible."""
    tests = manifest.get("tests") if isinstance(manifest, dict) else None
    if not isinstance(tests, dict) or "cache_dir" not in tests:
        return None
    try:
        return cache_shape(root, manifest)
    except (config_loader.ConfigError, ValueError):  # noqa: DROP001 -- check_H reports the refusal; an invalid path stays visible to walkers
        return None


def _declared_trees(root, manifest):
    """({entry: confined directory} of the structure.excluded_trees entries
    whose shape and reason are sound, [(entry, why)] of the others). A key that
    is absent declares none and reads nothing else; one the loader refuses is
    one refusal of the whole key."""
    structure = manifest.get("structure") if isinstance(manifest, dict) else None
    if not isinstance(structure, dict) or "excluded_trees" not in structure:
        return {}, []
    try:
        declared = config_loader.resolve(
            manifest, config_loader.rows(_TREES_KEY), config_loader.CONFIG_FILE
        )[_TREES_KEY]
    except config_loader.ConfigError as exc:
        return {}, [(_TREES_NAME, str(exc))]
    shaped, refused = {}, []
    for entry in sorted(declared):
        reason = declared[entry]
        try:
            confined = shape_of_tree_path(root, entry, "the entry")
        except ValueError as exc:
            refused.append((entry, str(exc)))
            continue
        if not isinstance(reason, str) or not reason.strip():
            refused.append((entry, "its reason is blank or not a string"))
        elif confined == os.path.realpath(root):
            refused.append((entry, "it is the checkout itself"))
        else:
            shaped[entry] = confined
    return shaped, refused


def _judged_by_git(root, shaped):
    """({entry: confined directory} git lets a walk leave out, [(entry, why)] of
    the rest). An entry is accepted only when git tracks nothing at or under
    it and ignores it, asked as a directory so an absent one answers too: both
    the declared name and where its links lead are asked, in one git child for
    what is tracked and one for what is ignored, however many entries there
    are. Git unable to answer refuses every entry."""
    real = os.path.realpath(root)
    names = {
        entry: {entry, os.path.relpath(confined, real).replace(os.sep, "/")}
        for entry, confined in shaped.items()
    }
    asked = sorted(set().union(*names.values()))
    try:
        tracked = git_tree.tracked_at_or_under(root, asked)
        ignored = git_tree.ignored_among(root, [name + "/" for name in asked])
    except git_tree.NoGitError as exc:
        why = (
            "the checkout is not inside a git work tree, or git is not installed, "
            "so nothing shows the tree is untracked and ignored (%s)"
        ) % exc
        return {}, [(entry, why) for entry in sorted(shaped)]
    except git_tree.GitFailedError as exc:
        why = "git could not say whether the tree is tracked and ignored (%s)" % exc
        return {}, [(entry, why) for entry in sorted(shaped)]
    except child_env.ChildEnvError as exc:
        why = "no git child may start, so nothing shows the tree is ignored (%s)" % exc
        return {}, [(entry, why) for entry in sorted(shaped)]
    accepted, refused = {}, []
    for entry in sorted(shaped):
        if names[entry] & tracked:
            refused.append((entry, "git tracks a file at or under it"))
        elif not all(name + "/" in ignored for name in names[entry]):
            refused.append((entry, "git does not ignore it"))
        else:
            accepted[entry] = shaped[entry]
    return accepted, refused


def left_out_trees(root, manifest=None):
    """The one answer to which directories a walk of the checkout *root* leaves
    out: LeftOut(dirs, refused).

    dirs holds the absolute confined paths, sorted: the declared tests.cache_dir
    when its shape is valid, and every structure.excluded_trees entry that
    passed. An entry passes when its shape is the cache's, its reason is a
    non-blank string, git tracks nothing at or under it, and git ignores it.
    An absent path passes, since an ignored tree is absent in a fresh clone.
    refused holds (entry, why) for each entry that failed, and a refused entry
    leaves nothing out. An empty or absent mapping reads no git at all. A root
    with no manifest declares nothing; one that cannot be read raises, as it
    does for every other reader of it.
    """
    if manifest is None:
        try:
            manifest = config_loader.read(root)
        except config_loader.ConfigAbsent:  # noqa: DROP001 -- a root with no manifest declares nothing to leave out
            return LeftOut((), ())
    dirs = []
    cache = _declared_cache(root, manifest)
    if cache is not None:
        dirs.append(cache)
    shaped, refused = _declared_trees(root, manifest)
    if shaped:
        accepted, failed = _judged_by_git(root, shaped)
        dirs.extend(accepted.values())
        refused.extend(failed)
    return LeftOut(tuple(sorted(set(dirs))), tuple(refused))


def cache_path(root, manifest=None):
    """Return an absolute, confined, git-ignored tests.cache_dir or raise.

    Git must answer: an unavailable repository cannot prove a local write.
    Both the configured name and its resolved target must be safe to write.
    """
    path, resolved = _cache_parts(root, manifest)
    # Test both names: an internal symlink must not conceal tracked data.
    real_relative = os.path.relpath(resolved, os.path.realpath(root)).replace(
        os.sep, "/"
    )
    names = {path, real_relative}
    if git_tree.tracked(root, names):
        raise ValueError(
            "tests.cache_dir is tracked by git; choose an ignored directory"
        )
    if not all(git_tree.is_ignored(root, name + "/") for name in names):
        raise ValueError(
            "tests.cache_dir must be git-ignored; add it to .gitignore and its copier twin"
        )
    if any(
        candidate.startswith(name + "/")
        for candidate in git_tree.candidate_files(root)
        for name in names
    ):
        raise ValueError(
            "tests.cache_dir contains files git tracks; choose an ignored directory"
        )
    return resolved
