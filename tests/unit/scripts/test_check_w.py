"""
title: Unit — check_structure check_W (every make target declares its effect)
kind: tests
layer: n/a
summary: check_W's rule, pinned: an annotated make target opens its help with an effect label from the closed EFFECT_LABELS vocabulary, written as comma-separated words in canonical order, the same label on every rule that annotates one target; a composite target's label covers what its prerequisites and `$(MAKE)` recursions reach; a [write] target, and any target named with a configured write shape, opens its recipe with `$(WRITE_GUARD)` behind no `-` prefix unless config names it in `write_shape_exempt` with a reason (an exemption that matches nothing, an unshaped, unlabelled or [write] target is stale), a labelled recipe that calls the guard anywhere in any line (a `$$`-escaped reference is text) must be [write], and the guard, read as make stores it (a `#` comment cut off), opens with the `$(if $(findstring i,$(firstword -$(MAKEFLAGS))),$(error ...))` clause, closed, that stops make under `-i`, tests exactly the configured unattended variables, carries no `-` prefix before or after that clause and exits 1; a `.IGNORE` rule, bare, with prerequisites or in an included makefile, is an error at its line. The policy is read from config/project.json `make_targets` and validated before it is used. Area makefiles are held to their header, prefix and include only when the policy names an area directory. Keel's own Makefile passes, and so does the bedrock-platform shape that the rule was ported from. A make_targets policy refusal of a value, member or key name holding an `@` hides it and shows its harmless neighbours as JSON.
"""

import copy
import json
import re
import sys
from pathlib import Path
from typing import Callable, cast

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))

import check_structure as cs  # noqa: E402

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "program", ["make", "gmake", "/usr/bin/make", "/usr/bin/gmake", "$(MAKE)"]
)
@pytest.mark.parametrize(
    "driver", ["", "$(PY) scripts/gate_evidence.py --gate verify -- "]
)
def test_make_program_basenames_are_recursion_edges(program, driver):
    assert cs._recursions(driver + program + " write") == (["write"], [])


@pytest.mark.parametrize(
    "program",
    ["echo", "printf", "true", ":", "/bin/echo", "/usr/bin/printf", "/bin/true"],
)
@pytest.mark.parametrize("make", ["make", "/usr/bin/gmake", "$(MAKE)"])
def test_nonrunning_program_arguments_are_not_recursion_edges(program, make):
    assert cs._recursions(program + " -- " + make + " write") == ([], [])


_POLICY = {
    "unattended_vars": ["CI", "RALPH"],
    "gate_runner_var": "RALPH",
    "gate_effects": ["local", "read"],
    "write_shapes": [],
    "area_dir": None,
    "effect_proof_skip": {},
    "effect_proof_kept_dirs": {
        "XDG_CACHE_HOME": ".cache",
        "XDG_CONFIG_HOME": ".config",
        "XDG_DATA_HOME": ".local/share",
    },
    "write_shape_exempt": {},
    "empty_test_selections": {},
    "gate_vars": ["PY"],
}
# The make-level clause a guard opens with: $(error) aborts make even under -i or
# .IGNORE, where the shell's `exit 1` is ignored. Spelled here, not imported from
# check_structure, so a change to the check's constant shows in this file.
_CLAUSE = (
    "$(if $(findstring i,$(firstword -$(MAKEFLAGS))),$(error refusing $@: make "
    "ignores recipe errors))"
)
_GUARD = (
    "override WRITE_GUARD = " + _CLAUSE + '@if [ -n "$(CI)$(RALPH)" ]; then echo '
    '"refusing $@" >&2; exit 1; fi\n'
)


def _policy(**over):
    p = copy.deepcopy(_POLICY)
    p.update(over)
    return p


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """An empty root with the gate's module state isolated (as test_check_b)."""
    (tmp_path / "config").mkdir()
    monkeypatch.setattr(cs, "ROOT", str(tmp_path))
    monkeypatch.setattr(cs, "errors", [])
    monkeypatch.setattr(cs, "warnings", [])
    monkeypatch.setattr(cs, "_CONFIG_READ", {})
    monkeypatch.setattr(cs, "_READ_REPORTED", set())
    return tmp_path


def _write(root, makefile, policy=None, manifest=None, **more):
    """Makefile text, a make_targets policy (default: keel's shape), extra files."""
    (root / "Makefile").write_text(makefile, encoding="utf-8")
    if manifest is None:
        manifest = {"make_targets": policy if policy is not None else _policy()}
    (root / "config" / "project.json").write_text(
        json.dumps(manifest), encoding="utf-8"
    )
    for relpath, text in more.items():
        path = root / re.sub(r"_mk$", ".mk", relpath.replace("__", "/"))
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


def _run(root, makefile, policy=None, **more):
    _write(root, makefile, policy, **more)
    cs.check_W()
    return cs.errors, cs.warnings


# --- the vacuity control ------------------------------------------------------


@pytest.mark.parametrize(
    "construct,kind",
    [
        ("define BODY\nchild: ## [local] hidden\nendef\n$(eval $(BODY))\n", "eval"),
        ("check: override CI=\n", "target-specific"),
        ("check: RALPH=\n", "target-specific"),
        ("check: WRITE_GUARD=\n", "target-specific"),
        ("%.o: %.c\n\tcompile\n", "pattern"),
        ("check::\n\tother\n", "double-colon"),
        ("check:\n\tother\n", "two recipes"),
    ],
)
def test_unsupported_make_constructs_are_errors(repo, construct, kind):
    errs, _ = _run(repo, "check: artifact.o ## [local] Check\n\tcheck\n" + construct)
    assert any("Makefile:" in e and "cannot judge" in e and kind in e for e in errs), (
        errs
    )


def test_duplicate_recipes_across_includes_are_refused(repo):
    errs, _ = _run(
        repo,
        "check: ## [local] Check\n\tfirst\ninclude extra.mk\n",
        extra_mk="check:\n\tlast\n",
    )
    assert any("extra.mk:1" in e and "two recipes" in e for e in errs), errs


def test_target_effects_returns_include_diagnostics(repo):
    _write(repo, "include $(EXTRA)\ncheck: ## [local] Check\n\tcheck\n")
    _effects, diagnostics = cs.target_effects(str(repo))
    assert diagnostics and "Makefile:1" in diagnostics[0]


def test_target_effects_repeats_unreadable_include_diagnostics(repo):
    _write(repo, "include broken.mk\ncheck: ## [local] Check\n\tcheck\n")
    (repo / "broken.mk").write_bytes(b"\xff")
    for _ in range(2):
        effects, diagnostics = cs.target_effects(str(repo))
        assert effects == {} and diagnostics, (effects, diagnostics)
        assert "broken.mk" in diagnostics[0]


@pytest.mark.parametrize("count,expected", [(1, False), (2, True)])
def test_pattern_rule_exemption_pins_the_occurrence_count(repo, count, expected):
    policy = _policy(
        pattern_rule_exempt={
            "Makefile:%.o": {"reason": "reviewed compiler rule", "count": count}
        }
    )
    errors, _ = _run(repo, "check: ## [local] Check\n%.o: %.c\n\tcompile\n", policy)
    assert bool(errors) is expected, errors
    effects, diagnostics = cs.target_effects(str(repo))
    assert bool(diagnostics) is expected, diagnostics
    if not expected:
        assert effects["check"] == (("local",), None)


def test_unused_pattern_rule_exemption_is_stale(repo):
    policy = _policy(
        pattern_rule_exempt={
            "Makefile:%.o": {"reason": "reviewed compiler rule", "count": 1}
        }
    )
    errors, _ = _run(repo, "check: ## [local] Check\n", policy)
    assert len(errors) == 1 and "stale" in errors[0], errors


@pytest.mark.parametrize(
    "assignment", ["override CI ::=", "RALPH :::=", "PREFIX$(NAME) ="]
)
def test_target_specific_assignment_forms_are_all_unjudgeable(repo, assignment):
    errors, _ = _run(repo, "check: ## [local] Check\ncheck: " + assignment + "\n")
    assert len(errors) == 1 and "target-specific" in errors[0], errors


def test_eval_is_refused_even_inside_a_recipe_shell_comment(repo):
    errors, _ = _run(repo, "check: ## [local] Check\n\t: # $(eval CI=)\n")
    assert len(errors) == 1 and "eval" in errors[0], errors


@pytest.mark.parametrize(
    "entry",
    [
        {"reason": "", "count": 1},
        {"reason": "compiler", "count": True},
        {"reason": "compiler", "count": 0},
        {"reason": "compiler"},
    ],
)
def test_pattern_rule_exemption_needs_a_reason_and_positive_count(entry):
    policy, errors = cs.make_targets_policy(
        {"make_targets": _policy(pattern_rule_exempt={"Makefile:%.o": entry})}
    )
    assert policy is None and errors
    assert "pattern_rule_exempt" in errors[0]


def test_a_labelled_makefile_passes(repo):
    errs, warns = _run(
        repo,
        _GUARD
        + "check: ## [local] Validate\n\tpython3 check.py\n"
        + "fmt: ## [tree] Format\n\truff format\n"
        + "deploy: ## [write] Ship it\n\t$(WRITE_GUARD)\n\tship\n",
    )
    assert errs == [] and warns == []


def test_no_makefile_is_silent_even_without_a_policy(repo):
    cs.check_W()
    assert cs.errors == [] and cs.warnings == []


# --- the label grammar ---------------------------------------------------------


def test_an_annotated_target_without_a_label_errors_naming_the_vocabulary(repo):
    errs, _ = _run(repo, "check: ## Validate structure\n\tx\n")
    assert len(errs) == 1, errs
    assert errs[0].startswith("Makefile:1: `check`"), errs
    assert "no effect label" in errs[0]
    for label in cs.EFFECT_LABELS:
        assert label in errs[0], errs


def test_an_unannotated_target_is_not_this_checks_business(repo):
    assert _run(repo, "check:\n\tx\n") == ([], [])


@pytest.mark.parametrize(
    "help_, labels, text",
    [
        ("[local] Validate", ("local",), "Validate"),
        ("[tree] Format", ("tree",), "Format"),
        ("[tree,read] Install deps", ("tree", "read"), "Install deps"),
        ("[read,cost,write] Everything", ("read", "cost", "write"), "Everything"),
        ("[local] [see docs] text", ("local",), "[see docs] text"),
        ("[local]", ("local",), ""),
    ],
)
def test_a_well_formed_label_parses_to_its_words_and_text(help_, labels, text):
    assert cs.parse_effect_labels(help_) == (labels, text, None)


@pytest.mark.parametrize(
    "help_, problem",
    [
        ("Validate", "no effect label"),
        ("[local Validate", "no effect label"),
        ("[] Validate", "empty"),
        ("[remote] Validate", "'remote' is not an effect label"),
        ("[Local] Validate", "'Local' is not an effect label"),
        ("[read,tree] Validate", "canonical order"),
        ("[tree,tree] Validate", "twice"),
        ("[local,tree] Validate", "`local` stands alone"),
        ("[tree, read] Validate", "' read' is not an effect label"),
        ("[local] [tree] Validate", "second effect label"),
        ("[tree] [cost,write] Validate", "second effect label"),
    ],
    ids=[
        "unlabelled",
        "unclosed",
        "empty",
        "unknown",
        "case",
        "order",
        "duplicate",
        "local-not-alone",
        "space",
        "second-bracket",
        "second-bracket-multi",
    ],
)
def test_a_malformed_label_is_one_error_naming_its_problem(repo, help_, problem):
    labels, _, why = cs.parse_effect_labels(help_)
    assert labels is None and problem in why, why
    errs, _ = _run(repo, "check: ## %s\n\tx\n" % help_)
    assert len(errs) == 1 and problem in errs[0], errs


def test_every_vocabulary_word_has_a_meaning_and_no_meaning_lacks_a_word():
    """make_help's legend and check_W's messages read one owner."""
    assert tuple(word for word, _ in cs.EFFECT_MEANINGS) == cs.EFFECT_LABELS
    assert all(meaning for _, meaning in cs.EFFECT_MEANINGS)


# --- composite targets ----------------------------------------------------------


