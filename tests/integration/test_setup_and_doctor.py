"""
title: Integration — `make setup` reaches a clean `make doctor`, and a second run changes nothing
kind: tests
layer: n/a
summary: Drives the real `make setup` and `make doctor` recipes on a scratch project with one frontend app and no network: a stub `venv` module makes a .venv whose interpreter records each `-m pip` call and otherwise runs this Python, stub `npm` and `node` stand in for the frontend tools, and the scanner archive is a local file whose sha256 the scratch config pins. A bare machine gets every problem named with its command and no file written; setup then installs each item once and the doctor is clean; a second setup leaves every byte of the tree, ignored files and hooks included, and installs nothing. Setup stops, having written nothing, without a repository or a commit, under an interpreter below the floor and over a .venv it cannot use; it leaves another tool's hook and a parent directory's repository alone; a failed .venv leaves none behind, a failed package install ends the run, and a failed browser download is named while the other steps still run. The extras and the index come from config, a refused config value is exit 14, and setup's effect label covers every target it runs.
@covers scripts/doctor.py
@covers scripts/setup_machine.py
@covers Makefile
"""

import hashlib
import io
import json
import os
import platform
import shutil
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

import hermetic_git
import makefile_copy
import script_copy

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))

import check_structure as cs  # noqa: E402
import config_loader  # noqa: E402
from child_env import build_child_env  # noqa: E402
from exit_codes import ExitCode  # noqa: E402

pytestmark = [
    pytest.mark.integration,
    pytest.mark.skipif(shutil.which("make") is None, reason="make not installed"),
    pytest.mark.skipif(shutil.which("git") is None, reason="git not installed"),
]

_APP = "src/frontend/one"
_PIP = "-m pip install -e"
# `python -m venv` finds this module first, because -m puts the working
# directory at the head of sys.path; the child allowlist carries no PYTHONPATH.
_VENV = """\
import os, stat, sys
if os.path.exists("fail-venv"):
    os.makedirs(os.path.join(sys.argv[1], "half-made"))
    sys.exit(1)
bin_dir = os.path.join(sys.argv[1], "bin")
os.makedirs(bin_dir)
path = os.path.join(bin_dir, "python")
with open(path, "w") as fh:
    fh.write('''#!/bin/sh
case "$*" in
  "-m pip"*) echo "$*" >> {log}; [ ! -e fail-pip ] && : > .venv/installed; exit;;
  *check_venv.py) [ -e .venv/installed ] && exit 0; echo "x: y; run pip" >&2; exit 1;;
esac
exec {python} "$@"
'''.format(log={log!r}, python={python!r}))
os.chmod(path, 0o755)
"""
_NPM = """\
echo "npm $*" >> {log}
case "$*" in
  install*) mkdir -p node_modules && echo '{{}}' > node_modules/.package-lock.json;;
  *test:e2e:browsers*) [ ! -e {root}/fail-browser ] && cp /bin/sh {browser};;
esac
"""
_NODE = """\
case "$1" in --version) echo v{major}.0.0;; *) printf %s {browser};; esac
"""


def _script(path, body):
    path.write_text("#!/bin/sh\n" + body, encoding="utf-8")
    path.chmod(0o755)


def _scanner(cfg, base):
    """Pin a local archive holding a stub scanner for this platform."""
    scanner = cfg["secrets"]["scanner"]
    archive = base / "release" / "scanner.tar.gz"
    archive.parent.mkdir()
    body = b"#!/bin/sh\n"
    with tarfile.open(str(archive), "w:gz") as tar:
        info = tarfile.TarInfo(scanner["name"])
        info.size, info.mode = len(body), 0o755
        tar.addfile(info, io.BytesIO(body))
    key = "%s-%s" % (platform.system().lower(), platform.machine().lower())
    digest = hashlib.sha256(archive.read_bytes()).hexdigest()
    scanner["release_assets"] = {key: {"file": archive.name, "sha256": digest}}
    scanner["release_url"] = archive.parent.as_uri()
    scanner["install_root"] = str(base / "scanners")


