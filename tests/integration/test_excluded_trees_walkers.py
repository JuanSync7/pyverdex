"""
title: Integration — every tree walker leaves out the declared trees, and the structure gate agrees
kind: tests
layer: n/a
summary: On a toy checkout that is a real git repository, a git-ignored vendored tree under a code home and a git-ignored built copy of a Markdown document are walked by every walker family while structure.excluded_trees does not name them, and by none once it does. Each walker is proved in both directions and again when git tracks the declared tree, which refuses the entry so the walkers list it. Each case first proves the walker lists a file outside the declared trees, so a walker that lists nothing cannot pass. check_structure itself reports errors for the undeclared tree, none for the declared one, and one check_H error naming a refused entry. The three home-walker rows whose lister is a tests/integration/test_copier_*.py module run only in a template checkout, where that module exists, and import it where they use it.
"""

import ast
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))
sys.path.insert(0, str(_ROOT / "scripts/jobs"))
sys.path.insert(0, str(_ROOT / "tests"))
sys.path.insert(0, str(_ROOT / "tests/integration"))

import build_corpus as bc  # noqa: E402
import check_generic  # noqa: E402
import check_practices  # noqa: E402
import check_structure as cs  # noqa: E402
import corpus_level  # noqa: E402
import rebuild_index  # noqa: E402
import review_docs  # noqa: E402
import test_agent_tool_limits as t_limits  # noqa: E402
import test_conflict_entry_points as t_conflict  # noqa: E402
import test_doc_drift as t_doc  # noqa: E402
import test_e2e_coverage as t_e2e  # noqa: E402
import test_evals_gate as t_evals  # noqa: E402
import test_gate_scope as t_scope  # noqa: E402
import test_isolation_docs as t_iso  # noqa: E402
import test_one_liveness_helper as t_live  # noqa: E402
import test_reference_drift as t_drift  # noqa: E402
import test_requirement_traceability as t_trace  # noqa: E402
import test_script_copy as t_scopy  # noqa: E402
import test_test_package_imports as t_pkg  # noqa: E402
import test_tool_card_drift as t_cards  # noqa: E402
import traceability  # noqa: E402

import source_tree  # noqa: E402
from hermetic_git import git_env  # noqa: E402

pytestmark = pytest.mark.integration

_TEMPLATE_ONLY = pytest.mark.skipif(
    not (_ROOT / "copier.yml").is_file(),
    reason="not a copier template — this is a generated project",
)
_FM = (
    "---\nschema: keel-doc/1\ntitle: %s\nkind: %s\nlayer: n/a\nstatus: stable\n"
    "summary: s\nid: %s\ncreated: 2026-01-01\nupdated: 2026-01-01\n"
    "visibility: internal\ncanonical: true\nowner: me\n---\n\n# t\n"
)
_HEADER = '"""\ntitle: kept\nkind: script\nlayer: n/a\nsummary: kept.\n"""\n'
_DECLARED = {
    "src/vendor": "a vendored checkout",
    "docs/site": "a built copy of the docs",
}
_PLANTED = ("src/vendor/mod.py", "docs/site/copy/README.md")


def _label(root, name):
    d = root / name
    d.mkdir(parents=True, exist_ok=True)
    slug = name.replace("/", "-")
    kind = "doc\nform: index" if name == "docs" else "readme"
    (d / "README.md").write_text(_FM % (name, kind, slug + "-readme"))
    (d / "AGENTS.md").write_text(_FM % (name, "rules", slug + "-rules"))
    (d / "CLAUDE.md").write_text("@AGENTS.md\n", encoding="utf-8")


def _git(root, *argv):
    subprocess.run(
        ["git", *argv],
        cwd=str(root),
        env=git_env(str(root)),
        check=True,
        stdout=subprocess.DEVNULL,
        stderr=subprocess.DEVNULL,
    )


@pytest.fixture
def toy(tmp_path, monkeypatch):
    """A clean checkout in a real repository, with two git-ignored trees planted
    that the gates would judge if they walked them. Nothing is declared yet."""
    root = tmp_path / "toy"
    for name in ("src", "tests", "docs", "config"):
        _label(root, name)
    (root / "CHANGELOG.md").write_text("# Changelog\n\n## [Unreleased]\n")
    (root / ".gitignore").write_text("src/vendor/\ndocs/site/\n")
    (root / "src/kept.py").write_text(_HEADER)
    (root / "src/__init__.py").write_text(_HEADER)
    (root / "src/vendor").mkdir()
    (root / "src/vendor/mod.py").write_text("x = 1\n")
    (root / "docs/site/copy").mkdir(parents=True)
    (root / "docs/site/copy/README.md").write_text(_FM % ("copy", "readme", "copy"))
    for key, value in git_env(str(root)).items():
        monkeypatch.setenv(key, value)
    for name in ("ROOT", "errors", "warnings", "GOVERNED"):
        monkeypatch.setattr(cs, name, getattr(cs, name))
    monkeypatch.setattr(cs, "_CONFIG_READ", dict(cs._CONFIG_READ))
    monkeypatch.setattr(cs, "_READ_REPORTED", set(cs._READ_REPORTED))
    monkeypatch.setattr(check_generic, "ROOT", str(root))
    monkeypatch.setattr(check_practices, "ROOT", str(root))
    _declare(root, {})
    _git(root, "init", "-q")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "x")
    return root


def _declare(root, trees):
    keel = cs.config_loader.read(str(_ROOT))
    manifest = {
        "changelog": keel["changelog"],
        "structure": {"excluded_trees": trees},
    }
    (root / "config/project.json").write_text(json.dumps(manifest), encoding="utf-8")


def _rel(root, paths):
    return {os.path.relpath(p, str(root)).replace(os.sep, "/") for p in paths}


def _files(root, walker):
    return {
        os.path.relpath(os.path.join(d, f), str(root)).replace(os.sep, "/")
        for d, _dirs, names in walker(str(root))
        for f in names
    }


def _w_walk(root):
    return _files(root, cs.walk)


def _w_sorted_walk(root):
    return _files(root, cs.sorted_walk)


def _w_sorted_tree(root):
    return _files(root, lambda r: corpus_level.sorted_tree(r, changed_left(r)))


def _w_python_files(root):
    return set(source_tree.python_files(root))


def _w_corpus(root):
    return {n["path"] for n in bc.build_corpus(str(root))["nodes"]}


def _w_index(root):
    return {
        line.split("](")[1].split(")")[0]
        for line in rebuild_index.build_index(str(root)).splitlines()
        if "](" in line
    }


def _w_review_docs(root):
    return _files(root, review_docs._walked)


def _w_markdown(root):
    left = corpus_level.walk_markdown
    return set(left(str(root), (".md",), changed_left(root)))


def changed_left(root):
    import changed_cache

    return changed_cache.left_out_trees(str(root)).dirs


def _w_traceability(root):
    return set(traceability._files_under(str(root), "src", "specs_root", ".py"))


def _w_check_generic(root):
    return _rel(root, check_generic._py_files(str(root / "src")))


def _w_check_practices(root):
    return _rel(root, check_practices._py_files(str(root / "src")))


