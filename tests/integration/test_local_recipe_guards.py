"""
title: Integration — local recipe guards without invoking make
summary: Execute recipe shells with substitutions for make variables to check stated frontend skips, PYTHONPATH spaces and generation destination boundaries; no make target or copier process runs.
"""

import re
import subprocess
import sys
from pathlib import Path

import pytest
from scripts.child_env import build_child_env

pytestmark = pytest.mark.integration
ROOT = Path(__file__).resolve().parents[2]


@pytest.mark.parametrize(
    "hook_id", ["structure", "eslint", "cdmon", "openapi", "doc-review"]
)
def test_passing_hook_skip_output_is_visible(hook_id: str) -> None:
    text = (ROOT / ".pre-commit-config.yaml").read_text()
    hook = text.split("      - id: " + hook_id + "\n", 1)[1]
    hook = hook.split("      - id:", 1)[0]
    assert "\n        verbose: true\n" in hook, hook_id


def _recipe(target: str) -> str:
    lines = (ROOT / "Makefile").read_text().splitlines()
    start = next(i for i, line in enumerate(lines) if line.startswith(target + ":"))
    recipe = []
    for line in lines[start + 1 :]:
        if not line.startswith("\t"):
            break
        recipe.append(line[1:].removeprefix("@"))
    return "\n".join(recipe)


def _shell(
    recipe: str, tmp_path: Path, **values: str
) -> subprocess.CompletedProcess[str]:
    for key, value in values.items():
        recipe = recipe.replace("$(%s)" % key, value)
    text = (ROOT / "Makefile").read_text()
    hint = text.split("define TEMPLATE_CHECKOUT_HINT\n", 1)[1].split("\nendef", 1)[0]
    recipe = re.sub(
        r"\$\(call TEMPLATE_CHECKOUT_HINT,([^()]*)\)",
        lambda match: hint.replace("$(1)", match[1]),
        recipe,
    )
    assert "$(" not in recipe.replace("$$(", ""), recipe
    return subprocess.run(
        ["/bin/sh", "-c", recipe.replace("$$", "$")],
        cwd=tmp_path,
        env=build_child_env(),
        capture_output=True,
        text=True,
        timeout=30,
    )


def _template_scripts(root: Path) -> None:
    scripts = root / "scripts"
    scripts.mkdir()
    (scripts / "audit_project.py").touch()
    (scripts / "check_python_version.py").write_text("pass\n")


def test_generation_refuses_a_generated_project_before_python_or_copier(
    tmp_path: Path,
) -> None:
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    (scripts / "exit_codes.sh").write_bytes(
        (ROOT / "scripts/exit_codes.sh").read_bytes()
    )
    result = _shell(
        _recipe("new"),
        tmp_path,
        PY="/nonexistent-python",
        DEST="",
        ALLOW_DIRTY="1",
        VCS_REF="HEAD",
        **{"abspath .": str(tmp_path)},
    )
    assert result.returncode == 2
    assert "template checkout" in result.stderr
    assert (
        "make -C" in result.stderr
        and "_src_path in .copier-answers.yml" in result.stderr
    )
    assert "nonexistent-python" not in result.stderr
    assert "DEST is relative to the template folder" in result.stderr


@pytest.mark.parametrize("target", ["new", "audit-project", "canary"])
def test_template_only_refusal_explains_local_and_remote_sources(tmp_path, target):
    scripts = tmp_path / "scripts"
    scripts.mkdir()
    (scripts / "exit_codes.sh").write_bytes(
        (ROOT / "scripts/exit_codes.sh").read_bytes()
    )
    result = _shell(
        _recipe(target).splitlines()[0],
        tmp_path,
        **{"abspath $(or $(DEST),$(CURDIR))": "../project"},
    )
    assert result.returncode == 2
    assert "clone it first" in result.stderr
    assert "make -C <template-folder> " + target in result.stderr
    assert "make -C <clone-folder> " + target in result.stderr
    assert "make -C <the _src_path" not in result.stderr


