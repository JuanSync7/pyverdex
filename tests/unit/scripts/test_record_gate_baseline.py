"""
title: Unit — the gate baseline is recorded from what the checks see, and grows only when the update moved
kind: tests
layer: n/a
summary: scripts/record_gate_baseline.py pinned on fixture projects under tmp_path, with the pytest run replaced by a runner that writes a chosen record, so findings need no pytest child. A real second process holds the project-directory lock until a condition releases it to publish a smaller baseline; a waiting writer then rereads and refuses growth, with bounded waits and no fixed sleep. `answers_commit` reads the one top-level `_commit` line of .copier-answers.yml, quoted or not, and refuses a file with none, two or an empty one. `next_baseline` turns each recorded line into its identity, keeps every registered check and drops a retired one; with no old file, or an old one stamped with another commit, it may grow; stamped with the same commit it refuses each entry over the old count and names `_commit`, and it may shrink. `render` is canonical JSON, so a second run writes the same bytes. `main` refuses the template repository and a missing answers file (USAGE), a bad `expiring_tier` (CONFIG), a record that lacks a registered check (NOTHING_JUDGED), refused growth (FAILED, file untouched), and hands a pytest status other than 0 or 1 through. A recording that worked never prints the gate tests' failures, which are what it recorded, and one that did not shows them (through a stand-in pytest child). Two byte-identical findings are both recorded, and the gate then warns on both. With no baseline file, one git still holds (deleted with `rm` or `git rm --cached`, asked of a real repository) is refused naming `git checkout -- <file>`, and with no git to ask a first write is refused (USAGE).
@covers scripts/record_gate_baseline.py
"""

import concurrent.futures
import datetime
import errno
import fcntl
import json
import os
import select
import subprocess
import sys
import threading
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))

import expiring_tier  # noqa: E402
import expiring_tier_data  # noqa: E402
import git_tree  # noqa: E402
import record_gate_baseline as rgb  # noqa: E402
from child_env import build_child_env  # noqa: E402
from exit_codes import ExitCode  # noqa: E402

import hermetic_git  # noqa: E402

pytestmark = pytest.mark.unit

_BASELINE = "config/gate-baseline.json"
_CHECKS = sorted(expiring_tier_data.CHECKS)
_CHECK = _CHECKS[0]
_DAY_BEFORE_CEILING = datetime.date.fromisoformat(
    expiring_tier_data.CEILING
) - datetime.timedelta(days=1)
_A = "src/a.py:3: opens config/project.json directly — read it through the loader"
_A2 = "src/a.py:8: opens config/project.json directly — read it through the loader"
_A_ID = "src/a.py: opens config/project.json directly — read it through the loader"
_B = "src/b.py:7: reads the declared variable X directly — read it through env"
_B_ID = "src/b.py: reads the declared variable X directly — read it through env"


def _record(lines=(), check=_CHECK):
    record = {c: [] for c in _CHECKS}
    record[check] = sorted(lines)
    return record


def _project(tmp_path, commit="v0.2.0", *, template=False, expires=None):
    root = tmp_path / "proj"
    (root / "config").mkdir(parents=True)
    block = {"baseline": _BASELINE, "expires": expires or expiring_tier_data.CEILING}
    (root / "config" / "project.json").write_text(
        json.dumps({"expiring_tier": block}), encoding="utf-8"
    )
    if commit is not None:
        (root / ".copier-answers.yml").write_text(
            "# Changes here will be overwritten by Copier\n_commit: %s\n"
            "_src_path: gh:keel\n" % commit,
            encoding="utf-8",
        )
    if template:
        (root / "copier.yml").write_text("_subdirectory: .\n", encoding="utf-8")
    return root


def _runner(record, status=1):
    def run(root, record_path):
        Path(record_path).write_text(json.dumps(record), encoding="utf-8")
        return status

    return run


def _never_tracked(_root, _rel):
    return False


def _main(root, runner, known=_never_tracked):
    return rgb.main([], root=str(root), runner=runner, known=known)


