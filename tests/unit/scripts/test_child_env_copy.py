"""
title: Unit — child_env_copy writes and verifies the packaged copy of the child-environment helper
kind: tests
layer: n/a
summary: The packaged copy, proven on planted projects under tmp_path. A copy the writer wrote from the repository's own helpers runs with only its package on the path and no bare or scripts module loaded (a default call, an adapter's credentials, repo_context and a refusal), the live files and the copy keep their own identity in either load order and read equal policies, a copy missing or holding an unparseable frozen file refuses every child, the writer is a fixed point and --check names the file for each way a copy goes stale or edited, each refused declaration is refused with its reason, a link anywhere the copy reads or writes is a fault the writer refuses before it writes (a linked config folder, declared directory, ancestor, folder or file, and a root reached through a link that still works), the copy passes the repository's ruff and mypy configuration as a file under src/, and the template's pyproject carries the package-data line the frozen file needs to ship.
"""

import importlib
import importlib.machinery
import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))

import child_env  # noqa: E402
import child_env_copy as cc  # noqa: E402
from exit_codes import ExitCode  # noqa: E402

import script_copy  # noqa: E402

pytestmark = pytest.mark.unit

_PATH = "src/prod/kce"
_NAME = "prod.kce"
_LIVE = json.loads((_ROOT / "config" / "project.json").read_text(encoding="utf-8"))
# An adapter with declared credentials, read from the manifest so no name is typed here.
_ADAPTER = sorted(_LIVE["models"]["credential_env"])[0]


def _project(tmp_path, path=_PATH, edit=None):
    """A project tree: the repository's three helpers, its manifest declaring *path*."""
    root = tmp_path / "proj"
    (root / "scripts").mkdir(parents=True)
    (root / "config").mkdir()
    script_copy.copy_with_imports(
        root,
        _ROOT,
        [
            "scripts/child_env.py",
            "scripts/config_loader.py",
            "scripts/module_identity.py",
        ],
    )
    manifest = json.loads(json.dumps(_LIVE))
    manifest["packaged_child_env"] = {"_comment": "planted", "path": path}
    if edit is not None:
        edit(manifest)
    _put(root, manifest)
    return root


def test_the_scratch_roster_is_the_copied_helpers():
    """_project's literal roster (the copy gate reads a literal) names exactly
    what the writer copies, so a helper added to COPIED cannot be left out."""
    listed = ["child_env", "config_loader", "module_identity"]
    assert sorted(cc.COPIED) == listed


def _put(root, manifest):
    (root / "config" / "project.json").write_text(
        json.dumps(manifest, indent=2) + "\n", encoding="utf-8"
    )


def _written(tmp_path, **kw):
    root = _project(tmp_path, **kw)
    assert cc.main([], root=root) == ExitCode.OK
    return root


def _run(code, args, paths, cwd):
    """One child python run, its environment built by the allowlist."""
    env = child_env.build_child_env(
        extra={"PYTHONPATH": os.pathsep.join(str(p) for p in paths)}
    )
    return subprocess.run(
        [sys.executable, "-B", "-c", code, *args],
        cwd=str(cwd),
        env=env,
        capture_output=True,
        text=True,
        timeout=120,
        check=False,
    )


def _empty(tmp_path):
    path = tmp_path / "empty"
    path.mkdir(exist_ok=True)
    return path


_ISOLATED = """
import json, sys
import prod.kce as pkg
env = pkg.build_child_env()
from prod.kce.scripts import child_env as ce
cred = ce.build_child_env(credentials_for=sys.argv[1], repo_context=True)
try:
    ce.build_child_env(credentials_for="no-such-adapter")
    refused = False
except pkg.ChildEnvError:
    refused = True
print(json.dumps({
    "has_path": "PATH" in env,
    "cred_is_env": isinstance(cred, dict) and "PATH" in cred,
    "refused": refused,
    "claimed": sorted(m for m in sys.modules if m in
        ("child_env", "config_loader", "module_identity") or m == "scripts"
        or m.startswith("scripts.")),
}))
"""


def test_t1_the_copy_runs_with_only_its_package_on_the_path(tmp_path):
    root = _written(tmp_path)
    proc = _run(_ISOLATED, [_ADAPTER], [root / "src"], _empty(tmp_path))
    assert proc.returncode == 0, proc.stderr
    got = json.loads(proc.stdout)
    assert got == {
        "has_path": True,
        "cred_is_env": True,
        "refused": True,
        "claimed": [],
    }


_ORDER = """
import json, sys
if sys.argv[1] == "live":
    import child_env, config_loader
    import prod.kce.scripts.child_env as copy_ce
else:
    import prod.kce.scripts.child_env as copy_ce
    import child_env, config_loader
import scripts.child_env as scripts_ce
copy_loader = copy_ce._config_loader()
print(json.dumps({
    "live_file": child_env.__file__,
    "loader_file": config_loader.__file__,
    "loader_repo": config_loader._REPO,
    "copy_loader_repo": copy_loader._REPO,
    "copy_is_live": copy_ce is child_env,
    "copy_uses_own_loader": copy_loader.__name__ == "prod.kce.scripts.config_loader",
    "scripts_is_bare": scripts_ce is child_env,
    "same_policy": copy_ce.load_policy() == child_env.load_policy(),
}))
"""