# What the recipes these cases run start: the two doers, and each check or
# installer they start as a child.
_SCRIPTS = (
    "scripts/doctor.py",
    "scripts/setup_machine.py",
    "scripts/check_python_version.py",
    "scripts/check_toolchain.py",
    "scripts/check_venv.py",
    "scripts/install_scanner.py",
    "scripts/install_sources.py",
    "scripts/preflight.py",
)


class _Project:
    def __init__(self, base, monkeypatch):
        self.base, self.root = base, base / "home" / "proj"
        self.log = base / "installs.log"
        makefile_copy.copy_makefiles(self.root, _ROOT)
        script_copy.copy_with_imports(self.root, _ROOT, _SCRIPTS)
        (self.root / "config").mkdir()
        shutil.copy(str(_ROOT / ".pre-commit-config.yaml"), str(self.root))
        cfg = config_loader.read(str(_ROOT))
        cfg["venv"]["extras"] = ["dev"]
        cfg["transports"]["enabled"] = []
        cfg["shell"]["enabled"] = False
        cfg["layers"]["frontend"] = {
            "journey": {"browser_executable": None},
            "browser_probe": {"timeout_seconds": 10, "stderr_max_chars": 240},
        }
        _scanner(cfg, base)
        self.cfg = cfg
        self.save()
        self.floor("3.10")
        app = self.root / _APP
        app.mkdir(parents=True)
        (app / "package.json").write_text("{}")
        (self.root / ".gitignore").write_text(
            ".venv\nnode_modules\n__pycache__\n%s/\n"
            % os.path.dirname(cfg["secrets"]["scanner"]["record_file"])
        )
        (self.root / "venv.py").write_text(
            _VENV.replace("{log!r}", repr(str(self.log))).replace(
                "{python!r}", repr(sys.executable)
            )
        )
        bin_dir = base / "bin"
        bin_dir.mkdir()
        browser = base / "browser"
        _script(
            bin_dir / "npm", _NPM.format(log=self.log, root=self.root, browser=browser)
        )
        major = cfg["toolchain"]["node_major"]
        _script(bin_dir / "node", _NODE.format(major=major, browser=browser))
        for name, value in hermetic_git.git_env_vars(base).items():
            monkeypatch.setenv(name, value)
        self.env = build_child_env(
            extra={
                "PATH": os.pathsep.join([str(bin_dir), os.environ["PATH"]]),
                "HOME": str(base / "home"),
                "PYTHONDONTWRITEBYTECODE": "1",
            }
        )

    def save(self):
        (self.root / config_loader.CONFIG_FILE).write_text(json.dumps(self.cfg))

    def floor(self, version):
        (self.root / "pyproject.toml").write_text(
            '[project]\nname = "probe"\nrequires-python = ">=%s"\n'
            "[project.optional-dependencies]\n"
            'dev = ["packaging"]\ntemplate = []\ntransport = []\n' % version
        )

    def git(self, *argv, cwd=None):
        subprocess.run(
            ("git",) + argv, cwd=str(cwd or self.root), env=self.env, check=True
        )

    def commit(self):
        self.git("init", "-q")
        self.git("add", "-A")
        self.git("commit", "-qm", "chore: generate project")

    def make(self, target):
        py = [] if (self.root / ".venv").exists() else ["PY=" + sys.executable]
        return subprocess.run(
            ["make", "--no-print-directory", target] + py,
            cwd=str(self.root),
            env=self.env,
            capture_output=True,
            text=True,
            timeout=300,
        )

    def installs(self):
        return self.log.read_text().splitlines() if self.log.exists() else []

    def files(self):
        """Every path under the scratch, .git and the scanner root included, but
        git's own index, which a `git status` may refresh, and compiled Python."""
        return {
            str(p.relative_to(self.base)): (p.stat().st_mtime_ns, p.read_bytes())
            for p in sorted(self.base.rglob("*"))
            if p.is_file() and p.name != "index" and "__pycache__" not in p.parts
        }


@pytest.fixture
def project(tmp_path, monkeypatch):
    return _Project(tmp_path, monkeypatch)


