"""
title: Unit — trace requirement schema depth
kind: tests
layer: n/a
summary: The matrix schema reader enforces the shared depth limit; matrix publication leaves fixed temporary siblings untouched and reaches a fixed point.
"""

import json
import os
from dataclasses import replace
from pathlib import Path

import config_loader
import pytest
import trace_requirements
import traceability
from exit_codes import ExitCode

pytestmark = pytest.mark.unit


def test_a_fixed_temp_symlink_does_not_refuse_the_run(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = Path(__file__).resolve().parents[3]
    policy = replace(
        traceability.load_policy(
            json.loads((root / "config/project.json").read_text())
        ),
        matrix_path="matrix.json",
    )
    bounds = trace_requirements._read_bounds(str(root), policy)
    target = tmp_path / "matrix.json"
    sibling = target.with_name(target.name + ".tmp")
    unrelated = tmp_path / "unrelated"
    unrelated.write_text("unrelated contents\n", encoding="utf-8")
    sibling.symlink_to("unrelated")
    monkeypatch.setattr(trace_requirements, "_load_policy", lambda _root: policy)
    monkeypatch.setattr(trace_requirements, "_read_bounds", lambda *_args: bounds)
    monkeypatch.setattr(
        trace_requirements.git_tree,
        "is_ignored",
        lambda _root, rel: rel == policy.matrix_path,
    )
    monkeypatch.setattr(
        trace_requirements.pytest_markers,
        "collection_rule_from_ini",
        lambda *_args: None,
    )

    def unreadable_specs(*_args: object) -> None:
        raise traceability.TraceError("spec input cannot be read")

    monkeypatch.setattr(traceability, "trace_tree", unreadable_specs)

    assert trace_requirements.main(["--root", str(tmp_path)]) == ExitCode.USAGE
    assert json.loads(target.read_text())["state"] == "refused"
    assert sibling.is_symlink()
    assert unrelated.read_text(encoding="utf-8") == "unrelated contents\n"


@pytest.mark.skipif(os.geteuid() == 0, reason="root can read a mode-0200 file")
def test_a_red_run_replaces_an_unreadable_green_matrix(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    root = Path(__file__).resolve().parents[3]
    policy = replace(
        traceability.load_policy(
            json.loads((root / "config/project.json").read_text())
        ),
        matrix_path="matrix.json",
    )
    bounds = trace_requirements._read_bounds(str(root), policy)
    monkeypatch.setattr(trace_requirements, "_load_policy", lambda _root: policy)
    monkeypatch.setattr(trace_requirements, "_read_bounds", lambda *_args: bounds)
    monkeypatch.setattr(trace_requirements.git_tree, "is_ignored", lambda *_args: True)
    monkeypatch.setattr(
        trace_requirements.pytest_markers,
        "collection_rule_from_ini",
        lambda *_args: None,
    )

    def unreadable_specs(*_args: object) -> None:
        raise traceability.TraceError("spec input cannot be read")

    monkeypatch.setattr(traceability, "trace_tree", unreadable_specs)
    target = tmp_path / "matrix.json"
    target.write_text('{"state":"traced","result":"pass"}\n', encoding="utf-8")
    target.chmod(0o200)
    try:
        assert trace_requirements.main(["--root", str(tmp_path)]) == ExitCode.USAGE
        assert target.stat().st_mode & 0o7777 == 0o200
    finally:
        target.chmod(0o600)
    assert json.loads(target.read_text())["state"] == "refused"


@pytest.mark.parametrize("linked", [False, True])
def test_publication_leaves_a_fixed_temp_sibling_untouched(
    tmp_path: Path, *, linked: bool
) -> None:
    target = tmp_path / "matrix.json"
    sibling = tmp_path / "matrix.json.tmp"
    unrelated = tmp_path / "unrelated"
    unrelated.write_text("unrelated contents\n", encoding="utf-8")
    if linked:
        sibling.symlink_to(unrelated)
    else:
        sibling.write_text("unrelated contents\n", encoding="utf-8")
    text = '{"result":"incomplete","detail":"☃"}\n'

    trace_requirements._write(str(tmp_path), target.name, text)

    assert sibling.read_text(encoding="utf-8") == "unrelated contents\n"
    assert unrelated.read_text(encoding="utf-8") == "unrelated contents\n"
    assert sibling.is_symlink() is linked
    assert target.read_bytes() == text.encode("utf-8")
    before = target.stat()
    trace_requirements._write(str(tmp_path), target.name, text)
    after = target.stat()
    assert (after.st_ino, after.st_mtime_ns) == (before.st_ino, before.st_mtime_ns)
    assert set(tmp_path.iterdir()) == {target, sibling, unrelated}


@pytest.mark.parametrize("extra", [0, 1])
def test_trace_schema_json_depth_boundary(tmp_path, extra):
    root = Path(__file__).resolve().parents[3]
    manifest = json.loads((root / "config/project.json").read_text())
    policy = traceability.load_policy(manifest)
    schema = json.loads((root / policy.matrix_schema).read_text())
    pad = 0
    for _ in range(config_loader.JSON_MAX_DEPTH - 1 + extra):
        pad = [pad]
    schema["pad"] = pad
    path = tmp_path / policy.matrix_schema
    path.parent.mkdir(parents=True)
    path.write_text(json.dumps(schema))
    if extra:
        with pytest.raises(traceability.TraceError) as caught:
            trace_requirements._read_bounds(str(tmp_path), policy)
        assert (
            str(caught.value)
            == "config/project.json `traceability.matrix_schema` %r cannot be read (RecursionError)"
            % policy.matrix_schema
        )
    else:
        assert trace_requirements._read_bounds(
            str(tmp_path), policy
        ) == traceability.read_bounds(schema)