@pytest.mark.parametrize("first", ["live", "copy"])
def test_t2_either_load_order_keeps_the_live_files_and_the_copy_apart(tmp_path, first):
    root = _written(tmp_path)
    paths = [root / "src", _ROOT / "scripts", _ROOT]
    proc = _run(_ORDER, [first], paths, _empty(tmp_path))
    assert proc.returncode == 0, proc.stderr
    got = json.loads(proc.stdout)
    assert got == {
        "live_file": str(_ROOT / "scripts" / "child_env.py"),
        "loader_file": str(_ROOT / "scripts" / "config_loader.py"),
        "loader_repo": str(_ROOT),
        "copy_loader_repo": str(root / _PATH),
        "copy_is_live": False,
        "copy_uses_own_loader": True,
        "scripts_is_bare": True,
        "same_policy": True,
    }


# How long the second caller is given to come back while the first is still
# loading: without the lock it returns at once, holding the half-run module.
_MID_LOAD_WAIT = "1.0"
_TWO_CALLERS = """
import importlib, importlib.util, json, sys, threading
ce = importlib.import_module(sys.argv[1])
entered, release, asking, returned = (threading.Event() for _ in range(4))
held = {}
real = importlib.util.spec_from_file_location
def gated(name, location, *args, **kwargs):
    spec = real(name, location, *args, **kwargs)
    if str(location).endswith("config_loader.py"):
        run = spec.loader.exec_module
        def exec_module(module):
            entered.set()
            held["released"] = release.wait(30)
            run(module)
        spec.loader.exec_module = exec_module
    return spec
importlib.util.spec_from_file_location = gated
whole = {}
def call(who):
    if who == "second":
        asking.set()
    whole[who] = hasattr(ce._config_loader(), "read")
    if who == "second":
        returned.set()
first = threading.Thread(target=call, args=("first",))
second = threading.Thread(target=call, args=("second",))
first.start()
loading = entered.wait(30)
second.start()
asked = asking.wait(30)
early = returned.wait(float(sys.argv[2]))
release.set()
first.join(30)
second.join(30)
loader = ce._config_loader()
parent = sys.modules.get(loader.__name__.rpartition(".")[0])
print(json.dumps({
    "loading": loading,
    "second_asked": asked,
    "released_in_time": held.get("released"),
    "both_ended": not (first.is_alive() or second.is_alive()),
    "second_returned_mid_load": early,
    "whole": whole,
    "name": loader.__name__,
    "bound_on_parent": None if parent is None
        else getattr(parent, "config_loader", None) is loader,
}))
"""


@pytest.mark.parametrize("which", ["live", "copy"])
def test_t2b_a_second_thread_waits_for_the_loader_the_first_is_loading(tmp_path, which):
    """The first caller is held inside the loader's own code; the second, seen
    to be asking, must not come back until the first is let go, and both then
    hold the whole module. A gate wait that expired is a failure of its own, so
    a slow machine cannot pass or fail this for the lock. The copy's loader is
    also bound on its package, as an import statement binds it."""
    if which == "live":
        module, paths = "child_env", [_ROOT / "scripts"]
        name, bound = "config_loader", None
    else:
        root = _written(tmp_path)
        module, paths = _NAME + ".scripts.child_env", [root / "src"]
        name, bound = _NAME + ".scripts.config_loader", True
    proc = _run(_TWO_CALLERS, [module, _MID_LOAD_WAIT], paths, _empty(tmp_path))
    assert proc.returncode == 0, proc.stderr
    assert json.loads(proc.stdout) == {
        "loading": True,
        "second_asked": True,
        "released_in_time": True,
        "both_ended": True,
        "second_returned_mid_load": False,
        "whole": {"first": True, "second": True},
        "name": name,
        "bound_on_parent": bound,
    }


_REFUSES = """
import sys
import prod.kce.scripts.child_env as ce
try:
    ce.build_child_env()
except ce.ChildEnvError as exc:
    print(str(exc))
    sys.exit(0)
print("AN ENVIRONMENT WAS BUILT")
sys.exit(3)
"""


def test_t7_a_copy_without_its_frozen_file_refuses_every_child(tmp_path):
    root = _written(tmp_path)
    (root / _PATH / "config" / "project.json").unlink()
    proc = _run(_REFUSES, [], [root / "src"], _empty(tmp_path))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert (
        "config/project.json does not exist, so no child may start without an "
        "allowlist" in proc.stdout
    )


@pytest.mark.parametrize("text", ["{", "[]", '{"child_env": 1}', ""])
def test_t7b_an_unusable_frozen_file_refuses_every_child(tmp_path, text):
    root = _written(tmp_path)
    (root / _PATH / "config" / "project.json").write_text(text, encoding="utf-8")
    proc = _run(_REFUSES, [], [root / "src"], _empty(tmp_path))
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "AN ENVIRONMENT" not in proc.stdout and proc.stdout.strip()


# --- the writer ------------------------------------------------------------------------


def _snapshot(directory):
    return {
        str(p.relative_to(directory)): p.read_bytes()
        for p in directory.rglob("*")
        if p.is_file()
    }


def test_t3_the_writer_writes_six_files_and_a_second_run_changes_nothing(
    tmp_path, capsys
):
    root = _written(tmp_path)
    first = _snapshot(root / _PATH)
    assert sorted(first) == sorted(
        [
            "__init__.py",
            "scripts/__init__.py",
            "scripts/child_env.py",
            "scripts/config_loader.py",
            "scripts/module_identity.py",
            "config/project.json",
        ]
    )
    for name in cc.COPIED:
        assert (
            first["scripts/%s.py" % name]
            == (_ROOT / "scripts" / (name + ".py")).read_bytes()
        )
    capsys.readouterr()
    assert cc.main(["--check"], root=root) == ExitCode.OK
    assert cc.main([], root=root) == ExitCode.OK
    assert "unchanged" in capsys.readouterr().out
    assert _snapshot(root / _PATH) == first


