---
schema: keel-doc/1
title: Roadmap — pyverdex as the Python verification frontend
kind: doc
form: reference
layer: cross-cutting
status: draft
owner: Juan.Kok
summary: The ordered slices, open owner questions and found gaps for turning pyverdex into playbooks plus a deterministic measure-judge-loop layer (ADR 0009).
id: roadmap
created: 2026-11-24
updated: 2026-12-25
visibility: public
canonical: true
---
# Roadmap: pyverdex as the Python verification frontend

The decision record is [ADR 0009](adr/0009-python-verification-frontend.md).
This file holds the plan. **Planned** and **done** are kept apart; a slice is
done only when `make verify` is green on its branch.

**Goal:** a robust, end-to-end run that lets someone who does not read Python
be confident in code an agent implemented.

## Owner questions

| # | Question | Answer | Blocks |
|---|---|---|---|
| Q1 | Which runner ships first? | **Ruled (R7):** standalone. | S4 |
| Q2 | Where do targets live? | **Ruled (R8):** typed `targets:` in `config/default.yaml` plus `--target`. | S1 |
| Q3 | What proves a test for existing code can fail? | **Ruled (R9):** a killed planted mutant. New code still fails at base. | S4 |
| Q4 | Own the measuring tools? | **Ruled (R11, R17):** yes; their one home is the playbook pack; retire the sync script. | S0b |
| Q5 | Quarantine and nightly-only tests? | **Ruled (R10):** drop both. | — |
| Q6 | Label results "derived from code"? | **Ruled (R13):** no such category; tests never come from code. | S1 |
| Q7 | The split. | **Ruled (R17):** same product, different offerings; the hard files sit in the playbook with no duplicate. Conditions ruled in R23. | S0b, S5 |
| Q8 | Existing code with no written expectations. | **Ruled (R18, R19):** a new author sees only the interface and the owner's answers; three interface guards. | S4 |
| Q9 | Keel and the project ledger: when? | **Ruled (R21):** baseline, PR #15, Keel adoption (rehearsed on a copy), ledger, then S1. The ledger is private and stays outside this public repo. | S1 onward |
| Q10 | Where do the tests of the pack's checks and tools live? | **Ruled (R22):** beside them in the pack, pulled with it, run by `make verify`; none means the gate fails. | S0b, S2 |

## Slices (persistent formats first)

**S0 — A baseline.** Nothing has run in this checkout. Sync the tools the
existing way (into the ignored folder) and run `make verify` on the batch
farm inside the isolation wrapper (the suite runs the real mutation tool).
Record the result. PR #15 is landed: it changed the files S1 to S4 change.
This needs no open decision.

**S0b — The tools' one home (R17, R23).** Move the ten tools, byte for
byte, to their home in the playbook pack and run them from the copy this repo
carries; retire the sync script; change `.gitignore`, the structure checker's
exclusions and the agent rule files together. Only then, as its own change,
remove what a tool needs beyond the standard library and the tested project's
own test tools (today: pydantic for output shapes and ten range bounds, and
yaml in the log-contract tool).

