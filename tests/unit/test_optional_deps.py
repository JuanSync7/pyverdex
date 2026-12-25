"""
title: Unit — optional imports explain their owning extra
summary: Missing optional modules skip with the module, extra and registered install command; required imports still propagate ImportError and installed modules return normally.
"""

import sys

import pytest

import optional_deps

pytestmark = pytest.mark.unit


@pytest.mark.parametrize("extra", sorted(optional_deps.SURFACES))
def test_missing_optional_import_names_module_extra_and_install(monkeypatch, extra):
    monkeypatch.setattr(optional_deps, "required_extras", lambda loaded: set())
    module = "keel_missing_optional_dependency"
    with pytest.raises(pytest.skip.Exception) as skipped:
        optional_deps.importorskip(module, extra=extra)
    reason = str(skipped.value)
    assert module in reason
    assert "%s extra" % extra in reason
    assert optional_deps.SURFACES[extra] in reason


def _must_raise(kind, text, module):
    """importorskip raises *kind* naming *text*; a skip is the failure."""
    try:
        optional_deps.importorskip(module, extra="template")
    except pytest.skip.Exception:
        pytest.fail(
            "%s is there and fails to import, yet the test was skipped" % module
        )
    except kind as exc:
        assert text in str(exc)
    else:
        pytest.fail("importing %s did not fail" % module)


def test_a_present_module_that_fails_to_import_is_not_a_skip(monkeypatch, tmp_path):
    """The surface is optional, the module is there, and importing it fails:
    that is a broken install or a project fault, never an absent extra."""
    (tmp_path / "keel_half_installed.py").write_text(
        "from sys import a_name_that_is_not_there\n"
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.setattr(optional_deps, "required_extras", lambda loaded: set())
    _must_raise(ImportError, "a_name_that_is_not_there", "keel_half_installed")


def test_a_present_module_missing_its_own_dependency_is_not_a_skip(
    monkeypatch, tmp_path
):
    (tmp_path / "keel_needs_more.py").write_text("import keel_the_dependency\n")
    monkeypatch.syspath_prepend(str(tmp_path))
    monkeypatch.setattr(optional_deps, "required_extras", lambda loaded: set())
    _must_raise(ModuleNotFoundError, "keel_the_dependency", "keel_needs_more")


def test_required_import_still_raises(monkeypatch):
    monkeypatch.setattr(optional_deps, "required_extras", lambda loaded: {"template"})
    with pytest.raises(ModuleNotFoundError, match="keel_missing_optional_dependency"):
        optional_deps.importorskip("keel_missing_optional_dependency", extra="template")


def test_available_optional_import_returns_module(monkeypatch):
    monkeypatch.setattr(optional_deps, "required_extras", lambda loaded: set())
    assert optional_deps.importorskip("sys", extra="template") is sys


def test_every_transport_extra_the_config_names_is_a_known_surface():
    """A transport extra missing from SURFACES makes required_extras raise the
    moment that transport is enabled, so the pair is held at rest."""
    import config_loader

    named = config_loader.read(optional_deps._ROOT)["transports"]["extras"]
    assert named, "transports.extras names nothing -- zero items"
    assert set(named.values()) <= set(optional_deps.SURFACES)


def test_an_enabled_grpc_transport_owes_the_grpc_surface(monkeypatch):
    monkeypatch.delenv(optional_deps.ENV_VAR, raising=False)
    loaded = {
        "transports": {
            "enabled": ["rest", "grpc"],
            "extras": {"rest": "transport", "grpc": "grpc"},
        }
    }
    assert optional_deps.required_extras(loaded) == {"transport", "grpc"}
    loaded["transports"]["enabled"] = ["rest"]
    assert optional_deps.required_extras(loaded) == {"transport"}
