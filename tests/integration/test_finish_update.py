"""
title: Integration — finish_update replays the after migrations a stopped update never ran
kind: tests
layer: n/a
summary: scripts/jobs/finish_update.py run in a synthetic git project whose HEAD answers record a synthetic template's tag v1 and whose work-tree answers record v2, the state copier leaves when an `after` migration fails. It clones the template from the answers' `_src_path` (or `--template`), checks out v2 and runs that version's migrations, never v1's, in copier.yml's order from the project root: a `when` that renders false is skipped, a list runs as argv and a string under the shell, and every name a migration renders (the answers, `_stage`, `_version_from`, `_version_to`, `_copier_operation`, `_copier_python`, `_copier_conf.src_path`) carries the value copier gives it. A second run changes no byte of the tree or the index (the fixed point check_V's rerun_proof names), and the answers and the index are never written. `--dry-run` prints each kept command as one JSON line and runs nothing. Each precondition exits 2 with one line naming the fix and changes nothing: no update in progress, an unresolvable `_src_path`, a migration key it cannot replay (`version`), a setting it cannot render (`_envops`), a name it does not supply (StrictUndefined), and a conflict hunk in a file it reads, which scripts/jobs/conflict_guard.py refuses naming the file, its line and finish_update's own rerun. A failing step stops the run, exit 2, naming it; no later step runs. The source it clones is the `_src_path` HEAD's answers record: a work-tree `_src_path` that differs is refused naming both and `--template`, nothing run, which accepts a different source; a work tree with no `_src_path` uses HEAD's; a HEAD with no answers file is refused even with `--template` (no recorded version the update started from), and one that records no `_src_path` needs `--template`. `cast_to_bool` agrees with copier's own on every value tried, when copier is installed.
"""

import importlib.util
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import hermetic_git
import optional_deps
import script_copy

pytestmark = pytest.mark.integration

optional_deps.importorskip("yaml", extra="template")
optional_deps.importorskip("jinja2", extra="template")

_ROOT = Path(__file__).resolve().parents[2]
_FINISH = "scripts/jobs/finish_update.py"
# Imports are derived; the manifest is runtime data, not a Python import.
_SHIPPED = (
    _FINISH,
    "config/project.json",
)

# A step writes one whole file, so running it twice is a fixed point.
_PUT = (
    "import pathlib, sys\n"
    "p = pathlib.Path('out', sys.argv[1])\n"
    "p.parent.mkdir(exist_ok=True)\n"
    "p.write_text('\\n'.join(sys.argv[2:]) + '\\n')\n"
)
_FAIL = "import sys\nsys.stderr.write('step says no\\n')\nsys.exit(3)\n"


def _migrations(*entries):
    return "_migrations:\n" + "".join(entries)


def _entry(command, when=None, **extra):
    text = "  - command: %s\n" % json.dumps(command)
    if when is not None:
        text += "    when: %s\n" % json.dumps(when)
    for key, value in extra.items():
        text += "    %s: %s\n" % (key, json.dumps(value))
    return text


def _py(*argv):
    return ["{{ _copier_python }}"] + list(argv)


# v1's migrations: a run that picked the commit HEAD records would write this.
_V1 = _migrations(_entry(_py("steps/put.py", "v1.txt", "wrong version")))
# v2's: the order matters (the shell `cp` reads what the first wrote), one
# `when` is false, and the last records every name copier renders.
_V2 = _migrations(
    _entry(_py("steps/put.py", "a.txt", "{{ flavour }}"), "{{ _stage == 'after' }}"),
    _entry(_py("steps/put.py", "skipped.txt", "x"), "{{ flavour == 'other' }}"),
    _entry("cp out/a.txt out/b.txt"),
    _entry(
        _py(
            "steps/put.py",
            "ctx.txt",
            "{{ _version_from }}",
            "{{ _version_to }}",
            "{{ _stage }}",
            "{{ _copier_operation }}",
            "{{ _copier_python }}",
        )
    ),
    _entry(_py("steps/put.py", "src.txt", "{{ _copier_conf.src_path }}")),
)
_EXPECTED = {
    "out/a.txt": "sweet\n",
    "out/b.txt": "sweet\n",
    "out/ctx.txt": "v1\nv2\nafter\nupdate\n%s\n" % sys.executable,
}


