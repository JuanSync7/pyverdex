---
schema: keel-doc/1
title: Web dashboard
kind: package
layer: n/a
status: stable
owner: Juan.Kok
public_api: none
tags: []
summary: The Vite and React dashboard that shows a pyverdex run; the pyverdex server serves its build.
id: web-readme
created: 2026-11-26
updated: 2026-12-08
visibility: public
canonical: true
---

# Web dashboard

The Vite and React dashboard for a pyverdex run. The server in `src/pyverdex/server` serves its build.

It is the project's one frontend app, so `make test-fe`, `make lint` and `make typecheck` find it, and `make verify` runs its tests.

## Use

Install with `npm install` in this directory, run the unit tests with `npm run test:unit`, and build with `npm run build`.