def test_a_composite_whose_label_misses_a_prerequisites_effect_errors(repo):
    errs, _ = _run(
        repo,
        "verify: check fmt ## [local] All gates\n"
        "check: ## [local] c\n\tc\n"
        "fmt: ## [tree] f\n\tf\n",
    )
    assert len(errs) == 1, errs
    assert "`verify`" in errs[0] and "`fmt`" in errs[0] and "[tree]" in errs[0], errs


def test_a_composite_that_covers_its_prerequisites_passes(repo):
    assert _run(
        repo,
        "all: check fmt ## [tree] Everything\n"
        "check: ## [local] c\n\tc\n"
        "fmt: ## [tree] f\n\tf\n",
    ) == ([], [])


def test_a_recursion_counts_as_a_child(repo):
    errs, _ = _run(
        repo,
        "ci: ## [local] CI\n\t$(MAKE) -s --no-print-directory fmt V=1\n"
        "fmt: ## [tree] f\n\tf\n",
    )
    assert len(errs) == 1 and "`ci`" in errs[0] and "`fmt`" in errs[0], errs


def test_an_effect_reached_through_an_unlabelled_middle_still_counts(repo):
    errs, _ = _run(
        repo,
        "verify: middle ## [local] v\nmiddle: fmt\nfmt: ## [tree] f\n\tf\n",
    )
    assert len(errs) == 1 and "`verify`" in errs[0] and "`fmt`" in errs[0], errs


def test_an_unlabelled_child_with_a_recipe_warns(repo):
    errs, warns = _run(repo, "verify: helper ## [local] v\nhelper:\n\tdo-it\n")
    assert errs == []
    assert len(warns) == 1 and "`helper`" in warns[0] and "`verify`" in warns[0]


@pytest.mark.parametrize(
    "rule",
    [
        "helper: ; echo checked",
        "helper: input ; echo checked # ordinary comment",
        "helper sibling: ; @echo checked",
    ],
)
def test_an_unannotated_inline_recipe_cannot_enter_the_gate(repo, rule):
    errs, _ = _run(repo, rule + "\ncheck: helper ## [local] Check\n")
    assert any(
        "Makefile:1" in e and "recipe after a `;`" in e and "helper" in e for e in errs
    ), errs
    effects, diagnostics = cs.target_effects(str(repo))
    assert effects == {} and diagnostics, (effects, diagnostics)
    assert any("Makefile:1" in e and "recipe after a `;`" in e for e in diagnostics), (
        diagnostics
    )


def test_a_recursion_this_check_cannot_resolve_warns(repo):
    errs, warns = _run(
        repo, "sub: ## [local] s\n\t$(MAKE) -C api all\n\t$(MAKE) $(NEXT)\n"
    )
    assert errs == []
    assert len(warns) == 2 and all("`sub`" in w for w in warns), warns


def test_a_prerequisite_cycle_terminates(repo):
    assert _run(repo, "a: b ## [local] a\nb: a ## [local] b\n") == ([], [])


# --- the write guard -----------------------------------------------------------


def test_a_write_target_without_the_guard_errors(repo):
    errs, _ = _run(repo, _GUARD + "deploy: ## [write] Ship\n\tship\n")
    assert len(errs) == 1 and "$(WRITE_GUARD)" in errs[0], errs


def test_the_guard_must_open_the_recipe(repo):
    errs, _ = _run(
        repo, _GUARD + "deploy: ## [write] Ship\n\techo go\n\t$(WRITE_GUARD)\n"
    )
    assert len(errs) == 1 and "opens" in errs[0], errs


def test_a_write_target_with_no_guard_defined_errors(repo):
    errs, _ = _run(repo, "deploy: ## [write] Ship\n\t$(WRITE_GUARD)\n\tship\n")
    assert len(errs) == 1 and "never defined" in errs[0], errs


def test_a_shaped_target_must_be_labelled_write(repo):
    errs, _ = _run(
        repo,
        _GUARD + "db-apply: ## [tree] Apply\n\t$(WRITE_GUARD)\n\tx\n",
        _policy(write_shapes=["-apply"]),
    )
    assert len(errs) == 1 and "`db-apply`" in errs[0] and "-apply" in errs[0], errs


def test_a_shaped_target_must_open_with_the_guard_even_unlabelled(repo):
    errs, _ = _run(repo, _GUARD + "db-apply:\n\tx\n", _policy(write_shapes=["-apply"]))
    assert any("`db-apply`" in e and "[write]" in e for e in errs), errs
    assert any("`db-apply`" in e and "$(WRITE_GUARD)" in e for e in errs), errs


def test_with_shapes_configured_a_write_target_must_be_shaped(repo):
    errs, _ = _run(
        repo,
        _GUARD + "deploy: ## [write] Ship\n\t$(WRITE_GUARD)\n\tship\n",
        _policy(write_shapes=["-apply", "-destroy"]),
    )
    assert len(errs) == 1 and "-apply" in errs[0] and "-destroy" in errs[0], errs


# --- the converse: a recipe that calls the guard is a write ------------------------


@pytest.mark.parametrize(
    "recipe",
    [
        "\t$(WRITE_GUARD)\n\tlook\n",
        "\techo first\n\t@$(WRITE_GUARD)\n",
        "\t${WRITE_GUARD}\n\tlook\n",
        "\t$(WRITE_GUARD) && look\n",
        "\t$(WRITE_GUARD); look\n",
        "\t$(WRITE_GUARD) \n\tlook\n",
        "\tlook && ${WRITE_GUARD}\n",
        "\t$$$(WRITE_GUARD)\n",
    ],
    ids=[
        "first-line",
        "later-line",
        "brace-spelling",
        "and-chained",
        "semicolon-chained",
        "trailing-blank",
        "after-a-command",
        "escaped-dollar-then-call",
    ],
)
def test_a_guarded_recipe_must_be_labelled_write(repo, recipe):
    """The guard refuses CI and gate runs, so a [read] target that calls it is a
    target the gate runner admits and the guard then kills: the label lies."""
    errs, _ = _run(repo, _GUARD + "platform-look: ## [read] Look\n" + recipe)
    assert len(errs) == 1, errs
    assert errs[0].startswith("Makefile:2: `platform-look` runs $(WRITE_GUARD)")
    assert "labelled [read]" in errs[0] and "[write]" in errs[0], errs


@pytest.mark.parametrize(
    "recipe",
    ["\t@echo '$$(WRITE_GUARD)'\n", "\t@echo $$$$(WRITE_GUARD)\n"],
    ids=["escaped", "twice-escaped"],
)
def test_an_escaped_guard_reference_is_text_not_a_call(repo, recipe):
    """make turns `$$` into a literal `$`, so `$$(WRITE_GUARD)` reaches the shell
    as text and the guard never runs: no write to label."""
    assert _run(repo, _GUARD + "platform-look: ## [read] Look\n" + recipe) == ([], [])


@pytest.mark.parametrize(
    "call, runs", [("$$(TEXT)", False), ("$(TEXT)", True), ("$$$(TEXT)", True)]
)
def test_a_paired_dollar_before_a_variable_expands_nothing(repo, call, runs):
    """make reads dollars in pairs from the left, so only an odd run calls."""
    look = "platform-look: ## [read] Look\n\t@echo %s\n" % call
    errs, _ = _run(repo, _GUARD + "TEXT = $(WRITE_GUARD)\n" + look)
    assert bool(errs) is runs, errs


def test_an_unlabelled_guarded_recipe_is_this_checks_label_rule_not_the_converse(repo):
    """With no annotation there is no label to contradict."""
    assert _run(repo, _GUARD + "look:\n\t$(WRITE_GUARD)\n\tlook\n") == ([], [])


# --- write_shape_exempt: a write-shaped target that is not a write -----------------

_EXEMPT_REASON = "rewrites the working tree from a paid review, never shared state"


def test_without_an_exemption_a_shaped_non_write_target_errors(repo):
    errs, _ = _run(
        repo,
        _GUARD + "doc-review-apply: ## [tree,cost] Apply the review\n\tx\n",
        _policy(write_shapes=["-apply"]),
    )
    assert any("named like a write" in e for e in errs), errs


def test_an_exemption_lets_a_named_target_keep_its_label(repo):
    errs, warns = _run(
        repo,
        _GUARD + "doc-review-apply: ## [tree,cost] Apply the review\n\tx\n",
        _policy(
            write_shapes=["-apply"],
            write_shape_exempt={"doc-review-apply": _EXEMPT_REASON},
        ),
    )
    assert errs == [] and warns == []


def test_an_exemption_is_per_target_not_per_shape(repo):
    errs, _ = _run(
        repo,
        _GUARD
        + "doc-review-apply: ## [tree,cost] Apply the review\n\tx\n"
        + "db-apply: ## [tree] Apply\n\tx\n",
        _policy(
            write_shapes=["-apply"],
            write_shape_exempt={"doc-review-apply": _EXEMPT_REASON},
        ),
    )
    assert errs and all("`db-apply`" in e for e in errs), errs


def test_a_guarded_exempt_target_is_still_an_error(repo):
    """An exemption says the target is not a write; a guard says it is."""
    errs, _ = _run(
        repo,
        _GUARD + "doc-review-apply: ## [tree,cost] Apply\n\t$(WRITE_GUARD)\n\tx\n",
        _policy(
            write_shapes=["-apply"],
            write_shape_exempt={"doc-review-apply": _EXEMPT_REASON},
        ),
    )
    assert len(errs) == 1 and "runs $(WRITE_GUARD)" in errs[0], errs
    assert "labelled [tree,cost]" in errs[0], errs


@pytest.mark.parametrize(
    "makefile, name, tail",
    [
        ("check: ## [local] c\n\tc\n", "gone-apply", "which no makefile defines"),
        (
            "check: ## [local] c\n\tc\n",
            "check",
            "which no write_shapes suffix matches",
        ),
        ("db-apply:\n\tx\n", "db-apply", "which carries no effect label"),
        (
            "db-apply: ## [write] Apply\n\t$(WRITE_GUARD)\n\tx\n",
            "db-apply",
            "which is already [write]",
        ),
    ],
    ids=["undefined", "unshaped", "unlabelled", "already-write"],
)
def test_a_stale_exemption_is_an_error(repo, makefile, name, tail):
    errs, _ = _run(
        repo,
        _GUARD + makefile,
        _policy(write_shapes=["-apply"], write_shape_exempt={name: _EXEMPT_REASON}),
    )
    head = "config/project.json: make_targets.write_shape_exempt names `%s`" % name
    stale = [e for e in errs if e.startswith(head)]
    assert len(stale) == 1 and tail in stale[0], errs


def test_stale_exemptions_are_reported_sorted_by_name(repo):
    errs, _ = _run(
        repo,
        _GUARD + "check: ## [local] c\n\tc\n",
        _policy(
            write_shapes=["-apply"],
            write_shape_exempt={"zz-apply": "r", "check": "r", "aa-apply": "r"},
        ),
    )
    named = [
        re.search(r"write_shape_exempt names `([^`]+)`", e).group(1)
        for e in errs
        if "write_shape_exempt names" in e
    ]
    assert named == ["aa-apply", "check", "zz-apply"], errs


@pytest.mark.parametrize(
    "guard, missing",
    [
        (
            "override WRITE_GUARD = "
            + _CLAUSE
            + '@if [ -n "$(CI)" ]; then exit 1; fi\n',
            "RALPH",
        ),
        (
            "override WRITE_GUARD = "
            + _CLAUSE
            + '@if [ -n "$(RALPH)" ]; then exit 1; fi\n',
            "CI",
        ),
        (
            "override WRITE_GUARD = "
            + _CLAUSE
            + '@if [ -n "$(CI)$(RALPH)" ]; then false; fi\n',
            "exit 1",
        ),
    ],
)
def test_a_guard_that_misses_a_configured_refusal_errors(repo, guard, missing):
    errs, _ = _run(repo, guard + "check: ## [local] c\n\tc\n")
    assert len(errs) == 1 and "WRITE_GUARD" in errs[0] and missing in errs[0], errs


