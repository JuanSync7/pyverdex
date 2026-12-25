"""
title: Unit — apply_refactor (edit application and its default gate)
kind: tests
layer: n/a
summary: apply_one applies a search/replace only when the target text occurs EXACTLY once, so a refactor edit is unambiguous — zero or multiple matches raise before anything is written. plan_edits refuses, before any write and so in a dry run too, an edit to a path the root's config/project.json `agents` block protects (a protected path covers everything under it, a protected name or glob covers each file name it matches anywhere, an editable name carves a README.md back out), judged on the path as written and on its realpath, case-folded, so a symlink, a directory link, a case variant, a new file and a full `content` replacement are refused alike; git's own state, a nested .gitignore, .gitattributes, the secret scanner's own ignore file and config, the frontend tests and configs the default stack ships, a root conftest.py, the .jinja twins of .gitignore and .copier-answers.yml and make check-openapi's checker are each refused; every template twin of a protected file is itself protected, derived from git's own list, with a fault-injection twin; a file git does not track (.venv, node_modules, an untracked source file, git's state even with its entry removed) and a root outside a git work tree are refused before any write; `src/m.py` and `./src/m.py` compose as one file; an absolute path, a `..` part and a hard-linked file are refused outright; removing an entry from the config lets that edit apply, so the config and not a literal drives the refusal; and an unusable policy (no file, no block, an empty map, a blank reason, a `..` key, a map that leaves config/project.json uncovered) is a config fault the CLI returns as ExitCode.CONFIG. The default gate is scripts/run_make_target.py, so a refused gate (a target labelled wider than a gate may run) and a gate that changed the tree are both red and roll the edit back, and so is a gate that raises any exception. The gate is the caller's: a spec that names a gate, or holds any key outside its closed vocabulary, is refused before any write, an empty gate is refused rather than defaulted, and the CLI's --gate defaults to verify; repeated --allow binds a run to those files, so an edit to any other is refused and an empty binding refuses every edit. Restore write failures raise RollbackError naming every unrestored file after trying the others; the CLI reports ExitCode.FAILED in text and JSON, including when the gate raised, and a later failed restore preserves earlier restorations.
"""

import json
import os
import subprocess
import sys
from pathlib import Path, PurePosixPath

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))
sys.path.insert(0, str(_ROOT / "tests"))

import apply_refactor as ar  # noqa: E402
import check_structure as cs  # noqa: E402
import config_loader  # noqa: E402
from exit_codes import ExitCode  # noqa: E402

import hermetic_git  # noqa: E402

pytestmark = pytest.mark.unit


@pytest.mark.parametrize(
    "flags, message",
    [
        (["--timeout", "0"], "--timeout"),
        (["--root", "missing"], "root"),
        (["--discard-journal"], "confirmation"),
        (["--yes"], "confirmation"),
        (["--timeout", "abc"], "--timeout"),
        (["--recover", "--dry-run"], "--dry-run"),
        (["--unknown"], "--unknown"),
        (["--root"], "--root"),
    ],
)
def test_early_usage_refusals_emit_json_with_applied_false(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    flags: list[str],
    message: str,
) -> None:
    monkeypatch.chdir(tmp_path)
    assert ar.main(["--json", *flags]) == ExitCode.USAGE
    output = capsys.readouterr()
    result = json.loads(output.out)
    assert message in result["error"]
    assert result["recovered"] == []
    assert result["applied"] is False
    assert output.err


def test_early_usage_refusal_does_not_inherit_an_outer_tree_verdict(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    token = ar._REFUSAL_STATE.set(ar._RefusalState(settled=True))
    try:
        assert (
            ar.main(["--root", str(tmp_path), "--timeout", "0", "--json"])
            == ExitCode.USAGE
        )
        assert json.loads(capsys.readouterr().out)["applied"] is False
        assert ar._REFUSAL_STATE.get().settled is True
    finally:
        ar._REFUSAL_STATE.reset(token)


def test_json_flag_abbreviations_are_refused(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert ar.main(["--js", "--bogus"]) == ExitCode.USAGE
    output = capsys.readouterr()
    assert not output.out
    assert "--js" in output.err


def test_json_flag_with_a_value_emits_a_usage_refusal(
    capsys: pytest.CaptureFixture[str],
) -> None:
    assert ar.main(["--json=1"]) == ExitCode.USAGE
    output = capsys.readouterr()
    result = json.loads(output.out)
    assert "--json" in result["error"]
    assert result["applied"] is False
    assert result["recovered"] == []


@pytest.mark.parametrize("module", ["child_env", "spawn_env"])
def test_json_child_environment_refusal_emits_the_object(
    tmp_path: Path,
    monkeypatch: pytest.MonkeyPatch,
    capsys: pytest.CaptureFixture[str],
    module: str,
) -> None:
    def refused(*args: object, **kwargs: object) -> None:
        raise getattr(ar.run_make_target, module).ChildEnvError(
            "child_env.names: refused"
        )

    monkeypatch.setattr(ar, "_run", refused)
    assert ar.main(["--root", str(tmp_path), "--json"]) == ExitCode.CONFIG
    output = capsys.readouterr()
    result = json.loads(output.out)
    assert result["error"] == "child_env.names: refused"
    assert result["recovered"] == []
    assert output.err


@pytest.fixture(autouse=True)
def _hermetic_git(tmp_path_factory, monkeypatch):
    """Every git call here, the doer's own included, under the hermetic git
    config: the doer takes its environment from child_env, which copies
    GIT_CONFIG_* from os.environ."""
    work = tmp_path_factory.mktemp("git-home")
    for key, value in hermetic_git.git_env_vars(work).items():
        monkeypatch.setenv(key, value)


def _git(root, *argv):
    subprocess.run(
        ["git", *argv], cwd=str(root), check=True, capture_output=True, env=os.environ
    )


def _track(root, rel):
    """Make *root* a git work tree if it is not one, and track *rel* in it:
    the doer edits only a file git tracks."""
    if not (root / ".git").exists():
        _git(root, "init", "-q")
    _git(root, "add", "--", rel)


def test_apply_one_replaces_a_unique_match():
    assert ar.apply_one("a = 1\nb = 2\n", "b = 2", "b = 3") == "a = 1\nb = 3\n"


def test_apply_one_raises_when_not_present():
    with pytest.raises(ar.RefactorError):
        ar.apply_one("x = 1\n", "nope", "y")


def test_apply_one_raises_on_ambiguous_match():
    with pytest.raises(ar.RefactorError):
        ar.apply_one("pass\npass\n", "pass", "return")


@pytest.mark.parametrize("text", ["", "a = 1\n"])
def test_apply_one_refuses_an_empty_anchor(text):
    """An empty string is found once in an empty file, so it read as unique."""
    with pytest.raises(ar.RefactorError, match="empty"):
        ar.apply_one(text, "", "x = 1\n")


@pytest.mark.parametrize(
    "text, find", [("aaa", "aa"), ("--\n--\n--\n", "--\n--\n"), ("abababa", "aba")]
)
def test_apply_one_counts_matches_that_overlap(text, find):
    with pytest.raises(ar.RefactorError, match="ambiguous"):
        ar.apply_one(text, find, "x")


def test_apply_one_preserves_the_rest_of_the_text():
    src = "class C:\n    pass\n"
    out = ar.apply_one(src, "    pass", "    __slots__ = ()")
    assert out == "class C:\n    __slots__ = ()\n"


# --- the default gate is the read-only gate runner ------------------------------


def _template_agents():
    """The template's own `agents` block, read, never typed, so a test of the
    policy follows the shipped seed."""
    manifest = json.loads((_ROOT / "config" / "project.json").read_text("utf-8"))
    return manifest["agents"]


def _policy_tree(root, agents=None):
    """Write *root*/config/project.json holding only an `agents` block: the
    template's, or *agents* when given."""
    block = _template_agents() if agents is None else agents
    path = root / "config" / "project.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        json.dumps(
            {
                "agents": block,
                "refactor": {"journal_path": ".evidence/refactor-journal.json"},
            },
            indent=2,
        ),
        encoding="utf-8",
    )
    (root / ".gitignore").write_text(".evidence/\n")
    _track(root, "config/project.json")
    return path


def _spec(tmp_path):
    _policy_tree(tmp_path)
    f = _plant(tmp_path, "m.py")
    return f, {"edits": [{"file": "m.py", "find": "keep = 1", "replace": "keep = 2"}]}


def _fake_run_target(result):
    calls = []

    def run_target(
        target, cwd=None, timeout=None, extra=None, runner=None, snapshot=None
    ):
        calls.append((target, cwd, timeout))
        return dict(result, target=target)

    run_target.calls = calls
    return run_target


def test_no_timeout_leaves_the_limit_to_the_configured_one(tmp_path, monkeypatch):
    """apply_and_gate passes None, so run_make_target reads
    make_targets.gate_timeout_seconds rather than a number fixed here."""
    _f, spec = _spec(tmp_path)
    fake = _fake_run_target(
        {"ok": True, "returncode": 0, "output": "", "changed": [], "refused": None}
    )
    monkeypatch.setattr(ar.run_make_target, "run_target", fake)
    ar.apply_and_gate(spec, str(tmp_path), gate="check")
    assert fake.calls == [("check", str(tmp_path), None)]


