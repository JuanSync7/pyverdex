"""
title: Integration — keep_edited_retired restores a retired file the project edited
kind: tests
layer: n/a
summary: scripts/jobs/keep_edited_retired.py run as copier's first `after` migration runs it, in a real git project against a synthetic template whose tag v2 moves an ADR into docs/adr/keel/ as a K- file and drops a script, a symlink and a rendered document. A file the update deleted that the project had edited (any byte but the frontmatter `updated:` value) is put back from HEAD with HEAD's mode, an executable and a symlink included, and named on stderr with its successor; an unedited one stays deleted; one the template renders from a `.jinja` source, or one the template does not hold at --from, cannot be judged, so it is kept and named; a path something else now occupies is a failure, never overwritten. The index is never touched. A second run changes no byte of the tree (the fixed point check_V's rerun_proof names). An unresolvable --from ref puts back every deleted file and exits 2. A `--retire NAME:PATH` CI adapter, plain or rendered from a `.jinja` twin with `--answers`, is removed when it is what keel rendered and otherwise kept with one stderr line naming its marker state and `git rm PATH`, twice over, one copier deleted is put back when edited and its line says the answer no longer chooses it, and so is one that is a symlink; one whose adapter the `--answer-key` answer at HEAD did not choose is left alone and unnamed, even byte-equal to keel's, and under answers that record no such key the kept line says the answer does not choose it, never that it no longer does; a `--retire` without `--answer-key` exits 2; an empty `--retire` retires nothing and a malformed one exits 2. A `--carry OLD:NEW` merges an edited OLD into NEW, the template's text at --from as the base, keeping OLD's mode: edits on different lines both arrive, a line both changed is a conflict in NEW between copier's markers, a run stopped before the write is done by the next one, a conflict a person resolved is never undone, and `--list-carried` names each carried file and changes nothing. It does so only when the job judged OLD edited and retired, OLD's directory is not reached through a link, NEW is a regular file on disk and HEAD holds no entry of any kind at NEW (a file, a link, a submodule or a directory), and NEW is, but for the frontmatter `updated:` value, what the template being applied (the --template checkout's HEAD) renders there, the merge or OLD (the last two a carry already done, left as it is); a NEW that is anything else keeps its bytes and is refused, as is one the template holds no file for and one whose `.jinja` twin will not render; a NEW the project committed, a NEW that is a link or a directory, an OLD that is a link, an OLD in a directory reached through a link (a committed file behind that link is never replaced) and an OLD the job could not judge each stay at OLD, and the `kept` line names the destination's own relative path (a/AGENTS.md for a/AGENT.md, never the root file's name) twice and the hand step, and exit 0; a project root reached through a link still carries; a second run changes no byte. A `--prune PATH` removes a file under it only when bytes (discounting `updated:`) and HEAD's git mode match what the template at --from would render (a `.jinja` twin with `--answers` takes precedence over its plain sibling), then the directories that leaves empty; files with differing bytes or mode and ones the template did not hold stay, each named once with the reason and `git rm`; old exclusions are not evaluated, so an identical project-made file is removed too; a link is kept and never followed, a second run changes no byte, an unresolvable ref removes nothing and exits 2, a path outside the project exits 2, and an empty value prunes nothing.
"""

import os
import shutil
import stat
import subprocess
import sys
from pathlib import Path

import pytest

import hermetic_git

pytestmark = pytest.mark.integration

_ROOT = Path(__file__).resolve().parents[2]
_GUARD = _ROOT / "scripts" / "jobs" / "keep_edited_retired.py"


def _doc(title, owner="TBD", updated="2026-01-01"):
    return '---\ntitle: "%s"\nkind: adr\nowner: %s\nupdated: %s\n---\n\n# %s\n' % (
        title,
        owner,
        updated,
        title,
    )


# The template at v1, and the project's copy of each file as it stands: the
# edited ones differ from v1 by more than the stamp.
_V1 = {
    "docs/adr/0002-edited.md": _doc("ADR-0002: Edited"),
    "docs/adr/0003-stamp-only.md": _doc("ADR-0003: Stamp only"),
    "scripts/tool.sh": "#!/bin/sh\necho v1\n",
    "docs/gen.md.jinja": "# {{ project_name }}\n",
}
_PROJECT = {
    "docs/adr/0002-edited.md": _doc("ADR-0002: Edited", owner="us"),
    "docs/adr/0003-stamp-only.md": _doc("ADR-0003: Stamp only", updated="2026-09-09"),
    "scripts/tool.sh": "#!/bin/sh\necho ours\n",
    "docs/gen.md": "# demo\n",
    "docs/keep.md": "untouched by the update\n",
    # The project's own file, which the template has never held: nothing to
    # judge it against.
    "docs/ours.md": "the project's own\n",
}
_RETIRED = sorted(
    [
        "docs/adr/0002-edited.md",
        "docs/adr/0003-stamp-only.md",
        "scripts/tool.sh",
        "docs/gen.md",
        "docs/link.md",
        "docs/ours.md",
    ]
)


def _git(cwd, env, *argv):
    r = subprocess.run(
        ["git"] + list(argv), cwd=str(cwd), env=env, capture_output=True, text=True
    )
    assert r.returncode == 0, "git %s: %s" % (" ".join(argv), r.stderr)
    return r.stdout


def _write(root, files):
    for rel, text in files.items():
        path = root / rel
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")


@pytest.fixture
def setup(tmp_path):
    """(template, project, env): the template tagged v1 then v2, and a
    committed project whose files the update to v2 has just deleted, as
    copier's `_remove_old_files` leaves them."""
    work = tmp_path / "gitwork"
    work.mkdir()
    env = hermetic_git.git_env(work)
    template = tmp_path / "template"
    template.mkdir()
    _git(template, env, "init", "-q", "-b", "main")
    _write(template, _V1)
    os.chmod(str(template / "scripts" / "tool.sh"), 0o755)
    os.symlink("0002-edited.md", str(template / "docs" / "link.md"))
    _git(template, env, "add", "-A")
    _git(template, env, "commit", "-qm", "v1")
    _git(template, env, "tag", "v1")
    (template / "docs" / "adr" / "keel").mkdir()
    _git(
        template, env, "mv", "docs/adr/0002-edited.md", "docs/adr/keel/K-0002-edited.md"
    )
    _git(
        template,
        env,
        "mv",
        "docs/adr/0003-stamp-only.md",
        "docs/adr/keel/K-0003-stamp-only.md",
    )
    _git(
        template,
        env,
        "rm",
        "-q",
        "scripts/tool.sh",
        "docs/gen.md.jinja",
        "docs/link.md",
    )
    _git(template, env, "commit", "-qm", "v2")
    _git(template, env, "tag", "v2")

    project = tmp_path / "project"
    project.mkdir()
    _git(project, env, "init", "-q", "-b", "main")
    _write(project, _PROJECT)
    os.chmod(str(project / "scripts" / "tool.sh"), 0o755)
    os.symlink("elsewhere.md", str(project / "docs" / "link.md"))
    _git(project, env, "add", "-A")
    _git(project, env, "commit", "-qm", "generated at v1, then edited")
    for rel in _RETIRED:
        os.unlink(str(project / rel))
    return template, project, env


def _guard(project, env, *argv):
    return subprocess.run(
        [sys.executable, str(_GUARD)] + list(argv),
        cwd=str(project),
        env=env,
        capture_output=True,
        text=True,
    )