@pytest.mark.parametrize(
    "guard",
    [
        "override WRITE_GUARD = "
        + _CLAUSE
        + '@if [ -n "$$CI$${RALPH}" ]; then exit 1; fi\n',
        "override WRITE_GUARD = "
        + _CLAUSE
        + '@if [ -n "${CI}" ] || [ -n "$(RALPH)" ]; then \\\n\texit 1; fi\n',
    ],
    ids=["shell-vars", "continued"],
)
def test_every_spelling_of_a_variable_counts(repo, guard):
    assert _run(repo, guard + "check: ## [local] c\n\tc\n") == ([], [])


@pytest.mark.parametrize("spelling", ["$(%s)", "${%s}", "$$%s", "$${%s}"])
def test_unattended_variable_names_cannot_change_the_regex(spelling: str) -> None:
    guard_findings = cast(
        Callable[[list[tuple[str, str]], list[str]], tuple[str | None, list[str]]],
        cs._guard_findings,
    )
    guard = (
        "override WRITE_GUARD = "
        + _CLAUSE
        + '@if [ -n "'
        + spelling % "CI"
        + '" ]; then exit 1; fi\n'
    )
    _, errs = guard_findings([("Makefile", guard)], ["CI", "C."])
    assert len(errs) == 1 and "misses C." in errs[0], errs
    # The unbraced shell form only permits identifiers, so it has no literal control.
    if spelling != "$$%s":
        literal = guard.replace(spelling % "CI", spelling % "C.")
        assert guard_findings([("Makefile", literal)], ["C."]) == ("Makefile", [])


@pytest.mark.parametrize(
    "line",
    ["\t-$(WRITE_GUARD)\n", "\t@-$(WRITE_GUARD)\n", "\t- $(WRITE_GUARD)\n"],
    ids=["dash", "at-dash", "dash-space"],
)
def test_a_guard_whose_failure_make_ignores_errors(repo, line):
    """`-` tells make to carry on past the guard's `exit 1`, so the [write]
    recipe runs under CI anyway (measured: `Error 1 (ignored)`, rc 0)."""
    errs, _ = _run(repo, _GUARD + "deploy: ## [write] Ship\n" + line + "\tship\n")
    assert len(errs) == 1 and "`-`" in errs[0] and "`deploy`" in errs[0], errs


@pytest.mark.parametrize("line", ["\t@$(WRITE_GUARD)\n", "\t+${WRITE_GUARD}\n"])
def test_a_guard_line_with_a_harmless_prefix_passes(repo, line):
    assert _run(repo, _GUARD + "deploy: ## [write] Ship\n" + line + "\tship\n") == (
        [],
        [],
    )


# --- every definition of the guard is judged, not the first -------------------
# make uses the last assignment, and a target-specific or \`override\` one beats
# it for the targets it names, so a guard that is sound where it first appears
# can be disarmed by a later line in the same file or in an included makefile.

_LATE = "check: ## [local] c\n\tc\n"


@pytest.mark.parametrize(
    "late",
    [
        "WRITE_GUARD = :\n",
        "WRITE_GUARD =\n",
        "WRITE_GUARD := :\n",
        "WRITE_GUARD ::= :\n",
        "WRITE_GUARD ?= :\n",
        "WRITE_GUARD += :\n",
        "WRITE_GUARD != true\n",
        "override WRITE_GUARD = :\n",
        "export WRITE_GUARD = :\n",
        "check: WRITE_GUARD := :\n",
        "check: override WRITE_GUARD = :\n",
        "%: WRITE_GUARD = :\n",
        "a b: export WRITE_GUARD += :\n",
        "undefine WRITE_GUARD\n",
        "override undefine WRITE_GUARD\n",
        "define WRITE_GUARD\n:\nendef\n",
        "ifdef CI\nWRITE_GUARD = :\nendif\n",
        "WRITE_GUARD \\\n= :\n",
        "$(eval WRITE_GUARD = :)\n",
        "MAKEFLAGS += WRITE_GUARD=:\n",
    ],
    ids=[
        "equals-empty-colon",
        "equals-empty",
        "simple",
        "posix-simple",
        "conditional",
        "append",
        "shell",
        "override",
        "export",
        "target-specific",
        "target-specific-override",
        "pattern-specific",
        "multi-target-append",
        "undefine",
        "override-undefine",
        "define-block",
        "inside-a-conditional",
        "continued-name",
        "eval",
        "makeflags",
    ],
)
def test_a_later_definition_of_the_guard_that_is_not_the_guard_errors(repo, late):
    """The guard is sound at line 1; the line after it must not undo that, in
    whichever form make would read it."""
    errs, _ = _run(repo, _GUARD + late + _LATE)
    assert len(errs) == 1, errs
    at = 2 + next(i for i, ln in enumerate(late.splitlines()) if "WRITE_GUARD" in ln)
    assert errs[0].startswith("Makefile:%d:" % at) and "WRITE_GUARD" in errs[0], errs


def test_a_definition_in_an_included_makefile_errors(repo):
    errs, _ = _run(
        repo,
        _GUARD + "include more.mk\n" + _LATE,
        more_mk="WRITE_GUARD = :\n",
    )
    assert len(errs) == 1, errs
    assert errs[0].startswith("more.mk:1:") and "WRITE_GUARD" in errs[0], errs


def test_a_definition_before_the_sound_one_errors_too(repo):
    errs, _ = _run(repo, "WRITE_GUARD = :\n" + _GUARD + _LATE)
    assert len(errs) >= 1 and all("WRITE_GUARD" in e for e in errs), errs
    assert errs[0].startswith("Makefile:1:"), errs


def test_a_second_definition_that_is_itself_sound_errors_as_a_repeat(repo):
    """The guard is defined exactly once: a repeat, even a sound one, is a second
    place that could be edited out of step with the first."""
    errs, _ = _run(repo, _GUARD + _GUARD + _LATE)
    assert len(errs) == 1, errs
    assert errs[0].startswith("Makefile:2:") and "once" in errs[0], errs


# --- what the reader does not model is an error, not a pass -------------------
# The reader here is a few regular expressions, not make. A construct it does not
# model could hide a target's recipe, its label or the guard itself, so each one
# is an error naming file and line, never a silent pass.

_WRITE_DEPLOY = "deploy: ## [write] Ship\n\t$(WRITE_GUARD)\n\tship\n"


def test_an_inline_recipe_after_a_semicolon_on_an_annotated_rule_errors(repo):
    """`deploy: ; echo sent ## [write] Ship` is a recipe on the rule line: the
    reader saw prerequisites and an empty recipe, so no guard was demanded."""
    errs, _ = _run(repo, _GUARD + "deploy: ; echo sent ## [write] Ship\n")
    assert len(errs) == 1, errs
    assert errs[0].startswith("Makefile:2:") and "deploy" in errs[0], errs
    assert "';'" in errs[0] or "`;`" in errs[0], errs


@pytest.mark.parametrize("annotated", [False, True])
@pytest.mark.parametrize("suffix", ["", " ", "\t  "])
def test_empty_inline_recipe_keeps_effects(repo, annotated, suffix):
    label = " ## [local] Force" if annotated else ""
    errs, _ = _run(
        repo,
        "FORCE:" + label + "\nFORCE: ;" + suffix + "\ncheck: FORCE ## [local] Check\n",
    )
    assert errs == []
    effects, diagnostics = cs.target_effects(str(repo))
    assert diagnostics == []
    assert effects["check"] == (("local",), None)


@pytest.mark.parametrize("annotated", [False, True])
@pytest.mark.parametrize("recipe", ["# shell comment", "echo checked", ";"])
def test_nonempty_inline_recipe_refused(repo, annotated, recipe):
    label = "FORCE: ## [local] Force\n" if annotated else ""
    errs, _ = _run(
        repo, label + "FORCE: ; " + recipe + "\ncheck: FORCE ## [local] Check\n"
    )
    assert any("recipe after a `;`" in error for error in errs)
    effects, diagnostics = cs.target_effects(str(repo))
    assert effects == {} and diagnostics


@pytest.mark.parametrize(
    "rule",
    [
        r"helper: a\#b ; rm -rf out",
        "helper: a( ; rm -rf out",
        "helper: $$( ; rm -rf out",
        "helper: $(X #) dep ; rm -rf out",
    ],
)
def test_no_prerequisite_text_hides_an_inline_recipe(repo, rule):
    """An escaped hash or a lone bracket is not a comment or a reference, so the
    recipe behind it is still refused."""
    errs, _ = _run(repo, rule + "\ncheck: helper ## [local] Check\n")
    assert any("Makefile:1" in e and "recipe after a `;`" in e for e in errs), errs
    effects, diagnostics = cs.target_effects(str(repo))
    assert effects == {} and diagnostics, (effects, diagnostics)


@pytest.mark.parametrize(
    "rule", ["helper: ${X:)=} ; rm -rf out", 'helper: ; printf "%s: x" a']
)
def test_an_inline_recipe_another_judge_names_first_is_still_refused(repo, rule):
    errs, _ = _run(repo, rule + "\ncheck: helper ## [local] Check\n")
    assert any("Makefile:1" in e for e in errs), errs
    effects, diagnostics = cs.target_effects(str(repo))
    assert effects == {} and diagnostics, (effects, diagnostics)


@pytest.mark.parametrize(
    "body", [r"a\\# x ; y", r"a\;b", "$(X ;) dep", "${X ;} dep # a ; b"]
)
def test_a_commented_escaped_or_referenced_semicolon_opens_no_recipe(body):
    found = []
    cs.make_target_rules("helper: " + body + "\n", unmodelled=found)
    assert found == []


def test_a_semicolon_inside_a_function_call_is_not_an_inline_recipe(repo):
    errs, _ = _run(
        repo, _GUARD + "check: $(shell a;b) ## [local] Validate\n\tpython3 check.py\n"
    )
    assert errs == [], errs


def test_a_recipeprefix_assignment_errors_at_its_line(repo):
    """.RECIPEPREFIX changes the character that opens a recipe, so every recipe
    after it is invisible to the reader."""
    errs, _ = _run(repo, _GUARD + ".RECIPEPREFIX = >\n" + _LATE)
    assert len(errs) == 1, errs
    assert errs[0].startswith("Makefile:2:") and "RECIPEPREFIX" in errs[0], errs


def test_an_include_named_through_a_variable_is_an_error_here(repo):
    """An included file could hold a second WRITE_GUARD, so a file this walk
    cannot name is one it cannot judge."""
    errs, _ = _run(repo, _GUARD + "include $(EXTRA)\n" + _LATE)
    assert len(errs) == 1, errs
    assert "include $(EXTRA)" in errs[0] and "Makefile:2" in errs[0], errs


def test_an_include_named_through_a_wildcard_is_an_error_here(repo):
    errs, _ = _run(repo, _GUARD + "-include extra/*.mk\n" + _LATE)
    assert len(errs) == 1 and "Makefile:2" in errs[0], errs


def test_check_p_errors_on_an_include_it_cannot_expand(repo):
    _write(repo, "include $(EXTRA)\nhelp:\n\t@true\n")
    cs.check_P()
    assert len(cs.errors) == 1 and "include $(EXTRA)" in cs.errors[0], cs.errors
    assert not any("include" in w for w in cs.warnings), cs.warnings


@pytest.mark.parametrize(
    "block",
    [
        "ifeq (a,b)\n{guard}endif\n",
        "ifdef CI\n{guard}else\n{guard}endif\n",
        "ifneq (a,b)\nifdef X\n{guard}endif\nendif\n",
    ],
    ids=["inactive-branch", "both-branches", "nested"],
)
def test_a_guard_defined_inside_a_conditional_errors(repo, block):
    """A sound definition in a branch make does not take is not a guard, and the
    reader counts it as one."""
    text = block.replace("{guard}", _GUARD) + _WRITE_DEPLOY
    errs, _ = _run(repo, text)
    assert errs and all("Makefile:" in e and "WRITE_GUARD" in e for e in errs), errs
    assert any("conditional" in e for e in errs), errs


def test_a_guard_outside_a_conditional_that_follows_one_is_fine(repo):
    text = "ifdef X\nA = 1\nendif\n" + _GUARD + _WRITE_DEPLOY
    assert _run(repo, text) == ([], [])


