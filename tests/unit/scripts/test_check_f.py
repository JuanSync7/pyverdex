"""
title: Unit — check_structure check_F (tool spec body contract and owner roll-up)
kind: tests
layer: n/a
summary: check_F pinned. The owner half: config/project.json `accountability.default_owner` is read through scripts/config_loader.py's KEYS row (null, or a string that is one owner token never TBD or the word null in any case; null by default, and its refusal line puts that bound on the string, not on null) on every run, so a refused value is an error with no TBD document in the tree; a `kind: tool` or `agent` document whose frontmatter owner is `TBD` in any letter case inherits it, and with no default, or a refused one, is an error naming the document and the key; an owner outside the CONVENTIONS §12 grammar (a quoted or commented placeholder) is an error naming the document and the grammar; a written null (`null` in any letter case, or `~`) is an error the default does not cover, where an empty or missing owner stays a warning; build_corpus takes neither TBD nor a null spelling as a real owner; any other owner is never judged. The body half: a `kind: tool` spec's body is the seven sections CONVENTIONS §10 names, in that order; its `## Side effects` opens with the word that matches `tool_effect` (READ-ONLY / WRITES / MODEL-CALL); and its `## When to use` carries at least one `- NOT` bullet — the negative-scope line that says what the tool is not for and names the sibling that is. Seven specs complied by discipline (six carried the NOT line); this makes the discipline a rule so the eighth cannot quietly skip it. The tool spec owner file: `tool_spec.schema` names config/tool_spec/tool-spec.schema.json, whose `required`, `kind` const and `tool_effect` enum are the only owners of the spec contract; a spec is judged against it, a word it adds or drops moves the verdict, and an absent, unreadable or malformed file, or one whose `required` list drops `kind`, `public_api`, `tool_command` or `tool_effect`, is one error naming the key, once for many specs, with no built-in list behind it. A tool spec's `tool_command` runs the `public_api` script in a supported shape: an interpreter named python, python3 or python3.N followed by the script path, the same interpreter with `-m` and the script's module, or the script path itself as the program. A command that only names the path in an argument, an `echo`, a `-c` string or a second script's arguments, or that does not split into words, is an error that lists the accepted shapes.
"""

import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))
sys.path.insert(0, str(_ROOT / "scripts" / "jobs"))

import check_structure as cs  # noqa: E402

pytestmark = pytest.mark.unit

_BODY = """# query_corpus

## Command

`python scripts/query_corpus.py <q>`

## Purpose

Find nodes.

## When to use

- When an agent needs a node.
- NOT to build or mutate the corpus (that is `build_corpus`).

## Args

- `q` — the query.

## Output

JSON.

## Side effects

READ-ONLY. Reads the corpus; writes nothing.

## Used by

- agents/wiki_navigator
"""


def _find(text=_BODY, effect="read-only", path="agents/tools/query_corpus.tool.md"):
    return cs._tool_spec_body_findings(path, text, effect)


def test_a_conforming_spec_passes():
    assert _find() == []


@pytest.mark.parametrize(
    "section",
    ["Command", "Purpose", "When to use", "Args", "Output", "Side effects", "Used by"],
)
def test_a_missing_section_is_named(section):
    text = _BODY.replace("## %s\n" % section, "## Something else\n")
    errs = _find(text)
    assert len(errs) >= 1 and any(section in e for e in errs), errs


def test_sections_out_of_order_error():
    text = _BODY.replace(
        "## Purpose\n\nFind nodes.\n\n## When to use", "## When to use"
    ).replace("## Args", "## Purpose\n\nFind nodes.\n\n## Args")
    errs = _find(text)
    assert len(errs) == 1 and "order" in errs[0], errs


def test_an_extra_section_between_required_ones_is_allowed():
    text = _BODY.replace("## Args", "## Examples\n\nnone\n\n## Args")
    assert _find(text) == []


@pytest.mark.parametrize(
    "effect, word",
    [("read-only", "READ-ONLY"), ("writes", "WRITES"), ("model-call", "MODEL-CALL")],
)
def test_side_effects_must_open_with_the_word_for_the_declared_effect(effect, word):
    text = _BODY.replace("READ-ONLY. Reads", "%s. Reads" % word)
    assert _find(text, effect) == []


