"""
title: Integration — every Slice: trailer names a slice the plan declares
kind: tests
layer: n/a
summary: Checks the git history: every `Slice:` line in a commit names a slice that a plan declares, and every commit subject follows the project's format. It is the git half of CONVENTIONS section 20.

A commit carries at most one `Slice:` trailer, and never an id from another repository.
A `Slice:` or `Backlog:` line outside the trailer block is a finding, because git does
not read it as a trailer. Commits up to `work_naming.adoption_boundary` are not judged,
and a boundary that is no ancestor of HEAD fails.

With no git, no commit or no trailer in range, the trailer check skips and says what it
counted. The subject check judges every non-merge commit after its own boundary and
refuses an empty range. It is no check_* letter because check_structure.py never calls
git (ADR K-0009). The cases that plant each fault are in test_work_trailers_proof.py,
which stays in the template.
"""

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Callable

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))
sys.path.insert(0, str(_ROOT / "scripts" / "jobs"))

import check_structure as cs  # noqa: E402
import child_env  # noqa: E402
import commit_subject  # noqa: E402
import config_loader  # noqa: E402
import review_docs  # noqa: E402
from scripts.bounded_match import match_values  # noqa: E402

pytestmark = pytest.mark.integration

# A commit's fields and records are split on bytes git never writes into a
# message: NUL between fields, the record separator after each commit.
_FIELD = "\x00"
_RECORD = "\x1e"
_LOG_FORMAT = "%H%x00%(trailers:only,unfold)%x00%B%x1e"
_TRAILER_LINE = re.compile(r"^([A-Za-z0-9][A-Za-z0-9-]*)\s*:\s*(.*)$")


class TrailerGateError(AssertionError):
    """The gate cannot judge: a boundary that does not resolve, or a git call
    that fails where it should not. Raised, never skipped."""


def _git(root, env, *args):
    proc = subprocess.run(
        review_docs.git_argv(str(root), *args),
        cwd=str(root),
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        universal_newlines=True,
        env=env,
    )
    return proc.returncode, proc.stdout, proc.stderr


