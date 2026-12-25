"""
title: Mirror-test scaffolding regressions
summary: The scaffold mirrors source modules, writes a failing test, and refuses overwrites and paths outside the unit-test tree.
"""

import runpy
import subprocess
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))

import config_loader  # noqa: E402
import new_test  # noqa: E402
from child_env import build_child_env  # noqa: E402
from exit_codes import ExitCode  # noqa: E402

pytestmark = pytest.mark.unit


def _source(root, path="src/backend/nested/widgets.py"):
    source = root / path
    source.parent.mkdir(parents=True, exist_ok=True)
    source.write_text('"""An example module."""\n', encoding="utf-8")
    return source


@pytest.mark.parametrize("module", ["widgets", "_private", "__init__"])
def test_scaffold_mirrors_a_source_module_and_fails_until_implemented(tmp_path, module):
    source = _source(tmp_path, "src/backend/nested/" + module + ".py")
    assert (
        new_test.main([str(source.relative_to(tmp_path))], root=tmp_path) == ExitCode.OK
    )
    target = tmp_path / "tests/unit/backend/nested" / ("test_" + module + ".py")
    namespace = runpy.run_path(str(target))
    with pytest.raises(pytest.fail.Exception, match="Implement"):
        namespace["test_behavior"]()
    assert "title:" in target.read_text(encoding="utf-8")
    assert "summary:" in target.read_text(encoding="utf-8")


def test_second_scaffold_refuses_and_leaves_the_tree_unchanged(tmp_path, capsys):
    source = _source(tmp_path)
    args = [str(source.relative_to(tmp_path))]
    assert new_test.main(args, root=tmp_path) == ExitCode.OK
    before = {p.relative_to(tmp_path): p.read_bytes() for p in tmp_path.rglob("*.py")}
    assert new_test.main(args, root=tmp_path) == ExitCode.USAGE
    assert "overwrite" in capsys.readouterr().err
    assert before == {
        p.relative_to(tmp_path): p.read_bytes() for p in tmp_path.rglob("*.py")
    }


def test_authored_test_is_never_overwritten(tmp_path):
    _source(tmp_path)
    target = tmp_path / "tests/unit/backend/nested/test_widgets.py"
    target.parent.mkdir(parents=True)
    target.write_bytes(b"authored test\n")
    assert (
        new_test.main(["src/backend/nested/widgets.py"], root=tmp_path)
        == ExitCode.USAGE
    )
    assert target.read_bytes() == b"authored test\n"


@pytest.mark.parametrize(
    "args",
    [
        [],
        ["src/backend/nested/widgets.py", "extra"],
        ["../escape.py"],
        ["src/backend/../escape.py"],
        ["src/backend/missing.py"],
        ["src/backend/widgets.txt"],
        ["src/backend/bad-name.py"],
        ["src/standalone.py"],
    ],
)
def test_invalid_sources_do_not_create_tests(tmp_path, args):
    _source(tmp_path)
    assert new_test.main(args, root=tmp_path) == ExitCode.USAGE
    assert not (tmp_path / "tests").exists()


def test_absolute_source_is_refused(tmp_path):
    source = _source(tmp_path)
    assert new_test.main([str(source)], root=tmp_path) == ExitCode.USAGE
    assert not (tmp_path / "tests").exists()


@pytest.mark.parametrize("site", ["source", "destination", "dangling"])
def test_links_cannot_escape_the_declared_trees(tmp_path, site):
    project = tmp_path / "project"
    outside = tmp_path / "outside"
    outside.mkdir()
    _source(project)
    if site == "source":
        _source(outside)
        (project / "src/backend/linked").symlink_to(outside / "src/backend/nested")
        source = "src/backend/linked/widgets.py"
    else:
        (project / "tests/unit/backend").mkdir(parents=True)
        target = project / "tests/unit/backend/nested"
        target.symlink_to(outside if site == "destination" else outside / "missing")
        source = "src/backend/nested/widgets.py"
    before = sorted(p.relative_to(outside) for p in outside.rglob("*"))
    assert new_test.main([source], root=project) == ExitCode.USAGE
    assert sorted(p.relative_to(outside) for p in outside.rglob("*")) == before


