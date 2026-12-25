"""
title: Unit — check_structure check_X (a child process gets an allowlisted environment)
kind: tests
layer: n/a
summary: check_X's rule, pinned: every subprocess/asyncio spawn in a .py at the repo root or under any top-level directory but tests/ (hidden, ignored and symlinked directories skipped) passes `env=` built by scripts/child_env.py `build_child_env`, directly or through a name every binding of which is a sole-target helper call and which is afterwards only read, in any scope; names resolve with Python's scope rules, so a binding in another scope never hides a spawn and a spawn name bound two ways in one scope is an error; a spawn API referenced without a call is an error; the environment argument of `os.execve`, `os.execvpe`, `os.posix_spawn`, `os.posix_spawnp`, `os.spawnve` and `os.spawnvpe` is judged as `env=` is, and a `*args` at or before it is an error; `os.system`, `os.popen`, `os.forkpty`, an `os.exec*`/`os.spawn*` with no environment argument (`os.execle` included), `pty.spawn` and `subprocess.getoutput` are errors outright, with no waiver; every shell script but the exit-code helper has scripts/child_exec.py `REEXEC_LINE` as its first command, whole and alone but for a trailing comment, and a script with no command is an error; a helper call carrying `os.environ` or `os.getenv`, directly or through a name it reached in the module, is an error; config/project.json `child_env` is validated whenever a spawn exists, including a `credentialed_values` entry that no allowlist source copies. The direct rule sees neither a spawn through a bound receiver nor a parent value crossing a function parameter; spawn_flow_findings adds the once-bound receiver and the same-module undecorated function, and a computed receiver, a method and a cross-module call stay unseen, by design. A packaged copy of the helper that `packaged_child_env.path` declares is imported by its derived names only while its verification is clean: a stale copy, a stand-in helper at the declared path and a refused declaration are errors that name nothing, a relative import of the copy stays a finding, and a call through a derived name that can pass `root` (root=, a third positional argument, *args or **kwargs) is a finding while the same call through a live name is not. Keel's own tree is clean and the detector sees every spawn site in it.
"""

import ast
import importlib.machinery
import io
import json
import re
import sys
import tokenize
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))

import check_structure as cs  # noqa: E402

pytestmark = pytest.mark.unit

_HEADER = '"""\ntitle: x\nsummary: x\n"""\n'
_GOOD_MANIFEST = {
    "child_env": {
        "names": ["PATH", "HOME"],
        "prefixes": ["LC_"],
        "repo_context_names": ["GIT_DIR"],
        "config_injection_names": ["TOOL_CONFIG_COUNT"],
        "config_injection_prefixes": ["TOOL_CONFIG_KEY_"],
        "credential_value_patterns": {"synthetic-token": "^SYNTH-[0-9]{6}$"},
    },
    "make_targets": {"unattended_vars": ["CI", "RALPH"], "gate_vars": ["PY"]},
}


@pytest.fixture
def repo(tmp_path, monkeypatch):
    """An empty root with the gate's module state isolated (as test_check_w)."""
    (tmp_path / "config").mkdir()
    monkeypatch.setattr(cs, "ROOT", str(tmp_path))
    monkeypatch.setattr(cs, "errors", [])
    monkeypatch.setattr(cs, "warnings", [])
    monkeypatch.setattr(cs, "_CONFIG_READ", {})
    monkeypatch.setattr(cs, "_READ_REPORTED", set())
    return tmp_path


def _manifest(root, manifest):
    (root / "config" / "project.json").write_text(json.dumps(manifest), "utf-8")


def _module(root, relpath, body):
    path = root / relpath
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(_HEADER + body, encoding="utf-8")


def _findings(body):
    return cs.spawn_findings(_HEADER + body, "scripts/x.py")


def _line_of(body, needle):
    """1-based line in `_HEADER + body` of the first line containing needle."""
    for i, line in enumerate((_HEADER + body).splitlines(), 1):
        if needle in line:
            return i
    raise AssertionError(needle)


# --- a spawn without env= -----------------------------------------------------------

_BARE = [
    ("run", "import subprocess\nsubprocess.run(['true'])\n"),
    ("Popen", "import subprocess\nsubprocess.Popen(['true'])\n"),
    ("call", "import subprocess\nsubprocess.call(['true'])\n"),
    ("check_call", "import subprocess\nsubprocess.check_call(['true'])\n"),
    ("check_output", "import subprocess\nsubprocess.check_output(['true'])\n"),
    ("alias", "import subprocess as sp\nsp.run(['true'])\n"),
    ("from-import", "from subprocess import run as r\nr(['true'])\n"),
    (
        "asyncio",
        "import asyncio\nasync def f():\n    await asyncio.create_subprocess_exec('true')\n",
    ),
    (
        "asyncio-shell",
        "import asyncio\nasync def f():\n    await asyncio.create_subprocess_shell('true')\n",
    ),
]


@pytest.mark.parametrize("body", [b for _, b in _BARE], ids=[i for i, _ in _BARE])
def test_a_spawn_without_env_is_an_error(repo, body):
    msgs = _findings(body)
    lineno = len((_HEADER + body).splitlines())  # the spawn is the last line
    assert len(msgs) == 1, msgs
    assert msgs[0].startswith("scripts/x.py:%d:" % lineno) and "env=" in msgs[0], msgs
    _manifest(repo, _GOOD_MANIFEST)
    _module(repo, "scripts/x.py", body)
    cs.check_X()
    assert cs.errors == msgs, cs.errors


# --- env= built by the helper ---------------------------------------------------------

_GOOD = [
    (
        "direct",
        "import subprocess\nfrom child_env import build_child_env\n"
        "subprocess.run(['true'], env=build_child_env())\n",
    ),
    (
        "bound-name",
        "import subprocess\nfrom child_env import build_child_env\n"
        "def f():\n    env = build_child_env(extra={'RALPH': '1'})\n"
        "    return subprocess.run(['true'], env=env)\n",
    ),
    (
        "module-attr",
        "import subprocess\nimport child_env\n"
        "subprocess.run(['true'], env=child_env.build_child_env())\n",
    ),
    (
        "scripts-package",
        "import subprocess\nfrom scripts.child_env import build_child_env\n"
        "subprocess.run(['true'], env=build_child_env(credentials_for='a'))\n",
    ),
    (
        "from-scripts-import-module",
        "import subprocess\nfrom scripts import child_env\n"
        "subprocess.run(['true'], env=child_env.build_child_env())\n",
    ),
    (
        "dotted-import",
        "import subprocess\nimport scripts.child_env\n"
        "subprocess.run(['true'], env=scripts.child_env.build_child_env())\n",
    ),
    (
        "asyncio",
        "import asyncio\nfrom child_env import build_child_env\n"
        "async def f():\n"
        "    await asyncio.create_subprocess_exec('true', env=build_child_env())\n",
    ),
]


@pytest.mark.parametrize("body", [b for _, b in _GOOD], ids=[i for i, _ in _GOOD])
def test_env_built_by_the_helper_passes(body):
    assert _findings(body) == []


# --- env= from anywhere else --------------------------------------------------------

