"""
title: Playbook copies held to a lock
kind: tests
layer: n/a
summary: Invented vaults prove preflight refusals leave the tree unchanged, sync reaches a fixed point, and vault-free checks report every difference.
"""

from __future__ import annotations

import hashlib
import json
import os
import shutil
import signal
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[3] / "scripts"))

import playbook_copies as copies
from exit_codes import ExitCode

pytestmark = pytest.mark.unit


def sha(data):
    return hashlib.sha256(data).hexdigest()


def dump(path, value):
    path.write_text(json.dumps(value), encoding="utf-8")


def digest(files):
    return sha(
        "".join(
            f"{name}\t{row['mode']}\t{row['sha256']}\n"
            for name, row in sorted(files.items())
        ).encode("utf-8")
    )


def snapshot(root):
    result = {}
    for path in sorted(root.rglob("*")):
        name = path.relative_to(root).as_posix()
        if path.is_symlink():
            result[name] = ("link", path.readlink().as_posix())
        elif path.is_dir():
            result[name] = ("directory",)
        else:
            result[name] = ("file", path.read_bytes())
    return result


class Example:
    def __init__(self, tmp_path):
        self.vault = tmp_path / "vault"
        self.root = tmp_path / "tree"
        self.root.mkdir()
        self.folder = self.vault / "Playbooks" / "alpha"
        (self.folder / "nested").mkdir(parents=True)
        self.payloads = {
            "first.bin": b"\x00\xff\r\nfirst\n",
            "nested/second.txt": b"second\r\n",
            "hidden.txt": b"private example\n",
        }
        for name, data in self.payloads.items():
            (self.folder / name).write_bytes(data)
        self.files = ["first.bin", "nested/second.txt"]
        self.card = {"status": "published", "reveal": self.files[:]}
        self.manifest = {
            "schema": "playbook/1",
            "id": "alpha",
            "commit": "invented-commit",
            "files": {
                name: {"mode": "100644", "sha256": sha(data)}
                for name, data in self.payloads.items()
            },
            "digest": "",
            "rules": {},
        }
        self.save_card()
        self.save_manifest()
        self.pin = self.manifest["digest"]
        self.copies_dir = "artifacts/copies"
        self.lock_path = "state/copies.lock.json"

    @property
    def lock(self):
        return self.root / self.lock_path

    @property
    def destination(self):
        return self.root / self.copies_dir / "alpha"

    @property
    def pins(self):
        return {"alpha": {"digest": self.pin, "files": self.files[:]}}

    def save_card(self):
        dump(self.folder / "card.json", self.card)

    def save_manifest(self):
        self.manifest["digest"] = digest(self.manifest["files"])
        dump(self.folder / "playbook.json", self.manifest)

    def sync(self, **changes):
        args = {
            "vault": self.vault,
            "playbook_id": "alpha",
            "pinned_digest": self.pin,
            "pinned_files": self.files,
            "root": self.root,
            "copies_dir": self.copies_dir,
            "lock_path": self.lock_path,
        }
        args.update(changes)
        copies.sync(**args)

    def check(self, **changes):
        args = {
            "root": self.root,
            "copies_dir": self.copies_dir,
            "lock_path": self.lock_path,
            "pins": self.pins,
        }
        args.update(changes)
        before = snapshot(self.root)
        result = copies.check(**args)
        assert snapshot(self.root) == before
        return result

    def edit_lock(self, edit):
        value = json.loads(self.lock.read_text(encoding="utf-8"))
        edit(value)
        dump(self.lock, value)


def refused(example, *words, **changes):
    """Assert the sync is refused with every word in the message and the tree
    untouched. A module function, not a method, so the assertion-quality gate
    follows a test's call into it."""
    before = snapshot(example.root)
    with pytest.raises(copies.CopyRefused) as caught:
        example.sync(**changes)
    assert snapshot(example.root) == before
    for word in words:
        assert word in str(caught.value), str(caught.value)


def finding(result, *words):
    assert any(all(word in item for word in words) for item in result.problems), (
        words,
        result.problems,
    )


@pytest.fixture
def example(tmp_path):
    return Example(tmp_path)


def test_sync_copies_pinned_bytes_exactly(example):
    example.sync()
    for name in example.files:
        assert (example.destination / name).read_bytes() == example.payloads[name]


def test_revealed_file_not_in_pin_is_not_copied(example):
    example.sync(pinned_files=["first.bin"])
    assert not (example.destination / "nested/second.txt").exists()
    assert not (example.destination / "hidden.txt").exists()


def test_vault_root_itself_may_be_a_symlink(example, tmp_path):
    alias = tmp_path / "alias"
    alias.symlink_to(example.vault, target_is_directory=True)
    example.sync(vault=alias)
    assert (example.destination / "first.bin").read_bytes() == example.payloads[
        "first.bin"
    ]


@pytest.mark.parametrize(
    "name", ["Playbooks", "Playbooks/alpha", "Playbooks/alpha/nested"]
)
def test_sync_refuses_symlink_in_vault_ancestors(example, name):
    source = example.vault / name
    moved = source.with_name(source.name + "-real")
    source.rename(moved)
    source.symlink_to(moved, target_is_directory=True)
    refused(example, name.split("/")[-1], "symlink")


@pytest.mark.parametrize("name", ["card.json", "playbook.json", "first.bin"])
def test_sync_refuses_symlink_vault_file(example, name):
    source = example.folder / name
    moved = source.with_name(name + ".real")
    source.rename(moved)
    source.symlink_to(moved)
    refused(example, name, "symlink")


