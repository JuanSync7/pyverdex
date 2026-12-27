---
schema: keel-doc/1
title: Generate and upgrade
kind: doc
form: guide
layer: n/a
status: template
owner: TBD
tags: [copier, generate, update, migrations, adoption, guide]
summary: How a project is generated from keel, what arrives and what never does, what `make new` refuses, how to adopt keel into an existing repository, and how `copier update` pulls template changes — with checklist rows for public tasks and migrations an update runs, how to finish an update a migration stopped, and how keel's release canary proves a fresh project and an updated one pass their own `make verify`.
id: docs-guides-generate-and-upgrade
created: 2026-10-09
updated: 2026-12-27
visibility: internal
canonical: true
---

# Generate and upgrade

A keel project is made by `copier` from the keel template and kept current by
`copier update`. This guide covers both, in the order you meet them.
`tests/integration/test_doc_drift_proof.py` holds the template's source guide to
`copier.yml`: its exclusion table names every `_exclude` entry; its update checklist gives every
`_tasks` and every `_migrations` entry a row of its own, in the order copier
runs them, with each script's exit codes; and the copier version floor below is
the template's `_min_copier_version`.

## Generate

You need copier 9.3.0 or newer, the floor the template sets in its
`_min_copier_version`; an older copier stops with its own message before it
renders anything.

```bash
pipx install copier
copier copy --trust --vcs-ref HEAD gh:JuanSync7/project-keel my-project
```

copier asks for the project name, whether to keep the bundled showcase demo
(`showcase`), the frontend stack (`react-vite`, `astro` or `none`; `astro`
needs the showcase), the backend's minimum Python (`backend_python`), the
Python release CI installs (`toolchain_python`, which must satisfy
`backend_python`, or copier refuses the pair before writing a file), the
optional transports (`grpc`, `edge_nginx`), the optional surfaces
(`optional_surfaces`, default `[containers]`), the domain profiles (`ai`,
`cuda`, `langgraph`), and the CI service that runs the gate (`ci_pipeline`:
`github`, `gitlab` or `both`, default `github`). `--defaults` takes every default without asking, and
`--data name=value` answers one question on the command line:

```bash
copier copy --trust --vcs-ref HEAD --defaults --data project_name=my_service --data frontend_stack=none gh:JuanSync7/project-keel my-project
```

`--trust` is required. The template runs a task as it renders: it stamps
every document's `updated:` with the generation day, so the project passes its
own freshness gate on its first commit, and copier refuses a template that runs
a task unless you pass `--trust`
([ADR-K-0010](../adr/keel/K-0010-generation-needs-trust-to-stamp-docs.md)).
copier accepts any git URL or local path in place of `gh:JuanSync7/project-keel`.

`--vcs-ref HEAD` takes keel's current `main`. The newest release, v0.3.0, lacks
`make setup` and other targets this guide runs; without the flag copier renders that
release, and `copier update` needs the flag too until the next one is tagged.

Commit the project, then run `make setup`: it installs what this machine is
missing, the steps under "Set up a machine by hand", and ends with
`make doctor`. The rest of this section says what is red without it.

With a frontend stack, `make fe-install` and then `make fe-browsers` come before
the first `make verify`. The shared frontend guard requires each app's
`node_modules/.package-lock.json`, the completion marker npm writes at
the end of installation. A fresh project or interrupted install lacks
that marker, so `make preflight` and `make test-fe` exit 2 naming the app
and `make fe-install`. The browser journey fails until
`make fe-browsers` has downloaded its browser. With `frontend_stack` `none`,
`make test-fe` exits 0 and says nothing.
`tests/integration/test_copier_generation.py` generates each stack and checks
both behaviours.

The first commit and then `make secrets-install` come before the first
`make verify`. Its history scan judges commits, so before the first one
`scripts/scan_secrets.py --history` exits 13 (`NOTHING_JUDGED`); with no
recorded scanner it exits 11 (`BACKEND_ABSENT`) naming `make secrets-install`,
never a skip. The README Quickstart commits and then runs `make setup`, and
`tests/integration/test_copier_generation.py` checks the order under every
frontend answer.

## Set up a machine by hand

`make setup` does the steps below and skips each one already done
(`scripts/setup_machine.py`); run them yourself to see one fail alone, or on a
host where `make setup` cannot reach a source. They come after the project's
first commit, because the hooks, the history scan and the subject gate need one.

```bash
python3 -m venv .venv                 # an interpreter that meets requires-python, such as python3.11
.venv/bin/pip install -e ".[dev]"     # the gate's tools and the REST transport's packages; make check-venv judges them
.venv/bin/pre-commit install          # pre-commit checks (including secrets) and commit-msg subject policy
make secrets-install                  # the pinned secret scanner, into your user cache
make fe-install                       # with a frontend app: its packages
make fe-browsers                      # with a frontend app: the browser its journey drives, into your user cache
make doctor                           # what is still missing, one line per item
```

Each step is per machine: a `.venv` and the
hooks name an interpreter by absolute path, `node_modules` and the scanner's
record are git-ignored, and the browser and the scanner live in your user cache.
So a clone needs all of them again, and a copied `.venv` that cannot run is
rebuilt with `python3 -m venv --clear .venv`. `make setup` never does that for
you: it stops and names the command.

`make setup` starts pip, npm and the browser download under the allowlisted
environment ([ADR-K-0012](../adr/keel/K-0012-child-process-environment-allowlist.md)),
so a `PIP_INDEX_URL` or an `npm_config_*` variable does not reach them. Name a
mirror in config/project.json `install_sources`, and keep its credential in
`pip.conf` or `.npmrc`.

## Optional surfaces

`optional_surfaces` is a multiselect with one declinable surface, `containers`.
Its default keeps `containers/` for projects that have never answered the
question. An empty list leaves it out, including the README layout line and
the docs index row. Containers currently own `README.md`, `AGENTS.md`,
`CLAUDE.md` and an empty `.keep`; they own no make target, config block or test.

To persist a decline, re-answer through Copier rather than only deleting the
directory:

```bash
copier update --trust --defaults --data 'optional_surfaces=[]'
```

Copier records the list in `.copier-answers.yml`; subsequent updates reuse it.
The paired exclusion and retirement migration keep unedited template files
absent. The retirement keeps edited files and files the project authored,
naming them for manual review. Restore the README layout line and docs index
row if you retain the directory. Repeating an update with the recorded answer
reaches the same tree (`tests/integration/test_copier_generation.py`
`test_real_copy_update_preserves_the_recorded_selection`).

Wiki and evals remain present. The corpus jobs and `scripts/corpus_level.py`
default to `wiki/corpus.json`; callers can override that path. The MCP Q&A
server and agents use the corpus; the showcase also reads it when selected.
Evals has required `scripts/config_loader.py` rows
for its schemas, dataset, reports, threshold and live settings; the interpreter
compatibility gate resolves all declared keys, and `make verify` runs evals.
Declining either requires a separate change to those contracts before it can
be offered as a choice.

## What arrives and what never does

The table below lists public exclusions; the template also leaves out its own
private documents and run records. An entry with a condition is left out only
when the answer matches it.
`tests/integration/test_copier_shipping.py` holds the template's source table
to what copier does. It judges every file git tracks, and every untracked file git does not
ignore, with copier's own path matcher under each answer set
`tests/integration/test_reference_drift_proof.py` enumerates: both values of a yes/no
question, each choice of a select, no choice, each choice alone and every
choice of a multiselect, and the default of a free-text question, kept where
`copier.yml`'s validators accept the combination. A file left out of a project
needs a row in the source table with a reason in its Why cell. A row that names no `_exclude`
entry fails, because the file it explains in fact arrives. An entry that leaves
out no file under any of those answer sets fails too, unless a `.gitignore`
line spells its path, a leading or trailing `/` aside, or it is one of
copier's own defaults that `copier.yml` re-lists. A `.gitignore` glob or parent
directory that merely covers the path does not count, so a stale or misspelled
entry under `build/` or `config/*.local.*` still fails. `tests/integration/test_copier_generation.py`
renders three answer sets with copier and checks that each project holds
exactly the files this judgment says arrive.