def _state(root):
    """Every path under *root* but .git, with its bytes or link target and mode."""
    out = {}
    for dirpath, dirnames, filenames in os.walk(str(root)):
        dirnames[:] = sorted(d for d in dirnames if d != ".git")
        for name in sorted(dirnames + filenames):
            full = os.path.join(dirpath, name)
            st = os.lstat(full)
            if os.path.islink(full):
                body = os.readlink(full)
            elif os.path.isfile(full):
                with open(full, "rb") as fh:
                    body = fh.read()
            else:
                body = None
            out[os.path.relpath(full, str(root))] = (st.st_mode, body)
    return out


def test_restores_an_edited_retired_file_and_reaches_a_fixed_point(setup):
    template, project, env = setup
    index = project / ".git" / "index"
    index_before = (index.read_bytes(), index.stat().st_mtime_ns)

    r = _guard(project, env, "--template", str(template), "--from", "v1")
    assert r.returncode == 0, r.stdout + r.stderr

    # Edited, so kept, with HEAD's bytes and HEAD's mode.
    assert (project / "docs/adr/0002-edited.md").read_text() == _PROJECT[
        "docs/adr/0002-edited.md"
    ]
    assert (project / "scripts/tool.sh").read_text() == _PROJECT["scripts/tool.sh"]
    assert os.stat(str(project / "scripts/tool.sh")).st_mode & stat.S_IXUSR
    assert os.readlink(str(project / "docs/link.md")) == "elsewhere.md"
    # Rendered from a .jinja source: unjudgeable, so kept.
    assert (project / "docs/gen.md").read_text() == _PROJECT["docs/gen.md"]
    # Only the stamp differs: the template's retirement stands.
    assert not (project / "docs/adr/0003-stamp-only.md").exists()
    assert (project / "docs/keep.md").read_text() == _PROJECT["docs/keep.md"]

    err = r.stderr
    assert (
        "kept docs/adr/0002-edited.md: the project edited it and the template "
        "retired it (now docs/adr/keel/K-0002-edited.md)" in err
    ), err
    assert "kept scripts/tool.sh: the project edited it" in err, err
    assert "kept docs/link.md: the project edited it" in err, err
    assert "kept docs/gen.md:" in err and "docs/gen.md.jinja" in err, err
    # Not in the template at --from: unjudgeable, so kept and named.
    assert (project / "docs/ours.md").read_text() == _PROJECT["docs/ours.md"]
    assert (
        "kept docs/ours.md: the template holds no docs/ours.md at v1, so "
        "whether the project edited it cannot be judged" in err
    ), err
    assert "0003-stamp-only" not in err, err
    # The index is the project's own: never written.
    assert (index.read_bytes(), index.stat().st_mtime_ns) == index_before

    first = _state(project)
    again = _guard(project, env, "--quiet", "--template", str(template), "--from", "v1")
    assert again.returncode == 0, again.stdout + again.stderr
    assert again.stdout == "", again.stdout
    assert _state(project) == first, "a second run changed the tree"
    assert (index.read_bytes(), index.stat().st_mtime_ns) == index_before


@pytest.mark.parametrize(
    "ref", ["no-such-ref", "--upload-pack=x"], ids=["unknown", "option"]
)
def test_an_unresolvable_ref_keeps_every_deleted_file_and_exits_2(setup, ref):
    """Without a base to judge against nothing may stay deleted: every file
    the update deleted is put back, and the run fails loudly."""
    template, project, env = setup
    r = _guard(project, env, "--template", str(template), "--from=" + ref)
    assert r.returncode == 2, r.stdout + r.stderr
    assert ref in r.stderr, r.stderr
    for rel in _RETIRED:
        assert os.path.lexists(str(project / rel)), rel
    assert (project / "docs/adr/0003-stamp-only.md").read_text() == _PROJECT[
        "docs/adr/0003-stamp-only.md"
    ]


def test_a_path_taken_since_the_deletion_is_a_failure_never_overwritten(setup):
    """When something now stands at a deleted path (a directory in place of
    the file), the guard refuses to put the file back over it: the path is
    named, the occupant is untouched, the other files are still judged, and
    the run exits 2."""
    template, project, env = setup
    (project / "scripts" / "tool.sh").mkdir()
    (project / "scripts" / "tool.sh" / "inside.txt").write_text("occupant\n")
    r = _guard(project, env, "--template", str(template), "--from", "v1")
    assert r.returncode == 2, r.stdout + r.stderr
    assert (
        "keep_edited_retired: scripts/tool.sh: cannot put back scripts/tool.sh: "
        "the path is taken" in r.stderr
    ), r.stderr
    assert (project / "scripts" / "tool.sh" / "inside.txt").read_text() == (
        "occupant\n"
    )
    assert "kept docs/adr/0002-edited.md:" in r.stderr, r.stderr


_MARKER = "# keel-adapter: {adapter}"
_CI = "# keel-adapter: hub\nsteps: [lint]\n"
_LAB_TWIN = "# keel-adapter: lab\nimage: py{{ python }}\n"
_LAB = "# keel-adapter: lab\nimage: py3.12\n"
_EDIT = "# a line the project added\n"


def _retire_setup(tmp_path, ci, lab, answers="python: '3.12'\nci_pipeline: both\n"):
    """(template, project, env): a template tagged v1 holding a hub adapter and
    a lab adapter's `.jinja` twin, and a committed project holding *ci* and
    *lab* (and *answers*, when not None) on disk, as an update leaves an
    adapter copier did not delete."""
    work = tmp_path / "gitwork"
    work.mkdir()
    env = hermetic_git.git_env(work)
    template = tmp_path / "template"
    template.mkdir()
    _git(template, env, "init", "-q", "-b", "main")
    _write(template, {"ci.yml": _CI, "lab.yml.jinja": _LAB_TWIN})
    _git(template, env, "add", "-A")
    _git(template, env, "commit", "-qm", "v1")
    _git(template, env, "tag", "v1")
    project = tmp_path / "project"
    project.mkdir()
    _git(project, env, "init", "-q", "-b", "main")
    files = {"ci.yml": ci, "lab.yml": lab}
    if answers is not None:
        files[".answers.yml"] = answers
    _write(project, files)
    _git(project, env, "add", "-A")
    _git(project, env, "commit", "-qm", "generated at v1")
    return template, project, env


def _retire(project, env, template, *retire):
    argv = ["--template", str(template), "--from", "v1", "--marker", _MARKER]
    argv += ["--answers", ".answers.yml", "--answer-key", "ci_pipeline"]
    argv += ["--answer-all", "both"]
    for value in retire:
        argv.append("--retire=" + value)
    return _guard(project, env, *argv)


def test_a_retired_adapter_left_as_keel_rendered_it_is_removed(tmp_path):
    """Byte-equal to the template's blob, or to its `.jinja` twin rendered with
    the answers HEAD holds: removed, nothing said, and a second run is a no-op."""
    template, project, env = _retire_setup(tmp_path, _CI, _LAB)
    for _ in range(2):
        r = _retire(project, env, template, "hub:ci.yml", "lab:lab.yml")
        assert r.returncode == 0, r.stdout + r.stderr
        assert not (project / "ci.yml").exists()
        assert not (project / "lab.yml").exists()
        assert r.stderr == "", r.stderr


