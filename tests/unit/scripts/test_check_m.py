"""
title: Unit — check_structure check_M (ruleset parity)
kind: tests
layer: n/a
summary: check_M proves pyproject.toml cannot silently loosen the lint/type policy declared in config/practices.json rulesets — a missing ruff family, a mypy flag off/absent, or a deferred family selected all err. It reads real TOML (multi-line arrays, dotted keys and header forms, escaped quotes, multi-line strings) with the real parser and component-tuple paths, locates waiver spans with a scanner, and honours # practice-ok. Tracked nested Ruff policy and undeclared file-level suppression comments are refused.
"""

import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))

import check_structure as cs  # noqa: E402

pytestmark = pytest.mark.unit


def _find(text, extend=None, deferred=None, flags=None):
    rules = {"ruff": {}, "mypy": {}}
    if extend is not None:
        rules["ruff"]["extend_select"] = extend
    if deferred is not None:
        rules["ruff"]["deferred"] = deferred
    if flags is not None:
        rules["mypy"]["flags"] = flags
    errs, _ = cs._ruleset_parity_findings({"rulesets": rules}, text)
    return errs


# --- MUST-ERR (a silent loosening) -------------------------------------------


def test_declared_family_missing_errors():
    toml = '[tool.ruff.lint]\nextend-select = ["I"]\n'
    assert any("'B'" in e for e in _find(toml, extend=["I", "B"]))


def test_mypy_flag_false_errors():
    toml = "[tool.mypy]\nwarn_return_any = false\n"
    assert any(
        "warn_return_any" in e and "false" in e
        for e in _find(toml, flags=["warn_return_any"])
    )


def test_last_writer_wins_false_after_true_errors():
    toml = "[tool.mypy]\nstrict = true\nstrict = false\n"
    assert _find(toml, flags=["strict"])  # off wins -> err


def test_deferred_family_selected_errors():
    toml = '[tool.ruff.lint]\nextend-select = ["I", "UP"]\n'
    assert any(
        "UP" in e and "DEFERRED" in e
        for e in _find(toml, extend=["I"], deferred={"UP": "house style"})
    )


def test_root_dotted_mypy_flag_false_errors():
    toml = "tool.mypy.warn_return_any = false\n"
    assert _find(toml, flags=["warn_return_any"])


def test_extend_select_table_absent_errors():
    assert any("absent" in e for e in _find("[tool.other]\nx = 1\n", extend=["I"]))


def test_declared_flag_absent_errors():
    assert any(
        "absent" in e for e in _find("[tool.mypy]\nfiles = ['src']\n", flags=["strict"])
    )


def test_whole_token_declared_I_not_satisfied_by_SIM():
    toml = '[tool.ruff.lint]\nextend-select = ["SIM"]\n'
    assert any("'I'" in e for e in _find(toml, extend=["I"]))


def test_strict_optional_not_satisfied_by_strict_substring():
    toml = "[tool.mypy]\nstrict = true\n"
    assert any("strict_optional" in e for e in _find(toml, flags=["strict_optional"]))


def test_in_string_pragma_does_not_waive_a_real_loosening():
    toml = (
        'description = """\n# practice-ok: prose inside a string\n"""\n'
        "[tool.mypy]\ndisallow_any_generics = false\n"
    )
    assert _find(toml, flags=["disallow_any_generics"])


# --- MUST-PASS (parity holds, or a genuine waiver) ---------------------------


def test_multiline_array_is_captured_whole():
    toml = '[tool.ruff.lint]\nextend-select = [\n  "I",  # sort\n  "B",  # bugbear\n]\n'
    assert _find(toml, extend=["I", "B"]) == []


def test_dotted_key_form_under_tool_ruff_passes():
    toml = '[tool.ruff]\nlint.extend-select = ["I", "B"]\n'
    assert _find(toml, extend=["I", "B"]) == []


def test_root_dotted_forms_pass():
    toml = 'tool.ruff.lint.extend-select = ["I"]\ntool.mypy.strict = true\n'
    assert _find(toml, extend=["I"], flags=["strict"]) == []


def test_escaped_quote_in_a_value_does_not_break_parsing():
    toml = (
        'note = "escaped \\" then # not a comment"\n'
        '[tool.ruff.lint]\nextend-select = ["I"]\n'
    )
    assert _find(toml, extend=["I"]) == []