@pytest.mark.parametrize(
    "guard",
    [
        _GUARD.replace("override WRITE_GUARD = ", "WRITE_GUARD = "),
        _GUARD.replace("override WRITE_GUARD = ", "WRITE_GUARD := "),
        _GUARD.replace("override WRITE_GUARD = ", "WRITE_GUARD ?= "),
        _GUARD.replace("override WRITE_GUARD = ", "override WRITE_GUARD ?= "),
        _GUARD.replace("override WRITE_GUARD = ", "export WRITE_GUARD = "),
    ],
    ids=["plain", "simple", "conditional-assign", "override-conditional", "export"],
)
def test_a_guard_that_a_command_line_or_make_e_could_replace_errors(repo, guard):
    """A value on make's command line, or in the environment under `make -e`,
    replaces a plain or `?=` definition; only `override` outranks both."""
    errs, _ = _run(repo, guard + _WRITE_DEPLOY)
    assert len(errs) == 1, errs
    assert errs[0].startswith("Makefile:1:") and "override" in errs[0], errs


def test_an_override_with_simple_expansion_is_a_sound_guard(repo):
    guard = _GUARD.replace("override WRITE_GUARD = ", "override WRITE_GUARD := ")
    assert _run(repo, guard + _WRITE_DEPLOY) == ([], [])


def test_a_makefile_that_cannot_be_read_is_an_error_not_a_pass(repo):
    """An override could sit in a file the walk could not read, so the check
    cannot call the guard sound: it says which file and what to do."""
    _write(repo, _GUARD + "include more.mk\n" + _LATE)
    (repo / "more.mk").write_bytes(b"\xff\xfe WRITE_GUARD = :\n")
    cs.check_W()
    assert any("more.mk" in e for e in cs.errors), cs.errors


@pytest.mark.parametrize(
    "text",
    [
        "# WRITE_GUARD = :\n",
        "X_WRITE_GUARD = :\n",
        "WRITE_GUARD_NOTE = :\n",
        "helper: ## [local] c\n\tWRITE_GUARD=: true\n",
        "define OTHER\nWRITE_GUARD = :\nendef\n",
        "X = $(WRITE_GUARD)\n",
        "export WRITE_GUARD\n",
    ],
    ids=[
        "comment",
        "longer-name",
        "name-prefix",
        "recipe-shell-prefix",
        "inside-another-define",
        "a-reference",
        "bare-export",
    ],
)
def test_text_that_is_not_a_definition_of_the_guard_passes(repo, text):
    assert _run(repo, _GUARD + text + _LATE) == ([], [])


def test_a_guard_given_as_a_continued_name_does_not_crash_the_gate(repo):
    """The unfolded text matched where the raw text did not, and the line number
    was read off a missing match."""
    guard = _GUARD.replace("override WRITE_GUARD = ", "override WRITE_GUARD \\\n= ", 1)
    assert _run(repo, guard + _LATE) == ([], [])


@pytest.mark.parametrize(
    "guard",
    [
        _GUARD.replace(_CLAUSE + "@if", _CLAUSE + "-@if"),
        _GUARD.replace(
            "override WRITE_GUARD = " + _CLAUSE, "override WRITE_GUARD = -" + _CLAUSE
        ),
    ],
    ids=["after-the-clause", "before-the-clause"],
)
def test_a_guard_definition_that_ignores_its_own_failure_errors(repo, guard):
    """make strips the prefix after expanding the line, so a `-` before the
    clause, which expands to nothing, still lands on the shell's `exit 1`."""
    errs, _ = _run(repo, guard + "check: ## [local] c\n\tc\n")
    assert len(errs) == 1 and "WRITE_GUARD" in errs[0] and "`-`" in errs[0], errs


@pytest.mark.parametrize(
    "guard",
    [
        'override WRITE_GUARD = @if [ -n "$(CI)$(RALPH)" ]; then echo "refusing $@" >&2; '
        "exit 1; fi\n",
        "override WRITE_GUARD = $(if $(findstring i,$(MAKEFLAGS)),$(error no))@if "
        '[ -n "$(CI)$(RALPH)" ]; then exit 1; fi\n',
        "override WRITE_GUARD = $(if $(findstring i,$(firstword -$(MAKEFLAGS))),$(warning no))"
        '@if [ -n "$(CI)$(RALPH)" ]; then exit 1; fi\n',
    ],
    ids=["shell-only", "whole-makeflags", "warning-not-error"],
)
def test_a_guard_without_the_ignore_errors_clause_errors(repo, guard):
    """Under -i or .IGNORE make ignores the shell's `exit 1`, so a guard that
    refuses only in the shell lets the write run (measured: `Error 1 (ignored)`,
    rc 0). Testing the whole of MAKEFLAGS matches a long option such as
    --no-print-directory, and $(warning) refuses nothing."""
    errs, _ = _run(repo, guard + "check: ## [local] c\n\tc\n")
    assert len(errs) == 1, errs
    assert errs[0].startswith("Makefile:1: WRITE_GUARD does not refuse"), errs
    assert "$(if $(findstring i,$(firstword -$(MAKEFLAGS))),$(error" in errs[0], errs


def test_a_guard_whose_clause_never_closes_errors(repo):
    guard = (
        "override WRITE_GUARD = "
        + _CLAUSE[:-1]
        + '@if [ -n "$(CI)$(RALPH)" ]; then exit 1; fi\n'
    )
    errs, _ = _run(repo, guard + "check: ## [local] c\n\tc\n")
    assert len(errs) == 1 and "never closes" in errs[0], errs


@pytest.mark.parametrize(
    "makefile, extra, where",
    [
        (_GUARD + "check: ## [local] c\n\tc\n.IGNORE:\n", {}, "Makefile:4:"),
        (_GUARD + ".IGNORE: check\ncheck: ## [local] c\n\tc\n", {}, "Makefile:2:"),
        (
            _GUARD + "include extra.mk\ncheck: ## [local] c\n\tc\n",
            {"extra_mk": "# an included makefile\n.IGNORE :\n"},
            "extra.mk:2:",
        ),
    ],
    ids=["bare", "with-prerequisites", "in-an-included-makefile"],
)
def test_an_ignore_special_target_errors(repo, makefile, extra, where):
    """A bare `.IGNORE:` makes every recipe ignore its errors; `.IGNORE: w`
    does it for w and leaves MAKEFLAGS alone (measured), so only a static check
    can refuse it."""
    errs, _ = _run(repo, makefile, **extra)
    assert len(errs) == 1, errs
    assert errs[0].startswith(where), errs
    assert ".IGNORE" in errs[0] and "delete the .IGNORE rule" in errs[0], errs


def test_a_guard_whose_refusal_is_a_make_comment_errors(repo):
    """Everything after an unescaped `#` in a make assignment is a comment, so
    this guard is `@true` and never refuses."""
    errs, _ = _run(
        repo,
        "override WRITE_GUARD = " + _CLAUSE + "@true # $(CI) $(RALPH) exit 1\n"
        "d-apply: ## [write] x\n\t$(WRITE_GUARD)\n\techo hi\n",
    )
    assert len(errs) == 1 and "CI" in errs[0] and "exit 1" in errs[0], errs


def test_a_guard_testing_a_variable_config_omits_errors(repo):
    """The names live in two places (Makefile, config); check_W holds them equal
    in both directions, so a variable only the Makefile tests is never untested."""
    errs, _ = _run(
        repo,
        "override WRITE_GUARD = "
        + _CLAUSE
        + '@if [ -n "$(CI)$(RALPH)$(NIGHTLY)" ]; then echo "$(MSG)"; '
        "exit 1; fi\ncheck: ## [local] c\n\tc\n",
    )
    assert len(errs) == 1 and "NIGHTLY" in errs[0] and "MSG" not in errs[0], errs


def test_the_guards_variables_come_from_config_not_from_the_check(repo):
    errs, _ = _run(
        repo,
        _GUARD + "check: ## [local] c\n\tc\n",
        _policy(unattended_vars=["CI", "RALPH", "BUILD_BOT"]),
    )
    assert len(errs) == 1 and "BUILD_BOT" in errs[0], errs


# --- one target, one label ------------------------------------------------------


def test_a_target_annotated_twice_with_different_labels_errors(repo):
    """make merges the two rules into one target; keeping only the first label
    would hide the wider effect (measured: [local] then [write] passed)."""
    errs, _ = _run(
        repo,
        _GUARD + "publish: ## [local] checks\npublish: ## [write] pushes\n\techo P\n",
    )
    assert any("`publish`" in e and "[local]" in e and "[write]" in e for e in errs), (
        errs
    )


def test_a_target_annotated_twice_with_one_label_passes(repo):
    assert _run(repo, "a: ## [local] one\na: ## [local] two\n\tx\n") == ([], [])


# --- the policy -------------------------------------------------------------------


def _policy_errors(value):
    _, errs = cs.make_targets_policy({"make_targets": value})
    return errs


def test_keels_policy_shape_is_valid():
    policy, errs = cs.make_targets_policy({"make_targets": _policy()})
    assert errs == [] and policy["gate_runner_var"] == "RALPH"


def test_a_missing_policy_block_is_an_error_when_a_makefile_exists(repo):
    _write(repo, "check: ## [local] c\n\tc\n", manifest={"name": "x"})
    cs.check_W()
    assert len(cs.errors) == 1 and "make_targets" in cs.errors[0], cs.errors


@pytest.mark.parametrize("key", sorted(_POLICY))
def test_every_policy_key_is_required(key):
    p = _policy()
    del p[key]
    errs = _policy_errors(p)
    assert len(errs) == 1 and key in errs[0], errs


def test_the_gate_runners_limits_are_optional_and_kept_when_set():
    """scripts/config_loader.py KEYS defaults the two limits, so a policy without
    them is valid; one that sets them hands them on to the gate runner."""
    policy, errs = cs.make_targets_policy({"make_targets": _policy()})
    assert errs == [] and "gate_timeout_seconds" not in policy, (errs, policy)
    policy, errs = cs.make_targets_policy(
        {"make_targets": _policy(gate_timeout_seconds=60, gate_stop_grace_seconds=2)}
    )
    assert errs == [], errs
    assert (policy["gate_timeout_seconds"], policy["gate_stop_grace_seconds"]) == (
        60,
        2,
    )


@pytest.mark.parametrize(
    "over, expect",
    [
        ({"gate_timeout_seconds": 0}, "gate_timeout_seconds is 0"),
        ({"gate_timeout_seconds": True}, "gate_timeout_seconds is true"),
        (
            {"gate_stop_grace_seconds": "10"},
            'gate_stop_grace_seconds is "10"; accepted: an integer with a value from 1 to 3600',
        ),
        ({"gate_stop_grace_seconds": -1}, "gate_stop_grace_seconds is -1"),
        ({"gate_timeout_second": 60}, 'unknown key "gate_timeout_second"'),
        (
            {"gate_timeout_seconds": 604801},
            "gate_timeout_seconds is 604801; accepted: an integer with a value "
            "from 1 to 604800",
        ),
        ({"gate_stop_grace_seconds": 3601}, "a value from 1 to 3600"),
        (
            {"gate_timeout_seconds": 10**400},
            "gate_timeout_seconds is <hidden: length 401>",
        ),
    ],
    ids=[
        "zero",
        "bool",
        "string",
        "negative",
        "typo",
        "past-week",
        "past-hour",
        "huge",
    ],
)
def test_a_bad_gate_runner_limit_is_one_error_naming_it(over, expect):
    errs = _policy_errors(_policy(**over))
    assert len(errs) == 1 and expect in errs[0], errs


