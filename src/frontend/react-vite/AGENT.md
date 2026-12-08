---
schema: keel-doc/1
title: Web app — agent rules
kind: rules
layer: n/a
status: stable
owner: Juan.Kok
summary: Local agent rules inside the web app, src/frontend/react-vite/.
id: web-agent
created: 2026-11-26
updated: 2026-12-08
visibility: public
canonical: true
---

# Agent rules — `src/frontend/react-vite/`

These rules are local to this directory and inherit from the root `AGENT.md`.

## Rules

- The dashboard holds no verification logic: it shows what the server's API returns.
- A label that reports a measurement says what was measured, and shows unknown as unknown, never as zero.