# walker -> (a file it must list whatever is declared, the planted file it lists
# only while the tree is not left out). The markdown walkers see the built copy.
_PY_WALKERS = {
    "walk": (_w_walk, "src/kept.py", "src/vendor/mod.py"),
    "sorted_walk": (_w_sorted_walk, "src/kept.py", "src/vendor/mod.py"),
    "sorted_tree": (_w_sorted_tree, "src/kept.py", "src/vendor/mod.py"),
    "python_files": (_w_python_files, "src/kept.py", "src/vendor/mod.py"),
    "traceability": (_w_traceability, "src/kept.py", "src/vendor/mod.py"),
    "check_generic": (_w_check_generic, "src/kept.py", "src/vendor/mod.py"),
    "check_practices": (_w_check_practices, "src/kept.py", "src/vendor/mod.py"),
    "review_docs": (_w_review_docs, "docs/README.md", "docs/site/copy/README.md"),
    "walk_markdown": (_w_markdown, "docs/README.md", "docs/site/copy/README.md"),
    "index": (_w_index, "docs/README.md", "docs/site/copy/README.md"),
    "corpus": (_w_corpus, "docs/README.md", "docs/site/copy/README.md"),
}


@pytest.fixture(params=sorted(_PY_WALKERS))
def walker(request):
    return _PY_WALKERS[request.param]


def test_undeclared_tree_is_walked(toy, walker):
    walk, kept, planted = walker
    seen = walk(toy)
    assert kept in seen, "the walker lists nothing: the proof would be vacuous"
    assert planted in seen


def test_declared_tree_is_left_out(toy, walker):
    walk, kept, planted = walker
    _declare(toy, _DECLARED)
    seen = walk(toy)
    assert kept in seen
    assert planted not in seen


def test_declared_but_tracked_tree_is_walked_again(toy, walker):
    walk, kept, planted = walker
    _declare(toy, _DECLARED)
    _git(toy, "add", "-f", *_PLANTED)
    seen = walk(toy)
    assert kept in seen
    assert planted in seen


def _errors(root):
    # The gate judges the toy bare: its only Python is the planted tree.
    for name in ("kept.py", "__init__.py"):
        if (root / "src" / name).exists():
            (root / "src" / name).unlink()
    return [m for _l, tier, m in cs.run_checks(str(root)) if tier == "error"]


def test_the_structure_gate_counts_errors_for_the_undeclared_tree(toy):
    errors = _errors(toy)
    assert errors, "the planted tree must make the gate fail, or the proof is vacuous"
    assert any("src/vendor" in m or "docs/site" in m for m in errors), errors


def test_the_structure_gate_is_clean_for_the_declared_tree(toy):
    _declare(toy, _DECLARED)
    assert _errors(toy) == []


def test_a_tracked_declared_tree_is_one_check_h_error_and_the_walk_judges_it(toy):
    _declare(toy, _DECLARED)
    _git(toy, "add", "-f", *_PLANTED)
    errors = _errors(toy)
    refusals = [m for m in errors if "excluded_trees" in m]
    assert len(refusals) == 2, errors
    assert all("tracks" in m for m in refusals), refusals
    assert any("src/vendor/" in m for m in errors if m not in refusals), errors


def test_a_blank_reason_is_a_check_h_error_that_leaves_the_tree_in(toy):
    _declare(toy, {"src/vendor": " ", "docs/site": "a built copy of the docs"})
    errors = _errors(toy)
    assert [m for m in errors if "excluded_trees" in m and "src/vendor" in m], errors
    assert any("src/vendor/" in m for m in errors), errors


# ---------------------------------------------------------------------------
# The test-side walkers of the code homes (agents/, mcp/, api/, tests/ and the
# skills folder): each lists what a gate test judges, so each leaves a declared
# tree out through source_tree.outside_left_out, which asks the one reader.

_HOMES_DECLARED = {
    "agents/vendored": "a vendored agent",
    "mcp/vendored": "a vendored server",
    "api/vendored": "a vendored transport",
    "tests/vendored": "a vendored suite",
    ".claude/skills/vendored": "a vendored skill",
    "src/vendored": "a vendored package",
    "docs/vendored": "a built copy of the docs",
    ".github/workflows/vendored.yml": "a vendored workflow folder",
    "src/frontend/vendored": "a vendored frontend app",
    "src/frontend/kept/e2e/vendored": "a vendored journey folder",
    "src/frontend/kept/src/vendored": "a vendored unit folder",
    ".vendoredsite": "a built site",
}
_HOMES_PLANTED = (
    "agents/vendored/__init__.py",
    "agents/vendored/mod.py",
    "agents/vendored/vendored.tool.md",
    "mcp/vendored/mod.py",
    "api/vendored/routes.py",
    "api/vendored/svc.proto",
    "tests/vendored/test_x.py",
    ".claude/skills/vendored/SKILL.md",
    "tests/vendored/__init__.py",
    "tests/vendored/NOTE.md",
    "src/vendored/mod.py",
    "docs/vendored/page.md",
    ".github/workflows/vendored.yml/job.txt",
    "src/frontend/vendored/package.json",
    "src/frontend/kept/e2e/vendored/x.spec.ts",
    "src/frontend/kept/src/vendored/x.test.ts",
    ".vendoredsite/page.txt",
)
_MAKEFILE = "FE_APPS := $(dir $(wildcard src/frontend/*/package.json))\n"
_PROTO = 'syntax = "proto3";\npackage p;\nservice %s {\n  rpc %s (Q) returns (R);\n}\n'
_CARD = "---\nkind: tool\npublic_api: scripts/run.py\n---\n\n# card\n"


def _put(root, rel, text):
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


@pytest.fixture
def homes(tmp_path, monkeypatch):
    """A repository whose code homes each hold a kept file and a git-ignored
    vendored tree beside it. Nothing is declared yet."""
    root = tmp_path / "homes"
    for rel in (
        "agents/kept/__init__.py",
        "agents/kept/mod.py",
        "mcp/kept.py",
        "api/routes.py",
        "tests/test_kept.py",
    ):
        _put(root, rel, "x = 1\n")
    _put(root, "agents/kept/kept.tool.md", _CARD)
    _put(root, "api/kept.proto", _PROTO % ("Kept", "Ping"))
    _put(root, ".claude/skills/kept/SKILL.md", "# skill\n")
    for rel in (
        "src/kept.py",
        "tests/kept/__init__.py",
        "tests/kept.md",
        "docs/kept.md",
        ".github/workflows/kept.yml",
        "src/frontend/kept/package.json",
        "src/frontend/kept/e2e/kept.spec.ts",
        "src/frontend/kept/src/kept.test.ts",
    ):
        _put(root, rel, "x = 1\n")
    _put(root, "Makefile", _MAKEFILE)
    (root / "config").mkdir()
    _put(root, ".gitignore", "".join(p + "/\n" for p in _HOMES_DECLARED))
    for rel in _HOMES_PLANTED:
        _put(root, rel, "x = 1\n")
    _put(root, "agents/vendored/vendored.tool.md", _CARD)
    _put(root, "api/vendored/svc.proto", _PROTO % ("Vendored", "Pong"))
    for key, value in git_env(str(root)).items():
        monkeypatch.setenv(key, value)
    _declare(root, {})
    _git(root, "init", "-q")
    _git(root, "add", "-A")
    _git(root, "commit", "-q", "-m", "x")
    return root


def _h_agent_limits(root):
    return _rel(root, t_limits.agent_and_mcp_files(root))


