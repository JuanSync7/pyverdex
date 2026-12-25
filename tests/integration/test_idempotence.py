"""
title: Integration — the writers that claim a fixed point reach one
kind: tests
layer: n/a
summary: Runs every doer whose header claims `rerun: fixed-point` with this file as its `rerun_proof:` a SECOND time and asserts the second run changed nothing — the behavioural half of check_V, which can only prove that the claim was made. The worklist is derived from the headers themselves, so a new writer that names this file as its proof and adds no case here fails: a proof that silently covers nothing is the exact defect the declaration was introduced to prevent.
"""

from __future__ import annotations

import ast
import json
import os
import shutil
import signal
import subprocess
import sys
import types
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))

import check_structure as cs  # noqa: E402
import config_loader  # noqa: E402
import pytest_markers  # noqa: E402
from child_env import build_child_env  # noqa: E402

from child_read import read_child  # noqa: E402

# This file, as a `rerun_proof:` names it.
_THIS_PROOF = "test:tests/integration/test_idempotence.py"
_HEADER = cs._module_header_policy(
    config_loader.read(str(_ROOT), "config/project.json")
)[0]


# --- the worklist, derived from the declarations --------------------------------


def _modules_proved_here() -> set[str]:
    """Every module whose header points its fixed-point claim at THIS file."""
    claimed = set()
    for wroot in cs.WRITER_ROOTS:
        base = _ROOT / wroot
        if not base.is_dir():
            continue
        # The gate's own walk: the fixed IGNORE_DIRS names by relative path (a
        # checkout under a directory named `venv` or `build` hides no writer)
        # and the trees the checkout declares left out.
        paths = [
            Path(dirpath) / name
            for dirpath, _dirnames, filenames in cs.walk(str(base))
            for name in filenames
            if name.endswith(".py")
        ]
        for path in paths:
            try:
                doc = ast.get_docstring(ast.parse(path.read_text(encoding="utf-8-sig")))
            except (OSError, SyntaxError, ValueError):  # noqa: DROP001 -- a file that does not read or parse has no header to judge
                continue
            if not doc:
                continue
            meta = cs._module_meta(doc, _HEADER)
            if meta.get("rerun_proof") == _THIS_PROOF:
                claimed.add(path.relative_to(_ROOT).as_posix())
    return claimed


def _covered_here() -> set[str]:
    """Every module a case below actually re-runs, read from this file's own
    `@covers` marks so the two lists cannot drift apart silently."""
    tree = ast.parse(Path(__file__).read_text(encoding="utf-8"))
    rule = pytest_markers.collection_rule_from_ini(str(_ROOT), "tests")
    # A true literal condition disables every run just as skip does. Keep
    # dynamic conditions undecided, as the shared marker reader does.
    for call in ast.walk(tree):
        if (
            isinstance(call, ast.Call)
            and isinstance(call.func, ast.Attribute)
            and pytest_markers.is_marker(call.func, "skipif")
        ):
            conditions = call.args + [
                keyword.value for keyword in call.keywords if keyword.arg == "condition"
            ]
            if any(
                isinstance(value, ast.Constant)
                and not isinstance(value.value, str)
                and value.value
                for value in conditions
            ):
                call.func.attr = "skip"
    nonrunning = pytest_markers.nonrunning_tests(tree, rule)
    proofs: dict[int, ast.FunctionDef | ast.AsyncFunctionDef] = {}
    # A virtual marker lets the shared collection reader retain each source
    # definition's identity, including definitions shadowed by later statements.
    for node in ast.walk(tree):
        if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
            marker = ast.parse("pytest.mark.covers()", mode="eval").body
            assert isinstance(marker, ast.Call)
            node.decorator_list.append(marker)
            proofs[id(marker)] = node
    collected = pytest_markers.marked_tests(tree, "covers", rule)
    skip_names = {"pytest.skip"}
    for imported in ast.walk(tree):
        if isinstance(imported, ast.Import):
            skip_names.update(
                (alias.asname or alias.name) + ".skip"
                for alias in imported.names
                if alias.name == "pytest"
            )
        elif isinstance(imported, ast.ImportFrom) and imported.module == "pytest":
            skip_names.update(
                alias.asname or alias.name
                for alias in imported.names
                if alias.name == "skip"
            )
    covered = set()
    for identity, node in proofs.items():
        if not set(collected.get(identity, [])) - nonrunning:
            continue
        if any(
            isinstance(stmt, ast.Expr)
            and isinstance(stmt.value, ast.Call)
            and ast.unparse(stmt.value.func) in skip_names
            for stmt in node.body
        ):
            continue
        doc = ast.get_docstring(node) or ""
        for line in doc.splitlines():
            if line.strip().startswith("@covers "):
                covered.add(line.strip()[len("@covers ") :].strip())
    return covered


