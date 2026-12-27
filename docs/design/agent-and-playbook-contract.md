---
schema: keel-doc/1
title: Agent and playbook contract
kind: design
layer: cross-cutting
status: stable
owner: TBD
tags: [agents, tools, runtimes, models, playbooks]
summary: The implementation boundaries and enforced guarantees for agents, tool cards, runtime adapters and playbooks.
id: docs-design-agent-and-playbook-contract
created: 2026-12-23
updated: 2026-12-25
visibility: internal
canonical: true
---

# Agent and playbook contract

This document defines the implementation boundaries a contributor needs when
adding an agent, tool card, runtime adapter or playbook.
It distinguishes executable guarantees from authoring rules that require review.
The decisions belong to [the runtime ADR](../adr/keel/K-0003-agent-control-flow-runtime.md),
[the agent-surface ADR](../adr/keel/K-0002-agent-surface-and-discovery.md),
[the edit-boundary ADR](../adr/keel/K-0026-agent-edits-cannot-reach-the-judge.md)
and [the playbook-source ADR](../adr/keel/K-0032-playbooks-come-from-agent-kit-not-the-vault.md).

## Agent files and boundaries

An agent is an importable reasoning and policy package under `agents/`.
CONVENTIONS §13 defines its authoring layout.
Use [the agent roster](../../agents/README.md) to choose an existing example.
Transport exposure follows [the agent-surface guide](../guides/agent-surface.md).

| File in `agents/<name>/` | Responsibility | Enforcement and limit |
|---|---|---|
| `__init__.py` | Re-export the public entrypoint through `__all__`. | CONVENTIONS §13 requires this layout; review holds its presence, because `scripts/check_structure.py` `check_C` requires one only under `src/`. Here `check_C` warns when a present file breaks the `__all__` rule. `check_D` rejects cross-package imports of private modules in its code roots. |
| `_brain.py` | Hold policy and coordinate domain work through `src/`. | `agents/AGENTS.md` states this boundary; no gate proves the separation of reasoning from domain logic. `check_O` holds Python module headers in its code roots. |
| `prompt.md` | Hold the agent's system prompt. | CONVENTIONS §13 requires the file; no gate requires its presence or proves that the brain loads it. It carries no frontmatter, so `is_governed` in `scripts/corpus_level.py` leaves it out of `check_A`. |
| `tools.md` | Declare links to the shared cards the agent uses. | `check_G` requires each manifest tool to exist and name the agent in `Used by`. In reverse, each card's named agent must have a manifest listing that card, so a missing manifest fails this direction. An agent named by no card can omit the manifest without failing this check; presence remains a CONVENTIONS §13 review obligation. |
| `README.md` | Explain the agent's public result and scope. | `check_B` requires the file; `check_A` validates frontmatter. `check_F` judges tool/agent ownership, including configured default ownership. |
| `AGENTS.md` and `CLAUDE.md` | State local rules and import them from the vendor pointer. | `check_B` requires `CLAUDE.md`; `check_I` requires the sibling pair and the regular, exact pointer file. `check_A` governs the rules frontmatter. |

These check letters name functions in `scripts/check_structure.py`.
They validate declared structure rather than the quality of an agent's answer.
The `triage` exception and the structured results of the other agents are
documented in the [agent roster](../../agents/README.md).

## Run request and control flow

`runtimes/contracts.py` defines `Runtime.run`, rather than a request dataclass.
Its request consists of a `Plan`, optional state, and the keyword arguments
`execute`, `checkpointer`, `run_key`, `resume`, `on_event` and `identity`.
Import these public contracts through `runtimes/__init__.py`.
`runtimes/registry.py` resolves an engine through `get_runtime`.
An unknown engine raises `KeyError`.
Selecting the optional adapter returns an instance without importing its dependency.
`runtimes/langgraph_adapter.py` imports that dependency inside `run()`, where
an absent dependency raises `ImportError`.