def test_side_effects_disagreeing_with_tool_effect_errors():
    """Frontmatter says writes, the body says READ-ONLY: an agent trusting either
    one is wrong half the time."""
    errs = _find(effect="writes")
    assert len(errs) == 1 and "WRITES" in errs[0] and "READ-ONLY" in errs[0], errs


def test_side_effects_opening_with_prose_errors():
    text = _BODY.replace("READ-ONLY. Reads the corpus", "It reads the corpus")
    errs = _find(text)
    assert len(errs) == 1 and "Side effects" in errs[0], errs


def test_a_when_to_use_without_a_not_line_errors():
    """The negative-scope line is the discriminator between siblings — the
    answer to 'why are these two separate tools?'. accountability_report was
    the one spec without it."""
    text = _BODY.replace(
        "- NOT to build or mutate the corpus (that is `build_corpus`).\n", ""
    )
    errs = _find(text)
    assert len(errs) == 1 and "NOT" in errs[0] and "When to use" in errs[0], errs


def test_a_not_line_in_another_section_does_not_count():
    text = _BODY.replace(
        "- NOT to build or mutate the corpus (that is `build_corpus`).\n", ""
    ).replace("JSON.\n", "JSON.\n\n- NOT a table.\n")
    errs = _find(text)
    assert len(errs) == 1 and "When to use" in errs[0], errs


def test_headings_inside_fenced_code_are_not_sections():
    text = _BODY.replace(
        "`python scripts/query_corpus.py <q>`", "```\n## Fake\npython x\n```"
    )
    assert _find(text) == []


# --- the owner roll-up: a TBD owner inherits accountability.default_owner ----

_KEY = ("accountability", "default_owner")
_DOTTED = "accountability.default_owner"


def _rollup(governed, default, *, refused=False):
    return cs._owner_rollup(governed, default, refused=refused)


def test_the_default_owner_row_is_an_optional_owner_token_defaulting_to_null():
    """Null is "no default configured": absent, a TBD owner has nothing to
    inherit, so it is red rather than quietly owned by a name nobody chose."""
    (row,) = cs.config_loader.rows(_KEY)
    assert row.type == "nonempty_str_or_null"
    assert row.default is None and not row.required
    assert row.file == cs.config_loader.CONFIG_FILE
    assert row.env is None and not row.secret
    assert "TBD" in row.meaning and "null" in row.meaning
    check, _text = row.accepts
    assert check(None) and check("platform-team") and check("ops@example.org")
    for bad in ("TBD", "tbd", "Tbd", "two words", "a/b", "", "null", "NULL", "~"):
        assert not check(bad), bad


def test_the_refusal_puts_the_bound_on_the_string_and_null_apart():
    """The bound judges the string: null is accepted on its own, so the line
    must not read as if null had to be an owner token."""
    _value, (line,) = cs._default_owner({"accountability": {"default_owner": "TBD"}})
    assert line.endswith(
        "; accepted: null, or a non-empty string with one owner token of "
        "letters, digits and `._@-`, never TBD or the word null in any case"
    ), line


# Spellings of the placeholder: TBD in any case is TBD.
_TBD_CASES = ["TBD", "tbd", "Tbd"]
# Owners outside CONVENTIONS section 12's grammar: a quoted or commented
# placeholder is neither TBD nor an owner, so it is red, never owned.
_OFF_GRAMMAR = ['"TBD"', "'TBD'", "TBD # later", "two words", '"ops"']


@pytest.mark.parametrize("owner", _TBD_CASES)
@pytest.mark.parametrize("kind", ["tool", "agent"])
def test_tbd_in_any_case_inherits_the_default(owner, kind):
    assert _rollup([("agents/x/README.md", kind, owner)], "ops") == ([], [])
    assert cs._effective_owner(owner, "ops") == "ops"


@pytest.mark.parametrize("owner", _TBD_CASES)
def test_tbd_in_any_case_with_no_default_is_an_error(owner):
    errs, warns = _rollup([("agents/x/README.md", "agent", owner)], None)
    assert warns == [] and len(errs) == 1, (errs, warns)
    assert "agents/x/README.md" in errs[0] and _DOTTED in errs[0], errs