@pytest.mark.parametrize("name", ["card.json", "playbook.json", "first.bin"])
def test_sync_refuses_non_file_vault_input(example, name):
    source = example.folder / name
    source.unlink()
    source.mkdir()
    refused(example, name, "plain file")


def test_sync_refuses_missing_playbook_folder(example):
    shutil.rmtree(example.folder)
    refused(example, "alpha", "directory")


@pytest.mark.parametrize(
    "card",
    [
        [],
        {"status": "draft", "reveal": []},
        {"status": "published", "reveal": "first.bin"},
    ],
)
def test_sync_refuses_unpublished_or_malformed_card(example, card):
    dump(example.folder / "card.json", card)
    refused(example, "card.json", "published", "reveal")


@pytest.mark.parametrize("name", ["card.json", "playbook.json"])
def test_sync_refuses_invalid_json(example, name):
    (example.folder / name).write_bytes(b"not JSON")
    refused(example, name, "JSON")


@pytest.mark.parametrize("name", ["card.json", "playbook.json"])
def test_sync_refuses_missing_metadata(example, name):
    (example.folder / name).unlink()
    refused(example, name, "missing")


@pytest.mark.parametrize(
    "name",
    [
        "../x",
        "..",
        ".",
        "a/../x",
        "a/./x",
        "a//x",
        "/x",
        "x/",
        ".hidden",
        "a/.hidden",
        "a\\x",
        "a b",
        "a%20b",
        "é",
        "",
        1,
        None,
        True,
    ],
)
def test_sync_refuses_non_plain_pinned_name(example, name):
    refused(example, repr(name), "relative path", pinned_files=[name])


@pytest.mark.parametrize("name", ["a", "_a", "-a", "A0/a.b-c_d"])
def test_sync_accepts_plain_name_grammar(example, name):
    target = example.folder / name
    target.parent.mkdir(parents=True, exist_ok=True)
    target.write_bytes(b"invented")
    example.card["reveal"].append(name)
    example.save_card()
    example.manifest["files"][name] = {"mode": "100644", "sha256": sha(b"invented")}
    example.save_manifest()
    example.sync(pinned_digest=example.manifest["digest"], pinned_files=[name])
    assert (example.destination / name).read_bytes() == b"invented"


def test_sync_refuses_empty_pin(example):
    refused(example, "alpha", "empty", pinned_files=[])


def test_sync_refuses_hidden_file(example):
    refused(example, "hidden.txt", "reveal", pinned_files=["hidden.txt"])


@pytest.mark.parametrize("folder", ["build", "dist", "node_modules"])
# A dot folder such as .venv never reaches this check: a pin names only plain
# paths, so it is refused earlier.
def test_sync_refuses_a_destination_under_a_folder_the_walks_leave_out(example, folder):
    name = f"{folder}/run.py"
    (example.folder / folder).mkdir()
    (example.folder / name).write_bytes(b"x = 1\n")
    example.manifest["files"][name] = {"mode": "100644", "sha256": sha(b"x = 1\n")}
    example.save_manifest()
    example.card["reveal"] = [*example.files, name]
    example.save_card()
    refused(
        example,
        name,
        "leaves out",
        pinned_digest=example.manifest["digest"],
        pinned_files=[*example.files, name],
    )


# check_X's walk leaves out a hidden or ignored top-level folder, tests/ and an
# ignored folder at any depth (check_structure.spawn_left_out_folder), so a copy
# in any of these is judged by no child-environment rule.
@pytest.mark.parametrize("directory", [".copies", "tests/copies", "build/copies"])
def test_a_copies_directory_check_x_does_not_walk_is_refused_and_found(
    example, directory
):
    refused(example, "alpha", "leaves out", copies_dir=directory)
    folder = example.root / directory / "alpha"
    folder.mkdir(parents=True)
    (folder / "run.py").write_bytes(b"x = 1\n")
    row = {"digest": "a" * 64, "files": {f"{directory}/alpha/run.py": sha(b"x = 1\n")}}
    example.lock.parent.mkdir(parents=True)
    dump(example.lock, {"schema": copies._LOCK_SCHEMA, "playbooks": {"alpha": row}})
    listed = copies.inventory(
        root=example.root, copies_dir=directory, lock_path=example.lock_path
    )
    assert any("leaves out" in item for item in listed.problems), listed.problems
    finding(example.check(copies_dir=directory), "alpha", "leaves out")


def test_sync_refuses_missing_pinned_file(example):
    (example.folder / "nested/second.txt").unlink()
    refused(example, "nested/second.txt", "missing")


def test_sync_preflights_last_file_before_writing_first(example):
    (example.folder / "nested/second.txt").write_bytes(b"changed")
    refused(example, "nested/second.txt", "sha256")


def test_sync_refuses_manifest_digest_other_than_pin(example):
    refused(example, "playbook.json", "pin", pinned_digest="a" * 64)


def test_sync_refuses_manifest_digest_other_than_own_table(example):
    example.manifest["files"]["hidden.txt"]["mode"] = "100755"
    dump(example.folder / "playbook.json", example.manifest)
    refused(example, "playbook.json", "digest", "table")


def test_sync_refuses_manifest_that_lies_about_file_hash(example):
    example.manifest["files"]["first.bin"]["sha256"] = "0" * 64
    example.save_manifest()
    refused(example, "first.bin", "sha256", pinned_digest=example.manifest["digest"])