| Path | Arrives | Why |
|------|---------|-----|
| `copier.yml` | never | the template's own settings |
| `copier.yaml` | never | the same, by its other name |
| `~*` | never | editor backup files |
| `*.py[co]` | never | compiled Python |
| `__pycache__` | never | compiled Python |
| `.git` | never | the template's history is not the project's |
| `.DS_Store` | never | operating-system clutter |
| `.svn` | never | another tool's metadata |
| `.venv` | never | the template's own interpreter |
| `/tmp` | never | a person's scratch at the root, ignored by `.gitignore`; the entry keeps a force-added file out of every generated project, and a `tmp` directory deeper in the tree still ships |
| changelog fragment folder at the template root | never | keel-only unreleased entries; generated projects edit their own changelog by hand |
| `settings.d` under `docs/reference` | never | keel-only settings sources; generated projects edit the assembled `settings.md` by hand |
| `features.d` under `docs/reference` | never | keel-only feature sources; generated projects edit the assembled `features.md` by hand |
| `wiki/corpus.json` | absent; `make site-data` builds it | a generated view of the tree |
| `wiki/llms.txt` | absent; `make site-data` builds it with the showcase | a generated view of the corpus |
| `wiki/llms-full.txt` | absent; `make site-data` builds it with the showcase | a generated view of the corpus |
| `wiki/.runtime` | never | runtime state |
| `api/rest_fastapi/openapi.json` | absent; `api/rest_fastapi/export_openapi.py` writes it | generated from the app |
| `tests/integration/test_copier_*.py` | never | tests of the template itself |
| `tests/integration/test_template_python_floor.py` | never | validates questions in copier.yml, which generated projects do not carry |
| `tests/render_cache.py` | never | serves only a test of the template itself |
| `tests/fixtures/campaign-plans.json` | never | the template's campaign ids and queue rows, read only by a test of the template itself |
| `tests/fixtures/changelog-migration` | never | keel's changelog before and after its conversion to entry files, read only by a test of the template itself |
| `tests/integration/test_changelog_fragments.py` | never | renders the template and requires its unreleased entry sources |
| `tests/integration/test_reference_fragments.py` | never | renders the template and reads its fragment folders; `make check-fragments` still runs the assembler in a project |
| `tests/unit/scripts` `tests/unit/test_*.py` | never | the tests of keel's own scripts and of its test helpers, which keel's suite ran at the `_commit` you record; both places are yours for tests of your own, and "Tests of keel's own tools" below shows how to copy one |
| `tests/integration/test_check_twins_gate.py` `tests/integration/test_advisories.py` `tests/integration/test_check_structure_manifest_refusal.py` `tests/integration/test_excluded_trees_walkers.py` `tests/integration/test_gate_scan_work.py` `tests/integration/test_config_loader_read.py` `tests/integration/test_root_config_discovery.py` | never | the tests of keel's structure checks and advisors; no project file is judged there, and "Tests of keel's own tools" below shows how to copy one |
| `tests/integration/test_doc_restamp.py` `tests/integration/test_edited_retired_files.py` `tests/integration/test_exit_codes_cli.py` `tests/integration/test_exit_codes_through_make.py` `tests/integration/test_finish_update.py` `tests/integration/test_launcher.py` `tests/integration/test_refactor_doers.py` `tests/integration/test_refactor_refusals.py` `tests/integration/test_secret_scan.py` `tests/integration/test_setup_and_doctor.py` `tests/integration/test_stamp_conflicts.py` `tests/integration/test_update_without_app.py` `tests/integration/test_requirement_traceability.py` | never | the tests of keel's jobs and command-line scripts; no project file is judged there, and "Tests of keel's own tools" below shows how to copy one |
| `tests/integration/test_changed_tests_loop.py` `tests/integration/test_fast_selection.py` `tests/integration/test_gate_evidence_record.py` `tests/integration/test_local_recipe_guards.py` `tests/integration/test_preflight.py` `tests/integration/test_write_guard.py` | never | the tests of the recipes keel's Makefile ships; no project file is judged there, and "Tests of keel's own tools" below shows how to copy one |
| `tests/integration/test_child_process_environment.py` `tests/integration/test_hermetic_git_clone.py` `tests/integration/test_isolation_gate.py` `tests/integration/test_live_server.py` `tests/integration/test_live_server_launcher.py` `tests/integration/test_makefile_copy.py` `tests/integration/test_scratch_root_gate.py` `tests/integration/test_script_copy.py` | never | the tests of keel's test helpers and of its pytest guards; no project file is judged there, and "Tests of keel's own tools" below shows how to copy one |
| `tests/integration/test_atomic_write_gate.py` `tests/integration/test_doc_index.py` `tests/integration/test_edit_policy_docs.py` `tests/integration/test_isolation_docs.py` `tests/integration/test_shell_style_sample.py` | never | hold keel's own documents and writers to keel's own code; no project file is judged there, and "Tests of keel's own tools" below shows how to copy one |
| `tests/integration/test_idempotence_keel.py` | never | the second runs of keel's own writers; `tests/integration/test_idempotence.py` arrives, for yours |
| `tests/integration/test_*_proof.py` | never | the planted faults that prove a gate which arrives: `test_<name>.py` judges your files, and `test_<name>_proof.py` proves that gate in keel's suite, with the tests that read what only the template has |
| `tests/copier_collection.py` `tests/doc_stamps.py` `tests/fixtures/isolation` `tests/requirement_fixture.py` `tests/root_config_cli.py` | never | read only by tests that stay in the template |
| `scripts/audit_project.py` | never | runs from a template checkout only |
| `scripts/canary.py` | never | renders the template checkout, so it runs from one only |
| `scripts/template_snapshot.py` | never | serves only the audit and the canary |
| `tests/integration/test_canary_wiring.py` | never | a test of the template itself |
| `.github/workflows/canary.yml` | never | runs `make canary`, which a project answers with a stub |
| `.github/workflows/runtimes.yml` | never | keel's own check of the optional engine it ships |
| `tests/integration/test_runtimes_workflow.py` | never | a test of that workflow |
| `tests/integration/test_corpus_ranking.py` | never | asks keel's own corpus questions about keel |
| `src/frontend/react-vite` | only when `frontend_stack` is `react-vite` | the stack you did not choose |
| `src/frontend/astro` | only when `frontend_stack` is `astro` | the stack you did not choose |
| `src/frontend` | not when `frontend_stack` is `none` | no frontend |
| `.github/workflows/pages.yml` | only when `frontend_stack` is `astro` and `ci_pipeline` is not `gitlab` | publishes the Astro site to GitHub Pages |
| `.github/workflows/scheduled.yml` | not when `ci_pipeline` is `gitlab` | GitHub's nightly documentation review |
| `.github/workflows/ci.yml` | not when `ci_pipeline` is `gitlab` | the GitHub CI adapter |
| `.gitlab-ci.yml` | not when `ci_pipeline` is `github` | the GitLab CI adapter |
| `api/grpc` | only when `transports` has `grpc` | an optional transport |
| `tests/unit/api/test_grpc_server.py` | only when `transports` has `grpc` | the test of that transport's server |
| `api/edge_nginx` | only when `transports` has `edge_nginx` | an optional transport |
| `containers` | only when `optional_surfaces` has `containers` | labels for container definitions; no code, make targets, config blocks or tests depend on this directory |
| `src/backend/showcase` | only with `showcase` | the showcase demo |
| `api/rest_fastapi/showcase_api.py` | only with `showcase` | the showcase demo |
| `scripts/jobs/export_showcase_static.py` | only with `showcase` | the showcase demo |
| `scripts/jobs/build_llms_txt.py` | only with `showcase` | the showcase demo |
| `tests/unit/backend/test_showcase.py` | only with `showcase` | the showcase demo |
| `tests/integration/test_showcase_content_scan.py` | only with `showcase` | the showcase scanner agreement test |
| `tests/integration/test_showcase_repo.py` | only with `showcase` | the showcase demo |
| `tests/integration/test_showcase_api.py` | only with `showcase` | the showcase demo |
| `tests/integration/test_showcase_live_levels.py` | only with `showcase` | the showcase demo |
| `tests/e2e/test_showcase_journey.py` | only with `showcase` | the showcase demo |
| `docs/guides/showcase-site.md` | only with `showcase` | the showcase demo |

Some files arrive tailored to your answers. Each is rendered from a `.jinja`
twin that `config/project.json` `template.twins` declares, and check_N holds
each twin to its plain file:

- `pyproject.toml`, `config/project.json`, `README.md`,
  `docs/guides/README.md`, `scripts/jobs/README.md` and `scripts/README.md`
  differ from keel's only in templated lines;
- `.gitignore` and `docs/internals/CHANGELOG.md` differ by design;
- `.copier-answers.yml` is generated: it records your answers and the template
  commit, and `copier update` reads it.

## `make new` from a template checkout

In a checkout of keel, `make new DEST=../my-project` runs the same `copier copy`
against the checkout. `VCS_REF` picks the commit and defaults to `HEAD`. It
resolves a relative `DEST` from the template checkout folder. It
refuses, with exit 2:

- without `DEST` (it prints the usage line);
- when the checkout is not a git checkout, because copier would record no
  `_commit` and the project could never update;
- when the checkout's tree is dirty, because copier would record a commit that
  exists only in its throwaway clone. `ALLOW_DIRTY=1` overrides this refusal
  only.

It records the checkout's absolute local path as `_src_path`, so
`copier update` then works only where that path exists. Generate from a git URL
for a project you will share. A generated project ships the `new` target too.
Its first recipe line refuses with exit 2 before checking `DEST` or Python,
because `scripts/audit_project.py` is absent there. The shared refusal guidance
for `new`, `audit-project` and `canary` names `_src_path` in
`.copier-answers.yml`: run the target in that local template folder, or clone
a remote template source first and run the target in the clone.

## Adopting keel into an existing repository