def test_in_string_bracket_and_flag_lines_are_ignored():
    toml = (
        'doc = """\nextend-select = ["X"]\nstrict = false\n"""\n'
        '[tool.ruff.lint]\nextend-select = ["I"]\n[tool.mypy]\nstrict = true\n'
    )
    assert _find(toml, extend=["I"], flags=["strict"]) == []


def test_deferred_authored_as_a_list_does_not_crash():
    toml = '[tool.ruff.lint]\nextend-select = ["I"]\n'
    assert _find(toml, extend=["I"], deferred=["UP"]) == []


def test_table_missing_is_waivable_file_level():
    toml = "# practice-ok: bootstrapping\n[tool.other]\nx = 1\n"
    assert _find(toml, extend=["I"]) == []


def test_line_level_waiver_on_a_missing_family():
    toml = '[tool.ruff.lint]\nextend-select = ["I"]  # practice-ok: B lands next PR\n'
    assert _find(toml, extend=["I", "B"]) == []


# --- string-blind bracket counting must not runaway-swallow the file ---------


def test_bracket_inside_a_string_value_does_not_swallow_the_policy():
    # A '[' inside a string value must NOT unbalance the array accumulator and
    # gobble the [tool.ruff.lint]/[tool.mypy] tables that follow (regression).
    toml = (
        '[project]\ndescription = "My project [beta"\n'
        '[tool.ruff.lint]\nextend-select = ["I", "B"]\n'
        "[tool.mypy]\nstrict = true\n"
    )
    assert _find(toml, extend=["I", "B"], flags=["strict"]) == []


def test_closing_bracket_inside_an_array_element_string_does_not_truncate():
    toml = '[tool.ruff.lint]\nextend-select = [\n  "I",\n  "weird]tok",\n  "B",\n]\n'
    assert _find(toml, extend=["I", "B"]) == []


# --- a deferred family reached via a parent prefix / ALL is caught ------------


def test_deferred_family_via_parent_prefix_errors():
    toml = '[tool.ruff.lint]\nextend-select = ["I", "RUF"]\n'
    assert any(
        "RUF022" in e
        for e in _find(toml, extend=["I"], deferred={"RUF022": "semantic order"})
    )


def test_deferred_family_via_ALL_selector_errors():
    toml = '[tool.ruff.lint]\nextend-select = ["ALL"]\n'
    assert any("UP" in e for e in _find(toml, deferred={"UP": "house style"}))


def test_sibling_prefix_does_not_falsely_flag_a_deferred_family():
    # RSE/RET share a first letter with RUF022 but are NOT prefixes of it.
    toml = '[tool.ruff.lint]\nextend-select = ["RSE", "RET"]\n'
    assert (
        _find(toml, extend=["RSE", "RET"], deferred={"RUF022": "semantic order"}) == []
    )


# --- blind spot 1: per-file-ignores had NO consumer at all -------------------
# `grep -rn per_file_ignores scripts/` was empty: practices.json declared the
# carve-outs and nothing read them, so ruff's per-file-ignores could disable any
# rule anywhere and check_M — the gate whose whole job is proving pyproject cannot
# silently loosen the declared policy — reported nothing.


def _find_pfi(text, declared):
    rules = {"ruff": {"extend_select": ["B"], "per_file_ignores": declared}, "mypy": {}}
    errs, _ = cs._ruleset_parity_findings({"rulesets": rules}, text)
    return errs


def test_blanket_per_file_ignore_errors():
    """The whole-corpus off switch: one line silences a family everywhere."""
    toml = (
        '[tool.ruff.lint]\nextend-select = ["B"]\n'
        "[tool.ruff.lint.per-file-ignores]\n"
        '"**/*.py" = ["B904", "BLE001"]\n'
    )
    errs = _find_pfi(toml, {"src/app/**": ["T201"]})
    assert any("**/*.py" in e for e in errs), errs


def test_undeclared_per_file_ignore_pattern_errors():
    toml = (
        '[tool.ruff.lint]\nextend-select = ["B"]\n'
        "[tool.ruff.lint.per-file-ignores]\n"
        '"src/app/**" = ["T201"]\n"secret/**" = ["B904"]\n'
    )
    errs = _find_pfi(toml, {"src/app/**": ["T201"]})
    assert any("secret/**" in e for e in errs), errs


