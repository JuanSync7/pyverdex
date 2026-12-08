"""
title: Integration — every file and link under the playbook copies directory is recorded or the folder's own
kind: tests
summary: The playbook inventory holds the copies directory to one rule whatever a name or suffix is - an entry is recorded in the lock, is the lock, is one of the folder's label files, or is a finding that names it - and refuses a recorded path under a folder the check_X's walk leaves out. The real tree is clean and inspected, a planted stray of each kind on tmp_path is named, and a clean tree with one recorded copy is the control.
"""

import hashlib
import json
import os
import sys
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))

import playbook_copies as pc  # noqa: E402
import playbook_lock as pl  # noqa: E402

_LOCK = "playbooks/playbooks.lock.json"
_BODY = b"# rules\n"
_RECORDED = "playbooks/demo/rules.md"


def _lock_text(*paths):
    digest = hashlib.sha256(_BODY).hexdigest()
    return json.dumps(
        {
            "schema": pl.LOCK_SCHEMA,
            "playbooks": {
                "demo": {"digest": "d" * 64, "files": dict.fromkeys(paths, digest)}
            },
        }
    )


def _tree(root, recorded=(_RECORDED,), lock=None):
    """A copies folder with its label files, the lock and one recorded copy."""
    folder = root / "playbooks"
    folder.mkdir()
    (folder / "README.md").write_text("# Playbooks\n", encoding="utf-8")
    (folder / "AGENT.md").write_text("# Rules\n", encoding="utf-8")
    (folder / "CLAUDE.md").symlink_to("AGENT.md")
    for path in recorded:
        target = root / path
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(_BODY)
    (root / _LOCK).write_text(
        _lock_text(*recorded) if lock is None else lock, encoding="utf-8"
    )
    return root


def _inventory(root):
    return pc.inventory(root=root, copies_dir="playbooks", lock_path=_LOCK)


def _plain(root, name):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(b"x = 1\n")


def _fifo(root, name):
    os.mkfifo(str(root / name))


def _link(root, name):
    (root / name).symlink_to("demo")


_STRAYS = {
    "playbooks/runner": lambda r: _plain(r, "playbooks/runner"),
    "playbooks/runner.pyw": lambda r: _plain(r, "playbooks/runner.pyw"),
    "playbooks/notes.txt": lambda r: _plain(r, "playbooks/notes.txt"),
    "playbooks/stray.py": lambda r: _plain(r, "playbooks/stray.py"),
    "playbooks/other-link": lambda r: _link(r, "playbooks/other-link"),
    "playbooks/pipe": lambda r: _fifo(r, "playbooks/pipe"),
    "playbooks/build/stray.py": lambda r: _plain(r, "playbooks/build/stray.py"),
    "playbooks/demo/dist/stray.py": lambda r: _plain(r, "playbooks/demo/dist/stray.py"),
    "playbooks/demo/.venv/x.py": lambda r: _plain(r, "playbooks/demo/.venv/x.py"),
}


def _named(result, name):
    return [p for p in result.problems if repr(name) in p]


def test_the_real_tree_has_no_finding_and_inspects_its_entries():
    copies_dir, lock, _pins = pl.configured(str(_ROOT))
    result = pc.inventory(root=_ROOT, copies_dir=copies_dir, lock_path=lock)
    assert result.problems == ()
    assert result.inspected >= 1, "the inventory passed over zero entries"


def test_a_clean_tree_with_one_recorded_copy_has_no_finding(tmp_path):
    result = _inventory(_tree(tmp_path))
    assert result.problems == ()
    assert result.inspected >= 5


@pytest.mark.parametrize("name", sorted(_STRAYS))
def test_a_stray_entry_is_a_finding_that_names_it(tmp_path, name):
    root = _tree(tmp_path)
    _STRAYS[name](root)
    assert _named(_inventory(root), name), "no finding names %s" % name


@pytest.mark.parametrize("name", ["build", "dist", ".venv", "node_modules"])
def test_a_recorded_path_under_a_folder_the_walks_leave_out_is_a_finding(
    tmp_path, name
):
    path = "playbooks/demo/%s/run.py" % name
    result = _inventory(_tree(tmp_path, recorded=(_RECORDED, path)))
    assert _named(result, path), "no finding names %s" % path


def test_an_unreadable_lock_is_a_finding(tmp_path):
    result = _inventory(_tree(tmp_path, lock="{not json"))
    assert result.problems and any(_LOCK in p for p in result.problems)


def test_a_project_with_no_lock_is_green(tmp_path):
    root = _tree(tmp_path, recorded=())
    (root / _LOCK).unlink()
    assert _inventory(root).problems == ()


def test_a_label_file_that_is_not_a_regular_file_is_a_finding(tmp_path):
    root = _tree(tmp_path)
    (root / "playbooks" / "README.md").unlink()
    _fifo(root, "playbooks/README.md")
    assert _named(_inventory(root), "playbooks/README.md")