@pytest.mark.parametrize(
    ("key", "value"),
    [
        ("schema", "playbook/2"),
        ("id", "other"),
        ("commit", 1),
        ("files", []),
        ("digest", "bad"),
        ("rules", []),
    ],
)
def test_sync_refuses_wrong_manifest_shape(example, key, value):
    example.manifest[key] = value
    dump(example.folder / "playbook.json", example.manifest)
    refused(example, "playbook.json", key)


@pytest.mark.parametrize(
    "change", ["bad-path", "bad-mode", "bad-hash", "missing-pinned"]
)
def test_sync_refuses_invalid_manifest_file_table(example, change):
    table = example.manifest["files"]
    if change == "bad-path":
        table["../escape"] = table.pop("hidden.txt")
    elif change == "bad-mode":
        table["hidden.txt"]["mode"] = 1
    elif change == "bad-hash":
        table["hidden.txt"]["sha256"] = "wrong"
    else:
        del table["first.bin"]
    example.save_manifest()
    refused(example, "playbook.json", "files", pinned_digest=example.manifest["digest"])


@pytest.mark.parametrize("argument", ["copies_dir", "lock_path"])
@pytest.mark.parametrize(
    "path", ["../outside", "/outside", "a/../outside", "a\\b", "."]
)
def test_sync_refuses_tree_path_escape(example, argument, path):
    refused(example, repr(path), "relative path", **{argument: path})


@pytest.mark.parametrize("playbook_id", ["../escape", "a/b", ".hidden", "", 4])
def test_sync_refuses_unsafe_playbook_id(example, playbook_id):
    refused(example, "id", "relative path", playbook_id=playbook_id)


@pytest.mark.parametrize(
    "name",
    [
        "artifacts",
        "artifacts/copies/alpha",
        "artifacts/copies/alpha/first.bin",
        "state",
        "state/copies.lock.json",
        "state/copies.lock.json.tmp",
    ],
)
def test_sync_refuses_symlink_on_tree_side(example, tmp_path, name):
    target = example.root / name
    target.parent.mkdir(parents=True, exist_ok=True)
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "sentinel").write_bytes(b"untouched")
    target.symlink_to(outside, target_is_directory=True)
    before = snapshot(outside)
    refused(example, name, "symlink")
    assert snapshot(outside) == before


@pytest.mark.parametrize(
    "name",
    [
        "artifacts/copies/alpha/first.bin",
        "state/copies.lock.json",
        "state/copies.lock.json.tmp",
    ],
)
def test_sync_refuses_directory_as_output_file(example, name):
    (example.root / name).mkdir(parents=True)
    refused(example, name, "plain file")


def test_sync_refuses_parent_that_is_a_file(example):
    (example.root / "artifacts").write_bytes(b"blocked")
    refused(example, "artifacts", "directory")


@pytest.mark.parametrize(
    "value",
    [
        [],
        {},
        {"schema": "wrong", "playbooks": {}},
        {"schema": "keel-playbook-copies/1", "playbooks": []},
        {
            "schema": "keel-playbook-copies/1",
            "playbooks": {"alpha": {"digest": "x", "files": {}}},
        },
    ],
)
def test_sync_refuses_malformed_existing_lock(example, value):
    example.lock.parent.mkdir(parents=True)
    dump(example.lock, value)
    refused(example, "copies.lock.json", "shape")


def test_sync_refuses_lock_with_invalid_json(example):
    example.lock.parent.mkdir(parents=True)
    example.lock.write_bytes(b"invalid")
    refused(example, "copies.lock.json", "JSON")


def test_sync_refuses_its_copy_paths_recorded_under_another_playbook(example):
    example.sync()
    example.edit_lock(
        lambda lock: lock["playbooks"].update({"beta": lock["playbooks"].pop("alpha")})
    )
    refused(example, "first.bin", "'beta'", "outside its copy folder")


def test_sync_removes_only_previously_recorded_unpinned_files(example):
    example.sync()
    example.sync(pinned_files=["first.bin"])
    assert not (example.destination / "nested/second.txt").exists()


def test_sync_keeps_unrecorded_files_when_pin_shrinks(example):
    example.sync()
    unrecorded = example.destination / "keep.txt"
    unrecorded.write_bytes(b"not owned")
    example.sync(pinned_files=["first.bin"])
    assert unrecorded.read_bytes() == b"not owned"


def test_sync_refuses_symlink_at_stale_recorded_file(example, tmp_path):
    example.sync()
    stale = example.destination / "nested/second.txt"
    stale.unlink()
    stale.symlink_to(tmp_path / "absent")
    refused(example, "nested/second.txt", "symlink", pinned_files=["first.bin"])


def test_sync_keeps_other_playbook_entries(example):
    example.sync()
    recorded = f"{example.copies_dir}/beta/file.txt"
    other = {"digest": "a" * 64, "files": {recorded: "b" * 64}}
    example.edit_lock(lambda lock: lock["playbooks"].update({"beta": other}))
    example.sync()
    assert json.loads(example.lock.read_bytes())["playbooks"]["beta"] == other


def test_sync_second_run_changes_no_byte_or_file_timestamp(example):
    example.sync()
    before = snapshot(example.root)
    times = {p: p.stat().st_mtime_ns for p in example.root.rglob("*") if p.is_file()}
    example.sync()
    assert snapshot(example.root) == before
    assert {p: p.stat().st_mtime_ns for p in times} == times


