"""
title: Integration — the fast test tier is the collected ship-set complement
summary: Holds the target to its runner and worker recipe, drives real collection on scratch modules, and refuses empty or stale selections before they can pass falsely.
"""

import json
import subprocess
import sys
from pathlib import Path

import pytest

import script_copy

pytestmark = pytest.mark.integration

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))

import config_loader  # noqa: E402
import fast_tests  # noqa: E402
from child_env import build_child_env  # noqa: E402
from exit_codes import ExitCode  # noqa: E402

_SHIPPED = ("scripts/fast_tests.py",)


@pytest.fixture
def project(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> Path:
    (tmp_path / "config").mkdir()
    (tmp_path / "tests/nested").mkdir(parents=True)
    (tmp_path / "pytest.ini").write_text("[pytest]\n")
    for path in (
        "tests/test_ship.py",
        "tests/nested/test_renderer.py",
        "tests/test_fast.py",
        "tests/nested/ordinary_test.py",
    ):
        (tmp_path / path).write_text(
            "import pytest\n"
            "@pytest.mark.parametrize('value', [1, 2])\n"
            "def test_value(value):\n"
            "    assert value > 0\n"
        )
    monkeypatch.setattr(fast_tests, "_ROOT", tmp_path)
    monkeypatch.chdir(tmp_path)
    return tmp_path


def _configure(root: Path, ship_set: list[str]) -> None:
    (root / "config/project.json").write_text(
        json.dumps({"tests": {"ship_set": ship_set}})
    )


def _run(root: Path, *args: str, fast: bool = True) -> int:
    # In-process pytest retains imports; each scratch project must collect its
    # own modules even when another scenario used the same module basenames.
    with pytest.MonkeyPatch.context() as patch:
        for path in (root / "tests").rglob("*.py"):
            patch.delitem(sys.modules, path.stem, raising=False)
        argv = [
            "-q",
            "-p",
            "no:cacheprovider",
            "-c",
            str(root / "pytest.ini"),
            "--confcutdir",
            str(root),
            *args,
        ]
        return fast_tests.main(argv) if fast else int(pytest.main(argv))


def test_target_runs_selection_script_on_configured_workers() -> None:
    makefile = (_ROOT / "Makefile").read_text()
    assert "test-fast: check-python ## [local]" in makefile
    recipe = makefile.split("\ntest-fast:", 1)[1].split("\n\n", 1)[0]
    assert "scripts/fast_tests.py" in recipe
    assert "-n auto --dist worksteal" in recipe
    assert "-p no:cacheprovider" in recipe


@pytest.mark.parametrize(
    "ship_set",
    [["tests/test_ship.py"], ["tests/test_ship.py", "tests/nested/test_renderer.py"]],
)
def test_selection_is_exact_complement_over_collected_modules(
    project: Path, capsys: pytest.CaptureFixture[str], ship_set: list[str]
) -> None:
    _configure(project, ship_set)
    assert _run(project, "--collect-only", fast=False) == ExitCode.OK
    all_output = capsys.readouterr().out
    collected = {
        line.split("::", 1)[0]
        for line in all_output.splitlines()
        if line.startswith("tests/") and "::" in line
    }
    assert collected, all_output
    assert _run(project, "--collect-only") == ExitCode.OK
    output = capsys.readouterr().out
    selected = {
        line.split("::", 1)[0]
        for line in output.splitlines()
        if line.startswith("tests/") and "::" in line
    }
    assert selected == collected - set(ship_set), output


@pytest.mark.parametrize(
    ("ship_set", "message"),
    [
        ([], "tests.ship_set is empty"),
        (["tests/test_absent.py"], "tests.ship_set modules do not exist"),
    ],
)
def test_invalid_ship_set_refuses_before_collection(
    project: Path,
    capsys: pytest.CaptureFixture[str],
    ship_set: list[str],
    message: str,
) -> None:
    _configure(project, ship_set)
    assert _run(project, "--collect-only") == ExitCode.CONFIG
    assert message in capsys.readouterr().err


def test_empty_complement_refuses(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _configure(
        project,
        sorted(
            path.relative_to(project).as_posix()
            for path in (project / "tests").rglob("*.py")
            if path.name.startswith("test_")
        ),
    )
    # The loader allows test_*.py ship entries; narrow collection to precisely
    # those modules to exercise an otherwise valid empty complement.
    assert (
        _run(
            project,
            "tests/test_ship.py",
            "tests/test_fast.py",
            "tests/nested/test_renderer.py",
        )
        != ExitCode.OK
    )
    assert "selection is empty" in capsys.readouterr().err


def test_existing_but_uncollected_ship_entry_refuses(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (project / "tests/test_empty.py").write_text("# no test functions\n")
    _configure(project, ["tests/test_empty.py"])
    assert _run(project, "--collect-only") != ExitCode.OK
    assert "modules gave no tests: tests/test_empty.py" in capsys.readouterr().err


def test_test_failure_propagates_and_ship_tests_do_not_run(
    project: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (project / "tests/test_ship.py").write_text("def test_ship():\n    assert False\n")
    _configure(project, ["tests/test_ship.py"])
    assert _run(project) == ExitCode.OK
    capsys.readouterr()
    (project / "tests/test_fast.py").write_text("def test_fast():\n    assert False\n")
    assert _run(project) == pytest.ExitCode.TESTS_FAILED
    assert "test_fast" in capsys.readouterr().out


def test_workers_exclude_ship_tests(project: Path) -> None:
    (project / "tests/test_ship.py").write_text("def test_ship():\n    assert False\n")
    _configure(project, ["tests/test_ship.py"])
    script_copy.copy_with_imports(project, _ROOT, _SHIPPED)
    timeout_key = ("tests", "child_timeout_seconds")
    timeout = config_loader.resolve(
        config_loader.read(str(_ROOT)),
        config_loader.rows(timeout_key),
        config_loader.CONFIG_FILE,
    )[timeout_key]
    # A fresh interpreter matches the recipe: xdist freezes sys.path when its
    # plugin is first imported, before this outer pytest session imports scripts.
    result = subprocess.run(
        [
            sys.executable,
            "-B",
            "scripts/fast_tests.py",
            "-q",
            "-p",
            "no:cacheprovider",
            "-n",
            "2",
            "--dist",
            "worksteal",
        ],
        cwd=project,
        env=build_child_env(),
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    assert "6 passed" in result.stdout, result.stdout


def test_help_explains_generated_project_refusal(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert fast_tests.main(["--help"]) == ExitCode.OK
    assert (
        "Generated projects declare no ship set; use make test"
        in capsys.readouterr().out
    )
