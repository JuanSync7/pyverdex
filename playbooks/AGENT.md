---
schema: keel-doc/1
title: playbooks — agent rules
kind: rules
layer: n/a
status: template
owner: TBD
summary: Local agent rules inside playbooks/.
id: playbooks-agent
created: 2026-11-25
updated: 2026-12-08
visibility: internal
canonical: true
---

# Agent rules — `playbooks/`

These rules are **local and authoritative** for this directory. They inherit from the root `AGENT.md` and `CONVENTIONS.md`; where they conflict, the more specific (this) file wins.

## Rules

- Never edit a copied file or `playbooks.lock.json` by hand: `make sync-playbook-copies VAULT=<path> PLAYBOOK=<id>` writes both, and `make check-playbook-copies` fails a file that differs from the lock.
- To take a new playbook version, move the pin in `config/project.json` `playbook_copies.pins`, then sync; never move the pin to match a hand edit.
- A pin and its copies come from the vault the owner names; never put a vault path in config or in this directory.
- Put no file here that the lock does not record, whatever its name or suffix (a copied script with a suffix other than `.py` is read by no Python gate): the code-root gates never read this folder, so `playbook_copies.inventory` (run by `tests/integration/test_playbook_inventory_gate.py`) is what reports it.
- Code does not live here: the copier and the lock reader are `scripts/playbook_copies.py` and `scripts/playbook_lock.py`.