Generate into the repository's own directory. copier asks before it replaces
each file that already exists, and `--overwrite` replaces them all without
asking. Your history survives: keel's own template tests, which never ship to a
project, generate into a repository with commits and hold the gate green once
the generation is committed.

Keep your tests under `tests/`; unit tests mirror `src/` as
`tests/unit/<package>/test_<module>.py` (CONVENTIONS §17).
Give every test file a base name no other file under `tests/` has, the
template's included: pytest imports test files by base name, so two
`test_config.py` files in different directories stop the whole suite at
collection. Its error, "import file mismatch", names both files. Rename yours,
not the template's: a renamed template file may stop receiving updates. An
update can bring a new template test whose name one of yours already has, and
the same rename fixes it. Where two of your modules would mirror to one name,
put the package in it: `test_<package>_<module>.py`. `make new-test` refuses a
name another test file already has.

Then move your code under `src/` and make the checks green in this order, each
step on top of the last:

1. check_B and check_A: every top-level directory is a taxonomy row or named in
   `structure.extra_toplevel`, and carries a labelled `README.md` and
   `CLAUDE.md`.
2. check_H: `config/project.json` says what the project is.
3. check_C, check_D and check_E: package boundaries (`__init__.py` and
   `__all__`), no import of a private module, and a docstring on every
   exported symbol.
4. ruff and mypy: hold a module that is not yet strict under
   `rulesets.mypy.ratchet` and `rulesets.mypy.scope` in `config/practices.json`
   rather than switching a rule off.

Five settings exist for an adopting project: `structure.extra_toplevel` for
your own top-level directories, `structure.excluded_trees` for a git-ignored
tree under a code home, a vendored checkout or a build output, that every walk
leaves out (each entry has a reason, git must ignore it, and the entry stops
working when git tracks the tree; a tree declared inside a package you ship is
invisible to every gate, check_X included, so declare only a tree you do not
ship), `work_naming.adoption_boundary` for commits
made before keel, `make_targets.empty_test_selections` for a marker with no
tests yet, and `make_targets.effect_proof_skip` for a target the effect sweep
cannot run. `agents/practice_refactor/` brings existing code toward one named
practice at a time. `limits-and-troubleshooting.md` lists every waiver.

`structure.excluded_trees` does not reach the type check. A project that declares
a tree under a mypy root also sets `exclude` for it in `[tool.mypy]`. If its own
code imports the tree, it also adds a `[[tool.mypy.overrides]]` block with
`follow_imports = "skip"` for the tree's modules; check_M reports nothing for
either key. Ruff already skips a git-ignored path by default.

Code under `src/` that starts a child process cannot import `scripts/child_env.py` once the project is installed, because `scripts/` is not a package of the wheel. A project declares a packaged copy instead:

1. Set `packaged_child_env.path` in `config/project.json` to a directory inside an `import_layers.search_roots` entry, such as `src/<package>/<name>`.
2. Run `make child-env-copy`, which writes six files there: the three helpers byte for byte, a frozen subset of the manifest, and two generated package files.
3. Import the helper by the name derived from the path, the path below its search root with slashes turned into dots, and pass `env=build_child_env(...)` as before.

check_X accepts that name only while `make check-child-env-copy` is clean, which is in `check-all`. A relative import of the copy stays a finding. Without `root` the copy reads the frozen file beside it, which verification holds equal to the live policy; a call that passes `root` makes it read the `config/project.json` at that root instead, an allowlist nothing verified, so check_X refuses a call through the copy that can pass `root`: the keyword, a third positional argument, `*args` or `**kwargs`. `scripts/child_env_copy.py` deletes nothing and refuses to read or write through a symbolic link anywhere under the declared directory, and refuses a declaration under `tests/` or `scripts/`, a search root that is absolute or has a `..` part, a search root at or inside the declared directory (each root read as written and by its real location), a second home for the same import name, a name an earlier search root shadows and a directory that a search root holding it would import under a name keel's own code imports: `scripts`, or `child_env`, `config_loader` or `module_identity`, bare or under `scripts.`. The wheel carries the frozen file through the `[tool.setuptools.package-data]` line in `pyproject.toml`, and a build that leaves it out makes every child start refuse. A working-folder run, or an editable install, reads the copy where it stands, so only a non-editable install proves the shipped file is present.

If you keep your own `README.md`, as most projects do after its first update
conflict, `tests/integration/test_doc_drift.py` holds it to keel's rules, and
three of them usually fail together:

- it must link every document `config/project.json` `doc_drift.one_hop` lists
  under `README.md`; edit that list, not the test, to drop a target;
- it must carry the heading `doc_drift.layout_heading` names, `## Top-level
  layout`, over a fenced tree that names every shipping top-level directory;
- the guide `doc_drift.limits_guide` names must hold the two marker lines
  `<!-- exit-codes:begin -->` and `<!-- exit-codes:end -->`. `make exit-codes`
  (`scripts/exit_code_table.py`) writes the exit-code tables between them,
  with a row for each of your own gate scripts that `make verify` reaches
  (`doc_drift.gate_target`); never write a row there by hand.

## Update

Commit your work first: copier refuses to update a project whose tree is dirty,
and an update needs git. An untracked file counts as dirty too, so commit it or
ignore it before you update. git treats a symlink as a file, so a `.gitignore`
pattern with a trailing slash, such as `.venv/`, does not ignore a `.venv`
symlink; keel's `.gitignore` names each directory without one, and
`tests/integration/test_ignore_patterns.py` keeps it so.

```bash
copier update --trust
```

copier re-asks each question with your recorded answer as the default;
`--skip-answered` asks only the questions added since. `--vcs-ref <tag>` updates
to a named release instead of the newest one. copier refuses a ref older than
the `_commit` the project records
([ADR-K-0009](../adr/keel/K-0009-release-identity-and-the-tag-ordering-rule.md)).

Keep copier's default `--conflict inline`. It writes conflict markers into a
file both sides changed, and the migrations refuse to run over a conflicted
file they import or a fixed project file they read, such as
`config/project.json`. `--conflict rej` writes `.rej` files instead, and the
migrations then run over edits that are still waiting there.

`scripts/jobs/resolve_stamp_conflicts.py` accepts two shapes, each confined to
one hunk inside a closed frontmatter block. Reconstructed project and template
bytes must match Git’s `merge-file -p --ours` and `--theirs` outputs from stages
2/1/3, retaining clean changes from both sides. A checkout filter or line-ending conversion
that breaks equality leaves the conflict for a person. One line reader admits
LF and CRLF only. A leading UTF-8 byte-order mark keeps its original bytes.

For dates, each side must contain one complete `updated:` calendar-date line.
At least one space or tab separates the key from the date. Only spaces or tabs
may follow it. Both sides must keep identical spacing and line endings. The
resolver requires ASCII digits and keeps the later calendar date verbatim.

For a schema insertion, the template side must equal the base side plus one
leading `schema: <id>` line at the top of the frontmatter. The project must
have no schema key anywhere in its frontmatter. The resolver inserts that line
above the project's edited first key and keeps the project's lines unchanged.
It reads stage 1 for the base in every conflict style.
Either rule leaves a conflict without stage 1 for a person.

Comments on date lines, invalid dates, other template hunk edits and additional
hunks leave the entire file and its index stages untouched. The resolver names
each refusal as `left <path>: <reason>` on stderr. Resolve each named file,
`git add` it, then run `make restamp-docs`. A second resolver run changes no
file or index byte (`tests/integration/test_stamp_conflicts.py`).

`.copier-answers.yml` is tracked. Never edit it by hand; change an answer by
re-answering it in `copier update`.

From a template checkout, `make audit-project DEST=<your project>` previews an
update: it runs a real `copier update` on a scratch copy of the project, judges
the result, never writes the project, and names each edited file the update
would delete. Inside a project, `make audit-project` prints that command.

### Tests of keel's own tools

Tests that prove a tool keel ships stay in the template: `tests/unit/scripts/`,
the tests of the test helpers directly under `tests/unit/`, and the modules the
table above names under `tests/integration/`
([ADR-K-0033](../adr/keel/K-0033-tests-of-keel-s-own-scripts-stay-in-the-template.md)).
keel's suite runs them on every version, so a project that left the tools alone
learns nothing from a second run. A test that judges a file you write still
arrives.

The update that crosses this change removes each one you never changed. It keeps
and names one you did change. No later update reaches that file, so remove it
with `git rm`, or own it. A kept test may import a helper or a test that left
with the others, such as `tests/root_config_cli.py`; copy that as shown below.

A gate that judges your files arrives without the cases that prove it.
`test_<name>.py` holds the tests over your tree, and keel's
`test_<name>_proof.py` plants each fault that test must catch, and holds the tests
that read `copier.yml` or a `.jinja` twin, which a project has not. The update that
splits a gate takes those cases out of your copy when you changed none of them.
A change you made to a test that stayed merges. A change to a case that left, or a
test you added at the end of the file, is one conflict: your side holds the old
cases, and the `after updating` side is empty. Delete keel's cases and the
markers, and move a test of your own to a file with its own name.

