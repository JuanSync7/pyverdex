"""
title: Unit — structure.excluded_trees, the one answer to which trees a walk leaves out
kind: tests
layer: n/a
summary: changed_cache.left_out_trees returns the confined absolute directories every walker leaves out (the cache and each accepted structure.excluded_trees entry) and, apart, the refusals. Every refusal is proved by name on a real repository: a bad shape, a blank or non-string reason, a tracked file under the path or the path itself, a tree git does not ignore, a symlink out of the checkout, and a checkout outside any work tree. The declared cache gets the same judgement (a tracked directory, an unignored one, the checkout itself or a link to it are refused, naming tests.cache_dir), except that confirmed repository absence refuses nothing and gives the cache no exemption beyond check_structure.IGNORE_DIRS and corpus_level.WALK_SKIP_DIRS. Both walkers list a file in a custom cache outside those fixed name skips. Missing git refuses the cache inside or outside a repository, and check_H names tests.cache_dir. An absent but ignored path is accepted, a refused entry leaves nothing out, and an empty mapping reads no git at all.
"""

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))
sys.path.insert(0, str(_ROOT / "tests"))

import changed_cache  # noqa: E402
import check_structure as cs  # noqa: E402
import corpus_level  # noqa: E402
import git_tree  # noqa: E402

from hermetic_git import git_env  # noqa: E402

pytestmark = pytest.mark.unit


def _git(root, *argv):
    subprocess.run(
        ["git", *argv],
        cwd=str(root),
        env=git_env(str(root)),
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


def _repo(tmp_path, monkeypatch, trees, ignore=("vendor/", "build/"), cache=None):
    """A real repository whose manifest declares *trees*, with *ignore* in .gitignore."""
    root = tmp_path / "proj"
    (root / "config").mkdir(parents=True)
    manifest = {"structure": {"excluded_trees": trees}}
    if cache is not None:
        manifest["tests"] = {"cache_dir": cache}
    (root / "config/project.json").write_text(json.dumps(manifest))
    (root / ".gitignore").write_text("".join(i + "\n" for i in ignore))
    for key, value in git_env(str(root)).items():
        monkeypatch.setenv(key, value)
    _git(root, "init", "-q")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "x")
    return root


def _left(root):
    return changed_cache.left_out_trees(str(root))


def _real(root, rel):
    return os.path.join(os.path.realpath(str(root)), rel)


def test_an_ignored_present_tree_is_left_out(tmp_path, monkeypatch):
    root = _repo(tmp_path, monkeypatch, {"vendor": "a vendored checkout"})
    (root / "vendor").mkdir()
    (root / "vendor/x.py").write_text("x = 1\n")
    got = _left(root)
    assert got.dirs == (_real(root, "vendor"),)
    assert got.refused == ()


def test_an_absent_ignored_tree_is_accepted(tmp_path, monkeypatch):
    # An ignored tree is absent in a fresh clone; refusing it would make the
    # same commit red there.
    root = _repo(tmp_path, monkeypatch, {"vendor": "a vendored checkout"})
    got = _left(root)
    assert got.dirs == (_real(root, "vendor"),)
    assert got.refused == ()


def test_a_nested_tree_and_two_entries_are_judged_in_one_answer(tmp_path, monkeypatch):
    root = _repo(
        tmp_path,
        monkeypatch,
        {"src/vendor": "r1", "build": "r2"},
        ignore=("src/vendor/", "build/"),
    )
    got = _left(root)
    assert got.dirs == tuple(sorted([_real(root, "src/vendor"), _real(root, "build")]))
    assert got.refused == ()


def test_the_cache_is_left_out_beside_the_entries(tmp_path, monkeypatch):
    root = _repo(
        tmp_path,
        monkeypatch,
        {"vendor": "r"},
        ignore=("vendor/", ".cache/"),
        cache=".cache",
    )
    assert set(_left(root).dirs) == {_real(root, "vendor"), _real(root, ".cache")}


@pytest.mark.parametrize(
    "entry",
    ["/abs", "../out", "a//b", "a/./b", "a/", ".", "a\\b", ""],
)
def test_a_bad_shape_is_refused_and_leaves_nothing_out(tmp_path, monkeypatch, entry):
    root = _repo(tmp_path, monkeypatch, {entry: "r", "vendor": "r"})
    got = _left(root)
    assert [name for name, _ in got.refused] == [entry]
    assert got.dirs == (_real(root, "vendor"),)