@pytest.mark.parametrize(
    "over, expect",
    [
        ({"unknown": 1}, "unknown"),
        ({"unattended_vars": ["CI", "RALPH", "BOT\n"]}, "unattended_vars"),
        ({"gate_runner_var": "RALPH\n"}, "gate_runner_var"),
        ({"write_shapes": ["-apply\n"]}, "write_shapes"),
        ({"area_dir": "mk\n"}, "area_dir"),
        (
            {"effect_proof_kept_dirs": {"CACHE_HOME\n": ".cache"}},
            "effect_proof_kept_dirs",
        ),
        (
            {"empty_test_selections": {"unit\n": "no tests by design"}},
            "empty_test_selections",
        ),
        ({"gate_vars": ["PY\n"]}, "gate_vars"),
        ({"gate_effects": ["read"]}, "local"),
        ({"gate_effects": ["local", "tree"]}, "tree"),
        ({"gate_effects": ["local", "write"]}, "write"),
        ({"gate_effects": ["local", "remote"]}, "remote"),
        ({"gate_runner_var": "LOOP"}, "LOOP"),
        ({"unattended_vars": []}, "unattended_vars"),
        ({"unattended_vars": ["CI", "bad name"]}, "bad name"),
        ({"write_shapes": ["apply"]}, "apply"),
        ({"area_dir": "mk/areas"}, "mk/areas"),
        ({"area_dir": 3}, "area_dir"),
        ({"effect_proof_skip": ["run"]}, "effect_proof_skip"),
        ({"effect_proof_skip": {"run": ""}}, "run"),
        ({"effect_proof_kept_dirs": ["XDG_CACHE_HOME"]}, "effect_proof_kept_dirs"),
        ({"effect_proof_kept_dirs": {"xdg_cache": ".cache"}}, "xdg_cache"),
        ({"effect_proof_kept_dirs": {"HOME": "."}}, "effect_proof_kept_dirs.HOME"),
        (
            {"effect_proof_kept_dirs": {"XDG_CACHE_HOME": ""}},
            "effect_proof_kept_dirs.XDG_CACHE_HOME",
        ),
        (
            {"effect_proof_kept_dirs": {"XDG_CACHE_HOME": "/abs"}},
            "effect_proof_kept_dirs.XDG_CACHE_HOME",
        ),
        (
            {"effect_proof_kept_dirs": {"XDG_CACHE_HOME": "../up"}},
            "effect_proof_kept_dirs.XDG_CACHE_HOME",
        ),
        (
            {"effect_proof_kept_dirs": {"XDG_CACHE_HOME": "a/../../b"}},
            "effect_proof_kept_dirs.XDG_CACHE_HOME",
        ),
        (
            {"effect_proof_kept_dirs": {"XDG_CONFIG_HOME": "."}},
            "effect_proof_kept_dirs.XDG_CONFIG_HOME",
        ),
        (
            {"effect_proof_kept_dirs": {"XDG_CACHE_HOME": "a/.."}},
            "effect_proof_kept_dirs.XDG_CACHE_HOME",
        ),
        (
            {"effect_proof_kept_dirs": {"XDG_CACHE_HOME": "./"}},
            "effect_proof_kept_dirs.XDG_CACHE_HOME",
        ),
        (
            {"effect_proof_kept_dirs": {"XDG_CACHE_HOME": "~/.cache"}},
            "effect_proof_kept_dirs.XDG_CACHE_HOME",
        ),
        (
            {"effect_proof_kept_dirs": {"XDG_CACHE_HOME": "$HOME/.cache"}},
            "effect_proof_kept_dirs.XDG_CACHE_HOME",
        ),
        (
            {"effect_proof_kept_dirs": {"XDG_CACHE_HOME": 3}},
            "effect_proof_kept_dirs.XDG_CACHE_HOME",
        ),
        ({"write_shape_exempt": ["doc-review-apply"]}, "write_shape_exempt"),
        ({"write_shape_exempt": {"doc-review-apply": "  "}}, "doc-review-apply"),
        ({"write_shape_exempt": {"doc-review-apply": 3}}, "doc-review-apply"),
        ({"empty_test_selections": ["smoke"]}, "empty_test_selections"),
        ({"empty_test_selections": {"smoke": ""}}, "empty_test_selections.smoke"),
        ({"empty_test_selections": {"smoke": 3}}, "empty_test_selections.smoke"),
        ({"empty_test_selections": {"smoke test": "r"}}, "smoke test"),
        ({"empty_test_selections": {"smoke-test": "r"}}, "smoke-test"),
        ({"gate_vars": "PY"}, "gate_vars"),
        ({"gate_vars": ["PY", "bad name"]}, "bad name"),
        ({"gate_vars": ["MAKEFILES"]}, "MAKEFILES"),
        ({"gate_vars": ["MAKEFLAGS"]}, "MAKEFLAGS"),
        ({"gate_vars": ["SHELL"]}, "SHELL"),
        ({"gate_vars": ["WRITE_GUARD"]}, "WRITE_GUARD"),
        ({"gate_vars": ["CI"]}, "CI"),
    ],
)
def test_a_malformed_policy_value_is_an_error(over, expect):
    errs = _policy_errors(_policy(**over))
    assert len(errs) == 1 and expect in errs[0], errs


def test_the_shipped_kept_dirs_validate_clean():
    """config/project.json's own effect_proof_kept_dirs passes the rule the bad
    values above fail, so the table is not rejecting every value."""
    shipped = json.loads((_ROOT / "config" / "project.json").read_text("utf-8"))
    kept = shipped["make_targets"]["effect_proof_kept_dirs"]
    assert kept, "the shipped value keeps no directory"
    assert _policy_errors(_policy(effect_proof_kept_dirs=kept)) == []


@pytest.mark.parametrize("value", ["x", [], None])
def test_a_policy_that_is_not_an_object_is_an_error(value):
    errs = _policy_errors(value)
    assert len(errs) == 1 and "object" in errs[0], errs


def test_a_broken_policy_reds_the_gate(repo):
    errs, _ = _run(repo, "check: ## [local] c\n\tc\n", _policy(gate_effects=["read"]))
    assert len(errs) == 1 and errs[0].startswith("config/project.json"), errs


def test_a_skip_entry_naming_no_target_is_stale(repo):
    errs, _ = _run(
        repo,
        "check: ## [local] c\n\tc\n",
        _policy(effect_proof_skip={"gone": "was a dev server"}),
    )
    assert len(errs) == 1 and "gone" in errs[0] and "effect_proof_skip" in errs[0]


# --- empty_test_selections: a declared-empty marker names a pytest -m recipe -------

_TIERS = (
    "test: ## [local] t\n\tPYTHONPATH=$(PYTHONPATH) $(PY) -m pytest\n"
    "smoke: ## [local] s\n\tPYTHONPATH=$(PYTHONPATH) $(PY) -m pytest -m smoke\n"
)


def test_a_declared_empty_selection_naming_a_pytest_marker_is_clean(repo):
    errs, warns = _run(
        repo, _TIERS, _policy(empty_test_selections={"smoke": "no smoke surface yet"})
    )
    assert errs == [] and warns == [], (errs, warns)


def test_a_declared_empty_selection_naming_no_pytest_marker_is_stale(repo):
    errs, _ = _run(
        repo, _TIERS, _policy(empty_test_selections={"nightly": "not written yet"})
    )
    assert len(errs) == 1, errs
    assert "stale: make_targets.empty_test_selections.nightly" in errs[0], errs


def test_a_non_pytest_dash_m_is_not_a_marker(repo):
    """`$(PY) -m pytest` is itself a `-m`: only a `-m` after the pytest word
    selects a marker, so `pytest` cannot be declared as one."""
    errs, _ = _run(repo, _TIERS, _policy(empty_test_selections={"pytest": "x"}))
    assert len(errs) == 1 and "empty_test_selections.pytest" in errs[0], errs


def test_the_pytest_selections_are_read_from_the_recipes_not_a_list():
    """target -> the `-m` expression after the pytest word (None: no `-m`); a
    recipe that never runs pytest is not a selection, and nothing is listed."""
    text = (
        _TIERS
        + "quoted: ## [local] q\n\t$(PY) -m pytest -q -m 'nightly' tests\n"
        + 'compound: ## [local] c\n\t$(PY) -m pytest -m "smoke and not slow"\n'
        + "lint: ## [local] l\n\t$(PY) -m ruff check -m x\n"
    )
    assert cs.pytest_selections([("Makefile", "")]) == {}
    assert cs.pytest_selections([("Makefile", text)]) == {
        "test": (None,),
        "smoke": ("smoke",),
        "quoted": ("nightly",),
        "compound": ("smoke and not slow",),
    }


def test_a_compound_selection_cannot_be_declared_empty(repo):
    """Only a bare marker is declarable: `smoke and not slow` is not `smoke`."""
    errs, _ = _run(
        repo,
        'part: ## [local] p\n\t$(PY) -m pytest -m "smoke and not slow"\n',
        _policy(empty_test_selections={"smoke": "r"}),
    )
    assert len(errs) == 1 and "empty_test_selections.smoke" in errs[0], errs


# --- areas --------------------------------------------------------------------------


def test_an_area_header_with_areas_off_is_an_error(repo):
    errs, _ = _run(repo, "##@ repo  gates\ncheck: ## [local] c\n\tc\n")
    assert len(errs) == 1 and "##@" in errs[0] and "area_dir" in errs[0], errs


_AREA_ROOT = _GUARD + "check: ## [local] c\n\tc\n"


def test_an_included_well_formed_area_passes(repo):
    assert _run(
        repo,
        "##@ repo  gates\n" + _AREA_ROOT + "include mk/gateway.mk\n",
        _policy(area_dir="mk"),
        mk__gateway_mk="##@ gateway  the gateway\n"
        "gateway-plan: ## [read] Plan\n\tplan\n"
        "_gateway-helper:\n\thelp\n",
    ) == ([], [])


@pytest.mark.parametrize(
    "area_text, expect",
    [
        ("gateway-plan: ## [read] p\n\tp\n", "##@ gateway"),
        ("##@ other  x\ngateway-plan: ## [read] p\n\tp\n", "##@ gateway"),
        ("##@ gateway  x\nplan: ## [read] p\n\tp\n", "gateway-"),
        ("##@ gateway  x\ngateway-plan:\n\tp\n", "annotation"),
    ],
    ids=["no-header", "wrong-header", "unprefixed", "unannotated"],
)
def test_an_area_makefile_breaking_a_rule_errors(repo, area_text, expect):
    errs, _ = _run(
        repo,
        _AREA_ROOT + "include mk/gateway.mk\n",
        _policy(area_dir="mk"),
        mk__gateway_mk=area_text,
    )
    assert len(errs) == 1 and expect in errs[0], errs


def test_an_area_makefile_nothing_includes_is_an_error(repo):
    errs, _ = _run(
        repo,
        _AREA_ROOT,
        _policy(area_dir="mk"),
        mk__gateway_mk="##@ gateway  x\ngateway-plan: ## [read] p\n\tp\n",
    )
    assert len(errs) == 1 and "mk/gateway.mk" in errs[0] and "include" in errs[0]


def test_a_misnamed_area_makefile_is_an_error(repo):
    errs, _ = _run(
        repo,
        _AREA_ROOT + "include mk/Gate_way.mk\n",
        _policy(area_dir="mk"),
        mk__Gate_way_mk="##@ Gate_way  x\n",
    )
    assert any("mk/Gate_way.mk" in e and "kebab" in e for e in errs), errs


def test_an_area_filename_ending_in_a_newline_is_not_kebab_case(repo):
    errs, _ = _run(
        repo,
        _AREA_ROOT,
        _policy(area_dir="mk"),
        **{"mk__gateway\n_mk": "##@ gateway\n"},
    )
    assert any("kebab" in error and "gateway\n" in error for error in errs), errs


def test_a_declared_area_directory_that_is_absent_is_stale(repo):
    errs, _ = _run(repo, _AREA_ROOT, _policy(area_dir="mk"))
    assert len(errs) == 1 and "area_dir" in errs[0] and "mk" in errs[0], errs


def test_two_area_headers_in_one_makefile_is_an_error(repo):
    errs, _ = _run(repo, "##@ a  x\n##@ b  y\n" + _AREA_ROOT, _policy(area_dir="mk"))
    errs = [e for e in errs if "area_dir" not in e]
    assert len(errs) == 1 and "##@" in errs[0], errs


# --- the shape bedrock-platform ships, and keel's own -------------------------------