def test_the_default_gate_goes_through_run_make_target(tmp_path, monkeypatch):
    f, spec = _spec(tmp_path)
    fake = _fake_run_target(
        {
            "ok": True,
            "returncode": 0,
            "output": "green\n",
            "changed": [],
            "refused": None,
        }
    )
    monkeypatch.setattr(ar.run_make_target, "run_target", fake)
    res = ar.apply_and_gate(spec, str(tmp_path), gate="check", timeout=7)
    assert fake.calls == [("check", str(tmp_path), 7)]
    assert res["applied"] is True and f.read_text(encoding="utf-8") == "keep = 2\n"


def test_a_refused_gate_is_red_and_rolls_back(tmp_path, monkeypatch):
    f, spec = _spec(tmp_path)
    fake = _fake_run_target(
        {
            "ok": False,
            "returncode": None,
            "output": "run_make_target: refused: `make fmt` is labelled [tree]",
            "changed": [],
            "refused": "`make fmt` is labelled [tree]",
        }
    )
    monkeypatch.setattr(ar.run_make_target, "run_target", fake)
    res = ar.apply_and_gate(spec, str(tmp_path), gate="fmt")
    assert res["rolled_back"] is True and res["applied"] is False
    assert "[tree]" in res["gate_output"]
    assert f.read_bytes() == b"keep = 1\n"


def test_a_gate_that_dirtied_the_tree_is_red_and_names_the_paths(tmp_path, monkeypatch):
    f, spec = _spec(tmp_path)
    fake = _fake_run_target(
        {
            "ok": False,
            "returncode": 0,
            "output": "ok\n",
            "changed": ["wiki/x.json"],
            "refused": None,
        }
    )
    monkeypatch.setattr(ar.run_make_target, "run_target", fake)
    res = ar.apply_and_gate(spec, str(tmp_path), gate="check")
    assert res["rolled_back"] is True and "wiki/x.json" in res["gate_output"]
    assert f.read_bytes() == b"keep = 1\n"


def _raise(exc):
    def gate_runner(gate, cwd, timeout):
        raise exc

    return gate_runner


@pytest.mark.parametrize(
    "exc",
    [
        ar.run_make_target.child_env.ChildEnvError("child_env.names: bad"),
        KeyError("result"),
        RuntimeError("gate crashed"),
    ],
    ids=["child-env-error", "key-error", "runtime-error"],
)
def test_a_gate_that_raises_anything_is_red_and_rolls_back(tmp_path, exc):
    """The rollback contract is "a non-returning gate never leaves an ungated
    write behind", so it cannot depend on which exception type the gate raised."""
    f, spec = _spec(tmp_path)
    res = ar.apply_and_gate(spec, str(tmp_path), gate="check", gate_runner=_raise(exc))
    assert res["rolled_back"] is True and res["applied"] is False
    assert type(exc).__name__ in res["gate_output"]
    assert f.read_bytes() == b"keep = 1\n"


def _fail_restore_writes(monkeypatch, paths, *, gate_raises=False):
    restoring = False
    attempted = []

    publish = ar._publish

    def injected_publish(path, data, mode):
        if restoring and str(path).endswith(".py"):
            attempted.append(str(path))
            if str(path) in {str(p) for p in paths}:
                raise OSError("restore write denied")
        publish(path, data, mode)

    def red_gate(gate, cwd, timeout):
        nonlocal restoring
        restoring = True
        if gate_raises:
            raise RuntimeError("gate crashed")
        return False, "gate rejected the edit"

    monkeypatch.setattr(ar, "_publish", injected_publish)
    monkeypatch.setattr(ar, "_read_only_gate", red_gate)
    return attempted


@pytest.mark.parametrize("gate_raises", [False, True])
def test_restore_write_failure_raises_named_error(tmp_path, monkeypatch, gate_raises):
    f, spec = _spec(tmp_path)
    attempted = _fail_restore_writes(monkeypatch, [f], gate_raises=gate_raises)
    with pytest.raises(Exception) as exc:
        ar.apply_and_gate(spec, str(tmp_path))
    assert type(exc.value).__name__ == "RollbackError"
    assert isinstance(exc.value, ar.RollbackError)
    assert "m.py" in str(exc.value) and "restore write denied" in str(exc.value)
    assert attempted == [str(f)]


@pytest.mark.parametrize("gate_raises", [False, True])
@pytest.mark.parametrize("json_output", [False, True])
def test_cli_restore_write_failure_reports_failure(
    tmp_path, monkeypatch, capsys, gate_raises, json_output
):
    f, spec = _spec(tmp_path)
    spec_file = tmp_path / "spec.json"
    spec_file.write_text(json.dumps(spec), encoding="utf-8")
    attempted = _fail_restore_writes(monkeypatch, [f], gate_raises=gate_raises)
    argv = ["--spec", str(spec_file), "--root", str(tmp_path)]
    code = ar.main(argv + (["--json"] if json_output else []))
    assert code is ExitCode.FAILED
    captured = capsys.readouterr()
    assert "RollbackError" in captured.err and "m.py" in captured.err
    assert "restore write denied" in captured.err
    assert "restore" in captured.err and "before running" in captured.err
    assert "the gate failed" not in captured.err
    assert "nothing was changed" not in captured.err
    assert attempted == [str(f)]
    if json_output:
        result = json.loads(captured.out)
        assert "applied" not in result
        error = result["error"]
        assert "RollbackError" in error and "m.py" in error


def test_second_restore_failure_keeps_first_restored_and_names_second(
    tmp_path, monkeypatch
):
    _policy_tree(tmp_path)
    a = _plant(tmp_path, "a.py")
    b = _plant(tmp_path, "b.py")
    spec = {"edits": _edit("a.py")["edits"] + _edit("b.py")["edits"]}
    attempted = _fail_restore_writes(monkeypatch, [b])
    with pytest.raises(Exception) as exc:
        ar.apply_and_gate(spec, str(tmp_path))
    assert a.read_bytes() == _KEEP.encode("utf-8")
    assert b.read_bytes() != _KEEP.encode("utf-8")
    assert type(exc.value).__name__ == "RollbackError"
    assert "b.py" in str(exc.value)
    assert attempted == [str(a), str(b)]


def test_restore_failures_name_every_unrestored_file_and_continue(
    tmp_path, monkeypatch
):
    _policy_tree(tmp_path)
    paths = [_plant(tmp_path, rel) for rel in ("a.py", "b.py", "c.py")]
    spec = {"edits": [edit for p in paths for edit in _edit(p.name)["edits"]]}
    attempted = _fail_restore_writes(monkeypatch, paths[:2])
    with pytest.raises(Exception) as exc:
        ar.apply_and_gate(spec, str(tmp_path))
    assert attempted == [str(p) for p in paths]
    assert type(exc.value).__name__ == "RollbackError"
    assert "a.py" in str(exc.value) and "b.py" in str(exc.value)
    assert paths[2].read_bytes() == _KEEP.encode("utf-8")


# --- an agent edit cannot reach the code that judges it ------------------------

_KEEP = "keep = 1\n"


def _plant(root, rel, text=_KEEP, *, track=True):
    """Write *rel* under *root* and, unless *track* is false, track it, so a
    refusal a test expects is the rule's and never the tracked-file rule's."""
    path = root / rel
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")
    if track:
        _track(root, rel)
    return path


def _snapshot(root):
    """Every entry under *root* (links not followed), and each regular file's
    bytes and modification time, so a refused edit is proven to write nothing."""
    entries, files = set(), {}
    for top, dirs, names in os.walk(str(root), followlinks=False):
        for name in dirs + names:
            path = os.path.join(top, name)
            entries.add(os.path.relpath(path, str(root)))
            if name in names and not os.path.islink(path):
                with open(path, "rb") as fh:
                    files[path] = (fh.read(), os.stat(path).st_mtime_ns)
    return entries, files


def _edit(rel, find="keep = 1", replace="keep = 2"):
    return {"edits": [{"file": rel, "find": find, "replace": replace}]}


def _case_path(root):
    _plant(root, "scripts/check_structure.py")
    return _edit("scripts/check_structure.py"), "agents.protected_paths.scripts"


def _case_tests(root):
    _plant(root, "tests/test_x.py")
    return _edit("tests/test_x.py"), "agents.protected_paths.tests"


def _case_makefile(root):
    _plant(root, "Makefile")
    return _edit("Makefile"), "agents.protected_names.Makefile"


def _case_sub_makefile(root):
    _plant(root, "sub/Makefile")
    return _edit("sub/Makefile"), "agents.protected_names.Makefile"


def _case_lower_makefile(root):
    _plant(root, "makefile")
    return _edit("makefile"), "agents.protected_names.makefile"


def _case_upper_makefile(root):
    _plant(root, "MAKEFILE")
    return _edit("MAKEFILE"), "agents.protected_names.makefile"


def _case_upper_dir(root):
    _plant(root, "SCRIPTS/x.py")
    return _edit("SCRIPTS/x.py"), "agents.protected_paths.scripts"


def _case_self(root):
    return (
        _edit("config/project.json", find='"protected_paths"', replace='"gone"'),
        "agents.protected_paths.config",
    )


def _case_practices(root):
    _plant(root, "config/practices.json")
    return _edit("config/practices.json"), "agents.protected_paths.config"


def _case_adr(root):
    _plant(root, "docs/adr/keel/K-0001-x.md")
    return _edit("docs/adr/keel/K-0001-x.md"), "agents.protected_paths.docs/adr"


def _case_agent_md(root):
    _plant(root, "AGENTS.md")
    return _edit("AGENTS.md"), "agents.protected_names.AGENTS.md"


