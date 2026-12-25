"""
title: Test helper — a git environment that ignores the developer's machine
kind: tests
layer: n/a
summary: One canonical hermetic git config for every test that shells out to git or lets copier do it. Neutralises global + system config AND `core.excludesFile`, whose default value git reads from $XDG_CONFIG_HOME/git/ignore with no config entry at all — so GIT_CONFIG_GLOBAL/SYSTEM alone do not reach it and a single `*.yml` line on someone's laptop fails a correct tree. The hermetic environment is also free of the parent's repository context: `repo_context_names` reads config/project.json `child_env.repo_context_names` through scripts/child_env.py, and `git_env` drops every one, so a test started from a git hook never runs git against the repository being committed. Nor does it carry a parent's injected git configuration: `config_injection` reads `child_env.config_injection_names` and `config_injection_prefixes` the same way, and `drop_config_injection` (called by `git_env` and by tests/conftest.py at import) removes every member. Inside a gate run, whose date arrives in the variable config/project.json `evidence.run_date.env` names, `git_env_vars` also dates every commit by that run through scripts/run_date.py `git_dates`, so a tree the suite commits after midnight is not dated a day past the `updated:` stamps the run wrote, which the freshness judge would call committed stale.
"""

import os
import subprocess
import sys

# Every knob below broke a real run, or would have:
#   user.*             — `git commit` refuses without an identity
#   init.defaultBranch — assertions that name `main`
#   commit/tag.gpgSign — a signing prompt hangs the suite
#   core.fsmonitor     — a stale daemon reports phantom changes
#   gc.auto            — background gc racing a throwaway repo
#   core.excludesFile  — THE subtle one. It is not merely "another config key":
#     git falls back to $XDG_CONFIG_HOME/git/ignore (i.e. ~/.config/git/ignore)
#     as this key's DEFAULT, so replacing global+system config leaves it live.
#     `git add -A` then silently skips files the test expects to be staged and
#     the failure surfaces far away, as a false red on a correct tree.
#     Pinning it at os.devnull is what actually disarms the XDG fallback.
HERMETIC_GITCONFIG = (
    "[user]\n\tname = Keel Test\n\temail = keel-test@example.invalid\n"
    "[init]\n\tdefaultBranch = main\n"
    "[commit]\n\tgpgsign = false\n"
    "[tag]\n\tgpgSign = false\n"
    "[core]\n\texcludesFile = %s\n\tfsmonitor = false\n"
    "[gc]\n\tauto = 0\n"
) % os.devnull


def git_env_vars(work_dir):
    """Write the hermetic config under work_dir; return the env vars that select it.

    Returned as a plain dict so a caller can either splice it into a subprocess
    `env=` (see `git_env`) or feed it to `monkeypatch.setenv` when the git calls
    are made by a library — copier shells out to git itself, so the
    neutralisation has to be the environment, not `git -c`. Inside a gate run
    it also carries `commit_dates`, whose run-date reader uses the config
    loader for the process variable.
    """
    cfg = os.path.join(str(work_dir), "gitconfig")
    with open(cfg, "w", encoding="utf-8") as fh:
        fh.write(HERMETIC_GITCONFIG)
    env = {
        "GIT_CONFIG_GLOBAL": cfg,
        "GIT_CONFIG_SYSTEM": os.devnull,
        "GIT_CONFIG_NOSYSTEM": "1",
    }
    env.update(commit_dates())
    return env


def commit_dates(environ=None):
    """GIT_AUTHOR_DATE and GIT_COMMITTER_DATE for a commit a test makes inside
    the gate run *environ* carries: scripts/run_date.py `git_dates` under this
    checkout's config/project.json, {} outside a run. A run date that cannot
    be the run's raises RunDateError, as every reader of it does. With no
    mapping, the reader uses the process variable through the config loader."""
    _scripts_on_path(_REPO_ROOT)
    import run_date

    return run_date.git_dates(environ, run_date.load(_REPO_ROOT), root=_REPO_ROOT)


def _scripts_on_path(root):
    scripts = os.path.join(str(root), "scripts")
    if scripts not in sys.path:
        sys.path.insert(0, scripts)


def _policy(root):
    """scripts/child_env.py's policy for *root*'s config/project.json.

    Read through child_env's own validator, so the suite strips exactly what
    build_child_env holds back. A manifest the policy refuses is an
    AssertionError naming why: a broken key must not quietly strip nothing."""
    _scripts_on_path(_REPO_ROOT)
    import child_env
    import config_loader

    try:
        manifest = config_loader.read(str(root))
        config_loader.resolve(
            manifest,
            config_loader.rows(("child_env",)),
            config_loader.CONFIG_FILE,
            environ={},
        )
    except config_loader.ConfigError as exc:
        raise AssertionError("; ".join(exc.lines)) from exc
    policy, errs = child_env.child_env_policy(manifest)
    assert policy is not None, "config/project.json child_env: " + "; ".join(errs)
    return policy


