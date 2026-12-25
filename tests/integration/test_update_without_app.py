"""
title: Integration — declare_no_app settles a project the update gave a composition root it deleted
kind: tests
layer: n/a
summary: scripts/jobs/declare_no_app.py run as copier's `after` migration runs it, in a real git project whose HEAD is the commit before the update. When HEAD's config/project.json had no `layers.app` and the working tree's names a path the project does not have, the job sets it null, declares the smoke test's marker empty and skips the run target, names that on stderr, and a second run changes no byte (the fixed point check_V's rerun_proof names). A project that declared `layers.app` itself, one that still has its composition root and one whose manifest is mid-conflict are left untouched, and a project outside git exits 2. A smoke test the running Python cannot parse is named with the edit to make by hand, never a traceback.
"""

import json
import shlex
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import hermetic_git

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))

from child_env import build_child_env  # noqa: E402

pytestmark = pytest.mark.integration

_JOB = _ROOT / "scripts" / "jobs" / "declare_no_app.py"
_APP = {"language": "python", "path": "src/app", "module": "app"}
_MAKEFILE = (
    "run: ## [local] Run it\n\t$(PY) scripts/run_app.py\n"
    "smoke: ## [local] Smoke\n\t$(PY) -m pytest -m smoke\n"
)
_SMOKE = "import pytest\n\npytestmark = pytest.mark.smoke\n"


def _manifest(app):
    layers = {"backend": {"path": "src/backend"}}
    if app is not None:
        layers["app"] = app
    return {
        "make_targets": {
            "effect_proof_skip": {"new": "needs DEST"},
            "empty_test_selections": {},
        },
        "layers": layers,
    }


def _write(path, text):
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture
def project(tmp_path):
    """(root, env, run): a committed project without layers.app or src/app,
    whose working tree then gains layers.app as an update's merge leaves it."""
    work = tmp_path / "gitwork"
    work.mkdir()
    git_env = hermetic_git.git_env(work)
    root = tmp_path / "project"
    _write(root / "Makefile", _MAKEFILE)
    _write(root / "tests" / "smoke" / "test_app_runs.py", _SMOKE)
    _write(
        root / "config" / "project.json",
        json.dumps(_manifest(None), indent=2) + "\n",
    )
    for argv in (
        ["init", "-q", "-b", "main"],
        ["add", "-A"],
        ["commit", "-qm", "generated before layers.app"],
    ):
        r = subprocess.run(
            ["git"] + argv, cwd=str(root), env=git_env, capture_output=True, text=True
        )
        assert r.returncode == 0, r.stderr
    _write(
        root / "config" / "project.json",
        json.dumps(_manifest(_APP), indent=2) + "\n",
    )
    env = build_child_env(
        extra=dict(
            hermetic_git.git_env_vars(work), GIT_CEILING_DIRECTORIES=str(tmp_path)
        )
    )

    def run(*argv):
        return subprocess.run(
            [sys.executable, str(_JOB), *argv],
            cwd=str(root),
            env=env,
            capture_output=True,
            text=True,
        )

    return root, env, run


def _read(root):
    return (root / "config" / "project.json").read_text(encoding="utf-8")


def test_settles_an_introduced_root_and_reaches_a_fixed_point(project):
    root, _, run = project
    r = run()
    assert r.returncode == 0, r.stdout + r.stderr
    assert "src/app is absent" in r.stderr, r.stderr
    settled = json.loads(_read(root))
    assert settled["layers"]["app"] is None
    assert list(settled["make_targets"]["empty_test_selections"]) == ["smoke"]
    assert sorted(settled["make_targets"]["effect_proof_skip"]) == ["new", "run"]
    once = _read(root)
    r = run()
    assert r.returncode == 0 and r.stderr == "", r.stdout + r.stderr
    assert _read(root) == once


