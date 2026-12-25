"""
title: Unit — fragment publication preserves its sources
kind: tests
layer: n/a
summary: Scratch fragment sets refuse outputs within source folders or aliasing source files before publication; ordinary assembly is a fixed point.
"""

import json
import shutil
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))

import assemble_fragments as af  # noqa: E402
from exit_codes import ExitCode  # noqa: E402

pytestmark = pytest.mark.unit


def _project(root, output):
    folder = root / "docs/reference/example.d"
    table = folder / "entries"
    table.mkdir(parents=True)
    (folder / "head.part").write_text("---\nupdated: 2020-01-01\n---\n")
    (folder / "tail.part").write_text("\nFooter.\n")
    (table / "head.part").write_text("| Key | Meaning |\n|---|---|\n")
    (table / "sample.part").write_text("| `sample` | Example |\n")
    (root / "config").mkdir()
    (root / "config/project.json").write_text(
        json.dumps(
            {
                "reference_fragments": {
                    "root": "docs/reference",
                    "folder_suffix": ".d",
                    "suffix": ".part",
                    "sets": [
                        {
                            "output": output,
                            "head": "docs/reference/example.d/head.part",
                            "folder": "docs/reference/example.d",
                        }
                    ],
                },
                "changelog_fragments": {
                    "folder": None,
                    "categories": [],
                    "unsectioned": None,
                },
            }
        )
    )
    return folder


@pytest.mark.parametrize("check", [False, True])
@pytest.mark.parametrize(
    "output",
    [
        "docs/reference/example.d/head.part",
        "docs/reference/example.d/tail.part",
        "docs/reference/example.d/entries/sample.part",
        "docs/reference/example.d/new.md",
        "docs/reference/example.d/entries/new.md",
    ],
)
def test_output_inside_fragment_folder_is_refused(tmp_path, capsys, output, check):
    folder = _project(tmp_path, output)
    before = {p: p.read_bytes() for p in folder.rglob("*.part")}
    assert af.main(["--root", str(tmp_path), *(["--check"] if check else [])]) == (
        ExitCode.USAGE
    )
    error = capsys.readouterr().err
    assert "overlaps fragment inputs" in error
    assert output in error
    assert {p: p.read_bytes() for p in folder.rglob("*.part")} == before
    assert not (folder / "new.md").exists()
    assert not (folder / "entries/new.md").exists()


@pytest.mark.parametrize("linked_source", [False, True])
def test_output_aliasing_a_fragment_is_refused(tmp_path, capsys, linked_source):
    output = "docs/reference/example.md"
    folder = _project(tmp_path, output)
    source = folder / "head.part"
    target = tmp_path / output
    if linked_source:
        target.write_bytes(source.read_bytes())
        source.unlink()
        source.symlink_to(target)
    else:
        target.symlink_to(source)
    before = source.read_bytes()
    assert af.main(["--root", str(tmp_path)]) == ExitCode.USAGE
    assert "overlaps fragment inputs" in capsys.readouterr().err
    assert target.read_bytes() == source.read_bytes() == before


def test_ordinary_assembly_is_a_fixed_point(tmp_path):
    output = "docs/reference/example.md"
    _project(tmp_path, output)
    args = ["--root", str(tmp_path)]
    assert af.main(args) == ExitCode.OK
    target = tmp_path / output
    before = target.read_bytes(), target.stat().st_mtime_ns
    assert af.main(args) == ExitCode.OK
    assert (target.read_bytes(), target.stat().st_mtime_ns) == before
    assert af.main([*args, "--check"]) == ExitCode.OK


@pytest.mark.parametrize("count", [10, 40])
def test_overlap_validation_resolves_paths_linearly(tmp_path, monkeypatch, count):
    folder = _project(tmp_path, "docs/reference/example.md")
    manifest_path = tmp_path / "config/project.json"
    manifest = json.loads(manifest_path.read_text())
    for index in range(1, count):
        name = "set%d" % index
        shutil.copytree(folder, folder.with_name(name + ".d"))
        manifest["reference_fragments"]["sets"].append(
            {
                "output": "docs/reference/" + name + ".md",
                "head": "docs/reference/" + name + ".d/head.part",
                "folder": "docs/reference/" + name + ".d",
            }
        )
    manifest_path.write_text(json.dumps(manifest))
    resolve = Path.resolve
    resolutions = 0

    def counted(path, *args, **kwargs):
        nonlocal resolutions
        resolutions += 1
        return resolve(path, *args, **kwargs)

    monkeypatch.setattr(Path, "resolve", counted)
    assert len(af.assemble(tmp_path)) == count
    assert resolutions <= 24 * count + 10, resolutions


