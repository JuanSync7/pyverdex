---
schema: keel-doc/1
title: Query corpus
kind: tool
layer: cross-cutting
status: stable
owner: platform-team
public_api: scripts/query_corpus.py
tags: [tool, corpus, retrieval, query]
summary: Read-only retrieval over wiki/corpus.json — candidate nodes for a question.
id: tool-query-corpus
created: 2026-06-17
updated: 2026-12-27
visibility: internal
canonical: true
tool_command: python3 scripts/query_corpus.py "QUESTION" --corpus wiki/corpus.json
tool_effect: read-only
---

# Query corpus

## Command
`python3 scripts/query_corpus.py "QUESTION" [--root DIR | --corpus PATH] [--max-nodes N]`
> Requires Python ≥3.10 (per `pyproject.toml`); an agent invokes it via its own interpreter (`sys.executable`), not a bare `python3`.

## Purpose
The `wiki_navigator`'s retrieval step: scores nodes by query-token overlap with
their tags/title/summary, then pulls in each hit's parent and linked nodes so
the caller receives a connected tree+link neighbourhood to reason over. Each
node carries `summary_source` and `owner`/`owner_source` so the answer can cite
provenance and accountability.

## When to use
- To gather candidate context before synthesizing an answer.
- NOT to build or mutate the corpus. Tokens are lightly stemmed on both
  sides (`idempotency` finds `idempotent`), and words that only ask (`where`,
  `how`, `is`) are not counted. The body counts below the title and summary: a
  module's docstring below its header, any other node's excerpt. At one score
  the node with the shorter title, summary and tags goes first. A node under
  `tests/` scores half unless the question asks for tests.

## Args
| Flag | Required | Default | Meaning |
|------|----------|---------|---------|
| `QUESTION` | yes | — | the question / keywords |
| `--corpus` | no | the `--root` checkout's `wiki/corpus.json` | the corpus to read, only at its checkout's `wiki/corpus.json`: the directory that keeps it is the checkout whose files are read with it; a relative path is taken from the caller's directory; never with `--root` |
| `--max-nodes` | no | 8 | retrieval budget |
| `--root` | no | the project the script ships in | the checkout whose `wiki/corpus.json` is read and whose files are read for their level now; never with `--corpus` |

## Output
A JSON array of node objects on stdout, best match first, drawn only from the
nodes at a level in `config/project.json` `corpus.served_visibilities`: a node
at any other level, or a corpus row with no `visibility` field, is neither a hit
nor a neighbour. A document that states no level is built as `internal`, so the
default serves it.
`scripts/config_loader.py` `is_served` makes that decision. Each node's file
under `--root` is also read again (`scripts/corpus_level.py` `stated_now`, once
per file): `config_loader.is_served_now` keeps a node only when the stricter of
its corpus level and the level its file states now is served, so a file
reclassified after the corpus was built, deleted, or whose level cannot be read
is neither a hit nor a neighbour. A printed node's
`links`, `children` and `parent` name only other served nodes, because
`cut_hidden` drops every hidden id from them.
A module's `body` is scored and not printed: `path` names the file to read.
When nodes are withheld because their file now states a stricter level, or
none that can be read, stderr says how many.
`tests/unit/scripts/test_query_corpus.py` holds these rules.
The checkout and its corpus are one: `scripts/corpus_level.py` `checkout`
derives the corpus from `--root` (`<root>/wiki/corpus.json`) or the checkout
from `--corpus` (the directory that keeps its `wiki/corpus.json`). No rule can
tell a stale copy or another project from the real checkout by the files it
holds, so a corpus is never paired with a root chosen beside it: `--root` and
`--corpus` together, a `--corpus` that is not some directory's
`wiki/corpus.json`, or one that does not exist, print nothing to stdout and
exit 2. A copy of a corpus
inside another checkout's `wiki/` is that checkout's corpus, read with that
checkout's files.
A checkout with no corpus, named by `--root` or the default, prints `[]`,
exits 0 and names on stderr where the corpus would be. An empty `--root` prints nothing to stdout and exits 2, never
read as this checkout. A root that does not exist prints nothing to stdout and
exits 2 with stderr naming it, and so does a corpus that cannot be read: not UTF-8,
not JSON, nested too deeply to parse, or not a JSON object. A corpus that parses
but is not the shape the tool reads is refused the same way, its stderr naming
the fault: `nodes` not a list, a node not an object or without a string
`node_id`, or a field the tool reads of another type (`title`, `summary` and
`text_excerpt` strings, and `body` where a node has one; `path` and `parent` a string or null; `tags` and
`children` lists of strings; `links` a list of objects each with a string `to`).
The shape is checked once, where the corpus is loaded. A served level outside the vocabulary prints nothing
to stdout and exits 14. For a nonempty corpus, a missing or unusable `leave_out`
record or an unlistable visibility-chain directory also prints nothing to stdout and exits CONFIG (14),
naming the fault on stderr. Retrieval walks the build's full README chain,
including alias paths and the exclusions recorded in `leave_out`.

## Side effects
READ-ONLY. Reads the corpus and the files its nodes name; writes nothing; no model call (retrieval is
deterministic — the model step is the agent's, not this tool's).

## Used by
- agents/wiki_navigator
- agents/practice_refactor
- agents/doc_reviewer