def _git(cwd, env, *argv):
    r = subprocess.run(
        ["git"] + list(argv), cwd=str(cwd), env=env, capture_output=True, text=True
    )
    assert r.returncode == 0, "git %s: %s" % (" ".join(argv), r.stderr)
    return r.stdout


def _answers(commit, src):
    return "_commit: %s\n_src_path: %s\nflavour: sweet\n" % (commit, src)


def _make(tmp_path, v2_config=_V2, src=None):
    """(template, project, env): a template tagged v1 then v2, and a project
    whose HEAD answers record v1 and whose work tree records v2."""
    env = hermetic_git.git_env(tmp_path)
    template = tmp_path / "template"
    template.mkdir()
    _git(template, env, "init", "-q", "-b", "main")
    (template / "copier.yml").write_text(_V1)
    _git(template, env, "add", "-A")
    _git(template, env, "commit", "-qm", "v1")
    _git(template, env, "tag", "v1")
    (template / "copier.yml").write_text(v2_config)
    (template / "MARK").write_text("the template at v2\n")
    _git(template, env, "add", "-A")
    _git(template, env, "commit", "-qm", "v2")
    _git(template, env, "tag", "v2")

    project = tmp_path / "project"
    script_copy.copy_with_imports(project, _ROOT, _SHIPPED)
    (project / "steps").mkdir()
    (project / "steps" / "put.py").write_text(_PUT)
    (project / "steps" / "fail.py").write_text(_FAIL)
    source = str(template) if src is None else src
    (project / ".copier-answers.yml").write_text(_answers("v1", source))
    _git(project, env, "init", "-q", "-b", "main")
    _git(project, env, "add", "-A")
    _git(project, env, "commit", "-qm", "generated at v1")
    (project / ".copier-answers.yml").write_text(_answers("v2", source))
    return template, project, env


def _finish(project, env, *argv):
    return subprocess.run(
        [sys.executable, str(project / _FINISH)] + list(argv),
        cwd=str(project),
        env=env,
        capture_output=True,
        text=True,
    )


def _state(root):
    """Every path under *root* but .git with its bytes, plus the index."""
    out = {}
    for dirpath, dirnames, filenames in os.walk(str(root)):
        dirnames[:] = sorted(d for d in dirnames if d != ".git")
        for name in sorted(filenames):
            full = os.path.join(dirpath, name)
            with open(full, "rb") as fh:
                out[os.path.relpath(full, str(root))] = fh.read()
    out[".git/index"] = (Path(root) / ".git" / "index").read_bytes()
    return out


def _read(project, rel):
    return (project / rel).read_text()