The places are yours: put the tests of your own scripts and helpers there.
`make test` runs them, and no update touches or names them. A case you added to
`tests/integration/test_idempotence.py` stays where it is, because that file
still arrives, without keel's own cases.

If you edit a tool keel ships and want its test, copy the test from the version
you run. `<template>` is a git clone of `_src_path`, and `<commit>` is
`_commit`, both in `.copier-answers.yml`:

```bash
git -C <template> show <commit>:tests/unit/scripts/test_atomic_write.py > tests/unit/scripts/test_atomic_write.py
```

- `_commit` may read `v0.3.0-12-gabc1234`; git takes that form as it stands.
- Create the directory first if the project has none.
- A test that imports `re` needs its row in `config/project.json`
  `pattern_allowlist.allowed`. Copy the row from `config/project.json` at the
  same commit. A changed test the update kept needs its row put back the same way.
- The copy is yours. After an update that changes the tool, copy the test
  again or change it.

### Your changelog moves to `docs/internals/`

The update moves `CHANGELOG.md` from the repository root to
`docs/internals/CHANGELOG.md`, the path `config/project.json` `changelog.path`
names. One you never edited is replaced by the new render there. One you
edited is moved with every line you wrote as you wrote it, and stderr names
both paths; a line both you and the template changed is left as a conflict.
Commit the removal and the new file together, so git follows the rename.

Three things are left for you, and check_Q names each with its file and line:

- a relative link inside your changelog now starts from `docs/internals/`,
  because the move changes no byte of yours;
- a link to `CHANGELOG.md` in a document of your own names the old path;
- a list item above the changelog's preamble belongs under `[Unreleased]`.

A project that already holds its own `docs/internals/CHANGELOG.md` keeps both
texts: the root file stays, and stderr says to merge the two by hand. A root
`CHANGELOG.md` then fails check_Q until it is gone
(`tests/integration/test_copier_changelog_move.py` in the template).

### Your own scripts end through the exit helper

`tests/integration/test_exit_gate.py`, part of `make test`, reads every Python
file the structure gate walks, and that includes the scripts you wrote. It
fails, naming the file and line, a `sys.exit`, a `raise SystemExit`, the
builtins `exit` and `quit`, and an argparse `.exit(...)`. `os._exit` is accepted only as a call inside the child branch of a fork: in
the body of `if pid == 0:`, `if 0 == pid:` or `if not pid:`, or in the
non-empty `else` of `if pid:`, `if pid != 0:`, `if 0 != pid:`, `if pid > 0:`
or `if 0 < pid:`, in the same function (or module body) as an earlier
assignment of `os.fork()`, `os.forkpty()` or `pty.fork()` to `pid` (the first
name of a pair), with `pid` bound nowhere else there or in anything nested in
it, and `os` bound only by plain imports made in the module's own scope (`import
os`, `import os as <name>`, `import os.<sub>`; no star import in the module). The
gate still fails the early-return form, the parent branch, a fork in another
function, a `pid` bound twice, an `os._exit` in a def, lambda, class or helper
the branch calls, an `import os` made only inside a def or class, a bare
reference such as `f = os._exit`, `from os import _exit`, and every other exit
form, the child branch included; a nested def with its own local or parameter
named `pid` is refused on purpose. It does not judge the argument of
`os._exit`; the full statement is in `docs/guides/limits-and-troubleshooting.md`.
No setting waives a file the structure gate walks, and `structure.excluded_trees` leaves out only a git-ignored directory git does not track. A project whose scripts end on `sys.exit(main())` is
therefore red after the update that brings `scripts/exit_codes.py`, until each
script is moved:

1. Import the helper by its bare name, with `scripts/` on `sys.path`:
   `from exit_codes import ExitCode, finish, passthrough, report`.
2. Make the entry line `finish(main())`.
3. Return `ExitCode.OK` from `main` where it returned `0`, and
   `report(ExitCode.<MEMBER>, <what failed>, <on which input>, <what to do next>)`
   where it returned another number. Keep each number: the first generated
   table in `limits-and-troubleshooting.md` gives every member's value.
4. Return `passthrough(<status>)` where `main` returned the status of a tool
   it ran, read where it ran it. `finish(passthrough(main()))` over a `main`
   that still returns numbers is red: the gate reads `passthrough` over
   `main`'s result, a literal, a member, or a function of the script that
   returns only those as the script's own status, not a tool's, and wrapping
   one in `int(...)`, `or 0` or a sign does not change that.
5. Call `fail(...)`, with the four arguments of `report`, where a function of
   the script itself outside `main` called `sys.exit`. A module another of
   your modules imports raises instead, and its importer's `main` reports.
6. Give a module that has no status to report, such as an app's `__main__`,
   a `main` that returns nothing, and leave its entry line as `main()`.
7. Run `make exit-codes` when `make verify` runs the script, so the generated
   table gains its row.

The last stderr line of every keel script is now `<prog>: exit <code> <NAME>:
<meaning>`, on a success too. On a failure the meaning is `<what failed>: <on
which input>; <what to do next>`. So a caller of yours that matched the old text
of a keel script at the start of that line, or that took an empty stderr for a
success, must match the new line or read the exit status. stdout is unchanged. A
shell script of yours that sources `scripts/exit_codes.sh` and sets its own
`EXIT` trap is a finding of `tests/integration/test_exit_gate.py` until the
trap's action starts with `exit_line "$?"`, because the helper prints the line
from that trap. To exit with a code the list does not hold, add a
member to `ExitCode` in `scripts/exit_codes.py` and run `make exit-codes`. A
later update that changes the same lines conflicts in that file, and
`limits-and-troubleshooting.md` has the row for what you then see.

One number carries one fact, so a wrapper of yours that runs a script itself
can act on the number alone. A wrapper that runs make sees 2 for every
failing code, because GNU make exits 2 for a failed recipe; the number is then
only on make's error line for that recipe, `Error <N>`, and more output can
follow it. Through `make verify` a failing goal leaves the outer make's line at
`Error 2`, and the script's own code is on the goal's own make line, printed
before it
(`tests/integration/test_exit_codes_through_make.py`).
`scripts/gate_evidence.py` exits `RED_RECORD` (10) when every goal
passed and the record is red, and `scripts/run_evals.py` exits
`BACKEND_ABSENT` (11) when the live backend did not answer. No keel script
exits 3: a wrapper that tested `$? -eq 3` after either script must test 10 or
11. `scripts/launch.py` exits `NO_CAPACITY` (12) when the farm did not start
the command and the host had no spare compute. `ExitCode` refuses two members
with one value when the module is imported (`enum.unique`), so every script
that imports the helper stops with a `ValueError` naming both members if a
member you added holds a value keel's members hold: 10, 11 or 12 today, and
the generated table in `docs/guides/limits-and-troubleshooting.md` lists every
one. Give yours another value, then run `make exit-codes`.

### The frontend suites refuse an app they cannot run

With a frontend app present, `make test-fe-unit` and `make test-fe-e2e` exit 2
when `npm` or `node` is missing or an app lacks
`node_modules/.package-lock.json`, naming the app and `make fe-install`,
because a suite that ran nothing does not pass. npm writes that marker
when installation finishes; a non-empty directory without it is
incomplete. `make preflight` and `make fe-browsers` share this guard. Run
`make fe-install` and `make fe-browsers` after the update, before
`make verify`. The update adds the `make test-fe`,
`test-fe-unit` and `test-fe-e2e` entries to config/project.json
`make_targets.effect_proof_skip`, because the effect sweep's fresh clone has
no `node_modules`. Its CI workflow gains a `make fe-browsers` step and a
`make test-fe` step after `make eval`.

### `make verify` scans the history for committed secrets

The update adds `make secret-scan` to `make verify` and a staged secret-scan
hook to `.pre-commit-config.yaml`. An existing project's `make verify` is red,
its `secret-scan` goal exiting 11 (`BACKEND_ABSENT`), until
`make secrets-install` has installed the scanner config pins and recorded it.
Run it once in each checkout after the update, before the next commit: the
commit hook runs only the recorded program, so it exits 11 until then too. The pre-commit hook reads `.pre-commit-config.yaml` on every commit.
A commit every hook passes can still fail `make verify`: no hook checks types or
runs tests, and the `not-checked` line in each commit's output says so.
Run `pre-commit install` once to install both the pre-commit checks and the
commit-msg subject hook in a checkout that predates the subject hook. A finding in history is not fixed by an
exclusion: `docs/guides/limits-and-troubleshooting.md`, "A credential was
committed", is the procedure. The update adds `secret-scan` to
config/project.json `make_targets.effect_proof_skip`, because the effect
sweep's fresh clone has no record, and its CI workflow gains a
`make secrets-install` step and a `make secret-scan` step before `make test`.

### A gate run has one date, and a git failure stops it

The update brings three stricter rules to `make verify`. Each is an exit 2
before any goal runs, and `limits-and-troubleshooting.md` has a row for each
message.

1. **One date.** `scripts/gate_evidence.py` hands every goal the date the run
   began in `KEEL_GATE_RUN_DATE` (config/project.json
   `evidence.run_date.env`), and `child_env.names` gains that name. If you
   keep your own `child_env.names`, the merge keeps your list: check that the
   name is in it, because the gate refuses an `evidence.run_date.env` the
   allowlist does not carry. A gate that runs longer than
   `evidence.run_date.max_age_days` (`1`) days needs a larger bound. Removing
   `evidence.run_date` returns every check to the clock.
2. **git failures.** A project in a repository git cannot read used to run
   its gates as if there were no git. `scripts/gate_evidence.py`,
   `scripts/run_evals.py`, `scripts/trace_requirements.py` and
   `scripts/run_make_target.py` now refuse and quote git's status. A project
   with no repository, or a host with no git, runs as before. A script of
   yours that imports `scripts/git_tree.py` and catches `NoGitError` no longer
   catches a failed git command: that is `GitFailedError`, and it should stop
   your script too.
3. **Symlinks under `evidence.dir`.** A project whose `.evidence` is a symlink
   to another disk is refused. Point config/project.json `evidence.dir` at a
   real directory inside the project.

### A model adapter sends its credential only to a listed host

The update brings config/project.json `models.allowed_hosts`, with
`openai-compatible` mapped to an empty list. An empty list allows no host, so
a project that calls `openai-compatible` must add its endpoint's host before
the adapter will start: `get_model("openai-compatible", ...)` raises a
`ValueError` naming `models.allowed_hosts.openai-compatible` and the entry to
add, and `make eval-live` refuses with exit 2 before any call. Write the
entry as `host`, or `host:port` for a port other than the scheme's default,
in the form `models/README.md` gives. A project that keeps its own `models`
block keeps it through the merge: add the key yourself, because check_X
reads a missing one as an empty list. The adapter also refuses a redirect
now; a `base_url` that answered with one must point at the URL the endpoint
serves from. [ADR-K-0018](../adr/keel/K-0018-model-endpoint-host-allowlist.md)
is the decision.

### Your imports, handlers, comments and shared modules meet new gate tests

The update brings five rules that `make test` holds your own Python to, each
naming the file it fails on, and `limits-and-troubleshooting.md` has a row for
each message.

1. **Layers.** config/project.json `import_layers.order` lists the layers
   bottom to top, and `tests/integration/test_import_layers_gate.py` fails an
   import into a higher layer and a Python file no layer's prefix holds. A
   top-level directory you added is such a file's home: add its prefix to the
   layer it belongs in, in `config/project.json`. A prefix for a directory you
   do not have is skipped.
2. **Shared modules return.** A module another of your modules imports never
   calls `fail` or `finish` outside its entry block;
   `tests/integration/test_exit_gate.py` fails one that does. Raise instead,
   and let the importer's `main` return `report(...)`. Name a module that must
   end the process, with its reason, in
   `import_layers.may_end_the_process`.
3. **Swallowed errors.** `tests/integration/test_swallowed_error_gate.py`
   fails a bare `except:`, and an `except Exception` whose body only passes,
   continues, breaks, or returns or assigns a fixed value such as `None`,
   `-1` or `[]`, unless its `# noqa: BLE001` or `# noqa: E722` gives a reason
   after the codes; a second code is not a reason. A suppression you already
   carry with no reason is red too. A narrow `except` that only passes,
   continues or breaks, or only returns or assigns a fixed value such as
   `None` in place of the error, a `contextlib.suppress(...)` call and an
   `ignore_errors=True` argument warn until config/project.json
   `expiring_tier.expires` and are red after it, unless a `# noqa: DROP001`,
   `DROP002` or `DROP003` on the construct gives a reason.