def _h_e2e_api(root):
    return _rel(root, t_e2e._py_files(root, root / "api"))


def _h_e2e_tests(root):
    return _rel(root, t_e2e._py_files(root, root / "tests"))


def _h_e2e_proto(root):
    return t_e2e.derive_proto(root, root / "api")


def _h_cards(root):
    return set(t_cards.cards(root))


def _h_agent_dirs(root):
    return _rel(root, t_drift.listed_homes(root)["agent"])


def _h_skill_dirs(root):
    return _rel(root, t_drift.listed_homes(root)["skill"])


def _h_evals_agents(root):
    return set(t_evals._agents(root))


def _h_copier_modules(root):
    # Imported here: the module is template-only and a generated project lacks it.
    import test_copier_generator_contract as t_contract

    return _rel(root, t_contract._test_modules(root))


def _h_ship_set_files(root):
    import test_copier_ship_set as t_ship

    return _rel(root, t_ship.python_files_under_tests(root.resolve()))


def _h_shipping_files(root):
    import test_copier_shipping as t_shipping

    return set(t_shipping._tests_files(root))


def _h_gate_modules(root):
    return _rel(root, t_scope._test_modules(root))


def _h_gate_apps(root):
    return _rel(root, t_scope._fe_app_dirs(root))


def _h_gate_app_units(root):
    app = root / "src/frontend/kept"
    return _rel(
        root,
        t_scope._app_test_files(root, app, ["src/**/*.test.ts"], "e2e", "*.spec.ts")[0],
    )


def _h_gate_app_journeys(root):
    app = root / "src/frontend/kept"
    return _rel(
        root,
        t_scope._app_test_files(root, app, ["src/**/*.test.ts"], "e2e", "*.spec.ts")[1],
    )


def _h_isolation_docs(root):
    return set(t_iso.markdown_docs(root))


def _h_liveness_files(root):
    return _rel(root, t_live._test_files(root))


def _h_trace_files(root):
    return _rel(root, t_trace._test_files(root, "tests"))


def _h_script_copy_seeds(root):
    return set(t_scopy._consumer_seeds(root))


def _h_import_names(root):
    return t_pkg._import_names({root / "src"}, root)


def _h_package_files(root):
    return _rel(root, t_pkg._test_files(root, "*.py"))


def _h_package_inits(root):
    return _rel(root, t_pkg._test_files(root, "__init__.py"))


def _h_workflows(root):
    return _rel(root, t_drift.listed_homes(root)["workflow"])


# walker -> (lister, an entry it lists whatever is declared, the planted entry it
# lists only while the tree is not left out)
_HOME_WALKERS = {
    "copier generator contract test modules": (
        _h_copier_modules,
        "tests/test_kept.py",
        "tests/vendored/test_x.py",
    ),
    "copier ship set renderer scan": (
        _h_ship_set_files,
        "tests/test_kept.py",
        "tests/vendored/test_x.py",
    ),
    "copier shipping allowance inputs": (
        _h_shipping_files,
        "tests/test_kept.py",
        "tests/vendored/test_x.py",
    ),
    "gate scope test modules": (
        _h_gate_modules,
        "tests/test_kept.py",
        "tests/vendored/test_x.py",
    ),
    "gate scope frontend apps": (
        _h_gate_apps,
        "src/frontend/kept",
        "src/frontend/vendored",
    ),
    "gate scope unit files of an app": (
        _h_gate_app_units,
        "src/frontend/kept/src/kept.test.ts",
        "src/frontend/kept/src/vendored/x.test.ts",
    ),
    "gate scope journeys of an app": (
        _h_gate_app_journeys,
        "src/frontend/kept/e2e/kept.spec.ts",
        "src/frontend/kept/e2e/vendored/x.spec.ts",
    ),
    "isolation docs under docs": (
        _h_isolation_docs,
        "docs/kept.md",
        "docs/vendored/page.md",
    ),
    "isolation docs under tests": (
        _h_isolation_docs,
        "tests/kept.md",
        "tests/vendored/NOTE.md",
    ),
    "one liveness helper test files": (
        _h_liveness_files,
        "tests/test_kept.py",
        "tests/vendored/test_x.py",
    ),
    "requirement traceability scratch": (
        _h_trace_files,
        "tests/test_kept.py",
        "tests/vendored/test_x.py",
    ),
    "script copy consumer seeds": (
        _h_script_copy_seeds,
        "tests/test_kept.py",
        "tests/vendored/test_x.py",
    ),
    "test package import names": (_h_import_names, "kept", "vendored"),
    "test package test files": (
        _h_package_files,
        "tests/test_kept.py",
        "tests/vendored/test_x.py",
    ),
    "test package initializers": (
        _h_package_inits,
        "tests/kept/__init__.py",
        "tests/vendored/__init__.py",
    ),
    "reference workflow folder": (
        _h_workflows,
        ".github/workflows/kept.yml",
        ".github/workflows/vendored.yml",
    ),
    "agent_tool_limits": (
        _h_agent_limits,
        "agents/kept/mod.py",
        "agents/vendored/mod.py",
    ),
    "agent_tool_limits under mcp": (
        _h_agent_limits,
        "mcp/kept.py",
        "mcp/vendored/mod.py",
    ),
    "e2e _py_files of the transport": (
        _h_e2e_api,
        "api/routes.py",
        "api/vendored/routes.py",
    ),
    "e2e _py_files of tests": (
        _h_e2e_tests,
        "tests/test_kept.py",
        "tests/vendored/test_x.py",
    ),
    "e2e derive_proto": (_h_e2e_proto, "grpc /p.Kept/Ping", "grpc /p.Vendored/Pong"),
    "tool cards": (
        _h_cards,
        "agents/kept/kept.tool.md",
        "agents/vendored/vendored.tool.md",
    ),
    "reference agent directories": (_h_agent_dirs, "agents/kept", "agents/vendored"),
    "reference skill directories": (
        _h_skill_dirs,
        ".claude/skills/kept",
        ".claude/skills/vendored",
    ),
    "evals agents": (_h_evals_agents, "kept", "vendored"),
}


# The rows whose lister is a test module copier.yml leaves out of a generated
# project (tests/integration/test_copier_*.py): they run in a template checkout.
_TEMPLATE_ONLY_ROWS = frozenset(
    {
        "copier generator contract test modules",
        "copier ship set renderer scan",
        "copier shipping allowance inputs",
    }
)


def test_each_template_only_name_is_a_home_walker_row():
    assert set(_HOME_WALKERS) >= _TEMPLATE_ONLY_ROWS, sorted(
        _TEMPLATE_ONLY_ROWS - set(_HOME_WALKERS)
    )


@pytest.fixture(
    params=[
        pytest.param(name, marks=_TEMPLATE_ONLY if name in _TEMPLATE_ONLY_ROWS else ())
        for name in sorted(_HOME_WALKERS)
    ]
)
def home_walker(request):
    return _HOME_WALKERS[request.param]


def test_an_undeclared_home_tree_is_listed(homes, home_walker):
    walk, kept, planted = home_walker
    seen = walk(homes)
    assert kept in seen, "the walker lists nothing kept: the proof would be vacuous"
    assert planted in seen


def test_a_declared_home_tree_is_left_out(homes, home_walker):
    walk, kept, planted = home_walker
    _declare(homes, _HOMES_DECLARED)
    seen = walk(homes)
    assert kept in seen
    assert planted not in seen


