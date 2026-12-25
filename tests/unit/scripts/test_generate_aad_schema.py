"""
title: Unit — generate_aad_schema --check (an unrun check is never green)
kind: tests
layer: n/a
summary: The AAD-schema drift guard never exits 0 for a schema it did not compare. A genuine breakage in the descriptor model is a failure naming its file; an absent pydantic or FastAPI, or an interpreter older than the project's floor, is a failure naming the extra to install when the manifest enables the REST transport, and the nothing-judged status when it does not; an installed package is never read as absent. Pins both in --check and write modes.
"""

import json
import sys
from contextlib import contextmanager
from pathlib import Path
from unittest.mock import Mock

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts" / "agent_surface"))

import generate_aad_schema as gas  # noqa: E402
from exit_codes import ExitCode  # noqa: E402

pytestmark = pytest.mark.unit


def test_failed_publication_preserves_previous_schema(tmp_path, monkeypatch):
    import builtins

    target = tmp_path / "schema.json"
    old = b'{"title": "previous"}\n'
    target.write_bytes(old)
    monkeypatch.setattr(gas, "_schema", lambda: {"title": "fresh"})
    real_open = builtins.open

    @contextmanager
    def failing_open(path, mode="r", *args, **kwargs):
        with real_open(path, mode, *args, **kwargs) as stream:
            if "w" in mode or "x" in mode:

                def partial_write(data):
                    stream.write(data[:1])
                    raise OSError("disk full")

                proxy = Mock(wraps=stream)
                proxy.write.side_effect = partial_write
                yield proxy
            else:
                yield stream

    monkeypatch.setattr(builtins, "open", failing_open)
    with pytest.raises(OSError, match="disk full"):
        gas.main(["--out", str(target)])
    assert target.read_bytes() == old
    assert list(tmp_path.iterdir()) == [target]


# The environment cannot run the check: nothing is known about the schema, so
# the check is not OK.
ENVIRONMENT = [
    ModuleNotFoundError("No module named 'pydantic'", name="pydantic"),
]

# The environment ran the check and the MODEL is broken. Every one of these means
# `make agent-surface-schema` would fail too — the committed contract is
# unverifiable and the gate must say so.
DEFECT = [
    TypeError("unhashable type"),
    AttributeError("'AadDescriptor' has no attribute 'model_json_schema'"),
    ValueError("invalid field default"),
    RuntimeError("pydantic core panicked"),
    KeyError("title"),
    # The project's own import graph failed (KEEL-IMPORTSKIP-1): none of these
    # is the declared optional module missing from the host.
    ImportError("cannot import name 'AadDescriptor' from 'aad'", name="aad"),
    ImportError("cannot import name 'BaseModel' from 'pydantic'", name="pydantic"),
    ModuleNotFoundError("No module named 'aad.router'", name="aad.router"),
    ModuleNotFoundError("No module named 'pydantic' (mentioned in text only)"),
    SyntaxError("invalid syntax", ("descriptor.py", 7, 1, "x =", 7, 4)),
]


def _raise(exc):
    def _boom():
        raise exc

    return _boom


def _ids(excs):
    return [type(e).__name__ for e in excs]


# --- MUST-FAIL: the check ran and found the model broken ---------------------


@pytest.mark.parametrize("exc", DEFECT, ids=_ids(DEFECT))
def test_check_fails_when_the_model_itself_is_broken(monkeypatch, capsys, exc):
    monkeypatch.setattr(gas, "_schema", _raise(exc))
    rc = gas.main(["--check"])
    err = capsys.readouterr().err
    assert rc != 0, "a broken descriptor model reported success"
    assert type(exc).__name__ in err, err


@pytest.mark.parametrize("exc", DEFECT, ids=_ids(DEFECT))
def test_write_mode_fails_when_the_model_is_broken(monkeypatch, tmp_path, exc):
    """Write mode already failed on everything; it must keep doing so."""
    monkeypatch.setattr(gas, "_schema", _raise(exc))
    assert gas.main(["--out", str(tmp_path / "s.json")]) != 0


# --- MUST-SKIP: the environment cannot run the check at all ------------------