def _case_claude_symlink(root):
    _plant(root, "AGENTS.md")
    os.symlink("AGENTS.md", str(root / "CLAUDE.md"))
    return _edit("CLAUDE.md"), "agents.protected_names.CLAUDE.md"


def _case_file_symlink(root):
    _plant(root, "scripts/check_structure.py")
    (root / "docs").mkdir()
    os.symlink("../scripts/check_structure.py", str(root / "docs" / "notes.md"))
    return _edit("docs/notes.md"), "agents.protected_paths.scripts"


def _case_dir_symlink(root):
    _plant(root, "tests/test_x.py")
    (root / "docs").mkdir()
    os.symlink("../tests", str(root / "docs" / "dirlink"))
    return _edit("docs/dirlink/test_x.py"), "agents.protected_paths.tests"


def _case_content(root):
    _plant(root, "scripts/apply_refactor.py")
    spec = {"edits": [{"file": "scripts/apply_refactor.py", "content": "pass\n"}]}
    return spec, "agents.protected_paths.scripts"


def _case_new_file(root):
    (root / "scripts").mkdir()
    return {
        "edits": [{"file": "scripts/new.py", "content": "pass\n"}]
    }, "agents.protected_paths.scripts"


def _case_hard_link(root):
    target = _plant(root, "tests/t.py")
    (root / "src").mkdir()
    os.link(str(target), str(root / "src" / "a.py"))
    return _edit("src/a.py"), "hard links"


def _case_git_config(root):
    # core.fsmonitor in .git/config runs inside the gate's own `git status`.
    text = (root / ".git" / "config").read_text(encoding="utf-8")
    spec = {"edits": [{"file": ".git/config", "content": text + "[core]\n"}]}
    return spec, "agents.protected_paths..git"


def _case_git_hook(root):
    _plant(root, ".git/hooks/pre-commit", track=False)
    return _edit(".git/hooks/pre-commit"), "agents.protected_paths..git"


def _case_gitignore(root):
    _plant(root, "src/.gitignore")
    return _edit("src/.gitignore"), "agents.protected_names..gitignore"


def _case_gitattributes(root):
    _plant(root, ".gitattributes")
    return _edit(".gitattributes"), "agents.protected_names..gitattributes"


def _case_scanner_ignore(root):
    _plant(root, ".gitleaksignore")
    return _edit(".gitleaksignore"), "agents.protected_names..gitleaksignore"


def _case_scanner_config(root):
    _plant(root, "src/.gitleaks.toml")
    return _edit("src/.gitleaks.toml"), "agents.protected_names..gitleaks.toml"


def _case_unit_test(root):
    _plant(root, "src/frontend/app/src/App.test.tsx")
    return (
        _edit("src/frontend/app/src/App.test.tsx"),
        "agents.protected_names.*.test.*",
    )


def _case_e2e_spec(root):
    _plant(root, "src/frontend/app/e2e/counter.spec.ts")
    return (
        _edit("src/frontend/app/e2e/counter.spec.ts"),
        "agents.protected_names.*.spec.*",
    )


def _case_tsconfig_app(root):
    _plant(root, "src/frontend/app/tsconfig.app.json")
    return (
        _edit("src/frontend/app/tsconfig.app.json"),
        "agents.protected_names.tsconfig*.json",
    )


def _case_lockfile(root):
    _plant(root, "src/frontend/app/package-lock.json")
    return (
        _edit("src/frontend/app/package-lock.json"),
        "agents.protected_names.package-lock.json",
    )


def _case_conftest(root):
    _plant(root, "conftest.py")
    return _edit("conftest.py"), "agents.protected_names.conftest.py"


def _case_gitignore_twin(root):
    _plant(root, ".gitignore.jinja")
    return _edit(".gitignore.jinja"), "agents.protected_paths..gitignore.jinja"


def _case_answers_twin(root):
    _plant(root, ".copier-answers.yml.jinja")
    return (
        _edit(".copier-answers.yml.jinja"),
        "agents.protected_paths..copier-answers.yml.jinja",
    )


def _case_openapi_checker(root):
    _plant(root, "api/rest_fastapi/export_openapi.py")
    return (
        _edit("api/rest_fastapi/export_openapi.py"),
        "agents.protected_paths.api/rest_fastapi/export_openapi.py",
    )


_PROTECTED_CASES = {
    "path": _case_path,
    "tests-path": _case_tests,
    "name": _case_makefile,
    "name-in-a-subdirectory": _case_sub_makefile,
    "lower-makefile": _case_lower_makefile,
    "case-of-a-name": _case_upper_makefile,
    "case-of-a-path": _case_upper_dir,
    "the-policy-itself": _case_self,
    "practices": _case_practices,
    "adr": _case_adr,
    "agent-md": _case_agent_md,
    "claude-md-symlink": _case_claude_symlink,
    "file-symlink-into-scripts": _case_file_symlink,
    "directory-symlink-into-tests": _case_dir_symlink,
    "content-replacement": _case_content,
    "new-file-under-a-protected-dir": _case_new_file,
    "hard-link-to-a-test": _case_hard_link,
    "git-config": _case_git_config,
    "git-hook": _case_git_hook,
    "nested-gitignore": _case_gitignore,
    "gitattributes": _case_gitattributes,
    "secret-scanner-ignore-file": _case_scanner_ignore,
    "secret-scanner-config-in-a-subdirectory": _case_scanner_config,
    "frontend-unit-test": _case_unit_test,
    "frontend-e2e-spec": _case_e2e_spec,
    "tsconfig-app": _case_tsconfig_app,
    "frontend-lockfile": _case_lockfile,
    "root-conftest": _case_conftest,
    "gitignore-twin": _case_gitignore_twin,
    "copier-answers-twin": _case_answers_twin,
    "openapi-checker-outside-scripts": _case_openapi_checker,
}


def _refusal(exc_info):
    return str(exc_info.value)


@pytest.mark.parametrize("case", sorted(_PROTECTED_CASES))
def test_a_planted_edit_to_each_protected_class_is_refused_before_any_write(
    tmp_path, case, capsys
):
    _policy_tree(tmp_path)
    spec, rule = _PROTECTED_CASES[case](tmp_path)
    rel = spec["edits"][0]["file"]
    before = _snapshot(tmp_path)
    with pytest.raises(ar.RefactorError) as plan:
        ar.plan_edits(spec, str(tmp_path))
    with pytest.raises(ar.RefactorError) as applied:
        ar.apply_and_gate(spec, str(tmp_path), gate="none")
    for text in (_refusal(plan), _refusal(applied)):
        assert "edit 0" in text and rel in text, text
        assert rule.casefold() in text.casefold(), text
    spec_file = tmp_path.parent / ("%s-spec.json" % case)
    spec_file.write_text(json.dumps(spec), encoding="utf-8")
    argv = ["--spec", str(spec_file), "--root", str(tmp_path), "--gate", "none"]
    assert ar.main(argv + ["--dry-run"]) == ExitCode.USAGE
    assert ar.main(argv) == ExitCode.USAGE
    assert rule.casefold() in capsys.readouterr().err.casefold()
    assert _snapshot(tmp_path) == before


@pytest.mark.parametrize(
    "section, name, rel",
    [
        ("protected_paths", "scripts", "scripts/check_structure.py"),
        ("protected_names", "Makefile", "Makefile"),
        ("protected_names", "*.test.*", "src/App.test.tsx"),
    ],
    ids=["path", "name", "glob"],
)
def test_removing_a_protection_from_config_lets_that_edit_apply(
    tmp_path, section, name, rel
):
    """The control: the refusal is read from the config. Every key that
    case-folds to the removed one goes with it, because matching is
    case-folded (`Makefile` and `makefile` are one protection)."""
    agents = _template_agents()
    agents[section] = {
        k: v for k, v in agents[section].items() if k.casefold() != name.casefold()
    }
    _policy_tree(tmp_path, agents)
    target = _plant(tmp_path, rel)
    with pytest.raises(ar.RefactorError):
        ar.plan_edits(_edit(rel), str(tmp_path), policy=ar.load_policy(str(_ROOT)))
    res = ar.apply_and_gate(_edit(rel), str(tmp_path), gate="none")
    assert res["applied"] is True, res
    assert target.read_text(encoding="utf-8") == "keep = 2\n"


def _template_twins():
    """Every template twin keel tracks, as (twin, the file it renders), read from
    git and the suffix copier.yml `_templates_suffix` and check_structure share."""
    suffix = cs._TWIN_SUFFIX
    out = subprocess.run(
        ["git", "ls-files", "-z", "--", "*" + suffix],
        cwd=str(_ROOT),
        check=True,
        capture_output=True,
        env=os.environ,
    ).stdout.decode("utf-8")
    return [(t, t[: -len(suffix)]) for t in sorted(out.split("\0")) if t]


def _unprotected_twins(policy, twins):
    """Each twin whose rendered file the policy protects and which it leaves
    editable: an agent would edit the twin and copier would render the judge."""
    return [
        twin
        for twin, plain in twins
        if ar.protected_by(PurePosixPath(plain).parts, policy) is not None
        and ar.protected_by(PurePosixPath(twin).parts, policy) is None
    ]


