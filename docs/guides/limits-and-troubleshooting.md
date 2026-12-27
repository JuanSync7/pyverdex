---
schema: keel-doc/1
title: Limits and troubleshooting
kind: doc
form: reference
layer: n/a
status: template
owner: TBD
tags: [limits, waivers, exit-codes, troubleshooting, guide]
summary: What adopting keel costs, the risks its rails leave open, the checks that pass by skipping, what no gate can see, every waiver a project may use, every exit code the gate's scripts return, and the symptom-to-fix list for the failures a newcomer meets first.
id: docs-guides-limits-and-troubleshooting
created: 2026-10-09
updated: 2026-12-27
visibility: internal
canonical: true
---

# Limits and troubleshooting

This guide says where keel stops. Read it before you adopt keel, and again when
a gate refuses you. `tests/integration/test_doc_drift.py` holds two of its
sections to the code: the waiver table names every waiver the checkers grant,
and the exit-code table is the one `scripts/exit_code_table.py` generates from
the `ExitCode` enum and the scripts `make verify` runs.
Every setting a gate reads, with its default and its valid values, is a row of
the [settings reference](../reference/settings.md). Every feature, with its
own limits, is a row of the [feature catalogue](../reference/features.md).

## What adopting costs

- **A Python backend.** The gate (`scripts/check_structure.py`), the jobs under
  `scripts/jobs/` and the test suite are Python. A project with no Python code
  still runs them, and gains little from them.
- **A fixed top-level layout.** Every top-level directory is a CONVENTIONS §2
  taxonomy row or is declared in `config/project.json`
  `structure.extra_toplevel`; check_B refuses any other.
- **Frontmatter on every governed document.** check_A and check_F refuse a
  document without the labels CONVENTIONS §1 defines, and
  `scripts/jobs/review_docs.py --strict` refuses a stale `updated:`.
- **Two interpreters.** pre-commit runs the gate on a bare `python3`; the
  rest of `make verify` runs on the project interpreter that `pyproject.toml`
  `requires-python` sets.
- **Taking updates.** keel's fixes reach a project only through
  `copier update`, which rewrites template files and can conflict with your
  edits to them (`generate-and-upgrade.md`).

## Residual risks

- **Path confinement is checked at call time.** `scripts/git_tree.py`
  `confined_path` resolves targets and existing parents with `lstat` and
  `readlink`, rejecting escapes, link loops and unreadable ancestors. Scanner
  installation confines its program and archive to the install root and its
  record to the project; static export checks every output before mutation.
  The restamp and stamp-conflict jobs preflight the whole worklist before any
  write. Retired-file deletion and restoration, corpus building and linking,
  README indexing and no-app declaration also confine writes to the project.
  These jobs refuse escapes with exit 2. The llms writer confines relative
  output to the project and allows an explicit absolute output directory.
  An explicit absolute corpus or README index output file authorizes its
  parent directory. Relative file outputs stay under the project root. Writers use the resolved destination returned by the guard.
  Baseline recording confines the configured file to the project root before
  running checks. Snapshots preflight copied destinations against the snapshot
  root; audit copies and conflict resolutions use the copy root. Canary run
  paths and answer-set outputs stay inside `canary.scratch_root`, with an
  escape refused as CONFIG before replacing a run. AAD schema generation
  confines relative outputs to the project; an explicit absolute output
  authorizes its parent directory and an escape exits USAGE.
  Internal symlinks and absent targets are allowed. Configured escapes exit 14;
  an escaping relative `--out-dir` exits 2. An explicit absolute `--out-dir`
  authorizes its output root. A link swapped between check and write is not
  caught: that needs `openat` or `O_NOFOLLOW` descriptors, which these writers
  do not use. Atomic replacement and temporary-name hardening are separate
  from this guard.

- **The child-process allowlist is not a sandbox.** `scripts/child_env.py`
  removes the default of inheriting every variable; a child running as the
  same user can still read credential files, use the network and read its
  parent's environment through `/proc`
  ([ADR-K-0012](../adr/keel/K-0012-child-process-environment-allowlist.md),
  "What this is not"). A proxy URL that embeds a credential is refused unless
  `child_env.credentialed_values` names it (CONVENTIONS §7).
- **The allowlist covers resolved Python spawns and walked shell scripts.**
  check_X adds once-bound imported module/attribute receivers and literal
  getattr/importlib/__import__ names, and visible parent-environment values
  passed through same-module undecorated function parameters to extra=.
  Direct spawn parameters, *args over env and **kwargs remain errors.
  Methods as forwarders, factories, computed names, cross-module calls/values,
  decorated functions, unresolved receivers and unpacked arguments remain
  outside the additive parameter proof. Additions use the spawn-flow tier.
  Walked shell scripts open with `scripts/child_exec.py` `REEXEC_LINE`.
  A root-level shell file is outside that walk.
  A make recipe that runs `npm` or a shell command directly hands that program
  make's whole environment.
- **An effect label is a claim.** A make target's `[local]`, `[tree]`,
  `[read]`, `[cost]` or `[write]` label is what its author says it does;
  `tests/integration/test_make_target_effects.py` measures each gate target
  against its label, and `scripts/run_make_target.py` refuses a target outside
  `make_targets.gate_effects`
  ([ADR-K-0011](../adr/keel/K-0011-make-target-effect-labels.md)).
- **The gate runner sees only what git lists.** `scripts/run_make_target.py`
  fails a run that changed a tracked or untracked-and-unignored file; a write
  to an ignored path, or outside the work tree, passes.
- **The gate runner ends only what make started, and only while it lives.**
  `scripts/run_make_target.py` starts make in a session of its own and, on a
  timeout, Ctrl-C, SIGTERM or SIGHUP, ends every process in that session,
  whatever process group it is in (SIGTERM, then SIGKILL after
  config/project.json `make_targets.gate_stop_grace_seconds`), so a recipe's
  GNU `timeout`, which moves itself to a group of its own, is ended too. A
  process that moved itself into a new session (`setsid`) escapes it. A
  runner killed with SIGKILL does not: the watcher process
  `scripts/resource_limits.py` starts beside make sees the runner's pipe
  close and sends SIGKILL to every group in make's session. The run ends when make exits, even while a
  background job holds make's output open. A process still in the session
  half a second after make exits is ended and turns a green run red; a zombie
  is not counted. A process outside the session that still holds make's
  output is named and turns the run red, but is not ended: a person ends it.
  One that left the session and closed its output is not seen.
  Without `/proc` the leftovers cannot be named. Membership queries send no
  stop signal: an unreaped exited leader makes membership unknown because
  its zombie also answers a signal-0 probe. Timeout cleanup keeps that leader
  unreaped through SIGTERM, its grace and SIGKILL. After a normal exit and
  the settle, the leader is reaped and the group probed again: an absent
  group is clean; a remaining group makes the run red as an unlisted leftover
  and is not ended because its identity is no longer held. The runner sends a signal
  only while make is unreaped, so the id cannot have passed to another
  process; without `os.waitid` make is reaped as it exits, and a leftover is
  then named as still running rather than ended. An inherited SIGCHLD set to
  ignore is set to its default for the run on the main thread, and refused
  off it. A make that another waiter in the runner's process reaped has an
  unknown status: the run is red at once, nothing is signalled, and its
  leftovers are named, or said to be unlisted without `/proc`.
  `scripts/gate_evidence.py` has no limit of its
  own: run by `make verify` under the gate runner, it is inside the group the
  runner ends.
- **The evidence record is evidence, not attestation.** `make verify` writes
  `.evidence/verify.json` (config/project.json `evidence.dir`) unsigned, in a
  directory any process of the same user can write. A consumer should match its
  `source.commit` and `source.tree_digest` to the tree it asks about. Three
  kinds of run leave an earlier record standing, because the latest run wrote
  none:
  - a run refused with exit 2 before any goal: a usage error, a malformed
    `--gate` or goal, a bad `evidence` block, or a record or report path git
    would list;
  - a dry run (`make -n`, `-q` or `-t`), which writes nothing by design;
  - a run whose interpreter cannot parse the driver at all
    (`scripts/gate_evidence.py` parses at Python 3.6).

- **The launcher is not a scheduler.** `scripts/launch.py` lowers a long
  script's CPU priority on a shared host; it caps neither CPU nor memory, and
  it neither queues nor retries. Its run record is last writer wins: two
  launches of one key at once keep the later one's entry, with no lock. The
  decision line and the record show the command's arguments: a value that an
  option, an assignment, a header or a URL's user part names as a secret reads
  `<hidden>`, so commands that differ only there share one record; a number of
  at most five digits after an option such as `--key` or `--max-tokens` is
  kept. A secret
  given as a bare word or to a one-letter option (`-p VALUE`, `-pVALUE`) cannot
  be recognised, so pass it in a file. A
  farm job's seconds include its time in the queue. With the `slurm` adapter,
  a command that itself exits 251 or 252 is read as the farm's own status
  (`launcher.farm.adapters.slurm.not_allocated_status`, `farm_error_status`),
  and the job receives only the allowlist, so a `SLURM_*` input variable the
  caller set does not reach `srun` unless `child_env.names` lists it
  ([ADR-K-0020](../adr/keel/K-0020-shared-compute-launcher.md)).
- **The frontend suites count no test themselves.** `make test-fe-unit` and
  `make test-fe-e2e` judge by their runners' exit codes alone. A runner that
  finds zero tests exits non-zero, but a suite whose every test is skipped
  exits 0 in both runners, and the evidence record lists `test-fe` with
  `tests: null`, so nothing counts those skips. CI runs `make test-fe` as a
  step of its own, after `make fe-install` and `make fe-browsers`.
- **The shell suite counts tests, not runs.** `make test-sh` asks the runner
  (`shell.test_runner`) to count the tests before it runs them, and zero is
  exit 13. A bats file whose every test calls `skip` still counts as that many
  tests, and the run exits 0, so a suite of skips passes as the frontend
  suites' does. The evidence record lists `test-sh` with `tests: null`, so
  nothing counts those skips either.
- **CI downloads the journey's browser on every run.** A fresh CI machine has
  no browser cache, so the `make fe-browsers FE_BROWSER_FLAGS=--with-deps`
  step reads the network each run; nothing caches it between runs.
- **The browser runner's version fixes the browser.** Each app pins
  `@playwright/test` exactly, and that version names the chromium revision the
  browser cache must hold. `tests/integration/test_gate_scope.py` holds every
  app, and each committed lockfile, to one exact pin; a bump to
  a version whose revision is not in the cache shows only when the journey
  runs, as the missing-browser row below.
- **An interactive agent's direct edit is not policed.** config/project.json
  `agents` binds only edits that land through `scripts/apply_refactor.py`. An
  interactive agent's own Edit or Write tool reaches every file its permissions
  allow; closing that needs hooks or permission rules, which are not built
  (`docs/guides/coding-practices.md` owns agent edit safety).
- **A refused chunk shows only as skipped.** The agents' brains keep
  `apply_refactor`'s exit and drop its refusal text, so a report lists a chunk
  refused as protected like any other skipped chunk; recording the reason needs
  a rejection ledger, which is not built.
- **A judge the project adds is protected only when listed.** The frontend
  tests and configs keel ships (`*.test.*`, `*.spec.*`, `tsconfig*.json`) are
  covered by `agents.protected_names`, and any file git does not track is
  refused, but a tracked judge a project adds under another name, such as the
  directory `structure.project_checks` names or the `make_targets.area_dir`
  makefiles, is covered only once `agents.protected_paths` or
  `agents.protected_names` names it.
- **A `README.md` under a protected directory stays editable.**
  `agents.editable_names` carves it out by design, so `agents/doc_reviewer` can
  fix a roster row. A README's `## What ships here` heading does not switch
  check_S on or off: config/project.json `rosters.readmes` does, so check_S
  fails a listed README whose heading an edit removed.

`make check-openapi` and `make check-aad` run their exporters with `--check`
and do not suppress a failure. When FastAPI or pydantic is absent, the scripts
exit FAILED (1) if the manifest enables REST, naming the extra to install;
they exit NOTHING_JUDGED (13) if REST is disabled, or CONFIG (14) if the manifest
cannot say. A failed recipe makes make exit 2, with the script's status in its
`Error N` line. Under `make verify`, `make check-venv` runs first and fails a
venv without the required transport dependencies.

## Checks that pass when they skip

Each item below exits 0 when the thing it judges is absent. The rows name any verification backstop or pending decision.

- `scripts/check_python_version.py` assumes the floor `_FALLBACK = (3, 10)`
  when `pyproject.toml` is absent or declares no `requires-python`. Queued for
  a decision.
- A missing `config/project.json` is a WARN, not an error, in the gate's
  manifest check, so every manifest-driven check is silent. Queued for a
  decision.
- check_K is silent when `config/practices.json` declares no
  `tokens.config_marker`. Queued for a decision.
- `make lint-fe` and `make typecheck-fe` exit 0 when no frontend app is
  found, when `npm` is not installed, or when an app has no `node_modules`.
  Missing npm and node_modules are stated skips on stderr; `make verify`
  reaches `preflight` first and refuses those missing installs. With a frontend app,
  `make preflight`, `make test-fe-unit`, `make test-fe-e2e` and
  `make fe-browsers` share a guard that exits 2 on missing `npm` or `node`,
  or an app without `node_modules/.package-lock.json`. npm writes that
  marker at the end of installation; a non-empty directory without it is
  incomplete. A browser missing from the cache is red.
- `scripts/jobs/check_corpus.py` passes when no local corpus has been built;
  it then judges a fresh build only. Queued for a decision.
- `tests/integration/test_frontend_lockfile_gate.py` skips in a tree outside
  any git repository, because it judges what git tracks, and in a project
  with no frontend app and no `layers.frontend.stack`. Queued for a
  decision.
- `tests/integration/test_release_identity.py` and
  `tests/integration/test_work_trailers.py` skip without git. Queued for a
  decision.
- The REST half of `tests/integration/test_e2e_coverage.py`, and every
  scenario that uses the `rest_server` fixture in `tests/e2e/conftest.py`,
  skip when FastAPI or uvicorn is not installed only in a project whose
  config/project.json `transports.enabled` does not list `rest`.
  `tests/optional_deps.py` fails the import instead when the surface is named
  in `KEEL_REQUIRED_EXTRAS` or is the `transports.extras` entry of an enabled
  transport, so a project that serves REST fails on any machine.
- `tests/integration/test_excluded_trees_walkers.py` holds one inventory of
  directory-listing calls under `scripts/` and `tests/`, excluding `tests/unit/`
  and declared left-out trees. Each row pins
  the enclosing scope and call syntax, retaining duplicates and ignoring line
  shifts, so replacing a call without changing its count fails. It stays in the
  template, so a generated project's own listing calls are not inventoried.

## What the gates cannot see

- **A tree left out of every walk.** A tree declared in
  `structure.excluded_trees` is read by no gate, check_X included, and a build
  backend may still ship it when it sits inside a package the project ships.
  Declare only a tree you do not ship. The key does not reach mypy, and ruff
  skips a git-ignored path by its own default, so neither tool reads the key.
- **check_D's scope.** check_D flags an import of any module whose name has a
  leading-underscore segment, so it also flags the stdlib `_thread`, the
  `_pytest` internals and a package importing its own private module by its
  absolute name. It has no waiver; import from the public package instead.
  `from pkg import _sub` is caught only when `_sub.py` or `_sub/__init__.py`
  exists under `pkg/`; a private function imported from a public module is
  review's.
- **The layer gate's reach.** `tests/integration/test_import_layers_gate.py`
  resolves an import through config/project.json `import_layers.search_roots`
  only. An import made through `importlib`, `__import__`, or a `sys.path`
  entry no search root names is invisible to it, and an import under
  `TYPE_CHECKING` or in `try/except ImportError` counts as a real edge.
- **Temporary import roots.** `tests/integration/test_test_package_imports.py`
  collects static checkout roots and refuses unresolved mutations.
  It collects no root for `monkeypatch.syspath_prepend(tmp_path)` when both
  names are parameters of the same enclosing function and neither is rebound
  before the call. The path may join nonempty literal child names with `/`
  and may be wrapped in `str()`. A child name may contain no separator or colon
  and may not be `..`. Pytest restores this fresh per-test path at teardown.
  Temporary paths through `sys.path.insert`, `append` or `extend`, aliases,
  helpers, another fixture's return, `tmp_path_factory`, lambdas or computed
  expressions remain refused.
- **Heuristic comment gate.** `tests/integration/test_change_comment_gate.py`
  reads only the opening words of a comment, so `# The cache, which used to
  be a dict, ...` passes; review catches a change reported mid-sentence.
- **The config-reads gate's reach.**
  `tests/integration/test_config_reads_gate.py` follows a config path only
  through constants, names bound to them, a starred split, a path constant of
  a module imported at module level (read as `mod.NAME` or imported with
  `from mod import NAME`), and a helper of the same module. A path handed in
  as a parameter, an attribute of a module imported inside a function or
  relatively, a function of another module that opens what it is given, a
  method called through an object, and a read through `subprocess` or
  `importlib` all pass. A key the code holds in a variable, a copy of the whole
  environment, and the environment handed to a call are findings of their own,
  excused only by a `config_reads.generic` entry with a non-blank `reason`
  and the exact positive `sites` count. Both the config-read and settings-reference
  gates expose every site when the count differs. The environment grammar
  judges literal text keys only; it follows no assignments, constants, class
  attributes or parameters. It does not see indirect environment access through
  `os.__dict__["environ"]`, `os.path.os` or `sys.modules["os"]`.
  In a generated project its two finding tests judge through
  `scripts/expiring_tier.py`: a direct read under config/project.json
  `config_reads.roots` that `expiring_tier.baseline` records warns until
  `expiring_tier.expires`, and any other is red.
- **What a swallowed error looks like to the gate.**
  `tests/integration/test_swallowed_error_gate.py` judges a broad handler by
  its body's shape: one that logs nothing useful and returns a computed value
  passes.
- **Dead registry keys.** `practices.schema_version` and
  `tokens.owned_error_marker` in `config/practices.json` are read by no code.
- **Display-only profile fields.** `profiles.*.activates` is read only by the
  showcase read model (`src/backend/showcase/_repo.py`), and a profile's tags
  only by `agents/practice_refactor/_brain.py`; no gate enforces either.
- **Two defaults each.** `models.default` and `runtimes.default` in
  `config/project.json` are checked for shape; the constants the code falls
  back to, `DEFAULT_MODEL` in `models/registry.py` and `DEFAULT_RUNTIME` in
  `runtimes/registry.py`, are not compared with them.
- **What an e2e scenario asserts.** `tests/integration/test_e2e_coverage.py`
  proves that a scenario names each endpoint with the `endpoint` marker. It
  does not prove the scenario asserts anything about the endpoint's result.
