"""
title: Reclassify a document after the corpus build
summary: The reviewer's repro for a reader that checks a node's file now, shared by the showcase, doc reviewer, practice refactor, query_corpus and wiki navigator tests. `public_project(root, body, path=GUIDE)` writes a scratch project, an empty config/project.json and the guide at *path* (`docs/pubguide.md` unless a case needs another, such as the doc reviewer's own style guide; id `pubguide`) stating `visibility: public` with *body*, builds its corpus with scripts/jobs/build_corpus.py, writes it to wiki/corpus.json and returns its nodes. `reclassify(path, how)` then changes what the file states on disk, one way per member of HOWS: `own` changes its frontmatter's level to confidential, `readme` puts a confidential README.md beside it, `unreadable` writes bytes that are not UTF-8, `gone` deletes it. The corpus is left as built, so it still says public. `anchored_project(root, body)` is public_project plus `notes/anchor.md`, a public doc outside the guide's directory whose corpus row links to and is the parent of the guide's node, the refs a served node carries to a node reclassified later. `stale_copy(base, body)` is the reviewer's stale-copy repro: checkout `a` under *base* is a public_project, `b` a copy of it taken then, and `a`'s guide is then made confidential and its corpus rebuilt, so the two checkouts' corpora disagree about the guide.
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
