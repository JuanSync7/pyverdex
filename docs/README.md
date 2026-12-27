---
schema: keel-doc/1
title: Docs
kind: doc
form: index
layer: n/a
status: template
owner: TBD
public_api: none
tags: []
summary: Documentation organized by purpose and audience, not by source file.
id: docs-readme
created: 2026-06-17
updated: 2026-12-27
visibility: public
canonical: true
---

# Docs

Documentation organized by purpose and audience, not by source file.

Where to start:

- [The guide index](guides/README.md) lists every guide, who it is for and
  what it is not for.
- [Your project's ADRs](adr/README.md) are numbered from `0001`;
  [the template's own ADRs](adr/keel/README.md) are cited as `ADR-K-NNNN`.
- [CONVENTIONS.md](../CONVENTIONS.md) is the source of truth for labels and the
  directory taxonomy.
- [The settings reference](reference/settings.md) lists every setting keel
  reads, with its default and what changing it does.
- [The feature catalogue](reference/features.md) lists every feature keel
  ships, with how to run it, its limits and which projects receive it.

| Subdir | Audience | Content |
|--------|----------|---------|
| [architecture/](architecture/README.md) | builders | system shape, components, data flow |
| [specs/](specs/README.md) | builders/QA | requirements + acceptance criteria |
| [design/](design/README.md) | builders | per-feature design, task breakdown, contracts |
| [guides/](guides/README.md) | adopters and contributors (each guide's row says which) | user guides, engineering guides, how-tos |
| [reference/](reference/README.md) | everyone | per-module reference (the only part that thinly mirrors `src/`); the settings reference, `reference/settings.md`; and the feature catalogue, `reference/features.md` |
| [adr/](adr/README.md) | builders | Architecture Decision Records (numbered, immutable) |

Before writing anything here, read **[doc-style](guides/doc-style.md)** — how
prose is written in this repository, and the twin of
[python-style](guides/python-style.md) for code. `make check-docs` gates the
mechanical half; `make doc-review` reports the rest.

## Repository document map

Every shipped Markdown document is linked below or from an index above.
The links include each directory's rules file, `AGENTS.md`; the one-line
`CLAUDE.md` beside it only imports that file and is not listed.
The guide and decision lists below keep their individual records reachable
through index links as well as the descriptive rosters.

| Directory | Documents |
|-----------|-----------|
| `./` | [AGENTS.md](../AGENTS.md) · [CONTRIBUTING.md](../CONTRIBUTING.md) · [CONVENTIONS.md](../CONVENTIONS.md) · [README.md](../README.md) |
| `.claude/` | [README.md](../.claude/README.md) |
| `.claude/skills/doc-review/` | [SKILL.md](../.claude/skills/doc-review/SKILL.md) |
| `.claude/skills/practice-refactor/` | [SKILL.md](../.claude/skills/practice-refactor/SKILL.md) |
| `agents/` | [AGENTS.md](../agents/AGENTS.md) · [README.md](../agents/README.md) |
| `agents/doc_reviewer/` | [AGENTS.md](../agents/doc_reviewer/AGENTS.md) · [README.md](../agents/doc_reviewer/README.md) · [prompt.md](../agents/doc_reviewer/prompt.md) · [tools.md](../agents/doc_reviewer/tools.md) |
| `agents/index_enforcer/` | [AGENTS.md](../agents/index_enforcer/AGENTS.md) · [README.md](../agents/index_enforcer/README.md) · [prompt.md](../agents/index_enforcer/prompt.md) · [tools.md](../agents/index_enforcer/tools.md) |
| `agents/practice_refactor/` | [AGENTS.md](../agents/practice_refactor/AGENTS.md) · [README.md](../agents/practice_refactor/README.md) · [prompt.md](../agents/practice_refactor/prompt.md) · [tools.md](../agents/practice_refactor/tools.md) |
| `agents/tools/` | [AGENTS.md](../agents/tools/AGENTS.md) · [README.md](../agents/tools/README.md) · [accountability_report.tool.md](../agents/tools/accountability_report.tool.md) · [apply_refactor.tool.md](../agents/tools/apply_refactor.tool.md) · [build_corpus.tool.md](../agents/tools/build_corpus.tool.md) · [link_corpus.tool.md](../agents/tools/link_corpus.tool.md) · [query_corpus.tool.md](../agents/tools/query_corpus.tool.md) · [review_docs.tool.md](../agents/tools/review_docs.tool.md) · [run_make_target.tool.md](../agents/tools/run_make_target.tool.md) · [structure_check.tool.md](../agents/tools/structure_check.tool.md) |
| `agents/triage/` | [AGENTS.md](../agents/triage/AGENTS.md) · [README.md](../agents/triage/README.md) |
| `agents/wiki_navigator/` | [AGENTS.md](../agents/wiki_navigator/AGENTS.md) · [README.md](../agents/wiki_navigator/README.md) · [prompt.md](../agents/wiki_navigator/prompt.md) · [tools.md](../agents/wiki_navigator/tools.md) |
| `api/` | [AGENTS.md](../api/AGENTS.md) · [README.md](../api/README.md) |
| `api/rest_fastapi/` | [AGENTS.md](../api/rest_fastapi/AGENTS.md) · [README.md](../api/rest_fastapi/README.md) |
| `api/rest_fastapi/aad/` | [AGENTS.md](../api/rest_fastapi/aad/AGENTS.md) · [README.md](../api/rest_fastapi/aad/README.md) |
| `config/` | [AGENTS.md](../config/AGENTS.md) · [README.md](../config/README.md) |
| `containers/` | [AGENTS.md](../containers/AGENTS.md) · [README.md](../containers/README.md) |
| `demo/` | [AGENTS.md](../demo/AGENTS.md) · [README.md](../demo/README.md) |
| `demo/aad_reference_agent/` | [AGENTS.md](../demo/aad_reference_agent/AGENTS.md) · [README.md](../demo/aad_reference_agent/README.md) |
| `docs/` | [AGENTS.md](AGENTS.md) |
| `docs/adr/` | [README.md](adr/README.md) |
| `docs/architecture/` | [README.md](architecture/README.md) · [transports.md](architecture/transports.md) |
| `docs/design/` | [README.md](design/README.md) |
| `docs/internals/` | [CHANGELOG.md](internals/CHANGELOG.md) |
| `docs/reference/` | [README.md](reference/README.md) · [features.md](reference/features.md) · [settings.md](reference/settings.md) |
| `docs/specs/` | [README.md](specs/README.md) · [example-feature.md](specs/example-feature.md) |
| `evals/` | [AGENTS.md](../evals/AGENTS.md) · [README.md](../evals/README.md) · [README_run.md](../evals/README_run.md) |
| `mcp/` | [AGENTS.md](../mcp/AGENTS.md) · [README.md](../mcp/README.md) |
| `models/` | [AGENTS.md](../models/AGENTS.md) · [README.md](../models/README.md) |
| `ops/` | [AGENTS.md](../ops/AGENTS.md) · [README.md](../ops/README.md) |
| `ops/scheduled/` | [AGENTS.md](../ops/scheduled/AGENTS.md) · [README.md](../ops/scheduled/README.md) |
| `runtimes/` | [AGENTS.md](../runtimes/AGENTS.md) · [README.md](../runtimes/README.md) |
| `scripts/` | [AGENTS.md](../scripts/AGENTS.md) · [README.md](../scripts/README.md) |
| `scripts/hooks/` | [AGENTS.md](../scripts/hooks/AGENTS.md) · [README.md](../scripts/hooks/README.md) |
| `scripts/jobs/` | [AGENTS.md](../scripts/jobs/AGENTS.md) · [README.md](../scripts/jobs/README.md) |
| `src/` | [AGENTS.md](../src/AGENTS.md) · [README.md](../src/README.md) |
| `src/app/` | [AGENTS.md](../src/app/AGENTS.md) · [README.md](../src/app/README.md) |
| `src/backend/` | [AGENTS.md](../src/backend/AGENTS.md) · [README.md](../src/backend/README.md) |
| `src/frontend/` | [AGENTS.md](../src/frontend/AGENTS.md) · [README.md](../src/frontend/README.md) |
| `src/frontend/react-vite/` | [AGENTS.md](../src/frontend/react-vite/AGENTS.md) · [README.md](../src/frontend/react-vite/README.md) |
| `src/shared/` | [AGENTS.md](../src/shared/AGENTS.md) · [README.md](../src/shared/README.md) |
| `test-docs/` | [AGENTS.md](../test-docs/AGENTS.md) · [README.md](../test-docs/README.md) · [strategy.md](../test-docs/strategy.md) |
| Requirement coverage | `make trace` derives `.evidence/traceability/matrix.json`; [test docs](../test-docs/README.md) |
| `test-docs/test-plan/` | [README.md](../test-docs/test-plan/README.md) |
| `tests/` | [AGENTS.md](../tests/AGENTS.md) · [README.md](../tests/README.md) |
| `tests/e2e/` | [README.md](../tests/e2e/README.md) |
| `tests/integration/` | [README.md](../tests/integration/README.md) |
| `tests/smoke/` | [README.md](../tests/smoke/README.md) |
| `tests/unit/` | [README.md](../tests/unit/README.md) |
| `wiki/` | [AGENTS.md](../wiki/AGENTS.md) · [README.md](../wiki/README.md) |

## Guide documents

- [Guides](guides/README.md)
- [Agent runtimes (Plan + Runtime; LangGraph as one engine)](guides/agent-runtimes.md)
- [Exposing a service as an agent (the agent surface)](guides/agent-surface.md)
- [Coding practices (what Keel enforces, advises, and documents)](guides/coding-practices.md)
- [Deterministic checks (the template linter)](guides/deterministic-checks.md)
- [Development loops (TDD, bounded convergence, end-to-end coverage)](guides/dev-loops.md)
- [Documentation style — how prose is written here](guides/doc-style.md)
- [Generate and upgrade](guides/generate-and-upgrade.md)
- [Solving the general case (don't fit the eval)](guides/generic-solution.md)
- [Idempotency](guides/idempotency.md)
- [Limits and troubleshooting](guides/limits-and-troubleshooting.md)
- [Python style (how code is written here)](guides/python-style.md)
- [Shell style (how shell scripts are written here)](guides/shell-style.md)
## Template decisions

- [ADR-K-0001: Record architecture decisions](adr/keel/K-0001-record-architecture-decisions.md)
- [ADR-K-0002: A vendor-neutral agent surface, with AAD as the first adapter](adr/keel/K-0002-agent-surface-and-discovery.md)
- [ADR-K-0003: Agent control flow as a neutral Runtime, with LangGraph as one adapter](adr/keel/K-0003-agent-control-flow-runtime.md)
- [ADR-K-0004: Interactive project generation via copier (root-as-template), superseding scaffold.py](adr/keel/K-0004-project-templating-copier.md)
- [ADR-K-0005: Declare the external environment in config/environment.json — Docker's contract, applied to what you cannot containerize](adr/keel/K-0005-external-environment-manifest.md)
- [ADR-K-0006: Retire declined answers with `_migrations`, accepting the `--trust` requirement, amending ADR-K-0004](adr/keel/K-0006-answer-retirement-via-migrations.md)
- [ADR-K-0007: Make the bundled showcase optional, and derive the project's identity from its manifest, amending ADR-K-0004](adr/keel/K-0007-optional-showcase-and-project-owned-identity.md)
- [ADR-K-0008: Agent interpretability is a gated contract — the module header, authored coverage, and corpus currency](adr/keel/K-0008-gated-module-contract-for-agent-interpretability.md)
- [ADR-K-0009: Release identity — a tag names a commit no descendant is ahead of](adr/keel/K-0009-release-identity-and-the-tag-ordering-rule.md)
- [ADR-K-0010: Generation runs a stamping task, so `copier copy` needs `--trust`, amending ADR-K-0006 and ADR-K-0007](adr/keel/K-0010-generation-needs-trust-to-stamp-docs.md)
- [ADR-K-0011: Every make target declares its effect, and a gate runner runs only a read-only one](adr/keel/K-0011-make-target-effect-labels.md)
- [ADR-K-0012: A child process gets an allowlisted environment, not every credential the parent holds](adr/keel/K-0012-child-process-environment-allowlist.md)
- [ADR-K-0013: Template and project ADRs live in separate number spaces](adr/keel/K-0013-template-and-project-adr-number-spaces.md)
- [ADR-K-0014: A project adds structure checks in a directory it owns, not by editing the gate](adr/keel/K-0014-project-owned-structure-checks.md)
- [ADR-K-0015: A write-shaped target is exempted by a named reason, and a guarded recipe is a write](adr/keel/K-0015-write-shape-exemptions-and-guarded-recipe-converse.md)
- [ADR-K-0016: Tag locally before the release verify, push only on green](adr/keel/K-0016-release-order-tag-before-verify.md)
- [ADR-K-0017: make verify writes a derived, typed evidence record through a driver in its recipe](adr/keel/K-0017-gate-evidence-record.md)
- [ADR-K-0018: a model adapter sends its credential only to a host config lists for it](adr/keel/K-0018-model-endpoint-host-allowlist.md)
- [ADR-K-0019: one gate run has one date, handed to every goal through the child-environment allowlist](adr/keel/K-0019-one-date-per-gate-run.md)
- [ADR-K-0020: one launcher decides where a long script runs, and an unknown host counts as shared](adr/keel/K-0020-shared-compute-launcher.md)
- [ADR-K-0021: imports flow up a configured layer order, and a shared module never ends the process](adr/keel/K-0021-imports-flow-up-a-configured-layer-order.md)
- [ADR-K-0022: one config loader in the bottom layer, the environment over the file only where a row names a variable, and its own exit code](adr/keel/K-0022-one-config-loader.md)
- [ADR-K-0023: the release canary gates a release, not a commit](adr/keel/K-0023-canary-gates-a-release-not-a-commit.md)
- [ADR-K-0024: what a test may reach](adr/keel/K-0024-what-a-test-may-reach.md)
- [ADR-K-0025: a committed secret meets a keyed gate and a scanner, and a missing scanner fails closed](adr/keel/K-0025-committed-secrets-keyed-gate-and-scanner.md)
- [ADR-K-0026: an agent edit cannot reach the code that judges it](adr/keel/K-0026-agent-edits-cannot-reach-the-judge.md)
- [ADR-K-0027: a generated project's own code warns until a hard date, from a record that only shrinks](adr/keel/K-0027-a-project-s-own-code-warns-until-a-hard-date.md)
- [ADR-K-0028: a governed document names its format version as one family/n value, and check_A holds the set of versions it knows](adr/keel/K-0028-one-way-to-name-a-document-format-version.md)
- [ADR-K-0029: a vault playbook copy is skipped by four jobs, keyed to the lock that records it and never to its folder](adr/keel/K-0029-playbook-copies-are-skipped-by-lock-record-not-by-path.md)
- [ADR-K-0030: a declared git-ignored tree is left out of every walk, by one reader, and only while git ignores it](adr/keel/K-0030-excluded-trees-leave-a-git-ignored-tree-out-of-every-walk.md)
- [ADR-K-0031: a packaged copy of the child-environment helper, written and verified by keel, is how src/ code reaches the allowlist](adr/keel/K-0031-a-packaged-copy-of-the-child-environment-helper.md)
- [ADR-K-0032: playbooks reach keel through the public agent-kit repository only, and keel's own vault reader is retired](adr/keel/K-0032-playbooks-come-from-agent-kit-not-the-vault.md)
- [ADR-K-0033: the tests of keel's own scripts stay in the template](adr/keel/K-0033-tests-of-keel-s-own-scripts-stay-in-the-template.md)
- [ADR-K-0034: a project proves only the make targets it changed](adr/keel/K-0034-a-project-proves-only-the-targets-it-changed.md)
- [Template ADRs](adr/keel/README.md)