def test_t3_the_frozen_file_holds_only_what_the_policy_reads(tmp_path):
    root = _written(tmp_path)
    frozen = json.loads((root / _PATH / "config" / "project.json").read_text("utf-8"))
    assert sorted(frozen) == ["child_env", "make_targets", "models"]
    assert "_comment" not in frozen["child_env"]
    assert sorted(frozen["make_targets"]) == ["gate_vars", "unattended_vars"]
    assert sorted(frozen["models"]) == ["allowed_hosts", "available", "credential_env"]
    assert child_env.child_env_policy(frozen) == child_env.child_env_policy(_LIVE)


def _edit_copy_byte(root):
    path = root / _PATH / "scripts" / "child_env.py"
    path.write_bytes(path.read_bytes() + b"# x\n")
    return "scripts/child_env.py"


def _edit_frozen_value(root):
    path = root / _PATH / "config" / "project.json"
    data = json.loads(path.read_text("utf-8"))
    data["child_env"]["names"].append("PLANTED_NAME")
    path.write_text(json.dumps(data, sort_keys=True, indent=2) + "\n", "utf-8")
    return "config/project.json"


def _remove_file(root):
    (root / _PATH / "scripts" / "module_identity.py").unlink()
    return "scripts/module_identity.py"


def _add_file(root):
    (root / _PATH / "scripts" / "extra.py").write_text("x = 1\n", "utf-8")
    return "scripts/extra.py"


def _live_allowlist_edit(root):
    manifest = json.loads((root / "config" / "project.json").read_text("utf-8"))
    manifest["child_env"]["names"].append("PLANTED_NAME")
    _put(root, manifest)
    return "config/project.json"


def _live_helper_edit(root):
    path = root / "scripts" / "config_loader.py"
    path.write_bytes(path.read_bytes() + b"# x\n")
    return "scripts/config_loader.py"


def _add_link(root):
    (root / _PATH / "scripts" / "link.py").symlink_to(root / "scripts" / "child_env.py")
    return "scripts/link.py"


_STALE = [
    _edit_copy_byte,
    _edit_frozen_value,
    _remove_file,
    _add_file,
    _live_allowlist_edit,
    _live_helper_edit,
    _add_link,
]


@pytest.mark.parametrize("spoil", _STALE, ids=[f.__name__ for f in _STALE])
def test_t3_check_is_red_and_names_the_file_and_writes_nothing(tmp_path, capsys, spoil):
    root = _written(tmp_path)
    leaf = spoil(root)
    before = _snapshot(root)
    capsys.readouterr()
    assert cc.main(["--check"], root=root) == ExitCode.FAILED
    assert leaf in capsys.readouterr().err
    assert _snapshot(root) == before


def test_t3_the_writer_repairs_a_stale_copy_and_refuses_to_delete(tmp_path, capsys):
    root = _written(tmp_path)
    _edit_copy_byte(root)
    _live_helper_edit(root)
    assert cc.main([], root=root) == ExitCode.OK
    assert cc.main(["--check"], root=root) == ExitCode.OK
    extra = root / _PATH / "scripts" / "extra.py"
    extra.write_text("x = 1\n", "utf-8")
    capsys.readouterr()
    assert cc.main([], root=root) == ExitCode.USAGE
    assert "extra.py" in capsys.readouterr().err
    assert extra.read_text("utf-8") == "x = 1\n"


def test_t3_a_cache_directory_is_not_an_extra_entry(tmp_path):
    root = _written(tmp_path)
    (root / _PATH / "__pycache__").mkdir()
    (root / _PATH / "__pycache__" / "x.pyc").write_bytes(b"")
    assert cc.main(["--check"], root=root) == ExitCode.OK


def test_t3_no_declaration_says_so_and_succeeds(tmp_path, capsys):
    root = _project(tmp_path, path="")
    for argv in ([], ["--check"]):
        assert cc.main(argv, root=root) == ExitCode.OK
        assert "no packaged copy declared" in capsys.readouterr().out
    assert not (root / "src").exists()


def test_t3_a_dropped_subset_key_is_refused_not_passed(tmp_path, monkeypatch):
    def with_hosts(manifest):
        manifest["child_env"]["login_name_schemes"] = ["ssh"]

    root = _project(tmp_path, edit=with_hosts)
    parts = dict(cc.FROZEN_PARTS)
    monkeypatch.setattr(cc, "FROZEN_PARTS", parts)
    # Dropping a whole block the policy reads changes the policy it builds.
    parts["models"] = ("available",)
    copy = cc.inspect(str(root), json.loads((root / "config/project.json").read_text()))
    assert any("differs from" in m for m in copy.refusals), copy


# --- a link is never followed ----------------------------------------------------------


def _link_faults(root):
    manifest = json.loads((root / "config/project.json").read_text("utf-8"))
    copy = cc.inspect(str(root), manifest)
    return copy, [m for kind, m in copy.faults if kind == "link"]


def _refused_untouched(root, capsys, target):
    """The writer refuses and the directory a link leads to is left as it was."""
    before = _snapshot(target)
    capsys.readouterr()
    assert cc.main([], root=root) != ExitCode.OK
    assert "link" in capsys.readouterr().err
    assert _snapshot(target) == before


