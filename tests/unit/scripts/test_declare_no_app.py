"""
title: Unit — scripts/jobs/declare_no_app.py settles a project whose composition root is gone
kind: tests
layer: n/a
summary: The pure half of the copier migration that keeps a project green when `copier update` brings `layers.app` to a project that had deleted its composition root. `settle` rewrites config/project.json as text, so every byte it does not mean to change stays: `layers.app` becomes null, each smoke marker is declared in `make_targets.empty_test_selections` and each run target added to `make_targets.effect_proof_skip`, an entry already there is kept as written, and the result parses to exactly the intended manifest or it raises. A second settle changes nothing. `runner_targets` reads the targets whose recipe runs scripts/run_app.py from the Makefile and `module_markers` the bare marks of a test module's `pytestmark`, so neither name is written into the job. `needs_settling` acts only when the declared path is absent and the pre-update manifest had no `layers.app`.
"""

import errno
import json
import os
import sys
from pathlib import Path
from typing import Any

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts" / "jobs"))

import atomic_write  # noqa: E402
import conflict_guard  # noqa: E402
import declare_no_app as dna  # noqa: E402
from exit_codes import ExitCode  # noqa: E402

pytestmark = pytest.mark.unit

# The shape copier renders: hand-formatted, inline arrays, a comment that
# names the keys without quoting them.
_TEXT = """{
  "_comment": "effect_proof_skip keeps a target out; empty_test_selections names a marker",
  "make_targets": {
    "gate_effects": ["local", "read"],
    "effect_proof_skip": {
      "new": "needs DEST"
    },
    "empty_test_selections": {},
    "gate_vars": ["PY"]
  },
  "layers": {
    "backend": {
      "language": "python",
      "path": "src/backend"
    },
    "app": {
      "language": "python",
      "path": "src/app",
      "module": "app"
    }
  }
}
"""


def _settled(text=_TEXT, markers=("smoke",), targets=("run",)):
    return dna.settle(text, list(markers), list(targets))


def test_settle_nulls_app_and_declares_both_consequences():
    out = json.loads(_settled())
    assert out["layers"]["app"] is None
    assert out["make_targets"]["empty_test_selections"] == {"smoke": dna.SMOKE_REASON}
    assert out["make_targets"]["effect_proof_skip"] == {
        "run": dna.RUN_REASON,
        "new": "needs DEST",
    }


def test_settle_changes_no_other_byte():
    expected = (
        _TEXT.replace(
            """"app": {
      "language": "python",
      "path": "src/app",
      "module": "app"
    }""",
            '"app": null',
        )
        .replace(
            '"effect_proof_skip": {\n',
            '"effect_proof_skip": {\n      "run": %s,\n' % json.dumps(dna.RUN_REASON),
        )
        .replace(
            '"empty_test_selections": {}',
            '"empty_test_selections": {\n      "smoke": %s\n    }'
            % json.dumps(dna.SMOKE_REASON),
        )
    )
    assert _settled() == expected


def test_settle_is_a_fixed_point():
    once = _settled()
    assert _settled(once) == once


@pytest.mark.parametrize(
    "text",
    [
        "[" * (dna.config_loader.JSON_MAX_DEPTH + 1)
        + "0"
        + "]" * (dna.config_loader.JSON_MAX_DEPTH + 1),
        _TEXT.replace('"_comment":', '"unrelated": {"app": {"x": "}"}}, "_comment":'),
    ],
)
def test_settle_decode_refusal_names_manifest_and_repair(text):
    with pytest.raises(dna.SettleError, match=r"config/project.json.*repair"):
        _settled(text)


def test_head_decode_refusal_names_manifest_and_repair(monkeypatch):
    replies = iter(
        [
            b"sha",
            b"config/project.json",
            (
                "[" * (dna.config_loader.JSON_MAX_DEPTH + 1)
                + "0"
                + "]" * (dna.config_loader.JSON_MAX_DEPTH + 1)
            ).encode(),
        ]
    )
    monkeypatch.setattr(dna, "_git", lambda *args: next(replies))
    with pytest.raises(dna.GitError, match=r"config/project.json.*repair"):
        dna.head_manifest("unused")


