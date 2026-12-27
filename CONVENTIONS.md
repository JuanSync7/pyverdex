---
schema: keel-doc/1
title: Conventions
kind: doc
form: reference
layer: n/a
status: template
owner: TBD
tags: [conventions, frontmatter, taxonomy]
summary: Single source of truth for labeling (frontmatter) and the directory taxonomy.
id: conventions
created: 2026-06-17
updated: 2026-12-27
visibility: internal
canonical: true
---
# Conventions

This file defines **how files are labeled** and **what each directory
means**. It is the contract that `README.md`/`AGENTS.md` files and coding
agents follow. If you change the scheme, change it here first.

## 1. Frontmatter (labeling for sort/route)

Every Markdown doc (`README.md`, `AGENTS.md`, design docs, specs) starts
with a YAML frontmatter block, except the one-line `CLAUDE.md` import file
(§5) and a `CHANGELOG.md`, where the block is optional. This is what lets
tools, agents, and humans sort and route files without reading the body.

```yaml
---
schema: keel-doc/1                   # which version of this format the file is written in; the FIRST key
# --- human core (for humans sorting/routing files) ---
title: Backend                       # human title
kind: package                        # see KINDS below
layer: backend                       # see LAYERS below
status: stable                       # draft|stable|deprecated|template (ADRs: proposed|accepted|superseded)
owner: team-or-person
public_api: src/backend/__init__.py  # the boundary file, or "none"
tags: [server, domain]
summary: What this file is for, in one sentence.
# --- corpus core (for the company "one brain": ingest/dedup/age/govern) ---
id: backend                          # stable, unique; keep it when you move the file
created: 2026-06-14
updated: 2026-06-14
visibility: internal                 # public | internal | confidential | restricted
canonical: true                      # true = authoritative; or a path/id to the source of truth
---
```

A frontmatter block opens only when its first line is exactly `---` after
trailing whitespace is stripped, as `scripts/corpus_level.py` `opens_frontmatter`
decides for every reader. The closer follows the same rule; `----`, `---x`
and indented dashes are content. `check_A` reports a leading byte-order mark,
a duplicate top-level key of any name and any quoted top-level key with the
file, line and repair. A byte-order mark does not exempt a document selected
by its keys: selection reads those keys as if the mark were absent.
The stamp writers refuse duplicate `updated:` keys. In governed files the
restamp writer also refuses every quoted or duplicate top-level key and a
leading byte-order mark.
Stamp writers and the freshness reviewer name a stamped file and its reason
when it carries a byte-order mark or a quoted or repeated `updated` key,
whether or not `check_A` governs it. The stamp conflict resolver refuses the
last two and keeps a byte-order mark as it is. A stamped file carries a frontmatter
`updated` key in any of those spellings.

**KINDS:** `DOCUMENT_KINDS` in `scripts/document_kinds_data.py` is the one
registry of shipped kinds, allowed folders, per-kind status lists and the
defence-record obligation for `design` and `spec`.
`check_A` derives its kind and status membership errors from that registry.
`tests/integration/test_document_kinds_gate.py` binds each governed document to
its kind's folders and statuses under the `document-kind-home` expiring-tier
check. Unknown kinds and zero governed documents fail.
Folder entries include descendants; `.` means root files only and `**` means
every folder. The `doc` row takes every folder, so a
directory a project declares can hold a plain document. check_Y retains the ADR number-space and folder rule.
A project adds its own kind through `config/project.json` `document_kinds.extra`:
`{"project-note": {"homes": ["docs/notes"], "statuses": ["open", "closed"]}}`.
Each row requires nonempty, unique home and status lists. Project homes are
canonical relative folders or `.`, and `document_kinds.extra_homes` adds such
folders to a shipped kind: `{"design": ["docs/plans"]}`. Names and statuses are lowercase words
joined by hyphens. A shipped kind cannot be rebound, even to an identical row.
The loader's `KEYS` row validates the extension; the gate also judges project
kinds outside the usual governed folders. Status transitions belong to
`tests/integration/test_status_transition_gate.py`.

`form` describes a document's purpose, is required on `kind: doc` and forbidden on other kinds, and takes its closed values from `FORMS` in `scripts/check_structure.py`, enforced by `check_A`.

`schema` names the version of this frontmatter format the document is written in, as one value `family/n`: the family is `keel-doc` and `n` is a plain integer without leading zeros. It is required on every document `check_A` governs and is written first. A project's own edit of `updated:` merges beside it without a conflict unless `updated:` sits directly beside the stamp. Adjacent edits share a hunk, which `scripts/jobs/resolve_stamp_conflicts.py` leaves for the project to resolve. A project's edit of its first key also shares a hunk with the stamp: `scripts/jobs/resolve_stamp_conflicts.py` keeps both lines, the stamp first, only when the file's sole hunk is the template's base lines plus one leading schema line, the project frontmatter has no schema key, stage 1 exists, and both rebuilt sides match Git's merge outputs from stages 2/1/3; it names every refused file for the project to resolve. `check_A` gives a separate error for each fault: the key is missing, the value is not of the form `family/n`, the family is not `keel-doc`, the version is not in `KNOWN_DOC_VERSIONS` beside `REQUIRED_KEYS` in `scripts/check_structure.py`, any top-level key is written quoted, or any top-level key is written twice. The number moves only when the format's fields change, and a file moves to the new one when it is next edited, so `check_A` holds a set of known versions. `scripts/jobs/stamp_docs.py` is the one writer of the stamp. It is not for Python docstring headers, tool specs or JSON records, which keep their own labels.

The one definition of these keys, the known `schema` versions and the `form`, `layer` and `visibility` words is `config/document_frontmatter/document-frontmatter.schema.json` (`config/project.json` `document_frontmatter.schema`). `check_A` keeps its own copy, and `tests/unit/scripts/test_document_frontmatter_owner.py` fails when the two differ.

**LAYERS:** `frontend` `backend` `shared` `app` `cross-cutting` `n/a`.

### Corpus core fields (the "one brain" reads these)
These exist so a single company-wide retrieval/agent layer can ingest
every doc without producing garbage. Each one fixes a real corpus
failure mode:

| Field | Values | Why the brain needs it |
|-------|--------|------------------------|
| `id` | stable slug, unique | cite/track a doc across renames & moves (path is not stable) |
| `created` / `updated` | calendar dates, bare `YYYY-MM-DD` (no quotes, no trailing comment) | rank by recency; flag stale content. Check A refuses any other value, a placeholder included. `updated` means *touched*: never earlier than the author date (`%as`) of the file's last commit, and today's date when the file is modified — gated by `tests/integration/test_doc_freshness.py` (`scripts/jobs/review_docs.py`) |
| `visibility` | `public`/`internal`/`confidential`/`restricted`, least restrictive first | never surface a confidential doc to the wrong audience |
| `canonical` | `true` or a path/id | dedup: when the same fact lives in N places, point mirrors at the one source of truth |

Related (set when applicable, not required): `superseded_by` — **required
when `status: deprecated` or `status: superseded`** so the brain follows the
chain to the live version (one rule; the two words are the general and the
ADR lifecycle's names for "replaced"). A new doc must carry `id`/dates/`visibility`/`canonical` (check A
validates them); set **real dates/owners** rather than placeholders, and tighten
`visibility` on anything sensitive.

Visibility fails closed. A corpus node takes the most restrictive visibility
stated on its chain: its own frontmatter or docstring, and every `README.md`
from its directory up to the root, in the order the table above lists
(`scripts/check_structure.py` `VISIBILITY_ORDER`). A section or symbol takes
its document's or module's. A `README.md` that states none passes on what is
stated above it, and with nothing stated anywhere a node is `internal`. A file
reached by more than one path, through one link, several links or a chain of
links, takes the strictest level of every chain that reaches it: the chain of
each path the sorted walk of the tree reaches it by, and the chain of the file
it really is, when that file is in the tree (`scripts/check_structure.py`
`served_chain`, which build_corpus and check A both call). So no directory
name, and no sort order, decides its level, and renaming a directory cannot
publish it. A `README.md` that cannot be read, a dangling or
looping link or a link to a directory included, passes on
`unreadable-readme`, a value outside the vocabulary that outranks every level,
so live readers serve no node below it: one such `README.md` blocks every
node in its directory and below until it is repaired. The corpus build refuses a listed
Markdown or Python source it cannot read as confined UTF-8 before publishing
any output, naming that source; a source link outside the tree is refused too. So in the corpus no child is ever
at a looser level than a `README.md` above it: to make a child `public`, lower
the `README.md` above it. A governed document that states a less restrictive
level than a `README.md` above it is an error naming that `README.md`
(check A), because the corpus would override it in silence. A `.md` file
reached by more than one path, a link and its target, is one corpus node,
under the first of those paths in a sorted walk of the tree
(`scripts/check_structure.py` `kept_markdown`, which build_corpus and check A
both call). Check A judges that file once, at that path, against its
`served_chain`, and names the strictest level on it and the `README.md` that
states it: the level build_corpus serves the node at.

Every reader the project serves acts on the level, through one allowlist:
`config/project.json` `corpus.served_visibilities`, `public` and `internal` by
default, read by `scripts/config_loader.py` `served_visibilities`. Each reader
decides served-or-not through `config_loader.is_served`, the one copy of that
decision. A reader that shows a node's neighbours cuts the ids of hidden nodes
out of its links, children and parent through `config_loader.cut_hidden`. The
readers that show or send a node are these:

- the showcase API: node detail, search, the doc tree, links, children,
  parent and counts;
- its `/llms.txt` and `/llms-full.txt`;
- the static site export that `make site-static` publishes;
- the wiki navigator agent, and the MCP Q&A server through it;
- the practice refactor agent;
- `scripts/query_corpus.py`, the retrieval the agents call;
- the index enforcer agent, which asks a model to fill a missing summary only
  for a served node, so a hidden gap stays a reported gap;
- the doc reviewer agent, which never sends a model a finding on a file the
  corpus does not place at a served level. When the corpus or the config
  cannot be read, it sends no finding at all.

A node at any other level is absent from each of them, not redacted. A
request for it is answered as an unknown node. A document that states no
level is built as `internal` (above), so the default serves it. Only a corpus
row with no `visibility` field at all is treated as hidden: the readers fail
closed rather than assume a level.

Some readers also ask the level a node's file states on disk now, not only
the level the corpus recorded when it was built.
`scripts/corpus_level.py` `stated_now` reads that level with the grammars
`scripts/jobs/build_corpus.py` builds the corpus with, and
`config_loader.is_served_now` serves the node only when the stricter of that
level and the corpus's is served. A file whose level cannot be read now, such
as one deleted, not UTF-8 or with no frontmatter, is not served either. These
readers check the file now:

- `scripts/query_corpus.py`, for each node it prints and each id it leaves in
  a printed node's links, children and parent. It refuses a root that does
  not exist, and writes to stderr how many nodes it withheld;
- the wiki navigator agent and the MCP Q&A server through it, whose prompt
  context and citations come from `query_corpus.py`, and which raise before
  any model call on a root `query_corpus.py` refuses;
- the practice refactor agent, which sends a model a chunk's corpus excerpt
  or summary, not its file, and checks the chunk's file at the walk and again
  before each model call;
- the doc reviewer, for each finding's file and for the style rules it
  retrieves through `query_corpus.py`;
- the showcase (`src/backend/showcase`), through every accessor: node detail
  and its neighbour refs, the markdown body, search, the doc tree, the counts,
  both llms files, and the links of the curated features and principles (a
  link whose target is not served now is dropped and its entry kept), and
  through them the static export. It takes the `README.md` chain the corpus
  build ranks a node by, the `README.md` of every directory a link reaches
  the file from included, and keeps a parsed level only while the SHA-256 of
  the file and of each `README.md` on that chain is the one it was read
  under; a `README.md` that is a directory, a dangling link or unreadable
  serves nothing.

These five readers, `query_corpus.py` and the three agents with the MCP
server, read a corpus only with the files of the checkout that keeps it. A
corpus lives at `<checkout>/wiki/corpus.json`, and its checkout is that
directory. Each reader takes a root or a corpus path and derives the other
through `scripts/corpus_level.py` `checkout`. A root and a corpus given
together are refused, and so are an empty root and a corpus path that is not
some directory's `wiki/corpus.json` or does not exist, so only a root can name a checkout with
no corpus yet. No rule can tell a stale copy or another project from the
real checkout by the files it holds, so a reader never pairs a corpus with a
root chosen beside it. A copy of a corpus kept in another checkout's `wiki/`
is that checkout's corpus, read with that checkout's files. `checkout` works
the checkout out from the path as written and never resolves a symlink, so a
`wiki/` or a `corpus.json` linked into another checkout is still the corpus of
the checkout that holds the link (`tests/unit/scripts/test_corpus_level.py`).

The index enforcer (`agents/index_enforcer/_brain.py`) selects gaps through
`config_loader.is_served_now`, checking both the corpus level and the level
`scripts/corpus_level.py` `stated_now` reads from the file and its walked
README chain under the requested root. It rechecks eligibility at selection
and commit, including after a resume. A missing or unreadable level, a stricter
live level and an unserved corpus level each leave the gap unfilled.
On an executing run with a clean structure report, its build and link steps
operate on `state["root"]`; a nonzero status raises `ToolReportUnreadable`
before reporting or filling gaps. The report step loads that root's corpus.
A resumed run continues from its saved cursor and may keep the checkpoint's
corpus, but the commit step reloads the corpus on disk. It merges generated
summaries only into still-served gaps with the same node id, path and text
excerpt. Authored summaries, newer nodes and edges survive the merge.
A missing disk corpus refuses the commit and preserves the checkpoint.
`query_corpus.py` and the showcase pass the full walked chain to the live
level reader, including every alias and the build exclusions.
A directory that cannot be listed raises `corpus_level.ChainWalkRefused`;
the showcase serves no file judged under that incomplete chain, and retrieval
exits CONFIG naming the directory before printing any nodes.
Other callers of `stated_now` read the README.md chain of the path the corpus
keeps and of the file it really is (`readme_chain`). The corpus build also ranks a file by the
chain of every other path that links to it (`scripts/check_structure.py`
`served_chain`). A README.md that only another link's path passes through, made
stricter after the build, takes effect at the next build.