@pytest.mark.parametrize("name, rel", [("hub", "ci.yml"), ("lab", "lab.yml")])
def test_an_edited_retired_adapter_is_kept_and_named_with_what_to_do(
    tmp_path, name, rel
):
    """An edit that keeps the marker line still keeps the file: one stderr
    line names it, says the project edited it and how to remove it, and the
    bytes are unchanged, twice."""
    ci = _CI + _EDIT if rel == "ci.yml" else _CI
    lab = _LAB + _EDIT if rel == "lab.yml" else _LAB
    template, project, env = _retire_setup(tmp_path, ci, lab)
    before = (project / rel).read_bytes()
    for _ in range(2):
        r = _retire(project, env, template, "%s:%s" % (name, rel))
        assert r.returncode == 0, r.stdout + r.stderr
        assert (project / rel).read_bytes() == before
        assert r.stderr == (
            "kept %s: it carries the line `# keel-adapter: %s`, so keel wrote it, "
            "and the project edited it; ci_pipeline no longer chooses %s, so CI "
            "runs this file's %s steps beside the job of the adapter it chooses "
            "now until you remove it (`git rm %s`)\n" % (rel, name, name, name, rel)
        ), r.stderr


def test_an_edited_adapter_copier_deleted_is_put_back_and_no_longer_chosen(
    tmp_path,
):
    """copier deletes an adapter the old render held and the new one lacks, so
    the deletion itself proves the old answer chose it: the edited file is put
    back from HEAD and its line says the answer no longer chooses it."""
    template, project, env = _retire_setup(tmp_path, _CI + _EDIT, _LAB)
    (project / "ci.yml").unlink()
    r = _retire(project, env, template, "hub:ci.yml")
    assert r.returncode == 0, r.stdout + r.stderr
    assert (project / "ci.yml").read_text() == _CI + _EDIT
    assert r.stderr == (
        "kept ci.yml: it carries the line `# keel-adapter: hub`, so keel wrote it, "
        "and the project edited it; ci_pipeline no longer chooses hub, so CI runs "
        "this file's hub steps beside the job of the adapter it chooses now until "
        "you remove it (`git rm ci.yml`)\n"
    ), r.stderr


def test_a_retired_adapter_keel_cannot_judge_is_kept(tmp_path):
    """No answers to render the twin with, and a path the template never held:
    each is kept and named, never removed."""
    template, project, env = _retire_setup(tmp_path, _CI, _LAB, answers=None)
    (project / "own.yml").write_text("# our own pipeline\n")
    _git(project, env, "add", "own.yml")
    _git(project, env, "commit", "-qm", "ours")
    r = _retire(project, env, template, "lab:lab.yml", "own:own.yml")
    assert r.returncode == 0, r.stdout + r.stderr
    assert (project / "lab.yml").read_text() == _LAB
    assert (project / "own.yml").read_text() == "# our own pipeline\n"
    assert "kept lab.yml: the template renders it from lab.yml.jinja" in r.stderr
    assert (
        "kept own.yml: the template held no own.yml at v1, so keel did not write it"
        in r.stderr
    ), r.stderr


def test_a_retired_adapter_that_is_not_a_regular_file_is_kept_with_what_to_do(
    tmp_path,
):
    """A symlink where keel renders an adapter is not keel's file, so it is
    kept, and its one stderr line ends like every kept adapter's: CI runs it
    until `git rm`."""
    template, project, env = _retire_setup(tmp_path, _CI, _LAB)
    _git(project, env, "rm", "-q", "ci.yml")
    os.symlink("lab.yml", str(project / "ci.yml"))
    _git(project, env, "add", "ci.yml")
    _git(project, env, "commit", "-qm", "ours")
    r = _retire(project, env, template, "hub:ci.yml")
    assert r.returncode == 0, r.stdout + r.stderr
    assert os.readlink(str(project / "ci.yml")) == "lab.yml"
    assert r.stderr == (
        "kept ci.yml: it is not a regular file, so it is not keel's; ci_pipeline "
        "no longer chooses hub, so CI runs this file's hub steps beside the job "
        "of the adapter it chooses now until you remove it (`git rm ci.yml`)\n"
    ), r.stderr


@pytest.mark.parametrize("lab", [_LAB, _LAB + _EDIT], ids=["keel's bytes", "edited"])
def test_an_adapter_the_old_answer_did_not_choose_is_not_judged(tmp_path, lab):
    """An adapter copier did not delete, in a project whose answers at HEAD
    chose another one, was never in keel's render: it is the project's own
    file, so it is neither removed (even byte-equal to keel's) nor named."""
    template, project, env = _retire_setup(
        tmp_path, _CI, lab, answers="python: '3.12'\nci_pipeline: hub\n"
    )
    for _ in range(2):
        r = _retire(project, env, template, "lab:lab.yml")
        assert r.returncode == 0, r.stdout + r.stderr
        assert (project / "lab.yml").read_text() == lab
        assert r.stderr == "", r.stderr


def test_an_adapter_kept_under_an_unknown_old_answer_says_only_what_is_known(
    tmp_path,
):
    """Answers at HEAD that record no ci_pipeline cannot say whether keel
    rendered the file, so the kept line says the answer does not choose it,
    never that it no longer does."""
    template, project, env = _retire_setup(
        tmp_path, _CI, _LAB + _EDIT, answers="python: '3.12'\n"
    )
    r = _retire(project, env, template, "lab:lab.yml")
    assert r.returncode == 0, r.stdout + r.stderr
    assert "kept lab.yml: " in r.stderr, r.stderr
    assert "ci_pipeline does not choose lab, so CI runs" in r.stderr, r.stderr
    assert "no longer" not in r.stderr, r.stderr


def test_a_retire_without_the_answer_key_exits_2(tmp_path):
    template, project, env = _retire_setup(tmp_path, _CI, _LAB)
    argv = ["--template", str(template), "--from", "v1", "--marker", _MARKER]
    r = _guard(project, env, *argv, "--retire=lab:lab.yml")
    assert r.returncode == 2 and "--answer-key" in r.stderr, r.stderr
    assert (project / "lab.yml").read_text() == _LAB


def test_an_empty_retire_retires_nothing_and_a_malformed_one_exits_2(tmp_path):
    """copier renders `--retire=` when the answer declines nothing; a value
    that is not NAME:PATH is a usage fault naming it."""
    template, project, env = _retire_setup(tmp_path, _CI, _LAB)
    r = _retire(project, env, template, "")
    assert r.returncode == 0 and (project / "ci.yml").exists(), r.stderr
    r = _retire(project, env, template, "ci.yml")
    assert r.returncode == 2 and "'ci.yml' is not NAME:PATH" in r.stderr, r.stderr
    assert (project / "ci.yml").exists()


_RULES_V1 = "# Rules\n\nCLAUDE.md is a symlink to it.\n\nKeep it short.\n"
_RULES_V2 = "# Rules\n\nCLAUDE.md imports it.\n\nKeep it short.\n"


