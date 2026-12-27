---
schema: keel-doc/1
title: Models
kind: model
layer: backend
status: template
owner: TBD
public_api: none
tags: []
summary: Model backends the app/agents run on — adapters + registry behind one contract.
id: models-readme
created: 2026-06-17
updated: 2026-12-25
visibility: internal
canonical: true
---

# Models

Model backends the app/agents run on — adapters + registry behind one contract.

The catalog of **model backends** the system can run on. An agent is
reasoning/policy; it needs a *model* to actually run — this is where
those models live and how each is launched.

## What ships here

| Member | Purpose | Not for |
|--------|---------|---------|
| `budget.py` | The model-call budget a run is held to: `CountedModel` wraps any backend and raises `CallCapReached` on the call past the approved count without reaching it, `ModelMeter` builds one run's counted backend on its first call, `approve_resume` raises `RunNotApproved` for a saved run on another model or with more calls left than approved, `approve_same_flags` raises it for a saved run resumed with other flags than it was started with, `approved_cap` reads config/project.json `agents.max_model_calls`, and `SessionBudget` holds a long-lived caller (`mcp/qa_server.py`) to a total across all its runs, refusing with `SessionCapReached` the run whose bound would pass `agents.max_session_model_calls`, read by `approved_session_cap` | Choosing the model — `registry.py`; ending the process — each CLI turns the raise into an exit code; the eval harness's case cap — `evals.live.max_calls`, which `evals/_run.py` holds with a subclass of `CountedModel` |
| `claude_code_headless.py` | The `claude-code-headless` backend: shells out to `claude -p --model <m>` with the prompt on stdin and returns stdout, text-only by construction: the argv adds `--tools ""` (no built-in tool), `--restricted` (ignores user, project and local settings files), `--safe-mode` (no hooks, plugins, skills or CLAUDE.md), `--strict-mcp-config` (no MCP server), `--permission-prompts none` and `--no-session-persistence`, each a line of the CLI's own `--help`, and the child runs in an empty temporary directory removed after the call, so the settings the CLI finds on a host never decide what the model may do. The help documents no flag that caps turns; with no tool a call is one turn. An explicitly relative binary is resolved against the caller's directory before changing cwd; a bare name uses PATH. Non-text stdout is refused by type name only. A binary that is not on PATH, or that this user may not run, raises `ModelUnavailable` (absent); other start errors raise public `ModelStartError` with the error code; a non-zero exit raises `RuntimeError` (broken). Errors judge stderr line by line and hide it whole when any line carries a house credential shape, before truncation (`scripts/child_env.py` `carries_credential`). The CLI child gets the allowlisted environment plus `models.credential_env["claude-code-headless"]` (config/project.json, via `scripts/child_env.py`); a name the parent lacks is absent | Any HTTP endpoint — that is `openai_compatible.py`; offline tests or dry runs — that is `fake.py`; choosing which backend runs — `registry.py` |
| `config/` | Per-model configuration defaults (`default.example.toml`: default model name, launch flags), committed as examples only | API keys or any secret — those come from the environment (`api_key_env`), never a file here; which credential names a CLI child receives — config/project.json `models.credential_env`; the name→adapter map — `registry.py` |
| `contracts.py` | The `ModelBackend` ABC every adapter implements (`run(prompt, **opts) -> str`) and the public `RuntimeError` subclasses `IncompleteReply` (unfinished answer), `ModelStartError` (process start failure) and `ModelUnavailable` (absent backend), the owned error for a backend that cannot run here — distinct from one that ran and failed | Provider logic of any kind — an adapter; selection — `registry.py` |
| `fake.py` | The `fake` backend: deterministic, offline, no network and no binary; a supplied non-text reply is refused by type name only — what tests and disconnected development run on | Real inference; it echoes a canned answer, so a green run on `fake` proves the plumbing, not the model |
| `limits.py` | `timeout_seconds(adapter)`: the seconds one call of an adapter may take, its entry in config/project.json `models.timeout_seconds`, and `max_reply_bytes()`: the most one reply may hold, `models.max_reply_bytes`, both read through `scripts/config_loader.py`; an adapter with no timeout entry is `config_loader.NotSet`, a `ConfigError` naming the key and the entry to add, never an unbounded call | Ending the call — each adapter applies the limit itself; which adapter runs — `registry.py` |
| `openai_compatible.py` | The `openai-compatible` backend: any server speaking the OpenAI chat-completions wire format (OpenAI, Ollama, vLLM, an internal gateway) via stdlib `urllib`, key from the environment variable `api_key_env` names, which must be listed in config/project.json `models.credential_env.openai-compatible`; that, a `base_url` that is not an http or https URL with a host and no user part, query or fragment, written without a space, a control character, a backslash or a non-ASCII letter, and a `base_url` whose host `models.allowed_hosts.openai-compatible` does not list, is a `ValueError` at construction. An unreachable endpoint (refused, no route, unknown host) raises `ModelUnavailable`; a redirect is refused as a `RuntimeError`; an HTTP error status from a reachable one is a `RuntimeError` naming the endpoint and the code, never the server's reason phrase; every HTTP-call exception is an owned error carrying only the endpoint, exception class and HTTP status when present, without the original message or displayed chain; only `stop` or null/absent `finish_reason` is accepted; every other reason raises public `IncompleteReply` with that reason before content is read; tool-call replies have no supported text completion here; a body ending before its announced `Content-Length` raises the sanitized response error naming `IncompleteRead`; non-text content is refused by type name only; an unexpected reply is described by its type and member count, never by a member's name; a reply body past `models.max_reply_bytes` is a `RuntimeError`, read no further than one byte past the cap; a call still running `models.timeout_seconds.openai-compatible` seconds after it started is ended, each name resolution, connect, send and read waiting only the time left: `ModelUnavailable` while connecting or sending, an owned `RuntimeError` naming only the endpoint and exception class while reading the reply. Checks decoded HTTP responses with `config_loader.check_json_depth`; nesting past `JSON_MAX_DEPTH` raises the existing sanitized response error, naming only the endpoint and `RecursionError`. | The Claude Code CLI — that is `claude_code_headless.py`; holding a key — the environment does; choosing where the key may go — config/project.json `models.allowed_hosts` does |
| `options.py` | `configured_options(adapter, accepted)`: the `base_url` and `model` config/project.json `models.options` gives an adapter, read through `scripts/config_loader.py`; a name no adapter has, or an option its adapter does not take, is a `config_loader.WrongValue` naming it, never ignored | Admitting a host — `models.allowed_hosts`, checked by the adapter; choosing which adapter runs — `registry.py`; how long a call may take — `limits.py` |
| `redaction.py` | `redact(text, secrets)` and `declared_secrets(adapter)`: the one step that replaces the value of each variable `models.credential_env` declares for an adapter with `<hidden>` in every reply an adapter returns and in the CLI stderr an error carries, since an endpoint or a CLI may echo the credential it was sent; it also cuts percent-encoded (`urllib.parse.quote` with `safe=""`) and standard/urlsafe base64 UTF-8 forms; other re-encodings and split copies are not covered. `declared_secrets` refuses a non-empty value shorter than eight characters with a `ConfigError` naming its variable, excluding path variables ending `_DIR`, `_PATH` or `_FILE`: paths are not secrets and their values are never hidden. `RedactedText` is a string subclass that signals any replacement to evals, which refuse to score it or offer it as a promotion candidate | Describing a far-side reply in an error — that is each adapter, by type and count; which variables an adapter may read — config/project.json `models.credential_env` |
| `registry.py` | `get_model(name=None)` / `list_models()`: the name → adapter map and the default (`claude-code-headless`); an unknown name is a `KeyError` naming the options. `get_model` builds the adapter with config/project.json `models.options` for it, and a caller's own argument wins | Implementing a backend — write an adapter and register it here; agents import the name, never a concrete class |

