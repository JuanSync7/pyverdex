---
schema: keel-doc/1
title: Documentation style — how prose is written here
kind: doc
form: guide
layer: n/a
status: template
owner: TBD
tags: [documentation, style, rosters, citations, freshness, guide]
summary: The canonical statement of how documentation is written in this repo — the judgment half above the gated floor. What a document is for, one claim per sentence, the discriminator between siblings (rosters and NOT lines), the citation grammar, freshness as a fact, the plain imperative over BCP 14, idempotency stated and proven, and what the gate checks versus what a reviewer must judge. The twin of python-style.md.
id: docs-guides-doc-style
created: 2026-09-02
updated: 2026-12-27
visibility: internal
canonical: true
---

# Documentation style — how prose is written here

This is the documentation twin of `python-style.md`: the judgment that sits
above the gated floor. `scripts/check_structure.py` proves what a rule can
prove about the docs — every link and `§N` resolves (`check_Q`), every roster
matches its directory (`check_S`), every tool spec has its seven sections and
its `- NOT` line (`check_F`), every `##`-annotated target is in `make help`
(`check_P`), the checks table and the triggers that run the checks agree on
one membership (`check_R`) — and
`scripts/jobs/review_docs.py` proves that `updated:` is not a lie. This guide is
itself held to that standard: `check_U` fails the build if it stops being named
within one hop of the root `AGENTS.md` (named there, or in a document named
there), because a style guide nobody is pointed at governs nothing. Everything else
on this page is what those checks cannot decide and a reviewer, human or
agent, holds you to. Where a rule below is gated, the gate is named; where
it is not, that is deliberate, and the reason is given.

## 0. The priority order

**Unambiguous, then complete, then short.** A reader should never have to
guess which of two things a sentence means, and never have to hold a
question open because the document declined to answer it. Length is the
price of the first two, paid willingly; a long document that answers every
question beats a short one that raises them. Cut words, never claims.

The reader is someone who knows the domain and has not read the rest of the
repository. Write so that the thought has already been done for them: the
decision, its reason, the alternative rejected, the thing to do next.

## 1. What a document is FOR

Every document has one job, declared in its frontmatter `kind:` and its first
paragraph, and it does not do a sibling's job:

| `kind` | Its job | Not its job |
|---|---|---|
| `readme` | orient: what is here, what each member is for, what it is *not* for | teach a procedure (a guide) or record a decision (an ADR) |
| `rules` (`AGENTS.md`) | the imperatives an agent follows in this directory | explain why at length (link the rule that does) |
| `doc` | a living document whose purpose is declared by `form` | record an immutable decision (an ADR) |
| `adr` | one decision, its context, its alternatives, at one moment — immutable once accepted | a living catalogue (supersede it; never edit the decision) |
| `design` | per-feature technical design, code contracts and campaign plans (`plan_kinds` in `config/project.json`) | a run record, or a keel-only plan placed in `docs/design/`, which `copier.yml` ships (put that plan in the `internals/` cabinet, which it excludes) |
| `spec` / `tool` | a contract: command, purpose, when (and when NOT) to use, args, output, effects | narrative |

`form` describes a document's purpose, is required on `kind: doc` and forbidden on other kinds, and takes its closed values from `FORMS` in `scripts/check_structure.py`, enforced by `check_A`.

`tests/integration/test_heading_contract_gate.py` checks root README and new
ADR heading order against the optional `headings` tuples in
`scripts/document_kinds_data.py` `DOCUMENT_KINDS`. Folder READMEs carry a fenced
skeleton rendered from their kind's row; the same gate fails drift.
Template-space K- ADRs below `adr.template_contract_from` (5) are exempt;
project ADRs are judged from 0001. The defence-record gate owns the record,
and check_S alone judges `What ships here`.

When a document and the rule it describes disagree, the rule wins and the
document is the thing to fix.

## 2. Rosters and the discriminator (gated — `check_S`, `check_F`)

Two things that look alike sitting side by side, with nothing that says why
they are two, is the documentation failure a reader feels most. Each part
describes itself well; nothing states the **discriminator**. This repository
mandates two-artifact decompositions everywhere (trigger and doer, adapter and
tool, neutral surface and wire adapter — CONVENTIONS §7, §9, §14), so it is
unusually exposed.

