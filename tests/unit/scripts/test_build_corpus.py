"""
title: Corpus builds and confined publication
summary: Safe generated-summary reuse, rebuild fixed points, section structure and explicit output boundaries.
"""

import json
import os
import sys
from pathlib import Path

import pytest

_ROOT = Path(__file__).resolve().parents[3]
sys.path.insert(0, str(_ROOT / "scripts"))
sys.path.insert(0, str(_ROOT / "scripts" / "jobs"))

import build_corpus as job  # noqa: E402
from exit_codes import ExitCode  # noqa: E402

pytestmark = pytest.mark.unit


def test_fill_rebuild_fill_keeps_unchanged_generated_summaries(tmp_path, monkeypatch):
    from agents.index_enforcer import enforce
    from models import ModelBackend
    from runtimes import MemoryCheckpointer

    source = tmp_path / "guide.md"
    source.write_text("---\nid: guide\nvisibility: internal\n---\n# Guide\n## Empty\n")
    (tmp_path / "config").mkdir()
    (tmp_path / "config/project.json").write_text("{}")
    prompts = []

    class Seen(ModelBackend):
        name = "seen"

        def run(self, prompt, **opts):
            prompts.append(prompt)
            return "Generated summary."

    def run(args):
        if args[0] == "scripts/jobs/build_corpus.py":
            return job.main(args[1:]), "", ""
        return 0, "[]", ""

    monkeypatch.setattr("agents.index_enforcer._brain._run", run)
    monkeypatch.setattr("agents.index_enforcer._brain.get_model", lambda *args: Seen())
    options = {
        "root": str(tmp_path),
        "execute": True,
        "fix_gaps": True,
        "max_model_calls": 2,
    }
    assert enforce(**options, checkpointer=MemoryCheckpointer()).gaps_filled == 2
    output = tmp_path / "wiki/corpus.json"
    before = output.read_bytes()
    assert enforce(**options, checkpointer=MemoryCheckpointer()).gaps_filled == 0
    assert len(prompts) == 2
    assert output.read_bytes() == before
    source.write_text(source.read_text() + "\n# Another title\n")
    assert enforce(**options, checkpointer=MemoryCheckpointer()).gaps_filled == 1
    assert len(prompts) == 3


@pytest.fixture()
def generated_output(tmp_path):
    (tmp_path / "guide.md").write_text(
        "---\nid: guide\ntitle: Guide\nvisibility: internal\n---\n## Empty\n"
    )
    (tmp_path / "src").mkdir()
    (tmp_path / "src/module.py").write_text(
        '"""title: Module\n"""\n__all__ = ["call"]\n\ndef call():\n    return 1\n'
    )
    args = ["--root", str(tmp_path)]
    fresh = job.build_corpus(str(tmp_path))
    output = tmp_path / "wiki/corpus.json"
    output.parent.mkdir()
    generated = json.loads(json.dumps(fresh))
    for node in generated["nodes"]:
        node.update(summary="Generated summary.", summary_source="generated")
    output.write_text(json.dumps(generated))
    return args, output, fresh, generated


@pytest.mark.parametrize("blank", ["", " \n\t"])
def test_a_blank_generated_summary_is_not_carried_so_its_gap_is_listed(
    generated_output, blank
):
    """An earlier index enforcer stored a blank reply as a generated summary."""
    args, output, fresh, generated = generated_output
    for node in generated["nodes"]:
        node["summary"] = blank
    output.write_text(json.dumps(generated))
    assert job.main(args) == ExitCode.OK
    assert json.loads(output.read_text()) == fresh


@pytest.mark.parametrize("field", ["node_id", "path", "title", "text_excerpt"])
def test_generated_summary_requires_unchanged_identity_and_excerpt(
    generated_output, field
):
    args, output, fresh, generated = generated_output
    for node in generated["nodes"]:
        node[field] += "-different"
    output.write_text(json.dumps(generated))
    assert job.main(args) == ExitCode.OK
    assert json.loads(output.read_text()) == fresh