@pytest.mark.parametrize("exc", ENVIRONMENT, ids=_ids(ENVIRONMENT))
def test_check_is_not_ok_when_a_served_transport_lacks_its_dependency(
    monkeypatch, capsys, exc
):
    """A check that could not run is not a check that passed: with the REST
    transport enabled in config/project.json the absent package is a failure
    that names the extra to install, never exit 0."""
    monkeypatch.setitem(sys.modules, exc.name, None)
    monkeypatch.setattr(gas, "_schema", _raise(exc))
    rc = gas.main(["--check"])
    err = capsys.readouterr().err
    assert rc is ExitCode.FAILED, err
    assert "transport" in err and "skip" not in err.lower(), err


@pytest.mark.parametrize("exc", ENVIRONMENT, ids=_ids(ENVIRONMENT))
def test_check_judges_nothing_when_the_transport_is_not_served(
    monkeypatch, capsys, exc
):
    import optional_import

    monkeypatch.setitem(sys.modules, exc.name, None)
    monkeypatch.setattr(optional_import, "enabled_extra", lambda root, transport: None)
    monkeypatch.setattr(gas, "_schema", _raise(exc))
    rc = gas.main(["--check"])
    err = capsys.readouterr().err
    assert rc is ExitCode.NOTHING_JUDGED, err
    assert "transports.enabled" in err, err


def test_an_installed_package_is_never_read_as_absent(monkeypatch, capsys):
    exc = ModuleNotFoundError("No module named 'pydantic'", name="pydantic")
    monkeypatch.setattr(gas, "_schema", _raise(exc))
    monkeypatch.setitem(sys.modules, "pydantic", sys.modules["sys"])
    rc = gas.main(["--check"])
    err = capsys.readouterr().err
    assert rc is ExitCode.FAILED and "raised at" in err, err


@pytest.mark.parametrize("exc", ENVIRONMENT, ids=_ids(ENVIRONMENT))
def test_write_mode_still_fails_when_deps_are_absent(monkeypatch, tmp_path, exc):
    """Skipping is a --check affordance only: `make agent-surface-schema` must
    never silently write nothing."""
    monkeypatch.setattr(gas, "_schema", _raise(exc))
    assert gas.main(["--out", str(tmp_path / "s.json")]) != 0


@pytest.mark.parametrize("floor", [(3, 11), (3, 12)])
def test_a_syntax_error_below_the_floor_is_not_ok_either(
    tmp_path, monkeypatch, capsys, floor
):
    """The old pre-commit python3 cannot parse the adapter, so nothing is known
    about the schema: the line names the interpreter and the floor and the
    status is not 0. A supported interpreter that cannot parse names the file."""
    import optional_import

    (tmp_path / "config").mkdir()
    (tmp_path / "config/project.json").write_text(
        json.dumps(
            {
                "layers": {"backend": {"python": ">=%d.%d" % floor}},
                "transports": {"enabled": ["rest"], "extras": {"rest": "transport"}},
            }
        )
    )
    (tmp_path / "pyproject.toml").write_text(
        '[project]\nrequires-python = ">=%d.%d"\n' % floor, encoding="utf-8"
    )
    monkeypatch.setattr(gas, "_ROOT", str(tmp_path))
    exc = SyntaxError("invalid syntax", ("descriptor.py", 7, 1, "x =", 7, 4))
    monkeypatch.setattr(gas, "_schema", _raise(exc))
    monkeypatch.setattr(optional_import, "_interpreter", lambda: (3, 6))
    assert gas.main(["--check"]) is ExitCode.FAILED
    err = capsys.readouterr().err
    assert "3.6" in err and "%d.%d" % floor in err, err
    monkeypatch.setattr(optional_import, "_interpreter", lambda: floor)
    assert gas.main(["--check"]) is ExitCode.FAILED
    assert "descriptor.py:7" in capsys.readouterr().err


# --- the happy paths stay exactly as they were -------------------------------