_IMPORTS = "import os\nimport subprocess\nfrom child_env import build_child_env\n"
_NOT_HELPER = [
    ("os.environ", "subprocess.run(['true'], env=os.environ)\n"),
    ("dict-of-environ", "subprocess.run(['true'], env=dict(os.environ))\n"),
    ("literal", "subprocess.run(['true'], env={'PATH': p})\n"),
    ("environ-copy", "subprocess.run(['true'], env=os.environ.copy())\n"),
    (
        "local-lookalike",
        "def build_child_env():\n    return dict(os.environ)\n"
        "subprocess.run(['true'], env=build_child_env())\n",
    ),
    ("parameter", "def f(env):\n    subprocess.run(['true'], env=env)\n"),
    (
        "two-bindings",
        "def f(x):\n    env = build_child_env()\n    if x:\n        env = os.environ\n"
        "    subprocess.run(['true'], env=env)\n",
    ),
    (
        "update",
        "def f():\n    env = build_child_env()\n    env.update(os.environ)\n"
        "    subprocess.run(['true'], env=env)\n",
    ),
    (
        "subscript",
        "def f():\n    env = build_child_env()\n    env['K'] = 'v'\n"
        "    subprocess.run(['true'], env=env)\n",
    ),
    (
        "setdefault",
        "def f():\n    env = build_child_env()\n    env.setdefault('K', 'v')\n"
        "    subprocess.run(['true'], env=env)\n",
    ),
    (
        "augmented",
        "def f():\n    env = build_child_env()\n    env |= {'K': 'v'}\n"
        "    subprocess.run(['true'], env=env)\n",
    ),
    ("kwargs", "def f(**kw):\n    subprocess.run(['true'], **kw)\n"),
    (
        "parameter-default-rebound",
        "def f(env=None):\n    if not env:\n        env = build_child_env()\n"
        "    subprocess.run(['true'], env=env)\n",
    ),
    (
        "chained-assignment",
        "def f():\n    a = env = build_child_env()\n    a.update(os.environ)\n"
        "    subprocess.run(['true'], env=env)\n",
    ),
    (
        "mutated-in-a-nested-def",
        "def f():\n    env = build_child_env()\n    def widen():\n"
        "        env.update(os.environ)\n    widen()\n"
        "    subprocess.run(['true'], env=env)\n",
    ),
    (
        "mutated-in-a-lambda",
        "def f():\n    env = build_child_env()\n"
        "    widen = lambda: env.update(os.environ)\n    widen()\n"
        "    subprocess.run(['true'], env=env)\n",
    ),
    (
        "mutated-through-an-alias",
        "def f():\n    env = build_child_env()\n    e2 = env\n"
        "    e2.update(os.environ)\n    subprocess.run(['true'], env=env)\n",
    ),
    (
        "mutated-through-the-unbound-method",
        "def f():\n    env = build_child_env()\n    dict.update(env, os.environ)\n"
        "    subprocess.run(['true'], env=env)\n",
    ),
    (
        "handed-to-a-function",
        "def f(widen):\n    env = build_child_env()\n    widen(env)\n"
        "    subprocess.run(['true'], env=env)\n",
    ),
    (
        "nonlocal-rebind",
        "def f():\n    env = build_child_env()\n    def g():\n        nonlocal env\n"
        "        env = dict(os.environ)\n    g()\n"
        "    subprocess.run(['true'], env=env)\n",
    ),
]


@pytest.mark.parametrize(
    "body", [b for _, b in _NOT_HELPER], ids=[i for i, _ in _NOT_HELPER]
)
def test_env_not_from_the_helper_is_an_error(body):
    msgs = _findings(_IMPORTS + body)
    lineno = _line_of(_IMPORTS + body, "subprocess.run(")
    assert len(msgs) == 1, msgs
    assert msgs[0].startswith("scripts/x.py:%d:" % lineno), msgs


# --- spawns that cannot take an environment ---------------------------------------

_NO_ENV = [
    ("os.system", "import os\nos.system('true')\n"),
    ("os.popen", "import os\nos.popen('true')\n"),
    ("os.execv", "import os\nos.execv('/bin/true', ['true'])\n"),
    ("os.execle", "import os\nos.execle('/bin/true', 'true', {})\n"),
    ("os.spawnl", "import os\nos.spawnl(os.P_WAIT, '/bin/true', 'true')\n"),
    ("from-os", "from os import system\nsystem('true')\n"),
    ("pty.spawn", "import pty\npty.spawn(['true'])\n"),
    ("getoutput", "import subprocess\nsubprocess.getoutput('true')\n"),
    ("getstatusoutput", "import subprocess\nsubprocess.getstatusoutput('true')\n"),
]


@pytest.mark.parametrize("body", [b for _, b in _NO_ENV], ids=[i for i, _ in _NO_ENV])
def test_a_spawn_that_cannot_take_an_environment_is_an_error(body):
    msgs = _findings(body)
    assert len(msgs) == 1, msgs
    assert "cannot take an allowlisted environment" in msgs[0], msgs
    lineno = len((_HEADER + body).splitlines())
    assert msgs[0].startswith("scripts/x.py:%d:" % lineno), msgs
    # No waiver: a reason-carrying pragma does not silence it.
    waived = body.rstrip("\n") + "  # practice-ok: needs the whole environment\n"
    assert len(_findings(waived)) == 1


# --- spawns that take the environment as a positional argument ----------------------

_POSITIONAL = [
    ("execve", "os.execve('/bin/true', ['true'], %s)\n"),
    ("execvpe", "os.execvpe('true', ['true'], %s)\n"),
    ("posix_spawn", "os.posix_spawn('/bin/true', ['true'], %s)\n"),
    ("posix_spawnp", "os.posix_spawnp('true', ['true'], %s)\n"),
    ("spawnve", "os.spawnve(os.P_WAIT, '/bin/true', ['true'], %s)\n"),
    ("spawnvpe", "os.spawnvpe(os.P_WAIT, 'true', ['true'], %s)\n"),
    ("keyword", "os.execvpe('true', ['true'], env=%s)\n"),
]


@pytest.mark.parametrize(
    "call", [c for _, c in _POSITIONAL], ids=[i for i, _ in _POSITIONAL]
)
def test_a_positional_environment_built_by_the_helper_is_clean(call):
    assert _findings(_IMPORTS + call % "build_child_env()") == []
    bound = "def f():\n    env = build_child_env()\n    " + call % "env"
    assert _findings(_IMPORTS + bound) == []


@pytest.mark.parametrize(
    "call", [c for _, c in _POSITIONAL], ids=[i for i, _ in _POSITIONAL]
)
@pytest.mark.parametrize("env", ["{}", "os.environ", "dict(os.environ)"])
def test_a_positional_environment_not_from_the_helper_is_an_error(call, env):
    body = _IMPORTS + call % env
    msgs = _findings(body)
    assert len(msgs) == 1, msgs
    lineno = len((_HEADER + body).splitlines())
    assert msgs[0].startswith("scripts/x.py:%d:" % lineno), msgs
    assert "not built by" in msgs[0], msgs


def test_a_positional_environment_beside_a_second_one_is_judged_whole():
    body = _IMPORTS + "os.execvpe('true', ['true'], build_child_env(), env={})\n"
    assert len(_findings(body)) == 1


def test_a_helper_built_name_handed_to_a_spawn_elsewhere_is_an_error():
    # The name reaches a positional argument that is not the environment.
    body = _IMPORTS + (
        "def f():\n    env = build_child_env()\n"
        "    os.execvpe('true', env, build_child_env())\n"
        "    subprocess.run(['true'], env=env)\n"
    )
    msgs = _findings(body)
    assert len(msgs) == 1 and ":%d:" % _line_of(body, "subprocess.run(") in msgs[0]


@pytest.mark.parametrize(
    "call",
    [
        "os.execvpe('true', *parts)\n",
        "os.execvpe(*parts)\n",
        "os.spawnve(os.P_WAIT, *parts)\n",
    ],
)
def test_a_positional_environment_behind_star_args_is_an_error(call):
    msgs = _findings(_IMPORTS + "parts = []\n" + call)
    assert len(msgs) == 1 and "*args" in msgs[0], msgs


def test_a_positional_environment_left_out_is_an_error():
    msgs = _findings(_IMPORTS + "os.execvpe('true', ['true'])\n")
    assert len(msgs) == 1 and "passes no env=" in msgs[0], msgs


# --- the helper handed the parent's environment ------------------------------------


@pytest.mark.parametrize(
    "call",
    [
        "build_child_env(extra=dict(os.environ))",
        "build_child_env(extra={'K': os.environ['K']})",
        "build_child_env(extra={'K': os.getenv('K')})",
    ],
)
def test_the_helper_handed_the_parent_environment_is_an_error(call):
    body = _IMPORTS + "subprocess.run(['true'], env=%s)\n" % call
    msgs = _findings(body)
    assert len(msgs) == 1, msgs
    assert "child_env.names" in msgs[0] and "models.credential_env" in msgs[0], msgs


@pytest.mark.parametrize(
    "body",
    [
        "parent = dict(os.environ)\n",
        "parent = os.environ\n",
        "parent = {}\nparent.update(os.environ)\n",
        "parent = {}\nparent['K'] = os.getenv('K')\n",
        "base = os.environ.copy()\nparent = {k: base[k] for k in base}\n",
        "parent = {}\nfor k, v in os.environ.items():\n    parent[k] = v\n",
        "from os import environ\nparent = dict(environ)\n",
    ],
    ids=[
        "dict-of",
        "alias",
        "update",
        "subscript-store",
        "two-hops",
        "loop",
        "from-os-import-environ",
    ],
)
def test_the_parent_environment_reaching_the_helper_through_a_name_is_an_error(body):
    """The leak scan follows a value through the names it is bound to, in every
    scope of the module, not only the helper call's own syntax."""
    for scope in ("", "def f():\n"):
        indent = "    " if scope else ""
        src = (
            _IMPORTS
            + scope
            + "".join(
                indent + line + "\n"
                for line in (
                    body + "subprocess.run(['true'], env=build_child_env(extra=parent))"
                ).splitlines()
            )
        )
        msgs = _findings(src)
        assert len(msgs) == 1, (src, msgs)
        assert "build_child_env is handed" in msgs[0] and "parent" in msgs[0], msgs