def test_t10a_a_linked_config_folder_is_refused_and_the_live_manifest_is_kept(
    tmp_path, capsys
):
    root = _written(tmp_path)
    shutil.rmtree(root / _PATH / "config")
    (root / _PATH / "config").symlink_to(root / "config")
    live = (root / "config" / "project.json").read_bytes()
    copy, links = _link_faults(root)
    assert len(links) == 1 and "config" in links[0], copy
    assert cc.derived_names(copy) == ()
    _refused_untouched(root, capsys, root / "config")
    assert (root / "config" / "project.json").read_bytes() == live
    assert cc.main(["--check"], root=root) == ExitCode.FAILED


def test_t10b_a_linked_declared_directory_is_refused_even_when_it_verifies(
    tmp_path, capsys
):
    root = _written(tmp_path)
    moved = root / "elsewhere"
    (root / _PATH).rename(moved)
    (root / _PATH).symlink_to(moved)
    stale = moved / "scripts" / "child_env.py"
    stale.write_bytes(stale.read_bytes() + b"# x\n")
    copy, links = _link_faults(root)
    assert links and cc.derived_names(copy) == (), copy
    _refused_untouched(root, capsys, moved)


def test_t10b_a_verified_copy_behind_a_link_names_nothing(tmp_path):
    root = _written(tmp_path)
    moved = root / "elsewhere"
    (root / _PATH).rename(moved)
    (root / _PATH).symlink_to(moved)
    copy, links = _link_faults(root)
    assert links and cc.derived_names(copy) == (), copy


def test_t10c_a_linked_ancestor_below_the_root_is_refused(tmp_path, capsys):
    root = _written(tmp_path)
    moved = root / "elsewhere"
    (root / "src" / "prod").rename(moved)
    (root / "src" / "prod").symlink_to(moved)
    copy, links = _link_faults(root)
    assert links and "src/prod" in links[0], copy
    assert cc.derived_names(copy) == ()
    _refused_untouched(root, capsys, moved)


def test_t10d_a_linked_folder_holding_identical_files_is_refused(tmp_path, capsys):
    root = _written(tmp_path)
    twin = root / "twin"
    (root / _PATH / "scripts").rename(twin)
    (root / _PATH / "scripts").symlink_to(twin)
    copy, links = _link_faults(root)
    assert links and "scripts" in links[0], copy
    assert cc.derived_names(copy) == ()
    _refused_untouched(root, capsys, twin)


def test_t10e_a_file_replaced_by_a_link_to_identical_bytes_is_a_fault(tmp_path):
    root = _written(tmp_path)
    leaf = root / _PATH / "scripts" / "child_env.py"
    leaf.unlink()
    leaf.symlink_to(root / "scripts" / "child_env.py")
    assert leaf.read_bytes() == (_ROOT / "scripts" / "child_env.py").read_bytes()
    copy, links = _link_faults(root)
    assert len(links) == 1 and "scripts/child_env.py" in links[0], copy
    assert cc.derived_names(copy) == ()


def test_t10f_a_root_reached_through_a_link_is_written_and_verified(tmp_path):
    root = _project(tmp_path)
    via = tmp_path / "via"
    via.symlink_to(root)
    assert cc.main([], root=via) == ExitCode.OK
    assert cc.main(["--check"], root=via) == ExitCode.OK
    manifest = json.loads((root / "config/project.json").read_text("utf-8"))
    copy = cc.inspect(str(via), manifest)
    assert not copy.faults
    assert cc.derived_names(copy) == (_NAME, _NAME + ".scripts.child_env")


def test_t10g_a_folder_that_is_a_file_is_a_fault_not_an_empty_listing(tmp_path):
    root = _written(tmp_path)
    shutil.rmtree(root / _PATH / "scripts")
    (root / _PATH / "scripts").write_text("x = 1\n", "utf-8")
    copy = cc.inspect(
        str(root), json.loads((root / "config/project.json").read_text("utf-8"))
    )
    assert any("scripts" in m and "not a directory" in m for _, m in copy.faults), copy
    assert cc.derived_names(copy) == ()


# --- the declaration -------------------------------------------------------------------


def _mkdir(*parts):
    def make(root):
        target = root.joinpath(*parts)
        target.parent.mkdir(parents=True, exist_ok=True)
        if parts[-1].endswith(".py"):
            target.write_text("x = 1\n", "utf-8")
        else:
            target.mkdir(parents=True, exist_ok=True)

    return make


_REFUSED = [
    ("absolute", "/src/prod/kce", None, "relative path"),
    ("dotdot", "src/../kce", None, ".. part"),
    ("backslash", "src\\prod", None, "relative path"),
    ("trailing slash", "src/prod/kce/", None, "relative path"),
    ("not an identifier", "src/pr-od", None, "not a Python identifier"),
    ("leading digit", "src/9prod", None, "not a Python identifier"),
    ("keyword", "src/class", None, "not a Python identifier"),
    ("kelvin sign", "src/prod/\u212a", None, "NFKC"),
    ("a search root", "src", None, "search root itself"),
    ("under tests", "tests/prod", None, "under tests/"),
    ("under scripts", "scripts/prod", None, "under scripts/"),
    ("second home dir", _PATH, _mkdir("tests", "prod", "kce"), "second home"),
    ("second home file", _PATH, _mkdir("mcp", "prod", "kce.py"), "second home"),
    ("shadowed by an earlier root", _PATH, _mkdir("prod", "x.py"), "shadowed"),
    ("shadowed by a module", _PATH, _mkdir("prod.py"), "shadowed"),
]


