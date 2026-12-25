"""
title: Unit — git_tree (what git lists, shared by the gate runner and the evidence writer)
kind: tests
layer: n/a
summary: tree_snapshot lists every path git status reports under a work tree (modified and untracked) and never an ignored one, each joined to its index entries, working content and mode, and nested repository identity; HEAD's commit and branch distinguish clean tree identities, and changed_paths excludes identity keys; tracked answers which of the given paths git tracks, matching each name literally; in_head says whether HEAD's commit holds a path, still true after `rm` and `git rm --cached`, false with no commit, NoGitError with no repository; snapshot_digest is a stable sha256 over that snapshot and changes when one byte of a listed file changes; candidate_files lists the files a commit could carry (tracked, staged, and untracked but not ignored, a force-added ignored file included), sorted, staged_paths lists what the next commit adds or changes, sorted, a staged deletion left out, and reads the index GIT_INDEX_FILE names only when asked for git's repository context; and staged_blob gives the index copy of a path or None; outside a work tree each raises NoGitError, whose NoRepositoryError subclass distinguishes confirmed repository absence from a missing git program, and scripts/run_make_target.py re-exports the same class rather than defining a second one. The repository-failure contract is checked in the module header and the scripts roster; a template requires the twin too, while a generated project checks its own roster without the consumed twin. Runs real git in a tmp_path repository under the hermetic git environment. Every tracked path's lstat mode is recorded whatever its status: a clean file going 0644 to 0600, an executable bit under core.filemode=false and a mode change inside a clean gitlink each change the snapshot, snapshot_changes names the path once, changed_paths still lists only what git status lists, and a clean gitlink holds its nested repository's snapshot digest.
"""

import os
import subprocess
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))
sys.path.insert(0, str(_ROOT / "tests"))

import git_tree  # noqa: E402
import run_make_target as rmt  # noqa: E402

import hermetic_git  # noqa: E402

pytestmark = pytest.mark.unit


def test_read_only_argv_preserves_the_compatibility_prefix():
    assert git_tree.read_only_argv("unused", "status", filter_drivers=["probe"]) == [
        "git",
        "--no-optional-locks",
        "-c",
        "core.fsmonitor=false",
        "-c",
        "log.showSignature=false",
        "-c",
        "filter.probe.clean=",
        "-c",
        "filter.probe.smudge=",
        "-c",
        "filter.probe.process=",
        "-c",
        "filter.probe.required=false",
        "status",
    ]


def test_read_only_git_honours_global_excludes(repo, tmp_path, monkeypatch):
    excludes = tmp_path / "global-ignore"
    excludes.write_text("secret.local\n", encoding="utf-8")
    config = tmp_path / "global-config"
    config.write_text('[core]\n\texcludesFile = "%s"\n' % excludes, encoding="utf-8")
    monkeypatch.setenv("GIT_CONFIG_GLOBAL", str(config))
    (repo / "secret.local").write_text("private\n", encoding="utf-8")
    assert (
        git_tree.read_only_git(
            str(repo), "ls-files", "--others", "--exclude-standard", "-z"
        )
        == ""
    )


def test_read_only_git_preserves_path_bytes_and_carriage_returns(repo, monkeypatch):
    raw = b"path-\xff\r\n"

    def run(argv, **kwargs):
        assert not kwargs.get("universal_newlines"), "git paths must be read as bytes"
        return subprocess.CompletedProcess(argv, 0, raw, b"")

    monkeypatch.setattr(subprocess, "run", run)
    assert git_tree.read_only_git(
        str(repo), "ls-files", filter_drivers=[]
    ) == os.fsdecode(raw)


def test_filter_discovery_accepts_non_utf8_command_bytes(repo):
    with (repo / ".git" / "config").open("ab") as config:
        config.write(b'[filter "probe"]\n\tclean = command-\xff\n')
    assert git_tree.configured_filter_drivers(str(repo)) == ["probe"]


def test_repository_directory_returns_the_nearest_entry(repo):
    nested = repo / "nested"
    nested.mkdir()
    assert git_tree.repository_directory(str(nested)) == str(repo)
    (nested / ".git").write_text("gitdir: absent\n", encoding="utf-8")
    assert git_tree.repository_directory(str(nested)) == str(nested)


def test_public_read_only_git_returns_empty_log_for_a_new_file(repo):
    assert "read_only_git" in git_tree.__all__
    assert (
        git_tree.read_only_git(
            str(repo), "log", "-1", "--format=%as", "--", "never-committed.md"
        )
        == ""
    )


def test_public_read_only_git_refuses_a_failed_log(repo, monkeypatch):
    run = subprocess.run

    def failed_log(argv, **kwargs):
        if "log" in argv:
            return subprocess.CompletedProcess(argv, 128, "", "unreadable history")
        return run(argv, **kwargs)

    monkeypatch.setattr(subprocess, "run", failed_log)
    with pytest.raises(git_tree.GitFailedError, match="git exited 128"):
        git_tree.read_only_git(str(repo), "log", "-1", "--format=%as")


def test_public_read_only_git_accepts_no_filter_keys(repo):
    assert git_tree.configured_filter_drivers(str(repo)) == []
    assert git_tree.read_only_git(
        str(repo), "rev-parse", "--show-toplevel"
    ).strip() == str(repo)


def test_public_read_only_git_distinguishes_absence_from_failure(tmp_path, monkeypatch):
    for key, value in hermetic_git.git_env(tmp_path).items():
        monkeypatch.setenv(key, value)
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    assert git_tree.repository_directory(str(tmp_path)) is None
    with pytest.raises(git_tree.NoRepositoryError):
        git_tree.read_only_git(str(tmp_path), "ls-files")
    tools = tmp_path / "no-tools"
    tools.mkdir()
    monkeypatch.setenv("PATH", str(tools))
    with pytest.raises(git_tree.NoGitError):
        git_tree.read_only_git(str(tmp_path), "ls-files")


def _repository_contract_rows(root):
    """The module and roster rows this checkout must judge."""
    rows = [
        ("scripts/git_tree.py", "summary: "),
        ("scripts/README.md", "| `git_tree.py` |"),
    ]
    # Copier consumes the twin, but its absence in the template is a fault.
    if (root / "copier.yml").is_file() or (root / "scripts/README.md.jinja").is_file():
        rows.append(("scripts/README.md.jinja", "| `git_tree.py` |"))
    return rows