@pytest.mark.parametrize("reason", ["", "   ", None, 3, ["x"]])
def test_a_blank_or_non_string_reason_is_refused(tmp_path, monkeypatch, reason):
    root = _repo(tmp_path, monkeypatch, {"vendor": reason})
    got = _left(root)
    assert got.dirs == ()
    assert [name for name, _ in got.refused] == ["vendor"]
    assert "reason" in got.refused[0][1]


def test_a_tracked_file_under_the_tree_refuses_it(tmp_path, monkeypatch):
    root = _repo(tmp_path, monkeypatch, {"vendor": "r"})
    (root / "vendor").mkdir()
    (root / "vendor/kept.py").write_text("x = 1\n")
    _git(root, "add", "-f", "vendor/kept.py")
    got = _left(root)
    assert got.dirs == ()
    assert [name for name, _ in got.refused] == ["vendor"]
    assert "tracks" in got.refused[0][1]


def test_a_tracked_file_at_the_path_itself_refuses_it(tmp_path, monkeypatch):
    root = _repo(tmp_path, monkeypatch, {"vendor": "r"})
    (root / "vendor").write_text("a file\n")
    _git(root, "add", "-f", "vendor")
    assert _left(root).dirs == ()
    assert [n for n, _ in _left(root).refused] == ["vendor"]


def test_a_tree_git_does_not_ignore_is_refused(tmp_path, monkeypatch):
    root = _repo(tmp_path, monkeypatch, {"other": "r"})
    (root / "other").mkdir()
    got = _left(root)
    assert got.dirs == ()
    assert "ignore" in got.refused[0][1]


def test_a_symlink_out_of_the_checkout_is_refused(tmp_path, monkeypatch):
    root = _repo(tmp_path, monkeypatch, {"vendor": "r"})
    outside = tmp_path / "outside"
    outside.mkdir()
    os.symlink(str(outside), str(root / "vendor"))
    got = _left(root)
    assert got.dirs == ()
    assert [n for n, _ in got.refused] == ["vendor"]


def test_an_ignored_regular_file_is_refused_because_it_is_not_a_directory(
    tmp_path, monkeypatch
):
    root = _repo(tmp_path, monkeypatch, {"vendor": "r"}, ignore=("vendor",))
    (root / "vendor").write_text("a file\n")
    got = _left(root)
    assert got.dirs == ()
    assert [n for n, _ in got.refused] == ["vendor"]
    assert "names a file, not a directory" in got.refused[0][1]


def test_a_symlink_to_a_tracked_directory_is_refused(tmp_path, monkeypatch):
    root = _repo(tmp_path, monkeypatch, {"link": "r"}, ignore=("link",))
    (root / "real").mkdir()
    (root / "real/kept.py").write_text("x = 1\n")
    _git(root, "add", "-f", "real/kept.py")
    os.symlink(str(root / "real"), str(root / "link"))
    got = _left(root)
    assert got.dirs == ()
    assert [n for n, _ in got.refused] == ["link"]


def test_an_entry_under_a_symlinked_parent_is_refused(tmp_path, monkeypatch):
    root = _repo(tmp_path, monkeypatch, {"par/vendor": "r"})
    (root / "real/vendor").mkdir(parents=True)
    (root / "real/kept.py").write_text("x = 1\n")
    _git(root, "add", "-f", "real/kept.py")
    os.symlink(str(root / "real"), str(root / "par"))
    got = _left(root)
    assert got.dirs == ()
    assert [n for n, _ in got.refused] == ["par/vendor"]


def test_a_checkout_outside_any_work_tree_refuses_every_entry(tmp_path, monkeypatch):
    root = tmp_path / "bare"
    (root / "config").mkdir(parents=True)
    (root / "config/project.json").write_text(
        json.dumps({"structure": {"excluded_trees": {"a": "r", "b": "r"}}})
    )
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    got = _left(root)
    assert got.dirs == ()
    assert [n for n, _ in got.refused] == ["a", "b"]


def test_an_allowlist_that_cannot_be_built_refuses_every_entry(tmp_path, monkeypatch):
    root = _repo(tmp_path, monkeypatch, {"a": "r", "b": "r"}, ignore=("a/", "b/"))

    def refuse(*_a, **_k):
        raise changed_cache.child_env.ChildEnvError("no allowlist")

    monkeypatch.setattr(git_tree, "_run", refuse)
    got = _left(root)
    assert got.dirs == ()
    assert [n for n, _ in got.refused] == ["a", "b"]
    assert "no git child may start" in got.refused[0][1]
    warnings = []
    got = changed_cache.left_out_trees(str(root), on_unverified=warnings.append)
    assert got == changed_cache.LeftOut((), ())
    assert warnings == ["no allowlist"]


