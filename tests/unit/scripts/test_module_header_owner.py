"""
title: Unit — the module header's one owner file, read by check_O and check_V
kind: tests
layer: n/a
summary: config/module_header/module-header.schema.json, which `module_header.schema` names, owns exactly three things of a module header: the nine keys the parser reads, the effect words and the rerun words. Each is shown to be read from the file and from nowhere else, on a temporary tree. A key the file adds is read by the parser, an effect word it loses turns a header that used it into a check_V error, and a rerun word it loses does the same. A file that is missing, a directory, not JSON, an array or null at the top level, a `properties` that is not an object, an enum that is not a list or holds a non-string, or that omits a key a check reads, is one error naming `module_header.schema` and the file, however many modules the tree holds, from check_O and from check_V alike, and no built-in list stands in. The literals the checks once held are gone, no pure function carries a default policy, and scripts/corpus_level.py, which does not import the config loader and so does not read the file, keeps a key list held to a subset of the file's.
"""

import copy
import inspect
import json
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))

import check_structure as cs  # noqa: E402
import config_loader  # noqa: E402
import corpus_level  # noqa: E402

pytestmark = pytest.mark.unit

_KEY = "module_header.schema"
_REL = "config/module_header/module-header.schema.json"
_KEYS = (
    "title",
    "summary",
    "layer",
    "public_api",
    "owner",
    "visibility",
    "effect",
    "rerun",
    "rerun_proof",
)
_DEFAULT = object()


def _real_schema():
    return json.loads((_ROOT / _REL).read_text(encoding="utf-8"))


def _schema(keys=_KEYS, effects=("read-only", "writes", "model-call"), reruns=None):
    schema = _real_schema()
    schema["properties"] = {
        k: copy.deepcopy(schema["properties"].get(k, {"type": "string"})) for k in keys
    }
    if "effect" in schema["properties"]:
        schema["properties"]["effect"]["enum"] = list(effects)
    if "rerun" in schema["properties"] and reruns is not None:
        schema["properties"]["rerun"]["enum"] = list(reruns)
    return schema


_REAL, _REAL_ERRS = cs._module_header_policy(
    config_loader.read(str(_ROOT), "config/project.json")
)


def _real_policy():
    assert _REAL_ERRS == [], _REAL_ERRS
    return _REAL


@pytest.fixture
def tree(tmp_path, monkeypatch):
    """A temporary tree with a manifest and an owner file, check_structure
    pointed at it and its caches emptied; the builder writes both and returns
    the root."""
    monkeypatch.setattr(cs, "ROOT", str(tmp_path))
    monkeypatch.setattr(cs, "CODE_ROOTS", ["src"])
    monkeypatch.setattr(cs, "WRITER_ROOTS", ["src"])
    monkeypatch.setattr(cs, "errors", [])
    monkeypatch.setattr(cs, "warnings", [])
    monkeypatch.setattr(cs, "_CONFIG_READ", {})
    monkeypatch.setattr(cs, "_READ_REPORTED", set())
    monkeypatch.setattr(cs, "_CONFIG_REFUSALS", {})
    (tmp_path / "src").mkdir()

    def build(schema=_DEFAULT, manifest=None, *, as_dir=False):
        if schema is _DEFAULT:
            schema = _schema()
        cs.errors[:] = []
        cs._CONFIG_READ.clear()
        cs._READ_REPORTED.clear()
        if manifest is None:
            manifest = {"module_header": {"schema": _REL}}
        (tmp_path / "config").mkdir(exist_ok=True)
        (tmp_path / "config" / "project.json").write_text(json.dumps(manifest))
        path = tmp_path / _REL
        if schema is not None:
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(schema if isinstance(schema, str) else json.dumps(schema))
        if as_dir:
            path.mkdir(parents=True, exist_ok=True)
        return tmp_path

    return build


def _policy_of(tree_builder, **kwargs):
    root = tree_builder(**kwargs)
    manifest = config_loader.read(str(root), "config/project.json")
    policy, errs = cs._module_header_policy(manifest)
    assert errs == [], errs
    return policy


def _writer(**keys):
    body = "".join("%s: %s\n" % (k, v) for k, v in keys.items())
    return '"""\ntitle: T\nsummary: S\n%s"""\nopen(p, "w")\n' % body


