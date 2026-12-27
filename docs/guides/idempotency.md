---
schema: keel-doc/1
title: Idempotency
kind: doc
form: guide
layer: n/a
status: template
owner: TBD
tags: [idempotency, writers, fixed-point, determinism, guide]
summary: How a doer that writes into the tree is built so that running it twice changes nothing the first run did not, and how that is declared and proven here — the `effect:` / `rerun:` / `rerun_proof:` header check_V gates, the recipe for reaching a fixed point, the ladder of proofs, and the honest declarations for the writers that cannot reach one. The code twin of doc-style.md §6, which governs how the claim is written down rather than how it is made true.
id: docs-guides-idempotency
created: 2026-09-12
updated: 2026-12-27
visibility: internal
canonical: true
---

# Idempotency — how a writer behaves the second time

Every doer in this repository could already be run twice safely. Nothing held
it there. Generation, the corpus, the two schemas and the static snapshot were
each measured running twice and landing byte-identical — and the property was a
habit, not a rule, which is exactly what a generated project cannot inherit.
This guide is the rule, and `scripts/check_structure.py` `check_V` is its floor.

`scripts/AGENTS.md` has always said a script must be "safe to run twice". This
says what that means, how to get it, and how you show it.

## 1. Three properties, and the one `rerun:` names

`doc-style.md` §6 separates three things the word "idempotent" is used for.
That guide governs how the claim is written in prose; this one governs the code.

- **Generator fixed point** — running the doer twice yields byte-identical
  output. This is what `rerun:` declares and what `check_V` gates.
- **Stated repeat-safety** — a document says the command may be re-run.
  Presence is checkable; truth is the author's.
- **Procedure idempotency** — a multi-step procedure lands the same state from
  any starting point. Judgment only; section 6 below is what can be said about it.

Write the property, never the bare adjective. "Recomputes every keyword edge
from scratch and keeps the authored ones" says what "idempotent" only gestures at.

## 2. The declaration (gated — `check_V`)

A module that writes to the filesystem declares three things in the module
docstring, beside `title:` and `summary:`, in the same header grammar
`build_corpus` reads:

```python
"""
title: Build corpus job
summary: Deterministic: walk the repo into wiki/corpus.json (the one-brain index).
effect: writes
rerun: fixed-point
rerun_proof: make:check-corpus
"""
```

`effect:` takes the words of `properties.effect.enum` in the module header
owner file `config/module_header/module-header.schema.json`
(`module_header.schema`), which `check_V` reads. They are the same three words as
a tool spec's `tool_effect` (CONVENTIONS §10), so the word means the same thing
in a tool spec and in a module:

| `effect:` | Means | Not for |
|-----------|-------|---------|
| `read-only` | reads the tree and writes nothing | a module that writes anywhere, including a cache or a temp file it leaves behind |
| `writes` | mutates the filesystem | declaring an in-memory mutation; `effect:` is about the world outside the process |
| `model-call` | reaches a model | a deterministic doer, even one that reads a prompt file |

`rerun:` says what a **second** run does, in the words of `properties.rerun.enum`
in the same file. Three values, and the split that
matters is between the claim and the two admissions:

| `rerun:` | Means | Needs a proof? |
|----------|-------|----------------|
| `fixed-point` | a second run leaves the tree byte-identical | **yes** — name it in `rerun_proof:` |
| `append-only` | each run adds to what is there; re-running duplicates | no |
| `unsafe` | re-running is not safe; the caller must guard | no |

Only `fixed-point` needs evidence, because only `fixed-point` claims anything.
Demanding a proof of the other two would push an honest author toward the
flattering word, which is the opposite of what this is for.

`rerun_proof:` names the mechanism in the closed grammar check_T already holds
`enforced_by` to — `check:CHECK-<LETTER>`, `script:<path>`, `test:<path>`,
`template-test:<path>`, `make:<target>`, `doc:<path>`. One grammar for "name the thing that proves
this", wherever the claim is made.
Check ids resolve against `scripts/checks_data.py` `CHECKS`; a bare letter is
refused with the id spelling to write. `template-test:` is for keel's own scripts:
their tests stay in the template, and a project's `_commit` names the version
that proved the claim. Name your own script's test with `test:`.

