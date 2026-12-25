"""
title: Unit — cache shape and git write authorization
summary: check_H and structural walks judge relative cache spelling and confinement without git. cache_path refuses tracked and unignored paths in a real repository, accepts an ignored directory, and fails closed without git; the loader declares the default.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))

import changed_cache  # noqa: E402
import check_structure as cs  # noqa: E402
import config_loader  # noqa: E402
from child_env import build_child_env  # noqa: E402

pytestmark = pytest.mark.unit


@pytest.fixture
def project(tmp_path, monkeypatch):
    root = tmp_path / "project"
    (root / "config").mkdir(parents=True)
    monkeypatch.setattr(cs, "ROOT", str(root))
    monkeypatch.setattr(cs, "errors", [])
    monkeypatch.setattr(cs, "warnings", [])
    monkeypatch.setattr(cs, "_CONFIG_READ", {})
    monkeypatch.setattr(cs, "_READ_REPORTED", set())

    def refuse_git(*_args):
        raise AssertionError("structural cache validation must not consult git")

    for name in ("is_ignored", "tracked", "candidate_files"):
        monkeypatch.setattr(cs.git_tree, name, refuse_git)
    return root


@pytest.mark.parametrize(
    "path",
    [
        "/absolute",
        "../outside",
        ".cache/../../outside",
        "C:/absolute",
        ".",
        "cache//loop",
        "cache/./loop",
        "cache/",
        "cache\\loop",
        "",
        None,
        1,
    ],
)
def test_structure_refuses_unsafe_cache_paths(project, path):
    (project / "config/project.json").write_text(
        json.dumps({"tests": {"cache_dir": path}})
    )
    cs.check_H()
    assert any("tests.cache_dir" in error for error in cs.errors), cs.errors


def test_structure_refuses_a_symlink_escape(project, tmp_path):
    (project / ".cache").symlink_to(tmp_path, target_is_directory=True)
    (project / "config/project.json").write_text(
        json.dumps({"tests": {"cache_dir": ".cache/loop"}})
    )
    cs.check_H()
    assert any("tests.cache_dir" in error for error in cs.errors), cs.errors


def test_structure_accepts_a_nested_cache_without_git(project):
    (project / "config/project.json").write_text(
        json.dumps({"tests": {"cache_dir": ".cache/loop"}})
    )
    cs.check_H()
    assert cs.errors == []


def test_a_cache_dir_that_names_a_file_is_refused_and_a_directory_is_not(project):
    """A path that already holds a regular file never held a cache (pytest writes
    nothing there), so the shape rule refuses it; an absent path and an existing
    directory are the two shapes that are accepted."""
    (project / ".cache").mkdir()
    (project / ".cache/file").write_text("not a directory\n")
    (project / ".cache/dir").mkdir()

    def manifest(path):
        return {"tests": {"cache_dir": path}}

    with pytest.raises(
        ValueError, match="tests.cache_dir names a file, not a directory"
    ):
        changed_cache.cache_shape(str(project), manifest(".cache/file"))
    absent = changed_cache.cache_shape(str(project), manifest(".cache/absent"))
    existing = changed_cache.cache_shape(str(project), manifest(".cache/dir"))
    assert absent.endswith(".cache/absent") and existing.endswith(".cache/dir")
    (project / "config/project.json").write_text(json.dumps(manifest(".cache/file")))
    cs.check_H()
    assert any("names a file, not a directory" in error for error in cs.errors), (
        cs.errors
    )


def test_cache_path_has_a_typed_default():
    key = ("tests", "cache_dir")
    rows = config_loader.rows(key)
    assert len(rows) == 1 and rows[0].type == "nonempty_str"
    assert (
        config_loader.resolve({}, rows, config_loader.CONFIG_FILE)[key]
        == ".pytest_cache"
    )


def _repo_with(root, ignore, tracked=()):
    """Make *root* a git work tree that ignores *ignore* and tracks *tracked*
    (added by force), so a walk's decision to leave a cache out is git's."""

    def git(*args):
        subprocess.run(
            ["git", *args],
            cwd=str(root),
            env=build_child_env(),
            check=True,
            capture_output=True,
        )

    git("init", "--quiet")
    (root / ".gitignore").write_text("".join(line + "\n" for line in ignore))
    for name in tracked:
        git("add", "--force", name)


# A cache is left out only when git ignores it and tracks nothing under it; a
# value naming anything else stays walked, so no gate passes over its files.
@pytest.mark.parametrize(
    ("path", "left_out"),
    [(".cache/loop", True), ("authored/loop", True), (".cache/tracked", False)],
)
def test_structural_walks_skip_only_the_validated_cache(project, path, left_out):
    (project / "config/project.json").write_text(
        json.dumps({"tests": {"cache_dir": path}})
    )
    for relative in (".cache/loop", ".cache/tracked", "authored/loop"):
        directory = project / relative
        directory.mkdir(parents=True)
        (directory / "README.md").write_text("generated or authored text\n")
    _repo_with(
        project,
        [".cache/loop/", "authored/loop/", ".cache/tracked/"],
        tracked=[".cache/tracked/README.md"],
    )
    for walker in (cs.walk, cs.sorted_walk):
        walked = {
            Path(found).relative_to(project).as_posix()
            for found, _, _ in walker(project)
        }
        for relative in (".cache/loop", ".cache/tracked", "authored/loop"):
            assert (relative not in walked) == (left_out and path == relative), walked


@pytest.mark.parametrize("path", ["src", "link"])
def test_a_walk_never_skips_a_tracked_directory_or_the_checkout(project, path):
    # The reported shapes: the cache names a tracked directory, or a link
    # that leads back to the checkout. Either left every file unjudged.
    (project / "src").mkdir()
    (project / "src/mod.py").write_text("x = 1\n")
    (project / "link").symlink_to(".", target_is_directory=True)
    (project / "config/project.json").write_text(
        json.dumps({"tests": {"cache_dir": path}})
    )
    _repo_with(project, [path + "/"], tracked=["src/mod.py"])
    for walker in (cs.walk, cs.sorted_walk):
        walked_dirs = {
            Path(found).relative_to(project).as_posix()
            for found, _, _ in walker(project)
        }
        assert "src" in walked_dirs, walked_dirs
    cs.check_H()
    assert any("tests.cache_dir" in error for error in cs.errors), cs.errors


def _walked(walker, root):
    return {Path(path).relative_to(root).as_posix() for path, _, _ in walker(root)}


def test_a_walk_of_another_tree_leaves_out_that_tree_s_cache(project, tmp_path):
    (project / "config/project.json").write_text(
        json.dumps({"tests": {"cache_dir": ".cache/loop"}})
    )
    other = tmp_path / "other"
    (other / "config").mkdir(parents=True)
    (other / "config/project.json").write_text(
        json.dumps({"tests": {"cache_dir": ".cache/other"}})
    )
    for relative in (".cache/loop", ".cache/other"):
        (other / relative).mkdir(parents=True)
        (other / relative / "README.md").write_text("cache\n")
    _repo_with(other, [".cache/other/"])
    for walker in (cs.walk, cs.sorted_walk):
        walked = _walked(walker, other)
        assert ".cache/other" not in walked, walked
        assert ".cache/loop" in walked, walked


def test_a_walk_of_a_tree_without_a_manifest_asks_git_nothing(
    project, tmp_path, monkeypatch
):
    (project / "config/project.json").write_text(
        json.dumps({"tests": {"cache_dir": ".cache/loop"}})
    )

    def refuse(*_args):
        raise AssertionError("a tree with no manifest declares no cache to confine")

    for name in ("is_ignored", "tracked", "candidate_files", "confined_path"):
        monkeypatch.setattr(cs.git_tree, name, refuse)
    other = tmp_path / "other"
    (other / ".cache/loop").mkdir(parents=True)
    assert ".cache/loop" in _walked(cs.walk, other)


def test_a_walk_of_a_subtree_keeps_the_checkout_s_cache(project):
    (project / "config/project.json").write_text(
        json.dumps({"tests": {"cache_dir": ".cache/loop"}})
    )
    (project / ".cache/loop").mkdir(parents=True)
    (project / ".cache/kept").mkdir(parents=True)
    _repo_with(project, [".cache/loop/"])
    walked = _walked(cs.walk, project / ".cache")
    assert "loop" not in walked and "kept" in walked, walked


@pytest.mark.parametrize("kind", ["tracked", "unignored", "holds-tracked", "ignored"])
def test_cache_write_authorization_asks_a_real_repository(tmp_path, kind):
    root = tmp_path / "project"
    (root / "config").mkdir(parents=True)
    (root / "config/project.json").write_text(
        json.dumps({"tests": {"cache_dir": "cache"}})
    )

    def git(*args):
        subprocess.run(
            ["git", *args],
            cwd=root,
            env=build_child_env(),
            check=True,
            capture_output=True,
        )

    git("init", "--quiet")
    if kind != "unignored":
        (root / ".gitignore").write_text("cache\n")
    if kind == "tracked":
        (root / "cache").write_text("tracked data\n")
        git("add", "--force", "cache")
    elif kind == "holds-tracked":
        (root / "cache").mkdir()
        (root / "cache/data").write_text("tracked data\n")
        git("add", "--force", "cache/data")
    if kind == "ignored":
        assert changed_cache.cache_path(str(root)) == str(root / "cache")
    else:
        with pytest.raises(ValueError, match="tracked|git-ignored|names a file"):
            changed_cache.cache_path(str(root))


def test_cache_write_authorization_fails_closed_without_git(tmp_path):
    with pytest.raises(cs.git_tree.NoGitError):
        changed_cache.cache_path(str(tmp_path), {"tests": {"cache_dir": "cache"}})


def test_structure_refuses_a_cache_that_links_to_the_checkout(project):
    (project / "loop").symlink_to(".", target_is_directory=True)
    (project / "config/project.json").write_text(
        json.dumps({"tests": {"cache_dir": "loop"}})
    )
    cs.check_H()
    assert any(
        "tests.cache_dir" in error and "checkout itself" in error for error in cs.errors
    ), cs.errors
