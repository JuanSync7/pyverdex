"""
title: Unit — Makefile and documentation reference readers
kind: tests
layer: n/a
summary: Catalogue calls, help selection, effect reachability and Markdown links retain every judged input.
"""

import json
import re
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))

import check_structure as cs  # noqa: E402
import run_make_target as runner  # noqa: E402

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "mention", ["echo scripts/mention.py", "test -f scripts/mention.py"]
)
def test_catalogue_counts_command_positions(mention):
    rules = cs._make_rules("check-all:\n\t%s\n\t$(PY) scripts/run.py\n" % mention)
    assert cs._scripts_reachable_from(rules, "check-all") == {"scripts/run.py"}


@pytest.mark.parametrize(
    "command,expected",
    [
        ("scripts/check.py --check", {"scripts/check.py"}),
        (
            "python3 -B scripts/check.py scripts/data.py",
            {"scripts/check.py", "scripts/data.py"},
        ),
        ("$(PY) -c 'print(1)' scripts/data.py", {"scripts/data.py"}),
        ('echo "text; python3 scripts/data.py"', set()),
        ("test -f scripts/data.py && $(PY) scripts/check.py", {"scripts/check.py"}),
        ('value="$$($(PY) scripts/check.py)"', {"scripts/check.py"}),
        ('echo "$$(python3 scripts/check.py)"', {"scripts/check.py"}),
        ("echo '$$(python3 scripts/data.py)'", set()),
        ('value="`python3 scripts/check.py`"', {"scripts/check.py"}),
    ],
)
def test_catalogue_follows_shell_commands_and_python_script_arguments(
    command, expected
):
    rules = cs._make_rules("check-all:\n\t%s\n" % command)
    assert cs._scripts_reachable_from(rules, "check-all") == expected


@pytest.mark.parametrize("flag", ["v", "c", "q", "L", "x"])
def test_help_refuses_unmodelled_grep_flags(flag, monkeypatch):
    monkeypatch.setattr(cs, "_grep_matches", lambda _p, lines, _w: [True] * len(lines))
    errors, warnings = cs._help_parity_findings(
        [
            (
                "Makefile",
                "help:\n\tgrep -hE%s '^.*:.*## ' $(MAKEFILE_LIST)\nx: ## x\n" % flag,
            )
        ]
    )
    assert errors == []
    assert len(warnings) == 1 and "unverified" in warnings[0]


@pytest.mark.parametrize(
    "recipe",
    [
        "grep -E '^.*:.*## ' -v $(MAKEFILE_LIST)",
        "grep -E '^.*:.*## ' $(MAKEFILE_LIST) -c",
        "grep -E '^.*:.*## ' $(MAKEFILE_LIST) --max-count=1",
        "grep -E '^.*:.*## ' $(MAKEFILE_LIST) | grep -v 'hidden' -c",
        "grep -E '^.*:.*## ' $(MAKEFILE_LIST) | grep --count '##'",
        "grep -E '^.*:.*## ' $(MAKEFILE_LIST) | grep nothing",
    ],
)
def test_help_refuses_a_grep_it_reads_only_in_part(recipe):
    """grep takes an option after its pattern too, and a later grep with a long
    option or an unquoted pattern still changes what the help lists."""
    errors, warnings = cs._help_parity_findings(
        [("Makefile", "help:\n\t%s\nx: ## x\n" % recipe)]
    )
    assert errors == []
    assert len(warnings) == 1 and "unverified" in warnings[0], warnings


@pytest.mark.parametrize(
    "recipe",
    [
        "grep -E '^.*:.*## ' -- $(MAKEFILE_LIST) 2>/dev/null",
        "grep -E '^.*:.*## ' $(MAKEFILE_LIST) | grep -v 'hidden'; printf -- '-c'",
        "grep -E '^.*:.*## |grep' $(MAKEFILE_LIST) | sort -u",
    ],
)
def test_help_reads_a_grep_beside_other_commands_options(recipe):
    makefile = "help:\n\t%s\nx: ## x\n" % recipe
    assert cs._help_parity_findings([("Makefile", makefile)]) == ([], [])


