---
schema: keel-doc/1
title: "ADR-K-0031: a packaged copy of the child-environment helper, written and verified by keel, is how src/ code reaches the allowlist"
kind: adr
layer: n/a
status: accepted
owner: TBD
tags: [adr, gate, template, child-env]
summary: "Code under src/ that starts a child process cannot import scripts/child_env.py once the project is installed, because scripts/ is not a package of the wheel. A project declares packaged_child_env.path; scripts/child_env_copy.py writes six files there, three of them byte for byte the live helpers, and verifies them with one function that check_X reuses. check_X accepts the import name derived from the path only while that verification is clean. The helpers learn to share no module name with their live originals. A real build of the wheel is left to the adopting project's non-editable install."
id: docs-adr-0031-a-packaged-copy-of-the-child-environment-helper
created: 2026-12-03
updated: 2026-12-25
visibility: internal
canonical: true
---

# ADR-K-0031: a packaged copy of the child-environment helper, written and verified by keel, is how src/ code reaches the allowlist

**Status:** accepted 2026-12-08 by the maintainer. It edits no other ADR: [ADR-K-0012](K-0012-child-process-environment-allowlist.md)
still decides what a child receives, and the declaration is read through the one
loader of [ADR-K-0022](K-0022-one-config-loader.md). Its make targets carry the
labels of [ADR-K-0011](K-0011-make-target-effect-labels.md).

## Context

A project that ships a product under `src/` and starts child processes there
needs `build_child_env`. The helper lives in `scripts/`, which is not a package
of the wheel, so an installed product cannot import it. The reporting project
copied the helper into its package by hand; the copy then drifted from the live
file, and check_X could not tell a faithful copy from a stand-in that returned
the parent's whole environment.

## Decision

- **Keel writes the copy.** `packaged_child_env.path` names a directory inside
  an `import_layers.search_roots` entry. `scripts/child_env_copy.py` writes six
  files there: `__init__.py` and `scripts/__init__.py` generated,
  `scripts/child_env.py`, `scripts/config_loader.py` and
  `scripts/module_identity.py` byte for byte the live files, and
  `config/project.json`, a frozen subset of the manifest.
- **The frozen subset must give the same policy.** The writer refuses a subset
  whose `child_env_policy` differs from the live manifest's, so a dropped key is
  refused, not shipped.
- **One verification serves the writer and the gate.** `inspect` names each
  missing, stale or extra file. `--check` and check_X both call it, so the gate
  cannot accept what the writer would refuse.
- **check_X accepts a name only while the copy verifies.** The derived names are
  the import name and the import name followed by `.scripts.child_env`. A
  relative import of the copy stays a finding, because its origin cannot be
  read. A stand-in at the declared path fails verification.
- **The live helpers claim no name for the copy.** `module_identity` registers
  a dotted name only under `scripts`, and `child_env` loads the sibling loader
  by file path under its own package's name when its package is not `scripts`,
  so the live files and the copy keep their own identity in either load order.
- **The writer deletes nothing.** An entry it did not write is reported by name.
- **A link is never followed.** Every directory and file on the destination side
  must be itself: each component of the declared path below the real checkout
  root, the declared directory, the folders under it and the six files. A link
  is a fault of its own kind in `inspect`, so `--check` fails, check_X names
  nothing, and the writer refuses before its first write and tells the owner to
  remove the link by hand. A checkout reached through a linked path is judged
  below its own root and keeps working. A path Python would rename on import
  (one not in NFKC form) is refused, because the derived name would differ.
- **A call through the copy may not pass `root`.** The copy stays byte for byte
  the live helper, so its `build_child_env` keeps the parameter. Without `root` it
  reads the frozen file beside it, which verification holds equal to the live
  policy; with `root` it reads the `config/project.json` at that root, an
  allowlist nothing verified. check_X therefore reports a call through a
  derived name that can pass it (the keyword, a third positional argument, a
  `*` or `**` splat). The live names are not tightened here.
- **The template declares no copy.** `packaged_child_env.path` is empty in keel,
  and a path under `tests/` or `scripts/`, a search root at or inside the
  declared directory (to keep the copy out of additional import search paths),
  a second home for the import name, a name an earlier search root shadows or
  a directory that would import under a live name is refused.
- **A live name is one keel's own code imports.** They are `scripts` and each
  copied module, `child_env`, `config_loader` and `module_identity`, bare or
  under `scripts.`; `child_env_copy.LIVE_NAMES` derives them from the copied
  list. Under one of them check_X would take the copy for the live helper, or
  the live helper would find the copy where it looks for its loader. The rule
  holds below every search root that holds the directory, not only the one the
  import name is derived from.
- **A search root is read twice.** `shape_refusals` reads each
  `import_layers.search_roots` entry as written with its dot parts folded, and
  by its real location under the checkout, so a `./` spelling and a link are
  judged by what they reach. The import name is derived from the folded form.
- **A search root must be a plain relative entry.** While a copy is declared,
  an entry that is absolute or has a `..` part is refused. Folding `..` on paper
  differs from the file system when a link stands before it, and a reader that
  joins an absolute entry to the checkout gets the entry alone, so neither can
  be judged for where it leads.

## Consequences

- The frozen file ships through `[tool.setuptools.package-data]`. A static test
  holds the line in both pyproject twins. A real wheel build is not run here,
  because setuptools is not a declared test dependency; the reporting project's
  non-editable install is the proof, and a build that leaves the file out makes
  every child start refuse.
- Keel's own gate never runs a real declared copy: it proves the writer, the
  verification and check_X on planted projects.
- A path outside a search root has no derived name, and a general search-root
  resolver for imports is left to queue row 253.

## Alternatives considered

- **Move the helper into `src/` and import it from `scripts/`.** The template's
  scripts would then depend on a product package, which inverts the layers.
- **Let a project copy it by hand.** That is the drift the reporting project met.
- **Accept any import ending in `build_child_env`.** A stand-in would pass.

## Scope cuts

- No wheel build, no generalised resolver of search-root imports, no automatic
  removal of a stale file or a link, no `root` rule for the live names (queued
  for the owner) and no check of `__pycache__`.
- check_X judges source text. It cannot see an `__init__.py` of a parent package
  that rebinds the copy's name to another object; the same holds for the live
  names today, where `from scripts import child_env` is accepted on text alone.
- The derived names are accepted for every scanned caller, not only code under
  the declared directory's search root; that widens nothing while the frozen
  policy equals the live one, which verification asserts.
- The declaration is judged against `import_layers.search_roots` as the tree
  stands when the gate runs. A path entry the manifest does not list
  (`PYTHONPATH`, a `.pth` file), a link made after the gate ran, a file system
  that folds case, and another file or link in the tree that carries a live
  name are not judged.
- A search root that is a link to another search root makes the written copy
  its own second home, so the gate refuses it once the writer has written it.
- The lock in `child_env` holds callers of its own load. A thread that imports
  the loader by an import statement while another thread is loading it can
  still see it half-run, as it could before this decision.
- `__pycache__` under the declared directory is not verified, as the live
  `scripts/__pycache__` is not; ADR-K-0012 is defence in depth, not a sandbox.
- The package-data line ships any `config/project.json` that sits inside a
  package, not only the frozen one.