@pytest.mark.parametrize(
    ("path", "prefix"),
    _repository_contract_rows(_ROOT),
)
def test_git_tree_documents_one_complete_repository_failure_contract(path, prefix):
    descriptions = [
        line
        for line in (_ROOT / path).read_text(encoding="utf-8").splitlines()
        if line.startswith(prefix)
    ]
    assert len(descriptions) == 1, (path, descriptions)
    for name in (
        "NoGitError",
        "NoRepositoryError",
        "GitFailedError",
        "BareRepositoryError",
        "repository_kind",
        "confined_entry",
        "refuse_link",
        "tree_snapshot",
        "snapshot_digest",
        "working mode of every tracked path",
        "clean gitlink",
    ):
        assert name in descriptions[0], (path, name)


@pytest.mark.parametrize("template", [False, True])
@pytest.mark.parametrize("twin", [False, True])
def test_repository_contract_rows_cover_generated_and_template_trees(
    tmp_path, monkeypatch, template, twin
):
    (tmp_path / "scripts").mkdir()
    for path in ("scripts/git_tree.py", "scripts/README.md"):
        (tmp_path / path).write_text((_ROOT / path).read_text(encoding="utf-8"))
    if template:
        (tmp_path / "copier.yml").touch()
    if twin:
        (tmp_path / "scripts/README.md.jinja").write_text(
            (_ROOT / "scripts/README.md").read_text(encoding="utf-8")
        )
    monkeypatch.setattr(sys.modules[__name__], "_ROOT", tmp_path)
    rows = _repository_contract_rows(tmp_path)
    assert rows == [
        ("scripts/git_tree.py", "summary: "),
        ("scripts/README.md", "| `git_tree.py` |"),
    ] + ([("scripts/README.md.jinja", "| `git_tree.py` |")] if template or twin else [])
    for path, prefix in rows:
        if template and not twin and path.endswith(".jinja"):
            with pytest.raises(FileNotFoundError):
                test_git_tree_documents_one_complete_repository_failure_contract(
                    path, prefix
                )
        else:
            test_git_tree_documents_one_complete_repository_failure_contract(
                path, prefix
            )


@pytest.mark.parametrize(
    "spelling", ["dotdot", "parent", "target", "loop", "missing", "leave-return"]
)
def test_confined_path_refuses_escape(tmp_path, spelling):
    root = tmp_path / "project"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    sentinel = outside / "sentinel"
    sentinel.write_bytes(b"external sentinel\n")
    (root / "link").symlink_to(outside, target_is_directory=True)
    (root / "target").symlink_to(sentinel)
    (root / "loop").symlink_to("loop")
    paths = {
        "dotdot": "../outside/sentinel",
        "parent": "link/sentinel",
        "target": "target",
        "loop": "loop/file",
        "missing": "link/missing/new",
        "leave-return": "link/../project/file",
    }
    with pytest.raises(git_tree.PathEscape):
        git_tree.confined_path(str(root), paths[spelling])
    assert sentinel.read_bytes() == b"external sentinel\n"


@pytest.mark.parametrize(
    "spelling", ["actual/file", "link/file", "link/missing/new", "target", "."]
)
def test_confined_path_allows_internal_and_missing_targets(tmp_path, spelling):
    root = tmp_path / "project"
    (root / "actual").mkdir(parents=True)
    (root / "actual/file").write_bytes(b"inside\n")
    (root / "link").symlink_to("actual", target_is_directory=True)
    (root / "target").symlink_to("actual/file")
    path = root / spelling
    assert git_tree.confined_path(str(root), str(path)) == str(path.resolve())


def test_confined_path_allows_root_through_parent_link(tmp_path):
    real_parent = tmp_path / "real"
    root = real_parent / "project"
    root.mkdir(parents=True)
    (tmp_path / "alias").symlink_to(real_parent, target_is_directory=True)
    alias = tmp_path / "alias/project"
    assert git_tree.confined_path(str(alias), str(alias / "new")) == str(root / "new")


def test_confined_path_refuses_unreadable_parent(tmp_path, monkeypatch):
    root = tmp_path / "project"
    root.mkdir()
    blocked = root / "blocked"
    blocked.mkdir()
    sentinel = tmp_path / "sentinel"
    sentinel.write_bytes(b"external sentinel\n")
    original = git_tree.os.lstat

    def unreadable(path):
        if str(path) == str(blocked):
            raise PermissionError("unreadable parent")
        return original(path)

    monkeypatch.setattr(git_tree.os, "lstat", unreadable)
    with pytest.raises(git_tree.PathEscape, match="unreadable parent"):
        git_tree.confined_path(str(root), "blocked/new")
    assert sentinel.read_bytes() == b"external sentinel\n"


def test_confined_entry_keeps_the_leaf_lexical_and_resolves_its_parent(tmp_path):
    root = tmp_path / "project"
    (root / "actual").mkdir(parents=True)
    (root / "actual/file").write_bytes(b"inside\n")
    (root / "dirlink").symlink_to("actual", target_is_directory=True)
    (root / "alias").symlink_to("actual/file")
    got = git_tree.confined_entry(str(root), "dirlink/alias")
    assert got == str(root / "actual" / "alias")
    assert git_tree.confined_entry(str(root), "alias") == str(root / "alias")
    assert git_tree.confined_entry(str(root), str(root / "alias")) == str(
        root / "alias"
    )
    assert git_tree.confined_entry(str(root), "missing/new") == str(
        root / "missing/new"
    )


@pytest.mark.parametrize("spelling", [".", "..", "", "actual/.", "actual/..", "root"])
def test_confined_entry_refuses_the_boundary_and_a_leaf_that_names_no_entry(
    tmp_path, spelling
):
    root = tmp_path / "project"
    (root / "actual").mkdir(parents=True)
    path = str(root) if spelling == "root" else spelling
    with pytest.raises(git_tree.PathEscape):
        git_tree.confined_entry(str(root), path)


def test_confined_entry_refuses_a_parent_that_leaves_the_root(tmp_path):
    root = tmp_path / "project"
    root.mkdir()
    (tmp_path / "outside").mkdir()
    (root / "link").symlink_to(tmp_path / "outside", target_is_directory=True)
    with pytest.raises(git_tree.PathEscape):
        git_tree.confined_entry(str(root), "link/file")


@pytest.mark.parametrize("target", [".", "actual", "actual/file", "missing"])
def test_confined_entry_can_refuse_a_leaf_that_is_a_link(tmp_path, target):
    root = tmp_path / "project"
    (root / "actual").mkdir(parents=True)
    (root / "actual/file").write_bytes(b"inside\n")
    (root / "alias").symlink_to(target)
    with pytest.raises(git_tree.PathEscape, match="link"):
        git_tree.confined_entry(str(root), "alias", refuse_link=True)
    assert git_tree.confined_entry(str(root), "alias") == str(root / "alias")
    assert (root / "actual/file").read_bytes() == b"inside\n"