**What the gate proves and what it does not.** `check_V` proves the declaration
exists, its values are in the closed sets, and its proof resolves. It does not
read the proof. The detector is exact — it resolves the base of every call, so
`text.replace(...)` is not `os.replace(...)` — but it is exact by
under-reporting: a write behind `subprocess`, or through an aliased import of
another API, is invisible to it. Calls to the writer names exported by
`scripts/atomic_write.py` `__all__` count as visible writes after an unaliased
`from scripts.atomic_write import NAME`, `from atomic_write import NAME`,
`import scripts.atomic_write`, `import atomic_write` or
`from scripts import atomic_write`. An alias or wildcard import of that writer
API is a cannot-judge error; the detector does not follow assignments or call
flow. A module that declares `effect: writes` with no write the check
can see gets a WARN that reads *unverified*, never a silent pass and never an
error, because the honest declaration must not be the one that fails the build.

**A shell script declares the same three fields** in the comment block that
opens it, the header CONVENTIONS §1 gives a shell file:

```sh
#!/bin/sh
# title: Release notes
# summary: Writes dist/notes.txt from the tags.
# effect: writes
# rerun: fixed-point
# rerun_proof: make:check-notes
```

No detector reads shell, so `check_V` cannot see a shell write. A shell
script outside `tests/` therefore states `effect:` every time, and `check_V`
fails one that does not; `read-only` is the honest value for one that writes
nothing. The other rules are the module rules, and no shell writer is warned
*unverified*, because nothing could verify it. A shell test is not held, as a
Python test is not.

The detector itself sees only **Python modules**. A Makefile recipe that writes by running
another program is outside it: `make fmt` rewrites source with a formatter, and
`make fe-install` writes a lockfile. Only `fmt` has a proof target: `fmt-check`
rides `make verify`, which is the strongest proof available anywhere here,
because a green gate means re-running the formatter changes zero bytes.
`fe-install`'s lockfile write has no such target, so its rerun is unproven.
`make fe-browsers` writes outside the tree, into the browser runner's per-user
cache, so its label is `[read]`; a second run finds the browser present and
downloads nothing, which is the runner's behaviour and is not proven here. When you add a recipe that writes, say so in its
`## ` annotation and give it a read-only check that rides the gate.

## 3. Building a writer that reaches a fixed point

Seven rules, in the order they usually go wrong:

1. **Derive, never accumulate.** Compute the whole output from the inputs and
   write it. `build_corpus` walks the tree and emits the corpus; it never opens
   the previous corpus and adds to it. A writer that reads its own last output is
   one bug away from `append-only`.
2. **Write whole files.** Open `"w"`, not `"a"`. An append is the single most
   common way a doer stops being a fixed point, and the only way it does so
   silently — the file just grows.
3. **Sort every iteration that reaches the output.** A `set`, a `dict` built
   from a set, and `os.walk`'s directory order are all unordered enough to
   differ between runs or between machines. `build_corpus` sorts `dirnames` in
   place during the walk for exactly this reason.
4. **Serialize canonically.** JSON goes out as
   `json.dumps(obj, indent=2, sort_keys=True) + "\n"` — the form
   `check_corpus._dumps` pins, so a re-serialized corpus compares equal.
5. **Keep the clock, the hostname and absolute paths out of the output.** A
   timestamp in a generated artifact makes byte-identity impossible by
   construction. Where a date genuinely belongs in the output, take it as a flag
   with a default (`review_docs.py --today`) so a test can pin it.
6. **Replace atomically where a partial file would be read.** Write it through
   `scripts/atomic_write.py`, as `runtimes/_checkpoint.py` does; its
   `os.replace` is atomic on POSIX, so a reader sees the old bytes or the new
   ones and never half of each. A temporary name of your own, such as
   `<path>.tmp`, is one that two runs share.
7. **Put the output somewhere git has an opinion about** — tracked, or ignored.
   A default output path that is neither leaves a clean checkout dirty the first
   time anyone runs the doer, and a dirty tree is not cosmetic here: `make new`
   refuses to generate from one. The MCP action server's `rebuild_index` wrote
   `wiki/INDEX.md`, a generated view sitting beside three that were already
   ignored, and was not.

A doer that claims `effect: read-only` has a fixed point to keep too: the
second run, like the first, must leave every byte where it was, and
`.git/index` is one of those bytes. `git diff HEAD`, a plain `git status` and
`git describe --dirty` each refresh stat data and rewrite the index, and
`GIT_OPTIONAL_LOCKS=0` does not stop `git diff` (measured on git 2.43.5).
`git --no-optional-locks status`, `ls-files`, `log` and `rev-parse` leave it
alone. `review_docs.modified_paths` is the shared reader for "which files differ
from `HEAD`": it runs `git status --porcelain --ignore-submodules=all`, and
`restamp_docs` reads its worklist through it. The calls that read the status,
the listing and the log are built by `git_tree.read_only_argv`, which adds
`--no-optional-locks` and switches off what a repository's config could run:
fsmonitor, the `showSignature` verifier and every configured filter driver. A
run that executes a command named in the judged tree's config is not read-only,
whatever bytes it leaves.
`tests/unit/scripts/test_review_docs.py` and
`tests/unit/scripts/test_restamp_docs.py` hold the index bytes and mtime equal
across a run, and `test_review_docs.py` holds that no configured filter or
signature command runs.