One residual risk is authored, not a corpus leak, and no reader removes it. A
served document's own text is served as written, so a link in it can name a
hidden document's path in its link text or target. A node's default id is
derived from its path (`scripts/jobs/build_corpus.py` uses a document's `id:`
frontmatter, else its path), so that path can match the hidden node's id. The
reader still answers that id as an unknown node and never serves its body. The
name itself is content the served document's author wrote and published, so
keep a hidden document's path out of a served document's text. A hidden
document can also state an `id:` that does not echo its path.

Readers that never show a node to an audience need no check:

- `scripts/jobs/build_corpus.py`, `scripts/jobs/link_corpus.py` and
  `scripts/jobs/check_corpus.py` build and validate the corpus, which must hold every node to record its
  level.
- `scripts/accountability_report.py` and the index enforcer's gap report list
  node ids to the maintainer who runs them. Nothing is served and no model is
  called.
- `evals/_doers.py` drives the agents' model calls on an eval case's own
  input, never on the corpus.
- The Astro frontend reads only the showcase API and the static export, which
  are already filtered.

The key's bound refuses a level outside the vocabulary, the
`unreadable-readme` marker included, and a refusal names the member it
refuses, so a reader serves nothing rather than guess. Each reader's test
holds it to the key, and `tests/e2e/test_showcase_journey.py` drives a real
server and the export over an internal doc that links to a confidential one.

### Code files
Source files can't carry YAML, so the **module docstring** is the
label, and `__all__` is the machine-checkable public API:

```python
"""
title: Example feature
layer: backend
public_api: yes        # this module is re-exported from the package __init__
summary: Does the one thing this feature does.
"""
__all__ = ["do_thing", "Thing"]
```

`title:` and `summary:` are **required and gated** (`check_O`, ADR-K-0008): they
are what the corpus — and therefore every agent — reads. A module without them
either vanishes from the index or is filed under its filename with an
accidental first line as its summary, labeled as if someone wrote it. A module's
`summary:` is at most 300 characters: an error in the template, a warning in a
generated project.

The keys a header may carry (`title`, `summary`, `layer`, `public_api`, `owner`,
`visibility`, `effect`, `rerun`, `rerun_proof`) and the `effect` and `rerun` words
are defined in one file, `config/module_header/module-header.schema.json`, which
`config/project.json` `module_header.schema` names and `check_O` and `check_V`
read through the config loader. A missing or malformed file is an error naming
that key. The file's `x-format-version` (`keel-module/1`) names the version of
the header format for every header: a module carries no line for it. The two
checks refuse a version they do not know, and read a file that names none as
version 1. `scripts/corpus_level.py` does not import the config loader, so it does not read
the file: it keeps the six keys it reads, held to a subset of the file's by a
test.

A shell file cannot carry a docstring, so its label is the comment block that
opens it, after the `#!` line when there is one:

```sh
#!/bin/sh
# title: Example task
# summary: Does the one thing this script does.
```

The block ends at the first line that does not start with `#`, so a blank line
ends it. Each line loses its first `#` and is then read with the docstring's
grammar, one field to a line. A shell file is what `scripts/shell_gate.py`
`kind` says it is: a `shell.script_suffixes` or `shell.test_suffixes` suffix,
or a `shell.shebang_shells` shebang. `check_O` requires `title:` and `summary:`
in every shell file under the code roots, whatever `shell.enabled` says, and
skips a path `shell.excluded_paths` covers.

## 2. Directory taxonomy

`tests/integration/test_heading_contract_gate.py` checks the root README's
ordered headings and folder README skeletons against `DOCUMENT_KINDS` in
`scripts/document_kinds_data.py`. The `heading-contract` expiring-tier check
also judges new ADR headings, including `Alternatives considered`.
Only template-space `K-` ADRs below `adr.template_contract_from` (5) are exempt;
project-space ADRs are judged from 0001. `What ships here` remains check_S's.
A kind's optional `headings` tuple supplies its ordered headings, and a nested
tuple is a group in either order. The `readme` row holds only headings any project
needs. A kind's
`defence_record` flag supplies that heading in its folder README skeleton,
whose record is judged only by the defence-record gate.