def test_the_bedrock_platform_shape_passes(repo):
    """The shape check_W was ported from (bedrock-platform docs/adr/0010-areas-and-
    effect-labels.md): a root `##@` group, a guard, explicit area includes, shaped
    [write] targets that open with the guard, and a composite gate."""
    errs, warns = _run(
        repo,
        "##@ repo  gates\n"
        "help: ## [local] List tasks\n\t@echo\n" + _GUARD + "include mk/guardrail.mk\n"
        "lint: guardrail-lint ## [local] Lint\n\truff check\n"
        "doc-review-apply: ## [cost] Apply a paid doc review\n\tapply\n",
        _policy(
            write_shapes=["-apply", "-drill", "-destroy"],
            area_dir="mk",
            write_shape_exempt={"doc-review-apply": _EXEMPT_REASON},
        ),
        mk__guardrail_mk="##@ guardrail  who may call what\n"
        "guardrail-lint: ## [local] Lint guardrail\n\tlint\n"
        "guardrail-caps-plan: ## [read] Plan\n\tplan\n"
        "guardrail-caps-apply: ## [write] Apply\n\t$(WRITE_GUARD)\n\tapply\n",
    )
    assert errs == [] and warns == []


def test_keels_own_makefile_passes(monkeypatch):
    monkeypatch.setattr(cs, "ROOT", str(_ROOT))
    monkeypatch.setattr(cs, "errors", [])
    monkeypatch.setattr(cs, "warnings", [])
    monkeypatch.setattr(cs, "_CONFIG_READ", {})
    monkeypatch.setattr(cs, "_READ_REPORTED", set())
    cs.check_W()
    assert cs.errors == [] and cs.warnings == []
    effects, diagnostics = cs.target_effects(str(_ROOT))
    assert diagnostics == [], diagnostics
    assert effects, "keel's Makefile yielded no targets -- this proves nothing"
    unlabelled = sorted(t for t, (labels, _) in effects.items() if labels is None)
    assert unlabelled == [], unlabelled


# --- the parser and the runner's view ------------------------------------------------


def test_the_rule_parser_reads_what_make_reads():
    rules = cs.make_target_rules(
        "X := a:b\n"
        "t: VAR = 1\n"
        "%.o: %.c\n\tcc\n"
        ".PHONY: a\n"
        "define BODY\nfake: ## [write] no\nendef\n"
        "a b: c $(D) ## [local] Two at once\n"
        "\t# a shell comment\n"
        "\t@first \\\n\t  continued\n"
        "\n"
        "c:\n\t$(MAKE) d\n"
    )
    by = {r.target: r for r in rules}
    assert sorted(by) == ["a", "b", "c"], sorted(by)
    assert by["a"].help == "[local] Two at once" and by["b"].help == by["a"].help
    assert by["a"].prereqs == ["c"] and by["a"].unresolved == ["$(D)"]
    assert by["a"].first_recipe == "first continued", by["a"].first_recipe
    assert by["a"].lineno == 9
    assert by["c"].recursions == ["d"] and by["c"].help is None


def test_target_effects_closes_over_prerequisites_and_refuses_the_unprovable(tmp_path):
    (tmp_path / "Makefile").write_text(
        "check: ## [local] c\n\tc\n"
        "fmt: ## [tree] f\n\tf\n"
        "cloud: ## [read] r\n\tr\n"
        "verify: check cloud ## [read] v\n"
        "lying: fmt ## [local] says local\n"
        "helper:\n\th\n"
        "uses-helper: helper ## [local] u\n"
        "opaque: ## [local] o\n\t$(MAKE) -C sub all\n"
        "bad: ## [nonsense] b\n\tb\n",
        encoding="utf-8",
    )
    eff, diagnostics = cs.target_effects(str(tmp_path))
    assert diagnostics == [], diagnostics
    assert eff["check"] == (("local",), None)
    assert eff["verify"] == (("read",), None)
    assert eff["lying"][0] == ("tree",), eff["lying"]
    for name in ("helper", "uses-helper", "opaque", "bad"):
        labels, why = eff[name]
        assert labels is None and why, (name, eff[name])
    assert "helper" in eff["uses-helper"][1]


def test_target_effects_refuses_a_target_annotated_twice_with_different_labels(
    tmp_path,
):
    (tmp_path / "Makefile").write_text(
        "publish: ## [local] checks\npublish: ## [write] pushes\n\tp\n"
        "outer: publish ## [local] o\n",
        encoding="utf-8",
    )
    eff, diagnostics = cs.target_effects(str(tmp_path))
    assert diagnostics == [], diagnostics
    labels, why = eff["publish"]
    assert labels is None and "[local]" in why and "[write]" in why, eff["publish"]
    assert eff["outer"][0] is None, eff["outer"]


# --- check_P rides the same walk ------------------------------------------------------


def test_walk_makefiles_follows_includes_in_order_and_reports_what_it_cannot(tmp_path):
    (tmp_path / "Makefile").write_text(
        "include a.mk\ninclude $(X)\n-include gone.mk\n", encoding="utf-8"
    )
    (tmp_path / "a.mk").write_text("include b.mk\n", encoding="utf-8")
    (tmp_path / "b.mk").write_text("x:\n", encoding="utf-8")
    said = []
    walked = cs.walk_makefiles(str(tmp_path), said.append)
    assert [p for p, _ in walked] == ["Makefile", "a.mk", "b.mk"]
    assert len(said) == 1 and "$(X)" in said[0], said


def test_check_p_still_passes_on_keels_makefile(monkeypatch):
    monkeypatch.setattr(cs, "ROOT", str(_ROOT))
    monkeypatch.setattr(cs, "errors", [])
    monkeypatch.setattr(cs, "warnings", [])
    monkeypatch.setattr(cs, "_READ_REPORTED", set())
    cs.check_P()
    assert cs.errors == [] and cs.warnings == []


# Configured text holding an `@` (a URL with userinfo, say) is hidden in every
# refusal make_targets_policy builds, at any depth and in any position: the
# value, a member, a key name, a dotted path segment. Not credential-shaped.
_AT = "https://u:tok-SENTINEL@h.invalid"
_HIDDEN = "<hidden: it holds an @>"
_AT_POLICY_CASES = [
    ("gate_timeout_seconds string", {"gate_timeout_seconds": _AT}),
    ("gate_timeout_seconds nested", {"gate_timeout_seconds": [{"k": [_AT]}]}),
    ("an unknown key named with it", {_AT: 1}),
    ("unattended_vars member", {"unattended_vars": ["CI", "RALPH", _AT]}),
    ("unattended_vars member twice", {"unattended_vars": ["CI", "RALPH", _AT, _AT]}),
    ("gate_effects member", {"gate_effects": ["read", _AT]}),
    ("write_shapes member", {"write_shapes": [_AT]}),
    ("area_dir", {"area_dir": _AT}),
    ("effect_proof_skip key", {"effect_proof_skip": {_AT: ""}}),
    ("write_shape_exempt key", {"write_shape_exempt": {_AT: ""}}),
    ("effect_proof_kept_dirs key", {"effect_proof_kept_dirs": {_AT: ".cache"}}),
    ("effect_proof_kept_dirs value", {"effect_proof_kept_dirs": {"XDG_X": "/" + _AT}}),
    ("empty_test_selections key", {"empty_test_selections": {_AT: "why"}}),
    ("gate_vars member", {"gate_vars": ["PY", _AT]}),
]


@pytest.mark.parametrize(
    "over", [c[1] for c in _AT_POLICY_CASES], ids=[c[0] for c in _AT_POLICY_CASES]
)
def test_a_policy_refusal_hides_configured_text_holding_an_at(over):
    """Each refusal names the place and says the text is hidden; the text never
    shows. One message per fault, so a refusal that hid one value and showed
    another in the same line still fails."""
    errs = _policy_errors(_policy(**over))
    assert errs, over
    assert not [e for e in errs if "SENTINEL" in e], errs
    assert any(_HIDDEN in e for e in errs), errs


def test_a_joined_refusal_hides_only_the_member_holding_an_at():
    """A line joining several members shows the harmless ones and hides only the
    one holding an `@`, so the hiding is per member, not per line."""
    errs = _policy_errors(_policy(gate_vars=["PY", "bad name", _AT]))
    assert errs == [
        'make_targets.gate_vars: "bad name", %s is not a make variable name' % _HIDDEN
    ]


@pytest.mark.parametrize("empty", [[], {}])
def test_an_empty_container_is_refused_without_a_hidden_marker(empty):
    """An empty list or object holds no `@`, so a refusal of it shows it as is."""
    errs = _policy_errors(_policy(gate_timeout_seconds=empty))
    assert errs and all(_HIDDEN not in e for e in errs), errs


def test_the_same_text_in_two_members_is_hidden_in_both_refusals():
    """One value refused in two places is hidden in each line."""
    errs = _policy_errors(
        _policy(unattended_vars=["CI", "RALPH", _AT], gate_vars=[_AT])
    )
    assert len([e for e in errs if _HIDDEN in e]) == 2, errs
    assert not [e for e in errs if "SENTINEL" in e], errs


def test_a_second_pytest_line_keeps_its_empty_selection_declaration_live(repo):
    errs, _ = _run(
        repo,
        "both: ## [local] Tests\n\t$(PY) -m pytest -m unit\n"
        "\t$(PY) -m pytest -m integration\n",
        _policy(empty_test_selections={"integration": "not built yet"}),
    )
    assert errs == []


@pytest.mark.parametrize(
    "assignment",
    [
        "ZZ = $(WRITE_GUARD)",
        "ZZ := $(WRITE_GUARD)",
        "ZZ = $(INNER)\nINNER = ${WRITE_GUARD}",
    ],
)
def test_a_read_recipe_cannot_hide_the_guard_in_a_variable(repo, assignment):
    errs, _ = _run(repo, assignment + "\nprobe: ## [read] Probe\n\t$(ZZ)\n")
    assert len(errs) == 1 and "guarded recipe" in errs[0], errs


def test_a_tracked_standalone_makefile_gets_effect_labels(repo, monkeypatch):
    _write(repo, "ok: ## [local] OK\n\ttrue\n")
    nested = repo / "api" / "grpc" / "Makefile"
    nested.parent.mkdir(parents=True)
    nested.write_text("gen: ## Generate\n\ttrue\n", encoding="utf-8")
    monkeypatch.setattr(
        cs.git_tree, "tracked", lambda root, paths: {"api/grpc/Makefile"}
    )
    cs.check_W()
    assert any("api/grpc/Makefile:1" in e and "effect label" in e for e in cs.errors), (
        cs.errors
    )


@pytest.mark.parametrize(
    "directory, tracked, declared",
    [
        ("api/grpc", True, False),
        ("api/grpc", False, False),
        ("node_modules/tool", True, False),
        ("extension", True, True),
    ],
)
def test_standalone_scope_preserves_tool_and_extension_boundaries(
    repo, monkeypatch, directory, tracked, declared
):
    manifest = {"make_targets": _policy()}
    if declared:
        manifest["structure"] = {"extra_toplevel": ["extension"]}
    _write(repo, "ok: ## [local] OK\n\ttrue\n", manifest=manifest)
    nested = repo / directory / "Makefile"
    nested.parent.mkdir(parents=True)
    nested.write_text("ok: ## Missing label\n\ttrue\n", encoding="utf-8")
    path = directory + "/Makefile"
    monkeypatch.setattr(
        cs.git_tree,
        "tracked",
        lambda root, paths: {p for p in paths if tracked and p == path},
    )
    cs.check_W()
    if directory == "api/grpc" and tracked:
        assert len(cs.errors) == 1 and path in cs.errors[0], cs.errors
    else:
        assert cs.errors == []


def test_guard_alias_is_seen_even_when_guard_has_a_definition(repo):
    errs, _ = _run(
        repo, _GUARD + "ZZ = $(WRITE_GUARD)\nprobe: ## [read] Probe\n\t$(ZZ)\n"
    )
    assert len(errs) == 1 and "guarded recipe" in errs[0], errs


def test_no_git_warns_that_standalone_makefiles_were_not_judged(repo, monkeypatch):
    _write(repo, "ok: ## [local] OK\n")

    def unavailable(*args):
        raise cs.git_tree.NoGitError("unavailable")

    monkeypatch.setattr(cs.git_tree, "tracked", unavailable)
    cs.check_W()
    assert cs.errors == []
    assert any("standalone Makefiles" in w and "git" in w for w in cs.warnings)


