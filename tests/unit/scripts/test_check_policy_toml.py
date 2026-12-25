"""
title: Unit — TOML policy spelling and relaxation parity
kind: tests
layer: n/a
summary: Parsed mypy overrides, every Ruff selecting key, version requirements and TOML string boundaries preserve policy regardless of valid source spelling. Missing declarations never exempt relaxations.
"""

import builtins
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))

import check_python_version as cpv  # noqa: E402
import check_structure as cs  # noqa: E402

pytestmark = pytest.mark.unit

_STRICT = "[tool.mypy]\nstrict = true\n"
_ABSENT = object()


def _find(text, overrides=_ABSENT, deferred=None):
    mypy = {"flags": ["strict"]}
    if overrides is not _ABSENT:
        mypy["overrides"] = overrides
    ruff = {} if deferred is None else {"deferred": deferred}
    errs, _ = cs._ruleset_parity_findings(
        {"rulesets": {"mypy": mypy, "ruff": ruff}}, text
    )
    return errs


@pytest.mark.parametrize(
    "override",
    [
        '[[tool."mypy"."overrides"]]\nmodule = "sample.*"\nstrict = false\n',
        '[[ tool . mypy . overrides ]]\nmodule = ["sample.*"]\nstrict = false\n',
        'overrides = [{module = "sample.*", strict = false}]\n',
        'overrides = [{module = ["sample.*"], strict = false}]\n',
    ],
    ids=[
        "quoted-header",
        "spaced-header",
        "inline-string-module",
        "inline-module-list",
    ],
)
def test_override_relaxations_use_parsed_tables(override):
    errs = _find(_STRICT + override, overrides={})
    assert any("sample.*" in e and "strict" in e for e in errs), errs


@pytest.mark.parametrize(
    "overrides", [_ABSENT, None, []], ids=["absent", "null", "list"]
)
def test_missing_or_malformed_override_declaration_still_judges(overrides):
    errs = _find(
        _STRICT + '[[tool.mypy.overrides]]\nmodule = "sample.*"\nstrict = false\n',
        overrides=overrides,
    )
    assert any("sample.*" in e and "strict" in e for e in errs), errs
    if overrides is not _ABSENT:
        assert any("rulesets.mypy.overrides must be" in e for e in errs), errs


@pytest.mark.parametrize("reader", ["structure", "version"])
def test_requires_python_ignores_comments_and_other_tables(
    tmp_path, monkeypatch, reader
):
    (tmp_path / "pyproject.toml").write_text(
        '# requires-python = ">=3.7"\n'
        '[unrelated]\nrequires-python = ">=3.8"\n'
        '[project]\nrequires-python = ">=3.12"\n',
        encoding="utf-8",
    )
    monkeypatch.setattr(cs, "ROOT", str(tmp_path))
    if reader == "structure":
        assert cs._requires_python() == ">=3.12"
    else:
        assert cpv.required_min(str(tmp_path)) == (3, 12)


def test_version_guard_without_a_reader_ignores_comment_lines(tmp_path, monkeypatch):
    real_import = builtins.__import__

    def without_toml(name, *args, **kwargs):
        if name in {"tomllib", "tomli"}:
            raise ImportError("no TOML reader")
        return real_import(name, *args, **kwargs)

    monkeypatch.setattr(builtins, "__import__", without_toml)
    (tmp_path / "pyproject.toml").write_text(
        '# requires-python = ">=3.7"\n[project]\nrequires-python = ">=3.12"\n',
        encoding="utf-8",
    )
    assert cpv.required_min(str(tmp_path)) == (3, 12)


@pytest.mark.parametrize(
    "text",
    [
        "",
        "broken = [",
        "[project]\nrequires-python = 42\n",
        '[project]\nrequires-python = "*"\n',
    ],
)
def test_version_guard_retains_its_documented_fallback(tmp_path, text):
    (tmp_path / "pyproject.toml").write_text(text, encoding="utf-8")
    assert cpv.required_min(str(tmp_path)) == (3, 10)


def test_structure_version_floor_reports_an_unavailable_parser(tmp_path, monkeypatch):
    (tmp_path / "pyproject.toml").write_text('[project]\nrequires-python = ">=3.12"\n')
    monkeypatch.setattr(cs, "ROOT", str(tmp_path))
    monkeypatch.setattr(cs, "_toml_reader", lambda: None)
    monkeypatch.setattr(cs, "errors", [])
    assert cs._requires_python() is None
    assert len(cs.errors) == 1 and "tomli" in cs.errors[0]


