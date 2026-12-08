"""
title: The paths a playbook lock records, read for the gates that skip them
kind: tests
layer: n/a
summary: Invented lock files on tmp_path prove the one reader returns what the configured lock records, nothing for an absent lock, and refuses an unreadable lock or an entry outside the copies directory.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))

import config_loader
import playbook_lock

pytestmark = pytest.mark.unit

HASH = "a" * 64


def write_config(root, block):
    (root / "config").mkdir(exist_ok=True)
    (root / "config" / "project.json").write_text(
        json.dumps({"playbook_copies": block}), encoding="utf-8"
    )


def write_lock(root, value, name="playbooks/playbooks.lock.json"):
    path = root / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(value), encoding="utf-8")


def lock_of(**playbooks):
    return {
        "schema": "keel-playbook-copies/1",
        "playbooks": {
            name: {"digest": HASH, "files": dict.fromkeys(paths, HASH)}
            for name, paths in playbooks.items()
        },
    }


@pytest.fixture
def root(tmp_path):
    write_config(tmp_path, {})
    return tmp_path


def test_a_project_with_no_lock_file_records_nothing(root):
    assert playbook_lock.recorded_paths(str(root)) == frozenset()


def test_the_recorded_paths_are_the_roots_relative_paths_of_every_playbook(root):
    write_lock(
        root,
        lock_of(
            alpha=["playbooks/alpha/a.md", "playbooks/alpha/x/b.py"],
            beta=["playbooks/beta/c.md"],
        ),
    )
    assert playbook_lock.recorded_paths(str(root)) == {
        "playbooks/alpha/a.md",
        "playbooks/alpha/x/b.py",
        "playbooks/beta/c.md",
    }


def test_the_reader_follows_the_configured_directory_and_lock(tmp_path):
    write_config(tmp_path, {"copies_dir": "vendor/pb", "lock": "state/pb.lock.json"})
    write_lock(tmp_path, lock_of(alpha=["vendor/pb/alpha/a.md"]), "state/pb.lock.json")
    assert playbook_lock.recorded_paths(str(tmp_path)) == {"vendor/pb/alpha/a.md"}


def test_read_lock_is_the_reader_recorded_paths_is_built_on(root):
    write_lock(root, lock_of(alpha=["playbooks/alpha/a.md"]))
    assert playbook_lock.read_lock(
        str(root), "playbooks", "playbooks/playbooks.lock.json"
    ) == playbook_lock.recorded_paths(str(root))


@pytest.mark.parametrize("copies_dir, lock", [("../x", "l.json"), ("p", "a//l.json")])
def test_read_lock_refuses_a_path_that_is_not_plain_before_any_call(
    root, copies_dir, lock
):
    with pytest.raises(playbook_lock.LockUnreadable):
        playbook_lock.read_lock(str(root), copies_dir, lock)


def test_a_lock_under_a_linked_folder_is_refused_while_an_absent_one_is_no_lock(root):
    (root / "real").mkdir()
    (root / "state").symlink_to("real", target_is_directory=True)
    with pytest.raises(playbook_lock.LockUnreadable, match="state/l.json"):
        playbook_lock.read_lock(str(root), "playbooks", "state/l.json")
    assert playbook_lock.read_lock(str(root), "playbooks", "none/l.json") == frozenset()


def test_the_configured_values_are_the_block_and_its_defaults(tmp_path):
    write_config(tmp_path, {})
    copies_dir, lock, pins = playbook_lock.configured(str(tmp_path))
    assert (copies_dir, lock, pins) == (
        "playbooks",
        "playbooks/playbooks.lock.json",
        {},
    )
    pin = {"alpha": {"digest": HASH, "files": ["a.md"]}}
    write_config(tmp_path, {"pins": pin})
    assert playbook_lock.configured(str(tmp_path))[2] == pin


def test_a_config_the_loader_refuses_is_not_read_as_an_empty_set(tmp_path):
    write_config(tmp_path, {"copies_dir": "/absolute"})
    with pytest.raises(config_loader.ConfigError):
        playbook_lock.recorded_paths(str(tmp_path))


@pytest.mark.parametrize(
    "text", ["", "not json", "[]", '{"schema": "keel-playbook-copies/1"}'], ids=str
)
def test_a_lock_that_cannot_be_parsed_raises(root, text):
    path = root / "playbooks" / "playbooks.lock.json"
    path.parent.mkdir()
    path.write_text(text, encoding="utf-8")
    with pytest.raises(playbook_lock.LockUnreadable):
        playbook_lock.recorded_paths(str(root))


def test_a_lock_of_another_schema_raises(root):
    value = lock_of(alpha=["playbooks/alpha/a.md"])
    value["schema"] = "other/1"
    write_lock(root, value)
    with pytest.raises(playbook_lock.LockUnreadable):
        playbook_lock.recorded_paths(str(root))


def test_a_lock_that_is_a_directory_raises(root):
    (root / "playbooks" / "playbooks.lock.json").mkdir(parents=True)
    with pytest.raises(playbook_lock.LockUnreadable):
        playbook_lock.recorded_paths(str(root))


def test_a_lock_that_is_a_link_raises(root, tmp_path_factory):
    real = tmp_path_factory.mktemp("elsewhere") / "lock.json"
    real.write_text(json.dumps(lock_of(alpha=["playbooks/alpha/a.md"])))
    link = root / "playbooks" / "playbooks.lock.json"
    link.parent.mkdir()
    link.symlink_to(real)
    with pytest.raises(playbook_lock.LockUnreadable):
        playbook_lock.recorded_paths(str(root))


@pytest.mark.parametrize(
    "path",
    [
        "src/app.py",
        "playbooksX/alpha/a.md",
        "playbooks/../src/app.py",
        "playbooks//a.md",
        "playbooks/./a.md",
        "/playbooks/a.md",
        "playbooks\\a.md",
        "playbooks",
        "playbooks/",
    ],
)
def test_a_recorded_path_outside_the_copies_directory_raises(root, path):
    write_lock(root, lock_of(alpha=["playbooks/alpha/a.md", path]))
    with pytest.raises(playbook_lock.LockUnreadable) as caught:
        playbook_lock.recorded_paths(str(root))
    assert repr(path) in str(caught.value)


def test_a_file_table_that_is_not_a_table_raises(root):
    value = lock_of(alpha=["playbooks/alpha/a.md"])
    value["playbooks"]["alpha"]["files"] = ["playbooks/alpha/a.md"]
    write_lock(root, value)
    with pytest.raises(playbook_lock.LockUnreadable):
        playbook_lock.recorded_paths(str(root))


def _lock_with_row(row, path="playbooks/alpha/a.md"):
    return {"schema": "keel-playbook-copies/1", "playbooks": {"alpha": row}}


@pytest.mark.parametrize(
    "row",
    [
        {"files": {"playbooks/alpha/a.md": HASH}},
        {"digest": None, "files": {"playbooks/alpha/a.md": HASH}},
        {"digest": "z" * 64, "files": {"playbooks/alpha/a.md": HASH}},
        {"digest": HASH, "files": {"playbooks/alpha/a.md": None}},
        {"digest": HASH, "files": {"playbooks/alpha/a.md": "abc"}},
        {"digest": HASH, "files": {"playbooks/alpha/a.md": 7}},
        {"digest": HASH, "files": {"playbooks/alpha/a.md": HASH}, "extra": 1},
    ],
    ids=str,
)
def test_a_row_the_sync_would_not_write_is_refused(root, row):
    write_lock(root, _lock_with_row(row))
    with pytest.raises(playbook_lock.LockUnreadable):
        playbook_lock.recorded_paths(str(root))


def test_a_lock_with_a_key_the_sync_does_not_write_is_refused(root):
    value = lock_of(alpha=["playbooks/alpha/a.md"])
    value["extra"] = {}
    write_lock(root, value)
    with pytest.raises(playbook_lock.LockUnreadable):
        playbook_lock.recorded_paths(str(root))


@pytest.mark.parametrize("name", ["", "a/b", "..", "a b", ".hidden", "a\\b"], ids=str)
def test_a_playbook_id_the_sync_would_not_write_is_refused(root, name):
    value = lock_of(alpha=["playbooks/alpha/a.md"])
    value["playbooks"][name] = value["playbooks"].pop("alpha")
    write_lock(root, value)
    with pytest.raises(playbook_lock.LockUnreadable):
        playbook_lock.recorded_paths(str(root))


def test_a_path_outside_its_own_playbook_folder_is_refused(root):
    write_lock(root, lock_of(alpha=["playbooks/beta/a.md"]))
    with pytest.raises(playbook_lock.LockUnreadable):
        playbook_lock.recorded_paths(str(root))


def test_a_recorded_path_that_is_a_link_is_refused(root):
    outside = root / "scripts" / "outside.py"
    outside.parent.mkdir()
    outside.write_text("x = 1\n", encoding="utf-8")
    link = root / "playbooks" / "alpha" / "link.py"
    link.parent.mkdir(parents=True)
    link.symlink_to("../../scripts/outside.py")
    write_lock(root, lock_of(alpha=["playbooks/alpha/link.py"]))
    with pytest.raises(playbook_lock.LockUnreadable) as caught:
        playbook_lock.recorded_paths(str(root))
    assert "playbooks/alpha/link.py" in str(caught.value)


def test_a_recorded_path_under_a_linked_folder_is_refused(root):
    (root / "scripts").mkdir()
    (root / "scripts" / "outside.py").write_text("x = 1\n", encoding="utf-8")
    (root / "playbooks").mkdir()
    (root / "playbooks" / "alpha").symlink_to("../scripts")
    write_lock(root, lock_of(alpha=["playbooks/alpha/outside.py"]))
    with pytest.raises(playbook_lock.LockUnreadable):
        playbook_lock.recorded_paths(str(root))


def test_a_recorded_path_that_does_not_exist_is_not_the_readers_refusal(root):
    write_lock(root, lock_of(alpha=["playbooks/alpha/missing.md"]))
    assert playbook_lock.recorded_paths(str(root)) == {"playbooks/alpha/missing.md"}


def test_the_refusal_of_a_lock_that_cannot_be_opened_names_no_absolute_path(root):
    (root / "playbooks" / "playbooks.lock.json").mkdir(parents=True)
    with pytest.raises(playbook_lock.LockUnreadable) as caught:
        playbook_lock.recorded_paths(str(root))
    message = str(caught.value)
    assert str(root) not in message
    assert "playbooks/playbooks.lock.json" in message


@pytest.mark.parametrize(
    "path",
    [
        "playbooks/a" + chr(0) + ".md",
        "playbooks/a" + chr(0xD800) + ".md",
        "playbooks/a" + chr(0xDC80) + ".md",
        "playbooks/a\\b.md",
        "playbooks//a.md",
        "playbooks/./a.md",
        "playbooks/../a.md",
        "",
        7,
        None,
    ],
    ids=repr,
)
def test_the_path_predicate_refuses_before_any_file_system_call(path):
    assert playbook_lock.plain_relative(path) is False


def test_the_path_predicate_accepts_a_plain_relative_path():
    assert playbook_lock.plain_relative("playbooks/demo/a.md") is True
    assert playbook_lock.plain_relative("playbooks/demo/caf" + chr(0xE9) + ".md")


@pytest.mark.parametrize(
    "data",
    [b"\xff", b'{"a": 1, "a": 2}', b'[{"a": 1, "a": 2}]', b"[" * 2000 + b"]" * 2000],
    ids=["not UTF-8", "twice", "twice, nested", "too deep"],
)
def test_the_strict_decode_refuses_with_the_readers_own_exception(data):
    with pytest.raises(playbook_lock.LockUnreadable) as caught:
        playbook_lock.decode(data, "the.lock")
    assert "the.lock" in str(caught.value)


def test_the_strict_decode_returns_the_value_of_valid_json():
    assert playbook_lock.decode(b'{"a": [1, {"b": null}]}', "x") == {
        "a": [1, {"b": None}]
    }