@pytest.mark.parametrize(
    "level", [None, "", "unreadable-readme", "other", "confidential", "restricted"]
)
def test_generated_summary_is_not_carried_to_a_looser_or_unknown_level(
    generated_output, level
):
    args, output, fresh, generated = generated_output
    for node in generated["nodes"]:
        if level is None:
            node.pop("visibility")
        else:
            node["visibility"] = level
    output.write_text(json.dumps(generated))
    assert job.main(args) == ExitCode.OK
    assert json.loads(output.read_text()) == fresh


@pytest.mark.parametrize("level", ["public", "internal"])
def test_generated_summary_survives_same_or_stricter_rebuild(generated_output, level):
    args, output, fresh, generated = generated_output
    for node in generated["nodes"]:
        node.update(visibility=level, owner="stale-owner", tags=["stale"], links=[])
    output.write_text(json.dumps(generated))
    assert job.main(args) == ExitCode.OK
    for node in fresh["nodes"]:
        node.update(summary="Generated summary.", summary_source="generated")
    assert json.loads(output.read_text()) == fresh
    before = output.read_bytes(), output.stat().st_mtime_ns
    assert job.main(args) == ExitCode.OK
    assert (output.read_bytes(), output.stat().st_mtime_ns) == before


@pytest.mark.parametrize(
    "fault", ["json", "encoding", "shape", "duplicate", "depth", "unreadable"]
)
def test_unusable_old_corpus_authorizes_no_summary_reuse(
    generated_output, monkeypatch, fault
):
    import builtins

    args, output, fresh, generated = generated_output
    if fault == "json":
        output.write_text("{broken")
    elif fault == "encoding":
        output.write_bytes(b"\xff")
    elif fault == "shape":
        generated["nodes"].append(5)
        output.write_text(json.dumps(generated))
    elif fault == "duplicate":
        generated["nodes"].append(generated["nodes"][0])
        output.write_text(json.dumps(generated))
    elif fault == "depth":
        pad: object = 0
        # The root object adds one level; decoding must succeed before the guard.
        for _ in range(job.config_loader.JSON_MAX_DEPTH):
            pad = [pad]
        generated["pad"] = pad
        output.write_text(json.dumps(generated))
        decoded = json.loads(output.read_text())
        assert decoded["nodes"] == generated["nodes"]
        assert not job.shape_fault(decoded)
        with pytest.raises(RecursionError, match="JSON nesting exceeds"):
            job.config_loader.check_json_depth(decoded)
    else:
        real_open = builtins.open

        def refusing_open(path, mode="r", *args, **kwargs):
            if os.fspath(path) == str(output) and mode == "r":
                raise PermissionError("old corpus is unreadable")
            return real_open(path, mode, *args, **kwargs)

        monkeypatch.setattr(builtins, "open", refusing_open)
    assert job.main(args) == ExitCode.OK
    assert json.loads(output.read_bytes()) == fresh
    before = output.read_bytes()
    assert job.main(args) == ExitCode.OK
    assert output.read_bytes() == before


def test_authored_summary_wins_over_retained_generation(generated_output):
    args, output, _fresh, _generated = generated_output
    source = output.parents[1] / "guide.md"
    source.write_text(
        source.read_text().replace("id: guide", "id: guide\nsummary: Authored.")
    )
    assert job.main(args) == ExitCode.OK
    nodes = {n["node_id"]: n for n in json.loads(output.read_text())["nodes"]}
    assert nodes["guide"]["summary"] == "Authored."
    assert nodes["guide"]["summary_source"] == "authored"
    assert nodes["guide#empty"]["summary_source"] == "generated"


def test_confined_source_build_is_a_fixed_point(tmp_path, monkeypatch):
    (tmp_path / "source.md").write_text(
        "---\nid: source\nvisibility: internal\n---\nbody\n", "utf-8"
    )
    (tmp_path / "alias.md").symlink_to(tmp_path / "source.md")
    args = ["--root", str(tmp_path)]
    assert job.main(args) == ExitCode.OK
    output = tmp_path / "wiki/corpus.json"
    first = output.read_bytes()
    assert job.main(args) == ExitCode.OK
    assert output.read_bytes() == first
    monkeypatch.chdir(tmp_path.parent)
    assert job.build_corpus(tmp_path.name) == job.build_corpus(str(tmp_path))