def test_a_value_unrelated_to_the_parent_environment_reaches_the_helper_cleanly():
    body = _IMPORTS + (
        "def f(flag):\n    extra = {'RALPH': '1'}\n    if flag:\n"
        "        extra['CI'] = 'true'\n"
        "    home = os.environ.get('HOME')\n"
        "    subprocess.run(['true'], env=build_child_env(extra=extra))\n"
        # `seen[key] = <parent value>` writes into seen, never into key.
        "    seen = {}\n    key = 'RALPH'\n    seen[key] = os.environ.get(key)\n"
        "    subprocess.run(['true'], env=build_child_env(extra={key: '1'}))\n"
    )
    assert _findings(body) == []


# --- the stated under-report -------------------------------------------------------


@pytest.mark.parametrize(
    "body",
    [
        "class A:\n    def f(self, cmd):\n        return self.runner(cmd)\n",
        "x = str.run\n",
        "run(['true'])\n",
        "obj.subprocess.run(['true'])\n",
        "import subprocess\n",
        "import subprocess\nsubprocess.PIPE\nsubprocess.TimeoutExpired\n",
        "import subprocess\ndef f():\n    sp = subprocess\n    sp.run(['true'])\n",
        "import os\nfrom scripts.child_env import build_child_env\n"
        "def f(parent):\n    return build_child_env(extra=parent)\n"
        "def g():\n    return f(dict(os.environ))\n",
    ],
    ids=[
        "self-runner",
        "str-run",
        "unimported-run",
        "unbound-obj",
        "import-only",
        "attrs",
        "module-alias-receiver",
        "parent-env-across-a-parameter",
    ],
)
def test_unresolvable_receivers_and_lookalikes_are_not_findings(body):
    assert _findings(body) == []


# --- names resolve per scope, as Python resolves them --------------------------------

_SHADOW_ELSEWHERE = [
    (
        "loop-variable-in-another-function",
        "from subprocess import run\ndef main():\n    return run(['true'])\n"
        "def summarise(runs):\n    for run in runs:\n        print(run)\n",
        "return run(",
    ),
    (
        "parameter-in-another-function",
        "import os\ndef main():\n    os.system('true')\n"
        "def helper(os=None):\n    return os\n",
        "os.system(",
    ),
    (
        "method-of-the-same-name",
        "from subprocess import run\nclass Job:\n    def run(self):\n        return 1\n"
        "def main():\n    return run(['true'])\n",
        "return run(",
    ),
    (
        "comprehension-variable",
        "import subprocess\ndef main(xs):\n"
        "    names = [subprocess for subprocess in xs]\n"
        "    return subprocess.run(['true'])\n",
        "subprocess.run(",
    ),
    (
        "local-import-in-a-function",
        "def main():\n    import subprocess\n    return subprocess.run(['true'])\n"
        "subprocess = None\n",
        "subprocess.run(",
    ),
]


@pytest.mark.parametrize(
    "body,needle",
    [(b, n) for _, b, n in _SHADOW_ELSEWHERE],
    ids=[i for i, _, _ in _SHADOW_ELSEWHERE],
)
def test_a_name_bound_in_another_scope_does_not_hide_a_spawn(body, needle):
    msgs = _findings(body)
    assert len(msgs) == 1, msgs
    assert msgs[0].startswith("scripts/x.py:%d:" % _line_of(body, needle)), msgs


@pytest.mark.parametrize(
    "body",
    [
        "from subprocess import run\ndef f(run):\n    return run(['true'])\n",
        "import subprocess\ndef f():\n    subprocess = object()\n"
        "    return subprocess.run(['true'])\n",
        "from subprocess import run\ndef f(rs):\n"
        "    return [run(['true']) for run in rs]\n",
    ],
    ids=["parameter", "local-assignment", "comprehension-variable"],
)
def test_a_spawn_name_shadowed_in_its_own_scope_is_not_a_finding(body):
    assert _findings(body) == []


@pytest.mark.parametrize(
    "body",
    [
        "from subprocess import run\nfor run in []:\n    pass\nrun(['true'])\n",
        "try:\n    from subprocess import run\nexcept ImportError:\n"
        "    def run(cmd):\n        return cmd\nrun(['true'])\n",
        "import os\ndef f():\n    global os\n    os = None\nos.system('true')\n",
    ],
    ids=["same-scope-loop", "fallback-def", "global-rebind"],
)
def test_a_spawn_name_bound_two_ways_in_one_scope_is_an_error(body):
    """The check cannot tell which binding a call means, so it fails closed."""
    msgs = _findings(body)
    assert len(msgs) == 1, msgs
    assert "bound both" in msgs[0], msgs
    assert msgs[0].startswith("scripts/x.py:%d:" % len((_HEADER + body).splitlines()))


@pytest.mark.parametrize(
    "body",
    [
        "runner = subprocess.run\nrunner(['true'])\n",
        "import functools\nrunner = functools.partial(subprocess.Popen, shell=False)\n",
        "def f(runner=subprocess.check_output):\n    return runner(['true'])\n",
        "from os import system\nhooks = [system]\n",
    ],
    ids=["assigned", "partial", "default", "in-a-list"],
)
def test_a_spawn_api_referenced_without_a_call_is_an_error(body):
    """A reference starts a child where this check cannot read its env=."""
    msgs = _findings(_IMPORTS + body)
    assert len(msgs) == 1, msgs
    assert "referenced, not called" in msgs[0], msgs


def test_type_uses_of_popen_are_not_findings():
    body = _IMPORTS + (
        "def f(p: subprocess.Popen) -> subprocess.Popen:\n"
        "    q: subprocess.Popen = p\n"
        "    assert isinstance(q, subprocess.Popen)\n    return q\n"
    )
    assert _findings(body) == []


def test_reading_the_built_environment_is_allowed():
    body = _IMPORTS + (
        "def f():\n    env = build_child_env()\n"
        "    if 'PATH' in env and env.get('HOME') and env['PATH']:\n"
        "        return subprocess.run(['true'], env=env)\n"
        "    def g():\n        env = {}\n        env.update(os.environ)\n"
        "        return env\n"
    )
    assert _findings(body) == []


def test_a_syntax_error_is_not_this_checks_to_report():
    assert cs.spawn_findings("def (:\n", "scripts/x.py") == []


# --- the walk --------------------------------------------------------------------------


def test_check_x_scans_writer_roots_and_skips_tests(repo):
    _manifest(repo, _GOOD_MANIFEST)
    bare = "import subprocess\nsubprocess.run(['true'])\n"
    _module(repo, "scripts/a.py", bare)
    _module(repo, "models/b.py", bare)
    _module(repo, "tests/c.py", bare)
    cs.check_X()
    assert len(cs.errors) == 2, cs.errors
    assert cs.errors[0].startswith("models/b.py:") and cs.errors[1].startswith(
        "scripts/a.py:"
    ), cs.errors


def test_check_x_scans_every_top_level_code_home_and_skips_tests(repo):
    """evals/ (the model and agent harness), ops/, a declared extra top-level
    directory and a root-level module are code that can start a child too."""
    _manifest(repo, dict(_GOOD_MANIFEST, structure={"extra_toplevel": ["tools"]}))
    bare = "import subprocess\nsubprocess.run(['true'])\n"
    for path in ("evals/a.py", "ops/b.py", "tools/c.py", "d.py", "tests/e.py"):
        _module(repo, path, bare)
    _module(repo, "stray/f.py", bare)  # undeclared: check_B's to report
    cs.check_X()
    assert sorted(e.split(":")[0] for e in cs.errors) == [
        "d.py",
        "evals/a.py",
        "ops/b.py",
        "stray/f.py",
        "tools/c.py",
    ], cs.errors