def _items(ran):
    """{item name: (state, detail)} from the doctor's lines on stdout."""
    out = {}
    for line in ran.stdout.splitlines():
        state = line.split(" ", 1)[0]
        if state in ("ok", "warning", "problem"):
            out[line[9:31].strip()] = (state, line[32:])
    return out


def _states(ran):
    return {name: state for name, (state, _detail) in _items(ran).items()}


def _error(ran):
    """The last refusal line, past make's own."""
    return [x for x in ran.stderr.splitlines() if not x.startswith("make")][-1]


def test_doctor_reports_every_problem_with_its_command_and_writes_nothing(project):
    project.commit()
    before = project.files()
    ran = project.make("doctor")
    assert ran.returncode == 2 and "Error 1" in ran.stderr, ran.stderr
    assert project.files() == before
    items = _items(ran)
    problems = {name for name, (state, _d) in items.items() if state == "problem"}
    assert problems == {
        "commit hooks",
        "secret scanner",
        "npm packages",
        "journey browser",
    }, ran.stdout
    # The Python running this suite holds the scratch project's one requirement.
    assert items[".venv"][0] == "warning", ran.stdout
    for name in problems:
        assert "make " in items[name][1], (name, items[name])
        assert name in _error(ran)


def test_a_host_python_without_the_packages_is_sent_to_setup(project):
    """check_venv's own advice would install into the host's Python."""
    pyproject = project.root / "pyproject.toml"
    pyproject.write_text(
        pyproject.read_text().replace('"packaging"', '"keel-absent-distribution"')
    )
    project.commit()
    items = _items(project.make("doctor"))
    assert items[".venv"] == ("problem", "absent; run `make setup`")
    state, detail = items["python packages"]
    assert state == "problem" and detail.endswith("then run `make setup`"), detail


def test_setup_reaches_a_clean_doctor_and_a_second_run_changes_nothing(project):
    project.commit()
    first = project.make("setup")
    assert first.returncode == 0, first.stdout + first.stderr
    assert "doctor: no problem" in first.stdout
    assert [line.split()[0] for line in project.installs()] == ["-m", "npm", "npm"]
    assert project.installs()[0] == _PIP + " .[dev]"
    # Without --no-save npm may rewrite the committed lockfile.
    assert project.installs()[1] == "npm install --no-save"
    assert "problem" not in _states(project.make("doctor")).values()

    before = project.files()
    second = project.make("setup")
    assert second.returncode == 0, second.stdout + second.stderr
    assert project.files() == before
    assert second.stdout.count("already") == 6, second.stdout


@pytest.mark.parametrize("repository", [False, True])
def test_setup_without_a_commit_names_the_command_and_writes_nothing(
    project, repository
):
    if repository:
        project.git("init", "-q")
    before = project.files()
    ran = project.make("setup")
    assert ran.returncode == 2 and "Error 2" in ran.stderr, ran.stderr
    assert "git add -A && git commit" in _error(ran)
    assert ("git init" in _error(ran)) is not repository
    assert project.files() == before


def test_an_interpreter_below_the_floor_is_told_the_setup_command(project):
    project.floor("3.99")
    project.commit()
    before = project.files()
    ran = project.make("setup")
    assert ran.returncode == 2, ran.stdout
    assert "requires Python >=3.99" in _error(ran)
    assert "make setup PY=python3.99" in _error(ran)
    assert project.files() == before
    # The doctor still judges what does not need the floor.
    states = _states(project.make("doctor"))
    assert states["python"] == states["python packages"] == "problem"
    assert states["git repository"] == "ok"