@pytest.mark.parametrize("default", [None, "ops"])
@pytest.mark.parametrize("owner", _OFF_GRAMMAR)
def test_an_owner_outside_the_grammar_is_an_error_naming_doc_and_grammar(
    owner, default
):
    errs, warns = _rollup([("agents/tools/q.tool.md", "tool", owner)], default)
    assert warns == [] and len(errs) == 1, (errs, warns)
    assert "agents/tools/q.tool.md" in errs[0], errs
    assert "[A-Za-z0-9._@-]+" in errs[0] and "§12" in errs[0], errs


# The ways YAML writes null that the line parser keeps as text. An empty value
# reaches the roll-up as "", the missing-owner case, and stays a warning.
_NULL_SPELLINGS = ["null", "Null", "NULL", "nUlL", "~"]


@pytest.mark.parametrize("default", [None, "ops"])
@pytest.mark.parametrize("owner", _NULL_SPELLINGS)
@pytest.mark.parametrize("kind", ["tool", "agent"])
def test_a_null_owner_is_an_error_the_default_does_not_cover(owner, kind, default):
    """`owner: null` is an owner nobody is called, not the placeholder: it
    is refused as `~` always was, and never inherits the default."""
    errs, warns = _rollup([("agents/x/README.md", kind, owner)], default)
    assert warns == [] and len(errs) == 1, (errs, warns)
    assert "agents/x/README.md" in errs[0] and "null" in errs[0], errs
    assert "TBD" in errs[0] and _DOTTED in errs[0], errs
    assert cs._effective_owner(owner, default) is None


@pytest.mark.parametrize("default", [None, "ops"])
@pytest.mark.parametrize("owner", [None, ""])
def test_an_absent_or_empty_owner_still_warns(owner, default):
    errs, warns = _rollup([("agents/x/README.md", "agent", owner)], default)
    assert errs == [] and len(warns) == 1, (errs, warns)


def test_a_tbd_owner_under_a_refused_default_says_the_value_was_refused():
    errs, _warns = _rollup([("agents/x/README.md", "agent", "TBD")], None, refused=True)
    assert len(errs) == 1 and "refused" in errs[0], errs
    assert "gives no" not in errs[0], errs


@pytest.mark.parametrize("owner", _TBD_CASES + _NULL_SPELLINGS + [""])
def test_the_corpus_takes_neither_tbd_nor_null_as_a_real_owner(owner):
    """build_corpus and check_F agree on what names nobody: the placeholder,
    which the corpus fills from the default, and every null spelling."""
    import build_corpus as bc

    assert bc._real_owner(owner) is None
    assert bc._real_owner("ops") == "ops"


@pytest.mark.parametrize("kind", ["tool", "agent"])
def test_a_tbd_owner_with_a_default_inherits_it_and_says_nothing(kind):
    governed = [("agents/x/README.md", kind, "TBD")]
    assert _rollup(governed, "platform-team") == ([], [])


@pytest.mark.parametrize("kind", ["tool", "agent"])
def test_a_tbd_owner_with_no_default_is_an_error_naming_the_doc_and_the_key(kind):
    governed = [
        ("agents/x/README.md", kind, "TBD"),
        ("agents/y/README.md", kind, "TBD"),
    ]
    errs, warns = _rollup(governed, None)
    assert warns == []
    assert len(errs) == 2, errs
    for path, message in zip(
        ("agents/x/README.md", "agents/y/README.md"), errs, strict=True
    ):
        assert path in message and _DOTTED in message, message
        assert "config/project.json" in message, message


def test_the_effective_owner_is_the_default_for_tbd_and_the_doc_s_own_otherwise():
    assert cs._effective_owner("TBD", "platform-team") == "platform-team"
    assert cs._effective_owner("TBD", None) is None
    assert cs._effective_owner("docs-team", "platform-team") == "docs-team"
    assert cs._effective_owner("docs-team", None) == "docs-team"
    assert cs._effective_owner(None, "platform-team") is None


