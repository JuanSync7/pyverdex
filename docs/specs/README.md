---
schema: keel-doc/1
title: Specs
kind: doc
form: index
layer: n/a
status: template
owner: TBD
summary: Requirements, each with an EARS sentence, a status, a rationale and numbered acceptance criteria, written in the grammar `make trace` reads so each one is named by a test or excused as a documented gap in config/project.json `traceability.gaps`.
id: docs-specs-readme
created: 2026-06-17
updated: 2026-12-25
visibility: internal
canonical: true
---

# Specs

Requirements, each with its EARS sentence, status, rationale and numbered
acceptance criteria. `make trace`
(`scripts/trace_requirements.py`) reads every document here whose frontmatter
says `kind: spec` and judges each requirement against the tests that name it.
A document of another kind, this one included, defines no requirement. One
that would define a requirement if it were read as a spec is refused (exit 2)
and never skipped, so a requirement cannot go untraced under the wrong `kind`;
an example in such a document goes in a fenced block, as below.
[`example-feature.md`](example-feature.md) is a spec written this way.

Deleting `example-feature.md` takes three more edits before `make verify` is
green again. Delete the tests that name its ids, or `make trace` reports each
marker as `marker-undefined-id`. Delete the link to it in the paragraph above,
which check_P fails once its target is gone. Until the first requirement of
your own is written, set config/project.json `traceability.no_requirements` to
the reason, or `make trace` reports `no-requirements`.

This directory is not for design rationale (`docs/design/`) or decisions
(`docs/adr/`).

## How a requirement is written

A requirement is a heading whose first word is an id:

```markdown
## REQ-0001 A thing is made from a name and a value

- EARS: When `do_thing` is called with a name and a value, the example feature shall return a `Thing` that holds them.
- Status: implemented
- Rationale: A caller needs one call that makes the value object.
- AC-1: `do_thing(name, value)` returns a `Thing` that holds that name and that value.
- AC-2: `do_thing(name)` with no value returns a `Thing` whose value is zero.
```

- **The id** is a prefix followed by a fixed count of ASCII digits. config/project.json
  `traceability.id_prefixes` lists each prefix with its `digits`; the shipped
  row is `REQ-` with `4`, so `REQ-0001` parses and `REQ-1` does not.
- **The longest listed prefix wins, with no fallback.** With `REQ-` and
  `REQ-SELF-` both listed, `REQ-SELF-0001` is read under `REQ-SELF-` only.
- **The title** is the rest of the heading: what the requirement covers, in one line.
- **A section ends at the next heading of the same or a higher level.** A
  heading is an ATX heading: a line of `#` marks (up to three spaces of indent,
  text or none: `##` alone counts). A heading written as text with `===` or
  `---` under it is not read, and neither is a line of only `=` or `-` directly
  under a text line: it is refused (below), so write a thematic break with a
  blank line before it.
- **A field** is a line `- EARS: <text>`, `- Status: <word>` or
  `- Rationale: <text>` at the left margin, below its requirement's heading and
  above the next heading of the same or a higher level. A requirement has
  each of the three exactly once, in any order. A list item that does not open
  with one of those labels is prose and defines nothing.
- **The EARS sentence** is one of the sentence patterns config/project.json
  `traceability.ears_patterns` lists, each with an `opener` word and a
  `separator`, joined by `traceability.ears_modal` (`shall`). The shipped rows:

  | Pattern | Written as |
  | --- | --- |
  | ubiquitous | `The <system> shall <response>` |
  | event-driven | `When <trigger>, the <system> shall <response>` |
  | state-driven | `While <state>, the <system> shall <response>` |
  | unwanted-behaviour | `If <condition>, then the <system> shall <response>` |
  | optional-feature | `Where <feature>, the <system> shall <response>` |

  The match is on the opener, the separator and the modal word, each with text
  before and after it. A sentence that combines two patterns matches none, so
  split it into two requirements: a condition that opens with the opener of a
  pattern that has a separator, or has a comma-separated clause that does
  (`While enabled, when input arrives, the ...`), is such a sentence.
- **The status** is one word of config/project.json `traceability.statuses`:
  `proposed` (written, not agreed), `accepted` (agreed, not built),
  `implemented` (built, and a test names it) or `withdrawn` (no longer wanted;
  keep the requirement so its id stays taken). The gate checks the word is in
  the list; whether it is true is for review.
- **The rationale** is why the requirement exists, in a sentence.
- **A criterion** is a line `- AC-<n>: <text>` at the left margin, below its
  requirement's heading and above the next heading of the same or a higher
  level. `<n>` is a positive number with no leading zero.
- **A criterion's id** is the requirement's id, then `#AC-<n>`: `REQ-0001#AC-2`.
- **A fenced block defines nothing**, so the example above is not a requirement.

`scripts/trace_requirements.py` exits 2, naming the file and line, for
anything written like an id or a criterion that does not parse, so a
requirement meant is never a requirement silently dropped, and for a requirement
that lacks a field:

- **A field that is missing, repeated or empty.** A requirement with no
  `- EARS:`, `- Status:` or `- Rationale:` line, a field line written twice, or a
  label with no text after `: `. There is no default for any of them.
- **A status outside the list.** The message names the requirement and the
  words `traceability.statuses` allows.
- **An EARS sentence that matches no pattern.** The message names the
  requirement and the form of each pattern.

- **An id that does not parse.** A heading that opens with an unlisted prefix
  followed by a digit (`FOO-0001`), or with a wrong digit count.
- **An id a heading does not open with.** A heading that names a requirement
  id anywhere but its first word (`## Requirement REQ-0001`, `## 3. REQ-0001`),
  or wraps it in Markdown (`## **REQ-0001**`, `` ## `REQ-0001` ``,
  `## [REQ-0001]`). A heading that opens with an id of its own may name others.
- **An id on an indented heading.** A heading indented by one to three spaces.
- **A line that could underline text.** A line of only `=` or only `-`, with up
  to three spaces of indent, directly under a non-blank line of a `kind: spec`
  document (outside a fence, and not the frontmatter's closing rule). The message
  names the line; write the heading as `## Title`, or put a blank line before a
  thematic break. A table delimiter row holds `|`, so it is not such a line.
- **A criterion written as any other list item.** A list item that opens with
  `AC-` and is not exactly `- AC-<n>: <text>` at the left margin: an indented
  one, `*` or `+`, two spaces or a tab after the `-`, `1. AC-1:`,
  `- [ ] AC-1:`, `- **AC-1**:`, `> - AC-1:`.
- **A fenced block that is never closed.** Everything below it is code, so the
  line of the fence is named.
- **A misplaced or repeated definition.** A criterion above any requirement, a
  requirement heading inside another requirement's section, and an id or a
  criterion defined twice.

A table row or a paragraph that names an id defines nothing and is not refused.

A row of `traceability.id_prefixes` also carries a `family` and a `source`.
A heading under a `goal` prefix is read and never traced. A prefix whose
`source` is `spine` has its ids defined by another system, so a spec here that
defines one is refused (exit 2).

## What a test must do

A test names what it is evidence for with the marker config/project.json
`traceability.marker` (`req`) names, as string literals:

```python
@pytest.mark.req("REQ-0001#AC-1")
def test_do_thing_returns_thing(): ...
```

Each unit gets one verdict. A unit is a numbered criterion, or a requirement
that has no criteria.

| Verdict | When |
| --- | --- |
| `covered` | a marker on a test pytest collects names the unit's id exactly, and source-visible unconditional or true non-string literal conditional skips or a first applicable `xfail` with no condition or a true non-string literal condition (positional or `condition=`) and a false literal `run` do not disable every case; nonliteral conditions and string expressions alone still count; literal false `xfail` conditions fall through to later marks, and an earlier applicable running `xfail` blocks later false-run marks; a test in a directory pytest's `norecursedirs` skips, a definition a later one of the same name replaces, and a class pytest refuses (it defines `__init__` or `__new__`, or sets `__test__` false) are not collected |
| `gap` | no test names it, and `traceability.gaps` maps its id to a reason |
| `uncovered` | neither; `make trace` exits 1 and names it |

Where a requirement is implemented is not a field: the tests that name it are
listed in the matrix, and each imports the code it checks.
**A bare requirement id never covers a requirement that has numbered
criteria.** `@pytest.mark.req("REQ-0001")` covers nothing above: each of
`REQ-0001#AC-1` and `REQ-0001#AC-2` needs a test of its own or a gap row. The
matrix lists such a test under `whole_requirement_tests`.

`make trace` reads markers from source and imports no test, so it says a test
names a requirement, not that the test proves it; review holds that.
[`docs/guides/dev-loops.md`](../guides/dev-loops.md) gives the loop, and
[`docs/guides/limits-and-troubleshooting.md`](../guides/limits-and-troubleshooting.md)
gives each failure and its fix.

## Defence record

Each spec carries a `## Defence record` table with Feature, Question,
Answered in, Verdict and Change or cut columns. Feature names each requirement
id at least once. Answered in names an exact heading in this spec. Verdict is
`defended` or `gap`; a gap names a `Change:` or `Cut:` and its content.
`tests/integration/test_defence_record_gate.py` enforces these structural rules
through the `defence-record` expiring-tier check. A zero-document project needs
a `defence_record.no_documents` reason in config/project.json; a stale reason
fails. `docs/guides/doc-style.md` gives the table shape and campaign placement.
Only a document that predates the rule may be listed in `defence_record.exempt`,
with its repo-relative path mapped to a nonempty reason in config/project.json.
The gate skips DT-2 to DT-6 for it and rejects an entry outside the design/spec
inventory or whose document already has a Defence record. Remove stale entries.
The check cannot judge a question's quality or whether an answer holds;
review and `make doc-review` do that.

## Document skeleton

Start a spec from these headings.
`tests/integration/test_heading_contract_gate.py` holds this block to
`scripts/document_kinds_data.py`; the defence-record gate judges the record.

<!-- heading-contract: spec -->
```markdown
## Defence record
```