@pytest.mark.parametrize("flag", ["c", "q", "L", "x"])
def test_help_refuses_unmodelled_exclusion_flags(flag):
    errors, warnings = cs._help_parity_findings(
        [
            (
                "Makefile",
                "help:\n\tgrep -E '^.*:.*## ' $(MAKEFILE_LIST) | grep -v%s 'hidden'\nx: ## x\n"
                % flag,
            )
        ]
    )
    assert errors == []
    assert len(warnings) == 1 and "unverified" in warnings[0]


def test_catalogue_reads_both_targets():
    rules = cs._make_rules("a b:\n\t$(PY) scripts/run.py\n")
    for target in ("a", "b"):
        assert cs._scripts_reachable_from(rules, target) == {"scripts/run.py"}


def test_help_judges_both_targets(monkeypatch):
    monkeypatch.setattr(cs, "_grep_matches", lambda _p, lines, _w: [False] * len(lines))
    errors, warnings = cs._help_parity_findings(
        [("Makefile", "help:\n\tgrep -E '^a:' $(MAKEFILE_LIST)\na b: ## both\n")]
    )
    assert warnings == []
    assert len(errors) == 2
    assert "'a'" in errors[0] and "'b'" in errors[1]


@pytest.mark.parametrize("reference", ["$(M)", "${M}"])
@pytest.mark.parametrize("site", ["prerequisite", "goal", "target"])
def test_embedded_make_variables_are_unresolved(tmp_path, reference, site):
    name = "build-" + reference
    source = {
        "prerequisite": "check: %s ## [local] check\n" % name,
        "goal": "check: ## [local] check\n\t$(MAKE) %s\n" % name,
        "target": "%s: ## [tree] build\n\tbuild\ncheck: %s ## [local] check\n"
        % (name, name),
    }[site]
    (tmp_path / "Makefile").write_text(source, encoding="utf-8")
    effects, diagnostics = cs.target_effects(str(tmp_path))
    assert diagnostics or effects["check"][0] is None
    assert name in " ".join(diagnostics or [effects["check"][1]])


@pytest.mark.parametrize("count", [1, 2, 3])
def test_make_continuations_count_trailing_backslashes(count):
    source = "a: " + "\\" * count + "\nb: ## [invalid] label\n"
    lines = cs._logical_lines(source)
    assert len(lines) == (2 if count % 2 else 3)
    rules = {rule.target for rule in cs.make_target_rules(source)}
    assert ("b" in rules) == (count % 2 == 0)
    if count == 2:
        policy = cs.config_loader.read(str(_ROOT))["make_targets"]
        errors, _warnings = cs._effect_findings([("Makefile", source)], policy)
        assert any("b" in error and "invalid" in error for error in errors)


def test_closed_make_grammar_skips_define_body():
    source = "define BODY\none:: two\nendef\ncheck: ## [local] check\n"
    assert cs._closed_make_errors([("Makefile", source)]) == []


def test_eval_in_define_stays_refused():
    source = "define BODY\n$(eval one: two)\nendef\n"
    assert any(
        "eval" in error for error in cs._closed_make_errors([("Makefile", source)])
    )


@pytest.mark.parametrize(
    "command",
    [
        "cd sub && $(MAKE) build",
        "env -C sub $(MAKE) build",
        "env --chdir=sub ${MAKE} build",
        "make -C sub build",
        "make --directory=sub build",
    ],
)
def test_recursion_into_another_directory_is_unresolved(command):
    targets, unresolved = cs._recursions(command)
    assert targets == [] and unresolved


@pytest.mark.parametrize(
    "command",
    ['echo "usage: make -C sub build"', "echo make -C sub build", "test -f make"],
)
def test_plain_make_mentions_are_not_recursions(command):
    assert cs._recursions(command) == ([], [])


def test_gate_runner_refuses_changed_directory_before_running(tmp_path):
    (tmp_path / "config").mkdir()
    project = cs.config_loader.read(str(_ROOT))
    (tmp_path / "config" / "project.json").write_text(
        json.dumps({key: project[key] for key in ("make_targets", "child_env")}),
        encoding="utf-8",
    )
    (tmp_path / "Makefile").write_text(
        "check: ## [local] check\n\tcd sub && $(MAKE) build\n", encoding="utf-8"
    )

    def forbidden(*_args):
        pytest.fail("a refused target must never run make or read a snapshot")

    result = runner.run_target(
        "check", cwd=str(tmp_path), runner=forbidden, snapshot=forbidden
    )
    assert result["refused"] and "cannot follow" in result["output"]