def _rename_setup(tmp_path, v1=_RULES_V1, v2=_RULES_V2, ours=_RULES_V1 + "Ours.\n"):
    """(template, project, env): the template renames AGENT.md to AGENTS.md at
    v2; the project edited the AGENT.md of one directory, left the other as
    keel rendered it, and the update has deleted both and written the new
    AGENTS.md of each, as copier does."""
    work = tmp_path / "gitwork"
    work.mkdir()
    env = hermetic_git.git_env(work)
    template = tmp_path / "template"
    template.mkdir()
    _git(template, env, "init", "-q", "-b", "main")
    _write(template, {"a/AGENT.md": v1, "b/AGENT.md": v1})
    _git(template, env, "add", "-A")
    _git(template, env, "commit", "-qm", "v1")
    _git(template, env, "tag", "v1")
    for d in ("a", "b"):
        _git(template, env, "mv", d + "/AGENT.md", d + "/AGENTS.md")
        (template / d / "AGENTS.md").write_text(v2, encoding="utf-8")
    _git(template, env, "commit", "-qam", "v2")
    project = tmp_path / "project"
    project.mkdir()
    _git(project, env, "init", "-q", "-b", "main")
    _write(project, {"a/AGENT.md": ours, "b/AGENT.md": v1})
    _git(project, env, "add", "-A")
    _git(project, env, "commit", "-qm", "generated at v1, then edited")
    for d in ("a", "b"):
        os.unlink(str(project / d / "AGENT.md"))
        (project / d / "AGENTS.md").write_text(v2, encoding="utf-8")
    return template, project, env


def _carry(project, env, template, *carry, quiet=False):
    argv = ["--template", str(template), "--from", "v1"] + (
        ["--quiet"] if quiet else []
    )
    argv.extend("--carry=" + value for value in carry)
    return _guard(project, env, *argv)


def test_an_edited_rules_file_is_carried_to_its_new_name_and_a_rerun_changes_nothing(
    tmp_path,
):
    template, project, env = _rename_setup(tmp_path)

    r = _carry(project, env, template, "AGENT.md:AGENTS.md")

    assert r.returncode == 0, r.stdout + r.stderr
    assert (project / "a/AGENTS.md").read_text() == _RULES_V2 + "Ours.\n"
    assert not (project / "a/AGENT.md").exists()
    assert "carried a/AGENT.md to a/AGENTS.md" in r.stderr, r.stderr
    assert "no line conflicts" in r.stderr, r.stderr
    # Left as keel rendered it: the template's new file stands, nothing said.
    assert (project / "b/AGENTS.md").read_text() == _RULES_V2
    assert not (project / "b/AGENT.md").exists()
    assert "b/" not in r.stderr, r.stderr

    first = _state(project)
    again = _carry(project, env, template, "AGENT.md:AGENTS.md", quiet=True)
    assert again.returncode == 0, again.stdout + again.stderr
    assert _state(project) == first, "a second run changed the tree"


def _list_carried(project, env, template):
    argv = ["--template", str(template), "--from", "v1", "--list-carried"]
    return _guard(project, env, *argv, "--carry", "AGENT.md:AGENTS.md")


def test_a_line_both_changed_is_a_conflict_in_the_new_file_and_a_rerun_keeps_it(
    tmp_path,
):
    """Neither side's text is dropped, the person is told where to resolve it,
    and the last word of the update names it again."""
    ours = _RULES_V1.replace("is a symlink to it", "is ours")
    template, project, env = _rename_setup(tmp_path, ours=ours)

    r = _carry(project, env, template, "AGENT.md:AGENTS.md")

    assert r.returncode == 0, r.stdout + r.stderr
    assert (project / "a/AGENTS.md").read_text().splitlines() == [
        "# Rules",
        "",
        "<" * 7 + " before updating",
        "CLAUDE.md is ours.",
        "=" * 7,
        "CLAUDE.md imports it.",
        ">" * 7 + " after updating",
        "",
        "Keep it short.",
    ]
    assert not (project / "a/AGENT.md").exists()
    assert "resolve each conflict in a/AGENTS.md" in r.stderr, r.stderr
    first = _state(project)
    again = _carry(project, env, template, "AGENT.md:AGENTS.md")
    assert again.returncode == 0 and _state(project) == first, again.stderr
    listed = _list_carried(project, env, template)
    assert listed.returncode == 0 and listed.stdout == "", listed.stderr
    assert listed.stderr == (
        "this update carried a/AGENT.md to a/AGENTS.md: it holds a conflict; "
        "resolve it before you commit\n"
    )
    assert _state(project) == first, "the list wrote something"


@pytest.mark.parametrize("side", ["ours", "both"])
def test_a_rerun_never_undoes_a_conflict_the_person_resolved(tmp_path, side):
    """The update can stop at a later migration, so a finish replays the carry
    over a file whose conflict is resolved: that text stays."""
    ours = _RULES_V1.replace("is a symlink to it", "is ours")
    template, project, env = _rename_setup(tmp_path, ours=ours)
    _carry(project, env, template, "AGENT.md:AGENTS.md")
    resolved = ours if side == "ours" else _RULES_V2 + "CLAUDE.md is ours.\n"
    (project / "a/AGENTS.md").write_text(resolved, encoding="utf-8")

    r = _carry(project, env, template, "AGENT.md:AGENTS.md")

    assert r.returncode == 0, r.stdout + r.stderr
    assert (project / "a/AGENTS.md").read_text() == resolved
    if side == "both":
        # Nothing on disk says this text is a person's merge and not a file of
        # their own, so the old one comes back beside it, named.
        assert (project / "a/AGENT.md").read_text() == ours
        assert "if it already holds your merge of the two" in r.stderr, r.stderr


def test_a_carry_that_stopped_is_done_by_a_second_run(tmp_path):
    """A run killed before it writes the new name leaves no half state a second
    run takes for done: the old file is not back on disk alone."""
    template, project, env = _rename_setup(tmp_path)
    killer = (
        "import os, runpy, sys\n"
        "real = os.replace\n"
        "def replace(src, dst):\n"
        "    if str(dst).endswith('AGENTS.md'):\n"
        "        os._exit(9)\n"
        "    real(src, dst)\n"
        "os.replace = replace\n"
        "sys.argv = sys.argv[1:]\n"
        "sys.path.insert(0, os.path.dirname(sys.argv[0]))\n"
        "runpy.run_path(sys.argv[0], run_name='__main__')\n"
    )
    argv = ["--template", str(template), "--from", "v1"]
    argv += ["--carry", "AGENT.md:AGENTS.md"]
    stopped = subprocess.run(
        [sys.executable, "-c", killer, str(_GUARD)] + argv,
        cwd=str(project),
        env=env,
        capture_output=True,
        text=True,
    )
    assert stopped.returncode == 9, stopped.stderr
    assert (project / "a/AGENTS.md").read_text() == _RULES_V2

    r = _guard(project, env, *argv)

    assert r.returncode == 0, r.stdout + r.stderr
    assert (project / "a/AGENTS.md").read_text() == _RULES_V2 + "Ours.\n"
    assert not (project / "a/AGENT.md").exists()
    assert "carried a/AGENT.md to a/AGENTS.md" in r.stderr, r.stderr


def test_without_carry_an_edited_rules_file_stays_at_its_old_name(tmp_path):
    template, project, env = _rename_setup(tmp_path)

    r = _guard(project, env, "--template", str(template), "--from", "v1")

    assert r.returncode == 0, r.stdout + r.stderr
    assert (project / "a/AGENT.md").read_text() == _RULES_V1 + "Ours.\n"
    assert (project / "a/AGENTS.md").read_text() == _RULES_V2
    assert "kept a/AGENT.md: the project edited it" in r.stderr, r.stderr