@pytest.mark.parametrize("default", [None, "platform-team"])
def test_a_real_owner_is_unaffected_by_the_default(default):
    governed = [("agents/tools/q.tool.md", "tool", "docs-team")]
    assert _rollup(governed, default) == ([], [])


@pytest.mark.parametrize("default", [None, "platform-team"])
def test_a_missing_owner_still_warns_whatever_the_default(default):
    """A missing owner is a frontmatter fault, not the placeholder: the default
    stands in for `TBD` only."""
    errs, warns = _rollup([("agents/x/README.md", "agent", None)], default)
    assert errs == []
    assert len(warns) == 1 and "agents/x/README.md" in warns[0], warns


def test_other_kinds_are_outside_the_roll_up():
    assert _rollup([("docs/guides/a.md", "guide", "TBD")], None) == ([], [])


# Kinds the roll-up does not hold to an owner, each a governed document whose
# owner the corpus still reads. None is a document whose `kind` is missing.
_OTHER_KINDS = ["readme", "guide", "rules", "design", "spec", None]


@pytest.mark.parametrize("default", [None, "ops"])
@pytest.mark.parametrize("kind", _OTHER_KINDS)
@pytest.mark.parametrize("owner", _OFF_GRAMMAR)
def test_an_owner_outside_the_grammar_in_any_kind_is_an_error_naming_the_grammar(
    owner, kind, default
):
    """KEEL-OWNER-3: a quoted `"alice"` on a README read as no owner in the
    corpus and no gate named the grammar, because only tools and agents were
    judged. The grammar holds for every governed document."""
    errs, warns = _rollup([("docs/x/README.md", kind, owner)], default)
    assert warns == [] and len(errs) == 1, (errs, warns)
    assert "docs/x/README.md" in errs[0] and owner in errs[0], errs
    assert "[A-Za-z0-9._@-]+" in errs[0] and "§12" in errs[0], errs


@pytest.mark.parametrize("default", [None, "ops"])
@pytest.mark.parametrize("kind", _OTHER_KINDS)
@pytest.mark.parametrize(
    "owner", [None, "", "alice", "docs-team", "a.b@c"] + _TBD_CASES + _NULL_SPELLINGS
)
def test_other_kinds_with_no_owner_a_real_owner_tbd_or_null_say_nothing(
    owner, kind, default
):
    """Only the grammar reaches past tools and agents: an owner is not required
    there, so an absent, null or placeholder owner is no finding."""
    assert _rollup([("docs/x/README.md", kind, owner)], default) == ([], [])


def test_the_default_owner_is_read_through_the_loader():
    manifest = {"accountability": {"default_owner": "platform-team"}}
    assert cs._default_owner(manifest) == ("platform-team", [])


def test_an_absent_default_owner_is_the_keys_default_and_prints_nothing(capsys):
    assert cs._default_owner({}) == (None, [])
    assert capsys.readouterr() == ("", "")


@pytest.mark.parametrize("bad", ["", "TBD", "two words", 7, [], "null", "Null", "~"])
def test_a_refused_default_owner_is_an_error_naming_the_key(bad):
    value, errs = cs._default_owner({"accountability": {"default_owner": bad}})
    assert value is None
    assert len(errs) == 1 and _DOTTED in errs[0], errs


def test_an_unreadable_manifest_leaves_no_default():
    value, errs = cs._default_owner(cs._NO_DATA)
    assert value is None and errs == []


# --- end to end: run_checks over a tree with a TBD agent README -------------

_AGENT_FM = (
    "---\nschema: keel-doc/1\ntitle: %s\nkind: %s\nlayer: n/a\nstatus: stable\nsummary: s\nid: %s\n"
    "created: 2026-01-01\nupdated: 2026-01-01\nvisibility: internal\n"
    "canonical: true\nowner: %s\n---\n\n# t\n"
)


def _labelled(root, name, kind, owner="me"):

    d = root / name
    d.mkdir(parents=True, exist_ok=True)
    slug = name.replace("/", "-")
    (d / "README.md").write_text(_AGENT_FM % (name, kind, slug + "-readme", owner))
    (d / "AGENTS.md").write_text(_AGENT_FM % (name, "rules", slug + "-rules", "me"))
    (d / "CLAUDE.md").write_text("@AGENTS.md\n", encoding="utf-8")