def test_a_venv_it_cannot_use_is_never_overwritten(project):
    project.commit()
    (project.root / ".venv").mkdir()
    (project.root / ".venv" / "mine").write_text("keep\n")
    before = project.files()
    ran = subprocess.run(
        [sys.executable, "-B", "scripts/setup_machine.py"],
        cwd=str(project.root),
        env=project.env,
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert ran.returncode == ExitCode.FAILED, ran.stdout
    assert "never overwritten" in ran.stderr
    assert "-m venv --clear .venv" in ran.stderr
    assert project.files() == before


def test_a_failed_venv_leaves_none_behind(project):
    project.commit()
    (project.root / "fail-venv").touch()
    ran = project.make("setup")
    assert ran.returncode == 2 and "a step failed" in _error(ran), ran.stderr
    assert not (project.root / ".venv").exists()
    assert project.installs() == []


def test_a_failed_package_install_ends_the_run_and_the_next_finishes_it(project):
    project.commit()
    (project.root / "fail-pip").touch()
    ran = project.make("setup")
    assert ran.returncode == 2 and "pip install" in _error(ran), ran.stderr
    assert len(project.installs()) == 1
    assert not (project.root / ".git/hooks/pre-commit").exists()
    (project.root / "fail-pip").unlink()
    again = project.make("setup")
    assert again.returncode == 0, again.stdout + again.stderr


def test_a_failed_browser_is_named_and_the_other_steps_still_run(project):
    project.commit()
    (project.root / "fail-browser").touch()
    ran = project.make("setup")
    assert ran.returncode == 2, ran.stdout
    states = _states(ran)
    assert states.pop("journey browser") == "problem", ran.stdout
    assert "problem" not in states.values(), ran.stdout


def test_another_tools_hook_is_left_alone(project):
    project.commit()
    hook = project.root / ".git" / "hooks" / "pre-commit"
    hook.parent.mkdir(exist_ok=True)
    hook.write_text("#!/bin/sh\nexec other\n")
    ran = project.make("setup")
    assert hook.read_text() == "#!/bin/sh\nexec other\n"
    assert _states(ran)["commit hooks"] == "problem"
    assert ".legacy" in _items(ran)["commit hooks"][1]


def test_a_parent_directorys_repository_gets_no_hook(project):
    parent = project.root.parent
    project.git("init", "-q", cwd=parent)
    project.git("add", "-A", cwd=parent)
    project.git("commit", "-qm", "chore: parent", cwd=parent)
    ran = project.make("setup")
    assert ran.returncode == 0, ran.stdout + ran.stderr
    states = _states(ran)
    assert states["git repository"] == states["commit hooks"] == "warning"
    assert not (parent / ".git" / "hooks" / "pre-commit").exists()


def test_the_extras_and_the_index_come_from_config(project):
    index = "https://pypi.mirror.example.invalid/simple"
    project.cfg["install_sources"]["python_index"] = index
    project.cfg["venv"]["extras"] = ["dev", "template"]
    project.cfg["transports"]["enabled"] = ["rest"]
    project.cfg["transports"]["extras"] = {"rest": "transport"}
    project.save()
    project.commit()
    assert project.make("setup").returncode == 0
    assert project.installs()[0] == (
        _PIP + " .[dev,template,transport] --index-url " + index
    )


def test_a_refused_config_value_is_a_config_answer(project):
    project.cfg["install_sources"]["python_index"] = "http://not-https.example"
    project.save()
    project.commit()
    ran = project.make("setup")
    assert "Error 14" in ran.stderr and "python_index" in _error(ran), ran.stderr
    assert not (project.root / ".venv").exists()
    project.cfg["secrets"]["scanner"]["rev"] = 7
    project.save()
    judged = project.make("doctor")
    assert "Error 14" in judged.stderr, judged.stderr
    assert "secrets.scanner.rev" in _items(judged)["secret scanner"][1]
    assert _states(judged)["git repository"] == "ok"


def test_setups_label_covers_every_target_it_runs():
    """check_W closes a label over prerequisites and `$(MAKE)` calls; these run
    from the doer, where it cannot see them."""
    effects, diagnostics = cs.target_effects(str(_ROOT))
    assert diagnostics == []
    ran = {"secrets-install", "fe-install", "fe-browsers"}
    source = (_ROOT / "scripts" / "setup_machine.py").read_text("utf-8")
    assert source.count('_make("') == len(ran)
    needed = {word for t in ran for word in effects[t][0]}
    assert all('_make("%s"' % target in source for target in ran)
    assert needed <= set(effects["setup"][0])
    assert effects["doctor"][0] == ("local",)
