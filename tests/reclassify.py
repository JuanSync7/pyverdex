"""
title: Reclassify a document after the corpus build
summary: Builds a small project with a public guide and its corpus, then makes the guide confidential, unreadable or deleted without rebuilding the corpus. Tests use it to prove that a reader checks the file as it is now, not the old corpus.

The showcase, doc reviewer, practice refactor, query_corpus and wiki navigator tests
share it. anchored_project adds a public note whose corpus row is the parent of the
guide's node, for the references a served node carries. stale_copy makes two checkouts
whose corpora disagree about the guide.
"""

import json
import shutil
import sys
from pathlib import Path

_ROOT = Path(__file__).resolve().parents[1]

HOWS = ("own", "readme", "unreadable", "gone")
GUIDE = "docs/pubguide.md"


def public_project(root, body, path=GUIDE):
    """Write the scratch project at *root* with its guide at *path*, build its
    corpus into wiki/corpus.json, and return the corpus nodes."""
    (root / "config").mkdir(exist_ok=True)
    (root / "config" / "project.json").write_text("{}", encoding="utf-8")
    guide = root / path
    guide.parent.mkdir(parents=True, exist_ok=True)
    guide.write_text(
        "---\ntitle: Pubguide\nkind: guide\nsummary: About pubguide.\n"
        "id: pubguide\nowner: alice\nvisibility: public\n---\n"
        "# Pubguide\n\n## Part\n\n%s\n" % body,
        encoding="utf-8",
    )
    return _build(root)


def anchored_project(root, body):
    """public_project plus `notes/anchor.md`, public and outside the guide's
    directory so a README.md beside the guide leaves it public; its corpus
    row links to and is the parent of the guide's node. Returns the nodes
    and writes them to wiki/corpus.json."""
    (root / "notes").mkdir(parents=True, exist_ok=True)
    (root / "notes" / "anchor.md").write_text(
        "---\ntitle: Anchor\nkind: guide\nsummary: About the anchor.\n"
        "id: anchor\nowner: alice\nvisibility: public\n---\n# Anchor\n",
        encoding="utf-8",
    )
    nodes = public_project(root, body)
    anchor = next(n for n in nodes if n["node_id"] == "anchor")
    anchor["links"] = [{"to": "pubguide", "kind": "mentions"}]
    anchor["children"] = ["pubguide"]
    guide = next(n for n in nodes if n["node_id"] == "pubguide")
    guide["parent"] = "anchor"
    (root / "wiki" / "corpus.json").write_text(
        json.dumps({"schema_version": 1, "leave_out": [], "nodes": nodes}),
        encoding="utf-8",
    )
    return nodes


def _build(root):
    """Build *root*'s corpus into wiki/corpus.json and return its nodes."""
    sys.path.insert(0, str(_ROOT / "scripts" / "jobs"))
    import build_corpus

    corpus = build_corpus.build_corpus(str(root))
    (root / "wiki").mkdir(exist_ok=True)
    (root / "wiki" / "corpus.json").write_text(json.dumps(corpus), encoding="utf-8")
    return corpus["nodes"]


def stale_copy(base, body):
    """(a, b): checkout *base*/a, whose guide is made confidential after the
    build and its corpus rebuilt, and *base*/b, a copy of a taken before, its
    corpus and guide both still public."""
    a, b = base / "a", base / "b"
    a.mkdir()
    public_project(a, body)
    shutil.copytree(str(a), str(b))
    reclassify(a / GUIDE, "own")
    _build(a)
    return a, b


def reclassify(path, how):
    """Change what the file at *path* states on disk, as *how* names."""
    if how == "own":
        text = path.read_text(encoding="utf-8")
        assert "visibility: public\n" in text
        path.write_text(
            text.replace("visibility: public\n", "visibility: confidential\n"),
            encoding="utf-8",
        )
    elif how == "readme":
        (path.parent / "README.md").write_text(
            "---\ntitle: Docs\nvisibility: confidential\n---\n# Docs\n",
            encoding="utf-8",
        )
    elif how == "unreadable":
        path.write_bytes(b"---\ntitle: x\n---\n\xff\xfe")
    elif how == "gone":
        path.unlink()
    else:
        raise ValueError("unknown way to reclassify: %r" % how)
