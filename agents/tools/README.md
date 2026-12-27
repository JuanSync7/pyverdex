---
schema: keel-doc/1
title: Agent tools
kind: doc
form: index
layer: cross-cutting
status: template
owner: TBD
public_api: none
tags: [tools, agents, adapters]
summary: Shared, thin TOOL.md tool-use specs — how an agent invokes a scripts/ doer.
id: agents-tools-readme
created: 2026-06-17
updated: 2026-12-27
visibility: internal
canonical: true
---

# Agent tools

Shared, thin TOOL.md tool-use specs — how an agent invokes a scripts/ doer.

Each `*.tool.md` is a **thin adapter**: it tells any LLM agent *how to
invoke* a doer in `scripts/` — the tool's logic stays in the script,
never here (same rule as transports in §7 and third-party tools in §9).
Tools live here because they are **shared across agents**; an agent
declares which it may use in its own `tools.md` manifest.

Each spec carries `kind: tool` frontmatter with `public_api` (the
wrapped script, validated to exist), `tool_command` (the exact argv),
and `tool_effect` (a word of the enum in
`config/tool_spec/tool-spec.schema.json`, the only owner of the vocabulary).
Adding a tool = add a `*.tool.md` here AND list it in the using agent's
`tools.md` (`## Used by` and the manifest row are bidirectional).

## What ships here

