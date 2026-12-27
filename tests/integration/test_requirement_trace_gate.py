"""
title: Integration — every requirement is named by a test, and pytest agrees which
kind: tests
layer: n/a
summary: Fails a requirement that no test names and config/project.json `traceability.gaps` does not excuse. It also asks pytest which tests carry which requirement id, and fails when that differs from what the source reader found.

The second check sees markers the reader cannot, such as an alias or a conftest
`collect_ignore`, which `make trace` cannot report. Zero requirements passes only with a
`traceability.no_requirements` reason. The planted faults are in
test_requirement_traceability.py, which stays in the template.
"""

import ast
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

try:
    import tomllib
except ModuleNotFoundError:  # before 3.11; pytest itself depends on tomli there
    import tomli as tomllib

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "tests"))
sys.path.insert(0, str(_ROOT / "scripts"))

import check_structure as cs  # noqa: E402
import pytest_markers  # noqa: E402
import traceability as tr  # noqa: E402

import hermetic_git  # noqa: E402
import source_tree  # noqa: E402

pytestmark = pytest.mark.integration

_CLI = "trace_requirements.py"


def _manifest(root):
    return json.loads((Path(root) / tr.MANIFEST).read_text(encoding="utf-8"))


def _policy(root):
    return tr.load_policy(_manifest(root))


@pytest.fixture(scope="module")
def rule(request):
    return pytest_markers.full_rule(request.config)


def _test_files(root, tests_root):
    """Every `*.py` under *tests_root* of the checkout *root*, sorted."""
    return source_tree.glob_outside_left_out(root, root / tests_root, "**/*.py")


def test_every_requirement_is_covered_or_a_documented_gap(rule):
    policy = _policy(_ROOT)
    catalogue, judgement = tr.trace_tree(str(_ROOT), policy, rule)
    assert judgement.findings == [], "\n".join(
        "%(kind)s: %(id)s (%(where)s)" % f for f in judgement.findings
    )
    assert judgement.result == "pass"
    if policy.no_requirements is None:
        # A pass over zero requirements would be a pass over nothing.
        assert judgement.units, "no requirement was judged"
        assert judgement.state == "traced"
        assert sorted(u.id for u in judgement.units) == sorted(catalogue.units())
        assert all(u.verdict in ("covered", "gap") for u in judgement.units)
        assert sum(judgement.counts.values()) == len(judgement.units)
    else:
        assert judgement.state == "no-requirements" and not judgement.units


_PROBE = "trace_probe"
_PROBE_SOURCE = """\
import json

_named = {}
_collected = 0


def name(item):
    ids = [str(a) for m in item.iter_markers(name=%(marker)s) for a in m.args]
    if ids:
        _named.setdefault(item.nodeid.split("[")[0], set()).update(ids)


def pytest_collection_finish(session):
    global _collected
    _collected = len(session.items)
    if session.config.option.collectonly:
        for item in session.items:
            name(item)


def pytest_runtest_makereport(item, call):
    # A passing sample body reaches call; unittest skips raise SkipTest here,
    # while pytest skips and xfail(run=False) stop before call.
    if call.when == "call" and call.excinfo is None:
        name(item)


def pytest_sessionfinish(session):
    with open(%(out)s, "w", encoding="utf-8") as fh:
        json.dump(
            {"collected": _collected,
             "named": {test: sorted(ids) for test, ids in _named.items()}},
            fh,
        )
"""


def _import_path():
    """The session's own import path with each entry made absolute against
    the project root, where `make` starts pytest, then the directory this
    suite's helper modules load from, which pytest adds for the project's
    tree through its conftest and a scratch copy has no conftest to add."""
    entries = [e for e in os.environ.get("PYTHONPATH", "").split(os.pathsep) if e]
    paths = [e if os.path.isabs(e) else str(_ROOT / e) for e in entries]
    helpers = str(_ROOT / "tests")
    return paths + [helpers] if helpers not in paths else paths