def _git(repo: Path, env: dict[str, str], *argv: str) -> None:
    subprocess.run(
        ["git", *argv], cwd=str(repo), env=env, check=True, capture_output=True
    )


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """A committed repository with one tracked file and an ignore rule; the
    hermetic git environment is exported, because git_tree's own git calls take
    their environment from child_env, which copies GIT_CONFIG_* from here."""
    work = tmp_path / "work"
    work.mkdir()
    env = hermetic_git.git_env(work)
    for key, value in hermetic_git.git_env_vars(work).items():
        monkeypatch.setenv(key, value)
    proj = tmp_path / "proj"
    proj.mkdir()
    (proj / "tracked.txt").write_text("one\n", encoding="utf-8")
    (proj / ".gitignore").write_text("ignored.txt\n", encoding="utf-8")
    _git(proj, env, "init", "-q")
    _git(proj, env, "add", "-A")
    _git(proj, env, "commit", "-q", "-m", "init")
    return proj


def test_snapshot_lists_untracked_and_modified_never_ignored(repo):
    (repo / "tracked.txt").write_text("two\n", encoding="utf-8")
    (repo / "new.txt").write_text("fresh\n", encoding="utf-8")
    (repo / "ignored.txt").write_text("hidden\n", encoding="utf-8")
    snap = git_tree.tree_snapshot(str(repo))
    assert git_tree.changed_paths(snap) == ["new.txt", "tracked.txt"], snap
    assert snap["tracked.txt"].startswith(" M|sha:"), snap
    assert snap["new.txt"].startswith("??|sha:"), snap

    first = git_tree.snapshot_digest(snap)
    assert first == git_tree.snapshot_digest(git_tree.tree_snapshot(str(repo)))
    assert first.startswith("sha256:") and len(first) == len("sha256:") + 64
    (repo / "new.txt").write_text("freSh\n", encoding="utf-8")
    assert git_tree.snapshot_digest(git_tree.tree_snapshot(str(repo))) != first


def test_snapshot_detects_index_blob_changes_with_the_same_status(repo, tmp_path):
    env = hermetic_git.git_env(tmp_path / "work")
    path = repo / "tracked.txt"
    path.write_text("staged first\n", encoding="utf-8")
    _git(repo, env, "add", "tracked.txt")
    path.write_text("working\n", encoding="utf-8")
    before = git_tree.tree_snapshot(str(repo))
    path.write_text("staged second\n", encoding="utf-8")
    _git(repo, env, "add", "tracked.txt")
    path.write_text("working\n", encoding="utf-8")
    after = git_tree.tree_snapshot(str(repo))
    assert before["tracked.txt"].startswith("MM|")
    assert after["tracked.txt"].startswith("MM|")
    assert after != before


def test_snapshot_detects_working_mode_changes_with_the_same_status(repo, tmp_path):
    env = hermetic_git.git_env(tmp_path / "work")
    _git(repo, env, "config", "core.filemode", "true")
    path = repo / "tracked.txt"
    path.write_text("dirty\n", encoding="utf-8")
    path.chmod(0o644)
    before = git_tree.tree_snapshot(str(repo))
    path.chmod(0o755)
    after = git_tree.tree_snapshot(str(repo))
    assert before["tracked.txt"].startswith(" M|")
    assert after["tracked.txt"].startswith(" M|")
    assert after != before


def test_snapshot_detects_edits_inside_an_untracked_repository(repo, tmp_path):
    env = hermetic_git.git_env(tmp_path / "work")
    nested = repo / "nested"
    nested.mkdir()
    _git(nested, env, "init", "-q")
    path = nested / "file.txt"
    path.write_text("one\n", encoding="utf-8")
    _git(nested, env, "add", "file.txt")
    _git(nested, env, "commit", "-qm", "nested")
    before = git_tree.tree_snapshot(str(repo))
    path.write_text("two\n", encoding="utf-8")
    assert git_tree.tree_snapshot(str(repo)) != before


def test_snapshot_detects_head_moves_on_a_clean_tree(repo, tmp_path):
    env = hermetic_git.git_env(tmp_path / "work")
    before = git_tree.tree_snapshot(str(repo))
    _git(repo, env, "commit", "--allow-empty", "-qm", "move HEAD")
    assert git_tree.tree_snapshot(str(repo)) != before


def test_snapshot_changes_names_a_head_move_without_control_characters(repo, tmp_path):
    env = hermetic_git.git_env(tmp_path / "work")
    before = git_tree.tree_snapshot(str(repo))
    _git(repo, env, "commit", "--allow-empty", "-qm", "move HEAD")
    changed = git_tree.snapshot_changes(before, git_tree.tree_snapshot(str(repo)))
    assert changed == ["(HEAD commit)"]
    assert all(ord(char) >= 32 for label in changed for char in label)


def test_snapshot_changes_names_paths_added_removed_and_modified():
    before = {"gone.txt": "old", "edit.txt": "old", "same.txt": "same"}
    after = {"new.txt": "new", "edit.txt": "new", "same.txt": "same"}
    assert git_tree.snapshot_changes(before, after) == [
        "edit.txt",
        "gone.txt",
        "new.txt",
    ]
    assert git_tree.snapshot_changes(before, before) == []


def test_snapshot_detects_a_branch_switch_at_the_same_commit(repo, tmp_path):
    env = hermetic_git.git_env(tmp_path / "work")
    before = git_tree.tree_snapshot(str(repo))
    commit = git_tree.head_commit(str(repo))
    _git(repo, env, "checkout", "-qb", "other")
    after = git_tree.tree_snapshot(str(repo))
    assert git_tree.head_commit(str(repo)) == commit
    assert after != before
    assert git_tree.changed_paths(after) == []
    assert git_tree.snapshot_changes(before, after) == ["(HEAD branch)"]


@pytest.mark.parametrize(
    ("path", "label", "args"),
    [
        ("HEAD", "(HEAD commit)", ("commit", "--allow-empty", "-qm", "move HEAD")),
        ("HEAD branch", "(HEAD branch)", ("checkout", "-qb", "other")),
    ],
)
def test_identity_labels_distinguish_tracked_paths(repo, tmp_path, path, label, args):
    env = hermetic_git.git_env(tmp_path / "work")
    tracked = repo / path
    tracked.write_text("one\n", encoding="utf-8")
    _git(repo, env, "add", "--", path)
    _git(repo, env, "commit", "-qm", "track identity-like path")
    before = git_tree.tree_snapshot(str(repo))
    tracked.write_text("two\n", encoding="utf-8")
    _git(repo, env, *args)
    after = git_tree.tree_snapshot(str(repo))
    assert git_tree.snapshot_changes(before, after) == [label, path]