@pytest.mark.parametrize(
    "assignments,expected",
    [
        ("P = first\nP = last", "last"),
        ("P = last\nP = first", "first"),
        ("P := first\nP := last", "last"),
        ("P := last\nP := first", "first"),
        ("P ?= first\nP = last", "last"),
        ("P = first\nP ?= last", "first"),
        ("P = first\nP += last", "first last"),
        ("P += last\nP = first", "first"),
        ("V = old\nP := $(V)\nV = new", "old"),
        ("V = old\nP = $(V)\nV = new", "new"),
        ("V = old\nP := start\nP += $(V)\nV = new", "start old"),
        ("V = old\nP = start\nP += $(V)\nV = new", "start new"),
    ],
)
def test_help_variables_follow_assignment_operators(assignments, expected):
    assert cs._expand_make_vars("$(P)", [("Makefile", assignments)]) == expected


@pytest.mark.parametrize("head", ["one two&:", "one two &:"])
def test_grouped_rules_keep_the_last_target(head):
    rules = cs.make_target_rules(head + " ## [invalid] label\n\tbuild\n")
    assert [rule.target for rule in rules] == ["one", "two"]
    policy = cs.config_loader.read(str(_ROOT))["make_targets"]
    errors, _warnings = cs._effect_findings(
        [("Makefile", head + " ## [invalid] label\n")], policy
    )
    assert any("`one`" in error and "invalid" in error for error in errors)
    assert any("`two`" in error and "invalid" in error for error in errors)


def _links(text, **more):
    files = {"index.md": text, **more}
    return cs._crossref_findings(files, set(files))


def test_standalone_html_anchor_resolves():
    assert _links('[go](#x)\n\n<a id="x"></a>\n') == []


def test_percent_encoded_heading_fragment_resolves():
    assert _links("[go](#caf%C3%A9)\n\n# Café\n") == []


@pytest.mark.parametrize(
    "link", ["[broken\ntext](missing.md)", "[broken](\nmissing.md)"]
)
def test_wrapped_links_are_checked_at_their_start_line(link):
    errors = _links("Intro\n\n" + link + "\n")
    assert len(errors) == 1 and "index.md:3:" in errors[0]
    assert "missing.md" in errors[0]


def test_balanced_parentheses_in_link_path_resolve():
    assert _links("[go](f_(x).md)", **{"f_(x).md": "# File"}) == []


@pytest.mark.parametrize(
    "heading,anchor",
    [
        ("> # Quoted", "quoted"),
        ("- # Bulleted", "bulleted"),
        ("1. # Numbered", "numbered"),
        ("> Quoted\n> ===", "quoted"),
        ("- Bulleted\n  ===", "bulleted"),
        ("1. Numbered\n   ===", "numbered"),
        ("> - Nested\n>   ===", "nested"),
    ],
)
def test_container_headings_have_anchors(heading, anchor):
    assert _links("[go](#%s)\n\n%s\n" % (anchor, heading)) == []


@pytest.mark.parametrize(
    "text", ["> Quoted\n===", "- Bulleted\n===", "> - Nested\n> ==="]
)
def test_setext_underlines_cannot_cross_container_boundaries(text):
    anchor = text.splitlines()[0].split()[-1].lower()
    errors = _links("[go](#%s)\n\n%s\n" % (anchor, text))
    assert len(errors) == 1 and "matches no heading" in errors[0]


@pytest.mark.parametrize("path", ["docs/", "docs", "./docs/", "docs/README.md"])
def test_an_anchor_on_a_folder_link_is_read_in_its_readme(path):
    files = {"index.md": "[go](%s#setup) [bad](%s#gone)" % (path, path)}
    files["docs/README.md"] = "# Setup"
    errors = cs._crossref_findings(files, set(files) | {"docs"})
    assert (
        len(errors) == 1
        and "'#gone' matches no heading of docs/README.md" in (errors[0])
    )


