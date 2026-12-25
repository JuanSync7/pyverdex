"""
title: Unit — check_structure judges a root it is given
kind: tests
layer: n/a
summary: The gate's root override, pinned. `run_checks(root)` judges the tree at *root*, never keel's own; it resets every piece of module state a run accumulates (the unreadable-file memo included), so a second run in one process sees nothing of the first; and it attributes each message to the check letter that emitted it. A valid cache declaration also passes before git init. A refused child environment warns that cache/excluded-tree git state is unverified and errors on unverified tracked Ruff sources, prints no credential, preserves path-shape errors and leaves unverified trees visible. `CHECKS` lists every `check_<LETTER>` the module defines, in order, so a check that is defined but not registered fails here. `main(['--root', path])` prints today's report shape and exit code for that root, refuses a root that is not a directory with exit 2, and `main()` with no argv still judges the template whatever `sys.argv` holds.
"""

import json
import os
import re
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))

import check_structure as cs  # noqa: E402

pytestmark = pytest.mark.unit

_FM = (
    "---\nschema: keel-doc/1\ntitle: %s\nkind: %s\nlayer: n/a\nstatus: stable\nsummary: s\nid: %s\n"
    "created: 2026-01-01\nupdated: 2026-01-01\nvisibility: internal\n"
    "canonical: true\nowner: me\n---\n\n# t\n"
)
_POLICY = {
    "unattended_vars": ["CI", "RALPH"],
    "gate_runner_var": "RALPH",
    "gate_effects": ["local", "read"],
    "write_shapes": [],
    "area_dir": None,
    "effect_proof_skip": {},
    "effect_proof_kept_dirs": {"XDG_CONFIG_HOME": ".config"},
    "write_shape_exempt": {},
    "empty_test_selections": {},
    "gate_vars": ["PY"],
}
_GUARD = (
    "override WRITE_GUARD = $(if $(findstring i,$(firstword -$(MAKEFLAGS))),"
    "$(error refusing $@: make ignores recipe errors))"
    '@if [ -n "$(CI)$(RALPH)" ]; then echo "refusing $@" >&2; '
    "exit 1; fi\n"
)


def _label(root, name):
    """A directory with the README.md / AGENTS.md / CLAUDE.md (the one-line import) trio,
    each with the full frontmatter check_A requires."""
    d = root / name
    d.mkdir(parents=True, exist_ok=True)
    slug = name.replace("/", "-")
    kind = "doc\nform: index" if name == "docs" else "readme"
    (d / "README.md").write_text(_FM % (name, kind, slug + "-readme"))
    (d / "AGENTS.md").write_text(_FM % (name, "rules", slug + "-rules"))
    (d / "CLAUDE.md").write_text("@AGENTS.md\n", encoding="utf-8")
    return d


def _tree(root, manifest=None):
    """The smallest tree every check passes: the required top-level rows,
    labelled, a changelog and its required grammar, and optional manifest overrides."""
    for name in ("src", "tests", "docs", "config"):
        _label(root, name)
    data = {} if manifest is None else dict(manifest)
    data["changelog"] = cs.config_loader.read(str(_ROOT))["changelog"]
    (root / "CHANGELOG.md").write_text("# Changelog\n\n## [Unreleased]\n")
    (root / "config" / "project.json").write_text(json.dumps(data), encoding="utf-8")
    return root


@pytest.fixture(autouse=True)
def _isolated(monkeypatch):
    """run_checks rebinds module state; monkeypatch restores keel's afterwards
    so no other test module sees a tmp root or a stale memo."""
    for name in ("ROOT", "errors", "warnings", "GOVERNED"):
        monkeypatch.setattr(cs, name, getattr(cs, name))
    monkeypatch.setattr(cs, "_CONFIG_READ", dict(cs._CONFIG_READ))
    monkeypatch.setattr(cs, "_READ_REPORTED", set(cs._READ_REPORTED))


def _keel_paths():
    """Top-level names in keel that a tmp tree does not have."""
    return sorted(
        n for n in os.listdir(str(_ROOT)) if n not in ("src", "tests", "docs", "config")
    )


def test_a_clean_tree_is_clean(tmp_path):
    """The vacuity control: every negative case below starts from this tree."""
    assert cs.run_checks(str(_tree(tmp_path))) == []


def test_a_tree_without_git_accepts_a_valid_cache_path(tmp_path):
    root = _tree(tmp_path, {"tests": {"cache_dir": ".cache/loop"}})
    assert not (root / ".git").exists()
    assert cs.run_checks(str(root)) == []


