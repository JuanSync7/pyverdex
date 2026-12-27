---
schema: keel-doc/1
title: Tests
kind: tests
layer: n/a
status: template
owner: TBD
public_api: none
tags: []
summary: Unit tests mirror src/. Integration, e2e and smoke tests go by scenario. Nested sessions inherit a scratch directory for each test-running process.
id: tests-readme
created: 2026-06-17
updated: 2026-12-27
visibility: internal
canonical: true
---

# Tests

Unit tests mirror src/; integration/e2e/smoke go by scenario.

| Subdir | Mirrors `src/`? | Organize by |
|--------|-----------------|-------------|
| `unit/` | **Yes, 1:1** | source module |
| `integration/` | No | scenario (2+ real components) |
| `e2e/` | No | user journey |
| `smoke/` | No | liveness check |

`fixtures/` holds shared data; `conftest.py` holds shared pytest
fixtures. Markers (`unit`/`integration`/`e2e`/`smoke`) are declared
in `pyproject.toml` — select with `pytest -m`.

`tests/unit/scripts/` holds the unit tests of `scripts/`, and `make test` runs
them. keel's own stay in the template, so a generated project starts without
the directory and puts the tests of its own scripts there. A document that names
a file under it names keel's test; docs/guides/generate-and-upgrade.md,
"Tests of keel's own tools", shows how to copy one. The tests of the helpers in
this directory and of keel's recipes and jobs stay in the template too.

## What a test may reach

`tests/isolation_guard.py` holds each test to its tier's rule, and
`conftest.py` installs it as a Python audit hook before any test module is
imported. A tier's rule is a row of `config/project.json` `tests.isolation.tiers`,
with a value on each of three axes:

| Axis | Values, strictest first | What it judges |
|------|-------------------------|----------------|
| `network` | `none`, `loopback`, `any` | a socket connect, sendto or sendmsg |
| `writes` | `temp`, `any` | a file, directory or link created, changed or removed, its mode, owner, flags, times or extended attributes changed, or an AF_UNIX socket bound to a path |
| `stores` | `temp`, `any` | a sqlite database opened, and any open of a listed store |

The closest tier marker on a test picks the row; a test with no tier marker
gets the strictest value on every axis. A reach outside the rule raises
`IsolationError` at the reach and fails the test in that phase, even when the
test caught the error, and an `xfail` does not hide it. A test that needs a
live store `tests.isolation.stores` lists asks the `store_copy` fixture for
its own copy, with the store's `-wal`, `-shm` and `-journal` siblings. A reach
a test truly needs gets a reason in `tests.isolation.exempt`, under its axis
and node id; a blank reason stops pytest before any test runs, and an
exemption whose test ran and reached nothing on its axis fails the run.

`copy_store` assigns each listed store a directory by its sorted policy index,
so equal basenames and sibling names cannot overwrite another store's copy.
Repeating a copy under the same policy restores the same files at the same path.
The guard judges a hard link at both its source and destination, including the
source's resolved target, because a scratch alias can change the source inode.

The guard is defence-in-depth, not a sandbox. It does not see a write or a
socket by a child process, a C extension's own file or socket calls, a FIFO or
device node, or the directory an `os.open` with a relative path and a `dir_fd`
lands in. It does not judge a name lookup, by choice: the connect that follows
is judged. A sqlite name that starts `file:` is judged as a URI and as a file
of that name in the working directory, so a test that opens a `file:` URI
changes directory to `tmp_path` first. `docs/adr/keel/K-0024-what-a-test-may-reach.md` is the decision.

## The live-server launcher

`tests/integration/test_live_server_launcher.py` drives `tests/live_server.py`
with a stub server to check that its child survives the launching thread and
sees the module search and import state of `python -m uvicorn`.
Real server shutdown and harness-death scenarios belong to
`tests/e2e/test_server_shutdown.py`. The first stays in the template.

## Where test scratch lives