def test_undeclared_code_on_a_declared_pattern_errors():
    """Widening an existing carve-out is the same loosening as inventing one."""
    toml = (
        '[tool.ruff.lint]\nextend-select = ["B"]\n'
        "[tool.ruff.lint.per-file-ignores]\n"
        '"src/app/**" = ["T201", "B904"]\n'
    )
    errs = _find_pfi(toml, {"src/app/**": ["T201"]})
    assert any("B904" in e for e in errs), errs


def test_declared_per_file_ignores_pass():
    toml = (
        '[tool.ruff.lint]\nextend-select = ["B"]\n'
        "[tool.ruff.lint.per-file-ignores]\n"
        '"src/app/**" = ["T201"]\n"scripts/**" = ["T201"]\n'
    )
    assert _find_pfi(toml, {"src/app/**": ["T201"], "scripts/**": ["T201"]}) == []


def test_per_file_ignores_comment_key_is_not_a_pattern():
    """practices.json uses `_comment` keys; they are documentation, not policy."""
    toml = (
        '[tool.ruff.lint]\nextend-select = ["B"]\n'
        '[tool.ruff.lint.per-file-ignores]\n"src/app/**" = ["T201"]\n'
    )
    assert _find_pfi(toml, {"_comment": "why", "src/app/**": ["T201"]}) == []


def test_per_file_ignores_undeclared_is_waivable():
    toml = (
        '[tool.ruff.lint]\nextend-select = ["B"]\n'
        "[tool.ruff.lint.per-file-ignores]\n"
        '"secret/**" = ["B904"]   # practice-ok\n'
    )
    assert _find_pfi(toml, {}) == []


# --- one carve-out, every spelling ruff accepts -----------------------------
# ruff reads a per-file ignore from [lint.per-file-ignores] as a table, an inline
# table or dotted keys, from [lint.extend-per-file-ignores], from the legacy
# top-level keys, and a family off from lint.ignore / lint.extend-ignore. The
# declaration binds each; reading only the table form left the rest open.

_HEAD = '[tool.ruff.lint]\nextend-select = ["B", "I"]\n'
_DECLARED = {"tests/*": ["S101"]}


def _find_forms(text, declared=None):
    rules = {
        "ruff": {
            "extend_select": ["B", "I"],
            "per_file_ignores": _DECLARED if declared is None else declared,
        },
        "mypy": {},
    }
    errs, warns_ = cs._ruleset_parity_findings({"rulesets": rules}, text)
    return errs, warns_


@pytest.mark.parametrize(
    "text",
    [
        _HEAD + 'per-file-ignores = {"**/*.py" = ["B904", "BLE001"]}\n',
        _HEAD + 'per-file-ignores."**/*.py" = ["B904"]\n',
        _HEAD + '"per-file-ignores" = {"**/*.py" = ["B904"]}\n',
        _HEAD + '[tool.ruff.lint.extend-per-file-ignores]\n"**/*.py" = ["B904"]\n',
        _HEAD + 'extend-per-file-ignores = {"**/*.py" = ["B904"]}\n',
        _HEAD + '[tool.ruff.per-file-ignores]\n"**/*.py" = ["B904"]\n',
        _HEAD + '[tool.ruff.extend-per-file-ignores]\n"**/*.py" = ["B904"]\n',
        _HEAD + '[tool.ruff]\nper-file-ignores = {"**/*.py" = ["B904"]}\n',
        'tool.ruff.lint.extend-select = ["B", "I"]\n'
        'tool.ruff.lint.per-file-ignores = {"**/*.py" = ["B904"]}\n',
        _HEAD + '[tool."ruff"."lint"."per-file-ignores"]\n"**/*.py" = ["B904"]\n',
        _HEAD + '[tool.ruff.lint.per-file-ignores]\n"**/*.py" = ["B904"]\n',
    ],
    ids=[
        "inline-table",
        "dotted-key",
        "quoted-key",
        "extend-table",
        "extend-inline",
        "legacy-table",
        "legacy-extend-table",
        "legacy-inline",
        "root-dotted-inline",
        "quoted-header",
        "table-control",
    ],
)
def test_an_undeclared_carve_out_errors_in_every_spelling(text):
    errs, _ = _find_forms(text)
    assert any("**/*.py" in e and "not declared" in e for e in errs), errs


@pytest.mark.parametrize(
    "text",
    [
        _HEAD + 'per-file-ignores = {"tests/*" = ["S101", "B904"]}\n',
        _HEAD
        + '[tool.ruff.lint.extend-per-file-ignores]\n"tests/*" = ["S101", "B904"]\n',
        _HEAD + '[tool.ruff.per-file-ignores]\n"tests/*" = ["B904"]\n',
    ],
    ids=["inline-table", "extend-table", "legacy-table"],
)
def test_an_undeclared_code_on_a_declared_pattern_errors_in_every_spelling(text):
    errs, _ = _find_forms(text)
    assert any("B904" in e and "does not declare" in e for e in errs), errs