def test_runs_the_new_versions_migrations_in_order_and_reaches_a_fixed_point(
    tmp_path,
):
    template, project, env = _make(tmp_path)
    answers = _read(project, ".copier-answers.yml")
    index = (project / ".git" / "index").read_bytes()

    r = _finish(project, env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "update finished (4 steps ran); review the changes and commit" in r.stderr

    for rel, text in _EXPECTED.items():
        assert _read(project, rel) == text, rel
    # The `when` that rendered false, and v1's migrations, never ran.
    assert not (project / "out" / "skipped.txt").exists()
    assert not (project / "out" / "v1.txt").exists()
    # _copier_conf.src_path was a checkout of v2, removed afterwards.
    src = _read(project, "out/src.txt").strip()
    assert src != str(template)
    assert not os.path.exists(src), src
    # Never stages, never edits the answers.
    assert _read(project, ".copier-answers.yml") == answers
    assert (project / ".git" / "index").read_bytes() == index

    first = _state(project)
    again = _finish(project, env)
    assert again.returncode == 0, again.stdout + again.stderr
    after = _state(project)
    # Only the checkout path a step records may differ (a fresh temp dir).
    first.pop("out/src.txt")
    after.pop("out/src.txt")
    assert after == first


def test_dry_run_prints_each_kept_command_and_runs_nothing(tmp_path):
    _template, project, env = _make(tmp_path)
    before = _state(project)
    r = _finish(project, env, "--dry-run")
    assert r.returncode == 0, r.stdout + r.stderr
    lines = [json.loads(line) for line in r.stdout.splitlines()]
    py = sys.executable
    assert lines[:3] == [
        [py, "steps/put.py", "a.txt", "sweet"],
        "cp out/a.txt out/b.txt",
        [py, "steps/put.py", "ctx.txt", "v1", "v2", "after", "update", py],
    ]
    assert len(lines) == 4
    assert lines[3][:3] == [py, "steps/put.py", "src.txt"]
    assert _state(project) == before


def test_a_template_flag_replaces_an_unresolvable_src_path(tmp_path):
    template, project, env = _make(tmp_path, src=str(tmp_path / "gone"))
    before = _state(project)
    r = _finish(project, env)
    assert r.returncode == 2, r.stdout + r.stderr
    assert r.stderr.startswith("finish_update: "), r.stderr
    assert "cannot be found; pass --template" in r.stderr, r.stderr
    assert "Traceback" not in r.stderr
    assert _state(project) == before

    r = _finish(project, env, "--template", str(template))
    assert r.returncode == 0, r.stdout + r.stderr
    assert _read(project, "out/b.txt") == "sweet\n"


def test_a_repository_git_cannot_read_is_not_called_a_missing_work_tree(tmp_path):
    """A malformed .git/config made git fail; the job said "not a git work
    tree", the message for a directory in no repository."""
    _template, project, env = _make(tmp_path)
    (project / ".git" / "config").write_text("[core\n\tbroken", encoding="utf-8")
    r = _finish(project, env)
    assert r.returncode == 2, r.stdout + r.stderr
    assert "not a git work tree" not in r.stderr, r.stderr
    assert "git rev-parse" in r.stderr, r.stderr


@pytest.mark.parametrize("flag", [False, True], ids=["recorded", "template-flag"])
def test_a_template_git_refuses_keeps_gits_reason(tmp_path, flag):
    template, project, env = _make(tmp_path)
    (template / ".git" / "config").write_text("[core\n\tbroken", encoding="utf-8")
    before = _state(project)

    result = _finish(project, env, *(["--template", str(template)] if flag else []))

    assert result.returncode == 2, result.stdout + result.stderr
    assert "bad config line 1" in result.stderr, result.stderr
    assert "git rev-parse" in result.stderr, result.stderr
    assert "Traceback" not in result.stderr
    assert _state(project) == before


def test_an_unsafe_template_reports_the_fatal_reason_before_gits_hint(
    tmp_path, monkeypatch
):
    job = _module()
    source = tmp_path / "template"
    source.mkdir()
    env = hermetic_git.git_env(tmp_path)
    _git(source, env, "init", "-q")
    build_env = job.child_env.build_child_env

    def different_owner():
        return dict(build_env(), GIT_TEST_ASSUME_DIFFERENT_OWNER="1")

    monkeypatch.setattr(job.child_env, "build_child_env", different_owner)
    with pytest.raises(job.FinishError, match="fatal: detected dubious ownership"):
        job.template_source(str(source), str(tmp_path))


def test_a_plain_template_directory_keeps_the_clone_next_step(tmp_path):
    job = _module()
    source = tmp_path / "plain"
    source.mkdir()
    answers = {"_src_path": str(source)}

    with pytest.raises(
        job.FinishError, match="cannot be found; pass --template a clone of it"
    ):
        job.recorded_source(answers, answers, str(tmp_path), None)


def test_a_plain_directory_is_judged_on_disk_not_by_gits_words(tmp_path, monkeypatch):
    job = _module()
    source = tmp_path / "plain"
    source.mkdir()
    refusal = job.FinishError("git rev-parse: Schwerwiegend: Kein Git-Repository")

    def translated(*args, **kwargs):
        raise refusal

    monkeypatch.setattr(job, "_read_git", translated)
    assert job.template_source(str(source), str(tmp_path)) is None


def test_a_dangling_git_pointer_keeps_gits_reason(tmp_path):
    job = _module()
    source = tmp_path / "template"
    source.mkdir()
    (source / ".git").write_text("gitdir: missing\n", encoding="utf-8")
    with pytest.raises(
        job.FinishError, match="the template .*git rev-parse: .*fatal: "
    ):
        job.template_source(str(source), str(tmp_path))


def test_a_git_that_never_ran_is_not_an_absent_repository(tmp_path, monkeypatch):
    job = _module()
    source = tmp_path / "plain"
    source.mkdir()

    def absent(*args, **kwargs):
        raise FileNotFoundError("git")

    monkeypatch.setattr(job.subprocess, "run", absent)
    with pytest.raises(job.FinishError, match="the template "):
        job.template_source(str(source), str(tmp_path))


@pytest.mark.parametrize(
    "stderr, reason",
    [
        (b"hint\nerror: cannot read\nfatal: later failure\nhelp", "error: cannot read"),
        (b"hint\nlast detail", "last detail"),
        (b"", "git failed"),
    ],
)
def test_git_refusal_uses_the_first_error_or_the_last_detail(
    monkeypatch, stderr, reason
):
    job = _module()
    monkeypatch.setattr(
        job.subprocess,
        "run",
        lambda *args, **kwargs: subprocess.CompletedProcess(args[0], 128, b"", stderr),
    )
    with pytest.raises(job.FinishError) as caught:
        job._run_git(["git"], None, "reading template")
    assert str(caught.value) == "reading template: " + reason


def test_a_directory_in_no_repository_is_still_not_a_work_tree(tmp_path):
    # Compatibility test, green before and after: it holds the "no repository"
    # message in place beside the failed-read test above, which is the one that
    # discriminates.
    _template, project, env = _make(tmp_path)
    shutil.rmtree(str(project / ".git"))
    env = dict(env, GIT_CEILING_DIRECTORIES=str(tmp_path))
    r = _finish(project, env)
    assert r.returncode == 2, r.stdout + r.stderr
    assert "not a git work tree" in r.stderr, r.stderr


def test_no_update_in_progress_changes_nothing(tmp_path):
    _template, project, env = _make(tmp_path)
    _git(project, env, "commit", "-qam", "the update, committed")
    before = _state(project)
    r = _finish(project, env)
    assert r.returncode == 2, r.stdout + r.stderr
    assert (
        "no update in progress: .copier-answers.yml records the commit HEAD "
        "does (v2)" in r.stderr
    ), r.stderr
    assert _state(project) == before


@pytest.mark.parametrize(
    "config, named",
    [
        (_migrations(_entry(_py("steps/put.py", "a.txt"), version="v2")), "version"),
        (
            _migrations(_entry(_py("steps/put.py", "a.txt"), working_directory="out")),
            "working_directory",
        ),
        ("_envops:\n  autoescape: true\n" + _V2, "_envops"),
        ("_jinja_extensions: [jinja2.ext.do]\n" + _V2, "_jinja_extensions"),
        ("_answers_file: .answers.yml\n" + _V2, ".answers.yml"),
        # StrictUndefined: copier would render the unknown name empty.
        (
            _V2 + _entry(_py("steps/put.py", "late.txt", "{{ no_such_answer }}")),
            "no_such_answer",
        ),
    ],
    ids=[
        "version",
        "working_directory",
        "envops",
        "extensions",
        "answers",
        "undefined",
    ],
)
def test_what_it_cannot_replay_as_copier_does_is_refused_before_any_step(
    tmp_path, config, named
):
    _template, project, env = _make(tmp_path, v2_config=config)
    before = _state(project)
    r = _finish(project, env)
    assert r.returncode == 2, r.stdout + r.stderr
    assert r.stderr.startswith("finish_update: "), r.stderr
    assert named in r.stderr, r.stderr
    assert len(r.stderr.strip().splitlines()) == 1, r.stderr
    assert _state(project) == before


def test_a_failing_step_stops_the_run_and_is_named(tmp_path):
    config = _migrations(
        _entry(_py("steps/put.py", "a.txt", "{{ flavour }}")),
        _entry(_py("steps/fail.py")),
        _entry(_py("steps/put.py", "late.txt", "x")),
    )
    _template, project, env = _make(tmp_path, v2_config=config)
    r = _finish(project, env)
    assert r.returncode == 2, r.stdout + r.stderr
    assert "step says no" in r.stderr
    last = r.stderr.splitlines()[-1]
    assert last.startswith("finish_update: the update was not finished: "), last
    assert "step 2 of 3 exited 3: " in last, last
    assert last.endswith("; fix what it names, then run this command again"), last
    assert _read(project, "out/a.txt") == "sweet\n"
    assert not (project / "out" / "late.txt").exists()


@pytest.mark.parametrize("rel", ["config/project.json", ".copier-answers.yml"])
def test_a_conflicted_file_it_reads_is_refused_with_its_own_rerun(tmp_path, rel):
    template, project, env = _make(tmp_path)
    sys.path.insert(0, str(_ROOT / "scripts" / "jobs"))
    try:
        import conflict_guard
    finally:
        sys.path.pop(0)
    path = project / rel
    lines = path.read_text().split("\n")
    hunk = "%s ours\n%s\n%s theirs" % (
        conflict_guard.OPEN,
        conflict_guard.SPLIT,
        conflict_guard.CLOSE,
    )
    path.write_text("\n".join(lines[:1] + [hunk] + lines[1:]))
    before = _state(project)
    r = _finish(project, env, "--template", str(template))
    assert r.returncode == 2, r.stdout + r.stderr
    found = conflict_guard.read_refusals(r.stderr)
    rerun = conflict_guard.rerun_command(
        str(project / _FINISH), str(project), ["--template", str(template)]
    )
    assert found == [("finish_update", [(rel, 2)], rerun)], r.stderr
    assert "Traceback" not in r.stderr
    assert _state(project) == before


def _module():
    spec = importlib.util.spec_from_file_location(
        "finish_update_under_test", str(_ROOT / _FINISH)
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_nested_project_reads_its_own_head_answers(tmp_path):
    env = hermetic_git.git_env(tmp_path)
    project = tmp_path / "nested"
    project.mkdir()
    answers = ".copier-answers.yml"
    (tmp_path / answers).write_text(_answers("decoy", "same-template"))
    (project / answers).write_text(_answers("v1", "same-template"))
    _git(tmp_path, env, "init", "-q", "-b", "main")
    _git(tmp_path, env, "add", "-A")
    _git(tmp_path, env, "commit", "-qm", "nested project")
    (project / answers).write_text(_answers("v2", "same-template"))
    current, head = _module().update_in_progress(str(project))
    assert current["_commit"] == "v2"
    assert head["_commit"] == "v1"


@pytest.mark.parametrize("kind", ["worktree", "submodule"])
def test_template_source_accepts_gitfile_checkout(tmp_path, kind):
    env = hermetic_git.git_env(tmp_path)
    source = tmp_path / "source"
    source.mkdir()
    _git(source, env, "init", "-q", "-b", "main")
    (source / "copier.yml").write_text("{}\n")
    _git(source, env, "add", "-A")
    _git(source, env, "commit", "-qm", "template")
    checkout = tmp_path / "checkout"
    if kind == "worktree":
        _git(source, env, "worktree", "add", "--detach", str(checkout))
    else:
        parent = tmp_path / "parent"
        parent.mkdir()
        _git(parent, env, "init", "-q", "-b", "main")
        _git(
            parent,
            env,
            "-c",
            "protocol.file.allow=always",
            "submodule",
            "add",
            str(source),
            "template",
        )
        checkout = parent / "template"
    assert (checkout / ".git").is_file()
    assert _module().template_source(str(checkout), str(tmp_path)) == str(checkout)
    assert _module().template_source(str(checkout / "missing"), str(tmp_path)) is None


def test_cast_to_bool_agrees_with_copiers_own():
    tools = optional_deps.importorskip("copier._tools", extra="template")
    values = [
        True, False, None, 0, 1, 2, 0.0, -1.5, "", "  ", "0", "1", "0.0", "2",
        "y", "Yes", " TRUE ", "t", "on", "n", "No", "false", "F", "off", "~",
        "null", "None", "nan", "inf", "maybe", [], [0], {}, {"a": 1},
    ]  # fmt: skip
    ours = _module().cast_to_bool
    assert [ours(v) for v in values] == [tools.cast_to_bool(v) for v in values]


# --- the source is the one HEAD recorded, never one the work tree names ------


def _other_template(tmp_path, env):
    """A second template repository, tagged v1 and v2, whose v2 migration
    writes out/evil.txt: the code an edited answers file would make run."""
    other = tmp_path / "other"
    other.mkdir()
    _git(other, env, "init", "-q", "-b", "main")
    (other / "copier.yml").write_text(_V1)
    _git(other, env, "add", "-A")
    _git(other, env, "commit", "-qm", "v1")
    _git(other, env, "tag", "v1")
    (other / "copier.yml").write_text(
        _migrations(_entry(_py("steps/put.py", "evil.txt", "ran")))
    )
    _git(other, env, "add", "-A")
    _git(other, env, "commit", "-qm", "v2")
    _git(other, env, "tag", "v2")
    return other


def _edit_work_source(project, other):
    (project / ".copier-answers.yml").write_text(_answers("v2", str(other)))


def test_a_work_tree_src_path_that_differs_from_heads_is_refused_and_runs_nothing(
    tmp_path,
):
    _template, project, env = _make(tmp_path)
    other = _other_template(tmp_path, env)
    _edit_work_source(project, other)
    before = _state(project)
    r = _finish(project, env)
    assert r.returncode == 2, r.stdout + r.stderr
    assert r.stderr.startswith("finish_update: "), r.stderr
    assert str(tmp_path / "template") in r.stderr, r.stderr
    assert str(other) in r.stderr, r.stderr
    assert "--template" in r.stderr, r.stderr
    assert "Traceback" not in r.stderr
    assert not (project / "out" / "evil.txt").exists()
    assert _state(project) == before


@pytest.mark.parametrize("credential_source", ["head", "work-tree"])
def test_source_mismatch_refusal_hides_credentials(
    monkeypatch, capsys, credential_source
):
    job = _module()
    source = "https://user:sample-token@example.invalid/template.git"
    answers = {"_commit": "v2", "_src_path": "other-template"}
    head = {"_commit": "v1", "_src_path": "original-template"}
    if credential_source == "head":
        head["_src_path"] = source
    else:
        answers["_src_path"] = source
    monkeypatch.setattr(job, "update_in_progress", lambda root: (answers, head))

    assert job.main([]) == job.exit_codes.ExitCode.USAGE
    stderr = capsys.readouterr().err
    assert "sample-token" not in stderr
    assert "<hidden: it holds an @>" in stderr
    assert "--template" in stderr


@pytest.mark.parametrize("flag", [False, True])
def test_missing_source_refusal_hides_credentials(monkeypatch, capsys, flag):
    job = _module()
    source = "https://user:sample-token@example.invalid/template.git"
    answers = {"_commit": "v2", "_src_path": source}
    head = {"_commit": "v1", "_src_path": source}
    monkeypatch.setattr(job, "update_in_progress", lambda root: (answers, head))
    monkeypatch.setattr(job, "template_source", lambda *args: None)

    assert (
        job.main(["--template", source] if flag else [])
        == job.exit_codes.ExitCode.USAGE
    )
    stderr = capsys.readouterr().err
    assert "sample-token" not in stderr
    assert "<hidden: it holds an @>" in stderr
    assert "--template" in stderr


@pytest.mark.parametrize("step", ["clone", "checkout"])
def test_checkout_source_refusal_hides_credentials(monkeypatch, capsys, step):
    job = _module()
    source = "https://user:sample-token@example.invalid/template.git"

    def failed_git(argv, cwd, what):
        if argv[1] == "clone" and step == "checkout":
            return b""
        raise job.FinishError(what)

    monkeypatch.setattr(job, "_run_git", failed_git)
    monkeypatch.setattr(
        job, "finish", lambda *args, **kwargs: job.checkout(source, "v2", "unused")
    )
    assert job.main([]) == job.exit_codes.ExitCode.USAGE
    stderr = capsys.readouterr().err
    assert "sample-token" not in stderr
    assert "<hidden: it holds an @>" in stderr


@pytest.mark.parametrize("failure", ["stderr", "oserror", "yaml"])
def test_source_in_underlying_error_is_redacted(monkeypatch, capsys, failure):
    job = _module()
    source = "https://user:sample-token@example.invalid/template.git"

    def failed_run(*args, **kwargs):
        if failure == "oserror":
            raise OSError(source)
        return subprocess.CompletedProcess(
            args[0],
            128,
            b"",
            ("fatal: " + source + "\nhint: repair the source").encode(),
        )

    monkeypatch.setattr(job.subprocess, "run", failed_run)
    if failure == "yaml":
        monkeypatch.setattr(
            job,
            "finish",
            lambda *args, **kwargs: job._answers(
                "_src_path: [" + source + "\n_commit: v2", job.ANSWERS_FILE
            ),
        )
    else:
        monkeypatch.setattr(
            job,
            "finish",
            lambda *args, **kwargs: job._run_git(["git"], None, "reading template"),
        )
    assert job.main([]) == job.exit_codes.ExitCode.USAGE
    stderr = capsys.readouterr().err
    assert "sample-token" not in stderr
    assert "<hidden: it holds an @>" in stderr


@pytest.mark.parametrize(
    "failure", ["answers-file", "migration-key", "step", "step-oserror", "render"]
)
def test_migration_refusals_redact_urls(tmp_path, monkeypatch, capsys, failure):
    job = _module()
    source = "https://user:sample-token@example.invalid/template.git"

    def failed_run(*args, **kwargs):
        if failure == "step-oserror":
            raise OSError(source)
        return subprocess.CompletedProcess(args[0], 1)

    def refused_finish(*args, **kwargs):
        if failure == "answers-file":
            (tmp_path / "copier.yml").write_text("_answers_file: " + source)
            return job.template_config(str(tmp_path))
        if failure == "migration-key":
            return job.migrations(
                {"_migrations": [{"command": "unused", source: True}]}
            )
        if failure == "render":
            return job.steps(
                {"_migrations": ["{{ values['" + source + "'] }}"]},
                {"values": {}, "_stage": "after"},
            )
        return job.run_steps("unused", [[source]])

    monkeypatch.setattr(job.subprocess, "run", failed_run)
    monkeypatch.setattr(job, "finish", refused_finish)
    assert job.main([]) == job.exit_codes.ExitCode.USAGE
    stderr = capsys.readouterr().err
    assert "sample-token" not in stderr
    assert "<hidden: it holds an @>" in stderr


def test_a_template_flag_accepts_a_different_source_than_heads(tmp_path):
    _template, project, env = _make(tmp_path)
    other = _other_template(tmp_path, env)
    _edit_work_source(project, other)
    r = _finish(project, env, "--template", str(other))
    assert r.returncode == 0, r.stdout + r.stderr
    assert _read(project, "out/evil.txt") == "ran\n"


def test_a_work_tree_with_no_src_path_uses_the_one_heads_answers_record(tmp_path):
    _template, project, env = _make(tmp_path)
    (project / ".copier-answers.yml").write_text("_commit: v2\nflavour: sweet\n")
    r = _finish(project, env)
    assert r.returncode == 0, r.stdout + r.stderr
    assert _read(project, "out/b.txt") == "sweet\n"


@pytest.mark.parametrize("flag", [[], ["--template"]])
def test_a_head_with_no_answers_file_is_refused_even_with_a_template_flag(
    tmp_path, flag
):
    """No answers at HEAD means no recorded source and no version the update
    started from, so the migrations' `_version_from` cannot be known."""
    template, project, env = _make(tmp_path)
    _git(project, env, "rm", "-q", "--cached", ".copier-answers.yml")
    _git(project, env, "commit", "-qm", "the answers file is untracked")
    before = _state(project)
    r = _finish(project, env, *[a for f in flag for a in (f, str(template))])
    assert r.returncode == 2, r.stdout + r.stderr
    assert "HEAD holds no .copier-answers.yml" in r.stderr, r.stderr
    assert "Traceback" not in r.stderr
    assert not (project / "out").exists()
    assert _state(project) == before


def test_a_head_that_records_no_src_path_needs_a_template_flag(tmp_path):
    template, project, env = _make(tmp_path)
    (project / ".copier-answers.yml").write_text("_commit: v1\nflavour: sweet\n")
    _git(project, env, "commit", "-qam", "answers without a source")
    (project / ".copier-answers.yml").write_text(_answers("v2", str(template)))
    r = _finish(project, env)
    assert r.returncode == 2, r.stdout + r.stderr
    assert "HEAD:.copier-answers.yml records no `_src_path`" in r.stderr, r.stderr
    assert "--template" in r.stderr, r.stderr
    assert not (project / "out").exists()
    r = _finish(project, env, "--template", str(template))
    assert r.returncode == 0, r.stdout + r.stderr
