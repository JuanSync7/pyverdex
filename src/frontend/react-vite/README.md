---
title: Web dashboard
kind: package
layer: n/a
status: stable
owner: Juan.Kok
public_api: none
tags: []
summary: The Vite and React dashboard that shows a pyverdex run; it sits at the top level until it moves under src/frontend.
id: web-readme
created: 2026-11-26
updated: 2026-11-26
visibility: public
canonical: true
---

# Web dashboard

The Vite and React dashboard for a pyverdex run. The server in `src/pyverdex/server` serves its build.

It sits at the top level, declared in `config/project.json` `structure.extra_toplevel`, until it moves under `src/frontend`.

## Use

Install with `npm install` in this directory, run the unit tests with `npm run test:run`, and build with `npm run build`.