def test_an_anchor_on_a_link_to_the_root_is_read_in_the_root_readme():
    files = {"docs/a.md": "[go](../#setup) [bad](/#gone)", "README.md": "# Setup"}
    errors = cs._crossref_findings(files, set(files) | {"docs"})
    assert len(errors) == 1 and "'#gone' matches no heading of README.md" in errors[0]


def test_code_spans_cannot_join_separate_link_tokens():
    assert _links("[a]`c`(missing.md)") == []


def test_document_anchors_are_computed_once_per_run(monkeypatch):
    calls = []
    original = cs._anchors

    def counted(text):
        calls.append(text)
        return original(text)

    monkeypatch.setattr(cs, "_anchors", counted)
    files = {
        "a.md": "[go](target.md#title)",
        "b.md": "[go](target.md#title)",
        "target.md": "# Title",
    }
    assert cs._crossref_findings(files, set(files)) == []
    assert calls == ["# Title"]
    files["target.md"] = "# Changed"
    errors = cs._crossref_findings(files, set(files))
    assert len(errors) == 2 and calls == ["# Title", "# Changed"]


@pytest.mark.parametrize(
    "command",
    [
        "{ $(PY) x.py; }",
        "( $(PY) x.py )",
        "timeout 5 $(PY) x.py",
        "time $(PY) x.py",
        "env -i $(PY) x.py",
        "uv run $(PY) x.py",
        "bash -c '$(PY) x.py'",
        "while true; do $(PY) x.py; done",
        "while $(PY) x.py; do :; done",
        "$(PY) -W error x.py",
        "x.py>out",
        '"$$py" x.py',
        "$(ROOT)/x.py",
        "unsupported 'x.py",
    ],
)
def test_catalogue_never_drops_scripts_in_unmodelled_commands(command):
    rules = cs._make_rules("check:\n\t%s\n" % command)
    assert set(cs._PY_SCRIPT.findall(command)) <= cs._scripts_reachable_from(
        rules, "check"
    )


def test_real_makefile_catalogue_preserves_head_scripts():
    text = (_ROOT / "Makefile").read_text(encoding="utf-8")
    # This is HEAD's single-target reader and broad recipe-path scan, retained
    # as an independent lower bound rather than calling the replacement reader.
    old, current = {}, None
    rule_head = re.compile(r"^([^\s:#=$]+)\s*:(?!=)([^#\n]*?)\s*(?:##.*)?$")
    recurse = re.compile(r"\$[({]MAKE[)}]\s+(?:-\S+\s+)*([A-Za-z0-9_][A-Za-z0-9_.-]*)")
    for line in re.sub(r"\\\n[ \t]*", " ", text).split("\n"):
        if line.startswith("\t"):
            if current is not None:
                command = cs._recipe_command(line)
                old[current][1].update(cs._PY_SCRIPT.findall(command))
                old[current][0].extend(recurse.findall(command))
            continue
        if (
            not line.strip()
            or line.lstrip().startswith("#")
            or cs._MAKE_CONDITIONAL.match(line)
        ):
            continue
        match = rule_head.fullmatch(line)
        if match is None or re.fullmatch(r"\.[A-Z_]+", match.group(1)):
            current = None
            continue
        current = match.group(1)
        old.setdefault(current, ([], set()))[0].extend(
            word for word in match.group(2).split() if not word.startswith("$")
        )
    rules = cs._make_rules(text)
    for target in old:
        expected, pending, seen = set(), [target], set()
        while pending:
            name = pending.pop()
            if name in seen or name not in old:
                continue
            seen.add(name)
            children, scripts = old[name]
            expected.update(scripts)
            pending.extend(children)
        assert expected <= cs._scripts_reachable_from(rules, target), target