`ModelUnavailable` is the **absent-versus-broken** split for models (ADR-K-0007's
rule, applied here): the doers that call a model — `scripts/hooks/on_stop_triage.py`,
`scripts/refactor_practice.py` — catch it, print `model unavailable (...); skipping`
and exit 0, because a hook that fires on a machine without a model must not
fail the event it was attached to. A model that runs and fails still raises:
that is a defect, and it stays loud.

## Model-call failure paths

The contract method is `run()`. There is no `complete()` method in this tree.
`IncompleteReply` and `ModelStartError` are public `RuntimeError` subclasses,
exported by `models`. The direct callers under `agents/` and `evals/` are:

| Caller | Incomplete reply or process start failure |
|--------|------------------------------------------|
| `agents/doc_reviewer/_brain.py` `_propose` | Logs the chunk path and incomplete reason, declines it and continues; start errors propagate to the entry point |
| `agents/doc_reviewer/_step.py` `propose` | Logs and returns `None` for an incomplete reply; start errors propagate |
| `agents/practice_refactor/_brain.py` `propose` | Logs and returns `None` for an incomplete reply, so the plan continues; start errors propagate |
| `agents/index_enforcer/_brain.py` `summarize_gap` | Propagates either named error before assigning a summary; the eval harness records a case error |
| `agents/wiki_navigator/_brain.py` `synthesize` | Propagates either named error; the eval harness records a case error and the MCP tool server returns `isError: true` |
| `agents/triage/_brain.py` `triage` | Propagates either named error; its hook reports exit 1 and the eval harness records a case error |
| `evals/_doers.py` `_prompt` | Propagates either named error to the harness |
| `evals/_run.py` `_Counting.run` | Retains an incomplete reason even when an edit doer declines; `run_live` records a case error, continues and emits no candidate for that case; start errors follow the same case-error path |