@pytest.mark.parametrize(
    "text",
    [
        _HEAD + 'ignore = ["B", "I"]\n',
        _HEAD + 'extend-ignore = ["B904"]\n',
        _HEAD + 'ignore = ["B9"]\n',
        _HEAD + 'ignore = ["ALL"]\n',
        _HEAD + '[tool.ruff]\nignore = ["I001"]\n',
        _HEAD + '[tool.ruff]\nextend-ignore = ["B"]\n',
        'tool.ruff.lint.extend-select = ["B", "I"]\ntool.ruff.lint.ignore = ["B"]\n',
    ],
    ids=[
        "family",
        "extend-ignore",
        "numeric-prefix-member",
        "all",
        "legacy-ignore",
        "legacy-extend-ignore",
        "root-dotted",
    ],
)
def test_ignoring_a_declared_family_errors(text):
    errs, _ = _find_forms(text)
    assert any("ignore" in e and "declared" in e for e in errs), errs


@pytest.mark.parametrize(
    "text",
    [
        _HEAD + 'ignore = ["E501"]\n',
        _HEAD + 'extend-ignore = ["D100", "S101"]\n',
        _HEAD + 'per-file-ignores = {"tests/*" = ["S101"]}\n',
        _HEAD + '[tool.ruff.lint.extend-per-file-ignores]\n"tests/*" = ["S101"]\n',
        _HEAD + '[tool.ruff.per-file-ignores]\n"tests/*" = ["S101"]\n',
        _HEAD + 'per-file-ignores."tests/*" = ["S101"]\n',
        _HEAD + 'ignore = ["B"]  # practice-ok: reason\n',
        _HEAD + 'per-file-ignores = {"**/*.py" = ["B904"]}  # practice-ok: reason\n',
    ],
    ids=[
        "unrelated-family",
        "unrelated-codes",
        "declared-inline",
        "declared-extend",
        "declared-legacy",
        "declared-dotted",
        "waived-ignore",
        "waived-inline",
    ],
)
def test_a_declared_or_waived_or_unrelated_ignore_passes(text):
    assert _find_forms(text) == ([], [])


def test_an_undeclared_inline_carve_out_errors_even_when_nothing_is_declared_for_it():
    """Declaring no per_file_ignores at all still judges lint.ignore, which no
    declaration could excuse."""
    errs, _ = cs._ruleset_parity_findings(
        {"rulesets": {"ruff": {"extend_select": ["B"]}, "mypy": {}}},
        '[tool.ruff.lint]\nextend-select = ["B"]\nignore = ["B"]\n',
    )
    assert any("ignore" in e for e in errs), errs


_NO_READER = "cannot verify ignores without a TOML reader"


def test_without_a_toml_reader_the_other_spellings_are_an_error_not_a_warning(
    monkeypatch,
):
    """Without a parser no key path is judged; the result names the remedy."""
    monkeypatch.setattr(cs, "_toml_reader", lambda: None)
    errs, warns_ = _find_forms(
        _HEAD + '[tool.ruff.lint.per-file-ignores]\n"**/*.py" = ["B904"]\n'
    )
    assert len(errs) == 1, errs
    assert any(_NO_READER in e for e in errs), errs
    assert any("3.11" in e and "tomli" in e for e in errs), errs
    assert warns_ == [], warns_


@pytest.mark.parametrize(
    "text",
    [
        _HEAD + 'per-file-ignores = {"**/*.py" = ["B904"]}\n',
        _HEAD + 'ignore = ["B"]\n',
        _HEAD,
    ],
    ids=["inline-only", "ignore-only", "nothing-to-judge"],
)
def test_without_a_toml_reader_an_input_with_no_table_form_still_fails(
    monkeypatch, text
):
    """The input holds no table-form ignore, so the line reader finds nothing: the
    only thing that can fail it is the missing reader. Unknown is not clean."""
    monkeypatch.setattr(cs, "_toml_reader", lambda: None)
    errs, warns_ = _find_forms(text)
    assert len(errs) == 1 and _NO_READER in errs[0], errs
    assert warns_ == [], warns_