## 4. The ladder of proofs

Pick the cheapest rung that actually proves the claim:

1. **A `--check` mode and a `make` target**, when the output is a committed
   artifact. `make check-openapi`, `make check-aad` and `make check-exit-codes`
   re-render and compare
   against what is committed, which is the fixed point stated over the
   repository's own state. This is the strongest rung because CI runs it on
   every push.
2. **A double-build comparison**, when the output is derived and gitignored.
   `make check-corpus` builds the corpus twice and compares the two.
3. **A case in `tests/integration/test_idempotence.py`**, for everything else.
   It runs the doer, snapshots its output, runs it again and asserts nothing
   changed. The cases of keel's own doers are in `test_idempotence_keel.py`
   beside it, which stays in the template.

That file derives its worklist from the headers: every module naming it as
`rerun_proof:` must have a case, marked `@covers <path>` in the case's
docstring, and a module that names it with no case fails the suite. A proof that
silently covers nothing is the defect the declaration exists to prevent, so the
proof is not allowed to be one.

## 5. Declaring the writers that cannot reach a fixed point

`append-only` and `unsafe` are legitimate. State the property and say what the
caller must do:

- A log or an audit trail is `append-only`. Say what bounds it.
- A doer that consumes its input (moves a file out of an inbox) is `unsafe` on a
  partial run. Say where the resume point is.

There is a fourth shape worth naming because it looks like a failure and is not:
a doer whose second run **refuses**. `scripts/apply_refactor.py` applies a
proposal by unique search/replace, so once the edit lands the anchor is gone and
a second identical apply raises before writing anything. When the replacement
holds its own anchor, as an insertion does, the anchor is still there; the doer
then undoes the edits in memory and does them again, and refuses when that gives
back the file it read. The tree is unchanged,
so the declaration is `fixed-point` — re-running is safe because the refusal is
loud, not because the edit is repeatable. A doer that instead found *some other*
occurrence and edited it would be the real failure, and it would be silent.

## 6. Procedure idempotency, and what a generated project inherits

The rungs above are about one command. Two procedures here are idempotent as a
whole, and neither is something a rule can decide, so both are held by tests
named after the property:

- **Generation.** `copier copy --trust` with the same answers and the same
  `SOURCE_DATE_EPOCH` into two destinations produces byte-identical trees, and
  re-running it over an existing generated project reports every file
  `identical` and writes nothing. The epoch matters because a generation
  task, `scripts/jobs/restamp_docs.py`, stamps every arriving document
  with the day it arrives
  (`docs/adr/keel/K-0010-generation-needs-trust-to-stamp-docs.md`). The other task,
  `scripts/jobs/record_shipped_targets.py`, writes a record that depends on the
  template alone. A second copy finds
  every stamp already on that day, so it writes nothing.
- **Update.** `copier update --trust` against the template revision a project is
  already on leaves the working tree clean, on the same day or a later one. The
  answer-retirement `_migrations` are `keep_edited_retired.py --prune` runs, which
  are no-ops on an absent path, and on a second run on a path whose owned files
  the first removed, by construction — a migration that was not is the thing
  to catch in review. The last migration is `restamp_docs.py`, which
  only moves a stamp on a document that differs from `HEAD`, so a no-op update
  gives it nothing to do. The one before it,
  `scripts/jobs/resolve_stamp_conflicts.py`, reads its worklist from the
  index's unmerged entries and marks each path it resolves merged, so a second
  run finds only the conflicts it left and writes nothing
  (`tests/integration/test_stamp_conflicts.py`).

**Two writers on one artifact compose into something neither declares.**
`wiki/corpus.json` has two: `make site-data` rebuilds it from the tree, and
`agents/index_enforcer` enriches it with model-written summaries. Each is a
fixed point of its own inputs. The composition is not, and the order that loses
work — enrich, then rebuild — is the common one. `check_corpus` is deliberately
blind to it (`_deterministic_projection` strips the enrichment before judging
staleness, so a legitimate fill never reads as rot), which is the right call for
that check and leaves the composition unowned by any rule. If you add a second
writer to an artifact, say in both headers which one is authoritative and when.