- **What a test that names a requirement asserts.** `make trace`
  (`scripts/trace_requirements.py`) proves that a collected test carries the
  `req` marker with a unit's id. It reads the marker from source and imports
  no test, so it does not prove the test asserts what the requirement says,
  and an always-passing test still covers its unit. `nonrunning_tests` in
  `scripts/pytest_markers.py` resolves skip names through the module's direct
  `import x`, `import x as y`, `from x import y` and `from x import y as z`
  bindings for pytest, its `mark` and `param`, and unittest.
  It excludes these source forms:

  - `pytest.mark.skip`, with or without a call, and `skipif` without a condition
    or with a true non-string literal condition.
  - The first applicable `xfail` with no condition or a true non-string literal
    condition (positional or `condition=`), and a false literal `run`.
    Literal false conditions fall through to later marks, including class and
    module marks; an earlier applicable `xfail` with `run=True` still runs.
    A conditional false-run mark also falls through: if every possible path
    disables execution, the test receives no credit.
  - Literal list or tuple parameter sets whose every case is disabled, including
    `pytest.param(..., marks=...)`, stacked parametrization and empty sets.
  - Plain or annotated `pytestmark` assignments with values and `pytestmark +=`.
  - Direct module-level `pytest.skip(..., allow_module_level=True)` calls.
  - Bare or called `unittest.skip`, `unittest.skipIf` with a true literal
    condition, and `unittest.skipUnless` with a false literal condition on a
    function or method. A class-level
    unittest skip applies only to a subclass of `unittest.TestCase` or
    `unittest.IsolatedAsyncioTestCase`, including
    inheritance through earlier, unrebound, direct same-file class definitions.
    A plain pytest class under a unittest class skip still runs.
  - Pytest class marks inherited through those same direct class definitions.

  These forms still receive credit although pytest can skip them:

  - `skipif`, `unittest.skipIf` and `unittest.skipUnless` with nonliteral
    conditions, string expressions in `skipif`, and `xfail(run=False)` alone
    with a nonliteral condition or a string expression. Literal false `xfail`
    conditions also receive credit unless a later mark disables execution.
  - `pytestmark.append`, tuple assignment to `pytestmark`, list addition in a
    `pytestmark` value, and marks assigned inside an `if` block.
  - A module-level `raise unittest.SkipTest(...)`.
  - Class marks assigned externally, such as `B.pytestmark = [pytest.mark.skip]`.
  - An unresolved base that skips the class or sets `__test__ = False`; the
    reader credits the child's own methods without seeing those inherited switches.
  - Skip names reached through assignments or imports inside a block rather
    than direct imports, or marks otherwise added at runtime.

  `test_source_visible_nonrunning_forms_agree_with_pytest` in
  `tests/integration/test_requirement_traceability.py` executes samples of the
  resolved forms and these limits with real pytest and compares executed tests
  with the reader's credits. The review table test executes all its snippets in
  one pytest process and records the supported forms and remaining mismatches.
- **A marker `make trace` cannot see.** `scripts/pytest_markers.py` reads a
  marker call written as `<name>.mark.req(...)` or, after
  `from pytest import mark`, as `mark.req(...)`, on a collected test, a
  collected class or in a `pytestmark`. One reached through any other name
  (`m = pytest.mark`, `covers = pytest.mark.req`) or added at run time is not
  read by `make trace`, which neither counts nor reports it. A call it does
  see that sits on no collected test, a `pytest.param(..., marks=...)`
  included, is the finding `marker-unattached`.
- **What only pytest can decide about collection.** `make trace` reads source,
  so it does not see a `collect_ignore` in a `conftest.py`, an `--ignore` option
  or a collection hook.
  Marker placement and skip detection share an inventory of proven tests.
  Scope markers include tests inherited through earlier unrebound direct
  same-file bases in MRO order, through several levels; a cycle ends the search.
  `unittest.TestCase` and `IsolatedAsyncioTestCase` are
  known bases, including their test naming rule and `runTest` fallback.
  Inherited `__test__ = False`, inherited constructors on plain pytest classes,
  and earlier MRO bindings that shadow methods prevent collection credit.
  Module-level `Base.__test__ = False` also applies through the base lineage.
  Fixtures, including `pytest_asyncio.fixture`, and properties supply no tests.
  An unresolved base, including an imported, aliased, conditional or rebound
  base, supplies no inherited tests. A class retains credit for its own methods,
  including classes based on an imported class or `Generic[T]`.
  Imported or assigned test-like names and star imports supply no tests either.
  Callers report a marker with no proven attachment as `marker-unattached` or
  the endpoint gate's attachment finding; citations contain no placeholders.
  A definition inside `try` or another block is not read as a test.
  Rebinding a base after creating a subclass can hide inherited methods.
  Nested class inheritance whose base name is shadowed can remain unresolved;
  inherited methods then receive no credit.
  External method replacement, such as `TestC.test_a = None`, remains unseen.
  Walrus binding edge cases, absolute `python_files` patterns and
  `except ... as` name-cleanup edge cases remain known limits.
  `tests/integration/test_requirement_trace_gate.py` does: it asks a child
  `pytest --collect-only` which collected tests carry which id and fails when
  that differs from the reader's collection mapping, including skipped tests
  and an unseen requirement-marker alias. That comparison runs in `make test`, not in `make trace`.
- **A refused `traceability` block leaves the last matrix standing.** The
  block names the matrix path, so when config/project.json `traceability` is
  refused (exit 2) `scripts/trace_requirements.py` writes and removes nothing
  and says so on stderr. The exit code is the verdict, not that file.
- **The traceability matrix is evidence, not attestation.** It is unsigned and
  sits in a writable, git-ignored directory, as the gate's evidence record
  does. The evidence record lists `trace` with `tests: null`: the verdict
  counts are in `traceability.matrix_path`, not in the record.
- **A bounded child ends with its caller.** `scripts/resource_limits.py`
  `run_bounded` (the model CLI's runner) supervises its child the same way:
  a SIGTERM or SIGHUP to a caller that does not handle it, a SIGKILL to the
  caller, and a REST, gRPC or MCP server returning after a stop signal each
  end the child's whole session. What the child left in its session after it
  exits is ended and named by pid and program in a log warning when `/proc`
  and `os.waitid` are available. Without either capability, leftovers may be
  reported but left running because the exited leader has been reaped and
  no longer holds the session identity. A process outside the session that
  still holds its output is named the same way and is not signalled.
- **A server left behind by a killed run.** `tests/live_server.py` stops the
  REST server in a `finally`, and from a handler when SIGTERM or SIGHUP ends
  the run. A pytest killed by SIGKILL, or by the out-of-memory killer, runs
  neither, so its uvicorn process survives; find it with `ps -eo pid,args | grep uvicorn`.
- **What the isolation guard cannot see.** `tests/isolation_guard.py` judges
  the reaches a Python audit event carries, in the pytest process alone. A
  write, a socket or a store opened by a child process the test starts (a
  nested pytest, `make`, `git`, copier), a C extension's own file or socket
  calls, and a FIFO or device node (`os.mkfifo` and `os.mknod` raise no audit
  event) pass unjudged; so does a read of a file outside the temp roots, of
  which only a listed store's open counts. An `os.open` with a relative path
  and a `dir_fd` is judged against the working directory, because the open
  event does not carry the `dir_fd`. A name lookup is not judged, by choice:
  library code looks names up without reaching anywhere, and the connect that
  follows is judged. A test that keeps
  its reach inside a child keeps it out of the guard: the guard is
  defence-in-depth, not a sandbox
  ([ADR-K-0024](../adr/keel/K-0024-what-a-test-may-reach.md)).
- **A sqlite `file:` name outside the roots.** The `sqlite3.connect` audit
  event does not say whether the call passed `uri=True`, so the guard judges a
  name that starts `file:` both as a URI and as a file of that name in the
  working directory. A test that opens a `file:` URI while the working
  directory is outside the temp roots fails, even for a memory database;
  `monkeypatch.chdir(tmp_path)` first.
- **A scratch root the caller moves.** A `--basetemp` given on the command
  line is honoured wherever it is and only checked against the system
  temporary directory, and pytest's own `PYTEST_DEBUG_TEMPROOT` moves the
  basetemp past config/project.json `tests.scratch_root`. A run killed by
  SIGKILL or SIGTERM leaves its numbered basetemp behind; pytest's retention
  count removes it in a later session.
- **What the secret layers cannot see.** The keyed gate,
  `tests/integration/test_committed_secrets_gate.py`, judges names: a value
  under a name no secret `KEYS` row declares, in a file type it does not parse
  (YAML, TOML, source code), or in a basename outside
  `secrets.json_files` and `secrets.dotenv_files`, is not its to see. The
  scanner, `scripts/scan_secrets.py`, judges shapes: a weak password, a value
  split across two literals, and a file its default allowlist skips
  (`package-lock.json`, `go.sum`, `*.svg`, `*.pdf`, `node_modules/`) pass it.
  An exclusion excuses every later finding of its rule in its file. The
  installer installs only the archive whose sha256 config pins, and the record
  proves the program has not changed since then; the record is per machine and
  git-ignored, so it does not prove who wrote it. A value already pushed stays
  exposed whatever either layer says: see "A credential was committed".
  `docs/guides/deterministic-checks.md` section 15 lists each way past that
  was tried and its outcome.
- **Example settings files with no loader.** `config/default.example.toml`,
  `config/rag.example.toml` and `models/config/default.example.toml` are read
  by no code; a typo in a copy of one goes unnoticed.

## I disagree with a rule

Every way to switch a rule off is in the table below. Each one is a recorded
decision in the tree, so a reviewer sees it.

| Waiver | Where it lives | What it switches off |
|--------|----------------|----------------------|
| `practice-ok` | a `#` comment that names it: on the flagged Python line, or in `pyproject.toml` on any line of the flagged ruleset entry | one finding on that line of `scripts/check_practices.py`, check_J, check_K (frozen config), check_L (tensor parameters) or check_M (ruleset parity with `config/practices.json`) |
| `generic-ok` | a `#` comment that names it, on the flagged line | one answer-key finding of `scripts/check_generic.py` on that line |
| `unattended_vars` | `config/project.json` `make_targets` | names the variables under which `WRITE_GUARD` refuses a `[write]` target; a name left out lets that caller write |
| `gate_runner_var` | `config/project.json` `make_targets` | names the variable the gate runner sets so `WRITE_GUARD` refuses a `[write]` target |
| `gate_effects` | `config/project.json` `make_targets` | names the effect labels the gate runner accepts; a wider list lets it run a wider target |
| `write_shapes` | `config/project.json` `make_targets` | names the target-name suffixes check_W requires to be `[write]`; an empty list requires none |
| `write_shape_exempt` | `config/project.json` `make_targets` | keeps a write-shaped target's narrower label, with the reason ([ADR-K-0015](../adr/keel/K-0015-write-shape-exemptions-and-guarded-recipe-converse.md)) |
| `area_dir` | `config/project.json` `make_targets` | names the directory of `<area>.mk` makefiles; `null` turns areas off |
| `effect_proof_skip` | `config/project.json` `make_targets` | keeps a `[local]` target out of `tests/integration/test_make_target_effects.py`, by name and reason |
| `effect_proof_kept_dirs` | `config/project.json` `make_targets` | names the directories that sweep keeps under its fresh `HOME`; a write under one is not seen |
| `empty_test_selections` | `config/project.json` `make_targets` | names a pytest marker a `-m <marker>` recipe may select zero tests of, with the reason |
| `gate_vars` | `config/project.json` `make_targets` | names the variables a caller may pass the gate runner |
| `ignore_errors` | a `[[tool.mypy.overrides]]` table in `pyproject.toml` | every mypy error in the named modules; the gate refuses one `rulesets.mypy.overrides` does not declare |
| `rulesets.ruff.deferred` | `config/practices.json` | ruff rules held back from the gate |
| `rulesets.ruff.per_file_ignores` | `config/practices.json` | ruff rules for named files |
| `rulesets.mypy.overrides` | `config/practices.json` | mypy settings for named modules |
| `rulesets.mypy.ratchet` | `config/practices.json` | the strict mypy flags a module has not reached yet |
| `deferred` | a practice's `status` in `config/practices.json` | the whole practice, until its status is `on` |
| `structure.extra_toplevel` | `config/project.json` | check_B for a top-level directory the project adds |
| `structure.excluded_trees` | `config/project.json` | every walk of the source tree, for a git-ignored directory git does not track |
| `structure.project_checks` | `config/project.json` | nothing: it adds the project's own checks |
| `commit_subject.adoption_boundary` | `config/project.json` | subject checks for commits reachable from the boundary; merge subjects are counted separately without judgment |
| `work_naming.adoption_boundary` | `config/project.json` | check of commit trailers before the named commit |
| `doc_drift.history_paths` | `config/project.json` | the prose rules of `tests/integration/test_doc_drift.py` for Markdown under a listed prefix; the excluded-path rule (in the template, `tests/integration/test_doc_drift_proof.py`) scans every shipped text source for paths under unconditional `docs/` exclusions only, including history, tables and fences (other exclusions, including Copier defaults, generated views and template-only tools, and conditional entries are outside this rule), and exempts only a test module with the module-level copier-absent `pytest.mark.skipif` guard using `_TEMPLATE_ONLY` |
| `exempt` | `config/project.json` `e2e` | lets one named endpoint through `tests/integration/test_e2e_coverage.py` with no scenario, with the reason; a stale, redundant or reasonless entry is red |
| `gaps` | `config/project.json` `traceability` | lets one named unit, a criterion or a requirement that has none, through `make trace` with no test, with the reason; an entry for a covered, undefined or malformed id is red, and a blank reason is refused |
| `no_requirements` | `config/project.json` `traceability` | lets a project with zero requirements through `make trace`, with the reason; red once a requirement or a `req` marker exists |
| `tests.isolation.tiers` | `config/project.json` | a tier's rule on each axis; `any` on an axis lets every test of that tier reach anywhere on it, and a wider value widens every test the tier's marker names |
| `tests.isolation.exempt` | `config/project.json` | lets one named test reach outside its tier on one axis (`network`, `writes` or `stores`), with the reason; a blank reason stops pytest before any test runs, and an exemption whose test ran and reached nothing on that axis is red |
| `child_env.names` | `config/project.json` | the allowlist for a named variable: every child of `scripts/child_env.py` receives it |
| `child_env.prefixes` | `config/project.json` | the allowlist for every variable that starts with a listed prefix |
| `child_env.credentialed_values` | `config/project.json` | the credential refusal for a named variable, with the reason its value may carry a user part |
| `child_env.credential_value_patterns` | `config/project.json` | names the patterns a value is refused for; a pattern left out lets a matching value through |
| `child_env.login_name_schemes` | `config/project.json` | the credential refusal for a user part with no password in a URL of a listed scheme |
| `child_env.repo_context_names` | `config/project.json` | names git's repository-context variables, which a child never receives unless its call asks; a name left out is copied like any other |
| `child_env.config_injection_names` | `config/project.json` | names the variables that hand git its `-c` settings, which a child never receives; a name left out is copied like any other |
| `child_env.config_injection_prefixes` | `config/project.json` | the same, for the numbered families under a listed prefix |

check_X (every Python spawn goes through `build_child_env`) and check_D
(private imports) have no waiver; what `build_child_env` lets through is set by
the `child_env` keys above. An edit to `scripts/check_structure.py` itself conflicts on the next
`copier update`. No migration reads that module, so the update finishes and
leaves the conflict markers in it, and `make verify` cannot run the gate
until you resolve them
([ADR-K-0014](../adr/keel/K-0014-project-owned-structure-checks.md);
`tests/integration/test_copier_project_checks.py`). So a
project adds its own checks under `structure.project_checks`, and proposes a
change to a template check upstream as an issue or a pull request.

- **A replayed eval judges recorded answers, not today's model.** `make eval`
  runs the real doer and fails a case whose prompt changed, but it scores the
  response stored in the case. Whether the model still answers that way shows
  only in `make eval-live`, which is not a `make verify` goal. A case whose
  `recorded.source` is `authored` was written by a person, not answered by a
  model.
- **A crash before the eval config is read leaves the last report standing.**
  `scripts/run_evals.py` writes its `incomplete` placeholder only after it has
  imported the harness and read config/project.json `evals`. A doer that fails
  to import, such as a syntax error in `agents/triage`, ends the run with
  Python's exit 1, the same code as a failing suite, and the previous
  `<evals.report_dir>/<mode>.json` is not replaced. The gate still fails;
  read the traceback, not the report.
- **A refused `evals` block removes the last report instead of replacing it.**
  When config/project.json `evals` is refused (exit 2), `scripts/run_evals.py`
  cannot write a report, because the schema it would follow is part of what
  was refused. It deletes `<evals.report_dir>/<mode>.json`, and in live mode
  `<evals.report_dir>/live-candidates/`, when that path is git-ignored. When
  `evals.report_dir` itself is the refused key, it cannot find the report and
  says the earlier one may still stand; trust the exit code, not that file.
  `tests/integration/test_evals_gate.py` holds both cases.
- **The gate run's date trusts its caller, within a bound.**
  `scripts/gate_evidence.py` hands every goal the date the run began in
  `KEEL_GATE_RUN_DATE` (config/project.json `evidence.run_date.env`), and
  `scripts/jobs/review_docs.py` judges a touched document by it. Whoever sets
  that variable for a check can move the check's today back by
  `evidence.run_date.max_age_days` (`1`) days and never forward, so a document
  touched today and stamped yesterday passes that check. A committed
  document's stamp is still compared with its last commit's author date (`%as`),
  which the variable does not move. `SOURCE_DATE_EPOCH` moves today back without a bound
  ([ADR-K-0019](../adr/keel/K-0019-one-date-per-gate-run.md)).
- **A gate longer than the bound refuses, it does not guess.** A `make verify`
  that runs past `evidence.run_date.max_age_days` (`1`) days after it began has
  every later date check exit 2 naming the key. Raise the bound to fit the
  run; `tests/unit/scripts/test_run_date.py` holds the rule.
- **The eval config chooses where the model key goes.** `openai-compatible`
  accepts only an `api_key_env` that config/project.json
  `models.credential_env.openai-compatible` lists, so
  `evals.live.model_options` cannot name another variable to send. It still
  chooses `base_url`, but only among the hosts config/project.json
  `models.allowed_hosts.openai-compatible` lists, which ships empty; a
  redirect is refused, so the endpoint cannot move the key elsewhere. That
  list is defence in depth, not a sandbox: whoever can edit
  `config/project.json` can list a host of their choosing, an `http://`
  base_url is admitted only to a loopback address, and a listed name is
  trusted to resolve where DNS says
  ([ADR-K-0018](../adr/keel/K-0018-model-endpoint-host-allowlist.md)).
  `scripts/run_evals.py` refuses a report path that resolves
  through a symlink, and it checks once, before it writes: a symlink planted
  during the run is not seen. Where git is not installed, or no repository
  holds the project, it does not check the ignore rule, because there is no
  tree to dirty. A git command that ran and failed is refused with exit 2.
  `tests/unit/models/test_openai_compatible.py`,
  `tests/integration/test_evals_gate.py` and
  `tests/integration/test_evals_live_stub.py` hold the refusals.
- **The live cap counts calls, not money.** config/project.json
  `evals.live.max_calls` bounds how many cases one live run may send; the price
  of one call depends on the model, the endpoint and the prompt, and nothing
  here measures it. The evidence record lists `eval` with `tests: null`: its
  case counts are in `<evals.report_dir>/replay.json`, not in the record.

## Exit codes

Every keel script ends through `scripts/exit_codes.py`: `main` returns a member
of its `ExitCode` enum and the entry line is `finish(main())`.
`tests/integration/test_exit_gate.py` fails an exit written anywhere else.
The one exit it accepts outside the helper is `os._exit` as a call inside the
child branch of a fork, because a forked child whose `exec` failed must not
run the parent's cleanup handlers; the `os` documentation says `os._exit`
"should normally only be used in the child process after a fork()". The gate
accepts it by shape, with no setting and no per-line reason: the call is in
the body of `if pid == 0:`, `if 0 == pid:` or `if not pid:`, or in the
non-empty `else` of `if pid:`, `if pid != 0:`, `if 0 != pid:`, `if pid > 0:`
or `if 0 < pid:`; that `if` follows, in the same function (or module body), an
assignment of `os.fork()`, `os.forkpty()` or `pty.fork()` to `pid` (`pid =
...`, `pid: int = ...`, or the first name of `pid, fd = ...`); nothing else
binds `pid` in that scope or in anything nested in it (a nested def, lambda or
class counts, with its defaults, decorators and base list, and so does a
`global` or `nonlocal` statement naming it); and `os` (and `pty`) is a name
whose every binding in the module is a plain `import os`, `import os as <name>`
or `import os.<sub>` made in the module's own scope (the module body, or nested
there only in `if`, `try`, `with`, `for` or `while`, never in a def, lambda or
class), that no `global` or `nonlocal` statement names, in a module with no
`from ... import *`. An `if`, `try`, `with`,
`for` or `while` may sit inside the branch. The gate still fails the
early-return form (the parent returns inside `if pid:` and the child's code
follows), `os._exit` in the parent branch or with no fork in its scope, a fork
in one function and the `if` in another, a `pid` bound twice, an `os._exit` in
a def, lambda or class inside the branch or in a helper the branch calls, an
`import os` made only inside a def or a class, a module with a star import, a
bare reference such as `leave = os._exit`, `from os import _exit`, and every
other exit form (`sys.exit`, the builtins `exit` and `quit`, `SystemExit`, an
argparse `.exit(...)`), the child branch included. It does not judge the
argument of `os._exit`. One refusal is a limit, kept on purpose: a nested def
with its own local variable, or its own parameter, named like the fork's `pid`
is refused, because the count of `pid` bindings does not stop at a nested scope
(for a fork at module level, any def in the file with a `pid` parameter is
refused too); rename the nested name. The acceptance reads syntax, so it does
not follow a rebinding of `os.fork` (a module that assigns to `os.fork` is still
accepted), and it refuses a module in which any function declares `global os`,
whether or not that function rebinds `os`.
The gate also refuses `os.abort`, `os.kill` or `os.killpg` with literal `0`
or an imported `os.getpid()`/`os.getpgrp()` call as target, and `getattr` on
`os`, `sys` or `builtins` with a literal exit name. Imported module and
function aliases are read, including `__builtins__`.
The signal replay exception accepts only `os.kill(os.getpid(), signal_number)`.
The signal number must be a parameter without a default of the enclosing
function, or the target of an enclosing `for` loop whose iterable contains
no integer literal or imported named signal.
A file under `tests/` may also use that same process target with an imported
named signal, such as `signal.SIGTERM`, other than SIGKILL.
The exception never accepts `os.killpg` or a literal `0` or `os.getpgrp()` target.
An explicit parser `.exit(...)` call is refused.
An explicit `.error(...)` call is refused on a directly constructed parser
or its local subclass.
Standard `argparse.ArgumentParser` usage errors exit 2, so the gate refuses
its construction unless the documented `ExitCode.USAGE` member is 2.
The parser's standard `--help` exit is 0.
Uncaught exceptions remain unseen: a syntax scan cannot decide whether
arbitrary execution raises or whether a caller catches the exception.
`signal.raise_signal`, a loop over a name that holds signal numbers, a signal
parameter assigned again before the call,
dynamic `getattr` names, computed signal targets, parser receivers returned
by factories or stored in attributes, `.error()` on a parser received as a
parameter, `self.error()` in a subclass, and modified argparse internals also
remain outside this scan.