def test_a_declared_but_tracked_home_tree_is_listed_again(homes, home_walker):
    walk, kept, planted = home_walker
    _declare(homes, _HOMES_DECLARED)
    _git(homes, "add", "-f", *_HOMES_PLANTED)
    seen = walk(homes)
    assert kept in seen
    assert planted in seen


def test_a_git_tracked_listing_never_lists_a_declared_tree(homes):
    """The two listings that ask git for what a commit carries (and fall back to
    a plain walk only where there is no git, where the reader declares nothing)
    never list an ignored tree, declared or not."""
    _declare(homes, _HOMES_DECLARED)
    files = t_conflict._files(homes)
    assert "tests/test_kept.py" in files, "the listing is empty: the proof is vacuous"
    assert "tests/vendored/test_x.py" not in files
    manifest = {"structure": {"extra_toplevel": []}}
    top = t_doc.shipping_toplevel_dirs(homes, manifest)
    assert ".claude" in top, "no tracked dot-directory is listed: the proof is vacuous"
    assert ".vendoredsite" not in top


# Every call that lists a directory tree: an os or glob function, check_structure's
# shared walk (imported here as cs), or a Path method. ast.walk is not one. The scan
# reads call syntax, so it does not see a listing reached through a function held as
# a value or bound under another name, through getattr, through importlib.resources,
# through a child process such as ls or find, or as a recursive copy of a tree
# (shutil.copytree).
_LISTING_FUNCTIONS = {
    ("os", "walk"),
    ("os", "fwalk"),
    ("os", "listdir"),
    ("os", "scandir"),
    ("glob", "glob"),
    ("glob", "iglob"),
    ("cs", "walk"),
    ("check_structure", "walk"),
}
_LISTING_METHODS = {"iterdir", "glob", "rglob"}
_LISTING_MODULES = {"os", "glob"}
_INVENTORY_TOPS = ("scripts", "tests")
_INVENTORY_SKIPPED = "tests/unit/"

