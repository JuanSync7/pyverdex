---
schema: keel-doc/1
title: "ADR-K-0032: playbooks reach keel through the public agent-kit repository only, and keel's own vault reader is retired"
kind: adr
layer: n/a
status: accepted
owner: TBD
tags: [adr, template, vault, playbooks]
summary: "keel takes playbooks from one public channel, the repository JuanSync7/agent-kit, whose own tool does the copying. keel's sync from the private vault is removed with its lock reader, its two make targets, its config block and the playbooks/ directory. No gate or job skips a file because a lock records it. keel adds the first pinned item, a make target and a make verify check once agent-kit has a release. A project's feedback travels as a file and never as a write to the vault."
id: docs-adr-0032-playbooks-come-from-agent-kit-not-the-vault
created: 2026-12-25
updated: 2026-12-25
visibility: internal
canonical: true
---

# ADR-K-0032: playbooks reach keel through the public agent-kit repository only, and keel's own vault reader is retired

**Status:** accepted 2026-12-25 by the maintainer, on issue #77. It supersedes
[ADR-K-0029](K-0029-playbook-copies-are-skipped-by-lock-record-not-by-path.md).

## Context

`make sync-playbook-copies` read a checkout of a private repository, so nobody
but its owner could run it, and keel is a public template. It was never used: no
commit of keel holds a pin in `playbook_copies.pins`, a lock file or a copied
playbook, and no release of keel shipped the reader. `make check-playbook-copies`
failed by design in every project, because a project with no pin had nothing to
check. The public repository `JuanSync7/agent-kit` is meant to carry its own
sync tool and lock file, and it has no commits today.

## Decision

- **One public channel.** keel, and a project generated from it, takes a
  playbook from `JuanSync7/agent-kit` and from nowhere else.
- **agent-kit's tool does the copying.** keel keeps no second copier, lock
  format or lock reader.
- **The vault reader is removed.** `scripts/playbook_copies.py`,
  `scripts/playbook_lock.py`, both make targets, the `playbook_copies` block of
  `config/project.json` and the `playbooks/` directory are gone from keel and
  from a generated project.
- **No gate skips a locked file.** The exit-code gate, the import-layer gate,
  `scripts/jobs/restamp_docs.py` and `scripts/jobs/stamp_docs.py` judge or
  rewrite every file they reach.
- **The first item waits for a release.** Once agent-kit has one, keel adds one
  pinned item, a make target that runs agent-kit's tool, and a check of the
  pinned item in `make verify`. That change says which gates may skip a pinned
  file, and by what record.
- **Feedback travels as a file.** A correction found in a project is written as
  a file for the vault to review. Neither keel nor a project writes to the vault.

## Consequences

- A project that pinned nothing loses the directory, the block and the targets
  at its next `copier update`, with nothing to do.
- A project that pinned a playbook keeps every copy and the lock.
  `scripts/jobs/keep_edited_retired.py --prune playbooks` names each one on
  stderr. Its edited `playbook_copies` block is a conflict in
  `config/project.json`, and `check_B` fails until the project declares
  `playbooks` in `structure.extra_toplevel` or removes the directory.
- Keeping `--prune playbooks` in `copier.yml` costs nothing while keel ships no
  `playbooks/`. A later change that ships one drops that entry.
- keel has no playbook to show until agent-kit has a release.

## Alternatives considered

- **Point the reader at agent-kit.** keel would maintain a second tool beside
  the one agent-kit carries, against a format agent-kit has not published.
- **Keep the reader until agent-kit has a release.** Each project would go on
  carrying a target that fails and a directory it cannot fill.
- **Delete the copies at the update.** They are the project's files; an update
  removes only what the template rendered and the project left alone.