def test_a_pyproject_that_does_not_parse_is_an_error_not_a_pass():
    errs, _ = _find_forms(_HEAD + 'ignore = ["B"\n')
    assert any("does not parse" in e for e in errs), errs


# --- blind spot 2: [[tool.mypy.overrides]] was invisible ---------------------
# _toml_targets normalises every array-of-tables block to the single dotted key
# `tool.mypy.overrides.<flag>`, so all blocks aliased onto one entry and
# _flag_state read it last-writer-wins — while check_M only ever looked at
# `tool.mypy.<flag>`. A per-module `strict = false`, or `ignore_errors = true`,
# was therefore a silent, unreported off switch.


def _find_ovr(text, declared_overrides=None, flags=("strict",)):
    mypy = {"flags": list(flags)}
    if declared_overrides is not None:
        mypy["overrides"] = declared_overrides
    errs, _ = cs._ruleset_parity_findings(
        {"rulesets": {"ruff": {}, "mypy": mypy}}, text
    )
    return errs


_STRICT = "[tool.mypy]\nstrict = true\n"


def test_undeclared_per_module_flag_off_errors():
    toml = _STRICT + '[[tool.mypy.overrides]]\nmodule = ["x.*"]\nstrict = false\n'
    errs = _find_ovr(toml, {})
    assert any("x.*" in e and "strict" in e for e in errs), errs


def test_undeclared_ignore_errors_errors():
    """`ignore_errors` is stronger than `strict = false` — it disables the module."""
    toml = _STRICT + '[[tool.mypy.overrides]]\nmodule = ["y.*"]\nignore_errors = true\n'
    errs = _find_ovr(toml, {})
    assert any("y.*" in e and "ignore_errors" in e for e in errs), errs


def test_declared_per_module_relaxation_passes():
    toml = _STRICT + '[[tool.mypy.overrides]]\nmodule = ["x.*"]\nstrict = false\n'
    assert _find_ovr(toml, {"x.*": ["strict"]}) == []


def test_second_block_is_not_masked_by_the_first():
    """Every block is judged; they must not alias onto one dotted key."""
    toml = (
        _STRICT
        + '[[tool.mypy.overrides]]\nmodule = ["a.*"]\nstrict = false\n'
        + '[[tool.mypy.overrides]]\nmodule = ["b.*"]\nstrict = false\n'
    )
    errs = _find_ovr(toml, {"a.*": ["strict"]})
    assert any("b.*" in e for e in errs), errs
    assert not any("a.*" in e for e in errs), errs


def test_override_relaxation_is_waivable():
    toml = _STRICT + (
        '[[tool.mypy.overrides]]\nmodule = ["z.*"]\nstrict = false   # practice-ok\n'
    )
    assert _find_ovr(toml, {}) == []


def test_override_that_relaxes_nothing_declared_is_silent():
    """A block tuning an UNdeclared flag is not a loosening of declared policy."""
    toml = _STRICT + (
        '[[tool.mypy.overrides]]\nmodule = ["q.*"]\nignore_missing_imports = true\n'
    )
    assert _find_ovr(toml, {}) == []


def test_relaxing_a_strict_component_per_module_errors():
    """`strict` declared, then its components switched off per module, is the same
    loosening spelled differently — mypy's --strict IS that set of flags."""
    toml = _STRICT + (
        '[[tool.mypy.overrides]]\nmodule = ["m.*"]\ndisallow_untyped_defs = false\n'
    )
    errs = _find_ovr(toml, {})
    assert any("m.*" in e and "disallow_untyped_defs" in e for e in errs), errs


def test_declared_strict_component_relaxation_passes():
    toml = _STRICT + (
        '[[tool.mypy.overrides]]\nmodule = ["m.*"]\n'
        "disallow_untyped_defs = false\nwarn_return_any = false\n"
    )
    assert _find_ovr(toml, {"m.*": ["disallow_untyped_defs", "warn_return_any"]}) == []


def test_partially_declared_relaxation_still_errors_on_the_rest():
    toml = _STRICT + (
        '[[tool.mypy.overrides]]\nmodule = ["m.*"]\n'
        "disallow_untyped_defs = false\nwarn_return_any = false\n"
    )
    errs = _find_ovr(toml, {"m.*": ["disallow_untyped_defs"]})
    assert any("warn_return_any" in e for e in errs), errs
    assert not any("disallow_untyped_defs" in e for e in errs), errs


