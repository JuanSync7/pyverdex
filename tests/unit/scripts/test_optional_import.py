"""
title: Unit — optional_import tells an absent optional module from the project's own failure
kind: tests
layer: n/a
summary: A module is absent only when the import system says so (no spec for its top-level name, a blocked top-level sys.modules entry, or no file or directory for a dotted component in any search location below real packages), never from the exception's text or from its name alone: a module that exists, a module shadowing its package and a package whose __init__ raises the absent name are the project's own failure. environment_gap adds a SyntaxError under an interpreter older than the declared floor, read from pyproject.toml; no readable floor keeps a syntax error a failure. enabled_extra names the extra an enabled transport owes. failure_site names the file and line the exception came from.
"""

import builtins
import importlib
import json
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))

import config_loader  # noqa: E402
import optional_import as oi  # noqa: E402

pytestmark = pytest.mark.unit

DECLARED = ("fastapi", "pydantic")


@pytest.mark.parametrize("literal_fallback", [False, True])
@pytest.mark.parametrize(
    "text",
    [
        '[project]\nrequires-python = ">=3.12"\n',
        '[project]\nrequires-python = "<4,>=3.12,>=3.11"\n',
        '[project]\nrequires-python = "!=3.13,~=3.11.2"\n',
        '[project]\nrequires-python = ">3.11,<=4"\n',
        '[project]\nrequires-python = ">=4"\n',
        '[project]\nrequires-python = ">=3.12.0rc1"\n',
        "[project]\nrequires-python = 17\n",
        '[project]\nrequires-python = "malformed"\n',
        '[project]\nname = "demo"\n',
        '[tool.demo]\nrequires-python = ">=9.9"\n',
        '# requires-python = ">=9.9"\n[project]\n',
        "[project\n",
    ],
)
def test_floor_readers_agree_with_the_interpreter_guard(
    tmp_path, monkeypatch, text, literal_fallback
):
    import check_python_version
    import check_structure

    if literal_fallback:
        original = builtins.__import__

        def without_toml(name, *args, **kwargs):
            if name in ("tomllib", "tomli"):
                raise ImportError(name)
            return original(name, *args, **kwargs)

        monkeypatch.setattr(builtins, "__import__", without_toml)
    _project(tmp_path, ">=99.0")
    (tmp_path / "pyproject.toml").write_text(text, encoding="utf-8")
    monkeypatch.setattr(check_structure, "ROOT", str(tmp_path))
    monkeypatch.setattr(check_structure, "_CONFIG_READ", {})
    expected = oi.required_min(str(tmp_path))
    assert check_structure._declared_python_floor() == expected
    assert check_python_version.required_min(str(tmp_path)) == max(
        (3, 10), expected or (3, 10)
    )


def test_floor_readers_agree_without_metadata(tmp_path, monkeypatch):
    import check_python_version
    import check_structure

    monkeypatch.setattr(check_structure, "ROOT", str(tmp_path))
    assert check_structure._declared_python_floor() is None
    assert oi.required_min(str(tmp_path)) is None
    assert check_python_version.required_min(str(tmp_path)) == (3, 10)


def _project(tmp_path, python=">=3.10"):
    (tmp_path / "config").mkdir()
    (tmp_path / "pyproject.toml").write_text(
        "[project]\nrequires-python = " + json.dumps(python) + "\n", encoding="utf-8"
    )
    config = {"layers": {"backend": {"python": python}}}
    (tmp_path / "config" / "project.json").write_text(json.dumps(config))
    return str(tmp_path)


def test_a_declared_module_that_is_not_installed_is_the_hosts_gap(
    tmp_path, monkeypatch
):
    monkeypatch.setitem(sys.modules, "fastapi", None)
    exc = ModuleNotFoundError("anything at all", name="fastapi")
    gap = oi.environment_gap(exc, DECLARED, _project(tmp_path))
    assert gap is not None and "fastapi" in gap
    assert oi.absent_module(exc, DECLARED) == gap


def test_a_declared_module_that_is_installed_is_never_absent(tmp_path):
    """The exception names a module the import system finds: whatever raised
    it, the host lacks nothing."""
    exc = ModuleNotFoundError("No module named 'json'", name="json")
    assert oi.environment_gap(exc, ("json",), _project(tmp_path)) is None
    assert oi.absent_module(exc, ("json",)) is None