def test_answers_commit_reads_the_one_commit_line(tmp_path):
    root = tmp_path
    answers = root / ".copier-answers.yml"
    for text, want in (
        ("_commit: v0.1.0\n", "v0.1.0"),
        ("_commit: 'v0.1.0-3-gabc'\n", "v0.1.0-3-gabc"),
        ('a: 1\n_commit: "abc123"\n', "abc123"),
    ):
        answers.write_text(text, encoding="utf-8")
        assert rgb.answers_commit(str(root)) == want
    for text in ("a: 1\n", "_commit: a\n_commit: b\n", "_commit:\n", "_commit: ''\n"):
        answers.write_text(text, encoding="utf-8")
        with pytest.raises(rgb.BaselineError, match="_commit"):
            rgb.answers_commit(str(root))
    answers.unlink()
    with pytest.raises(rgb.BaselineError, match=".copier-answers.yml"):
        rgb.answers_commit(str(root))


def test_a_first_baseline_records_every_identity_of_every_check():
    doc, refused = rgb.next_baseline(None, "v1", _record([_B, _A, _A2, "no grammar"]))
    assert refused == []
    assert doc["commit"] == "v1"
    assert sorted(doc["checks"]) == _CHECKS
    assert doc["checks"][_CHECK] == [_A_ID, _A_ID, _B_ID]
    assert all(doc["checks"][c] == [] for c in _CHECKS if c != _CHECK)


def test_the_same_commit_may_shrink_and_never_grow():
    old = {"checks": {_CHECK: [_A_ID]}, "commit": "v1"}
    doc, refused = rgb.next_baseline(old, "v1", _record([]))
    assert refused == [] and doc["checks"][_CHECK] == []
    doc, refused = rgb.next_baseline(old, "v1", _record([_A, _A2, _B]))
    assert doc is None
    assert len(refused) == 2, refused
    assert any(_B_ID in r for r in refused) and any(_A_ID in r for r in refused)
    assert all("_commit" in r and _CHECK in r for r in refused)


def test_a_moved_commit_may_grow_and_a_retired_check_is_dropped():
    old = {"checks": {_CHECK: [_A_ID], "retired": ["x.py: y"]}, "commit": "v1"}
    doc, refused = rgb.next_baseline(old, "v2", _record([_A, _B]))
    assert refused == []
    assert doc == {
        "checks": _record([_A_ID, _B_ID]),
        "commit": "v2",
    }


def test_render_is_canonical():
    doc, _ = rgb.next_baseline(None, "v1", _record([_B, _A]))
    text = rgb.render(doc)
    assert text.endswith("\n")
    assert json.loads(text) == doc
    assert text == rgb.render(json.loads(text))
    assert text.index('"checks"') < text.index('"commit"')


def test_main_writes_the_baseline_and_a_second_run_writes_the_same_bytes(tmp_path):
    root = _project(tmp_path)
    runner = _runner(_record([_A]))
    assert _main(root, runner) == ExitCode.OK
    first = (root / _BASELINE).read_bytes()
    assert json.loads(first)["checks"][_CHECK] == [_A_ID]
    assert json.loads(first)["commit"] == "v0.2.0"
    assert _main(root, runner) == ExitCode.OK
    assert (root / _BASELINE).read_bytes() == first


def test_main_refuses_growth_at_the_same_commit_and_leaves_the_file(tmp_path):
    root = _project(tmp_path)
    assert _main(root, _runner(_record([_A]))) == 0
    before = (root / _BASELINE).read_bytes()
    code = _main(root, _runner(_record([_A, _B])))
    assert code == ExitCode.FAILED
    assert (root / _BASELINE).read_bytes() == before


def test_main_refuses_the_template_and_a_project_with_no_answers(tmp_path):
    template = _project(tmp_path / "t", template=True)
    assert _main(template, _runner(_record())) == ExitCode.USAGE
    bare = _project(tmp_path / "b", commit=None)
    assert _main(bare, _runner(_record())) == ExitCode.USAGE
    assert not (template / _BASELINE).exists()
    assert not (bare / _BASELINE).exists()


def test_main_refuses_a_bad_tier_config(tmp_path):
    root = _project(tmp_path, expires="2999-01-01")
    assert _main(root, _runner(_record())) == ExitCode.CONFIG


def test_a_check_the_run_never_judged_writes_nothing(tmp_path):
    root = _project(tmp_path)
    record = _record([_A])
    del record[_CHECKS[-1]]
    code = _main(root, _runner(record))
    assert code == ExitCode.NOTHING_JUDGED
    assert not (root / _BASELINE).exists()


