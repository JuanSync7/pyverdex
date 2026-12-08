---
schema: keel-doc/1
title: Playbooks
kind: doc
form: reference
layer: n/a
status: template
owner: TBD
public_api: none
tags: []
summary: Byte-exact copies of vault playbooks, written only by the sync and held to a lock.
id: playbooks-readme
created: 2026-11-25
updated: 2026-12-08
visibility: internal
canonical: true
---

# Playbooks

Byte-exact copies of the playbook files a project pins from a vault checkout.
One folder holds the copies of one playbook, and `playbooks.lock.json` records
every copied file with its sha256. Nothing here is written by hand: the sync
(`make sync-playbook-copies VAULT=<path> PLAYBOOK=<id>`) is the only writer, and a copy edited in
place is a finding of `make check-playbook-copies`, not a local variant.

The lock is also what lets two gates leave a copy alone: the exit-code gate and
the import-layer gate skip a path the lock records, never a path under this
folder's name. The child-environment, swallowed-error and committed-secret gates
judge a copy their file selection reaches, and the child-environment gate reads
only `.py` files and leaves out the folders `check_structure.spawn_left_out_folder`
names, which the sync refuses. The code-root gates never
read this folder, so what finds an unrecorded file or link here, whatever its name or
suffix, is `playbook_copies.inventory`, run by
`tests/integration/test_playbook_inventory_gate.py`. [ADR-K-0029](../docs/adr/keel/K-0029-playbook-copies-are-skipped-by-lock-record-not-by-path.md)
records the list.

## What ships here

| Member | Purpose | Not for |
|--------|---------|---------|

No member ships in the template: the lock and the copied folders appear in a
project after its first sync, and the project then lists them above.