def test_child_environment_refusal_errors_without_omitting_trees(tmp_path, monkeypatch):
    root = _tree(
        tmp_path,
        {
            "tests": {"cache_dir": "src/cache"},
            "structure": {"excluded_trees": {"src/vendor": "imported sources"}},
        },
    )
    (root / "config/practices.json").write_text(json.dumps({"rulesets": {}}))
    (root / "pyproject.toml").write_text("")
    for name in ("src/cache", "src/vendor"):
        (root / name).mkdir()
        (root / name / "visible.txt").write_text("visible\n")
    proxy = "http://user:sentinel-password@proxy.invalid:9"
    monkeypatch.setenv("HTTPS_PROXY", proxy)
    findings = cs.run_checks(str(root))
    assert [letter for letter, tier, _message in findings if tier == "error"] == ["M"]
    for check, level, label in (
        ("H", "warning", "tests.cache_dir"),
        ("M", "error", "Ruff"),
    ):
        messages = [
            m for letter, tier, m in findings if letter == check and tier == level
        ]
        assert len(messages) == 1, messages
        assert label in messages[0]
        assert "unverified" in messages[0]
        assert "HTTPS_PROXY" in messages[0]
    assert "structure.excluded_trees" in next(
        message for letter, _tier, message in findings if letter == "H"
    )
    assert "sentinel-password" not in str(findings)
    left = cs.changed_cache.left_out_trees(str(root))
    assert left.dirs == ()
    assert {name for name, _why in left.refused} == {"src/vendor", "tests.cache_dir"}
    walked = {
        (Path(directory) / name).relative_to(root).as_posix()
        for directory, _dirs, names in cs.sorted_walk(str(root))
        for name in names
    }
    assert {"src/cache/visible.txt", "src/vendor/visible.txt"} <= walked


def test_child_environment_refusal_preserves_path_shape_errors(tmp_path, monkeypatch):
    root = _tree(
        tmp_path,
        {
            "structure": {
                "excluded_trees": {
                    "src/vendor": "imported sources",
                    "../outside": "invalid path",
                }
            }
        },
    )
    monkeypatch.setenv("HTTPS_PROXY", "http://user:sentinel-password@proxy.invalid:9")
    findings = cs.run_checks(str(root))
    errors = [m for letter, tier, m in findings if letter == "H" and tier == "error"]
    assert len(errors) == 1, findings
    assert "../outside" in errors[0]
    assert "sentinel-password" not in str(findings)


def test_bad_numbered_heading_is_reported_once_across_checks(tmp_path):
    root = _tree(tmp_path)
    (root / "docs/target.md").write_text("## 12345. Bad\n\n## 1. Valid\n")
    reference = "doc:docs/target.md \u00a71"
    (root / "docs/use.md").write_text("docs/target.md \u00a71\n")
    (root / "config/practices.json").write_text(
        json.dumps(
            {
                "practices": [
                    {"id": name, "enforced_by": [reference]} for name in ("one", "two")
                ]
            }
        )
    )
    (root / "scripts").mkdir()
    for name in ("one", "two"):
        (root / ("scripts/" + name + ".py")).write_text(
            '"""\ntitle: writer\nsummary: writer\neffect: writes\n'
            "rerun: fixed-point\nrerun_proof: "
            + reference
            + '\n"""\nopen("out", "w")\n'
        )
    for _ in range(2):
        findings = cs.run_checks(str(root))
        messages = [
            message
            for _, tier, message in findings
            if tier == "error" and "numbered section must match" in message
        ]
        assert messages == [
            "docs/target.md:1: numbered section must match [0-9]{1,4} -- use one to four ASCII digits"
        ]