# file -> (raw listing sites, kind, why). Three kinds, and the test refuses any other.
# reader: every listing in the file that can return a path inside a checkout's
# source asks the one reader (scripts/changed_cache.py left_out_trees), directly,
# through check_structure.walk, or through tests/source_tree.py (outside_left_out
# and glob_outside_left_out); the sentence names the walker row that proves it.
# git-tracked: the listing asks git what a commit carries, so an accepted entry is
# never listed; a fallback for a checkout with no git lists everything, which
# agrees with the reader, because it refuses every entry there. not-source: the
# listing does not select files to judge as the project's source. It is one of
# (a) a fixture, a temporary tree, a rendered project or process state; (b) the
# entries of ONE directory the code names, not descended, read as data (fragments,
# workflow files, modules by a name pattern); (c) a verification of one named
# directory against a closed record (a lock, a fixed file set, a naming rule every
# entry must meet), where leaving an entry out would hide a stray, so it must NOT
# ask the reader. None of them asks the reader, so a tree declared inside such a
# directory is still listed by it. A file with sites of several kinds takes reader
# and accounts for the others by function name.
_INVENTORY = {
    "scripts/apply_refactor.py": (
        (("_clean", "directory.glob(_TEMP_PREFIX + '*')"),),
        "not-source",
        "lists one temp-file directory to clean its own leftovers",
    ),
    "scripts/assemble_fragments.py": (
        (
            ("_changelog_entries", "folder.iterdir()"),
            ("_render", "folder.iterdir()"),
            ("_table", "folder.iterdir()"),
            ("assemble", "base.glob('*' + folder_suffix)"),
            ("assemble", "directory.iterdir()"),
            ("assemble", "folder.iterdir()"),
            ("changelog_plan", "base.iterdir()"),
        ),
        "not-source",
        "lists the named fragment folders it assembles, which hold change entries, not code",
    ),
    "scripts/audit_project.py": (
        (
            ("_dest_paths", "check_structure.walk(dest)"),
            ("audit", "check_structure.walk(dest)"),
        ),
        "reader",
        "check_structure.walk, the shared walk, lists a destination checkout",
    ),
    "scripts/canary.py": (
        (("_marked", "os.walk(dest)"),),
        "not-source",
        "looks for conflict markers in a destination it just generated",
    ),
    "scripts/check_generic.py": (
        (("_py_files", "os.walk(base)"),),
        "reader",
        "_py_files asks left_out_trees once and skips what it names",
    ),
    "scripts/check_practices.py": (
        (("_py_files", "os.walk(base)"),),
        "reader",
        "_py_files asks left_out_trees once and skips what it names",
    ),
    "scripts/check_structure.py": (
        (
            ("_area_findings", "os.listdir(base)"),
            ("_entries", "os.listdir(path)"),
            ("_project_check_files", "os.listdir(full)"),
            ("_spawn_roots", "os.listdir(ROOT)"),
            ("adr_inventory", "os.listdir(base)"),
            ("check_G", "os.listdir(tools_dir)"),
            ("check_X", "os.listdir(ROOT)"),
            ("walk", "os.walk(root, onerror=_unlistable)"),
        ),
        "reader",
        "walk and _entries are the reader's own walk; _spawn_roots and check_X list top-level names and then walk every root through walk (the check_X sites belong to slice S3); _project_check_files, check_G, _area_findings and adr_inventory list the files of one named directory and open them as files",
    ),
    "scripts/child_env_copy.py": (
        (("_listing", "os.listdir(directory)"),),
        "not-source",
        "_listing names every entry of the three folders of the one declared directory and compares each to a closed set of six files, so a stray is a fault and is never left out, with one exception: the caller sets a `__pycache__` entry aside; no walk follows from it",
    ),
    "scripts/corpus_level.py": (
        (
            ("sorted_tree", "os.walk(root, onerror=refuse)"),
            ("walk_markdown", "os.walk(root)"),
        ),
        "reader",
        "walk_markdown and sorted_tree take the left-out set from their caller and skip it",
    ),
    "scripts/jobs/keep_edited_retired.py": (
        (("_walk_files", "os.walk(full, onerror=onerror)"),),
        "not-source",
        "_walk_files lists every entry under one path an answer retires; prune compares bytes and HEAD git mode against the template render without evaluating old exclusions, keeping and naming differing files rather than leaving them out",
    ),
    "scripts/jobs/rebuild_index.py": (
        (("build_index", "os.walk(root)"),),
        "reader",
        "build_index asks left_out_trees once and skips what it names",
    ),
    "scripts/jobs/review_docs.py": (
        (("_walked", "os.walk(root)"),),
        "reader",
        "_walked asks left_out_trees once and skips what it names",
    ),
    "scripts/new_test.py": (
        (("_collected_tests", "os.walk(start, followlinks=True, onerror=unreadable)"),),
        "not-source",
        "checks pytest's configured testpaths and norecursedirs against its import-name uniqueness rule; follows directory links with an ancestor real-path loop guard, because leaving out a collected test could hide a collision",
    ),
    "scripts/resource_limits.py": (
        (
            ("pipe_holders", "os.listdir('/proc')"),
            ("pipe_holders", "os.listdir('/proc/%s/fd' % name)"),
            ("session_members", "os.listdir('/proc')"),
        ),
        "not-source",
        "reads /proc, which is process state and not a source tree",
    ),
    "scripts/standard_checks.py": (
        (("python_files", "os.walk(base, onerror=_note)"),),
        "not-source",
        "python_files walks the repository the caller names with --root, which has no config/project.json to declare an excluded tree in, and skips a dot or cache folder; a keel checkout is judged through check_structure.walk by check_C",
    ),
    "scripts/traceability.py": (
        (("_files_under", "os.walk(top, onerror=unreadable)"),),
        "reader",
        "_files_under asks left_out_trees once and skips what it names",
    ),
    "tests/ci_adapters.py": (
        (("workflow_faults", "folder.glob('*')"),),
        "not-source",
        "lists the workflow files of one folder, never a source tree",
    ),
    "tests/doc_stamps.py": (
        (("newest_stamp", "check_structure.walk(str(root))"),),
        "reader",
        "check_structure.walk, the shared walk",
    ),
    "tests/e2e/test_showcase_journey.py": (
        (
            (
                "test_a_confidential_node_reaches_neither_the_server_nor_the_static_site",
                "site.rglob('*')",
            ),
        ),
        "not-source",
        "lists the static site the test just built",
    ),
    "tests/integration/test_agent_tool_limits.py": (
        (("agent_and_mcp_files", "(root / top).rglob('*.py')"),),
        "reader",
        "agent_and_mcp_files filters the listing through source_tree.outside_left_out",
    ),
    "tests/integration/test_atomic_write_gate.py": (
        (
            (
                "test_two_runs_that_write_one_file_do_not_share_a_temporary",
                "(tmp_path / 'out').iterdir()",
            ),
        ),
        "not-source",
        "lists the output directory the test made",
    ),
    "tests/integration/test_canary_wiring.py": (
        (
            ("_canary_workflows", "_WORKFLOWS.glob('*.yml')"),
            (
                "test_one_set_renders_and_updates_with_real_copier_and_a_stub_make",
                "scratch.rglob('*')",
            ),
        ),
        "not-source",
        "lists the named workflows folder and a scratch directory the test made",
    ),
    "tests/integration/test_changelog_fragments.py": (
        (
            (
                "test_independent_entries_render_without_leaking_template_history",
                "folder.glob('*.part')",
            ),
            (
                "test_rotation_converges_and_next_entry_is_only_unreleased",
                "folder.rglob('*.part')",
            ),
        ),
        "not-source",
        "lists fragment files in a temporary project",
    ),
    "tests/integration/test_check_structure_manifest_refusal.py": (
        (
            (
                "test_an_existing_adr_section_uses_the_grammar",
                "(populated_tree / 'docs/adr/keel').glob('*.md')",
            ),
        ),
        "not-source",
        "the one counted listing globs the ADR directory of a temporary copy to pick a file to rewrite; the copy itself is a shutil.copytree the scan does not count, which leaves out what the one reader returns for the real checkout (left_out_trees) and is made a git work tree so a declared entry is honoured",
    ),
    "tests/integration/test_ci_pipeline_gate.py": (
        (("_unbounded_jobs", "folder.glob('*.yml')"),),
        "not-source",
        "lists the named workflows folder and a scratch directory the test made",
    ),
    "tests/integration/test_committed_secrets_gate.py": (
        (("candidates", "cs.walk(str(root))"),),
        "reader",
        "cs.walk, the shared walk",
    ),
    "tests/integration/test_config_reads_gate.py": (
        (("shell_scripts", "cs.walk(base)"),),
        "reader",
        "cs.walk, the shared walk",
    ),
    "tests/integration/test_conflict_entry_points.py": (
        (("_files", "root.rglob('*')"),),
        "git-tracked",
        "_files asks git for the files a commit carries and lists every file only where git is missing, where the reader declares nothing; the planted row is test_a_git_tracked_listing_never_lists_a_declared_tree",
    ),
    "tests/integration/test_copier_audit.py": (
        (
            ("_adr_names", "os.listdir(str(d))"),
            ("_scratch_left", "Path(tmpdir).iterdir()"),
            ("_tree", "os.walk(str(root), followlinks=False)"),
            (
                "test_an_update_from_7f0a68b_moves_template_adrs_and_keeps_the_projects_own",
                "os.listdir(str(_ROOT / 'docs' / 'adr' / 'keel'))",
            ),
        ),
        "not-source",
        "walks generated projects and lists a named ADR folder for its numbers",
    ),
    "tests/integration/test_copier_finish_update.py": (
        (("_files", "os.walk(str(root))"),),
        "not-source",
        "snapshots a temporary generated project",
    ),
    "tests/integration/test_copier_generation.py": (
        (
            ("_drift_project", "dest.rglob('*.md')"),
            ("_rendered_paths", "os.walk(dest)"),
            ("_tree_bytes", "os.walk(root, followlinks=False)"),
            (
                "test_a_generated_project_replays_its_evals",
                "(dest / block['dataset_dir']).iterdir()",
            ),
            (
                "test_a_test_that_imports_a_module_the_showcase_answer_prunes_is_pruned_with_it",
                "check_structure.walk(str(_ROOT / 'tests'))",
            ),
            (
                "test_declining_the_showcase_leaves_nothing_importing_it",
                "dest.rglob('*.py')",
            ),
            (
                "test_generated_project_does_not_ship_keels_template_meta_tests",
                "(dest / 'tests' / 'integration').glob('test_copier_*.py')",
            ),
            (
                "test_meta_tests_neutralise_themselves_in_a_project_that_still_has_them",
                "(_ROOT / 'tests' / 'integration').glob('test_copier_*.py')",
            ),
            (
                "test_no_code_the_generated_project_runs_carries_the_templates_name",
                "base.rglob('*')",
            ),
            (
                "test_no_file_of_the_generated_frontend_carries_the_templates_name",
                "(dest / 'src' / 'frontend').rglob('*')",
            ),
            (
                "test_no_shipped_file_points_at_a_frontend_the_answers_pruned",
                "root.rglob('*')",
            ),
            (
                "test_split_campaign_plans_preserve_ids_and_never_ship",
                "campaigns.glob('cmp-*.md')",
            ),
            (
                "test_split_campaign_plans_preserve_ids_and_never_ship",
                "dest.rglob('*.md')",
            ),
        ),
        "not-source",
        "lists generated destinations; the one glob of the checkout tests directory names the template-only meta-test modules; the walk of that directory is check_structure.walk, the shared reader, which finds the tests that import a module a declined answer removes",
    ),
    "tests/integration/test_copier_generator_contract.py": (
        (("test_runtime_collection_rejects_a_real_module_bypass", "_ROOT.iterdir()"),),
        "reader",
        "_test_modules lists through source_tree.glob_outside_left_out (planted row _h_contract_modules); the one raw site, the checkout top level in a fixture builder, is a fixture",
    ),
    "tests/integration/test_copier_job_conflict_refusal.py": (
        (("_shipped", "os.walk(str(project))"),),
        "not-source",
        "walks a generated project",
    ),
    "tests/integration/test_copier_update.py": (
        (
            ("_conflicted_files", "project.rglob('*')"),
            (
                "test_a_rej_mode_update_leaves_no_rejects_and_touches_no_document",
                "rej_update.rglob('*.rej')",
            ),
            (
                "test_an_update_carries_an_edited_rules_file_to_its_new_name",
                "project.rglob('AGENT.md')",
            ),
            (
                "test_an_update_replaces_every_claude_md_link_with_the_one_line_import",
                "project.rglob('CLAUDE.md')",
            ),
            ("test_update_leaves_no_conflicts", "project.rglob('*.rej')"),
        ),
        "not-source",
        "lists a generated project for reject files, AGENT.md and CLAUDE.md",
    ),
    "tests/integration/test_corpus_completeness.py": (
        (("_disk_modules", "cs.walk(str(base))"),),
        "reader",
        "cs.walk, the shared walk",
    ),
    "tests/integration/test_doc_drift.py": (
        (
            ("_non_markdown_files", "cs.walk(str(root))"),
            ("derived_waivers", "root.glob(_CHECKER_GLOB)"),
            ("leaked_history_findings", "cs.walk(str(root))"),
            ("python_names", "cs.walk(str(root))"),
            ("shipped_docs", "cs.walk(str(root))"),
            ("shipping_toplevel_dirs", "root.iterdir()"),
            (
                "test_directory_exclusion_catches_existing_and_nonexistent_descendants",
                "exclusion_tree.rglob('*')",
            ),
        ),
        "reader",
        "four cs.walk sites are the shared walk; shipping_toplevel_dirs lists the checkout top level only where git is missing, where the reader declares nothing (a git-tracked listing, planted row test_a_git_tracked_listing_never_lists_a_declared_tree); derived_waivers globs the files of scripts/check_*.py and opens each as a file; the last is a fixture tree",
    ),
    "tests/integration/test_doc_index.py": (
        (("source_paths", "root.rglob('*')"),),
        "not-source",
        "source_paths lists a fixture root the test built",
    ),
    "tests/integration/test_doc_restamp.py": (
        (
            (
                "test_the_date_defaults_to_source_date_epoch_in_utc",
                "os.listdir(str(tmp_path))",
            ),
        ),
        "not-source",
        "lists a temporary directory for a left-over file",
    ),
    "tests/integration/test_e2e_coverage.py": (
        (
            ("_mcp_servers", "Path(mcp_dir).glob('*.py')"),
            ("_py_files", "Path(directory).rglob('*.py')"),
            ("_rpc_names", "Path(proto_dir).rglob('*.proto')"),
            ("_shadow_root", "real.iterdir()"),
            ("derive_proto", "Path(proto_dir).rglob('*.proto')"),
            (
                "test_an_unreadable_file_below_a_skipped_directory_is_explained",
                "skipped.glob('*.py')",
            ),
        ),
        "reader",
        "_py_files, derive_proto and _rpc_names filter through source_tree.outside_left_out; _mcp_servers globs the *.py files of one named directory and opens them as files; _shadow_root lists the real top level to symlink it into a temporary root; one listing is a test fixture",
    ),
    "tests/integration/test_edited_retired_files.py": (
        (("_state", "os.walk(str(root))"),),
        "not-source",
        "snapshots a temporary project",
    ),
    "tests/integration/test_evals_gate.py": (
        (
            ("_agents", "(root / 'agents').iterdir()"),
            ("_dataset_files", "(repo / _CONFIG.dataset_dir).iterdir()"),
            ("_tree", "path.rglob('*')"),
        ),
        "reader",
        "_agents filters through source_tree.outside_left_out; _dataset_files lists the evals dataset folder and _tree snapshots a temporary tree",
    ),
    "tests/integration/test_evals_live_stub.py": (
        (
            ("_candidates", "(_report_dir(repo) / 'live-candidates').glob('*.jsonl')"),
            ("_datasets", "(repo / cfg['dataset_dir']).iterdir()"),
        ),
        "not-source",
        "lists the evals dataset folder and a report folder, which hold cases and results",
    ),
    "tests/integration/test_evals_schema.py": (
        (
            (
                "test_every_shipped_case_passes_the_schema",
                "(_ROOT / _CONFIG.dataset_dir).iterdir()",
            ),
        ),
        "not-source",
        "lists the evals dataset folder, which holds cases",
    ),
    "tests/integration/test_fast_selection.py": (
        (
            ("_run", "(root / 'tests').rglob('*.py')"),
            ("test_empty_complement_refuses", "(project / 'tests').rglob('*.py')"),
        ),
        "not-source",
        "lists the test modules of a temporary project",
    ),
    "tests/integration/test_exit_codes_cli.py": (
        (
            (
                "_point_at_a_port_nothing_listens_on",
                "(repo / manifest['evals']['dataset_dir']).iterdir()",
            ),
        ),
        "not-source",
        "lists the evals dataset folder of a temporary project",
    ),
    "tests/integration/test_exit_gate.py": (
        (("_walked_shell_scripts", "cs.walk(str(root))"),),
        "reader",
        "cs.walk, the shared walk",
    ),
    "tests/integration/test_finish_update.py": (
        (("_state", "os.walk(str(root))"),),
        "not-source",
        "snapshots a temporary project",
    ),
    "tests/integration/test_gate_evidence_record.py": (
        (
            ("_documents", "cs.walk(str(_ROOT))"),
            ("_listing", "path.rglob('*')"),
        ),
        "reader",
        "_documents uses cs.walk; _listing snapshots a temporary tree",
    ),
    "tests/integration/test_gate_scope.py": (
        (
            ("_third_party_imports", "cs.walk(str(root))"),
            (
                "test_check_range_selection_respects_copier_exclusions.<lambda>",
                "root.rglob('*')",
            ),
            (
                "test_every_shipped_description_of_the_gate_names_the_real_check_range",
                "cs.walk(str(_ROOT))",
            ),
            (
                "test_no_code_root_names_a_folded_ast_node",
                "cs.walk(str(_ROOT / root))",
            ),
        ),
        "reader",
        "_fe_app_dirs, _app_test_files and _test_modules list through source_tree.glob_outside_left_out (planted rows _h_fe_apps, _h_app_tests and _h_gate_modules); three raw sites are cs.walk and one lists a temporary root",
    ),
    "tests/integration/test_idempotence.py": (
        (
            ("_modules_proved_here", "cs.walk(str(base))"),
            ("_snapshot", "path.rglob('*')"),
            ("test_apply_refactor_kill_matrix", "root.rglob('.refactor-tmp-*')"),
            ("test_restamp_docs_is_a_fixed_point", "out.rglob('*.md')"),
            ("test_stamp_docs_is_a_fixed_point", "(out / 'docs').rglob('*.md')"),
            ("test_stamp_docs_is_a_fixed_point", "(out / 'docs').rglob('*.md')"),
        ),
        "reader",
        "_modules_proved_here uses cs.walk; the rest list generated outputs",
    ),
    "tests/integration/test_index_enforcer_durability.py": (
        (
            (
                "test_a_commit_cut_short_leaves_the_earlier_corpus_whole",
                "path.parent.iterdir()",
            ),
            (
                "test_real_absent_corpus_report_feeds_a_write_free_dry_run",
                "config.parent.iterdir()",
            ),
            (
                "test_real_absent_corpus_report_feeds_a_write_free_dry_run",
                "tmp_path.iterdir()",
            ),
        ),
        "not-source",
        "lists a temporary directory",
    ),
    "tests/integration/test_install_sources_gate.py": (
        (("_workflow_steps", "workflows.glob('*.yml')"),),
        "not-source",
        "lists the named workflows folder",
    ),
    "tests/integration/test_isolation_docs.py": (
        (("markdown_docs", "root.glob('*.md')"),),
        "reader",
        "markdown_docs lists the docs and tests Markdown through source_tree.glob_outside_left_out (planted row _h_markdown_docs); the raw site globs the *.md files of the root and opens them as files",
    ),
    "tests/integration/test_isolation_gate.py": (
        (
            (
                "test_each_further_seam_outside_fails_and_inside_passes",
                "outside.rglob('*')",
            ),
            (
                "test_each_further_seam_outside_fails_and_inside_passes",
                "root.iterdir()",
            ),
            (
                "test_each_outside_reach_fails_and_each_inside_one_passes",
                "(tmp_path / 'outside').iterdir()",
            ),
        ),
        "not-source",
        "lists directories the test made",
    ),
    "tests/integration/test_launcher.py": (
        (
            (
                "test_a_symlinked_or_tracked_state_path_is_refused_before_anything_runs",
                "outside.iterdir()",
            ),
            (
                "test_long_scripts_is_read_only_and_ends_on_each_verdict.state",
                "launched.iterdir()",
            ),
        ),
        "not-source",
        "lists directories the test made",
    ),
    "tests/integration/test_make_target_effects.py": (
        (
            ("_home_snapshot", "os.walk(home, onerror=_raise)"),
            (
                "test_a_fifo_or_socket_left_in_home_fails_the_target_and_never_hangs",
                "base.glob('home-*/pipe')",
            ),
        ),
        "not-source",
        "snapshots a temporary home",
    ),
    "tests/integration/test_makefile_copy.py": (
        (
            ("_snapshot", "os.walk(str(base))"),
            ("test_an_absent_optional_include_is_silent", "os.listdir(str(dest))"),
            (
                "test_an_optional_wildcard_that_matches_a_file_raises",
                "os.listdir(str(dest))",
            ),
        ),
        "not-source",
        "snapshots a temporary directory",
    ),
    "tests/integration/test_preflight.py": (
        (
            ("test_incomplete_install_refuses_before_later_work", "modules.iterdir()"),
            (
                "test_preflight_passes_when_every_required_install_exists",
                "root.rglob('*')",
            ),
            (
                "test_preflight_passes_when_every_required_install_exists",
                "root.rglob('*')",
            ),
        ),
        "not-source",
        "lists a temporary install tree",
    ),
    "tests/integration/test_showcase_live_levels.py": (
        (
            (
                "test_a_corpus_that_does_not_record_what_its_build_left_out_serves_nothing",
                "root.rglob('*')",
            ),
            (
                "test_a_corpus_that_does_not_record_what_its_build_left_out_serves_nothing",
                "root.rglob('*')",
            ),
        ),
        "not-source",
        "snapshots a scratch project before and after a refused static or llms export",
    ),
    "tests/integration/test_reference_drift.py": (
        (
            ("_py_files", "cs.walk(str(base))"),
            ("copier_jobs", "jobs_dir.glob('*.py')"),
            ("derived_features", "mcp.glob('*.py')"),
            ("env_readers", "cs.walk(str(Path(root) / 'src'))"),
            ("env_readers", "workflows.iterdir()"),
        ),
        "reader",
        "listed_homes lists the agent, skill and workflow homes through source_tree.glob_outside_left_out (planted row _h_listed_homes); _py_files and env_readers are cs.walk; the jobs and mcp listings glob the *.py files of one named directory and open them as files; the workflow listing at the validity check reads one named directory of workflow files",
    ),
    "tests/integration/test_reference_fragments.py": (
        (
            ("_tree", "root.rglob('*')"),
            ("test_two_independent_entries_survive_assembly", "folder.rglob('*.part')"),
            ("test_two_independent_entries_survive_assembly", "folder.rglob('*.part')"),
        ),
        "not-source",
        "snapshots a temporary tree and its fragment files",
    ),
    "tests/integration/test_requirement_traceability.py": (
        (
            (
                "_criteria_named_only_by_the_bare_id",
                "(repo / _policy(repo).tests_root).rglob('*.py')",
            ),
            ("_empty_specs_root", "(repo / _policy(repo).tests_root).rglob('*.py')"),
            (
                "_marked_files_below_a_directory_pytest_skips",
                "(repo / policy.tests_root).rglob('*.py')",
            ),
            ("_test_file", "(repo / policy.tests_root).rglob('*.py')"),
            ("_tree", "path.rglob('*')"),
        ),
        "reader",
        "build_scratch lists the tests directory through source_tree.glob_outside_left_out (planted row _h_trace_tests); the other sites list a temporary repository the test built",
    ),
    "tests/integration/test_scratch_root_gate.py": (
        (
            ("_numbered", "glob.glob(str(scratch / 'pytest-of-*' / 'pytest-[0-9]*'))"),
            (
                "test_a_passing_nested_session_leaves_no_test_dir_and_a_failing_one_keeps_its_named_dir",
                "glob.glob(str(scratch / 'pytest-of-*'))",
            ),
            (
                "test_a_session_given_no_variable_takes_the_memory_root_when_the_host_has_one",
                "glob.glob(os.path.join(real_disk, 'pytest-of-*'))",
            ),
            (
                "test_a_session_given_no_variable_takes_the_memory_root_when_the_host_has_one",
                "glob.glob(str(mine / 'pytest-of-*'))",
            ),
        ),
        "not-source",
        "globs a scratch directory the test made",
    ),
    "tests/integration/test_script_copy.py": (
        (("_bytes", "root.rglob('*')"),),
        "reader",
        "_consumer_modules lists the tests directory through source_tree.glob_outside_left_out (planted row _h_consumer_seeds); the raw site snapshots a tree the test built",
    ),
    "tests/integration/test_setup_and_doctor.py": (
        (("_Project.files", "self.base.rglob('*')"),),
        "not-source",
        "snapshots a temporary project before and after a second setup run",
    ),
    "tests/integration/test_stamp_conflicts.py": (
        (("_state", "os.walk(str(root))"),),
        "not-source",
        "snapshots a temporary project",
    ),
    "tests/integration/test_tool_card_drift.py": (
        (("cards", "(Path(root) / _AGENTS_DIR).rglob('*' + _CARD_SUFFIX)"),),
        "reader",
        "cards filters through source_tree.outside_left_out",
    ),
    "tests/integration/test_toolchain_gate.py": (
        (("_workflows", "folder.iterdir()"),),
        "not-source",
        "lists the named workflows folder",
    ),
    "tests/makefile_copy.py": (
        (("_opaque_include_problems", "glob.glob(os.path.join(root, name))"),),
        "not-source",
        "expands an include pattern the Makefile names",
    ),
    "tests/render_cache.py": (
        (
            ("RenderCache._render", "dest.iterdir()"),
            ("_frozen_modes", "os.walk(root)"),
            ("_thaw", "os.walk(root)"),
        ),
        "not-source",
        "freezes and thaws a render cache directory",
    ),
    "tests/requirement_fixture.py": (
        (("unnamed_requirement", "(project / block['specs_root']).rglob('*.md')"),),
        "not-source",
        "lists the specs of a scratch project to append one requirement",
    ),
    "tests/source_tree.py": (
        (
            ("_is_project_head", "os.walk(base, onerror=unreadable)"),
            ("glob_outside_left_out", "Path(base).glob(pattern)"),
            ("python_files", "cs.walk(str(root))"),
        ),
        "reader",
        "python_files is the shared test-side walk, glob_outside_left_out is the shared lister and _is_project_head probes one base",
    ),
}
_KINDS = ("reader", "git-tracked", "not-source")


