---
schema: keel-doc/1
title: Coding practices (what Keel enforces, advises, and documents)
kind: doc
form: reference
layer: n/a
status: template
owner: TBD
tags: [practices, gate, advisory, ruff, mypy, types, llm, cuda, langgraph, guide]
summary: The catalogue of good-Python practices Keel promotes for general and LLM/CUDA/LangGraph code — each sorted onto the gate/advisory/doc line, sourced from config/practices.json.
id: docs-guides-coding-practices
created: 2026-07-06
updated: 2026-12-25
visibility: internal
canonical: true
---

# Coding practices

Keel already keeps a project **structurally** honest (labeling, package
boundaries, the corpus — see [deterministic-checks](deterministic-checks.md)).
This guide covers the other axis: the **code-level** practices that keep
Python — and especially LLM / CUDA / LangGraph code — legible and safe, and
exactly *how far* Keel goes to enforce each one.

The single source of truth is **`config/practices.json`** — a vendor-neutral
data registry read by path (never imported) by the gate, the advisory, and the
refactor agent alike. This document is its human-readable face.

The **judgment half** — what no rule can decide: comment quality, failure-mode
design, plain-over-clever — is [python-style](python-style.md), the canonical
statement of how Python is written here.

## The one rule that sorts every practice

A practice lands in one of three tiers by a single test — **can a rule decide
it deterministically, with no model and no network?**

| Tier | Where it runs | Fails the build? | Boundary |
|------|---------------|------------------|----------|
| **gate** | `make verify` (ruff / mypy / `check_structure.py`) | **yes** | provable from the source text alone |
| **advisory** | `make advise` (`check_practices.py`) | never (exits 0) | a *smell* — real judgment, over/under-flags |
| **doc** | this guide + review | no | a convention a static check can't certify |

This is the same line CONVENTIONS §18 draws: *"a static check cannot prove code
is generic — genericity is a property of the input space, not the source text."*
Anything needing "should this be injected / is this really hot-path / does this
shape make sense" is an **advisory or a doc**, never a gate — a gate that
blocks a commit on a heuristic would reject correct code.

## Universal vs domain

Most practices are **universal** — they apply to any Python and ship on by
default. A handful are **domain-specific** (tensors, CUDA, LangGraph state);
those ship *defined but off*, behind a profile in `config/practices.json`. A
consuming repo turns one on with `project.json` → `practices.profiles`
(e.g. `{"cuda": true}`); until then the domain checks never fire, so the core
template stays domain-neutral. A domain check fires when its practice's own
`profile` is enabled (`scripts/check_practices.py`); a profile's `tags` do not
scope it. Only `agents/practice_refactor/_brain.py` reads `tags`, to rank
related corpus nodes, and a profile's `activates` list is display-only: the
showcase shows it (`src/backend/showcase/_repo.py`) and nothing gates on it.

## The catalogue

### Gates — enforced, config-first

These ride `make lint`, `make typecheck` and `make check` into `make verify`
with near-zero custom code: most are a ruff family or a mypy flag that
`pyproject.toml` selects, and the rest are named structure checks:

| Practice | Mechanism |
|----------|-----------|
| Declare element types on `dict/list/set` | mypy `disallow_any_generics` |
| No implicit `Optional`; no `Optional`-as-silent-failure | mypy `no_implicit_optional`, `strict_optional`; ruff `RET` |
| Don't return `Any` from a typed function | mypy `warn_return_any` |
| Preserve the cause; never blind-except | ruff `B904`, `BLE001` |
| An ABC declares an `@abstractmethod` | ruff `B024` + mypy |
| No `print()` in library code; no interpolation inside log calls | ruff `T20`, `G`, `LOG` |
| Public API via `__init__`/`__all__`; no cross-package `_private` import | `check_structure.py` `check_C/D/E` + ruff `I` |
| `assert_never` in the default branch of `Literal`/`Enum` routing | mypy Never-narrowing (convention) |
| Every function is fully typed (no untyped defs / calls / decorators) | mypy `strict` |
| No blanket `# noqa` / `# type: ignore` — each names its code | ruff `PGH` |
| One machine-decided layout (no hand-formatting in review) | `ruff format --check` via `make fmt-check` |
| Machine-readable module header (`title:`/`summary:`, in a shell file's opening comment block too) + exported-symbol docstrings | `check_O` + `check_E` (ADR-K-0008); the local corpus gated fresh via `check_corpus` |

A rule family is selected only once the tree has been measured against it.
mypy runs at full **`strict`**, and the ruff families `A`, `FA`, `FURB`, `ICN`,
`ISC`, `PERF`, `PGH`, `PIE`, `RSE`, `SLOT` and `NPY` are selected because the
tree has **zero** violations of them, so they protect against new code without
churning old code (several pair with a keel practice: `PGH` ↔ the suppression
discipline, `SLOT` ↔ slots-hot-path, `NPY` ↔ the tensor domain).

**Formatting is a gate, not a review topic.** A `make fmt` nothing requires to
have been *run* lets the tree drift unformatted while `make verify` stays green,
so `make lint` also runs `make fmt-check` (`ruff format --check`) over the same
`CODE_ROOTS`, read-only:
a check that repairs its own subject reports success instead of drift. The
formatter is left at its **defaults** deliberately — the value of this tier is
that no one re-litigates layout, and a tuned formatter reopens exactly that
argument. It reflows *code* only, so the `E501` deferral below still holds.

One thing to know if you suppress a rule: `ruff format` can move a `# noqa` off
the line whose diagnostic it silenced (it did, in `check_practices.py`). Anchor
a pragma to the line ruff *reports*, and re-run `make lint` after reformatting —
`RUF100` makes an unused suppression fail `make lint`.
The `external` list preserves waivers for deferred rules and custom AST gates.
`tests/integration/test_external_waiver_gate.py` checks each external code Ruff
knows against diagnostics with suppressions disabled over Makefile `PY_ROOTS`.
A waiver without a same-code diagnostic on its line fails with file, line and code.
An unknown code needs a named custom gate; zero Ruff codes or zero waivers fails.

Kept **off as deliberate house-style policy** (not deferred debt): `UP`
(house style is `%`-formatting), `RUF022` (semantic `__all__` order),
`E501` (long docstring summaries). `check_M` errs
if any is silently *selected* in `pyproject.toml`.

### Gates — custom AST checks

No off-the-shelf rule understands these, so they are small checks inside the
existing `check_structure.py`, keyed on **declared intent** (a marker) or on
**registry data** (a token set), never a name suffix — `*Config` name-matching
would be exactly the fit-to-specimen smell §18 warns against:

| Practice | Check | Note |
|----------|-------|------|
| Don't leak a third-party exception across a public boundary | `check_J` | raises a foreign-imported exception type; builtins/stdlib/owned pass |
| A declared config/settings class is frozen | `check_K` | keyed on the `# practice: frozen-config` marker; resolves aliased frozen dataclass / `NamedTuple` / attrs-frozen; **err** |
| Tensor params carry a shape, not a bare `Tensor` | `check_L` | **domain** (cuda profile), over `tokens.tensor_base_types`; `warn()`, never `err()` — it over/under-flags |
| A module that writes declares what a second run does | `check_V` | `effect: writes` plus a `rerun:` from the closed set; a `fixed-point` claim names a `rerun_proof:` in `check_T`'s grammar. Keyed on the resolved BASE of each call (`os.replace`, never `str.replace`), so it under-flags rather than over-flags — a write behind `subprocess` is a stated WARN, never a pass. The behavioural half is `tests/integration/test_idempotence.py`, which re-runs what claims a fixed point; the judgment half is [idempotency](idempotency.md). A shell script outside `tests/` states its `effect:` every time, since no detector reads shell |
| A child process gets an allowlisted environment | `check_X` | every spawn passes `env=` built by `build_child_env` (`scripts/child_env.py`); `os.system`/`popen`/`exec*`/`spawn*` err; no waiver; under-reports a spawn through an unresolvable receiver; defence-in-depth, not a sandbox ([ADR-K-0012](../adr/keel/K-0012-child-process-environment-allowlist.md)) |

`check_K` is **inverted** relative to `check_J`: `check_J` errs only when it
*proves* a leak, so a recognizer gap is a safe miss; `check_K` errs when a
*marked* class is **not proven** immutable, so recognition is deliberately broad
(alias-resolving) and any residual construct it can't prove — a frozen base
class, a functional `namedtuple()` — is a documented `# practice-ok` waiver, not
a silent false error.

### Ruleset parity — the config can't silently drift (`check_M`)

The gate rulesets above live **twice**: as behaviour in `pyproject.toml` (what
ruff/mypy actually enforce) and as DATA in `config/practices.json` `rulesets`
(what the template *declares* it enforces). `check_M` proves the two agree —
every declared ruff `extend_select` family is selected, every declared mypy flag
is enforced, and no `deferred` (policy-off) family is silently selected. So a
future edit that drops `strict` or removes a family from `pyproject.toml` fails
the build instead of quietly weakening the policy. It reads selects and flags
as text, understands multi-line arrays, dotted-key and header table forms, and
honours `# practice-ok`. Ruff ignores are read through `tomllib`, or `tomli`
on Python 3.10; no TOML reader is an error. A file-level Ruff suppression must
name comma-separated codes, each declared for that path in
`rulesets.ruff.per_file_ignores`; a matching path alone is insufficient.
[The check catalogue](deterministic-checks.md) gives the complete grammar.

### Advisories — smells, never block (`make advise`)

Real judgment calls. `check_practices.py` reports them and always exits 0; each
finding can be waived with `# practice-ok: <reason>`:

| Practice | Smell |
|----------|-------|
| Inject collaborators; don't construct a backend inline | a provider constructor (`tokens.provider_constructors`) built in a doer, not passed in |
| Prefer `singledispatch` to a long `isinstance` chain | ≥3 `isinstance` branches on one subject |
| Give a hot-path class `__slots__` | a `# hot-path`-marked class without slots |
| Wrap acquire-prone resources in a context manager | a CUDA/session/file acquire (`tokens.acquire_apis`) bound outside a `with` — **domain** (cuda profile) |

### Docs — conventions to follow

The documentation practices (`subject: "docs"` in the registry — rosters, the
citation grammar, freshness, the tool-spec body, the check catalogue) are
catalogued the same way; their judgment half is `doc-style.md` and their gates
are checks P–U plus `scripts/jobs/review_docs.py`. Every entry, code or docs, names
its mechanism twice: `mechanism` as prose and `enforced_by` in the closed
grammar `check_T` resolves.

On the code side the same tier holds `idempotent-by-construction`: derive rather than accumulate, write whole files, sort what reaches the output, serialize canonically, keep the clock out, replace atomically. Only the
DECLARATION of the result is mechanically checkable (`check_V`); getting there is judgment, and [idempotency](idempotency.md) §3 is where it is written down.

Shape/dtype/device-aware hints (`jaxtyping` or a `TypeAlias` + inline `# (B, T, H)`
comment); `Protocol` for structurally typing third-party shapes you don't own;
`TypedDict`/Pydantic for LangGraph state; frozen config vs mutable state kept
visibly separate. These are judgment; the reviewer (or the refactor agent)
applies them.

## Applying them to an existing codebase

Enforcement keeps *new* code honest; the companion `agents/practice_refactor/`
agent brings *existing* code toward one **named** practice from this catalogue.
It is an ordinary keel agent — a neutral `Plan` on a `Runtime`, model from
`models/`, tools invoked as CLIs — with four steps:

1. **walk** (read-only) — `query_corpus` retrieves one bounded neighbourhood of
   the corpus knowledge graph where the practice is relevant (its tags scope
   *where* the rule applies).
2. **baseline** (read-only) — `run_make_target` gates the tree green *before*
   touching anything; a red baseline stops the run (a dirty tree yields a dirty
   refactor). The runner refuses a gate labelled wider than
   `make_targets.gate_effects`, so the baseline cannot rewrite the tree it
   measures (CONVENTIONS §7).
3. **propose** (model-call) — draft ONE bounded edit for the chunk at the cursor.
4. **apply** (writes) — `apply_refactor` recovers interrupted targets, then
   journals the proposal before target writes and commits after `make verify`
   stays green. A red gate restores original bytes and modes. A failed restore
   raises `RollbackError` and retains the journal for startup replay. Both
   agents log recovered paths. A refusal after the startup journal check that leaves no edit in the tree carries
   `applied: false`; an ordinary refusal skips the chunk and logs its error.
   A journal conflict or lock contention stops for inspection or retry. A
   failed rollback or unexplained missing `applied` verdict also stops the run. These last two name the chunk
   and warn that the tree may be unrestored; inspect it and the retained
   journal before retrying.

So the agent **cannot mark a chunk done unless it satisfies the very rule the
gate encodes** — the gate, not the model's judgment, is the definition of done
(CONVENTIONS §17). It **defaults to dry-run** (walk + read-only baseline, propose
and write nothing) and the per-chunk loop is **durable** (one chunk per step, so
a crash mid-refactor resumes at the cursor without re-applying accepted chunks).

Its mechanical hands are two vendor-neutral `scripts/` doers (no model, no
provider): **`run_make_target.py`** runs a make target whose effect label a
gate may run, fails a green run that changed the tree, and reports a structured
pass/fail (the *gate*), and **`apply_refactor.py`** applies one bounded edit
under an exclusive nonblocking lock with the required `refactor.journal_path`
ignored, untracked journal — each declared as a tool in `agents/tools/`. Startup
replays raw originals before reading the next spec. Publication uses a sibling
temporary, fsync, replace and directory fsync. The tool card
`agents/tools/apply_refactor.tool.md` states conflict and restore failure handling;
unrelated gate writes and reader isolation remain outside the transaction.
The practice refactor and document reviewer require consumed tool-report fields
with their declared JSON types through `scripts/tool_reports.py` `require_field`.
A failed rollback or missing verdict stops before another chunk or model call.
The agent supplies the judgment (which chunk, which practice, what edit);
the gate decides acceptance. See [dev-loops](dev-loops.md) for the convergence discipline.

Run it through the thin CLI entrypoint (the vendor-agnostic doer) or its
vendor-specific trigger, the `practice-refactor` skill:

```
python3 scripts/refactor_practice.py <practice-id> --json            # dry-run preview
python3 scripts/refactor_practice.py <practice-id> --execute --json  # apply, gated
```

### What an agent edit cannot reach

This guide owns agent edit safety: what an edit an agent proposes may touch, for
`agents/practice_refactor/` and `agents/doc_reviewer/` alike. The rule is that
an agent edit never reaches the code, configuration or approved text that
judges it (R-AGT-7, R-AGT-33), and `scripts/apply_refactor.py` enforces it
before any write, so a dry run is refused too. Three layers hold it:

- **A deny floor in the project's own config.** config/project.json `agents`
  lists what no agent edit may reach. `agents.protected_paths` maps a
  repo-relative path to its reason and covers everything under it (the checks
  in `scripts/`, `tests/`, `config/`, `docs/adr/`, `agents/` and more);
  `agents.protected_names` maps a file name, or a glob over one, to its reason
  and covers each name it matches in any directory (`Makefile`, `AGENTS.md`,
  `CLAUDE.md`, `.gitignore`, the frontend tool configs, `*.test.*` and
  `*.spec.*`); `agents.editable_names` carves a name back out of a protected
  directory (`README.md`, so a roster row stays fixable; which READMEs are
  rosters is config/project.json `rosters.readmes`, so the edit cannot switch
  check_S off). A protected name refuses first,
  else an editable name allows, else a protected path refuses. A path is judged
  case-folded, once as written and again on its realpath, so a symlink cannot
  launder a judge file; a `..` part, an absolute path and a file with more than
  one hard link are refused outright. `agents.protected_paths` must cover
  config/project.json itself, or the policy is a config fault (exit 14), so the
  floor protects itself; no flag lifts it, and only a human edit removes an
  entry.
- **Only tracked files.** An edit to a file git does not track is refused
  whatever `agents` lists: git's own state, an ignored file, `.venv`,
  `node_modules` and a new file stay out of reach.
- **A per-run binding.** Each agent passes `--allow <the chunk's file>`, so an
  edit to any other file is refused even when no entry protects it.

The gate is the caller's, never the reply's: `--gate` defaults to `verify`, and
a spec that names a `gate` is refused rather than dropped. `--gate none` skips
the gate, and is a human caller's flag only.

A project that adds its own tracked judge under a name the list does not cover
adds it to `agents.protected_paths` by hand: the directory
`structure.project_checks` names and the `make_targets.area_dir` makefiles are
protected only when listed. The frontend tests and configs the default project
ships are listed already. The policy does not reach an interactive agent's
direct Edit or Write outside `scripts/apply_refactor.py`; closing that needs
hooks or permission rules, which are not built.

## Extending the catalogue

Add or retrank a practice by editing `config/practices.json` (a data change),
then wiring its mechanism: a ruff/mypy flag in `pyproject.toml`, a project
check declared in `config/project.json` `structure.project_checks`
(ADR-K-0014), or a smell in `check_practices.py`. A lettered `check_*` in
`check_structure.py` is the template maintainer's to add, not a project's. Enabling a domain
profile is a one-line flag in `config/project.json`.