def test_outputs_cannot_overwrite_another_sets_sources(tmp_path, capsys):
    folder = _project(tmp_path, "docs/reference/second.d/head.part")
    second = folder.with_name("second.d")
    shutil.copytree(folder, second)
    manifest_path = tmp_path / "config/project.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["reference_fragments"]["sets"].append(
        {
            "output": "docs/reference/second.md",
            "head": "docs/reference/second.d/head.part",
            "folder": "docs/reference/second.d",
        }
    )
    manifest_path.write_text(json.dumps(manifest))
    before = {p: p.read_bytes() for p in tmp_path.rglob("*.part")}
    assert af.main(["--root", str(tmp_path)]) == ExitCode.USAGE
    assert "overlaps fragment inputs" in capsys.readouterr().err
    assert {p: p.read_bytes() for p in tmp_path.rglob("*.part")} == before
    assert not (tmp_path / "docs/reference/second.md").exists()


@pytest.mark.parametrize("changelog_output", [False, True])
def test_reference_and_changelog_outputs_cannot_overlap_sources(
    tmp_path, capsys, changelog_output
):
    output = "docs/reference/example.md"
    folder = _project(tmp_path, output)
    changelog = tmp_path / "CHANGELOG.md"
    if changelog_output:
        changelog.symlink_to(folder / "head.part")
    else:
        (tmp_path / output).symlink_to(tmp_path / "changelog.d/general/entry.part")
    for name in ("general", "fixed"):
        (tmp_path / "changelog.d" / name).mkdir(parents=True)
    (tmp_path / "changelog.d/general/entry.part").write_text("- Entry.\n")
    manifest_path = tmp_path / "config/project.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["changelog_fragments"] = {
        "folder": "changelog.d",
        "categories": ["fixed"],
        "unsectioned": "general",
    }
    manifest_path.write_text(json.dumps(manifest))
    before = {p: p.read_bytes() for p in tmp_path.rglob("*.part")}
    assert af.main(["--root", str(tmp_path)]) == ExitCode.USAGE
    assert "overlaps fragment inputs" in capsys.readouterr().err
    assert {p: p.read_bytes() for p in tmp_path.rglob("*.part")} == before


@pytest.mark.parametrize("linked", [False, True])
def test_a_set_that_also_writes_the_changelog_is_refused(tmp_path, capsys, linked):
    output = "docs/reference/example.md" if linked else "CHANGELOG.md"
    _project(tmp_path, output)
    changelog = tmp_path / "CHANGELOG.md"
    changelog.write_text("# Changelog\n\n## [1.0.0]\n\n- Released.\n")
    if linked:
        (tmp_path / output).symlink_to(changelog)
    for name in ("general", "fixed"):
        (tmp_path / "changelog.d" / name).mkdir(parents=True)
    manifest_path = tmp_path / "config/project.json"
    manifest = json.loads(manifest_path.read_text())
    manifest["changelog_fragments"] = {
        "folder": "changelog.d",
        "categories": ["fixed"],
        "unsectioned": "general",
    }
    manifest_path.write_text(json.dumps(manifest))
    before = changelog.read_bytes()
    # The second run is the one that used to drop the released section.
    for _ in range(2):
        assert af.main(["--root", str(tmp_path)]) == ExitCode.USAGE
        assert "duplicate output" in capsys.readouterr().err
        assert changelog.read_bytes() == before


@pytest.mark.parametrize(
    "opener,expected",
    [("---", True), ("--- ", True), ("---\t", True), ("----", False), ("---x", False)],
)
def test_stamp_reader_uses_shared_frontmatter_delimiters(opener, expected):
    text = opener + "\n  ---\nupdated: 2020-01-01\n--- \nBody"
    stamp = af._stamp(text)
    assert (stamp is not None) is expected
    if stamp is not None:
        assert text[stamp.start() : stamp.end()] == "updated: 2020-01-01"
