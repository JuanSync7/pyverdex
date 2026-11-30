---
title: "ADR-0010: Adopt the whole Project Keel template, with pyverdex as its test subject"
kind: adr
layer: n/a
status: accepted
owner: Juan.Kok
summary: pyverdex takes the full Keel template through copier instead of a hand-copied subset, reports what breaks to Keel, and does not work around Keel's gaps locally.
id: adr-0010
created: 2026-11-26
updated: 2026-11-30
visibility: public
canonical: true
---
# 0010 — Adopt the whole Project Keel template

- **Status:** accepted
- **Date:** 2026-11-26
- **Changes:** ADR 0001, decision 1 ("structural subset only")

## Context

ADR 0001 copied a subset of Keel by hand: the layout, the document headers and
one checker. A hand copy has no update path. Keel has since gained the things
pyverdex's goal needs (a gate that judges coding practices, strict typing with
declared exceptions, an allowlisted environment for child processes, an
evidence record for every gate run), and none of them reached pyverdex.
pyverdex's goal is that someone who does not read Python can trust the code an
agent wrote; a gate the project wrote for itself is weaker evidence of that
than one maintained and tested elsewhere.

## The owner's ruling

Quoted, because the rest of this document is built on it:

> "i agree with you take option 1 now (and we use python-verification as the
> test subject basically, since i own both projects it is easy to work
> togehter)"

> "this is something important to add to keel then and something keel need to
> fix, and you can bring in the things you need throughout the project whnever
> you need"

Option 1 was: bring in the whole template with `copier`, so that
`copier update` carries Keel's later fixes.

Two later rulings on the same day:

- Child-process environments wait for Keel's answer. pyverdex does not build
  its own allowlist.
- Formatting, lint and strict typing are fixed before the branch merges, not
  declared as pending.

## Decision

1. pyverdex is generated from the Keel template at a tagged version, and
   `.copier-answers.yml` records the answers.
2. Files the template owns are not edited here. Where the template does not
   fit, the finding goes to Keel and pyverdex waits or declares, in the
   template's own mechanism, what is relaxed and what removes the relaxation.
3. pyverdex's own code meets the template's gates as they stand.

## What is relaxed, and what removes it

| Relaxed | Where it is declared | Removed when |
|---|---|---|
| The vendored tools are not type-checked | `pyproject.toml` and `config/practices.json` | they leave the tree or arrive as a typed package |
| The sample project's package may be unresolvable to the type checker | same two files | the sample project moves out of the typed roots |

## What stays red, on purpose

- **Child-process environments.** The structure gate reports every place
  pyverdex starts a child process without the template's allowlisted
  environment. The template's helper is written for a project run from its
  checkout, and pyverdex is an installed package. This waits for Keel.
- **The vendored trees, when they are on disk.** They are another repository's
  files and the gate has no way for a project to say so. A fresh clone does not
  have them and does not see these findings. This also waits for Keel.

## Proposals, not rulings

These are the author's choices and have not been ruled on by the owner:

- The copier answers: no showcase, the React and Vite frontend stack, no
  transports, the `ai` and `langgraph` profiles.
- `examples/` declared as an extra top-level folder, instead of moved.
- The engine stays in `src/pyverdex/`. The owner approved moving pyverdex into
  the template's folders; the engine was left where it is because the template
  reads the engine's location from `config/project.json` (`layers.app`,
  `import_layers.order`) and its Python checks already cover `src/pyverdex`,
  so a move would rename every import and gain no check. The owner has not yet
  confirmed this narrower reading.
- `src/backend` and `src/shared` keep the template's example, because the
  template's own transports, demo, tests and requirement tracing import it.
- The web app's lint rules are the template's strict set, unchanged. The app
  had never been linted; its 75 findings were fixed in the code, not switched
  off.

## The web app's place

Ruled by the owner: pyverdex moves into the template's folders. The web app now
lives in `src/frontend/react-vite/`, in place of the template's example app.
The folder carries the stack's name because the structure gate requires a
folder named after `layers.frontend.stack`. `make verify` now lints,
type-checks and tests the web app, and runs one browser journey against its
built static showcase. `make run` starts the `pyverdex` command line through
`src/app`.

## Consequences

- Keel's fixes arrive with `copier update`; conflicts are expected in the files
  merged by hand (`pyproject.toml`, `.gitignore`, `tests/conftest.py`,
  `README.md`, `AGENT.md`, `config/project.json`), in the web app's folder, and
  in the two reference rows that describe it (`docs/reference/features.md`,
  `docs/reference/settings.md`).
- The web app replaces a folder the template owns, so a later `copier update`
  that touches the template's example app will conflict there and is resolved
  in favour of pyverdex's files.
- pyverdex's code is formatted at the template's line length, which touched
  most source files once. Branches cut before that will conflict.
- The template's own suite and example layers now live in this repository and
  are judged by `make verify` alongside pyverdex's tests.
- Every gap found is Keel's to close, which is slower than a local workaround
  and is the point of being the test subject.

## Alternatives considered

- **Keep the hand-copied subset** (ADR 0001). No update path; each Keel fix
  would be copied by hand or missed.
- **Take only the gate scripts.** The scripts read `config/project.json`,
  `config/practices.json` and the Makefile's labels; taken alone they judge
  nothing or fail on missing inputs.
