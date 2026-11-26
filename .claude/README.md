---
title: .claude
kind: config
layer: n/a
status: template
owner: TBD
summary: Team-shared Claude Code config (settings, skills, commands).
id: claude-readme
created: 2026-06-17
updated: 2026-11-26
visibility: internal
canonical: true
---

# `.claude/`

Team-shared agent configuration: `settings.json`, plus optional `skills/` and `commands/`. Personal, machine-local settings go in `settings.local.json` (gitignored). This dir holds *decisions* shared with the team, so it is committed — unlike caches and `.env`.