def _agent_tree(root, manifest, agents_owner="TBD"):
    import json

    for name in ("src", "tests", "docs", "config"):
        _labelled(root, name, "readme")
    _labelled(root, "agents", "agent", owner=agents_owner)
    (root / "config" / "project.json").write_text(json.dumps(manifest))
    return str(root)


@pytest.fixture
def _isolated(monkeypatch):
    for name in ("ROOT", "errors", "warnings", "GOVERNED"):
        monkeypatch.setattr(cs, name, getattr(cs, name))
    monkeypatch.setattr(cs, "_CONFIG_READ", dict(cs._CONFIG_READ))
    monkeypatch.setattr(cs, "_READ_REPORTED", set(cs._READ_REPORTED))


def test_a_tree_whose_tbd_agent_inherits_the_default_is_clean(tmp_path, _isolated):
    root = _agent_tree(tmp_path, {"accountability": {"default_owner": "ops"}})
    assert [f for f in cs.run_checks(root) if f[0] == "F"] == []


def test_a_tree_with_a_tbd_agent_and_no_default_errs_in_f(tmp_path, _isolated):
    root = _agent_tree(tmp_path, {})
    found = [f for f in cs.run_checks(root) if f[0] == "F"]
    assert len(found) == 1, found
    letter, tier, message = found[0]
    assert tier == "error" and "agents/README.md" in message, found
    assert _DOTTED in message, found


@pytest.mark.parametrize("bad", ["TBD", "not a token!", 42, ""])
def test_a_refused_default_is_an_error_with_no_tbd_document(tmp_path, _isolated, bad):
    """The key is judged on every run, not only when a TBD document needs it:
    the loader's own refusal line reaches the findings."""
    root = _agent_tree(tmp_path, {"accountability": {"default_owner": bad}}, "me")
    found = [f for f in cs.run_checks(root) if f[0] == "F"]
    assert len(found) == 1, found
    _letter, tier, message = found[0]
    assert tier == "error" and _DOTTED in message, found
    assert "accepted:" in message, found


def test_a_tbd_agent_under_a_refused_default_names_both(tmp_path, _isolated):
    root = _agent_tree(tmp_path, {"accountability": {"default_owner": "TBD"}})
    found = sorted(f[2] for f in cs.run_checks(root) if f[0] == "F")
    assert len(found) == 2, found
    assert any("accepted:" in m for m in found), found
    assert any("agents/README.md" in m and "refused" in m for m in found), found


@pytest.mark.parametrize("owner", ['"alice"', "'alice'", "alice # later"])
def test_a_quoted_owner_on_a_plain_readme_errs_in_f(tmp_path, _isolated, owner):
    root = _agent_tree(tmp_path, {"accountability": {"default_owner": "ops"}}, "me")
    _labelled(tmp_path, "docs/guides", "readme", owner=owner)
    found = [f for f in cs.run_checks(root) if f[0] == "F"]
    assert len(found) == 1, found
    _letter, tier, message = found[0]
    assert tier == "error" and "docs/guides/README.md" in message, found
    assert "[A-Za-z0-9._@-]+" in message, found


@pytest.mark.parametrize("owner", ['"TBD"', "TBD # later", "null", "NULL", "~"])
def test_a_quoted_or_commented_owner_in_frontmatter_errs(tmp_path, _isolated, owner):
    root = _agent_tree(tmp_path, {"accountability": {"default_owner": "ops"}}, owner)
    found = [f for f in cs.run_checks(root) if f[0] == "F"]
    assert len(found) == 1, found
    assert found[0][1] == "error" and "agents/README.md" in found[0][2], found


# --- the tool spec's own keys: one owner file, read through the loader -------

_SPEC_KEY = "tool_spec.schema"
_SPEC_SCHEMA = "config/tool_spec/tool-spec.schema.json"
_SPEC_REQUIRED = ["kind", "public_api", "tool_effect", "tool_command"]
_SPEC_EFFECTS = ["read-only", "writes", "model-call"]