def test_an_absent_parent_proves_a_declared_child_absent(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(tmp_path)
    with pytest.raises(ModuleNotFoundError) as raised:
        importlib.import_module("keel_absent_parent.child")
    assert raised.value.name == "keel_absent_parent"
    assert oi.absent_module(raised.value, ("keel_absent_parent.child",)) == (
        "the optional module keel_absent_parent is not installed"
    )


def test_a_present_parent_raising_its_name_is_not_absent(tmp_path, monkeypatch):
    package = tmp_path / "keel_present_parent"
    package.mkdir()
    (package / "__init__.py").write_text(
        "raise ModuleNotFoundError(name='keel_present_parent')\n"
    )
    monkeypatch.syspath_prepend(tmp_path)
    with pytest.raises(ModuleNotFoundError) as raised:
        importlib.import_module("keel_present_parent.child")
    assert oi.absent_module(raised.value, ("keel_present_parent.child",)) is None


@pytest.mark.parametrize("name", ["keel_prefix", "keel_prefix_parent_x"])
def test_a_prefix_outside_a_component_boundary_is_not_declared(
    tmp_path, monkeypatch, name
):
    monkeypatch.syspath_prepend(tmp_path)
    exc = ModuleNotFoundError(name=name)
    assert oi.absent_module(exc, ("keel_prefix_parent.child",)) is None


def test_an_absent_child_of_a_declared_name_is_not_declared(tmp_path, monkeypatch):
    monkeypatch.syspath_prepend(tmp_path)
    exc = ModuleNotFoundError(name="keel_declared_parent.child")
    assert oi.absent_module(exc, ("keel_declared_parent",)) is None


@pytest.fixture
def tree(tmp_path, monkeypatch):
    """A directory on sys.path to build project modules in."""
    monkeypatch.syspath_prepend(str(tmp_path))
    importlib.invalidate_caches()
    yield tmp_path
    importlib.invalidate_caches()


def _absent(name, declared=None):
    exc = ModuleNotFoundError("No module named %r" % name, name=name)
    return oi.absent_module(exc, declared or (name,)) is not None


def test_a_module_shadowing_its_package_is_not_absent(tree):
    (tree / "keel_shadow.py").write_text("")
    (tree / "keel_shadow").mkdir()
    (tree / "keel_shadow" / "__init__.py").write_text("")
    assert not _absent("keel_shadow")


def test_a_package_that_raises_its_own_name_is_not_absent(tree):
    package = tree / "keel_raises"
    package.mkdir()
    (package / "__init__.py").write_text("raise ModuleNotFoundError(name='x')\n")
    assert not _absent("keel_raises")


def test_a_name_with_no_module_on_the_path_is_absent(tree):
    assert _absent("keel_nothing_here")


def test_a_submodule_is_judged_by_its_file_below_the_package(tree):
    package = tree / "keel_parent"
    package.mkdir()
    (package / "__init__.py").write_text("raise ImportError('never imported')\n")
    (package / "present.py").write_text("")
    (package / "dir_sub").mkdir()
    assert not _absent("keel_parent.present")
    assert not _absent("keel_parent.dir_sub")
    assert _absent("keel_parent.missing")
    # Judging did not run the package's own code.
    assert "keel_parent" not in sys.modules


def test_nothing_is_below_a_plain_module(tree):
    (tree / "keel_plain.py").write_text("")
    assert not _absent("keel_plain")
    assert not _absent("keel_plain.sub")


def test_a_plain_module_below_a_package_is_not_an_absent_parent(tree):
    package = tree / "keel_nested"
    package.mkdir()
    (package / "__init__.py").write_text("raise ImportError('never imported')\n")
    (package / "plain.py").write_text("")
    assert not _absent("keel_nested.plain.sub")


@pytest.mark.parametrize("present_at", ["first", "second"])
def test_all_namespace_locations_are_searched(tree, tmp_path, monkeypatch, present_at):
    for location in ("second", "first"):
        branch = tree / location / "keel_namespace" / "branch"
        branch.mkdir(parents=True)
        if location == present_at:
            (branch / "present.py").write_text("")
    monkeypatch.syspath_prepend(str(tmp_path / "second"))
    monkeypatch.syspath_prepend(str(tmp_path / "first"))
    assert not _absent("keel_namespace.branch.present")
    assert _absent("keel_namespace.branch.missing")
    assert "keel_namespace" not in sys.modules


def test_a_blocked_submodule_whose_file_exists_is_not_absent(tree, monkeypatch):
    package = tree / "keel_blocked"
    package.mkdir()
    (package / "__init__.py").write_text("")
    (package / "sub.py").write_text("")
    monkeypatch.setitem(sys.modules, "keel_blocked.sub", None)
    assert not _absent("keel_blocked.sub")


def test_a_module_whose_spec_cannot_be_read_is_not_proven_absent(monkeypatch):
    monkeypatch.setitem(sys.modules, "keel_no_spec", type(sys)("keel_no_spec"))
    assert not _absent("keel_no_spec")


@pytest.mark.parametrize(
    "exc",
    [
        ImportError("cannot import name 'x' from 'fastapi'", name="fastapi"),
        ImportError("No module named 'fastapi'", name="fastapi"),
        ModuleNotFoundError("No module named 'fastapi.sub'", name="fastapi.sub"),
        ModuleNotFoundError("No module named 'backend'", name="backend"),
        ModuleNotFoundError("No module named 'fastapi'"),
        ValueError("fastapi"),
    ],
    ids=[
        "symbol",
        "plain-import-error",
        "submodule",
        "other-module",
        "no-name",
        "other",
    ],
)
def test_everything_else_is_the_projects_own_failure(tmp_path, exc):
    assert oi.environment_gap(exc, DECLARED, _project(tmp_path)) is None


def test_a_syntax_error_is_the_hosts_gap_only_below_the_floor(tmp_path, monkeypatch):
    root = _project(tmp_path)
    exc = SyntaxError("invalid syntax")
    monkeypatch.setattr(oi, "_interpreter", lambda: (3, 9))
    gap = oi.environment_gap(exc, DECLARED, root)
    assert gap is not None and "3.9" in gap and "3.10" in gap
    monkeypatch.setattr(oi, "_interpreter", lambda: (3, 10))
    assert oi.environment_gap(exc, DECLARED, root) is None


@pytest.mark.parametrize("python", [None, "", "latest", ">=three.ten", 3.1])
def test_an_unreadable_floor_keeps_a_syntax_error_a_failure(
    tmp_path, monkeypatch, python
):
    monkeypatch.setattr(oi, "_interpreter", lambda: (2, 7))
    root = _project(tmp_path, python)
    assert oi.environment_gap(SyntaxError("x"), DECLARED, root) is None


def test_a_project_with_no_metadata_keeps_a_syntax_error_a_failure(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(oi, "_interpreter", lambda: (2, 7))
    assert oi.environment_gap(SyntaxError("x"), DECLARED, str(tmp_path)) is None


def test_the_failure_site_of_a_syntax_error_is_its_file_and_line(tmp_path):
    exc = SyntaxError("bad", (str(tmp_path / "pkg" / "m.py"), 7, 1, "x", 7, 2))
    assert oi.failure_site(exc, str(tmp_path)) == "%s:7" % Path("pkg", "m.py")


def test_the_failure_site_of_an_import_error_is_where_it_was_raised(
    tmp_path, monkeypatch
):
    module = tmp_path / "broken.py"
    module.write_text("\n\nraise ImportError('no')\n")
    monkeypatch.syspath_prepend(str(tmp_path))
    try:
        with pytest.raises(ImportError) as caught:
            __import__("broken")
    finally:
        sys.modules.pop("broken", None)
    assert oi.failure_site(caught.value, str(tmp_path)) == "broken.py:3"


def test_a_failure_with_no_file_says_so(tmp_path):
    assert "could not be determined" in oi.failure_site(ValueError("x"), str(tmp_path))


def test_the_floor_reader_is_public():
    assert "required_min" in oi.__all__


def test_a_syntax_error_is_never_an_absent_module(tmp_path, monkeypatch):
    """Only a missing module is absent; a syntax error below the floor is the
    host's gap for a check, and no caller of absent_module reads it as a skip."""
    root = _project(tmp_path)
    monkeypatch.setattr(oi, "_interpreter", lambda: (3, 6))
    assert oi.environment_gap(SyntaxError("x"), DECLARED, root) is not None
    assert oi.absent_module(SyntaxError("x"), DECLARED) is None


def test_unreadable_metadata_needs_no_manifest_floor(tmp_path, monkeypatch, capsys):
    """Unreadable metadata does not consult the manifest floor."""
    monkeypatch.setattr(oi, "_interpreter", lambda: (2, 7))
    root = _project(tmp_path, 3.1)
    assert oi.environment_gap(SyntaxError("x"), DECLARED, root) is None
    assert capsys.readouterr().err == ""


def _transports(tmp_path, enabled, extras):
    (tmp_path / "config").mkdir()
    config = {"transports": {"enabled": enabled, "extras": extras}}
    (tmp_path / "config" / "project.json").write_text(json.dumps(config))
    return str(tmp_path)


def test_an_enabled_transport_owes_its_extra(tmp_path):
    root = _transports(tmp_path, ["rest", "mcp"], {"rest": "transport"})
    assert oi.enabled_extra(root, "rest") == "transport"
    assert oi.enabled_extra(root, "grpc") is None


def test_an_enabled_transport_with_no_extra_declares_none(tmp_path):
    root = _transports(tmp_path, ["mcp"], {"rest": "transport"})
    assert oi.enabled_extra(root, "mcp") == ""
    assert oi.enabled_extra(root, "rest") is None


def test_enabled_transport_without_extra_is_still_enabled(tmp_path):
    root = _transports(tmp_path, ["mcp"], {"rest": "transport"})
    verdict, what, on, next_step = oi.unrun_lines(
        "contract", "dependency absent", root, "mcp"
    )
    assert verdict == "failed"
    assert "mcp" in on and "no extra" in on
    assert "does not list" not in on
    assert "install" not in next_step
    assert what and next_step


@pytest.mark.parametrize("extra", [None, "", 5, [], {}])
def test_present_malformed_extra_is_refused(tmp_path, extra):
    root = _transports(tmp_path, ["mcp"], {"mcp": extra})
    with pytest.raises(config_loader.ConfigError, match="transports.extras"):
        oi.enabled_extra(root, "mcp")


def test_a_manifest_that_cannot_be_read_is_a_config_error(tmp_path):
    with pytest.raises(config_loader.ConfigError):
        oi.enabled_extra(str(tmp_path), "rest")