def test_a_non_object_declaration_is_one_refusal(tmp_path, monkeypatch):
    root = _repo(tmp_path, monkeypatch, [])
    manifest = {"structure": {"excluded_trees": ["vendor"]}}
    got = changed_cache.left_out_trees(str(root), manifest)
    assert got.dirs == ()
    assert [n for n, _ in got.refused] == ["structure.excluded_trees"]


def test_an_empty_mapping_reads_no_git_at_all(tmp_path, monkeypatch):
    root = tmp_path / "plain"
    (root / "config").mkdir(parents=True)
    (root / "config/project.json").write_text(
        json.dumps({"structure": {"excluded_trees": {}}})
    )

    def refuse(*_a, **_k):
        raise AssertionError("an empty mapping must not read git")

    monkeypatch.setattr(git_tree, "_run", refuse)
    assert _left(root) == changed_cache.LeftOut((), ())


def test_no_manifest_declares_nothing(tmp_path):
    assert changed_cache.left_out_trees(str(tmp_path)) == changed_cache.LeftOut((), ())


def test_one_call_runs_a_bounded_number_of_git_children(tmp_path, monkeypatch):
    root = _repo(
        tmp_path,
        monkeypatch,
        {"vendor": "r", "build": "r"},
        ignore=("vendor/", "build/"),
    )
    real = git_tree._run
    calls = []

    def counting(*args, **kwargs):
        calls.append(args[1])
        return real(*args, **kwargs)

    monkeypatch.setattr(git_tree, "_run", counting)
    _left(root)
    assert len(calls) <= 2, calls


# --- the cache gets the judgement an excluded entry gets ---------------------------


def _tracked_src(tmp_path, monkeypatch, cache, ignore=(".pytest_cache/",)):
    root = _repo(tmp_path, monkeypatch, {}, ignore=ignore, cache=cache)
    (root / "src").mkdir(exist_ok=True)
    (root / "src/mod.py").write_text("x = 1\n")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "src")
    return root


def test_a_cache_naming_a_tracked_directory_is_refused_and_not_left_out(
    tmp_path, monkeypatch
):
    root = _tracked_src(tmp_path, monkeypatch, "src")
    got = _left(root)
    assert got.dirs == ()
    assert [name for name, _ in got.refused] == [changed_cache.CACHE_NAME]
    assert "git tracks a file at or under it" in got.refused[0][1]


def test_a_cache_git_does_not_ignore_is_refused(tmp_path, monkeypatch):
    root = _repo(tmp_path, monkeypatch, {}, ignore=("other/",), cache="visible")
    got = _left(root)
    assert got.dirs == ()
    assert [name for name, _ in got.refused] == [changed_cache.CACHE_NAME]
    assert "git does not ignore it" in got.refused[0][1]


def test_a_cache_that_is_a_link_to_the_checkout_is_refused_by_its_shape(
    tmp_path, monkeypatch
):
    root = _repo(tmp_path, monkeypatch, {}, ignore=("loop",), cache="loop")
    (root / "loop").symlink_to(".", target_is_directory=True)
    with pytest.raises(ValueError, match="tests.cache_dir resolves to the checkout"):
        changed_cache.cache_shape(str(root))
    got = _left(root)
    assert got.dirs == ()
    assert got.refused == ()


def test_a_cache_that_is_a_link_to_a_tracked_directory_is_refused(
    tmp_path, monkeypatch
):
    root = _tracked_src(tmp_path, monkeypatch, "alias", ignore=("alias",))
    (root / "alias").symlink_to("src", target_is_directory=True)
    got = _left(root)
    assert got.dirs == ()
    assert [name for name, _ in got.refused] == [changed_cache.CACHE_NAME]


def test_a_cache_that_leaves_the_checkout_by_a_link_is_refused_by_its_shape(
    tmp_path, monkeypatch
):
    root = _repo(tmp_path, monkeypatch, {}, ignore=("up",), cache="up/loop")
    (root / "up").symlink_to(tmp_path, target_is_directory=True)
    with pytest.raises(ValueError):
        changed_cache.cache_shape(str(root))
    assert _left(root).dirs == ()