def test_help_writes_nothing(tmp_path, capsys):
    assert new_test.main(["--help"], root=tmp_path) == ExitCode.OK
    assert "src/<pkg>/<mod>.py" in capsys.readouterr().out
    assert not list(tmp_path.iterdir())


def test_write_failure_is_loud(tmp_path, monkeypatch, capsys):
    _source(tmp_path)

    def refuse_open(*args, **kwargs):
        raise PermissionError("fixture write denied")

    monkeypatch.setattr(new_test, "open", refuse_open, raising=False)
    assert (
        new_test.main(["src/backend/nested/widgets.py"], root=tmp_path)
        == ExitCode.FAILED
    )
    assert "fixture write denied" in capsys.readouterr().err


def _collect(root):
    key = ("tests", "child_timeout_seconds")
    timeout = config_loader.resolve(
        config_loader.read(str(_ROOT)),
        config_loader.rows(key),
        config_loader.CONFIG_FILE,
    )[key]
    return subprocess.run(
        [
            sys.executable,
            "-B",
            "-m",
            "pytest",
            "--collect-only",
            "-q",
            "-p",
            "no:cacheprovider",
            "tests",
        ],
        cwd=root,
        env=build_child_env(),
        capture_output=True,
        text=True,
        timeout=timeout,
    )


@pytest.mark.parametrize("module", ["contracts", "__init__", "_impl", "widgets"])
def test_duplicate_flat_module_is_refused_before_any_write(tmp_path, capsys, module):
    first = "src/backend/" + module + ".py"
    second = "src/backend/agent_surface/" + module + ".py"
    _source(tmp_path, first)
    _source(tmp_path, second)
    if module == "widgets":
        existing = tmp_path / "tests/unit/other/test_widgets.py"
        existing.parent.mkdir(parents=True)
        existing.write_text("def test_authored():\n    assert True\n")
    else:
        assert new_test.main([first], root=tmp_path) == ExitCode.OK
        existing = tmp_path / "tests/unit/backend" / ("test_" + module + ".py")
    before = sorted(p.relative_to(tmp_path) for p in tmp_path.rglob("*"))
    result = new_test.main([second], root=tmp_path)
    collected = _collect(tmp_path)
    assert collected.returncode == 0, collected.stdout + collected.stderr
    assert result == ExitCode.USAGE
    assert sorted(p.relative_to(tmp_path) for p in tmp_path.rglob("*")) == before
    message = capsys.readouterr().err
    assert str(existing.relative_to(tmp_path)) in message
    assert "distinct pytest import name" in message
    assert "rename" in message.rsplit(";", 1)[-1]


@pytest.mark.parametrize("packaged", ["first", "second", "both"])
def test_distinct_packaged_import_names_can_share_a_basename(tmp_path, packaged):
    for location, source in [
        ("first", "src/backend/contracts.py"),
        ("second", "src/backend/agent_surface/contracts.py"),
    ]:
        _source(tmp_path, source)
        if packaged in (location, "both"):
            parent = tmp_path / "tests/unit" / Path(source).parent.relative_to("src")
            parent.mkdir(parents=True, exist_ok=True)
            (parent / "__init__.py").touch()
        assert new_test.main([source], root=tmp_path) == ExitCode.OK
    collected = _collect(tmp_path)
    assert collected.returncode == 0, collected.stdout + collected.stderr
    assert "2 tests collected" in collected.stdout


def _pytest_options(root, text='testpaths = ["tests"]\n'):
    (root / "pyproject.toml").write_text(
        "[tool.pytest.ini_options]\n" + text, encoding="utf-8"
    )


@pytest.mark.parametrize("folder", ["tests/integration", "tests", "tests/unit/linked"])
@pytest.mark.parametrize("packaged", [False, True])
def test_collisions_follow_all_collection_roots_and_directory_links(
    tmp_path, capsys, folder, packaged
):
    _pytest_options(tmp_path)
    source = "src/backend/contracts.py"
    _source(tmp_path, source)
    parent = tmp_path / folder
    if folder.endswith("linked"):
        real = tmp_path / "authored"
        real.mkdir()
        parent.parent.mkdir(parents=True)
        parent.symlink_to(real, target_is_directory=True)
    else:
        parent.mkdir(parents=True, exist_ok=True)
    if packaged:
        (parent / "__init__.py").touch()
    existing = parent / "test_contracts.py"
    existing.write_text("def test_authored():\n    assert True\n")
    result = new_test.main([source], root=tmp_path)
    assert result == (ExitCode.OK if packaged else ExitCode.USAGE)
    if not packaged:
        assert existing.relative_to(tmp_path).as_posix() in capsys.readouterr().err
        assert not (tmp_path / "tests/unit/backend").exists()
    collected = _collect(tmp_path)
    assert collected.returncode == 0, collected.stdout + collected.stderr


