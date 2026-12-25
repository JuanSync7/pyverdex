---
schema: keel-doc/1
title: Test docs
kind: test-doc
layer: n/a
status: template
owner: TBD
public_api: none
tags: []
summary: Test plans, generated requirement coverage, and overall test strategy.
id: test-docs-readme
created: 2026-06-17
updated: 2026-12-25
visibility: internal
canonical: true
---

# Test docs

Test plans, generated requirement coverage, and overall test strategy.

Planning *about* tests (the tests themselves live in `tests/`).

- `strategy.md` — what we test, at which level, and why.
- `test-plan/` — one plan per module/feature (loosely mirrors
  `tests/`, not `src/` file-for-file).
`make trace` derives requirement coverage from specifications and test markers
in `.evidence/traceability/matrix.json`.
`tests/integration/test_doc_freshness.py` hands a hand register at
`test-docs/coverage/register.md` to `scripts/expiring_tier.py` under
`hand-coverage-register`. It fails in the template and when unrecorded in a
generated project. A generated project whose baseline records it warns until
`expiring_tier.expires`, then fails. The matrix is the coverage record.