@pytest.mark.parametrize(
    "value", ["AGENT.md", "AGENT.md:AGENT.md", ":AGENTS.md", "a/AGENT.md:AGENTS.md"]
)
def test_a_malformed_carry_exits_2_and_changes_nothing(tmp_path, value):
    template, project, env = _rename_setup(tmp_path)
    before = _state(project)

    r = _carry(project, env, template, value)

    assert r.returncode == 2, r.stdout + r.stderr
    assert "--carry" in r.stderr, r.stderr
    assert _state(project) == before


def _commit_old(project, env, rel, text, mode=0o644, link=None):
    """Commit *rel* in the project (as a link to *link* when given), then delete
    it again, so HEAD holds the project's own copy and the update has just
    deleted it, as copier does."""
    full = project / rel
    if link is not None:
        os.symlink(link, str(full))
    else:
        full.write_text(text, encoding="utf-8")
        os.chmod(str(full), mode)
    _git(project, env, "add", rel)
    _git(project, env, "commit", "-qm", "own " + rel)
    os.unlink(str(full))


def test_a_carry_never_replaces_a_new_file_the_project_committed_itself(tmp_path):
    template, project, env = _rename_setup(tmp_path)
    own = "the project's own AGENTS\n"
    (project / "a/AGENTS.md").write_text(own, encoding="utf-8")
    _git(project, env, "add", "a/AGENTS.md")
    _git(project, env, "commit", "-qm", "own AGENTS.md")

    r = _carry(project, env, template, "AGENT.md:AGENTS.md")

    assert r.returncode == 0, r.stdout + r.stderr
    assert (project / "a/AGENTS.md").read_text() == own
    assert (project / "a/AGENT.md").read_text() == _RULES_V1 + "Ours.\n"
    assert "kept a/AGENT.md" in r.stderr, r.stderr
    assert "not carried to a/AGENTS.md: the project already holds" in r.stderr
    assert (
        "move its text into a/AGENTS.md by hand, then remove a/AGENT.md" in r.stderr
    ), r.stderr
    assert "carried " not in r.stderr.replace("not carried", ""), r.stderr


def test_a_new_file_that_is_a_link_to_the_old_one_is_not_left_dangling(tmp_path):
    template, project, env = _rename_setup(tmp_path)
    os.unlink(str(project / "a/AGENTS.md"))
    os.symlink("AGENT.md", str(project / "a/AGENTS.md"))

    r = _carry(project, env, template, "AGENT.md:AGENTS.md")

    assert r.returncode == 0, r.stdout + r.stderr
    assert os.readlink(str(project / "a/AGENTS.md")) == "AGENT.md"
    assert (project / "a/AGENT.md").read_text() == _RULES_V1 + "Ours.\n"
    assert "carried " not in r.stderr.replace("not carried", ""), r.stderr
    assert (
        "move its text into a/AGENTS.md by hand, then remove a/AGENT.md" in r.stderr
    ), r.stderr


def test_a_file_the_job_could_not_judge_is_kept_not_carried_and_not_called_edited(
    tmp_path,
):
    template, project, env = _rename_setup(tmp_path)
    (project / "c").mkdir()
    _commit_old(project, env, "c/AGENT.md", "project-only rules\n")
    (project / "c/AGENTS.md").write_text("at the new name\n", encoding="utf-8")

    r = _carry(project, env, template, "AGENT.md:AGENTS.md")

    assert r.returncode == 0, r.stdout + r.stderr
    assert (project / "c/AGENT.md").read_text() == "project-only rules\n"
    assert (project / "c/AGENTS.md").read_text() == "at the new name\n"
    assert "carried c/AGENT.md to" not in r.stderr.replace("not carried", ""), r.stderr
    assert "the project edited it, so" not in r.stderr.split("kept c/AGENT.md")[1]
    assert "cannot be judged" in r.stderr, r.stderr
    assert (
        "move its text into c/AGENTS.md by hand, then remove c/AGENT.md" in r.stderr
    ), r.stderr


def test_a_new_path_that_is_a_directory_leaves_the_old_file_and_exits_0(tmp_path):
    template, project, env = _rename_setup(tmp_path)
    os.unlink(str(project / "a/AGENTS.md"))
    (project / "a/AGENTS.md").mkdir()

    r = _carry(project, env, template, "AGENT.md:AGENTS.md")

    assert r.returncode == 0, r.stdout + r.stderr
    assert (project / "a/AGENT.md").read_text() == _RULES_V1 + "Ours.\n"
    assert (project / "a/AGENTS.md").is_dir()
    assert "restore each from git" not in r.stderr, r.stderr
    assert "kept a/AGENT.md" in r.stderr, r.stderr
    assert (
        "move its text into a/AGENTS.md by hand, then remove a/AGENT.md" in r.stderr
    ), r.stderr


def test_an_executable_old_file_stays_executable_after_the_carry(tmp_path):
    template, project, env = _rename_setup(tmp_path)
    _commit_old(project, env, "a/AGENT.md", _RULES_V1 + "Ours.\n", mode=0o755)

    r = _carry(project, env, template, "AGENT.md:AGENTS.md")

    assert r.returncode == 0, r.stdout + r.stderr
    assert (project / "a/AGENTS.md").read_text() == _RULES_V2 + "Ours.\n"
    assert os.stat(str(project / "a/AGENTS.md")).st_mode & 0o111 == 0o111
    assert not os.path.lexists(str(project / "a/AGENT.md"))


def test_an_old_file_that_is_a_link_is_kept_and_not_carried(tmp_path):
    template, project, env = _rename_setup(tmp_path)
    _commit_old(project, env, "a/AGENT.md", "", link="elsewhere.md")

    r = _carry(project, env, template, "AGENT.md:AGENTS.md")

    assert r.returncode == 0, r.stdout + r.stderr
    assert os.readlink(str(project / "a/AGENT.md")) == "elsewhere.md"
    assert (project / "a/AGENTS.md").read_text() == _RULES_V2
    assert "carried " not in r.stderr.replace("not carried", ""), r.stderr
    assert (
        "move its text into a/AGENTS.md by hand, then remove a/AGENT.md" in r.stderr
    ), r.stderr


def test_a_file_in_a_directory_reached_through_a_link_is_not_carried_over_a_committed_file(
    tmp_path,
):
    template, project, env = _rename_setup(tmp_path)
    own = "the project's own, committed\n"
    (project / "real").mkdir()
    (project / "real/AGENTS.md").write_text(own, encoding="utf-8")
    _git(project, env, "add", "real/AGENTS.md")
    _git(project, env, "commit", "-qm", "own real/AGENTS.md")
    shutil.rmtree(str(project / "a"))
    os.symlink("real", str(project / "a"))

    r = _carry(project, env, template, "AGENT.md:AGENTS.md")

    assert r.returncode == 0, r.stdout + r.stderr
    assert (project / "real/AGENTS.md").read_text() == own
    assert "carried " not in r.stderr.replace("not carried", ""), r.stderr
    assert "not carried to a/AGENTS.md: its directory is reached through a link" in (
        r.stderr
    ), r.stderr
    assert (
        "move its text into a/AGENTS.md by hand, then remove a/AGENT.md" in r.stderr
    ), r.stderr


