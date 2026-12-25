"""
title: Integration — every format has one owner file or a written reason it has none
kind: tests
layer: n/a
summary: The gate test for config/project.json `format_owners`, judged in process by scripts/format_owners.py. The closed list is the eight formats CMP-29.S3 names; each is listed under `owners` (the dotted config key that holds its owner file's path) or under `reasons` (why it has none yet), never both and never neither, and an id outside the list is refused. An owner key must resolve to a non-empty repo-relative path, the file must be readable JSON through scripts/config_loader.py, and no two formats may share a file. The unit cases pin each refusal on a made-up manifest, an empty block fails every format, and one case judges this tree. It does not judge a file's content: each owner file's own reader does that.
"""

import json
import os
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(_ROOT / "scripts"))

import config_loader  # noqa: E402
import format_owners as fo  # noqa: E402

_FILES = {
    "config/a/a.schema.json": {"title": "a"},
    "config/b/b.schema.json": {"title": "b"},
}


def _manifest(owners, reasons):
    """A manifest whose two keys point at the two files above."""
    return {
        "a": {"schema": "config/a/a.schema.json"},
        "b": {"schema": "config/b/b.schema.json"},
        "format_owners": {"owners": owners, "reasons": reasons},
    }


def _read(files=None):
    table = _FILES if files is None else files

    def read(relpath):
        if relpath not in table:
            raise config_loader.ConfigAbsent(relpath, [relpath + " does not exist"])
        return table[relpath]

    return read


def _good():
    ids = list(fo.FORMATS)
    owners = {ids[0]: "a.schema", ids[1]: "b.schema"}
    reasons = dict.fromkeys(ids[2:], "no file yet, it lives in a module")
    return _manifest(owners, reasons), ids


def test_the_closed_list_is_the_eight_formats_the_slice_names():
    assert sorted(fo.FORMATS) == sorted(
        [
            "agent-surface",
            "document-frontmatter",
            "eval-case",
            "eval-report",
            "gate-record",
            "module-header",
            "tool-spec",
            "traceability-matrix",
        ]
    )


def test_a_manifest_that_lists_every_format_once_is_clean():
    manifest, _ = _good()
    assert fo.judge(manifest, _read()) == []


def test_a_format_named_as_owner_and_as_reason_is_refused():
    manifest, ids = _good()
    manifest["format_owners"]["reasons"][ids[0]] = "also a reason"
    found = fo.judge(manifest, _read())
    assert len(found) == 1 and ids[0] in found[0] and "both" in found[0], found


def test_a_format_named_in_neither_map_is_refused():
    manifest, ids = _good()
    del manifest["format_owners"]["reasons"][ids[-1]]
    found = fo.judge(manifest, _read())
    assert len(found) == 1 and ids[-1] in found[0] and "neither" in found[0], found


def test_an_id_outside_the_closed_list_is_refused_in_either_map():
    manifest, _ = _good()
    manifest["format_owners"]["owners"]["not-a-format"] = "a.schema"
    manifest["format_owners"]["reasons"]["also-not"] = "a reason"
    found = fo.judge(manifest, _read())
    assert any("not-a-format" in line for line in found), found
    assert any("also-not" in line for line in found), found


def test_an_empty_block_fails_every_format_and_never_passes_over_zero():
    found = fo.judge(_manifest({}, {}), _read())
    assert len(found) == len(fo.FORMATS), found
    for format_id in fo.FORMATS:
        assert any(format_id in line for line in found)


@pytest.mark.parametrize("reason", ["", "   ", None, 3, ["x"]])
def test_a_reason_that_is_not_a_written_sentence_is_refused(reason):
    manifest, ids = _good()
    manifest["format_owners"]["reasons"][ids[-1]] = reason
    found = fo.judge(manifest, _read())
    assert len(found) == 1 and ids[-1] in found[0], found


def test_an_owner_key_that_names_nothing_in_the_manifest_is_refused():
    manifest, ids = _good()
    manifest["format_owners"]["owners"][ids[0]] = "a.missing"
    found = fo.judge(manifest, _read())
    assert len(found) == 1 and "a.missing" in found[0] and ids[0] in found[0], found


@pytest.mark.parametrize("value", ["", 7, None, ["x"], {"x": 1}])
def test_an_owner_key_whose_value_is_not_a_path_is_refused(value):
    manifest, ids = _good()
    manifest["a"]["schema"] = value
    found = fo.judge(manifest, _read())
    assert len(found) == 1 and "a.schema" in found[0], found


@pytest.mark.parametrize("path", ["/etc/x.json", "../x.json", "config/../../x.json"])
def test_an_owner_path_that_leaves_the_repository_is_refused(path):
    manifest, _ = _good()
    manifest["a"]["schema"] = path
    found = fo.judge(manifest, _read({path: {}, "config/b/b.schema.json": {}}))
    assert len(found) == 1 and "a.schema" in found[0], found


def test_an_owner_file_that_cannot_be_read_is_refused_naming_file_and_key():
    manifest, _ = _good()
    found = fo.judge(manifest, _read({"config/b/b.schema.json": {}}))
    assert len(found) == 1, found
    assert "config/a/a.schema.json" in found[0] and "a.schema" in found[0], found


def test_a_file_that_does_not_parse_is_refused(tmp_path):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "bad.json").write_text("{not json")
    with pytest.raises(config_loader.ConfigError):
        config_loader.read(str(tmp_path), "config/bad.json")
    manifest, _ = _good()
    manifest["a"]["schema"] = "config/bad.json"

    def read(relpath):
        return config_loader.read(str(tmp_path), relpath)

    found = fo.judge(manifest, read)
    assert len(found) >= 1 and any("config/bad.json" in line for line in found), found