@pytest.mark.parametrize(
    "folder,options",
    [
        (".old", 'testpaths = ["tests"]\n'),
        ("build", 'testpaths = ["tests"]\n'),
        ("node_modules", 'testpaths = ["tests"]\n'),
        ("skip_archived", 'testpaths = ["tests"]\nnorecursedirs = ["skip_*"]\n'),
    ],
)
def test_uncollected_tests_do_not_block_the_mirror(tmp_path, folder, options):
    _pytest_options(tmp_path, options)
    source = "src/backend/contracts.py"
    _source(tmp_path, source)
    parent = tmp_path / "tests/unit" / folder
    parent.mkdir(parents=True)
    (parent / "test_contracts.py").write_text("def test_archived():\n    assert True\n")
    assert new_test.main([source], root=tmp_path) == ExitCode.OK
    collected = _collect(tmp_path)
    assert collected.returncode == 0, collected.stdout + collected.stderr
    assert "1 test collected" in collected.stdout


@pytest.mark.parametrize("folder", ["build", "venv", "dist", "skip_tools"])
def test_uncollectable_mirror_is_refused_before_writing(tmp_path, capsys, folder):
    options = 'testpaths = ["tests"]\n'
    if folder == "skip_tools":
        options += 'norecursedirs = ["skip_*"]\n'
    _pytest_options(tmp_path, options)
    source = "src/backend/" + folder + "/thing.py"
    _source(tmp_path, source)
    assert new_test.main([source], root=tmp_path) == ExitCode.USAGE
    assert folder in capsys.readouterr().err
    assert not (tmp_path / "tests").exists()


def test_testpaths_define_collision_scope_and_must_include_the_mirror(tmp_path, capsys):
    _pytest_options(tmp_path, 'testpaths = ["tests/unit"]\n')
    source = "src/backend/contracts.py"
    _source(tmp_path, source)
    parent = tmp_path / "tests/integration"
    parent.mkdir(parents=True)
    (parent / "test_contracts.py").touch()
    assert new_test.main([source], root=tmp_path) == ExitCode.OK
    _pytest_options(tmp_path, 'testpaths = ["tests/integration"]\n')
    other = "src/backend/other.py"
    _source(tmp_path, other)
    assert new_test.main([other], root=tmp_path) == ExitCode.USAGE
    assert "testpaths" in capsys.readouterr().err
    assert not (tmp_path / "tests/unit/backend/test_other.py").exists()


def test_directory_link_loops_do_not_hide_other_collisions(tmp_path, capsys):
    _pytest_options(tmp_path)
    _source(tmp_path, "src/backend/contracts.py")
    parent = tmp_path / "tests/unit/other"
    parent.mkdir(parents=True)
    (parent / "loop").symlink_to(parent, target_is_directory=True)
    (parent / "test_contracts.py").touch()
    assert new_test.main(["src/backend/contracts.py"], root=tmp_path) == ExitCode.USAGE
    assert "test_contracts.py" in capsys.readouterr().err


def test_unreadable_collection_directory_is_a_named_refusal(
    tmp_path, monkeypatch, capsys
):
    _pytest_options(tmp_path)
    _source(tmp_path)
    (tmp_path / "tests").mkdir()

    def unreadable(top, *, followlinks, onerror):
        onerror(PermissionError(13, "fixture listing denied", str(top)))
        return iter(())

    monkeypatch.setattr(new_test.os, "walk", unreadable)
    assert (
        new_test.main(["src/backend/nested/widgets.py"], root=tmp_path)
        == ExitCode.USAGE
    )
    message = capsys.readouterr().err
    assert "tests" in message and "fixture listing denied" in message
    assert not (tmp_path / "tests/unit").exists()