The calling side is closed by the effect labels (CONVENTIONS §7). A gate must
measure the tree, not change it, so `scripts/run_make_target.py` runs a target
only when its label, closed over its prerequisites, is inside
`config/project.json` `make_targets.gate_effects`. An agent told to "gate on
`fmt`" is refused before make runs, because `fmt` is `[tree]`, and so is a
variable outside `make_targets.gate_vars` or a value that is more than one
path-like word, since a recipe expands the value into a shell line where it
could run a target whose label nobody read. A `[local]` target that writes
anyway is caught after it runs: the runner compares snapshots from
`scripts/git_tree.py` before and after. Each snapshot records HEAD's commit
and branch, the index entries of paths `git status` lists, their status,
working content and mode, and nested repository identity. A green run that
changes the snapshot is red. The result names changed paths and readable
tree-identity labels `(HEAD commit)` and `(HEAD branch)`.
`make site-data` stays a legal gate because everything it writes is
ignored, and that is measured, not assumed, by
`tests/integration/test_make_target_effects.py`.

A project generated from this template inherits all of it without doing
anything: `scripts/check_structure.py` ships verbatim, so `check_V` runs in its
`make check` from the first commit; `tests/integration/test_idempotence.py`
ships with one case as the pattern, so its own writers are re-run by its own suite; and this guide ships, so
the agent working in it is told the rule before it writes the tenth doer.

## 7. What is enforced, what is advised, what is judged

| Claim | Held by | Tier |
|-------|---------|------|
| A module that writes declares `effect: writes` | `check_V` | gate |
| A shell script outside `tests/` states its `effect:` | `check_V` | gate |
| A shell script that writes says so, rather than `read-only` | — | judged (no detector reads shell) |
| `effect:` / `rerun:` are in the closed vocabularies | `check_V` | gate |
| A `rerun: fixed-point` claim names a proof that resolves | `check_V` | gate |
| Every module naming `test_idempotence.py`, or keel's `test_idempotence_keel.py`, as its proof is actually re-run there | the file it names | gate |
| The declared fixed points really are fixed points | `make check-corpus`, `make check-openapi`, `make check-aad`, `make check-exit-codes`, `tests/integration/test_idempotence.py`, keel's `test_idempotence_keel.py` | gate |
| Generating twice, and re-generating over a project, changes nothing | `tests/integration/test_copier_generation.py` | gate |
| Updating a project already on the template revision changes nothing | `tests/integration/test_copier_update.py` | gate |
| A write reached through `subprocess` is declared | — | judged (the detector cannot see it; `check_V` says *unverified*) |
| `append-only` or `unsafe` is the honest value, not a dodge | — | judged |
| A procedure lands the same state from any starting point | — | judged |
| A Makefile recipe that writes has a read-only check riding the gate | `make fmt` ← `fmt-check` | gate, per recipe |
| A make target's label says what it touches, and a composite's covers its prerequisites | `check_W` | gate |
| A `[local]` target leaves what git sees, and the fresh empty `HOME` it runs under, unchanged | `tests/integration/test_make_target_effects.py` (every `[local]` target not in `make_targets.effect_proof_skip`; writes under the `make_targets.effect_proof_kept_dirs` XDG dirs are not seen) | gate |
| A gate run never rewrites the tree or changes shared state | `scripts/run_make_target.py` (refuses by label, fails a dirty run) and `$(WRITE_GUARD)` | gate |
| Two writers on one artifact agree which is authoritative | — | judged |
| A doer's default output path is tracked or ignored | — | judged |


The refactor doer keeps `rerun: fixed-point`: an interrupted transaction replays
raw prior bytes (including CRLF) and modes before reading the next spec. Its
required `refactor.journal_path` is ignored and untracked. Journal publication,
target replacement and recovery use fsync and directory fsync, consuming
`agents.tool_gate_margin_seconds`. The prepared → applied → committed journal
has no timestamps or permanent pids; only the gate's transient process-group id.
A stdin barrier holds the gate until that id is durable. If committed publication
fails, applied is re-saved before restoration so a failed restore stays replayable.
Committed startup cleanup keeps accepted bytes and logs to stderr. Lock contention
reports `lock_busy: true`; both agents stop on it or `journal_conflict: true`.
A second recovery with no pending journal changes no target bytes. The repeated
recovery case in `tests/integration/test_idempotence_keel.py` proves that property.