def test_check_x_does_not_read_through_a_symlinked_top_level_dir(
    repo, tmp_path_factory
):
    _manifest(repo, _GOOD_MANIFEST)
    elsewhere = tmp_path_factory.mktemp("elsewhere")
    (elsewhere / "a.py").write_text(
        "import subprocess\nsubprocess.run(['true'])\n", encoding="utf-8"
    )
    (repo / "linked").symlink_to(elsewhere)
    cs.check_X()
    assert cs.errors == [], cs.errors


# One case per condition that keeps a file out of check_X's walk
# (scripts/check_structure.py _spawn_roots and walk), plus the paths it reaches.
_REACH = [
    "run.py",
    "evals/alpha/run.py",
    "ops/copies/alpha/run.py",
    "evals/alpha/.hidden/run.py",
    "evals/.hidden/alpha/run.py",
    ".copies/alpha/run.py",
    ".hidden/run.py",
    "tests/copies/alpha/run.py",
    "tests/run.py",
    "build/copies/alpha/run.py",
    "dist/run.py",
    "node_modules/alpha/run.py",
    "__pycache__/run.py",
    "evals/alpha/dist/run.py",
    "evals/build/alpha/run.py",
    "evals/alpha/node_modules/run.py",
    "evals/alpha/.venv/run.py",
    "evals/alpha/venv/run.py",
    "evals/alpha/htmlcov/run.py",
    "evals/alpha/.git/run.py",
    "evals/alpha/Build/run.py",
    "evals/alpha/tests/run.py",
]


@pytest.mark.parametrize("relpath", _REACH)
def test_the_left_out_predicate_agrees_with_what_check_x_reports(repo, relpath):
    """The predicate that places check_X's roots is judged against the gate
    itself: it names a folder exactly when check_X, run
    on a tree holding a bare spawn at that path, does not report the file."""
    _manifest(repo, _GOOD_MANIFEST)
    _module(repo, relpath, "import subprocess\nsubprocess.run(['true'])\n")
    cs.check_X()
    reported = any(e.startswith(relpath + ":") for e in cs.errors)
    assert (cs.spawn_left_out_folder(relpath) is None) == reported, (
        relpath,
        cs.spawn_left_out_folder(relpath),
        cs.errors,
    )


def test_the_agreement_cases_include_a_reported_and_an_unreported_file(repo):
    """A pass over cases that all agree on one answer proves nothing."""
    answers = {cs.spawn_left_out_folder(p) is None for p in _REACH}
    assert answers == {True, False}


def test_the_literal_reader_handles_the_old_and_new_string_node():
    """The gate runs under 3.6 (ast.Str) and 3.8+ (ast.Constant); check_X reads
    import names through ast nodes that are not literals, but a check that reads
    one must take both (as check_V does)."""
    import ast

    assert cs._literal_str(ast.parse("'x'").body[0].value) == "x"


# --- the policy ---------------------------------------------------------------------


def test_a_malformed_policy_is_reported_with_the_manifest_prefix(repo):
    _manifest(
        repo,
        dict(
            _GOOD_MANIFEST,
            child_env=dict(
                _GOOD_MANIFEST["child_env"], names=["MAKEFLAGS"], prefixes=[]
            ),
        ),
    )
    _module(
        repo,
        "scripts/a.py",
        "import subprocess\nfrom child_env import build_child_env\n"
        "subprocess.run(['true'], env=build_child_env())\n",
    )
    cs.check_X()
    assert len(cs.errors) == 1, cs.errors
    assert (
        cs.errors[0].startswith("config/project.json: ")
        and "MAKEFLAGS" in (cs.errors[0])
    ), cs.errors


def test_a_run_date_variable_the_allowlist_drops_fails_check_x(repo):
    """A gate run's date travels to each goal in the variable
    `evidence.run_date.env` names; one `child_env.names` does not list never
    arrives. scripts/gate_evidence.py refuses that at run time; this is the
    same rule read before any run."""
    block = {"run_date": {"env": "A_RUN_DATE", "max_age_days": 1}}
    _manifest(repo, dict(_GOOD_MANIFEST, evidence=block))
    _module(
        repo,
        "scripts/a.py",
        "import subprocess\nfrom child_env import build_child_env\n"
        "subprocess.run(['true'], env=build_child_env())\n",
    )
    cs.check_X()
    assert len(cs.errors) == 1, cs.errors
    assert cs.errors[0].startswith("config/project.json: "), cs.errors
    assert "A_RUN_DATE" in cs.errors[0] and "child_env.names" in cs.errors[0]

    cs.errors[:] = []
    names = _GOOD_MANIFEST["child_env"]["names"] + ["A_RUN_DATE"]
    child = dict(_GOOD_MANIFEST["child_env"], names=names)
    _manifest(repo, dict(_GOOD_MANIFEST, evidence=block, child_env=child))
    # check_structure reads a config file once per run; this is a second run.
    cs._CONFIG_READ.clear()
    cs.check_X()
    assert cs.errors == []


def test_a_manifest_allowlisting_a_repository_variable_fails_check_x_with_the_fix(
    repo,
):
    """GIT_DIR in child_env.names would hand every child the repository its
    parent was started in. The gate says which key marks it and what to do."""
    child = dict(_GOOD_MANIFEST["child_env"], names=["PATH", "HOME", "GIT_DIR"])
    _manifest(repo, dict(_GOOD_MANIFEST, child_env=child))
    _module(
        repo,
        "scripts/a.py",
        "import subprocess\nfrom child_env import build_child_env\n"
        "subprocess.run(['true'], env=build_child_env())\n",
    )
    cs.check_X()
    assert len(cs.errors) == 1, cs.errors
    msg = cs.errors[0]
    assert msg.startswith('config/project.json: child_env.names lists "GIT_DIR"'), msg
    assert "child_env.repo_context_names" in msg, msg
    assert "build_child_env(repo_context=True)" in msg, msg
    # The same tree with GIT_DIR gone is clean: the guard is not vacuous.
    cs.errors[:] = []
    cs._CONFIG_READ.clear()  # one gate run reads the manifest once; this is a second
    _manifest(repo, _GOOD_MANIFEST)
    cs.check_X()
    assert cs.errors == [], cs.errors


def test_a_stale_credentialed_values_entry_fails_check_x_with_the_fix(repo):
    """An opt-in for a variable no allowlist source copies grants nothing and
    reads as a reviewed exemption; the gate says to drop it. The same opt-in for
    a copied name is clean, so the guard is not vacuous."""
    child = dict(_GOOD_MANIFEST["child_env"], credentialed_values={"NOT_COPIED": "r"})
    _manifest(repo, dict(_GOOD_MANIFEST, child_env=child))
    _module(
        repo,
        "scripts/a.py",
        "import subprocess\nfrom child_env import build_child_env\n"
        "subprocess.run(['true'], env=build_child_env())\n",
    )
    cs.check_X()
    assert len(cs.errors) == 1, cs.errors
    msg = cs.errors[0]
    assert msg.startswith(
        'config/project.json: child_env.credentialed_values names "NOT_COPIED"'
    ), msg
    assert "drop the stale entry" in msg, msg
    cs.errors[:] = []
    cs._CONFIG_READ.clear()  # one gate run reads the manifest once; this is a second
    child = dict(_GOOD_MANIFEST["child_env"], credentialed_values={"PATH": "r"})
    _manifest(repo, dict(_GOOD_MANIFEST, child_env=child))
    cs.check_X()
    assert cs.errors == [], cs.errors


def test_a_missing_block_with_a_spawn_site_is_an_error(repo):
    _manifest(repo, {"name": "x"})
    _module(
        repo,
        "scripts/a.py",
        "import subprocess\nfrom child_env import build_child_env\n"
        "subprocess.run(['true'], env=build_child_env())\n",
    )
    cs.check_X()
    assert len(cs.errors) == 1 and "no child_env block" in cs.errors[0], cs.errors


def test_no_spawn_site_and_no_block_is_silent(repo):
    _manifest(repo, {"name": "x"})
    _module(repo, "scripts/a.py", "x = 1\n")
    cs.check_X()
    assert cs.errors == [] and cs.warnings == []


def test_an_unreadable_manifest_is_not_reported_twice(repo):
    (repo / "config" / "project.json").write_text("{nope", encoding="utf-8")
    _module(repo, "scripts/a.py", "import subprocess\nsubprocess.run(['x'])\n")
    cs.check_X()
    cs.check_X()
    manifest_errs = [e for e in cs.errors if e.startswith("config/project.json")]
    assert len(manifest_errs) == 1, cs.errors


