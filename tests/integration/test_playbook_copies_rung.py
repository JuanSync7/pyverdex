"""
title: Integration — pin, sync, check, tamper, check red, sync restores, sync again changes nothing
kind: tests
layer: n/a
summary: One rung of the playbook-copies ladder on a tmp_path project and an invented vault, driven through scripts/playbook_copies.py with --config as the make targets run it. A pin in config/project.json and a sync write the copies and the lock; check is green and compares every file; one changed byte makes check red and names the file; a second sync restores the pinned bytes; a third sync, with the copies already right, leaves every byte of the tree and the lock as it was. The vault is invented, so no live vault is read.
"""

import hashlib
import json
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))

import playbook_copies  # noqa: E402
from exit_codes import ExitCode  # noqa: E402

pytestmark = pytest.mark.integration

_FILES = {"rules.md": b"# Rules\r\nkeep this\n", "nested/tool.py": b"print(1)\n"}


def _sha(data):
    return hashlib.sha256(data).hexdigest()


def _snapshot(root):
    return {
        p.relative_to(root).as_posix(): p.read_bytes()
        for p in sorted(root.rglob("*"))
        if p.is_file()
    }


def _invented_vault(vault):
    folder = vault / "Playbooks" / "alpha"
    (folder / "nested").mkdir(parents=True)
    for name, data in _FILES.items():
        (folder / name).write_bytes(data)
    table = {name: {"mode": "100644", "sha256": _sha(d)} for name, d in _FILES.items()}
    lines = "".join(
        "%s\t%s\t%s\n" % (name, row["mode"], row["sha256"])
        for name, row in sorted(table.items())
    )
    digest = _sha(lines.encode("utf-8"))
    manifest = {
        "schema": "playbook/1",
        "id": "alpha",
        "commit": "invented-commit",
        "files": table,
        "digest": digest,
        "rules": {},
    }
    (folder / "playbook.json").write_text(json.dumps(manifest), encoding="utf-8")
    card = {"status": "published", "reveal": sorted(_FILES)}
    (folder / "card.json").write_text(json.dumps(card), encoding="utf-8")
    return digest


def _run(root, command, *more):
    return playbook_copies.main([command, "--root", str(root), "--config", *more])


def test_a_pinned_playbook_syncs_checks_red_on_a_changed_byte_and_syncs_back(
    tmp_path, capsys
):
    vault, root = tmp_path / "vault", tmp_path / "project"
    root.mkdir()
    digest = _invented_vault(vault)
    block = {
        "copies_dir": "playbooks",
        "lock": "playbooks/playbooks.lock.json",
        "pins": {"alpha": {"digest": digest, "files": sorted(_FILES)}},
    }
    (root / "config").mkdir()
    (root / "config" / "project.json").write_text(
        json.dumps({"playbook_copies": block}), encoding="utf-8"
    )
    sync = ("--vault", str(vault), "--id", "alpha")

    assert _run(root, "sync", *sync) is ExitCode.SUCCESS
    assert _run(root, "check") is ExitCode.SUCCESS
    assert "Compared 2 files of 1 playbooks." in capsys.readouterr().out

    copy = root / "playbooks" / "alpha" / "nested" / "tool.py"
    assert copy.read_bytes() == _FILES["nested/tool.py"]
    copy.write_bytes(b"print(2)\n")
    assert _run(root, "check") is not ExitCode.SUCCESS
    assert "nested/tool.py" in capsys.readouterr().err

    assert _run(root, "sync", *sync) is ExitCode.SUCCESS
    assert copy.read_bytes() == _FILES["nested/tool.py"]
    assert _run(root, "check") is ExitCode.SUCCESS

    settled = _snapshot(root)
    assert _run(root, "sync", *sync) is ExitCode.SUCCESS
    assert _snapshot(root) == settled