@pytest.mark.parametrize("quote", ['"', "'"])
@pytest.mark.parametrize("count", [4, 5])
def test_multiline_closing_quotes_do_not_hide_the_next_policy_line(quote, count):
    text = "note = " + quote * 3 + "text" + quote * count + "\n"
    text += '[tool.ruff.lint]\nignore = ["B"] # practice-ok: temporary\n'
    assert cs._toml_reader().loads(text)["tool"]["ruff"]["lint"]["ignore"] == ["B"]
    assert cs._toml_practice_ok_lines(text) == {3}


def test_escaped_quote_in_multiline_basic_string_cannot_invent_a_waiver():
    text = 'note = """escaped \\""" # practice-ok: string content\n"""\n'
    assert "practice-ok" in cs._toml_reader().loads(text)["note"]
    assert cs._toml_practice_ok_lines(text) == set()


@pytest.mark.parametrize(
    "key", ["lint.select", "lint.extend-select", "select", "extend-select"]
)
@pytest.mark.parametrize("selection", ["UP", "ALL", "UP0", "UP031"])
def test_every_ruff_selector_judges_prefix_overlap(key, selection):
    errs = _find(
        '[tool.ruff]\n%s = ["%s"]\n' % (key, selection) + _STRICT,
        deferred={"UP0": "pending"},
    )
    assert any("UP0" in e and "DEFERRED" in e for e in errs), errs


_RELAXATIONS = [
    ("disallow_untyped_defs", "false"),
    ("disallow_incomplete_defs", "false"),
    ("disallow_untyped_calls", "false"),
    ("disallow_untyped_decorators", "false"),
    ("disallow_any_generics", "false"),
    ("disallow_subclassing_any", "false"),
    ("check_untyped_defs", "false"),
    ("no_implicit_reexport", "false"),
    ("warn_redundant_casts", "false"),
    ("warn_unused_ignores", "false"),
    ("warn_return_any", "false"),
    ("strict_equality", "false"),
    ("extra_checks", "false"),
    ("ignore_errors", "true"),
    ("no_ignore_errors", "false"),
]
_INVERTED = [
    "allow_untyped_defs",
    "allow_incomplete_defs",
    "allow_untyped_calls",
    "allow_untyped_decorators",
    "allow_any_generics",
    "allow_subclassing_any",
    "no_disallow_untyped_defs",
    "no_disallow_incomplete_defs",
    "no_disallow_untyped_calls",
    "no_disallow_untyped_decorators",
    "no_disallow_any_generics",
    "no_disallow_subclassing_any",
    "implicit_reexport",
    "no_check_untyped_defs",
    "no_warn_redundant_casts",
    "no_warn_unused_ignores",
    "no_warn_return_any",
    "no_strict_equality",
    "no_extra_checks",
]


@pytest.mark.parametrize("key, value", _RELAXATIONS)
def test_global_strict_cannot_be_undone(key, value):
    errs = _find(_STRICT + "%s = %s\n" % (key, value))
    assert any(key in e and "loosening" in e for e in errs), errs


def test_inverted_ignore_errors_cannot_hide_an_override_relaxation():
    text = _STRICT + (
        '[[tool.mypy.overrides]]\nmodule = "sample.*"\nno_ignore_errors = false\n'
    )
    errs = _find(text, overrides={})
    assert any("sample.*" in e and "no_ignore_errors" in e for e in errs), errs


@pytest.mark.parametrize("key", _INVERTED)
def test_override_inverted_names_are_relaxations(key):
    errs = _find(
        _STRICT + '[[tool.mypy.overrides]]\nmodule = "sample.*"\n%s = true\n' % key,
        overrides={},
    )
    assert any("sample.*" in e and key in e for e in errs), errs


@pytest.mark.parametrize("key", _INVERTED)
def test_global_inverted_names_are_relaxations(key):
    errs = _find(_STRICT + "%s = true\n" % key)
    assert any(key in e and "loosening" in e for e in errs), errs


@pytest.mark.parametrize("value", ['"true"', '"YES"', '"on"', '"1"', "1"])
def test_mypy_boolean_spellings_cannot_hide_a_relaxation(value):
    text = _STRICT + "ignore_errors = %s\n" % value
    text += '[[tool.mypy.overrides]]\nmodule = "sample.*"\nignore_errors = %s\n' % value
    errs = _find(text, overrides={})
    assert any("global mypy" in e and "ignore_errors" in e for e in errs), errs
    assert any("sample.*" in e and "ignore_errors" in e for e in errs), errs