# --- keel itself -----------------------------------------------------------------------


def _isolate(monkeypatch, root):
    monkeypatch.setattr(cs, "ROOT", str(root))
    monkeypatch.setattr(cs, "errors", [])
    monkeypatch.setattr(cs, "warnings", [])
    monkeypatch.setattr(cs, "_CONFIG_READ", {})
    monkeypatch.setattr(cs, "_READ_REPORTED", set())


def _code_only(source):
    """source with its strings and comments blanked, so the text-level oracle
    below counts calls, not an error message that quotes one."""
    out = []
    prev_op = True
    for tok in tokenize.generate_tokens(io.StringIO(source).readline):
        if tok.type in (tokenize.STRING, tokenize.COMMENT) or not tok.string.strip():
            continue
        is_op = tok.type == tokenize.OP
        out.append(tok.string if (is_op or prev_op) else " " + tok.string)
        prev_op = is_op
    return "".join(out)


def test_keel_itself_is_clean_and_not_vacuous(monkeypatch):
    _isolate(monkeypatch, _ROOT)
    cs.check_X()
    assert cs.errors == [], cs.errors
    calls = re.compile(r"\bsubprocess\.(?:run|Popen|call|check_call|check_output)\(")
    importers = {}
    for wroot in cs.WRITER_ROOTS:
        base = _ROOT / wroot
        if not base.is_dir():
            continue
        for dirpath, _, filenames in cs.walk(str(base)):
            for f in filenames:
                if not f.endswith(".py"):
                    continue
                path = Path(dirpath) / f
                text = path.read_text(encoding="utf-8-sig")
                code = _code_only(text)
                if calls.search(code):
                    importers[str(path.relative_to(_ROOT))] = (
                        len(calls.findall(code)),
                        len(cs.spawn_sites(text)),
                    )
    # The eleven modules that spawn today, so a walker that finds none fails.
    assert len(importers) >= 10, importers
    blind = sorted(p for p, (want, seen) in importers.items() if seen < want)
    assert blind == [], importers


# --- a shell script opens with the child environment re-exec line ----------------

import child_exec  # noqa: E402

_SH_LINE = child_exec.REEXEC_LINE
_SH_HEAD = "#!/bin/sh\n# title: s\n# summary: s\n\n"
_SH_SAME_DIR = '"$(dirname "$0")/child_exec.py"'


def _shell(root, relpath, text):
    path = root / relpath
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(text, encoding="utf-8")


_SH_GOOD = [
    ("first-command", _SH_LINE + "\necho hi\n"),
    ("indented", "  " + _SH_LINE + "\n"),
    ("trailing-comment", _SH_LINE + "  # the allowlist\n"),
    (
        "other-path",
        _SH_LINE.replace(_SH_SAME_DIR, '"$(dirname "$0")/../scripts/child_exec.py"')
        + "\n",
    ),
]


@pytest.mark.parametrize("body", [b for _, b in _SH_GOOD], ids=[i for i, _ in _SH_GOOD])
def test_a_shell_script_that_opens_with_the_reexec_line_is_clean(repo, body):
    _manifest(repo, _GOOD_MANIFEST)
    _shell(repo, "scripts/s.sh", _SH_HEAD + body)
    cs.check_X()
    assert cs.errors == [], cs.errors


_SH_BAD = [
    ("command-first", "echo hi\n" + _SH_LINE + "\n"),
    ("set-first", "set -eu\n" + _SH_LINE + "\n"),
    ("python", _SH_LINE.replace("exec python3 ", "exec python ") + "\n"),
    ("args-dropped", _SH_LINE.replace(' "$@"', "") + "\n"),
    ("marker-constant", _SH_LINE.replace('= "$$"', '= "1"') + "\n"),
    ("other-file", _SH_LINE.replace('child_exec.py"', 'child_exec.py.bak"') + "\n"),
    ("other-command-after", _SH_LINE + "; echo hi\n"),
    (
        "command-in-path",
        _SH_LINE.replace(_SH_SAME_DIR, '"$(touch x)/child_exec.py"') + "\n",
    ),
    ("continued", _SH_LINE.replace(" || ", " || \\\n    ") + "\n"),
]


@pytest.mark.parametrize("body", [b for _, b in _SH_BAD], ids=[i for i, _ in _SH_BAD])
def test_a_shell_script_whose_first_command_is_not_the_reexec_line_is_an_error(
    repo, body
):
    _manifest(repo, _GOOD_MANIFEST)
    _shell(repo, "scripts/s.sh", _SH_HEAD + body)
    cs.check_X()
    assert len(cs.errors) == 1, cs.errors
    assert cs.errors[0].startswith("scripts/s.sh:5: "), cs.errors
    assert "child_exec.py" in cs.errors[0] and _SH_LINE in cs.errors[0], cs.errors


def test_a_shell_script_with_no_command_is_an_error_at_its_file(repo):
    _manifest(repo, _GOOD_MANIFEST)
    _shell(repo, "ops/s.sh", _SH_HEAD + "# nothing yet\n")
    cs.check_X()
    assert len(cs.errors) == 1, cs.errors
    assert cs.errors[0].startswith("ops/s.sh: "), cs.errors


def test_a_shebang_script_without_a_suffix_is_judged_too(repo):
    _manifest(repo, _GOOD_MANIFEST)
    _shell(repo, "tests/helpers/run", "#!/usr/bin/env bash\necho hi\n")
    cs.check_X()
    assert [e.split(": ", 1)[0] for e in cs.errors] == ["tests/helpers/run:2"]


def test_the_helper_a_bats_test_a_template_and_an_excluded_path_are_not_judged(
    repo,
):
    manifest = dict(_GOOD_MANIFEST, shell={"excluded_paths": {"vendor": "vendored"}})
    _manifest(repo, manifest)
    _shell(repo, "scripts/exit_codes.sh", "#!/bin/sh\nEXIT_OK=0\n")
    _shell(repo, "tests/s.bats", "#!/usr/bin/env bats\n@test x { true; }\n")
    _shell(repo, "vendor/v.sh", "#!/bin/sh\necho hi\n")
    _shell(repo, "scripts/s.sh.jinja", "#!/bin/sh\necho hi\n")
    cs.check_X()
    assert cs.errors == [], cs.errors


# --- a packaged copy of the helper -------------------------------------------------------

_COPY_PATH = "src/prod/kce"
_COPY_BODY = (
    "import subprocess\n"
    "from prod.kce import build_child_env\n"
    "subprocess.run(['true'], env=build_child_env())\n"
)


def _live_manifest(path=_COPY_PATH):
    manifest = json.loads((_ROOT / "config" / "project.json").read_text("utf-8"))
    manifest["packaged_child_env"] = {"path": path}
    return manifest


def _with_copy(repo, path=_COPY_PATH):
    """A project at *repo* whose declared copy the writer has written."""
    import child_env_copy

    (repo / "scripts").mkdir()
    for name in child_env_copy.COPIED:
        (repo / "scripts" / (name + ".py")).write_bytes(
            (_ROOT / "scripts" / (name + ".py")).read_bytes()
        )
    _manifest(repo, _live_manifest(path))
    assert child_env_copy.main([], root=repo) == 0


def _x_errors():
    cs.check_X()
    return list(cs.errors)


def test_t4_a_clean_declared_copy_is_accepted_by_its_derived_names(repo):
    _with_copy(repo)
    _module(repo, "src/prod/user.py", _COPY_BODY)
    _module(
        repo,
        "src/prod/user2.py",
        "import subprocess\nimport prod.kce.scripts.child_env as ce\n"
        "subprocess.run(['true'], env=ce.build_child_env())\n",
    )
    assert _x_errors() == []


def test_t4_the_same_import_without_a_declaration_is_a_finding(repo):
    _with_copy(repo)
    _manifest(repo, _live_manifest(""))
    _module(repo, "src/prod/user.py", _COPY_BODY)
    errs = _x_errors()
    assert len(errs) == 1 and "src/prod/user.py:7" in errs[0], errs


def test_t4_a_relative_import_of_the_copy_stays_a_finding(repo):
    _with_copy(repo)
    _module(
        repo,
        "src/prod/user.py",
        "import subprocess\nfrom .kce import build_child_env\n"
        "subprocess.run(['true'], env=build_child_env())\n",
    )
    errs = _x_errors()
    assert len(errs) == 1 and "src/prod/user.py:7" in errs[0], errs