def trailer_findings(root, env=None):
    """Judge the work trailers of the commits at *root*.

    Returns {"skip": reason or None, "commits": n, "trailers": n, "findings":
    ["<sha12>: message", ...]}. Raises TrailerGateError when the configured
    adoption boundary is not an ancestor of HEAD."""
    env = child_env.build_child_env() if env is None else env
    out = {"skip": None, "commits": 0, "trailers": 0, "findings": []}
    if shutil.which("git") is None:
        out["skip"] = "no git on PATH -- trailers cannot be read"
        return out
    with open(
        os.path.join(str(root), "config", "project.json"), encoding="utf-8"
    ) as fh:
        manifest = json.load(fh)
    policy, perrs = cs.work_naming_policy(manifest)
    if policy is None:
        raise TrailerGateError("config/project.json: " + "; ".join(perrs))
    rc, inside, _e = _git(root, env, "rev-parse", "--is-inside-work-tree")
    if rc != 0 or inside.strip() != "true":
        out["skip"] = "not a git work tree -- trailers cannot be read"
        return out
    rc, _o, _e = _git(root, env, "rev-parse", "--verify", "-q", "HEAD")
    if rc != 0:
        out["skip"] = "no commit yet -- no trailer to judge"
        return out
    span = "HEAD"
    boundary = policy["adoption_boundary"]
    if boundary is not None:
        rc, _o, err = _git(
            root, env, "rev-parse", "--verify", "-q", boundary + "^{commit}"
        )
        if rc != 0:
            raise TrailerGateError(
                "work_naming.adoption_boundary %r does not resolve to a commit"
                % boundary
            )
        rc, _o, err = _git(root, env, "merge-base", "--is-ancestor", boundary, "HEAD")
        if rc != 0:
            raise TrailerGateError(
                "work_naming.adoption_boundary %r is not an ancestor of HEAD: "
                "the range it opens would judge nothing it means to" % boundary
            )
        span = boundary + "..HEAD"
    rc, log, err = _git(root, env, "log", "--format=" + _LOG_FORMAT, span)
    if rc != 0:
        raise TrailerGateError("git log %s failed: %s" % (span, err.strip()))
    grammar = cs.id_grammar(policy)
    declared = set(
        cs.plan_inventory(str(root), policy, cs.work_owner(manifest))["slices"]
    )
    keys = {
        policy["slice_trailer"].lower(): policy["slice_trailer"],
        policy["backlog_trailer"].lower(): policy["backlog_trailer"],
    }
    body_key = re.compile(
        r"^\s*(%s)\s*:\s*(.*?)\s*$" % "|".join(re.escape(k) for k in sorted(keys)),
        re.IGNORECASE,
    )
    records = [
        record.lstrip("\n") for record in log.split(_RECORD) if record.lstrip("\n")
    ]
    backlog_values = []
    for record in records:
        _sha, trailers, body = record.split(_FIELD, 2)
        for line in trailers.splitlines():
            m = _TRAILER_LINE.match(line)
            if m and m.group(1).lower() == policy["backlog_trailer"].lower():
                backlog_values.append(m.group(2).strip())
        for line in body.splitlines():
            m = body_key.match(line)
            if m and keys[m.group(1).lower()] == policy["backlog_trailer"]:
                backlog_values.append(m.group(2))
    backlog_matches = dict(
        zip(
            backlog_values,
            match_values(
                policy["backlog_id"],
                "work_naming.backlog_id",
                backlog_values,
                "search",
                root=str(root),
            ),
            strict=True,
        )
    )
    # A line is a misplaced trailer only when its value has the shape its key
    # carries; "slice: split the parser" in an old history is prose.
    shaped: dict[str, Callable[[str], bool]] = {
        policy["slice_trailer"]: lambda v: grammar["mention"].fullmatch(v) is not None,
        policy["backlog_trailer"]: lambda v: backlog_matches[v],
    }
    for record in records:
        sha, trailers, body = record.split(_FIELD, 2)
        out["commits"] += 1
        tag = sha[:12] + ": "
        parsed = {}
        for line in trailers.splitlines():
            m = _TRAILER_LINE.match(line)
            if not m or m.group(1).lower() not in keys:
                continue
            key, value = m.group(1), m.group(2).strip()
            out["trailers"] += 1
            want = keys[key.lower()]
            parsed.setdefault(want, []).append(value)
            if key != want:
                out["findings"].append(
                    tag + "trailer key %r is spelled %r (work_naming)" % (key, want)
                )
        slices = parsed.get(policy["slice_trailer"], [])
        if len(slices) > 1:
            out["findings"].append(
                tag
                + "more than one %s: trailer (%s); a commit delivers one slice"
                % (policy["slice_trailer"], ", ".join(slices))
            )
        for value in slices:
            mention = grammar["mention"].fullmatch(value)
            if mention and mention.group("prefix"):
                out["findings"].append(
                    tag + "%s: %s carries a repository prefix; a commit names a "
                    "slice of its own repository, bare"
                    % (policy["slice_trailer"], value)
                )
            elif not grammar["slice"].fullmatch(value):
                out["findings"].append(
                    tag
                    + "%s: %r is not a %s id"
                    % (policy["slice_trailer"], value, policy["slice_id"])
                )
            elif value not in declared:
                out["findings"].append(
                    tag
                    + "%s: %s names no slice a plan doc in the tree declares"
                    % (policy["slice_trailer"], value)
                )
        for value in parsed.get(policy["backlog_trailer"], []):
            if not backlog_matches[value]:
                out["findings"].append(
                    tag
                    + "%s: %r does not match work_naming.backlog_id"
                    % (policy["backlog_trailer"], value)
                )
        seen = {}
        for line in body.splitlines():
            m = body_key.match(line)
            if m:
                want = keys[m.group(1).lower()]
                if shaped[want](m.group(2)):
                    seen[want] = seen.get(want, 0) + 1
        for want in sorted(seen):
            read = [v for v in parsed.get(want, []) if shaped[want](v)]
            stray = seen[want] - len(read)
            if stray > 0:
                out["findings"].append(
                    tag + "%d %s: line(s) outside the trailer block; git reads a "
                    "trailer only in the message's last paragraph" % (stray, want)
                )
    if out["commits"] == 0:
        out["skip"] = "no commit after work_naming.adoption_boundary %s" % boundary
    elif out["trailers"] == 0 and not out["findings"]:
        out["skip"] = "no %s: or %s: trailer in %d commit(s)" % (
            policy["slice_trailer"],
            policy["backlog_trailer"],
            out["commits"],
        )
    return out