@pytest.mark.parametrize("status", [b"", b"# branch.head main\0? new.txt\0"])
def test_snapshot_refuses_status_without_head_oid(repo, monkeypatch, status):
    def git(root, *args):
        if args[0] == "rev-parse":
            return str(repo).encode("utf-8") + b"\n"
        if args[0] == "status":
            return status
        return b""

    monkeypatch.setattr(git_tree, "_git", git)
    with pytest.raises(git_tree.GitFailedError, match="branch.oid"):
        git_tree.tree_snapshot(str(repo))


def test_an_unchanged_dirty_repository_has_equal_snapshots(repo):
    (repo / "tracked.txt").write_text("dirty\n", encoding="utf-8")
    before = git_tree.tree_snapshot(str(repo))
    assert git_tree.tree_snapshot(str(repo)) == before


def test_an_unborn_repository_has_a_stable_snapshot(repo, tmp_path):
    empty = tmp_path / "empty"
    empty.mkdir()
    _git(empty, hermetic_git.git_env(tmp_path / "work"), "init", "-q")
    before = git_tree.tree_snapshot(str(empty))
    assert before != {}
    assert "unborn" in before.values()
    assert git_tree.changed_paths(before) == []
    assert before != git_tree.tree_snapshot(str(repo))
    assert git_tree.tree_snapshot(str(empty)) == before
    assert git_tree.snapshot_digest(git_tree.tree_snapshot(str(empty))) == (
        git_tree.snapshot_digest(before)
    )
    _git(
        empty,
        hermetic_git.git_env(tmp_path / "work"),
        "commit",
        "--allow-empty",
        "-qm",
        "first commit",
    )
    assert git_tree.tree_snapshot(str(empty)) != before


def test_a_clean_tree_has_no_changed_paths_and_a_stable_digest(repo):
    """A clean tree retains its identity without reporting changed paths."""
    before = git_tree.tree_snapshot(str(repo))
    assert git_tree.changed_paths(before) == []
    assert git_tree.snapshot_digest(git_tree.tree_snapshot(str(repo))) == (
        git_tree.snapshot_digest(before)
    )


def test_no_git_raises_NoGitError(tmp_path, monkeypatch):
    # GIT_CEILING_DIRECTORIES keeps git from finding a repository above tmp_path.
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    lone = tmp_path / "lone"
    lone.mkdir()
    with pytest.raises(git_tree.NoGitError):
        git_tree.tree_snapshot(str(lone))
    assert rmt.NoGitError is git_tree.NoGitError
    assert rmt.tree_snapshot is git_tree.tree_snapshot


def test_git_runs_with_the_allowlisted_environment(repo, monkeypatch):
    """Every git call goes through child_env.build_child_env, looked up on the
    module at call time, so the gate runner's existing patches still reach it."""
    seen = []
    real = git_tree.child_env.build_child_env

    def spy(**kw):
        seen.append(kw)
        return real(**kw)

    monkeypatch.setattr(git_tree.child_env, "build_child_env", spy)
    git_tree.tree_snapshot(str(repo))
    assert seen, "tree_snapshot ran git without build_child_env"


def test_is_ignored_tells_an_ignored_path_from_a_listed_one(repo):
    """check-ignore's exit 1 is an answer (not ignored), never an error; a path
    that does not exist yet is judged by the rules alone."""
    assert git_tree.is_ignored(str(repo), "ignored.txt") is True
    assert git_tree.is_ignored(str(repo), "not-yet-there.txt") is False
    # A tracked file is never ignored, whatever a pattern says.
    (repo / ".gitignore").write_text("ignored.txt\ntracked.txt\n", encoding="utf-8")
    assert git_tree.is_ignored(str(repo), "tracked.txt") is False


def test_hook_path_is_where_git_would_run_the_hook_from(repo, tmp_path):
    """A linked worktree runs the main checkout's hooks, and core.hooksPath
    moves both; a relative one is read from the work tree."""
    env = hermetic_git.git_env(tmp_path / "work")
    linked = tmp_path / "linked"
    _git(repo, env, "worktree", "add", "-q", str(linked))
    main = str((repo / ".git/hooks/pre-commit").resolve())
    assert git_tree.hook_path(str(repo), "pre-commit") == main
    assert git_tree.hook_path(str(linked), "pre-commit") == main
    _git(repo, env, "config", "core.hooksPath", "shared")
    for tree in (repo, linked):
        moved = str(tree.resolve() / "shared/pre-commit")
        assert git_tree.hook_path(str(tree), "pre-commit") == moved


def test_is_ignored_outside_a_work_tree_raises_NoGitError(tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    lone = tmp_path / "lone"
    lone.mkdir()
    with pytest.raises(git_tree.NoGitError):
        git_tree.is_ignored(str(lone), "x.json")


def test_candidate_files_lists_tracked_staged_and_unignored_untracked_only(
    repo, tmp_path, monkeypatch
):
    """What a commit could carry: tracked, staged and untracked-but-not-ignored
    files, sorted; an ignored file only once it is force-added."""
    env = hermetic_git.git_env(tmp_path / "work")
    (repo / "staged.txt").write_text("s\n", encoding="utf-8")
    _git(repo, env, "add", "staged.txt")
    (repo / "loose.txt").write_text("l\n", encoding="utf-8")
    (repo / "ignored.txt").write_text("i\n", encoding="utf-8")
    (repo / "sub").mkdir()
    (repo / "sub" / "deep.txt").write_text("d\n", encoding="utf-8")
    got = git_tree.candidate_files(str(repo))
    assert got == [
        ".gitignore",
        "loose.txt",
        "staged.txt",
        "sub/deep.txt",
        "tracked.txt",
    ], got
    _git(repo, env, "add", "-f", "ignored.txt")
    assert "ignored.txt" in git_tree.candidate_files(str(repo))
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    lone = tmp_path / "lone"
    lone.mkdir()
    with pytest.raises(git_tree.NoGitError):
        git_tree.candidate_files(str(lone))


def test_staged_paths_lists_what_the_index_stages_deletions_left_out(
    repo, tmp_path, monkeypatch
):
    """What the next commit adds or changes, sorted: an unstaged edit and an
    untracked file are not listed, a staged deletion is not either, and with
    repo_context the index GIT_INDEX_FILE names is the one read."""
    env = hermetic_git.git_env(tmp_path / "work")
    assert git_tree.staged_paths(str(repo)) == []
    (repo / "b.txt").write_text("b\n", encoding="utf-8")
    (repo / "a.txt").write_text("a\n", encoding="utf-8")
    (repo / "loose.txt").write_text("l\n", encoding="utf-8")
    _git(repo, env, "add", "b.txt", "a.txt")
    (repo / "tracked.txt").write_text("edited, not staged\n", encoding="utf-8")
    assert git_tree.staged_paths(str(repo)) == ["a.txt", "b.txt"]
    _git(repo, env, "commit", "-q", "-m", "two")
    _git(repo, env, "rm", "-q", "a.txt")
    assert git_tree.staged_paths(str(repo)) == []

    other = repo / ".git" / "other-index"
    other_env = dict(env, GIT_INDEX_FILE=str(other))
    _git(repo, other_env, "read-tree", "HEAD")
    _git(repo, other_env, "add", "tracked.txt")
    monkeypatch.setenv("GIT_INDEX_FILE", str(other))
    assert git_tree.staged_paths(str(repo)) == [], "the default index, no context"
    assert git_tree.staged_paths(str(repo), repo_context=True) == ["tracked.txt"]

    monkeypatch.delenv("GIT_INDEX_FILE")
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path.parent))
    lone = tmp_path / "lone"
    lone.mkdir()
    with pytest.raises(git_tree.NoGitError):
        git_tree.staged_paths(str(lone))


