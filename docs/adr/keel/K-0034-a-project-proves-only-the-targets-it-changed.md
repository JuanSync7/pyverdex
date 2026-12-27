---
schema: keel-doc/1
title: "ADR-K-0034: a project proves only the make targets it changed"
kind: adr
layer: n/a
status: accepted
owner: TBD
tags: [adr, template, make, effect-labels, copier]
summary: "In a generated project tests/integration/test_make_target_effects.py runs only the [local] targets that differ from what keel shipped, and the few whose effect a config file decides. A copier task writes config/shipped-targets.json from the template checkout: a digest per target rule, per Makefile line outside a rule and per program a recipe reaches. It fails closed: no usable record, or a difference it cannot place, runs every target. keel runs every target itself, in its own tree and in a minimal render."
id: docs-adr-0034-a-project-proves-only-the-targets-it-changed
created: 2026-12-25
updated: 2026-12-27
visibility: internal
canonical: true
---

# ADR-K-0034: a project proves only the make targets it changed

**Status:** accepted 2026-12-26 by the maintainer, on issue #74. It narrows point 5 of
[ADR-K-0011](K-0011-make-target-effect-labels.md) for a generated project.

## Context

`tests/integration/test_make_target_effects.py` runs every `[local]` target to prove
its label. In a minimal project that was one test of 136 s, in a suite of 314 s, and
it ran 35 targets keel had already run. A target's effect depends on its recipe and
on the programs the recipe runs, so a project that changed neither learns nothing.

## Decision

- **A record of what keel shipped arrives with the project.** A copier task,
  `scripts/jobs/record_shipped_targets.py`, writes `config/shipped-targets.json`: a
  digest for each target's rule, for each Makefile line outside a rule, and for each
  program a recipe reaches. It reads the template checkout and nothing of the project,
  so the record depends on the template version alone.
- **The effect proof runs a target that differs from the record**, and prints the
  reason. `docs/guides/deterministic-checks.md`, under "Which targets a project proves
  again", lists what counts as a difference and what is not seen.
- **It fails closed.** With no record, or one it cannot read, every target runs. So does
  every target when a line outside a rule changed, or was added and could reach a
  shipped recipe.
- **Nine targets always run.** A config file decides where they write or what they run:
  `demo`, `eval`, `fmt-check`, `lint-py`, `run`, `site-data`, `site-static`, `trace` and
  `typecheck-py`. A project edits those files from its first day.
- **keel runs every target**, in its own tree and in a minimal generated project. The
  second run also fails a target that imports a module the reader did not reach, or
  that writes a git-ignored file and is not one of the nine.

## Consequences

- An untouched minimal project runs 9 targets of 35.
- A project that edits `scripts/check_structure.py` runs each target that reaches it,
  as long as the edit stays.
- An existing project gets the record on its next `copier update`. Until then, and
  after an update with `--skip-tasks`, more targets run, never fewer.
- `make unit`, `make e2e` and `make smoke` are left out while their recipes are as
  shipped, though they run the project's own tests. `make test` runs the same tests
  under `tests/isolation_guard.py`, which does not see a process a test starts.
- `make_targets.effect_proof_skip` keeps its meaning.

## Alternatives considered

- **A digest file committed in keel.** Every change to a script would have to rebuild
  it, and two branches that each change a script would conflict in it.
- **The project's own git history as the record.** The commit that holds an update also
  holds the project's edits, and a CI clone may have no history.
- **One digest over all shipped programs.** Simpler, but one edited script would run
  every target from then on.
- **Any change to `config/project.json` or `pyproject.toml` runs every target.** Every
  project changes both, so nothing would be saved. The nine targets stand in for it.
- **No proof in a project.** A target a project adds is the one nobody has run.