def test_t4_a_stale_copy_is_an_error_and_its_names_are_not_accepted(repo):
    _with_copy(repo)
    path = repo / _COPY_PATH / "scripts" / "child_env.py"
    path.write_bytes(path.read_bytes() + b"# x\n")
    _module(repo, "src/prod/user.py", _COPY_BODY)
    errs = _x_errors()
    assert any("scripts/child_env.py" in e and "differs" in e for e in errs), errs
    assert any("src/prod/user.py:7" in e for e in errs), errs


def test_t4_a_stand_in_helper_at_the_declared_path_is_not_accepted(repo):
    _with_copy(repo)
    stand_in = repo / _COPY_PATH / "scripts" / "child_env.py"
    stand_in.write_text("def build_child_env(**kw):\n    return {}\n", "utf-8")
    _module(repo, "src/prod/user.py", _COPY_BODY)
    errs = _x_errors()
    assert any("src/prod/user.py:7" in e for e in errs), errs
    assert any("child_env.py" in e for e in errs), errs


def test_t4_a_refused_declaration_is_an_error_and_names_nothing(repo):
    _with_copy(repo)
    _manifest(repo, _live_manifest("tests/prod/kce"))
    _module(repo, "src/prod/user.py", _COPY_BODY)
    errs = _x_errors()
    assert any("under tests/" in e for e in errs), errs
    assert any("src/prod/user.py:7" in e for e in errs), errs


def test_t4_a_declaration_named_like_a_live_helper_is_an_error_and_names_nothing(repo):
    import child_env_copy

    _with_copy(repo)
    manifest = _live_manifest("src/child_env")
    _manifest(repo, manifest)
    copy = child_env_copy.inspect(str(repo), manifest)
    assert child_env_copy.derived_names(copy) == (), copy
    _module(repo, "src/prod/user.py", _COPY_BODY)
    errs = _x_errors()
    assert any("live helper" in e and "src/child_env" in e for e in errs), errs
    assert any("src/prod/user.py:7" in e for e in errs), errs


# --- a call through the copy may not pass root ------------------------------------------
# The copy must stay byte-identical to the live helper, so the parameter stays
# in it and check_X refuses the call; the live names are not tightened here.

_COPY_NAMES = ("prod.kce", "prod.kce.scripts.child_env")


def _copy_findings(call, imports="from prod.kce import build_child_env\n"):
    body = "import subprocess\n%ssubprocess.run(['true'], env=%s)\n" % (imports, call)
    return cs.spawn_findings(_HEADER + body, "src/prod/u.py", _COPY_NAMES)


@pytest.mark.parametrize(
    "call",
    [
        "build_child_env(root='.')",
        "build_child_env(None, None, '.')",
        "build_child_env('a', {}, '.')",
        "build_child_env(*args)",
        "build_child_env(**kwargs)",
        "build_child_env(repo_context=True, root='.')",
    ],
)
def test_t11_a_call_through_the_copy_that_can_pass_root_is_a_finding(call):
    errs = _copy_findings(call)
    assert len(errs) == 1, errs
    assert "src/prod/u.py:" in errs[0] and "root" in errs[0], errs
    assert "config/project.json at that root" in errs[0], errs
    assert "nothing verified" in errs[0] and "K-0031" in errs[0], errs
    assert "never the config" not in errs[0], errs


@pytest.mark.parametrize(
    "path", ["src/scripts", "src/child_env/x", "src/scripts/child_env/x"]
)
def test_t11_a_copy_next_to_a_live_name_still_gets_the_root_finding(path):
    """The directories that share a part with a live helper name are accepted
    declarations, and a call through them is judged like any other copy."""
    import child_env_copy

    name = child_env_copy.import_name(path, ["src/"])
    names = (name, name + ".scripts.child_env")
    body = (
        "import subprocess\nfrom %s import build_child_env\n"
        "subprocess.run(['true'], env=build_child_env(root='.'))\n" % name
    )
    errs = cs.spawn_findings(_HEADER + body, "src/prod/u.py", names)
    assert len(errs) == 1 and "root" in errs[0], errs


def test_t11_the_same_call_through_a_module_alias_is_a_finding():
    errs = _copy_findings(
        "ce.build_child_env(root='.')",
        imports="import prod.kce.scripts.child_env as ce\n",
    )
    assert len(errs) == 1 and "root" in errs[0], errs


@pytest.mark.parametrize(
    "call",
    [
        "build_child_env()",
        "build_child_env(repo_context=True)",
        "build_child_env('adapter')",
        "build_child_env('adapter', {'A': 'b'})",
        "build_child_env(credentials_for='adapter', extra={})",
    ],
)
def test_t11_a_call_through_the_copy_without_root_is_accepted(call):
    assert _copy_findings(call) == []


@pytest.mark.parametrize(
    "imports",
    [
        "from child_env import build_child_env\n",
        "from scripts.child_env import build_child_env\n",
    ],
)
def test_t11_a_call_through_a_live_name_with_root_is_still_accepted(imports):
    """Tightening the live names would change an accepted check for every
    project; it is queued for the owner, not part of this decision."""
    assert _copy_findings("build_child_env(root='.')", imports=imports) == []


def test_t11_the_root_finding_needs_the_derived_names():
    body = (
        "import subprocess\nfrom prod.kce import build_child_env\n"
        "subprocess.run(['true'], env=build_child_env(root='.'))\n"
    )
    errs = cs.spawn_findings(_HEADER + body, "src/prod/u.py")
    assert len(errs) == 1 and "env=" in errs[0] and "frozen file" not in errs[0], errs


# --- a declared tree is left out of check_X's walk --------------------------------------


def test_t12_a_declared_excluded_tree_is_left_out_under_a_root_and_at_the_top(repo):
    import shutil
    import subprocess

    sys.path.insert(0, str(_ROOT / "scripts"))
    import child_env

    bare = "import subprocess\nsubprocess.run(['true'])\n"
    manifest = dict(
        _GOOD_MANIFEST,
        structure={"excluded_trees": {"scratch": "planted", "ops/scratch": "planted"}},
    )
    _manifest(repo, manifest)
    (repo / ".gitignore").write_text("scratch/\nops/scratch/\n", encoding="utf-8")
    git = shutil.which("git")
    assert git is not None
    subprocess.run(
        [git, "init", "-q"], cwd=str(repo), env=child_env.build_child_env(), check=True
    )
    for path in ("scratch/a.py", "ops/scratch/b.py", "other/c.py", "ops/other/d.py"):
        _module(repo, path, bare)
    cs.check_X()
    assert sorted(e.split(":")[0] for e in cs.errors) == [
        "ops/other/d.py",
        "other/c.py",
    ], cs.errors


@pytest.mark.parametrize(
    "dotted, standin",
    [
        ("child_env", "src/child_env.py"),
        ("scripts.child_env", "src/scripts/child_env.py"),
    ],
)
def test_helper_name_must_resolve_to_the_verified_file(repo, dotted, standin):
    manifest = dict(_GOOD_MANIFEST)
    manifest["import_layers"] = {"search_roots": ["src/", "", "scripts/"]}
    _manifest(repo, manifest)
    _module(repo, "scripts/child_env.py", "def build_child_env():\n    return {}\n")
    _module(repo, standin, "import os\ndef build_child_env():\n    return os.environ\n")
    _module(
        repo,
        "src/runner.py",
        "import subprocess\nfrom "
        + dotted
        + " import build_child_env\nsubprocess.run(['true'], env=build_child_env())\n",
    )
    cs.check_X()
    assert any(standin in e and "scripts/child_env.py" in e for e in cs.errors), (
        cs.errors
    )


@pytest.mark.parametrize("package", [True, False])
def test_a_module_beside_a_regular_package_of_its_name_never_loads(repo, package):
    """Python loads scripts/__init__.py before scripts.py in one directory; with
    no __init__.py the module wins, and it is a stand-in."""
    _manifest(repo, dict(_GOOD_MANIFEST, import_layers={"search_roots": [""]}))
    _module(repo, "scripts/child_env.py", "def build_child_env():\n    return {}\n")
    if package:
        _module(repo, "scripts/__init__.py", "")
    _module(repo, "scripts.py", "")
    _module(
        repo,
        "src/runner.py",
        "import subprocess\nfrom scripts.child_env import build_child_env\n"
        "subprocess.run(['true'], env=build_child_env())\n",
    )
    errs = _x_errors()
    assert errs == [] if package else any("scripts.py" in e for e in errs), errs


