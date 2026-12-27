---
schema: keel-doc/1
title: Wiki navigator
kind: agent
layer: backend
status: template
owner: TBD
public_api: agents/wiki_navigator/__init__.py
tags: [agent, wiki, retrieval, qa]
summary: Answers questions from the wiki corpus with citations and provenance.
id: agents-wiki-navigator-readme
created: 2026-06-17
updated: 2026-12-25
visibility: internal
canonical: true
---

# Wiki navigator

Answers questions from the wiki corpus with citations and provenance.

An example agent that answers a question by traversing the wiki corpus the
`index_enforcer` built. It retrieves a connected neighbourhood of nodes (tree +
entity/keyword links) with the read-only `query_corpus` tool, then synthesizes
an answer via `models/` -- citing every source.

Retrieval passes the question after `--`, so leading hyphens (including
`--help`) are query text.
Retrieval reads a successful query's stdout through `scripts/tool_reports.py`
`read_report(..., container=list)`.
Blank, non-JSON, too deeply nested or wrong-shaped output raises the shared
`ToolReportUnreadable` before backend construction in both modes.
Its three diagnostic parts name the tool, status, root, stderr and remedy.
The MCP `wiki_answer` tool returns this refusal with `isError=true` and calls
no model.
A readable `[]` keeps an empty dry-run preview; an execute run raises
`ContextRefused` before building a backend.
A nonzero query status raises plain `RuntimeError` before stdout is decoded.
`tests/unit/agents/test_wiki_navigator_step.py` and
`tests/integration/test_mcp_servers.py` check these refusals and served citations.

It is thin: policy + prompt only. The entry point is `answer(...)`,
returning an `Answer` whose `citations` carry each source's `summary_source`
(authored vs generated) and `owner`/`owner_source`, so a reader can weight trust
and see accountability; a node that names no `owner_source` gives `None`,
unknown, never `none`, which claims nothing owns it. It **defaults to dry-run**: retrieval always runs (so
`citations` is populated), but `answer(question)` returns the prompt it *would*
send; pass `execute=True, max_model_calls=1` to call the model. `max_model_calls=None` is the default; execute mode requires an approved count, enforced by `ModelMeter`. `answer(backend_factory=f)` builds the one backend with `f` from the model name instead of `models.get_model`, so a caller that counts calls across answers, as `mcp/qa_server.py` does with `models.SessionBudget`, sees each one. It never surfaces
a node outside `config/project.json` `corpus.served_visibilities` (`public` and
`internal` by default), nor one that states no level. Retrieval hands
`query_corpus` the checkout `answer(root=...)` names (this one by default) as
`--root`, and that tool reads each node's file there again
(`config_loader.is_served_now`), so a document reclassified after the corpus
was built is neither in the prompt, nor cited, nor named in a served node's
links. The second public symbol, `synthesize(question, nodes,
backend=b)`, is the one model call: it drops those nodes itself, so a caller
cannot hand the model one; `served=` gives it the levels instead of the key. The eval harness (`evals/_doers.py`) drives it on a
recording backend, so a replayed case judges the real prompt and calls no model.