def test_lock_is_canonical_json_with_only_relative_paths_and_hashes(example):
    example.sync()
    expected = {
        "schema": "keel-playbook-copies/1",
        "playbooks": {
            "alpha": {
                "digest": example.pin,
                "files": {
                    f"{example.copies_dir}/alpha/{name}": sha(example.payloads[name])
                    for name in example.files
                },
            }
        },
    }
    assert (
        example.lock.read_bytes()
        == (json.dumps(expected, indent=2, sort_keys=True) + "\n").encode()
    )
    assert not example.lock.with_name(example.lock.name + ".tmp").exists()


def test_sync_refuses_lock_overlapping_copy(example):
    refused(
        example,
        "first.bin",
        "overlap",
        lock_path=f"{example.copies_dir}/alpha/first.bin",
    )


def test_sync_refuses_lock_temp_overlapping_copy(example):
    name = "first.bin.tmp"
    data = b"invented temp collision"
    (example.folder / name).write_bytes(data)
    example.card["reveal"].append(name)
    example.save_card()
    example.manifest["files"][name] = {"mode": "100644", "sha256": sha(data)}
    example.save_manifest()
    refused(
        example,
        name,
        "overlap",
        lock_path=f"{example.copies_dir}/alpha/first.bin",
        pinned_files=[name],
        pinned_digest=example.manifest["digest"],
    )


def test_check_passes_without_vault_and_counts_two_playbooks(example):
    example.sync()
    second = example.vault / "Playbooks/beta"
    shutil.copytree(example.folder, second)
    manifest = json.loads((second / "playbook.json").read_bytes())
    manifest["id"] = "beta"
    dump(second / "playbook.json", manifest)
    example.sync(playbook_id="beta", pinned_files=["first.bin"])
    pins = {**example.pins, "beta": {"digest": example.pin, "files": ["first.bin"]}}
    shutil.rmtree(example.vault)
    result = example.check(pins=pins)
    assert result.problems == ()
    assert result.files_compared == 3
    assert result.playbooks_compared == 2
    assert result.summary == "Compared 3 files of 2 playbooks."


def test_check_reports_no_pins(example):
    example.sync()
    finding(example.check(pins={}), "<pins>", "no pin")


def test_check_reports_lock_with_no_playbooks(example):
    example.sync()
    example.edit_lock(lambda lock: lock.update(playbooks={}))
    finding(example.check(), "copies.lock.json", "no playbook")


def test_check_reports_missing_lock(example):
    finding(example.check(), "copies.lock.json", "missing")


def test_check_reports_link_lock(example, tmp_path):
    example.sync()
    original = tmp_path / "original.lock"
    example.lock.rename(original)
    example.lock.symlink_to(original)
    finding(example.check(), "copies.lock.json", "symlink")


@pytest.mark.parametrize(
    "value",
    [
        [],
        {},
        {"schema": "wrong", "playbooks": {}},
        {"schema": "keel-playbook-copies/1", "playbooks": {"alpha": []}},
    ],
)
def test_check_reports_bad_lock_shape(example, value):
    example.sync()
    dump(example.lock, value)
    finding(example.check(), "copies.lock.json", "shape")


def test_check_reports_bad_lock_json(example):
    example.sync()
    example.lock.write_bytes(b"bad JSON")
    finding(example.check(), "copies.lock.json", "JSON")


def test_check_reports_pinned_playbook_missing_from_lock(example):
    example.sync()
    finding(
        example.check(pins={**example.pins, "beta": example.pins["alpha"]}),
        "beta",
        "copies.lock.json",
        "missing",
    )


def test_check_reports_recorded_playbook_without_pin(example):
    example.sync()
    finding(example.check(pins={}), "alpha", "copies.lock.json", "no pin")


def test_check_reports_digest_difference(example):
    example.sync()
    example.edit_lock(lambda lock: lock["playbooks"]["alpha"].update(digest="0" * 64))
    finding(example.check(), "alpha", "copies.lock.json", "digest", "pin")


def test_check_reports_recorded_file_set_difference(example):
    example.sync()
    finding(
        example.check(pins={"alpha": {"digest": example.pin, "files": ["first.bin"]}}),
        "alpha",
        "nested/second.txt",
        "file set",
    )


@pytest.mark.parametrize(
    ("name", "value", "reason"),
    [
        ("../escape", "a" * 64, "inside root"),
        ("/outside", "a" * 64, "inside root"),
        ("a/../escape", "a" * 64, "inside root"),
        ("a\\b", "a" * 64, "inside root"),
        ("valid.txt", "bad", "64-hex"),
        ("valid.txt", 3, "64-hex"),
    ],
)
def test_check_reports_invalid_lock_file_entry(example, name, value, reason):
    example.sync()
    example.edit_lock(
        lambda lock: lock["playbooks"]["alpha"]["files"].update({name: value})
    )
    finding(example.check(), "alpha", repr(name), reason)


def test_check_reports_duplicate_path_ownership(example):
    example.sync()
    example.edit_lock(
        lambda lock: lock["playbooks"].update(beta=lock["playbooks"]["alpha"].copy())
    )
    finding(example.check(), "alpha", "beta", "first.bin", "two playbooks")


@pytest.mark.parametrize("change", ["missing", "symlink", "directory", "changed"])
def test_check_reports_copy_problem(example, tmp_path, change):
    example.sync()
    target = example.destination / "first.bin"
    target.unlink()
    if change == "symlink":
        outside = tmp_path / "outside"
        outside.write_bytes(example.payloads["first.bin"])
        target.symlink_to(outside)
    elif change == "directory":
        target.mkdir()
    elif change == "changed":
        target.write_bytes(b"different")
    reason = "plain file" if change == "directory" else change
    finding(example.check(), "alpha", "first.bin", reason)