@pytest.mark.parametrize("value", ['"false"', '"NO"', '"off"', '"0"', "0"])
def test_mypy_false_spellings_cannot_hide_a_relaxation(value):
    text = _STRICT + "disallow_untyped_defs = %s\n" % value
    text += (
        '[[tool.mypy.overrides]]\nmodule = "sample.*"\ndisallow_untyped_defs = %s\n'
        % value
    )
    errs = _find(text, overrides={})
    assert any("global mypy" in e and "disallow_untyped_defs" in e for e in errs), errs
    assert any("sample.*" in e and "disallow_untyped_defs" in e for e in errs), errs


@pytest.mark.parametrize("key", _INVERTED)
def test_inverted_names_that_tighten_policy_are_allowed(key):
    text = _STRICT + "%s = false\n" % key
    text += '[[tool.mypy.overrides]]\nmodule = "sample.*"\n%s = false\n' % key
    assert _find(text, overrides={}) == []


@pytest.mark.parametrize("key", _INVERTED)
def test_declared_inverted_override_relaxations_are_allowed(key):
    text = _STRICT + '[[tool.mypy.overrides]]\nmodule = "sample.*"\n%s = true\n' % key
    assert _find(text, overrides={"sample.*": [key]}) == []


def test_override_waiver_does_not_cover_a_different_block():
    text = _STRICT + (
        '[[ tool . mypy . overrides ]]\nmodule = "first.*"\n'
        "allow_untyped_defs = true # practice-ok: temporary\n"
        '[[tool."mypy".overrides]]\nmodule = "second.*"\n'
        "allow_untyped_defs = true\n"
    )
    errs = _find(text, overrides={})
    assert len(errs) == 1 and "second.*" in errs[0], errs


def test_dotted_override_array_uses_decoded_module_names_and_waivers():
    text = (
        'tool.mypy.overrides = [{module = "sample\\u002e*", strict = false}]\n'
        "tool.mypy.strict = true\n"
    )
    assert _find(text, overrides={"sample.*": ["strict"]}) == []
    errs = _find(text, overrides={})
    assert len(errs) == 1 and "sample.*" in errs[0], errs
    assert _find("# practice-ok: temporary\n" + text, overrides={}) == []


@pytest.mark.parametrize(
    "key", ["lint.select", "lint.extend-select", "select", "extend-select"]
)
def test_deferred_siblings_and_waived_selections_are_allowed(key):
    text = '[tool.ruff]\n%s = ["UP1"]\n' % key + _STRICT
    assert _find(text, deferred={"UP0": "pending"}) == []
    text = '[tool.ruff]\n%s = ["UP031"] # practice-ok: temporary\n' % key + _STRICT
    assert _find(text, deferred={"UP0": "pending"}) == []


@pytest.mark.parametrize(
    "family, selection, active",
    [
        ("S", "SIM", False),
        ("S", "SLOT", False),
        ("A", "ARG", False),
        ("ARG", "A", False),
        ("E", "EM", False),
        ("E", "ERA", False),
        ("F", "FA", False),
        ("F", "FBT", False),
        ("PL", "PLR", True),
        ("PL", "PLC", True),
        ("PL", "PLE", True),
        ("PL", "PLW", True),
        ("PLR", "PL", True),
        ("PLR", "PLC", False),
        ("S", "ALL", True),
        ("ALL", "S", True),
        ("E5", "E501", True),
        ("E501", "E5", True),
    ],
)
def test_deferred_selectors_respect_linter_boundaries(family, selection, active):
    errs = _find(
        '[tool.ruff.lint]\nselect = ["%s"]\n' % selection + _STRICT,
        deferred={family: "pending"},
    )
    assert bool(errs) is active, errs


@pytest.mark.parametrize("family", ["E50x", "E-501", "E 501"])
def test_invalid_deferred_selectors_are_refused_instead_of_ignored(family):
    errs = _find(
        '[tool.ruff.lint]\nselect = ["E"]\n' + _STRICT, deferred={family: "pending"}
    )
    assert any("rulesets.ruff.deferred" in e and "selector" in e for e in errs), errs