def subject_findings(root, env=None):
    """Judge non-merge subjects, counting merges separately and refusing zero."""
    env = child_env.build_child_env() if env is None else env
    out = {"skip": None, "refusal": None, "commits": 0, "merges": 0, "findings": []}
    if shutil.which("git") is None:
        out["skip"] = "no git on PATH -- subjects cannot be read"
        return out
    try:
        policy = commit_subject.load_policy(str(root))
    except config_loader.ConfigError as exc:
        raise TrailerGateError(str(exc)) from exc
    rc, inside, _e = _git(root, env, "rev-parse", "--is-inside-work-tree")
    if rc != 0 or inside.strip() != "true":
        out["skip"] = "not a git work tree -- subjects cannot be read"
        return out
    rc, _o, _e = _git(root, env, "rev-parse", "--verify", "-q", "HEAD")
    if rc != 0:
        out["refusal"] = "no commit yet -- 0 commit(s) judged"
        return out
    span = "HEAD"
    boundary = policy["adoption_boundary"]
    if boundary is not None:
        rc, resolved, _e = _git(
            root, env, "rev-parse", "--verify", "-q", boundary + "^{commit}"
        )
        if rc != 0:
            raise TrailerGateError(
                "commit_subject.adoption_boundary %r does not resolve to a commit"
                % boundary
            )
        resolved = resolved.strip()
        rc, _o, _e = _git(root, env, "merge-base", "--is-ancestor", resolved, "HEAD")
        if rc != 0:
            raise TrailerGateError(
                "commit_subject.adoption_boundary %r is not an ancestor of HEAD: "
                "the range it opens would judge nothing it means to" % boundary
            )
        span = resolved + "..HEAD"
    rc, log, err = _git(root, env, "log", "--format=%H%x00%P%x00%s%x1e", span)
    if rc != 0:
        raise TrailerGateError("git log %s failed: %s" % (span, err.strip()))
    for record in log.split(_RECORD):
        record = record.lstrip("\n")
        if not record:
            continue
        sha, parents, subject = record.split(_FIELD, 2)
        if len(parents.split()) > 1:
            out["merges"] += 1
            continue
        out["commits"] += 1
        out["findings"].extend(
            sha[:12] + ": " + finding
            for finding in commit_subject.subject_findings(subject, policy)
        )
    if out["commits"] == 0:
        out["refusal"] = (
            "no commit after commit_subject.adoption_boundary %s; 0 commit(s) judged"
            % boundary
        )
    return out


def _boundary_note(key):
    """Say how a project with older history leaves it out of the gate.

    The text holds for every value the key takes: the range judged is
    boundary..HEAD, so the boundary commit itself is outside it, and null opens
    no boundary at all. It does not say every commit is then judged: the subject
    gate counts a merge and never judges its subject, whatever the key holds."""
    return (
        "config/project.json %s names a commit. That commit and every commit "
        "reachable from it are not judged. null sets no boundary. "
        "Set it to the last commit to leave out, or reword the commits "
        "where history can still be rewritten." % key
    )


def _subject_failure(result):
    return "%d finding(s) in %d commit(s), %d merge(s) not judged:\n%s\n%s" % (
        len(result["findings"]),
        result["commits"],
        result["merges"],
        "\n".join(result["findings"]),
        _boundary_note("commit_subject.adoption_boundary"),
    )


def _trailer_failure(result):
    return "%d finding(s) in %d commit(s):\n%s\n%s" % (
        len(result["findings"]),
        result["commits"],
        "\n".join(result["findings"]),
        _boundary_note("work_naming.adoption_boundary"),
    )


def test_every_commit_subject_matches_policy():
    """The real history uses the same matcher as the message-file CLI."""
    result = subject_findings(_ROOT)
    if result["skip"]:
        pytest.skip(result["skip"])
    assert result["refusal"] is None, result
    assert not result["findings"], _subject_failure(result)


def test_every_work_trailer_names_a_declared_slice():
    """The real repository. A commit that delivers a slice says which, so the
    ledger, the plan row and the commit name the same unit of work."""
    result = trailer_findings(_ROOT)
    if result["skip"]:
        pytest.skip(result["skip"])
    assert not result["findings"], _trailer_failure(result)