@pytest.mark.parametrize("target", ["lint-fe", "typecheck-fe"])
@pytest.mark.parametrize("missing", ["npm", "node_modules"])
def test_frontend_skip_is_stated_on_stderr(
    tmp_path: Path, target: str, missing: str
) -> None:
    recipe = _recipe(target)
    if missing == "npm":
        recipe = recipe.replace("command -v npm", "false")
    else:
        recipe = recipe.replace("command -v npm", "true")
    result = _shell(recipe, tmp_path, **{"strip $(FE_APPS)": "app", "FE_APPS": "app"})
    assert result.returncode == 0
    assert "skip" in result.stderr


@pytest.mark.parametrize("target", ["eval", "eval-live", "test-changed", "run"])
def test_pythonpath_spaces_reach_the_child_as_one_value(
    tmp_path: Path, target: str
) -> None:
    recipe = _recipe(target)
    line = next(line for line in recipe.splitlines() if "PYTHONPATH=" in line)
    assignment = line.split(" $(PY)", 1)[0]
    result = _shell(
        assignment + " /usr/bin/printenv PYTHONPATH",
        tmp_path,
        PYTHONPATH="src with spaces:.",
    )
    assert result.returncode == 0
    assert result.stdout == "src with spaces:.\n"


def test_every_pythonpath_assignment_is_quoted() -> None:
    lines = (ROOT / "Makefile").read_text().splitlines()
    assignments = [line for line in lines if "PYTHONPATH=" in line]
    assert assignments
    assert all('PYTHONPATH="$(PYTHONPATH)"' in line for line in assignments)


def test_verify_refuses_missing_frontend_installs_before_skippable_checks() -> None:
    text = (ROOT / "Makefile").read_text()
    assert "$(MAKE) preflight check-all" in _recipe("verify")
    assert "$(call REQUIRE_FE_INSTALLS," in _recipe("preflight")
    guard = text.split("define REQUIRE_FE_INSTALLS\n", 1)[1].split("\nendef", 1)[0]
    assert "for tool in npm node" in guard
    assert 'node_modules/.package-lock.json" ] ||' in guard
    assert guard.count("exit 2") == 2


@pytest.mark.parametrize(
    "destination", [".", "new-project", "missing/../nested", "linked/child"]
)
def test_generation_refuses_destination_in_checkout_before_invoking_copier(
    tmp_path: Path, destination: str
) -> None:
    _template_scripts(tmp_path)
    (tmp_path / "linked").symlink_to(tmp_path, target_is_directory=True)
    recipe = _recipe("new")
    # git and copier are stubs: this exercises only the recipe's guards.
    recipe = recipe.replace("git rev-parse --git-dir", "true")
    recipe = recipe.replace("$(PY) -m copier", "printf copier-ran")
    result = _shell(
        recipe,
        tmp_path,
        PY=sys.executable,
        DEST=destination,
        ALLOW_DIRTY="1",
        VCS_REF="HEAD",
        **{"abspath .": str(tmp_path)},
    )
    assert result.returncode != 0
    assert "DEST" in result.stderr
    assert "copier-ran" not in result.stdout


@pytest.mark.parametrize("kind", ["sibling", "prefix-sibling", "linked-outside"])
def test_generation_allows_destinations_outside_checkout(
    tmp_path: Path, kind: str
) -> None:
    checkout = tmp_path / "template"
    checkout.mkdir()
    _template_scripts(checkout)
    outside = tmp_path / "template-project"
    (checkout / "outside").symlink_to(tmp_path, target_is_directory=True)
    destination = {
        "sibling": "../project with spaces",
        "prefix-sibling": str(outside),
        "linked-outside": "outside/project",
    }[kind]
    recipe = _recipe("new").replace("git rev-parse --git-dir", "true")
    recipe = recipe.replace("$(PY) -m copier", "printf copier-ran")
    result = _shell(
        recipe,
        checkout,
        PY=sys.executable,
        DEST=destination,
        ALLOW_DIRTY="1",
        VCS_REF="HEAD",
        **{"abspath .": str(checkout)},
    )
    assert result.returncode == 0
    assert result.stdout == "copier-ran"