`conftest.py` points tempfile and pytest's numbered basetemp at
the first root of three that applies: `KEEL_TEST_SCRATCH` when it is set; else `tests.memory_scratch_root` with `-<uid>` appended, when its parent exists, its file system has `tests.memory_scratch_min_free_mb` mebibytes (MiB) free, and the directory is this user's with mode 0700; else `tests.scratch_root`. The session-scoped autouse fixture `child_scratch` gives each test-running
process a child scratch directory under the session root. The directory is named
`children-<worker-id>` for an xdist worker. It is named `children-main` without
xdist. The fixture points `TMPDIR` and `KEEL_TEST_SCRATCH` at that directory for
children to inherit. It restores both variables at teardown. Fixed names avoid
accumulating directories across runs. Separate directories prevent nested pytest
sessions started from different workers from racing over `pytest-current` cleanup in a shared
`pytest-of-<user>` directory. In-process readers use `tempfile.gettempdir()` for
the session root. Memory comes first
because test scratch is thrown away within seconds and needs no durability. A
host without the parent, with too little free, with a parent others may
write without the sticky bit, or with a directory that is not this user's
with mode 0700 falls back to disk, and pytest's `scratch:` header line, which `-q` hides, says
which root it took and why. Every root must be absolute and lie neither under
the system temporary directory, which every program shares, nor inside the
checkout, whose tree walkers would read a kept directory; anything else stops
pytest before any test runs. A root that holds the checkout is accepted, and
the checkout stays outside it. A test that starts a child process gives it the
seconds `tests.child_timeout_seconds` names. `pyproject.toml` keeps a failed test's directory,
named after the test, and removes a passed one's.

## `make test` and `make test-ship` run on parallel workers

`make test` and `make test-ship` pass pytest-xdist `-n auto --dist worksteal`.
`make verify` reaches workers through `make test`.
The ship set is the heaviest part of the suite, so `make test-ship` uses workers.
`conftest.py` answers xdist's count with `tests.workers` (read by
`isolation_guard.py` `worker_count`). A count of 0 runs the selection in one process. Work stealing lets idle workers take queued tests from a busy worker. A tier target passes no `-n`, so it stays in one process. A direct
`pytest` call or a nested session uses the caller's `-n` choice. Each worker judges its own tests' reaches. The unused-exemption
check needs every test that ran, so a worker hands its record (`usage`) to the
controller when it ends, the controller adds the records up (`merge_usage`)
and judges once; a worker that ended without its record, such as one that
crashed, fails the run naming it, because its tests could not be judged.
`--expiring-tier-record` refuses to run with `-n`: each worker would write its
own share of the record to one path.

A module-scoped fixture runs once on each worker that runs one of the
module's tests, so its cost is paid once per such worker. An exemption is still per node id: a reach a module-scoped
fixture makes is judged in the setup of whichever test on that worker asked
for it first.

## A run in which zero tests ran fails

pytest itself exits 5 only when it collects nothing; a run whose every selected
test skipped exits 0 having executed no assertion. `conftest.py` counts the
tests that ran (passed, failed, or xfail) and, when the session ends,
`selection_guard.py` turns a run of zero into exit 5 with a message naming the
selection. That covers every `make` tier and a direct `pytest` call alike, so a
single file run alone whose tests all skip exits 5 too.

The one exemption is a bare `-m <marker>` selection declared in
config/project.json `make_targets.empty_test_selections` with a reason: that
run exits 0 and prints the reason. A compound `-m` expression, the whole
suite, and a run narrowed by `-k` or an explicit path are never exempt, and the
message names that selection as given (`-m smoke -k name tests/x.py`), never as
the whole suite. Once a test of a declared marker runs, the declaration is
stale and the run exits 1 until it is removed. `--collect-only`,
`--setup-plan` and `--setup-only` (which execute no test by design), a run
that already failed, and an xdist worker are left alone.