@pytest.mark.parametrize(
    "path,setup,said",
    [(p, s, w) for _, p, s, w in _REFUSED],
    ids=[i for i, *_ in _REFUSED],
)
def test_t5_each_refused_declaration_is_refused_with_its_reason(
    tmp_path, capsys, path, setup, said
):
    root = _project(tmp_path, path=path)
    if setup is not None:
        setup(root)
    manifest = json.loads((root / "config/project.json").read_text("utf-8"))
    copy = cc.inspect(str(root), manifest)
    assert copy.refusals and said in " ".join(copy.refusals), copy
    assert copy.name is None and cc.derived_names(copy) == ()
    capsys.readouterr()
    assert cc.main([], root=root) == ExitCode.CONFIG
    assert said in capsys.readouterr().err
    assert not (root / "src" / "prod").exists()


# A copy that imports under a name keel's own code imports is taken for the live
# file: check_X takes child_env for the live helper, which skips the rule that a
# copy call may not pass root, and the live helper finds its loader by name.
_RESERVED = ["scripts"] + [p + n for n in cc.COPIED for p in ("", "scripts.")]
_LIVE_NAMED = [
    ("src/child_env", "child_env"),
    ("src/scripts/child_env", "scripts.child_env"),
    ("src/config_loader", "config_loader"),
    ("src/scripts/config_loader", "scripts.config_loader"),
    ("src/module_identity", "module_identity"),
    ("src/scripts/module_identity", "scripts.module_identity"),
    ("src/scripts", "scripts"),
]
# Neighbours that share a prefix or a part with a live name but are not one: a
# rule that refuses them, or any prefix, is a false refusal.
_NEIGHBOURS = [
    "src/scriptsx",
    "src/scripts/x",
    "src/child_env/x",
    "src/scripts/child_env/x",
    "src/config_loader/x",
    _PATH,
]


def test_t5a_the_live_names_are_derived_from_what_is_copied():
    assert sorted(cc.LIVE_NAMES) == sorted(_RESERVED)
    assert set(cc.HELPER_MODULES) <= set(cc.LIVE_NAMES)
    assert sorted(live for _, live in _LIVE_NAMED) == sorted(_RESERVED)


@pytest.mark.parametrize("path,live", _LIVE_NAMED, ids=[p for p, _ in _LIVE_NAMED])
def test_t5a_a_path_whose_import_name_is_a_live_helper_name_is_refused(path, live):
    refused = cc.shape_refusals(path, ["src/"], ".")
    assert len(refused) == 1, refused
    assert path in refused[0] and live in refused[0], refused
    assert "live helper" in refused[0], refused
    assert live in cc.LIVE_NAMES


@pytest.mark.parametrize("path", _NEIGHBOURS)
def test_t5a_a_neighbour_of_a_live_helper_name_is_still_accepted(path):
    assert cc.shape_refusals(path, ["src/"], ".") == []


# A search root at or inside the declared directory gives a file of the copy a
# second import name: through D/scripts the copy's helper is the bare child_env,
# a live helper name, which check_X does not judge for root.
_ROOT_INSIDE = [
    ("read first", ["src/prod/kce/scripts/", "src/"]),
    ("read last", ["src/", "src/prod/kce/scripts/"]),
    ("no trailing slash", ["src/", "src/prod/kce/scripts"]),
    ("dot spelling", ["src/", "./src/prod/kce/scripts/"]),
    ("the frozen folder", ["src/", "src/prod/kce/config/"]),
]


@pytest.mark.parametrize(
    "roots", [r for _, r in _ROOT_INSIDE], ids=[i for i, _ in _ROOT_INSIDE]
)
def test_t5b_a_search_root_inside_the_declared_directory_is_refused(roots):
    refused = cc.shape_refusals(_PATH, roots, ".")
    assert len(refused) == 1, refused
    inside = [r for r in roots if r != "src/"][0]
    assert "holds the search root" in refused[0] and inside in refused[0], refused


@pytest.mark.parametrize(
    "roots",
    [["src/prod/", "src/"], ["src/", "src/prod/kcex/"], ["src/", "src/other/"]],
)
def test_t5b_a_search_root_above_or_beside_the_declared_directory_is_accepted(roots):
    assert cc.shape_refusals(_PATH, roots, ".") == []


def test_t5b_the_writer_and_the_gate_refuse_a_search_root_inside_the_copy(
    tmp_path, capsys
):
    def add(manifest):
        manifest["import_layers"]["search_roots"].append(_PATH + "/scripts/")

    root = _project(tmp_path, edit=add)
    manifest = json.loads((root / "config/project.json").read_text("utf-8"))
    copy = cc.inspect(str(root), manifest)
    assert copy.refusals and "holds the search root" in " ".join(copy.refusals), copy
    assert copy.name is None and cc.derived_names(copy) == ()
    capsys.readouterr()
    assert cc.main([], root=root) == ExitCode.CONFIG
    assert "holds the search root" in capsys.readouterr().err
    assert not (root / "src" / "prod").exists()


# One rule, read two ways. A search root is taken as written with its dot parts
# folded and by its real location, so a dot spelling, a path that leaves the
# checkout and comes back, and a link are each seen for what they reach; and the
# copy may have no live name below any root that holds it, not only below the
# one its import name is derived from.
_SPELLED = [
    ("dot first", "./src/prod/"),
    ("dot inside", "src/./prod/"),
    ("doubled slash", "src//prod/"),
]
# Folding a .. part on paper differs from the file system when a link stands
# before it, and an absolute entry is read where it stands rather than under
# the checkout, so neither is judged: the declaration is refused beside one.
_NOT_PLAIN = [
    ("up and back", "src/prod/../prod/"),
    ("out and back", "../proj/src/"),
    ("up from a link", "alias/../"),
    ("up to the checkout", "src/.."),
    ("a full path", "/src/"),
]


