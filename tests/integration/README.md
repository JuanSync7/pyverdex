---
schema: keel-doc/1
title: Integration tests
kind: tests
layer: n/a
status: template
owner: TBD
summary: Two or more real components together, named by scenario.
id: tests-integration-readme
created: 2026-06-17
updated: 2026-12-27
visibility: internal
canonical: true
---

# Integration tests

Two or more real components together, named by scenario. Do **not** mirror source files — one file per scenario.

| Member | For | Not for |
|---|---|---|
| `test_effect_vocabulary.py` | Holds the tool-spec and module-header effect enums equal to the runtime's public `EFFECTS`; missing, empty or divergent sources fail. | Format ownership belongs to `test_format_owners_gate.py`; runtime execution belongs to `tests/unit/runtimes/test_runtime_contract.py`. |
| `test_ci_pipeline_gate.py` | Adapter parity, CI cancellation, explicit permissions, deployment-scoped Pages writes and pinned external workflow references. | Canary cadence and uploads belong to the template's release checks. |
| `test_live_server_launcher.py` | In the template only. Drives `tests/live_server.py` with a stub server to check launching-thread independence and `python -m uvicorn` module search and import state. | Real server shutdown and harness death belong to `tests/e2e/test_server_shutdown.py`. |
| `test_pattern_allowlist_gate.py` | Exact counts of `re` references through static aliases and project re-exports; reasoned exceptions only shrink, with stable count-independent identities in the expiring tier for generated-project additions. | Literal reflection against banned APIs belongs to `test_banned_api_gate.py`; runtime alias mutation requires review. |