def test_check_reports_link_in_copy_parent(example):
    example.sync()
    nested = example.destination / "nested"
    moved = example.root / "moved"
    nested.rename(moved)
    nested.symlink_to(moved, target_is_directory=True)
    finding(example.check(), "alpha", "nested/second.txt", "symlink")


@pytest.mark.parametrize("name", ["extra.txt", "__pycache__/extra.pyc", ".hidden"])
def test_check_reports_every_unrecorded_file_in_copy_folder(example, name):
    example.sync()
    extra = example.destination / name
    extra.parent.mkdir(parents=True, exist_ok=True)
    extra.write_bytes(b"unrecorded")
    finding(example.check(), "alpha", name, "not recorded")


def test_check_reports_unrecorded_link_without_following_it(example, tmp_path):
    example.sync()
    (example.destination / "extra").symlink_to(tmp_path, target_is_directory=True)
    finding(example.check(), "alpha", "extra", "not recorded")


def test_check_returns_all_independent_problems(example):
    example.sync()
    (example.destination / "first.bin").unlink()
    (example.destination / "nested/second.txt").write_bytes(b"changed")
    (example.destination / "extra.txt").write_bytes(b"extra")
    result = example.check(pins={"alpha": {"digest": "0" * 64, "files": example.files}})
    for words in [
        ("first.bin", "missing"),
        ("second.txt", "changed"),
        ("extra.txt", "not recorded"),
        ("copies.lock.json", "digest"),
    ]:
        finding(result, "alpha", *words)


@pytest.mark.parametrize(
    "pin",
    [
        {"digest": "bad", "files": ["first.bin"]},
        {"digest": "a" * 64, "files": []},
        {"digest": "a" * 64, "files": ["../escape"]},
        [],
    ],
)
def test_check_reports_malformed_pin(example, pin):
    example.sync()
    finding(example.check(pins={"alpha": pin}), "alpha", "pin")


def test_cli_sync_uses_explicit_arguments(example, capsys):
    code = copies.main(
        [
            "sync",
            "--vault",
            str(example.vault),
            "--id",
            "alpha",
            "--digest",
            example.pin,
            "--file",
            "first.bin",
            "--root",
            str(example.root),
            "--copies-dir",
            example.copies_dir,
            "--lock",
            example.lock_path,
        ]
    )
    assert code is ExitCode.SUCCESS
    assert "1 files" in capsys.readouterr().out


def test_cli_check_uses_pins_json_and_prints_comparison_counts(
    example, tmp_path, capsys
):
    example.sync()
    pins = tmp_path / "pins.json"
    dump(pins, example.pins)
    shutil.rmtree(example.vault)
    code = copies.main(
        [
            "check",
            "--pins",
            str(pins),
            "--root",
            str(example.root),
            "--copies-dir",
            example.copies_dir,
            "--lock",
            example.lock_path,
        ]
    )
    assert code is ExitCode.SUCCESS
    assert "Compared 2 files of 1 playbooks." in capsys.readouterr().out


def test_cli_check_reports_findings_with_failure_exit(example, tmp_path, capsys):
    pins = tmp_path / "pins.json"
    dump(pins, example.pins)
    code = copies.main(
        [
            "check",
            "--pins",
            str(pins),
            "--root",
            str(example.root),
            "--copies-dir",
            example.copies_dir,
            "--lock",
            example.lock_path,
        ]
    )
    assert code is ExitCode.FAILURE
    assert "missing" in capsys.readouterr().err


def test_cli_check_refuses_a_pins_file_that_is_a_fifo_without_opening_it(
    example, tmp_path, capsys
):
    pins = tmp_path / "pins.json"
    os.mkfifo(str(pins))
    # An alarm turns a blocking open into a failure instead of a stuck run.
    signal.signal(signal.SIGALRM, lambda *_: pytest.fail("the pins file was opened"))
    signal.alarm(10)
    try:
        code = copies.main(
            [
                "check",
                "--pins",
                str(pins),
                "--root",
                str(example.root),
                "--copies-dir",
                example.copies_dir,
                "--lock",
                example.lock_path,
            ]
        )
    finally:
        signal.alarm(0)
        signal.signal(signal.SIGALRM, signal.SIG_DFL)
    assert code is ExitCode.USAGE
    assert "regular file" in capsys.readouterr().err


def test_cli_check_refuses_a_pins_file_that_repeats_a_member(example, tmp_path, capsys):
    pins = tmp_path / "pins.json"
    pins.write_text('{"alpha": {}, "alpha": {}}', encoding="utf-8")
    code = copies.main(
        [
            "check",
            "--pins",
            str(pins),
            "--root",
            str(example.root),
            "--copies-dir",
            example.copies_dir,
            "--lock",
            example.lock_path,
        ]
    )
    assert code is ExitCode.USAGE
    assert "twice" in capsys.readouterr().err


def test_cli_sync_reports_refusal_with_usage_exit(example, capsys):
    before = snapshot(example.root)
    code = copies.main(
        [
            "sync",
            "--vault",
            str(example.vault),
            "--id",
            "alpha",
            "--digest",
            "bad",
            "--file",
            "first.bin",
            "--root",
            str(example.root),
            "--copies-dir",
            example.copies_dir,
            "--lock",
            example.lock_path,
        ]
    )
    assert code is ExitCode.USAGE
    assert snapshot(example.root) == before
    assert "digest" in capsys.readouterr().err


def test_cli_missing_arguments_return_usage_without_exiting(capsys):
    assert copies.main(["sync"]) is ExitCode.USAGE
    assert "required" in capsys.readouterr().err