A `passthrough` over a local function follows every return, plain assignment
and conditional. A script-chosen integer on any path is a finding, including
when other returns read a wrapped tool's status. A helper whose every return
reads or converts a tool status passes. Arithmetic, Boolean and builtin
expressions are refused when any operand is script-chosen; only a mask with
`&` over a tool status is accepted, so `|`, `^`, `>>` and `%` with a literal
are refused. A returned status changed by augmented
assignment is refused. Revisited names and functions add no evidence.
A literal bound by tuple unpacking, `:=` or a loop target is not seen.
This scan does not infer a function parameter's provenance or follow a
function in another module.

The last stderr line of every process that ends through the helper names how it
ended, success included: `<prog>: exit <code> <NAME>: <meaning>`. NAME is a
member of the first table, `PASSED_THROUGH` for a wrapped tool's status, or
`UNLISTED` for a number neither explains. On a failure the meaning is the
`<what failed>: <on which input>; <what to do next>` text that `report` or
`exit_fail` was given; on any other ending it is the member's own. argparse's
usage exit, its `--help` and an uncaught exception end on the line too.

- It is never on stdout, so a caller that parses a script's JSON or reads it with
  `$(...)` is not disturbed. A caller that merges stderr into stdout reads the
  line last.
- Each process prints one. A make target whose script runs another script shows
  one line per process, the innermost first, and make's own lines follow.
- A process that a signal kills, that `exec` replaces, or whose stderr is closed
  prints none. When stdout cannot be written (a full disk, a reader that left)
  the interpreter ends with 120; the line says 120 and the interpreter adds its
  own two lines below it.

`tests/integration/test_exit_codes_cli.py`, `tests/unit/scripts/test_exit_codes.py`
and `tests/unit/scripts/test_exit_code_table.py` run each kind of ending, in
Python and in shell, and fail when one does not print it.

`scripts/exit_code_table.py` writes the two tables between the marker lines
below. The first has one row per member, read from the enum. The second has one
row per script `make verify` runs, read from what that script's `main` can
return. `make exit-codes` regenerates both, and `make check-exit-codes`, a
prerequisite of `make check-all`, fails when either is stale. Do not edit
between the markers.

When `scripts/config_loader.py` refuses config/project.json, its CLI readers
return `report(ExitCode.USAGE, ...)` for a merge-conflict hunk (exit 2),
and `report(ExitCode.CONFIG, ...)` for any other refusal (exit 14).
`config_loader.is_conflict` alone makes that decision. Each refusal is one
stderr line naming config/project.json and the repair, without a traceback
or a successful skip. The two Stop hooks, `scripts/hooks/on_stop_doc_review.py`
and `scripts/hooks/on_stop_triage.py`, end a hunk at 14 unless run with
`--execute`, because a trigger may read exit 2 as a request to block its
event; `tests/unit/scripts/test_manifest_refusals.py` holds them to it.
`scripts/check_structure.py` instead reports loader
findings and exits 1. `scripts/gate_evidence.py` also returns CONFIG when its
schema file is not UTF-8 or is otherwise unreadable JSON; a missing schema
or one without an integer version remains USAGE.
`tests/integration/test_conflict_entry_points.py` discovers the CLI readers
and holds their conflict and duplicate-key paths to this contract.

<!-- exit-codes:begin -->
| Exit | Name | Meaning | What to do |
|------|------|---------|------------|
| 0 | `OK` | it ran and found nothing wrong, or it skipped and said why | nothing |
| 1 | `FAILED` | it ran and the answer is no: a check found something, or the work did not succeed | read the last stderr line, fix what it names, and run it again |
| 2 | `USAGE` | it refused before judging: wrong usage, bad config, or an input it could not read | correct the call or the input the last stderr line names, and run it again |
| 10 | `RED_RECORD` | every step it ran passed, and the record it wrote of the run says fail | read `reasons` in the record the last stderr line names, fix what they name, and run it again |
| 11 | `BACKEND_ABSENT` | the backend it was told to use did not answer, so nothing was judged | start or configure the backend the last stderr line names, and run it again |
| 12 | `NO_CAPACITY` | nothing ran: the farm did not start the job within the wait bound and this host had no spare compute | run it again later, or raise config/project.json launcher.farm.wait_seconds |
| 13 | `NOTHING_JUDGED` | it ran and found no item to judge, so it cannot answer yes | give it something to judge, as the last stderr line names, then run it again |
| 14 | `CONFIG` | it refused before judging: a config value is missing or wrong, in config/project.json or a variable it declares | set or correct each key a `[not set]` or `accepted:` line on stderr names, then run it again |
| 130 | `INTERRUPTED` | it was interrupted before it finished | run it again; what it had written so far is not a result |

| Script | Exit |
|--------|------|
| `api/rest_fastapi/export_openapi.py` | 0, 1, 2, 13, 14 |
| `scripts/agent_surface/generate_aad_schema.py` | 0, 1, 2, 13, 14 |
| `scripts/assemble_fragments.py` | 0, 1, 2, 14 |
| `scripts/cdmon_sync.py` | 0, 2, 11, 14, passes through |
| `scripts/check_python_version.py` | 0, 1 |
| `scripts/check_structure.py` | 0, 1, 2, 14 |
| `scripts/check_venv.py` | 0, 1, 2, 13, 14 |
| `scripts/child_env_copy.py` | 0, 1, 2, 14 |
| `scripts/config_get.py` | 0, 2, 14 |
| `scripts/exit_code_table.py` | 0, 1, 2, 14 |
| `scripts/gate_evidence.py` | 0, 1, 2, 10, 14, 130, passes through |
| `scripts/jobs/check_corpus.py` | 0, 1, 2, 14 |
| `scripts/preflight.py` | 0, 2, 14 |
| `scripts/run_evals.py` | 0, 1, 2, 11, 14 |
| `scripts/scan_secrets.py` | 0, 1, 2, 11, 13, 14 |
| `scripts/shell_gate.py` | 0, 2, 11, 13, 14, passes through |
| `scripts/trace_requirements.py` | 0, 1, 2, 14 |
| `tests/selection_guard.py` | 0, 2, 14 |
<!-- exit-codes:end -->

