"""
title: Integration — every reader of the playbook lock ends a malformed lock in its own refusal
kind: tests
summary: One invented lock file on tmp_path, damaged in each way a person or a merge can damage it, is handed to the six readers of the lock (the lock reader, the stamp job, the restamp job, the exit-code gate, the import-layers gate and the playbook copy check). Each ends in its own stated refusal, writes nothing and adds no absolute path of its own (it may quote the lock's own text); none ends in another exception type, a hang or an answer of "no copies". A clean tree is the control that makes a refusal mean something.
"""

import hashlib
import json
import os
import signal
import stat
import sys
from contextlib import contextmanager
from pathlib import Path

import pytest

pytestmark = pytest.mark.integration

_ROOT = Path(__file__).resolve().parents[2]
# Inserted last-first so that scripts/ ends up first on the path.
sys.path.insert(0, str(_ROOT / "tests" / "integration"))
sys.path.insert(0, str(_ROOT / "tests"))
sys.path.insert(0, str(_ROOT / "scripts" / "jobs"))
sys.path.insert(0, str(_ROOT / "scripts"))

import playbook_copies as pc  # noqa: E402
import playbook_lock as pl  # noqa: E402
import restamp_docs  # noqa: E402
import stamp_docs  # noqa: E402
import test_exit_gate as exits  # noqa: E402
import test_import_layers_gate as layers  # noqa: E402
from exit_codes import ExitCode  # noqa: E402

_PATH = "playbooks/demo/rules.md"
_LOCK = "playbooks/playbooks.lock.json"
_DIGEST = "d" * 64
_BODY = b"# rules\n"
_DOC = "---\ntitle: T\nkind: doc\nform: reference\nupdated: 2026-01-01\n---\n# T\n"
_PINS = {"demo": {"digest": _DIGEST, "files": ["rules.md"]}}
# A hang is a failure, not a stuck run: the alarm interrupts a blocking open().
_SECONDS = 20
_NOT_UTF8 = object()


class _Hung(AssertionError):
    pass


@contextmanager
def _deadline():
    def fire(_signum, _frame):
        raise _Hung("the entry point did not return within %d s" % _SECONDS)

    old = signal.signal(signal.SIGALRM, fire)
    signal.setitimer(signal.ITIMER_REAL, _SECONDS)
    try:
        yield
    finally:
        signal.setitimer(signal.ITIMER_REAL, 0)
        signal.signal(signal.SIGALRM, old)


def _value(path=_PATH):
    return {
        "schema": pl.LOCK_SCHEMA,
        "playbooks": {
            "demo": {
                "digest": _DIGEST,
                "files": {path: hashlib.sha256(_BODY).hexdigest()},
            }
        },
    }


def _tree(root, text=None, prepare=None):
    """A project whose one recorded copy is honest (real bytes, real hash, a
    matching pin), so that the copy check finds nothing in it and a finding
    elsewhere is the damage's."""
    (root / "config").mkdir()
    (root / "config" / "project.json").write_text(
        json.dumps(
            {
                "import_layers": {"search_roots": [""], "order": [["scripts"]]},
                "playbook_copies": {"pins": _PINS},
            }
        ),
        encoding="utf-8",
    )
    (root / "README.md").write_text(_DOC, encoding="utf-8")
    (root / "scripts").mkdir()
    (root / "scripts" / "main.py").write_text("VALUE = 1\n", encoding="utf-8")
    (root / "playbooks" / "demo").mkdir(parents=True)
    (root / _PATH).write_bytes(_BODY)
    lock = root / _LOCK
    if text is _NOT_UTF8:
        lock.write_bytes(b"\xff\xfe")
    else:
        lock.write_text(
            json.dumps(_value()) if text is None else text, encoding="utf-8"
        )
    if prepare is not None:
        prepare(root)
    return root


def _snapshot(root):
    """Every entry by lstat, a regular file by its bytes; a fifo is never opened."""
    found = {}
    for dirpath, dirnames, filenames in os.walk(str(root)):
        for name in dirnames + filenames:
            full = os.path.join(dirpath, name)
            mode = os.lstat(full).st_mode
            body = None
            if stat.S_ISREG(mode):
                with open(full, "rb") as fh:
                    body = fh.read()
            found[os.path.relpath(full, str(root))] = (stat.S_IFMT(mode), body)
    return found


def _row():
    return json.dumps(_value()["playbooks"]["demo"])


def _swap_for(make):
    def prepare(root):
        (root / _PATH).unlink()
        make(root)

    return prepare


def _text(path):
    return json.dumps(_value(path))


def _link_leaf(root):
    (root / _PATH).symlink_to("../../scripts/main.py")


def _link_folder(root):
    (root / _PATH).unlink()
    (root / "playbooks" / "demo").rmdir()
    (root / "playbooks" / "demo").symlink_to("../scripts")


