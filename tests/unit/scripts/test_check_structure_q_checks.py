"""
title: Unit — structure gate regression boundaries
kind: tests
layer: n/a
summary: Ruff comments, refused source discovery, inline recipes and effect proof bounds keep their verdict without running make.
"""

import copy
import json
import subprocess
import sys
from itertools import product
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))
sys.path.insert(0, str(_ROOT / "tests" / "integration"))

import check_structure as cs  # noqa: E402
import config_loader as loader  # noqa: E402

pytestmark = pytest.mark.unit


def test_refused_ruff_source_environment_is_an_error(monkeypatch):
    def refused(_root):
        raise cs.child_env.ChildEnvError("refused environment")

    monkeypatch.setattr(cs.git_tree, "candidate_files", refused)
    monkeypatch.setattr(cs, "errors", [])
    monkeypatch.setattr(cs, "warnings", [])
    assert cs._ruff_source_files() == []
    assert len(cs.errors) == 1 and "unverified" in cs.errors[0]
    assert cs.warnings == []


@pytest.mark.parametrize(
    "comment",
    [
        "# flake8: noqa",
        "# ruff : noqa",
        "# ruff: NOQA: F401",
        "# flake8 : noQa: F401",
    ],
)
def test_ruff_accepted_file_directives_are_judged(monkeypatch, comment):
    monkeypatch.setattr(cs, "_ruff_source_files", lambda: ["module.py"])
    monkeypatch.setattr(cs, "_read_text", lambda *_args: comment + "\n")
    monkeypatch.setattr(cs, "errors", [])
    cs._ruff_source_findings({"rulesets": {"ruff": {}}})
    assert len(cs.errors) == 1 and "module.py:1" in cs.errors[0]


def test_a_byte_order_mark_cannot_hide_a_file_directive(monkeypatch):
    monkeypatch.setattr(cs, "_ruff_source_files", lambda: ["module.py"])
    monkeypatch.setattr(cs, "_read_text", lambda *_args: "\ufeff# ruff: noqa\nx = 1\n")
    monkeypatch.setattr(cs, "errors", [])
    cs._ruff_source_findings({"rulesets": {"ruff": {}}})
    assert len(cs.errors) == 1 and "module.py:1" in cs.errors[0]


@pytest.mark.parametrize(
    "prefix", ["ruff: noqa", "flake8: noqa", "ruff : NOQA ", "flake8 : noQa"]
)
def test_declared_file_directive_keeps_its_reason(monkeypatch, prefix):
    monkeypatch.setattr(cs, "_ruff_source_files", lambda: ["module.py"])
    monkeypatch.setattr(
        cs, "_read_text", lambda *_args: "# %s: F401  # reason\n" % prefix
    )
    monkeypatch.setattr(cs, "errors", [])
    cs._ruff_source_findings(
        {"rulesets": {"ruff": {"per_file_ignores": {"module.py": ["F401"]}}}}
    )
    assert cs.errors == []


def test_percent_and_colon_in_inline_recipe_are_not_a_pattern():
    source = 't: ; printf "%s: x"\n'
    unmodelled = []
    cs.make_target_rules(source, unmodelled=unmodelled)
    assert unmodelled == [(1, "inline", "t")]
    assert cs._closed_make_errors([("Makefile", source)]) == []


@pytest.mark.parametrize(
    "target, expected", [("slow", 7200), ("other", 31), ("default", 1800)]
)
def test_effect_sweep_looks_up_each_target_bound(
    tmp_path, monkeypatch, target, expected
):
    import test_make_target_effects as effects

    policy = {
        "effect_proof_skip": {},
        "effect_proof_kept_dirs": {},
        "effect_proof_timeout_seconds": 31,
        "effect_proof_timeouts": {"slow": 7200},
    }
    if target == "default":
        del policy["effect_proof_timeout_seconds"]
        del policy["effect_proof_timeouts"]
    seen = []

    def run(name, **kwargs):
        seen.append((name, kwargs["timeout"]))
        return {"ok": True}

    monkeypatch.setattr(effects, "_policy", lambda _root: copy.deepcopy(policy))
    monkeypatch.setattr(effects, "_local_targets", lambda _root: [target])
    monkeypatch.setattr(effects, "_child_carries", lambda *_args: None)
    monkeypatch.setattr(effects.rmt, "run_target", run)
    monkeypatch.setattr(loader, "read", lambda *_args: {"make_targets": policy})
    ran, failures, _skipped = effects._sweep(
        tmp_path / "repo", sys.executable, tmp_path / "homes"
    )
    assert ran == [target] and failures == []
    assert seen == [(target, expected)]


def test_effect_bound_defaults_are_declared():
    keys = [
        ("make_targets", "effect_proof_timeout_seconds"),
        ("make_targets", "effect_proof_timeouts"),
    ]
    values = loader.resolve({}, loader.rows(*keys), loader.CONFIG_FILE)
    assert [values[key] for key in keys] == [1800, {}]


@pytest.mark.parametrize("value", [True, 0, -1, 1.5, "30", None, 10**400])
@pytest.mark.parametrize(
    "key", ["effect_proof_timeout_seconds", "effect_proof_timeouts"]
)
def test_effect_bounds_refuse_invalid_seconds(key, value):
    configured = {"slow": value} if key == "effect_proof_timeouts" else value
    with pytest.raises(loader.WrongValue):
        loader.resolve(
            {"make_targets": {key: configured}},
            loader.rows(("make_targets", key)),
            loader.CONFIG_FILE,
        )