@pytest.mark.parametrize(
    "family, ignored",
    [("S", "SIM"), ("A", "ARG"), ("E", "EM"), ("F", "FA"), ("B", "BLE001")],
)
def test_ignoring_a_different_linter_does_not_disable_a_declared_family(
    family, ignored
):
    text = '[tool.ruff.lint]\nextend-select = ["%s"]\nignore = ["%s"]\n' % (
        family,
        ignored,
    )
    assert cs._ruleset_parity_findings(
        {"rulesets": {"ruff": {"extend_select": [family]}}}, text
    ) == ([], [])


@pytest.mark.parametrize(
    "select_key", ["select", "extend-select", "lint.select", "lint.extend-select"]
)
@pytest.mark.parametrize(
    "ignore_key", ["ignore", "extend-ignore", "lint.ignore", "lint.extend-ignore"]
)
@pytest.mark.parametrize(
    "selection, ignored, family, active",
    [
        ("E", "E501", "E501", False),
        ("E501", "E501", "E501", False),
        ("E501", "E", "E501", True),
        ("E", "E5", "E501", False),
        ("E", "E501", "E5", True),
        ("ALL", "E", "E501", False),
        ("PL", "PLR", "PLR", False),
    ],
)
def test_deferred_rules_use_ignore_specificity(
    select_key, ignore_key, selection, ignored, family, active
):
    text = '[tool.ruff]\n%s = ["%s", "F"]\n%s = ["%s"]\n' % (
        select_key,
        selection,
        ignore_key,
        ignored,
    )
    errs = _find(text + _STRICT, deferred={family: "pending"})
    assert bool(errs) is active, errs


@pytest.mark.parametrize("key", ["ignore", "extend-ignore"])
@pytest.mark.parametrize(
    "legacy, modern, active", [("E501", "F401", True), ("F401", "E501", False)]
)
def test_modern_ignores_replace_their_legacy_spelling(key, legacy, modern, active):
    text = '[tool.ruff]\n%s = ["%s"]\n[tool.ruff.lint]\n' % (key, legacy)
    text += 'select = ["E", "F"]\n%s = ["%s"]\n' % (key, modern)
    errs = _find(text + _STRICT, deferred={"E501": "pending"})
    assert bool(errs) is active, errs


_EXTRA_RELAXATIONS = [
    ("strict_optional", "false"),
    ("no_strict_optional", "true"),
    ("implicit_optional", "true"),
    ("no_implicit_optional", "false"),
    ("warn_no_return", "false"),
    ("strict_bytes", "false"),
    ("allow_untyped_globals", "true"),
    ("allow_redefinition", "true"),
    ("local_partial_types", "false"),
    ("follow_imports", '"skip"'),
    ("follow_imports", '"silent"'),
    ("disable_error_code", '["no-untyped-def"]'),
    ("disable_error_code", '"no-untyped-def,return-value"'),
]


@pytest.mark.parametrize(
    "key, relaxed",
    [
        ("no_warn_no_return", True),
        ("no_local_partial_types", True),
        ("disallow_untyped_globals", False),
        ("no_allow_untyped_globals", False),
        ("disallow_redefinition", False),
        ("no_allow_redefinition", False),
        ("allow_redefinition_new", True),
        ("allow_redefinition_old", True),
        ("no_strict_bytes", True),
        ("allow_empty_bodies", True),
        ("no_allow_empty_bodies", False),
        ("disallow_empty_bodies", False),
        ("no_allow_redefinition_old", False),
        ("disallow_redefinition_old", False),
    ],
)
@pytest.mark.parametrize("scope", ["global", "override"])
@pytest.mark.parametrize("relax", [True, False])
def test_mypy_normalizes_options_before_judging_policy(key, relaxed, scope, relax):
    header = (
        "" if scope == "global" else '[[tool.mypy.overrides]]\nmodule = "sample.*"\n'
    )
    value = relaxed if relax else not relaxed
    errs = _find(
        _STRICT + header + "%s = %s\n" % (key, str(value).lower()), overrides={}
    )
    if relax:
        assert any(
            key in e and ("global mypy" if scope == "global" else "sample.*") in e
            for e in errs
        ), errs
    else:
        assert errs == []


@pytest.mark.parametrize(
    "key",
    [
        "no_allow_redefinition_new",
        "disallow_redefinition_new",
        "no_no_warn_no_return",
        "no_no_implicit_reexport",
        "no_strict",
        "no_disable_error_code",
    ],
)
@pytest.mark.parametrize("value", ["true", "false"])
def test_mypy_normalization_does_not_invent_boolean_options(key, value):
    text = _STRICT + "%s = %s\n" % (key, value)
    text += '[[tool.mypy.overrides]]\nmodule = "sample.*"\n%s = %s\n' % (key, value)
    assert _find(text, overrides={}) == []