def repo_context_names(root):
    """config/project.json `child_env.repo_context_names` under *root*, validated."""
    return _policy(root).repo_context


def config_injection(root):
    """(names, prefixes): config/project.json `child_env.config_injection_names`
    and `config_injection_prefixes` under *root*, validated."""
    policy = _policy(root)
    return policy.config_injection, policy.config_injection_prefixes


def drop_config_injection(env, root):
    """Remove from the mapping *env*, in place, every configuration-injection
    variable *root*'s policy names (GIT_CONFIG_PARAMETERS, GIT_CONFIG_KEY_<n>,
    ...): a parent's `git -c` settings override the hermetic GIT_CONFIG_GLOBAL."""
    names, prefixes = config_injection(root)
    for key in [k for k in env if k in names or k.startswith(tuple(prefixes))]:
        del env[key]


_REPO_ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))


def git_env(work_dir):
    """The current environment minus the parent's repository context, plus
    `git_env_vars`, and minus any configuration a parent injected through
    GIT_CONFIG_* — ready for subprocess `env=`."""
    dropped = set(repo_context_names(_REPO_ROOT))
    env = {k: v for k, v in os.environ.items() if k not in dropped}
    drop_config_injection(env, _REPO_ROOT)
    env.update(git_env_vars(work_dir))
    return env


def clone_including_worktree(src, dest, work):
    """Clone the repo at *src* into *dest* INCLUDING its uncommitted working tree.

    `git clone` carries only HEAD, so an edit you have not committed yet is
    invisible to the template a generation test actually exercises. That is not
    hypothetical: a whole `_migrations` block sat in the working tree while the
    update suite ran against a clone that had none, so the migrations "silently
    did nothing" — they did not exist. The symptom (a feature that no-ops) looks
    nothing like the cause (the harness tests a different tree), which is what
    made it expensive.

    So replay the working-tree diff as a real commit in the clone: what you are
    editing is what gets tested. On a clean tree — CI, and any run after you
    commit — the patch is empty and this is exactly a plain clone.

    `git diff-index -p --binary --find-renames HEAD` covers modifications,
    deletions and files already `git add`ed without refreshing the source index.
    A non-ignored untracked file is refused before cloning, because that patch
    cannot carry it; `git add -N` makes it visible without staging its contents.

    The clone is also a CLEAN checkout, which is the condition generation
    determinism is stated under: copier renders a dirty template by committing it
    afresh each run, and two such commits differ in their sha (see
    docs/guides/idempotency.md §6). `make new` refuses a dirty template for the
    same reason.
    """
    _scripts_on_path(_REPO_ROOT)
    from child_env import build_child_env

    # The allowlist carries the run-date variable, so a child's environment
    # answers this and the helper needs no read of its own.
    dates = commit_dates(build_child_env())

    def _git(*argv, **kwargs):
        cwd = kwargs.pop("cwd")
        r = subprocess.run(
            ("git",) + argv,
            cwd=str(cwd),
            capture_output=True,
            text=True,
            env=build_child_env(extra=dates),
        )
        assert r.returncode == 0, "git %s failed:\n%s%s" % (
            " ".join(argv),
            r.stdout,
            r.stderr,
        )
        return r.stdout

    untracked = _git("ls-files", "--others", "--exclude-standard", "-z", cwd=src)
    paths = untracked.split("\0")[:-1]
    assert not paths, (
        "cannot clone a working tree with %d non-ignored untracked files "
        "(first 10): %s; add scratch paths to .git/info/exclude, or use "
        "git add -N for files that belong in the clone, then retry"
        % (len(paths), ", ".join(repr(path) for path in paths[:10]))
    )
    _git("clone", "--quiet", "--no-hardlinks", str(src), str(dest), cwd=work)
    patch = subprocess.run(
        ("git", "diff-index", "-p", "--binary", "--find-renames", "HEAD"),
        cwd=str(src),
        capture_output=True,
        env=build_child_env(),
    )
    assert patch.returncode == 0, patch.stderr.decode("utf-8", "replace")
    if patch.stdout.strip():
        applied = subprocess.run(
            ("git", "apply", "--index", "-"),
            cwd=str(dest),
            input=patch.stdout,
            capture_output=True,
            env=build_child_env(),
        )
        assert applied.returncode == 0, (
            "could not replay the working tree onto its clone:\n"
            + applied.stderr.decode("utf-8", "replace")
        )
        _git("commit", "--quiet", "-m", "uncommitted working tree under test", cwd=dest)
    return dest