@pytest.mark.parametrize("visit", [1, 2], ids=["visibility-walk", "source-walk"])
def test_unlistable_source_tree_preserves_corpus(tmp_path, monkeypatch, capsys, visit):
    source_dir = tmp_path / "docs"
    source_dir.mkdir()
    (source_dir / "guide.md").write_text("---\nid: guide\n---\n", "utf-8")
    output = tmp_path / "wiki/corpus.json"
    output.parent.mkdir()
    output.write_bytes(b"previous corpus")
    scandir = os.scandir
    visits = []

    def listing(path):
        if os.fspath(path) == str(source_dir):
            visits.append(path)
            if len(visits) == visit:
                raise PermissionError(13, "listing refused", str(source_dir))
        return scandir(path)

    monkeypatch.setattr(os, "scandir", listing)
    assert job.main(["--root", str(tmp_path)]) == ExitCode.CONFIG
    assert output.read_bytes() == b"previous corpus"
    assert "docs" in capsys.readouterr().err


@pytest.mark.parametrize("rel", ["bad.md", "src/bad.py"])
@pytest.mark.parametrize(
    "fault", ["encoding", "unreadable", "external-link", "dangling-link"]
)
def test_source_refusal_preserves_corpus(tmp_path, monkeypatch, capsys, rel, fault):
    root = tmp_path / "project"
    source = root / rel
    source.parent.mkdir(parents=True)
    output = root / "wiki/corpus.json"
    output.parent.mkdir()
    output.write_bytes(b"previous corpus")
    if fault == "external-link":
        outside = tmp_path / "outside"
        outside.write_text(
            '"""title: Outside\nsummary: Outside.\n"""'
            if rel.endswith(".py")
            else "---\nid: outside\n---\n"
        )
        source.symlink_to(outside)
    elif fault == "dangling-link":
        source.symlink_to(root / "absent")
    elif fault == "encoding":
        source.write_bytes(b"\xff")
    else:
        source.mkdir()
        # A listed source may become a directory before it is opened.
        monkeypatch.setattr(
            job,
            "sorted_tree",
            lambda root, leave_out: [(str(source.parent), [], [source.name])],
        )
        monkeypatch.setattr(
            job, "walked_paths", lambda root: {str(source): [str(source)]}
        )
    rc = job.main(["--root", str(root)])
    assert rc == ExitCode.CONFIG
    assert output.read_bytes() == b"previous corpus"
    err = capsys.readouterr().err
    assert rel in err
    assert "source" in err
    assert "config/project.json cannot be used" not in err


def test_external_output_preserved(escaped, monkeypatch):
    root, outside = escaped
    monkeypatch.setattr(job, "build_corpus", lambda root: {"nodes": []})
    sentinel = outside / "corpus.json"
    before = b"external sentinel"
    sentinel.write_bytes(before)
    rc = job.main(["--root", str(root), "--out", "linked/corpus.json"])
    assert sentinel.read_bytes() == before
    assert rc == ExitCode.USAGE


@pytest.mark.parametrize(
    "linked", [False, True], ids=["missing_target", "internal_parent_link"]
)
@pytest.mark.parametrize("relative_root", [False, True])
def test_missing_target_created(tmp_path, monkeypatch, linked, relative_root):
    root = tmp_path / "project"
    root.mkdir()
    target = root / "real"
    target.mkdir()
    if linked:
        (root / "alias").symlink_to(target, target_is_directory=True)
    parent = "alias" if linked else "real"
    monkeypatch.chdir(tmp_path)
    argument_root = "project" if relative_root else str(root)
    monkeypatch.setattr(job, "build_corpus", lambda root: {"nodes": []})
    assert (
        job.main(["--root", argument_root, "--out", parent + "/corpus.json"])
        == ExitCode.OK
    )
    assert (target / "corpus.json").is_file()


def test_explicit_outside_root(escaped, monkeypatch):
    root, outside = escaped
    monkeypatch.setattr(job, "build_corpus", lambda root: {"nodes": []})
    assert (
        job.main(["--root", str(root), "--out", str(outside / "corpus.json")])
        == ExitCode.OK
    )


