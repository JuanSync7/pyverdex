"""
title: Changed-tests cache and left-out trees — path shape and git refusals
summary: Resolves tests.cache_dir through config_loader. shape_of_tree_path is the one shape rule of that path and of every structure.excluded_trees entry (relative spelling, checkout confinement, a directory when present, no git); the cache also refuses to be the checkout itself or a link to it. cache_shape applies it for check_structure; cache_path also refuses tracked or unignored paths before changed_tests writes; left_out_trees is the one answer every walk of the source tree reads for the directories it leaves out: the declared cache and each excluded_trees entry that is a valid shape, that git tracks nothing under and ignores (absent allowed), asked in two git children for all of them, and the refused ones with why (the cache under CACHE_NAME), none of which is left out. Only confirmed repository absence exempts a cache from refusal; it gets no walk exemption beyond check_structure.IGNORE_DIRS and corpus_level.WALK_SKIP_DIRS. Missing git and other git failures refuse it. An optional on_unverified callback reports child-environment refusal separately for the gate, retaining shape refusals and leaving every unverified tree visible. An empty mapping reads no git. Stdlib-only and Python 3.6-safe for the evidence writer. Raises without ending a process and writes nothing.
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
    "CACHE_NAME",
    "LeftOut",
    "cache_path",
    "cache_shape",
    "left_out_trees",
    "shape_of_tree_path",
]

_CACHE_KEY = ("tests", "cache_dir")
_TREES_KEY = ("structure", "excluded_trees")
_TREES_NAME = "structure.excluded_trees"
_CACHE_NAME = "tests.cache_dir"

# The name under which left_out_trees reports a refused tests.cache_dir in
# LeftOut.refused, where an excluded_trees entry would show its own path.
CACHE_NAME = _CACHE_NAME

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
    confined = shape_of_tree_path(root, path, _CACHE_NAME)
    # A link that leads back to the checkout makes the whole tree "the cache".
    if confined == os.path.realpath(root):
        raise ValueError("%s resolves to the checkout itself" % _CACHE_NAME)
    return path, confined


def cache_shape(root, manifest=None):
    """Return the confined absolute tests.cache_dir without consulting git.

    The configured name is relative to the checkout, with no empty, . or ..
    component. Existing links must remain inside the checkout.
    """
    return _cache_parts(root, manifest)[1]


def _declared_cache(root, manifest):
    """(declared name, confined directory) of the tests.cache_dir *manifest*
    declares, or None: only a declared one (the default names no folder to
    skip) and only one whose shape is valid, since check_H reports an invalid
    one and a walker must keep it visible."""
    tests = manifest.get("tests") if isinstance(manifest, dict) else None
    if not isinstance(tests, dict) or "cache_dir" not in tests:
        return None
    try:
        return _cache_parts(root, manifest)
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


def _judged_by_git(root, shaped, *, on_unverified=None):
    """({entry: confined directory} git lets a walk leave out, [(entry, why)] of
    the rest). An entry is accepted only when git tracks nothing at or under
    it and ignores it, asked as a directory so an absent one answers too: both
    the declared name and where its links lead are asked, in one git child for
    what is tracked and one for what is ignored, however many entries there
    are. Git unable to answer refuses every entry. The third value is True only
    when the checkout is in no git work tree at all, so the caller can tell
    "no repository" from "git is unavailable or said no"."""
    real = os.path.realpath(root)
    names = {
        entry: {entry, os.path.relpath(confined, real).replace(os.sep, "/")}
        for entry, confined in shaped.items()
    }
    asked = sorted(set().union(*names.values()))
    try:
        tracked = git_tree.tracked_at_or_under(root, asked)
        ignored = git_tree.ignored_among(root, [name + "/" for name in asked])
    except git_tree.NoRepositoryError as exc:
        why = (
            "the checkout is not inside a git work tree, "
            "so nothing shows the tree is untracked and ignored (%s)"
        ) % exc
        return {}, [(entry, why) for entry in sorted(shaped)], True
    except (git_tree.NoGitError, git_tree.GitFailedError) as exc:
        why = (
            "git could not be run successfully to judge whether the tree is "
            "tracked and ignored (%s)"
        ) % exc
        return {}, [(entry, why) for entry in sorted(shaped)], False
    except child_env.ChildEnvError as exc:
        if on_unverified is not None:
            on_unverified(str(exc))
            return {}, [], False
        why = (
            "no git child may start; git could not be run to judge whether "
            "the tree is tracked and ignored (%s)"
        ) % exc
        return {}, [(entry, why) for entry in sorted(shaped)], False
    accepted, refused = {}, []
    for entry in sorted(shaped):
        if names[entry] & tracked:
            refused.append((entry, "git tracks a file at or under it"))
        elif not all(name + "/" in ignored for name in names[entry]):
            refused.append((entry, "git does not ignore it"))
        else:
            accepted[entry] = shaped[entry]
    return accepted, refused, False


def left_out_trees(root, manifest=None, *, on_unverified=None):
    """The one answer to which directories a walk of the checkout *root* leaves
    out: LeftOut(dirs, refused).

    dirs holds the absolute confined paths, sorted: the declared tests.cache_dir
    and every structure.excluded_trees entry that passed. Both get one
    judgement: the shape is valid and is not the checkout itself, git tracks
    nothing at or under it, and git ignores it (an entry also needs a
    non-blank reason). An absent path passes, since an ignored tree is absent
    in a fresh clone.
    refused holds (entry, why) for each one that failed, the cache under
    CACHE_NAME, and a refused one leaves nothing out. Only confirmed repository
    absence exempts the cache from refusal: nothing there can be tracked, and
    a render has no repository yet. It gets no walk exemption beyond
    the walkers' fixed name skips (check_structure.IGNORE_DIRS and
    corpus_level.WALK_SKIP_DIRS). Missing git and other git failures refuse it.
    An empty mapping and no declared cache read no git at all. A root
    with no manifest declares nothing; one that cannot be read raises, as it
    does for every other reader of it.
    When on_unverified is supplied, an environment refusal calls it with the
    child helper's safe message instead of adding git-state refusals. Shape
    refusals remain. A gate uses it to warn that git state is unverified;
    walkers keep the default refusal. Neither leaves an unverified tree out.
    """
    if manifest is None:
        try:
            manifest = config_loader.read(root)
        except config_loader.ConfigAbsent:  # noqa: DROP001 -- a root with no manifest declares nothing to leave out
            return LeftOut((), ())
    cache = _declared_cache(root, manifest)
    shaped, refused = _declared_trees(root, manifest)
    asked = dict(shaped)
    if cache is not None:
        asked[cache[0]] = cache[1]
    if not asked:
        return LeftOut((), tuple(refused))
    accepted, failed, no_git = _judged_by_git(root, asked, on_unverified=on_unverified)
    why_not = dict(failed)
    dirs = [accepted[entry] for entry in shaped if entry in accepted]
    refused.extend((entry, why_not[entry]) for entry in shaped if entry in why_not)
    if cache is not None and cache[0] in accepted:
        dirs.append(cache[1])
    elif cache is not None and not no_git and cache[0] in why_not:
        refused.append((CACHE_NAME, "%s: %s" % (cache[0], why_not[cache[0]])))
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