def test_every_writer_that_names_this_file_as_its_proof_is_actually_run():
    """The anti-silent-green guard. check_V proves a `rerun_proof:` RESOLVES; only
    this proves the file it resolves to does any work for that module."""
    claimed, covered = _modules_proved_here(), _covered_here()
    assert claimed, (
        "no module names this file as its proof -- has the key been renamed?"
    )
    assert claimed <= covered, (
        "these modules claim `rerun: fixed-point` with this file as the proof, and "
        "nothing here re-runs them: %s" % sorted(claimed - covered)
    )


def test_no_case_here_covers_a_module_that_stopped_claiming_it():
    """The reverse drift: a case kept running a module whose header moved on.

    Judged only over modules that are still PRESENT. This file ships into every
    generated project, and copier prunes the showcase's renderers when the
    showcase is declined — so downstream a case here legitimately covers a module
    that no longer exists, and the case says so by skipping. An absent module is
    not drift; a present one that stopped claiming this proof is.
    """
    claimed, covered = _modules_proved_here(), _covered_here()
    present = {path for path in covered if (_ROOT / path).is_file()}
    assert present <= claimed, (
        "these cases re-run a module that no longer names this file as its proof: %s"
        % sorted(present - claimed)
    )


def _require(script: str) -> None:
    """Skip, out loud, when *script* was pruned from this project.

    Not a silent pass: a declined showcase takes its renderers with it, and a
    suite that quietly reported success over nothing would be the silent-green
    class this whole file exists to close.
    """
    if not (_ROOT / script).is_file():
        pytest.skip(
            "%s is not in this project (an optional surface was declined)" % script
        )


# --- a corpus to render from, built once ----------------------------------------


@pytest.fixture(scope="module")
def rendered_root(tmp_path_factory) -> Path:
    """A minimal repo root the read-model writers can render from: this repo's
    real `config/project.json` plus a corpus built from this repo's real tree.
    Built ONCE and never written to by the cases, so each case's two runs differ
    in nothing but the fact that one came second."""
    root = tmp_path_factory.mktemp("rendered_root")
    (root / "config").mkdir()
    shutil.copy2(_ROOT / "config" / "project.json", root / "config" / "project.json")
    (root / "wiki").mkdir()
    corpus = root / "wiki" / "corpus.json"
    _run(
        "scripts/jobs/build_corpus.py",
        "--root",
        str(_ROOT),
        "--out",
        str(corpus),
        env={"PYTHONHASHSEED": "0"},
    )
    _run(
        "scripts/jobs/link_corpus.py",
        "--corpus",
        str(corpus),
        env={"PYTHONHASHSEED": "0"},
    )
    assert json.loads(corpus.read_text(encoding="utf-8"))["nodes"], "empty corpus"
    return root


def _run(script: str, *args: str, env: dict[str, str] | None = None) -> str:
    """Run one of this repo's scripts with the test interpreter; fail loudly.

    A separate PROCESS on purpose, not an import: string-hash order is fixed per
    process, so two in-process runs share it and cannot see a set-iteration
    dependency. `env` overlays the inherited environment (PYTHONHASHSEED below).
    """
    proc = subprocess.run(
        [sys.executable, str(_ROOT / script), *args],
        capture_output=True,
        text=True,
        cwd=str(_ROOT),
        timeout=600,
        env={**os.environ, **(env or {})},
    )
    assert proc.returncode == 0, "%s failed: %s%s" % (script, proc.stdout, proc.stderr)
    return proc.stdout