def _is_listing_call(node):
    if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
        return False
    func = node.func
    receiver = func.value.id if isinstance(func.value, ast.Name) else None
    if func.attr == "walk":
        # Any receiver walks a tree except the ast module, whose walk visits nodes.
        return receiver != "ast"
    if receiver is not None and (receiver, func.attr) in _LISTING_FUNCTIONS:
        return True
    return func.attr in _LISTING_METHODS


def _source_listing_sites(text, name="<source>"):
    """(sorted scope/call sites, hiding imports) without source line numbers."""
    tree = ast.parse(text, filename=name)
    found = []

    def visit(node, scope):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
            scope = scope + (node.name,)
        elif isinstance(node, ast.Lambda):
            scope = scope + ("<lambda>",)
        if _is_listing_call(node):
            found.append((".".join(scope) or "<module>", ast.unparse(node)))
        for child in ast.iter_child_nodes(node):
            visit(child, scope)

    visit(tree, ())
    hidden = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module in _LISTING_MODULES:
            names = sorted(
                alias.name
                for alias in node.names
                if (node.module, alias.name) in _LISTING_FUNCTIONS
            )
            if names:
                hidden.append(
                    "%s:%d from %s import %s"
                    % (name, node.lineno, node.module, ", ".join(names))
                )
        elif isinstance(node, ast.Import):
            hidden.extend(
                "%s:%d import %s as %s" % (name, node.lineno, alias.name, alias.asname)
                for alias in node.names
                if alias.name in _LISTING_MODULES and alias.asname
            )
    return tuple(sorted(found)), hidden