def test_a_template_twin_of_a_protected_file_is_protected_too(tmp_path):
    """The class F10 named: `.gitignore.jinja` and `.copier-answers.yml.jinja`
    were editable while the files they render were judges. Every twin is
    derived from the tree, so a twin added later is held too. Only in the
    template: a generated project renders its twins and ships none."""
    if not (_ROOT / "copier.yml").is_file():
        pytest.skip("not a copier template — a generated project has no twins")
    twins = _template_twins()
    policy = ar.load_policy(str(_ROOT))
    held = [
        t for t, plain in twins if ar.protected_by(PurePosixPath(plain).parts, policy)
    ]
    assert len(held) >= 3, ("too few protected twins to judge", twins)
    assert _unprotected_twins(policy, twins) == []
    # Fault injection: drop one twin's own entry and exactly that twin reds.
    agents = _template_agents()
    agents["protected_paths"].pop(".gitignore.jinja")
    _policy_tree(tmp_path, agents)
    assert _unprotected_twins(ar.load_policy(str(tmp_path)), twins) == [
        ".gitignore.jinja"
    ]


def test_an_ordinary_edit_still_applies_and_a_readme_under_a_protected_dir_is_editable(
    tmp_path,
):
    _policy_tree(tmp_path)
    module = _plant(tmp_path, "src/backend/m.py")
    readme = _plant(tmp_path, "scripts/README.md")
    for rel, path in (("src/backend/m.py", module), ("scripts/README.md", readme)):
        res = ar.apply_and_gate(_edit(rel), str(tmp_path), gate="none")
        assert res["applied"] is True, (rel, res)
        assert path.read_text(encoding="utf-8") == "keep = 2\n"
    judge = _plant(tmp_path, "scripts/check_structure.py")
    os.symlink("../scripts/check_structure.py", str(tmp_path / "src" / "README.md"))
    with pytest.raises(ar.RefactorError) as exc:
        ar.plan_edits(_edit("src/README.md"), str(tmp_path))
    assert "agents.protected_paths.scripts" in str(exc.value)
    assert judge.read_text(encoding="utf-8") == _KEEP


_UNTRACKED = {
    # The toolchain the gate runs: the gate's own pytest, and a frontend
    # app's vitest. Both are ignored, so git never lists them.
    "venv": ".venv/lib/python3.11/site-packages/_pytest/main.py",
    "node-modules": "src/frontend/app/node_modules/vitest/index.js",
    "untracked-source": "src/new.py",
}


@pytest.mark.parametrize("case", sorted(_UNTRACKED))
def test_an_edit_to_a_file_git_does_not_track_is_refused_before_any_write(
    tmp_path, case
):
    _policy_tree(tmp_path)
    _plant(tmp_path, ".gitignore", ".venv\nnode_modules\n.evidence/\n")
    rel = _UNTRACKED[case]
    _plant(tmp_path, rel, track=False)
    before = _snapshot(tmp_path)
    with pytest.raises(ar.RefactorError) as exc:
        ar.plan_edits(_edit(rel), str(tmp_path))
    text = str(exc.value)
    assert "edit 0" in text and rel in text, text
    assert "is not a file git tracks" in text, text
    with pytest.raises(ar.RefactorError):
        ar.apply_and_gate(_edit(rel), str(tmp_path), gate="none")
    assert _snapshot(tmp_path) == before
    # The control: an untracked source file, once tracked, applies.
    if case == "untracked-source":
        _track(tmp_path, rel)
        res = ar.apply_and_gate(_edit(rel), str(tmp_path), gate="none")
        assert res["applied"] is True, res


def test_git_state_is_refused_by_the_tracked_rule_even_when_unlisted(tmp_path):
    """Two layers: with `.git` dropped from protected_paths, .git/config is
    still refused, because git never tracks its own state."""
    agents = _template_agents()
    agents["protected_paths"].pop(".git")
    _policy_tree(tmp_path, agents)
    config = tmp_path / ".git" / "config"
    text = config.read_text(encoding="utf-8")
    spec = {"edits": [{"file": ".git/config", "content": text + "[core]\n"}]}
    with pytest.raises(ar.RefactorError) as exc:
        ar.apply_and_gate(spec, str(tmp_path), gate="none")
    assert "is not a file git tracks" in str(exc.value), str(exc.value)
    assert config.read_text(encoding="utf-8") == text


def test_an_edit_outside_a_git_work_tree_is_refused(tmp_path):
    root = tmp_path / "bare"
    root.mkdir()
    block = json.dumps(
        {
            "agents": _template_agents(),
            "refactor": {"journal_path": ".evidence/refactor-journal.json"},
        }
    )
    (root / "config").mkdir()
    (root / "config" / "project.json").write_text(block, encoding="utf-8")
    module = _plant(root, "m.py", track=False)
    with pytest.raises(ar.RefactorError) as exc:
        ar.apply_and_gate(_edit("m.py"), str(root), gate="none")
    assert "edit 0" in str(exc.value) and "git" in str(exc.value), str(exc.value)
    assert module.read_text(encoding="utf-8") == _KEEP


def test_two_spellings_of_one_file_compose_as_one_file(tmp_path):
    """`src/m.py` and `./src/m.py` are one file, so the second edit composes
    on the first instead of overwriting it from the same original."""
    _policy_tree(tmp_path)
    module = _plant(tmp_path, "src/m.py", "a\nc\n")
    spec = {
        "edits": [
            {"file": "src/m.py", "find": "a", "replace": "A"},
            {"file": "./src/m.py", "find": "c", "replace": "C"},
        ]
    }
    res = ar.apply_and_gate(spec, str(tmp_path), gate="none", allow=["src/m.py"])
    assert res["applied"] is True and res["files"] == ["src/m.py"], res
    assert module.read_text(encoding="utf-8") == "A\nC\n"


@pytest.mark.parametrize(
    "rel",
    ["src/../scripts/check_structure.py", "src/../src/m.py", "<absolute>"],
    ids=["parent-into-a-judge", "parent-back-inside", "absolute-inside-the-root"],
)
def test_a_parent_part_or_absolute_path_is_refused_even_inside_the_root(tmp_path, rel):
    _policy_tree(tmp_path)
    _plant(tmp_path, "src/m.py")
    _plant(tmp_path, "scripts/check_structure.py")
    if rel == "<absolute>":
        rel = str(tmp_path / "src" / "m.py")
    before = _snapshot(tmp_path)
    with pytest.raises(ar.RefactorError) as exc:
        ar.apply_and_gate(_edit(rel), str(tmp_path), gate="none")
    assert "a path with '..' or an absolute path is refused" in str(exc.value)
    assert "edit 0" in str(exc.value)
    assert _snapshot(tmp_path) == before


def _broken(mutate):
    def build(root):
        agents = _template_agents()
        mutate(agents)
        _policy_tree(root, agents)

    return build


def _no_file(root):
    return None


def _no_block(root):
    path = root / "config" / "project.json"
    path.parent.mkdir(parents=True)
    path.write_text("{}", encoding="utf-8")


def _drop_config(agents):
    agents["protected_paths"].pop("config")


_UNUSABLE = {
    "no-config-file": (_no_file, "config/project.json"),
    "no-agents-block": (_no_block, "agents.protected_paths"),
    "empty-protected-paths": (
        _broken(lambda a: a.update(protected_paths={})),
        "agents.protected_paths",
    ),
    "blank-reason": (
        _broken(lambda a: a["protected_names"].update({"AGENTS.md": " "})),
        "agents.protected_names",
    ),
    "parent-part-key": (
        _broken(lambda a: a["protected_paths"].update({"../up": "a reason"})),
        "agents.protected_paths",
    ),
    "config-not-covered": (_broken(_drop_config), "agents.protected_paths"),
}


@pytest.mark.parametrize("case", sorted(_UNUSABLE))
def test_an_unusable_edit_policy_is_a_config_fault(tmp_path, case, capsys):
    build, named = _UNUSABLE[case]
    root = tmp_path / "root"
    root.mkdir()
    build(root)
    module = _plant(root, "src/m.py")
    with pytest.raises(config_loader.ConfigError) as exc:
        ar.load_policy(str(root))
    assert named in str(exc.value), str(exc.value)
    spec_file = tmp_path / "spec.json"
    spec_file.write_text(json.dumps(_edit("src/m.py")), encoding="utf-8")
    before = _snapshot(root)
    code = ar.main(["--spec", str(spec_file), "--root", str(root), "--gate", "none"])
    assert code == ExitCode.CONFIG
    assert named in capsys.readouterr().err
    assert _snapshot(root) == before
    assert module.read_text(encoding="utf-8") == _KEEP


# --- the gate is the caller's, never the spec's ---------------------------------


def _recording_gate(seen):
    def gate_runner(gate, cwd, timeout):
        seen.append(gate)
        return True, "green"

    return gate_runner


def test_a_spec_that_names_a_gate_is_refused_and_the_callers_gate_runs(tmp_path):
    """A spec is model-written, so the gate it names would let the model pick
    its own judge; `"gate": "none"` once applied with no gate at all."""
    f, spec = _spec(tmp_path)
    gated = dict(spec, gate="none")
    before = _snapshot(tmp_path)
    with pytest.raises(ar.RefactorError) as plan:
        ar.plan_edits(gated, str(tmp_path))
    seen = []
    with pytest.raises(ar.RefactorError) as applied:
        ar.apply_and_gate(gated, str(tmp_path), gate_runner=_recording_gate(seen))
    for text in (str(plan.value), str(applied.value)):
        assert "names a gate ('none')" in text, text
        assert "the caller's --gate" in text, text
    spec_file = tmp_path.parent / "gated-spec.json"
    spec_file.write_text(json.dumps(gated), encoding="utf-8")
    argv = ["--spec", str(spec_file), "--root", str(tmp_path)]
    assert ar.main(argv + ["--gate", "none"]) == ExitCode.USAGE
    assert ar.main(argv + ["--dry-run"]) == ExitCode.USAGE
    assert seen == [] and _snapshot(tmp_path) == before

    res = ar.apply_and_gate(spec, str(tmp_path), gate_runner=_recording_gate(seen))
    assert seen == ["verify"] and res["gate"] == "verify" and res["applied"] is True
    assert f.read_text(encoding="utf-8") == "keep = 2\n"