def test_component_relaxation_is_silent_when_strict_is_not_declared():
    """No `strict` in the declared flags means no claim about its components."""
    toml = (
        "[tool.mypy]\nwarn_unreachable = true\n"
        '[[tool.mypy.overrides]]\nmodule = ["m.*"]\ndisallow_untyped_defs = false\n'
    )
    assert _find_ovr(toml, {}, flags=("warn_unreachable",)) == []


@pytest.fixture
def bare_repo(tmp_path, monkeypatch):
    """A root holding only config/practices.json, the gate's state isolated."""
    (tmp_path / "config").mkdir()
    monkeypatch.setattr(cs, "ROOT", str(tmp_path))
    monkeypatch.setattr(cs, "errors", [])
    monkeypatch.setattr(cs, "warnings", [])
    monkeypatch.setattr(cs, "_CONFIG_READ", {})
    monkeypatch.setattr(cs, "_READ_REPORTED", set())
    monkeypatch.setattr(cs.git_tree, "tracked", lambda _root, paths: set(paths))
    monkeypatch.setattr(
        cs.git_tree,
        "candidate_files",
        lambda _root: [
            str(path.relative_to(tmp_path))
            for path in tmp_path.rglob("*")
            if path.is_file()
        ],
    )
    return tmp_path


def test_an_absent_pyproject_with_a_declared_ruleset_is_an_error(bare_repo):
    """Declared rulesets with no pyproject.toml to hold them is a policy nobody
    enforces; copier never prunes pyproject.toml, so the absence is a fault."""
    (bare_repo / "config" / "practices.json").write_text(
        '{"rulesets": {"ruff": {"extend_select": ["E"]}}}', encoding="utf-8"
    )
    cs.check_M()
    assert cs.warnings == [], cs.warnings
    assert len(cs.errors) == 1, cs.errors
    assert cs.errors[0].startswith("pyproject.toml: not found"), cs.errors
    assert "restore it" in cs.errors[0], cs.errors


def test_no_declared_ruleset_and_no_pyproject_is_silent(bare_repo):
    """The other side: with no rulesets there is no policy to hold, so nothing."""
    (bare_repo / "config" / "practices.json").write_text("{}", encoding="utf-8")
    cs.check_M()
    assert cs.errors == [] and cs.warnings == [], (cs.errors, cs.warnings)


# --- an absent declaration means every per-file ignore is an error ------------


def _find_undeclared(text):
    rules = {"ruff": {"extend_select": ["B", "I"]}, "mypy": {}}
    return cs._ruleset_parity_findings({"rulesets": rules}, text)[0]


@pytest.mark.parametrize(
    "text",
    [
        _HEAD + '[tool.ruff.lint.per-file-ignores]\n"tests/*" = ["S101"]\n',
        _HEAD + 'per-file-ignores = {"tests/*" = ["S101"]}\n',
        _HEAD + 'extend-per-file-ignores = {"tests/*" = ["S101"]}\n',
    ],
    ids=["table", "inline", "extend-inline"],
)
def test_a_per_file_ignore_with_no_declaration_at_all_is_an_error(text):
    """rulesets.ruff.per_file_ignores absent is not 'nothing claimed': it is a
    policy that allows no carve-out, so each one present is loosening."""
    errs = _find_undeclared(text)
    assert len(errs) == 1 and "tests/*" in errs[0], errs
    assert "per_file_ignores" in errs[0], errs


def test_a_per_file_ignore_with_no_declaration_is_an_error_without_a_reader(
    monkeypatch,
):
    monkeypatch.setattr(cs, "_toml_reader", lambda: None)
    errs = _find_undeclared(
        _HEAD + '[tool.ruff.lint.per-file-ignores]\n"tests/*" = ["S101"]\n'
    )
    assert len(errs) == 1 and _NO_READER in errs[0], errs
    assert "per_file_ignores" in errs[0], errs


# --- a second configuration file replaces or extends the judged one -----------


def test_a_ruff_extend_key_is_an_error():
    errs = _find_undeclared(_HEAD + '[tool.ruff]\nextend = "other.toml"\n')
    assert len(errs) == 1, errs
    assert "extend" in errs[0] and "pyproject.toml only" in errs[0], errs


def _declare(root):
    (root / "config" / "practices.json").write_text(
        '{"rulesets": {"ruff": {"extend_select": ["E"]}}}', encoding="utf-8"
    )
    (root / "pyproject.toml").write_text(
        '[tool.ruff.lint]\nextend-select = ["E"]\n', encoding="utf-8"
    )