The fix is structural. A directory README that declares `## What ships here`
carries a **roster** (CONVENTIONS §2): every member named once in a `Member`
column, and a `Not for` cell on every row that says what a reader must *not*
reach for that member to do — **naming the sibling that does it**. A tool spec
carries the same discriminator as a `- NOT ...` bullet under `## When to use`.
The gate proves the cells exist and the members match; only you can make the
cell true. A `Not for` cell that says "everything else" or "n/a" is a cell
that declined to answer.

Write the discriminator from what the code does, not from what the names
suggest: `rebuild_index.py` and `build_corpus.py` both say "index", and the
roster says one writes a README list nothing reads and the other writes the
graph every agent queries.

## 3. Citations and links (gated — `check_Q`)

A reference is an edge of the knowledge graph, and it is written in one of two
closed forms so a machine and a reader parse it the same way:

- **A relative Markdown link** `[text](path#anchor)` names a file, a directory,
  or a heading that exists. Inside fenced or inline code it is an illustration,
  not a link.
- **A section citation** `§N` names a numbered heading. A bare `§N` **always**
  cites `CONVENTIONS.md`. A section of any other document is cited by naming
  the document immediately before the sign — `docs/guides/python-style.md §3`,
  backticks, a comma or a line break between them or not. A bare `§N` never
  means "this document": that reading turns ambiguous the moment a guide
  numbers its own sections. A `§N` counts everywhere, code included: a quoted
  help string cites the same section a sentence does.

A backticked repository path (`scripts/check_structure.py`) is a **mention**:
the corpus turns it into an edge when it resolves, and `make advise` lists the
ones that do not. Prefer the root-relative spelling; a bare basename used as a
noun (`check_structure.py`) is prose, and the graph cannot follow it.

Keep every shipped Markdown document reachable from the root `README.md`
through Markdown links in READMEs or documents whose frontmatter says
`form: index`.
`tests/integration/test_doc_index.py` follows only those index edges; a prose
path, a link inside fenced or inline code, an image, an HTML comment or a link
only in a leaf document supplies no index edge.
The gate uses the same Copier exclusion matcher as the document-drift gate,
counts a `.md` file and its `.md.jinja` twin once using the twin's source, and
allows a conditionally excluded document to be absent.
It prints document, index, edge and orphan counts, and fails on any orphan or
on zero documents, indexes or edges.
The template's documentation index has a divergence twin so generated projects
omit the maintainer-only cabinet link and links to answer-pruned documents.

## 4. Statements: one claim per sentence, and name the mechanism

A sentence makes one claim, and the claim is checkable. "The gate enforces
this" is not checkable; "`check_Q` errors on a `§N` no numbered heading
answers" is. When a document says something is enforced, advised or judged,
it names the check letter, the make target, the test, or the guide that does
it — the `enforced_by` field of `config/practices.json` is the machine-read
form of the same habit, and `check_T` proves those names resolve.

For check-name citations, `.` before a name is not read only without spaces; `=` after a name is not read with or without spaces; `==` after a name is read with or without spaces; an unqualified `check_` name with one capital names a member of `check_structure.CHECKS`, every other `check_` name names a Python module stem or function or class definition, and prose check letters (including lists and ranges) name members of that same registry, with inline code read as prose is and fenced examples exempt (`tests/integration/test_doc_drift.py`).