@pytest.mark.parametrize(
    "key", ["effect_proof_timeouts", "effect_proof_timeout_seconds"]
)
def test_static_policy_validates_bound_values(key):
    policy = copy.deepcopy(loader.read(str(_ROOT))["make_targets"])
    policy[key] = {"slow": True} if key == "effect_proof_timeouts" else True
    parsed, errors = cs.make_targets_policy({"make_targets": policy})
    assert parsed is None and any(key in message for message in errors)


@pytest.mark.parametrize("rule", ["", "slow:\n", "slow: ## [tree] Writes\n"])
def test_bound_names_only_a_local_target(rule):
    policy = copy.deepcopy(loader.read(str(_ROOT))["make_targets"])
    policy.update(effect_proof_skip={}, effect_proof_timeouts={"slow": 7200})
    errors, _warnings = cs._effect_findings([("Makefile", rule)], policy)
    assert any(
        "effect_proof_timeouts" in message and "slow" in message for message in errors
    )


def test_bound_names_a_local_target():
    policy = copy.deepcopy(loader.read(str(_ROOT))["make_targets"])
    policy.update(effect_proof_skip={}, effect_proof_timeouts={"slow": 7200})
    errors, _warnings = cs._effect_findings(
        [("Makefile", "slow: ## [local] Check\n")], policy
    )
    assert errors == []


@pytest.mark.parametrize(
    "comment",
    [
        "## ruff: noqa",
        "# x # ruff: noqa",
        "# type: ignore # ruff: noqa",
        "# noqa: F401 # ruff: noqa",
        "# x ## flake8 : noQa: F401",
        "# ruff: noqa: B904 # ruff: noqa",
        "# ruff: noqa # ruff: noqa: B904",
        "# flake8: noqa: B904 # ruff: noqa",
        "# ruff: noqaAnything # ruff: noqa",
        "# ruff: noqa-hello # ruff: noqa",
        "# flake8: noqaAnything # ruff: noqa",
        "# ruff: hi # ruff: noqa",
        "# RUFF: noqa # ruff: noqa",
        "# x # RUFF: noqa",
        "# x ruff: noqa",
        "# x # ruff: noqaAnything",
        "# flake8: noqa",
        "# ruff : noqa",
        "# ruff: NOQA: F401",
        "# flake8 : noQa: F401",
        "#ruff:noqa:F401",
        "# ruff: noqa: F401  # reason",
        "# ruff: noqa : F401",
        "# RUFF: noqa",
        "# Flake8: noqa",
        "# ruff: noqaAnything",
        "# ruff: noqa-hello",
        "# ruff: noqa_hello",
        "x = 1  # ruff: noqa",
        # Python calls these separators whitespace; Ruff does not.
        "# ruff: \x1cnoqa.# ruff: noqa",
        "# ruff:\x1dnoqa # ruff: noqa",
        "# ruff: noqa\x1e# ruff: noqa",
    ]
    + [
        "%s%s%s: %s%s" % parts
        for parts in product(
            ["# ", "# x # "],
            ["ruff", "flake8"],
            ["", " "],
            ["noqa", "NOQA"],
            [
                "",
                "#",
                "#x",
                "# reason",
                ": F401",
                ": F401#x",
                ": B904#x",
                "Anything",
                "-hello",
                "_hello",
            ],
        )
    ],
)
def test_file_directive_forms_match_installed_ruff(tmp_path, monkeypatch, comment):
    timeout_key = ("tests", "child_timeout_seconds")
    timeout = loader.resolve(
        loader.read(str(_ROOT)), loader.rows(timeout_key), loader.CONFIG_FILE
    )[timeout_key]
    result = subprocess.run(
        [
            sys.executable,
            "-m",
            "ruff",
            "check",
            "--isolated",
            "--no-cache",
            "--select",
            "F401",
            "--output-format",
            "json",
            "--stdin-filename",
            "probe.py",
            "-",
        ],
        input=comment + "\nimport os\n",
        text=True,
        capture_output=True,
        env=cs.child_env.build_child_env(),
        timeout=timeout,
    )
    assert result.returncode in (0, 1), result.stderr
    ruff_suppresses = json.loads(result.stdout) == []
    (tmp_path / "pyproject.toml").write_text(
        '[tool.ruff.lint.per-file-ignores]\n"probe.py" = ["B904"]\n', encoding="utf-8"
    )
    (tmp_path / "probe.py").write_text(comment + "\nimport os\n", encoding="utf-8")
    monkeypatch.setattr(cs, "ROOT", str(tmp_path))
    monkeypatch.setattr(cs, "_ruff_source_files", lambda: ["probe.py"])
    monkeypatch.setattr(
        cs,
        "_load_practices",
        lambda: {"rulesets": {"ruff": {"per_file_ignores": {"probe.py": ["B904"]}}}},
    )
    monkeypatch.setattr(cs, "errors", [])
    cs.check_M()
    assert bool(cs.errors) is ruff_suppresses, cs.errors
