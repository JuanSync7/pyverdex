"""
title: Unit — export_openapi --check (an unrun check is never green)
kind: tests
layer: n/a
summary: The OpenAPI drift guard never exits 0 for a contract it did not compare. A genuine breakage in the app (a duplicate operation id, a bad response_model, a NameError or an ImportError in the import graph) is a failure naming its file. A FastAPI or pydantic that is absent, or an interpreter older than the project's floor, is a failure naming the extra to install when the manifest enables the REST transport, and the nothing-judged status when it does not; a package that is installed is never read as absent. Pins both in --check and write modes, mirroring tests/unit/scripts/test_generate_aad_schema.py.
"""

import json
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "api" / "rest_fastapi"))
sys.path.insert(0, str(_ROOT / "scripts"))

import export_openapi as eo  # noqa: E402
import optional_import  # noqa: E402
from exit_codes import ExitCode  # noqa: E402

pytestmark = pytest.mark.unit

# The environment cannot run the check: nothing is known about the contract, so
# the check is not OK (a skip recorded as a pass is the class under test).
ENVIRONMENT = [
    ModuleNotFoundError("No module named 'fastapi'", name="fastapi"),
    ModuleNotFoundError("No module named 'pydantic'", name="pydantic"),
]

# The environment ran the check and the APP is broken. Every one of these means
# `make check-openapi` would fail too — the committed contract is unverifiable and
# the gate must say so rather than launder it into a green run.
DEFECT = [
    TypeError("unhashable type"),
    AttributeError("'FastAPI' object has no attribute 'openapi'"),
    ValueError("Duplicate Operation ID read_thing for function read_thing"),
    RuntimeError("route registration failed"),
    KeyError("paths"),
    NameError("name 'Thing' is not defined"),
    # The project's own import graph failed: the check ran, found the app
    # broken, and must say so (KEEL-IMPORTSKIP-1). None of these is a declared
    # optional module missing from the host.
    ImportError("cannot import name 'project_identity' from 'backend'", name="backend"),
    ImportError("cannot import name 'FastAPI' from 'fastapi'", name="fastapi"),
    ModuleNotFoundError("No module named 'backend.shared'", name="backend.shared"),
    ModuleNotFoundError("No module named 'fastapi.nothing'", name="fastapi.nothing"),
    ModuleNotFoundError("No module named 'fastapi' (mentioned in text only)"),
    SyntaxError("invalid syntax", ("app.py", 12, 1, "x =", 12, 4)),
]


def _raise(exc):
    def _boom():
        raise exc

    return _boom


def _ids(excs):
    return [type(e).__name__ for e in excs]


# --- MUST-FAIL: the check ran and found the app broken ------------------------


@pytest.mark.parametrize("exc", DEFECT, ids=_ids(DEFECT))
def test_check_fails_when_the_app_itself_is_broken(monkeypatch, capsys, exc):
    """The defect this file exists for: `--check` returned 0 for every one of
    these, inside `make verify`, in keel and in every project generated from it."""
    monkeypatch.setattr(eo, "_spec", _raise(exc))
    rc = eo.main(["--check"])
    err = capsys.readouterr().err
    assert rc != 0, "a broken app reported a passing OpenAPI check"
    assert type(exc).__name__ in err, err


@pytest.mark.parametrize("exc", DEFECT, ids=_ids(DEFECT))
def test_write_mode_fails_when_the_app_is_broken(monkeypatch, tmp_path, exc):
    """Write mode already failed on everything; it must keep doing so."""
    monkeypatch.setattr(eo, "_spec", _raise(exc))
    assert eo.main(["--out", str(tmp_path / "openapi.json")]) != 0


# --- MUST-SKIP: the environment cannot run the check at all -------------------


@pytest.mark.parametrize("exc", ENVIRONMENT, ids=_ids(ENVIRONMENT))
def test_check_is_not_ok_when_a_served_transport_lacks_its_dependency(
    monkeypatch, capsys, exc
):
    """A check that could not run is not a check that passed: with the REST
    transport enabled in config/project.json the absent package is a failure
    that names the extra to install, never exit 0 (a skip recorded as green)."""
    monkeypatch.setitem(sys.modules, exc.name, None)
    monkeypatch.setattr(eo, "_spec", _raise(exc))
    rc = eo.main(["--check"])
    err = capsys.readouterr().err
    assert rc is ExitCode.FAILED, err
    assert "transport" in err and "skip" not in err.lower(), err


@pytest.mark.parametrize("exc", ENVIRONMENT, ids=_ids(ENVIRONMENT))
def test_check_judges_nothing_when_the_transport_is_not_served(
    monkeypatch, capsys, exc
):
    """With REST not enabled the gate should never have reached this check; it
    says so with the status for 'nothing was judged', not 0."""
    monkeypatch.setitem(sys.modules, exc.name, None)
    monkeypatch.setattr(optional_import, "enabled_extra", lambda root, transport: None)
    monkeypatch.setattr(eo, "_spec", _raise(exc))
    rc = eo.main(["--check"])
    err = capsys.readouterr().err
    assert rc is ExitCode.NOTHING_JUDGED, err
    assert "transports.enabled" in err, err


