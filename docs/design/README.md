---
schema: keel-doc/1
title: Design
kind: doc
form: index
layer: n/a
status: template
owner: TBD
summary: Per-feature technical design, task decomposition, code contracts.
id: docs-design-readme
created: 2026-06-17
updated: 2026-12-25
visibility: internal
canonical: true
---

# Design

Per-feature technical design, task decomposition, code contracts.

| Document | Purpose |
|---|---|
| [Agent and playbook contract](agent-and-playbook-contract.md) | Agent files, runtime guarantees, tool bindings and where playbooks come from; operational procedures remain in the linked guides. |

## Document skeleton

Start a design document from these headings.
`tests/integration/test_heading_contract_gate.py` holds this block to
`scripts/document_kinds_data.py`; the defence-record gate judges the record.

<!-- heading-contract: design -->
```markdown
## Defence record
```