def _listing_sites(path):
    """The enclosing scope and call syntax of every listing in one file."""
    return _source_listing_sites(path.read_text(encoding="utf-8"), str(path))[0]


def _hidden_listing_imports(path):
    """Import forms in one file that would hide a listing call from the sites."""
    return _source_listing_sites(path.read_text(encoding="utf-8"), str(path))[1]


def _inventory_files(root=_ROOT):
    """The Python files the inventory scans: those under the checkout's scripts/
    and tests/ that no declared tree leaves out, listed through the one reader."""
    left_out = source_tree.left_out_dirs(root)
    for top in _INVENTORY_TOPS:
        for path in source_tree.glob_outside_left_out(
            root, root / top, "**/*.py", left_out
        ):
            if not path.relative_to(root).as_posix().startswith(_INVENTORY_SKIPPED):
                yield path


def _inventory_scan():
    by_file = {}
    for path in _inventory_files():
        sites = _listing_sites(path)
        if sites:
            by_file[path.relative_to(_ROOT).as_posix()] = sites
    return by_file


@pytest.mark.parametrize(
    "text, calls, hidden",
    [
        ("import os\nos.walk('.')\n", 1, 0),
        ("tree.walk()\nself.walk(x)\n", 2, 0),
        ("import ast\nast.walk(tree)\n", 0, 0),
        ("p.iterdir()\np.glob('*')\np.rglob('*')\n", 3, 0),
        ("from os import walk\n", 0, 1),
        ("from os import path, scandir\n", 0, 1),
        ("from glob import glob\n", 0, 1),
        ("import os as o\n", 0, 1),
        ("import glob as g\n", 0, 1),
        ("from os import path\nimport os\n", 0, 0),
    ],
)
def test_the_listing_scan_counts_any_walk_and_refuses_hidden_imports(
    text, calls, hidden
):
    found, forms = _source_listing_sites(text)
    assert (len(found), len(forms)) == (calls, hidden)
    assert all(form.startswith("<source>:") for form in forms), "a form names no line"