def _verdict(policy, **keys):
    errs, _warns = cs._effect_declaration_findings(
        {"src/w.py": _writer(**keys)},
        {"CHECK-V"},
        {"docs/guides/idempotency.md"},
        set(),
        lambda p: None,
        policy,
    )
    return errs


# --- the shipped file ----------------------------------------------------------


def test_the_shipped_file_owns_the_nine_keys_and_both_vocabularies():
    policy = _real_policy()
    assert tuple(policy.keys) == _KEYS
    assert tuple(policy.effects) == ("read-only", "writes", "model-call")
    assert tuple(policy.reruns) == ("fixed-point", "append-only", "unsafe")


def test_the_shipped_file_says_it_is_the_only_owner_of_each_vocabulary():
    props = _real_schema()["properties"]
    assert "only owner" in props["effect"]["description"]
    assert "only owner" in props["rerun"]["description"]


def test_the_corpus_reader_reads_a_subset_of_the_files_keys():
    """scripts/corpus_level.py does not import the config loader, so it does not
    read the file and its key list is a copy; it may read fewer keys than the
    file owns and never one the file does not."""
    assert set(corpus_level._DOCSTRING_KEYS) <= set(_real_policy().keys)


def test_no_check_holds_a_built_in_word_list():
    assert not hasattr(cs, "_EFFECTS")
    assert not hasattr(cs, "_RERUNS")


@pytest.mark.parametrize(
    "name",
    [
        "_module_meta",
        "_module_header_findings",
        "_shell_header_findings",
        "_declaration_findings",
        "_effect_declaration_findings",
        "_shell_effect_findings",
    ],
)
def test_a_pure_function_takes_the_policy_and_defaults_nothing(name):
    param = inspect.signature(getattr(cs, name)).parameters
    assert "policy" in param, name
    assert param["policy"].default is inspect.Parameter.empty, name


# --- each field has its consumer -------------------------------------------------


def test_a_key_the_file_adds_is_read_by_the_parser(tree):
    doc = "title: T\nextra: kept\n"
    assert "extra" not in cs._module_meta(doc, _real_policy())
    policy = _policy_of(tree, schema=_schema(_KEYS + ("extra",)))
    assert cs._module_meta(doc, policy)["extra"] == "kept"


def test_a_key_the_file_drops_is_prose_to_the_parser(tree):
    policy = _policy_of(tree, schema=_schema(tuple(k for k in _KEYS if k != "owner")))
    assert "owner" not in cs._module_meta("owner: x\ntitle: T\n", policy)


def test_an_effect_word_the_file_loses_is_an_error(tree):
    header = {"effect": "model-call"}
    assert _verdict(_real_policy(), **header)
    # a model-call writer still has to say how a second run goes, so judge the
    # word alone: with the word lost the error names it
    policy = _policy_of(tree, schema=_schema(effects=("read-only", "writes")))
    errs = _verdict(policy, **header)
    assert any("effect: model-call" in e and "not one of" in e for e in errs), errs
    assert any("read-only/writes" in e for e in errs), errs


def test_an_effect_word_the_file_adds_is_accepted(tree):
    header = {"effect": "network", "rerun": "unsafe"}
    assert any("not one of" in e for e in _verdict(_real_policy(), **header))
    policy = _policy_of(
        tree, schema=_schema(effects=("read-only", "writes", "model-call", "network"))
    )
    assert not any("not one of" in e for e in _verdict(policy, **header))


def test_a_rerun_word_the_file_loses_is_an_error(tree):
    header = {"effect": "writes", "rerun": "append-only"}
    assert _verdict(_real_policy(), **header) == []
    policy = _policy_of(tree, schema=_schema(reruns=("fixed-point", "unsafe")))
    errs = _verdict(policy, **header)
    assert len(errs) == 1 and "rerun: append-only" in errs[0], errs
    assert "fixed-point/unsafe" in errs[0], errs