def test_an_ignored_cache_stays_left_out_present_or_absent(tmp_path, monkeypatch):
    root = _repo(tmp_path, monkeypatch, {}, ignore=(".cache/",), cache=".cache")
    assert _left(root) == changed_cache.LeftOut((_real(root, ".cache"),), ())
    (root / ".cache").mkdir()
    assert _left(root) == changed_cache.LeftOut((_real(root, ".cache"),), ())


@pytest.mark.parametrize(
    "cache, is_walked", [(".pytest_cache", False), ("custom-cache", True)]
)
def test_a_cache_in_no_work_tree_gets_only_the_fixed_name_skips(
    tmp_path, monkeypatch, cache, is_walked
):
    # A render has no repository yet: nothing there can be tracked, so no
    # error. Only the walkers' fixed name skips apply without git's word.
    root = tmp_path / "bare"
    (root / "config").mkdir(parents=True)
    (root / "config/project.json").write_text(
        json.dumps({"tests": {"cache_dir": cache}})
    )
    (root / cache).mkdir()
    (root / cache / "kept.md").write_text("# Kept\n")
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    assert _left(root) == changed_cache.LeftOut((), ())
    walked = {
        os.path.relpath(os.path.join(directory, name), root)
        for directory, _dirs, names in cs.walk(str(root))
        for name in names
    }
    assert (cache not in cs.IGNORE_DIRS) == is_walked
    assert (cache + "/kept.md" in walked) == is_walked
    markdown = corpus_level.walk_markdown(str(root), leave_out=_left(root).dirs)
    assert (cache not in corpus_level.WALK_SKIP_DIRS) == is_walked
    assert (cache + "/kept.md" in markdown) == is_walked


def test_a_missing_git_program_refuses_a_tracked_cache(tmp_path, monkeypatch):
    root = _tracked_src(tmp_path, monkeypatch, "src")
    no_tools = tmp_path / "no-tools"
    no_tools.mkdir()
    monkeypatch.setenv("PATH", str(no_tools))
    got = _left(root)
    assert got.dirs == ()
    assert [name for name, _ in got.refused] == [changed_cache.CACHE_NAME]
    assert "git could not be run" in got.refused[0][1]


def test_a_missing_git_program_outside_a_repository_still_refuses_the_cache(
    tmp_path, monkeypatch
):
    root = tmp_path / "bare"
    root.mkdir()
    no_tools = tmp_path / "no-tools"
    no_tools.mkdir()
    monkeypatch.setenv("PATH", str(no_tools))
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    got = changed_cache.left_out_trees(
        str(root), {"tests": {"cache_dir": "custom-cache"}}
    )
    assert got.dirs == ()
    assert [name for name, _ in got.refused] == [changed_cache.CACHE_NAME]
    assert "git could not be run" in got.refused[0][1]


def test_check_h_refuses_a_cache_when_git_cannot_run(tmp_path, monkeypatch):
    root = _tracked_src(tmp_path, monkeypatch, "src")
    no_tools = tmp_path / "no-tools"
    no_tools.mkdir()
    monkeypatch.setenv("PATH", str(no_tools))
    monkeypatch.setattr(cs, "ROOT", str(root))
    monkeypatch.setattr(cs, "errors", [])
    monkeypatch.setattr(cs, "warnings", [])
    monkeypatch.setattr(cs, "_CONFIG_READ", {})
    monkeypatch.setattr(cs, "_READ_REPORTED", set())
    cs.check_H()
    mine = [error for error in cs.errors if "tests.cache_dir" in error]
    assert len(mine) == 1, cs.errors
    assert "git could not be run" in mine[0]


def test_a_cache_sharing_an_entry_s_name_is_judged_once(tmp_path, monkeypatch):
    root = _repo(
        tmp_path, monkeypatch, {"vendor": "r"}, ignore=("vendor/",), cache="vendor"
    )
    assert _left(root) == changed_cache.LeftOut((_real(root, "vendor"),), ())


def test_an_allowlist_that_cannot_be_built_refuses_the_cache(tmp_path, monkeypatch):
    root = _repo(tmp_path, monkeypatch, {}, ignore=(".cache/",), cache=".cache")

    def refuse(*_a, **_k):
        raise changed_cache.child_env.ChildEnvError("no allowlist")

    monkeypatch.setattr(git_tree, "_run", refuse)
    got = _left(root)
    assert got.dirs == ()
    assert [name for name, _ in got.refused] == [changed_cache.CACHE_NAME]