@pytest.mark.parametrize("existing", [False, True])
@pytest.mark.parametrize("interrupt", [False, True])
def test_readers_see_only_complete_replacements(
    tmp_path, monkeypatch, existing, interrupt
):
    path = tmp_path / "wiki" / "corpus.json"
    path.parent.mkdir()
    before = b'{"nodes": [], "generation": "old"}\n'
    if existing:
        path.write_bytes(before)
    corpus = {"nodes": [], "generation": "new"}
    monkeypatch.setattr(job, "build_corpus", lambda root: corpus)
    replace = os.replace
    seen = []

    def publish(source, destination):
        source, destination = Path(source), Path(destination)
        assert destination == path
        assert source.parent == destination.parent and source != destination
        assert json.loads(source.read_text("utf-8")) == corpus
        assert path.read_bytes() == before if existing else not path.exists()
        seen.append(source)
        if interrupt:
            raise InterruptedError("interrupted before publication")
        replace(source, destination)

    monkeypatch.setattr(os, "replace", publish)
    args = ["--root", str(tmp_path)]
    if interrupt:
        with pytest.raises(InterruptedError, match="before publication"):
            job.main(args)
        assert path.read_bytes() == before if existing else not path.exists()
    else:
        assert job.main(args) == ExitCode.OK
        assert json.loads(path.read_text("utf-8")) == corpus
    assert len(seen) == 1
    assert list(path.parent.iterdir()) == ([path] if path.exists() else [])


def test_an_output_that_is_a_link_to_a_file_of_the_project_is_refused_not_written_through(
    tmp_path, monkeypatch
):
    root = tmp_path / "project"
    root.mkdir()
    kept = root / "kept.json"
    kept.write_bytes(b"a file of the project that a link names")
    (root / "corpus.json").symlink_to("kept.json")
    monkeypatch.setattr(job, "build_corpus", lambda root: {"nodes": []})
    rc = job.main(["--root", str(root), "--out", "corpus.json"])
    assert kept.read_bytes() == b"a file of the project that a link names"
    assert rc == ExitCode.USAGE


@pytest.mark.parametrize("fence", ["```", "~~~~"])
def test_fenced_headings_and_owners_are_examples(tmp_path, fence):
    (tmp_path / "guide.md").write_text(
        "---\nid: guide\nowner: writer\n---\n"
        + fence
        + "md\n## Hidden\n"
        + fence
        + "\n## Visible\n"
        + fence
        + "md\n<!-- owner: example -->\n"
        + fence
        + "\nText.\n## Next\n<!-- owner: reviewer -->\nText.\n",
        encoding="utf-8",
    )
    nodes = job.build_corpus(str(tmp_path))["nodes"]
    sections = sorted(
        (n for n in nodes if n["kind"] == "section"), key=lambda n: n["lineno"]
    )
    assert [n["title"] for n in sections] == ["Visible", "Next"]
    assert [n["owner"] for n in sections] == ["writer", "reviewer"]
    assert [n["lineno"] for n in sections] == [4, 9]


def test_underscores_distinguish_module_paths(tmp_path):
    package = tmp_path / "src" / "pkg"
    package.mkdir(parents=True)
    for name in ["model.py", "_model.py", "__model.py", "model_.py"]:
        (package / name).write_text('"""title: Model\nsummary: A model.\n"""\n')
    nodes = job.build_corpus(str(tmp_path))["nodes"]
    assert len({n["node_id"] for n in nodes}) == len(nodes) == 4


def test_inner_underscores_also_prevent_real_path_collisions(tmp_path):
    package = tmp_path / "src" / "pkg"
    package.mkdir(parents=True)
    names = ["model_part.py", "model-part.py"]
    assert job._slug(names[0]) == job._slug(names[1])
    for name in names:
        (package / name).write_text('"""title: Model\nsummary: A model.\n"""\n')
    nodes = job.build_corpus(str(tmp_path))["nodes"]
    assert len({n["node_id"] for n in nodes}) == len(nodes) == 2


def test_repeated_headings_have_distinct_ids(tmp_path):
    (tmp_path / "guide.md").write_text(
        "---\nid: guide\n---\n## Usage\nFirst.\n## Usage\nSecond.\n"
    )
    corpus = job.build_corpus(str(tmp_path))
    ids = [n["node_id"] for n in corpus["nodes"]]
    assert ids == ["guide", "guide#usage", "guide#usage-2"]