def _snapshot(path: Path) -> dict[str, bytes]:
    """Every file under *path*, by relative path -> bytes."""
    return {
        p.relative_to(path).as_posix(): p.read_bytes()
        for p in sorted(path.rglob("*"))
        if p.is_file()
    }


def _assert_second_run_changes_nothing(out: Path, run) -> None:
    run()
    first = _snapshot(out)
    assert first, "the first run wrote nothing -- this proves nothing about the second"
    run()
    second = _snapshot(out)
    assert set(first) == set(second), "the second run changed which files exist"
    differing = sorted(k for k in first if first[k] != second[k])
    assert not differing, "the second run rewrote: %s" % differing


# --- the cases ------------------------------------------------------------------


def test_build_llms_txt_is_a_fixed_point(rendered_root, tmp_path):
    """@covers scripts/jobs/build_llms_txt.py"""
    _require("scripts/jobs/build_llms_txt.py")
    out = tmp_path / "llms"
    _assert_second_run_changes_nothing(
        out,
        lambda: _run(
            "scripts/jobs/build_llms_txt.py",
            "--root",
            str(rendered_root),
            "--out-dir",
            str(out),
        ),
    )


def test_export_showcase_static_is_a_fixed_point(rendered_root, tmp_path):
    """@covers scripts/jobs/export_showcase_static.py"""
    _require("scripts/jobs/export_showcase_static.py")
    out = tmp_path / "static"
    _assert_second_run_changes_nothing(
        out,
        lambda: _run(
            "scripts/jobs/export_showcase_static.py",
            "--root",
            str(rendered_root),
            "--out-dir",
            str(out),
        ),
    )


def test_rebuild_index_is_a_fixed_point(tmp_path):
    """@covers scripts/jobs/rebuild_index.py"""
    _require("scripts/jobs/rebuild_index.py")
    out = tmp_path / "out"
    out.mkdir()
    _assert_second_run_changes_nothing(
        out,
        lambda: _run(
            "scripts/jobs/rebuild_index.py",
            "--root",
            str(_ROOT / "docs"),
            "--out",
            str(out / "index.md"),
        ),
    )


def test_restamp_docs_is_a_fixed_point(tmp_path):
    """@covers scripts/jobs/restamp_docs.py

    Over a copy of this repo's real documents, with no git, so the walk sees all
    of them and the first run has stamps to move. A stamp is never moved
    backwards and today is pinned, so the second run finds nothing to do.
    """
    _require("scripts/jobs/restamp_docs.py")
    out = tmp_path / "docs"
    shutil.copytree(str(_ROOT / "docs"), str(out), symlinks=True)
    _assert_second_run_changes_nothing(
        out,
        lambda: _run(
            "scripts/jobs/restamp_docs.py",
            "--root",
            str(out),
            "--today",
            "2999-01-01",
            "--quiet",
        ),
    )
    stamped = [
        p for p in out.rglob("*.md") if "updated: 2999-01-01" in p.read_text("utf-8")
    ]
    assert stamped, "the first run restamped nothing -- the case proves nothing"


def test_stamp_docs_is_a_fixed_point(tmp_path):
    """@covers scripts/jobs/stamp_docs.py

    Over a copy of this repo's real documents, with no git. The copy's stamp lines
    are removed first, so the first run has stamps to write whether or not the
    repo's own documents carry them yet; the second run must find none.
    """
    _require("scripts/jobs/stamp_docs.py")
    out = tmp_path / "project"
    shutil.copytree(str(_ROOT / "docs"), str(out / "docs"), symlinks=True)
    line = "schema: keel-doc/1\n"
    for page in (out / "docs").rglob("*.md"):
        if page.is_symlink():
            continue
        text = page.read_text(encoding="utf-8")
        page.write_text(text.replace("---\n" + line, "---\n", 1), encoding="utf-8")
    _assert_second_run_changes_nothing(
        out, lambda: _run("scripts/jobs/stamp_docs.py", "--root", str(out), "--quiet")
    )
    stamped = [p for p in (out / "docs").rglob("*.md") if line in p.read_text("utf-8")]
    assert stamped, "the first run stamped nothing -- the case proves nothing"