@pytest.mark.parametrize(
    "command",
    [
        "if make -C sub build; then :; fi",
        "! make -C sub build",
        "time make -C sub build",
        "(cd sub && make)",
        "cd sub && make;",
        "pushd sub && $(MAKE) build",
        "bash -c 'make -C sub build'",
        "env -S 'make -C sub build'",
        '"make" -C sub build',
        "/usr/bin/make -C sub build",
        "bash -c 'cd sub && $(MAKE) build'",
        'sh -c "cd sub && ${MAKE} build"',
        "'cd' sub && $(MAKE) build",
        '"pushd" sub && ${MAKE} build',
        "env -S 'sh -c' $(MAKE) build",
        "eval 'cd sub' && ${MAKE} build",
        "env -S 'sh -c \"cd sub; exec $$@\"' sh make build",
        "/usr/bin/env --split-string='sh -c \"cd sub; exec $$@\"' sh make build",
    ],
)
def test_effects_refuse_wrapped_make_in_another_folder(tmp_path, command):
    (tmp_path / "Makefile").write_text(
        "check: ## [local] check\n\t%s\n" % command, encoding="utf-8"
    )
    effects, diagnostics = cs.target_effects(str(tmp_path))
    assert diagnostics or effects["check"][0] is None


@pytest.mark.parametrize("prefix", ["export ", "override ", "export override ", ""])
@pytest.mark.parametrize("operator", ["=", ":=", "::="])
def test_help_reads_assignment_modifiers(prefix, operator):
    source = "P = old\n%sP %s new\n" % (prefix, operator)
    assert cs._expand_make_vars("$(P)", [("Makefile", source)]) == "new"


def test_recipe_assignment_cannot_override_make_variable():
    source = "P = actual\nother:\n\tP=recipe\n"
    assert cs._expand_make_vars("$(P)", [("Makefile", source)]) == "actual"


@pytest.mark.parametrize("later", ["P = ignored", "P := ignored", "P += ignored"])
def test_override_assignment_keeps_precedence(later):
    source = "override P = actual\n%s\n" % later
    assert cs._expand_make_vars("$(P)", [("Makefile", source)]) == "actual"


@pytest.mark.parametrize(
    "conditional",
    ["ifdef FLAG", "ifndef FLAG", "ifeq ($(FLAG),yes)", "ifneq ($(FLAG),yes)"],
)
def test_conditional_help_pattern_is_unverified(conditional):
    source = (
        "P = ^nothing$\n%s\nP = ^.*:.*## \nendif\n"
        "help:\n\tgrep -E '$(P)' $(MAKEFILE_LIST)\ncheck: ## check\n"
    ) % conditional
    errors, warnings = cs._help_parity_findings([("Makefile", source)])
    assert errors == [] and any("unverified" in warning for warning in warnings)


@pytest.mark.parametrize(
    "html",
    [
        '<a name="x">',
        '<div><a id="x"></a></div>',
        '<p><a id="x"></a></p>',
        '<h2><a id="x"></a></h2>',
    ],
)
def test_html_anchors_survive_html_blocks(html):
    assert _links("[go](#x)\n\n%s\n" % html) == []


@pytest.mark.parametrize(
    "source",
    [
        "$(info a: b)",
        "$(if $(FLAG),,$(error X: y))",
        "${info a: b}",
        "${if ${FLAG},,${error X: y}}",
    ],
)
def test_top_level_make_functions_are_not_rules(source):
    assert cs._closed_make_errors([("Makefile", source + "\n")]) == []


@pytest.mark.parametrize("link", ["[a](f((x)).md)", "[a](foo(bar.md)"])
def test_unparsed_link_destinations_are_reported(link):
    errors = _links("Intro\n\n" + link)
    assert len(errors) == 1 and "index.md:3:" in errors[0]
    assert "cannot parse" in errors[0]