@pytest.mark.parametrize(
    ("headings", "anchors"),
    [
        (["Usage", "Usage", "Usage 2"], ["usage", "usage-2", "usage-2-2"]),
        (["!!!", "???", "node 2"], ["node", "node-2", "node-2-2"]),
        (["Usage 2", "Usage", "Usage"], ["usage-2", "usage", "usage-3"]),
    ],
)
def test_heading_suffixes_avoid_all_previously_used_anchors(
    tmp_path, headings, anchors
):
    (tmp_path / "guide.md").write_text(
        "---\nid: guide\n---\n" + "".join("## " + h + "\nText.\n" for h in headings)
    )
    assert job.main(["--root", str(tmp_path)]) == ExitCode.OK
    sections = sorted(
        (n for n in job.build_corpus(str(tmp_path))["nodes"] if n["kind"] == "section"),
        key=lambda n: n["lineno"],
    )
    assert [n["anchor"] for n in sections] == anchors


def test_section_title_preserves_original_owner_comment(tmp_path):
    title = "A <!-- owner: hd -->"
    (tmp_path / "guide.md").write_text("---\nid: guide\n---\n## " + title + "\nText.\n")
    section = next(
        n for n in job.build_corpus(str(tmp_path))["nodes"] if n["kind"] == "section"
    )
    assert section["title"] == title


def test_colliding_path_ids_refuse_publication_and_name_both_sources(tmp_path, capsys):
    for name in ["a.b.md", "a-b.md"]:
        (tmp_path / name).write_text("---\ntitle: A\n---\nText.\n")
    assert job.main(["--root", str(tmp_path)]) == ExitCode.FAILED
    error = capsys.readouterr().err
    assert "a-b-md" in error
    assert "a.b.md" in error and "a-b.md" in error
    assert not (tmp_path / "wiki/corpus.json").exists()


@pytest.mark.parametrize("marker", ["", "<!-- owner: child -->\n"])
def test_h3_inherits_its_h2_owner_unless_overridden(tmp_path, marker):
    (tmp_path / "guide.md").write_text(
        "---\nid: guide\nowner: writer\n---\n"
        "### First\nText.\n## Parent\n<!-- owner: reviewer -->\n"
        "### Child\n" + marker + "Text.\n## Next\n### Last\nText.\n"
    )
    nodes = {n["title"]: n for n in job.build_corpus(str(tmp_path))["nodes"]}
    child = nodes["Child"]
    assert child["owner"] == ("child" if marker else "reviewer")
    assert child["owner_source"] == ("marker" if marker else "inherited")
    assert child["owner_origin"] == ("guide.md#child" if marker else "guide.md#parent")
    assert nodes["First"]["owner"] == nodes["Last"]["owner"] == "writer"


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("", ""),
        ("Just words", "Just words"),
        ("First! Then?", "First!"),
        ("Line one.\nLine two.", "Line one."),
        ("Why?", "Why?"),
        ("v1.2 works. More.", "v1.2 works."),
        ("No.stop", "No.stop"),
    ],
)
def test_first_sentence_boundaries(text, expected):
    assert job._first_sentence(text) == expected


def test_first_sentence_without_terminator_is_linear():
    from time import monotonic

    text = "a" * 40000
    started = monotonic()
    assert job._first_sentence(text) == text[:240]
    assert monotonic() - started < 1


def test_owner_marker_in_a_comment_still_closes_that_comment(tmp_path):
    (tmp_path / "docs").mkdir()
    (tmp_path / "docs" / "guide.md").write_text(
        "---\nid: guide\n---\n## First\n<!-- note\n<!-- owner: hidden -->\n"
        "## Second\n<!-- owner: shown -->\nText.\n"
    )
    nodes = {n["node_id"]: n for n in job.build_corpus(str(tmp_path))["nodes"]}
    assert "guide#second" in nodes
    assert nodes["guide#second"]["owner"] == "shown"
    assert nodes["guide#first"]["owner"] != "hidden"