def test_nested_project_reads_its_own_head_manifest(tmp_path):
    import importlib.util

    import config_loader

    env = build_child_env(extra=hermetic_git.git_env_vars(tmp_path))
    timeout_key = ("tests", "child_timeout_seconds")
    timeout = config_loader.resolve(
        config_loader.read(str(_ROOT)),
        config_loader.rows(timeout_key),
        config_loader.CONFIG_FILE,
    )[timeout_key]
    nested = tmp_path / "nested"
    _write(tmp_path / "config/project.json", json.dumps(_manifest(_APP)))
    _write(nested / "config/project.json", json.dumps(_manifest(None)))
    for args in (
        ["init", "-q", "-b", "main"],
        ["add", "-A"],
        ["commit", "-qm", "nested project"],
    ):
        subprocess.run(
            ["git"] + args,
            cwd=tmp_path,
            env=env,
            check=True,
            capture_output=True,
            timeout=timeout,
        )
    spec = importlib.util.spec_from_file_location("declare_nested", _JOB)
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    assert module.head_manifest(str(nested)) == _manifest(None)


def test_a_root_the_project_declared_itself_is_left_to_check_h(project):
    root, env, run = project
    for argv in (["add", "-A"], ["commit", "-qm", "declared layers.app"]):
        subprocess.run(["git"] + argv, cwd=str(root), env=env, check=True)
    before = _read(root)
    r = run()
    assert r.returncode == 0 and r.stderr == "", r.stdout + r.stderr
    assert _read(root) == before


@pytest.mark.parametrize(
    "smoke",
    [
        _SMOKE + "type = = 3\n",
        _SMOKE + "x = '\0'\n",
        "<<<<<<< before updating\n" + _SMOKE + "=======\n>>>>>>> after updating\n",
        b"\xff\n",
    ],
    ids=["syntax", "nul", "conflict", "undecodable"],
)
def test_a_smoke_test_this_python_cannot_parse_is_named_not_a_traceback(project, smoke):
    """Its syntax may be newer than the interpreter copier runs under, so the
    job names the file and the edit to make by hand, and changes nothing."""
    root, _, run = project
    raw = smoke if isinstance(smoke, bytes) else smoke.encode("utf-8")
    (root / "tests" / "smoke" / "test_app_runs.py").write_bytes(raw)
    before = _read(root)
    r = run()
    assert r.returncode == 1, r.stdout + r.stderr
    assert len(r.stderr.splitlines()) == 1, r.stderr
    assert "tests/smoke/test_app_runs.py" in r.stderr
    assert "make_targets.empty_test_selections" in r.stderr and "'run'" in r.stderr
    assert _read(root) == before


def test_a_present_root_or_a_conflicted_manifest_is_untouched(project):
    root, _, run = project
    (root / "src" / "app").mkdir(parents=True)
    before = _read(root)
    r = run()
    assert r.returncode == 0 and r.stderr == "", r.stdout + r.stderr
    assert _read(root) == before
    (root / "src" / "app").rmdir()
    # Built, not written out: a literal marker in this file reads as an
    # unresolved conflict to test_update_leaves_no_conflicts.
    conflicted = "<" * 7 + " before updating\n" + before
    _write(root / "config" / "project.json", conflicted)
    r = run()
    assert r.returncode == 14, r.stderr
    assert len(r.stderr.splitlines()) == 1
    assert "config/project.json" in r.stderr and "repair" in r.stderr
    assert _read(root) == conflicted


@pytest.mark.parametrize("finish_with", [None, "/copier env/bin/python"])
def test_a_hunk_under_another_root_names_the_exact_rerun(project, finish_with):
    root, _, run = project
    hunk = "\n".join(["<" * 7 + " ours", "{}", "=" * 7, "{}", ">" * 7 + " theirs"])
    _write(root / "config/project.json", hunk)
    argv = ["--root", str(root)]
    if finish_with:
        argv += ["--finish-with", finish_with]
    r = run(*argv)
    expected = (
        shlex.quote(finish_with) + " scripts/jobs/finish_update.py"
        if finish_with
        else shlex.quote(sys.executable)
        + " scripts/jobs/declare_no_app.py "
        + " ".join(map(shlex.quote, argv))
    )
    assert r.returncode == 2, r.stderr
    assert len(r.stderr.splitlines()) == 1
    assert "config/project.json" in r.stderr
    assert "run `%s`" % expected in r.stderr
    assert _read(root) == hunk


def test_outside_git_exits_2(project):
    root, _, run = project
    shutil.rmtree(str(root / ".git"))
    before = _read(root)
    r = run()
    assert r.returncode == 2, r.stdout + r.stderr
    assert _read(root) == before
