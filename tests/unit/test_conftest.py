"""
title: Unit — shared pytest session boundaries
kind: tests
layer: n/a
summary: Each corpus job receives the configured child timeout; either job timing out fails with its command and bound, and a cached corpus starts no child. Session basetemp fences Git discovery at its real parent, including worker paths and allowlisted children.
"""

import json
import os
import subprocess
from collections.abc import Callable
from pathlib import Path
from types import ModuleType, SimpleNamespace

import git_tree
import pytest
from child_env import build_child_env

pytestmark = pytest.mark.unit

_CONFTEST = Path(__file__).resolve().parents[1] / "conftest.py"


@pytest.fixture
def fixtures(pytestconfig):
    """The tests/conftest.py module pytest loaded, found by its file."""
    # `import conftest` names whichever conftest module registered last, and a
    # full run also loads tests/e2e/conftest.py, so the name is not this one.
    # Importing the file again would rerun its environment and scratch setup.
    for plugin in pytestconfig.pluginmanager.get_plugins():
        location = getattr(plugin, "__file__", None)
        if location and Path(location).resolve() == _CONFTEST:
            return plugin
    pytest.fail("pytest did not load %s as a plugin" % _CONFTEST)


@pytest.mark.parametrize("entry", ["file", "directory"])
@pytest.mark.parametrize("worker", [None, "popen-gw0", "popen-gw1"])
@pytest.mark.parametrize("linked", [False, True])
@pytest.mark.parametrize("prior", [None, "scratch", "empty-entry"])
def test_basetemp_outside_scratch_fences_git_discovery(
    fixtures: ModuleType,
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    entry: str,
    worker: str | None,
    *,
    linked: bool,
    prior: str | None,
) -> None:
    parent = tmp_path / "stray-parent"
    parent.mkdir()
    stray = parent / ".git"
    if entry == "file":
        stray.touch()
    else:
        stray.mkdir()
    scratch = parent / "sc"
    scratch.mkdir()
    basetemp = parent / "btA"
    if worker:
        basetemp /= worker
    basetemp.mkdir(parents=True)
    start = basetemp / "case"
    start.mkdir()
    supplied = basetemp
    if linked:
        alias = tmp_path / "linked-parent"
        alias.symlink_to(parent, target_is_directory=True)
        supplied = alias / basetemp.relative_to(parent)
    # The empty entry preserves Git's instruction not to resolve later
    # ceilings, so the session must append an already resolved path.
    existing = str(scratch) if prior else ""
    if prior == "empty-entry":
        existing += os.pathsep
    if prior:
        monkeypatch.setenv("GIT_CEILING_DIRECTORIES", existing)
        monkeypatch.setenv("KEEL_TEST_SCRATCH", str(scratch))
    else:
        monkeypatch.delenv("GIT_CEILING_DIRECTORIES", raising=False)
        monkeypatch.delenv("KEEL_TEST_SCRATCH", raising=False)
    monkeypatch.setattr(fixtures, "_SCRATCH", SimpleNamespace(path=str(scratch)))
    roots: list[str] = []
    monkeypatch.setattr(fixtures.isolation_guard, "add_root", roots.append)
    session = SimpleNamespace(
        config=SimpleNamespace(
            _tmp_path_factory=SimpleNamespace(getbasetemp=lambda: supplied)
        )
    )
    fixtures.pytest_sessionstart(session)
    env = build_child_env()
    repository_kind: Callable[[str, dict[str, str]], str] = git_tree.repository_kind
    key = ("tests", "child_timeout_seconds")
    timeout = fixtures.config_loader.resolve(
        fixtures.config_loader.read(fixtures._ROOT),
        fixtures.config_loader.rows(key),
        fixtures.config_loader.CONFIG_FILE,
    )[key]
    for path in (basetemp, start):
        assert repository_kind(str(path), env) == git_tree.NO_REPOSITORY
        result = subprocess.run(
            ["git", "rev-parse", "--show-toplevel"],
            cwd=path,
            env=env,
            capture_output=True,
            timeout=timeout,
        )
        assert result.returncode != 0 and not result.stdout
    expected = (existing + os.pathsep if existing else "") + str(
        basetemp.resolve().parent
    )
    assert env["GIT_CEILING_DIRECTORIES"] == expected
    fixtures.pytest_sessionstart(session)
    assert os.environ["GIT_CEILING_DIRECTORIES"] == expected
    assert roots == [str(supplied), str(supplied)]