The meaning on a failing script's last stderr line has three parts: `<what
failed>: <on which input>; <what to do next>`. `scripts/exit_codes.py` `report` refuses a blank
part. `passes through` means the script exits with the status of the tool it
wraps, which need not be a row of the first table.

A shell script reads the same codes from `scripts/exit_codes.sh`, which
`make exit-codes` generates from the enum with the table (`make exit-codes-sh`
writes the helper alone) and `make check-exit-codes` fails when the enum has
moved past it. It sets one `EXIT_<NAME>` variable per row of
the first table, so a script that sources it ends with `exit "$EXIT_USAGE"`.
`exit_fail "$EXIT_<NAME>" WHAT ON NEXT` gives the last line the same three
parts and exits that code; it exits 2 instead for `OK`, a value no member has, a
blank part or a wrong argument count. `exit_passthrough "$status"` is the shell
`passes through`: it exits a wrapped tool's status, 0 to 255, and exits 2 for
anything else. Inside `$(...)` both end only that subshell, not the script.
The helper ships whatever the copier answer `shell`, and
`make exit-codes-sh` and the check act whatever config/project.json
`shell.enabled` says, because that switches the shell tools only.
`tests/unit/scripts/test_exit_code_table.py` runs the helper under
`/bin/sh`, `bash` and `bash --posix`, each run bounded at 30 seconds, past
which the test stops the shell's whole process group, so no child outlives it,
and reads what is left of the shell's output with a bound too.
Where `/bin/sh` is bash, as on the host keel is built on, those runs prove
the helper under bash only. The same test fails a helper that uses `[[`,
`local`, `function`, an array, `==` in a test, `$'`, `<(` or `>(`,
`source`, `declare`, `let`, a `((` with no `$` before it, `<<<`, `&>`, a
replacement `${x//a/b}` or a substring `${x:0:1}`: the helper is checked
against that list, not proven under dash or busybox sh, so a bash-only
construct the list does not name passes it. `scripts/shell_gate.py` `HELPER_SH`, never a
`shell.excluded_paths` entry, keeps it from the shell linter, formatter and test runner, so a project with no
shell script of its own needs none of those tools.

`tests/integration/test_exit_gate.py` holds every other shell script to
the helper: each file `scripts/shell_gate.py` calls a shell script, less
what `shell.excluded_paths` names (the helper is never one); in a tree with no git
repository yet, every one the structure walk reaches. A script must source a
path ending in `/exit_codes.sh`, as
`. "$(dirname "$0")/exit_codes.sh"`, and end through it. These pass:
`exit "$EXIT_USAGE"`, `exit ${EXIT_FAILED}`, `exit_fail` with a member
other than `OK` and three non-blank parts, and
`exit_passthrough "$?"` over a wrapped tool's status, or
`exit_passthrough "$status"` when a bare assignment statement binds
`status` before it and every other occurrence of `status` outside a comment
and a quoted here-document body is the plain read `$status` or `${status}`.
Only a bare assignment statement binds: `status=$?` (`"$?"` or `${?}` too),
alone or after `local`, `export`, `declare`, `readonly` or `typeset`, as a
whole simple command in the main shell, earlier in the text than the ending
that reads it. `echo status=$?`, `(status=$?)`, `x=$(status=$?)`,
`status=$? | cat`, `status=$? true` and a binding after the ending bind
nothing, so an ending with no binding before it renames a status. A
`return` in a function is held the same way: `return "$EXIT_USAGE"`,
`return "$?"` or a name so held. These are
findings at their file and line: `exit 3`, `exit "3"`, `exit $?`, a bare
`exit`, `exit $((...))`, a member the helper does not set,
`exit_passthrough` handed a number or a member, which is the script's own
status, and `exit_passthrough` or `return` handed anything else, which
renames a status: a name never assigned, a positional such as `"$1"`, or
`$((...))`. A `return` of a number, `0` included, and a bare `return` are
findings too. Any other mention of a name an ending hands on is a finding
at its own line, because the gate cannot show it leaves the status alone. A
mention is a word that names the variable, not any text that holds the
name. Every word of a command that can name a variable it writes or tests
is one: `read`, `mapfile`, `readarray`, `unset`, `let`, `getopts`, `wait`,
`eval`, `for`, `select`, `coproc`, `[[`, `trap`, `function`, `local` and its
kin (a nameref included), `printf -v`, a command named by an expansion and a
function the script defines. So is a command name that is no path, the name
part of an assignment (`status=1`, `status+=1`, `status[0]=1`), anything
inside `${...}` (`${status:=1}`, `${#status}`, `${!status}`), `$((...))`,
`(( ))` or `$[...]`, a `{status}>` redirection, and the whole of an unquoted
here-document body that holds a substitution or an expansion other than
`${name}`. An argument of any other command, a redirection target, a `case`
word, an assigned value and the rest of an unquoted here-document body are
no mention, so `ls a.status`, `cmd --status`, `git status`, `echo status`
and `x=status` pass. Text the reader places in no word is a mention, so
what it cannot classify fails.
These held-status findings warn and never fail, in the template and in
every generated project, with a baseline or none: the test hands them to
`scripts/expiring_tier.py` as the check `exit-held-status`, which
`scripts/expiring_tier_data.py` `WARN_ONLY` lists, and pytest prints them in
its warnings summary as one `ExpiringTierWarning`. The rule still flags
ordinary scripts, such as `rc=0; cmd || rc=$?`, so it may not fail a
project's gate yet. Every other finding of the shell rule stays under
`exit-helper` and is red as before, `return 1` in a helper function among
them.
A command name with no expansion has its quotes and backslashes removed
and a `$'...'` decoded as bash decodes it, so `"exit"`, `\exit`,
`$'exit'`, `$'\x65xit'`, `command exit` and `builtin exit` are `exit`;
`command -v exit` only describes it. A command named by an expansion
(`x=exit; $x 3`, `"$cmd" 3`, `"$@"`, a backquote) and an `eval` are each a
finding that says the gate cannot judge them, where the command could end
the script: anywhere but inside `$(...)`, backquotes, a process
substitution or `( ... )`, or before a `|` or `|&` that pipes it on or a `&`
that runs it in the background. No other operator excuses one: `&&`, `||`,
`;`, `;&` and `;;&` leave it in the main shell, and `&>`, `&>>`, `>&` and
`<&` are redirections, so `eval "exit 3" &>/dev/null` is a finding. A `$'...'` is
read to its closing quote, so `echo $'it\'s'` reads. An ending in a subshell, `$(...)` or backquotes is judged
the same, inside double quotes too (`x="$(exit 3)"`), and so is one in a
process substitution `<(...)` or `>(...)`, which is a word, so
`diff <(sort a) <(sort b)` and `done < <(ls)` read; a redirection with no
target, as `echo x >` at a line's end, is a file the gate cannot read to
its end. An ending in a comment, a single-quoted word, the rest of a
double-quoted word or a here-document body is not a command. Neither is a `case` subject or pattern, quoted or not, so
`case "$1" in exit|quit)` and `return)` end nothing, inside `$(...)` too;
a command in a clause body is judged, and a `case` with no `in` or no
`esac` is a file the gate cannot read to its end. The elements of an array
assignment are no command either, so `a=(exit)` ends nothing, while a
`$(...)` inside one is judged. An append is an assignment as `name=` is, so
`args+=("$a")` and `PATH+=":$HOME/bin"` name no command. A function defined as `function f { ... }`
is read as `f() { ... }` is, so an ending in its body is judged. A `${...}` closes at its first unquoted `}`, so
`${y:-"}"}`, `${y:-'{'}` and `echo "$(printf '"')"` read as the shell reads
them, and a `$(...)` inside a `${...}` is judged too. Inside a
double-quoted `${...}` a `'` is literal, as POSIX and `bash --posix` read
it; plain bash reads `"${y:-'}'}"` differently. A `$((...))` is matched by
its parentheses alone. `$(...)`, `${...}`, double quotes and backquotes may
nest 100 levels deep (`_SH_MAX_DEPTH` in the test, sized to stay far under
Python's recursion limit); a file nested deeper is one finding at the line
the nesting opens on. An `exit "$EXIT_<NAME>"`, `exit_fail`, `exit_passthrough` or
`return "$EXIT_<NAME>"` on a line before the one that sources the helper is
a finding, because the helper's names are unset there; a function defined
above that line and called below it is one too, so source the helper first.
A `trap` in the main shell that names `EXIT` or `0` is a finding unless its
action starts with `exit_line "$?"`, because the helper prints the script's last
line from that trap; one in a subshell is not.
A script that sources the helper and never ends through it is a finding,
and so is a file the gate cannot read to its end. A line that ends with a
carriage return, as every line of a CRLF file does, is the file's one
finding, at the first such line: it names the carriage return, says where
it sits and says to save the file with LF line endings. Only a carriage
return that ends a word is claimed as part of it; in the `#!` line it is
part of the interpreter's name, and inside a comment, a quoted string or a
here-document body the finding says so, while in a file the gate cannot
read to its end it claims no place. A here-document that must carry CRLF
stays LF in the file and gets its carriage returns as it is written, as
`awk '{ printf "%s\r\n", $0 }' <<'EOF'` does; the finding names that way. With no shell script at all the gate fails unless
config/project.json `shell.no_scripts` gives the reason or
`shell.enabled` is false. Every other finding holds whatever
`shell.enabled` says. It cannot see
`set -e`, what a `trap` runs, `exec`, `kill`, an `sh -c` string, a pathname
or brace expansion in a command name (`ex?t 3`), or a script that falls off
its end after some other ending. It reads a held name only where it is
spelled whole, so a name spelled in pieces (`r""c`, `r\c`, `$'r\x63'`) is no
mention, and `printf -v r""c 0` or `read -r r\c` sets `rc` unseen. It orders a
binding and an ending by their place in the text, not by when they run, so
a binding in a function body holds an ending below it whether or not the
function runs first. It reads a compound command piped on, as in
`{ rc=$?; } | cat`, as the main shell. It does not follow a status through
control flow, so two shapes that end wrongly pass and two right ones are
flagged. `true || rc=$?; exit_passthrough "$rc"` passes and exits 2 when the
tool succeeds, because `rc` is never set. `rc=0; cmd || rc=$?` and
`if cmd; then rc=0; else rc=$?; fi` are flagged, because `rc=0` is a use of
the held name other than `rc=$?`; as a warning, they never fail the gate.
`if ! cmd; then exit_passthrough "$?"` passes and exits 0, because `$?`
after `!` is the negated status.

The table below is written by hand and says when each script returns each
code. In the template checkout, `tests/integration/test_exit_gate.py`
compares its Script column in both directions with non-test Python files
that define an entry block. Missing,
stale and duplicate script rows fail. That completeness check skips in a
generated project, where copier may omit template scripts and the project
may add its own. The test does not compare the When column with the code.

| Script | When |
|--------|------|
| `api/grpc/server.py` | 0: the server stops normally. 2: config/project.json holds a merge-conflict hunk. 14: a server setting is refused before it listens |
| `api/rest_fastapi/export_openapi.py` | 0: the committed `openapi.json` matches the app, or FastAPI is absent. 1: it is stale or unreadable. 14: config/project.json holds a value the app refuses |
| `api/rest_fastapi/serve.py` | 0: uvicorn returns after serving. 1: uvicorn is installed but its import fails. 2: the server limits hold a merge-conflict hunk. 11: uvicorn is absent. 14: the limits or project identity are refused before serving |
| `demo/aad_reference_agent/app.py` | 0: uvicorn returns after serving the reference agent. Argument refusals are argparse's exit 2; this example defines no other exit-helper verdict |
| `demo/run_demo.py` | 0: the public API example returns and is printed. This example defines no refusal or wrapped-tool status |
| `mcp/action_server.py` | 0: the stdio server ends normally or on its owned stop signal. 2: a consumed manifest setting holds a merge-conflict hunk. 14: a server or tool limit is refused before serving |
| `mcp/qa_server.py` | 0: the stdio server ends normally or on its owned stop signal. 2: a consumed manifest setting holds a merge-conflict hunk. 14: a server limit, model setting or call cap is refused before serving |
| `scripts/accountability_report.py` | 0: the ownership report is printed, even with ownership gaps, or the corpus is absent. 2: an existing corpus is unreadable or has no usable nodes list |
| `scripts/agent_surface/generate_aad_schema.py` | 0: the committed schema matches the model, or pydantic is absent. 1: it is stale or unreadable. 2: the output escapes its authorized root |
| `scripts/apply_refactor.py` | 0: planning, journal recovery or discard, or the edit and gate succeed. 1: the gate fails, journal recovery is refused, or restoration fails. 2: the root, confirmation, timeout or edit spec is refused, or the edit policy holds a merge-conflict hunk. 14: the edit policy cannot be used |
| `scripts/assemble_fragments.py` | 0: outputs are assembled, or every output is current under --check. 1: --check finds stale output. 2: the root, fragment input or assembly is refused, or configuration holds a merge-conflict hunk. 14: fragment configuration cannot be used |
| `scripts/audit_dependencies.py` | 0: every audit finding is below the failure threshold or validly accepted. 1: the audits or acceptance rows have failures. 2: arguments or report inputs are refused, or audit settings hold a merge-conflict hunk. 11: an audit backend is absent. 14: audit configuration is refused |
| `scripts/audit_project.py` | 0: the audit reports no owed error. 1: the project owes repairs after update. 2: dependencies, date, destination or audit inputs are refused, or the manifest holds a merge-conflict hunk. 13: no file was seen, or distinct conflict-resolution trees exceed `audit.max_judged_trees`; the cap partial report names the hunk count, cap and key, with no post-update verdict. 14: another manifest refusal prevents the audit |
| `scripts/canary.py` | 0: every selected project and update path passes. 1: a project fails, copier questions or git cannot be read, or the template snapshot fails. 2: an unknown set, an update without a prior release, or a manifest merge-conflict hunk is refused. 13: no answer set is selected. 14: settings, answer keys, run date or confined scratch paths are refused |
| `scripts/cdmon_sync.py` | 0: `config/cdmon/cdmon.yaml` is absent (the example is not opt-in), with one stderr line saying the drift check did not run, why and how to enable it. 2: config is unreadable or a dangling link. 11: config is present but cdmon is absent. Tool failure reports failure and keeps its non-zero status; refusals never say skipping. Otherwise cdmon's own code passes through |
| `scripts/changed_tests.py` | 0: --help is printed. Otherwise pytest's own status passes through when it returns. 2: cacheprovider is disabled or the manifest holds a merge-conflict hunk. 14: the configured cache path cannot be used |
| `scripts/fast_tests.py` | 0: --help is printed. Otherwise pytest's own status passes through, including refusal of an uncollected ship module or an empty complement. 2: the manifest holds a merge-conflict hunk. 14: tests.ship_set cannot be read, is empty, or names a missing file; use make test in a generated project without a ship set |
| `scripts/check_generic.py` | 0: advisory scanning completes, findings included, or advisory scanning is disabled. 2: a consumed configuration holds a merge-conflict hunk. 14: configuration is refused before scanning |
| `scripts/check_practices.py` | 0: advisory scanning completes, findings included, or advisory scanning is disabled. 2: a consumed configuration holds a merge-conflict hunk. 14: configuration is refused before scanning |
| `scripts/check_python_version.py` | 0: the interpreter meets `requires-python`. 1: it does not, and the message names the floor |
| `scripts/check_structure.py` | 0: no error. 1: at least one error, each printed. 2: a bad `--root`, or config/project.json holds a merge-conflict hunk. 14: config/project.json exists but the loader refuses it for any other cause, named on one stderr line; an absent manifest is a finding, not a refusal |
| `scripts/check_toolchain.py` | 0: the requested versions are printed or Node meets the configured major. 1: Node cannot run, reports an unreadable version or has the wrong major. 2: arguments are refused or settings hold a merge-conflict hunk. 14: toolchain settings are refused |
| `scripts/check_venv.py` | 0: every requirement of `pyproject.toml`'s core dependencies, of config/project.json `venv.extras` and of the extra each enabled transport names in `transports.extras` is installed at a version its specifier allows. 1: one is absent, outside its specifier or has an unparsable version, or `packaging` or a TOML reader (`tomllib`, or `tomli` before Python 3.11) is not importable; the message names each package and the `pip install -e ".[<extras>]"` command. 2: `pyproject.toml` cannot be read or has no `[project]` name. 13 (`NOTHING_JUDGED`): the core and the extras hold no requirement for this interpreter. 14 (`CONFIG`): a `venv` or `transports` value is wrong, or names an extra `pyproject.toml` does not declare, or `pyproject.toml` holds a requirement `packaging` cannot parse or an extra naming the project asks for an extra it does not declare; extra names compare case- and separator-blind (PEP 685) |
| `scripts/child_env_copy.py` | 0: the packaged copy is current, is written, or no copy is declared. 1: --check finds a stale copy. 2: a write path is a link, the directory holds foreign entries, writing fails, or the manifest holds a merge-conflict hunk. 14: the manifest or copy declaration is refused |
| `scripts/child_exec.py` | A successful exec replaces this process, so the shell interpreter's status is the process status. 2: no program, an unreadable script, an interpreter that cannot start, or a manifest merge-conflict hunk. 14: the allowlisted environment cannot be built |
| `scripts/commit_subject.py` | 0: the message subject meets policy or checking is disabled. 1: the subject violates policy. 2: arguments or the message file are refused, or policy holds a merge-conflict hunk. 14: commit-subject policy cannot be read |
| `scripts/config_get.py` | 0: the declared value is printed. 2: the key is unknown or secret, the argument count is wrong, or configuration holds a merge-conflict hunk. 14: the declared value cannot be read |
| `scripts/doc_review.py` | 0: the review finishes or its model is unavailable. 1: a tool report is unreadable, the model-call cap is reached, or a child exceeds its time or output limit. 2: the checkout, approval, resume, rules or spend request is refused, or consumed settings hold a merge-conflict hunk. 14: consumed model, runtime or call-cap settings are refused |
| `scripts/doctor.py` | 0: no item is a problem, warnings included, or --help is printed. 1: at least one item is a problem, each printed with its fix. 2: the project settings hold a merge-conflict hunk. 14: another settings value is refused |
| `scripts/exit_code_table.py` | 0: the exit-code table between the markers is current; with `--shell`, `scripts/exit_codes.sh` is current. 1: it is stale, and each differing row is one stderr line; with `--shell`, the helper is stale or absent. 2: it could not build the table: a missing or repeated marker, a guide reached through a symlink, or a script whose returns it cannot read; with `--shell`, a helper reached through a symlink or an enum without `OK` or `USAGE`. 14: config/project.json or its `doc_drift` block cannot be used, each key at fault named on its own stderr line first |
| `scripts/gate_evidence.py` | 0: every goal passed and the record is green. 1: the evidence record could not be published. 2: refused before any goal ran: a malformed `--gate` or goal, zero goals, an evidence schema file that cannot be read, a record or report path that resolves through a symlink or that git does not ignore, a git command that ran and failed, or a date in the `evidence.run_date.env` variable that is not a date, is later than the clock or is older than `evidence.run_date.max_age_days` allows. 10: every goal passed but the record is red: zero tests, a failed or errored test in the junit report of a goal that exited 0, no junit report, the tree changed during the run, the checks could not run, or the writer crashed after publishing a red placeholder. 130: interrupted, and the red placeholder record stays. 14: refused before any goal ran because a config/project.json `evidence` value, `evidence.run_date` included, is missing or wrong, each key at fault named on its own stderr line first. Otherwise the status make exited with for the first failing goal passes through, which is 2 for a failed recipe whatever the recipe's own code |
| `scripts/hooks/on_stop_doc_review.py` | 0: the review finishes, its model is unavailable, or a proposal reports refused rules or an unreadable tool report without executing. 1: the model-call cap or a child limit is reached, or an executing review has an unreadable tool report. 2: approval, resume or spend is refused, executing rules are refused, or an executing review reads a merge-conflict hunk. 14: another consumed-setting refusal, including a proposal's hunk, or an unreadable call-cap setting; a call-cap hunk is 2 |
| `scripts/hooks/on_stop_triage.py` | 0: triage finishes or its model is unavailable. 1: the model-call cap is reached. 2: spend is refused, or execution reads a merge-conflict hunk. 14: another consumed-setting refusal, including a proposal's hunk, or an unreadable call-cap setting; a call-cap hunk is 2 |
| `scripts/install_scanner.py` | 0: the pinned scanner is installed and recorded, or already was. 1: the fetched archive is not the pinned one: a sha256 that differs, a reply over `secrets.scanner.download_max_bytes`, an archive that cannot be read as a `.tar.gz` (a cut gzip stream included) or that lacks exactly one regular member named `secrets.scanner.name`; nothing is installed. 2: any argument, or a local file it cannot read or write (the install root, the kept archive, the program, the record or the scratch directory), named; never reported as a network fault. 11 (`BACKEND_ABSENT`): the archive could not be fetched from `secrets.scanner.release_url`. 14 (`CONFIG`): a bad `secrets.scanner` block (a `rev` or `name` that is not one path part included), a name other than the scanner `scripts/scan_secrets.py` adapts, no archive pinned for this platform, an install root or program path that resolves inside the checkout, a program or archive escaping the install root, a record escaping the project, or a record file git would track, each before any fetch or mutation |
| `scripts/install_sources.py` | 0: the requested install-source value is printed, or null leaves the tool's own setting. 2: arguments are refused or configuration holds a merge-conflict hunk. 14: the source URL setting is refused |
| `scripts/jobs/build_corpus.py` | 0: the corpus is built and written. 1: two nodes share an id. 2: the root or output path is refused, or consumed configuration holds a merge-conflict hunk. 14: consumed configuration cannot be read |
| `scripts/jobs/build_llms_txt.py` | 0: the agent text is written, or the showcase domain is absent. 1: the domain is present but fails to import. 2: the root or output path is refused, or visibility settings hold a merge-conflict hunk. 14: visibility settings or the corpus cannot be judged |
| `scripts/jobs/check_corpus.py` | 0: the corpus is well-formed and its build is reproducible. 1: it is not, and each error is printed |
| `scripts/jobs/declare_no_app.py` | 0: the migration succeeds or no migration is needed. 1: an edit is needed but the manifest cannot be written, or a runner target name holds a make expansion and has to be declared by hand, or the smoke test that names the marker cannot be parsed. 2: the root, git history or confined manifest path is refused, or the manifest holds a merge-conflict hunk. 14: another manifest refusal prevents migration |
| `scripts/jobs/export_showcase_static.py` | 0: static data is written, the showcase domain is absent, or no frontend is declared. 1: the domain is present but fails to import. 2: the root or explicit output is refused, or consumed configuration holds a merge-conflict hunk. 14: manifest settings, a configured output path or the corpus cannot be judged |
| `scripts/jobs/finish_update.py` | 0: the remaining migrations finish, or --dry-run prints their commands. 2: update inputs or a migration are refused, or the manifest holds a merge-conflict hunk. 14: another manifest refusal prevents finishing |
| `scripts/jobs/keep_edited_retired.py` | 0: every judged file is kept, retired, carried or pruned as required. 2: inputs are refused, a restore, carry or prune fails, or a consumed manifest holds a merge-conflict hunk. 14: another manifest refusal prevents judging |
| `scripts/jobs/link_corpus.py` | 0: link edges are written or no corpus exists. 2: the corpus output escapes its authorized root |
| `scripts/jobs/rebuild_index.py` | 0: the index is written. 2: the root or output path is refused, or consumed configuration holds a merge-conflict hunk. 14: consumed configuration is refused before indexing |
| `scripts/jobs/record_shipped_targets.py` | 0: `config/shipped-targets.json` holds what the template ships. 1: a file of the template cannot be read, or the record cannot be written. 2: `--template` is missing, or a file the job imports holds a merge conflict. |
| `scripts/jobs/resolve_stamp_conflicts.py` | 0: stamp-only conflicts are resolved and other conflicts are left for a person. 2: the root or conflict input is refused, a resolution cannot be written, or a consumed manifest holds a merge-conflict hunk. 14: another manifest refusal prevents resolution |
| `scripts/jobs/restamp_docs.py` | 0: no restamp is needed, or every needed restamp is written. 1: --check finds stale or unreadable stamps, or a document cannot be restamped. 2: the root, date, repository or other input is refused, or a consumed manifest holds a merge-conflict hunk. 14: another manifest refusal prevents restamping |
| `scripts/jobs/review_docs.py` | 0: freshness holds, or no git repository is present. 1: a governed document changed without its updated stamp. 2: the root, date or git read is refused, or consumed configuration holds a merge-conflict hunk. 14: another manifest or change-opener setting refusal prevents review |
| `scripts/jobs/stamp_docs.py` | 0: every governed document has its format stamp, or missing stamps are written. 1: no governed document is found, --check finds missing stamps, a document is unreadable, or a write fails. 2: the root, playbook lock or an escaping document is refused, or a consumed manifest holds a merge-conflict hunk. 14: another manifest refusal prevents stamping |
| `scripts/launch.py` | the launched command's own status passes through when it ran, here or on the farm. 2: refused before anything ran: a state path reached through a symlink or one git would list, a git that failed, no command or one that is not installed here, an environment holding a credential name `launcher.credentials` does not list for the key, an unwritable run record before the start, or a farm that refused the submission. 11: the farm's submit command is not installed. 12 (`NO_CAPACITY`): the farm did not start the command within `launcher.farm.wait_seconds` and this host was not spare, so nothing ran. 130: interrupted while the command ran, recorded as `interrupted` with whole seconds. Ctrl-C, negative child returncodes, timeout status 124 and shell signal statuses 128 or above preserve the prior record only when its measured duration is over `launcher.long_after_seconds` and longer than the partial run; otherwise they record their own outcome and whole seconds. Startup preserves only a duration over the threshold, so a killed launcher leaves that long measurement or an `incomplete` entry without a duration. 14 (`CONFIG`): a present malformed `launcher` block, including either farm status equal to any `ExitCode` member; a collision names the key, value and member |
| `scripts/long_scripts.py` | 0: at least one recorded run was judged and none is over `launcher.long_after_seconds` and unlisted. 1: a key is proposed, each one `propose:` stdout line. 13 (`NOTHING_JUDGED`): no recorded run carried a duration, so nothing was judged. 14 (`CONFIG`): a bad `launcher` block. 2: refused: a durations file reached through a symlink, one git would list, a git that failed, or a file that is unreadable, not JSON or not a JSON object |
| `scripts/make_help.py` | 0: help is rendered from the annotated targets. 2: the requested area or effect, or a makefile input, cannot be used |
| `scripts/new_test.py` | 0: help is printed or a failing mirror test is created. 1: the source or destination cannot be accessed or written. 2: SOURCE is invalid, a link escapes the source or test tree, the mirror test already exists, pytest would not collect the mirror, a collection directory cannot be listed, or a collected test has the same pytest import name; edit an existing mirror or rename the colliding test or source module before retrying |
| `scripts/preflight.py` | 0: required local installs and the journey browser are available. 2: a local install or browser cannot be checked or is absent, Node times out or cannot start, or the manifest holds a merge-conflict hunk. 14: project settings are refused |
| `scripts/project_python.py` | A successful exec replaces this process with the project interpreter, which supplies the status. 2: no script or usable work tree, git cannot identify the main checkout, no project venv exists, exec fails, or the manifest holds a merge-conflict hunk. 14: the child environment is refused |
| `scripts/query_corpus.py` | 0: the query completes, including an empty result or --list-tags. 2: the checkout, corpus or query is refused, or visibility settings hold a merge-conflict hunk. 14: other visibility-setting refusals prevent the query |
| `scripts/record_gate_baseline.py` | 0: the baseline is recorded. 1: findings grew without an update, a committed baseline is missing, or gate tests time out. 2: this is the template checkout, project answers or git are refused, or consumed configuration holds a merge-conflict hunk. 13: a required check judged nothing. 14: baseline configuration or its confined path is refused. Otherwise a nonzero gate-test status passes through |
| `scripts/refactor_practice.py` | 0: the refactor finishes or its model is unavailable. 1: a tool report is unreadable, the model-call cap is reached, or a child exceeds its time or output limit. 2: the checkout, approval, resume, walk or spend request is refused, or consumed settings hold a merge-conflict hunk. 14: consumed model, runtime or call-cap settings are refused |
| `scripts/run_app.py` | 0: the composition root returns normally or raises SystemExit with None. An integer SystemExit passes through with Python's low-eight-bit conversion. 1 (FAILED): a noninteger SystemExit. 2: the composition root is absent or invalid, or the manifest holds a merge-conflict hunk. 14: another manifest refusal prevents launch |
| `scripts/run_evals.py` | 0: every suite passed. 1: a suite failed: below `evals.threshold`, an errored case or a stale recording. 2: refused: a schema the `evals` block names that cannot be read, a malformed or empty dataset, a live run over `evals.live.max_calls`, a null or unknown `evals.live.model`, an `evals.report_dir` git does not ignore, or a git command that ran and failed. 11: the live backend is absent; the first case is `absent` and the rest `not-run`. 14: an `evals` value is missing, unknown or wrong, each key at fault named on its own stderr line first |
| `scripts/run_make_target.py` | 0: the admitted target succeeds and the tree is unchanged. 1: the gate fails, times out, changes the tree, leaks processes, leaves output held outside its session, or loses its child's status. 2: the target, timeout or gate admission is refused, or the manifest holds a merge-conflict hunk. 14: the interpreter probe, time-limit settings or manifest is refused as configuration. 130: interrupted after ending the supervised processes |
| `scripts/scan_secrets.py` | 0: a scan judged at least one file or commit and every finding is a `secrets.scanner.exclusions` entry. 1: a finding, each one `file:line rule` stdout line (a history finding with its commit after it), never the value, and nothing else. 2: not exactly one of `--staged`, `--history` or `--staged-or-history`, or a git command that ran and failed. 11 (`BACKEND_ABSENT`): for any scan, no record, a record naming another program or rev, a recorded path that is gone or a program whose digest changed; or a scanner that ran and gave no verdict: a status other than 0 and the finding status, a report that is not a JSON list of findings, no report, or a status and report that disagree. 13 (`NOTHING_JUDGED`): no repository, a history with no commit, `secrets.scanner.history_log_opts` that reach no commit, or a `--staged` scan of a stage that adds or changes no file. 14 (`CONFIG`): a bad `secrets.scanner` block, a `secrets.scanner.name` other than the one scanner the adapter adapts, the scanner's own config or ignore file in the tree, an escaping record path, or an exclusion the history scan did not use |
| `scripts/setup_machine.py` | 0: every step is done and the doctor finds no problem, or --help is printed. 1: the interpreter is too old, a step fails, or `.venv` exists and cannot be used. 2: there is no git repository or first commit, or the project settings hold a merge-conflict hunk. 14: another settings value is refused. Otherwise the doctor's own status passes through |
| `scripts/shell_gate.py` | 0: the tool succeeds, shell gates are disabled, or no work needs that tool. Otherwise the shell tool's status passes through. 2: arguments, git or file reads are refused, or shell settings hold a merge-conflict hunk. 11: a tool is absent or the test runner gives no verdict. 13: no repository, no shell files without a reason, no test files for scripts, or zero shell tests. 14: settings, adapters, exclusions or the child environment are refused |
| `scripts/standard_checks.py` | 0: package-boundary checks find no defect. 1: findings exist. 2: the root or a code root is refused. 13: files cannot be judged, no Python file exists, or no package initializer exists |
| `scripts/trace_requirements.py` | 0: every unit is `covered` or a `traceability.gaps` row, and there is no finding. 1: at least one finding, each one stderr line: an `uncovered` unit, a marker or gap id that is malformed or undefined, an unreadable or unattached marker, a redundant gap, or zero requirements with no reason. 2: it could not judge: a bad `traceability` block, a path reached through a symlink, a `matrix_path` git does not ignore, a repository git cannot read, an unreadable schema, spec or test file, a spec line that does not parse, a document under the specs root that defines a requirement without `kind: spec`, or a collection rule pytest could not give; or it could not write the matrix at `traceability.matrix_path` |
| `src/app/__main__.py` | 0: the composition example calls the public backend API and prints its result. This example defines no refusal or wrapped-tool status |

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

Three more codes come from the tools around these scripts:

- **pytest exit 5** means the run selected zero tests. `tests/selection_guard.py`
  fails such a run unless its `-m` marker is named in
  `make_targets.empty_test_selections`.
- **argparse exit 2** means a script was called with an argument it does not
  take; the usage line names the right ones.
- **make exit 2** means make itself failed: a recipe returned non-zero, or the
  target does not exist. make's error line for the failed recipe,
  `make: *** [<file>:<line>: <target>] Error <N>`, names the recipe's own code;
  under `make -k` later goals print after it. A caller therefore acts on a code
  from the first table by its number only when it runs the script itself:
  through make every failing code reaches the caller as 2. Through
  `make verify` the outer make's line says `Error 2` for a failing goal, and the
  script's own code is on the goal's own make line, printed before it
  (`tests/integration/test_exit_codes_through_make.py`).

## Configured regular expressions

Loader type refusals omit values and name the key, expected type and actual
type.
Bound refusals show only short values (at most 256 characters), hiding matches
of `child_env.credential_value_patterns` from the same loaded data as a length.
Screening checks whole text, tokens split at whitespace and punctuation, and
the text on each side of a run of equals signs.
Screening also strips leading and trailing dots, slashes and backslashes from
each candidate, and checks each path segment, each piece between its dots, and
what stands before and after each dot.
A long path segment that looks like a token is hidden too: a build folder name of
32 or more letters, digits, `_` and `-` with two of each letter case and two digits
matches the shipped `opaque-token` pattern.
Whole candidates retain token characters and padding for patterns that need them.
The 256-character cap bounds candidate construction before configured matching.
`scripts/launch.py`, the policy refusals of `scripts/child_env.py` and the key-name
refusal in `models/openai_compatible.py` screen the values they show through the same `config_loader.refusal_value`; a caller that has
no loaded policy passes `None`, which shows only the length.
Every other script shows a refused value through `shown` or `quoted`, which
hide only text holding an `@`.
Secret rows keep their existing redaction.
Child environment construction refuses values longer than 131072 characters,
including explicit replacements and declared credentials, naming the variable
and asking the caller to shorten it.
The shared credential scanner marks oversized text for hiding or refusal before
configured matching, so a model diagnostic retains its child exit status.
Child environment policy refusals use the loader's omission rule for configured
text, including key names, members and invalid labels.
A pattern label that satisfies the lower-case word-list grammar is a key-path
segment and always prints, including when its pattern cannot compile.
Other values are screened with the patterns that compile; any unusable pattern
keeps a value that cannot be judged hidden instead of exposing compiler text.
Configured patterns have no general in-process runtime guarantee because Python
`re` has no timeout: pathological expressions can still hang on length-bounded
loader diagnostics or child environment values, and changelog heading text has
no fixed length cap.

## Direct decoder refusals

keel's own limit is 100 nested objects or arrays, with a scalar at depth zero,
so the refusal is the same on every Python release (the decoder's own recursion
depth is not: 2000 nested arrays raise on 3.11 and parse on 3.14). A walk of the
decoded value, run right after `json.loads`, enforces it without recursion.
Scripts read the limit as `scripts/config_loader.py` `JSON_MAX_DEPTH`; `src/`
and agent code read it as `backend.util.JSON_MAX_DEPTH`, and a unit test holds the
two equal. The decoder's `RecursionError` is still caught beside the limit.

The backend identity reader raises `backend.shared.IdentityUnreadable` when
config/project.json is nested beyond 100 containers, is not an object,
or gives `name` a non-string value.
The showcase reader raises `config_loader.ConfigUnreadable` for excessive nesting in its
manifest, corpus or practices file.
The refusal names the file and says to repair it or rebuild the corpus.
Their existing absent-file and shallow-invalid-JSON fallbacks remain.
The REST startup entry `api/rest_fastapi/serve.py` checks the identity through
that shared reader before starting uvicorn or its reload supervisor.
It reports `IdentityUnreadable` through the exit helper at exit 14 (`CONFIG`),
naming config/project.json and its repair.
Direct imports of `api/rest_fastapi/app.py` still raise the domain exception.

The practice refactor agent raises `ConfigUnreadable` for excessive registry
nesting or a registry without a `practices` list of objects.
`scripts/refactor_practice.py` reports that error at exit 14 (`CONFIG`).
A deeply nested model reply or a nonzero corpus query raises `WalkRefused`,
which that script reports at exit 2 (`USAGE`). An unreadable query, baseline or
apply report, or a missing or mistyped consumed field, raises
`ToolReportUnreadable`, reported at exit 1 (`FAILED`). A rollback failure or
unexplained missing `applied` verdict stops with the chunk and a warning that the tree may
be unrestored; inspect the tree and retained journal before retrying.
An ordinary refusal after the startup journal check that leaves no edit in the tree carries `applied: false`;
both brains skip that chunk and log its error. The verdict
is about this run only: a second refactor that starts while the first waits for its
spec on stdin may have edits in the tree, and the next call then meets its lock or
journal. Lock or journal conflicts stop
for inspection or retry before the unrestored-warning check. Incomplete replay
or restoration withholds the verdict, including an error with a retained journal.
The refusal names the input or tool and gives the repair or retry command.

`scripts/tool_reports.py` checks decoded tool reports with the shared walk and
raises `ToolReportUnreadable` past the limit.
`scripts/bounded_match.py` checks decoded regex-child output in the parent and
raises its existing JSON-parse refusal past the limit.
`scripts/apply_refactor.py` checks decoded journal evidence and raises
`JournalConflict` past the limit before validating recovery targets.
`scripts/query_corpus.py` checks the decoded corpus and reports its existing
nesting refusal at exit 2 (`USAGE`).
The doc reviewer checks its decoded visibility corpus and model edit replies
through `backend.util.check_json_depth`.
Excessive corpus nesting withholds every finding as an unreadable corpus;
excessive model-reply nesting declines the chunk with `None`, as unparseable JSON does.
Both paths also catch decoder `RecursionError`.

The same `config_loader.check_json_depth` walk checks decoded JSON in these readers:

| Reader | Input | Existing malformed-JSON refusal used past `JSON_MAX_DEPTH` |
|---|---|---|
| `models/openai_compatible.py` | HTTP response | Sanitized response error naming the endpoint and `RecursionError` |
| `mcp/protocol.py` | Protocol input | JSON-RPC -32700, null id; the loop keeps serving |
| `scripts/trace_requirements.py` | Matrix schema | `TraceError`, reported at exit 2 (`USAGE`) |
| `scripts/scan_secrets.py` | Scanner record and findings report | Unreadable record or report, exit 11 (`BACKEND_ABSENT`) |
| `scripts/long_scripts.py` | Durations | Unreadable durations, exit 2 (`USAGE`) |
| `scripts/launch.py` | Own-hosts and durations | Shared host or unreadable durations (`None`) |
| `scripts/audit_dependencies.py` | Package manifest and saved or live report | Exit 2 (`USAGE`) for manifests and saved reports; exit 11 (`BACKEND_ABSENT`) for live reports |
| `scripts/accountability_report.py` | Corpus | Not-JSON refusal, exit 2 (`USAGE`) |
| `scripts/apply_refactor.py` | Edit spec | `RefactorError` at spec loading, exit 2 (`USAGE`); recursion from other phases is not reclassified as a spec fault |
| `scripts/jobs/check_corpus.py` | Corpus | Unreadable-corpus reason |
| `agents/index_enforcer/_brain.py` | Corpus at report and commit | `ToolReportUnreadable` before any corpus write; the on-disk bytes and resumable snapshot are kept |
| `scripts/preflight.py` | Browser runner package metadata | Unreadable version in the existing probe refusal, exit 2 (`USAGE`) |
| `scripts/run_make_target.py` | Interpreter probe reply | `ValueError` for no readable version and executable; interpreter refusal at exit 14 (`CONFIG`) |

These readers also catch decoder `RecursionError` in the same refusal path.
`record_gate_baseline.py`, `jobs/link_corpus.py` and `jobs/export_showcase_static.py`
have no existing malformed-JSON refusal path and do not yet apply this rule.

`scripts/jobs/declare_no_app.py` refuses a manifest edit it cannot decode,
including excessive nesting and an app-object text match that is not JSON,
through its existing `SettleError` at exit 1 (`FAILED`).
A committed manifest nested beyond 100 containers raises `GitError`,
which the job reports at exit 2 (`USAGE`).
`scripts/audit_project.py` reports excessive YAML or JSON nesting through its
existing `AuditError` or destination refusal at exit 2 (`USAGE`).
Its worktree and git readers raise `AuditError` for non-UTF-8 template text,
including copier.yml and config templates, naming the file and the encoding
repair without printing its contents.
Its default-cast refusal names the copier question and says to repair its
type, value or nesting without printing the decoded value.

## Lines the config loader writes

A script that reads its config through `scripts/config_loader.py` writes two
kinds of line to stderr about the keys it reads.
`tests/integration/test_config_default_lines_docs.py` fails this section when a
line quoted here is not one the loader writes.

- **`[using default]`** means a key that has a declared default is absent, and
  the run goes on with that default. The loader writes the line once per process
  in this shape:
  `[using default] <key> = <value>  (not set; to change it, set <key> in <config file>)`.
  A `config/project.json` with no `practices.profiles` block makes `make advise`
  write
  `[using default] practices.profiles = {}  (not set; to change it, set practices.profiles in config/project.json)`.
  For a key only a variable sets, `<config file>` reads `the environment`, and a
  secret's value is shown as `<hidden>`. The line does not change the exit code.
  If the default is what you want, do nothing. To silence the line, set the key
  in the file it names, to the default or to another value. Each defaulted key's
  row in [settings.md](../reference/settings.md) quotes its line.
- **`[not set]`** means a key that has no default is absent, and the script
  stops with exit 14 (`CONFIG`) in this shape:
  `[not set] <key>  (required, no default; set <key> in <config file>)`.
  A `config/project.json` with no `evidence.dir` makes the gate's driver write
  `[not set] evidence.dir  (required, no default; set evidence.dir in config/project.json)`
  before any goal runs. Add each key a line names; settings.md gives its type
  and shipped value.

`read` refuses a file nested beyond `JSON_MAX_DEPTH` (100 containers) as
`ConfigUnreadable`, naming the file without the configured value or the
RecursionError's text. `resolve` refuses an accepted configured value nested
past that depth, or whose copy raises RecursionError, as `WrongValue`, naming
the source and key before the entry point exits CONFIG. A default's copy remains
unguarded by the `WrongValue` path because the default is code, so a default
nested too deeply still raises RecursionError. The limit is one named constant,
not an interpreter's recursion budget.

`shown` and `quoted` return `<hidden: nested too deep to show>` for a value
nested past `JSON_MAX_DEPTH`, or when canonical JSON or Python's `repr`,
respectively, raises RecursionError. `quoted` puts
single quotes around that marker for a string. The iterative `@` check runs
first, so a value holding an `@` still shows `<hidden: it holds an @>`.
Refused and repeated members are deduplicated by canonical JSON when it
renders, and by object identity otherwise, never by hidden text or deep equality.
Distinct deep members therefore each appear once, even with the same marker.

A value of the wrong type produces a third line,
`<config file>: <key> is <JSON type>; accepted: <what it accepts>`,
and stops the script with exit 14. A value-bound refusal may add a short
`<value>` after the type, subject to the credential-pattern omission rule in
Configured regular expressions above; a list, object or secret omits that slot.
Where a string value is shown, one that holds an `@` anywhere, such as
`https://user:token@mirror.example/simple`, shows as
`<hidden: it holds an @>` in place of `<value>` under any key, because the
part before the `@` may be a credential and a malformed URL such as
`https:/user:token@host` hides where it ends. A value such as `a@b.com` is
hidden too; that is the cost of not parsing the value to decide. A value-bound
list refusal ends `; refused members:` or `; repeated members:` and a value-bound object refusal
`; refused entries:`, naming what the key refuses, and a member or entry name
that holds an `@` is hidden the same way. A member that is a list or an object
is hidden when any string inside it holds an `@`, at any depth and in a key
name too, while the harmless members beside it still show. A key written twice
in one object, and an adapter name under `launcher.farm.adapters` that a
refusal names, are hidden the same way. The refusals `scripts/child_env.py`
raises about its policy, including the `child_env` block,
`make_targets.unattended_vars` and `gate_vars`, and the `models` adapters,
also apply the length and credential-pattern rule through `refusal_value`.
The `make_targets` policy refusal check W gives and
`scripts/run_make_target.py` passes on, hide a value, member or key name that
holds an `@` by the same rule (`scripts/config_loader.py` `shown`), and show
every other renderable value and member as JSON and every other segment of a dotted key
path as written, so a name reads `"GIT_DIR"`, a key written twice reads
`the key "<name>" appears twice`, and an adapter's credential list reads
`models.credential_env.<adapter>`. A finding checks A to Z of
`scripts/check_structure.py` build from config/project.json or
config/practices.json, an error or a warning, hides a value, member, key name
or path segment that holds an `@` by the same rule, and a harmless member
beside it still shows. Only the configured text is hidden, so the tree's own
text beside it shows as written: a check Y finding reads
`<hidden: it holds an @>/0001-<slug>.md` for an ADR under a number space whose
directory holds an `@`, and `docs/adr/0001-move-to-git@host.md` for one whose
own name does. A check Z finding shows a campaign or slice id whose
`work_naming` template holds an `@` as `<hidden: it holds an @> <n>=3 <m>=2`,
the template hidden and the plan doc's numbers shown
(`tests/unit/scripts/test_check_structure_leak.py`).
The refusals `scripts/launch.py` builds from the `launcher` block, and the
state paths and credential names it refuses a launch over, hide a value, member,
key name or path segment that holds an `@`, matches a credential pattern or is
longer than 256 characters, a list member by member
(`scripts/config_loader.py` `refusal_value`), so
`inside_env is ['SLURM_JOB_ID', <hidden: it holds an @>]` still names the
harmless member (`tests/unit/scripts/test_config_text_leaks.py`). When git
fails over a state path, git's message shows with that path screened. Hiding is
the only change to such a refusal, and to a check finding built the same way: a
value that is not hidden prints as Python's `repr` prints it, so a value holding
a newline reads `'a\nb'` on one line and an escape character never reaches the
terminal (`tests/unit/scripts/test_config_loader.py`). The same hiding holds
for the evals config's refusals (an unknown key's name, a schema path and the error text
that quotes it), the live run's refusal of `evals.live.model`, and every refusal
`scripts/run_evals.py` builds from `evals.report_dir`, a line of paths item by
item (`joined`), and every line `scripts/exit_code_table.py` writes that names
`doc_drift.limits_guide` or `doc_drift.gate_target`, and every refusal and red
record line `scripts/gate_evidence.py` builds from `evidence.dir` or
`evidence.schema`, and the messages `scripts/shell_gate.py`,
`scripts/scan_secrets.py` and `scripts/install_scanner.py` build from the
`shell` and `secrets.scanner` blocks, while a file the tree holds is named as
written, a run-date value `scripts/run_date.py` refuses, and the credential
variable names `models/openai_compatible.py` refuses an `api_key_env` over, a
scratch root `tests/isolation_guard.py` refuses or passes over, and an extra
`scripts/check_venv.py` finds undeclared. So do a protected-path rule key or reason
`scripts/apply_refactor.py` refuses an edit over, an answer-set name, answer key or scratch root
`scripts/canary.py` refuses, the baseline path `scripts/expiring_tier.py` refuses, and a variable name
a `child_env.prefixes` entry admits from the environment in `scripts/child_env.py`'s credential
refusal; a configured name, prefix, label, scheme, host or answer-set name that ends in a newline is
refused, not read as the text before it. The loader names a file it cannot
read the same way, so a configured path holding an `@` is hidden in each line
it writes, and none of these refusals chains an error whose message holds the
text it hides: a traceback of one that escapes, as from a gate test, hides it
too (`tests/unit/scripts/test_config_loader.py`,
`tests/unit/scripts/test_config_text_leaks.py`). A value read from an environment variable is blamed on
it instead: `the environment: <variable> is <JSON type>; accepted: <what it accepts>`,
with a value-bound refusal's optional value subject to the same omission rules.
The loader writes every `[not set]` and wrong-value line before it stops,
so one run names every key at fault. A script that config/project.json
`config_reads.allowed` still lists reads its config directly: it writes its own
message and stops with exit 2 until it is moved onto the loader.

## A credential was committed

A finding from the keyed gate or the scanner means a credential is in a file
git would commit, or in a commit already made. Deleting the line does not undo
it: history keeps the value, and a pushed commit has been fetched by every
clone and by CI. Work in this order.

1. **Rotate it first.** Revoke the credential at its provider and issue a new
   one, before anything else. Once it was pushed, treat it as read by someone
   else; the steps below stop it spreading, not the exposure that happened.
2. **Remove it from the tree.** Delete the value and set the new one where the
   keyed gate expects it: the environment, or a git-ignored file such as
   `.env`, which you load yourself. Leave an empty placeholder (`ANTHROPIC_API_KEY=`) in
   `.env.example`; the empty value is the only one the keyed gate accepts.
3. **Purge history when it was pushed.** Rewrite every branch and tag that
   holds the commit with a history-rewriting tool, force-push, and ask each
   holder of a clone to re-clone. This is irreversible and visible to everyone
   with access, so it needs the repository owner's say. A commit not yet
   pushed needs only `git commit --amend` or a rebase, then
   `make secret-scan` to confirm that no branch reaches it.
4. **Confirm.** `make secret-scan` is green and the keyed gate passes.

A `secrets.scanner.exclusions` entry is never the fix for a real credential:
it hides a finding and leaves the value where it was. It is for a fake value
kept on purpose, such as a test fixture, with its reason.

## Browser registry probe limits

Browser registry probes in `scripts/preflight.py` read their limits from
config/project.json `layers.frontend.browser_probe` through `scripts/config_loader.py`.
The `scripts/config_loader.py` `KEYS` row for
`layers.frontend.browser_probe.timeout_seconds` requires an integer from 1
through `threading.TIMEOUT_MAX`.
That row's default is 10 seconds.
`scripts/preflight.py` uses this key to bound the browser registry probe wait.
The `scripts/config_loader.py` `KEYS` row for
`layers.frontend.browser_probe.stderr_max_chars` requires an integer of at least 1.
That row's default is 240 characters.
`scripts/preflight.py` uses this key to bound the chosen stderr line's length.
`scripts/preflight.py` refuses wrong-typed or out-of-bound probe limits with
exit 14 (`CONFIG`).
`scripts/preflight.py` `_probe_refused` ends a cut stderr line in `...` within
the character bound.
For a bound of 1 or 2, `_probe_refused` uses that many dots.
`_probe_refused` leaves a line exactly at the bound unchanged.
See [the gate's journey source check](deterministic-checks.md#the-gates-evidence-record)
for the evidence about the browser runner's settings.

## Symptom, cause, fix

| Symptom | Cause | Fix |
|---------|-------|-----|
| pre-commit fails with a syntax error before any check runs | the bare `python3` is older than the gate supports | install a newer `python3`, or run `make check` with the project interpreter |
| `make verify` stops at once with `check_venv: the venv is older than pyproject.toml` | a requirement of the core, the `dev` extra or an enabled transport's extra is missing or below its specifier, as after a `pyproject.toml` change or in a venv made by hand | run the `pip install -e ".[...]"` command the message names, with the interpreter it names |
| `make verify` stops on a missing `pytest`, `ruff` or `mypy` | the `dev` extra is not installed, and `make check-venv` was skipped by running a goal by hand | `.venv/bin/pip install -e ".[dev]"` |
| a REST test fails with `ModuleNotFoundError: No module named 'fastapi'` instead of skipping | config/project.json `transports.enabled` lists `rest`, whose `transports.extras` entry `transport` is then owed on every machine | `.venv/bin/pip install -e ".[dev]"`, whose `dev` extra names `transport` |
| `make lint`, `make lint-sh`, `make fmt-check-sh` or `make test-sh` exits 11 with `(shell.linter) is not installed` (or `shell.formatter`, `shell.test_runner`) | the project carries a shell script and the tool config/project.json `shell` names for that role is in neither the interpreter's directory nor PATH; keel installs no shell tool | install the named tool, or set `shell.enabled` to `false` in a project that wants no shell gate |
| `make test-sh` exits 13 with `shell script(s)` and `no shell test to run` | the project carries shell scripts and no file ending in a `shell.test_suffixes` suffix (`.bats`), so a pass would judge zero tests | add a test file for the scripts, or set `shell.enabled` to `false` |
| `make lint-sh`, `make fmt-check-sh` or `make test-sh` exits 13 with `no shell script and no shell test` | `shell.enabled` is `true`, the project carries no shell file, and `shell.no_scripts` is `null`, so a pass would judge zero files | add the shell files the project has, set `shell.no_scripts` to the reason it has none, or set `shell.enabled` to `false` |
| a shell target exits 14 with `shell.no_scripts gives a reason for having no shell file` | a shell script or test now exists beside the reason, so the reason is no longer true | set `shell.no_scripts` to `null`, and the shell gates then judge the files |
| `make secret-scan` (or `make verify`'s `secret-scan` goal) exits 11 with `there is no scanner record at` | `make secrets-install` has not run on this machine, as in a fresh clone or a newly generated project | run `make secrets-install`, then run the scan again |
| `make secret-scan` exits 11 with `is gone`, `changed after it was recorded`, or a record naming another rev | the installed program was deleted or replaced, or `secrets.scanner.rev` now pins another release | run `make secrets-install`, which installs the pinned release again and records it |
| `git commit` stops at the `secret-scan` hook with exit 11 and `there is no scanner record at` | `make secrets-install` has not run in this checkout; the hook runs the recorded scanner and none found on PATH | run `make secrets-install` once, then commit again |
| `make secret-scan` exits 13 with `the repository has no commit` | the project was never committed, so there is no history to judge | `git add -A && git commit`, then run it again |
| `scripts/scan_secrets.py --staged` exits 13 with `nothing is staged` | it was run by hand with a stage that adds or changes no file; the commit hook runs `--staged-or-history`, which scans every commit then, and pre-commit skips the hook at a commit that adds or changes no file | stage the files to commit with `git add`; `make secret-scan` judges the history |
| `make secret-scan` exits 13 with `reaches no commit` | `secrets.scanner.history_log_opts` select no commit (such as `--max-count=0`, or an `--author` or `--since` that matches nothing), so the scan would judge nothing | widen the options until `git log` with them lists at least one commit |
| a scan exits 14 naming `secrets.scanner.history_log_opts` | the loader refuses an empty list or a token outside the closed read-only set, including an output option or a token holding whitespace | use only the filters and revisions listed in [deterministic-checks.md](deterministic-checks.md#15-committed-secrets-the-keyed-gate-and-the-scanner--testsintegrationtest_committed_secrets_gatepy-scriptsscan_secretspy); filter values use `--author=<value>` or `--since=<value>`, and numeric limits use `--max-count=<digits>` or `-n<digits>` |
| a scan exits 11 with `exited <n>, its own error`, `without a report` or `not a JSON list of findings` | the scanner crashed or is not the program the adapter expects, so it gave no verdict; no credential is implicated | read the scanner's stderr the scan prints above, run `make secrets-install` to install it again, then run the scan again |
| a scan exits 14 with `adapts gitleaks only` | `secrets.scanner.name` names a scanner `scripts/scan_secrets.py` has no adapter for | set it back to `gitleaks`, or write an adapter for the other scanner first |
| a scan exits 2 with `git failed` | git could not read the repository (a broken `.git`, a corrupt `HEAD`, or an option in `secrets.scanner.history_log_opts` git refuses) | fix what git's stderr in the message names, then run the scan again |
| `make secret-scan` exits 14 with `exclusions the scan did not use` | a `secrets.scanner.exclusions` entry names a file and rule no finding has, because the fixture moved or the value is gone | delete the entry, or correct its path or rule id |
| a scan exits 14 with `the scanner's own config or ignore file is in the tree` | a file `secrets.scanner.refused_files` names, such as `.gitleaksignore`, is in a file git would commit or at the root | delete it; excuse a fake value with a `secrets.scanner.exclusions` entry and its reason |
| `make secrets-install` exits 11 with `the release archive cannot be fetched` and a certificate error | a site that intercepts TLS signs with a root Python's default bundle lacks | point `SSL_CERT_FILE` at the site's CA bundle, then rerun; this is a host fact, so it is not in config |
| `make secrets-install` exits 11 with `the release archive cannot be fetched` and no certificate error | the host cannot reach `secrets.scanner.release_url`, such as behind a firewall | point `secrets.scanner.release_url` at a mirror that holds the same release files, or a `file:///` directory holding them, then rerun; the sha256 check does not change |
| `pip install`, `make fe-install` or `make fe-browsers` cannot reach the public index, registry or browser host | the host reaches only a company mirror | set the matching config/project.json `install_sources` key (`python_index`, `npm_registry` or `browser_download_host`) to the mirror's https URL, then rerun; a mirror's credential goes in the tool's own `pip.conf` or `.npmrc`, never in config |
| `make fe-install`, `make fe-browsers` or `make check-venv` exits 14 naming `install_sources.<key>` | the URL is not https, has no host, has an invalid port, or carries an `@`, a `?`, a `#`, a backslash, whitespace or a control character | set it to the mirror's bare https URL, or to null for the tool's own setting; a value with an `@` shows as `<hidden: it holds an @>` |
| `make secrets-install` exits 14 with `no gitleaks release archive is pinned for this platform` | `secrets.scanner.release_assets` has no entry for the running machine's `<system>-<machine>` | add one with the archive's file name and its sha256 from the vendor's checksums file for `secrets.scanner.rev`, or run on a listed platform |
| `make secrets-install` exits 1 with `the archive's sha256 is` | the file at the URL is not the pinned archive: a mirror holding another build, a truncated copy, or a wrong pin | check the pin against the vendor's checksums file; never change the pin to the digest the fetch reported without that check |
| a config-reads or exit gate test fails in a generated project with `no config/gate-baseline.json records it` | `make gate-baseline` has not run since the project was generated or updated, so the tier has no record of the project's own findings | fix the finding, or run `make gate-baseline` once after `copier update` and commit the file it writes |
| such a test fails with `does not record it` | the finding is new since the commit the baseline records, which the tier holds red at once | fix the finding; the baseline grows only after the next `copier update` moves `_commit` |
| such a test fails with `which no finding matches; delete the entry` | a finding the baseline records is gone, so the file must shrink | rerun `make gate-baseline`, or delete the named entry, and commit the file |
| such a test fails with `its grace in config/gate-baseline.json ended on` | today is on or after config/project.json `expiring_tier.expires`, so recorded findings are red | fix each finding the line names; a later date than `scripts/expiring_tier_data.py` `CEILING` is refused |
| such a test errors with `later than the ceiling` | config/project.json `expiring_tier.expires` holds a date after keel's `CEILING` | set it to the ceiling or an earlier date |
| `make gate-baseline` exits 1 with `would gain` | the gate tests found a finding the baseline lacks while `.copier-answers.yml` `_commit` still names the commit the file records | fix the finding the line names, then run it again |
| `make gate-baseline` exits 1 with `is committed but missing from the work tree` | the baseline was deleted while git's index or HEAD still holds it, and a rewrite would lift its only-shrinks rule | restore it with `git checkout -- config/gate-baseline.json`, then run it again |
| `make gate-baseline` exits 2 with `git cannot say whether` | there is no baseline file and no git repository, or git failed, so the writer cannot tell a first baseline from a deleted one and fails closed | run it in the project's git repository after at least one commit |
| `make gate-baseline` exits 13 with `judged no finding for` | a registered gate test stopped before it handed its findings to the tier, such as on a walk over zero files | run the named test, fix what stops it, then run the target again |
| a commit is green in a fresh clone and red where a vendored checkout or a build output sits under a code home | the tree is git-ignored, so the clone lacks it, and no walk was told to leave it out | declare it in `structure.excluded_trees` with its reason; check_H then names the entry if git tracks anything under it or does not ignore it. The key does not reach the type check: set `exclude` in `[tool.mypy]` for a tree under a mypy root, and add a `follow_imports = "skip"` override for its modules when your own code imports it |
| check_H names a `structure.excluded_trees` entry | its shape, reason or git state is refused: git tracks a file at or under it, git does not ignore it, its reason is blank, or the checkout is not a git work tree; the entry leaves nothing out | fix the entry or the ignore file, or untrack the tree |
| check_B names a directory you just added | it is not a taxonomy row | add its name to `structure.extra_toplevel` and give it `README.md` and `AGENTS.md` with frontmatter, plus the one-line `CLAUDE.md` pointer |
| check_W names a make target | its `##` help does not open with an effect label | open the help with `[local]`, `[tree]`, `[read]`, `[cost]` or `[write]` |
| check_W says `WRITE_GUARD does not refuse when make ignores recipe errors` | the guard's definition does not open with `$(if $(findstring i,$(firstword -$(MAKEFLAGS))),$(error ...))`, so under `make -i` the shell's `exit 1` is ignored and the `[write]` recipe runs | open the definition with that clause, as the root Makefile does |
| check_W says `.IGNORE makes make ignore recipe errors` | a makefile holds a `.IGNORE` rule, which lets every recipe it names, or every recipe, carry on past a failing line, including the guard's `exit 1` | delete the `.IGNORE` rule; put a `-` on the one line whose failure may be ignored |
| a `[write]` target stops with `refusing '<target>': make is ignoring recipe errors` | make was run with `-i`, `--ignore-errors`, `MAKEFLAGS=i` or under a bare `.IGNORE:`, so the guard could not stop the target | run the target without that flag |
| `make test-fe-unit`, `make test-fe-e2e` or `make fe-browsers` exits 2 with `<target>: npm is not on PATH` | Node.js is not installed or not on `PATH`, and a frontend app exists | install Node.js, run `make fe-install`, then run the target again |
| `make preflight`, `make test-fe-unit`, `make test-fe-e2e` or `make fe-browsers` exits 2 with `<target>: node is not on PATH` | Node.js is not installed or not on `PATH`, and a frontend app exists | install Node.js, run `make fe-install`, then run the target again |
| `make preflight`, `make test-fe-unit`, `make test-fe-e2e` or `make fe-browsers` exits 2 with `<target>: <app> install is missing or incomplete` | the app lacks `node_modules/.package-lock.json`, npm's completion marker, as after an interrupted install | run `make fe-install`, then run the target again |
| `make setup` stops with `.venv exists, cannot be used and is never overwritten` | the `.venv` was copied from another machine, was built from an interpreter older than `requires-python`, or was cut short | run the `-m venv --clear .venv` command the message names, then `make setup` |
| `make setup` stops with `the project needs a git repository and a first commit` | the project was generated and never committed; setup never commits for you | run the `git` command the message names, then `make setup` |
| `make doctor` reports `commit hooks` with `was not written by pre-commit` | another tool wrote that hook file, and `make setup` leaves it alone | run `.venv/bin/pre-commit install`, which keeps it as `<type>.legacy` and runs both |
| `make doctor` reports `node` after `make setup` | the Node on `PATH` is another major than `toolchain.node_major`; setup installs no Node | install that Node major, then run `make setup` again |
| `make preflight` exits 2 with `node did not answer within the limit (<seconds> seconds)` or with `node could not be started` and the startup exception | the `node` on `PATH` timed out or could not start | check the `node` on `PATH`, then rerun `make preflight` |
| `make preflight` exits 2 naming `scripts/preflight.py` `_BROWSER_PATH`, the installed Playwright version (or unreadable metadata), and the first stderr line starting with an error class and colon (optionally a ` [CODE]` before the colon) or `error:` in any case (else the first non-blank line), bounded by `layers.frontend.browser_probe.stderr_max_chars` (default 240), with `...` marking a cut within that bound | the browser probe exited nonzero or returned empty output, for example because Playwright moved its private registry module | update the probe in `scripts/preflight.py` or set `layers.frontend.journey.browser_executable` to an installed executable; this advice applies only to a nonzero probe exit or empty output |
| `make fe-install` stops with `node major is <found>, and config/project.json toolchain.node_major is <configured>` | the Node on `PATH` is another major than the one every lockfile was resolved under | install that Node major, or change `toolchain.node_major`, run `make fe-install` and commit the regenerated lockfiles |
| `make fe-install` stops with `node cannot be run` or `node --version printed` | Node.js is not on `PATH`, or the `node` found is not Node.js | install Node.js of the major `toolchain.node_major` names, then run the target again |
| `test_frontend_lockfile_gate` says `<app>/package-lock.json exists but git does not track it` or `has no package-lock.json` | the app's lockfile was never committed, so CI's npm resolves a tree of its own | run `npm install` in the app and commit its `package-lock.json` |
| `test_frontend_lockfile_gate` says `<app>/package.json <section> differs from its package-lock.json root entry` | the manifest was edited without reinstalling, so the lockfile records other dependencies | run `npm install` in the app and commit the lockfile with the manifest |
| `test_toolchain_gate` names a `runs-on` label, or a `node-version` or `python-version` that is not a `toolchain` step output | a workflow job uses a label `toolchain.runner_images` does not list, or spells a version instead of reading the `toolchain` step | name a listed image, or add the `toolchain` step before the setup step and read `${{ steps.toolchain.outputs.node }}` or `${{ steps.toolchain.outputs.python }}` |
| `test_toolchain_gate` says `toolchain.python <release> does not satisfy` a floor | `layers.backend.python` or `requires-python` was raised above the release CI installs | set `toolchain.python` to a release that satisfies both; in a generated project, record it as the copier answer too (`copier update --data toolchain_python=<release>`) |
| In the keel template, `make canary` ends with exit 1 and `<n> of <m> canary projects failed`, each `<set> <path> at <step>` | a project rendered from that answer set and path failed at that step; the line for it names its log, and stderr names the project it kept under the scratch root | read the log beside the kept project and the step's row in [generate-and-upgrade.md](generate-and-upgrade.md); fix keel, then rerun that project alone with `make canary CANARY_FLAGS="--set <set> --path <path>"` |
| `scripts/assemble_fragments.py` exits 2 with `text already released in version` | an entry's complete line run appears in the newest dated section, as after an interrupted release | Delete the listed entry files because their text is already released. Then rerun assembly. The refusal writes nothing. |
| `make canary` ends with exit 2 and `no previous release to update from` | no dated `## [X.Y.Z]` heading of `docs/internals/CHANGELOG.md` has a tag that is a strict ancestor of `HEAD`, as in a shallow clone with no tags | fetch the tags (`git fetch --tags`, or a checkout with full history), tag the last release, or run the fresh path alone with `CANARY_FLAGS="--path fresh"` |
| `make canary` ends with exit 2 and `no such answer set` | a `--set` name in `CANARY_FLAGS` is not a key of config/project.json `canary.answer_sets` | name a set the message lists, or add the set to `canary.answer_sets` |
| `make canary` ends with exit 13 and `there is no answer set to render` | config/project.json `canary.answer_sets` is empty | add a set to `canary.answer_sets`, then run the target again |
| `make canary` ends with exit 14 and `the canary settings are refused`, `an answer set is not a plain name mapped to an object of answers` or `the run date is refused` | a `canary` key, or `evidence.run_date`, in config/project.json is missing or wrong, or a set name is not one plain segment of letters, digits, `.`, `_` or `-` | fix the key the message names; config/project.json's `canary._comment` says what each key holds |
| `make canary` ends with exit 14 and `an answer set names a question copier.yml does not ask`, each `<set>.<key>` | a key of a config/project.json `canary.answer_sets` set is not a question copier.yml asks, as with a misspelt name; copier would ignore it and render that question's default | spell the key as copier.yml names its question, or drop it from the set |
| `make canary` ends with exit 1 and `the template's copier.yml could not be read` | PyYAML, which copier brings, is not installed for the interpreter `make` runs, or copier.yml does not parse to a mapping | install the template extra with `pip install -e '.[template]'`, or fix copier.yml as the message says |
| `make canary` ends with exit 14 and `a canary run path escapes its scratch root` or `the canary scratch outputs are refused` | a run directory, answer-set output or scratch environment file resolves outside `canary.scratch_root`, loops or has an unreadable ancestor | replace the escaping link or path with a destination inside the configured scratch root, then rerun. |
| `make canary` ends with exit 14 and `a canary run path is a link or escapes its scratch root` | the canary refuses a link at a project directory or an entry that escapes `canary.scratch_root` while preparing the render pairs | remove the link the message names and keep run entries inside `canary.scratch_root`, then rerun |
| `make canary` ends with exit 14 and `a canary output path is refused` | a render pair encounters an output entry that the canary's path confinement refuses, including a link at its unmerged-file listing | remove the link the message names and keep outputs inside `canary.scratch_root`, then rerun |
| `make canary` ends with exit 14 and `the canary's scratch root is refused` | config/project.json `canary.scratch_root`, or `KEEL_CANARY_SCRATCH` when it is set, is under the system temporary directory, or is inside the checkout and git tracks a file in it or does not ignore it | point it at a directory of the checkout that `.gitignore` names, or at local disk outside the system temporary directory |
| `make canary` ends with exit 1 and `git could not answer about the template checkout` or `the template checkout could not be snapshotted` | the canary was run outside a keel git checkout, or git failed while it cloned the checkout and committed its uncommitted files | run it from a keel git checkout whose `git status` succeeds; the message says which git step failed and quotes its last output lines |
| `scripts/launch.py` ends with exit 12 and `the farm did not start the command within launcher.farm.wait_seconds` | the farm had no free slot within the wait, and the load per cpu of the host it was called on was over `launcher.spare.max_load_per_cpu` or unknown, so nothing ran | run it again later, or raise config/project.json `launcher.farm.wait_seconds` |
| `scripts/launch.py` ends with exit 2 and `the farm refused the submission, so nothing ran` | the submit command returned the adapter's `farm_error_status`: a size the farm cannot grant, or a farm-side error; a command that itself exits that status reads the same | lower the size in config/project.json `launcher.long_scripts` or `launcher.default_size`, or run the submit command by hand to see the farm's message |
| `scripts/launch.py` ends with exit 2 naming `config/project.json launcher.credentials` | the environment would hold a credential name the launch key's `launcher.credentials` entry does not list | add the name to that key's entry, or unset it before the launch |
| check_D says `imports the private submodule <pkg>.<_sub> from outside its package` | a file outside `<pkg>/` imports `_sub` by name, which reaches inside the package as `from pkg._sub import x` does | import the name `<pkg>/__init__.py` exports, and add it to `__all__` there if it is missing |
| `test_import_layers_gate` names `<file>:<line>: layer <n> (...) imports <other> in the higher layer <m>` | a lower layer of `import_layers.order` imports from a higher one | move the shared code down to the lower layer, or pass the higher layer's behaviour in as an argument; change the order only when the layering itself is wrong |
| `test_import_layers_gate` says `no prefix in config/project.json import_layers.order holds it` | a new top-level directory or file sits in no layer | add its path prefix to the layer it belongs in, in both `config/project.json` and its `.jinja` twin |
| `test_import_layers_gate` says `import_layers.order names <prefix>, which places no Python file` | the entry is stale: its directory holds no Python file any more | delete the entry, or point it at the files it means |
| `test_assertion_quality_gate` says `<file>:<line>: <test>: no assertion` | nothing in the test, or in a helper it calls up to `test_quality.assertions.helper_depth` deep inside `test_quality.assertions.roots`, asserts | assert the observable result; if the test passes by not raising and returns nothing, add its node id to `test_quality.assertions.exempt` with the reason |
| `test_assertion_quality_gate` says `<test>: only constant assertions` or `<test>: tautology` | every assertion the test reaches is `assert True` or another truthy constant, or an `assert` compares one name or attribute chain with itself | compare the result with an expected value written in the test |
| `test_assertion_quality_gate` says `<test>: swallowed exception` | a handler in the test body only passes, continues or holds `...` | let the exception fail the test, assert it with `pytest.raises`, or move an incidental read into a named helper that returns a value for it |
| `test_assertion_quality_gate` says `<node id>: stale: config/project.json test_quality.assertions.exempt excuses a test the gate does not fail` | the excused test now asserts, or was renamed or deleted | remove the entry |
| `test_exit_gate` says `<name> is imported by <importer>, so it must raise or return, never end the process` | a shared module calls `fail` or `finish` outside its entry block | raise an exception or return a value, and let the entry point's `main` turn it into `report(...)` |
| `test_exit_gate` says `import_layers.may_end_the_process names <path>, which is no shared module that ends the process` | the exemption is stale: the module no longer ends the process, or nothing imports it | delete the entry |
| `test_exit_gate` says `passthrough wraps a wrapped tool's status, never this script's own` | `passthrough` is handed the entry function's result, an int literal, a member, or a function of the same module with any such return (including a mix with tool statuses), also under a sign, combined with `or` or arithmetic, or through a builtin such as `int`, so a script's own status would pass as a wrapped tool's | return `ExitCode` members from `main` through `report`, and call `passthrough` only on the status of the tool the script ran, where it reads it (`subprocess.run(...).returncode`) |
| `test_exit_gate` says `the entry line is finish(main()); call passthrough inside main where the wrapped tool's status is read` | the entry block hands `finish` a `passthrough(...)` call, or a name bound to one | write the entry line as `finish(main())`, and return `passthrough(<the tool's status>)` from `main` |
| `test_exit_gate` says `<file>:<line>: `exit 3` writes a number` or `` `exit $?` is not a member`` | a shell script ends with a number or the last command's status, not through scripts/exit_codes.sh | end with `exit "$EXIT_<NAME>"`, `exit_fail "$EXIT_<NAME>" WHAT ON NEXT`, or `exit_passthrough "$status"` where the script read a wrapped tool's status |
| `test_exit_gate` says `<file>:<line>: the line ends with a carriage return (CRLF)` | the script was saved with CRLF line endings, and the shell reads each CR as part of its line's last word, so every other finding in the file would follow from it | save the file with LF line endings, in the editor's line-ending setting or with `sed -i 's/\r$//' <file>` |
| `test_exit_gate` says `<file>:1: does not source scripts/exit_codes.sh` | a shell script never sources the helper, so it cannot end through it | add `. "$(dirname "$0")/exit_codes.sh"` after the child_env re-exec line and before any ending, with the path to `scripts/` from the script |
| `test_exit_gate` says `no shell script to judge and shell.no_scripts gives no reason` | the project holds no shell script but the generated helper, and config/project.json `shell.no_scripts` is null | state in `shell.no_scripts` why the project has none; a project that wants no shell tool sets `shell.enabled` to `false` instead, which excuses having no script and still judges every script it adds |
| `test_swallowed_error_gate` says `<handler> swallows the error, so the caller reads a failure as a success` | a bare `except:`, or a broad handler whose body only passes, continues, breaks, or returns or assigns a fixed value such as `None`, `-1` or `[]` | catch the exception you can name, raise or return the failure, or give the reason on the clause: `# noqa: BLE001 -- <why>` |
| `test_swallowed_error_gate` says ``except <type>` that only drops the error swallows the error`` | a narrow handler whose body only passes, continues, breaks or holds a bare constant (`dropped-error-narrow`; a warning in a generated project until `expiring_tier.expires`) | handle the error, or give the reason on a line of the clause: `# noqa: DROP001 -- <why>` |
| `test_swallowed_error_gate` says ``except <type>` that puts a fixed value in place of the error swallows the error`` | a narrow handler whose body only returns or assigns a fixed value, `None` included, in place of the error (`dropped-error-narrow`; a warning in a generated project until `expiring_tier.expires`) | raise, or tell the caller what failed; when the value is the function's documented result for that input, give the reason on a line of the clause: `# noqa: DROP001 -- <why>` |
| `test_swallowed_error_gate` says `` `contextlib.suppress(...)` swallows the error`` or `` `ignore_errors=True` swallows the error`` | a call that drops every error it is handed (`dropped-error-call`; a warning in a generated project until `expiring_tier.expires`) | catch the error you can name, or give the reason on a line of the call: `# noqa: DROP002 -- <why>` or `# noqa: DROP003 -- <why>` |
| `test_swallowed_error_gate` says ``# noqa: BLE001` gives no reason`` | a suppression of a code the gate owns (`BLE001`, `E722`, `DROP001`, `DROP002`, `DROP003`) has no text after its codes | write after the codes why the error may be dropped, or handle it |
| `test_change_comment_gate` says `the comment opens with <phrase>, which reports a change` | the comment tells what changed, not why the code is as it is | rewrite it as the reason, and leave the change to the commit message |
| `make long-scripts` ends with exit 13 (make says `Error 13`) and `no recorded runs, so nothing was judged` | the durations file is absent or holds no run with a duration, which is the state of a fresh clone | run a long script through `scripts/launch.py`, then run it again |
| `make check-docs` names a stale `updated:` | a document changed without its stamp | `make restamp-docs` |
| `make new` refuses | no `DEST`, the template is not a git checkout, or its tree is dirty | see `generate-and-upgrade.md`; `ALLOW_DIRTY=1` overrides the dirty tree only |
| a test target exits 5 | it selected zero tests | add tests, or name its marker in `make_targets.empty_test_selections` |
| a test fails with `IsolationError` and `<nodeid> [<phase>] reached outside its tier '<tier>': <event> <target> (<axis>=<value>). Use tmp_path or the store_copy fixture; or exempt it with a reason in config/project.json tests.isolation.exempt.<axis>."<nodeid>"` | in that phase the test connected, wrote, or opened a sqlite database or a listed store past the rule config/project.json `tests.isolation.tiers` gives its tier; the test fails even when its code caught the error | write scratch to `tmp_path`, ask `store_copy` for a copy of a listed store, or move the test to the tier that allows the reach; exempt it in `tests.isolation.exempt` under that axis with the reason only when the reach is the point of the test |
| a run whose tests all passed exits 1 with `tests.isolation.exempt.<axis>."<nodeid>": the test ran and reached nothing on <axis>; remove the exemption from config/project.json` | the exemption outlived its reason: the test no longer reaches outside its tier on that axis | delete the entry the line names |
| pytest stops before any test runs (exit 4) with `ImportError while loading conftest` and a `config_loader.WrongValue` saying `config/project.json tests.scratch_root is` or KEEL_TEST_SCRATCH, which sets tests.scratch_root is the value, then a reason: it is relative, so it would land in the checkout; it is under the system temporary directory; or it is inside the checkout | test scratch is refused a root the system temporary directory holds, because every program shares it and kept directories pile up there unseen, and one inside the checkout, because the tree walkers would read a kept directory as source | set `tests.scratch_root`, or `KEEL_TEST_SCRATCH`, to a value the line accepts, accepted: an absolute path (`~` allowed) outside the system temporary directory and the checkout |
| the suite runs slowly, or a test that compares file times fails now and then, and pytest's header reads `scratch: <path> (disk: <reason>)` | the session fell back from `tests.memory_scratch_root` to `tests.scratch_root` (`~/.cache/project_keel/tests`), which is under the home directory, and some hosts mount that from a network filesystem whose writes are slow and whose clock may differ from the host's; the reason names the missing parent, the free space under `tests.memory_scratch_min_free_mb`, a parent others may write without the sticky bit, or a directory that is not this user's with mode 0700 (run without `-q` to see the header) | fix what the reason names: free memory or lower the floor; a directory of your own, `chmod 0700` it; one another user made, which the sticky bit stops you removing, ask its owner or an administrator to remove it; on a host with no memory directory, set `KEEL_TEST_SCRATCH` or `tests.scratch_root` to local disk outside the system temporary directory |
| `copier update` stops with exit 2 naming files | a migration found conflict markers in a file it imports, or in a fixed project file one of its modules declares reading (`config/project.json`, the `Makefile`) | resolve each named file, then run the command the message prints: under an update it is `<python> scripts/jobs/finish_update.py`, which runs the migrations copier never reached |
| a migration names `scripts/exit_codes.py` as conflicted and then stops with exit 1 on a `SyntaxError` traceback, or `scripts/check_structure.py` stops on that traceback alone | the conflicted file is the exit helper itself, which every script imports to end with a chosen status, so nothing can exit 2; a project that added its own `ExitCode` member is the one an update conflicts here | resolve the hunk in `scripts/exit_codes.py`, keeping your members and the template's, run `make exit-codes`, then run the command the refusal line prints |
| a command stops with `config/project.json holds a merge-conflict hunk at line N` | an update left the manifest conflicted, so `scripts/child_env.py` has no allowlist and lets no child start | resolve the hunk, then finish the update as `generate-and-upgrade.md` says |
| stderr shows `[using default] child_env.login_name_schemes = []` and the run goes on | the key is absent from config/project.json, as in a project that deleted it or kept its own side of an update | nothing, if the default is what you want; otherwise, or to silence the line, set the key ([settings.md](../reference/settings.md) gives its meaning) |
| a script stops with exit 14 after `[not set] evidence.schema` | config/project.json lacks a key the script requires, which has no default | add each key a `[not set]` line names, then run it again |
| a script stops with exit 14 after a line ending `accepted: <what>` | a config/project.json key, or the environment variable a line opening `the environment:` names, holds a value of the wrong type or out of its range | set the key or the variable to a value the line accepts, then run it again |
| `scripts/apply_refactor.py` stops with exit 2 and `edit N: P is protected by agents.protected_paths.X (<reason>); an agent edit may not reach the code that judges it`, or `edit N: P is protected by agents.protected_names.X (<reason>)` for a protected file name, and an agent lists the chunk as skipped | the edit reached a file config/project.json `agents` protects: a check, a test, config, an ADR, an AGENTS.md, the Makefile | propose the change to that file's owner; only a human edit of config/project.json removes the entry, and no flag lifts it |
| `scripts/apply_refactor.py` stops with exit 2 and `spec names a gate ('verify'); the gate is the caller's --gate, never the spec's` | the edit spec carries a `gate` key, as an older caller wrote it | drop the field from the spec and pass `--gate <target>` |
| `scripts/apply_refactor.py` stops with exit 2 and `edit N: P is not a file this run was bound to (--allow F)` | the run passed `--allow` and the edit names another file; an agent binds each run to its chunk's own file | edit only a bound file, or pass one `--allow` for each file a person means to change |
| `scripts/apply_refactor.py` stops with exit 2 and `edit N: P is not a file git tracks; an agent edits only tracked source, never git's own state, an ignored file or the toolchain the gate runs` | the edit names a file git does not track: something under `.git`, an ignored file such as one in `.venv` or `node_modules`, or a new file not yet added | edit a tracked file; a person who means the agent to edit a new file runs `git add` on it first |
| `scripts/apply_refactor.py` stops with exit 2 and `edit N: P: git cannot say whether it is tracked (...); an agent edits only a file git tracks` | the root is not a git work tree, or git is not installed or failed; the doer refuses rather than guess | run it in a git work tree with git on the PATH; the parenthesis names git's own failure |
| `scripts/apply_refactor.py` stops with exit 14 and ``apply_refactor: the edit policy in config/project.json `agents` could not be used`` | a key of the `agents` block is absent, holds a blank reason, is an empty `agents.protected_paths` or `agents.protected_names` (an empty `agents.editable_names` is valid), or `agents.protected_paths` does not cover config/project.json | fix the key the message names; nothing was changed |
| a job stops on `Expecting property name enclosed in double quotes` after `copier update` | the update went to a template release whose migrations read `config/project.json` without checking it for conflict markers, and the manifest was conflicted; copier ran no later migration, and that release has no `scripts/jobs/finish_update.py` | resolve the file and `git add` it; copy `scripts/jobs/finish_update.py` from a newer keel checkout into the project, run `python scripts/jobs/finish_update.py --template <that keel checkout>`, delete the copied script (that release's `scripts/jobs/README.md` roster does not name it, so `check_structure.py` fails on it), then review and commit. On a release that has the check, the same conflict stops with the refusal row above instead, and `tests/integration/test_copier_job_conflict_refusal.py` keeps it so |
| the subject history gate refuses an adoption boundary, reports 0 commits judged, or finds an older unstructured subject | `commit_subject.adoption_boundary` does not resolve to an ancestor of HEAD, opens an empty range, or includes history before subject adoption | set `commit_subject.adoption_boundary` in config/project.json to the last commit before subject adoption, with at least one later non-merge commit; use `null` to judge every commit |
| `copier update` refuses the ref you named | it is older than the project's recorded `_commit` | update to a newer tag ([ADR-K-0009](../adr/keel/K-0009-release-identity-and-the-tag-ordering-rule.md)) |
| `make check-corpus` fails after you added documents | the local corpus is stale | `make site-data` |
| `make verify` fails with `Error 10` though every goal passed | the evidence record is red for a reason no goal's exit reports: zero tests ran, pytest's report counts a failed or errored test that the test recipe ignored, pytest wrote no report, the tree changed during the run, or the checks or the writer crashed | read `reasons` in `.evidence/verify.json` (config/project.json `evidence.dir`) and fix what it names |
| `make verify` stops before any goal, naming `.gitignore` | git would list the evidence record, so writing it would change the tree | add config/project.json `evidence.dir` (`.evidence`) to `.gitignore` |
| `make verify` stops before any goal, naming `evidence.dir` and `through a symlink` | the record or a goal's junit report resolves through a symlink, so a write or the delete of a stale report could land outside the project | replace the symlink under config/project.json `evidence.dir` (`.evidence`) with a real directory inside the project |
| `make verify`, `make eval`, `make trace` or the gate runner stops with exit 2 quoting `git exited` and a status | git ran and failed: a corrupt repository, one git refuses as unsafe because another user owns it, or a broken git configuration. That is not "no git", so nothing was written | run `git status` in the project, repair what it names, and run the command again |
| `make verify` stops before any goal, or `make check-docs` exits 2, naming `KEEL_GATE_RUN_DATE` | the variable config/project.json `evidence.run_date.env` names holds a value that is not a date written `YYYY-MM-DD`, is later than the clock, or is more than `evidence.run_date.max_age_days` (`1`) days before it: a stale export in your shell, or a gate that ran longer than the bound | `unset KEEL_GATE_RUN_DATE` and run again; for a gate that outlasts the bound, raise `evidence.run_date.max_age_days` |
| `make verify` refuses naming `evidence.run_date.env` and `child_env.names` | the variable the run's date travels in is not on the child-environment allowlist, so no check below the driver would receive it | add the name to config/project.json `child_env.names`, or remove `evidence.run_date` to make every check read the clock |
| `make eval` fails with `stale-recording` and a case detail `prompt is now sha256:…, recorded sha256:…` | the doer now sends a different prompt than the one the case's response was recorded for, so the recorded answer no longer judges the code | re-record the case: run `make eval-live` and promote its candidate, or, for an authored case, copy the new hash from the detail into `recorded.prompt_sha256` after checking the response still fits (`evals/README_run.md`) |
| `make eval` refuses with exit 2 naming `path:line` | a dataset line breaks `config/evals/eval-case.schema.json` or a rule it cannot state: a repeated key or id, or a `recorded.sha256` that does not match the response | fix that line; compute hashes with `evals.prompt_sha256` and `evals.sha256_text`, never by hand |
| `make eval` or `make eval-live` refuses naming `evals.report_dir` and `is not git-ignored` | git would list the report, so writing it would change the tree | add config/project.json `evals.report_dir` (`.evidence/evals`) to `.gitignore` |
| `make eval` or `make eval-live` refuses naming `evals.report_dir` and `through a symlink` | the report or `live-candidates/` resolves through a symlink, so a write or the live run's delete could land outside the project | replace the symlink under config/project.json `evals.report_dir` (`.evidence/evals`) with a real directory |
| `make eval-live` refuses naming `models.credential_env` | `evals.live.model_options.api_key_env` names a variable the adapter is not declared to use, and the adapter would send that variable's value to `base_url` | name a variable listed in config/project.json `models.credential_env.openai-compatible` (`OPENAI_API_KEY`), or add the name there |
| `make eval-live` refuses, or `get_model("openai-compatible", ...)` raises `ValueError`, naming `models.allowed_hosts.openai-compatible` | the host and port of `base_url` match no entry in that list, which ships empty; the adapter sends its credential there, so it refuses before any request and before the credential is read | add the entry the message names (`host`, or `host:port` for a port other than the scheme's default) to config/project.json `models.allowed_hosts.openai-compatible`, as `models/README.md` describes |
| `make eval-live` refuses, or `get_model("openai-compatible", ...)` raises `ValueError`, saying `base_url` uses `http` to a host that is not a loopback address | the adapter would send its credential in clear text over a network; http is admitted only to a loopback address literal, 127.0.0.0/8 or `[::1]`, and a name such as `localhost` is refused because it resolves through DNS or a hosts file | use https, or for a server on this machine write its address, `http://127.0.0.1:<port>` or `http://[::1]:<port>`, and list that `host:port` in `models.allowed_hosts.openai-compatible` |
| an agent or `make eval-live` stops with exit 14 naming `models.options` | an entry names an adapter `models/registry.py` does not register, or an option that adapter does not take; only `base_url` and `model` may be set, and `claude-code-headless` takes `model` only | correct the entry the message names in config/project.json `models.options`, as `models/README.md` shows |
| a live case fails with `answered with a redirect (HTTP 301)` (or another 3xx) | the endpoint at `base_url` redirects, and following it would send the Authorization header to a host the list never named | point `base_url` at the URL the endpoint serves from, and list that host if it differs |
| `make eval-live` refuses naming `evals.live.model` or `evals.live.max_calls` | the shipped model is `null` and the shipped cap is `0`, so no live run is approved | set both, and `evals.live.model_options`, as `evals/README_run.md` says; the cap must be at least the number of cases |
| `make doc-review-apply`, or an agent CLI with `--execute`, refuses with exit 2 saying `over the approved cap` | config/project.json `agents.max_model_calls` is below the run's bound (`--max-chunks`, `--max-nodes`, or one call for triage); it ships as `0`, which approves no run | set `agents.max_model_calls` to the bound or more, or lower the flag the message names; a model call costs money, so the cap is an owner's decision |
| an agent CLI with `--execute` refuses with exit 2 saying `the saved run resumes on model` or `the saved run has N model call(s) left` | a run stopped part-way left a snapshot under `wiki/.runtime/`, and this run names another model (no `--model` is the registry default) or a bound below the calls the snapshot has left; a resume takes its work from the snapshot, so it would run past what this run approves | rerun with the `--model` the message names, or approve the calls left, or remove the snapshot file it names to start afresh |
| an agent CLI with `--execute` refuses with exit 2 saying `the saved run was made for another request` and naming a field (`practice`, `practice definition`, `gate`, `root`, `max_nodes`, `max_chunks` or `execute`), or `records no request identity`; the index enforcer's `execute` and `fix_gaps` are judged before that, and refuse with `the saved run was started with` (`models.RunNotApproved`) instead | a run stopped part-way left a snapshot under `wiki/.runtime/`, and this run asks for something else than the run that made it; a resume takes its state from the snapshot, so it would continue the old request under the new one's name. A snapshot written before snapshots recorded their request has no identity and is refused the same way; `practice definition` differs when `config/practices.json` holds other text for the practice than when the run began | rerun with the value the message names for that field, or remove the snapshot file it names to start afresh |
| an agent CLI with `--execute` refuses with exit 2 saying `another run is working from this checkpoint` | a run of the same agent on the same root has not ended; two at once would make the same edits and pay for the same model calls. The lock is the empty `.lock` file beside the snapshot under `wiki/.runtime/`, and the kernel drops it when the run ends or dies, so the file being there does not by itself mean a run holds it | wait for the other run to end, or stop it, then run again; a run that crashed is resumed at once |
| an agent CLI or Stop hook with `--execute` fails with exit 1 saying `the run was stopped at its approved N model call(s)` | the run's work needed more model calls than its bound (`--max-chunks`, `--max-nodes`, or one call for triage); every call is counted, and the call past the bound is never made | rerun to resume a saved run where it stopped; if the work needs more calls, raise the flag within `agents.max_model_calls` |
| `wiki_answer` on `mcp/qa_server.py` returns a tool error naming `agents.max_model_calls` | the server holds each question to config/project.json `agents.max_model_calls`, read at start; the shipped `0` approves no call | set the key to 1 or more and restart the server; the count is per question, and `agents.max_session_model_calls` caps what a client asking many questions spends |
| `wiki_answer` on `mcp/qa_server.py` returns a tool error `SessionCapReached` naming `agents.max_session_model_calls` | the server process has made N of the model calls config/project.json `agents.max_session_model_calls` approves over its lifetime, and the next question may make `agents.max_model_calls` more, which would pass it; the shipped `0` admits no question | set the key to the total the server may spend and restart it; a restart starts the count at 0, so the total bounds one process, not a day |
| `mcp/qa_server.py` exits 14 before it serves, naming `agents.max_model_calls is N, over agents.max_session_model_calls is M` | the per-question cap is over a nonzero session total, so no question could ever be admitted | lower `agents.max_model_calls` to the total or less, raise `agents.max_session_model_calls`, or set the total to `0` to approve no question |
| `make test-fe-unit` fails with `No test files found, exiting with code 1` | the app's unit runner found no test under its `include` list; this is the intended red for a stack with zero tests | add a test of the app's own code under `src/`, named `*.test.ts` (`*.test.tsx` in react-vite) |
| `make trace` prints `trace: uncovered: 'REQ-0001#AC-2' (docs/specs/<spec>.md:<line>)` | no collected test carries `@pytest.mark.req` with that unit's id; a marker naming the bare `REQ-0001` does not cover a requirement that has numbered criteria | write the test and mark it with the unit's id, or add the id to config/project.json `traceability.gaps` with the reason |
| `make trace` prints `trace: marker-undefined-id` or `marker-malformed-id` with a test file and line | the marker names an id no spec defines, or text that is not `<prefix><digits>` or `<prefix><digits>#AC-<n>` under a prefix `traceability.id_prefixes` lists | correct the id; [`docs/specs/README.md`](../specs/README.md) gives the grammar |
| `make trace` prints `trace: marker-unattached` | the marker call sits where pytest reads it on no collected test: a helper, a test a later definition of the same name replaces, a class pytest does not collect (its name does not match, it defines `__init__` or `__new__`, or `__test__` is false), a `pytestmark` in a scope with no test, or a `pytest.param` | move the marker onto the test function or class pytest collects; rename a duplicated test |
| `make trace` prints `trace: marker-unreadable` | a marker argument is not a string literal (a name, an f-string, a keyword), or the marker is used with no call | pass each id as a string literal |
| `make trace` prints `trace: gap-redundant`, `gap-undefined-id` or `gap-malformed-id` | a `traceability.gaps` key names a unit a test now covers, a unit no spec defines (a bare requirement id over numbered criteria included), or text that does not parse | delete or correct that key |
| `make trace` prints `trace: no-requirements` or `stale-no-requirements` | no `kind: spec` document under `traceability.specs_root` defines a requirement and `traceability.no_requirements` is `null`; or it holds a reason while a requirement or a marker exists | write the first requirement, or set the reason; set it back to `null` once a requirement exists |
| `make trace` exits 2 naming a spec `file:line` | a heading opens with something written like an id that does not parse (an unlisted prefix, a wrong digit count); a heading names a requirement id that is not its bare first word, or is indented; a line of only `=` or `-` sits directly under a text line in a spec (write the heading as `## Title`, or put a blank line before a break); a list item that opens with `AC-` is not exactly `- AC-<n>: <text>` at the left margin, sits above any requirement or repeats; a fenced block is never closed; a requirement is defined twice or inside another's section; or a requirement has no `- EARS:`, `- Status:` or `- Rationale:` line (or has one twice), a status outside `traceability.statuses`, or an EARS sentence that matches no `traceability.ears_patterns` row | fix that line as [`docs/specs/README.md`](../specs/README.md) writes it; add the prefix to `traceability.id_prefixes` if the id is meant |
| `make trace` exits 2 saying a document's `frontmatter says kind '<kind>'` | a document under `traceability.specs_root` whose `kind` is not `spec` would define a requirement if read as one, so that requirement would never be traced | set `kind: spec`, put the example in a fenced block, or move the document out of `traceability.specs_root` |
| `make trace` exits 2 saying `traceability.matrix_path` `cannot be written` | the filesystem refused the write: a directory sits at the matrix path, a file sits where its directory goes, or the directory is not writable | remove what is in the way, or point `traceability.matrix_path` at a git-ignored path that can be written |
| `uncovered` for a unit whose test carries the marker | the test file sits below a directory pytest does not enter (`norecursedirs`, a virtual environment, `__pycache__`), so pytest never runs it | move the test file to a directory pytest collects |
| `make trace` exits 2 naming `through a symlink` | `traceability.matrix_path`, `specs_root`, `tests_root` or `matrix_schema` resolves through a symlink, so a read or a write could land outside the project | replace the symlink with a real directory or file inside the project |
| `make trace` exits 2 naming `traceability.matrix_path` and `is not git-ignored` | git would list the matrix, so writing it would change the tree | add the directory of `traceability.matrix_path` (`.evidence/traceability/matrix.json`) to `.gitignore` |
| `make trace` exits 2 with `pytest read its ini from outside the project` | the project has no pytest configuration of its own, so pytest took a parent directory's and its collection rule is another project's | give the project its own `[tool.pytest.ini_options]` in `pyproject.toml` |
| `make test-fe-unit` fails with `Unexpected .only modifier` | a unit test is focused with `.only`, which would skip the rest of the suite; the app's `vitest.config.ts` sets `allowOnly: false`, and the journey's `forbidOnly: true` refuses the same in `e2e/` | remove the `.only` |
| `make test-fe-e2e` fails with `Error: No tests found` | the app's journey directory holds no `*.spec.ts`; this is the intended red for a stack with zero journeys | add a journey under the app's `e2e/` |
| `make test-fe-e2e` fails with `browserType.launch: Executable doesn't exist at ...` and a box saying `npx playwright install` | the browser cache lacks the chromium revision the pinned `@playwright/test` expects, or config/project.json `layers.frontend.journey.browser_executable` names a path that does not exist; a cache that `PLAYWRIGHT_BROWSERS_PATH` relocates reaches each `make verify` goal only while config/project.json `child_env.names` lists that variable | outside the gate, run `make fe-browsers` (it downloads into the user's browser cache, not the tree), or set `layers.frontend.journey.browser_executable` (`null` as shipped) to a chromium on the host |
| `make test-fe-e2e` fails with `http://<host>:<port> is already used` | another process holds config/project.json `layers.frontend.journey.port` (`4391` as shipped); the journey refuses to test a server it did not start | stop that process, or set `layers.frontend.journey.port` to a free port |
| `make test-fe-e2e` fails with `Timed out waiting <n>ms from config.webServer` | the build or the preview server took longer than config/project.json `layers.frontend.journey.server_timeout_ms` (`120000` as shipped), or never answered on the journey's URL | run the app's `npm run build` and `npm run preview` by hand to see why, or raise `layers.frontend.journey.server_timeout_ms` |
| `make test-fe-e2e` fails naming `layers.frontend.journey.<key> must be ...` | config/project.json lacks that key or holds the wrong type for it | restore the key; [settings.md](../reference/settings.md) gives each key's type and shipped default |
| `scripts/run_make_target.py` exits 1 with `the gate timed out, and every process in make's session was ended` | make ran longer than `--timeout`, else config/project.json `make_targets.gate_timeout_seconds` (`14400` as shipped; a full `make verify` measured 3 h 12 min on the slowest host) | if the output was still progressing, raise `--timeout` or `make_targets.gate_timeout_seconds`; otherwise find the step that hung in the output |
| `scripts/run_make_target.py` exits 1 with `the gate is red because the target leaked a process`, naming each pid and command | make exited 0 but a process it started (a server, a watcher, a background job) was still running in its session; the runner ended it | make the recipe stop or wait for everything it starts before it exits |
| `scripts/run_make_target.py` exits 1 with `the gate is red because a process outside make's session still holds its output`, naming each pid and command | a process the target started moved itself into a session of its own (`setsid`, a daemonizing server) and still held make's output when the run ended; the runner signals nothing outside make's session, so it is still running | end it with the `kill` command the message gives, then make the recipe stop every process it starts |
| `scripts/run_make_target.py` exits 1 with `the gate is red because make's exit status is unknown` | another waiter in the runner's process reaped make first, so the status is lost and the run is no verdict; the runner signalled nothing after it | run the gate from a process where nothing else waits on its children, and check each process `leaked` names with `ps -o pid,sid,args -p <pid>` before ending it (a shell, not a wrapper that ignores it); the output says whether anything make left was ended |
| `scripts/run_make_target.py` exits 14 naming `make_targets.gate_timeout_seconds` or `make_targets.gate_stop_grace_seconds` | the key holds something other than a whole number in its range: 1 to 604800 for the timeout, 1 to 3600 for the grace | correct the key, or remove it to take the default [settings.md](../reference/settings.md) gives |
| `scripts/run_make_target.py` exits 14 saying `PY` is not a Python this gate can identify (or names no executable file, or is below the floor, or reports an executable that is not itself) | the `PY` the caller passed or exported is a program that did not answer the runner's one probe run with a version at or above `pyproject.toml` `requires-python` and its own executable (`/usr/bin/true` exits 0 and prints nothing, so every `$(PY)` recipe would pass without running Python); a wrapper or shim that starts another Python reports that one's path | name the interpreter itself, for example `.venv/bin/python`, or leave `PY` out so the Makefile's default applies |