def test_a_run_that_wrote_no_record_writes_nothing(tmp_path):
    root = _project(tmp_path)
    code = _main(root, lambda _root, _path: 0)
    assert code == ExitCode.NOTHING_JUDGED
    assert not (root / _BASELINE).exists()


@pytest.mark.parametrize("status", [2, 4, 130])
def test_a_pytest_status_other_than_pass_or_fail_is_handed_through(tmp_path, status):
    root = _project(tmp_path)
    code = _main(root, _runner(_record([_A]), status))
    assert int(code) == status
    assert not (root / _BASELINE).exists()


def _pytest_that(monkeypatch, tmp_path, status, record):
    """Make run_checks' child print a failure, write *record* and end *status*."""
    fake = tmp_path / "fake"
    fake.mkdir()
    (fake / "pytest.py").write_text(
        "import json, sys\n"
        "print('1 failed in 0.1s')\n"
        "record = json.loads(%r)\n"
        "path = sys.argv[sys.argv.index('--expiring-tier-record') + 1]\n"
        "if record is not None:\n"
        "    open(path, 'w').write(json.dumps(record))\n"
        "sys.exit(%d)\n" % (json.dumps(record), status),
        encoding="utf-8",
    )
    monkeypatch.setattr(
        rgb.child_env,
        "build_child_env",
        lambda **_kw: {"PYTHONPATH": str(fake), "PATH": os.environ["PATH"]},
    )


@pytest.mark.parametrize("lines", [[_A, _B], []], ids=["findings", "none"])
def test_a_recording_that_worked_never_prints_the_failure_it_recorded(
    tmp_path, monkeypatch, capfd, lines
):
    root = _project(tmp_path)
    _with_timeout(root)
    _pytest_that(monkeypatch, tmp_path, 1 if lines else 0, _record(lines))

    status = rgb.main([], root=str(root), known=lambda *_a: False)

    out, err = capfd.readouterr()
    assert status == ExitCode.OK and err == "", err
    assert "failed" not in out, out
    assert ("2 finding(s) recorded" if lines else "no finding to record") in out


@pytest.mark.parametrize("status, record", [(3, None), (1, {}), (0, None)])
def test_a_recording_that_did_not_work_shows_what_pytest_said(
    tmp_path, monkeypatch, capfd, status, record
):
    root = _project(tmp_path)
    _with_timeout(root)
    _pytest_that(monkeypatch, tmp_path, status, record)

    assert rgb.main([], root=str(root), known=lambda *_a: False) != ExitCode.OK
    assert "1 failed in 0.1s" in capfd.readouterr().err


def _with_timeout(root):
    path = root / "config" / "project.json"
    manifest = json.loads(path.read_text(encoding="utf-8"))
    manifest["tests"] = {"child_timeout_seconds": 60}
    path.write_text(json.dumps(manifest), encoding="utf-8")


def test_two_identical_findings_are_both_recorded_and_then_warn(tmp_path):
    """Two byte-identical finding lines (two calls on one line) are two
    entries, so the gate that saw them both warns rather than staying red."""
    root = _project(tmp_path)
    today = _DAY_BEFORE_CEILING
    expiring_tier.start_recording()
    try:
        assert expiring_tier.judge(_CHECK, [_A, _A], str(root), today).red
        record = expiring_tier.recorded()
    finally:
        expiring_tier.stop_recording()
    record = {c: (record or {}).get(c, []) for c in _CHECKS}
    assert _main(root, _runner(record)) == ExitCode.OK
    assert json.loads((root / _BASELINE).read_text("utf-8"))["checks"][_CHECK] == [
        _A_ID,
        _A_ID,
    ]
    verdict = expiring_tier.judge(_CHECK, [_A, _A], str(root), today)
    assert verdict.red == [] and verdict.warned == [_A, _A], verdict


def test_a_baseline_git_knows_but_the_tree_lacks_is_refused(tmp_path, capsys):
    """Deleting the file must not reopen growth at an unchanged `_commit`."""
    root = _project(tmp_path)
    code = _main(root, _runner(_record([_A])), known=lambda _r, _p: True)
    assert code == ExitCode.FAILED
    assert "git checkout -- %s" % _BASELINE in capsys.readouterr().err
    assert not (root / _BASELINE).exists()