def test_cli_help_returns_success_without_exiting(capsys):
    assert copies.main(["--help"]) is ExitCode.SUCCESS
    assert "sync" in capsys.readouterr().out


def test_check_reports_files_in_entirely_unrecorded_playbook_folder(example):
    example.sync()
    extra = example.root / example.copies_dir / "beta/extra.txt"
    extra.parent.mkdir()
    extra.write_bytes(b"invented unrecorded playbook")
    finding(example.check(), "beta", "extra.txt", "not recorded")


def test_check_keeps_checking_files_when_lock_digest_is_malformed(example):
    example.sync()
    example.edit_lock(lambda lock: lock["playbooks"]["alpha"].update(digest="bad"))
    (example.destination / "first.bin").write_bytes(b"changed")
    result = example.check()
    finding(result, "alpha", "copies.lock.json", "shape")
    finding(result, "alpha", "first.bin", "changed")


def test_check_keeps_checking_files_when_lock_schema_is_wrong(example):
    example.sync()
    example.edit_lock(lambda lock: lock.update(schema="wrong"))
    (example.destination / "first.bin").unlink()
    result = example.check()
    finding(result, "copies.lock.json", "shape")
    finding(result, "alpha", "first.bin", "missing")


def test_check_checks_existence_even_when_recorded_hash_is_malformed(example):
    example.sync()
    name = f"{example.copies_dir}/alpha/first.bin"
    example.edit_lock(
        lambda lock: lock["playbooks"]["alpha"]["files"].update({name: "bad"})
    )
    (example.destination / "first.bin").unlink()
    result = example.check()
    finding(result, "alpha", "first.bin", "64-hex")
    finding(result, "alpha", "first.bin", "missing")


def test_sync_treats_repeated_pinned_file_as_one_copy(example):
    example.sync(pinned_files=["first.bin", "first.bin"])
    assert (
        len(json.loads(example.lock.read_bytes())["playbooks"]["alpha"]["files"]) == 1
    )


def test_sync_manifest_can_cover_unpinnable_hidden_file_name(example):
    name = ".private notes"
    (example.folder / name).write_bytes(b"hidden example")
    example.manifest["files"][name] = {
        "mode": "100644",
        "sha256": sha(b"hidden example"),
    }
    example.save_manifest()
    example.sync(pinned_digest=example.manifest["digest"])
    assert not (example.destination / name).exists()


def test_sync_refuses_manifest_table_that_cannot_be_encoded_as_utf8(example):
    example.manifest["files"]["hidden.txt"]["mode"] = "\ud800"
    dump(example.folder / "playbook.json", example.manifest)
    refused(example, "playbook.json", "UTF-8")


@pytest.mark.parametrize("field", ["card.json", "playbook.json"])
def test_sync_refuses_json_encoded_other_than_utf8(example, field):
    path = example.folder / field
    path.write_bytes(path.read_text(encoding="utf-8").encode("utf-16"))
    refused(example, field, "UTF-8")


@pytest.mark.parametrize(
    ("name", "value"),
    [("../escape", "a" * 64), ("valid.txt", "wrong"), ("valid.txt", 1)],
)
def test_sync_refuses_invalid_existing_lock_file_entry(example, name, value):
    example.sync()
    example.edit_lock(
        lambda lock: lock["playbooks"]["alpha"]["files"].update({name: value})
    )
    refused(example, repr(name), "shape")


def test_sync_refuses_existing_lock_with_duplicate_ownership(example):
    example.sync()
    example.edit_lock(
        lambda lock: lock["playbooks"].update(beta=lock["playbooks"]["alpha"].copy())
    )
    refused(example, "first.bin", "alpha", "beta", "two playbooks")


def test_sync_accepts_already_missing_stale_recorded_file(example):
    example.sync()
    (example.destination / "nested/second.txt").unlink()
    example.sync(pinned_files=["first.bin"])
    assert list(
        json.loads(example.lock.read_bytes())["playbooks"]["alpha"]["files"]
    ) == [f"{example.copies_dir}/alpha/first.bin"]


def test_sync_refuses_symlink_tree_root(example, tmp_path):
    alias = tmp_path / "alias"
    alias.symlink_to(example.root, target_is_directory=True)
    refused(example, "root", "symlink", root=alias)


def test_check_reports_symlink_tree_root(example, tmp_path):
    example.sync()
    alias = tmp_path / "alias"
    alias.symlink_to(example.root, target_is_directory=True)
    finding(example.check(root=alias), "root", "symlink")


def test_check_reports_symlink_lock_parent(example):
    example.sync()
    parent = example.lock.parent
    moved = parent.with_name("moved-state")
    parent.rename(moved)
    parent.symlink_to(moved, target_is_directory=True)
    finding(example.check(), "copies.lock.json", "symlink")


def test_check_reports_bad_pins_container(example):
    example.sync()
    finding(example.check(pins=[]), "<pins>", "mapping")


@pytest.mark.parametrize("playbook", ["alpha", "beta"])
def test_sync_refuses_lock_inside_a_copy_folder(example, playbook):
    refused(
        example,
        "lock.json",
        "copy folder",
        lock_path=f"{example.copies_dir}/{playbook}/lock.json",
    )