@pytest.mark.parametrize(
    "replacement",
    [
        "def other():\n    return root.glob('*.py')\n",
        "def scan():\n    return root.glob('*.md')\n",
        "def scan():\n    return other.glob('*.py')\n",
        "def scan():\n    return root.rglob('*.py')\n",
    ],
)
def test_listing_inventory_detects_replacement_without_a_count_change(replacement):
    original = "def scan():\n    return root.glob('*.py')\n"
    assert _source_listing_sites(original)[0] != _source_listing_sites(replacement)[0]


def test_listing_inventory_ignores_line_shifts_but_keeps_duplicate_calls():
    call = "root.glob('*.py')"
    source = "def scan():\n    %s\n" % call
    assert _source_listing_sites(source)[0] == _source_listing_sites("\n" + source)[0]
    assert (
        _source_listing_sites(source)[0]
        != _source_listing_sites(source + "    %s\n" % call)[0]
    )


_LISTER_PROBE = "tests/vendored/lister_probe.py"


def _inventoried(root):
    return {p.relative_to(root).as_posix() for p in _inventory_files(root)}


def test_an_undeclared_tree_is_scanned_for_listing_calls(homes):
    _put(homes, _LISTER_PROBE, "import os\nos.listdir('.')\n")
    seen = _inventoried(homes)
    assert "tests/test_kept.py" in seen, "the scan lists nothing: the proof is vacuous"
    assert _LISTER_PROBE in seen


def test_a_declared_tree_is_not_scanned_for_listing_calls(homes):
    _put(homes, _LISTER_PROBE, "import os\nos.listdir('.')\n")
    _declare(homes, _HOMES_DECLARED)
    seen = _inventoried(homes)
    assert "tests/test_kept.py" in seen
    assert _LISTER_PROBE not in seen


def test_a_declared_tree_git_tracks_is_scanned_for_listing_calls_again(homes):
    _put(homes, _LISTER_PROBE, "import os\nos.listdir('.')\n")
    _declare(homes, _HOMES_DECLARED)
    _git(homes, "add", "-f", _LISTER_PROBE)
    seen = _inventoried(homes)
    assert "tests/test_kept.py" in seen
    assert _LISTER_PROBE in seen


@_TEMPLATE_ONLY
def test_no_scanned_file_hides_a_listing_call_behind_an_import_form():
    hidden = [
        form for path in _inventory_files() for form in _hidden_listing_imports(path)
    ]
    assert not hidden, "an import form hides a listing call from the scan: %s" % hidden


@_TEMPLATE_ONLY
def test_every_listing_call_is_a_reader_or_named_not_a_source_walk():
    scanned = _inventory_scan()
    assert scanned, "the scan found no listing call at all -- zero items"
    unlisted = sorted(set(scanned) - set(_INVENTORY))
    stale = sorted(set(_INVENTORY) - set(scanned))
    changed = {
        rel: (scanned[rel], _INVENTORY[rel][0])
        for rel in sorted(set(scanned) & set(_INVENTORY))
        if scanned[rel] != _INVENTORY[rel][0]
    }
    bad = sorted(
        rel
        for rel, (_sites, kind, why) in _INVENTORY.items()
        if kind not in _KINDS or not why.strip()
    )
    assert not unlisted, "a file lists directories and has no row: %s" % unlisted
    assert not stale, "a row names a file with no listing call: %s" % stale
    assert not changed, "listing calls differ (scanned, row): %s" % changed
    assert not bad, "a row has an unknown kind or a blank reason: %s" % bad