def test_apply_refactor_leaves_the_tree_alone_on_a_second_apply(tmp_path, monkeypatch):
    """@covers scripts/apply_refactor.py

    The doer applies a proposal by unique search/replace, so the anchor is gone
    once the edit lands. A second identical apply must therefore REFUSE — before
    writing — rather than find some other occurrence and edit it. Re-running is
    safe here because the refusal is loud, not because the edit is repeatable.
    The scratch root is a git work tree tracking mod.py, under the hermetic git
    config, because the doer edits only a file git tracks.
    """
    _require("scripts/apply_refactor.py")
    import apply_refactor

    sys.path.insert(0, str(_ROOT / "tests"))
    import hermetic_git

    work = tmp_path / "git-home"
    work.mkdir()
    for key, value in hermetic_git.git_env_vars(work).items():
        monkeypatch.setenv(key, value)
    root = tmp_path / "repo"
    root.mkdir()

    # The edit policy the doer refuses to plan without: keel's own `agents`
    # block. config/project.json is protected; mod.py is not.
    keel = json.loads((_ROOT / "config" / "project.json").read_text("utf-8"))
    policy = root / "config" / "project.json"
    policy.parent.mkdir()
    policy.write_text(
        json.dumps(
            {
                "agents": keel["agents"],
                "refactor": {"journal_path": ".evidence/refactor-journal.json"},
            }
        ),
        encoding="utf-8",
    )
    (root / ".gitignore").write_text(".evidence/\n")
    target = root / "mod.py"
    target.write_text("x = old_name(1)\n", encoding="utf-8")
    for argv in (["init", "-q"], ["add", "--", "mod.py"]):
        subprocess.run(["git", *argv], cwd=str(root), check=True, env=os.environ)
    spec = {
        "practice": "t",
        "edits": [{"file": "mod.py", "find": "old_name", "replace": "new_name"}],
    }

    class Crash(BaseException):
        pass

    def cut(name):
        if name == "target:0":
            raise Crash

    monkeypatch.setattr(apply_refactor, "_checkpoint", cut, raising=False)
    with pytest.raises(Crash):
        apply_refactor.apply_and_gate(spec, str(root), gate="none")
    monkeypatch.setattr(apply_refactor, "_checkpoint", lambda name: None)
    first = apply_refactor.apply_and_gate(spec, str(root), gate="none")
    assert first["recovered"] == ["mod.py"]
    assert first["applied"], first
    after_first = target.read_bytes()
    repeated = apply_refactor.apply_and_gate(
        {"edits": [{"file": "mod.py", "content": after_first.decode("utf-8")}]},
        str(root),
        gate="none",
    )
    assert repeated["recovered"] == []
    assert target.read_bytes() == after_first

    # Refused because the anchor is gone, not for any other reason.
    with pytest.raises(apply_refactor.RefactorError, match="find text not present"):
        apply_refactor.apply_and_gate(spec, str(root), gate="none")
    assert target.read_bytes() == after_first, "the refused second apply still wrote"