def _link_lock(root):
    (root / _LOCK).rename(root / "elsewhere.json")
    (root / _LOCK).symlink_to("../elsewhere.json")


def _fifo_lock(root):
    (root / _LOCK).unlink()
    os.mkfifo(str(root / _LOCK))


def _directory_lock(root):
    (root / _LOCK).unlink()
    (root / _LOCK).mkdir()


def _socket_leaf(root):
    # A socket is bound by name from inside its folder: the path of a bind is
    # short, and the sandbox may refuse it, which skips this one case only.
    import socket

    sock = socket.socket(socket.AF_UNIX)
    previous = os.getcwd()
    try:
        os.chdir(str(root / _PATH).rsplit("/", 1)[0])
        sock.bind("rules.md")
    except PermissionError:
        pytest.skip("the sandbox refuses to bind a Unix socket")
    finally:
        os.chdir(previous)
        sock.close()


def _move_lock(root, parent):
    """Put the lock at state/lock.json, with *parent* making state what it is,
    and declare that path in the manifest."""
    config = root / "config" / "project.json"
    value = json.loads(config.read_text(encoding="utf-8"))
    value["playbook_copies"]["lock"] = "state/lock.json"
    config.write_text(json.dumps(value), encoding="utf-8")
    text = (root / _LOCK).read_text(encoding="utf-8")
    (root / _LOCK).unlink()
    parent(root, text)


def _linked_folder_lock(root, text):
    (root / "real-state").mkdir()
    (root / "real-state" / "lock.json").write_text(text, encoding="utf-8")
    (root / "state").symlink_to("real-state", target_is_directory=True)


def _file_parent_lock(root, _text):
    (root / "state").write_text("not a folder\n", encoding="utf-8")


def _row_with_extra_key():
    row = json.loads(_row())
    row["unknown"] = 1
    return json.dumps({"schema": pl.LOCK_SCHEMA, "playbooks": {"demo": row}})


_SCHEMA = '"schema": "%s"' % pl.LOCK_SCHEMA
_DUP_FILE = (
    '{%s, "playbooks": {"demo": {"digest": "%s", "files": {"%s": "%s", "%s": "%s"}}}}'
    % (_SCHEMA, _DIGEST, _PATH, "a" * 64, _PATH, "a" * 64)
)
# case: (the lock's text or None for the honest one, a change to the tree)
_CASES = {
    "NUL in a path": (_text("playbooks/demo/a" + chr(0) + ".md"), None),
    "U+D800 in a path": (_text("playbooks/demo/a" + chr(0xD800) + ".md"), None),
    "U+DC80 in a path": (_text("playbooks/demo/a" + chr(0xDC80) + ".md"), None),
    "nesting past the decoder's limit": ("[" * 2000 + "]" * 2000, None),
    "duplicate top-level member": (
        '{%s, "playbooks": {}, "playbooks": %s}'
        % (_SCHEMA, json.dumps(_value()["playbooks"])),
        None,
    ),
    "duplicate playbook row": (
        '{%s, "playbooks": {"demo": %s, "demo": %s}}' % (_SCHEMA, _row(), _row()),
        None,
    ),
    "duplicate file row": (_DUP_FILE, None),
    "directory as a file": (None, _swap_for(lambda r: (r / _PATH).mkdir())),
    "fifo as a file": (None, _swap_for(lambda r: os.mkfifo(str(r / _PATH)))),
    "lock that is a fifo": (None, _fifo_lock),
    "lock that is a directory": (None, _directory_lock),
    "non-UTF-8 bytes": (_NOT_UTF8, None),
    "recorded file that is a link": (None, _swap_for(_link_leaf)),
    "recorded folder that is a link": (None, _link_folder),
    "lock that is a link": (None, _link_lock),
    "path in another playbook's folder": (_text("playbooks/other/a.md"), None),
    "path with a dot-dot segment": (_text("playbooks/demo/../a.md"), None),
    "absolute path": (_text("/playbooks/demo/a.md"), None),
    "recorded socket": (None, _swap_for(_socket_leaf)),
    "row outside the copies directory": (
        _text("scripts/main.py"),
        _swap_for(lambda r: None),
    ),
    "lock under a linked folder": (None, lambda r: _move_lock(r, _linked_folder_lock)),
    "lock whose parent is a plain file": (
        None,
        lambda r: _move_lock(r, _file_parent_lock),
    ),
    "lock that is a list": ("[]", None),
    "extra row key": (_row_with_extra_key(), None),
}


def _build(tmp_path, case):
    text, prepare = _CASES[case]
    root = tmp_path / "proj"
    root.mkdir()
    return _tree(root, text, prepare)


def _reader(root, _out):
    with pytest.raises(pl.LockUnreadable) as caught:
        pl.recorded_paths(str(root))
    return str(caught.value)