_DEFAULT = object()


def _owner_schema(effects=_SPEC_EFFECTS, required=_SPEC_REQUIRED):
    return {
        "$schema": "https://json-schema.org/draft/2020-12/schema",
        "type": "object",
        "required": list(required),
        "properties": {
            "kind": {"const": "tool"},
            "public_api": {"type": "string"},
            "tool_command": {"type": "string"},
            "tool_effect": {"enum": list(effects)},
        },
    }


def _spec_text(effect, extra=""):
    body = _BODY.replace("READ-ONLY. Reads", "%s. Reads" % effect.upper())
    return (
        "---\nkind: tool\npublic_api: scripts/x.py\n"
        "tool_command: python3 scripts/x.py\ntool_effect: %s\n%s---\n\n%s"
        % (effect, extra, body)
    )


@pytest.fixture
def _spec_tree(tmp_path, monkeypatch):
    """A temporary tree holding one tool spec and the owner file its manifest
    names, with check_structure pointed at it and its caches emptied."""
    monkeypatch.setattr(cs, "ROOT", str(tmp_path))
    monkeypatch.setattr(cs, "errors", [])
    monkeypatch.setattr(cs, "warnings", [])
    monkeypatch.setattr(cs, "GOVERNED", [])
    monkeypatch.setattr(cs, "_CONFIG_READ", {})
    monkeypatch.setattr(cs, "_READ_REPORTED", set())
    monkeypatch.setattr(cs, "_CONFIG_REFUSALS", {})
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "x.py").write_text("")

    def build(
        effect="read-only", schema=_DEFAULT, manifest=None, extra="", *, as_dir=False
    ):
        import json

        if schema is _DEFAULT:
            schema = _owner_schema()

        cs.errors[:] = []
        cs._CONFIG_READ.clear()
        cs._READ_REPORTED.clear()
        if manifest is None:
            manifest = {"tool_spec": {"schema": _SPEC_SCHEMA}}
        (tmp_path / "config").mkdir(exist_ok=True)
        (tmp_path / "config" / "project.json").write_text(json.dumps(manifest))
        if schema is not None:
            path = tmp_path / _SPEC_SCHEMA
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(schema if isinstance(schema, str) else json.dumps(schema))
        if as_dir:
            (tmp_path / _SPEC_SCHEMA).mkdir(parents=True, exist_ok=True)
        spec = tmp_path / "agents" / "tools" / "x.tool.md"
        spec.parent.mkdir(parents=True, exist_ok=True)
        spec.write_text(_spec_text(effect, extra))
        cs.check_F()
        return list(cs.errors)

    return build


def test_a_value_in_the_owner_files_enum_passes(_spec_tree):
    assert _spec_tree("writes") == []


def test_a_value_outside_the_owner_files_enum_is_an_error(_spec_tree):
    errs = _spec_tree("executes")
    assert len(errs) == 1 and "tool_effect" in errs[0], errs
    assert "agents/tools/x.tool.md" in errs[0], errs


def test_a_value_the_owner_file_gains_passes(_spec_tree):
    """The file, not a list in code, owns the vocabulary: a tree whose file
    adds a word accepts a spec that uses it."""
    schema = _owner_schema(_SPEC_EFFECTS + ["network"])
    assert _spec_tree("network", schema=schema) == []


def test_a_value_the_owner_file_loses_is_an_error(_spec_tree):
    schema = _owner_schema(["read-only", "model-call"])
    errs = _spec_tree("writes", schema=schema)
    assert len(errs) == 1 and "tool_effect" in errs[0], errs


def test_a_required_key_the_owner_file_adds_is_demanded(_spec_tree):
    schema = _owner_schema(required=_SPEC_REQUIRED + ["tool_note"])
    schema["properties"]["tool_note"] = {"type": "string"}
    errs = _spec_tree("writes", schema=schema)
    assert len(errs) == 1 and "tool_note" in errs[0], errs
    assert _spec_tree("writes", schema=schema, extra="tool_note: x\n") == []


def test_a_key_the_owner_file_never_required_is_not_demanded(_spec_tree):
    schema = _owner_schema()
    schema["properties"]["tool_note"] = {"type": "string"}
    assert _spec_tree("writes", schema=schema) == []