The shared Markdown scanner follows CommonMark fence boundaries with at most
three spaces past the container's content column.
Container and list rules follow cmark-gfm, which renders these documents on the
forge. HTML block start condition 4 follows CommonMark 0.31: `<!` followed by an
ASCII letter of either case. A cmark-gfm built on an older spec may read that
condition differently.
A backtick opener's info string contains no backtick, and a closer uses the
same character, at least as many times, followed only by spaces or tabs.
A triple-backtick inline span is read as a check-name citation.
The scanner follows list content columns, blockquote prefixes and paragraph
interruption; a container's end closes its fence.
HTML block types 1 to 7 hide every line they hold.
Type 6 may interrupt a paragraph; type 7 may not.
Types 6 and 7 end before a blank line, including spaces or tabs alone.
A quote line holding only `>` is blank within that quote.
Closing tags and fence-looking lines do not end these blank-ended blocks;
container loss ends every HTML block. Type-6 tag names are fixed grammar data
in `scripts/markdown_html_data.py`, not project policy (CONVENTIONS §18).
Complete inline comments are blanked within one paragraph, while comments inside
fences stay code. These rules are pinned by
`tests/unit/scripts/test_check_structure_fences.py` and the check-name cases in
`tests/integration/test_doc_drift_proof.py`
(`test_check_citations_follow_shared_fence_boundaries`).
A `<!--` inside a code span still opens a comment for this grammar, although
CommonMark section 6.1 gives the code span precedence. If that comment closes
later in the same paragraph, the intervening text after the code span is not
checked.
Check-name definitions in Python template
twins are read after removing Jinja statement, expression and comment tags,
keeping newlines, and a definition whose name a tag touches is not read;
source that still cannot be parsed fails with its path and
line rather than dropping its definitions.

Numbers are measurements, and a measurement says when and how it was taken
("57 links and 132 citations as the check counts them, 2026-09-02"). A number
without a method is an opinion with digits.

Prefer the plain imperative to a modal: "cite the document by name", not "the
document should be cited". Say what to do, not what would be nice.

## 5. The normative register: adapt BCP 14, do not adopt it

RFC 2119's capitalised keywords (MUST, SHOULD, MAY) fit a specification whose
readers implement it independently. Most documents here are not that: a guide
teaches, an ADR records, a README orients. The house register is the plain
imperative of §4, which carries the same force without the boilerplate.

A document that *is* a specification — a wire contract, a tool spec's body, a
features list a third party implements against — may use BCP 14 keywords. If
it does, it declares so with the standard boilerplate sentence at its top and
uses the keywords consistently thereafter; a lone `MUST` in a paragraph of
plain prose is emphasis pretending to be a rule. This is not gated (a
`normative:` frontmatter key over a closed vocabulary was designed and is
deferred until a second specification wants it), so whether a keyword is used
correctly is judged in review (`make doc-review`).

## 6. Idempotency: state it, then say how it is proven

"Idempotent" can mean three separable properties, each proven a different
way, and a document names which it means:

- **Generator fixed point** — running the doer twice yields byte-identical
  output. Gated where it matters: `check_corpus` builds twice and compares;
  `export_openapi --check` and `generate_aad_schema --check` compare the
  committed artifact with a fresh render.
- **Stated repeat-safety** — the document says the command may be re-run.
  Presence is checkable; truth is the author's.
- **Procedure idempotency** — a multi-step procedure lands the same state
  from any starting point. Judgment only; say what the steps assume.

Write the property, not the adjective: "recomputes the keyword edges from
scratch each run and keeps the authored ones" says what "idempotent" only
gestures at.

## 7. Freshness is a fact, not a courtesy (gated — `review_docs`)

`updated:` means **touched**: never earlier than the author date (`%as`) of the
file's last commit, and today's date when the file is modified (CONVENTIONS §1).
It is a cache of the git author date kept in the file so the corpus can rank by
recency without git. Set it in the same change that touches the file; the
gate lists every file that was not, and `make restamp-docs` (`scripts/jobs/restamp_docs.py`) sets each one it
lists. Copier runs the same writer when it generates or updates a project, so a
document is stamped on the day it arrives. A separate `reviewed:` key can carry the human meaning — "someone read
this and it is still true" — when someone wants to track that.

The judge reads the author date because cherry-pick and rebase keep it.
`git commit --amend` without `--reset-author` also keeps the old author date;
that is a known limit of this rule.

For a generated document, keep date ownership with the freshness writer.
Read `updated:` from the existing output in the working tree, including a
restamp that has not been committed, and retain that line verbatim when
rendering and when checking the output byte for byte.
Seed a stamp from the generator's source only when the output does not exist.
After generation changes the output, run `scripts/jobs/restamp_docs.py` before
the freshness gate: no gate runs it for you. Generation followed by restamping and a
byte comparison must converge without another edit.
`scripts/assemble_fragments.py` `_render` follows this rule even when the body
changes; `tests/integration/test_reference_fragments.py`
`test_two_independent_entries_survive_assembly` covers a changed body followed
by restamping and a read-only assembly check.