def test_an_entry_already_declared_is_kept_as_written():
    text = _TEXT.replace(
        '"empty_test_selections": {}', '"empty_test_selections": {"smoke": "mine"}'
    )
    out = json.loads(_settled(text))
    assert out["make_targets"]["empty_test_selections"] == {"smoke": "mine"}


def test_no_markers_and_no_targets_only_null_the_app():
    out = json.loads(_settled(markers=(), targets=()))
    assert out["layers"]["app"] is None
    assert out["make_targets"]["empty_test_selections"] == {}
    assert out["make_targets"]["effect_proof_skip"] == {"new": "needs DEST"}


@pytest.mark.parametrize(
    "text",
    [
        "not json",
        json.dumps({"layers": {"app": {"path": "src/app", "module": "app"}}}),
        _TEXT.replace('"empty_test_selections": {},', ""),
        # Two objects equal to layers.app: which one to null is a guess.
        _TEXT.replace(
            '"backend": {',
            '"x": {"app": {"language": "python", '
            '"path": "src/app", "module": "app"}},\n    "backend": {',
        ),
    ],
)
def test_settle_raises_rather_than_guess(text):
    with pytest.raises(dna.SettleError):
        _settled(text)


def test_an_edit_that_lands_in_the_wrong_object_is_refused():
    """The text edit finds a block by its key at the start of a line. Here the
    real `make_targets.empty_test_selections` shares a line with its parent,
    and another object's key of that name starts a line, so the edit lands
    there: only the parse-back comparison notices."""
    text = (
        _TEXT.replace('"empty_test_selections": {},\n', "")
        .replace(
            '"make_targets": {\n',
            '"make_targets": {"empty_test_selections": {},\n',
        )
        .replace(
            '  "layers": {\n',
            '  "elsewhere": {\n    "empty_test_selections": {}\n  },\n  "layers": {\n',
        )
    )
    assert json.loads(text)["make_targets"]["empty_test_selections"] == {}
    with pytest.raises(dna.SettleError, match="intended manifest"):
        _settled(text)