def _stamp(root, out):
    assert stamp_docs.main(["--root", str(root)]) == ExitCode.USAGE
    return out.readouterr().err


def _restamp(root, out):
    argv = ["--root", str(root), "--today", "2026-09-02"]
    assert restamp_docs.main(argv) == ExitCode.USAGE
    return out.readouterr().err


def _exit_gate(root, _out):
    with pytest.raises(pl.LockUnreadable) as caught:
        exits.helper_findings(root)
    return str(caught.value)


def _layer_gate(root, _out):
    with pytest.raises(pl.LockUnreadable) as caught:
        layers.layer_findings(root)
    return str(caught.value)


def _copy_check(root, out):
    copies_dir, lock, _ = pl.configured(str(root))
    found = pc.check(
        root=root, copies_dir=copies_dir, lock_path=lock, pins=_PINS
    ).problems
    # The honest tree gives no finding (the control test), so one here is the
    # damage's.
    assert found, "the copy check found nothing in a damaged lock"
    assert pc.main(["check", "--root", str(root), "--config"]) == ExitCode.FAILURE
    return " ".join(found) + out.readouterr().err


_ENTRY_POINTS = {
    "lock reader": _reader,
    "stamp job": _stamp,
    "restamp job": _restamp,
    "exit-code gate": _exit_gate,
    "import-layers gate": _layer_gate,
    "playbook copy check": _copy_check,
}


@pytest.mark.parametrize("case", sorted(_CASES))
@pytest.mark.parametrize("entry", sorted(_ENTRY_POINTS))
def test_a_damaged_lock_ends_each_entry_point_in_its_own_refusal(
    tmp_path, monkeypatch, capsys, entry, case
):
    monkeypatch.setattr(restamp_docs, "_inside_work_tree", lambda _root: False)
    root = _build(tmp_path, case)
    before = _snapshot(root)
    with _deadline():
        message = _ENTRY_POINTS[entry](root, capsys)
    assert _snapshot(root) == before, "an entry point wrote into the tree"
    assert str(root) not in message, "a refusal adds an absolute path"


def _reader_refuses(root):
    try:
        pl.recorded_paths(str(root))
    except pl.LockUnreadable:  # noqa: DROP001 -- the refusal is the answer this helper returns
        return True
    return False


def _inventory(root):
    copies_dir, lock, _ = pl.configured(str(root))
    return pc.inventory(root=root, copies_dir=copies_dir, lock_path=lock)


@pytest.mark.parametrize("case", sorted(_CASES))
def test_the_reader_refuses_a_lock_exactly_when_the_inventory_reports_a_problem(
    tmp_path, case
):
    """The two read one lock by one rule on disk, so a lock the copy tool would
    write is the one the reader accepts. A path that does not exist is the one
    place they rightly differ: it is the copy check's finding, never the
    reader's (no case here is about that)."""
    root = _build(tmp_path, case)
    with _deadline():
        refused = _reader_refuses(root)
        found = _inventory(root).problems
    assert refused, "the reader accepted a damaged lock"
    assert bool(found) == refused, found


def _restore(path, mode):
    path.chmod(mode)


@pytest.mark.parametrize("folder", ["playbooks", "playbooks/demo"])
def test_a_folder_that_cannot_be_searched_ends_every_reader_in_a_finding(
    tmp_path, capsys, folder
):
    """A mode-0400 folder lists but cannot be searched, so every file system
    call beneath it fails: the reader refuses, the inventory and the check
    report it and the command line fails, none with a traceback or an absolute path the code added (a refusal may quote the lock's own text)."""
    if os.geteuid() == 0:
        pytest.skip("root searches any folder, so no mode makes one unsearchable")
    root = tmp_path / "proj"
    root.mkdir()
    _tree(root)
    target = root / folder
    target.chmod(0o400)
    try:
        with _deadline():
            refused = _reader_refuses(root)
            found = _inventory(root).problems
            checked = pc.check(
                root=root, copies_dir="playbooks", lock_path=_LOCK, pins=_PINS
            ).problems
            code = pc.main(["check", "--root", str(root), "--config"])
    finally:
        target.chmod(0o700)
    text = " ".join(found + checked) + capsys.readouterr().err
    assert refused and found and checked and code == ExitCode.FAILURE
    assert str(root) not in text


def test_the_control_tree_is_read_by_every_entry_point_without_a_refusal(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(restamp_docs, "_inside_work_tree", lambda _root: False)
    root = tmp_path / "proj"
    root.mkdir()
    _tree(root)
    assert pl.recorded_paths(str(root)) == {_PATH}
    assert _inventory(root).problems == ()
    assert layers.layer_findings(root)["files"] == 1
    result = pc.check(root=root, copies_dir="playbooks", lock_path=_LOCK, pins=_PINS)
    assert result.problems == () and result.files_compared == 1
