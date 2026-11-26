---
title: web — agent rules
kind: rules
layer: n/a
status: stable
owner: Juan.Kok
summary: Local agent rules inside web/.
id: web-agent
created: 2026-11-26
updated: 2026-11-26
visibility: public
canonical: true
---

# Agent rules — `web/`

These rules are local to this directory and inherit from the root `AGENT.md`.

## Rules

- The dashboard holds no verification logic: it shows what the server's API returns.
- A label that reports a measurement says what was measured, and shows unknown as unknown, never as zero.