@pytest.mark.parametrize("first", [True, False], ids=["read first", "read last"])
@pytest.mark.parametrize(
    "extra", [e for _, e in _NOT_PLAIN], ids=[i for i, _ in _NOT_PLAIN]
)
def test_t5c_a_search_root_that_is_not_a_plain_relative_entry_is_refused(extra, first):
    roots = [extra, "src/"] if first else ["src/", extra]
    refused = cc.shape_refusals(_PATH, roots, ".")
    assert len(refused) == 1, refused
    assert "plain relative" in refused[0] and extra in refused[0], refused


def test_t5c_a_dot_part_alone_is_a_plain_entry():
    assert (
        cc.shape_refusals(_PATH, ["src/", "./", "src/./other/", "src/..x/"], ".") == []
    )


def test_t5c_a_root_inside_the_copy_as_written_is_refused_wherever_it_leads(tmp_path):
    """The reading as written, on its own: the root is inside the copy by its
    spelling and a link takes it elsewhere, so its real location is outside."""
    (tmp_path / "src" / "prod" / "kce").mkdir(parents=True)
    (tmp_path / "elsewhere").mkdir()
    os.symlink(
        str(tmp_path / "elsewhere"), str(tmp_path / "src" / "prod" / "kce" / "scripts")
    )
    refused = cc.shape_refusals(_PATH, ["src/", _PATH + "/scripts/"], str(tmp_path))
    assert len(refused) == 1 and "holds the search root" in refused[0], refused


def test_t5c_a_copy_declared_through_a_link_is_judged_where_it_really_is(
    tmp_path, capsys
):
    """The declared side of the same rule: the copy's parent is a link, and
    another search root reaches the real parent, below which it has a live name."""

    def only(manifest):
        manifest["import_layers"]["search_roots"] = ["src/", "src/prod/"]

    root = _project(tmp_path, path="src/linked/child_env", edit=only)
    (root / "src" / "prod").mkdir(parents=True, exist_ok=True)
    os.symlink("prod", str(root / "src" / "linked"))
    manifest = json.loads((root / "config/project.json").read_text("utf-8"))
    copy = cc.inspect(str(root), manifest)
    assert len(copy.refusals) == 1 and "live helper" in copy.refusals[0], copy
    assert copy.name is None and cc.derived_names(copy) == ()
    assert cc.main([], root=root) == ExitCode.CONFIG
    assert list((root / "src" / "prod").iterdir()) == []


@pytest.mark.parametrize("first", [True, False], ids=["read first", "read last"])
@pytest.mark.parametrize(
    "extra", [e for _, e in _SPELLED], ids=[i for i, _ in _SPELLED]
)
def test_t5c_a_root_above_the_copy_in_any_spelling_gives_it_no_live_name(extra, first):
    roots = [extra, "src/"] if first else ["src/", extra]
    refused = cc.shape_refusals("src/prod/child_env", roots, ".")
    assert len(refused) == 1, refused
    assert "live helper" in refused[0] and extra in refused[0], refused


@pytest.mark.parametrize(
    "extra", [e for _, e in _SPELLED], ids=[i for i, _ in _SPELLED]
)
def test_t5c_the_import_name_is_the_same_in_any_spelling_of_its_root(extra):
    assert cc.shape_refusals(_PATH, ["src/", extra], ".") == []
    assert cc.import_name(_PATH, ["src/", extra]) == "kce"
    assert cc.import_name(_PATH, [extra, "src/"]) == "kce"


def _alias(target):
    def add(manifest):
        manifest["import_layers"]["search_roots"].append("alias/")

    def link(root):
        os.symlink(target, str(root / "alias"))

    return add, link


def _out_and_back(inside):
    def add(manifest):
        manifest["import_layers"]["search_roots"].append("../proj/" + inside + "/")

    return add, lambda root: None


_BY_LOCATION = [
    ("a link to the helpers folder", _PATH, _alias(_PATH + "/scripts"), "holds"),
    ("a link to the copy", _PATH, _alias(_PATH), "holds the search root"),
    (
        "a link above a live-named copy",
        "src/prod/child_env",
        _alias("src/prod"),
        "live",
    ),
    (
        "out and back to the helpers folder",
        _PATH,
        _out_and_back(_PATH + "/scripts"),
        "plain relative",
    ),
    (
        "out and back above a live-named copy",
        "src/prod/scripts",
        _out_and_back("src/prod"),
        "plain relative",
    ),
]


@pytest.mark.parametrize(
    "path,how,said",
    [(p, h, w) for _, p, h, w in _BY_LOCATION],
    ids=[i for i, *_ in _BY_LOCATION],
)
def test_t5c_a_search_root_is_judged_by_where_it_leads(
    tmp_path, capsys, path, how, said
):
    add, link = how
    root = _project(tmp_path, path=path, edit=add)
    link(root)
    manifest = json.loads((root / "config/project.json").read_text("utf-8"))
    copy = cc.inspect(str(root), manifest)
    assert copy.refusals and said in " ".join(copy.refusals), copy
    assert copy.name is None and cc.derived_names(copy) == ()
    capsys.readouterr()
    assert cc.main([], root=root) == ExitCode.CONFIG
    assert said in capsys.readouterr().err
    assert not (root / "src" / "prod").exists()