@pytest.mark.parametrize(
    "exempt",
    [{"x-publish": "root only"}, {"api/grpc/Makefile:x-publish": "nested only"}],
)
def test_write_exemptions_belong_to_one_makefile(repo, monkeypatch, exempt):
    _write(
        repo,
        "x-publish: ## [read] Read\n",
        _policy(write_shapes=["-publish"], write_shape_exempt=exempt),
    )
    nested = repo / "api/grpc/Makefile"
    nested.parent.mkdir(parents=True)
    nested.write_text("x-publish: ## [read] Read\n", encoding="utf-8")
    monkeypatch.setattr(
        cs.git_tree, "tracked", lambda root, paths: {"api/grpc/Makefile"}
    )
    cs.check_W()
    assert len(cs.errors) == 1, cs.errors
    assert "named like a write" in cs.errors[0]
    assert cs.errors[0].startswith(
        "api/grpc/Makefile:" if "x-publish" in exempt else "Makefile:"
    ), cs.errors


@pytest.mark.parametrize(
    "key", ["api/grpc/Makefile:gone-publish", "api/absent/Makefile:x-publish"]
)
def test_stale_nested_exemption_names_its_qualified_key(repo, monkeypatch, key):
    _write(
        repo,
        "ok: ## [local] OK\n",
        _policy(write_shapes=["-publish"], write_shape_exempt={key: "reviewed"}),
    )
    nested = repo / "api/grpc/Makefile"
    nested.parent.mkdir(parents=True)
    nested.write_text("ok: ## [local] OK\n", encoding="utf-8")
    monkeypatch.setattr(
        cs.git_tree, "tracked", lambda root, paths: {"api/grpc/Makefile"}
    )
    cs.check_W()
    assert len(cs.errors) == 1 and key in cs.errors[0] and "stale" in cs.errors[0], (
        cs.errors
    )


def test_root_staleness_is_not_judged_without_a_root_makefile(repo, monkeypatch):
    (repo / "config/project.json").write_text(
        json.dumps(
            {
                "make_targets": _policy(
                    write_shape_exempt={"x-publish": "root only"},
                    effect_proof_skip={"root": "root only"},
                    empty_test_selections={"unit": "root only"},
                )
            }
        ),
        encoding="utf-8",
    )
    nested = repo / "api/grpc/Makefile"
    nested.parent.mkdir(parents=True)
    nested.write_text("ok: ## [local] OK\n", encoding="utf-8")
    monkeypatch.setattr(
        cs.git_tree, "tracked", lambda root, paths: {"api/grpc/Makefile"}
    )
    cs.check_W()
    assert cs.errors == [], cs.errors


def test_standalone_walk_does_not_repeat_manifest_declaration_errors(repo, monkeypatch):
    _write(
        repo,
        "ok: ## [local] OK\n",
        manifest={"make_targets": _policy(), "structure": {"extra_toplevel": ["api"]}},
    )
    monkeypatch.setattr(cs.git_tree, "tracked", lambda root, paths: set())
    cs.check_B()
    before = list(cs.errors)
    cs.check_W()
    assert cs.errors == before, cs.errors


def _nested(repo, monkeypatch, root, nested, policy):
    """check_W's errors over a root Makefile and a tracked api/grpc one."""
    _write(repo, root, policy)
    makefile = repo / "api/grpc/Makefile"
    makefile.parent.mkdir(parents=True)
    makefile.write_text(nested, encoding="utf-8")
    monkeypatch.setattr(
        cs.git_tree, "tracked", lambda root, paths: {"api/grpc/Makefile"}
    )
    cs.check_W()
    return cs.errors


_OK = "ok: ## [local] OK\n"
_PATTERN = "%.o: %.c\n\tcc\n"


@pytest.mark.parametrize("nested", [False, True])
def test_a_pattern_exemption_belongs_to_its_makefile(repo, monkeypatch, nested):
    name = ("api/grpc/Makefile" if nested else "Makefile") + ":%.o"
    bodies = (_OK, _PATTERN) if nested else (_PATTERN, _OK)
    policy = _policy(pattern_rule_exempt={name: {"reason": "reviewed", "count": 1}})
    assert _nested(repo, monkeypatch, *bodies, policy) == []


@pytest.mark.parametrize("nested", [False, True])
@pytest.mark.parametrize(
    "key, value", [("effect_proof_skip", "reviewed"), ("effect_proof_timeouts", 5)]
)
def test_sweep_entries_name_root_targets_only(repo, monkeypatch, key, value, nested):
    """The effect sweep runs root targets, so a nested key would excuse nothing."""
    target = "t: ## [local] T\n"
    name = "api/grpc/Makefile:t" if nested else "t"
    bodies = (_OK, target) if nested else (target, _OK)
    errs = _nested(repo, monkeypatch, *bodies, _policy(**{key: {name: value}}))
    if nested:
        assert len(errs) == 1 and key in errs[0] and name in errs[0], errs
    else:
        assert errs == []


@pytest.mark.parametrize("nested", [False, True])
def test_an_empty_marker_is_live_wherever_a_makefile_selects_it(
    repo, monkeypatch, nested
):
    """tests/selection_guard.py looks the bare marker up, whoever ran pytest."""
    tier = "t: ## [read] T\n\t$(PY) -m pytest -m smoke\n"
    bodies = (_OK, tier) if nested else (tier, _OK)
    policy = _policy(empty_test_selections={"smoke": "no surface yet"})
    assert _nested(repo, monkeypatch, *bodies, policy) == []


def test_a_standalone_makefile_is_no_area(repo, monkeypatch):
    (repo / "mk").mkdir()
    body = "##@ Codegen\n" + _OK
    assert _nested(repo, monkeypatch, _OK, body, _policy(area_dir="mk")) == []


@pytest.mark.parametrize("missing_file", [False, True])
@pytest.mark.parametrize(
    "key",
    [
        "pattern_rule_exempt",
        "effect_proof_timeouts",
        "effect_proof_skip",
        "empty_test_selections",
    ],
)
def test_stale_nested_policy_is_reported_once(repo, monkeypatch, missing_file, key):
    path = "api/grpc/Makefile"
    owner = "api/absent/Makefile" if missing_file else path
    name = owner + (":%.o" if key == "pattern_rule_exempt" else ":gone")
    entry = (
        {"reason": "reviewed", "count": 1}
        if key == "pattern_rule_exempt"
        else (5 if key == "effect_proof_timeouts" else "reviewed")
    )
    _write(repo, "ok: ## [local] OK\n", _policy(**{key: {name: entry}}))
    makefile = repo / path
    makefile.parent.mkdir(parents=True)
    makefile.write_text("ok: ## [local] OK\n", encoding="utf-8")
    monkeypatch.setattr(cs.git_tree, "tracked", lambda root, paths: {path})
    cs.check_W()
    assert len(cs.errors) == 1 and name in cs.errors[0], cs.errors
    # A qualified marker is refused as no marker; the rest are stale entries.
    refusal = "bare pytest" if key == "empty_test_selections" else "stale"
    assert refusal in cs.errors[0], cs.errors


@pytest.mark.parametrize("site", ["recipe", "policy", "eval"])
def test_effect_diagnostics_hide_token_shaped_recipe(repo, site):
    token = "".join(["gh", "p_", "aB3" * 12])
    manifest = {
        "make_targets": _policy(),
        "child_env": {
            "credential_value_patterns": {"test": "gh[p]_" + "[A-Za-z0-9]{36}"}
        },
    }
    source = "publish-push: ## [write] publish\n\techo " + token + "\n"
    if site == "policy":
        manifest["make_targets"]["unattended_vars"] = [token]
    elif site == "eval":
        source = "$(eval X := " + token + ")\ncheck: ## [read] check\n"
    _write(repo, source, manifest=manifest)
    cs.check_W()
    assert cs.errors
    assert token not in "\n".join(cs.errors + cs.warnings)
    assert "<hidden:" in "\n".join(cs.errors + cs.warnings)


@pytest.mark.parametrize(
    "site",
    [
        "pattern",
        "pattern_stale",
        "write_shape_exempt",
        "effect_proof_skip",
        "effect_proof_timeouts",
        "standalone",
        "empty_test_selections",
        "target",
        "inline",
        "two_recipes",
        "composite",
        "area_target",
    ],
)
@pytest.mark.parametrize("secret", [False, True])
def test_effect_diagnostics_redact_names_and_show_harmless_names(
    repo, monkeypatch, site, secret
):
    name = "".join(["gh", "p_", "aB3" * 12]) if secret else "ordinary-name"
    policy = _policy()
    source = "ok: ## [local] OK\n"
    if site == "pattern":
        source = name + "%.o: %.c\n"
    elif site == "target":
        source = name + ": ## Missing label\n"
    elif site == "inline":
        source = name + ": ; echo ok\n"
    elif site == "two_recipes":
        source = (name + ":\n\techo one\n") + (name + ":\n\techo two\n")
    elif site == "composite":
        source = "check: " + name + " ## [read] Check\n" + name + ": ## [write] Write\n"
    elif site == "area_target":
        policy["area_dir"] = "mk"
        (repo / "mk").mkdir()
        (repo / "mk" / "jobs.mk").write_text("##@ jobs\n" + name + ": ## [local] Job\n")
        source += "include mk/jobs.mk\n"
    elif site == "pattern_stale":
        policy["pattern_rule_exempt"] = {
            "Makefile:" + name + "%.o": {"reason": "reviewed", "count": 1}
        }
    elif site == "standalone":
        policy["effect_proof_skip"] = {"api/absent/Makefile:" + name: "reviewed"}
    else:
        policy[site] = {name: 5 if site == "effect_proof_timeouts" else "reviewed"}
    manifest = {
        "make_targets": policy,
        "child_env": {
            "credential_value_patterns": {"test": "gh[p]_" + "[A-Za-z0-9]{36}"}
        },
    }
    _write(repo, source, manifest=manifest)
    cs.check_W()
    output = "\n".join(cs.errors + cs.warnings)
    assert cs.errors
    if secret:
        assert name not in output
        assert "<hidden:" in output
    else:
        assert name in output


# --- what counts as a call to make ----------------------------------------------------


_PUSH = (
    "OTHER = $(MAKE) push\nVIA = $(OTHER)\nwrap = @echo go; $(1)\n"
    "mk = $(MAKE) $(1)\nCOND = :\nifdef X\nCOND = make push\nendif\n"
    "dash-name = $(MAKE) push\nSPLIT = :;\nSPLIT += $(MAKE) push\n"
    "define STEPS\n@echo one\n@$(MAKE) push\nendef\n"
    "push: ## [tree] p\n\tp\ntop: ## [local] t\n\t%s\n"
)


@pytest.mark.parametrize(
    "call",
    [
        "$(MAKE) push",
        "$(Q)$(MAKE) push",
        "@$(Q)make push",
        "$(MAKE_COMMAND) push",
        "$(BIN)/make push",
        # inside make's own functions
        "$(if 1,$(MAKE) push)",
        "${if 1,make push}",
        "$(if $(V),:,$(MAKE) push)",
        "$(if $(V),,@)$(MAKE) push",
        "$(foreach x,1,$(MAKE) push;)",
        "$(or $(NONE),$(MAKE) push)",
        "$(and 1,$(MAKE) push)",
        "$(strip $(MAKE) push)",
        "$(foreach m,make gmake,$(m) push;)",
        "echo $(shell make push)",
        "echo '$(shell make push)'",
        "$(info building)$(MAKE) push",
        # through variables this makefile assigns
        "$(OTHER)",
        "$(VIA)",
        "$(COND)",
        "$(dash-name)",
        "$(SPLIT)",
        "$(STEPS)",
        "$(call wrap,$(MAKE) push)",
        "$(call mk,push)",
        "$(value OTHER)",
        # behind a wrapper
        "timeout 5 make push",
        "timeout -k 1 --signal=INT 5 make push",
        "sudo make push",
        "sudo -u root env X=1 nice -n5 make push",
        "stdbuf -oL ionice -c 3 setsid make push",
        "if true; then timeout 5 make push; fi",
        # in the shell's own places
        "diff <(make push) b",
        "(make push)>log",
        "{ make push; }",
        "set -- x; $(PY) run.py -- make -j 4 push V=1 > log.txt 2>&1",
        "cd . && $(MAKE) push",
    ],
)
def test_a_make_call_is_followed_wherever_it_runs(repo, call):
    errs, warns = _run(repo, _PUSH % call)
    assert len(errs) == 1 and "reaches `push` [tree]" in errs[0], (errs, warns)
    assert warns == []
    assert cs.target_effects(str(repo))[0]["top"] == (("tree",), None)