@pytest.mark.parametrize("key, value", _EXTRA_RELAXATIONS)
@pytest.mark.parametrize("scope", ["global", "override"])
def test_additional_mypy_relaxations_are_judged_in_each_scope(key, value, scope):
    header = (
        "" if scope == "global" else '[[tool.mypy.overrides]]\nmodule = "sample.*"\n'
    )
    errs = _find(_STRICT + header + "%s = %s\n" % (key, value), overrides={})
    assert any(
        key in e and ("global mypy" if scope == "global" else "sample.*") in e
        for e in errs
    ), errs


@pytest.mark.parametrize("key, value", _EXTRA_RELAXATIONS)
def test_additional_mypy_relaxations_keep_declarations_and_waivers(key, value):
    setting = "%s = %s\n" % (key, value)
    override = '[[tool.mypy.overrides]]\nmodule = "sample.*"\n' + setting
    assert _find(_STRICT + override, overrides={"sample.*": [key]}) == []
    assert (
        _find(_STRICT + override.rstrip() + " # practice-ok: temporary\n", overrides={})
        == []
    )
    assert _find(_STRICT + setting.rstrip() + " # practice-ok: temporary\n") == []


@pytest.mark.parametrize(
    "key, value",
    [
        ("strict_optional", "true"),
        ("no_strict_optional", "false"),
        ("implicit_optional", "false"),
        ("no_implicit_optional", "true"),
        ("warn_no_return", "true"),
        ("strict_bytes", "true"),
        ("allow_untyped_globals", "false"),
        ("allow_redefinition", "false"),
        ("local_partial_types", "true"),
        ("follow_imports", '"normal"'),
        ("follow_imports", '"error"'),
        ("disable_error_code", "[]"),
        ("disable_error_code", '""'),
    ],
)
def test_additional_mypy_settings_that_preserve_checks_pass(key, value):
    text = _STRICT + "%s = %s\n" % (key, value)
    text += '[[tool.mypy.overrides]]\nmodule = "sample.*"\n%s = %s\n' % (key, value)
    assert _find(text, overrides={}) == []


# A generated project has no template twin to judge.
_SHIPPED = ["pyproject.toml"] + (
    ["pyproject.toml.jinja"] if (_ROOT / "copier.yml").is_file() else []
)


@pytest.mark.parametrize("name", _SHIPPED)
def test_shipped_mypy_settings_stay_accepted(name):
    # These siblings share literal mypy policy, so no renderer is needed.
    text = (_ROOT / name).read_text(encoding="utf-8").split("[tool.mypy]", 1)[1]
    practices = cs.config_loader.read(str(_ROOT), "config/practices.json")
    practices = {"rulesets": {"mypy": practices["rulesets"]["mypy"]}}
    assert cs._ruleset_parity_findings(practices, "[tool.mypy]" + text) == ([], [])


@pytest.mark.parametrize("waiver", ["above", "same-line", "multiline", "unscoped"])
def test_inline_override_array_cannot_share_one_waiver(waiver):
    array = (
        '[{module = "first.*", strict = false}, {module = "second.*", strict = false}]'
    )
    if waiver == "multiline":
        array = array.replace(", {module", ",\n# practice-ok: temporary\n{module")
    elif waiver == "unscoped":
        array = "[{strict = false}, {strict = false}]"
    text = _STRICT
    if waiver == "above":
        text += "# practice-ok: temporary\n"
    text += "overrides = " + array
    if waiver in ("same-line", "unscoped"):
        text += " # practice-ok: temporary"
    errs = _find(text + "\n", overrides={})
    assert any("waiver" in e and "[[tool.mypy.overrides]]" in e for e in errs), errs


@pytest.mark.parametrize("value", ["2026-12-22", "12:34:56", "[2026-12-22]"])
def test_override_non_json_toml_values_have_a_named_refusal(value):
    text = (
        _STRICT + '[[tool.mypy.overrides]]\nmodule = "sample.*"\nstrict = %s\n' % value
    )
    errs = _find(text, overrides={})
    assert any(
        "tool.mypy.overrides" in e and "strict" in e and "unsupported TOML value" in e
        for e in errs
    ), errs