def named_by_pytest(root, base, *, execute=False):
    """Collect a tree, or execute a synthetic sample and record its call phase.

    Live-tree comparisons collect only; samples execute passing bodies so
    skips are observed by pytest rather than inferred from marker attributes.
    Parametrized cases fold into their test.
    """
    policy = _policy(root)
    plugins = base / "probe"
    plugins.mkdir()
    out = plugins / "named.json"
    (plugins / (_PROBE + ".py")).write_text(
        _PROBE_SOURCE % {"marker": repr(policy.marker), "out": repr(str(out))},
        encoding="utf-8",
    )
    env = hermetic_git.git_env(plugins)
    env["PYTHONDONTWRITEBYTECODE"] = "1"
    env["PYTHONPATH"] = os.pathsep.join([str(plugins)] + _import_path())
    ran = subprocess.run(
        [sys.executable, "-m", "pytest", "-q"]
        + ([] if execute else ["--collect-only"])
        + ["-p", "no:cacheprovider", "-p", _PROBE],
        cwd=str(root),
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        universal_newlines=True,
    )
    # A tree with no test left is still a collection pytest finished.
    finished = (pytest.ExitCode.OK, pytest.ExitCode.NO_TESTS_COLLECTED)
    assert ran.returncode in finished, ran.stdout
    found = json.loads(out.read_text(encoding="utf-8"))
    return found["collected"], found["named"]


def named_by_collection_reader(root, rule):
    """Read marker placement including skips, for the live collection oracle."""
    named: dict[str, set[str]] = {}
    policy = _policy(root)
    for path in _test_files(root, policy.tests_root):
        rel = path.relative_to(root).as_posix()
        if not pytest_markers.file_collected(rel, rule.files):
            continue
        tree = ast.parse(path.read_text(encoding="utf-8"))
        applies = pytest_markers.marked_tests(tree, policy.marker, rule)
        for node in ast.walk(tree):
            if isinstance(node, ast.Call) and id(node) in applies:
                ids, _ = pytest_markers.marker_ids(node)
                for test in applies[id(node)]:
                    named.setdefault(rel + "::" + test, set()).update(ids)
    return {test: sorted(ids) for test, ids in named.items()}


def test_the_reader_and_pytest_agree_on_which_test_names_which_id(tmp_path, rule):
    """The reader judges by name and imports nothing, so what pytest really
    collects is the oracle for its collection mapping, including skipped tests."""
    collected, theirs = named_by_pytest(_ROOT, tmp_path)
    assert collected, "pytest collected nothing"
    ours = named_by_collection_reader(_ROOT, rule)
    if _policy(_ROOT).no_requirements is None:
        assert ours, "the reader found no test naming a requirement"
    assert ours == theirs


def test_the_marker_is_registered_and_the_gate_is_a_verify_goal():
    policy = _policy(_ROOT)
    inis = [
        p for p in ("pyproject.toml", "pyproject.toml.jinja") if (_ROOT / p).is_file()
    ]
    assert "pyproject.toml" in inis
    for name in inis:
        # The template's ini holds its placeholders inside strings and
        # comments only, so it is the same TOML before and after rendering.
        ini = tomllib.loads((_ROOT / name).read_text(encoding="utf-8"))
        rows = ini["tool"]["pytest"]["ini_options"]["markers"]
        registered = [row.split(":", 1)[0].split("(", 1)[0].strip() for row in rows]
        assert policy.marker in registered, "%s registers %s, not `%s`" % (
            name,
            registered,
            policy.marker,
        )
    rules = cs._make_rules((_ROOT / "Makefile").read_text(encoding="utf-8"))
    unresolved = []
    reached = cs._scripts_reachable_from(rules, "verify", unresolved)
    assert "scripts/%s" % _CLI in reached, sorted(reached)
    assert not unresolved, unresolved
    assert (_ROOT / policy.matrix_schema).is_file()
    assert tr.read_bounds(json.loads((_ROOT / policy.matrix_schema).read_text("utf-8")))
