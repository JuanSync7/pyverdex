---
schema: keel-doc/1
title: Config
kind: config
layer: n/a
status: template
owner: TBD
public_api: none
tags: []
summary: Committed configuration defaults and examples (no secrets).
id: config-readme
created: 2026-06-17
updated: 2026-12-27
visibility: internal
canonical: true
---

# Config

Committed configuration defaults and examples (no secrets).

Commit runtime defaults (`default.*`, `*.example.*`) and committed governance
manifests (`project.json`, `practices.json`, generated `*.schema.json`) — never
secrets, which live in `*.local.*` or `.env` (gitignored). Nothing in the
template loads a `.env`: export its variables yourself. No loader for the
example TOMLs ships: they are a pattern for the one your `app/` layer writes,
and nothing in the template reads them. The checker reads the manifests
(CONVENTIONS §15).

A generated project also holds `shipped-targets.json`, what keel shipped behind each
make target. Copier writes it on every generation and update; commit it and never edit
it (`docs/guides/deterministic-checks.md`, "Which targets a project proves again").

`practices.json` is the vendor-neutral registry of the coding practices Keel
promotes (gate/advisory/doc, universal/domain) — read by path, never imported.
See `docs/guides/coding-practices.md`.

`evidence/gate-record.schema.json` is the typed, versioned shape of the
record a gate writes; `scripts/gate_evidence.py` finds it through
`project.json` `evidence.schema` and stamps its `schema_version.const` into
every record. It is written by hand, not generated, and a field it does not
name is an error (`additionalProperties: false`).

`evals/eval-case.schema.json` is the shape of one eval case, one line of a
suite in `project.json` `evals.dataset_dir`. `evals/_dataset.py` holds every
rule it states by hand, and `tests/integration/test_evals_schema.py` proves
the parser and the schema accept and refuse the same cases. Its
`schema_version.const` is the only owner of the case format's version:
`evals/_config.py` reads it from here. It is written by hand.

`evals/eval-report.schema.json` is the shape of the report
`scripts/run_evals.py` writes to `project.json` `evals.report_dir`. Its
result, reason and outcome enums are held equal to the vocabularies in
`evals/_report.py` by `tests/integration/test_evals_schema.py`, and its
`schema_version.const` is the only owner of the report format's version. It
is written by hand.

`document_frontmatter/document-frontmatter.schema.json` is the one definition of
the frontmatter a governed document opens with: its keys, which are required, the
known `schema:` stamps and the `form`, `layer` and `visibility` words.
`project.json` `document_frontmatter.schema` names it. check_A does not read it,
so that it can judge a tree whose config is broken;
`tests/unit/scripts/test_document_frontmatter_owner.py` holds the two equal. Kinds
and statuses stay in `scripts/document_kinds_data.py`. It is written by hand.

`tool_spec/tool-spec.schema.json` is the shape of the keys a tool spec
(`agents/**/*.tool.md`) adds to a governed document: which are required and
the `tool_effect` vocabulary. `scripts/check_structure.py` check_F finds it
through `project.json` `tool_spec.schema` and holds every spec to it; the
file's `tool_effect` enum is the only owner of the vocabulary, and a missing
or malformed file is an error naming that key. It is written by hand. Its
`x-format-version`, `keel-tool-spec/1`, is the version every tool spec follows;
a spec's own `schema:` line names the document frontmatter's version.

`module_header/module-header.schema.json` is the shape of a module header, the
`key: value` lines of a Python docstring or of a shell file's opening comment
block: the nine keys the parser reads, the `effect` words and the `rerun` words.
`scripts/check_structure.py` check_O and check_V find it through `project.json`
`module_header.schema`; its `properties` names, its `effect` enum and its `rerun`
enum are the only owners of those three things, and a missing or malformed file
is an error naming that key. It is written by hand. Its `x-format-version`,
`keel-module/1`, is the version every module header follows; no module carries a
line for it.

`project.json` `format_owners` lists the eight formats whose definition must
live in one file (`scripts/format_owners.py` `FORMATS`): each is under `owners`,
mapped to the config key that holds its owner file's path, or under `reasons`,
mapped to why it has none yet and where its definition lives now. Never both,
never neither, and no two formats share a file;
`tests/integration/test_format_owners_gate.py` holds the list to that. It judges
where a definition lives, not what the file says.

`own-hosts.example.json` is the twin of the git-ignored file
`project.json` `launcher.own_hosts_file` names (`config/own-hosts.local.json`):
a copy lists fnmatch patterns for the hosts that are one person's own, and
`scripts/launch.py` runs a long script as normal only on a host one of them
matches. It ships placeholder names only, because a host name is never
committed; with no local copy every host counts as shared
(`docs/adr/keel/K-0020-shared-compute-launcher.md`).

`traceability/matrix.schema.json` is the shape of the matrix
`scripts/trace_requirements.py` writes to `project.json`
`traceability.matrix_path`; the command finds it through
`traceability.matrix_schema`. Its verdict, finding-kind, state and result
enums are held equal to the vocabularies in `scripts/traceability.py` by
`tests/integration/test_requirement_traceability.py`, and its
`schema_version.const` and string bounds are the only owners of the matrix
format's version and of how long an id or a reason may be: the command reads
them from here. It is written by hand.