@pytest.mark.parametrize("key", ["kind", "public_api", "tool_command", "tool_effect"])
def test_an_owner_file_that_drops_a_key_the_check_always_refused_is_refused(
    _spec_tree, key
):
    """Before the owner file existed check_F refused a spec with no kind, no
    public_api, no tool_command (it must invoke public_api) or no tool_effect,
    whatever any list said; an owner file that stops requiring one must not
    reopen that."""
    schema = _owner_schema(required=[k for k in _SPEC_REQUIRED if k != key])
    errs = _spec_tree("writes", schema=schema)
    assert len(errs) == 1, errs
    assert _SPEC_KEY in errs[0] and "`%s`" % key in errs[0], errs
    assert "does not require and describe" in errs[0], errs


@pytest.mark.parametrize("key", ["kind", "public_api", "tool_command", "tool_effect"])
def test_an_owner_file_that_does_not_describe_a_forced_key_is_refused(_spec_tree, key):
    schema = _owner_schema()
    del schema["properties"][key]
    errs = _spec_tree("writes", schema=schema)
    assert len(errs) == 1 and "`%s`" % key in errs[0], errs


@pytest.mark.parametrize(
    "schema, manifest, cause",
    [
        (None, None, "absent file"),
        ("{not json", None, "malformed file"),
        ({"properties": {}}, None, "no tool_effect enum"),
        (_owner_schema(effects=[]), None, "empty enum"),
        (_owner_schema(effects=["ok", 3]), None, "non-string enum member"),
        (_owner_schema(), {}, "no tool_spec key"),
    ],
)
def test_an_unusable_owner_file_fails_closed_naming_file_and_key(
    _spec_tree, schema, manifest, cause
):
    errs = _spec_tree("read-only", schema=schema, manifest=manifest)
    assert errs, cause
    joined = " | ".join(errs)
    assert _SPEC_KEY in joined, (cause, errs)
    if manifest is None:
        assert _SPEC_SCHEMA in joined, (cause, errs)
    assert not any("tool_effect must be one of" in e for e in errs), (cause, errs)


@pytest.mark.parametrize("bad", ["kind", None, {"kind": 1}, 7, []])
def test_a_required_that_is_not_a_list_of_names_fails_closed(_spec_tree, bad):
    """The value is set after the schema is built: the builder wraps its own
    argument in list(), which would turn a string into a list of letters."""
    schema = _owner_schema()
    schema["required"] = bad
    errs = _spec_tree("read-only", schema=schema)
    assert len(errs) == 1, errs
    assert _SPEC_KEY in errs[0] and "non-empty `required` list" in errs[0], errs


@pytest.mark.parametrize("bad", ["read-only", None, {"a": 1}, 3])
def test_an_enum_that_is_not_a_list_fails_closed(_spec_tree, bad):
    schema = _owner_schema()
    schema["properties"]["tool_effect"]["enum"] = bad
    errs = _spec_tree("read-only", schema=schema)
    assert len(errs) == 1, errs
    assert _SPEC_KEY in errs[0] and "tool_effect.enum" in errs[0], errs


@pytest.mark.parametrize(
    "text, kind",
    [("[]", "array"), ("null", "null"), ("3", "integer"), ('"x"', "string")],
)
def test_an_owner_file_whose_top_level_is_not_an_object_fails_closed(
    _spec_tree, text, kind
):
    errs = _spec_tree("read-only", schema=text)
    assert len(errs) == 1, errs
    assert _SPEC_KEY in errs[0] and _SPEC_SCHEMA in errs[0], errs
    assert "top level" in errs[0] and kind in errs[0], errs


def test_an_owner_path_that_is_a_directory_fails_closed(_spec_tree):
    errs = _spec_tree("read-only", schema=None, as_dir=True)
    assert len(errs) == 1, errs
    assert _SPEC_KEY in errs[0] and _SPEC_SCHEMA in errs[0], errs
    assert "cannot be" in errs[0], errs