| Member | Delegates to | Effect | Not for |
|--------|--------------|--------|---------|
| `accountability_report.tool.md` | `scripts/accountability_report.py` | `read-only` — lists every node of the built corpus whose owner resolves to nothing (`owner_source: none`) and counts apart the nodes a `TBD` hands to `accountability.default_owner` (`owner_source: default`) and the nodes that name no owner source (unknown), as text, or `--json` listing the unowned only; always exits 0, so it is a report, never a gate (rides `make advise`) | Not for gating the tree: it reads `wiki/corpus.json`, not the files, and passes whatever it finds — `structure_check.tool.md` is the gate, and its own accountability check holds only `kind: tool`/`agent` docs owned (it refuses an owner outside the CONVENTIONS §12 grammar in any governed doc's frontmatter, but asks no other doc for one), not the doc, section and symbol nodes this lists. Not for producing the corpus it reads: without one it prints a notice and reports nothing — run `build_corpus.tool.md` first |
| `apply_refactor.tool.md` | `scripts/apply_refactor.py` | `writes` — `--recover` replays or cleans without stdin; human-only `--discard-journal --yes` abandons evidence without touching targets (refused without confirmation); applies one JSON edit spec inside `--root` (each `find` must match its file exactly once, or `content` replaces a whole file), runs one make gate, and attempts to restore each planned file's saved bytes one at a time if the gate is red or raises; a restore failure reports `RollbackError` naming every unrestored file, and startup replays interrupted targets from the durable journal; journal_conflict or lock_busy stops both agents; refuses an edit to a protected path (config/project.json `agents`) or to a file the run did not `--allow`, and a spec that names a gate, before any write; exit 0 applied, 1 gate or restore failure, 2 bad or refused spec, 14 a config fault in `agents` | Not for a gate-only verdict on an unedited tree — that is `run_make_target.tool.md`; this member always takes an edit spec, `--gate none` makes it write ungated, and `--dry-run` validates the spec without running the gate at all. Not for choosing the edit: the spec is the calling agent's model step, and the corpus it walks to find candidates comes from `query_corpus.tool.md`. Not for editing a check, a test, the Makefile, config, an ADR or an AGENTS.md: those are refused, so propose the change to their owner instead |
| `build_corpus.tool.md` | `scripts/jobs/build_corpus.py` | `writes` — walks the tree into `wiki/corpus.json`: one node per frontmatter doc, code module, `##`/`###` section and `__all__` symbol, with its authored summary, tree edges, tags, resolved owner and provenance; an unauthored summary is emitted as a gap, never invented; plus the AUTHORED edges — every relative link, `§N` citation and backticked repository path a document makes becomes an edge of `kind` link / citation / mention from the section that wrote it; deterministic and idempotent | Not for the keyword edges: `link_corpus.tool.md` adds those after every build and keeps the authored ones. Not for retrieval, which is `query_corpus.tool.md`. Not the same job as `scripts/jobs/rebuild_index.py` (no spec here), which only lists README titles |
| `link_corpus.tool.md` | `scripts/jobs/link_corpus.py` | `writes` — adds the `keyword` edges to each node's `links` in place: two nodes sharing a tag or entity (both carry `AXI`, say) get an edge holding the shared token (`via`), a Jaccard `score` and `source: deterministic`; at most `--max-links` (8) keyword edges per node, recomputed from scratch on every run, the authored edges kept | Not for creating or refreshing nodes or the authored reference edges (both `build_corpus.tool.md`): it links only the tags already assigned, and with no corpus present it prints a notice and exits 0 instead of building one. Not for reading the graph, which is `query_corpus.tool.md` |
| `query_corpus.tool.md` | `scripts/query_corpus.py` | `read-only` — scores nodes by stemmed query-token overlap with their tags, title and summary (and, below those, a module's docstring body or another node's excerpt), pulls in each hit's parent and linked nodes, and prints up to `--max-nodes` (8) node objects as JSON, best first, each carrying `summary_source` and `owner_source` so an answer can cite provenance | Not for producing or updating the corpus it reads — `build_corpus.tool.md` makes the nodes and `link_corpus.tool.md` the edges it follows; with no corpus it prints `[]` at exit 0, so an empty result can mean not built yet rather than no match. Not for the answer itself: synthesis is the calling agent's model step |
| `review_docs.tool.md` | `scripts/jobs/review_docs.py` | `read-only` — the deterministic documentation review as JSON: stale `updated:` stamps (never earlier than the last commit's author date; today when modified), backticked paths that resolve to nothing, and every `## What ships here` row with its `Not for` cell; exit 0 as a report, `--strict` exits 1 on stale stamps only | Not for gating from an agent — `run_make_target.tool.md` with `check-docs` runs this doer strictly alongside `check_structure`; not for judging a roster cell — it reports the cell, `agents/doc_reviewer` judges it; not for structure, links or citations — `structure_check.tool.md` |
| `run_make_target.tool.md` | `scripts/run_make_target.py` | `read-only` — runs one make target (a plain token passed as argv, never a shell string) only when its effect label, closed over its prerequisites, is inside `config/project.json` `make_targets.gate_effects`, and reports `{target, ok, returncode, output, effects, changed, refused}`; a green run that changed what git lists is red; exit 0 pass, 1 fail, timeout or dirty tree, 2 refused or unsafe target; how the refactor loop establishes its green baseline | Not for applying an edit — `apply_refactor.tool.md` runs this same gate itself after each edit and attempts journalled restoration on red, with failures named as `RollbackError`. Not for a `[tree]` or `[write]` target such as `make fmt` — it refuses them; a person runs those with plain `make`. Not for the conventions findings — `structure_check.tool.md` runs `check_structure.py` directly and yields its `WARN`/`ERROR` lines to parse, where `make check` through this member returns one `ok` verdict with those lines buried in an `output` blob |
| `structure_check.tool.md` | `scripts/check_structure.py` | `read-only` — runs the 3.6-safe conventions gate (checks A–Z: frontmatter and unique ids, labelled dirs, package and private-import boundaries, tool/agent governance, project facts, practice boundaries, ruleset/twin/help/catalogue parity, cross-references, rosters, practice mechanisms, policy reachability, writer rerun declarations, make-target effect labels, child-process environment, ADR number spaces, work naming); prints `WARN`/`ERROR` lines and exits 1 on any error | Not for owner gaps across the corpus — its accountability WARN covers only `kind: tool`/`agent` docs read from disk; `accountability_report.tool.md` lists every unowned node of the built corpus. Not for a pass/fail on any other make target, which is `run_make_target.tool.md`. It builds nothing: the corpus is `build_corpus.tool.md` |
