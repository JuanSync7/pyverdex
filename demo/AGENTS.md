---
schema: keel-doc/1
title: demo — agent rules
kind: rules
layer: n/a
status: template
owner: TBD
summary: Local agent rules inside demo/.
id: demo-agent
created: 2026-06-17
updated: 2026-12-25
visibility: internal
canonical: true
---

# Agent rules — `demo/`

These rules are **local and authoritative** for this directory. They inherit from the root `AGENTS.md` and `CONVENTIONS.md`; where they conflict, the more specific (this) file wins.

## Rules

- Demos use the public API only, like a real consumer.
- Keep demos runnable and current; a broken demo is a bug.