def test_basetemp_directly_under_the_checkout_leaves_the_checkout_visible(
    fixtures: ModuleType, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    checkout = tmp_path / "checkout"
    folder = checkout / "scripts"
    folder.mkdir(parents=True)
    (checkout / "bt").mkdir()
    subprocess.run(
        ["git", "init", "-q", str(checkout)], env=build_child_env(), check=True
    )
    monkeypatch.setattr(fixtures, "_ROOT", str(checkout))
    monkeypatch.setattr(fixtures.isolation_guard, "add_root", lambda _path: None)
    monkeypatch.delenv("GIT_CEILING_DIRECTORIES", raising=False)
    factory = SimpleNamespace(getbasetemp=lambda: checkout / "bt")
    fixtures.pytest_sessionstart(
        SimpleNamespace(config=SimpleNamespace(_tmp_path_factory=factory))
    )
    found = subprocess.run(
        ["git", "rev-parse", "--show-toplevel"],
        cwd=folder,
        env=build_child_env(),
        capture_output=True,
        text=True,
        check=True,
    )
    assert Path(found.stdout.strip()).resolve() == checkout.resolve()


@pytest.mark.parametrize("bound", [1, 37])
@pytest.mark.parametrize("stop", [None, "build_corpus.py", "link_corpus.py"])
def test_corpus_children_have_configured_bounds(
    fixtures, tmp_path, monkeypatch, bound, stop
):
    config = tmp_path / "config" / "project.json"
    config.parent.mkdir()
    config.write_text(
        json.dumps({"tests": {"child_timeout_seconds": bound}}),
        encoding="utf-8",
    )
    monkeypatch.setattr(fixtures, "_ROOT", str(tmp_path))
    expected = bound
    calls = []

    def run(command, **kwargs):
        calls.append(Path(command[-1]).name)
        assert kwargs.get("timeout") == expected
        assert "env" in kwargs
        if calls[-1] == stop:
            raise subprocess.TimeoutExpired(command, expected)
        return SimpleNamespace(returncode=0, stdout="", stderr="")

    monkeypatch.setattr(subprocess, "run", run)
    if stop:
        with pytest.raises(pytest.fail.Exception) as caught:
            fixtures.real_corpus.__wrapped__()
        message = str(caught.value)
        assert stop in message and str(expected) in message
        assert "tests.child_timeout_seconds" in message
        assert "scripts/jobs/" in message
    else:
        assert fixtures.real_corpus.__wrapped__() == str(tmp_path / "wiki/corpus.json")
    assert calls == (
        ["build_corpus.py"]
        if stop == "build_corpus.py"
        else ["build_corpus.py", "link_corpus.py"]
    )


def test_missing_child_timeout_is_a_config_failure(
    fixtures, tmp_path, monkeypatch, capsys
):
    config = tmp_path / "config" / "project.json"
    config.parent.mkdir()
    config.write_text("{}", encoding="utf-8")
    monkeypatch.setattr(fixtures, "_ROOT", str(tmp_path))

    def unexpected(*args, **kwargs):
        pytest.fail("missing child timeout must fail before starting a child")

    monkeypatch.setattr(subprocess, "run", unexpected)
    with pytest.raises(fixtures.config_loader.NotSet):
        fixtures.real_corpus.__wrapped__()
    assert "tests.child_timeout_seconds" in capsys.readouterr().err


def test_cached_corpus_starts_no_child(fixtures, tmp_path, monkeypatch):
    path = tmp_path / "wiki" / "corpus.json"
    path.parent.mkdir()
    path.write_text('{"nodes": []}', encoding="utf-8")
    monkeypatch.setattr(fixtures, "_ROOT", str(tmp_path))

    def unexpected(*args, **kwargs):
        pytest.fail("a cached corpus must start no child")

    monkeypatch.setattr(subprocess, "run", unexpected)
    assert fixtures.real_corpus.__wrapped__() == str(path)