def test_staged_blob_is_the_index_copy_or_none(repo, tmp_path):
    """The bytes a commit would carry for a path, which can differ from the
    work-tree copy; None for a path the index does not hold."""
    env = hermetic_git.git_env(tmp_path / "work")
    (repo / "tracked.txt").write_text("edited after staging\n", encoding="utf-8")
    assert git_tree.staged_blob(str(repo), "tracked.txt") == b"one\n"
    (repo / "new.txt").write_text("new\n", encoding="utf-8")
    assert git_tree.staged_blob(str(repo), "new.txt") is None
    _git(repo, env, "add", "new.txt")
    (repo / "new.txt").unlink()
    assert git_tree.staged_blob(str(repo), "new.txt") == b"new\n"
    assert git_tree.staged_blob(str(repo), "never-there.txt") is None
    # A directory and a glob name only themselves, never the files they match.
    (repo / "sub").mkdir()
    (repo / "sub" / "deep.txt").write_text("d\n", encoding="utf-8")
    _git(repo, env, "add", "sub/deep.txt")
    assert git_tree.staged_blob(str(repo), "sub") is None
    assert git_tree.staged_blob(str(repo), "*.txt") is None
    assert git_tree.staged_blob(str(repo), "sub/deep.txt") == b"d\n"
    # A symlink's blob is its target's path, which is no file's content.
    (repo / "link.txt").symlink_to("tracked.txt")
    _git(repo, env, "add", "link.txt")
    assert git_tree.staged_blob(str(repo), "link.txt") is None


def test_head_commit_is_the_sha_or_none(repo, tmp_path):
    sha = git_tree.head_commit(str(repo))
    assert sha is not None and len(sha) == 40, sha
    assert all(c in "0123456789abcdef" for c in sha), sha
    empty = tmp_path / "empty"
    empty.mkdir()
    _git(empty, hermetic_git.git_env(tmp_path / "work"), "init", "-q")
    assert git_tree.head_commit(str(empty)) is None