@pytest.mark.parametrize("target", ["src/other", "tests"])
def test_t5c_a_linked_search_root_that_leads_elsewhere_is_still_accepted(
    tmp_path, target
):
    add, link = _alias(target)
    root = _project(tmp_path, edit=add)
    link(root)
    manifest = json.loads((root / "config/project.json").read_text("utf-8"))
    assert cc.inspect(str(root), manifest).refusals == []
    assert cc.main([], root=root) == ExitCode.OK
    assert cc.main(["--check"], root=root) == ExitCode.OK


def _found(name, directory):
    """Every place Python's own path finder gives *name* through *directory*:
    a module's file, and a package's folders."""
    where = [directory]
    spec = None
    for depth in range(1, name.count(".") + 2):
        spec = importlib.machinery.PathFinder.find_spec(
            ".".join(name.split(".")[:depth]), where
        )
        if spec is None:
            return []
        where = list(spec.submodule_search_locations or [])
    return where + ([spec.origin] if spec.origin else [])


_GRID_PATHS = [
    _PATH,
    "src/prod/child_env",
    "src/prod/scripts",
    "src/config_loader",
    "src/scripts",
    "src/scripts/module_identity",
]


def _grid(path):
    """(label, search root entry, link target or None) for each extra root."""
    parent, _, last = path.rpartition("/")
    up = parent.rpartition("/")[2]
    return [
        ("no extra root", None, None),
        ("the parent", parent + "/", None),
        ("the parent, dot first", "./" + parent + "/", None),
        ("the parent, dot last", parent + "/./", None),
        ("the parent, doubled slash", parent + "//", None),
        ("the parent, up and back", parent + "/../" + up + "/", None),
        ("the parent, out and back", "../proj/" + parent + "/", None),
        ("the parent, linked", "alias/", parent),
        ("the helpers folder", path + "/scripts/", None),
        ("the helpers folder, dot first", "./" + path + "/scripts/", None),
        ("the helpers folder, out and back", "../proj/" + path + "/scripts/", None),
        ("the helpers folder, linked", "alias/", path + "/scripts"),
        ("the copy", path + "/", None),
        ("the copy, by its own name", parent + "/./" + last + "/", None),
        ("the copy, linked", "alias/", path),
        ("a folder beside it", "src/other/", None),
        ("a folder beside it, linked", "alias/", "src/other"),
        ("the parent, up from a link beside the copy", "alias/../", parent + "/beside"),
        (
            "the helpers folder, up from a link and back",
            "alias/../scripts/",
            path + "/scripts",
        ),
        ("the parent, by its full path", "{root}/" + parent + "/", None),
        ("the helpers folder, by its full path", "{root}/" + path + "/scripts/", None),
    ]


def test_t5c_no_accepted_declaration_lets_python_find_the_copy_under_a_live_name(
    tmp_path, capsys
):
    """The closure the examples above are instances of, asked of Python's own
    path finder: over declared directories, spellings of an extra search root,
    links and both read orders, a declaration is either refused or, once
    written, no live name resolves through any search root to a place at or
    inside the copy."""
    accepted, refused, leaks = [], [], []
    layouts = [
        (path, label, entry, target, first)
        for path in _GRID_PATHS
        for label, entry, target in _grid(path)
        for first in (True, False)
    ]
    for number, (path, label, entry, target, first) in enumerate(layouts):
        roots = (
            ["src/"] if entry is None else [entry, "src/"] if first else ["src/", entry]
        )

        def only(manifest, roots=roots):
            manifest["import_layers"]["search_roots"] = roots

        case = tmp_path / str(number)
        case.mkdir()
        root = _project(case, path=path, edit=only)
        if target is not None:
            if target.endswith("/beside"):
                (root / target).mkdir(parents=True)
            os.symlink(target, str(root / "alias"))
        if entry is not None and "{root}" in entry:
            here = os.path.realpath(str(root))
            roots = [r.replace("{root}", here) for r in roots]
            manifest = json.loads((root / "config/project.json").read_text("utf-8"))
            manifest["import_layers"]["search_roots"] = roots
            (root / "config/project.json").write_text(json.dumps(manifest), "utf-8")
        manifest = json.loads((root / "config/project.json").read_text("utf-8"))
        if cc.inspect(str(root), manifest).refusals:
            refused.append((path, label))
            continue
        assert cc.main([], root=root) == ExitCode.OK, (path, label)
        accepted.append((path, label))
        real = os.path.realpath(str(root / path))
        importlib.invalidate_caches()
        for through in roots:
            for name in _RESERVED:
                for place in _found(name, os.path.join(str(root), through)):
                    there = os.path.realpath(place)
                    if there == real or there.startswith(real + os.sep):
                        leaks.append((path, label, through, name))
    assert leaks == []
    assert len(layouts) == len(_GRID_PATHS) * len(_grid(_PATH)) * 2
    for label in (
        "no extra root",
        "the parent",
        "a folder beside it",
        "the parent, linked",
    ):
        assert (_PATH, label) in accepted, label
    for label in (
        "the helpers folder, linked",
        "the copy",
        "the helpers folder",
        "the helpers folder, up from a link and back",
        "the helpers folder, by its full path",
        "the parent, up and back",
    ):
        assert (_PATH, label) in refused, label
    assert (
        "src/prod/child_env",
        "the parent, up from a link beside the copy",
    ) in refused
    assert ("src/prod/child_env", "the parent, by its full path") in refused
    assert ("src/prod/child_env", "the parent, dot first") in refused
    assert ("src/config_loader", "no extra root") in refused
    assert ("src/scripts", "no extra root") in refused