def test_with_no_git_to_ask_a_first_write_is_refused(tmp_path, capsys):
    """Fail closed: with no git the writer cannot tell a first baseline from
    a deleted one, so it writes nothing."""
    root = _project(tmp_path)

    def no_git(_root, _rel):
        raise git_tree.NoGitError("no repository")

    assert _main(root, _runner(_record([_A])), known=no_git) == ExitCode.USAGE
    assert "no repository" in capsys.readouterr().err
    assert not (root / _BASELINE).exists()


def test_a_deleted_committed_baseline_is_refused_by_the_real_git_check(
    tmp_path, monkeypatch
):
    """The default check asks git: a committed baseline removed with `rm`, or
    with `git rm`, is refused; a project that never had one may write it."""
    work = tmp_path / "work"
    work.mkdir()
    env = hermetic_git.git_env(work)
    for key, value in hermetic_git.git_env_vars(work).items():
        monkeypatch.setenv(key, value)
    root = _project(tmp_path)

    def git(*argv):
        subprocess.run(
            ["git", *argv], cwd=str(root), env=env, check=True, capture_output=True
        )

    git("init", "-q")
    git("add", "-A")
    git("commit", "-q", "-m", "generated")
    runner = _runner(_record([_A]))
    assert rgb.main([], root=str(root), runner=runner) == ExitCode.OK
    git("add", "-A")
    git("commit", "-q", "-m", "baseline")
    (root / _BASELINE).unlink()
    assert rgb.main([], root=str(root), runner=runner) == ExitCode.FAILED
    git("rm", "-q", "--cached", _BASELINE)
    assert rgb.main([], root=str(root), runner=runner) == ExitCode.FAILED
    assert not (root / _BASELINE).exists()


def test_external_output_preserved(tmp_path):
    root = _project(tmp_path)
    outside = tmp_path / "outside"
    outside.mkdir()
    sentinel = outside / "baseline.json"
    sentinel.write_text(rgb.render({"checks": _record(), "commit": "old"}))
    before = sentinel.read_bytes()
    (root / "linked").symlink_to(outside, target_is_directory=True)
    config = root / "config/project.json"
    doc = json.loads(config.read_text())
    doc["expiring_tier"]["baseline"] = "linked/baseline.json"
    config.write_text(json.dumps(doc))
    calls = []

    def run(*args):
        calls.append(args)
        return _runner(_record([_A]))(*args)

    code = _main(root, run)
    assert sentinel.read_bytes() == before
    assert code == ExitCode.CONFIG
    assert calls == []


def test_internal_parent_link(tmp_path):
    root = _project(tmp_path)
    (root / "actual").mkdir()
    (root / "config/linked").symlink_to("../actual", target_is_directory=True)
    config = root / "config/project.json"
    doc = json.loads(config.read_text())
    doc["expiring_tier"]["baseline"] = "config/linked/baseline.json"
    config.write_text(json.dumps(doc))
    assert _main(root, _runner(_record([_A]))) == ExitCode.OK
    assert (root / "actual/baseline.json").is_file()


def test_absolute_configured_baseline_is_refused(tmp_path):
    root = _project(tmp_path)
    out = tmp_path / "operator.json"
    out.write_bytes(b"sentinel")
    config = root / "config/project.json"
    doc = json.loads(config.read_text())
    doc["expiring_tier"]["baseline"] = str(out)
    config.write_text(json.dumps(doc))
    assert _main(root, _runner(_record([_A]))) == ExitCode.CONFIG
    assert out.read_bytes() == b"sentinel"


def test_a_write_that_fails_leaves_the_earlier_baseline_whole(tmp_path, monkeypatch):
    root = _project(tmp_path)
    assert _main(root, _runner(_record([_A, _B]))) == ExitCode.OK
    before = (root / _BASELINE).read_bytes()
    monkeypatch.setattr(os, "fsync", _full)
    with pytest.raises(OSError, match="No space left on device"):
        _main(root, _runner(_record([_A])))
    assert (root / _BASELINE).read_bytes() == before
    assert sorted(p.name for p in (root / "config").iterdir()) == [
        "gate-baseline.json",
        "project.json",
    ]


def _full(_fd):
    raise OSError(28, "No space left on device")


def test_a_baseline_that_is_a_link_to_a_file_of_the_project_is_refused_not_written_through(
    tmp_path,
):
    root = _project(tmp_path)
    kept = root / "kept.json"
    kept.write_text(rgb.render({"checks": _record(), "commit": "old"}))
    before = kept.read_bytes()
    (root / _BASELINE).symlink_to("../kept.json")
    calls = []

    def run(*args):
        calls.append(args)
        return _runner(_record([_A]))(*args)

    code = _main(root, run)
    assert kept.read_bytes() == before
    assert code == ExitCode.CONFIG
    assert calls == []