def test_a_git_link_at_the_new_path_counts_as_an_entry_the_project_holds(tmp_path):
    template, project, env = _rename_setup(tmp_path)
    sha = _git(project, env, "rev-parse", "HEAD").strip()
    _git(
        project,
        env,
        "update-index",
        "--add",
        "--cacheinfo",
        "160000," + sha + ",a/AGENTS.md",
    )
    _git(project, env, "commit", "-qm", "a gitlink at the new name")

    r = _carry(project, env, template, "AGENT.md:AGENTS.md")

    assert r.returncode == 0, r.stdout + r.stderr
    assert (project / "a/AGENTS.md").read_text() == _RULES_V2
    assert (project / "a/AGENT.md").read_text() == _RULES_V1 + "Ours.\n"
    assert "not carried to a/AGENTS.md: the project already holds its own" in (
        r.stderr
    ), r.stderr
    assert "carried " not in r.stderr.replace("not carried", ""), r.stderr


def test_a_refused_nested_carry_names_its_own_destination_not_the_root_file(tmp_path):
    template, project, env = _rename_setup(tmp_path)
    (project / "a/AGENTS.md").write_text("the project's own AGENTS\n", encoding="utf-8")
    _git(project, env, "add", "a/AGENTS.md")
    _git(project, env, "commit", "-qm", "own AGENTS.md")

    r = _carry(project, env, template, "AGENT.md:AGENTS.md")

    assert r.returncode == 0, r.stdout + r.stderr
    line = [x for x in r.stderr.splitlines() if x.startswith("kept a/AGENT.md")][0]
    assert "not carried to a/AGENTS.md:" in line, line
    assert "move its text into a/AGENTS.md by hand, then remove a/AGENT.md" in line, (
        line
    )
    assert "into AGENTS.md" not in line and "to AGENTS.md" not in line, line


def test_a_project_root_reached_through_a_link_still_carries(tmp_path):
    template, project, env = _rename_setup(tmp_path)
    door = tmp_path / "door"
    os.symlink(str(project), str(door))

    r = _carry(door, env, template, "AGENT.md:AGENTS.md")

    assert r.returncode == 0, r.stdout + r.stderr
    assert (project / "a/AGENTS.md").read_text() == _RULES_V2 + "Ours.\n"
    assert "carried a/AGENT.md to a/AGENTS.md" in r.stderr, r.stderr


def _kept_line(r, rel):
    return [x for x in r.stderr.splitlines() if x.startswith("kept " + rel)][0]


def test_an_untracked_new_the_project_wrote_keeps_its_bytes_and_the_old_file_stays(
    tmp_path,
):
    template, project, env = _rename_setup(tmp_path)
    own = "the project's own uncommitted notes\n"
    (project / "a/AGENTS.md").write_text(own, encoding="utf-8")

    r = _carry(project, env, template, "AGENT.md:AGENTS.md")

    assert r.returncode == 0, r.stdout + r.stderr
    assert (project / "a/AGENTS.md").read_text() == own
    assert (project / "a/AGENT.md").read_text() == _RULES_V1 + "Ours.\n"
    line = _kept_line(r, "a/AGENT.md")
    assert "not carried to a/AGENTS.md: a/AGENTS.md is not what the template" in line
    assert "move its text into a/AGENTS.md by hand, then remove a/AGENT.md" in line
    assert "carried " not in r.stderr.replace("not carried", ""), r.stderr


def test_a_new_that_already_holds_the_old_files_bytes_is_carried(tmp_path):
    template, project, env = _rename_setup(tmp_path)
    (project / "a/AGENTS.md").write_text(_RULES_V1 + "Ours.\n", encoding="utf-8")

    r = _carry(project, env, template, "AGENT.md:AGENTS.md")

    assert r.returncode == 0, r.stdout + r.stderr
    assert not (project / "a/AGENT.md").exists()
    assert (project / "a/AGENTS.md").read_text() == _RULES_V1 + "Ours.\n"
    assert "carried a/AGENT.md to a/AGENTS.md" in r.stderr, r.stderr


def test_a_new_the_template_being_applied_does_not_hold_cannot_be_judged_and_is_refused(
    tmp_path,
):
    template, project, env = _rename_setup(tmp_path)
    _git(template, env, "rm", "-q", "a/AGENTS.md")
    _git(template, env, "commit", "-qm", "v3 drops it")

    r = _carry(project, env, template, "AGENT.md:AGENTS.md")

    assert r.returncode == 0, r.stdout + r.stderr
    assert (project / "a/AGENTS.md").read_text() == _RULES_V2
    assert (project / "a/AGENT.md").read_text() == _RULES_V1 + "Ours.\n"
    line = _kept_line(r, "a/AGENT.md")
    assert "not carried to a/AGENTS.md:" in line, line
    assert "holds no a/AGENTS.md" in line, line
    assert "move its text into a/AGENTS.md by hand, then remove a/AGENT.md" in line


def test_a_new_whose_twin_will_not_render_cannot_be_judged_and_is_refused(tmp_path):
    template, project, env = _rename_setup(tmp_path)
    _git(template, env, "mv", "a/AGENTS.md", "a/AGENTS.md.jinja")
    (template / "a/AGENTS.md.jinja").write_text("{{ no_such_answer }}\n")
    _git(template, env, "commit", "-qam", "v3 renders it")

    r = _carry(project, env, template, "AGENT.md:AGENTS.md")

    assert r.returncode == 0, r.stdout + r.stderr
    assert (project / "a/AGENTS.md").read_text() == _RULES_V2
    assert (project / "a/AGENT.md").read_text() == _RULES_V1 + "Ours.\n"
    line = _kept_line(r, "a/AGENT.md")
    assert "AGENTS.md.jinja" in line and "would not render" in line, line
    assert "move its text into a/AGENTS.md by hand, then remove a/AGENT.md" in line


def _stamped_setup(tmp_path):
    """_rename_setup with governed frontmatter, so `is_edited` discounts the
    `updated:` value: (template, project, env, v2 text, edited OLD text)."""
    v1 = _doc("Rules")
    v2 = _doc("Rules, renamed")
    ours = _doc("Rules", owner="us")
    return _rename_setup(tmp_path, v1, v2, ours) + (v2, ours)


def test_a_new_that_differs_from_the_template_only_in_its_stamp_is_carried(tmp_path):
    template, project, env, v2, ours = _stamped_setup(tmp_path)
    (project / "a/AGENTS.md").write_text(
        v2.replace("2026-01-01", "2026-07-07"), encoding="utf-8"
    )

    r = _carry(project, env, template, "AGENT.md:AGENTS.md")

    assert r.returncode == 0, r.stdout + r.stderr
    assert (project / "a/AGENTS.md").read_text() == v2.replace(
        "owner: TBD", "owner: us"
    )
    assert not (project / "a/AGENT.md").exists()
    assert "carried a/AGENT.md to a/AGENTS.md" in r.stderr, r.stderr


def test_a_new_that_differs_from_the_template_in_one_other_byte_is_refused(tmp_path):
    template, project, env, v2, ours = _stamped_setup(tmp_path)
    own = v2.replace("owner: TBD", "owner: them").replace("2026-01-01", "2026-07-07")
    (project / "a/AGENTS.md").write_text(own, encoding="utf-8")

    r = _carry(project, env, template, "AGENT.md:AGENTS.md")

    assert r.returncode == 0, r.stdout + r.stderr
    assert (project / "a/AGENTS.md").read_text() == own
    assert (project / "a/AGENT.md").read_text() == ours
    line = _kept_line(r, "a/AGENT.md")
    assert "not carried to a/AGENTS.md: a/AGENTS.md is not what the template" in line
    assert "move its text into a/AGENTS.md by hand, then remove a/AGENT.md" in line


