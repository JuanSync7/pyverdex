---
schema: keel-doc/1
title: MCP
kind: mcp
layer: backend
status: template
owner: TBD
public_api: none
tags: []
summary: Model Context Protocol servers — tool gateways over the app.
id: mcp-readme
created: 2026-06-17
updated: 2026-12-25
visibility: internal
canonical: true
---

# MCP

Model Context Protocol servers — tool gateways over the app.

Thin MCP servers that expose `src/`/`agents/` capabilities as tools.
Split read-only (Q&A) from state-changing (action) servers; the
action server defaults to dry-run. No business logic here — validate,
translate, and delegate.

The action server type-checks supplied arguments against their declared types
before calling a doer: `execute` must be a boolean and `out` must be a string
(`test_execute_refuses_non_booleans_before_any_doer_call` and
`test_out_refuses_non_strings_before_any_doer_call` in
`tests/unit/mcp/test_action_server.py`).
Only `execute: true` enables writes; `false` or an omitted `execute` is a dry run
(`tests/integration/test_mcp_servers.py::test_action_tool_execute_true_writes_the_file`
and `tests/unit/mcp/test_action_server.py::test_false_or_missing_execute_only_previews`).

`ToolServer` checks argument objects for declared property types, required keys
and extra keys when `additionalProperties` is false before dispatch
(`tests/unit/mcp/test_protocol.py::test_each_json_value_against_each_declared_type`
and `test_extra_missing_and_required_arguments`).
An omitted argument object becomes `{}`, while an explicit null is refused
(`test_absent_arguments_are_an_empty_object` and
`test_explicit_null_arguments_are_invalid_params_and_the_handler_never_runs`
in `tests/unit/mcp/test_protocol.py`).
Validation refusals return `isError` from `call_tool` and JSON-RPC `-32602`
over stdio (`tests/unit/mcp/test_protocol.py::test_the_wire_agrees_with_call_tool_on_every_value`
and `tests/e2e/test_mcp_stdio.py::test_invalid_action_arguments_are_refused_over_real_stdio`).
The validator supports flat object schemas using `type`, `properties`,
`required`, boolean `additionalProperties` and string `description`; it refuses
unsupported keywords and keyword value types it cannot judge at registration
and rechecks them on each call (`test_a_malformed_schema_is_refused_at_registration`,
`test_nested_schema_keywords_are_a_registration_refusal_not_a_silent_pass`
and `test_a_schema_malformed_after_registration_refuses_the_call_and_keeps_serving`
in `tests/unit/mcp/test_protocol.py`).
Both server entries report a refused tool schema through `report` and return
`ExitCode.CONFIG` before serving
(`tests/integration/test_mcp_servers.py::test_a_refused_tool_schema_is_reported_before_the_server_serves`).
Schema-validation messages omit supplied values and undeclared key text
(`tests/unit/mcp/test_protocol.py::test_the_caller_value_is_never_echoed_in_a_refusal`);
handler exceptions still become tool errors containing the exception text
(`tests/unit/mcp/test_protocol.py::test_handler_exceptions_remain_tool_errors_with_exception_text`).

## What ships here

| Member | Server | Tools | Delegates to | Not for |
|--------|--------|-------|--------------|---------|
| `action_server.py` | `keel-actions` (state-changing, dry-run) | `rebuild_index` | `scripts/jobs/rebuild_index.py` | Not for answering questions or reading the corpus — that is `qa_server.py` (`wiki_answer`); not for the wire or the tool registry — that is `protocol.py`. Its one tool shells out to the doer and regenerates the README-title index (`wiki/INDEX.md`) — the worked example of a state-changing tool; nothing else in the tree reads that file, and the nightly schedule runs `scripts/jobs/review_docs.py`. Never `wiki/corpus.json` (that is `scripts/jobs/build_corpus.py` via `make site-data`); it writes only with `execute: true` and refuses, on a dry run too, any `out` but `wiki/INDEX.md` and an index reached through a symlink. |
| `protocol.py` | — | — | the neutral `Tool`/`ToolServer` model + a JSON-RPC stdio loop. Checks decoded protocol input with `config_loader.check_json_depth`; nesting past `JSON_MAX_DEPTH` returns JSON-RPC parse error -32700 with a null id and keeps serving, as does a line that is not UTF-8 and one past config/project.json `transports.mcp.max_request_bytes`, which is dropped and never held whole. | Not for hosting a tool: it registers none and has no `__main__` — a read-only tool goes in `qa_server.py`, a state-changing one in `action_server.py`, and both import this module. Not for HTTP or any other wire — that is `api/`; a second MCP host (the official `mcp` SDK, say) is a sibling binding over `ToolServer`, never an edit to `handle_message`. |
| `qa_server.py` | `keel-wiki-qa` (read-only) | `wiki_answer` | `agents/wiki_navigator` (cited answers) | Not for anything that writes or needs a dry run: read-only means no write to the tree, but it always makes the model call (`answer(..., execute=True)`) and has no `execute` gate; each question is held to config/project.json `agents.max_model_calls`, and the server's questions together to `agents.max_session_model_calls`, both read at start, so the shipped `0`s answer with a tool error naming the key, and a per-question cap over a nonzero total stops the server with exit 14 before it serves — a state-changing or dry-run-gated tool belongs in `action_server.py`. Not for retrieval or synthesis logic — that stays in `agents/wiki_navigator`; not for JSON-RPC parsing — that is `protocol.py`. |

The wire is **JSON-RPC 2.0 over stdio**, implemented in pure stdlib in
`protocol.py` — the base install stays dependency-free (the official `mcp`
SDK is one optional way to host the same tools, never required). All behaviour
lives in `ToolServer`/`handle_message`, which the tests drive directly; the
stdio loop is the thin binding.

## Running it

An MCP client (e.g. Claude Code) launches a server as a subprocess and speaks
JSON-RPC on its stdin/stdout. Point the client at the server module run with
the project interpreter, for example:

```json
{
  "mcpServers": {
    "keel-wiki-qa": { "command": ".venv/bin/python", "args": ["mcp/qa_server.py"] },
    "keel-actions": { "command": ".venv/bin/python", "args": ["mcp/action_server.py"] }
  }
}
```

Select the Q&A model with `KEEL_MCP_MODEL` (e.g. `fake` for offline dev, or any
name from `models/`). The action server never writes unless a tool is called
with `execute: true`.