def test_check_reports_a_stale_committed_schema(monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(gas, "_schema", lambda: {"title": "fresh"})
    monkeypatch.setattr(gas, "_ROOT", str(tmp_path))
    (tmp_path / "s.json").write_text("stale\n", encoding="utf-8")
    assert gas.main(["--check", "--out", "s.json"]) == 1
    assert "stale" in capsys.readouterr().err


def test_check_passes_on_a_fresh_committed_schema(monkeypatch, tmp_path):
    monkeypatch.setattr(gas, "_schema", lambda: {"title": "fresh"})
    monkeypatch.setattr(gas, "_ROOT", str(tmp_path))
    gas.main(["--out", "s.json"])
    assert gas.main(["--check", "--out", "s.json"]) == 0


@pytest.mark.parametrize("spelling", ["link/s.json", "../outside/s.json"])
def test_external_output_preserved(tmp_path, monkeypatch, spelling):
    root = tmp_path / "root"
    root.mkdir()
    outside = tmp_path / "outside"
    outside.mkdir()
    sentinel = outside / "s.json"
    sentinel.write_text("sentinel")
    (root / "link").symlink_to(outside, target_is_directory=True)
    monkeypatch.setattr(gas, "_ROOT", str(root))
    monkeypatch.setattr(gas, "_schema", lambda: {"title": "fresh"})
    code = gas.main(["--out", spelling])
    assert sentinel.read_text() == "sentinel"
    assert code == 2


def test_explicit_absolute_output_is_allowed(tmp_path, monkeypatch):
    monkeypatch.setattr(gas, "_ROOT", str(tmp_path / "root"))
    monkeypatch.setattr(gas, "_schema", lambda: {"title": "fresh"})
    out = tmp_path / "operator/s.json"
    assert gas.main(["--out", str(out)]) == 0
    assert out.is_file()


def test_internal_parent_link_and_missing_target(tmp_path, monkeypatch):
    (tmp_path / "actual").mkdir()
    (tmp_path / "link").symlink_to("actual", target_is_directory=True)
    monkeypatch.setattr(gas, "_ROOT", str(tmp_path))
    monkeypatch.setattr(gas, "_schema", lambda: {"title": "fresh"})
    assert gas.main(["--out", "link/new/s.json"]) == 0
    assert (tmp_path / "actual/new/s.json").is_file()


def test_an_output_that_is_a_link_to_a_file_of_the_project_is_refused_not_written_through(
    tmp_path, monkeypatch
):
    kept = tmp_path / "kept.json"
    kept.write_bytes(b"a file of the project that a link names")
    (tmp_path / "s.json").symlink_to("kept.json")
    monkeypatch.setattr(gas, "_ROOT", str(tmp_path))
    monkeypatch.setattr(gas, "_schema", lambda: {"title": "fresh"})
    code = gas.main(["--out", "s.json"])
    assert kept.read_bytes() == b"a file of the project that a link names"
    assert code == 2


def test_default_output_comes_from_config(tmp_path, monkeypatch):
    monkeypatch.setattr(gas, "_ROOT", str(tmp_path))
    monkeypatch.setattr(gas, "_schema", lambda: {"title": "configured"})
    (tmp_path / "config").mkdir()
    (tmp_path / "config/project.json").write_text(
        json.dumps({"agent_surface": {"schema": "custom/schema.json"}}),
        encoding="utf-8",
    )
    assert gas.main([]) == ExitCode.OK
    target = tmp_path / "custom/schema.json"
    assert json.loads(target.read_text("utf-8"))["title"] == "configured"
    before = target.stat().st_mtime_ns
    assert gas.main([]) == ExitCode.OK
    assert target.stat().st_mtime_ns == before


def test_an_older_manifest_keeps_the_schema_default(tmp_path, monkeypatch):
    monkeypatch.setattr(gas, "_ROOT", str(tmp_path))
    monkeypatch.setattr(gas, "_schema", lambda: {"title": "default"})
    (tmp_path / "config").mkdir()
    (tmp_path / "config/project.json").write_text("{}", encoding="utf-8")
    assert gas.main([]) == ExitCode.OK
    assert (tmp_path / "config/agent_surface/aad-v1.0.schema.json").is_file()