An unchanged generated body still needs the freshness check: its stamp can be
older than its last commit's author date, or the document can be modified in
the working tree on a later day.
`scripts/jobs/review_docs.py` `stale_findings` judges those cases without a
generated-document exception, as `tests/integration/test_doc_freshness.py`
requires.
Reading the stamp from HEAD instead of the working-tree output would also
undo the freshness writer's uncommitted edit.
The writer's `resolve_today` and `target_date` use the judge's date source and
the last commit's author date; `restamp_text` preserves a later existing stamp.

A design record carries a **corrections log**: when a claim above it goes
stale, the claim is corrected inline and the correction is logged with its
date, so a reader can tell what was true when.

## 8. ADRs are immutable; cross-references are not

An accepted ADR records a decision at a moment. Its decision text is never
edited: a changed decision is a new ADR that supersedes it (`status:
superseded`, `superseded_by`, both gated). A cross-reference in an accepted
ADR — a link to a file that moved, a citation made ambiguous by a later
grammar, a note that a check letter moved — may be maintained, in a one-clause
edit that leaves the decision untouched, and that edit restamps `updated:`.

`tests/integration/test_status_transition_gate.py` compares each governed document id with every ancestor status within the project root and outside the trees check_A excludes: an accepted ADR stays accepted or becomes superseded or deprecated, and a superseded or deprecated document stays in those retired states. It counts unreadable historical blobs, states why missing or shallow history or no committed governed documents is skipped, refuses zero readable past documents when governed documents were committed, and accepts only nonblank `config/project.json` `status_transitions.exempt` reasons that excuse a finding.

## 9. What is enforced, advised, and judged

| Property | Enforced by | Tier |
|---|---|---|
| Frontmatter present, `schema` stamp of a known family and version, vocabularies valid, `superseded_by` when replaced | `check_A` | gate |
| Every `##`-annotated make target is in `make help` | `check_P` | gate |
| Every link and `§N` resolves | `check_Q` | gate |
| Every shipped Markdown document is reachable from the root README through Markdown links in READMEs and `form: index` documents; twins count once, conditional absence is allowed, and zero documents, indexes or edges fail | `tests/integration/test_doc_index.py` | gate |
| The check catalogue and the triggers agree | `check_R` | gate |
| A roster names every member, nothing else, with a `Not for` cell | `check_S` | gate |
| A tool spec's seven sections, effect word, `- NOT` line | `check_F` | gate |
| `updated:` no earlier than the last commit's author date; today when modified | `scripts/jobs/review_docs.py`, `tests/integration/test_doc_freshness.py`; fixed by `scripts/jobs/restamp_docs.py` | gate |
| Every practice's `enforced_by` names a mechanism that exists | `check_T` | gate |
| A practice enforced by a document names it where an agent reads it | `check_U` | gate |
| No concrete campaign or slice id, host-specific phrase, compound report of a change (`doc_drift.forbidden_phrases`: `now uses`, `no longer accepts`, `was renamed to` and their siblings) or undeclared loopback port in a shipped document's prose; no path under unconditional `docs/` exclusions only in any shipped text source, including history, tables and fences (other exclusions, including Copier defaults, generated views and template-only tools, and conditional entries are outside this rule), except a test module with the module-level copier-absent `pytest.mark.skipif` guard using `_TEMPLATE_ONLY` | `tests/integration/test_doc_drift.py`; the `docs/` exclusions, in the template: `tests/integration/test_doc_drift_proof.py` (CONVENTIONS §15, `doc_drift`) | gate |
| A cited check runs: a `check_<LETTER>` or prose "check X" is a letter of `check_structure.CHECKS`, and any other `check_<name>` is a Python file or definition in the tree | `tests/integration/test_doc_drift.py` (`check_citation_findings`) | gate |
| No thought in a shipped document (paragraph, list item, heading, table cell, sentence) opens by reporting a change; a `change_comments.phrases` phrase at an opener is reported, since a past participle or "now" there is as often a present claim as a report; only the compound forms named above fail the gate | `scripts/jobs/review_docs.py` (`OPENER` lines), judged under `make doc-review` | advisory |
| The README and `docs/README.md` link directly to each document `doc_drift.one_hop` names; the README layout tree lists every top-level directory that ships | `tests/integration/test_doc_drift.py` (`doc_drift.one_hop`, `layout_heading`) | gate |
| Every guide roster row names its audiences from `doc_drift.audiences`, in that order | `tests/integration/test_doc_drift.py` (`doc_drift.roster`, `audiences`) | gate |
| The limits guide names every waiver the checkers, the child-process allowlist and the drift test grant, and every exit code of a script `make verify` runs | `tests/integration/test_doc_drift.py` (`doc_drift.limits_guide`, `gate_target`) | gate |
| The upgrade guide gives every copier task and migration its own row in copier's order, names every exclusion, states the copier version floor, and gives each script's exit codes (template only) | `tests/integration/test_doc_drift_proof.py` (`doc_drift.upgrade_guide`) | gate |
| The settings reference has one row for each JSON key path, copier question, make variable, environment variable and command-line flag the code reads, and states each literal default as the code holds it | `tests/integration/test_reference_drift.py` (`doc_drift.settings_reference`) | gate |
| The feature catalogue has one row for each feature of a shape the tree declares, each make target's row carries its effect label, and every row states its limits | `tests/integration/test_reference_drift.py` (`doc_drift.features_reference`) | gate |
| A tool card's `## Args` table has one row for each flag its script declares, and states each literal default as the script holds it | `tests/integration/test_tool_card_drift.py` | gate |
| A backticked path that resolves to nothing | `scripts/jobs/review_docs.py` under `make advise` | advisory |
| A `Not for` cell that is true; a `- NOT` line that names the right sibling | this guide, a reviewer, `agents/doc_reviewer` (`make doc-review`) | judgment |
| One claim per sentence; the mechanism named; measurements dated | this guide | judgment |
| The normative register used deliberately | this guide | judgment |