@pytest.mark.parametrize(
    "recorded",
    [
        "README.md",
        "src/mod.py",
        "artifacts/copies/beta/first.bin",
        "artifacts/copies/alphabet/first.bin",
    ],
)
def test_sync_refuses_a_lock_path_outside_its_playbooks_copy_folder(example, recorded):
    example.sync()
    victim = example.root / recorded
    victim.parent.mkdir(parents=True, exist_ok=True)
    victim.write_bytes(b"not a copy")
    example.edit_lock(
        lambda lock: lock["playbooks"]["alpha"]["files"].update(
            {recorded: sha(b"not a copy")}
        )
    )
    refused(example, recorded, "alpha", "copy folder", pinned_files=["first.bin"])
    assert victim.read_bytes() == b"not a copy"


def test_sync_refuses_another_playbooks_lock_path_outside_its_copy_folder(example):
    example.sync()
    other = {"digest": "a" * 64, "files": {"elsewhere/file.txt": "b" * 64}}
    example.edit_lock(lambda lock: lock["playbooks"].update({"beta": other}))
    refused(example, "beta", "elsewhere/file.txt", "copy folder")


def test_sync_refuses_recorded_copies_after_the_copies_directory_moved(example):
    example.sync()
    refused(
        example,
        "alpha",
        "artifacts/copies/alpha/first.bin",
        "copy folder",
        copies_dir="moved",
    )
    assert (example.destination / "first.bin").read_bytes() == example.payloads[
        "first.bin"
    ]


# A file with a second name is one set of bytes under two paths, and the other
# path can be anywhere on the file system, so a write into it is a write there.
@pytest.mark.parametrize("other", ["tree/README.md", "elsewhere.txt"])
def test_sync_refuses_a_copy_that_has_another_name(example, tmp_path, other):
    example.sync()
    twin = tmp_path / other
    twin.write_bytes(b"never a copy\n")
    copy = example.destination / "first.bin"
    copy.unlink()
    os.link(twin, copy)
    refused(example, "alpha", "artifacts/copies/alpha/first.bin", "another name")
    assert twin.read_bytes() == b"never a copy\n"


def test_sync_refuses_a_copy_with_another_name_even_when_its_bytes_match(
    example, tmp_path
):
    example.sync()
    os.link(example.destination / "first.bin", tmp_path / "twin.bin")
    refused(example, "alpha", "artifacts/copies/alpha/first.bin", "another name")


def test_sync_refuses_a_lock_temp_file_that_has_another_name(example):
    readme = example.root / "README.md"
    readme.write_bytes(b"never a copy\n")
    example.lock.parent.mkdir(parents=True)
    os.link(readme, example.root / (example.lock_path + ".tmp"))
    refused(example, "copies.lock.json.tmp", "another name")
    assert readme.read_bytes() == b"never a copy\n"


def test_sync_removes_only_the_copy_name_of_a_stale_file_with_another_name(
    example, tmp_path
):
    example.sync()
    twin = tmp_path / "twin.txt"
    os.link(example.destination / "nested" / "second.txt", twin)
    example.card["reveal"] = ["first.bin"]
    example.save_card()
    example.sync(pinned_files=["first.bin"])
    assert not (example.destination / "nested" / "second.txt").exists()
    assert twin.read_bytes() == example.payloads["nested/second.txt"]


# Balanced, so the nesting is the only thing wrong with it: a decoder that could
# read this depth would return a list, and these cases would then fail.
_TOO_DEEP = b"[" * 200_000 + b"]" * 200_000


@pytest.mark.parametrize("name", ["card.json", "playbook.json"])
def test_sync_refuses_vault_json_nested_too_deep_to_read(example, name):
    (example.folder / name).write_bytes(_TOO_DEEP)
    refused(example, name, "nests too deep")


def test_sync_refuses_lock_nested_too_deep_to_read(example):
    example.lock.parent.mkdir(parents=True)
    example.lock.write_bytes(_TOO_DEEP)
    refused(example, "copies.lock.json", "nests too deep")


def test_check_reports_lock_nested_too_deep_to_read(example):
    example.sync()
    example.lock.write_bytes(_TOO_DEEP)
    finding(example.check(), "copies.lock.json", "nests too deep")


def test_cli_check_reports_pins_nested_too_deep_with_usage_exit(
    example, tmp_path, capsys
):
    example.sync()
    pins = tmp_path / "pins.json"
    pins.write_bytes(_TOO_DEEP)
    code = copies.main(
        [
            "check",
            "--pins",
            str(pins),
            "--root",
            str(example.root),
            "--copies-dir",
            example.copies_dir,
            "--lock",
            example.lock_path,
        ]
    )
    assert code is ExitCode.USAGE
    assert "nests too deep" in capsys.readouterr().err


def test_cli_help_word_where_a_value_belongs_is_a_usage_error(
    example, tmp_path, capsys
):
    example.sync()
    pins = tmp_path / "pins.json"
    dump(pins, example.pins)
    code = copies.main(
        [
            "check",
            "--root",
            str(example.root),
            "--copies-dir",
            example.copies_dir,
            "--lock",
            "-h",
            "--pins",
            str(pins),
        ]
    )
    assert code is ExitCode.USAGE
    assert "--lock" in capsys.readouterr().err


def test_cli_help_word_given_as_a_value_is_checked_as_that_value(
    example, tmp_path, capsys
):
    example.sync()
    pins = tmp_path / "pins.json"
    dump(pins, example.pins)
    code = copies.main(
        [
            "check",
            "--root",
            str(example.root),
            "--copies-dir",
            example.copies_dir,
            "--lock=-h",
            "--pins",
            str(pins),
        ]
    )
    assert code is ExitCode.FAILURE
    assert "path '-h': file is missing or unreadable" in capsys.readouterr().err