def test_a_rerun_carries_when_new_holds_the_old_text_with_a_moved_stamp(tmp_path):
    template, project, env, v2, ours = _stamped_setup(tmp_path)
    restamped = ours.replace("2026-01-01", "2026-08-08")
    (project / "a/AGENTS.md").write_text(restamped, encoding="utf-8")

    r = _carry(project, env, template, "AGENT.md:AGENTS.md")

    assert r.returncode == 0, r.stdout + r.stderr
    assert not (project / "a/AGENT.md").exists()
    assert (project / "a/AGENTS.md").read_text() == restamped
    assert "carried a/AGENT.md to a/AGENTS.md" in r.stderr, r.stderr


# --- `--prune PATH`: compare with the render, without evaluating old exclusions ---

_PRUNE_V1 = {
    "d/a.txt": "template a\n",
    "d/sub/b.txt": "template b\n",
    "d/c.txt.jinja": "c of {{ project_name }}\n",
    "d/edited.txt": "template edited\n",
    "pages.yml": "# keel's pages workflow\n",
}


def _prune_setup(tmp_path, project_files, answers="project_name: demo\n"):
    """(template, project, env): a template tagged v1 holding _PRUNE_V1 and a
    committed project holding *project_files* and the answers file."""
    work = tmp_path / "gitwork"
    work.mkdir()
    env = hermetic_git.git_env(work)
    template = tmp_path / "template"
    template.mkdir()
    _git(template, env, "init", "-q", "-b", "main")
    _write(template, _PRUNE_V1)
    _git(template, env, "add", "-A")
    _git(template, env, "commit", "-qm", "v1")
    _git(template, env, "tag", "v1")
    project = tmp_path / "project"
    project.mkdir()
    _git(project, env, "init", "-q", "-b", "main")
    _write(project, dict(project_files, **{".answers.yml": answers}))
    _git(project, env, "add", "-A")
    _git(project, env, "commit", "-qm", "generated at v1")
    return template, project, env


def _prune(project, env, template, *paths, ref="v1"):
    argv = ["--template", str(template), "--from", ref, "--answers", ".answers.yml"]
    for value in paths:
        argv += ["--prune", value]
    return _guard(project, env, *argv)


_RENDERED = {
    "d/a.txt": "template a\n",
    "d/sub/b.txt": "template b\n",
    "d/c.txt": "c of demo\n",
    "d/edited.txt": "template edited\n",
}


def test_a_pruned_directory_loses_only_the_files_the_template_rendered(tmp_path):
    """Each file keel rendered and the project left is removed one by one, and
    so is the directory it leaves empty; the project's own file under it and
    the file it edited stay, each named once with the reason."""
    files = dict(_RENDERED, **{"d/edited.txt": "ours\n", "d/sub/mine.txt": "ours\n"})
    template, project, env = _prune_setup(tmp_path, files)
    r = _prune(project, env, template, "d")
    assert r.returncode == 0, r.stdout + r.stderr
    left = sorted(
        rel
        for rel, (_mode, body) in _state(project).items()
        if rel.startswith("d/") and body is not None
    )
    assert left == ["d/edited.txt", "d/sub/mine.txt"], left
    lines = r.stderr.strip().splitlines()
    assert len(lines) == 2, r.stderr
    assert lines[0].startswith("kept d/edited.txt: the project edited it"), lines[0]
    assert lines[1].startswith("kept d/sub/mine.txt: "), lines[1]
    assert "held no d/sub/mine.txt at v1" in lines[1], lines[1]
    assert "git rm" in lines[1], lines[1]


def test_a_pruned_directory_nothing_of_the_project_is_in_goes_away_whole(tmp_path):
    template, project, env = _prune_setup(tmp_path, _RENDERED)
    for _ in range(2):  # the second run is a fixed point
        r = _prune(project, env, template, "d")
        assert r.returncode == 0, r.stdout + r.stderr
        assert r.stderr == "", r.stderr
        assert not (project / "d").exists()
    assert (project / ".answers.yml").is_file()


@pytest.mark.parametrize("staying", ["Dockerfile", "README.md", "link", None])
@pytest.mark.parametrize(
    "directory", ["containers", "api/edge_nginx", "src/backend/showcase"]
)
def test_pruned_directory_labels_follow_top_level_files_that_stay(
    tmp_path, staying, directory
):
    labels = {
        "README.md": "# Container definitions\n",
        "AGENTS.md": "# Container rules\n",
        "CLAUDE.md": "@AGENTS.md\n",
    }
    rendered = {directory + "/" + name: body for name, body in labels.items()}
    rendered.update(
        {directory + "/nested/" + name: body for name, body in labels.items()}
    )
    rendered[directory + "/.keep"] = ""
    files = dict(rendered)
    if staying == "Dockerfile":
        files[directory + "/Dockerfile"] = "FROM scratch\n"
    elif staying == "README.md":
        files[directory + "/README.md"] = "# Project container notes\n"
    template, project, env = _prune_setup(tmp_path, files)
    _write(template, rendered)
    _git(template, env, "add", "-A")
    _git(template, env, "commit", "-qm", "directory labels")
    if staying == "link":
        os.symlink("missing", str(project / directory / "link"))

    first = _prune(project, env, template, directory, ref="HEAD")

    assert first.returncode == 0, first.stderr
    expected = set()
    if staying:
        expected.add(staying)
        if "/" not in directory:
            expected.update(labels)
    actual = set(_state(project / directory)) if expected else set()
    assert actual == expected
    if not expected:
        assert not (project / directory).exists()
    for name in expected.intersection(labels):
        assert (project / directory / name).read_text() == files[directory + "/" + name]
        if name != staying:
            assert (
                "kept %s/%s: the directory still holds other files and check_B "
                "needs its labels" % (directory, name)
            ) in first.stderr
    before = _state(project)
    again = _prune(project, env, template, directory, ref="HEAD")
    assert again.returncode == 0, again.stderr
    assert _state(project) == before
    assert again.stderr == first.stderr


def test_pruned_top_level_directory_restores_only_labels_head_holds(tmp_path):
    files = {"containers/README.md": "# Containers\n"}
    template, project, env = _prune_setup(
        tmp_path, dict(files, **{"containers/Dockerfile": "FROM scratch\n"})
    )
    _write(template, files)
    _git(template, env, "add", "-A")
    _git(template, env, "commit", "-qm", "one label")
    (project / "containers/README.md").unlink()

    result = _prune(project, env, template, "containers", ref="HEAD")

    assert result.returncode == 0, result.stderr
    assert "kept containers/README.md: restored from HEAD" in result.stderr
    assert set(_state(project / "containers")) == {
        "README.md",
        "Dockerfile",
    }
    before = _state(project)
    again = _prune(project, env, template, "containers", ref="HEAD")
    assert again.returncode == 0, again.stderr
    assert _state(project) == before


def test_a_pruned_file_the_project_wrote_itself_is_kept_and_named(tmp_path):
    """The project generated without keel's pages workflow and wrote its own at
    the same path with differing bytes: it is kept and named."""
    template, project, env = _prune_setup(tmp_path, {"pages.yml": "# ours\n"})
    r = _prune(project, env, template, "pages.yml")
    assert r.returncode == 0, r.stdout + r.stderr
    assert (project / "pages.yml").read_text() == "# ours\n"
    assert r.stderr.startswith("kept pages.yml: the project edited it"), r.stderr
    assert len(r.stderr.strip().splitlines()) == 1, r.stderr