@pytest.mark.parametrize(
    "text, expected",
    [
        ("", []),
        (
            "run: check-python ## [local] Run it\n"
            "\tPYTHONPATH=$(PYTHONPATH) $(PY) scripts/run_app.py\n"
            "serve:\n\t$(PY) scripts/run_app.py --port 1\n"
            "test: ## [local] Tests\n\t$(PY) -m pytest\n"
            "# run_app.py named in a comment is not a recipe\n",
            ["run", "serve"],
        ),
        ("run:\n\n\t$(PY) scripts/run_app.py\n", ["run"]),
        ("run:\n# comment\n\t$(PY) scripts/run_app.py\n", ["run"]),
        (
            "run:\nifdef ENABLE\n\t$(PY) scripts/run_app.py\nelse\n\t@true\nendif\n",
            ["run"],
        ),
        ("run: ; $(PY) scripts/run_app.py\n", ["run"]),
        ("run serve: check-python\n\t$(PY) scripts/run_app.py\n", ["run", "serve"]),
        ("run serve: ; $(PY) scripts/run_app.py\n", ["run", "serve"]),
        ('run: ; printf "#"; $(PY) scripts/run_app.py\n', ["run"]),
        (
            "run: scripts/run_app.py # scripts/run_app.py\n"
            "\t@true\n"
            "VALUE := scripts/run_app.py\n"
            "test:\n\t@true\n"
            "unused: # comment; scripts/run_app.py\n"
            "other: ; # scripts/run_app.py\n",
            [],
        ),
        ("run bin/serve:\n\t$(PY) scripts/run_app.py\n", ["bin/serve", "run"]),
        ("$(RUNS):\n\t$(PY) scripts/run_app.py\n", ["$(RUNS)"]),
        ("run: first \\\n second; $(PY) scripts/run_app.py\n", ["run"]),
        ("run: first \\\n second\n\t$(PY) scripts/run_app.py\n", ["run"]),
        ("run: first \\\n second \\\n third; $(PY) scripts/run_app.py\n", ["run"]),
        ("run: first " + "\\" * 3 + "\n second; $(PY) scripts/run_app.py\n", ["run"]),
        ("X := a:b\n\t$(PY) scripts/run_app.py\n", []),
        ("X ::= y\n\t$(PY) scripts/run_app.py\n", []),
        ("run: first \\\\\nother:\n\t$(PY) scripts/run_app.py\n", ["other"]),
        ("run:\n\t# start it \\\n\t$(PY) scripts/run_app.py\n", ["run"]),
        ("run: ; # start it \\\n\t$(PY) scripts/run_app.py\n", ["run"]),
        ("run:\n\t$(PY) scripts/run_app.py " + chr(92), ["run"]),
        ("run: ; $(PY) scripts/run_app.py " + chr(92), ["run"]),
        ("$(SRCS:.c=.o):\n\t$(PY) scripts/run_app.py\n", ["$(SRCS:.c=.o)"]),
        ("${SRCS:.c=.o}:\n\t$(PY) scripts/run_app.py\n", ["${SRCS:.c=.o}"]),
        (
            "$(addprefix bin/,$(RUNS)): ; $(PY) scripts/run_app.py\n",
            ["$(addprefix bin/,$(RUNS))"],
        ),
        (
            "${addprefix bin/,${RUNS}}: ; $(PY) scripts/run_app.py\n",
            ["${addprefix bin/,${RUNS}}"],
        ),
        ("a b &:\n\t$(PY) scripts/run_app.py\n", ["a", "b"]),
        ("a b&: c ; $(PY) scripts/run_app.py\n", ["a", "b"]),
        ("run:\n$(info mode: x)\n\t$(PY) scripts/run_app.py\n", ["run"]),
        ("run:\n${info mode: ${MODE}}\n\t$(PY) scripts/run_app.py\n", ["run"]),
        ("run:\n$(info mode: $(MODE))\n\t$(PY) scripts/run_app.py\n", ["run"]),
    ],
)
def test_runner_targets_reads_logical_rule_heads(text, expected):
    assert dna.runner_targets(text) == expected


@pytest.mark.parametrize(
    "target", ["$(RUNS)", "${RUNS}", "bin/$(RUNS:.c=.o)", "$R", "bin/$R", "$$$R"]
)
def test_variable_runner_refusal_preserves_manifest_across_retries(
    tmp_path, monkeypatch, capsys, target
):
    (tmp_path / "config").mkdir()
    manifest = tmp_path / "config/project.json"
    manifest.write_text(_TEXT, encoding="utf-8")
    (tmp_path / "Makefile").write_text(
        "# app runners\n"
        + target
        + ":\n\t$(PY) scripts/run_app.py\nrun:\n\t$(PY) scripts/run_app.py\n",
        encoding="utf-8",
    )
    monkeypatch.setattr(dna, "head_manifest", lambda root: {})

    status = dna.main(["--root", str(tmp_path)])

    err = capsys.readouterr().err
    assert status == ExitCode.FAILED
    assert "Makefile:2: " + target in err
    assert "cannot be declared, name it by hand" in err
    assert "make_targets.effect_proof_skip" in err
    assert manifest.read_bytes() == _TEXT.encode("utf-8")
    assert dna.main(["--root", str(tmp_path)]) == ExitCode.FAILED
    assert manifest.read_bytes() == _TEXT.encode("utf-8")
    (tmp_path / "Makefile").write_text(
        "run:\n\t$(PY) scripts/run_app.py\n", encoding="utf-8"
    )
    assert dna.main(["--root", str(tmp_path)]) == ExitCode.OK
    written = manifest.read_bytes()
    assert (
        json.loads(written)["make_targets"]["effect_proof_skip"]["run"]
        == dna.RUN_REASON
    )
    assert dna.main(["--root", str(tmp_path)]) == ExitCode.OK
    assert manifest.read_bytes() == written