@pytest.mark.parametrize("name", ["ruff.toml", ".ruff.toml"])
@pytest.mark.parametrize("where", ["", "sub/dir/"])
def test_a_ruff_toml_anywhere_is_an_error(bare_repo, name, where):
    """ruff reads the nearest ruff.toml or .ruff.toml and ignores pyproject.toml
    for the files under it, so check_M's judgement would be of a file ruff skips."""
    _declare(bare_repo)
    (bare_repo / where).mkdir(parents=True, exist_ok=True)
    (bare_repo / where / name).write_text("line-length = 200\n", encoding="utf-8")
    cs.check_M()
    assert len(cs.errors) == 1, cs.errors
    assert (where + name) in cs.errors[0], cs.errors
    assert "pyproject.toml only" in cs.errors[0], cs.errors


def test_a_tree_with_no_ruff_toml_adds_no_error(bare_repo):
    _declare(bare_repo)
    cs.check_M()
    assert cs.errors == [] and cs.warnings == [], (cs.errors, cs.warnings)


# --- a malformed declaration is a finding, not a crash ------------------------


@pytest.mark.parametrize(
    "ruff, key",
    [
        ({"extend_select": 1}, "extend_select"),
        ({"extend_select": "B"}, "extend_select"),
        ({"extend_select": ["B", 2]}, "extend_select"),
        ({"extend_select": ["B"], "per_file_ignores": ["x"]}, "per_file_ignores"),
        ({"extend_select": ["B"], "per_file_ignores": {"a": "S1"}}, "per_file_ignores"),
    ],
    ids=["int", "string", "mixed-list", "list-for-map", "string-codes"],
)
def test_a_malformed_ruff_declaration_is_a_finding_naming_its_key(ruff, key):
    errs, _ = cs._ruleset_parity_findings(
        {"rulesets": {"ruff": ruff, "mypy": {}}}, _HEAD
    )
    assert any(
        e.startswith("config/practices.json: rulesets.ruff." + key) for e in errs
    ), errs


def test_a_malformed_mypy_flags_declaration_is_a_finding():
    errs, _ = cs._ruleset_parity_findings(
        {"rulesets": {"ruff": {}, "mypy": {"flags": "strict"}}}, _HEAD
    )
    assert any(e.startswith("config/practices.json: rulesets.mypy.flags") for e in errs)


# --- a waiver or a key is found whatever way TOML spells it -------------------


@pytest.mark.parametrize(
    "text",
    [
        _HEAD
        + '[tool."ruff"."lint"."per-file-ignores"]\n"**/*.py" = ["B904"]  # practice-ok\n',
        _HEAD + '"per-file-ignores" = {"**/*.py" = ["B904"]}  # practice-ok\n',
        _HEAD + 'per-file-ignores . "**/*.py" = ["B904"]  # practice-ok\n',
        _HEAD
        + "[tool.ruff.lint.'per-file-ignores']\n'**/*.py' = ['B904']  # practice-ok\n",
        _HEAD + '"ignore" = ["B"]  # practice-ok\n',
    ],
    ids=[
        "quoted-header",
        "quoted-key",
        "spaced-dots",
        "single-quoted",
        "quoted-ignore",
    ],
)
def test_a_waiver_is_found_under_any_spelling_of_the_key(text):
    assert _find_forms(text) == ([], [])


def test_a_quoted_table_header_still_holds_the_declared_family():
    toml = '[tool."ruff".lint]\nextend-select = ["I"]\n'
    assert _find(toml, extend=["I"]) == []


@pytest.mark.parametrize("header", ['["tool.ruff.lint"]', '[tool."ruff.lint"]'])
def test_literal_dotted_table_is_not_the_ruff_policy(header):
    assert any(
        "absent" in e for e in _find(header + '\nextend-select = ["I"]\n', extend=["I"])
    )


def test_toml_target_paths_keep_literal_dots():
    targets = cs._toml_targets('["tool.ruff.lint"]\nextend-select = ["I"]\n')
    assert ("tool.ruff.lint", "extend-select") in targets
    assert ("tool", "ruff", "lint", "extend-select") not in targets


def test_policy_values_come_from_the_parsed_document():
    text = '[tool.ruff.lint]\nextend-select = ["B"]\n["other=table"]\nextend-select = ["I"]\n'
    assert any("'I'" in error for error in _find(text, extend=["I"]))