@pytest.mark.parametrize(
    "section",
    ["x", "tok@host", "²", "9" * 5000, "-1", "1.5", "", "+1", "1_0", "١"],
    ids=[
        "text",
        "hidden",
        "nondecimal",
        "long",
        "negative",
        "fraction",
        "empty",
        "sign",
        "underscore",
        "nonascii",
    ],
)
def test_bad_doc_mechanism_section_is_a_finding(tmp_path, monkeypatch, section):
    root = _tree(tmp_path)
    (root / "docs/target.md").write_text("## 1. Target\n", encoding="utf-8")
    (root / "config/practices.json").write_text(
        json.dumps(
            {
                "practices": [
                    {"id": "probe", "enforced_by": ["doc:docs/target.md §" + section]}
                ]
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(cs, "CHECKS", (("T", cs.check_T),))
    findings = cs.run_checks(str(root), project_checks=False)
    assert len(findings) == 1, findings
    letter, tier, message = findings[0]
    assert (letter, tier) == ("T", "error")
    assert "config/practices.json" in message and "enforced_by" in message
    assert "names no numbered section" in message
    if "@" in section:
        assert section not in message and "<hidden: it holds an @>" in message
    # A failed document read cannot make malformed section syntax valid.
    monkeypatch.setattr(cs, "_sections_in_file", lambda path: None)
    assert cs.run_checks(str(root), project_checks=False) == findings


@pytest.mark.parametrize("section", ["0", "1", "0001", "9999"])
def test_doc_mechanism_uses_the_heading_readers_decimal_grammar(
    tmp_path, monkeypatch, section
):
    root = _tree(tmp_path)
    (root / "docs/target.md").write_text("## %s. Target\n" % section, encoding="utf-8")
    (root / "config/practices.json").write_text(
        json.dumps(
            {
                "practices": [
                    {"id": "probe", "enforced_by": ["doc:docs/target.md §" + section]}
                ]
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(cs, "CHECKS", (("T", cs.check_T),))
    assert cs.run_checks(str(root), project_checks=False) == []


@pytest.mark.parametrize(
    "section, expected", [("3 ", 0), ("3\t", 0), ("3x3 ", 14), ("3\t3", 14)]
)
def test_practice_section_whitespace_uses_the_mechanism_rule(
    tmp_path, monkeypatch, capsys, section, expected
):
    root = _tree(tmp_path)
    (root / "docs/target.md").write_text("## 3. Target\n", encoding="utf-8")
    (root / "AGENTS.md").write_text("Read `docs/target.md`.\n", encoding="utf-8")
    (root / "config/practices.json").write_text(
        json.dumps(
            {
                "practices": [
                    {"id": "probe", "enforced_by": ["doc:docs/target.md §" + section]}
                ]
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(cs, "CHECKS", (("T", cs.check_T), ("U", cs.check_U)))
    assert cs.main(["--root", str(root)]) == expected
    out, err = capsys.readouterr()
    if expected:
        assert "practices section cannot be used" in err
        assert len(cs.errors) == 1
    else:
        assert err == "" and "0 error(s)" in out
    assert "Traceback" not in out + err


@pytest.mark.parametrize("pid", [5, True, None, [], {}])
def test_loaded_nonstring_practice_ids_fail_once(tmp_path, monkeypatch, capsys, pid):
    root = _tree(tmp_path)
    (root / "AGENTS.md").write_text("Read `docs/target.md`.\n", encoding="utf-8")
    (root / "docs/target.md").write_text("# Target\n", encoding="utf-8")
    (root / "config/practices.json").write_text(
        json.dumps({"practices": [{"id": pid, "enforced_by": ["doc:docs/target.md"]}]}),
        encoding="utf-8",
    )
    monkeypatch.setattr(cs, "CHECKS", (("T", cs.check_T), ("U", cs.check_U)))
    assert cs.main(["--root", str(root)]) == 1
    out, err = capsys.readouterr()
    assert "the tree breaks the conventions" in err and "1 error(s)" in out
    assert len(cs.errors) == 1
    assert "practice id" in cs.errors[0] and "write a string id" in cs.errors[0]
    assert cs._load_practices()["practices"][0]["id"] == pid
    assert not cs._CONFIG_REFUSALS and not cs._PRACTICE_SECTION_FAULTS


@pytest.mark.parametrize("filename", cs.JSON_CONFIGS)
def test_a_directory_at_a_config_path_is_one_refusal_per_run(tmp_path, filename):
    root = _tree(tmp_path)
    path = root / filename
    if path.is_file():
        path.unlink()
    path.mkdir()
    first = cs.run_checks(str(root))
    errors = [message for _letter, tier, message in first if tier == "error"]
    assert len(errors) == 1, first
    assert filename in errors[0], first
    assert "cannot be read (" in errors[0], first
    assert cs.run_checks(str(root)) == first


def test_run_checks_judges_the_given_root_not_the_template(tmp_path):
    root = _tree(tmp_path / "proj")
    (root / "zzz").mkdir()
    (root / "zzz" / "data.txt").write_text("x\n")
    found = cs.run_checks(str(root))
    b_errors = [m for letter, tier, m in found if (letter, tier) == ("B", "error")]
    assert len(b_errors) == 1 and "zzz" in b_errors[0], found
    others = [m for _l, _t, m in found if "zzz" not in m]
    assert others == [], others
    # Nothing from keel's own tree leaks into a judgement of another root.
    for _letter, _tier, message in found:
        for name in _keel_paths():
            assert not message.startswith(name + "/"), message
    assert str(root) == cs.ROOT


def test_run_checks_resets_state_between_runs(tmp_path):
    bad = _tree(
        tmp_path / "bad",
        manifest={"make_targets": dict(_POLICY, gate_effects="local")},
    )
    (bad / "Makefile").write_text(_GUARD + "x: ## [local] X\n\t@true\n")
    (bad / "zzz").mkdir()
    first = cs.run_checks(str(bad))
    assert {letter for letter, tier, _m in first if tier == "error"} >= {"B", "W"}

    clean = _tree(tmp_path / "clean", manifest={"make_targets": _POLICY})
    (clean / "Makefile").write_text(_GUARD + "x: ## [local] X\n\t@true\n")
    assert cs.run_checks(str(clean)) == []
    assert cs.errors == [] and cs.warnings == []


def test_each_message_is_attributed_to_the_check_that_emitted_it(tmp_path, capsys):
    root = _tree(tmp_path / "proj", manifest={"make_targets": _POLICY})
    (root / "zzz").mkdir()
    (root / "Makefile").write_text(_GUARD + "planted: ## Does a thing\n\t@true\n")
    found = cs.run_checks(str(root))
    assert {(letter, tier) for letter, tier, _m in found} == {
        ("B", "error"),
        ("W", "error"),
    }, found
    assert cs.main(["--root", str(root)]) == 1
    printed = [
        line[len("ERROR ") :]
        for line in capsys.readouterr().out.splitlines()
        if line.startswith("ERROR ")
    ]
    assert printed == [m for _l, tier, m in found if tier == "error"]


@pytest.mark.skipif(
    hasattr(os, "geteuid") and os.geteuid() == 0, reason="root reads a 000 file"
)
def test_an_unreadable_file_is_reported_by_every_run(tmp_path):
    """The report-once memo is per run: a second run over the same tree in one
    process reports the unreadable file again rather than going quiet."""
    root = _tree(tmp_path / "proj")
    manifest = root / "config" / "project.json"
    manifest.chmod(0)
    try:
        first = cs.run_checks(str(root))
        second = cs.run_checks(str(root))
    finally:
        manifest.chmod(0o644)
    unreadable = [m for _l, t, m in first if t == "error"]
    assert len(unreadable) == 1, first
    assert unreadable[0].startswith("config/project.json cannot be read ("), first
    assert second == first


def test_checks_registry_lists_every_check_function_in_order():
    source = (_ROOT / "scripts" / "check_structure.py").read_text(encoding="utf-8")
    defined = sorted(re.findall(r"^def check_([A-Z])\(", source, re.MULTILINE))
    assert [letter for letter, _fn in cs.CHECKS] == defined
    for letter, fn in cs.CHECKS:
        assert fn is getattr(cs, "check_" + letter)


def test_json_configs_names_every_config_a_check_reads():
    """The audit's config group derives the configs it classifies from this
    tuple, so a check reading a third JSON config without listing it here would
    leave that config's update unreported."""
    source = (_ROOT / "scripts" / "check_structure.py").read_text(encoding="utf-8")
    read = set(re.findall(r'_read_json_config\(\s*"([^"]+)"', source))
    read |= {
        "/".join(parts)
        for parts in re.findall(
            r'_read_json_config\(os\.path\.join\("([^"]+)", "([^"]+)"\)\)', source
        )
    }
    assert read == {p.replace(os.sep, "/") for p in cs.JSON_CONFIGS}


def test_main_root_flag_prints_the_same_report_shape_and_exit_code(
    tmp_path, capsys, monkeypatch
):
    bad = _tree(tmp_path / "bad")
    (bad / "zzz").mkdir()
    assert cs.main(["--root", str(bad)]) == 1
    out = capsys.readouterr().out
    assert any(line.startswith("ERROR zzz/") for line in out.splitlines()), out
    assert re.search(
        r"^check_structure: 1 error\(s\), 0 warning\(s\)$", out, re.MULTILINE
    )
    assert "next: `make advise`" in out

    clean = _tree(tmp_path / "clean")
    assert cs.main(["--root", str(clean)]) == 0
    assert "check_structure: 0 error(s), 0 warning(s)" in capsys.readouterr().out

    assert cs.main(["--root", str(tmp_path / "nonexistent")]) == 2
    assert "nonexistent" in capsys.readouterr().err


def test_main_without_argv_judges_the_template_whatever_sys_argv_holds(
    monkeypatch, capsys
):
    """agents/index_enforcer/_brain.py and other importers call main() with no
    argument; it must not parse the importer's own command line."""
    seen = []
    monkeypatch.setattr(cs, "run_checks", lambda root: seen.append(root) or [])
    monkeypatch.setattr(sys, "argv", ["x", "--bogus"])
    assert cs.main() == 0
    assert seen == [str(_ROOT)]
    assert "check_structure: 0 error(s)" in capsys.readouterr().out