def test_t5_a_path_that_is_not_a_string_is_refused(tmp_path, capsys):
    root = _project(tmp_path, path=5)
    assert cc.main(["--check"], root=root) == ExitCode.CONFIG
    assert "packaged_child_env" in capsys.readouterr().err


def test_t5_the_name_is_derived_from_the_longest_search_root(tmp_path):
    roots = ["", "src/", "src/prod/", "tests/"]
    assert cc.import_name("src/prod/kce", roots) == "kce"
    assert cc.import_name("src/other/kce", roots) == "other.kce"
    assert cc.import_name("lib/kce", roots) == "lib.kce"
    assert cc.import_name("lib/kce", ["src/"]) is None


def test_t5_an_excluded_tree_cannot_cover_the_copy(tmp_path):
    import changed_cache

    root = _written(tmp_path)
    git = shutil.which("git")
    assert git is not None
    env = child_env.build_child_env()
    for argv in (["init", "-q"], ["add", "-A"]):
        subprocess.run([git, *argv], cwd=str(root), env=env, check=True)

    def with_tree(manifest):
        manifest["structure"]["excluded_trees"] = {_PATH: "planted"}

    manifest = json.loads((root / "config/project.json").read_text("utf-8"))
    with_tree(manifest)
    _put(root, manifest)
    left, refused = changed_cache.left_out_trees(str(root))
    assert _PATH not in " ".join(str(v) for v in left)
    assert _PATH in [pair[0] for pair in refused]


# --- the copy as src/ code -------------------------------------------------------------


def test_t9_the_copy_passes_ruff_and_mypy_as_a_file_under_src(tmp_path):
    root = _written(tmp_path)
    shutil.copyfile(_ROOT / "pyproject.toml", root / "pyproject.toml")
    env = child_env.build_child_env(
        extra={"MYPY_CACHE_DIR": str(tmp_path / "mypy-cache")}
    )
    runs = {
        "ruff check": [sys.executable, "-m", "ruff", "check", "--no-cache", "src"],
        "ruff format": [
            sys.executable,
            "-m",
            "ruff",
            "format",
            "--no-cache",
            "--check",
            "src",
        ],
        "mypy": [sys.executable, "-m", "mypy", "src/prod/kce"],
    }
    for label, argv in runs.items():
        proc = subprocess.run(
            argv,
            cwd=str(root),
            env=env,
            capture_output=True,
            text=True,
            timeout=300,
            check=False,
        )
        assert proc.returncode == 0, "%s:\n%s%s" % (label, proc.stdout, proc.stderr)


# --- the frozen file ships -------------------------------------------------------------

_PACKAGE_DATA = '[tool.setuptools.package-data]\n"*" = ["config/project.json"]\n'


@pytest.mark.parametrize(
    "name",
    [
        "pyproject.toml",
        pytest.param(
            "pyproject.toml.jinja",
            marks=pytest.mark.skipif(
                not (_ROOT / "copier.yml").is_file(),
                reason="not a copier template — a generated project has no pyproject.toml.jinja",
            ),
        ),
    ],
)
def test_t8_pyproject_ships_the_frozen_file_with_the_package(name):
    """setuptools is not a declared test dependency, so the real build is left to
    the adopting project's non-editable install; a build that leaves the file out
    is a copy that refuses every child (T7), so the line is held here."""
    text = (_ROOT / name).read_text(encoding="utf-8")
    assert _PACKAGE_DATA in text


@pytest.mark.parametrize("regular_package", [False, True])
@pytest.mark.parametrize("prefix", ["prod", "prod/kce"])
def test_module_beside_copy_prefix_is_refused(tmp_path, regular_package, prefix):
    root = _project(tmp_path)
    folder = root / "src" / prefix
    folder.mkdir(parents=True, exist_ok=True)
    if regular_package:
        (folder / "__init__.py").write_text("")
    folder.with_suffix(".py").write_text("value = 1\n")
    assert cc.shape_refusals(_PATH, ["src"], str(root))


@pytest.mark.parametrize("folder", ["", "config", "scripts"])
@pytest.mark.parametrize("check", [False, True])
def test_unreadable_copy_listing_is_a_refusal(
    tmp_path, monkeypatch, capsys, folder, check
):
    root = _written(tmp_path)
    blocked = root / _PATH / folder
    before = {
        path: (path.read_bytes(), path.stat().st_mtime_ns)
        for path in (root / _PATH).rglob("*")
        if path.is_file()
    }
    listing = cc._listing

    def unreadable(directory):
        if directory == str(blocked):
            raise PermissionError("listing refused")
        return listing(directory)

    monkeypatch.setattr(cc, "_listing", unreadable)
    for _ in range(2):
        assert cc.main(["--check"] if check else [], root=root) == (
            ExitCode.FAILED if check else ExitCode.USAGE
        )
        error = capsys.readouterr().err
        assert str(blocked) + " cannot be listed" in error
        if not check:
            assert "a folder of the copy is unreadable" in error
            assert "make the named folder readable" in error
            assert "entries it did not write" not in error
            assert "move or remove" not in error
    assert {
        path: (path.read_bytes(), path.stat().st_mtime_ns)
        for path in (root / _PATH).rglob("*")
        if path.is_file()
    } == before