| Dir | kind | What goes in | What does NOT |
|-----|------|--------------|---------------|
| `src/frontend` | package | UI, client, view logic | server/domain logic |
| `src/backend`  | package | services, domain, persistence | UI rendering |
| `src/shared`   | package | contracts/types used by BOTH FE+BE | anything FE- or BE-only |
| `src/app`      | package | entrypoints, DI/wiring, CLI/`__main__` | business logic |
| `tests/unit`   | tests | fast, isolated; **mirrors `src/`** | a reach past `tests.isolation.tiers.unit` in config/project.json (`tests/isolation_guard.py` fails it) |
| `tests/integration` | tests | 2+ real components, by scenario | full-stack journeys |
| `tests/e2e`    | tests | full system, user journeys | unit-level asserts |
| `tests/smoke`  | tests | "is it alive" post-deploy checks | exhaustive cases |
| `test-docs`    | test-doc | test plans and strategy; `make trace` derives `.evidence/traceability/matrix.json` | the tests themselves (`tests/`), or a hand coverage register |
| `docs`         | doc | architecture, specs, design, guides, ADRs | API code |
| `agents`       | agent | autonomous/LLM agent brains | the MCP/API transport |
| `mcp`          | mcp | MCP servers exposing tools | business logic (call into `src/`) |
| `api`          | api | HTTP handlers + OpenAPI specs | business logic (call into `src/`) |
| `wiki`         | wiki | browsable index/knowledge site (optional) | source of truth |
| `scripts`      | script | dev/CI automation, one-shots | importable library code, except the shared modules named in the note below |
| `config`       | config | committed defaults + `*.example.*` | secrets |
| `demo`         | demo | runnable examples | tests |
| `containers`   | container | Dockerfiles, compose, build context | app code |
| `evals`        | eval | eval datasets + harness for agents/models | unit tests |
| `ops`          | ops | deploy, IaC, runbooks, dashboards | app code |
| `models`       | model | model backends the app/agents run on (adapters + registry, e.g. Claude Code headless) | domain logic (that's `src/`) |
| `runtimes`     | package | agent control-flow engines: a neutral `Plan` + `Runtime` (adapters + registry, e.g. LangGraph) | domain/business logic (that's `src/`) |
| `agents/tools` | tool | shared, thin `*.tool.md` tool-use specs (markdown adapters over `scripts/`) | tool logic (stays in `scripts/`) |

Note: `scripts/` holds library modules by exception: every scripts module
that another module outside `tests/` imports. The set is derived, never typed
here: `derived_features` in `tests/integration/test_reference_drift.py` reads
it from the import graph, and each member has a row in
`docs/reference/features.md`, in the `Shared script modules` section or under
another role it plays, or that test fails. A module a hook or a copier job
imports lives here and not in `src/` because the bare `python3` that
`.pre-commit-config.yaml` hooks and copier jobs run (the oldest python3 a
supported host ships) cannot import `src/`, so it stays stdlib-only and safe on
that interpreter; the others hold a gate rule a command and its gate test
share, never app logic. `models/`,
`agents/`, `mcp/` and `evals/` import the allowlisted child environment as
`scripts.child_env` for that reason
(`docs/adr/keel/K-0012-child-process-environment-allowlist.md`). A shared
module never ends the process; the package-boundary rules below say how that
is checked. Any other reused code still belongs in `src/`.

Note: `agents/<name>/` holds **all** files for one agent — its
`prompt.md` (system prompt), code (`__init__.py` + private `_brain.py`),
`tools.md` (toolset manifest), and labels. Shared tools live one level
up in `agents/tools/` (see §10).

### The taxonomy is closed

The table above is the whole vocabulary of top-level directories, and `check_B`
holds the project root to it. A non-hidden top-level directory is an error unless
it is a row of the table or the project declares it by name in
`config/project.json` `structure.extra_toplevel` (§15). Every top-level
directory, from the table or declared, carries `README.md` and `AGENTS.md` with
frontmatter, plus the one-line `CLAUDE.md` pointer. Check B errors on a missing
`README.md` or `CLAUDE.md`. Check I requires the `AGENTS.md`/`CLAUDE.md` sibling
pair and validates the exact pointer. Check A validates the frontmatter in
`README.md` and `AGENTS.md`. Every directory directly under `agents/` carries
the same three files, enforced by the same checks:
each agent directory `agents/<name>/` (§13) and the shared `agents/tools/` (§10).
Link the directory's `README.md` and `AGENTS.md` from the label table in
`docs/README.md`. In a template checkout, add the row to its Jinja twin too:
`tests/integration/test_doc_index.py`
`test_every_shipped_document_is_reachable_from_the_root_readme` reads the
twin's table and fails when a missing row leaves a shipped label document
unreachable from the root README. In a generated project review alone holds
the row.
No other nested directory is required to carry them; where one does, `check_A`
validates their frontmatter. Hidden directories (§5) and the tool directories
named in `IGNORE_DIRS` in `scripts/check_structure.py` are outside the rule. An
undeclared symlinked directory is a warning, not an error: no check reads through
a link, and the checker cannot ask git whether the link is tracked (it is
stdlib-only and git-free; see Alternatives in
`docs/adr/keel/K-0009-release-identity-and-the-tag-ordering-rule.md`). Scratch space
belongs in a dot-directory, because an undeclared one is an error while it exists
and a declared one is an error (stale) while it does not.

### Rosters: `## What ships here`

A directory README may declare what its directory contains under the exact
heading `## What ships here`. Which READMEs are rosters is
`config/project.json` `rosters.readmes`, a list of README paths, not the
heading: `check_S` errors on a listed README without the heading and on a
README carrying the heading that the list does not name, so an edit that drops
or renames the heading fails rather than silencing the check, and the list sits
in a file an agent edit cannot reach
(`docs/adr/keel/K-0026-agent-edits-cannot-reach-the-judge.md`). A roster is held to the tree
(`check_S`): a pipe table follows the heading; its first
column is `Member`, each cell the member's path in backticks relative to the
README's own directory (a directory member ends in `/`); every member of the
directory appears exactly once and nothing else does (`README.md`, `AGENTS.md`,
`CLAUDE.md`, `__init__.py`, `__pycache__` and `.jinja` twins are labels,
packaging and template metadata, not members); and a `Not for` column states, for every row, what a reader must
**not** reach for that member to do — naming the sibling that does it. That
cell is the discriminator a bare listing never states: the answer to "why are
these two separate things?". Other columns (`Purpose`, `Effect`, `Trigger`,
`Delegates to`) are the author's. A member that ships only under a copier
answer (the showcase) gets its row inside `{% if %}` in a `.jinja` twin of the
README (§15), so a generated project's roster matches its pruned directory.

## 3. The `__init__.py` boundary rule (the important one)

A package's `__init__.py` **is its public API**. Callers import from the
package, never from a submodule:

```python
from myproj.backend import do_thing        # ✅ through the boundary
from myproj.backend._impl import do_thing  # ❌ reaching inside
```

- `__init__.py` lists `__all__` and re-exports only the public symbols.
- Implementation modules are prefixed `_` (e.g. `_impl.py`, `_service.py`).
- Cross-package contracts are **ABCs / `typing.Protocol`** in
  `contracts.py`, re-exported from `__init__.py`. Depend on the
  contract, not the concrete class.
- A private submodule is no less private when it is imported by name:
  `from pkg import _sub` from outside `pkg/` reaches inside just as
  `from pkg._sub import x` does, and check_D fails both, including attribute
  chains such as `pkg._sub` after `import pkg`. A private
  function of a public module (`from pkg.mod import _helper`) is not a
  submodule, and check_D leaves it to review.
- **Imports flow up one layer order.** `config/project.json`
  `import_layers.order` lists the layers bottom to top (the exit helper,
  child-environment allowlist, config loader, corpus-level reader, resource
  limits and tool-report reader, then `src/shared`, `src/backend`,
  `src/app`, the adapters, `agents`, `evals`, the transports, `scripts`,
  `tests`); a file sits in the layer of its longest path prefix, and
  `tests/integration/test_import_layers_gate.py` fails an import into a
  higher layer, a file no prefix places, and a prefix that places no file.
  `docs/adr/keel/K-0021-imports-flow-up-a-configured-layer-order.md` is the
  decision.
- **A shared module never ends the process.** A module another project
  module imports raises or returns; only an entry block calls `finish`,
  and `fail` belongs to a script's own functions. `passthrough` ends
  nothing, so a shared module may return it.
  `tests/integration/test_exit_gate.py` fails a `fail` or `finish` call
  outside the entry block of an imported module, unless
  `import_layers.may_end_the_process` names the module with its reason.
- **Polyglot analogs:** TS → a single `index.ts` barrel; Go → package
  exports (capitalized identifiers); Rust → `pub` in `mod.rs`; Java →
  package-private by default + a public façade.

## 4. `shared/` vs `util/`

- **`shared/`** — domain-meaningful things shared across a section
  (types, models, contracts, constants).
- **`util/`** — generic, domain-agnostic helpers (string, fs, time,
  retry). If a helper "knows" about your domain, it belongs in `shared/`.
- Don't pre-create either in a tiny package. One of each per section,
  max. `util/` is not a junk drawer — review it like any other module.

## 5. Hidden (dot) files & directories

Split them into **committed config** (part of the project) vs
**generated/local** (gitignored). Scaffold the first kind, never the
second.

| Dot path | Commit? | Purpose |
|----------|---------|---------|
| `.gitignore` `.editorconfig` `.gitattributes` | ✅ | repo hygiene |
| `.github/workflows/` or `.gitlab-ci.yml` | ✅ | CI definitions |
| `.claude/` (`settings.json`, `skills/`, `commands/`) | ✅ | agent config shared with the team |
| `.env.example` | ✅ | names the environment variables `scripts/config_loader.py` reads, with no value (`tests/integration/test_config_default_lines_docs.py` fails a missing one; `tests/integration/test_committed_secrets_gate.py` fails one under a secret name) |
| `.vscode/` `.idea/` | ⚠️ optional | editor config — commit only a minimal shared subset |
| `.env` `.env.local` | ❌ | real secrets — gitignored |
| `.venv/` `.pytest_cache/` `.mypy_cache/` `.ruff_cache/` | ❌ | tool caches/venvs — generated, gitignored |

Rule: a dot-dir that holds **decisions** (CI, agent rules, editor norms)
is committed and may carry a `README.md`; a dot-dir that holds
**generated state or secrets** is gitignored and never scaffolded.

### Agent-rules file: `AGENTS.md` is canonical, `CLAUDE.md` imports it

The per-directory agent-rules file is **`AGENTS.md`** (the vendor-neutral
name). `CLAUDE.md` is a regular file that holds exactly the bytes `@AGENTS.md`
and a newline, which Claude Code reads as an import of the sibling
`AGENTS.md`, so Claude Code and any other agent tool read the same rules.
Edit `AGENTS.md`; never edit the import line. A symlink is refused: it
breaks on platforms and archives that do not keep links. The import file
carries no frontmatter and no walker that stamps, indexes or publishes
Markdown reads it (`scripts/corpus_level.py` `is_import_stub`).

## 6. Enforcement (this is checked, not just documented)

Every structure check has an id and a fault-injection twin in
`scripts/checks_data.py`; `tests/integration/test_check_twins_gate.py`, which
like the twins stays in the template (`template-test:`, §15), requires exact registry membership and statically resolves each twin's file
and test function, failing empty twins and zero rows judged.

`scripts/check_structure.py` (run via `make check`, in CI, and as a
pre-commit hook) fails the build if the conventions above drift:

| Rule | What it verifies |
|------|------------------|
| Frontmatter | every `README.md`/`AGENTS.md` (+ `docs/**`, `test-docs/**` md) has the required keys with valid `kind`/`layer`/`status`/`visibility`, and states no visibility less restrictive than a `README.md` above it (§1) |
| Corpus id | every `id` is unique across the corpus |
| Corpus canonical | a path-like `canonical` pointer resolves to a real file |
| Corpus lifecycle | `status: deprecated` and `status: superseded` both require `superseded_by` |
| Closed taxonomy (§2) | check_B requires every non-hidden top-level directory to be a §2 row or declared in `config/project.json` `structure.extra_toplevel`; a declared name exists and is not already a row; every top-level directory and every directory directly under `agents/` (each `agents/<name>/` and `agents/tools/`) has `README.md` and `CLAUDE.md`; an undeclared symlinked directory warns; `structure.project_checks` is absent, null or a declared name, and a declared project-checks directory holds at least one module. Check I requires the `AGENTS.md`/`CLAUDE.md` sibling pair and the exact one-line pointer. Check A validates `README.md` and `AGENTS.md` frontmatter. |
| Package boundary (§3) | every `src/` dir with `.py` has an `__init__.py` whose `__all__` is one top-level literal list or tuple of strings, each name listed once and either bound by an import, def, class or assignment in the module body or in an if, try or with block there, served by a module-level `__getattr__`, or supplied by a sibling module file (`<name>.py`) or package (`<name>/__init__.py`) (a name with no sibling that the tree cannot show bound is a "cannot be judged" finding, and only a warning when a star import may supply it; any reference to exec, eval, globals, vars or locals, or an edit of `sys.modules`, can remove one and makes every listed name unjudgeable; `__all__` must occur exactly once in the module, as its one assignment), judged from the syntax tree and sibling paths by `standard_checks.judge_init`; `scripts/standard_checks.py` runs the same rule on any repository. Under every other code root an `__init__.py` that holds a statement beyond a docstring is judged by the same rule as a warning, and none is required |
| `__init__` is the API (§3) | no absolute import of another package's `_private` module, no `from pkg import _sub`, and no imported `pkg._sub` attribute chain of a private submodule or subpackage from outside `pkg/` (a relative import that climbs out of the package is judged the same) |
| Unparseable source (error) | a `.py` file a check reads but cannot parse is one error naming it; a `SyntaxError` under an interpreter older than `pyproject.toml` `project.requires-python`'s readable floor is instead one warning per run that counts the files and names both versions, and `make check-all` and `make verify`, which reach `check-python` first, judge them. `scripts/optional_import.py` supplies the shared declared-floor reader; no readable floor keeps the parse failure an error. Only `check-python` applies the 3.10 minimum |
| Import layer order (§3) | not a `check_structure.py` letter: `tests/integration/test_import_layers_gate.py` (`make test`) resolves every import through `import_layers.search_roots` and fails one that points into a higher layer of `import_layers.order`, a file no prefix places, a prefix on disk that places no file, a malformed block and a walk with no edge. It cannot see an import made through `importlib`, `__import__` or a `sys.path` entry no search root names |
| Swallowed errors (`docs/guides/python-style.md`) | not a `check_structure.py` letter: `tests/integration/test_swallowed_error_gate.py` (`make test`) fails a bare `except:`, and an `except Exception` or `except BaseException` with no `raise` whose body only passes, continues, breaks, or returns or assigns a fixed value such as `None`, `-1` or `[]`, unless a `# noqa: BLE001` or `# noqa: E722` on its clause gives a reason; it also fails every such suppression with a blank reason. Through `scripts/expiring_tier.py` it fails a narrow `except` that only passes, continues or breaks, or only returns or assigns a fixed value, `None` included, in place of the error, a `contextlib.suppress(...)` call and an `ignore_errors=True` argument, unless a `# noqa: DROP001`, `DROP002` or `DROP003` gives a reason. It cannot see a handler that does work but never looks at the error |
| A test shows it can fail (`tests/README.md`) | not a `check_structure.py` letter: `tests/integration/test_assertion_quality_gate.py` (`make test`) reads every test function under `test_quality.assertions.roots` and fails, at its file, line and function, one with no assertion in its body or in a helper it calls by name (same module, or a module under the roots it imports, `test_quality.assertions.helper_depth` calls deep), with only truthy-constant assertions, with a tautology (one name or attribute chain compared with itself; two calls never are), or with a handler in its body that only passes or continues; a run over zero tests and a stale `test_quality.assertions.exempt` entry fail too. It reads the syntax tree and runs nothing, so an assertion that never executes passes |
| Change-reporting comments (`docs/guides/python-style.md`) | not a `check_structure.py` letter, and a heuristic: `tests/integration/test_change_comment_gate.py` (`make test`) fails a comment that opens a thought with a `change_comments.phrases` phrase as a whole word (`# now uses X`, `# Fixed the off-by-one`), read through tokenize so a string is never a comment. It cannot see a phrase in mid-sentence or a change reported in other words |
| Authored coverage (error) | every `__all__`-exported symbol defined in-file has a one-line docstring |
| Module header (error) | every `.py` under the code roots opens with a docstring carrying explicit, non-empty `title:` and `summary:` lines — the grammar the corpus reads, its input contract (ADR-K-0008); every shell file under them opens with a comment block carrying the same two lines (§1), and a refused config/project.json `shell` block is an error |
| Tool specs governed (error) | `agents/**/*.tool.md` carry the keys the owner file `config/tool_spec/tool-spec.schema.json` (`tool_spec.schema`) requires, a resolvable `public_api` and a `tool_effect` from its enum; a missing or malformed owner file is an error naming the key |
| Accountability (error) | `config/project.json` `accountability.default_owner` is read through `scripts/config_loader.py` on every run, and a value outside the §12 owner grammar, or `TBD` or the word `null` in any letter case, is an error naming the key; a tool/agent doc whose `owner` is `TBD`, in any letter case, inherits it, and with none set (absent or `null`, the loader's default) or a refused value each such doc is an error naming it and the key; any governed doc or `README.md` whose `owner` is outside the §12 grammar, such as a quoted or commented placeholder, is an error naming it and the grammar, whatever its `kind`; a tool/agent doc whose `owner` is a written null (`null` in any letter case, or `~`) is an error naming it; a missing or empty `owner` warns |
| Tool/agent binding (error) | each agent `tools.md` ↔ each spec's `## Used by` agree (both ways); `tool_command` invokes `public_api` |
| Project facts (§15) | `config/project.json` agrees with the tree: declared `path`/`stack`/`enabled` transport dirs exist, `enabled` ⊆ `available`, `backend.python` matches `pyproject`; an absent `config/project.json` or a `layers.frontend.root` resolving outside the project is an error; an **undeclared** leftover stack/transport dir warns |
| Agent-rules import (§5) | every `CLAUDE.md` is a regular file holding exactly `@AGENTS.md` and a newline, beside an `AGENTS.md`; every `AGENTS.md` has that `CLAUDE.md` |
| Owned-exception boundary (§18) | in library code (`src`/`models`/`runtimes`/`agents`), no `raise` of an exception **type** imported from a foreign (non-local, non-stdlib) module — wrap it in an owned error; `# practice-ok: <reason>` waives |
| Frozen-config gate (§18) | a class carrying the declared marker (`config/practices.json` `tokens.config_marker`, `# practice: frozen-config`) must be provably immutable (frozen dataclass / `NamedTuple` / attrs-frozen); keyed on the marker, never a `*Config` name suffix; `# practice-ok` waives |
| Naked-tensor domain (warn) | only when the `cuda` profile is enabled (`project.json` `practices.profiles`), a parameter annotated with a bare tensor base type (`tokens.tensor_base_types`) and no shape comment **warns** — an advisory heuristic, never an error |
| Ruleset parity (§15) | `pyproject.toml` must not silently loosen the declared policy — every ruff `extend_select` family and mypy flag in `config/practices.json` `rulesets` is enforced, no `deferred` (policy-off) family is selected, every `per-file-ignores` pattern is declared, and a `[[tool.mypy.overrides]]` relaxing a declared flag (or `ignore_errors`) is declared per module; an absent `pyproject.toml` is an error while `rulesets` is declared |
| Template twin parity (§15) | every `*.jinja` twin is declared in `config/project.json` `template.twins` as `parity`, `divergence` or `generated`, and matches that declaration — a `parity` twin carries no non-templated line the plain file has lost, a `divergence` twin actually differs, a `generated` twin has no plain sibling. Render-free, so it runs in the 3.6 gate; silent in a generated project, which has no twins |
| Help parity | every `## `-annotated Makefile target is one the `help` recipe's own grep pattern lists (read from the recipe, never restated), so no target is documented-but-invisible to `make help`; a recipe the check cannot read is a stated WARN |
| Cross-references | shared Markdown fence scanning uses CommonMark opener and closer rules, and HTML block types 1 to 7 as stated in `docs/guides/doc-style.md`; every relative Markdown link in prose (file, directory, `#anchor`) names something that exists, and every `§N` citation names a numbered section: a bare `§N` always cites this file, a section of any other document is cited by naming it (`docs/guides/python-style.md §3`). Read from prose and from code/config; links inside code are illustrations and are not read |
| Conflict markers | no text file a commit could carry holds a line that opens or closes a merge conflict, a half-resolved one included; the grammar is `scripts/jobs/conflict_guard.py`'s, so a setext underline passes |
| Check catalogue | `docs/guides/deterministic-checks.md` and the triggers agree on one membership: every catalogued script exists, an error-tier row is reachable from `make check-all`, a report row is run by some target, every script `check-all` reaches is catalogued, and the hooks table names exactly the hooks `.pre-commit-config.yaml` declares |
| Tool spec body (§10) | a `kind: tool` spec's body is the seven sections in order (Command, Purpose, When to use, Args, Output, Side effects, Used by); `## Side effects` opens with its `tool_effect` in upper case; `## When to use` carries at least one `- NOT ...` bullet |
| Rosters (§2) | a README `config/project.json` `rosters.readmes` lists, and no other README, declares `## What ships here`, which names every member of its directory exactly once and nothing else, in a `Member` first column, and every row's `Not for` cell is filled |
| Practice mechanisms (§15) | every `config/practices.json` entry's `enforced_by` names a mechanism that exists — a check id registered in `scripts/checks_data.py` (`check:CHECK-<LETTER>`), a script, test or doc path (and numbered section) in the tree, a template test that did not ship (`template-test:<path>`, resolved in a project on the `_commit` it records), a Makefile target; `ruff:`/`mypy:` codes are the tools' own vocabulary |
| Policy reachability | a practice enforced BY a document names that document within one hop of the root `AGENTS.md` — named there, or named in a document named there — so a rule an agent never reads cannot be declared enforced |
| Writer rerun declaration (§7) | a module that writes to the filesystem declares `effect: writes` and what a second run does (`rerun:` — `fixed-point`, `append-only` or `unsafe`); a `fixed-point` claim names a `rerun_proof:` in the same grammar as `enforced_by` above. A shell script outside `tests/` states `effect:` in its opening comment block (§1) every time, because no detector reads shell, and is held to the same fields. The detector resolves each call's base (`os.replace`, never `str.replace`), so it under-reports rather than over-reports: a declared write it cannot see is a stated WARN, never a pass. See [`docs/guides/idempotency.md`](docs/guides/idempotency.md) |
| Make-target effect labels (§7) | every `## `-annotated Makefile target opens its help with one bracketed effect label — `local`, `tree`, `read`, `cost`, `write`, comma-separated in that order, `local` alone; a target annotated twice carries one label; a composite's label covers what its prerequisites and `$(MAKE)` calls reach; a `[write]` target (or one whose name ends in a `make_targets.write_shapes` suffix and that `make_targets.write_shape_exempt` does not name) opens its recipe with `$(WRITE_GUARD)` and no `-` prefix; a labelled recipe that calls `$(WRITE_GUARD)` anywhere in any line (a `$$`-escaped reference is text) is `[write]`; and the guard (make comments stripped) opens with the `$(if $(findstring i,$(firstword -$(MAKEFLAGS))),$(error ...))` clause that stops make under `-i`, tests exactly the `make_targets.unattended_vars` names, has no `-` prefix of its own, and exits 1; no makefile holds a `.IGNORE` rule; the `make_targets` policy in `config/project.json` is well-formed. A recursion the check cannot resolve is a stated WARN. See [`docs/adr/keel/K-0011-make-target-effect-labels.md`](docs/adr/keel/K-0011-make-target-effect-labels.md) and, for the exemption and the converse, [`docs/adr/keel/K-0015-write-shape-exemptions-and-guarded-recipe-converse.md`](docs/adr/keel/K-0015-write-shape-exemptions-and-guarded-recipe-converse.md) |
| Child-process environment (§7) | every subprocess/asyncio spawn in a `.py` at the root or under any top-level directory but `tests/` passes `env=` built by `build_child_env` (`scripts/child_env.py`), directly or through a name bound only to it and afterwards only read; `os.system`/`popen`/`exec*`/`spawn*`, `pty.spawn` and `subprocess.getoutput` are errors, as is a spawn API referenced without a call and a spawn name bound two ways in one scope; names resolve per Python scope; the helper's arguments never carry `os.environ`/`os.getenv`, directly or through a name within the module; `config/project.json` `child_env`, `models.credential_env`, `models.allowed_hosts` and `evidence.run_date` are well-formed and `child_env.names` lists the variable `evidence.run_date.env` names, no allowlist source admits a `child_env.repo_context_names` variable or a configuration-injection variable (`child_env.config_injection_names`, or a name under a `child_env.config_injection_prefixes` entry, a prefix covering one included), no name is both, `child_env.credential_value_patterns` is a non-empty map of label to a regular expression that compiles with no late global flag (an error names the label, never the pattern), `child_env.login_name_schemes` lists lower-case URL schemes, and `child_env.credentialed_values` names only a variable the allowlist copies, each with a reason. A packaged copy of the helper that `packaged_child_env.path` declares is imported by its derived names only while `scripts/child_env_copy.py --check` finds it current, and a relative import of it stays a finding. A receiver bound once to an imported module, and a parent value passed through the parameters of a same-module undecorated function to the helper's `extra`, are findings of the `spawn-flow` expiring tier; any other receiver the AST cannot resolve, and a value crossing any other call, are not seen. See [docs/adr/keel/K-0012-child-process-environment-allowlist.md](docs/adr/keel/K-0012-child-process-environment-allowlist.md) |
| ADR number spaces (§19) | `config/project.json` `adr` is well-formed once the tree holds a `kind: adr` document; an ADR in the project space is `NNNN-<slug>.md` and never carries the template prefix; an ADR in the template space is `<prefix>NNNN-<slug>.md` and is one `adr.template_adrs` lists, and every listed name is a file there; a `kind: adr` document lives directly in one of the two spaces; a number is unique within its space (once in each space is clean); an ADR's frontmatter `kind` is `adr` and its `title` begins `ADR-NNNN:` or `ADR-<prefix>NNNN:` for its own file. Both spaces empty is a WARN. A kept copy of a retired template ADR shares its `id:` with the template's file, which check_A reports. See [docs/adr/keel/K-0013-template-and-project-adr-number-spaces.md](docs/adr/keel/K-0013-template-and-project-adr-number-spaces.md) |
| Work naming (§20) | `config/project.json` `work_naming` is well-formed once the tree holds a plan doc; every first cell of a plan doc's slice table is a slice id; a slice table sits under exactly one campaign heading, its rows name that campaign and run from `S1` in document order (a duplicate names both lines, a gap names the missing slice); a campaign is declared by one heading across all plan docs, and campaigns run from 1 with no gap; a mention in any Markdown prose, bare or with the project's own `name:` prefix, names a declared campaign or slice, and an id-shaped token outside the grammar (`CMP-1.S02`) is an error, not a mention of its campaign. A plan doc that declares no slice is a WARN. `tests/integration/test_work_trailers.py` judges the `Slice:` and `Backlog:` commit trailers, because check_structure does not read git |
| Shipped-doc drift (§15) | a shipped document (any Markdown outside `doc_drift.history_paths`, and its `.md.jinja` twin) names in prose no concrete campaign or slice id in the `work_naming` grammar, whatever its prefix, and no `doc_drift.forbidden_phrases` pattern; a loopback port it names, fenced or not, is declared by some non-Markdown file (a git-ignored file is not read, since generated views copy Markdown text); and no shipped source file names a path under an unconditional `docs/` exclusion, including history, tables and fences, except a test module with the module-level copier-absent `pytest.mark.skipif` guard using `_TEMPLATE_ONLY` (other exclusions, including Copier defaults, generated views and template-only tools, and conditional entries are outside this rule). Code spans and fences are illustrations for the prose rules. Not in `check_structure.py`: `tests/integration/test_doc_drift.py` is a pytest gate under `make verify` and `make test`, not pre-commit, because it reads copier.yml through yaml and the file list through git. The same test holds the newcomer documents `doc_drift` names: the entry documents' direct links, the README layout tree, each guide's audience, and the limits guide's waivers and exit codes. In the template, `tests/integration/test_doc_drift_proof.py` holds the `docs/` exclusion rule and the upgrade guide's copier steps. `tests/integration/test_reference_drift.py`, also a pytest gate under `make verify` and `make test`, holds the two reference documents `doc_drift` names: the settings reference's rows equal every setting the tree reads, each with its literal default, and the feature catalogue's rows equal every feature the tree declares, each stating its limits; in the template, `tests/integration/test_reference_drift_proof.py` holds each Ships cell to copier.yml `_exclude` under every answer set copier.yml allows |
| Requirement traceability (§17) | not a `check_structure.py` letter: `scripts/trace_requirements.py` (`make trace`, a `make verify` goal) and `tests/integration/test_requirement_trace_gate.py` (`make test`) fail when a requirement or numbered criterion a `kind: spec` document under `traceability.specs_root` defines is named by no `@pytest.mark.req` on a collected test and by no `traceability.gaps` row with a reason; a marker or gap naming no defined unit, a gap for a covered unit, an id under a prefix `traceability.id_prefixes` does not list, and zero requirements with no `traceability.no_requirements` reason are red too |
| Exit helper (`docs/guides/python-style.md`) | not a `check_structure.py` letter: `tests/integration/test_exit_gate.py` (`make test`) reads every Python file's syntax tree and fails an exit written outside `scripts/exit_codes.py` (`sys.exit`, an argparse `.exit(...)`, `raise SystemExit`, a SystemExit subclass, the builtins `exit` and `quit`, each of those reached through `builtins`, and an import that renames one; `os._exit` is accepted only as a call inside the child branch of a fork, by the shape `docs/guides/limits-and-troubleshooting.md` states, and every other form of it fails, the child branch included), an entry block whose `finish(...)` is handed anything that cannot be read as an `ExitCode` member returned through `report(...)` or a wrapped tool's status returned through `passthrough(...)`, a returned name bound by anything but a plain assignment, an entry block that calls a function of its module and drops the value it returns, and a `report` or `fail` call with a missing or blank-literal message part or a code that is not a failure member, and a `fail` or `finish` call outside the entry block of a module another project module imports (§3); it reads every shell script `scripts/shell_gate.py` finds too, less `scripts/exit_codes.sh`, and fails one that does not source that helper or ends other than through `exit "$EXIT_<NAME>"`, `exit_fail` or `exit_passthrough` over a wrapped tool's status (a bare `exit 3` or `exit $?` is a finding at its line), and no shell script at all unless `shell.no_scripts` gives the reason, judging none while `shell.enabled` is false; `scripts/exit_code_table.py --check` (`make check-exit-codes`, from `make check-all`) fails when the exit-code table in the `doc_drift.limits_guide` document is not what the enum and the scripts `make <doc_drift.gate_target>` runs say, in either direction. Neither sees an exit reached through `getattr`, `os.abort`, `os.kill` or an uncaught exception, argparse's own `--help` and usage exits, a status dropped by another callable (`asyncio.run(main())`), a shell `set -e`, `trap`, `exec` or `eval`, or whether a message part is useful |

Missing `owner` is a warning, not a failure. If you change the scheme
(the document-kind registry / LAYERS / VISIBILITIES) or a check, update **both**
this file AND `scripts/check_structure.py`.

`check_structure.py` is the structural gate, but it is not the only
deterministic check. The **full suite** — corpus integrity + reproducibility
(`scripts/jobs/check_corpus.py`) and OpenAPI / AAD contract drift — is
catalogued in **[`docs/guides/deterministic-checks.md`](docs/guides/deterministic-checks.md)**
(each check's purpose, when to run it, and how to wire it as a hook).

## 7. Triggers vs doers (hooks & scheduled jobs)

Automation has two halves; keep them in different places. A **trigger**
says *when* to run (an event, or a clock); a **doer** is *what* runs.
This mirrors the transport rule (`api/`/`mcp/` stay thin over `src/`).

| Half | Lives in | Holds |
|------|----------|-------|
| Doer — deterministic | `scripts/hooks/` (event), `scripts/jobs/` (time) | the actual stdlib logic; `--help`, idempotent |
| Doer — needs an LLM | `agents/` (brain) + a thin entrypoint in `scripts/` | reasoning/prompt; model comes from `models/` |
| Trigger — event | the ecosystem's own adapter (`.pre-commit-config.yaml`, `.github/workflows/`, `.claude/settings.json`, …) | "on event → call the doer" |
| Trigger — schedule | `ops/scheduled/` (cron/systemd/CI/cloud) | the cadence ("trigger in 2 days") |

Rules:
- **A trigger is a thin, vendor-specific adapter.** It records
  *when/what event* and points at a doer. It contains no logic.
- **The doer is vendor-agnostic.** Swapping cron→systemd, or one agent
  ecosystem for another, must not touch `scripts/` or `agents/`.
- **Keep the adapter set vendor-neutral.** Adding a second scheduler or
  hook ecosystem is a new thin adapter, never a fork of the doer.
- LLM doers stay thin: the `scripts/` entrypoint calls into `agents/`,
  which gets its model from `models/` — no provider names in the doer.

### Make targets declare their effect

A make target is a doer a person or an agent invokes by name, so its name must
say what it touches. Every `## `-annotated target opens its help with one
bracketed label of one or more words from the table below, comma-separated in
the table's order, with no duplicates and `local` only alone (`doc-review-apply`
is `[tree,cost]`), and `make help` prints it. A target annotated on two rules
carries the same label on both, because make merges the rules into one target:

| Label | Meaning | A gate may run it |
|-------|---------|-------------------|
| `local` | this machine only; writes nothing git would list | yes |
| `tree` | rewrites files in the working tree | no |
| `read` | reads a remote service | when `make_targets.gate_effects` says so |
| `cost` | spends money | when `make_targets.gate_effects` says so |
| `write` | changes shared remote state | never; `$(WRITE_GUARD)` refuses it under any `make_targets.unattended_vars` name |

`check_W` holds the labels (§6). `scripts/run_make_target.py` is the only way an
agent or a loop runs a target: it refuses one whose label, closed over its
prerequisites, is outside `make_targets.gate_effects`, accepts only the
`make_targets.gate_vars` variables with a one-word path-like value, and fails a
green run that changed what git sees (content or index). `tests/integration/test_make_target_effects.py` runs
every `[local]` target that way, so a `[local]` claim is measured, not trusted; in a
generated project, only the targets that differ from what keel shipped.
A person runs a `[tree]` or `[write]` target with plain `make`. The decision is
[`docs/adr/keel/K-0011-make-target-effect-labels.md`](docs/adr/keel/K-0011-make-target-effect-labels.md).

### Child processes get an allowlisted environment

A doer that starts a process hands it an environment, and by default that is
every variable the parent holds: a cloud key, a forge token, a model API key.
So every spawn passes `env=build_child_env(...)` from `scripts/child_env.py`
(`check_X`, §6). The helper starts from an empty dict and copies from the
parent only the variables `config/project.json` names: `child_env.names`, a
name under a `child_env.prefixes` entry, and the `make_targets.unattended_vars`
and `make_targets.gate_vars` names. The last two are added because the write
guard must still see `CI` or `RALPH` across a Python hop between two makes, and
the interpreter a caller chose (`PY`) must survive one too; make hands both to
its children through `MAKEFLAGS`, which the allowlist never carries.
`credentials_for=<adapter>` adds that model adapter's `models.credential_env`
names. A caller adds anything else through `extra=`, the only in-code addition,
and never from `os.environ`. git's repository-context variables
(`child_env.repo_context_names`, such as a hook's `GIT_DIR` and `GIT_INDEX_FILE`)
never reach a child unless the call passes `repo_context=True`, so a child that
runs git in another directory acts on that directory's repository, and `check_X`
refuses a manifest whose allowlist admits one. The configuration-injection
family (`child_env.config_injection_names` and `config_injection_prefixes`:
git's `GIT_CONFIG_PARAMETERS`, `GIT_CONFIG_COUNT` with its numbered
`GIT_CONFIG_KEY_<n>`/`GIT_CONFIG_VALUE_<n>`, and `GIT_CONFIG`) carries a
parent's `git -c` settings, which override `GIT_CONFIG_GLOBAL` and reach every
hook; the helper never copies a member from the parent, and `check_X` refuses
an allowlist that admits one. A copied value that carries user information is
a credential (`carries_credential`: a user part in a URL authority, a whole
value `user[:password]@host:port`, or, in a variable whose name ends `_proxy`,
any user part urllib's proxy parser finds); so is one a
`child_env.credential_value_patterns` regular expression matches (a header, a
JWT, an opaque token, a private key). In a `child_env.login_name_schemes` URL
(`ssh://git@host`) a user part is a login name and counts only with a
password. The helper raises `ChildEnvError` naming the variable and the label
it matched, never the value, unless
`child_env.credentialed_values` names it with a reason; a value the caller
replaces through `extra=` and an adapter's own `models.credential_env` name are
not judged. A missing or malformed manifest is an error,
never a fall-back to the parent's environment. This is defence-in-depth, not a
sandbox: a child running as the same user can still read credential files
under `HOME`, use the network, and read the parent's environment from
`/proc/$PPID/environ`. The decision is
[`docs/adr/keel/K-0012-child-process-environment-allowlist.md`](docs/adr/keel/K-0012-child-process-environment-allowlist.md).

### Where a long script runs

A long script on a host other people share takes their CPU and memory, so
`scripts/launch.py` is the one place that decides where a script runs:
`python3 scripts/launch.py -- make verify`. It reads the `launcher` block of
`config/project.json` (§15) and prints one stderr line naming the decision and
its three reasons, the host kind, the script length and the farm, never a host
name. A farm job, a host the git-ignored `launcher.own_hosts_file` lists as one
person's own, or a script whose last recorded run succeeded within
`launcher.long_after_seconds` runs here. A listed, recorded-long or unknown
script on a shared host runs here at `os.nice(launcher.limited.niceness)` when
`launcher.local_only` names it or `launcher.farm.adapter` is `none`, the
shipped default, and goes to the farm otherwise. A farm that does not allocate
within `launcher.farm.wait_seconds` hands the command back to this host only
when its load per CPU is at most `launcher.spare.max_load_per_cpu`; otherwise
the launcher stops with exit 12 (`NO_CAPACITY`) and runs nothing. The command
starts with `build_child_env`, so a farm job receives the allowlist, the
`models.credential_env` names of the model adapter the launch key's
`launcher.credentials` entry names, and the adapter's rendered env; a launch
whose environment holds a credential name that entry does not list is refused.
Each run is recorded whole in the git-ignored `launcher.durations_file`, and
`make long-scripts` (`scripts/long_scripts.py`, read-only) proposes the keys
whose last run was long and that `launcher.long_scripts` does not list. It is
defence in depth for shared compute, not a scheduler. The decision is
[`docs/adr/keel/K-0020-shared-compute-launcher.md`](docs/adr/keel/K-0020-shared-compute-launcher.md).

## 8. Configuration: where tunable values live

Configuration is **data the app reads**, never logic. Collate it by
*lifecycle + consumer* so each knob has exactly one home and is easy to
tune:

| Kind of value | Example | Home |
|---------------|---------|------|
| runtime, app-wide, language-neutral | RAG chunk size, top-k, max context, ports, timeouts | `config/` — committed `default.*` / `*.example.*`, grouped by concern (e.g. `config/rag.example.toml`, copied to an untracked `config/rag.local.toml` for local values); no TOML loader ships, so the reader is code you write (`scripts/config_loader.py` reads only the JSON manifests of §15) |
| model-backend selection / launch | which embedding model or reranker adapter + flags | `models/config/` — next to the registry that picks by name |
| build-time, component-coupled | frontend font, colours, footer (design tokens) | with the frontend package (`src/frontend/<app>/src/styles` / theme) — the build is the consumer |
| secret | API keys, tokens | the environment (a gitignored `.env` is yours to load: nothing in the template reads one) — **never** `config/`; a secret variable gets a `scripts/config_loader.py` `KEYS` row with `secret=True`, and `tests/integration/test_committed_secrets_gate.py` fails a file a commit could carry that gives its name a value |
| child-process environment | which variable NAMES a child receives; which an adapter's child also receives | `config/project.json` `child_env`, `models.credential_env` — names only; values stay in the environment |
| credential destination | which hosts an adapter that sends a credential itself may send it to | `config/project.json` `models.allowed_hosts` — exact `host` or `host:port` entries, empty by default |

Decision rule: *runtime + app-wide + neutral → `config/`; provider
launch → `models/config/`; build-time + package-coupled → with the
package; secret → env; which variables a child process may see →
`config/project.json`, by name only.* Keep one source of truth: if a container or the
`app/` layer needs a port, it reads the value from `config/` rather than
re-declaring it. Running code receives values via injection (the `app/`
layer loads config and passes it down) — domain code never reads files
itself.

## 9. Integrating a third-party tool (e.g. cdmon)

External tools (a code-doc monitor, a doc generator, a scanner) follow
the same thin-adapter rule as triggers (§7): **don't vendor the tool,
don't embed its logic.** Instead —
- **tool**: an external dependency, installed, not copied in;
- **config**: under `config/<tool>/` (committed defaults / examples);
- **adapter (doer)**: a thin wrapper in `scripts/` that only invokes it
  (no tool logic), e.g. `scripts/cdmon_sync.py`;
- **trigger**: a pre-commit/CI line (event) or `ops/scheduled/` (time);
- **output**: generated artifacts gitignored (e.g. `.cdmon/`).

**cdmon** is the worked example. This scheme is designed to **coexist**
with cdmon (the code-doc drift monitor) without either tool overwriting
the other.

| Concern | This template owns | cdmon owns |
|---------|--------------------|------------|
| Frontmatter keys | top-level keys (`title`, `kind`, `id`, `visibility`, …) | the `cdm:` mapping block (`schema_version`, `fingerprint`, `region_*`, its `audience`) |
| Doc body | prose you write | content inside `<!-- CDM:BEGIN x -->`…`<!-- CDM:END x -->` regions |
| Config | nothing | `config/cdmon/` (lives in our `config/` dir) + `cdmon.yaml` |
| Generated output | `wiki/` index | `.cdmon/` (gitignored) and `*.html` doc twins |

Why it's safe:
- cdmon **preserves foreign top-level frontmatter keys** and writes only
  under `cdm:`. Our keys survive its `heal`/`lint --fix`.
- cdmon **discovers docs by explicit registration**, not by scanning
  frontmatter — so it ignores our `README.md`/`AGENTS.md` unless you
  register them in its config. No accidental management.
- Our validator **ignores nested frontmatter keys**, so the `cdm:` block
  never collides with our top-level keys.

Rules when both tools are in play:
- **Keep `id` in sync.** A doc's frontmatter `id` should equal the `id`
  it is registered under in cdmon's `documents:`. One identifier, two
  tools.
- **Do not hand-edit anything under `cdm:`** or inside `CDM:BEGIN/END`
  regions — those are machine-managed.
- **Reserve `cdm:` and `audience`** (in the cdmon sense: `user-guide` /
  `eng-guide`) for cdmon; don't repurpose them at top level.
- Pick one HTML source of truth: cdmon's `html: true` twins **or**
  `wiki/`, not both for the same docs.

## 10. Agent tools (`agents/tools/`) & toolset manifests

An agent's reasoning lives in its own dir; the **tools** it can use are
shared. A `kind: tool` spec (`agents/tools/<name>.tool.md`) is a **thin
adapter** that tells any LLM agent how to invoke a `scripts/` doer — the
tool's logic stays in the script (cross-ref §7/§9). Frontmatter:
`public_api` (the wrapped script, validated to exist), `tool_command`
(the exact argv, which runs that script as the program, as the first argument
of a python interpreter, or as its `-m` module), `tool_effect` (a word of the enum in
`config/tool_spec/tool-spec.schema.json`, the only owner of the vocabulary and
of the keys a spec adds; `check_F` reads it through `tool_spec.schema`, and the
file's `x-format-version`, `keel-tool-spec/1`, names the version for every spec),
and a real `owner`. Body sections, gated in this order (`check_F`): Command,
Purpose, When to use, Args, Output, Side effects (begins with the
`tool_effect` word in upper case), Used by. `## When to
use` carries at least one `- NOT ...` bullet — what the tool is **not** for,
naming the sibling that is. That line is the discriminator between tools; a
spec without it describes a tool but not its boundary.

Each agent declares the tools it may invoke in `agents/<name>/tools.md`
(a one-table manifest). The binding is **bidirectional**: a tool's
`## Used by` lists the agents, and each agent's manifest rows point back
at the specs. An agent's reasoning prose lives only in its `prompt.md`
(a vendor-neutral system prompt, no frontmatter).

## 11. The wiki corpus (the one-brain index)

Its edges are of two origins, and the corpus says which: **keyword** edges
(`scripts/jobs/link_corpus.py`, a shared tag) and the **authored** edges
`scripts/jobs/build_corpus.py` derives from what a document itself wrote —
every relative link (`kind: link`), every `§N` (`kind: citation`) and every
backticked repository path (`kind: mention`), each pointing from the section
that wrote it to the node it names, computed with the same reference grammar
`check_structure.py` gates (§6). A model-added edge is `kind: semantic`,
`source: generated`. The kind vocabulary is closed and validated
(`scripts/jobs/check_corpus.py`).

The repo is the *structured source* for a company wiki: source →
summarize → split into sections → summarize → link by entity/keyword
into a tree an agent traverses to answer. `scripts/jobs/build_corpus.py`
walks the repo into `wiki/corpus.json` — a flat list of **nodes**
(`doc` | `module` | `section` | `symbol`) with tree edges
(`parent`/`children`), `tags`, and authored summaries;
`scripts/jobs/link_corpus.py` adds entity/keyword **link edges**.

- **Provenance.** `summary_source` is `authored` | `generated`. For a
  repo source the authored docstring/frontmatter IS the canonical
  summary — extract it, never regenerate it. Generation is a **fallback
  for gaps only** (nodes with no authored summary), always marked
  `generated`, and never overwrites authored text. Link edges carry
  `source` (`deterministic` | `generated`) for the same reason.
- **Deterministic vs LLM.** `build_corpus`/`link_corpus`/`query_corpus`
  are pure stdlib and model-free (reproducible in CI/cron). Summary
  gap-fill is the `index_enforcer`'s LLM job (dry-run by default); rich
  `semantic` links (`source: generated`) are a planned extension it may
  add later. Answer synthesis is the `wiki_navigator`'s LLM job.
- `wiki/corpus.json` is **generated and gitignored** — a view over the
  repo, never a source of truth (like the rest of `wiki/`).

## 12. Accountability & ownership granularity

Every corpus node resolves to an `owner`, carried by one of three
markers (one token, `owner:`, grammar `[A-Za-z0-9._@-]+`):
- **doc/module** — frontmatter `owner` (a module inherits the owner of the
  nearest package `README.md` above it that names a real one);
- **section** — an HTML comment under the heading: `<!-- owner: x -->`;
- **symbol** — an `owner: x` line in the docstring.

Resolution is **finest-wins, then inherit**: a marker beats frontmatter
beats the parent's resolved owner; `owner_source` records which
(`marker` | `frontmatter` | `inherited` | `default` | `none`). The `TBD`
placeholder, in any letter case, names no owner of its own, and neither does
an owner outside the grammar, such as a quoted or commented `TBD`, which is not
the placeholder either. Where a node's
chain reaches no real owner and a `TBD` stands on it,
`scripts/jobs/build_corpus.py` fills `config/project.json`
`accountability.default_owner`, read through `scripts/config_loader.py`, as
`owner_source: default`, and `owner_origin` is the nearest place a `TBD`
stands. A real owner anywhere on the chain beats the default, including a
package `README.md` above a `TBD` one. A node whose chain names no owner, a written null (`null` in any letter case, or `~`), a `null` default
and a tree with no config file all resolve to `none`. A package `README.md`
that cannot be read stops a module's walk: it may name the real owner, so the
module and its symbols, unless they name their own, have `owner` and
`owner_source` null, unknown, never the owner above it or the default.
`scripts/accountability_report.py` lists the `none` nodes and counts the
`default` nodes on their own line, by the `TBD` each answers to, and lists the
unknown ones on a third. Independently, at commit
time `check_F` holds each `kind: tool`/`agent` frontmatter doc owned (it
inspects frontmatter only, not corpus nodes): a `TBD` owner inherits
`config/project.json` `accountability.default_owner`, and with no default set
the doc is an error naming the key; a written null is an error naming the
doc, which the default does not cover; a missing owner warns. An owner outside
the grammar above is an error naming the doc and the grammar in **every**
governed document's or `README.md`'s frontmatter, whatever its `kind`, because
the corpus would otherwise read a quoted `"alice"` as no owner with no gate
saying why; in a document of any other kind no owner, `TBD` or a written null
is no finding. A wiki node payload whose corpus row names no `owner_source`
carries a null one, unknown, which is not `none`, the claim that nothing owns
the node. check_F and the corpus read the
key the same way, so a `TBD` tool or agent doc check_F holds owned is a
`default` node in the corpus.

## 13. Authoring a new agent

A new `agents/<name>/` is done when it has: `__init__.py` (defines
`__all__`, re-exports the public entrypoint), a private `_brain.py`
(policy/prompt; gets its model from `models.get_model`, never a
provider), a markdown `prompt.md` (system prompt), a `tools.md`
manifest, and `README.md` + `AGENTS.md` (+ the one-line `CLAUDE.md` import). Default
any model call / state change to **dry-run** (`execute=False`). The
`index_enforcer`/`wiki_navigator` examples return frozen dataclasses
(not a bare `str` like `triage`) because retrieval needs structured
citations + provenance — a deliberate, documented exception.

An agent here is an **in-process** brain (the host imports it; it gets its
model from `models/`). A service that crosses a **process boundary** to be
reached as an agent does not belong in `agents/` — it publishes an **agent
surface** (§14) instead.

## 14. Exposing a service as an agent (the agent surface)

A service that crosses a process boundary can be made discoverable as an
agent. Like every integration here, the **neutral concept comes first and the
vendor wiring is a thin adapter** (mirrors `models/` hiding a provider, §7
triggers hiding cron-vs-systemd, §9 third-party tools).

- **Neutral concept — the *agent surface*.** A service self-describes
  (`card`), answers (`ask`), and reports liveness (`health`). That contract is
  the `AgentSurface` protocol + neutral `AgentCard`/`AgentReply` in
  `src/backend/agent_surface/`. It carries no wire format, version envelope, or
  well-known path. **This is the standard**, and the root rules point at it.
- **Dialect — a thin adapter.** A wire format that serializes a surface is one
  interchangeable option. The shipped reference is **AAD** (Aion Agent
  Discovery) in `api/rest_fastapi/aad/`: it renders any `AgentSurface` to a
  descriptor (`/.well-known/aion-agent.json` + fallback), `ask`/`health`, and
  FastAPI's free `/openapi.json`. A second dialect (A2A, MCP-native, a plugin
  manifest) is a **sibling adapter over the same surface** — never an edit to
  the contract. The vendor name appears only inside the adapter, never in the
  contract or the root rules.
- **The opt-in rule.** Cross a process boundary ⇒ publish an agent surface
  (AAD is the default dialect). Compiled in-process ⇒ stay `function` (no
  port, no descriptor; §13). Do not add a network boundary just to be uniform.
- **Serve, don't discover.** A template service only **serves** its own
  descriptor. The consumer side (fetching arbitrary descriptor URLs, the SSRF/
  trusted-host allowlist, version normalization) is the platform's concern and
  is deliberately not vendored here.
- **Generated schema, versioned.** `config/agent_surface/aad-v1.0.schema.json`
  is **generated** from the `AadDescriptor` model
  (`make agent-surface-schema`), so the published wire contract can't drift
  from the code; `tests/integration/test_aad_conformance.py` is the CI gate.
  `aad_version` is `MAJOR.MINOR` — minor is additive-only, major is breaking, a
  shipped field is never mutated. `auth.kind` declares *that* auth is needed,
  never the secret; `none` is dev-only.

See `docs/guides/agent-surface.md` (how-to) and `docs/adr/keel/K-0002-agent-surface-and-discovery.md` (the decision).

## 15. Project facts manifest (`config/project.json`)

The repo is **polyglot by design** (Python backend, a TypeScript frontend,
protobuf + nginx at the edges), so "what is this project made of" is not a
single language — it is a set of **per-layer facts**. Those facts live in one
machine-readable manifest, `config/project.json`, enforced by
`check_structure.py` (`check_H`) so they cannot silently drift from the tree.

It is keyed **by layer/concern, never one global `language`**:

- `layers.<layer>` — per layer: a `language`, plus a `path` (backend) or a
  `root` + `available` stack list (frontend) and the chosen `stack` (`null`
  while the template still ships more than one — pick one, delete the rest).
- `layers.app` — the composition root `make run` runs (`scripts/run_app.py`):
  `{"language", "path", "module"}`, or `null` for a project with none. `check_H`
  errors unless `path` is a package with `__main__.py` or a `.py` file and
  `module` is the dotted form of that path's trailing components; an absent key
  is silent, so a project generated before it gets it through `copier update`.
  A project with no composition root makes two declarations with the `null`, or
  its gate goes red: the smoke test's marker in
  `make_targets.empty_test_selections` (its one test skips, and a tier that ran
  zero tests fails) and the target that runs `scripts/run_app.py` in
  `make_targets.effect_proof_skip` (it exits 2). When `copier update` brings
  `layers.app` to a project whose declared path is absent and whose pre-update
  manifest had no `layers.app`, the migration `scripts/jobs/declare_no_app.py`
  makes all three edits and names them.
- `transports` — `enabled` ⊆ `available`, a name→dir map of the shipped
  transports (REST / gRPC / nginx-edge / MCP).
- `practices.profiles` (optional) — the domain coding-practice profiles this repo
  has **enabled** (`{ "cuda": true, ... }`). The profiles themselves are *defined*
  in `config/practices.json`; this block only flips them on. `check_H` errs on a
  non-boolean flag and **warns** (never errs) on an enabled flag naming no defined
  profile — an inert flag activates nothing (see `docs/guides/coding-practices.md`).
- `structure.extra_toplevel` — the top-level directories this project adds beyond
  the §2 taxonomy, as a plain list of names (`["parked"]`; empty by default).
  `check_B` errors on an undeclared top-level directory, on a declared name that
  does not exist (stale) or is already a §2 row (redundant), and on a declared
  directory without `README.md` or `CLAUDE.md`. Its undeclared-directory hint
  names those two files only; check I also requires the `AGENTS.md` sibling and
  the exact one-line `CLAUDE.md` pointer. Check A validates `README.md` and
  `AGENTS.md` frontmatter. Names only: the directory's own
  `README.md` `summary:` says why it exists.
- `structure.project_checks` — absent or `null` (off) or one `extra_toplevel`
  name: the directory of this project's own structure checks
  (`docs/adr/keel/K-0014-project-owned-structure-checks.md`). The template never
  ships the key; a project adds it. Each top-level `*.py` module there defines
  `check(root)`, which returns `(tier, message)` pairs, and
  `check_structure.py` runs it after every lettered check, in file-name order,
  reporting `project:<stem>`; what a module reports through the gate's `err()`
  and `warn()` is its finding too. A project adds a rule here, never by editing
  `check_structure.py`, so `copier update` never merges that file. A project
  check only adds findings. `check_B` errors on any other value and on a
  declared directory with no module; a module name that is not a regular file
  (a dangling symlink), and a module that cannot load, has no callable `check`,
  raises, exits or returns a malformed value, is an error naming it.
- `make_targets` — the effect-label policy (§7): `unattended_vars` (the variables
  `$(WRITE_GUARD)` refuses under), `gate_runner_var` (the one the gate runner
  sets), `gate_effects` (the labels a gate may run; must hold `local`, must not
  hold `tree` or `write`), `write_shapes` (name suffixes that need the guard
  whatever the label says), `write_shape_exempt` (a target with such a name
  that is not a write, with the reason it keeps its label; `check_W` errors on
  an entry naming a target no makefile defines, no suffix matches, no label
  annotates or that is already `[write]`), `area_dir` (the directory of `<area>.mk` files, or
  `null`), `effect_proof_skip` (a `[local]` target the runtime sweep cannot
  run unattended, with the reason), `effect_proof_kept_dirs` (the XDG base-dir
  variables the sweep keeps while it runs each target under a fresh empty
  `HOME`, each valued with its path under `HOME`, used when the caller leaves
  the variable unset; `check_W` errors on a name that is not upper case, on
  `HOME` itself and on a path that is absolute, holds `~` or `$`, leaves
  `HOME` through `..`, or names `HOME` itself, as `.` does), `empty_test_selections` (a bare pytest
  marker a `-m <marker>` recipe may run zero tests of, with the reason; not for
  a compound expression, the whole suite or a run narrowed by `-k` or a path,
  which `tests/selection_guard.py` never exempts, and not a way to quiet a tier that has tests: an entry is
  stale, and fails the run, once a test of that marker runs, and `check_W`
  errors on an entry no `pytest -m` recipe selects), and `gate_vars` (the only `NAME=VALUE`
  variables the gate runner passes to make, e.g. `PY`; never one of make's own
  control variables such as `MAKEFILES` or `MAKEFLAGS`, `SHELL`, `WRITE_GUARD`
  or an `unattended_vars` name). `check_W` validates the block and errors when
  it is missing or malformed.
- `evidence` — where a gate leaves its evidence record: `dir` (a
  repo-relative directory `.gitignore` ignores; the record is
  `<dir>/<gate>.json` and each goal's junit report is `<dir>/junit/<goal>.xml`) and `schema`
  (the repo-relative path of the record's JSON Schema, whose
  `schema_version.const` is the version the record carries).
  `scripts/gate_evidence.py` reads the block through `scripts/config_loader.py`
  and refuses, with no record, a missing block or a path that is absolute or
  climbs out with `..` with exit 14, and an unreadable schema or a record or
  report path git would list with exit 2.
- `evals` — the eval harness (`evals/`, `scripts/run_evals.py`):
  `case_schema` (`config/evals/eval-case.schema.json`) and `report_schema`
  (`config/evals/eval-report.schema.json`), each the only owner of its format's
  `schema_version.const`; `dataset_dir` (`evals/datasets`, one `<suite>.jsonl`
  per suite); `report_dir` (`.evidence/evals`, which `.gitignore` must ignore:
  the run is refused with exit 2 otherwise); `threshold` (`1.0`, with
  0 < threshold <= 1: a suite passes when passed/total >= threshold, compared
  exactly); and `live`, holding `model` (`null`: `make eval-live` is refused),
  `max_calls` (`0`: the approved call cap, checked before any call) and
  `model_options` (`{}`: keyword arguments for the adapter `model` names).
  `spend_basis` maps an adapter name to `billed`, `notional` or `unknown`,
  which a live report records beside its call count; it may be left out, and an
  adapter it does not name is `unknown`.
  `evals/_config.py` refuses, naming the dotted key, any other missing key, an
  unknown or ill-typed key and a path that is absolute or climbs out with `..`.
- `traceability` — requirement traceability (§17; `scripts/traceability.py`,
  `scripts/trace_requirements.py`): `id_prefixes` (the closed list of id
  prefixes, each row a `prefix` such as `REQ-`, a `family` from `requirement`
  and `goal`, the exact count of `digits` that follow, and a `source` from
  `self` and `spine`); `specs_root` (`docs/specs`) and `tests_root` (`tests`),
  the two directories read; `marker` (`req`, registered in `pyproject.toml`);
  `gaps` (`{}`: a unit's id mapped to the reason no test names it);
  `no_requirements` (`null`, or the reason the project has no requirement
  yet); `matrix_path` (`.evidence/traceability/matrix.json`, which `.gitignore`
  must ignore: the run is refused with exit 2 otherwise); and `matrix_schema`
  (`config/traceability/matrix.schema.json`, the only owner of the matrix's
  `schema_version.const` and of its two length caps).
  `scripts/traceability.py` refuses, naming the dotted key, a missing, unknown
  or ill-typed key, a blank reason and a path that is absolute or climbs out
  with `..`; `scripts/trace_requirements.py` refuses one that resolves through
  a symlink.
- `child_env` — the environment a child process inherits (§7): `names` (the
  variables copied from the parent when present, e.g. `PATH`, `HOME`, the
  proxy and CA-bundle names), `prefixes` (letter-led and ending in `_`, e.g.
  `LC_`), `repo_context_names` (required, non-empty: the variables git binds to
  the repository it started a process in, held back unless a call passes
  `build_child_env(repo_context=True)`; none may appear in `names`, under a
  `prefixes` entry, in the `make_targets` variables or in
  `models.credential_env`), `credentialed_values` (optional, default `{}`: a
  copied variable mapped to the reason this project's children may receive
  the user information its value carries; `build_child_env` refuses any
  other copied value that carries it, and an entry no allowlist source copies
  is an error), `config_injection_names` and `config_injection_prefixes`
  (required, non-empty: the variables through which a parent hands git
  configuration, never copied from the parent; none may appear in `names`,
  under a `prefixes` entry (either prefix covering the other), in the
  `make_targets` variables, in `models.credential_env` or in
  `repo_context_names`; a prefix may hold inner underscores and ends in `_`),
  `credential_value_patterns` (required, non-empty: a lower-case label mapped
  to a regular expression searched in every copied value and every gate value,
  under the `credentialed_values` exemptions; a refusal names the label, never
  the value or the pattern; a global inline flag is allowed only at the
  pattern's start) and `login_name_schemes` (optional, default `[]`: the
  lower-case URL schemes whose user part is a login name, counted as a
  credential only with a password; empty means every user part counts). make's own control names (`MAKEFLAGS`, `MAKEFILES`, `MAKELEVEL`,
  `MAKEOVERRIDES`, `MFLAGS`) are reserved and refused. `check_X` validates the
  block through `child_env.child_env_policy` and errors when it is missing or
  malformed.
- `packaged_child_env` — optional: `path` is the directory, relative to the
  checkout and inside an `import_layers.search_roots` entry, where
  `scripts/child_env_copy.py` writes the packaged copy of the child-environment
  helper for `src/` code; empty (the template's value) declares none. A path
  under `tests/` or `scripts/`, absolute, with a `..` part, equal to a search
  root, with a second home or shadowed by an earlier root is refused.
- `models.credential_env` — per model adapter in `models.available`, the
  credential names its child process also receives
  (`{"claude-code-headless": ["ANTHROPIC_API_KEY", "CLAUDE_CONFIG_DIR"]}`).
  Names only; the values stay in the environment. `check_X` errors on an
  adapter that is not in `models.available`.
- `models.allowed_hosts` — per model adapter in `models.available` that sends
  a credential itself, the `host` or `host:port` entries it may send it to
  (`{"openai-compatible": []}`: empty, so every host is refused until one is
  listed). Each entry is in the one form `child_env.canonical_host_entry`
  returns, matched exactly, and `host` matches only the scheme's default port.
  A missing key allows no host. `check_X` errors on an adapter that is not in
  `models.available`, an entry in any other form and a duplicate. Defence in
  depth, not a sandbox (docs/adr/keel/K-0018-model-endpoint-host-allowlist.md).
- `launcher` — where a long script runs (§7; `scripts/launch.py`,
  `scripts/long_scripts.py`): `own_hosts_file` and `durations_file` (state
  paths, both git-ignored; a path reached through a symlink or one git would
  list is refused), `long_after_seconds` (default 600), `long_scripts` (a
  launch key mapped to its farm size `{cpus, mem_gb, minutes}`),
  `default_size`, `local_only` (a launch key mapped to the reason it never goes
  to the farm), `credentials` (a launch key mapped to `{model_adapter, names}`,
  the only credential names its process may receive), `limited.niceness`
  (default 10), `spare.max_load_per_cpu` (default 0.25) and `farm` (`adapter`,
  default `none`; `wait_seconds`, default 900; `adapters`, each of kind `none`
  or `argv` with a `submit` argv, an `env`, an `inside_env` list and its two
  reserved statuses). `load_launcher_config` refuses an unknown key, a missing
  one and a malformed value, and both scripts stop with exit 14 (`CONFIG`) before
  reading anything else.
- `adr` — the two ADR number spaces (§19): `project_dir` (the project's own
  ADRs, `docs/adr`), `template_dir` (the ADRs the template ships,
  `docs/adr/keel`; it must differ from `project_dir`), `template_prefix` (the
  prefix a template ADR's file name and display form carry, `K-`; it must not
  start with a digit), `number_digits` (`4`) and `template_adrs` (the file
  names the template ships in `template_dir`; the template writes this list and
  a project does not add to it). Every key is required and an unknown key is an
  error. `check_Y` validates the block and errors when it is
  missing or malformed in a tree that holds a `kind: adr` document.
- `work_naming` — how campaigns and slices are named (§20): `plan_kinds` (the
  frontmatter kinds a plan doc may have, `["design"]`), `slice_column` (the
  first header cell of a slice table, `Slice`), `campaign_id` and `slice_id`
  (the id templates, `CMP-<n>` and `CMP-<n>.S<m>`; `slice_id` starts with
  `campaign_id` and a literal separator), `backlog_id` (the regular expression
  a `Backlog:` trailer value matches), `slice_trailer` and `backlog_trailer`
  (the trailer keys, `Slice` and `Backlog`) and `adoption_boundary` (the last
  commit whose trailers are not judged, or `null` to judge every commit). Every key
  is required and an unknown key is an error. `check_Z` validates the block and
  errors when it is missing in a tree that holds a plan doc, or malformed.
- `doc_drift` — what a shipped document may not say (`docs/guides/doc-style.md`):
  `history_paths` (the path prefixes whose Markdown is history and may name a
  campaign, a slice or a moment: `docs/internals/CHANGELOG.md`, `docs/adr/`, `docs/design/`;
  every other Markdown file, and its `.md.jinja` twin, is a shipped document)
  and `forbidden_phrases` (a regular expression mapped to the reason it is
  refused: a phrase true of one machine or one person, never a literal host,
  port or path). `tests/integration/test_doc_drift.py` reads both; in a shipped
  document's prose (code spans and fences are illustrations) it refuses a
  concrete `work_naming` id with any prefix, a forbidden phrase, a loopback
  port that no non-Markdown file declares, while the excluded-path rule (in the template, `tests/integration/test_doc_drift_proof.py`) scans every shipped text source for paths under unconditional `docs/` exclusions only, without a history or table waiver, and exempts only the module-level copier-absent `pytest.mark.skipif` guard using `_TEMPLATE_ONLY` (other exclusions, including Copier defaults, generated views and template-only tools, and conditional entries are outside this rule). It fails when the block is missing or malformed.
  A project moves its own dated prose under a history prefix, or adds one.
  Two collections refuse a report of a change, and each fails a different scope.
  `tests/integration/test_change_comment_gate.py` fails a Python code comment
  that opens with a `change_comments.phrases` entry.
  That gate test reads no Markdown.
  `scripts/jobs/review_docs.py` reads the same list in shipped prose, and
  reports a thought that opens with an entry as an advisory that never fails,
  because in prose a bare opener such as "now" or "added" is as often a present
  claim as a report.
  `tests/integration/test_doc_drift.py` fails shipped prose that matches a
  `doc_drift.forbidden_phrases` regex.
  Its phrase scan reads Markdown prose only, and skips code spans, fences and
  every document under `history_paths`.
  `tests/integration/test_copier_generation.py` fails when a generated
  project's own `test_doc_drift.py` passes a planted compound report form, or
  fails on a present claim, a code span, a fence or a history document.
  The same block names the documents a newcomer reads, and
  `tests/integration/test_doc_drift.py` holds each: `one_hop` (an entry document mapped to the documents it must link to
  directly), `layout_heading` (the root README section whose tree lists every
  top-level directory that ships), `roster` and `audiences` (the guide index,
  whose rows each name their readers from that vocabulary, in its order),
  `limits_guide` (the guide that names every waiver the checkers, the
  child-process allowlist and this test grant, and holds the exit-code table
  `scripts/exit_code_table.py` generates for every script `make <gate_target>`
  runs) and `upgrade_guide` (the guide that gives every
  copier task and migration its own row in copier's order, names every
  exclusion and states the copier version floor; template only).
  The block also names the two reference documents, and
  `tests/integration/test_reference_drift.py` holds each: `settings_reference`
  (`docs/reference/settings.md`, whose rows equal every key of the JSON files
  `check_structure.py` reads, every copier question, make variable,
  environment variable and command-line flag, each with its literal default)
  and `features_reference` (`docs/reference/features.md`, whose rows equal
  every feature the tree declares, each stating its limits and the copier
  answers under which it ships).

- `template.twins` (template repos only) — keel is itself a copier template, so
  every `*.jinja` file is declared here with what it is FOR: `parity` (must
  reproduce its plain sibling except where templated), `divergence` (must **not**
  — the difference is the point, e.g. `.gitignore.jinja` drops the
  `.copier-answers.yml` ignore so a descendant keeps its upgrade channel), or
  `generated` (copier writes it into a new project and the template commits none
  of its own). `check_N` enforces it render-free, so it runs in the 3.6
  pre-commit gate; the byte-exact rendered comparison lives in
  `tests/integration/`. A generated project is **not** a template: it inherits no
  declarations, and `check_N` stays silent until it adds a twin of its own.

`check_H` **errors** on a hard contradiction (a declared `path`/`stack`/
`enabled` transport dir that is missing; a `layers.frontend.root` that resolves
outside the project; `enabled` not in `available`; a
`backend.python` that disagrees with `pyproject.toml`'s `requires-python`) and
**warns** on an *undeclared leftover* — a stack dir under the frontend `root`,
or a transport dir under `api/`, that the manifest doesn't list. So a stack you
forgot to record (or meant to delete) is surfaced, not blocked. It validates
the three optional blocks the same way: a `runtimes.default` or
`models.default` that is not in its block's `available` map, and an engine or
adapter whose directory does not exist, are errors; a non-boolean
`practices.profiles` flag is an error and an enabled flag naming no profile
`config/practices.json` defines is a warning. The two `default` keys are
declarative: `runtimes/registry.py` `DEFAULT_RUNTIME` and `models/registry.py`
`DEFAULT_MODEL` decide what code gets when it names no engine or adapter, and
no check ties each pair together. A missing `config/project.json` is an error:
`check_H` reports that no project fact can be judged until it is restored.
Frontend confinement uses `scripts/git_tree.py` `confined_path` when the check
runs; a link swapped later is not caught.

**One reader.** Code reads `config/project.json`, `config/practices.json` and
the variables they declare only through `scripts/config_loader.py`: `read` opens
and parses a file, `resolve` judges each key against its `KEYS` row, and `env`
reads a declared variable by name. A key's type and default live in its `KEYS`
row, never in a `.get(key, default)` at the reader, and its
`docs/reference/settings.md` row quotes the `[using default]` line the loader
writes when the key is unset (`tests/integration/test_config_default_lines_docs.py`).
A variable wins over the file only for a row that names it. An unset required
key or a wrong value is refused by name, and the entry point exits 14
(`CONFIG`). `tests/integration/test_config_reads_gate.py` fails a direct read
under `config_reads.roots` that `config_reads.allowed` does not excuse with a
reason; that map only shrinks, and a module it lists still exits 2 on a config
fault until it moves onto the loader. A shell script under those roots that
names config/project.json or config/practices.json in its code is red too;
it prints a value with `scripts/config_get.py KEY` instead.
`scripts/check_structure.py` reads both config files through the loader's `read`,
lets the loader alone decide absence, memoizes a refusal as one finding per
loader line per path, and skips conclusions in `check_H` and its siblings that
need the refused data. A directory at either config path or an I/O failure is
a refusal; only `ConfigAbsent` takes the absent-file defaults.
`docs/adr/keel/K-0022-one-config-loader.md` is the accepted decision.

Why JSON here, and why this and not prose: a manifest is read by **code** (a
deterministic gate), whereas `AGENTS.md` prose is read by a **model**
(advisory) — they're complementary, not rivals. JSON specifically because the
checker must run under the host's old `python3` in pre-commit, where `tomllib`
(3.11+) is absent; stdlib `json` parses everywhere. TOML stays right for
runtime tunables (§8). `config/project.json` is a committed **decision** (like
the generated agent-surface schema, §14) — read by the checker, not the app.

## 16. Agent control flow (`runtimes/`): a neutral Plan, engines are adapters

An agent's reasoning is a *policy*; the order its steps run in is *control
flow*. Keep control flow a **neutral concept** and make the execution engine
one interchangeable adapter — the same rule as `models/` (providers), triggers
(cron vs systemd, §7), and the agent surface (dialects, §14). LangGraph being
open-source does **not** exempt it from this (§9): the coupling the rule bans
lives at the import/API boundary, not the licence.

- **Neutral concept — the `Plan`.** An agent declares its flow as a `Plan`: a
  flowchart of typed `Step`s and `Edge`s, defined in `runtimes/` alongside the
  `Runtime` ABC. A `Step` carries an `effect` from the §10 `tool_effect`
  vocabulary (`read-only` | `writes` | `model-call`); an `Edge` may carry a pure
  `when(state)` predicate. This makes branching **inspectable data**, not nested
  `if`s, and puts the **dry-run effect-guard in one place**: a `writes` or
  `model-call` step is skipped — its `run` is never invoked — unless the run is
  authorized with `execute=True`.
- **Default engine — stdlib, reproducible.** The default `Runtime` is the
  pure-stdlib `inprocess` walker; it is the *reference semantics* and is what
  CI, pre-commit, and the app always get — no dependency, no install.
- **Vendor engine — one adapter, lazily loaded.** A graph engine such as
  **LangGraph** is *one* `Runtime` adapter (`runtimes/langgraph_adapter.py`),
  selected by name (`get_runtime("langgraph")`) and registered **lazily** so the
  default path imports nothing extra. Its dependency is an **optional extra** in
  `pyproject.toml` (`[project.optional-dependencies] langgraph`), never in
  `dependencies`. The vendor name appears only inside that adapter and its
  registry thunk — never in `contracts.py`, the default engine, or any `agents/`
  brain. A second engine (Burr, pydantic-graph, a durable executor) is a sibling
  adapter over the same contract.
- **Adapters change execution, never semantics.** Every engine produces the same
  final state and honours the same dry-run guard and edge order as the
  `inprocess` reference — machine-checked by
  `tests/unit/runtimes/test_runtime_equivalence.py` (skipped when the optional
  engine isn't installed).
- **The opt-in rule.** Default to `inprocess`. Adopt a heavier engine **per
  agent** only when a real trigger arrives — durable resume across a crash
  (checkpointer), mid-flow human approval (`interrupt()`), or a genuine
  cycle/fan-out — not for uniformity. A linear 1–2 step agent stays a Plan on the
  default engine (or need not adopt one at all).
- **Manifest.** `config/project.json` carries an optional `runtimes` block
  (`default` + `available`), validated by `check_structure.py` (`check_H`).

See `docs/guides/agent-runtimes.md` (how-to) and
`docs/adr/keel/K-0003-agent-control-flow-runtime.md` (the decision).

## 17. Development loops (how to work in this repo)

Code here is produced by **bounded, gated loops**, not one-shot edits — and any
agent working in the repo follows them by default (the imperative form is in the
root `AGENTS.md`; the playbook with examples is `docs/guides/dev-loops.md`). These
govern *how you work*; their executable analog — a loop a program runs unattended
— is a `Plan` on a `Runtime` (§16, `runtimes/`), the same shape expressed as data.

- **Slice work vertically.** The tree is layered (`app → {frontend, backend} →
  shared`, plus transports/agents/runtimes), but decompose *work* across those
  layers into vertical slices: each unit is one capability end-to-end, not one
  whole layer at a time. A slice is independently verifiable, so it maps to one
  convergence pass and one TDD cycle (+ an e2e scenario if user-facing). Splitting
  by layer or dimension is for read-only review/research sweeps, not for building.
- **Test-first (TDD).** New or changed `src/` behavior is driven by its mirror
  unit test (root `AGENTS.md`; `tests/AGENTS.md`): red (a test that fails for the
  right reason) → green (smallest change that passes) → refactor (with the suite
  green). A public symbol without a test is unfinished.
- **Bounded convergence loop.** When a change spans more than one file or can't
  be finished and verified in one edit, write the plan down, then work it in
  passes: each pass does the next slice (one capability end-to-end), runs
  `make verify`, and commits.
  Re-derive the worklist from the repo each pass (search before assuming
  something is unbuilt) so progress lives in the tree and the commits, not in one
  ever-growing context; delegate heavy reads to a subagent. Stop at the written
  done-condition, or at a pass cap (default 5 when the task gives none) — then
  report done-vs-remaining instead of starting another pass.
- **End-to-end coverage.** A new user-facing flow (route, page, transport
  endpoint) gets a `tests/e2e/` scenario that exercises it through its public
  surface; name it by scenario, not by a source file.
- **Requirement traceability.** A requirement a `kind: spec` document states
  is named by a test or is a documented gap. A requirement is a heading that
  opens with an id (`REQ-0001`; an ATX heading, since a line of only `=` or `-`
  directly under text is refused), carries an `- EARS:` sentence, a `- Status:`
  word and a `- Rationale:` line (a requirement without one is refused), and a
  numbered criterion is a `- AC-<n>: <text>` line below it. A test names its unit with
  `@pytest.mark.req("REQ-0001#AC-1")`. A bare requirement id never covers a
  requirement that has numbered criteria.
- **Run the ship set every round.** In a template checkout, a fix or review
  round, doc-only included, runs `make test-fast`, then `make test-ship`, before
  full `make verify`. The fast tier derives the collected suite's complement
  from `tests.ship_set`, with no second list. The loader reads
  `tests.ship_set`; `tests/integration/test_copier_ship_set.py` derives the
  modules that render a project from Copier API calls and child-process argv
  across `tests/`, following helper imports and fixture requests. It fails an
  unresolved render binding or an incomplete or stale list. The cost this avoids is a full-verify rerun of about
  1 h 50 min after a generated-project failure
  (`docs/guides/dev-loops.md`).
- **The gate is the judge.** "Done" means `make verify` (`preflight` + `check-all` + `secret-scan` + `lint` +
  `typecheck` + `test` + `trace` + `eval` + `test-fe` + `test-sh`) is green; step transitions and completion gate on the
  real exit code, never on a model's self-report. A loop runs its gate through
  `scripts/run_make_target.py`, which runs only a target labelled inside
  `make_targets.gate_effects` and fails one that changed the tree (§7).

`make preflight`, `make test-fe-unit`, `make test-fe-e2e` and `make fe-browsers`
share the Makefile's `REQUIRE_FE_INSTALLS` guard. Each frontend app needs
`node_modules/.package-lock.json`, the marker npm writes when installation
finishes; a non-empty directory without it is an incomplete install. The
guard refuses with exit 2, naming the app and `make fe-install` before later
work runs. If Node times out or cannot start, preflight names the failure and
exception and advises checking `node` on `PATH`. A Playwright browser probe
that exits nonzero or returns empty output names `scripts/preflight.py`
`_BROWSER_PATH`, the installed Playwright version (or unreadable metadata),
and the first non-blank stderr line when present. Only these probe refusals
advise updating the probe or setting
`layers.frontend.journey.browser_executable`.

These are conventions an agent follows, not gated by a structural check today: no
check verifies the test mirror, that a test came first, or that it exercises the
code. The real gate is `make verify` (a red suite fails it); TDD itself is a
behavioral discipline, not something a static check can certify. One part of
end-to-end coverage is gated: `tests/integration/test_e2e_coverage.py`, run by
`make test`, derives every endpoint an enabled transport serves from the code
and fails when one is named by no `@pytest.mark.endpoint` scenario under
`tests/e2e/` and is not exempt with a reason in `config/project.json`
`e2e.exempt`. It checks the naming, not that the scenario asserts anything
meaningful; a page is not an endpoint it derives.

Requirement traceability is gated too: `scripts/trace_requirements.py`, run by
`make trace` as a `make verify` goal, gives every criterion, and every
requirement that has none, one verdict from `covered`, `gap` and `uncovered`,
and writes them to `config/project.json` `traceability.matrix_path`. It exits
1 on an `uncovered` unit, on a marker or a `traceability.gaps` key that names
no defined unit, on a gap for a covered unit, and on zero requirements with no
`traceability.no_requirements` reason; it exits 2 when it cannot judge.
`scripts/traceability.py` holds the one parser of an id, and
`traceability.id_prefixes` is the closed list of prefixes it accepts: an
unlisted prefix is refused, never guessed at.
`tests/integration/test_requirement_trace_gate.py`, run by `make test`,
judges the same tree with the same code. It checks that a test names a
requirement, not that the test asserts what the requirement says.

## 18. Generic solutions (solve the class, not the case)

Code here is meant to stay **generic**: this is a *template*, and everything
built from it should solve the broader problem, not the one example in front of
you. The recurring failure mode — for humans and for an LLM alike — is
**overfitting to the sample**: given an eval, a golden file, or one failing test,
you make *that* case pass by hardcoding its expected answer, special-casing its
specimen value, or pasting its datum into the code, instead of deriving the
result from the inputs. The example is evidence of the rule; it is not the rule.
This is the same neutral-concept-first instinct the rest of these conventions
take — a provider behind `models/` (§7), a tool behind a thin adapter (§9), a
wire dialect behind the agent surface (§14), an engine behind a `Plan` (§16):
**name the general thing first; the concrete instance is one interchangeable
case of it.** It is the discipline sibling of the development loops (§17): there
the test is the pressure that keeps you honest, here it is the rule the test only
samples. The playbook with worked examples is `docs/guides/generic-solution.md`.

- **The eval is a sample, not the spec.** A golden set, a fixture, or a failing
  case *illustrates* the behavior; it does not *define* it. Read a row as "the
  rule must also produce this", never as "the rule is this row". Generalize from
  the example to the property it demonstrates, then satisfy the property.
- **Name the general rule before you special-case.** Before adding
  `if x == "<specimen>"`, state the rule the specimen is an instance of and
  implement *that*. A special-case branch is justified only when the general rule
  genuinely has a discontinuity there — and then it is documented as such, not as
  a way to turn one test green. An enum-style dispatch over a fixed, documented
  set of kinds *is* the general rule; a lone branch that exists only to pass one
  case is not.
- **Derive, don't hardcode the answer key.** Compute outputs from inputs. A
  literal lifted verbatim from a test's expected value and embedded in `src/`
  logic is an *answer key*: it makes the sample pass while teaching the code
  nothing. A value that genuinely is content — a slug, a catalogue row, a curated
  title — belongs in a declared registry (`*_data.py`, fixtures, a `kind: config`
  module per §8), not in a branch; logic reads data, it does not memorize it.
- **Name the constant, or annotate the literal.** A meaningful literal in logic
  is either promoted to an `ALL_CAPS` named constant (naming *is* the general
  move) or, when it is deliberately a fixed token, annotated
  `# generic-ok: <reason>` so the next reader knows it was a choice.
- **When a golden test fails, fix the generator — not the golden.** If output
  drifted from a committed golden, ask *which is right*: change the producing
  logic if the golden is correct, or regenerate the golden (and say why in the
  commit) if the behavior legitimately changed — never tweak the code so it emits
  exactly the stored bytes for that one input.
- **A patch is not a fix.** If a change only makes the named failing case pass —
  and a slightly different input of the same class would still fail — you patched
  the symptom. The fix is the smallest change that makes the *whole class* pass,
  with a test (§17) that samples more than the original case.

A *backstop*, not a gate: `scripts/check_generic.py` (run via `make advise`,
gate `report`) flags the highest-confidence smell — a distinctive literal that a
test asserts as an expected value (an `==` operand or `assertEqual` argument)
**and** that also appears hardcoded in non-data `src/` logic (an "answer key in
source"). It excludes data/registry modules (`*_data.py`, fixtures, `conftest`),
literals named as `ALL_CAPS` constants, and trivial literals, honours a
`# generic-ok: <reason>` pragma, and **always exits 0**. It is catalogued with gate `report` in §6's suite and in
`docs/guides/deterministic-checks.md`.

This is a convention an agent follows, not gated by a structural check: the
advisory linter never fails the build, and a static check cannot *prove* code is
generic — genericity is a property of the input space, not of the source text. So
`check_generic.py` only points at one specific, high-confidence smell (a memorized
answer key) and stays silent on legitimate data. The real pressure is behavioral:
behavior-asserting tests (§17) and review. Treat a flag as a question to answer,
and the rule above as the actual standard — never a green checkmark labelled
"generic".

A sibling advisory, `scripts/check_practices.py` (also `make advise`, gate
`report`), applies the same *advisory, never gates* discipline to coding-practice
smells — a provider constructed inline instead of injected, a long `isinstance`
chain, a `# hot-path` class without `__slots__` — honouring a `# practice-ok:
<reason>` pragma and always exiting 0. Which practices are *gates* (ride
`make verify`) versus *advisories*, and the universal-vs-domain split, live in
`docs/guides/coding-practices.md`, sourced from the `config/practices.json`
registry.

## 19. ADR number spaces

A template's ADRs and a project's ADRs are numbered in two separate spaces, so
neither can take a number the other already holds.
[ADR-K-0013](docs/adr/keel/K-0013-template-and-project-adr-number-spaces.md)
is the decision; this section is the rule.

- **The project space.** A project's own ADRs live directly in
  `config/project.json` `adr.project_dir` (`docs/adr`) as `NNNN-<slug>.md`,
  numbered from `0001`, with `adr.number_digits` digits. The display form is
  `ADR-NNNN`.
- **The template space.** The ADRs the template ships live directly in
  `adr.template_dir` (`docs/adr/keel`) as `<prefix>NNNN-<slug>.md`, with
  `adr.template_prefix` as the prefix (`K-`). The display form is `ADR-K-NNNN`.
  `copier update` writes these files, and `adr.template_adrs` names each one;
  a file there the list does not name is an error, because the template's own
  next ADR of that number would meet it on update. A project's own decision
  goes in the project space.
- **An ADR lives directly in one of the two spaces.** A `kind: adr` document
  in a subdirectory or any other folder is an error: it would never be
  numbered against the rest of its space.
- **The display form names the space.** An ADR's frontmatter `title:` and its
  heading begin with its display form and a colon (`ADR-0003:`,
  `ADR-K-0003:`). A citation of a template ADR uses `ADR-K-NNNN`; a bare
  `ADR-NNNN` names the project's own ADR.
- **A number is unique within its space.** A project's `ADR-0010` and the
  template's `ADR-K-0010` are two decisions and neither blocks the other.
- **A moved ADR keeps its `id:`.** The corpus resolves an ADR by its frontmatter
  `id:`, so a template ADR moved into the template space keeps the id it had.
- **An edited template ADR the template retires is kept.** On `copier update`,
  `scripts/jobs/keep_edited_retired.py` puts back a file the update deleted
  when the project's copy differs from the template's in anything but the
  `updated:` value, and names it on stderr. The kept copy shares its `id:` with
  the template's new file, so `check_A` errors until the project resolves it as
  `docs/adr/README.md` describes. A later `rm` migration still deletes the
  path it names, so `make audit-project`'s `retired` group names each edited
  file the update would delete before it runs. A template ADR that conflicts
  on update only in its `updated:` stamp is settled to the later date by
  `scripts/jobs/resolve_stamp_conflicts.py`; any other conflict keeps its
  markers.

`check_Y` holds every ADR file in either space to this rule (§6). The spaces are
configuration (§15), not code: a project that keeps its decisions elsewhere
changes the `adr` block, and `check_Y` judges that layout instead.

## 20. Work naming: campaigns and slices

A unit of work has one name, so a plan row, a commit and another repository's
ledger can all point at the same thing. `check_Z` holds the plan docs to the
rule below, and `tests/integration/test_work_trailers.py` holds the commits to
it. `config/project.json` `work_naming` (§15) holds the grammar, so a project
that names its work differently changes the block, not the checks.

- **A campaign is `CMP-<n>`.** A campaign is a bounded run of work with one
  goal and a cap, numbered from 1 across the repository with no gap. A plan doc
  declares it with a heading that names exactly one campaign id, such as
  `## CMP-3 — what blocks the next update`, above its slice table.
- **A slice is `CMP-<n>.S<m>`.** A slice is one end-to-end capability (§17),
  delivered as one commit on a green gate, numbered from `S1` within its
  campaign in document order. A number has no leading zero, so `CMP-1.S1` has
  one spelling. `S` is the letter because project-jarvis uses `C0` to `C8` for
  its risk classes, and a `C` would read as one of them.
- **A pass is counted, never named.** A pass is one turn of the convergence
  loop (§17). It has a count and a cap, not an id: the slice it works on is the
  name. The word "phase" is retired; a step of a loop is a step.
- **A plan doc is where ids are declared.** A plan doc is a Markdown document
  whose frontmatter `kind` is in `work_naming.plan_kinds` and that holds a table
  whose first header cell is `work_naming.slice_column`. Each row's first cell
  is a slice id, bare and without backticks. A table with any other first
  column, such as a `Phase` or `Pass` table, is prose.
- **A mention resolves.** A campaign or slice id written in prose in any
  Markdown document names one a plan doc declares. A token is read whole, so
  one shaped like an id but outside the grammar, such as `CMP-1.S02` or
  `CMP-1.S9a`, is a finding rather than a mention of `CMP-1`. Code spans and
  fenced blocks are examples and are not read.
- **A cross-repository id carries its project.** `<project>:CMP-<n>.S<m>`
  names another repository's slice, where `<project>` is that repository's
  `config/project.json` `name`, such as `project_jarvis:CMP-2.S1`. This
  repository does not judge a foreign id, because it cannot see that plan; a
  prefix with its own `name` is judged like a bare id.
- **A delivering commit says which slice.** The commit that delivers a slice
  ends its message with a `Slice: CMP-<n>.S<m>` trailer, in the last paragraph
  beside `Co-Authored-By:`. A commit carries at most one, with a bare id that
  a plan doc in the tree declares. An optional `Backlog: <ID>` trailer names the
  backlog item, and its value matches `work_naming.backlog_id`. A key spelled
  in another case is a finding. So is a `Slice:` or `Backlog:` line above the
  last paragraph whose value has the shape of the id that key carries, because
  git reads trailers only there; a line such as `slice: split the parser` is
  prose and is not judged.
- **Create the plan doc first.** Write the plan doc and its row before the first
  commit with a `Slice:` trailer, or the trailer test reports an id that nothing
  declares. Reserve a campaign id on `main` with the plan commit that opens it
  before its lanes branch, because check_Z requires campaign numbers with no gap.
- **Adopting in a project with history.** `work_naming.adoption_boundary` names
  the last commit before a project adopted trailers; the trailer test judges
  only the commits after it. A boundary that is not an ancestor of `HEAD` fails
  the test rather than judging nothing. `null` judges every commit.
- **Requirements are not slices.** A requirement (`REQ-...`) is a standing
  property of the product, and a slice is an event that changes it. One slice
  can touch many requirements and one requirement many slices, so neither id
  contains the other, and this section does not name requirements.

What `check_Z` does not judge: commit history (the trailer test does), a
foreign-prefixed id, whether one slice id was reused across several commits,
and tables whose first column is not the slice column.
