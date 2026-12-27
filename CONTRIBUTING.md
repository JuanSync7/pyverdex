---
schema: keel-doc/1
title: Contributing
kind: doc
form: guide
layer: n/a
status: template
owner: TBD
summary: How to add code/tests/docs without breaking the structure.
id: contributing
created: 2026-06-17
updated: 2026-12-27
visibility: internal
canonical: true
---
# Contributing

Work in the repo's development loops (test-first, bounded convergence,
end-to-end coverage) **and solve the general case, not the specimen in front of
you**; the playbooks are `docs/guides/dev-loops.md` and
`docs/guides/generic-solution.md`, and the rules are CONVENTIONS §17–§18. The
steps below are that discipline applied to one change:

1. Read `CONVENTIONS.md`.
2. New package → add `__init__.py` with `__all__` (check_C). New top-level
   directory → make it a CONVENTIONS §2 row or declare it in
   `config/project.json` `structure.extra_toplevel`, and add a `README.md` and
   a `CLAUDE.md` (check_B); a new directory directly under `agents/` (an
   agent, §13, or the shared `agents/tools/`, §10) needs the same two files. Private modules are `_underscore`d.
3. New public symbol → re-export it from the package `__init__.py`.
4. New `src/` module → write the mirrored `tests/unit/...` test **first**
   (red), then the code (green), then refactor with the suite green.
5. New behavior across components → add a `tests/integration` or
   `tests/e2e` scenario and (if user-facing) a `test-docs/` plan entry.
6. Making a failing eval/golden/case pass → fix the **general rule or the
   generator**, not the instance: don't hardcode the expected output, branch on
   the specimen, or paste a golden datum into `src/`. Run `make advise` for an
   advisory pass that flags answer keys (distinctive literals that are both a
   test's expected value and hardcoded in `src/`); it never fails the build —
   the gate stays `make verify`. Genuine data belongs in a `*_data.py` registry;
   an intentional literal is annotated `# generic-ok: <reason>`. (CONVENTIONS §18.)
7. New setting (a JSON key, copier question, make variable, environment
   variable or command-line flag) → add its row to
   `docs/reference/settings.md` in the same change;
   `tests/integration/test_reference_drift.py` fails until it has one.
   A new feature of a derived shape (a check letter, make target, checker
   script, copier job, gate test, scripts module another module imports,
   agent, MCP server, model or runtime adapter, workflow or skill) gets its
   row, with its limits, in `docs/reference/features.md`;
   the same test fails until it has one.
8. Run `make verify` (the full gate) — or at least `make lint test` — before
   pushing; treat green as the definition of done, not your own assessment.

When a gate refuses you, `docs/guides/limits-and-troubleshooting.md` lists every
waiver, every exit code the gate's scripts return and the common fixes; when you
generate, adopt or update a project, `docs/guides/generate-and-upgrade.md` lists
each step `copier update` runs and how to recover from it.

## Release

A release follows [ADR-K-0016](docs/adr/keel/K-0016-release-order-tag-before-verify.md),
which replaces the order in decision 4 of
[ADR-K-0009](docs/adr/keel/K-0009-release-identity-and-the-tag-ordering-rule.md).
`tests/integration/test_release_identity.py` fails `make verify` while a dated
version heading in `docs/internals/CHANGELOG.md` has no matching tag, so the tag comes first:

1. In keel, run `python3 scripts/assemble_fragments.py --release <version> --date <YYYY-MM-DD>`
   to rotate the entry files into `## [<version>] — <YYYY-MM-DD>`, open an empty
   `[Unreleased]`, and delete the consumed entries. It refuses an existing
   version, malformed version or date, and an empty release before writing.
   A generated project edits its own changelog by hand.
   check_Q holds its headings to the [configured grammar](docs/guides/deterministic-checks.md#the-checks).
   Update every version
   checkout line and commit the changelog and entry deletions together.
   ADR-K-0016 lists those lines for the keel template itself. In keel, also
   drop `--vcs-ref HEAD` from the `copier copy` commands of `README.md`, the
   generate guide and their `.jinja` twins:
   `tests/integration/test_canary_wiring.py` fails them once the new tag exists. The assembler
   never tags. Each file publication is atomic.
   Every mode refuses an entry whose complete line run appears in the newest
   dated section, naming every matching file and the released version.
   If that refusal appears after an interrupted release, delete the listed
   entry files: their text is already released. Then rerun the assembly.
2. Tag that commit locally: `git tag -a v<version> -m "v<version>"`.
3. Run `make verify`.
4. In the keel template, run `make canary` too, through
   `python3 scripts/launch.py -- make canary`, which sends it to the farm
   `config/project.json` `launcher.farm.adapter` names and sizes the job from
   its `launcher.long_scripts` entry: it renders each
   `canary.answer_sets` set fresh and as an update from the release before
   this tag, and runs that project's `make verify`. A generated project's
   `make canary` is a stub that exits 2, so a project skips this step.
5. On green, push both together: `git push --atomic origin main v<version>`.
6. On red, `git tag -d v<version>`, fix, commit, and go back to step 2.