def _forget_head_commit(repo):
    """Delete the loose object HEAD's commit lives in: the ref stays and its
    commit is unreadable, the state in which `rev-parse --verify -q` exits 1,
    silently, as it does for no commit at all. Built in the test's own tmp tree."""
    sha = subprocess.run(
        ["git", "rev-parse", "HEAD"],
        cwd=str(repo),
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    os.remove(str(repo / ".git" / "objects" / sha[:2] / sha[2:]))


def test_head_commit_of_an_unreadable_object_store_is_GitFailedError(repo, tmp_path):
    """`rev-parse --verify -q` exits 1, silently, for a HEAD that names no
    commit and for an object store git cannot read alike, so only a HEAD that
    provably names a ref which does not exist is unborn. Here the ref exists and
    its objects are gone: the commit is unknown, not absent."""
    _forget_head_commit(repo)
    with pytest.raises(git_tree.GitFailedError) as caught:
        git_tree.head_commit(str(repo))
    assert not isinstance(caught.value, git_tree.NoGitError)


def test_head_commit_of_a_detached_head_it_cannot_read_is_GitFailedError(
    repo, tmp_path
):
    """A detached HEAD names no ref, so it cannot be an unborn branch."""
    (repo / ".git" / "HEAD").write_text("%s\n" % ("0" * 40), encoding="utf-8")
    with pytest.raises(git_tree.GitFailedError):
        git_tree.head_commit(str(repo))


def test_head_commit_of_an_unborn_branch_with_other_branches_is_none(repo, tmp_path):
    """Unborn is a HEAD that names a ref that does not exist, whatever other
    refs hold."""
    env = hermetic_git.git_env(tmp_path / "work")
    _git(repo, env, "symbolic-ref", "HEAD", "refs/heads/not-yet")
    assert git_tree.head_commit(str(repo)) is None


def test_in_head_names_what_the_head_commit_holds(repo, tmp_path):
    """A committed path is in HEAD after `rm` and after `git rm --cached`; a
    staged new path, an absent one and a `*` pattern are not; a repository
    with no commit holds nothing, and no repository is NoGitError."""
    env = hermetic_git.git_env(tmp_path / "work")
    (repo / "new.txt").write_text("fresh\n", encoding="utf-8")
    _git(repo, env, "add", "new.txt")
    assert git_tree.in_head(str(repo), "tracked.txt") is True
    assert git_tree.in_head(str(repo), "new.txt") is False
    assert git_tree.in_head(str(repo), "gone.txt") is False
    assert git_tree.in_head(str(repo), "*.txt") is False
    (repo / "tracked.txt").unlink()
    _git(repo, env, "rm", "-q", "--cached", "tracked.txt")
    assert git_tree.in_head(str(repo), "tracked.txt") is True
    empty = tmp_path / "empty"
    empty.mkdir()
    _git(empty, env, "init", "-q")
    assert git_tree.in_head(str(empty), "x.txt") is False
    lone = tmp_path / "lone"
    lone.mkdir()
    with pytest.raises(git_tree.NoGitError):
        git_tree.in_head(str(lone), "x.txt")


def test_log_commits_lists_what_the_log_options_reach(repo, tmp_path):
    """The commits `git log <options>` walks, so a scan over a range can tell
    it walked none; an option git refuses is git failing, never zero."""
    env = hermetic_git.git_env(tmp_path / "work")
    first = git_tree.head_commit(str(repo))
    (repo / "tracked.txt").write_text("two\n", encoding="utf-8")
    _git(repo, env, "commit", "-q", "-am", "second")
    second = git_tree.head_commit(str(repo))
    assert git_tree.log_commits(str(repo), ["--all"]) == [second, first]
    assert git_tree.log_commits(str(repo), ["--max-count=1"]) == [second]
    assert git_tree.log_commits(str(repo), ["--max-count=0"]) == []
    assert git_tree.log_commits(str(repo), ["--author=nobody-wrote-this"]) == []
    # An option that asks for patches or another format still yields commits.
    assert git_tree.log_commits(str(repo), ["--all", "-p"]) == [second, first]
    with pytest.raises(git_tree.GitFailedError):
        git_tree.log_commits(str(repo), ["--no-such-option"])
    empty = tmp_path / "empty"
    empty.mkdir()
    _git(empty, env, "init", "-q")
    assert git_tree.log_commits(str(empty), ["--all"]) == []


def test_through_symlink_judges_a_path_by_where_it_resolves(tmp_path):
    root = tmp_path / "proj"
    outside = tmp_path / "outside"
    (root / "out" / "deep").mkdir(parents=True)
    outside.mkdir()
    (root / "out" / "file.json").write_text("{}", encoding="utf-8")
    plain = ["out", "out/deep", "out/file.json", "out/absent.json", "absent/a/b"]
    assert git_tree.through_symlink(str(root), plain) == []

    (root / "linked").symlink_to(outside, target_is_directory=True)
    (root / "out" / "leaf.json").symlink_to(outside / "leaf.json")
    (root / "out" / "inside.json").symlink_to("file.json")
    paths = plain + [
        "linked",
        "linked/x/matrix.json",
        "out/leaf.json",
        "out/inside.json",
    ]
    # A dangling link and a link that stays inside the project are both links:
    # the question is whether the path is the file it names, not where it lands.
    assert git_tree.through_symlink(str(root), paths) == [
        "linked",
        "linked/x/matrix.json",
        "out/leaf.json",
        "out/inside.json",
    ]

    # The project root itself may be reached through a link; only what lies
    # below it is judged.
    alias = tmp_path / "alias"
    alias.symlink_to(root, target_is_directory=True)
    assert git_tree.through_symlink(str(alias), plain) == []
    assert git_tree.through_symlink(str(alias), ["linked/x"]) == ["linked/x"]


def test_run_evals_reads_the_one_symlink_check():
    import run_evals

    assert not hasattr(run_evals, "_through_symlink")
    assert "through_symlink" in git_tree.__all__


# --- three answers: git is not installed, no repository, git failed -----------


def test_confirmed_repository_absence_is_distinct_from_missing_git(
    tmp_path, monkeypatch
):
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    root = tmp_path / "no-repository"
    root.mkdir()
    with pytest.raises(git_tree.NoGitError) as absent:
        git_tree.tracked_at_or_under(str(root), ["src"])
    assert isinstance(absent.value, git_tree.NoRepositoryError)
    assert "NoRepositoryError" in git_tree.__all__

    no_tools = tmp_path / "no-tools"
    no_tools.mkdir()
    monkeypatch.setenv("PATH", str(no_tools))
    with pytest.raises(git_tree.NoGitError) as missing:
        git_tree.tracked_at_or_under(str(root), ["src"])
    assert not isinstance(missing.value, git_tree.NoRepositoryError)


def _empty_head(repo):
    """A repository whose HEAD names nothing git can read."""
    (repo / ".git" / "HEAD").write_text("garbage\n", encoding="utf-8")


def _missing_gitdir(repo):
    """A work tree whose `.git` file names a git directory that is not there."""
    import shutil

    shutil.rmtree(str(repo / ".git"))
    (repo / ".git").write_text("gitdir: %s\n" % (repo / "gone"), encoding="utf-8")


_BREAKS = {"head-is-garbage": _empty_head, "gitdir-is-missing": _missing_gitdir}
_ASKS = {
    "tree_snapshot": lambda root: git_tree.tree_snapshot(root),
    "is_ignored": lambda root: git_tree.is_ignored(root, "ignored.txt"),
    "head_commit": lambda root: git_tree.head_commit(root),
    "candidate_files": lambda root: git_tree.candidate_files(root),
    "staged_blob": lambda root: git_tree.staged_blob(root, "tracked.txt"),
    "log_commits": lambda root: git_tree.log_commits(root, ["--all"]),
}


def test_a_git_that_is_not_installed_is_NoGitError(repo, tmp_path, monkeypatch):
    """git_tree hands git the allowlisted environment, PATH included, so a PATH
    that holds no git is the spawn failing: the first of the two "no git"
    answers, even inside a repository."""
    bare = tmp_path / "no-tools"
    bare.mkdir()
    monkeypatch.setenv("PATH", str(bare))
    for name in (
        "tree_snapshot",
        "is_ignored",
        "candidate_files",
        "staged_blob",
        "log_commits",
    ):
        with pytest.raises(git_tree.NoGitError) as caught:
            _ASKS[name](str(repo))
        assert "not installed" in str(caught.value), name
    assert git_tree.head_commit(str(repo)) is None


@pytest.mark.parametrize("ask", sorted(_ASKS))
@pytest.mark.parametrize("broken", sorted(_BREAKS))
def test_a_git_that_ran_and_failed_is_GitFailedError_never_NoGitError(
    repo, tmp_path, monkeypatch, broken, ask
):
    """A repository git cannot read is unknown, not absent. git exits 128 for
    this and for "not a git repository" alike, so the status cannot tell them
    apart: the `.git` entry on disk does."""
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    _BREAKS[broken](repo)
    with pytest.raises(git_tree.GitFailedError) as caught:
        _ASKS[ask](str(repo))
    exc = caught.value
    assert isinstance(exc.returncode, int) and exc.returncode != 0, exc.returncode
    assert exc.stderr.strip(), "git's own complaint is missing"
    assert "git exited %d" % exc.returncode in str(exc) and exc.stderr in str(exc)
    assert len(exc.stderr) <= git_tree.STDERR_MAX
    assert not isinstance(exc, git_tree.NoGitError)
    assert not issubclass(git_tree.GitFailedError, git_tree.NoGitError)
    assert not issubclass(git_tree.NoGitError, git_tree.GitFailedError)


def test_a_git_that_cannot_be_started_for_another_reason_is_GitFailedError(
    repo, tmp_path, monkeypatch
):
    """A git binary the process may not execute is not "not installed"."""
    tools = tmp_path / "tools"
    tools.mkdir()
    (tools / "git").write_text("#!/bin/sh\nexit 0\n", encoding="utf-8")
    (tools / "git").chmod(0o644)
    monkeypatch.setenv("PATH", str(tools))
    with pytest.raises(git_tree.GitFailedError) as caught:
        git_tree.tree_snapshot(str(repo))
    assert caught.value.returncode is None
    assert "could not be started" in str(caught.value)


def test_inside_a_repository_stops_where_git_stops(repo, tmp_path, monkeypatch):
    """The walk answers "is there a repository git would look for here": it
    climbs to a `.git` entry and stops below a directory
    GIT_CEILING_DIRECTORIES names, as git's own discovery does."""
    monkeypatch.delenv("GIT_CEILING_DIRECTORIES", raising=False)
    deep = repo / "a" / "b"
    deep.mkdir(parents=True)
    assert git_tree.inside_a_repository(str(repo)) is True
    assert git_tree.inside_a_repository(str(deep)) is True
    # The ceiling is the repository's own directory: git, started in a/b, looks
    # in a/b and a and never climbs into the directory that holds .git.
    assert (
        git_tree.inside_a_repository(str(deep), {"GIT_CEILING_DIRECTORIES": str(repo)})
        is False
    )
    with_ceiling = {"GIT_CEILING_DIRECTORIES": "%s:%s" % (tmp_path / "x", repo)}
    assert git_tree.inside_a_repository(str(deep), with_ceiling) is False
    # A ceiling is never the start directory itself, and one above the
    # repository hides nothing.
    assert (
        git_tree.inside_a_repository(str(repo), {"GIT_CEILING_DIRECTORIES": str(repo)})
        is True
    )
    assert (
        git_tree.inside_a_repository(
            str(deep), {"GIT_CEILING_DIRECTORIES": str(tmp_path)}
        )
        is True
    )
    # The default environment is the one git is given: the allowlisted one.
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(repo))
    assert git_tree.inside_a_repository(str(deep)) is False
    lone = tmp_path / "lone"
    lone.mkdir()
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    assert git_tree.inside_a_repository(str(lone)) is False