@pytest.mark.parametrize(
    "spec, named",
    [
        ({"edits": [], "notes": "x"}, "'notes'"),
        (
            {"edits": [{"file": "m.py", "find": "a", "replace": "b", "mode": "w"}]},
            "edit 0: unknown key 'mode'",
        ),
    ],
    ids=["unknown-top-level-key", "unknown-edit-key"],
)
def test_a_spec_key_outside_the_closed_vocabulary_is_refused(tmp_path, spec, named):
    _policy_tree(tmp_path)
    _plant(tmp_path, "m.py", "a\n")
    before = _snapshot(tmp_path)
    with pytest.raises(ar.RefactorError) as exc:
        ar.apply_and_gate(spec, str(tmp_path), gate="none")
    assert named in str(exc.value), str(exc.value)
    assert _snapshot(tmp_path) == before


@pytest.mark.parametrize("gate", [None, ""], ids=["none-value", "empty"])
def test_an_absent_gate_is_refused_not_defaulted_from_the_spec(tmp_path, gate):
    f, spec = _spec(tmp_path)
    with pytest.raises(ar.RefactorError) as exc:
        ar.apply_and_gate(spec, str(tmp_path), gate=gate)
    assert "no gate given" in str(exc.value)
    assert f.read_text(encoding="utf-8") == _KEEP


def test_an_edit_outside_the_allowed_files_is_refused(tmp_path):
    _policy_tree(tmp_path)
    a = _plant(tmp_path, "src/a.py")
    b = _plant(tmp_path, "src/b.py")
    before = _snapshot(tmp_path)
    with pytest.raises(ar.RefactorError) as exc:
        ar.apply_and_gate(
            _edit("src/b.py"), str(tmp_path), gate="none", allow=["src/a.py"]
        )
    text = str(exc.value)
    assert "edit 0" in text and "src/b.py" in text, text
    assert "is not a file this run was bound to (--allow src/a.py)" in text, text
    with pytest.raises(ar.RefactorError):
        ar.plan_edits(_edit("src/a.py"), str(tmp_path), allow=[])
    # One allowed edit beside one refused edit refuses the whole spec.
    both = {"edits": _edit("src/a.py")["edits"] + _edit("src/b.py")["edits"]}
    with pytest.raises(ar.RefactorError):
        ar.apply_and_gate(both, str(tmp_path), gate="none", allow=["src/a.py"])
    assert _snapshot(tmp_path) == before

    res = ar.apply_and_gate(
        _edit("./src/a.py"), str(tmp_path), gate="none", allow=["src/a.py"]
    )
    assert res["applied"] is True and a.read_text(encoding="utf-8") == "keep = 2\n"
    # No binding: only the deny floor applies.
    res = ar.apply_and_gate(_edit("src/b.py"), str(tmp_path), gate="none", allow=None)
    assert res["applied"] is True and b.read_text(encoding="utf-8") == "keep = 2\n"


def test_the_cli_binds_the_run_to_its_allow_flags(tmp_path, capsys):
    _policy_tree(tmp_path)
    _plant(tmp_path, "src/a.py")
    b = _plant(tmp_path, "src/b.py")
    spec_file = tmp_path.parent / "allow-spec.json"
    spec_file.write_text(json.dumps(_edit("src/b.py")), encoding="utf-8")
    argv = ["--spec", str(spec_file), "--root", str(tmp_path), "--gate", "none"]
    assert ar.main(argv + ["--allow", "src/a.py"]) == ExitCode.USAGE
    assert "--allow src/a.py" in capsys.readouterr().err
    assert b.read_text(encoding="utf-8") == _KEEP
    assert ar.main(argv + ["--allow", "src/a.py", "--allow", "src/b.py"]) == 0
    assert b.read_text(encoding="utf-8") == "keep = 2\n"


def test_the_cli_defaults_the_gate_to_verify_and_takes_none_only_as_a_flag(
    tmp_path, monkeypatch
):
    seen = []

    def fake(
        load, root, gate, timeout, gate_runner, allow, policy, recovered, **kwargs
    ):
        seen.append(gate)
        return {"practice": "", "gate": gate, "applied": True, "files": []}

    monkeypatch.setattr(ar, "_run", fake)
    spec_file = tmp_path / "spec.json"
    spec_file.write_text(json.dumps(_edit("m.py")), encoding="utf-8")
    argv = ["--spec", str(spec_file), "--root", str(tmp_path)]
    assert ar.main(argv) == 0
    assert ar.main(argv + ["--gate", "none"]) == 0
    assert seen == ["verify", "none"]


def test_the_cli_timeout_is_unset_unless_given(tmp_path, monkeypatch):
    """No --timeout reaches apply_and_gate as None (the configured limit); a
    given one is passed through unchanged."""
    seen = []

    def fake(
        load, root, gate, timeout, gate_runner, allow, policy, recovered, **kwargs
    ):
        seen.append(timeout)
        return {"practice": "", "gate": gate, "applied": True, "files": []}

    monkeypatch.setattr(ar, "_run", fake)
    spec_file = tmp_path / "spec.json"
    spec_file.write_text(json.dumps(_edit("m.py")), encoding="utf-8")
    argv = ["--spec", str(spec_file), "--root", str(tmp_path)]
    assert ar.main(argv) == 0
    assert ar.main(argv + ["--timeout", "42"]) == 0
    assert seen == [None, 42]


@pytest.mark.parametrize(
    "value", ["0", "-3", "604801", "1" + "0" * 400], ids=["0", "-3", "604801", "huge"]
)
def test_a_timeout_outside_its_bound_is_refused_before_any_edit(
    tmp_path, monkeypatch, capsys, value
):
    f, spec = _spec(tmp_path)
    called = []
    monkeypatch.setattr(ar, "apply_and_gate", lambda *a, **k: called.append(a))
    spec_file = tmp_path.parent / ("t%s-spec.json" % value[:12])
    spec_file.write_text(json.dumps(spec), encoding="utf-8")
    argv = ["--spec", str(spec_file), "--root", str(tmp_path), "--timeout", value]
    assert ar.main(argv) == ExitCode.USAGE
    assert called == [] and "--timeout" in capsys.readouterr().err
    assert f.read_bytes() == b"keep = 1\n"


class _Crash(BaseException):
    pass


def _journal(root):
    return root / ".evidence/refactor-journal.json"


def _interrupt(monkeypatch, seam):
    def cut(name):
        if name == seam:
            raise _Crash(name)

    monkeypatch.setattr(ar, "_checkpoint", cut, raising=False)


def test_crlf_original_restored_byte_identical(tmp_path):
    f, spec = _spec(tmp_path)
    original = b"keep = 1\r\nnext = 3\r\n"
    f.write_bytes(original)
    f.chmod(0o751)
    res = ar.apply_and_gate(spec, str(tmp_path), gate_runner=lambda *a: (False, "red"))
    assert res["rolled_back"]
    assert f.read_bytes() == original
    assert f.stat().st_mode & 0o7777 == 0o751


def test_lf_find_keeps_crlf_result(tmp_path):
    f, _ = _spec(tmp_path)
    f.write_bytes(b"keep = 1\r\nnext = 3\r\n")
    spec = _edit("m.py", "keep = 1\nnext", "keep = 2\nnext")
    ar.apply_and_gate(spec, str(tmp_path), gate="none")
    assert f.read_bytes() == b"keep = 2\r\nnext = 3\r\n"


def test_write_failure_replays_all(tmp_path, monkeypatch):
    f, spec = _spec(tmp_path)
    b = _plant(tmp_path, "b.py")
    spec["edits"] += _edit("b.py")["edits"]
    original = [p.read_bytes() for p in (f, b)]

    def fail(name):
        if name == "target:0":
            raise OSError("write failed")

    monkeypatch.setattr(ar, "_checkpoint", fail, raising=False)
    with pytest.raises(OSError, match="write failed"):
        ar.apply_and_gate(spec, str(tmp_path), gate="none")
    assert [p.read_bytes() for p in (f, b)] == original
    assert not _journal(tmp_path).exists()