A full gate (`make test`, including the `test` goal of `make verify` and a
run through `scripts/run_make_target.py`) refuses `-k`, `-m`, node ids such as
`path::test`, and `--deselect`, including attached and `=` forms, on the
command line or in `PYTEST_ADDOPTS`. `tests/selection_guard.py` splits the
variable with `shlex.split`; malformed quoting is also a refusal. Every option
must appear in the harmless flag/value allowlist at `tests.full_gate_options`
in `config/project.json`, read through `scripts/config_loader.py` and its
`KEYS` row. Short flags may cluster; a value letter consumes the suffix or
next token. Long value options accept both `--option=value` and `--option value`.
Unknown options and paths are refused. Only `-p no:cacheprovider` may load or
disable a plugin; warning-filter values such as `ignore::DeprecationWarning`
are values, not node ids. An invalid allowlist returns `ExitCode.CONFIG` (14).
The Makefile preflight returns `ExitCode.USAGE` (2) through the exit helper and names the
refused token, its option and its source. The recipe passes `--keel-full-gate` directly
to pytest, where `tests/conftest.py` checks the actual invocation before
collection; pytest reports that refusal as a usage error. Tier targets and a
direct pytest omit the flag, allow narrowing, and write no gate evidence.
`PYTEST_ADDOPTS` is absent from `child_env.names`, so `make verify`'s driver and
the gate runner remove it before starting their child. The full-gate flag is a
command-line argument and needs no environment allowlist entry.

## A test that cannot fail fails the gate

`integration/test_assertion_quality_gate.py` reads every test function under
config/project.json `test_quality.assertions.roots` through
`assertion_quality.py` and fails one that asserts nothing, asserts only a
truthy constant, compares one name or attribute chain with itself, or has a
handler in its body that only passes or continues. An assertion in a helper
counts when the test calls it by name and it lives in the same module or in a
module under the roots the test imports. A generator helper contributes only
when its result is itself iterated by the test, a configured consumer, or a
known builtin receiver's consuming method (`str.join`, `list.extend` and
`set.update` among them),
or entered as a `with` item. Iterating a container does not iterate generator
objects held inside it. An unresolved consumer supplies no generator credit. A coroutine
helper contributes when awaited or handed to a call or `with` item.
The scanner follows these operations through local aliases and requires async
iteration for an async generator. Assert the result the code returns
or leaves behind. A test whose contract is only that a call does not raise,
and whose call returns nothing, gets its node id and the reason in
`test_quality.assertions.exempt`. `unit/test_assertion_quality.py` plants each
fault in a temporary tree.

The scanner leaves self-inequality undecided: `not (value != value)` can fail
for NaN and remains a real check, including inside boolean expressions and
`unittest` assertions.

`integration/test_realness_gate.py` resolves a fixture's request for its own
name in the next outer scope, including a known plugin fixture. It identifies
cycles by definition and caches fixture signals within each test module's
scope. A shared signal site contributes one witness path, so a diamond of
dependencies does not multiply the output. An outer autouse fixture still
requests a nearer override of its name. Imports in module-level compound
statements, imports within the test, fixture or their nested helpers, and
test-class decorators (including same-file base classes) contribute replacement
signals.

`integration/test_idempotence.py` credits a case's `@covers` docstring only
when `scripts/pytest_markers.py` maps that definition to a collected test under
the project's collection rule. A source-visible unconditional skip contributes
no proof, including a direct `pytest.skip()` call in its body; dynamic skip
conditions remain undecided.

`child_read.read_child` reads an untouched child pipe through a newline or EOF
within one monotonic deadline. The shutdown scenarios and the refactor recovery
checkpoint use it so silence or a partial line reaches their cleanup.
`unit/test_child_read.py` proves silence, partial output and buffered text
wrappers. `unit/scripts/test_resource_limits.py` bounds its exception probe's
readiness wait by both the child's status and its deadline.

`source_tree.env_scan` reports a use of the imported `os` module itself as an
unjudged handoff when it is assigned, passed or returned. It never follows the
new alias to guess which environment operation it will perform. It accepts a
literal `hasattr` probe only when no binding can shadow the builtin.
A dotted import such as `import os.path` binds `os`; `import os.path as p`
binds only `p`. The scanner does not see indirect environment access through
`os.__dict__["environ"]`, `os.path.os` or `sys.modules["os"]`.

## A test leaves the structure gate as it found it