def test_a_pruned_file_as_the_template_rendered_it_is_removed(tmp_path):
    template, project, env = _prune_setup(
        tmp_path, {"pages.yml": _PRUNE_V1["pages.yml"]}
    )
    r = _prune(project, env, template, "pages.yml", "never/there.txt")
    assert r.returncode == 0, r.stdout + r.stderr
    assert not (project / "pages.yml").exists()
    assert r.stderr == "", r.stderr


@pytest.mark.parametrize("action", ["prune", "deleted", "retire"])
@pytest.mark.parametrize("template_mode, head_mode", [(0o644, 0o755), (0o755, 0o644)])
@pytest.mark.parametrize("rel", ["d/a.txt", "d/c.txt"])
def test_a_retired_file_with_only_a_committed_mode_edit_is_kept(
    tmp_path, action, template_mode, head_mode, rel
):
    template, project, env = _prune_setup(
        tmp_path, _RENDERED, answers="project_name: demo\nci_pipeline: both\n"
    )
    source = rel + ".jinja" if rel == "d/c.txt" else rel
    os.chmod(template / source, template_mode)
    _git(template, env, "add", source)
    _git(template, env, "commit", "--allow-empty", "-qm", "template mode")
    os.chmod(project / rel, head_mode)
    _git(project, env, "add", rel)
    _git(project, env, "commit", "--allow-empty", "-qm", "project mode")
    # The worktree mode disagrees with HEAD: the verdict must use git's mode.
    os.chmod(project / rel, template_mode)
    if action == "deleted":
        (project / rel).unlink()
        r = _guard(
            project,
            env,
            "--template",
            str(template),
            "--from",
            "HEAD",
            "--answers",
            ".answers.yml",
        )
    elif action == "retire":
        r = _guard(
            project,
            env,
            "--template",
            str(template),
            "--from",
            "HEAD",
            "--answers",
            ".answers.yml",
            "--retire",
            "hub:" + rel,
            "--marker",
            _MARKER,
            "--answer-key",
            "ci_pipeline",
            "--answer-all",
            "both",
        )
    else:
        r = _prune(project, env, template, "d", ref="HEAD")
    assert r.returncode == 0, r.stdout + r.stderr
    assert (project / rel).is_file(), r.stdout + r.stderr
    assert (project / rel).read_text() == _RENDERED[rel]
    line = next(
        line for line in r.stderr.splitlines() if line.startswith("kept " + rel)
    )
    assert "mode" in line and "changed" in line, line
    if action == "deleted":
        assert stat.S_IMODE((project / rel).stat().st_mode) == head_mode


@pytest.mark.parametrize("content", ["plain", "rendered", "undefined"])
def test_a_jinja_twin_is_the_only_retirement_baseline(tmp_path, content):
    project_text = "a of demo\n" if content == "rendered" else _PRUNE_V1["d/a.txt"]
    template, project, env = _prune_setup(tmp_path, {"d/a.txt": project_text})
    twin = "a of {{ project_name }}\n" if content != "undefined" else "{{ missing }}\n"
    _write(template, {"d/a.txt.jinja": twin})
    # The plain sibling's mode must not be used for the rendered twin either.
    os.chmod(template / "d/a.txt", 0o755)
    _git(template, env, "add", "-A")
    _git(template, env, "commit", "-qm", "rendered twin wins")
    r = _prune(project, env, template, "d", ref="HEAD")
    assert r.returncode == 0, r.stdout + r.stderr
    if content == "rendered":
        assert not (project / "d/a.txt").exists(), r.stderr
    else:
        assert (project / "d/a.txt").read_text() == project_text, r.stdout + r.stderr
        assert "kept d/a.txt:" in r.stderr
        if content == "undefined":
            assert "would not render" in r.stderr


def test_a_project_made_identical_excluded_file_is_removed_as_documented(tmp_path):
    template, project, env = _prune_setup(
        tmp_path,
        {"pages.yml": _PRUNE_V1["pages.yml"]},
        answers="frontend_stack: none\n",
    )
    r = _prune(project, env, template, "pages.yml")
    assert r.returncode == 0, r.stdout + r.stderr
    assert not (project / "pages.yml").exists()
    assert r.stderr == ""
    guide = (_ROOT / "docs/guides/generate-and-upgrade.md").read_text()
    assert "project-made file" in guide
    assert "old exclusions" in guide


def test_a_link_in_a_pruned_path_is_kept_and_never_followed(tmp_path):
    """A link is not a file keel wrote, and what it points at is not the
    update's to judge: neither the link nor the target's files are touched."""
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "a.txt").write_text(_PRUNE_V1["d/a.txt"])
    template, project, env = _prune_setup(tmp_path, {"d/a.txt": _PRUNE_V1["d/a.txt"]})
    os.symlink(str(outside), str(project / "d" / "lnk"))
    os.symlink(str(outside / "a.txt"), str(project / "d" / "file-lnk"))
    os.symlink(str(outside), str(project / "whole"))
    r = _prune(project, env, template, "d", "whole")
    assert r.returncode == 0, r.stdout + r.stderr
    assert (outside / "a.txt").read_text() == _PRUNE_V1["d/a.txt"]
    for rel in ("d/lnk", "d/file-lnk", "whole"):
        assert os.path.islink(str(project / rel)), rel
        assert "kept %s: " % rel in r.stderr, r.stderr
    assert not (project / "d" / "a.txt").exists()


def test_a_prune_the_job_cannot_judge_keeps_every_file(tmp_path):
    """An unresolvable --from is a failure that leaves the tree as it was."""
    template, project, env = _prune_setup(tmp_path, _RENDERED)
    before = _state(project)
    r = _prune(project, env, template, "d", ref="no-such-ref")
    assert r.returncode == 2, r.stdout + r.stderr
    assert _state(project) == before


@pytest.mark.parametrize("value", ["/etc", "../x", "d/../../x", "."])
def test_a_prune_path_that_leaves_the_project_exits_2(tmp_path, value):
    template, project, env = _prune_setup(tmp_path, _RENDERED)
    before = _state(project)
    r = _prune(project, env, template, value)
    assert r.returncode == 2, r.stdout + r.stderr
    assert value in r.stderr, r.stderr
    assert _state(project) == before


def test_an_empty_prune_prunes_nothing(tmp_path):
    template, project, env = _prune_setup(tmp_path, _RENDERED)
    before = _state(project)
    r = _prune(project, env, template, "")
    assert r.returncode == 0, r.stdout + r.stderr
    assert _state(project) == before


def test_a_prune_run_after_a_carry_does_not_put_the_carried_file_back(tmp_path):
    """copier runs one prune migration per retired path after the first
    migration, which carried. A `--prune` run alone must not judge the files
    copier deleted again: it would find the carried AGENT.md still deleted at
    HEAD and put it back beside the AGENTS.md it was moved to."""
    template, project, env = _rename_setup(tmp_path)
    r = _carry(project, env, template, "AGENT.md:AGENTS.md", quiet=True)
    assert r.returncode == 0, r.stdout + r.stderr
    first = _state(project)
    r = _prune(project, env, template, "never/there.txt")
    assert r.returncode == 0, r.stdout + r.stderr
    assert r.stderr == "", r.stderr
    assert _state(project) == first