def test_red_gate_has_complete_journal(tmp_path):
    import base64
    import hashlib

    f, spec = _spec(tmp_path)
    original = f.read_bytes()
    evidence = []

    def red(*args):
        evidence.append(_journal(tmp_path).read_bytes())
        return False, "red"

    res = ar.apply_and_gate(spec, str(tmp_path), gate_runner=red)
    assert len(evidence) == 1, "gate has no durable undo journal"
    journal = json.loads(evidence[0])
    assert journal["state"] == "applied" and res["rolled_back"]
    assert len(journal["targets"]) == 1
    entry = journal["targets"][0]
    assert base64.b64decode(entry["prior"]) == original
    assert entry["prior_sha256"] == hashlib.sha256(original).hexdigest()
    assert entry["intended_sha256"] == hashlib.sha256(b"keep = 2\n").hexdigest()
    assert f.read_bytes() == original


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
def test_crash_cut(tmp_path, monkeypatch, capsys, seam):
    f, spec = _spec(tmp_path)
    b = _plant(tmp_path, "b.py")
    spec["edits"] += _edit("b.py")["edits"]
    original = [p.read_bytes() for p in (f, b)]
    _interrupt(monkeypatch, seam)

    def running(*args):
        raise _Crash("during_gate")

    with pytest.raises(_Crash):
        ar.apply_and_gate(
            spec,
            str(tmp_path),
            gate="check" if seam == "during_gate" else "none",
            gate_runner=running,
        )
    monkeypatch.setattr(ar, "_checkpoint", lambda name: None)
    seen = []
    # A different proposal proves recovery precedes planning.
    other = _plant(tmp_path, "other.py")

    def gate(*args):
        seen.extend(p.read_bytes() for p in (f, b))
        return True, "ok"

    result = ar.apply_and_gate(_edit(other.name), str(tmp_path), gate_runner=gate)
    expected = [b"keep = 2\n"] * 2 if seam == "committed" else original
    assert seen == expected
    assert result["recovered"] == (
        [] if seam in ("before_prepared", "committed") else ["m.py", "b.py"]
    )
    assert not _journal(tmp_path).exists()
    if seam == "committed":
        assert "committed" in capsys.readouterr().err


def test_failed_restore_retains_replay(tmp_path, monkeypatch):
    f, spec = _spec(tmp_path)
    original = f.read_bytes()
    with monkeypatch.context() as restore_patch:
        _fail_restore_writes(restore_patch, [f])
        with pytest.raises(ar.RollbackError):
            ar.apply_and_gate(spec, str(tmp_path))
        assert _journal(tmp_path).exists()
    result = ar.apply_and_gate(
        spec, str(tmp_path), gate_runner=lambda *a: (False, "red")
    )
    assert result["recovered"] == ["m.py"]
    assert f.read_bytes() == original


def test_failed_commit_fsync_and_restore_recover_originals(tmp_path, monkeypatch):
    f, spec = _spec(tmp_path)
    original = b"keep = 1\r\n"
    f.write_bytes(original)
    journal = _journal(tmp_path)
    fsync_dir, publish = ar._fsync_dir, ar._publish
    failed = []
    restores = []

    def fail_commit(directory):
        if (
            directory == journal.parent
            and journal.exists()
            and json.loads(journal.read_bytes())["state"] == "committed"
            and not failed
        ):
            failed.append(directory)
            raise OSError("committed directory fsync failed")
        fsync_dir(directory)

    def fail_restore(path, data, mode):
        if path == f and data == original and failed:
            restores.append(path)
            raise OSError("restore denied")
        publish(path, data, mode)

    with monkeypatch.context() as patch:
        patch.setattr(ar, "_fsync_dir", fail_commit)
        patch.setattr(ar, "_publish", fail_restore)
        with pytest.raises(ar.RollbackError, match="restore denied"):
            ar.apply_and_gate(spec, str(tmp_path), gate="none")
    assert len(failed) == len(restores) == 1
    assert json.loads(journal.read_bytes())["state"] == "applied"
    other = _plant(tmp_path, "other.py")
    result = ar.apply_and_gate(_edit(other.name), str(tmp_path), gate="none")
    assert result["recovered"] == ["m.py"]
    assert f.read_bytes() == original
    assert not journal.exists()


def _child_policy(root, *names):
    """Give the project at *root* the template's child_env block, which a gate
    child's environment is built from, with *names* added."""
    config = root / "config" / "project.json"
    policy = ar.config_loader.read(str(_ROOT))["child_env"]
    policy["names"] = sorted([*policy["names"], *names])
    manifest = json.loads(config.read_text(encoding="utf-8"))
    config.write_text(json.dumps({**manifest, "child_env": policy}), encoding="utf-8")


def test_gate_never_starts_when_process_group_save_fails(tmp_path, monkeypatch):
    import time

    _spec(tmp_path)
    _child_policy(tmp_path)
    marker = tmp_path / "gate-started"
    saves = []

    def fail_save(path, journal):
        saves.append(journal["gate_pgid"])
        deadline = time.monotonic() + 0.5
        while not marker.exists() and time.monotonic() < deadline:
            time.sleep(0.01)
        raise OSError("pgid save failed")

    monkeypatch.setattr(ar, "_save", fail_save)
    with pytest.raises(OSError, match="pgid save failed"):
        ar._gate_process(
            [sys.executable, "-B", "-c", "open('gate-started', 'w').close()"],
            str(tmp_path),
            10,
            path=_journal(tmp_path),
            journal={"state": "applied"},
        )
    assert len(saves) == 1 and saves[0] > 0
    assert not marker.exists(), "gate ran before its process group was durable"


def test_the_gate_runs_on_the_one_make_runner(tmp_path, monkeypatch):
    """The gate held a copy of run_make_target's runner, so a fix to one left
    the other as it was."""
    journal: dict = {"state": "applied"}
    seen = []

    def runner(cmd, cwd, timeout, grace, *, before_exec):
        before_exec(4242)
        seen.append((list(cmd), cwd, timeout, grace))
        return 7, "ran"

    monkeypatch.setattr(ar.run_make_target, "_default_runner", runner)
    _spec(tmp_path)
    _journal(tmp_path).parent.mkdir()
    got = ar._gate_process(
        ["make", "x"], str(tmp_path), 10, path=_journal(tmp_path), journal=journal
    )
    assert got == (7, "ran")
    grace = ar.run_make_target.gate_limits(ar.config_loader.read(str(tmp_path)), 10)[1]
    assert seen == [(["make", "x"], str(tmp_path), 10, grace)]
    assert json.loads(_journal(tmp_path).read_bytes())["gate_pgid"] == 4242


def test_the_gate_gets_the_edited_projects_child_environment(tmp_path, monkeypatch):
    """The copied runner built make's environment from this checkout's
    child_env policy, whatever project --root named."""
    _spec(tmp_path)
    _journal(tmp_path).parent.mkdir()
    _child_policy(tmp_path, "ONLY_THAT_PROJECT")
    monkeypatch.setenv("ONLY_THAT_PROJECT", "named there")
    code, output = ar._gate_process(
        [
            sys.executable,
            "-B",
            "-c",
            "import os; print(os.environ.get('ONLY_THAT_PROJECT'))",
        ],
        str(tmp_path),
        60,
        path=_journal(tmp_path),
        journal={"state": "applied"},
    )
    assert (code, output) == (0, "named there\n")


def test_replay_removes_orphan_temp(tmp_path, monkeypatch):
    f, spec = _spec(tmp_path)
    _interrupt(monkeypatch, "prepared")
    with pytest.raises(_Crash):
        ar.apply_and_gate(spec, str(tmp_path), gate="none")
    orphan = tmp_path / ".refactor-tmp-orphan"
    journal_orphan = _journal(tmp_path).parent / ".refactor-tmp-journal"
    orphan.write_bytes(b"partial")
    journal_orphan.write_bytes(b"partial")
    monkeypatch.setattr(ar, "_checkpoint", lambda name: None)
    ar.apply_and_gate(spec, str(tmp_path), gate="none")
    assert not orphan.exists() and not journal_orphan.exists()
    assert f.read_bytes() == b"keep = 2\n"


def test_second_run_cannot_take_the_lock(tmp_path, capsys):
    import fcntl

    f, spec = _spec(tmp_path)
    journal = _journal(tmp_path)
    journal.parent.mkdir()
    specfile = tmp_path / "spec.json"
    specfile.write_text(json.dumps(spec))
    with open(str(journal) + ".lock", "w") as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        code = ar.main(["--root", str(tmp_path), "--spec", str(specfile), "--json"])
    assert code is ExitCode.FAILED
    captured = capsys.readouterr()
    assert "lock" in captured.err
    assert json.loads(captured.out)["lock_busy"] is True
    assert f.read_bytes() == b"keep = 1\n"


def test_dry_run_creates_no_lock_or_dir(tmp_path, capsys):
    f, spec = _spec(tmp_path)
    specfile = tmp_path / "spec.json"
    specfile.write_text(json.dumps(spec))
    assert (
        ar.main(
            ["--root", str(tmp_path), "--spec", str(specfile), "--dry-run", "--json"]
        )
        is ExitCode.OK
    )
    result = json.loads(capsys.readouterr().out)
    assert result["pending_recovery"] is False
    assert not _journal(tmp_path).parent.exists()
    assert f.read_bytes() == b"keep = 1\n"