@pytest.mark.parametrize("target", ["run$$", "$$(RUNS)", "$${RUNS}", "bin/$$R"])
def test_escaped_dollar_runner_targets_are_literal(tmp_path, monkeypatch, target):
    (tmp_path / "config").mkdir()
    manifest = tmp_path / "config/project.json"
    manifest.write_text(_TEXT, encoding="utf-8")
    (tmp_path / "Makefile").write_text(
        target + ":\n\t$(PY) scripts/run_app.py\n", encoding="utf-8"
    )
    monkeypatch.setattr(dna, "head_manifest", lambda root: {})
    assert dna.main(["--root", str(tmp_path)]) == ExitCode.OK
    assert (
        target in json.loads(manifest.read_text())["make_targets"]["effect_proof_skip"]
    )


def test_module_markers_reads_bare_pytestmark():
    assert dna.module_markers("import pytest\npytestmark = pytest.mark.smoke\n") == [
        "smoke"
    ]
    listed = (
        "import pytest\npytestmark = [pytest.mark.smoke, pytest.mark.slow,\n"
        "    pytest.mark.skipif(True, reason='x')]\n"
    )
    assert dna.module_markers(listed) == ["slow", "smoke"]
    assert dna.module_markers("x = 1\n") == []


def test_needs_settling_only_for_an_introduced_and_absent_root(tmp_path):
    manifest = {"layers": {"app": {"path": "src/app", "module": "app"}}}
    before = {"layers": {}}
    root = str(tmp_path)
    assert dna.needs_settling(manifest, before, root)
    assert dna.needs_settling(manifest, None, root)
    # The project declared it itself: check_H judges, this job does not.
    assert not dna.needs_settling(manifest, manifest, root)
    assert not dna.needs_settling({"layers": {"app": None}}, before, root)
    assert not dna.needs_settling({"layers": {}}, before, root)
    (tmp_path / "src" / "app").mkdir(parents=True)
    assert not dna.needs_settling(manifest, before, root)


def test_external_output_preserved(escaped, monkeypatch):
    root, outside = escaped
    (root / "config").symlink_to(outside, target_is_directory=True)
    sentinel = outside / "project.json"
    before = json.dumps(
        {
            "layers": {"app": {"path": "src/app"}},
            "make_targets": {"empty_test_selections": {}, "effect_proof_skip": {}},
        }
    ).encode()
    sentinel.write_bytes(before)
    monkeypatch.setattr(dna, "head_manifest", lambda root: {})
    rc = dna.main(["--root", str(root)])
    assert sentinel.read_bytes() == before
    assert rc == ExitCode.USAGE


