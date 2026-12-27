---
schema: keel-doc/1
title: pyverdex
kind: readme
layer: n/a
status: stable
owner: Juan.Kok
summary: Multi-dimensional test-verification engine for Python, built as a LangGraph pipeline.
id: readme
created: 2026-06-26
updated: 2026-12-25
visibility: public
canonical: true
---
# pyverdex

A **multi-dimensional test-verification engine** for Python, built as a
[LangGraph](https://langchain-ai.github.io/langgraph/) state machine.

It is the productionised successor to the `juansync-synapse` "test coverage
engine" — the `test-lint → test-fix → test-audit → test-generate →
test-evaluate → test-integrate` skill flow — turned into a single deterministic
graph with a config-driven loop and human gates.

Its thesis: **line coverage + lint is a false signal.** Real verification
measures several orthogonal dimensions of test *effectiveness*:

| Dimension | What it answers | Tool |
|---|---|---|
| **line** | did the code run? | `coverage.py` |
| **branch** | which branches exist per function? | `branch_mapper` |
| **edge (function-to-function)** | which cross-package call seams are wired? | `coverage_analyzer --edges` |
| **mutation** | are the assertions actually strong? | `mutation_runner` |
| **assertion-quality** | are the tests meaningful or padded? | `assertion_quality` |
| **integration / system** | are real services exercised, not just mocks? | `test-evaluate`/`test-integrate` |
| **lint / security / secrets** | static health | `lint_reporter`, `secret_scanner` |

## Who it is for

- **Someone who does not read Python** and has to decide whether code an agent
  wrote can be trusted: the report says, per dimension, what was measured, what
  was not, and which files were left out.
- **The engineer who runs it** on a pytest project, from the command line, in
  CI or through the web app, and who wants the measurements without an LLM as
  well as with one.

## Architecture in one diagram

```mermaid
flowchart LR
  start([START]) --> lint --> fix --> audit
  audit --> afteraudit{coverage met?}
  afteraudit -->|"gap + budget"| generate
  afteraudit -->|"coverage met"| evaluate
  generate -->|"re-measure"| audit
  evaluate --> integrate --> report --> done([END])
```

- **Deterministic nodes** = the 10 vendored juansync tools (no LLM) behind
  typed adapters in `pyverdex/tools/`.
- **Judgment nodes** (`fix`, `generate`, `evaluate`, `integrate`) call an LLM
  with a **system prompt distilled from the original `SKILL.md` + rules + the
  TDD protocol** (`pyverdex/knowledge/`). Without `ANTHROPIC_API_KEY` they
  degrade to logged pass-throughs, so the deterministic measurement + report
  always run.
- **Per-stage config-toggle gates**: each stage's `gate: gated|auto` decides
  whether it pauses for human approval (LangGraph `interrupt()` + SQLite
  checkpointer) or proceeds unattended.
- **The audit⇄generate loop** keeps measuring after authoring tests, bounded by
  `loop.max_cycles`.
- **Child processes get an allowlisted environment**: the tools, the test
  runs, the `claude` CLI and the web terminal receive only the variables
  `config/project.json` allows, so a credential in your shell does not reach
  the code under test. A variable your tests need is named in
  `child_env_passthrough`, and the report lists what was passed through.

Each `SKILL.md` flowchart is its own compiled subgraph (`pyverdex/skills/`),
composed into one engine in `pyverdex/graph.py`.

## Prerequisites

- Python 3.11 or later and [uv](https://docs.astral.sh/uv/).
- A checkout of the separate `juansync-synapse` repository, for the measuring
  tools (see the sync step below).
- Node.js and npm, only to build the web app.
- An Anthropic API key, only for the LLM stages; the measurements and the
  report run without one.

### Install

```bash
uv sync --extra dev   # Python 3.11+: LangGraph, the analysis toolchain, and the pinned lint and type checkers
```

### Vendored tools (sync step)

The 10 deterministic measurement tools and the skill/protocol docs are **copies
of a separate repo (`juansync-synapse`)** and are intentionally *not* committed
here. Populate them from your own checkout before running the engine:

```bash
python3 scripts/sync_vendor.py /path/to/juansync-synapse
```

`import pyverdex` works without them; running the engine (and the test suite)
requires the sync.

## Quickstart

### CLI

```bash
# Verify a project (auto-approve all gates — good for CI):
uv run pyverdex run /path/to/project -c config/default.yaml --yes

# Stop at the first human gate, then resume after review:
uv run pyverdex run /path/to/project -c config/default.yaml --thread myrun
uv run pyverdex resume --thread myrun --project-root /path/to/project -c config/default.yaml --approve     # or --reject

# Any pytest project works — layout is auto-detected (src/, package, or flat):
uv run pyverdex run /path/to/any/pytest/project --yes
```

Outputs land in `<project>/project/coverage/report/coverage-report.{html,json}`
— the unified, per-function, multi-dimensional view.

### Web app + demo

```bash
python3 scripts/serve_demo.py             # builds the UI, serves the demo on :8000
uv run pyverdex serve /path/to/project   # or point it at your own project
```

The dashboard shows the dimension cards + per-function table, streams the run
log live, and embeds a **web terminal** (a real shell in the project) so you can
run `pytest` / `pyverdex run .` from the browser. See [`demo/`](demo/).

### GitHub Pages (the wiki + static showcase)

The published site is a **documentation wiki** that explains every concept,
pipeline step, tool, and backend — plus a **Playground** that embeds the real
dashboard. Because GitHub Pages serves static files only, the Playground there
renders a bundled sample report (not the live engine or terminal — those need
the backend). The `.github/workflows/pages.yml` workflow builds the web app with
`VITE_STATIC_DEMO=1` and `VITE_BASE=/pyverdex/` and deploys it on push to
`main`. Enable it once under **Settings → Pages → Source: GitHub Actions**. On
the Playground you can paste a `pyverdex serve` URL into the **backend** field
to switch the same UI into live mode against your own server.

The web app is a Vite/React SPA with a `HashRouter` (so deep links resolve on a
static host with no 404 fallback) and a Vitest + Testing-Library suite
(`npm run test:unit` in `src/frontend/react-vite/`). The wiki content lives as a typed source-of-truth model
in `src/frontend/react-vite/src/wiki/content.ts`, so the docs can't silently drift from the engine.
(Adjust `VITE_BASE` if the repo is renamed; a private-repo Pages site may be
public depending on plan — the build contains only the frontend + demo data, no
vendored content.)

### Apply-mode (closing the loop)

With `generate.apply: true` and an LLM backend, `generate` writes the approved
test to disk, **gates it on `mutation_runner`** (the test must hit
`mutation_kill_rate`, with `restrengthen_attempts` retries feeding surviving
mutants back to the model), then the audit⇄generate loop re-measures so coverage
actually improves. Two backends, selectable via `model.provider`:

- `claude-code` — the local `claude` CLI headless, **no API key needed**, with
  session memory carried across calls.
- `anthropic` — the Anthropic API (`ANTHROPIC_API_KEY`).

## Configure

Everything is in one YAML (see [`config/default.yaml`](config/default.yaml)):
tier thresholds (line 95/85/70, mutation kill 1.0, assertion 0.5/min-2,
flakiness 2%/10-runs), the LLM model, the loop bound, and per-stage
`enabled` + `gate`. Any field is also overridable by env (`PYVERDEX_*`).

## Structure and gates

The repository layout, the document headers and the checks come from the
[Project Keel](https://github.com/JuanSync7/project-keel) template, brought in
with `copier` so that `copier update` can bring in its later fixes.
[`CONVENTIONS.md`](CONVENTIONS.md) is the reference for the layout and the
labels; [`AGENTS.md`](AGENTS.md) holds the rules for anyone, human or agent,
changing the code.

| To check | Run |
|---|---|
| layout, document headers, coding practices | `make check` |
| lint and formatting | `make lint` |
| types (strict) | `make typecheck` |
| the engine's own tests | `uv run pytest tests/test_*.py` |
| the web app's tests | `make test-fe` |
| all of the above, with an evidence record | `make verify` |

The engine lives in `src/pyverdex/` and the web app in
`src/frontend/react-vite/`. `src/app` is the entry `make run` starts, and it
starts the `pyverdex` command line. `src/backend` and `src/shared` hold the
template's own example, which its checks and transports still use.

## Top-level layout

```text
.
├── src/         the engine (src/pyverdex/) and the web app (src/frontend/react-vite/)
├── tests/       the engine's tests and the template's gate tests
├── config/      settings: the engine's defaults and the project manifest
├── scripts/     the checks and jobs behind the make targets
├── docs/        guides, reference, and decision records (docs/adr/)
├── demo/        a sample app and the script that runs the demo on it
├── examples/    a small project to try the engine on
├── agents/      template: agent definitions
├── api/         template: API transports
├── mcp/         template: Model Context Protocol servers
├── models/      template: model adapters
├── runtimes/    template: engines that run an agent's plan
├── evals/       template: evaluation cases
├── containers/  template: Dockerfiles and compose files
├── ops/         template: deployment and operations files
├── test-docs/   test plans and the coverage register
├── wiki/        the generated index site over the repository
├── .github/     CI and the Pages workflow
└── .claude/     settings and hooks for Claude Code sessions
```

New here? Start with the [documentation index](docs/README.md) and the
[guides](docs/guides/README.md). [CONTRIBUTING.md](CONTRIBUTING.md) says how a
change gets in; [limits and troubleshooting](docs/guides/limits-and-troubleshooting.md)
says what to do when a check fails; [generate and upgrade](docs/guides/generate-and-upgrade.md)
covers bringing in a later version of the template. Every setting is listed in
the [settings reference](docs/reference/settings.md) and every feature in the
[feature reference](docs/reference/features.md).

## Status / scope

- Deterministic measurement (line, branch, edge, assertion, lint) + the unified
  report are complete and tested.
- `generate` supports **apply-mode** (write test → mutation-gate → re-audit), and
  is **propose-only by default** (`generate.apply: false`) so nothing is written
  unattended unless you opt in. `integrate` likewise writes tests only with
  `--apply`. `fix` does change files: it runs `ruff check --fix` on the source
  before its gate; only its LLM remediation plan is a proposal.
- Two LLM backends (`anthropic`, `claude-code`) with cross-call memory; the
  deterministic measurement + report run with no backend at all.
- Only the 10 tools that actually existed upstream are vendored; the SKILL docs
  referenced a few (`critical_scorer`, `gaming_detector`, `dep_vulnerability`)
  that were never implemented — those dimensions are intentionally omitted
  rather than faked.

## Where to read next

- [`docs/ARCHITECTURE.md`](docs/ARCHITECTURE.md): the full design and the
  mapping back to juansync-synapse.
- [`docs/ROADMAP.md`](docs/ROADMAP.md): what is planned, what is done, and the
  measurement defects still open.
- [`docs/adr/`](docs/adr/): why each measurement works the way it does.
- [`CONVENTIONS.md`](CONVENTIONS.md): the structure this repository follows and
  the gates that check it.