@pytest.mark.parametrize(
    "fault",
    [
        "bytes",
        "corrupt",
        "checkout",
        "live_group",
        "nested",
        "invalid_group",
        "duplicate",
    ],
)
def test_journal_conflict_preserves_evidence(tmp_path, monkeypatch, capsys, fault):
    f, spec = _spec(tmp_path)
    _interrupt(monkeypatch, "prepared")
    with pytest.raises(_Crash):
        ar.apply_and_gate(spec, str(tmp_path), gate="none")
    monkeypatch.setattr(ar, "_checkpoint", lambda name: None)
    journal = _journal(tmp_path)
    data = json.loads(journal.read_bytes())
    if fault == "bytes":
        f.write_bytes(b"human edit\r\n")
    elif fault == "corrupt":
        data["targets"][0]["prior"] = "bad"
    elif fault == "checkout":
        data["checkout"] = "/wrong/checkout"
    elif fault == "live_group":
        data["gate_pgid"] = 12345
        monkeypatch.setattr(ar, "_group_alive", lambda group: True, raising=False)
    elif fault == "invalid_group":
        data["gate_pgid"] = 1 << 100
    if fault == "nested":
        journal.write_bytes(b"[" * 2000 + b"0" + b"]" * 2000)
    elif fault == "duplicate":
        journal.write_text(json.dumps(data)[:-1] + ', "state": "prepared"}')
    else:
        journal.write_text(json.dumps(data))
    evidence, target = journal.read_bytes(), f.read_bytes()
    specfile = tmp_path / "spec.json"
    specfile.write_text(json.dumps(spec))
    assert (
        ar.main(["--root", str(tmp_path), "--spec", str(specfile), "--json"])
        is ExitCode.FAILED
    )
    result = json.loads(capsys.readouterr().out)
    assert result["journal_conflict"] is True
    if fault == "live_group":
        assert "12345" in result["error"]
    assert journal.read_bytes() == evidence and f.read_bytes() == target


@pytest.mark.parametrize("fault", ["tracked", "listed", "directory", "git_error"])
def test_unusable_journal_is_config_fault_even_in_dry_run(
    tmp_path, monkeypatch, capsys, fault
):
    f, spec = _spec(tmp_path)
    config = tmp_path / "config/project.json"
    data = json.loads(config.read_bytes())
    if fault == "tracked":
        data["refactor"]["journal_path"] = "m.py"
    elif fault == "listed":
        data["refactor"]["journal_path"] = "unignored/journal.json"
    elif fault == "directory":
        _journal(tmp_path).mkdir(parents=True)
    else:

        def broken(*args):
            raise ar.git_tree.GitFailedError(128, "injected check-ignore error")

        monkeypatch.setattr(ar.git_tree, "is_ignored", broken)
    config.write_text(json.dumps(data))
    specfile = tmp_path / "spec.json"
    specfile.write_text(json.dumps(spec))
    assert (
        ar.main(
            ["--root", str(tmp_path), "--spec", str(specfile), "--dry-run", "--json"]
        )
        is ExitCode.CONFIG
    )
    assert "refactor.journal_path" in capsys.readouterr().err
    assert f.read_bytes() == b"keep = 1\n"
    assert not Path(str(_journal(tmp_path)) + ".lock").exists()


def test_dry_run_pending_journal_reads_no_spec_and_changes_nothing(
    tmp_path, monkeypatch, capsys
):
    f, spec = _spec(tmp_path)
    _interrupt(monkeypatch, "target:0")
    with pytest.raises(_Crash):
        ar.apply_and_gate(spec, str(tmp_path), gate="none")

    def unread(*args):
        raise AssertionError("dry-run read a spec while recovery was pending")

    monkeypatch.setattr(ar, "_load_spec", unread)
    before = _snapshot(tmp_path)
    assert ar.main(["--root", str(tmp_path), "--dry-run", "--json"]) is ExitCode.OK
    assert json.loads(capsys.readouterr().out)["pending_recovery"] is True
    assert _snapshot(tmp_path) == before
    assert f.read_bytes() == b"keep = 2\n"


def test_recovery_precedes_spec_read_and_error_keeps_recovered(
    tmp_path, monkeypatch, capsys
):
    f, spec = _spec(tmp_path)
    _interrupt(monkeypatch, "target:0")
    with pytest.raises(_Crash):
        ar.apply_and_gate(spec, str(tmp_path), gate="none")

    def unread(*args):
        assert f.read_bytes() == b"keep = 1\n"
        raise ValueError("bad next spec")

    monkeypatch.setattr(ar, "_load_spec", unread)
    assert ar.main(["--root", str(tmp_path), "--json"]) is ExitCode.USAGE
    captured = capsys.readouterr()
    result = json.loads(captured.out)
    assert "recovered: m.py" in captured.err
    assert result["recovered"] == ["m.py"] and "bad next spec" in result["error"]
    assert result["applied"] is False
    assert f.read_bytes() == b"keep = 1\n" and not _journal(tmp_path).exists()


def test_default_gate_records_process_group_before_verdict(tmp_path):
    f, spec = _spec(tmp_path)
    config = tmp_path / "config/project.json"
    manifest = json.loads((_ROOT / "config/project.json").read_bytes())
    config.write_text(json.dumps(manifest))
    (tmp_path / "Makefile").write_text(
        "ok: ## [local] Read the running gate journal\n\t@cat .evidence/refactor-journal.json\n"
    )
    _track(tmp_path, "Makefile")
    _git(
        tmp_path,
        "-c",
        "user.name=Test",
        "-c",
        "user.email=test@example.invalid",
        "commit",
        "-qm",
        "seed",
    )
    result = ar.apply_and_gate(spec, str(tmp_path), gate="ok", timeout=10)
    assert result["applied"] is True, result
    during = json.loads(result["gate_output"])
    assert during["state"] == "applied" and during["gate_pgid"] > 0
    assert f.read_bytes() == b"keep = 2\n"
    assert not _journal(tmp_path).exists()


@pytest.mark.parametrize("absence", ["prior", "intended"])
def test_replay_handles_absent_original_or_deleted_target(
    tmp_path, monkeypatch, absence
):
    import base64

    f, spec = _spec(tmp_path)
    original = f.read_bytes()
    _interrupt(monkeypatch, "prepared")
    with pytest.raises(_Crash):
        ar.apply_and_gate(spec, str(tmp_path), gate="none")
    monkeypatch.setattr(ar, "_checkpoint", lambda name: None)
    journal = _journal(tmp_path)
    data = json.loads(journal.read_bytes())
    entry = data["targets"][0]
    if absence == "prior":
        entry["prior"] = entry["prior_sha256"] = None
        f.write_bytes(b"keep = 2\n")
    else:
        entry["intended_sha256"] = None
        f.unlink()
        assert base64.b64decode(entry["prior"]) == original
    journal.write_text(json.dumps(data))
    other = _plant(tmp_path, "other.py")
    result = ar.apply_and_gate(_edit(other.name), str(tmp_path), gate="none")
    assert result["recovered"] == ["m.py"]
    if absence == "prior":
        assert not f.exists()
    else:
        assert f.read_bytes() == original
    assert not journal.exists()


@pytest.mark.parametrize("source", ["original", "intended"])
def test_mixed_newlines_refused_before_publication(tmp_path, source):
    f, spec = _spec(tmp_path)
    original = b"keep = 1\r\nnext = 3\n" if source == "original" else b"keep = 1\n"
    f.write_bytes(original)
    if source == "intended":
        spec = {"edits": [{"file": "m.py", "content": "keep = 2\rnext = 3\n"}]}
    with pytest.raises(ar.RefactorError, match="newline"):
        ar.apply_and_gate(spec, str(tmp_path), gate="none")
    assert f.read_bytes() == original and not _journal(tmp_path).exists()


def _main_status(argv):
    """Return the CLI status, including argparse's process exit."""
    try:
        return ar.main(argv)
    except SystemExit as exc:
        return exc.code


@pytest.mark.parametrize("seam", [None, "target:0", "committed"])
def test_explicit_recover_reads_no_spec(tmp_path, monkeypatch, capsys, seam):
    f, spec = _spec(tmp_path)
    if seam:
        _interrupt(monkeypatch, seam)
        with pytest.raises(_Crash):
            ar.apply_and_gate(spec, str(tmp_path), gate="none")

    def no_spec(path):
        raise AssertionError("explicit recovery read a spec")

    monkeypatch.setattr(ar, "_load_spec", no_spec)
    code = _main_status(["--root", str(tmp_path), "--recover", "--json"])
    assert code == ExitCode.OK
    result = json.loads(capsys.readouterr().out)
    assert result["recovered"] == (["m.py"] if seam == "target:0" else [])
    assert f.read_bytes() == (b"keep = 2\n" if seam == "committed" else b"keep = 1\n")
    assert not _journal(tmp_path).exists()


@pytest.mark.parametrize("confirmed", [False, True])
def test_human_discard_requires_yes_and_preserves_targets(
    tmp_path, monkeypatch, capsys, confirmed
):
    f, spec = _spec(tmp_path)
    _interrupt(monkeypatch, "target:0")
    with pytest.raises(_Crash):
        ar.apply_and_gate(spec, str(tmp_path), gate="none")
    journal = _journal(tmp_path)
    journal.write_bytes(b"corrupt human evidence")
    evidence, target = journal.read_bytes(), f.read_bytes()
    args = ["--root", str(tmp_path), "--discard-journal", "--json"]
    if confirmed:
        args.append("--yes")
    code = _main_status(args)
    assert code == (ExitCode.OK if confirmed else ExitCode.USAGE)
    assert f.read_bytes() == target
    if confirmed:
        assert json.loads(capsys.readouterr().out)["discarded_journal"] is True
        assert not journal.exists()
    else:
        assert "--yes" in capsys.readouterr().err
        assert journal.read_bytes() == evidence


def test_conflict_names_confirmed_discard_remedy(tmp_path, monkeypatch, capsys):
    f, spec = _spec(tmp_path)
    _interrupt(monkeypatch, "target:0")
    with pytest.raises(_Crash):
        ar.apply_and_gate(spec, str(tmp_path), gate="none")
    f.write_bytes(b"human change\n")
    assert ar.main(["--root", str(tmp_path), "--json"]) == ExitCode.FAILED
    result = json.loads(capsys.readouterr().out)
    assert str(_journal(tmp_path)) in result["error"]
    assert "--discard-journal --yes" in result["error"]