`scripts/check_structure.py` `run_checks` points module globals (`ROOT`, the
config memo, the error lists) at the tree it judges and leaves them there.
`conftest.py` saves those globals before every test and puts them back after
it, so a test that judges a temporary tree in-process never hands a later
test that tree. `gate_state.py` reads the names from the `global` statements
in `run_checks` and refuses a `run_checks` it cannot read or one that
declares none. `unit/test_gate_state.py` proves each case.

## A copied Makefile carries its includes

A test that runs make in a scratch copy of a project copies the root Makefile
with `makefile_copy.copy_makefiles`, never alone. It copies every makefile
`scripts/check_structure.py` `walk_makefiles` says make reads (an area's
`<area>.mk`, any `include`), each at its own path, because a generated project
that adds an area otherwise fails a correct test with `No such file or
directory`. It raises, naming the include, only where a copy would differ
from the source in a way it can see: a required include named through a
variable or wildcard, an optional wildcard that matches a file, or a path
leaving the root. An include the gate only WARNs about otherwise stays as make
sees it: an absent `-include`, an optional include named through a variable,
and a required include naming no file (behind a false conditional or not) are
left out, so make gives the copy the verdict it gives the source. It copies makefiles only: the scripts and config a recipe needs are
the calling test's to copy, with `script_copy.copy_with_imports` below.
`tests/integration/test_makefile_copy.py` proves each case and that a second
copy changes nothing.

## A copied script carries its imports

A test that copies scripts or test helpers into a scratch project lists the
files it runs and copies them with `script_copy.copy_with_imports`, never with
its own copy loop. The helper adds every project module a listed Python file
imports, including parent package initializers and their imports, followed to
its end, resolved against the importer's own directory,
then `scripts/`, then the repo root, so `from scripts import x` and
`from scripts.x import y` are followed too. When a script starts importing a
new sibling, every copy then still starts; a hand-kept list stops with
`ModuleNotFoundError` in each fixture that copies the script. A listed file
that does not exist raises, naming it. An import of the project that no file
holds raises, naming the importer and the module, instead of being skipped. An
import made through `importlib` or `__import__`, or found through a `sys.path`
entry other than those three, is not seen, so that file stays on the list.
`tests/integration/test_script_copy.py` proves each case, that keel's
`scripts/check_structure.py` carries `scripts/corpus_level.py`, that
`scripts/run_make_target.py` carries `scripts/resource_limits.py` and its copy
starts, that an import cycle reads each file once, and that a second copy
changes nothing.

## A test reads the project's own facts

A helper reads config through `scripts/config_loader.py` `read` and `resolve`,
with its block's type and default in `KEYS`, and translates a loader refusal
to its own named error. `tests/integration/test_config_reads_gate.py` walks
the Python helpers directly under config/project.json
`config_reads.test_helpers_root` (`tests`), alongside `config_reads.roots`.
The helper walk leaves out `conftest.py`, `test_*.py` and nested modules,
which read and write config to build fixtures.

`source_tree.config_path_reads` unions possible path bindings within each
lexical scope. Match arms and loop-carried assignments contribute bindings, and
methods see their enclosing globals without class-variable shadowing. A direct
read after a straight sequence of assignments ending in a known safe path is
excluded, including one safe assignment before a later config-path assignment.
A binding outside a plain assignment prevents this refinement: loop and context
manager targets, unpacking, walrus, augmented assignment, imports, exception names,
definitions, match captures, annotation-only assignments and deletion.
Generator expressions, lambdas and nested functions retain later plain assignments
in their enclosing scope because their reads can run later.
The scan does not follow a global or nonlocal reassignment made in another
function, or derive paths from for targets or walrus bindings.
Other later reassignments and alternate safe branches
cannot hide a direct read. An unknown final path segment never proves a read safe.
Each name retains complete path suffix alternatives; segments from different
alternatives never combine into a match. Config-path analysis raises
`SourceTreeError` when expressions with more than one alternative path cost more
than its 4096-unit ceiling in one lexical scope, repeated self-joins included. An
expression with one alternative costs nothing, so a long literal or a file of many
constants is read whatever its size.
Parameter and return annotations contribute reads unless
`from __future__ import annotations` defers them. A traversal that exceeds Python's
recursion depth raises `SourceTreeError` naming the parsed file, an imported module's
included.