def test_two_formats_that_share_one_file_are_refused():
    manifest, ids = _good()
    manifest["b"]["schema"] = "./config/a/a.schema.json"
    found = fo.judge(manifest, _read({"config/a/a.schema.json": {}}))
    assert len(found) == 1, found
    assert ids[0] in found[0] and ids[1] in found[0] and "share" in found[0], found


def test_a_block_that_is_not_an_object_is_refused_by_the_loader(tmp_path):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "project.json").write_text(
        json.dumps({"format_owners": {"owners": [], "reasons": {}}})
    )
    with pytest.raises(config_loader.ConfigError):
        fo.load(str(tmp_path))


def test_a_manifest_with_no_block_is_refused_by_the_loader(tmp_path):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "project.json").write_text("{}")
    with pytest.raises(config_loader.ConfigError):
        fo.load(str(tmp_path))


def test_this_tree_lists_every_format_once_and_every_owner_file_reads():
    root = str(_ROOT)
    manifest = config_loader.read(root)
    findings = fo.judge(manifest, lambda rel: config_loader.read(root, rel))
    assert findings == [], findings
    owners, reasons = fo.load(root)
    assert sorted(set(owners) | set(reasons)) == sorted(fo.FORMATS)
    assert not set(owners) & set(reasons)
    # A pass over no owner file would prove nothing.
    assert len(owners) >= 6, owners
    assert owners["module-header"] == "module_header.schema", owners
    assert "module-header" not in reasons, reasons
    assert fo.check(root) == []


def _tree(tmp_path, first, second):
    """A repository on disk whose manifest gives the first two formats the owner
    paths *first* and *second* and every other format a reason."""
    manifest, _ = _good()
    manifest["a"]["schema"] = first
    manifest["b"]["schema"] = second
    (tmp_path / "config").mkdir(exist_ok=True)
    (tmp_path / "config" / "project.json").write_text(json.dumps(manifest))
    return str(tmp_path)


@pytest.mark.parametrize("path", ["C:/owner.json", "C:owner.json", "c:\\x.json"])
def test_a_drive_letter_path_is_refused_as_the_loader_refuses_it(path):
    assert not config_loader.is_repo_path(path)
    manifest, _ = _good()
    manifest["a"]["schema"] = path
    found = fo.judge(manifest, _read({path: {}, "config/b/b.schema.json": {}}))
    assert len(found) == 1 and "a.schema" in found[0], found


def test_the_gate_takes_a_path_the_loader_takes():
    for path in ("config/a.json", "./config/a.json"):
        assert config_loader.is_repo_path(path)
    manifest, _ = _good()
    manifest["a"]["schema"] = "./config/a/a.schema.json"
    assert fo.judge(manifest, _read()) == []


def test_a_symlink_to_another_formats_file_is_a_shared_file(tmp_path):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "one.json").write_text("{}")
    os.symlink("one.json", str(tmp_path / "config" / "alias.json"))
    root = _tree(tmp_path, "config/one.json", "config/alias.json")
    found = fo.check(root)
    assert len(found) == 1 and "share" in found[0], found


def test_a_hard_link_to_another_formats_file_is_a_shared_file(tmp_path):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "one.json").write_text("{}")
    os.link(
        str(tmp_path / "config" / "one.json"), str(tmp_path / "config" / "two.json")
    )
    root = _tree(tmp_path, "config/one.json", "config/two.json")
    found = fo.check(root)
    assert len(found) == 1 and "share" in found[0], found


def test_a_symlink_to_a_file_of_its_own_inside_the_root_is_clean(tmp_path):
    (tmp_path / "config").mkdir()
    (tmp_path / "config" / "one.json").write_text("{}")
    (tmp_path / "config" / "two.json").write_text("{}")
    os.symlink("two.json", str(tmp_path / "config" / "alias.json"))
    root = _tree(tmp_path, "config/one.json", "config/alias.json")
    assert fo.check(root) == []


def test_an_owner_path_that_leaves_the_root_through_a_symlink_is_refused(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "elsewhere.json").write_text("{}")
    repo = tmp_path / "repo"
    (repo / "config").mkdir(parents=True)
    (repo / "config" / "two.json").write_text("{}")
    os.symlink(str(outside / "elsewhere.json"), str(repo / "config" / "out.json"))
    root = _tree(repo, "config/out.json", "config/two.json")
    found = fo.check(root)
    assert len(found) == 1 and "a.schema" in found[0], found
    assert "outside" in found[0] and "config/out.json" in found[0], found


def test_an_owner_path_with_nul_is_refused_before_identity(tmp_path):
    manifest, ids = _good()
    manifest["a"]["schema"] = "config/a\x00b.json"

    def identify(rel):
        assert "\x00" not in rel
        return rel

    found = fo.judge(manifest, _read(), identify)
    assert any(ids[0] in line and "path" in line for line in found), found


def test_the_identity_of_a_path_with_nul_is_a_typed_refusal(tmp_path):
    with pytest.raises(config_loader.ConfigUnreadable, match="NUL"):
        fo._identity(str(tmp_path))("config/a\x00b.json")


def test_an_existing_agent_surface_owner_cannot_be_excused():
    manifest, ids = _good()
    name = "agent-surface"
    manifest["agent_surface"] = {"schema": "config/a/a.schema.json"}
    manifest["format_owners"]["owners"].pop(name, None)
    manifest["format_owners"]["reasons"][name] = "an old reason with no owner key"
    assert any(name in line for line in fo.judge(manifest, _read()))
