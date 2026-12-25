"""
title: Integration — keel's writers replace a file through the one atomic writer
kind: tests
layer: n/a
summary: Walks every Python file outside tests/ that tests/source_tree.py lists and fails one that calls os.replace or os.rename itself, imports either name from os, or calls replace or rename on a literal Path(...), unless _OWN_COPY names the file with the number of its calls and the reason it keeps them. scripts/atomic_write.py is the one shared writer; a second copy is where a fixed temporary name two runs share comes back. An entry whose file is gone, whose count is stale or whose reason is blank is red, and so is a tree with no judged file. A rename through another alias or a variable holding a Path is outside this check. Template only: a generated project's own writers are its owner's, and it skips there. The concurrent case drives the writers of the gate records, which once shared a fixed `<path>.tmp`. The mode case pins the three records that are private to their user at 0600.
"""

import ast
import concurrent.futures
import importlib
import json
import os
import stat
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT))
sys.path.insert(0, str(_ROOT / "tests"))
sys.path.insert(0, str(_ROOT / "scripts"))

import source_tree as st  # noqa: E402

pytestmark = pytest.mark.integration

_TEMPLATE_ONLY = pytest.mark.skipif(
    not (_ROOT / "copier.yml").is_file(),
    reason="not a copier template — this is a generated project",
)
_MOVES = frozenset({"rename", "renames", "replace"})
# {file: (calls it may hold, why it keeps them)}.
_OWN_COPY = {
    "scripts/apply_refactor.py": (
        1,
        "its recovery finds the temporary files a killed run left by the prefix "
        "its journal records, so it names them itself",
    ),
    "scripts/atomic_write.py": (1, "the shared writer itself"),
    "scripts/jobs/keep_edited_retired.py": (
        1,
        "moves a kept file to its new name; it writes no contents",
    ),
}
_FIX = (
    "write it through scripts/atomic_write.py write_if_changed or write_atomic, "
    "or give the file a row with a reason in _OWN_COPY of "
    "tests/integration/test_atomic_write_gate.py"
)


def _moves(tree):
    """The lines of *tree* that rename a file, or import a function that does."""
    os_names = {
        alias.asname or alias.name
        for node in ast.walk(tree)
        if isinstance(node, ast.Import)
        for alias in node.names
        if alias.name == "os"
    }
    lines = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module == "os":
            lines.extend(node.lineno for alias in node.names if alias.name in _MOVES)
        if not isinstance(node, ast.Attribute) or node.attr not in _MOVES:
            continue
        base = node.value
        if isinstance(base, ast.Name) and base.id in os_names:
            lines.append(node.lineno)
        elif isinstance(base, ast.Call):
            called = base.func
            name = called.attr if isinstance(called, ast.Attribute) else None
            if isinstance(called, ast.Name):
                name = called.id
            if name == "Path":
                lines.append(node.lineno)
    return sorted(lines)


def _findings(root, own_copy):
    judged = [p for p in st.python_files(root) if not p.startswith("tests/")]
    if not judged:
        raise st.SourceTreeError("%s: no Python file to judge -- zero items" % root)
    found = []
    for path in judged:
        lines = _moves(st.parse(root, path))
        allowed, _reason = own_copy.get(path, (0, ""))
        if allowed == 0:
            found.extend("%s:%d: renames a file — %s" % (path, n, _FIX) for n in lines)
        elif len(lines) != allowed:
            found.append(
                "%s: _OWN_COPY allows %d call(s) and it holds %d — %s"
                % (path, allowed, len(lines), _FIX)
            )
    found.extend(
        "%s: _OWN_COPY names it and no judged file has that path" % path
        for path in sorted(set(own_copy) - set(judged))
    )
    found.extend(
        "%s: its _OWN_COPY reason is blank" % path
        for path, (_calls, reason) in sorted(own_copy.items())
        if st.blank(reason)
    )
    return found


@_TEMPLATE_ONLY
def test_no_writer_in_the_template_replaces_a_file_by_hand():
    found = _findings(_ROOT, _OWN_COPY)
    assert not found, "\n".join(found)


@pytest.mark.parametrize(
    "text",
    [
        "import os\nos.replace(a, b)\n",
        "import os as o\no.rename(a, b)\n",
        "import os\nmove = os.replace\n",
        "from os import replace\n",
        "from pathlib import Path\nPath(a).replace(b)\n",
        "import pathlib\npathlib.Path(a).rename(b)\n",
    ],
)
def test_a_new_hand_written_replacement_is_a_finding(tmp_path, text):
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "new.py").write_text(text, encoding="utf-8")
    found = _findings(tmp_path, {})
    assert len(found) == 1 and "scripts/new.py:" in found[0], found
    assert _findings(tmp_path, {"scripts/new.py": (1, "a test")}) == []


def test_a_stale_entry_is_a_finding_and_a_string_replace_is_not(tmp_path):
    (tmp_path / "scripts").mkdir()
    (tmp_path / "scripts" / "new.py").write_text(
        "import os\nx = 'os'.replace('a', 'b')\n", encoding="utf-8"
    )
    assert _findings(tmp_path, {}) == []
    stale = _findings(
        tmp_path, {"scripts/new.py": (1, "was one"), "scripts/gone.py": (1, " ")}
    )
    assert len(stale) == 3, stale


def _case_evidence(root):
    module = importlib.import_module("gate_evidence")
    return lambda text: module.write_record(str(root), "out/x.json", text)


def _case_evals(root):
    module = importlib.import_module("run_evals")
    return lambda text: module._write(str(root), "out/x.json", text)


def _case_trace(root):
    module = importlib.import_module("trace_requirements")
    return lambda text: module._write(str(root), "out/x.json", text)


@pytest.mark.parametrize("case", [_case_evidence, _case_evals, _case_trace])
def test_two_runs_that_write_one_file_do_not_share_a_temporary(tmp_path, case):
    """Each run once wrote through `<path>.tmp`, so one renamed the file the
    other was still writing: a FileNotFoundError, or half of one run's text
    published under the other's rename."""
    write = case(tmp_path)
    texts = [letter * 20000 for letter in "abcd"]
    with concurrent.futures.ThreadPoolExecutor(len(texts)) as pool:
        for done in [pool.submit(write, t) for t in texts * 50]:
            done.result()
    assert (tmp_path / "out" / "x.json").read_text(encoding="utf-8") in texts
    assert [p.name for p in (tmp_path / "out").iterdir()] == ["x.json"]


def _private_scan(path):
    module = importlib.import_module("scan_secrets")
    assert module.write_if_changed(str(path), b'{"new": 1}')


def _private_launch(path):
    importlib.import_module("launch")._write_whole(str(path), '{"new": 1}')


def _private_checkpoint(path):
    module = importlib.import_module("runtimes")
    module.FileCheckpointer(str(path.parent)).save(path.stem, {"new": 1})


@pytest.mark.parametrize("there", [False, True])
@pytest.mark.parametrize("write", [_private_scan, _private_launch, _private_checkpoint])
def test_a_record_private_to_its_user_stays_private(tmp_path, write, there):
    """These wrote through mkstemp or O_CREAT 0600. The shared writer keeps the
    mode of the file it replaces and takes the umask for a new one, so each says
    0600 itself."""
    target = tmp_path / "record.json"
    if there:
        target.write_text("{}", encoding="utf-8")
        target.chmod(0o664)
    before = os.umask(0o002)
    try:
        write(target)
    finally:
        os.umask(before)
    assert json.loads(target.read_text(encoding="utf-8")) == {"new": 1}
    assert stat.S_IMODE(target.stat().st_mode) == 0o600
