---
schema: keel-doc/1
title: Build corpus
kind: tool
layer: cross-cutting
status: stable
owner: platform-team
public_api: scripts/jobs/build_corpus.py
tags: [tool, corpus, index, AXI]
summary: Walk the repo into wiki/corpus.json (doc/module/section/symbol nodes); writes.
id: tool-build-corpus
created: 2026-06-17
updated: 2026-12-27
visibility: internal
canonical: true
tool_command: python3 scripts/jobs/build_corpus.py --out wiki/corpus.json
tool_effect: writes
---

# Build corpus

## Command
`python3 scripts/jobs/build_corpus.py [--root DIR] [--out PATH]`
> Requires Python ≥3.10 (per `pyproject.toml`); an agent invokes it via its own interpreter (`sys.executable`), not a bare `python3`.

## Purpose
Extracts the one-brain index: every frontmatter doc, code module, ATX H2/H3
section, and `__all__` symbol becomes a node with tree edges (parent/children),
tags, resolved owner, and provenance. An H1 ends the preceding H2's parent and
owner scope. Prose directly under that H1 before the next H2 belongs to no
section node.
Authored summaries (frontmatter/docstring) take precedence. `main()` reads the
previous output and keeps `generated` summaries only when node id, path, title
and `text_excerpt` are unchanged and previous visibility is known and no
stricter than the rebuilt level. An unreadable or malformed previous output
supplies no summaries. Remaining unauthored nodes are emitted as gaps
(`summary_source: ""`) for the agent to fill; the builder makes no model call.

## When to use
- To (re)build the corpus after `structure_check` passes.
- NOT for keyword edges (that is `link_corpus`; this writes the AUTHORED
  edges — every link, `§N` citation and backticked path a document makes, as
  `kind` link / citation / mention).
- NOT for retrieval (that is `query_corpus`) and NOT to fill gaps (that is the
  agent's model step).

## Args
| Flag | Required | Default | Meaning |
|------|----------|---------|---------|
| `--root` | no | repo root | tree to index |
| `--out` | no | `wiki/corpus.json` | output path |

## Output
Writes `wiki/corpus.json` (`{schema_version, root, leave_out, nodes:[...]}`);
`leave_out` is the sorted root-relative directories the build's walk left out
(`structure.excluded_trees` entries git ignores, and `tests.cache_dir`), which
a reader of the live tree takes from the corpus to walk it the build's way. A
module node also carries `body`, its whole docstring below the header lines,
which `query_corpus` searches. The build prints a node/gap/unowned count. Exit non-zero on failure.

## Side effects
WRITES `wiki/corpus.json` (generated, gitignored — a view, never a source).
Source extraction is deterministic for the same tree. Given the same tree and
previous output, `main()` writes the same bytes; rebuilding unchanged output
is a fixed point, including retained generated summaries. No model call.

## Used by
- agents/index_enforcer