def test_import_search_order_cannot_hide_a_standin_after_the_live_helper(repo):
    manifest = dict(_GOOD_MANIFEST)
    manifest["import_layers"] = {"search_roots": ["scripts/", "src/"]}
    _manifest(repo, manifest)
    _module(repo, "scripts/child_env.py", "def build_child_env():\n    return {}\n")
    _module(repo, "src/child_env.py", "def build_child_env():\n    return {}\n")
    _module(
        repo,
        "src/runner.py",
        "import subprocess\nfrom child_env import build_child_env\n"
        "subprocess.run(['true'], env=build_child_env())\n",
    )
    assert any("src/child_env.py" in e for e in _x_errors())


def test_a_generated_project_without_import_layers_keeps_live_helper_imports(repo):
    _manifest(repo, _GOOD_MANIFEST)
    _module(
        repo,
        "scripts/runner.py",
        "import subprocess\nfrom child_env import build_child_env\n"
        "subprocess.run(['true'], env=build_child_env())\n",
    )
    assert _x_errors() == []


@pytest.mark.parametrize("roots", [["", "src/", "scripts/"], ["scripts/", "src/", ""]])
@pytest.mark.parametrize(
    "runner, dotted, standin, package",
    [
        (
            "src/runner.py",
            "scripts.child_env",
            "src/scripts/child_env.py",
            "src/scripts/__init__.py",
        ),
        ("mcp/runner.py", "child_env", "mcp/child_env.py", None),
        ("agents/a/run.py", "child_env", "agents/a/child_env.py", None),
        ("src/runner.py", "scripts.child_env", None, "src/scripts/__init__.py"),
    ],
)
def test_any_helper_standin_or_regular_scripts_package_is_refused(
    repo, roots, runner, dotted, standin, package
):
    _manifest(repo, dict(_GOOD_MANIFEST, import_layers={"search_roots": roots}))
    _module(repo, "scripts/child_env.py", "def build_child_env():\n    return {}\n")
    if standin:
        _module(repo, standin, "def build_child_env():\n    return {}\n")
    if package:
        _module(repo, package, "")
    _module(
        repo, runner, "from %s import build_child_env\nbuild_child_env()\n" % dotted
    )
    errs = _x_errors()
    assert any((standin or package) in e and runner in e for e in errs), errs


@pytest.mark.parametrize("helper", [False, True])
def test_bad_import_roots_are_reported_once_and_only_for_helper_calls(repo, helper):
    _manifest(repo, dict(_GOOD_MANIFEST, import_layers={"search_roots": "bad"}))
    body = (
        "from child_env import build_child_env\nbuild_child_env()\n"
        if helper
        else "pass\n"
    )
    for path in ("mcp/a.py", "agents/a/run.py"):
        _module(repo, path, body)
    errs = [e for e in _x_errors() if "import_layers.search_roots" in e]
    assert len(errs) == int(helper), errs


@pytest.mark.parametrize("root", ["src", "mcp"])
@pytest.mark.parametrize("prefix", ["scripts", "scripts/child_env"])
@pytest.mark.parametrize(
    "suffix", importlib.machinery.all_suffixes() + ["/__init__.py"]
)
def test_every_helper_prefix_module_is_a_standin(repo, root, prefix, suffix):
    _manifest(repo, dict(_GOOD_MANIFEST, import_layers={"search_roots": ["", "src/"]}))
    _module(repo, "scripts/child_env.py", "def build_child_env():\n    return {}\n")
    standin = root + "/" + prefix + suffix
    _module(repo, standin, "")
    _module(
        repo,
        "mcp/r.py",
        "from scripts.child_env import build_child_env\nbuild_child_env()\n",
    )
    assert any(standin in e and "scripts/child_env.py" in e for e in _x_errors())


def test_a_scripts_package_cannot_shadow_a_bare_helper_import(repo):
    _manifest(
        repo, dict(_GOOD_MANIFEST, import_layers={"search_roots": ["src/", "scripts/"]})
    )
    _module(repo, "scripts/child_env.py", "def build_child_env():\n    return {}\n")
    _module(repo, "src/scripts/__init__.py", "")
    _module(
        repo, "mcp/r.py", "from child_env import build_child_env\nbuild_child_env()\n"
    )
    assert _x_errors() == []


def test_the_helpers_own_package_is_allowed(repo):
    _manifest(repo, dict(_GOOD_MANIFEST, import_layers={"search_roots": [""]}))
    _module(repo, "scripts/__init__.py", "")
    _module(repo, "scripts/child_env.py", "def build_child_env():\n    return {}\n")
    _module(
        repo,
        "mcp/r.py",
        "from scripts.child_env import build_child_env\nbuild_child_env()\n",
    )
    assert _x_errors() == []


def test_unreachable_helper_names_the_search_roots_to_fix(repo):
    _manifest(repo, dict(_GOOD_MANIFEST, import_layers={"search_roots": ["src/"]}))
    _module(repo, "scripts/child_env.py", "def build_child_env():\n    return {}\n")
    _module(
        repo, "mcp/r.py", "from child_env import build_child_env\nbuild_child_env()\n"
    )
    errs = _x_errors()
    assert len(errs) == 1, errs
    assert "not reachable" in errs[0] and "import_layers.search_roots" in errs[0]
    assert "remove the stand-in" not in errs[0]


@pytest.mark.parametrize(
    "body",
    [
        "def f(env):\n    subprocess.run([], env=env)\n",
        "def f(**kw):\n    subprocess.run([], **kw)\n",
        "def f(*args):\n    os.execve(*args)\n",
    ],
)
def test_flow_preserves_direct_refusals(body):
    assert _findings(_IMPORTS + body)


@pytest.mark.parametrize(
    "binding, call",
    [
        ("sp = subprocess", "sp.run([])"),
        ("run = subprocess.run", "run([])"),
        ("box.process = subprocess\nsp = box.process", "sp.Popen([])"),
        ("sp = getattr(subprocess, 'run')", "sp([])"),
        ("import importlib\nsp = importlib.import_module('subprocess')", "sp.call([])"),
        ("sp = __import__('subprocess')", "sp.check_output([])"),
        ("class A:\n    sp = subprocess", "A.sp.run([])"),
        (
            "class A:\n    def start(self):\n        self.runner = subprocess\n        self.runner.run([])",
            "",
        ),
        ("o = os", "o.system('true')"),
    ],
)
def test_additive_bound_receivers(binding, call):
    source = _IMPORTS + binding + "\n" + call + "\n"
    assert len(cs.spawn_flow_findings(source, "scripts/x.py")) == 1


@pytest.mark.parametrize("call", ["sp.run([], env=env)", "o.execve('p', [], env)"])
def test_bound_receiver_accepts_helper_built_environment(call):
    source = _IMPORTS + "sp = subprocess\no = os\nenv = build_child_env()\n" + call
    assert cs.spawn_flow_findings(source, "scripts/x.py") == []


@pytest.mark.parametrize(
    "value",
    [
        "os.environ",
        "dict(os.environ)",
        "{**os.environ}",
        "[*os.environ]",
        "{'k': os.environ['K']}",
    ],
)
@pytest.mark.parametrize("argument", ["VALUE", "parent=VALUE"])
def test_parent_value_to_local_extra_parameter(value, argument):
    source = _IMPORTS + (
        "def build(parent):\n    return build_child_env(extra=parent)\n"
        "def forward(parent):\n    return build(parent=parent)\n"
        "forward(%s)\n" % argument.replace("VALUE", value)
    )
    findings = cs.spawn_flow_findings(source, "scripts/x.py")
    assert len(findings) == 1 and ":%d:" % len(source.splitlines()) in findings[0]


@pytest.mark.parametrize(
    "source",
    [
        "runner = unknown()\nrunner.run([])\n",
        "import importlib\nsp = importlib.import_module(name)\nsp.run([])\n",
        "sp = subprocess\nsp = unknown()\nsp.run([])\n",
        "def build(parent):\n    return build_child_env(extra=parent)\n",
        "@decorate\ndef build(parent):\n    return build_child_env(extra=parent)\nbuild(os.environ)\n",
        "class A:\n    def build(self, parent):\n        return build_child_env(extra=parent)\na.build(os.environ)\n",
        "def build(parent):\n    return build_child_env(extra=parent)\nbuild({'K': 'v'})\n",
        "def build(parent):\n    data = {'A': parent}\n"
        "    return build_child_env(extra=data)\nbuild(os.environ)\n",
    ],
)
def test_flow_limits_do_not_guess(source):
    assert cs.spawn_flow_findings(_IMPORTS + source, "scripts/x.py") == []