@pytest.mark.parametrize(
    "command,goals,opaque",
    [
        ('@printf "Usage: make <target>\\n"', [], False),
        ("command -v make", [], False),
        ("command -pv make", [], False),
        ("bash scripts/a.sh && $(MAKE) t", ["t"], False),
        ('@echo "run $(MAKE) help"', [], False),
        (
            "command -v npm >/dev/null || { echo \"run 'make fe-install' first\" >&2; exit 1; }",
            [],
            False,
        ),
        ('echo go && bash -c "cd sub && make x"', [], True),
        ('echo "a"; eval "cd sub && make x"', [], True),
        ("echo a#b; cd sub && make x", [], True),
        ("echo $$(make -C sub x)", [], True),
        ("echo `make -C sub x`", [], True),
        ("gmake -C sub x", [], True),
        ("$$MAKE -C sub x", [], True),
        ("${MAKE} t", ["t"], False),
        ("$MAKE t", ["t"], False),
        ("/usr/bin/make t", ["t"], False),
        ("type make; which make", [], False),
        ("env X=y exec time nice -n 2 nohup command make t", ["t"], False),
        ('echo "unterminated make x', [], True),
        ('echo "make>x', [], True),
        ('echo "unterminated text', [], False),
        ("echo a#b; make t", ["t"], False),
        ('echo "if" make t', [], False),
        ("echo then make t", [], False),
        ("printf if make t", [], False),
        ('echo "&&" make t', [], False),
        (r"echo \; make t", [], False),
        (r"echo a\ #b; make t", ["t"], False),
        ('echo go && bash -ec "cd sub && make x"', [], True),
        ("echo $$(make)", [], True),
    ],
)
def test_round3_recursion_commands(tmp_path, command, goals, opaque):
    found, unresolved = cs._recursions(command)
    assert found == goals
    assert bool(unresolved) == opaque
    (tmp_path / "Makefile").write_text(
        "check: ## [local] check\n\t%s\nt: ## [local] child\n" % command,
        encoding="utf-8",
    )
    effects, diagnostics = cs.target_effects(str(tmp_path))
    assert diagnostics == []
    assert (effects["check"][0] is None) == opaque


@pytest.mark.parametrize(
    "command,expected",
    [
        ("echo a#b; $(PY) scripts/x.py", {"scripts/x.py"}),
        (r"echo a\ #b; $(PY) scripts/x.py", {"scripts/x.py"}),
        ("[ $${#V} -gt 0 ] && $(PY) scripts/x.py", {"scripts/x.py"}),
        ("echo $(shell $(PY) scripts/x.py)", {"scripts/x.py"}),
        ("$(PY) -m coverage run scripts/x.py", {"scripts/x.py"}),
        ("$(PY) a.py b.py", {"a.py", "b.py"}),
        ("command $(PY) scripts/x.py -v", {"scripts/x.py"}),
        ("echo a#b; bash -c '$(PY) scripts/x.py'", {"scripts/x.py"}),
        ("echo 'a.py' # $(PY) missing.py", set()),
    ],
)
def test_round3_catalogue_commands(command, expected):
    rules = cs._make_rules("check:\n\t%s\n" % command)
    assert cs._scripts_reachable_from(rules, "check") == expected


@pytest.mark.parametrize("name", ["define-docs", "define.docs", "define_docs"])
def test_define_requires_a_separate_word(name):
    text = "%s: ## [local] docs\ncheck: ## [invalid] check\n" % name
    assert [r.target for r in cs.make_target_rules(text)] == [name, "check"]
    policy = cs.config_loader.read(str(_ROOT))["make_targets"]
    errors, _warnings = cs._effect_findings([("Makefile", text)], policy)
    assert any("invalid" in error for error in errors)


@pytest.mark.parametrize("target", ["$(VENV)/bin/activate", "${VENV}/bin/activate"])
def test_variable_target_alone_is_not_a_global_refusal(target):
    source = "%s: requirements.txt\n\ttouch output\ncheck: ## [local] check\n" % target
    assert cs._closed_make_errors([("Makefile", source)]) == []
    rule = next(r for r in cs.make_target_rules(source) if r.target == "check")
    assert rule.unresolved == []


@pytest.mark.parametrize("target", ["$(BUILD)/%.o", "${BUILD}/%.o"])
def test_variable_pattern_exemption_still_applies(target):
    assert (
        cs._closed_make_errors(
            [("Makefile", target + ":\n")],
            {"Makefile:" + target: {"count": 1, "reason": "generated objects"}},
        )
        == []
    )


@pytest.mark.parametrize(
    "link", ["[a]()", "[a](x.md (title))", "[a](x.md (title words))"]
)
def test_empty_destinations_and_parenthesized_titles_resolve(link):
    assert _links(link, **{"x.md": "# X\n"}) == []


@pytest.mark.parametrize("operator", ["!=", ":::="])
def test_computed_make_assignment_invalidates_previous_value(operator):
    source = "P = old\nP %s new\n" % operator
    assert cs._expand_make_vars("$(P)", [("Makefile", source)]) == "$(P)"
    assert cs._closed_make_errors([("Makefile", source)]) == []