def test_an_unusable_owner_file_is_reported_once_for_many_specs(_spec_tree):
    errs = _spec_tree("read-only", schema="{not json")
    other = cs.ROOT + "/agents/tools/y.tool.md"
    with open(other, "w") as fh:
        fh.write(_spec_text("read-only"))
    cs.errors[:] = []
    cs.check_F()
    assert len([e for e in cs.errors if _SPEC_KEY in e]) == 1, (errs, cs.errors)


def test_no_tool_spec_needs_no_owner_file(tmp_path, monkeypatch):
    monkeypatch.setattr(cs, "ROOT", str(tmp_path))
    monkeypatch.setattr(cs, "errors", [])
    monkeypatch.setattr(cs, "GOVERNED", [])
    monkeypatch.setattr(cs, "_CONFIG_READ", {})
    (tmp_path / "agents").mkdir()
    cs.check_F()
    assert cs.errors == []


def test_the_vocabulary_is_no_longer_a_literal_in_the_checker():
    assert not hasattr(cs, "TOOL_EFFECTS")


def test_the_shipped_owner_file_names_itself_the_only_owner():
    import json

    path = _ROOT / _SPEC_SCHEMA
    schema = json.loads(path.read_text(encoding="utf-8"))
    effect = schema["properties"]["tool_effect"]
    assert "only owner" in effect["description"]
    assert effect["enum"] == _SPEC_EFFECTS
    assert sorted(schema["required"]) == sorted(_SPEC_REQUIRED)


# --- tool_command: the script sits where the program runs, not anywhere in the text

_COMMAND_LINE = "tool_command: python3 scripts/x.py"


def _with_command(monkeypatch, command):
    """Make the fixture's spec carry *command* as its tool_command, written
    plain: the frontmatter reader keeps a quoted value's quotes."""
    plain = _spec_text

    def spec(effect, extra=""):
        return plain(effect, extra).replace(_COMMAND_LINE, "tool_command: " + command)

    monkeypatch.setattr(sys.modules[__name__], "_spec_text", spec)


@pytest.mark.parametrize(
    "command",
    [
        "python3 scripts/x.py",
        "python scripts/x.py --json",
        "python3.11 ./scripts/x.py QUERY --corpus wiki/corpus.json",
        "/usr/bin/python3 scripts/x.py",
        "python3 -B scripts/x.py",
        "python3 -m scripts.x --json",
        "scripts/x.py --help",
        "./scripts/x.py",
    ],
)
def test_a_command_that_runs_the_script_in_a_supported_shape_passes(
    _spec_tree, monkeypatch, command
):
    _with_command(monkeypatch, command)
    assert _spec_tree("writes") == []


@pytest.mark.parametrize(
    "command",
    [
        "echo scripts/x.py",
        "cat scripts/x.py",
        "python3 scripts/y.py scripts/x.py",
        "python3 scripts/y.py --config=scripts/x.py",
        "python3 -c 'scripts/x.py'",
        "python3 -m scripts.y scripts/x.py",
        "python3 scripts/x.pyc",
        "python3 xscripts/x.py",
        "python3 scripts/x.py; rm -rf .",
        "python3 'scripts/x.py",
        "python3",
        "make scripts/x.py",
    ],
)
def test_a_command_that_only_mentions_the_script_is_an_error(
    _spec_tree, monkeypatch, command
):
    _with_command(monkeypatch, command)
    errs = _spec_tree("writes")
    assert len(errs) == 1, errs
    assert "tool_command" in errs[0] and "scripts/x.py" in errs[0], errs
    assert "agents/tools/x.tool.md" in errs[0], errs
    assert "accepted" in errs[0] and "python3 -m" in errs[0], errs


@pytest.mark.parametrize("replacement", ["", "kind:\n"])
def test_a_missing_tool_kind_is_reported_once(_spec_tree, monkeypatch, replacement):
    original = _spec_text
    monkeypatch.setattr(
        sys.modules[__name__],
        "_spec_text",
        lambda effect, extra="": original(effect, extra).replace(
            "kind: tool\n", replacement
        ),
    )
    errs = _spec_tree("read-only")
    assert errs == ["agents/tools/x.tool.md: tool spec missing 'kind'"]