def test_cli_help_after_complete_arguments_prints_help_and_syncs_nothing(
    example, capsys
):
    before = snapshot(example.root)
    code = copies.main(
        [
            "sync",
            "--vault",
            str(example.vault),
            "--id",
            "alpha",
            "--digest",
            example.pin,
            "--file",
            "first.bin",
            "--root",
            str(example.root),
            "--copies-dir",
            example.copies_dir,
            "--lock",
            example.lock_path,
            "--help",
        ]
    )
    assert code is ExitCode.SUCCESS
    assert "--copies-dir" in capsys.readouterr().out
    assert snapshot(example.root) == before


@pytest.mark.parametrize("command", ["sync", "check"])
def test_cli_subcommand_help_needs_no_other_argument(command, capsys):
    assert copies.main([command, "-h"]) is ExitCode.SUCCESS
    assert "--copies-dir" in capsys.readouterr().out


def label_files(example, target="AGENT.md"):
    folder = example.root / example.copies_dir
    (folder / "README.md").write_text("labels\n", encoding="utf-8")
    (folder / "AGENT.md").write_text("rules\n", encoding="utf-8")
    (folder / "CLAUDE.md").symlink_to(target)
    return folder


def test_check_accepts_the_label_files_beside_a_synced_playbook(example):
    example.sync()
    label_files(example)
    result = example.check()
    assert result.problems == ()
    assert result.files_compared == 2


@pytest.mark.parametrize("target", ["README.md", "../elsewhere.md", "alpha/first.bin"])
def test_check_reports_a_claude_link_that_does_not_point_at_agent_md(example, target):
    example.sync()
    label_files(example, target)
    finding(example.check(), "CLAUDE.md")


def test_check_reports_any_other_symlink_in_the_copies_directory(example):
    example.sync()
    folder = label_files(example)
    (folder / "NOTES.md").symlink_to("AGENT.md")
    result = example.check()
    finding(result, "NOTES.md")
    assert not any("'CLAUDE.md'" in item for item in result.problems)


def test_check_reports_a_claude_directory_in_the_copies_directory(example):
    example.sync()
    label_files(example)
    (example.root / example.copies_dir / "CLAUDE.md").unlink()
    (example.root / example.copies_dir / "CLAUDE.md").mkdir()
    (example.root / example.copies_dir / "CLAUDE.md" / "x.txt").write_text("x")
    finding(example.check(), "CLAUDE.md")


def write_config(example, *, pins=True):
    block = {"copies_dir": example.copies_dir, "lock": example.lock_path}
    block["pins"] = example.pins if pins else {}
    (example.root / "config").mkdir(exist_ok=True)
    dump(example.root / "config" / "project.json", {"playbook_copies": block})


def test_cli_sync_and_check_read_paths_and_pins_from_config(example, capsys):
    write_config(example)
    sync = ["sync", "--root", str(example.root), "--config", "--id", "alpha"]
    assert copies.main([*sync, "--vault", str(example.vault)]) is ExitCode.SUCCESS
    assert "2 files" in capsys.readouterr().out
    shutil.rmtree(example.vault)
    assert copies.main(["check", "--root", str(example.root), "--config"]) is (
        ExitCode.SUCCESS
    )
    assert "Compared 2 files of 1 playbooks." in capsys.readouterr().out


def test_cli_check_from_config_with_no_pin_fails(example, capsys):
    write_config(example, pins=False)
    code = copies.main(["check", "--root", str(example.root), "--config"])
    assert code is ExitCode.FAILURE
    assert "no pin given" in capsys.readouterr().err


def test_cli_config_sync_of_an_id_with_no_pin_is_a_usage_error(example, capsys):
    write_config(example)
    before = snapshot(example.root)
    code = copies.main(
        ["sync", "--root", str(example.root), "--config", "--id", "beta"]
        + ["--vault", str(example.vault)]
    )
    assert code is ExitCode.USAGE
    assert snapshot(example.root) == before
    assert "beta" in capsys.readouterr().err


@pytest.mark.parametrize(
    "extra",
    [["--lock", "x.json"], ["--copies-dir", "x"], ["--pins", "p.json"]],
    ids=str,
)
def test_cli_config_refuses_an_explicit_path_beside_it(example, extra, capsys):
    write_config(example)
    code = copies.main(["check", "--root", str(example.root), "--config", *extra])
    assert code is ExitCode.USAGE
    assert "--config" in capsys.readouterr().err


def test_cli_config_refuses_a_sync_that_names_a_pin_beside_it(example, capsys):
    write_config(example)
    code = copies.main(
        ["sync", "--root", str(example.root), "--config", "--id", "alpha"]
        + ["--vault", str(example.vault), "--digest", example.pin]
    )
    assert code is ExitCode.USAGE
    assert "--config" in capsys.readouterr().err


@pytest.mark.parametrize("command", ["check", "sync"])
def test_cli_without_config_still_requires_every_explicit_argument(
    example, command, capsys
):
    extra = ["--vault", str(example.vault), "--id", "alpha"] * (command == "sync")
    code = copies.main([command, "--root", str(example.root), *extra])
    assert code is ExitCode.USAGE
    assert "required" in capsys.readouterr().err


def test_cli_config_the_loader_refuses_is_a_config_exit(example, capsys):
    (example.root / "config").mkdir()
    (example.root / "config" / "project.json").write_text("{not json")
    code = copies.main(["check", "--root", str(example.root), "--config"])
    assert code is ExitCode.CONFIG
    assert "project.json" in capsys.readouterr().err