A test that runs in keel and in every generated project reads a list from the
project's config, never keel's value of it: the ADR files from the
config/project.json `adr` block, the credential opt-ins from
`child_env.credentialed_values`. `tests/unit/scripts/test_check_y.py` and
`tests/unit/scripts/test_child_env.py` each run their check once on keel's tree
and once on a fixture that adds what a project adds, so an assertion that only
keel's facts satisfy goes red in keel too.

`tests/integration/test_transport_imports_gate.py` checks that importing transport
entries and the showcase export jobs preserves `sys.path`. It scans top-level
Python modules and packages under `src/` and `transports.available` directories;
zero scanned directories, a missing source directory or a missing declared
transport fails. A tree declaring no transports reports that the comparison
is not applicable. A collision requires a nonblank reason in
`config/project.json` `import_layers.bare_name_collisions`, keyed by the two
paths separated by ` | `. A declaration with either path absent does not apply.
A declaration whose paths both exist but do not collide fails as stale. This gate covers bare
import names; `test_import_layers_gate.py` checks dependency direction.

REST sibling imports and exporters load modules by file under unique names.
The generic `tests/live_server.py` route walker imports the configured bare
name in a separate child, matching the server configuration.

`tests/integration/test_status_transition_gate.py` follows governed document ids
across renames and compares their working statuses with every ancestor status.
It refuses reopening retired documents and undoing accepted ADRs, including
committed rollbacks; reasoned `status_transitions.exempt` entries excuse only
existing findings. Unreadable historical blobs are counted; check_A judges
unreadable current documents. Missing git, no repository, no commit, shallow
history and no committed governed documents are stated skips. The scan stays
within the project root and leaves out check_A's excluded trees in both versions.
It ships unchanged, has no renderer calls and therefore stays outside
`tests.ship_set`; `test_doc_freshness.py` judges dates instead.

A gate that judges a project's files ships as `test_<name>.py`. The cases that
plant a fault to prove it go in `test_<name>_proof.py`, with any test that can run
only where `copier.yml` is. That file imports the gate, and `copier.yml` `_exclude`
leaves it out by that name
(`tests/integration/test_copier_unshipped_tests.py`).

The document-kind gate, `tests/integration/test_document_kinds_gate.py`, judges
kind homes and per-kind statuses from `scripts/document_kinds_data.py` through
the `document-kind-home` expiring tier. Zero governed documents fails.
`document_kinds.extra` adds project kinds; rebinding shipped kinds fails.
Status transitions remain `tests/integration/test_status_transition_gate.py`'s
contract. The binding gate needs no keel-only folder in a generated project.

`tests/integration/test_spawn_flow_gate.py` applies the `spawn-flow` expiring
tier to check_X's module-local receiver and argument-flow findings.
`tests/unit/scripts/test_check_x.py` preserves direct parameter and splat
refusals and covers parent-to-extra parameter edges, receiver origins and
bounded helper/alias cycles. It also proves that REEXEC_LINE already guards
walked shell scripts. Methods as forwarders, factories, computed names,
cross-module calls and unresolved receivers remain unseen; the shell walk
excludes root-level files. The integration scan refuses zero files.
The gate ships unchanged and has no renderer calls, so it stays outside
`tests.ship_set`. Building an environment belongs to `scripts/child_env.py`;
these tests judge the static proof at its callers.

The heading-contract gate, `tests/integration/test_heading_contract_gate.py`,
checks root README and new ADR headings in registry order and folder README
skeletons against the same kind rows. Fenced headings do not count, and zero
documents held to a contract fails. `adr.template_contract_from` exempts only old K-
template ADRs; project ADRs start at 0001. Findings use the `heading-contract`
expiring tier. check_S retains `What ships here`; the defence-record gate
retains record validation.