@pytest.mark.parametrize(
    "seam",
    [
        "before_prepared",
        "prepared",
        "target:0",
        "target:1",
        "targets",
        "gate",
        "during_gate",
        "green",
        "committed",
    ],
)
def test_apply_refactor_kill_matrix(tmp_path, monkeypatch, seam):
    """SIGKILL at every transaction cut, then recover twice without closing stdin."""
    sys.path.insert(0, str(_ROOT / "tests"))
    import hermetic_git

    assert tmp_path.is_relative_to(Path("/dev/shm")), "kill scratch must be in memory"
    work = tmp_path / "git-home"
    work.mkdir()
    for key, value in hermetic_git.git_env_vars(work).items():
        monkeypatch.setenv(key, value)
    env = build_child_env(root=str(_ROOT))
    timeout = config_loader.resolve(
        config_loader.read(str(_ROOT)),
        config_loader.rows(("tests", "child_timeout_seconds")),
        config_loader.CONFIG_FILE,
    )[("tests", "child_timeout_seconds")]
    root = tmp_path / "repo"
    root.mkdir()
    (root / "config").mkdir()
    keel = json.loads((_ROOT / "config/project.json").read_bytes())
    (root / "config/project.json").write_text(
        json.dumps(
            {
                "agents": keel["agents"],
                "refactor": {"journal_path": ".evidence/refactor-journal.json"},
            }
        )
    )
    (root / ".gitignore").write_text(".evidence/\n")
    targets = [root / "a.py", root / "b.py"]
    originals = [b"a = 1\r\n", b"b = 1\n"]
    intended = [b"a = 2\r\n", b"b = 2\n"]
    for target, raw in zip(targets, originals, strict=True):
        target.write_bytes(raw)
        target.chmod(0o751)
    for argv in (["init", "-q"], ["add", "a.py", "b.py"]):
        subprocess.run(
            ["git", *argv],
            cwd=root,
            env=env,
            check=True,
            capture_output=True,
            timeout=timeout,
        )
    spec = root / "spec.json"
    spec.write_text(
        json.dumps(
            {
                "edits": [
                    {"file": target.name, "find": "= 1", "replace": "= 2"}
                    for target in targets
                ]
            }
        )
    )
    driver = """
import signal, sys
sys.path.insert(0, sys.argv[1])
import apply_refactor as ar
def checkpoint(name):
    if name == sys.argv[2]:
        print(name, flush=True)
        signal.pause()
def gate(*args):
    checkpoint('during_gate')
    return True, 'green'
ar._checkpoint = checkpoint
ar._read_only_gate = gate
ar.finish(ar.main(sys.argv[3:]))
"""
    with subprocess.Popen(
        [
            sys.executable,
            "-c",
            driver,
            str(_ROOT / "scripts"),
            seam,
            "--root",
            str(root),
            "--spec",
            str(spec),
            "--gate",
            "test",
            "--json",
        ],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    ) as child:
        try:
            assert child.stdout is not None
            assert read_child(child.stdout, timeout, line=True).decode().strip() == seam
            child.kill()
            assert child.wait(timeout=timeout) == -signal.SIGKILL
        finally:
            if child.poll() is None:
                child.kill()
                child.wait(timeout=timeout)
    journal = root / ".evidence/refactor-journal.json"
    expected = intended if seam == "committed" else originals
    snapshots = []
    for attempt in range(2):
        # Keeping the pipe open proves --recover needs neither a spec nor EOF.
        with subprocess.Popen(
            [
                sys.executable,
                str(_ROOT / "scripts/apply_refactor.py"),
                "--root",
                str(root),
                "--recover",
                "--json",
            ],
            env=env,
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
        ) as recovery:
            try:
                code = recovery.wait(timeout=timeout)
                output, error = recovery.communicate(timeout=timeout)
            except BaseException:
                recovery.kill()
                recovery.wait(timeout=timeout)
                raise
        assert code == 0, error.decode()
        result = json.loads(output)
        restored = [target.name for target in targets]
        assert result["recovered"] == (
            restored
            if attempt == 0 and seam not in ("before_prepared", "committed")
            else []
        )
        assert [target.read_bytes() for target in targets] == expected
        assert all(target.stat().st_mode & 0o7777 == 0o751 for target in targets)
        assert not journal.exists()
        assert not list(root.rglob(".refactor-tmp-*"))
        snapshots.append(
            [
                (target.read_bytes(), target.stat().st_mode & 0o7777)
                for target in targets
            ]
        )
    assert snapshots[0] == snapshots[1], "second recovery changed targets"