## 10. The review loop

`make check` runs the gate on every commit; `make advise` reports what the
gate does not fail on; `make doc-review` runs the doc reviewer's dry-run (and
the stop hook runs it when a turn ends); `make doc-review-apply` lets the agent
propose one gated edit per finding, with this guide's rules retrieved from the
corpus as its context. Each is a tier of the same
rule: decidable, suspected, judged. None of them replaces the sentence you
write with the reader in mind.

## Defence records for designs and specifications

`tests/integration/test_defence_record_gate.py` reads every `kind: design` and
`kind: spec` document under `docs/`. Put one `## Defence record` in a document
with one subject. A campaign plan uses `### Defence record` under each
campaign's `##` heading. The reader is `scripts/check_structure.py`:
`_sections(text, level=2)` keeps existing callers at level two, and
`_pipe_table` keeps an escaped `\|` inside its cell.

| Feature | Question | Answered in | Verdict | Change or cut |
|---|---|---|---|---|
| Feature name or requirement id | A hard question about this feature | Exact heading in this document | defended | — |
| Another feature | What remains outside the answer? | Exact heading that describes the limit | gap | Cut: name the scope cut and its reason |

Every requirement id read by `scripts/traceability.py` `read_specs` needs a
Feature row in its own spec. Every Answered in cell names an existing heading
in the same document. Verdict is exactly `defended` or `gap`. A gap carries
`Change:` followed by the design change, or `Cut:` followed by the named scope
cut. Split a partly defended answer into defended and gap rows.
Zero design or spec documents is red unless `defence_record.no_documents`
gives a reason in config/project.json. Set the reason to null when a document
exists; the gate rejects stale reasons.
The gate reports malformed requirement or criterion syntax as a DT-3 finding
for that spec through the expiring tier and continues reading other specs.
Only a document that predates this rule may use `defence_record.exempt` in
config/project.json, mapping its repo-relative path to a nonempty reason.
The gate skips DT-2 to DT-6 for that document. It rejects an entry outside
its design/spec inventory or an entry whose document has a Defence record;
remove either stale entry. The config loader refuses a blank reason.

Findings have the form `<file>:<line>: <rule> — <fix>` and pass through
`scripts/expiring_tier.py` under `defence-record`. The template is red on every
finding. A generated project's recorded findings warn until
`expiring_tier.expires`; an unrecorded finding is red immediately.
The gate proves structure. It cannot judge whether a question is a good one
or whether an answer holds; `make doc-review` and review hold that judgment.