def test_an_installed_package_is_never_read_as_absent(monkeypatch, capsys):
    """fastapi is importable here; a ModuleNotFoundError that merely names it
    (a shadowing module, a package whose __init__ raises it) is the project's
    failure with its file, not an environment gap."""
    exc = ModuleNotFoundError("No module named 'fastapi'", name="fastapi")
    monkeypatch.setattr(eo, "_spec", _raise(exc))
    monkeypatch.setitem(sys.modules, "fastapi", sys.modules["sys"])
    rc = eo.main(["--check"])
    err = capsys.readouterr().err
    assert rc is ExitCode.FAILED and "raised at" in err, err


@pytest.mark.parametrize("floor", [(3, 11), (3, 12)])
def test_a_syntax_error_below_the_floor_is_not_ok_either(
    tmp_path, monkeypatch, capsys, floor
):
    """The old pre-commit python3 cannot parse the app, so nothing is known
    about the contract: the line names the interpreter and the floor, and the
    status is not 0. A supported interpreter that cannot parse names the file."""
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
    monkeypatch.setattr(eo, "_ROOT", str(tmp_path))
    exc = SyntaxError("invalid syntax", ("app.py", 12, 1, "x =", 12, 4))
    monkeypatch.setattr(eo, "_spec", _raise(exc))
    monkeypatch.setattr(optional_import, "_interpreter", lambda: (3, 6))
    assert eo.main(["--check"]) is ExitCode.FAILED
    err = capsys.readouterr().err
    assert "3.6" in err and "%d.%d" % floor in err, err
    monkeypatch.setattr(optional_import, "_interpreter", lambda: floor)
    assert eo.main(["--check"]) is ExitCode.FAILED
    assert "app.py:12" in capsys.readouterr().err


def test_the_failure_names_the_file_the_import_failed_in(monkeypatch, capsys):
    """An import failure inside the project names the file, so the fix starts
    there instead of at the skip line."""
    try:
        exec(compile("import not_a_real_module_for_the_test", "backend_x.py", "exec"))
    except ModuleNotFoundError as exc:
        err = exc
    monkeypatch.setattr(eo, "_spec", _raise(err))
    assert eo.main(["--check"]) != 0
    assert "not_a_real_module_for_the_test" in capsys.readouterr().err


@pytest.mark.parametrize("exc", ENVIRONMENT, ids=_ids(ENVIRONMENT))
def test_write_mode_still_fails_when_deps_are_absent(monkeypatch, tmp_path, exc):
    """Skipping is a --check affordance only: `make check-openapi` writing
    nothing and reporting success would be the same defect one target over."""
    monkeypatch.setattr(eo, "_spec", _raise(exc))
    assert eo.main(["--out", str(tmp_path / "openapi.json")]) != 0


def test_publication_is_atomic_and_a_fixed_point(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from scripts import atomic_write

    target = tmp_path / "openapi.json"
    target.write_text("previous contract\n", encoding="utf-8")
    monkeypatch.setattr(eo, "_spec", lambda: {"paths": {}})
    replace = atomic_write.os.replace
    seen: list[str] = []

    def publish(source: str, destination: str) -> None:
        assert target.read_text("utf-8") == "previous contract\n"
        assert Path(source).read_text("utf-8") == '{\n  "paths": {}\n}\n'
        seen.append(destination)
        replace(source, destination)

    monkeypatch.setattr(atomic_write.os, "replace", publish)
    args = ["--out", str(target)]
    assert eo.main(args) == ExitCode.OK
    assert seen == [str(target)]
    first = target.stat()
    assert eo.main(args) == ExitCode.OK
    assert target.stat().st_ino == first.st_ino
    assert target.stat().st_mtime_ns == first.st_mtime_ns


def test_failed_publication_preserves_the_previous_contract(
    monkeypatch: pytest.MonkeyPatch, tmp_path: Path
) -> None:
    from scripts import atomic_write

    target = tmp_path / "openapi.json"
    target.write_bytes(b"previous contract\n")
    monkeypatch.setattr(eo, "_spec", lambda: {"paths": {}})

    def cannot_flush(fd: int) -> None:
        raise OSError("cannot flush output")

    monkeypatch.setattr(atomic_write.os, "fsync", cannot_flush)
    with pytest.raises(OSError, match="cannot flush output"):
        eo.main(["--out", str(target)])
    assert target.read_bytes() == b"previous contract\n"
    assert list(tmp_path.iterdir()) == [target]