def test_launch_records_a_fixed_point(tmp_path, monkeypatch):
    """@covers scripts/launch.py

    In process, over a scratch repository holding keel's config and .gitignore,
    with the clock, the command and the priority change injected: the run's
    seconds come from the clock, so two launches of the same command write the
    same durations bytes, one entry per key, and a second key adds one entry.
    """
    _require("scripts/launch.py")
    import launch

    sys.path.insert(0, str(_ROOT / "tests"))
    import hermetic_git

    repo = tmp_path / "repo"
    (repo / "config").mkdir(parents=True)
    shutil.copy(str(_ROOT / "config" / "project.json"), str(repo / "config"))
    shutil.copy(str(_ROOT / ".gitignore"), str(repo / ".gitignore"))
    work = tmp_path / "work"
    work.mkdir()
    subprocess.run(
        ["git", "init", "-q"], cwd=str(repo), env=hermetic_git.git_env(work), check=True
    )
    manifest = json.loads((repo / "config" / "project.json").read_text("utf-8"))
    for adapter in manifest["launcher"]["farm"]["adapters"].values():
        for name in adapter.get("inside_env", []):
            monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(str(repo))
    out = repo / os.path.dirname(manifest["launcher"]["durations_file"])

    def run():
        ticks = iter([100.0, 107.5])
        rc = launch.main(
            ["--root", str(repo), "--", "make", "lint"],
            runner=lambda argv, cwd, env: types.SimpleNamespace(returncode=0),
            clock=lambda: next(ticks),
            nicer=lambda n: None,
        )
        assert int(rc) == 0, rc

    _assert_second_run_changes_nothing(out, run)
    records = json.loads(
        (repo / manifest["launcher"]["durations_file"]).read_text("utf-8")
    )
    assert records == {
        "make lint": {
            "outcome": "succeeded",
            "seconds": 8,
            "status": 0,
            "where": "shared-host",
        }
    }, records


# --- the same property, one level up: generation itself -------------------------


def test_the_corpus_build_is_a_fixed_point(rendered_root, tmp_path):
    """Not a `rerun_proof:` target — `make check-corpus` owns build_corpus and
    link_corpus. This asserts the two things that check cannot, because its two
    builds run in ONE process against ONE path:

    - the output does not depend on WHERE it lands (a different `--out`), and
    - it does not depend on the process, specifically on string-hash order.
      `PYTHONHASHSEED` is pinned nowhere in this repo, so set iteration order
      genuinely differs run to run; this fixes two different seeds and requires
      the bytes to match anyway, which a same-process double build cannot see.
    """
    elsewhere = tmp_path / "somewhere" / "corpus.json"
    _run(
        "scripts/jobs/build_corpus.py",
        "--root",
        str(_ROOT),
        "--out",
        str(elsewhere),
        env={"PYTHONHASHSEED": "12345"},
    )
    _run(
        "scripts/jobs/link_corpus.py",
        "--corpus",
        str(elsewhere),
        env={"PYTHONHASHSEED": "12345"},
    )
    assert (
        elsewhere.read_bytes() == (rendered_root / "wiki" / "corpus.json").read_bytes()
    )


def test_no_writer_is_left_undeclared():
    """The gate's own finding, asserted from the suite as well: `make check` runs
    check_V, but a project that only ever runs `pytest` still learns about an
    undeclared writer."""
    saved_errors, saved_warnings = cs.errors, cs.warnings
    cs.errors, cs.warnings = [], []
    try:
        cs.check_V()
        found = list(cs.errors)
    finally:
        cs.errors, cs.warnings = saved_errors, saved_warnings
    assert found == [], found


def test_the_declared_vocabulary_is_the_one_the_guide_documents():
    """One vocabulary, two places it is written down: the check and the guide an
    agent is sent to. Drift here is how a rule stops being followable."""
    guide = (_ROOT / "docs" / "guides" / "idempotency.md").read_text(encoding="utf-8")
    for value in _HEADER.reruns:
        assert "`%s`" % value in guide, value
    for value in _HEADER.effects:
        assert "`%s`" % value in guide, value