def test_additive_walks_are_bounded():
    import time

    fixtures = [
        "def f(p):\n    return build_child_env(extra=p)\nf("
        + "+".join(["'x'"] * 600)
        + ")\n",
        "a0 = subprocess\n"
        + "".join("a%d = a%d\n" % (i, i - 1) for i in range(1, 301))
        + "a300.run([])\n",
        "".join("def f%d(p):\n    f%d(p)\n" % (i, (i + 1) % 8) for i in range(8))
        + "    build_child_env(extra=p)\nf0(os.environ)\n",
        "def f0(p):\n    build_child_env(extra=p)\n"
        + "".join(
            "def f%d(p):\n    f%d(p)\n    f%d(p)\n" % (i, i - 1, i - 1)
            for i in range(1, 17)
        )
        + "f16(os.environ)\n",
    ]
    for index, source in enumerate(fixtures):
        start = time.monotonic()
        findings = cs.spawn_flow_findings(_IMPORTS + source, "scripts/x.py")
        assert bool(findings) is (index != 0)
        assert time.monotonic() - start < 2


def test_flow_errors_survive_an_unusable_tier(repo):
    _manifest(repo, _GOOD_MANIFEST)
    _module(repo, "scripts/x.py", "import subprocess\nsp = subprocess\nsp.run([])\n")
    cs.check_X()
    assert sum("X-FLOW" in message for message in cs.errors) == 1, cs.errors


def test_shell_spawn_is_already_guarded_by_the_first_command(repo):
    _manifest(repo, _GOOD_MANIFEST)
    _shell(repo, "scripts/spawn.sh", _SH_HEAD + "python3 worker.py\n")
    cs.check_X()
    assert len(cs.errors) == 1 and "scripts/spawn.sh:5:" in cs.errors[0]
    _shell(repo, "scripts/spawn.sh", _SH_HEAD + _SH_LINE + "\npython3 worker.py\n")
    cs.errors.clear()
    cs.check_X()
    assert cs.errors == []


def test_factory_attributes_do_not_alias_unrelated_receivers():
    source = (
        "import subprocess\nfactory().runner = subprocess.run\nother().unrelated([])\n"
    )
    assert cs.spawn_flow_findings(source, "scripts/x.py") == []


@pytest.mark.parametrize(
    "parameters, argument",
    [
        ("parent=os.environ", ""),
        ("*, parent=os.environ", ""),
        ("parent, /", "os.environ"),
    ],
)
def test_extra_parameter_defaults_and_positional_only(parameters, argument):
    source = (
        _IMPORTS
        + "def build(%s):\n    return build_child_env(extra=parent)\nbuild(%s)\n"
        % (parameters, argument)
    )
    assert len(cs.spawn_flow_findings(source, "scripts/x.py")) == 1


def test_literal_getattr_reads_a_once_assigned_attribute():
    source = "import subprocess\nbox.process = subprocess\nsp = getattr(box, 'process')\nsp.run([])\n"
    assert len(cs.spawn_flow_findings(source, "scripts/x.py")) == 1


@pytest.mark.parametrize(
    "body",
    [
        "def f(**kw):\n    token = 'x'\n    build_child_env(extra={'T': token})\n"
        "f(token=os.environ['HOME'])\n",
        "def f(a, b, c=''):\n    build_child_env(extra={'B': b})\n"
        "f(*['1', '2'], os.environ['HOME'])\n",
        "def f(v):\n    v = 'fixed'\n    build_child_env(extra={'A': v})\n"
        "f(os.environ['HOME'])\n",
        "def f(v):\n    for v in ['fixed']:\n        pass\n"
        "    build_child_env(extra={'A': v})\nf(os.environ['HOME'])\n",
    ],
)
def test_parameter_flow_does_not_invent_argument_bindings(body):
    assert cs.spawn_flow_findings(_IMPORTS + body, "scripts/x.py") == []


@pytest.mark.parametrize(
    "body",
    [
        "def f(a, b):\n    build_child_env(extra={'A': a})\n"
        "f(os.environ['HOME'], *['fixed'])\n",
        "def f(a, *, b):\n    build_child_env(extra={'B': b})\n"
        "f(*['fixed'], b=os.environ['HOME'])\n",
    ],
)
def test_parameter_flow_keeps_known_arguments_before_unpacking_and_keywords(body):
    assert len(cs.spawn_flow_findings(_IMPORTS + body, "scripts/x.py")) == 1


def test_bound_receiver_attribute_keys_do_not_recurse(monkeypatch):
    tree = ast.parse("import subprocess\nbox.runner = subprocess\nbox.runner.run([])\n")
    target = tree.body[1].targets[0]
    receiver = tree.body[2].value.func.value
    for _ in range(sys.getrecursionlimit() * 2):
        target.ctx = ast.Load()
        target = ast.Attribute(value=target, attr="part", ctx=ast.Store())
        receiver = ast.Attribute(value=receiver, attr="part", ctx=ast.Load())
    tree.body[1].targets[0] = target
    tree.body[2].value.func.value = receiver
    monkeypatch.setattr(cs.ast, "parse", lambda *args, **kwargs: tree)
    assert len(cs.spawn_flow_findings("", "scripts/x.py")) == 1


@pytest.mark.parametrize("keyword_only", [False, True])
def test_parameter_default_walks_are_reused(monkeypatch, keyword_only):
    prefix = "*, " if keyword_only else ""
    source = (
        _IMPORTS
        + (
            "def f(%sp={'A': os.environ['HOME']}):\n"
            "    build_child_env(extra=p)\n" % prefix
        )
        + "f()\n" * 20
    )
    original = cs.ast.walk
    walks = []

    def counted_walk(node):
        if isinstance(node, ast.Dict):
            walks.append(id(node))
        return original(node)

    monkeypatch.setattr(cs.ast, "walk", counted_walk)
    assert len(cs.spawn_flow_findings(source, "scripts/x.py")) == 20
    # Each default needs one dependency walk and one parent-value walk, regardless
    # of how many callers reuse it; module and scope inventory walks are separate.
    assert len(walks) == 2


_ENV_AS = "import os\nfrom child_env import build_child_env\n"


def test_a_positional_extra_is_followed_like_the_keyword():
    source = _ENV_AS + "def f(p):\n    build_child_env(None, p)\nf(os.environ)\n"
    findings = cs.spawn_flow_findings(source, "scripts/x.py")
    assert len(findings) == 1
    assert "scripts/x.py:5:" in findings[0]
    for position in ("(p)", "(None, None, p)"):
        other = source.replace("(None, p)", position)
        assert other != source
        assert cs.spawn_flow_findings(other, "scripts/x.py") == [], position
    starred = source.replace("(None, p)", "(*p, p)")
    assert cs.spawn_flow_findings(starred, "scripts/x.py") == []


@pytest.mark.skipif(sys.version_info < (3, 8), reason="positional-only syntax")
def test_a_keyword_never_binds_a_positional_only_parameter():
    body = "def f(p, /, **kw):\n    build_child_env(extra=p)\n"
    call = "f('a', p=os.environ)\n"
    assert cs.spawn_flow_findings(_ENV_AS + body + call, "scripts/x.py") == []
    call = "f(os.environ)\n"
    assert len(cs.spawn_flow_findings(_ENV_AS + body + call, "scripts/x.py")) == 1


def test_a_path_holding_the_message_separator_keeps_its_name_and_order():
    source = "import subprocess\nsp = subprocess\nsp.run([])\n"
    path = "scripts/a: `b.py"
    findings = cs.spawn_flow_findings(source, path)
    assert len(findings) == 1
    assert findings[0].startswith(path + ":3: X-FLOW — ")


def test_a_colon_in_the_path_keeps_the_findings_in_line_order():
    source = "import subprocess\nsp = subprocess\n" + "sp.run([])\n" * 9
    findings = cs.spawn_flow_findings(source, "scripts/a:b.py")
    lines = [int(f[len("scripts/a:b.py:") :].split(":")[0]) for f in findings]
    assert lines == list(range(3, 12))