def test_a_rerun_word_the_file_adds_is_accepted(tree):
    header = {"effect": "writes", "rerun": "idempotent"}
    assert _verdict(_real_policy(), **header)
    policy = _policy_of(
        tree,
        schema=_schema(reruns=("fixed-point", "append-only", "unsafe", "idempotent")),
    )
    assert _verdict(policy, **header) == []


# --- an unusable owner file fails closed, once, naming the key and the file -------

_BAD = [
    ("absent file", None, None),
    ("malformed file", "{not json", None),
    ("array at the top", "[]", None),
    ("null at the top", "null", None),
    ("no module_header key", _DEFAULT, {}),
    ("path outside the repo", _DEFAULT, {"module_header": {"schema": "/etc/x.json"}}),
    ("properties a list", {"properties": []}, None),
    ("no properties", {"type": "object"}, None),
    ("effect enum a string", ("effect", "enum", "writes"), None),
    ("effect enum empty", ("effect", "enum", []), None),
    ("effect enum a non-string member", ("effect", "enum", ["writes", 3]), None),
    ("rerun enum null", ("rerun", "enum", None), None),
    ("rerun enum a non-string member", ("rerun", "enum", [1]), None),
    ("title not described", ("title", None, None), None),
    ("rerun_proof not described", ("rerun_proof", None, None), None),
]


def _bad_schema(spec):
    if isinstance(spec, tuple):
        key, field, value = spec
        schema = _schema()
        if field is None:
            del schema["properties"][key]
        else:
            schema["properties"][key][field] = value
        return schema
    return spec


@pytest.mark.parametrize("cause, spec, manifest", _BAD, ids=[b[0] for b in _BAD])
@pytest.mark.parametrize("gate", ["check_O", "check_V"])
def test_an_unusable_owner_file_is_one_error_naming_key_and_file(
    tree, gate, cause, spec, manifest
):
    root = tree(schema=_bad_schema(spec), manifest=manifest)
    for name in ("a", "b", "c"):
        (root / "src" / (name + ".py")).write_text(_writer(effect="writes"))
    getattr(cs, gate)()
    errs = [e for e in cs.errors if _KEY in e]
    assert len(errs) == 1, (cause, cs.errors)
    assert len(cs.errors) == 1, (cause, cs.errors)
    if manifest is None:
        assert _REL in errs[0], (cause, errs)


@pytest.mark.parametrize("gate", ["check_O", "check_V"])
def test_a_tree_with_no_module_never_reads_the_owner_file(tree, gate):
    tree(schema="{not json")
    getattr(cs, gate)()
    assert cs.errors == [], cs.errors


def test_a_whole_run_reports_an_unusable_owner_file_once(tree):
    """check_O and check_V both read the file, and the run still says it once."""
    root = tree(schema="{not json")
    (root / "src" / "a.py").write_text(_writer(effect="writes"))
    found = cs.run_checks(str(root), project_checks=False)
    named = [m for _letter, _sev, m in found if _KEY in m]
    assert len(named) == 1, named
    assert _REL in named[0], named


def test_a_directory_for_the_owner_file_is_one_error(tree):
    root = tree(schema=None, as_dir=True)
    (root / "src" / "a.py").write_text(_writer(effect="writes"))
    cs.check_O()
    assert len(cs.errors) == 1 and _KEY in cs.errors[0] and _REL in cs.errors[0]


@pytest.mark.parametrize(
    "text, expected",
    [
        ("{not json", "cannot be read as JSON"),
        (
            '{\n<<<<<<< current\n"module_header": {}\n=======\n'
            '"module_header": null\n>>>>>>> incoming\n}\n',
            "merge-conflict hunk at line 2",
        ),
    ],
    ids=["not-json", "conflict-markers"],
)
def test_a_refused_manifest_is_not_reported_a_second_time(tree, text, expected):
    root = tree()
    # a module in the tree, so check_O's walk meets one and asks for the policy:
    # with none, check_O returns before _header_policy_for_check runs
    (root / "src" / "a.py").write_text(_writer(effect="writes"))
    (root / "config" / "project.json").write_text(text)
    cs._CONFIG_READ.clear()
    cs.check_O()
    cs.check_V()
    assert len(cs.errors) == 1, cs.errors
    assert "config/project.json" in cs.errors[0]
    assert cs.errors[0].count(expected) == 1, cs.errors