def test_inside_a_repository_does_not_cross_a_filesystem(repo, monkeypatch):
    """git does not look for a repository on another filesystem than the one it
    started on, so a `.git` above a mount point is not this directory's."""
    monkeypatch.delenv("GIT_CEILING_DIRECTORIES", raising=False)
    deep = repo / "a"
    deep.mkdir()
    real_stat = git_tree.os.stat
    start = real_stat(str(deep)).st_dev

    class Other:
        st_dev = start + 1

    def stat(path, *args, **kwargs):
        if str(path) == str(repo):
            return Other()
        return real_stat(path, *args, **kwargs)

    monkeypatch.setattr(git_tree.os, "stat", stat)
    assert git_tree.inside_a_repository(str(deep), {}) is False
    # Told to cross filesystems, git would find it, so the walk must too.
    crossing = {"GIT_DISCOVERY_ACROSS_FILESYSTEM": "1"}
    assert git_tree.inside_a_repository(str(deep), crossing) is True


def _bare(tmp_path):
    bare = tmp_path / "bare.git"
    bare.mkdir()
    (tmp_path / "work").mkdir(exist_ok=True)
    _git(bare, hermetic_git.git_env(tmp_path / "work"), "init", "-q", "--bare")
    return bare


def test_repository_kind_tells_a_work_tree_a_bare_repository_and_none(
    repo, tmp_path, monkeypatch
):
    """A bare repository has no `.git` entry (HEAD, objects and refs sit at its
    root), so the walk for one reads it as no repository; git is asked, and
    answers three ways."""
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    bare = _bare(tmp_path)
    lone = tmp_path / "lone"
    lone.mkdir()
    assert git_tree.repository_kind(str(repo)) == git_tree.WORK_TREE
    assert git_tree.repository_kind(str(bare)) == git_tree.BARE
    assert git_tree.repository_kind(str(lone)) == git_tree.NO_REPOSITORY
    # A bare repository is a repository: a failure inside it is git failing.
    assert git_tree.inside_a_repository(str(bare)) is True
    assert git_tree.inside_a_repository(str(lone)) is False


def test_a_bare_repository_is_GitFailedError_never_NoGitError(tmp_path, monkeypatch):
    monkeypatch.setenv("GIT_CEILING_DIRECTORIES", str(tmp_path))
    bare = _bare(tmp_path)
    with pytest.raises(git_tree.GitFailedError) as caught:
        git_tree.candidate_files(str(bare))
    assert not isinstance(caught.value, git_tree.NoGitError)


@pytest.mark.parametrize("status", [0, 128])
def test_repository_kind_checks_a_nested_bare_root_before_its_ancestor(
    tmp_path, monkeypatch, status
):
    (tmp_path / ".git").mkdir()
    bare = tmp_path / "nested.git"
    bare.mkdir()
    (bare / "HEAD").write_text("ref: refs/heads/main\n", encoding="utf-8")
    (bare / "objects").mkdir()
    (bare / "refs").mkdir()
    monkeypatch.setattr(
        git_tree,
        "_run",
        lambda *a, **k: subprocess.CompletedProcess(
            [],
            status,
            b"true\n" if status == 0 else b"",
            b"bad config" if status else b"",
        ),
    )
    if status:
        with pytest.raises(git_tree.GitFailedError):
            git_tree.repository_kind(str(bare), {})
    else:
        assert git_tree.repository_kind(str(bare), {}) == git_tree.BARE
    (bare / ".git").mkdir()
    assert git_tree.repository_kind(str(bare), {}) == git_tree.WORK_TREE


def test_the_gate_runner_re_exports_both_git_errors():
    assert rmt.GitFailedError is git_tree.GitFailedError
    for name in ("GitFailedError", "NoGitError", "inside_a_repository"):
        assert name in git_tree.__all__, name


def test_tracked_names_only_the_given_paths_git_tracks(repo, tmp_path):
    """An untracked, an ignored, an absent and a git-internal path are not
    tracked, and a pathspec character in a name is matched literally, so `*.txt`
    does not stand for tracked.txt."""
    (repo / "new.txt").write_text("fresh\n", encoding="utf-8")
    (repo / "ignored.txt").write_text("hidden\n", encoding="utf-8")
    asked = ["tracked.txt", "new.txt", "ignored.txt", ".git/config", "gone.txt"]
    assert git_tree.tracked(str(repo), asked + ["*.txt"]) == {"tracked.txt"}
    assert git_tree.tracked(str(repo), []) == set()
    lone = tmp_path / "lone"
    lone.mkdir()
    with pytest.raises(git_tree.NoGitError):
        git_tree.tracked(str(lone), ["x.txt"])