@pytest.mark.parametrize(
    "call",
    [
        # another folder, makefile or machine: `push` there is not `push` here
        "cd sub && $(MAKE) push",
        "cd sub; ${MAKE} push",
        "pushd sub && $(MAKE) push && popd",
        "(cd sub && $(MAKE) push)",
        "command cd sub && make push",
        "cd sub && $(if 1,$(MAKE) push)",
        "bash -c 'cd sub && $(MAKE) push'",
        "$(foreach a,$(APPS),cd $(a) && $(MAKE) push;)",
        "env -C sub $(MAKE)",
        "env --chdir=sub $(MAKE) push",
        "sudo -D sub make push",
        "make -C sub",
        "make -Csub push",
        "$(MAKE) -sC sub push",
        "$(MAKE) -ksCsub push",
        "make --dir=sub push",
        "make -f other.mk push",
        "make -sf other.mk push",
        "make --eval=x:y push",
        "make -$(FLAGS) push",
        "for d in a b; do make -C $$d push; done",
        "out=$$(make -C sub push)",
        "ssh host $(MAKE) push",
        # goals the text does not settle
        "$(MAKE)",
        "$(MAKE) $(GOAL)",
        "$(MAKE) $(addprefix pu,sh)",
        "make $$(echo push)",
        "make `echo push`",
        "make $(shell echo push)",
        "make pu{sh,x}",
        "make pus?",
        "echo push | xargs make",
        "echo push | xargs $(MAKE) top",
        # make handed to something this reader does not know
        "$(call unknown,$(MAKE) push)",
        "$(call $(F),make push)",
        "$(subst x,,$(MAKE) push)",
        "$($(WHICH)HER)",
        "$(OTHER:push=pull)",
        "$(PY) run.py make push",
        "ssh host 'make push'",
        "flock lock -c 'make push'",
        "xvfb-run make push",
        "timeout --unheard-of make push",
        "cmake -DCMAKE_MAKE_PROGRAM=$(MAKE) .",
        "MAKE=$(MAKE) ./build.sh",
        "export M=make; ./build.sh",
        "M=make; $$M push",
        "for m in gmake make; do $$m push; done",
        "$$(which make) push",
        "$(shell command -v gmake || echo make) push",
        "sh -c '\"$$@\"' _ make push",
        "echo make push | sh",
        "$${MAKE:-make} push",
        "$${CMD:-make push}",
        '"$${CMD:-nice make push}"',
        "$(if 1,$(MAKE) push",
    ],
)
def test_a_make_call_the_text_does_not_settle_is_refused_by_the_runner(repo, call):
    _errs, warns = _run(repo, _PUSH % call)
    assert any("`top` runs" in w and "cannot follow" in w for w in warns), warns
    labels, why = cs.target_effects(str(repo))[0]["top"]
    assert labels is None and "cannot follow" in why, why


@pytest.mark.parametrize(
    "text",
    [
        '[ -f x ] || { echo "run make -C sub build"; exit 2; }',
        '. scripts/exit_codes.sh; exit_fail 2 "make push" "make -C sub" "x"',
        "command -v make >/dev/null",
        "for t in npm make; do command -v $$t >/dev/null; done",
        "make --version",
        "echo make -C sub build",
        "$(warning now run make push)echo done",
        "$(if $(findstring make,$(MAKE)),echo a,echo b)",
        "$(if $(X),,$(error run make push))cat Makefile",
        "apt-get install -y make",
        "grep -n make push.txt",
        "cp $(MAKEFILE_LIST) make/ && ls make",
        "echo $(HINT)",
        "$(call REQUIRE,a tool)",
    ],
)
def test_text_that_names_make_without_running_it_is_silent(repo, text):
    head = (
        "HINT = run make push\n"
        "define REQUIRE\n"
        "test -n '$(1)' || { echo \"no $(1); run 'make push'\" >&2; exit 2; }\n"
        "endef\n"
    )
    assert _run(repo, head + "top: ## [local] t\n\t%s\n" % text) == ([], [])


@pytest.mark.parametrize(
    "makefile",
    [
        "A0 = $(MAKE) push\n"
        + "".join("A%d = $(A%d)$(A%d)\n" % (n, n - 1, n - 1) for n in range(1, 60))
        + "top: ## [local] t\n\t$(A59)\n",
        "top: ## [local] t\n\t" + "$(if 1," * 2000 + "make push" + ")" * 2000 + "\n",
        "A = $(B)\nB = $(A) make\ntop: ## [local] t\n\t$(A)\n",
        "A = $(B)\nB = $(A)\n$(A): fmt\nfmt: ## [tree] f\n\tf\n"
        "top: ## [local] t\n\tt\n",
    ],
    ids=["doubling", "nested", "cycle", "name-cycle"],
)
def test_text_too_deep_to_expand_is_undecided_not_a_crash(repo, makefile):
    (repo / "Makefile").write_text(makefile, encoding="utf-8")
    labels, why = cs.target_effects(str(repo))[0]["top"]
    assert labels is None and why


def test_a_make_call_in_an_included_makefiles_variable_is_followed(repo):
    (repo / "vars.mk").write_text("RUN = $(MAKE) push\n", encoding="utf-8")
    _run(
        repo,
        "include vars.mk\npush: ## [tree] p\n\tp\ntop: ## [local] t\n\t$(RUN)\n",
    )
    assert cs.target_effects(str(repo))[0]["top"] == (("tree",), None)


# --- rules named by a variable, and rules a line expands to ---------------------------


@pytest.mark.parametrize("ref", ["$(M)", "${M}"])
@pytest.mark.parametrize("name", ["%s", "build-%s", "%s-x"])
def test_a_target_name_with_a_variable_is_unresolved_on_what_it_can_name(
    repo, name, ref
):
    """make adds the rule to whatever the name expands to, so a `[local]` target
    it can stand for may reach a `[tree]` one."""
    errs, warns = _run(
        repo,
        "build-x: ## [local] b\n\tb\nother-y: ## [local] o\n\to\n"
        "%s: fmt\nfmt: ## [tree] f\n\tf\n" % (name % ref),
    )
    assert errs == []
    assert any("`build-x`" in w and name % ref in w for w in warns), warns
    effects, diagnostics = cs.target_effects(str(repo))
    assert diagnostics == [] and effects["build-x"][0] is None, effects
    assert (effects["other-y"][0] is None) is (name == "%s"), effects


@pytest.mark.parametrize(
    "rule",
    [
        "M = check\n$(M): fmt\n",
        "M ?= other\nifdef X\nM = check\nendif\n$(M): fmt\n",
        "M = other\n$(M) $(addprefix ch,eck): fmt\n",
        "M = check.in\nN = $(M:.in=)\n$(N): fmt\n",
        "M = check.in\nN = $(patsubst %.in,%,$(M))\n$(N): fmt\n",
        "$(M):\n\t$(MAKE) fmt\n",
        "$(shell cat names): fmt\n",
    ],
)
def test_a_rule_that_can_name_the_target_makes_it_unresolved(repo, rule):
    makefile = "check: ## [local] c\n\tc\nfmt: ## [tree] f\n\tf\n" + rule
    _run(repo, makefile)
    labels, why = cs.target_effects(str(repo))[0]["check"]
    assert labels is None and "named by a variable" in why, why


def test_a_prerequisite_only_a_computed_rule_makes_is_unresolved(repo):
    _run(
        repo,
        "check: gen-x ## [local] c\ngen-$(M):\n\t$(MAKE) fmt\nfmt: ## [tree] f\n\tf\n",
    )
    assert cs.target_effects(str(repo))[0]["check"][0] is None


@pytest.mark.parametrize(
    "rule",
    [
        "$(OUT)/x.js: x.ts\n\tcc\n",  # it can name nothing this makefile labels
        "BIN = app\n$(BIN): fmt\n\tcc\n",  # its value is known, and is another name
        "$(OBJECTS): header.h\n",  # it adds one file, which no rule makes
        "SRC = $(wildcard *.c)\nOBJ = $(patsubst %.c,build/%.o,$(SRC))\n"
        "DEP = $(SRC:.c=.d)\n$(OBJ): $(SRC)\n\tcc\n$(DEP): x\n\tcc\n",
        "DIRS = a b\n$(addsuffix /stamp,$(DIRS)):\n\ttouch $@\n",
    ],
    ids=["no-match", "known-value", "file-only", "objects", "stamps"],
)
def test_a_computed_target_that_cannot_touch_a_labelled_one_is_silent(repo, rule):
    makefile = "check: ## [local] c\n\tc\nfmt: ## [tree] f\n\tf\n" + rule
    assert _run(repo, makefile) == ([], [])
    assert cs.target_effects(str(repo))[0]["check"] == (("local",), None)


@pytest.mark.parametrize(
    "body",
    ["all:: x", "x: CI=", "%.o: %.c", "a: b ; run", "note :: text\nx: y=z"],
)
def test_text_in_a_define_block_is_not_judged_as_a_rule(repo, body):
    text = "define NOTE\n" + body + "\nendef\ncheck: ## [local] c\n\tc\n"
    assert _run(repo, text) == ([], [])
    assert cs.target_effects(str(repo)) == ({"check": (("local",), None)}, [])


@pytest.mark.parametrize(
    "use",
    [
        "$(NOTE)",
        "${NOTE}",
        "$(call NOTE,a)",
        "$(if 1,$(NOTE))",
        "$(if 1,check: fmt)",
        "$(foreach t,check,$(t): fmt)",
        "check$(COLON) fmt",
        "$(VIA)",
        "$(NOTE:a=b)",
    ],
)
def test_a_line_that_expands_to_a_rule_is_refused(repo, use):
    text = "define NOTE\ncheck: fmt\nendef\nCOLON = :\nVIA = $(NOTE)\n%s\n"
    text += "check: ## [local] c\n\tc\nfmt: ## [tree] f\n\tf\n"
    errs, _ = _run(repo, text % use)
    assert len(errs) == 1 and errs[0].startswith("Makefile:6: cannot judge"), errs
    assert "write the rule out" in errs[0]
    effects, diagnostics = cs.target_effects(str(repo))
    assert effects == {} and len(diagnostics) == 1


@pytest.mark.parametrize(
    "line",
    [
        "$(info building: now)",
        "$(if $(DEST),,$(error usage: make new DEST=x))",
        "$(UNKNOWN)",
        "MSG = $(NOTE)",
        "export MSG $(PLAIN)",
        "$(call PLAIN,a)",
    ],
)
def test_a_line_that_expands_to_no_rule_is_silent(repo, line):
    text = "define NOTE\ncheck: fmt\nendef\nPLAIN =\n%s\ncheck: ## [local] c\n\tc\n"
    assert _run(repo, text % line) == ([], [])


@pytest.mark.parametrize(
    "line",
    [
        "X := $(shell make push)",
        "X != $(MAKE) push",
        "$(shell $(RUN))",
        "ifeq ($(shell make push),x)\nendif",
    ],
)
def test_make_run_while_the_makefile_is_read_is_refused(repo, line):
    """It runs for every target, before any recipe."""
    text = "RUN = make push\n" + line + "\ncheck: ## [local] c\n\tc\n"
    errs, _ = _run(repo, text)
    assert len(errs) == 1 and errs[0].startswith("Makefile:2: cannot judge"), errs


@pytest.mark.parametrize(
    "line", ["X = $(shell make push)", "X := $(shell command -v make)", "X := a"]
)
def test_a_line_that_runs_no_make_when_read_is_silent(repo, line):
    assert _run(repo, line + "\ncheck: ## [local] c\n\tc\n") == ([], [])


@pytest.mark.parametrize("inner", ["\tdefine B", "\tendef"])
def test_a_tabbed_directive_in_a_define_block_is_text(repo, inner):
    """make closes the block at the first `endef` with no tab in front, so a guard
    assigned after it is a real one and must not pass unread."""
    makefile = "define A\n" + inner + "\nendef\n" + _GUARD
    errs, _ = _run(repo, makefile + "WRITE_GUARD = :\ncheck: ## [local] c\n\tc\n")
    assert len(errs) == 1 and "WRITE_GUARD" in errs[0], errs