def test_internal_parent_link(tmp_path, monkeypatch):
    root = tmp_path / "project"
    real = root / "real"
    real.mkdir(parents=True)
    (root / "config").symlink_to(real, target_is_directory=True)
    manifest = real / "project.json"
    manifest.write_text(
        json.dumps(
            {
                "layers": {"app": {"path": "src/app"}},
                "make_targets": {"empty_test_selections": {}, "effect_proof_skip": {}},
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(dna, "head_manifest", lambda root: {})
    assert dna.main(["--root", str(root)]) == ExitCode.OK
    assert json.loads(manifest.read_text(encoding="utf-8"))["layers"]["app"] is None


@pytest.mark.parametrize(
    "finish", [None, "/opt/py 3/bin/python"], ids=["plain", "under-update"]
)
def test_a_manifest_that_cannot_be_written_is_reported_not_a_traceback(
    tmp_path, monkeypatch, capsys, finish
):
    """An OSError from the write is a report naming the file and the next step,
    never a traceback; under an update the next step is the finish command."""
    root = tmp_path / "project"
    (root / "config").mkdir(parents=True)
    manifest = root / "config" / "project.json"
    manifest.write_text(
        json.dumps(
            {
                "layers": {"app": {"path": "src/app"}},
                "make_targets": {"empty_test_selections": {}, "effect_proof_skip": {}},
            }
        ),
        encoding="utf-8",
    )
    before = manifest.read_bytes()
    monkeypatch.setattr(dna, "head_manifest", lambda root: {})

    def refuse_write(*_args, **_kwargs):
        raise PermissionError(13, "Permission denied", str(manifest))

    monkeypatch.setattr(dna.atomic_write, "write_atomic", refuse_write)
    flags = ["--finish-with", finish] if finish else []

    status = dna.main(["--root", str(root), *flags])

    err = capsys.readouterr().err
    assert status == ExitCode.FAILED
    assert "Traceback" not in err and "config/project.json" in err, err
    assert "Permission denied" in err, err
    assert manifest.read_bytes() == before
    if finish:
        assert conflict_guard.finish_rerun(finish) in err, err
    else:
        assert "run the job again" in err and "finish_update" not in err, err


_BRANCH = {
    "root": ("the root is not an existing directory", ExitCode.USAGE),
    "manifest": ("the manifest cannot be used", ExitCode.CONFIG),
    "conflict": ("the manifest cannot be used", ExitCode.USAGE),
    "git": ("git could not show the manifest", ExitCode.USAGE),
    "unsettlable": ("could not be edited", ExitCode.FAILED),
    "escape": ("manifest escapes its root", ExitCode.USAGE),
}


@pytest.mark.parametrize(
    "finish", [None, "/opt/py 3/bin/python"], ids=["plain", "under-update"]
)
@pytest.mark.parametrize(
    "case", ["root", "manifest", "conflict", "git", "unsettlable", "escape"]
)
def test_a_refusal_names_the_finish_command_under_an_update(
    tmp_path, monkeypatch, capsys, case, finish
):
    """Under an update the next step is the finish command, because copier
    stops at the first failed migration; elsewhere it is the job's own words."""
    root = tmp_path / "project"
    (root / "config").mkdir(parents=True)
    manifest = root / "config" / "project.json"
    text = {"manifest": "{not json", "conflict": _CONFLICTED}.get(case, "{}")
    manifest.write_text(text, encoding="utf-8")
    if case in ("unsettlable", "escape"):
        monkeypatch.setattr(dna, "head_manifest", lambda _root: {})
        # A manifest settle can change, so the escape case reaches confined_entry.
        manifest.write_text(
            json.dumps(
                {
                    "layers": {"app": {"path": "src/app"}},
                    "make_targets": {
                        "empty_test_selections": {},
                        "effect_proof_skip": {},
                    },
                }
            ),
            encoding="utf-8",
        )

        def refuse(*_args, **_kwargs):
            if case == "unsettlable":
                raise dna.SettleError("cannot edit")
            raise dna.PathEscape("escapes")

        monkeypatch.setattr(
            dna, "settle" if case == "unsettlable" else "confined_entry", refuse
        )
    if case == "git":

        def refuse(_root):
            raise dna.GitError("no repository")

        monkeypatch.setattr(dna, "head_manifest", refuse)
    target = root / "missing" if case == "root" else root
    flags = ["--finish-with", finish] if finish else []

    status = dna.main(["--root", str(target), *flags])

    err = capsys.readouterr().err
    # Each case must answer from its own branch, never through another one.
    words, code = _BRANCH[case]
    assert words in err, err
    assert status == code, (status, err)
    if finish:
        assert conflict_guard.finish_rerun(finish) in err, err
    else:
        assert "finish_update" not in err, err


# Spelled as repetitions: a literal marker line in this file would be read as a
# conflict by the leftover-marker scans.
_CONFLICTED = "{\n" + "<" * 7 + " a\nx\n" + "=" * 7 + "\ny\n" + ">" * 7 + " b\n}\n"


class _HalfWritten:
    """A file object that takes eight bytes and then fails, as a full disk does."""

    def __init__(self, fh):
        self._fh = fh

    def __enter__(self):
        return self

    def __exit__(self, *_exc):
        self._fh.close()
        return False

    def write(self, data):
        self._fh.write(data[:8])
        raise OSError(errno.ENOSPC, "No space left on device")


def _project_with_a_manifest_to_settle(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> tuple[Path, Path]:
    root = tmp_path / "project"
    (root / "config").mkdir(parents=True)
    manifest = root / "config" / "project.json"
    manifest.write_text(
        json.dumps(
            {
                "layers": {"app": {"path": "src/app"}},
                "make_targets": {"empty_test_selections": {}, "effect_proof_skip": {}},
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(dna, "head_manifest", lambda root: {})
    return root, manifest


def test_a_manifest_removed_after_reading_is_not_recreated(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
) -> None:
    root, manifest = _project_with_a_manifest_to_settle(tmp_path, monkeypatch)
    settle = dna.settle

    def disappear(*args: Any) -> Any:
        manifest.unlink()
        return settle(*args)

    monkeypatch.setattr(dna, "settle", disappear)
    assert dna.main(["--root", str(root)]) == ExitCode.FAILED
    assert "cannot be written" in capsys.readouterr().err
    assert list(manifest.parent.iterdir()) == []


def test_a_write_that_fails_midway_leaves_the_manifest_byte_for_byte(
    tmp_path, monkeypatch, capsys
):
    """The rerun the message promises is only safe if the failed write left the
    manifest parseable: the new text replaces the file in one rename, so eight
    bytes written and then a full disk change nothing in it."""
    root, manifest = _project_with_a_manifest_to_settle(tmp_path, monkeypatch)
    before = manifest.read_bytes()

    def half_open(path, mode="r", *args, **kwargs):
        stream = open(path, mode, *args, **kwargs)  # noqa: SIM115 -- the publisher enters and closes the returned stream
        return _HalfWritten(stream) if mode == "xb" else stream

    monkeypatch.setattr(atomic_write, "open", half_open, raising=False)

    status = dna.main(["--root", str(root)])

    err = capsys.readouterr().err
    assert status == ExitCode.FAILED
    assert "No space left on device" in err, err
    assert manifest.read_bytes() == before
    assert not [p for p in os.listdir(str(manifest.parent)) if p.endswith(".tmp")]
    monkeypatch.undo()
    monkeypatch.setattr(dna, "head_manifest", lambda root: {})
    assert dna.main(["--root", str(root)]) == ExitCode.OK
    assert json.loads(manifest.read_text(encoding="utf-8"))["layers"]["app"] is None


def test_the_write_keeps_the_manifests_mode(tmp_path, monkeypatch):
    root, manifest = _project_with_a_manifest_to_settle(tmp_path, monkeypatch)
    manifest.chmod(0o640)

    assert dna.main(["--root", str(root)]) == ExitCode.OK

    assert manifest.stat().st_mode & 0o777 == 0o640


def test_a_temporary_that_cannot_be_removed_is_named_beside_the_write_error(
    tmp_path, monkeypatch, capsys
):
    root, manifest = _project_with_a_manifest_to_settle(tmp_path, monkeypatch)
    before = manifest.read_bytes()

    def half_open(path, mode="r", *args, **kwargs):
        stream = open(path, mode, *args, **kwargs)  # noqa: SIM115 -- the publisher enters and closes the returned stream
        return _HalfWritten(stream) if mode == "xb" else stream

    monkeypatch.setattr(atomic_write, "open", half_open, raising=False)
    real_unlink = os.unlink

    def refuse(path, *args, **kwargs):
        if str(path).endswith(".tmp"):
            raise PermissionError(13, "Permission denied", str(path))
        return real_unlink(path, *args, **kwargs)

    monkeypatch.setattr(dna.os, "unlink", refuse)

    status = dna.main(["--root", str(root)])

    err = capsys.readouterr().err
    assert status == ExitCode.FAILED
    left = [p for p in os.listdir(str(manifest.parent)) if p.endswith(".tmp")]
    assert len(left) == 1, left
    assert err.index("No space left on device") < err.index(left[0]), err
    assert "could not be removed" in err, err
    assert manifest.read_bytes() == before


def _unlink_cleanup_case(monkeypatch, tmp_path, unlink_error):
    """Fail the write after the temporary exists, make os.path.exists answer
    False for it (a refused stat does), and make the removal raise
    *unlink_error*; returns the target and the error _write_atomic raises."""
    doc = tmp_path / "a.md"
    doc.write_bytes(b"old")

    def refuse(_src, _dst):
        raise OSError(28, "No space left on device")

    real_exists = os.path.exists
    real_unlink = os.unlink

    def blind(path):
        return False if str(path).endswith(".tmp") else real_exists(path)

    def unlink(path, *args, **kwargs):
        if str(path).endswith(".tmp"):
            raise unlink_error
        return real_unlink(path, *args, **kwargs)

    monkeypatch.setattr(dna.os, "replace", refuse)
    monkeypatch.setattr(dna.os.path, "exists", blind)
    monkeypatch.setattr(dna.os, "unlink", unlink)
    with pytest.raises(OSError) as caught:
        dna.atomic_write.write_atomic(str(doc), "new")
    return doc, caught.value


def test_a_temporary_whose_stat_is_refused_is_still_named(tmp_path, monkeypatch):
    """os.path.exists answers False when the stat itself is refused, so the
    cleanup must try the removal directly: the failed removal is named after
    the write's own error, which stays the cause."""
    doc, error = _unlink_cleanup_case(
        monkeypatch, tmp_path, PermissionError(13, "Permission denied", "x.tmp")
    )

    message = str(error)
    left = [p.name for p in tmp_path.iterdir() if p.name.endswith(".tmp")]
    assert len(left) == 1, left
    assert message.startswith("[Errno 28] No space left on device"), message
    assert left[0] in message and "could not be removed" in message, message
    assert error.__cause__.errno == 28
    assert doc.read_bytes() == b"old"


def test_a_temporary_already_gone_leaves_no_leftover_to_name(tmp_path, monkeypatch):
    """A removal that finds the temporary missing is a clean cleanup: the
    write's own error is raised unchanged."""
    _doc, error = _unlink_cleanup_case(
        monkeypatch, tmp_path, FileNotFoundError(2, "No such file", "x.tmp")
    )

    assert str(error) == "[Errno 28] No space left on device"
    assert "could not be removed" not in str(error)


def test_a_manifest_that_is_a_link_to_a_file_of_the_project_is_refused_not_written_through(
    tmp_path, monkeypatch
):
    root = tmp_path / "project"
    (root / "config").mkdir(parents=True)
    kept = root / "kept.json"
    kept.write_text(
        json.dumps(
            {
                "layers": {"app": {"path": "src/app"}},
                "make_targets": {"empty_test_selections": {}, "effect_proof_skip": {}},
            }
        ),
        encoding="utf-8",
    )
    before = kept.read_bytes()
    (root / "config" / "project.json").symlink_to("../kept.json")
    monkeypatch.setattr(dna, "head_manifest", lambda root: {})
    rc = dna.main(["--root", str(root)])
    assert kept.read_bytes() == before
    assert rc == ExitCode.USAGE


@pytest.mark.parametrize("extra", [0, 1])
def test_settle_nesting_boundary(extra):
    depth = dna.config_loader.JSON_MAX_DEPTH + extra - 1
    nested = "[" * depth + "0" + "]" * depth
    text = _TEXT.replace('"_comment":', '"nested":' + nested + ', "_comment":')
    if extra:
        with pytest.raises(
            dna.SettleError, match="config/project.json cannot be decoded"
        ):
            _settled(text)
    else:
        assert json.loads(_settled(text))["nested"] == json.loads(nested)


@pytest.mark.parametrize("extra", [0, 1])
def test_head_manifest_nesting_boundary(monkeypatch, extra):
    depth = dna.config_loader.JSON_MAX_DEPTH + extra - 1
    body = b'{"nested":' + b"[" * depth + b"0" + b"]" * depth + b"}"
    replies = iter([b"sha", b"config/project.json", body])
    monkeypatch.setattr(dna, "_git", lambda *args: next(replies))
    if extra:
        with pytest.raises(
            dna.GitError, match="HEAD:config/project.json is nested too deeply"
        ):
            dna.head_manifest("unused")
    else:
        assert dna.head_manifest("unused") == json.loads(body)