def test_tracked_at_or_under_matches_a_file_or_anything_below_a_directory(
    repo, tmp_path
):
    """The path itself tracked, or any tracked file below it, counts; a prefix
    that is only a name prefix (`tracked` against tracked.txt), an untracked,
    an absent path and a pathspec character do not."""
    (repo / "dir").mkdir()
    (repo / "dir/kept.py").write_text("x = 1\n", encoding="utf-8")
    subprocess.run(
        ["git", "add", "dir/kept.py"],
        cwd=str(repo),
        check=True,
        env=hermetic_git.git_env(str(repo)),
    )
    asked = ["dir", "tracked.txt", "tracked", "gone", "*", "dir/kept.py"]
    assert git_tree.tracked_at_or_under(str(repo), asked) == {
        "dir",
        "tracked.txt",
        "dir/kept.py",
    }
    assert git_tree.tracked_at_or_under(str(repo), []) == set()
    lone = tmp_path / "lone2"
    lone.mkdir()
    with pytest.raises(git_tree.NoGitError):
        git_tree.tracked_at_or_under(str(lone), ["x"])


def test_ignored_among_asks_once_and_reads_a_name_with_a_slash_as_a_directory(
    repo, tmp_path
):
    (repo / ".gitignore").write_text("vendor/\nout.txt\n", encoding="utf-8")
    asked = ["vendor/", "out.txt", "tracked.txt", "other/"]
    # `vendor` without the slash is not a directory to git while it is absent.
    assert git_tree.ignored_among(str(repo), asked) == {"vendor/", "out.txt"}
    assert git_tree.ignored_among(str(repo), ["vendor"]) == set()
    assert git_tree.ignored_among(str(repo), []) == set()
    lone = tmp_path / "lone3"
    lone.mkdir()
    with pytest.raises(git_tree.NoGitError):
        git_tree.ignored_among(str(lone), ["x/"])


# --- KEEL-TREEMODE-1: a mode change of a path git calls clean -------------------


def test_a_clean_tracked_file_losing_its_group_bits_is_a_changed_snapshot(repo):
    """0644 -> 0600 is no change git status can name, so the gate runner's
    unchanged-tree check read it as none."""
    path = repo / "tracked.txt"
    path.chmod(0o644)
    before = git_tree.tree_snapshot(str(repo))
    path.chmod(0o600)
    after = git_tree.tree_snapshot(str(repo))
    assert git_tree.changed_paths(after) == [], "git lists nothing here"
    assert after != before
    assert git_tree.snapshot_changes(before, after) == ["tracked.txt"]
    assert git_tree.snapshot_digest(after) != git_tree.snapshot_digest(before)


def test_the_executable_bit_is_seen_when_git_is_told_to_ignore_it(repo, tmp_path):
    env = hermetic_git.git_env(tmp_path / "work")
    _git(repo, env, "config", "core.filemode", "false")
    path = repo / "tracked.txt"
    path.chmod(0o644)
    before = git_tree.tree_snapshot(str(repo))
    path.chmod(0o755)
    after = git_tree.tree_snapshot(str(repo))
    assert git_tree.changed_paths(after) == []
    assert git_tree.snapshot_changes(before, after) == ["tracked.txt"]


def test_every_tracked_path_carries_its_mode_whatever_its_status(repo):
    """Clean, modified and deleted tracked paths are all recorded; a listed
    path's name is not repeated in the changed list."""
    (repo / "other.txt").write_text("x\n", encoding="utf-8")
    env = hermetic_git.git_env(repo.parent / "work")
    _git(repo, env, "add", "other.txt")
    _git(repo, env, "commit", "-q", "-m", "two")
    before = git_tree.tree_snapshot(str(repo))
    (repo / "tracked.txt").write_text("edited\n", encoding="utf-8")
    (repo / "tracked.txt").chmod(0o600)
    (repo / "other.txt").unlink()
    after = git_tree.tree_snapshot(str(repo))
    assert git_tree.snapshot_changes(before, after) == ["other.txt", "tracked.txt"]
    assert git_tree.changed_paths(after) == ["other.txt", "tracked.txt"]


def test_a_clean_tree_has_the_same_snapshot_twice_with_modes_recorded(repo):
    first = git_tree.tree_snapshot(str(repo))
    assert git_tree.tree_snapshot(str(repo)) == first
    assert git_tree.snapshot_changes(first, first) == []
    assert any("tracked.txt" in key for key in first if key.startswith("\0")), first


def _with_clean_submodule(repo, tmp_path):
    """A gitlink at sub/ whose own repository is clean and committed."""
    env = hermetic_git.git_env(tmp_path / "work")
    sub = repo / "sub"
    sub.mkdir()
    _git(sub, env, "init", "-q")
    (sub / "inner.txt").write_text("inner\n", encoding="utf-8")
    _git(sub, env, "add", "-A")
    _git(sub, env, "commit", "-q", "-m", "inner")
    _git(repo, env, "add", "sub")
    _git(repo, env, "commit", "-q", "-m", "link")
    return sub, env


def test_a_clean_submodule_contributes_its_own_head_and_tree(repo, tmp_path):
    sub, _env = _with_clean_submodule(repo, tmp_path)
    snap = git_tree.tree_snapshot(str(repo))
    assert git_tree.changed_paths(snap) == [], snap
    assert any(
        key.startswith("\0") and key.endswith("sub") and "repo:sha256:" in value
        for key, value in snap.items()
    ), snap


def test_a_mode_change_inside_a_clean_submodule_is_a_changed_snapshot(repo, tmp_path):
    sub, _env = _with_clean_submodule(repo, tmp_path)
    (sub / "inner.txt").chmod(0o644)
    before = git_tree.tree_snapshot(str(repo))
    (sub / "inner.txt").chmod(0o600)
    after = git_tree.tree_snapshot(str(repo))
    assert git_tree.changed_paths(after) == []
    assert git_tree.snapshot_changes(before, after) == ["sub"]


def test_a_new_commit_inside_a_clean_submodule_is_a_changed_snapshot(repo, tmp_path):
    sub, env = _with_clean_submodule(repo, tmp_path)
    before = git_tree.tree_snapshot(str(repo))
    _git(sub, env, "commit", "--allow-empty", "-q", "-m", "move")
    after = git_tree.tree_snapshot(str(repo))
    assert after != before
    assert "sub" in git_tree.snapshot_changes(before, after)


@pytest.mark.parametrize("suffix", [b" ", b"\t", b"\n", b"\xff"])
def test_snapshot_preserves_repository_root_bytes(repo: Path, suffix: bytes) -> None:
    renamed = Path(os.fsdecode(os.fsencode(repo) + suffix))
    repo.rename(renamed)
    repo.mkdir()
    _git(repo, git_tree.child_env.build_child_env(), "init", "-q")
    (renamed / "only-in-target").write_text("target")
    (repo / "only-in-sibling").write_text("sibling")
    snapshot = git_tree.tree_snapshot(str(renamed))
    assert git_tree.changed_paths(snapshot) == ["only-in-target"]
