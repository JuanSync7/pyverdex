"""
title: Confined link_corpus mutations
summary: External sentinel preservation, usable internal links and explicit output policy.
"""

import json
import os
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))
sys.path.insert(0, str(_ROOT / "scripts" / "jobs"))

import link_corpus as job  # noqa: E402
from exit_codes import ExitCode  # noqa: E402

pytestmark = pytest.mark.unit


def test_external_output_preserved(escaped, monkeypatch):
    root, outside = escaped
    monkeypatch.setattr(job, "ROOT", str(root))
    sentinel = outside / "corpus.json"
    before = b'{"nodes": []}'
    sentinel.write_bytes(before)
    rc = job.main(["--corpus", "linked/corpus.json"])
    assert sentinel.read_bytes() == before
    assert rc == ExitCode.USAGE


@pytest.mark.parametrize(
    "linked", [False, True], ids=["missing_target", "internal_parent_link"]
)
def test_missing_target_created(tmp_path, monkeypatch, linked):
    root = tmp_path / "project"
    root.mkdir()
    target = root / "real"
    target.mkdir()
    if linked:
        (root / "alias").symlink_to(target, target_is_directory=True)
    parent = "alias" if linked else "real"
    monkeypatch.setattr(job, "ROOT", str(root))
    (target / "corpus.json").write_text('{"nodes": []}', encoding="utf-8")
    assert job.main(["--corpus", parent + "/corpus.json"]) == ExitCode.OK
    assert (target / "corpus.json").is_file()


def test_explicit_outside_root(escaped, monkeypatch):
    root, outside = escaped
    (outside / "corpus.json").write_text('{"nodes": []}', encoding="utf-8")
    monkeypatch.setattr(job, "ROOT", str(root))
    assert job.main(["--corpus", str(outside / "corpus.json")]) == ExitCode.OK


@pytest.mark.parametrize("interrupt", [False, True])
def test_readers_see_only_complete_replacements(tmp_path, monkeypatch, interrupt):
    path = tmp_path / "corpus.json"
    before = b'{"nodes": [{"node_id": "a", "tags": ["shared"]}, {"node_id": "b", "tags": ["shared"]}]}\n'
    path.write_bytes(before)
    replace = os.replace
    seen = []

    def publish(source, destination):
        source, destination = Path(source), Path(destination)
        assert destination == path
        assert source.parent == destination.parent and source != destination
        assert path.read_bytes() == before
        linked = json.loads(source.read_text("utf-8"))
        assert linked["nodes"][0]["links"][0]["to"] == "b"
        seen.append(source)
        if interrupt:
            raise InterruptedError("interrupted before publication")
        replace(source, destination)

    monkeypatch.setattr(os, "replace", publish)
    if interrupt:
        with pytest.raises(InterruptedError, match="before publication"):
            job.main(["--corpus", str(path)])
        assert path.read_bytes() == before
    else:
        assert job.main(["--corpus", str(path)]) == ExitCode.OK
        assert json.loads(path.read_text("utf-8"))["nodes"][0]["links"][0]["to"] == "b"
    assert len(seen) == 1
    assert list(tmp_path.iterdir()) == [path]


def test_a_corpus_that_is_a_link_to_a_file_of_the_project_is_refused_not_written_through(
    tmp_path, monkeypatch
):
    root = tmp_path / "project"
    root.mkdir()
    kept = root / "kept.json"
    kept.write_bytes(b'{"nodes": []}')
    (root / "corpus.json").symlink_to("kept.json")
    monkeypatch.setattr(job, "ROOT", str(root))
    rc = job.main(["--corpus", "corpus.json"])
    assert kept.read_bytes() == b'{"nodes": []}'
    assert rc == ExitCode.USAGE