4. **Change-reporting comments.** `tests/integration/test_change_comment_gate.py`
   fails a comment that opens with a `change_comments.phrases` phrase such as
   `now` or `fixed`. Rewrite it as the reason the code is as it is; add a
   phrase or a directive to the block when your project needs one.
5. **Features rows.** `tests/integration/test_reference_drift.py` derives
   every `tests/integration/test_*_gate.py` and every `scripts/` module that
   a module outside `tests/` imports from your tree, not from keel's file
   list, and fails one with no row in `docs/reference/features.md`. Add a row
   for each of your own under the `Gate tests` or `Shared script modules`
   section; the failure names the file.

check_D also fails `from pkg import _sub` of a private submodule from outside
`pkg/`; import the name `pkg/__init__.py` exports instead.

Rule 2, and the exit gate's rule that a process ends through
`finish(main())`, judge through the expiring tier the section "Your own gate
findings warn until a date" below describes: a finding you record warns until
a date. Rules 1, 3, 4 and 5 fail your own code from the first `make test` after
the update, with no warning period; run `make test` right after the update and
fix each finding they name. `make audit-project` does not preview these
findings: it judges the structure gate's letters, check_D among them, and runs
none of the gate tests.

`make long-scripts` exits 13, `ExitCode.NOTHING_JUDGED`, when no recorded run
carries a duration, which is a fresh clone's state; it exited 1 before, the
status it keeps for a proposal. A caller that read 1 as "nothing recorded"
reads 13.
[ADR-K-0021](../adr/keel/K-0021-imports-flow-up-a-configured-layer-order.md)
is the decision.

### Your config is read through one loader

The update brings `scripts/config_loader.py`, the one reader of
config/project.json, config/practices.json and the variables they declare, and
the config/project.json `config_reads` block. You may meet it three ways.

1. **Default lines on stderr.** A key with a declared default that your
   config/project.json lacks is now named once per process, and the run goes
   on with the default. A project that deleted `evidence.run_date` to switch
   the date channel off sees `[using default] evidence.run_date = null`. The
   exit code does not change. Set the key to silence the line; each defaulted
   key's row in [settings.md](../reference/settings.md) quotes its line, and
   `limits-and-troubleshooting.md` says what each kind of line means.
2. **Exit 14 for a config fault.** A missing or wrong value read by
   `scripts/gate_evidence.py`, `scripts/exit_code_table.py`,
   `scripts/check_practices.py` or `scripts/run_evals.py` exits 14
   (`CONFIG`) where it exited 2. A wrapper or CI step that tested for 2 tests
   for 14 as well. `scripts/check_practices.py` also refuses a
   config/practices.json it cannot parse, where it scanned with no practices
   and exited 0.
3. **Your own direct readers warn until a date.**
   `tests/integration/test_config_reads_gate.py` walks the directories
   `config_reads.roots` names for an open of either config file, or a read of a
   variable the config declares, outside the loader. Its two finding tests
   judge through the expiring tier the next section describes, so a direct
   read is red until `make gate-baseline` records it, and then warns until
   `expiring_tier.expires`. Move such a reader onto the loader before that day:
   `read` the file, then pass `resolve` your own `Key` rows, built with the
   type set `TYPES` and the default in the row. The same test fails a use of
   the environment no variable name can be read from, such as a key held in a
   variable, a copy of the whole environment, or the environment handed to a
   call, under the same rule; a file that does it on purpose goes in
   `config_reads.generic` as `{"reason": "why", "sites": 1}`.
   `sites` is the exact positive count of unjudged environment references.
   A changed count exposes every site in both the config-read and settings-reference gates.

[ADR-K-0022](../adr/keel/K-0022-one-config-loader.md) is the accepted decision.

### Your own gate findings warn until a date

The update brings the config/project.json `expiring_tier` block,
`scripts/expiring_tier.py`, `scripts/expiring_tier_data.py`,
`scripts/record_gate_baseline.py` and the `make gate-baseline` target. Four
gate tests judge their findings through the tier: the two finding tests of
`tests/integration/test_config_reads_gate.py`, and the two of
`tests/integration/test_exit_gate.py` that fail an exit outside the helper and
a shared module that ends the process. Each judges by these rules.

1. **Run `make gate-baseline` once after the update.** Until it runs, a
   finding in your own code is red, and its line names the target. The target
   runs those four gate tests and writes each finding they saw to the file
   `expiring_tier.baseline` names (`config/gate-baseline.json`), stamped with
   `.copier-answers.yml` `_commit`. It ends with one line saying how many
   findings it recorded; a gate test's own output shows only when the run
   could not be used. Commit the file.
2. **A recorded finding warns.** `make test` passes, and pytest's warnings
   summary prints an `ExpiringTierWarning` that names each recorded finding
   and the date. A finding is matched by its file and its message, not its
   line number, so an edit above it does not turn it red. The same rule
   means a recorded finding fixed and a new one of the same rule added in the
   same file still warns; review holds that.
3. **A new finding is red at once.** At the `_commit` the file records,
   `make gate-baseline` refuses to add an entry and writes nothing; the file
   grows only after the next `copier update` moves `_commit`. So fix a finding
   your own change brought.
4. **The file only shrinks.** An entry no finding matches is red, naming the
   entry. Rerun `make gate-baseline`, or delete the entry, once you fix the
   finding. Deleting the file does not reopen it: while git still holds the
   file, `make gate-baseline` refuses and says to restore it with
   `git checkout -- config/gate-baseline.json`.