There are no direct model calls in `scripts/`, including its `hooks/` directory.
`scripts/doc_review.py`, `scripts/refactor_practice.py`,
`scripts/hooks/on_stop_doc_review.py` and `scripts/hooks/on_stop_triage.py`
report either escaped named error through the exit helper at exit 1, with the
reason and no traceback. `scripts/run_evals.py` reports the harness results.
Public agent library functions propagate a start failure to their caller.

`agents/` depend on this dir: an agent asks the registry for a
backend by name and calls `.run(prompt)`. To add a provider (an
Anthropic API client, a local model), drop in an adapter that
implements `ModelBackend` and register it — no agent code changes.

## Pointing an adapter at another server or model

config/project.json `models.options` maps an adapter to the `base_url` and
`model` `get_model` builds it with. It ships empty, so each adapter keeps the
defaults in its own constructor. A project on its own gateway writes both the
endpoint and the host it may send the credential to:

```json
"options": {
  "openai-compatible": {"base_url": "https://llm.example/v1", "model": "house-model"}
},
"allowed_hosts": {
  "openai-compatible": ["llm.example"]
}
```

`claude-code-headless` takes `model` only. An argument a caller passes, such as
one from `evals.live.model_options`, wins over the config one option at a time.
A `base_url` whose host is not listed is refused when the adapter is built, as
the next section says, so this key alone never moves a credential. Which
adapter runs with no name is still `models/registry.py` `DEFAULT_MODEL`.

## Where an adapter may send its credential

config/project.json `models.allowed_hosts` lists, per adapter that sends a
credential itself, the hosts it may send it to. It ships as
`{"openai-compatible": []}`: an empty list, so `openai-compatible` refuses
every `base_url`, its default one included, until the project lists the
endpoint's host. A project that calls an endpoint at
`https://llm.example/v1` and a local server at `http://127.0.0.1:8080/v1`
writes:

```json
"allowed_hosts": {
  "openai-compatible": ["llm.example", "127.0.0.1:8080"]
}
```

- **An entry is `host` or `host:port`, in one canonical form.** The host is
  a lower-case ASCII name, a dotted-quad IPv4 address or a bracketed
  compressed IPv6 address such as `[::1]:8080`; an internationalised name is
  written in its `xn--` form. check_X (through `scripts/child_env.py`
  `canonical_host_entry`) refuses an entry in any other form and names the
  form to write, and refuses a trailing dot, a wildcard, an IPv6 zone id, an
  IPv4-mapped IPv6 address and a numeric host other than a dotted quad.
- **An entry with no port matches only the scheme's default port**: 443 for
  https and 80 for http. `llm.example` admits `https://llm.example/v1` and
  not `https://llm.example:8443/v1`, which needs `llm.example:8443`.
- **Nothing matches by suffix, prefix or wildcard.** `llm.example` does not
  admit `sub.llm.example` or `llm.example.other.example`.
- **The check runs at construction**, before any request is built and before
  the credential variable is read. The `ValueError` names
  `models.allowed_hosts.openai-compatible` and the entry to add, never the
  URL's path or the credential.
- **A redirect is refused, never followed.** urllib's default handler would
  re-send a request answered 301, 302 or 303 as a GET, with the
  Authorization header, to the host the endpoint names. The adapter follows
  no redirect, and raises a `RuntimeError` naming the endpoint by scheme,
  host and port and the status, never the `Location`.
- **http goes only to a loopback address.** An `http` base_url is refused
  with a `ValueError` unless its host is a loopback address literal,
  `127.0.0.0/8` or `[::1]`, so the bearer token never crosses a network in
  clear text. A name is refused, `localhost` included, since it resolves
  through DNS or a hosts file: write `http://127.0.0.1:8080/v1` for a local
  server. Any other host needs https.
- **A proxy sees no credential.** An http request goes straight to its
  loopback address: the adapter uses no proxy for it, whatever `http_proxy`
  says. An https request uses the environment's `https_proxy`
  through a CONNECT tunnel, so the proxy sees the host and port only.

Defence in depth, not a sandbox: whoever can edit config/project.json can
list any host, and the check trusts DNS. The decision and its limits are
[docs/adr/keel/K-0018-model-endpoint-host-allowlist.md](../docs/adr/keel/K-0018-model-endpoint-host-allowlist.md).
