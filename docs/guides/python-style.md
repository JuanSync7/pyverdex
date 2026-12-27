---
schema: keel-doc/1
title: Python style (how code is written here)
kind: doc
form: guide
layer: n/a
status: template
owner: TBD
tags: [practices, style, readability, robustness, docstrings, comments, agents, guide]
summary: The canonical statement of how Python is written in this project — readability and loud failure modes outrank speed; the machine-readable module header; comment and docstring discipline; and how a code agent works here. The provable floor is gated (check_O/E, ruff, mypy); this guide is the judgment above it.
id: docs-guides-python-style
created: 2026-08-18
updated: 2026-12-27
visibility: internal
canonical: true
---

# Python style — how code is written here

This project is built to be **read more often than written, and by more agents
than authors** — including readers who are not software engineers by trade. The
same rules serve both audiences: what makes code legible to a hardware engineer
reviewing it also makes it legible to an LLM interpreting it, because both read
the names, the docstrings, and the comments before they read the control flow.

This guide is the **judgment half** of the practices registry
(`config/practices.json`; catalogue in [coding-practices](coding-practices.md)).
Its twin for prose is [doc-style](doc-style.md), which states the same contract
for the documents around the code, and its twin for shell scripts is
[shell-style](shell-style.md).
Everything a rule can decide is already a gate — formatting, typing, the module
header, exception hygiene. What follows is the part a gate cannot prove, stated
plainly enough that a reviewer can point at a section and an agent can follow
it as an instruction.

## 0. The priority order

1. **Readable.** Someone who did not write this — human or agent — can say what
   it does and why it exists from the file alone.
2. **Robust.** Every failure mode is either handled or *loudly* propagated.
   Silence is the only forbidden outcome.
3. **Fast enough.** Speed matters only when measured to matter. Never trade 1
   or 2 for it without a measurement in a comment justifying the trade.

When two rules collide, the lower number wins. A clever one-liner that needs a
comment to decode loses to three plain lines that don't. An optimization that
obscures a failure path is a defect even when it works.

## 1. The module header (gated — `check_O`)

Every `.py` file begins with a docstring carrying explicit `title:` and
`summary:` lines:

```python
"""
title: Pinmux checklist — verify pad-ring assignments against the spec
summary: Checks the pad CSV against the pinmux spec before tape-out and reports every mismatch with its spec row.

Exits non-zero if any pad is unassigned or double-driven.
"""
```

**The whole summary lives on its one line.** The grammar is line-based: a
wrapped continuation line is silently dropped from what the corpus stores, so
a wrapped summary reads fine to a human and truncates mid-sentence for every
agent. Do not wrap it: `E501` is deferred here for exactly these header lines.

**A module summary is at most 300 characters.** Say in one or two plain sentences
what the module does and who needs it, and put the other facts a reader cannot get
from the code (a contract, a limit, an exit code) in short paragraphs below the
header. In keel `check_O` refuses a longer one; in a generated project it only warns.

A shell file carries the same two lines in the comment block that opens it,
and `check_O` holds it to them (CONVENTIONS §1). The keys a header may carry
are listed in `config/module_header/module-header.schema.json`, the one file that
defines them.

This is not paperwork. The corpus — the knowledge graph every agent queries —
is built **from these lines**. A module without them is either invisible to
agents or filed under its filename with an accidental first sentence as its
meaning. The gate (`check_O`) makes that impossible; your part is making the
two lines *true*:

- `title:` names the capability, not the file (`Pinmux checklist`, not
  `pinmux_check.py`).
- `summary:` says what it does, in one or two sentences, in the words a reader
  would search for. If you cannot summarize the module in two sentences, the module
  is doing too much — split it.

## 2. Docstrings say WHAT; comments say WHY

**Docstrings**: every name in `__all__` has one. The gate (`check_E`) proves
this for symbols *defined in the exporting module*; a re-exported name is held
to the same rule at its definition site by convention — the gate does not yet
follow it there. The first line is the summary an agent retrieves, so make
it a sentence about behavior, not a restatement of the signature:

```python
def resolve_tool_version(name: str) -> str:
    """Return the gate-verified version for *name*, or raise UnknownTool.

    'Gate-verified' means the version listed in config/tools.json, which CI
    proves installable — never whatever happens to be on PATH.
    """
```

**Comments** carry what the code cannot: the *reason*, the *measurement*, the
*rejected alternative*, the *defect this line prevents*. This repo's house
style is deliberately comment-heavy — but every comment must earn its line:

- A comment that restates the code is noise. Delete it.
- A comment that carries a decision is documentation. `# Read the file's
  presence, not ImportError: a broken module must fail loudly, not degrade
  into fewer routes` tells the next reader (or agent) which change would be a
  regression.
- When a value or threshold is chosen from evidence, cite the evidence:
  `# 8 links max — measured: beyond 8, every extra edge was noise (2026-08).`

- A comment explains the code as it stands, never the change that made it so.
  `# now uses the cache` or `# Fixed the off-by-one` tells the reader what
  happened, which the commit message already carries, and not why the code is
  as it is. Write the reason instead: `# The cache holds the parse: a second
  read of a 6 MB file doubled the gate's time`. (Heuristic gate:
  `tests/integration/test_change_comment_gate.py` fails a comment that opens
  with a config/project.json `change_comments.phrases` phrase as a whole
  word; it cannot see the phrase mid-sentence, which is review's.)

- A comment never keeps old code. Code that is gone lives in git; a
  commented-out line reads as a live choice nobody made (ruff `ERA001`).
  Quote another project's code in prose, as words, not as a line that parses.

The test: could a reviewer who distrusts the code check it against the
comments? If the comments only repeat the code, there is nothing to check
against.

## 3. Failure modes: silence is the defect

The recurring bug class this project hardens against is **silent green** — a
thing that fails without saying so, or never runs while reporting success.
Every rule here exists because one of those was found and measured:

- **Never blanket-except.** `except Exception: return 0` converts every future
  bug into a passing check. Catch the exceptions you can *name*, and let the
  rest crash — a traceback is loud, and loud is correct. When dropping the
  error is right, say why on the clause: `except Exception:  # noqa: BLE001 --
  any probe failure means "unavailable"`. (Gated: ruff `BLE001`; chain with
  `raise ... from` — `B904`; `tests/integration/test_swallowed_error_gate.py`
  fails a bare `except:` or a broad handler whose body only passes,
  continues, breaks, or returns or assigns a fixed value such as `None`,
  `-1` or `[]`, unless its suppression gives a reason, and fails any `BLE001` or `E722` suppression with a blank one.
  Through `scripts/expiring_tier.py` it also fails a narrow handler that only
  passes, continues or breaks, or only returns or assigns a fixed value in
  place of the error, a `contextlib.suppress(...)` call and an
  `ignore_errors=True` argument, unless a `# noqa: DROP001`, `DROP002` or
  `DROP003` gives a reason.)
- **Distinguish *absent* from *broken*.** "The optional thing is not installed"
  and "the thing is installed but failing" must take different paths: absent →
  say so and continue (exit 0, with a message naming how to get it); broken →
  fail. Collapsing the two is how a broken install reads as a clean skip.
- **A check that writes is not a check.** Verifiers report; they never repair
  their own subject. A gate that regenerates the artifact it validates will
  always pass.
- **Fail at the boundary you own.** Validate inputs where they enter (the CLI
  arg, the config load, the API edge) with a message that names the fix — not
  three calls deeper where the traceback names an implementation detail.
- **A child gets what it needs, not what you hold.** Start a process with
  `env=build_child_env(...)` (`scripts/child_env.py`); a child that silently
  inherits every token is the same class of defect as the blanket except in
  "Never blanket-except" above — the exposure is invisible until it leaks.
  A child that must act on the repository git started the parent in (a hook
  helper that runs git on a bare repository being pushed to) passes
  `repo_context=True`, and every other call omits it, so a child that runs git
  elsewhere never inherits the hook's `GIT_DIR` or `GIT_INDEX_FILE`.
  The helper refuses a copied value carrying user information, such as
  `http://user:password@proxy`, naming the variable and never the value;
  when a message could quote a value, call the helper before building the
  message, as `scripts/run_make_target.py` does.
  (Gated: check_X.)
- **Exit codes are the contract for scripts.** `0` = clean, non-zero = act.
  A script ends on the line `finish(main())`, and `main` returns a member of
  `ExitCode` from `scripts/exit_codes.py`, the closed list of codes. A
  failure is `return report(ExitCode.<MEMBER>, what, on, next_step)`: what
  failed, on which input, and what to do next. `finish` puts it on the last
  stderr line, `<prog>: exit <code> <NAME>: <meaning>`, which every ending
  prints, success included.
  `regenerate with make site-data` beats `stale`. A script that wraps a tool
  returns `passthrough(<the tool's status>)` where it reads that status;
  `passthrough` over `main`'s result, a literal, a member or a function of the
  module that returns only those is the script's own status, and so is
  `finish(passthrough(...))` on the entry line. Only an entry point ends the
  process: a module another project module imports raises or returns, and
  never calls `fail` or `finish` outside its entry block, so its caller
  decides what a failure means.
  (Gated: `tests/integration/test_exit_gate.py`; whether the three parts help
  the reader is review's.)
- **Imports flow up.** A module imports only from its own layer or a lower
  one in config/project.json `import_layers.order`, and a package's private
  submodule only from inside the package. A shared module that reaches up
  into the code that uses it makes every change to the user a change to the
  shared code. (Gated: `tests/integration/test_import_layers_gate.py`, and
  check_D for `from pkg import _sub`.)
  A test imports the public names of the package it tests.
  For example, `tests/unit/pkg/test_run.py` uses `from pkg import run`, with
  `pkg/__init__.py` re-exporting `run` from `._sub` and listing it in `__all__`.
  Export a name the tests need, or exercise the private helper through the
  public function.
  `check_D` gives tests no exception for private submodules:
  `_private_submodule_findings` in `scripts/check_structure.py` excuses a
  `from pkg import _sub` only inside that package's directory.
  `tests/unit/scripts/test_check_d.py` proves the boundary and the public-module
  private-function case that this submodule check does not judge.
- **A configured value comes through the loader.** Read config/project.json,
  config/practices.json or a variable they declare through
  `scripts/config_loader.py` `read`, `resolve` or `env`, and declare a default
  in the key's `KEYS` row, never in a `.get(key, default)`. A default buried in
  a reader is a value nobody chose: the loader says on stderr when it uses one
  (`[using default] <key> = <value>`), and refuses an absent required key or a
  wrong type by name, so the entry point returns
  `report(ExitCode.CONFIG, ...)`. (Gated:
  `tests/integration/test_config_reads_gate.py` fails a direct read that
  config/project.json `config_reads.allowed` does not excuse;
  `tests/unit/scripts/test_config_loader.py` holds the loader to its lines.)

For a script wrapping an external tool (an EDA flow, a license query, a farm
submission), assume the tool **will** misbehave: check the return code, check
that the output file exists *and is non-empty*, and echo the command on
failure so the reader can rerun it by hand.

## 4. Plain over clever

- **Small, flat functions.** Prefer early returns to nesting; prefer a second
  function to a second responsibility. (Judgment, deliberately unmeasured — a
  length gate would reject correct code; the reviewer's question is "can I
  hold this whole function in my head?")
- **Pattern matching is a last resort.** Read structured input with its
  parser and use string operations for literal text. A regular expression
  needs a stated reason. `tests/integration/test_pattern_allowlist_gate.py`
  counts each outermost source reference to `re`, including flags,
  annotations, callable handoffs, static aliases and project re-exports,
  under `check_structure.CODE_ROOTS`; imports alone do not count.
  `config/project.json` `pattern_allowlist.allowed` records each permitted
  file's reason and exact `sites` count. An additional file or reference
  fails with every site line and the parser/string-operation remedy.
  Tiered finding identities exclude the current and recorded counts, so
  changing a count preserves the grace for remaining baseline entries.
  A reduced count requires lowering `sites`, or deleting the entry at zero;
  the test's file and site ceilings bound the inventory. Generated projects
  record only shipped exceptions. Their additional uses go through
  `scripts/expiring_tier.py`; stale counts and malformed policy always fail.
  Dynamic imports and runtime object mutation require review; ambiguous
  static bindings are retained conservatively.
- **stdlib first.** Every dependency is a thing the next machine must have.
  A one-off script that needs only `json`, `csv`, `pathlib`, and `argparse`
  should import exactly those.
- **Explicit over implicit.** No magic globals, no behavior toggled by
  invisible state; wire dependencies in at the call site so a reader can trace
  where anything comes from.
- **A boolean goes by keyword.** `render(path, dry_run=True)`, not
  `render(path, True)`: a reader of the call cannot tell what a bare `True`
  switches. A boolean parameter is keyword-only, after a `*`, and a call passes
  every boolean by name (ruff `FBT`). An override of a third-party signature
  keeps that signature with `# noqa: FBT002 -- <reason>`.
- **A cache has a maximum, and config holds it.** A test module caches a
  function with `tests/bounded_cache.py` `bounded(root)`, which holds at most
  config/project.json `tests.cache_max_entries` entries and drops the least
  recently used past it. An unbounded cache grows with every new argument
  for the life of the process, and a maximum typed into code is a value no
  one can tune (ruff `TID251` bans `functools.cache` and `functools.lru_cache`).
- **Names carry the domain.** `unassigned_pads`, not `res2`; the reader may
  know pad rings far better than Python — meet them in their vocabulary.
- **Library code logs; entrypoints print.** `print()` is banned outside
  process entrypoints (ruff `T20`; the carve-outs are declared per file). The
  substitute is stdlib `logging` — and the gate has opinions there too: no
  f-string/`%`/`+` interpolation *inside* the call (ruff `G`/`LOG`). Pass lazy
  arguments instead:

  ```python
  logger = logging.getLogger(__name__)
  logger.info("resolved %s to %s", name, version)   # yes
  logger.info(f"resolved {name} to {version}")      # fails the gate (G004)
  ```
- **Types are documentation that cannot rot.** mypy runs `strict` over
  `config/practices.json` `rulesets.mypy.scope`, with declared relaxations in
  `rulesets.mypy.overrides`. Code roots outside `rulesets.mypy.scope`, recorded
  in `rulesets.mypy.ratchet`, are not type-checked by the gate.
  Annotate as you write, not after; a precise signature is the cheapest
  docstring there is.

## 5. How a code agent works here

The process rules live in the root `AGENTS.md`; these are the code-level habits
that go with them, for any agent (or person) writing Python in this repo:

1. **Read the neighborhood first.** Match the idioms of the file you are in —
   comment density, naming, error style. New code that reads like the
   surrounding code is reviewable; a style island is not.
2. **Test first, gate decides.** Drive changed behavior from its mirror test;
   done means `make verify` exits green, never self-assessment.
3. **Solve the class, not the example.** If the fix only makes the named case
   pass, it is a patch. Name the general rule first (CONVENTIONS §18).
4. **When you find a defect by reading, add the gate that finds it by
   scanning.** Reading found 2 branding hardcodes here; the scan found 8.
5. **Write the why down at the decision site.** An agent session ends; the
   comment is what the next session — or the next engineer — inherits.

## 6. The same contract at every size

| Scale | What holds | What relaxes |
|---|---|---|
| One-off EDA script / checklist | header (python-style.md §1), failure modes (python-style.md §3), stdlib-first | no package structure, no mirror test required outside `src/` |
| Agent + tooling around it | all of the above + `__all__` boundary + tool spec (`agents/tools/`) | — |
| Full product (`src/`) | everything: mirror tests, e2e for user-facing flows, strict types | nothing |

The header and the failure-mode discipline never relax, because they are what
keep the *smallest* scripts findable and trustworthy years later — the one-off
that quietly becomes load-bearing is precisely the file nobody re-reads.

## 7. What is enforced, advised, and judged

| Concern | Tier | Where |
|---|---|---|
| Formatting, import order | gate | `ruff format --check`, `ruff I` |
| Module header, symbol docstrings | gate | `check_O`, `check_E` |
| Types — `strict` over the ratcheted scope | gate | mypy (`rulesets.mypy` declares every relaxation) |
| Exception hygiene (no blind except, chaining) | gate | ruff `BLE`, `B904` |
| A swallowed error carries a reason | gate | `tests/integration/test_swallowed_error_gate.py` |
| A process ends only at an entry point | gate | `tests/integration/test_exit_gate.py` |
| Imports flow up the layer order; no private submodule from outside | gate | `tests/integration/test_import_layers_gate.py`, `check_D` |
| A configured value is read only through the config loader | gate | `tests/integration/test_config_reads_gate.py` |
| A test function shows it can fail | gate | `tests/integration/test_assertion_quality_gate.py` |
| A comment does not open by reporting a change | gate (heuristic) | `tests/integration/test_change_comment_gate.py` |
| No `print()` in library code | gate | ruff `T20` |
| A boolean is declared and passed by keyword | gate | ruff `FBT` |
| A cache's maximum comes from config | gate | ruff `TID251`, `tests/bounded_cache.py` |
| No commented-out code | gate | ruff `ERA001` |
| Inline-constructed backends (DI), `isinstance` chains, hot-path `__slots__`, resources outside `with` | advisory | `make advise` |
| Function size, complexity, naming | judgment | this guide + review |
| Comment quality (a change reported mid-sentence included), absent-vs-broken splits | judgment | this guide + review |

The line between the tiers is principled (see
[coding-practices](coding-practices.md)): *can a rule decide it
deterministically?* Yes → gate. It's a smell → advisory. It needs judgment →
this guide, and a reviewer pointing at the section that was not followed.