5. **The grace ends on a date.** From `expiring_tier.expires` every recorded
   finding is red. You may set an earlier date. A date later than
   `scripts/expiring_tier_data.py` `CEILING`, 2027-01-31, is red, and copier
   rewrites that file on every update.

In the template repository, which holds `copier.yml`, there is no tier: every
finding is red, and `make gate-baseline` exits 2. Nothing stops a hand edit of
the baseline or of `scripts/expiring_tier_data.py`; review holds both, and an
edit of the data file shows as a diff on the next update.
[ADR-K-0027](../adr/keel/K-0027-a-project-s-own-code-warns-until-a-hard-date.md)
is the proposed decision.

### Your shell scripts meet the shell gates

The update asks a new question, `shell`, whose default is yes; taking the
default, as `--defaults` does, answers yes. It writes `shell.enabled`, and
the update brings `scripts/shell_gate.py` and four make targets: `make lint`
gains `make lint-sh` and `make fmt-check-sh`, `make verify` gains
`make test-sh`, and the CI workflow gains a `make test-sh` step. Keel installs
none of the tools they run. Answered yes, a project that carries a shell
script (a `shell.script_suffixes` suffix or a `shell.shebang_shells` shebang)
meets three refusals, and `scripts/shell_gate.py` checks them in this order:

1. **The arriving reason is stale.** The update writes `shell.no_scripts`,
   the reason a fresh project has no shell file. Beside a shell file every
   shell target exits 14 naming the files. Set it to `null`.
2. **The scripts have no test.** `make test-sh` exits 13 while no file ends
   in a `shell.test_suffixes` suffix (`.bats`). Add a test for the scripts.
3. **The tools are missing.** `make lint` exits 11 naming the tool
   `shell.linter` or `shell.formatter` names, and `make test-sh` the one
   `shell.test_runner` names. Install it in the interpreter's directory or on
   PATH.

A vendored script goes in `shell.excluded_paths` with its reason instead of
being edited. A project that wants no shell tool answers no
(`--data shell=false`), or sets `shell.enabled` to `false` later: every shell
target then says so and exits 0. The answer switches the tools only: the
exit gate below still judges every shell script, and a project with no shell
script then needs no `shell.no_scripts` reason. Turning shell on later is
that one key, `shell.enabled` `true`: with no shell file and the arriving
reason, `make lint-sh` and `make test-sh` print it and exit 0
(`tests/integration/test_copier_generation.py` runs exactly that). A project with no shell file keeps the
arriving reason and stays green.

Whatever the answer, the update also brings `scripts/exit_codes.sh`, the shell form
of the exit codes, which a shell script sources to end through
`exit "$EXIT_<NAME>"`, `exit_fail` or `exit_passthrough`. It is generated
from `scripts/exit_codes.py`: never edit it, and run `make exit-codes-sh`
after a change to the enum, or `make check-exit-codes` fails. No shell tool
judges it and it needs no `shell.excluded_paths` entry (`scripts/shell_gate.py`
`HELPER_SH`), so it does not make the arriving `shell.no_scripts` reason stale.

### Your Node, Python and runner images come from config

The update brings the config/project.json `toolchain` block,
`scripts/check_toolchain.py` and two gate tests. You may meet them three ways.

1. **`make fe-install` checks Node first.** With a frontend app, it stops
   before npm runs when the major of `node --version` is not
   `toolchain.node_major`, naming both majors. Install that major, or set the
   key to the one your lockfiles were resolved under and commit it.
2. **Your workflows read the versions.** The shipped workflows gain a step
   with id `toolchain` and read setup-node's and setup-python's versions from
   it. `tests/integration/test_toolchain_gate.py` fails a workflow of your own
   that spells a version, or uses a `runs-on` label
   `toolchain.runner_images` does not list, and fails a `toolchain.python`
   below your `layers.backend.python` or `requires-python`. The update asks
   `toolchain_python`, the release it renders into `toolchain.python`, and its
   validator refuses one your `backend_python` does not allow: a project that
   raised its floor answers a release that satisfies it (under `--defaults`,
   pass `--data toolchain_python=<release>`).
3. **Your lockfiles are judged.** `tests/integration/test_frontend_lockfile_gate.py`
   fails a frontend app whose `package-lock.json` is not committed or does not
   record the dependencies its `package.json` names. Run `npm install` in the
   app and commit the lockfile.

### Your CI runs one step list

The update asks a new question, `ci_pipeline`, whose default is `github`;
taking the default keeps the `.github/workflows/ci.yml` you have. The update
brings the config/project.json `ci_pipeline` block, whose `steps` list is
what every CI adapter runs, in order, and
`tests/integration/test_ci_pipeline_gate.py`, which fails an adapter that
runs anything else. The update also adds the line `# keel-adapter: github` to
the top of `ci.yml`. You may meet the change three ways.

1. **You edited `ci.yml`.** The gate fails a step you added, dropped or
   reordered, naming the adapter and both lists. Put the step in
   `ci_pipeline.steps` and in every adapter you ship, or move it to a
   workflow of its own.
2. **You answer `gitlab` or `both`.** The update writes `.gitlab-ci.yml`.
   Its image is `ci_pipeline.gitlab_image` filled from `toolchain`, and the
   default names no real registry, so the job cannot pull until you point the
   key, and the file's `image:` line, at an image that carries both
   toolchains. Answering `gitlab` removes `ci.yml` only when its bytes and HEAD's git mode match
   what keel would render at the ref you generated from, and there are five
   paths:
   - **Unedited, marker line or not.** copier itself deletes it before any
     migration runs, because the new render lacks it, and
     `scripts/jobs/keep_edited_retired.py` leaves it deleted without a word.
     A project generated before the `ci_pipeline` question has a `ci.yml`
     with no marker line, and this is how it goes.
   - **Edited, with the marker line.** The job puts it back, byte-identical,
     and one stderr line says it carries the line, so keel wrote it, and that
     you edited it.
   - **Edited, without the marker line, from before the question.** The job
     puts it back, and its stderr line says the file has no marker line
     because keel wrote it before that line existed, and that the edit is why
     it stays.
   - **Edited, with the marker line removed.** Keel's render had the line and
     yours does not, so the job puts it back and its stderr line says you
     wrote the file or removed that line.
   - **Not keel's file.** The job keeps a `ci.yml` the template you generated
     from did not hold, and its stderr line says keel did not write it. It
     keeps a `ci.yml` that is a symlink or not a regular file, and its line
     says so.

   Every kept line ends the same way: CI runs the file's github steps beside
   the GitLab job until you remove it with the `git rm` command the line
   names.
3. **You wrote your own `.gitlab-ci.yml` before.** An update that does not
   choose gitlab keeps it byte-identical. When the answer you had chose
   `github`, keel never rendered a gitlab file, so the file is yours and the
   job says nothing about it, even if its bytes equal keel's: it reads that
   answer with `--answer-key ci_pipeline` from the answers file your last
   commit holds, which copier has not yet rewritten. When that answers file
   records no `ci_pipeline` answer, the job cannot tell, so it keeps the file
   and its stderr line says `ci_pipeline does not choose gitlab`, never that
   it no longer does. The gate does not judge the file unless it carries the
   `# keel-adapter: gitlab` line. An update that chooses gitlab leaves the file
   conflicted, yours above copier's `=======` line and keel's below it
   (measured with copier 9.19), so resolve it as you would any conflict.

### The comments in `config/project.json` are one line each

Each long `_comment` in `config/project.json` is one sentence that names its
rows in [settings.md](../reference/settings.md). What the comments said is in
those rows, and no setting's value changes. The file a default project receives
is about half its former size.

- **You edited no comment.** The new comments replace the old ones. A value you
  changed merges as before.
- **You edited one of keel's comments.** That line conflicts, once. Take the
  template's comment, and keep a note of your own in a document of yours or in
  a `_comment` of a block you added, because the next change to that comment
  conflicts again.
- **You changed the setting on the line straight after a comment.** v0.3.0 and
  earlier put no blank line between the two, so git reads both changes as one
  and that setting can conflict. Keep your value and take the template's comment.
- **You edited `docs/reference/settings.md`.** Many of its rows grew, so an
  edited row can conflict. Take the template's row, then make your edit again.

A conflict in `config/project.json` stops the migrations. "Finish an update that
stopped" says how to go on.

## Update checklist

An update runs the public steps below in this order; it also retires an old
template-private plan. The task runs while copier renders
the new files, before it merges them into your project; every other row is an
after-migration, run once the merged files are written. A step with a condition
runs only when it holds. `git checkout -- <path>`
brings back a file a step removed, as long as you committed it first.