@pytest.mark.parametrize("linked", [False, True], ids=["repository", "worktree"])
def test_subject_installed_hook_refuses_bad_and_allows_git_messages(tmp_path, linked):
    import optional_deps
    import script_copy
    from child_read import child_timeout
    from hermetic_git import git_env_vars

    optional_deps.importorskip("pre_commit", extra="dev")
    yaml = optional_deps.importorskip("yaml", extra="dev")
    pre_commit = Path(sys.executable).with_name("pre-commit")
    optional_deps.require_or_skip(
        pre_commit.is_file(),
        "dev",
        "pre-commit executable from the dev extra is absent",
    )
    shipped = yaml.safe_load((_ROOT / ".pre-commit-config.yaml").read_text("utf-8"))
    hooks = [
        hook
        for repo in shipped["repos"]
        for hook in repo["hooks"]
        if hook["id"] == "commit-subject"
    ]
    assert len(hooks) == 1, "shipped config must carry the commit-subject hook"
    assert shipped["default_install_hook_types"] == ["pre-commit", "commit-msg"]
    assert shipped["default_stages"] == ["pre-commit"]
    root = tmp_path / "repo"
    (root / "scripts").mkdir(parents=True)
    (root / "config").mkdir()
    # Follow transitive imports so the host hook can start in its isolated copy.
    script_copy.copy_with_imports(
        root, _ROOT, ("scripts/commit_subject.py", "config/project.json")
    )
    config = {
        key: shipped[key] for key in ("default_install_hook_types", "default_stages")
    }
    config["repos"] = [{"repo": "local", "hooks": hooks}]
    (root / ".pre-commit-config.yaml").write_text(
        yaml.safe_dump(config), encoding="utf-8"
    )
    env = child_env.build_child_env(
        extra={
            **git_env_vars(tmp_path),
            "PRE_COMMIT_HOME": str(tmp_path / "pre-commit"),
            "PATH": str(pre_commit.parent) + os.pathsep + os.defpath,
            "GIT_MERGE_AUTOEDIT": "no",
        }
    )

    def run(*argv):
        return subprocess.run(
            argv,
            cwd=root,
            env=env,
            capture_output=True,
            text=True,
            timeout=child_timeout(),
        )

    def git(*argv):
        proc = run("git", *argv)
        assert proc.returncode == 0, proc.stdout + proc.stderr
        return proc.stdout.strip()

    git("init", "-q")
    git("add", "-A")
    git("commit", "-qm", "chore: initial")
    if linked:
        worktree = tmp_path / "linked"
        git("worktree", "add", "-qb", "linked", str(worktree))
        root = worktree
    base_branch = git("symbolic-ref", "--short", "HEAD")
    before = git("rev-parse", "HEAD")
    installed = run(str(pre_commit), "install")
    assert installed.returncode == 0, installed.stdout + installed.stderr
    hooks_dir = root / git("rev-parse", "--git-common-dir") / "hooks"
    assert (hooks_dir / "pre-commit").is_file()
    assert (hooks_dir / "commit-msg").is_file()
    (root / "main").write_text("main", encoding="utf-8")
    git("add", "main")
    refused = run("git", "commit", "-m", "wip")
    assert refused.returncode != 0, refused.stdout + refused.stderr
    assert "does not match <type>" in refused.stdout + refused.stderr
    assert git("rev-parse", "HEAD") == before
    git("commit", "-m", "feat: ok")
    assert git("rev-parse", "HEAD") != before
    (root / "main").write_text("fixup", encoding="utf-8")
    git("add", "main")
    git("commit", "--fixup", "HEAD")
    assert git("log", "-1", "--format=%s") == "fixup! feat: ok"
    git("checkout", "-qb", "side")
    (root / "side").write_text("side", encoding="utf-8")
    git("add", "side")
    git("commit", "-qm", "feat: side")
    git("checkout", base_branch)
    # --no-commit exposes git's own marker and default message before the hook runs.
    git("merge", "--no-ff", "--no-commit", "side")
    gitdir = root / git("rev-parse", "--git-dir")
    assert (gitdir / "MERGE_HEAD").is_file()
    assert (gitdir / "MERGE_MSG").read_text("utf-8").startswith("Merge ")
    assert (gitdir / "COMMIT_EDITMSG").is_file()
    git("merge", "--abort")
    git("merge", "--no-ff", "side")
    assert git("log", "-1", "--format=%s").startswith("Merge ")
    assert len(git("rev-list", "--parents", "-1", "HEAD").split()) == 3