**S1 — Formats.** The evidence file (versioned JSON, inputs digest): every
dimension says measured, not measured or not applicable; every test names the
plan row it proves; every file records which run wrote it. A test written
from an approved expectation that fails on existing code is a finding ("you
said X, the code does Y"): it has its own state and is kept, never rewritten
to pass. Typed `targets:`.
pyverdex reads the test-plan format the playbooks already write.

**S2 — Judges.** Standard-library checks reading only the evidence and the
diff: static (style, types, security, dependencies, dead and unreachable code,
swallowed errors), coverage, assertion quality, mutation kill rate,
traceability (every plan row has a test; no test without a row), author
separation (no run wrote both code and its tests), and anti-gaming (added
suppressions, `pragma: no cover`, coverage omits, target edits, deleted or
skipped tests). The CLI exits non-zero on any failure.

**S3 — Sandbox.** The mutation tool itself works on a copy and refuses to
edit in place, so it is safe wherever it ships. Under pyverdex it also runs in a private process namespace or a
no-network container, and the original is checked unchanged by hash. The same
sandbox gives each agent only its own inputs: the test author gets the plan
and the interface, never the implementation.

**S4 — The loop.** Plan (approved) → tests by one author → code by another
(a different model family where possible) → measure → judge, ending only on
the verdicts, a cycle or spend cap, or a stall, with the reason written down.
The mode that writes tests from coverage gaps is removed. For existing code:
extract the interface (no model), ask the owner plain-language questions,
turn surviving mutants into neutral questions (R19).

**S5 — Playbooks by pull request.** Pull the Python playbooks into this repo
(redacted) and push changes back to their source, both as pull requests. Fill
the playbook gaps: the unit, integration and mutation playbooks have checks
but no procedure; there is no static-analysis measure, coverage target, stall
rule, or check on the code-quality items in R16.

**S6 — Confidence outputs.** The plain-language verdict page (each
expectation, pass or fail, what was not measured); the real entry points run
from a clean clone and the lockfile, twice, to show they are idempotent;
changed code judged on its own.

**Queued, not planned yet:** the smallest test set (a report of tests that kill
no mutant and prove no plan row the others do not; never an automatic
deletion); tests held back from the code's author; CI running `make verify`;
Keel structure phases 2 to 4 (see Q9); the name-based join key (bare function
name, and `__init__` collapsed to its package), which the merged boundary and
per-test joins on main also use, so one function's lines can be credited to
another; recording which functions a test entered, keyed by file and
position, in place of inferring it from recorded lines (it would replace the
line rule PR #15 merged with). **Frozen:** new judgment-loop features until S1
to S4 land (ADR P4).

## In progress

- **Keel adoption (Q9), on its branch, not merged.** The template is applied
  at its current head and the tree follows it: structure check, lint, format,
  types, traceability, evals and the project's own tests pass. Not done,
  because `make verify` has not run green end to end. Its first step needs
  the pinned secret scanner installed (`make secrets-install`, a download the
  owner starts). The template's own test suite, run in parts on this branch,
  still fails in four places. Three are faults in the template that its
  maintainer session reproduced and has not yet released a fix for; the
  fourth is partly this project's own and is an open decision for the owner
  (the one read in `src/pyverdex/procenv.py` stays a finding even once the
  template's copy is fixed, and the template's exception list has no room
  for it). They are: the
  manifest-refusal cases for `config/project.json` (they count this project's
  process starts as extra errors), the gRPC case of the environment check (it
  reads this project's dependencies) and the `make unit` effect proof that
  runs it, and the settings-reference check for environment reads (it does
  not use the baseline). `config/gate-baseline.json` records what the gates
  still find and turns each into a failure on the date
  `config/project.json` `expiring_tier.expires` holds: the environment and
  pattern findings in the helper copy the template itself generates under
  `src/pyverdex/childenv/`, the one read of operator-declared variables in
  `src/pyverdex/procenv.py`, and the design records written before the
  template asked for an "Alternatives considered" section (the alternatives
  were not recorded then, and are not invented now).
- **The sync script (R17).** It is a Python script now
  (`scripts/sync_vendor.py`), because the template's shell gates need tools
  this project has no other use for. Retiring it is still S0b.

## Done

- **Baseline on main, each gate run inside the isolation wrapper:** structure
  pass; ruff pass; pytest pass (181 tests, exit 0); mypy **fail**, 48 errors
  (39 in the copied-in tools, 9 in this repo's code); frontend tests **not
  run** (no `node_modules`, and the target passes by skipping). So
  `make verify` is red on main. PR #15's branch gives the same four results
  (pytest exit 0; its test count was not captured), so it adds no failure.
- **PR #15 merged.** Its two measurements (failure paths, boot) are on main.
  Four independent review rounds each failed it for a false pass or a false
  zero; the fixes closed the first three: the lines that count are read from
  the compiler's line tables, each handler or factory reads ran, did not run
  or unknown, and a test checks the rule against a real tracer. A later
  review's five findings are also closed: a target's own static coverage
  label is no longer credited as a test, source with a byte order mark or a
  coding line is read, and an unmeasured count is exported as unknown, not
  zero. Open, and merged with the owner's agreement:
  - a function and a method with one name share a key;
  - `m.py` and `m/__init__.py` share a module name;
  - the copied-in boundary detector skips files with a byte order mark or a
    non-UTF-8 encoding.

- **Three of those open points closed.** A generator or coroutine can be
  entered outside a test and continued inside one without a trace, so it
  reads "did not run" only when its first line ran under no label at all;
  entered outside a test, it reads unknown. A static label written as an
  environment reference is compared in its expanded form, expanded against
  what the test run's process receives. The engine's own per-test run stamps
  its own mark in place of the target's static label, so which run recorded
  the data is read from the data: a test spelled like the target's label is
  kept, and a label from another run that was combined in is never a test.
  The two that remain need the join key queued above; the last is in the
  copied-in tools, whose home is the playbook pack (S0b).
- ADR 0009 drafted (status: proposed); rulings R1 to R24 recorded.
- Read-only audits of both sides: the older test skills against the current
  playbooks, and this code against the playbook check contract.