`--prune` compares bytes (discounting the frontmatter `updated:` value) and
HEAD's git mode against the template at `--from`.
A `.jinja` twin rendered with HEAD's answers takes precedence over its plain
sibling; a twin that cannot render keeps the file.
The job does not evaluate old exclusions: a project-made file identical in
bytes and mode to what the template would render is removed too, even if an
old answer excluded it. It can be restored from the template.
With `--unshipped`, each `--prune` path is a place that stays yours. The job
reads copier.yml `_exclude` at `--from` and in the version being applied, and
judges only what the second lists there and the first did not, so a file you
copied back stays. An entry an answer decides is passed over. A file the
template never held is yours and is not named.
A file with no blob at HEAD is kept because its git mode cannot be judged.
For a top-level directory, `--prune` judges every file before removing anything.
It removes direct `README.md`, `AGENTS.md` and `CLAUDE.md` labels last, only
when every other file and child-directory removal succeeded.
If any file stays (including an edited label, a link or an unreadable file),
it retains present labels and restores each missing label that HEAD holds,
with HEAD's bytes and mode through the job's `_restore` helper.
It never replaces a file or link already at a label path, and never invents
a label HEAD lacks.
Each retained or restored label is named with its reason because `check_B`
needs it; a restoration failure is reported with exit 2.
A directory holding only removable labels is still removed whole.
Nested paths retain per-file pruning, and a second run preserves the same tree.
Directory listing errors fail with the directory named; a nonempty parent
after a failed child listing is reported too.