@pytest.mark.parametrize(
    "text", ["[tool.ruff]\nline-length = 120\n", 'tool.ruff.lint.ignore = ["ALL"]\n']
)
def test_nested_pyproject_ruff_policy_is_refused(bare_repo, text):
    _declare(bare_repo)
    (bare_repo / "sub").mkdir()
    (bare_repo / "sub/pyproject.toml").write_text(text, encoding="utf-8")
    cs.check_M()
    assert len(cs.errors) == 1, cs.errors
    assert (
        "sub/pyproject.toml" in cs.errors[0] and "pyproject.toml only" in cs.errors[0]
    )


@pytest.mark.parametrize(
    "name,text",
    [
        ("pyproject.toml", '["tool.ruff"]\nx = 1\n'),
        ("pyproject.toml", '[project]\nname = "sub"\n'),
        ("setup.cfg", "[tool.ruff]\n"),
        ("tox.ini", "[tool.ruff]\n"),
    ],
)
def test_other_nested_metadata_is_not_a_ruff_source(bare_repo, name, text):
    _declare(bare_repo)
    (bare_repo / "sub").mkdir()
    (bare_repo / "sub" / name).write_text(text, encoding="utf-8")
    cs.check_M()
    assert cs.errors == []


@pytest.mark.parametrize("comment", ["# ruff: noqa", "  #ruff:  noqa: B904"])
def test_file_level_noqa_is_refused(bare_repo, comment):
    _declare(bare_repo)
    (bare_repo / "module.py").write_text(comment + "\n", encoding="utf-8")
    cs.check_M()
    assert len(cs.errors) == 1, cs.errors
    assert "module.py:1" in cs.errors[0] and "per_file_ignores" in cs.errors[0]


@pytest.mark.parametrize(
    "text",
    [
        'text = """\n# ruff: noqa\n"""\n',
        "x = 1  # ruff: noqa\n",
        "# ruff: noqaAnything\n",
        "# RUFF: noqa\n",
        "# Flake8: noqa\n",
    ],
)
def test_noqa_text_and_inline_comments_are_not_file_level(bare_repo, text):
    _declare(bare_repo)
    (bare_repo / "module.py").write_text(text, encoding="utf-8")
    cs.check_M()
    assert cs.errors == []


def test_file_level_noqa_path_must_match_declared_carve_out(bare_repo):
    _declare(bare_repo)
    (bare_repo / "config/practices.json").write_text(
        '{"rulesets":{"ruff":{"per_file_ignores":{"module.py":["B904"]}}}}',
        encoding="utf-8",
    )
    (bare_repo / "module.py").write_text("# ruff: noqa: B904\n", encoding="utf-8")
    cs.check_M()
    assert cs.errors == []


@pytest.mark.parametrize(
    "comment",
    [
        "# ruff: noqa",
        "# ruff: noqa: I001",
        "# ruff: noqa: B904, I001",
        "# ruff: noqa:",
        "# ruff: noqa: B904,",
        "# ruff: noqa: B904 garbage",
        "# ruff: noqa: B904; I001",
        "# ruff: noqa: B9040",
    ],
)
def test_file_level_noqa_cannot_exceed_declared_codes(bare_repo, comment):
    _declare(bare_repo)
    (bare_repo / "config/practices.json").write_text(
        '{"rulesets":{"ruff":{"per_file_ignores":{"module.py":["B904"]}}}}',
        encoding="utf-8",
    )
    (bare_repo / "module.py").write_text(comment + "\n", encoding="utf-8")
    cs.check_M()
    assert len(cs.errors) == 1, cs.errors
    assert "module.py:1" in cs.errors[0] and "per_file_ignores" in cs.errors[0]


def test_tracked_ruff_sources_are_checked_even_in_a_walk_ignored_directory(bare_repo):
    _declare(bare_repo)
    folder = bare_repo / "node_modules"
    folder.mkdir()
    (folder / "pyproject.toml").write_text("[tool.ruff]\n", encoding="utf-8")
    cs.check_M()
    assert len(cs.errors) == 1 and "node_modules/pyproject.toml" in cs.errors[0], (
        cs.errors
    )


def test_untracked_ruff_sources_are_not_judged(bare_repo, monkeypatch):
    _declare(bare_repo)
    (bare_repo / "module.py").write_text("# ruff: noqa\n", encoding="utf-8")
    monkeypatch.setattr(cs.git_tree, "tracked", lambda _root, _paths: set())
    cs.check_M()
    assert cs.errors == []