| Contract type | What a caller can rely on | Mechanism |
|---|---|---|
| `Step` | An ordinary `run(state)` may mutate its state and return a dictionary merged over those mutations; `None` adds no update. | `runtimes/contracts.py` and the executors implement the merge; `tests/unit/runtimes/test_runtime_contract.py` exercises state changes. |
| `Edge` | Outgoing edges are tried in declaration order; the first unconditional or true edge wins. If no edge matches, the run ends. | `Plan.next_from` is shared routing code in `runtimes/contracts.py`. |
| `Plan` | `entry` names the initial node; edges may form cycles. Reserved state keys and `END` are refused as step names. | `Plan.__post_init__` rejects reserved names; `Plan.step` raises `KeyError` for a missing node. This is not complete graph validation. |
| `TraceEntry` | The ordered trace records a finished or skipped node, its declared effect, whether it ran and its skip reason. | Both executors construct entries; `tests/unit/runtimes/test_runtime_equivalence.py` compares engine behavior. |
| `RunResult` | `state` and `trace` accompany `completed` or `paused`; a paused result carries the interrupt payload. | The executors return the constants from `runtimes/contracts.py`; exceptions propagate instead of becoming a failed status. |

Both executors skip `writes` and `model-call` steps unless `execute=True`.
The guard skips both fan-out selection and its body.
`read-only` steps still run during a dry run.
`tests/unit/runtimes/test_runtime_equivalence.py` pins the effect guard.
Effects are declarations: neither `Step` nor the executor inspects a callable
to prove that its actual effects match its label.
`Step` does not validate membership in `EFFECTS` at construction.
Review must choose the declared vocabulary described under [tool cards](#tool-cards-and-registration).

`Plan.next_from` gives each predicate public state with deep-copied values
where copying succeeds.
A value that refuses copying is shared, so mutations inside it can escape.
Predicates receive no interrupt hook; put approvals and updates in steps.
`tests/unit/runtimes/test_runtime_contract.py` covers predicate isolation and its limits.

For `Step.fan_out`, both executors materialize items and deep-copy each
state/item pair before any body runs.
Body mutations stay local; only returned values are collected under the step name.
Results retain item order.
The reference executor runs items sequentially.
The compiled adapter may run non-writing items concurrently on fresh calls.
Writing items and resumed fan-out run serially.
On fresh concurrent fan-out, items after an item that pauses may already have
run, including model calls; `runtimes/langgraph_adapter.py` documents this cost.
These guarantees are exercised by `tests/unit/runtimes/test_runtime_contract.py`.

## Pause, resume and durability

`interrupt(state, payload)` raises `Pause` through the engine hook on its first encounter.
The executor returns a paused result without a completion trace for that step.
A paused ordinary step preserves its preceding state mutations.
A paused fan-out retains no partial body results.
On resume the step restarts, so code before the interrupt can run again.
The first interrupt in the saved paused step consumes the supplied answer.
An unused answer is discarded when that step ends.
`tests/unit/runtimes/test_runtime_contract.py` exercises these rules.
Resuming a paused `writes` or `model-call` step requires `execute=True`;
both executors reject the resume with `RuntimeError` otherwise.

Pass a `Checkpointer` and `run_key` to retain boundary snapshots.
`FileCheckpointer` persists JSON snapshots for recovery across processes,
including paused runs, with the reference in-process executor.
`MemoryCheckpointer` retains snapshots only in the current process.
`tests/integration/test_runtime_durability.py`
`test_file_resume_keeps_approval_then_saves_write_on_routing_failure` proves
file-backed pause, approval and recovery through a fresh checkpointer.
An explicit `resume` requires an existing snapshot.
`runtimes/_identity.py` compares its saved identity with the identity supplied
by the caller before any resumed step.
Missing or different identities raise `ResumeRefused` while keeping the snapshot.
The caller chooses which request fields enter identity; the runtime cannot
discover omitted fields.
`tests/unit/runtimes/test_runtime_equivalence.py` covers identity refusal across engines.

`runtimes/_inprocess.py` and `runtimes/langgraph_adapter.py` strip reserved
engine keys from step updates and reject them in initial or restored state.
Both engines save snapshots after completed steps, never before a body runs.
A mid-step exception or process kill leaves the last snapshot for retry.
Effects before that failure may repeat on resume.

If an ordinary boundary save fails after an authorized `writes` or `model-call`
step finishes, `runtimes/_checkpoint.py` attempts a `result_not_saved` refusal marker.
Both engines use this fallback for ordinary steps and whole fan-out visits,
including a visit that completed after resuming a pause.
The marker records the finished cursor and this run's previous snapshot's state and trace.
Only a snapshot saved or resumed by this invocation supplies previous context.
Otherwise it records the run's initial public state and empty trace.
An initial state JSON cannot hold falls back to empty state.
Keeping this context lets agents validate their saved execution flags before
reaching the engine's refusal.
Resume refuses the marker before any step or predicate, naming the step, plan
and checkpoint, and keeps it for operator review.
The message directs the operator to inspect what the step wrote or spent and
reconcile its effects.
It states that clearing the checkpoint starts again from the first step and
repeats the earlier steps too.

When routing raises, the same helper first tries to save the completed result
with `step_done`, so resume retries routing without repeating the finished body.
If that result save fails after an authorized effect, it uses the same refusal marker.
The original boundary or routing error remains raised.
Save and fallback-load failures are chained without replacing an error's existing cause;
process interrupts during saves propagate directly and can leave an older snapshot,
so resume can repeat the finished step.
The result save is attempted before any fallback read.
A failed fallback read still permits a marker-save attempt using initial context.
If the marker save fails as well, as on a full or vanished disk, the older
snapshot stays and resume repeats the step.
These boundaries do not make an external side effect atomic with its checkpoint.

A successful boundary adds no read or extra checkpoint write.
The initial public JSON context is captured in memory once per invocation.
A failed effectful boundary adds at most one previous-context read and one marker-save attempt.
Read-only and dry-run visits add no marker write.
Pause saves retain their existing behavior: a saved pause restarts its step,
including code and fan-out items before the interrupt.
A failed pause save likewise leaves the previous snapshot for retry; no finished
result exists to mark, and its prefix may already repeat under the pause contract.
Existing marker-free checkpoints retain their resume and identity rules.
Completion clears the snapshot through the checkpointer.
A failed checkpoint clear can leave a snapshot that repeats a finished step.
An event-callback error before the boundary save can also repeat a finished step.
`tests/unit/runtimes/test_runtime_contract.py` and
`tests/unit/runtimes/test_checkpoint.py` exercise these boundaries on both engines.
Starting without a checkpoint or explicitly clearing one permits effects to repeat.
Design repeat-safe step bodies using [the idempotency guide](../guides/idempotency.md).

`on_event` receives progress for completed or skipped steps from the executors.
It is a callback, not a persisted event delivery protocol.
The runtime contract supplies no delivery acknowledgement or retry guarantee.

## Bounds and diagnostic text

Both executors cap node visits per invocation using their `max_steps` argument,
or the loaded `runtimes.max_steps` setting. A fan-out visit counts once, and a
resume starts a fresh budget. Exceeding the cap raises the same `RuntimeError`;
it is not a terminal result status.
`tests/unit/runtimes/test_runtime_contract.py` exercises the bound on both engines.

Model-call budgets live in `models/budget.py`, outside `Runtime.run`.
`CountedModel` counts before invoking its backend, including calls that raise.
It refuses a call past its cap without invoking the backend.
`ModelMeter` builds that counted backend lazily; the brains of `doc_reviewer`,
`index_enforcer`, `practice_refactor` and `wiki_navigator` wire it into their plans.
`agents/triage/_brain.py` instead wraps its chosen backend directly in
`CountedModel` only when `max_model_calls` is supplied; an injected backend
without that argument relies on the caller's budget.
`tests/unit/models/test_budget.py` holds the counter behavior.
Budget approval, session limits and resume remedies are described in
[limits and troubleshooting](../guides/limits-and-troubleshooting.md).
The runtime itself promises no token or monetary budget.

Tool children use `scripts/resource_limits.py` `run_tool` for configured time
and output limits.
`tests/integration/test_agent_tool_limits.py` checks the agent wiring and bans
`subprocess` imports under `agents/` and `mcp/`, excluding configured left-out trees.
`scripts/tool_reports.py` raises `ToolReportUnreadable` for malformed report
containers; `require_field` validates consumed field types.
Its reader leaves a nonzero return code for the caller to interpret.

Redaction belongs to model adapters, not to `RunResult` or runtime exceptions.
`models/redaction.py` replaces declared credential values and their supported
percent-encoded and base64 forms with `HIDDEN`.
`tests/unit/models/test_redaction.py` pins those transformations.
`models/claude_code_headless.py` sanitizes child output before bounding an error excerpt.
`models/openai_compatible.py` sanitizes response failures at its adapter boundary.
There is no general scrubber for arbitrary step exceptions, state, interrupt
payloads or tool stderr; `scripts/tool_reports.py` includes stderr in diagnostics.
Keep credentials out of these values.
Split secrets and other encodings are outside `models/redaction.py`'s guarantee.

## Tool cards and registration

A card describes invocation; its `public_api` names the implementing script.
Register the card in the tool index's roster (`check_S`), link it from each
using agent's `tools.md`, and name those agents under the card's `Used by`
(`check_G` enforces the bindings described in the agent-files table).
This manifest is documentation, not a runtime capability sandbox.
Neither executor reads it to authorize a Python call.

`check_F` loads the schema named by `tool_spec.schema` and validates required
card fields, the effect vocabulary and invocation of `public_api` by `tool_command`.
It also validates the ordered card sections, the opening effect word in
`Side effects` and a negative-scope bullet in `When to use`.
`tests/integration/test_tool_card_drift.py` compares argument tables with script flags.
Use [the tool index](../../agents/tools/README.md) and CONVENTIONS §10 for card syntax.

The allowed card effects are `read-only`, `writes` and `model-call`, owned by
`config/tool_spec/tool-spec.schema.json`.
`runtimes/contracts.py` uses the same words for steps.
No gate automatically binds a step label to the card for a callable it invokes.
Review holds that correspondence.
Actual child-process and writer disciplines follow the existing
[Python style](../guides/python-style.md), [shell style](../guides/shell-style.md)
and [idempotency](../guides/idempotency.md) guides.

## Provider and engine boundaries

Model provider wiring belongs in `models/` adapters and their registry.
Runtime engine wiring belongs in its adapter and the lazy registry loader.
Vendor trigger wiring belongs in a thin trigger over a neutral doer.
CONVENTIONS §7, `agents/AGENTS.md` and `runtimes/AGENTS.md` state these rules.
They do not impose a repository-wide ban on vendor words in documentation.
No gate proves vendor independence from arbitrary implementation text.
`tests/unit/runtimes/test_runtime_equivalence.py` checks behavior of the
registered engines, rather than proving every possible adapter equivalent.
Follow [the runtime overview](../../runtimes/README.md) for engine selection
and [the model overview](../../models/README.md) for backend selection.

## Playbooks

keel ships no playbook and no tool that copies one.
[ADR-K-0032](../adr/keel/K-0032-playbooks-come-from-agent-kit-not-the-vault.md) names the public
repository `JuanSync7/agent-kit` as the one source, and its own tool as the copier.
keel adds the first pinned item once that repository has a release.

A playbook does not register an executable agent or attach itself to a plan.
The runtime executes `Step` callables.
Connecting a playbook's instructions to agent policy is an author's responsibility,
with no gate proving that the agent follows those instructions.

## Corrections log

- 2026-12-23: Corrected fallback read order and run-local marker context; restored
  checkpoint-clear and event-callback replay residuals.
- 2026-12-23: Corrected durability to describe completed-effect save fallback,
  preserved approval context, retryable pauses and the replay risk when both saves fail.

## Defence record

| Feature | Question | Answered in | Verdict | Change or cut |
|---|---|---|---|---|
| Effect guard | Can a dry run execute writes or model calls? | Run request and control flow | defended | — |
| Durability | Can a paused reference run recover from a persisted snapshot? | Pause, resume and durability | defended | — |
| Effect truth | Does an effect label prove the callable has no other effects? | Run request and control flow | gap | Cut: actual callable effects require review; executors enforce the declared label |