| Step | When | Effect | Exit | Recovery |
|------|------|--------|------|----------|
| task: `scripts/jobs/restamp_docs.py` | every generation and every update | stamps with the day the `updated:` of every document git would commit (every document where there is no git), in each copy copier renders | 0, 1, 2, 14 | `make restamp-docs`; on 14, repair config/project.json and rerun |
| task: `scripts/jobs/record_shipped_targets.py` | every generation and every update | writes `config/shipped-targets.json`, what keel shipped behind each make target, so the effect proof runs only the targets you changed ([which ones](deterministic-checks.md#which-targets-a-project-proves-again)); it depends on the template version alone, so an update replaces it without a conflict | 0, 1, 2 | make the file it names readable or writable, then run the same copier command again; without the record every target runs |
| `scripts/jobs/keep_edited_retired.py` | every update | keeps an edited copy of a template file the update retires, and names it on stderr; when the template renamed the file (`--carry AGENT.md:AGENTS.md`) or moved it (`--carry CHANGELOG.md:docs/internals/CHANGELOG.md`), merges your edit into the new file instead, with the version you generated from as the base, leaves a conflict on a line both changed, and names both files; when `ci_pipeline` declines an adapter (`.github/workflows/ci.yml` for `gitlab`, `.gitlab-ci.yml` for `github`), removes it only when its bytes and HEAD's git mode match what keel would render (discounting the frontmatter `updated:` value), and otherwise keeps it and names it on stderr with what to do; each `--prune` row below is judged the same way: a path's file is removed only when its bytes and HEAD's git mode match what the template would render (discounting `updated:`), and every other readable file stays, named on stderr; file-read or directory listing errors are failures, exit 2, naming the path and the finish-update command, with the unreadable file left in place | 0, 2, 14 | on 2, resolve each file it names, then run the command it prints, which finishes the update; `git checkout -- <path>` brings back an adapter it removed; on 14, repair config/project.json and rerun |
| `scripts/jobs/keep_edited_retired.py --prune src/frontend/react-vite` | `frontend_stack` is not `react-vite` | removes the stack's files matching the template render in bytes and HEAD git mode and keeps and names any other readable file; read errors fail with exit 2 | 0, 2, 14 | `git checkout -- src/frontend/react-vite` |
| `scripts/jobs/keep_edited_retired.py --prune src/frontend/astro` | `frontend_stack` is not `astro` | removes the stack's files matching the template render in bytes and HEAD git mode and keeps and names any other readable file; read errors fail with exit 2 | 0, 2, 14 | `git checkout -- src/frontend/astro` |
| `scripts/jobs/keep_edited_retired.py --prune src/frontend` | `frontend_stack` is `none` | removes the frontend's files matching the template render in bytes and HEAD git mode and keeps and names any other readable file; read errors fail with exit 2 | 0, 2, 14 | `git checkout -- src/frontend` |
| `scripts/jobs/keep_edited_retired.py --prune .github/workflows/pages.yml` | `frontend_stack` is not `astro`, or `ci_pipeline` is `gitlab` | removes the site workflow when its bytes and HEAD git mode match the template render, else keeps and names it when readable; read errors fail with exit 2 | 0, 2, 14 | `git checkout -- .github/workflows/pages.yml` |
| `scripts/jobs/keep_edited_retired.py --prune .github/workflows/scheduled.yml` | `ci_pipeline` is `gitlab` | removes the nightly review workflow when its bytes and HEAD git mode match the template render, else keeps and names it when readable; read errors fail with exit 2 | 0, 2, 14 | `git checkout -- .github/workflows/scheduled.yml` |
| `scripts/jobs/keep_edited_retired.py --prune api/grpc` | `transports` lacks `grpc` | removes the transport's files matching the template render in bytes and HEAD git mode and keeps and names any other readable file; read errors fail with exit 2 | 0, 2, 14 | `git checkout -- api/grpc` |
| `scripts/jobs/keep_edited_retired.py --prune tests/unit/api/test_grpc_server.py` | `transports` lacks `grpc` | removes the transport's test when its bytes and HEAD git mode match the template render, else keeps and names it when readable; read errors fail with exit 2 | 0, 2, 14 | `git checkout -- tests/unit/api/test_grpc_server.py` |
| `scripts/jobs/keep_edited_retired.py --prune api/edge_nginx` | `transports` lacks `edge_nginx` | removes the transport's files matching the template render in bytes and HEAD git mode and keeps and names any other readable file; read errors fail with exit 2 | 0, 2, 14 | `git checkout -- api/edge_nginx` |
| `scripts/jobs/keep_edited_retired.py --prune containers` | `optional_surfaces` lacks `containers` | removes template-owned files matching the old render in bytes and HEAD git mode, discounting `updated:`, and keeps and names edited or project-authored files plus direct labels when any file stays, restoring missing HEAD labels without overwriting existing paths; labels are removed last, after all other removals succeed; read or restoration errors fail with exit 2 | 0, 2, 14 | `git checkout -- containers` for removed files; review files it keeps |
| `scripts/jobs/keep_edited_retired.py --prune src/backend/showcase` | `showcase` is off | removes the read model's files matching the template render in bytes and HEAD git mode and keeps and names any other readable file; read errors fail with exit 2 | 0, 2, 14 | `git checkout -- src/backend/showcase` |
| `scripts/jobs/keep_edited_retired.py --prune api/rest_fastapi/showcase_api.py` `scripts/jobs/export_showcase_static.py` `scripts/jobs/build_llms_txt.py` `tests/unit/backend/test_showcase.py` `tests/integration/test_showcase_content_scan.py` `tests/integration/test_showcase_repo.py` `tests/integration/test_showcase_api.py` `tests/integration/test_showcase_live_levels.py` `tests/e2e/test_showcase_journey.py` `docs/guides/showcase-site.md` | `showcase` is off | removes each showcase file matching the template render in bytes and HEAD git mode and keeps and names any other readable file; read errors fail with exit 2 | 0, 2, 14 | `git checkout -- <path>` |
| `scripts/jobs/keep_edited_retired.py --prune wiki/llms.txt` `wiki/llms-full.txt` | `showcase` is off | keeps and names each file: the template never held them, a project builds them | 0, 2, 14 | `git rm <path>` for each file it names |
| `scripts/jobs/keep_edited_retired.py --prune tests/integration/test_copier_generation.py` `tests/integration/test_copier_generator_contract.py` `tests/integration/test_copier_update.py` | every update | removes each of the template's tests that a project generated before they were excluded still has, unless the project changed it, and names a file it keeps | 0, 2, 14 | `git rm <path>` for a file it names |
| `scripts/jobs/keep_edited_retired.py --prune playbooks` | every update | the template no longer ships `playbooks/`: keeps and names each playbook copy and lock a project synced there, and keeps the directory's labels beside them; a project with no copy has nothing left | 0, 2, 14 | `git rm -r playbooks`, or add `playbooks` to config/project.json `structure.extra_toplevel` to keep the directory |
| `scripts/jobs/keep_edited_retired.py --unshipped --prune tests` | every update; it acts on the one that comes from a version that still shipped a file below `tests` that this one leaves out | removes each test of keel's own tools, and each helper only they use, that matches the template render in bytes and HEAD git mode, keeps and names one you changed, and leaves your own tests alone, unnamed; a test you copy back later is never removed | 0, 2, 14 | `git checkout -- <path>` for a removed file; for one it names, "Tests of keel's own tools" |
| `scripts/jobs/declare_no_app.py` | every update | when the update introduces `layers.app` for a composition root the project removed, sets it to `null` and declares the smoke marker and run target that need it | 0, 1, 2, 14 | on 1, make the edits its message names by hand; on 2 over a conflicted file, resolve each file it names, then run the command it prints, which finishes the update; on 2 otherwise, git could not read the pre-update manifest; on 14, repair config/project.json and rerun |
| `scripts/jobs/keep_edited_retired.py --carry AGENT.md:AGENTS.md --carry CHANGELOG.md:docs/internals/CHANGELOG.md --list-carried` | every update | writes nothing; names on stderr each file the first row carried to its new name, and whether that file holds a conflict, so the names stand beside the conflicts the next rows list | 0, 2, 14 | on 0, resolve each conflict it names; on 2, resolve each file it names, then run the command it prints, which finishes the update; on 14, repair config/project.json and rerun |
| `scripts/jobs/stamp_docs.py` | every update | gives each governed document of the project that has no `schema:` line the stamp the template ships, as the first frontmatter key, and names a document it cannot stamp (a `schema:` value check_A does not know, no frontmatter block, a conflict hunk) on stderr | 0, 1, 2, 14 | on 1, correct the `schema:` line it names, then `python3 scripts/jobs/stamp_docs.py`; on 2, resolve each file it names, then run the command it prints, which finishes the update; on 14, repair config/project.json and rerun |
| `scripts/jobs/resolve_stamp_conflicts.py` | every update | settles a sole frontmatter date hunk to the later date, or inserts the template's leading schema line above the project's edited first key; rebuilt sides must match Git’s merge outputs from stages 2/1/3, retaining clean changes, and refusals are named on stderr | 0, 2, 14 | on 0, resolve each conflict it names; on 2, resolve each file it names, then run the command it prints, which finishes the update; on 14, repair config/project.json and rerun |
| `scripts/jobs/restamp_docs.py` | every update | restamps the documents the update changed | 0, 1, 2, 14 | on 1, fix each stamp it names, then `make restamp-docs`; on 2, resolve each file it names, then run the command it prints, which finishes the update; on 14, repair config/project.json and rerun |

Every after-migration that is a script first checks the files it imports, and
the fixed project files those modules declare reading (`PROJECT_READS`, read by
`scripts/jobs/conflict_guard.py`), for conflict markers, and stops with exit 2
naming each one and the command that finishes the update; copier runs no
migration after it. The one exception is a conflict in `scripts/exit_codes.py`
itself: the migration names it the same way and then stops with exit 1 on the
helper's `SyntaxError`, because the helper is what would have exited 2.

## Finish an update that stopped

When a migration stops over a conflicted file, copier has already written the
new files and the new `_commit` into `.copier-answers.yml`, and it runs no later
migration. The project is half updated, and its tree is dirty. The refusal ends
with the command that finishes the update, under the interpreter copier runs
with, which has the YAML and Jinja libraries the command needs:

```bash
/path/to/copiers/python scripts/jobs/finish_update.py
```

1. Resolve each file the refusal names, by hand, and `git add` it.
2. Run the command the refusal prints. It reads the answers file in your tree
   and at `HEAD`, checks out the template at the commit the update reached, and
   runs that version's after-migrations in the update checklist's order, as
   copier would. The template is the `_src_path` HEAD's answers record, never one an edit of
   your answers file names: a work-tree `_src_path` that differs is refused,
   naming both through `config_loader.shown`, which hides values containing
   `@`. Source values and underlying git, YAML, render and step errors use
   the same redaction helper. Pass `--template <path to a clone of the template>` when the
   `_src_path` HEAD records no longer resolves, or when the update really came
   from another source; it refuses until you do.
   `--dry-run` lists the commands and runs none.
3. A step that still fails stops it with exit 2, naming the step: fix what that
   step names, then run the command again. Running it twice changes nothing
   the first run did not.
4. Review the changes, then commit them. The command never stages, commits or
   edits the answers file.

Do not commit and run `copier update` again instead. The commit records the
new `_commit`, so copier sees nothing left to update and never runs the
migrations it skipped. If you already committed, undo that commit and keep its
changes with `git reset --soft HEAD~1`, then run the command.

The command exits 2 without running any step when there is no update to
finish (the answers file records the commit `HEAD` does), when `HEAD` holds
no answers file, and when the template
uses something it cannot replay as copier does: `_envops`,
`_jinja_extensions`, another answers file, a migration key other than
`command` and `when`, or a name the migration renders that it does not supply.
In those cases, run the migrations by hand from the template's `copier.yml`.
`tests/integration/test_finish_update.py` holds each of these to its exit.

Every read made during an invocation uses the same manifest refusal path,
including reads after `--today` or SOURCE_DATE_EPOCH supplied the date and
reads in the copier jobs' entry guards. A refused existing
config/project.json gives one stderr line naming the file: exit 2 for a
merge-conflict hunk, or 14 for an unreadable file, invalid UTF-8, empty text,
`null`, a non-object, a repeated key or invalid JSON. Repair the named file,
then rerun the command. An absent manifest keeps each command's previous
exit and message. The two Stop hooks under `scripts/hooks/` keep exit 14 for
a hunk unless invoked with `--execute`. The API and MCP entries use the
loader's classification before serving.

## How keel proves an update works

Before a release is pushed, keel checks that the projects it generates pass
their own gate, fresh and after an update. In the keel template checkout,
`make canary` runs `scripts/canary.py`. In a generated project, `make canary`
prints the command to run in the template checkout and exits 2, because a
project has no template to render. `make verify` never runs the canary:
`tests/integration/test_canary_wiring.py` fails a `verify` recipe that names
it.

The canary snapshots the checkout as it stands, with its uncommitted and
untracked files, and builds two projects from the snapshot for each answer set
config/project.json `canary.answer_sets` lists. Each key of a set must be a
question copier.yml asks: copier ignores any other key and renders that
question's default, so the canary refuses such a key with exit 14 before it
renders anything.

1. **fresh**: `copier copy` of the snapshot, committed in a new git repository.
2. **update**: `copier copy` of the previous release tag, committed, then
   `copier update --conflict inline` to the snapshot with the set's answers
   given again, committed, so a question the tag did not ask takes the set's
   answer and not its default. The previous release is the newest dated
   `## [X.Y.Z]` heading of `docs/internals/CHANGELOG.md` whose tag exists and is a strict
   ancestor of `HEAD`, so a run on a commit that already carries the new tag
   updates from the release before it. With no such tag the
   canary exits 2 before it renders anything; `CANARY_FLAGS="--path fresh"`
   runs the fresh path alone.

Each project then runs `make fe-install` and `make fe-browsers`, which exit 0
when the project's Makefile `FE_APPS` names no frontend app, `make secrets-install`,
and then its own `make verify`. A step that runs past
`canary.step_timeout_minutes` is killed and fails. Each set and path prints one
line:

```text
default update fe-install fail /path/.canary/all-both/default-update.log 212s
skeleton fresh verify pass /path/.canary/all-both/skeleton-fresh.log 404s
```

The six fields are the answer set, the path, the last step the project
reached, `pass` or `fail`, that project's log, and the elapsed seconds. The
step says what failed:

| Step | A `fail` there means |
|------|----------------------|
| `copy` | copier could not render the snapshot or the tag with the set's answers |
| `commit` | git could not initialise the project or commit it |
| `update` | `copier update` failed, or it left a path git lists as unmerged or a file holding a conflict hunk |
| `fe-install` | `scripts/check_toolchain.py node` refused the Node major, or npm could not install a frontend app |
| `fe-browsers` | the browser the end-to-end suites drive could not be installed |
| `secrets-install` | `scripts/install_scanner.py` could not fetch the pinned secret scanner release, its sha256 differed from the pin, or this platform has no pinned archive |
| `verify` | the project's own `make verify` is red; every `pass` line names this step too |

A passing project is deleted. A failing one is kept at
`<scratch root>/<run>/<set>-<path>`, named on stderr with the last 60 lines of its log, the whole log beside it,
and the run exits 1 naming each kept project. Every set runs even after one
fails. The scratch root is config/project.json `canary.scratch_root`, `.canary`
in the checkout, which git ignores; `KEEL_CANARY_SCRATCH` moves it, for
example onto a farm node's local disk. The canary refuses a scratch root under
the system temporary directory, and one inside the checkout that git does not
ignore.

To rerun one failed project, run
`make canary CANARY_FLAGS="--set <set> --path <path>"`. Its run directory is
`<set>-<path>`, not the `all-both` of a full run, so the project kept by the
full run stays. A run replaces its own run directory, so a second run with the
same flags deletes the project the first one kept.

Each line costs a whole project `make verify`. With keel's two answer sets,
measured on the farm on 2026-10-17 with one job per set and
`canary.workers` 1, each project took 404 to 494 seconds and the whole canary
about 31 minutes. That is why the canary runs at three points and no other:
CONTRIBUTING.md's Release steps run it before the push,
`.github/workflows/canary.yml` runs it weekly and on demand, and a maintainer
runs it by hand. The astro frontend stack is in no answer set, so no canary
renders it; `tests/integration/test_frontend_lockfile_gate.py` checks its
lockfile without installing it.

`tests/integration/test_canary_wiring.py` holds this section to the canary: the
step table names each step a line can report as failed and no other, the
example lines have the fields the canary prints, and the section names the
answer-set key and the scratch variable.
