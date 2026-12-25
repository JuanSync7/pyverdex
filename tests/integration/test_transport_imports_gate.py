"""
title: Integration — transport imports preserve bare module resolution
kind: tests
layer: n/a
summary: Importing transport entries and showcase jobs leaves sys.path unchanged; source and transport top-level names cannot collide without a live, reasoned declaration.
"""

import runpy
import shutil
import subprocess
import sys
import types
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
pytestmark = pytest.mark.integration


@pytest.mark.parametrize(
    "entry",
    [
        "api/grpc/server.py",
        "api/rest_fastapi/app.py",
        "api/rest_fastapi/serve.py",
        "api/rest_fastapi/showcase_api.py",
        "api/rest_fastapi/export_openapi.py",
        "scripts/jobs/build_llms_txt.py",
        "scripts/jobs/export_showcase_static.py",
    ],
)
def test_import_does_not_change_search_path(entry, tmp_path):
    if not (_ROOT / entry).is_file():
        pytest.skip("entry not shipped")
    from scripts import config_loader
    from scripts.child_env import build_child_env

    code = """
import os, runpy, sys, types
sys.path[:] = [p for p in sys.path if not p or p.startswith(sys.base_prefix + os.sep) or p.startswith(sys.prefix + os.sep)]
sys.modules['grpc'] = types.SimpleNamespace()
sys.modules['thing_pb2'] = types.SimpleNamespace()
sys.modules['thing_pb2_grpc'] = types.SimpleNamespace(ThingServiceServicer=object)
before = sys.path.copy()
runpy.run_path(sys.argv[1], run_name='keel_import_probe')
assert sys.path == before, (before, sys.path)
"""
    child_env = build_child_env()
    child_env.pop("PYTHONPATH", None)
    timeout = config_loader.resolve(
        config_loader.read(str(_ROOT)),
        config_loader.rows(("tests", "child_timeout_seconds")),
        config_loader.CONFIG_FILE,
    )[("tests", "child_timeout_seconds")]
    result = subprocess.run(
        [sys.executable, "-B", "-c", code, str(_ROOT / entry)],
        cwd=tmp_path,
        env=child_env,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    assert result.returncode == 0, result.stderr


def name_collisions(root):
    """Return undeclared source/transport names; refuse an empty scan or stale waiver."""
    import config_loader

    import source_tree

    values = config_loader.resolve(
        config_loader.read(str(root)),
        config_loader.rows(("transports", "available"), ("import_layers",)),
        config_loader.CONFIG_FILE,
        environ={},
    )
    transports = values[("transports", "available")]
    policy = values[("import_layers",)]
    # An undeclared block and an empty one both mean no collision is excused.
    declared = policy.get("bare_name_collisions", {})
    if not isinstance(declared, dict) or not all(
        isinstance(k, str) and isinstance(v, str) and v.strip()
        for k, v in declared.items()
    ):
        raise ValueError("import_layers.bare_name_collisions needs nonblank reasons")
    if not isinstance(transports, dict) or not all(
        isinstance(p, str)
        and p
        and not Path(p).is_absolute()
        and ".." not in Path(p).parts
        for p in transports.values()
    ):
        raise ValueError("transports.available needs confined directory paths")
    directories = ["src"] + sorted(set(transports.values()))
    scanned = 0
    names = {}
    for directory in directories:
        base = root / directory
        if not base.is_dir():
            continue
        scanned += 1
        found = {}
        for path in source_tree.glob_outside_left_out(root, base, "*"):
            if (
                path.is_file()
                and path.suffix == ".py"
                and path.stem.isidentifier()
                and path.stem != "__init__"
            ):
                found.setdefault(path.stem, set()).add(
                    path.relative_to(root).as_posix()
                )
            elif (
                path.is_dir()
                and path.name.isidentifier()
                and path.name not in source_tree.cs.IGNORE_DIRS
            ):
                found.setdefault(path.name, set()).add(
                    path.relative_to(root).as_posix()
                )
        names[directory] = found
    if not scanned:
        raise ValueError("zero scanned directories")
    pairs = set()
    for directory, found in names.items():
        if directory == "src":
            continue
        for name in set(names.get("src", {})) & set(found):
            for source in names["src"][name]:
                for transport in found[name]:
                    pairs.add("%s | %s" % (source, transport))
    stale = {
        pair
        for pair in set(declared) - pairs
        if all((root / path).exists() for path in pair.split(" | "))
    }
    if stale:
        raise ValueError("stale bare-name declarations: " + ", ".join(sorted(stale)))
    missing = set(transports.values()) - set(names)
    if missing:
        raise ValueError(
            "missing declared transport directories: " + ", ".join(sorted(missing))
        )
    if "src" not in names:
        raise ValueError("missing source directory: src")
    if not transports:
        sys.stdout.write(
            "no declared transports; source/transport comparison is not applicable\n"
        )
    return sorted(pairs - set(declared))


def test_source_and_transport_names_do_not_collide():
    assert name_collisions(_ROOT) == []


def _project(root, declarations=None):
    import json

    (root / "config").mkdir()
    (root / "config/project.json").write_text(
        json.dumps(
            {
                "transports": {"available": {"rest": "api/rest"}},
                "import_layers": {"bare_name_collisions": declarations or {}},
            }
        ),
        encoding="utf-8",
    )


@pytest.mark.parametrize("package", [False, True])
def test_collision_gate_judges_modules_and_namespace_packages(tmp_path, package):
    _project(tmp_path)
    (tmp_path / "src").mkdir()
    transport = tmp_path / "api/rest"
    transport.mkdir(parents=True)
    (tmp_path / "src/widget.py").write_text("")
    if package:
        (transport / "widget").mkdir()
        (transport / "widget/child.py").write_text("")
        expected = "src/widget.py | api/rest/widget"
    else:
        (transport / "widget.py").write_text("")
        expected = "src/widget.py | api/rest/widget.py"
    assert name_collisions(tmp_path) == [expected]


def test_collision_gate_refuses_zero_scanned_directories(tmp_path):
    _project(tmp_path)
    with pytest.raises(ValueError, match="zero scanned"):
        name_collisions(tmp_path)


@pytest.mark.parametrize("present", ["source", "transport", "neither"])
def test_collision_declaration_does_not_apply_to_absent_paths(tmp_path, present):
    pair = "src/app | api/rest/app.py"
    _project(tmp_path, {pair: "public names retained"})
    (tmp_path / "src").mkdir()
    (tmp_path / "api/rest").mkdir(parents=True)
    if present == "source":
        (tmp_path / "src/app").mkdir()
    if present == "transport":
        (tmp_path / "api/rest/app.py").write_text("")
    assert name_collisions(tmp_path) == []


def test_collision_declaration_is_stale_when_existing_paths_do_not_collide(tmp_path):
    pair = "src/widget.py | api/rest/other.py"
    _project(tmp_path, {pair: "public names retained"})
    (tmp_path / "src").mkdir()
    (tmp_path / "api/rest").mkdir(parents=True)
    (tmp_path / "src/widget.py").write_text("")
    (tmp_path / "api/rest/other.py").write_text("")
    with pytest.raises(ValueError, match="stale bare-name declarations"):
        name_collisions(tmp_path)


def test_collision_gate_refuses_a_missing_declared_transport(tmp_path):
    _project(tmp_path)
    (tmp_path / "src").mkdir()
    with pytest.raises(ValueError, match="declared transport.*api/rest"):
        name_collisions(tmp_path)


def test_collision_gate_reports_no_declared_transports(tmp_path, capsys):
    import json

    _project(tmp_path)
    (tmp_path / "src").mkdir()
    manifest = tmp_path / "config/project.json"
    data = json.loads(manifest.read_text())
    data["transports"]["available"] = {}
    manifest.write_text(json.dumps(data))
    assert name_collisions(tmp_path) == []
    assert "no declared transports" in capsys.readouterr().out


@pytest.mark.parametrize("app_dir", [False, True], ids=["rest-cwd", "elsewhere"])
def test_uvicorn_imports_rest_in_a_clean_environment(tmp_path, app_dir):
    from scripts import config_loader
    from scripts.child_env import build_child_env

    code = """
import asyncio, json, os, sys
sys.path[:] = [p for p in sys.path if not p or p == sys.argv[1] or p.startswith(sys.base_prefix + os.sep) or p.startswith(sys.prefix + os.sep)]
from uvicorn import Config
before = sys.path.copy()
config = Config('app:app', workers=2)
config.load()
assert sys.path == before
async def request():
    messages = []
    async def receive():
        return {'type': 'http.request', 'body': b'', 'more_body': False}
    async def send(message):
        messages.append(message)
    scope = {'type': 'http', 'asgi': {'version': '3.0'}, 'http_version': '1.1',
             'method': 'GET', 'scheme': 'http', 'path': '/openapi.json',
             'raw_path': b'/openapi.json', 'query_string': b'', 'headers': []}
    application = sys.modules['app'].app
    async with application.router.lifespan_context(application):
        await config.loaded_app(scope, receive, send)
    assert messages[0]['status'] == 200
    document = json.loads(b''.join(m.get('body', b'') for m in messages))
    assert '/health' in document['paths']
asyncio.run(request())
"""
    rest = _ROOT / "api/rest_fastapi"
    # Match uvicorn's CLI app-dir insertion; never supply the checkout root.
    code = "import sys\nsys.path.insert(0, sys.argv[1])\n" + code
    child_env = build_child_env()
    child_env.pop("PYTHONPATH", None)
    timeout = config_loader.resolve(
        config_loader.read(str(_ROOT)),
        config_loader.rows(("tests", "child_timeout_seconds")),
        config_loader.CONFIG_FILE,
    )[("tests", "child_timeout_seconds")]
    result = subprocess.run(
        [sys.executable, "-B", "-c", code, str(rest) if app_dir else ""],
        cwd=tmp_path if app_dir else rest,
        env=child_env,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("reason", ["", "  ", 3])
def test_collision_gate_refuses_blank_declarations(tmp_path, reason):
    _project(tmp_path, {"src/x.py | api/rest/x.py": reason})
    (tmp_path / "src").mkdir()
    with pytest.raises(ValueError, match="reasons"):
        name_collisions(tmp_path)


def test_scoped_path_rule_restores_on_failure(tmp_path):
    rule = runpy.run_path(str(_ROOT / "scripts/import_paths.py"))
    before = sys.path.copy()
    with pytest.raises(RuntimeError), rule["project_imports"](str(tmp_path)):
        assert str(tmp_path / "src") in sys.path
        raise RuntimeError("import failed")
    assert sys.path == before


@pytest.mark.parametrize("cached", [False, True])
def test_path_loaded_rest_ignores_cached_bare_app(monkeypatch, cached):
    if not (_ROOT / "api/rest_fastapi/app.py").is_file():
        pytest.skip("REST not shipped")
    sentinel = types.ModuleType("app")
    if cached:
        monkeypatch.setitem(sys.modules, "app", sentinel)
    else:
        monkeypatch.delitem(sys.modules, "app", raising=False)
    rule = runpy.run_path(str(_ROOT / "scripts/import_paths.py"))
    module = rule["load_module"](
        str(_ROOT / "api/rest_fastapi/app.py"), "_keel_order_test_app"
    )
    assert "/health" in module.app.openapi()["paths"]
    assert sys.modules.get("app") is (sentinel if cached else None)


@pytest.mark.parametrize(
    "document",
    ["api/rest_fastapi/aad/README.md", "docs/guides/agent-surface.md"],
)
def test_documented_agent_wiring_in_a_path_loaded_scratch_app(tmp_path, document):
    from scripts import config_loader
    from scripts.child_env import build_child_env

    if not (_ROOT / "api/rest_fastapi/aad").is_dir():
        pytest.skip("REST adapter not shipped")
    text = (_ROOT / document).read_text(encoding="utf-8")
    wiring = text.split("```python\n", 1)[1].split("```", 1)[0]
    root = tmp_path / "project"
    rest = root / "api/rest_fastapi"
    rest.mkdir(parents=True)
    for name in ("src", "scripts"):
        (root / name).symlink_to(_ROOT / name, target_is_directory=True)
    (root / "config").mkdir()
    shutil.copyfile(_ROOT / "config/project.json", root / "config/project.json")
    shutil.copyfile(_ROOT / "api/rest_fastapi/schemas.py", rest / "schemas.py")
    (rest / "aad").symlink_to(_ROOT / "api/rest_fastapi/aad", target_is_directory=True)
    setup = """
with _imports["project_imports"](str(_ROOT)):
    from backend.agent_surface import AgentCard, AgentReply
class ExampleSurface:
    def card(self): return AgentCard(slug="example", name="Example")
    def ask(self, question): return AgentReply(answer=question)
    def health(self): return {"status": "ok"}
my_surface = ExampleSurface()
def do_real_work(question): return question
"""
    source = (_ROOT / "api/rest_fastapi/app.py").read_text(encoding="utf-8")
    (rest / "app.py").write_text(source + setup + wiring, encoding="utf-8")
    code = """
import os, runpy, sys
sys.path[:] = [p for p in sys.path if p.startswith(sys.base_prefix + os.sep) or p.startswith(sys.prefix + os.sep)]
before = sys.path.copy()
rule = runpy.run_path(sys.argv[1])
module = rule['load_module'](sys.argv[2], '_keel_documented_wiring')
assert '/ask' in module.app.openapi()['paths']
assert sys.path == before
"""
    child_env = build_child_env()
    child_env.pop("PYTHONPATH", None)
    timeout = config_loader.resolve(
        config_loader.read(str(_ROOT)),
        config_loader.rows(("tests", "child_timeout_seconds")),
        config_loader.CONFIG_FILE,
    )[("tests", "child_timeout_seconds")]
    result = subprocess.run(
        [
            sys.executable,
            "-B",
            "-c",
            code,
            str(root / "scripts/import_paths.py"),
            str(rest / "app.py"),
        ],
        cwd=tmp_path,
        env=child_env,
        capture_output=True,
        text=True,
        timeout=timeout,
    )
    assert result.returncode == 0, result.stderr


@pytest.mark.parametrize("cached", [False, True])
def test_path_loader_restores_a_failed_module_entry(tmp_path, monkeypatch, cached):
    broken = tmp_path / "broken.py"
    broken.write_text('raise RuntimeError("broken dependency")\n', encoding="utf-8")
    name = "_keel_failed_import_test"
    previous = types.ModuleType(name)
    if cached:
        monkeypatch.setitem(sys.modules, name, previous)
    else:
        monkeypatch.delitem(sys.modules, name, raising=False)
    rule = runpy.run_path(str(_ROOT / "scripts/import_paths.py"))
    with pytest.raises(RuntimeError, match="broken dependency"):
        rule["load_module"](str(broken), name)
    assert sys.modules.get(name) is (previous if cached else None)


def test_a_declared_module_does_not_exempt_a_same_named_package(tmp_path):
    pair = "src/widget.py | api/rest/widget.py"
    _project(tmp_path, {pair: "existing public entry"})
    (tmp_path / "src").mkdir()
    (tmp_path / "src/widget.py").write_text("")
    transport = tmp_path / "api/rest"
    transport.mkdir(parents=True)
    (transport / "widget.py").write_text("")
    assert name_collisions(tmp_path) == []
    (transport / "widget").mkdir()
    assert name_collisions(tmp_path) == ["src/widget.py | api/rest/widget"]