def test_overlapping_runner_cannot_restore_removed_findings(tmp_path):
    root = _project(tmp_path)
    assert _main(root, _runner(_record([_A, _B]))) == ExitCode.OK

    def overlapping(project, record_path):
        assert _main(root, _runner(_record([_A]))) == ExitCode.OK
        return _runner(_record([_A, _B]))(project, record_path)

    assert _main(root, overlapping) == ExitCode.FAILED
    kept = json.loads((root / _BASELINE).read_text())
    assert kept["checks"][_CHECK] == [_A_ID]


@pytest.mark.parametrize("number", [errno.ENOLCK, errno.EBADF])
def test_a_file_system_that_cannot_lock_a_folder_still_records(
    tmp_path, monkeypatch, capsys, number
):
    def refuse(_fd, _operation):
        raise OSError(number, os.strerror(number))

    root = _project(tmp_path)
    monkeypatch.setattr(fcntl, "flock", refuse)
    assert _main(root, _runner(_record([_A]))) == ExitCode.OK
    kept = json.loads((root / _BASELINE).read_text())
    assert kept["checks"][_CHECK] == [_A_ID]
    said = [n for n in capsys.readouterr().err.split("\n") if "without the lock" in n]
    assert len(said) == 1 and os.strerror(number) in said[0], said


_LOCK_HOLDER = """
import fcntl, os, select, sys
sys.path.insert(0, sys.argv[1])
from atomic_write import write_if_changed
root, baseline, shrunk, timeout = sys.argv[2:]
fd = os.open(root, os.O_RDONLY)
try:
    fcntl.flock(fd, fcntl.LOCK_EX)
    print("locked", flush=True)
    if not select.select([sys.stdin], [], [], float(timeout))[0]:
        raise RuntimeError("lock holder received no release request")
    if sys.stdin.readline() != "release\\n":
        raise RuntimeError("lock holder received an invalid release request")
    write_if_changed(os.path.join(root, baseline), shrunk)
finally:
    os.close(fd)
"""


def test_a_second_process_holds_the_lock_until_its_shrink_is_published(
    tmp_path, monkeypatch
):
    root = _project(tmp_path)
    assert _main(root, _runner(_record([_A, _B]))) == ExitCode.OK
    timeout = rgb.config_loader.resolve(
        rgb.config_loader.read(str(_ROOT)),
        rgb.config_loader.rows(("tests", "child_timeout_seconds")),
        rgb.config_loader.CONFIG_FILE,
    )[("tests", "child_timeout_seconds")]
    shrunk = rgb.render({"checks": _record([_A_ID]), "commit": "v0.2.0"})
    waiting = threading.Event()
    flock = fcntl.flock

    def contended(fd, operation):
        # A nonblocking probe proves another process owns the lock before
        # the writer enters its real blocking acquisition.
        with pytest.raises(BlockingIOError):
            flock(fd, operation | fcntl.LOCK_NB)
        waiting.set()
        flock(fd, operation)

    holder = subprocess.Popen(
        [
            sys.executable,
            "-B",
            "-c",
            _LOCK_HOLDER,
            str(_ROOT / "scripts"),
            str(root),
            _BASELINE,
            shrunk,
            str(timeout),
        ],
        env=build_child_env(),
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        assert select.select([holder.stdout], [], [], timeout)[0], "holder not ready"
        assert holder.stdout.readline() == "locked\n"
        monkeypatch.setattr(fcntl, "flock", contended)
        with concurrent.futures.ThreadPoolExecutor(max_workers=1) as pool:
            pending = pool.submit(_main, root, _runner(_record([_A, _B])))
            try:
                assert waiting.wait(timeout), "writer never contended for the lock"
                assert not pending.done()
            finally:
                holder.stdin.write("release\n")
                holder.stdin.flush()
            assert pending.result(timeout=timeout) == ExitCode.FAILED
    finally:
        holder.stdin.close()
        holder.wait(timeout=timeout)
        error = holder.stderr.read()
        holder.stdout.close()
        holder.stderr.close()
    assert holder.returncode == 0, error
    assert (root / _BASELINE).read_text() == shrunk
