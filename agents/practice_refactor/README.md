---
schema: keel-doc/1
title: Practice refactor
kind: agent
layer: backend
status: template
owner: TBD
public_api: agents/practice_refactor/__init__.py
tags: [agent, refactor, practices, corpus, gate]
summary: Walks the corpus KG and refactors each chunk toward a named practice, gating every edit on make verify.
id: agents-practice-refactor-readme
created: 2026-07-07
updated: 2026-12-25
visibility: internal
canonical: true
---

# Practice refactor

Walks the corpus KG and refactors each chunk toward a named practice, gating
every edit on `make verify`.

The **applying** companion to the coding-practices catalogue: where the gate
(`check_structure.py` / ruff / mypy) *enforces* the practices on new code, this
agent brings *existing* code toward one **named** practice from
`config/practices.json`, one bounded corpus neighbourhood at a time. It walks the
graph with the read-only `query_corpus` tool, keeping only the chunks at a level
in `config/project.json` `corpus.served_visibilities` both in the corpus and in what the chunk's
file states on disk now (`config_loader.is_served_now`), so a confidential
chunk's text, or one whose file was reclassified after the corpus was built,
never reaches a prompt; the propose step asks the file's level again. It gates a green baseline with
`run_make_target`, then for each chunk proposes one bounded edit and applies it
through `apply_refactor` — which gates on `make verify` and attempts to restore
planned files one at a time on red. A failed restore is `RollbackError`, naming
every unrestored file; startup replays interrupted targets from the durable journal. So the agent **cannot mark a chunk done unless it satisfies
the very rule the gate encodes**. The model call is text-only by construction, not by the prompt's say-so: the `claude-code-headless` adapter passes the CLI no tool, ignores its settings, hooks and MCP servers and runs it in an empty directory (`models/README.md`), so `propose` cannot run a command or write a file whatever the host's Claude Code settings hold.

It is thin: policy + prompt only. The real work lives in `scripts/` doers,
invoked as **tools** (per the specs in `agents/tools/`, declared in `tools.md`);
control flow is a neutral `Plan` on a `Runtime`; the model comes from `models/`.
The entry point is `refactor(...)`, returning a `RefactorReport`. The second
public symbol, `propose(practice, practice_def, node, backend=b)`, is the one
model call per chunk: one bounded edit spec, or `None` for a decline or a chunk
with no path (which spends no call). The eval harness (`evals/_doers.py`) drives it on a recording backend, so a replayed case judges the real prompt and parser and calls no model. It
**defaults to dry-run**: `refactor("<practice>")` walks the graph, gates the
read-only baseline, and reports the candidate chunks + the prompt it *would*
send, writing nothing; `refactor("<practice>", execute=True, max_model_calls=1)` proposes and applies
the gated edits, with a durable per-chunk loop that resumes after a crash. `max_model_calls=None` is the default; execute mode requires an approved count, enforced by `ModelMeter`. A saved
run resumes only for the request that made it: its root, practice, a digest of
the practice's `config/practices.json` definition as resolved at the start
(`practice definition`), `gate`, `max_nodes` and `execute` are recorded with the
snapshot, and a resume under
another is refused, naming the field, before any step, with the snapshot kept:
a changed root, `gate` or `execute` raises `models.RunNotApproved` (the flag
check below runs first), and a changed practice, practice definition or
`max_nodes` raises `runtimes.ResumeRefused`; `scripts/refactor_practice.py` ends it with exit 2 through
`report`. `tests/integration/test_practice_refactor.py` holds the case.
The registry is read through `scripts/config_loader.py` under the requested
root. Only a found row or a valid registry with no matching row (`None`) can
be digested. A missing, unreadable or malformed registry raises `ConfigError`
before any step or cached definition is used; `scripts/refactor_practice.py`
reports it through `report` as exit CONFIG (USAGE for merge conflicts).
`tests/integration/test_practice_refactor.py` holds the read and parse failures.

Before a resume, `refactor` compares the saved root by resolved path, gate and
execute with the caller's values. A difference or an unrecorded field raises
`models.RunNotApproved` before any step, naming the field and the checkpoint
to remove to start afresh. Execute resumes also compare the approved model
and require the remaining model-call count to fit this run's approval.
`tests/unit/agents/test_practice_refactor_step.py` pins execution-field refusals.

A corpus walk that `scripts/query_corpus.py` refuses, as it refuses a corpus it
cannot read, raises the third public symbol, `WalkRefused`, a `RuntimeError`
carrying the exit helper's three parts (what failed, on which input, what to do),
before the baseline gate and any model call. `scripts/refactor_practice.py` ends
a run that raises it with exit 2 through `report`.
`tests/integration/test_practice_refactor.py` holds both cases.

Its vendor-specific trigger is the `.claude/skills/practice-refactor/` skill; its
thin CLI entrypoint is `scripts/refactor_practice.py`. See
[coding-practices](../../docs/guides/coding-practices.md) for the catalogue.

The apply doer recovers before applying the next spec and logs recovered paths.
A refusal after the startup journal check that leaves no edit in the tree carries `applied: false`; an ordinary
refusal skips the chunk and logs its error.
A `journal_conflict: true` or `lock_busy: true` report stops the loop for
evidence inspection or retry after the lock is released. A rollback failure
(`error` starting with `RollbackError:`) or an unexplained missing `applied` verdict also
stops before another chunk or model call, naming the chunk and warning that
the tree may be unrestored. Inspect the tree and retained journal before retrying.

Walk, baseline and apply reports pass through `scripts/tool_reports.py`
`read_report`. Blank, non-JSON, deeply nested or wrong-shaped reports raise
`ToolReportUnreadable`, carrying the exit helper's three parts and naming the
repo-relative tool, status, root, stderr and remedy. Walk requires a list of
objects; baseline and apply require objects. The refusal stops before baseline,
proposal or the next chunk respectively. The CLI reports it as FAILED
(exit 1); a nonzero query keeps `WalkRefused` and USAGE (exit 2). Readable
baseline and apply reports keep their typed `ok` and `applied` verdicts even
with nonzero status, unless apply reports a rollback failure or omits `applied`. `tests/integration/test_practice_refactor.py` holds the report-shape cases, `tests/unit/agents/test_tool_report_fields.py` the rollback failure and `tests/integration/test_refactor_refusals.py` the real refusals.
The agent calls `require_field` for baseline `ok` and apply `applied`
(booleans), `recovered` and, on success, `files` (lists of strings). Optional
`journal_conflict` and `lock_busy` must be booleans and `error` a string when
present. Missing or mistyped required fields raise `ToolReportUnreadable`,
except the missing `applied` stop described above.

An `IncompleteReply` from the backend declines that chunk and logs its path
and reason; the next chunk continues. A `ModelStartError` stops the run and
the CLI reports a failure (exit 1) with that reason. Neither is an unavailable
backend skip. Both errors are public `RuntimeError` subclasses in `models`.

The report's `declined` field names each chunk id and file the model declined,
including an empty or unusable edit reply and `IncompleteReply`. These chunks
also remain in `skipped` for compatibility. The command prints each as
`model declined` and counts declines apart from accepted edits and other skips.