def test_failed_applied_resave_still_restores(tmp_path, monkeypatch):
    f, spec = _spec(tmp_path)
    original = f.read_bytes()
    save = ar._save
    failures = []

    def fail_saves(path, journal):
        if journal["state"] == "committed" or failures:
            if journal["state"] == "committed":
                save(path, journal)
            failures.append(journal["state"])
            raise OSError("journal save denied")
        save(path, journal)

    monkeypatch.setattr(ar, "_save", fail_saves)
    with pytest.raises(OSError, match="journal save denied"):
        ar.apply_and_gate(spec, str(tmp_path), gate="none")
    assert failures == ["committed", "applied"]
    assert f.read_bytes() == original, "failed applied re-save skipped restoration"
    assert not _journal(tmp_path).exists()


@pytest.mark.parametrize("failed_index", [0, 1])
@pytest.mark.parametrize("explicit", [False, True])
def test_failed_resave_and_partial_restore_refuses_recovery(
    tmp_path, monkeypatch, capsys, failed_index, explicit
):
    f, spec = _spec(tmp_path)
    b = _plant(tmp_path, "b.py")
    spec["edits"] += _edit("b.py")["edits"]
    targets = [f, b]
    originals = [p.read_bytes() for p in targets]
    save, publish = ar._save, ar._publish
    failures, restores = [], []

    def fail_saves(path, journal):
        if journal["state"] == "committed" or failures:
            if journal["state"] == "committed":
                save(path, journal)
            failures.append(journal["state"])
            raise OSError("journal save denied")
        save(path, journal)

    def fail_restore(path, data, mode):
        if path in targets and data == originals[targets.index(path)]:
            restores.append(path)
            if path == targets[failed_index]:
                raise OSError("restore denied")
        publish(path, data, mode)

    with monkeypatch.context() as patch:
        patch.setattr(ar, "_save", fail_saves)
        patch.setattr(ar, "_publish", fail_restore)
        with pytest.raises(ar.RollbackError, match="restore denied"):
            ar.apply_and_gate(spec, str(tmp_path), gate="none")
    assert failures == ["committed", "applied"]
    assert restores == targets
    current = [p.read_bytes() for p in targets]
    assert current[failed_index] == b"keep = 2\n"
    assert current[1 - failed_index] == originals[1 - failed_index]
    journal = _journal(tmp_path)
    evidence = journal.read_bytes()
    assert json.loads(evidence)["state"] == "committed"

    other = _plant(tmp_path, "other.py")
    monkeypatch.setattr(ar, "_load_spec", lambda path: _edit(other.name))
    args = ["--root", str(tmp_path), "--json", "--gate", "none"]
    if explicit:
        args.append("--recover")
    code = ar.main(args)
    assert code == ExitCode.FAILED
    assert journal.read_bytes() == evidence
    result = json.loads(capsys.readouterr().out)
    assert result["journal_conflict"] is True
    assert targets[1 - failed_index].name in result["error"]
    assert [p.read_bytes() for p in targets] == current


def test_committed_recovery_cleans_only_matching_targets(tmp_path, monkeypatch, capsys):
    f, spec = _spec(tmp_path)
    b = _plant(tmp_path, "b.py")
    spec["edits"] += _edit("b.py")["edits"]
    _interrupt(monkeypatch, "committed")
    with pytest.raises(_Crash):
        ar.apply_and_gate(spec, str(tmp_path), gate="none")
    journal = _journal(tmp_path)
    assert json.loads(journal.read_bytes())["state"] == "committed"
    assert [p.read_bytes() for p in (f, b)] == [b"keep = 2\n"] * 2

    assert ar.main(["--root", str(tmp_path), "--recover", "--json"]) == ExitCode.OK
    assert json.loads(capsys.readouterr().out)["recovered"] == []
    assert not journal.exists()
    assert [p.read_bytes() for p in (f, b)] == [b"keep = 2\n"] * 2


@pytest.mark.parametrize("extra", [0, 1], ids=["at-limit", "past-limit"])
def test_journal_depth_boundary(tmp_path, monkeypatch, extra):
    depth = config_loader.JSON_MAX_DEPTH + extra
    monkeypatch.setattr(ar, "_identity", lambda root: {})
    data = {
        "schema": 1,
        "checkout": {},
        "state": "prepared",
        "temp_prefix": ".refactor-tmp-",
        "directories": ["."],
        "targets": [
            {
                "path": "missing.py",
                "prior": None,
                "prior_sha256": ar._hash(None),
                "mode": 0o644,
                "intended_sha256": None,
            }
        ],
    }
    path = tmp_path / "journal.json"
    path.write_text(
        json.dumps(data)[:-1]
        + ', "extra":'
        + "[" * (depth - 1)
        + "0"
        + "]" * (depth - 1)
        + "}",
        encoding="utf-8",
    )
    if extra:
        with pytest.raises(ar.JournalConflict) as caught:
            ar._validated(path, str(tmp_path))
        assert str(caught.value) == (
            f"{path}: JSON nesting exceeds keel's limit; preserve the journal and "
            "reconcile the evidence before retrying; a human may abandon recovery "
            "with --discard-journal --yes (keeps current targets)"
        )
    else:
        assert ar._validated(path, str(tmp_path))["targets"] == data["targets"]


@pytest.mark.parametrize("extra", [0, 1, 10000])
def test_edit_spec_json_depth_boundary(tmp_path, monkeypatch, capsys, extra):
    depth = config_loader.JSON_MAX_DEPTH + extra
    text = '{"pad":' + "[" * (depth - 1) + "0" + "]" * (depth - 1) + "}"
    path = tmp_path / "spec.json"
    path.write_text(text)
    if extra:
        with pytest.raises(ar.RefactorError) as caught:
            ar._load_spec(str(path))
        assert str(caught.value) == "spec JSON is nested too deeply"
        monkeypatch.setattr(ar, "_journal_path", lambda root: tmp_path / "journal.json")
        assert (
            ar.main(["--root", str(tmp_path), "--spec", str(path), "--json"])
            == ExitCode.USAGE
        )
        output = capsys.readouterr()
        refusal = json.loads(output.out)
        assert refusal["error"] == "spec JSON is nested too deeply"
        assert refusal["recovered"] == []
        assert (
            output.err
            == "apply_refactor: the edit spec was refused after startup recovery: spec JSON is nested too deeply; correct the spec and run it again\n"
        )
    else:
        assert ar._load_spec(str(path)) == json.loads(text)


def test_main_does_not_mislabel_internal_recursion(tmp_path, monkeypatch):
    def run(*args, **kwargs):
        raise RecursionError("internal recursion")

    monkeypatch.setattr(ar, "_run", run)
    with pytest.raises(RecursionError, match="internal recursion"):
        ar.main(["--root", str(tmp_path), "--json"])


# --- the same spec twice leaves one edit ----------------------------------------


def _edits(*pairs):
    return {"edits": [{"file": "src/m.py", "find": f, "replace": r} for f, r in pairs]}


@pytest.mark.parametrize(
    "before, pairs",
    [
        ("import os\n", [("import os\n", "import os\nimport sys\n")]),
        ("def f():\n    pass\n", [("def f():", "@cached\ndef f():")]),
        ("x = 1\n", [("x = 1", "if a:\n    x = 1\n")]),
        # The first edit's own replacement is changed by the second, so neither
        # edit alone shows that the pair already landed.
        ("x\n", [("x", "x y"), ("y", "z")]),
        ("a\r\nb\r\n", [("a\n", "a\nnew\n")]),
    ],
    ids=["after", "before", "around", "chained", "crlf"],
)
def test_the_same_spec_twice_leaves_one_edit(tmp_path, before, pairs):
    _policy_tree(tmp_path)
    root = tmp_path
    target = root / "src" / "m.py"
    target.parent.mkdir(exist_ok=True)
    target.write_bytes(before.encode())
    _track(root, "src/m.py")
    spec = _edits(*pairs)

    ((path, _old, new),) = ar.plan_edits(spec, str(root))
    target.write_text(new, encoding="utf-8")

    with pytest.raises(ar.RefactorError, match="already"):
        ar.plan_edits(spec, str(root))


@pytest.mark.parametrize(
    "before, pairs, after",
    [
        # A swap's output reads as its own input, and it is a first apply.
        ("a b\n", [("a", "t"), ("b", "a"), ("t", "b")], "b a\n"),
        ("x = 1\ny = 2\n", [("x = 1", "x = 1\nz = 3")], "x = 1\nz = 3\ny = 2\n"),
        # The replacement stands elsewhere and not around the anchor.
        ("log(b)\nb = 1\n", [("b = 1", "log(b)")], "log(b)\nlog(b)\n"),
        # A longer anchor repeats an insertion on purpose.
        ("add(1)\n", [("add(1)\n", "add(1)\nadd(1)\n")], "add(1)\nadd(1)\n"),
    ],
    ids=["swap", "insert", "elsewhere", "repeat"],
)
def test_a_first_apply_is_never_taken_for_a_second(tmp_path, before, pairs, after):
    _policy_tree(tmp_path)
    root = tmp_path
    target = root / "src" / "m.py"
    target.parent.mkdir(exist_ok=True)
    target.write_text(before, encoding="utf-8")
    _track(root, "src/m.py")
    ((_path, _old, new),) = ar.plan_edits(_edits(*pairs), str(root))
    assert new == after
