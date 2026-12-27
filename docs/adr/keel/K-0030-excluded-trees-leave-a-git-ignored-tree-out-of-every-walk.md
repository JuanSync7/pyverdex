---
schema: keel-doc/1
title: "ADR-K-0030: a declared git-ignored tree is left out of every walk, by one reader, and only while git ignores it"
kind: adr
layer: n/a
status: accepted
owner: TBD
tags: [adr, gate, check-structure, excluded-trees, extension]
summary: "config/project.json structure.excluded_trees maps a checkout-relative directory to a reason. One reader, scripts/changed_cache.py left_out_trees, answers for every walk of the source tree, and it refuses an entry git tracks anything at or under, git does not ignore, whose reason is blank, whose shape is wrong or that names a file, and a refused entry leaves nothing out. A tree declared inside a package a project ships is read by no gate, check_X included. The key does not reach mypy or ruff. It narrows the accepted ADR-K-0014 rule that no key waives a template check, to a tree git does not carry; the maintainer accepted that narrowing with this ADR."
id: docs-adr-0030-excluded-trees-leave-a-git-ignored-tree-out-of-every-walk
created: 2026-12-03
updated: 2026-12-25
visibility: internal
canonical: true
---

# ADR-K-0030: a declared git-ignored tree is left out of every walk

**Status:** accepted 2026-12-08 by the maintainer. It edits no accepted ADR; it
narrows one, as the section below says, and the maintainer accepted that
narrowing with it. It reads its key
through the one loader of [ADR-K-0022](K-0022-one-config-loader.md).

## Context

A vendored checkout or a build output can sit under a code home, git-ignored.
A fresh clone lacks it, so one commit is green there; where the tree exists,
the walks of the source tree read it and the same commit is red. The tree is
not the project's code, and nobody can fix it by editing the project.

## Decision

- **The key maps a path to a reason.** `structure.excluded_trees` in
  `config/project.json` is an object: each key a checkout-relative POSIX
  directory, each value a non-blank reason. `{}` declares none. An absent key
  declares no tree and writes nothing.
- **One reader serves every walk.** `scripts/changed_cache.py`
  `left_out_trees` returns the trees left out and the entries it refused,
  asked once per walk, never once per directory. `check_structure.walk`, the
  gate scripts that walk on their own and `tests/source_tree.py` ask it;
  `tests/integration/test_excluded_trees_walkers.py` lists every directory
  listing call under `scripts/` and `tests/` and names each as a reader, as a
  listing of what git tracks or as not a source walk, and it refuses any other
  kind.
- **The reader refuses, and a refused entry leaves nothing out.** It refuses an
  entry that git tracks anything at or under, that git does not ignore, whose
  reason is blank, whose shape is wrong (a leading or trailing `/`, an empty,
  `.` or `..` part, a path out of the checkout or through a symlink), or that
  names a file and not a directory, and every entry in a checkout that is not a
  git work tree. An entry whose path is absent is accepted, because a
  git-ignored tree is absent in a fresh clone and the entry must not be an
  error there. check_H reports each refusal. An allowlist that cannot be
  built refuses every entry. The ignore rule belongs in a committed
  `.gitignore`, because a rule outside the files a commit carries does not
  hold everywhere: a tree ignored only by `.git/info/exclude` is accepted in
  that checkout and refused in a fresh clone and in the copy a test makes of
  the checkout, and a tree ignored only by a user-level ignore file is refused
  in every checkout, because `scripts/git_tree.py` asks git with
  `core.excludesFile` turned off.

## Relation to other decisions

- **[ADR-K-0014](K-0014-project-owned-structure-checks.md) decision 4** says
  there is no key that waives or downgrades a template check, and it rejects a
  waiver list beside the project checks because a key that turns a check off
  makes the gate mean something different in every project. This key does
  neither of those things to a file git tracks or does not ignore: such a
  file is always judged, and an entry that would hide one is refused. It does
  leave out a directory that git does not carry, which K-0014 did not consider.
  The verdict on what a commit can carry is the verdict of a fresh clone,
  where the declared tree is absent, so the gate means the same in every
  project; that is the property K-0014's rejected waiver list could not give.
  K-0014 is not edited; this ADR narrows its sentence to files git tracks or
  does not ignore, and the maintainer accepted that narrowing when accepting
  this ADR.
- **[ADR-K-0029](K-0029-playbook-copies-are-skipped-by-lock-record-not-by-path.md)**
  rejects skipping a folder by its path, because a file dropped in by hand then
  escapes every gate. This key is keyed to a declaration git checks on each
  walk: a tree git tracks anything in is judged again, so a hand-dropped
  tracked file is not hidden.
- **[ADR-K-0027](K-0027-a-project-s-own-code-warns-until-a-hard-date.md)**
  gives a project's own code a warning period. A declared tree is not the
  project's code, so it has no period and no finding.

## Consequences

- **Main risk: a tree declared inside a package the project ships is read by
  no gate, check_X included, and a build backend may still ship it.** The
  reporting project is that case. Declare only a tree you do not ship; no
  check refuses the other kind.
- **Two kinds of listing do not ask the reader: one is safe, the other has a
  limit.** A `git-tracked` listing asks git for what a commit carries, and the
  reader accepts an entry only when git tracks nothing under it, so it cannot
  list a declared tree; where there is no git work tree its fallback lists
  everything, and the reader refuses every entry there too. A `not-source`
  listing does not select files to judge as the project's source. It is one of
  (a) a fixture, a temporary tree, a rendered project or process state; (b) the
  entries of one directory the code names, not descended, read as data
  (fragments, workflow files, modules by a name pattern); (c) a verification of
  one named directory against a closed record (a lock, a fixed file set, a
  naming rule every entry must meet), where leaving an entry out would hide a
  stray, so it must not ask the reader. None of them asks the reader, so a tree
  declared inside such a directory is still listed by it. That limit is
  accepted because no such listing descends a code home (`src/`, `tests/`,
  `scripts/`, `docs/`, `agents/`) to judge files, and a check of a closed
  record that skipped an entry would stop catching a stray. The inventory scan
  has a limit of its own: it reads call syntax, so it does not see a listing
  reached through a function held as a value or bound under another name,
  through `getattr`, through `importlib.resources`, through a child
  process such as `ls` or `find`, or as a recursive copy of a tree
  (`shutil.copytree`).
- **`check_X` already leaves a declared tree out.** `_spawn_roots` lists
  top-level names and `check_X` walks each root through `check_structure.walk`,
  which asks the reader: a spawn with no `env=` inside a declared tree is not
  reported, under a spawn root or as a top-level directory, and the same file in
  an undeclared directory is. A unit row pins both cases, and this ADR changes
  no code of it.
- **The key does not reach the type check or the linter.** mypy reads its own
  `files`, `exclude` and `follow_imports`; check_M reports nothing for them.
  Ruff skips a git-ignored path by its own default. A project sets mypy's keys
  itself.
- **Each walk asks git twice.** One run measured 268 git children over 134
  walks, about 14.0 s against 12.9 s without.
- A refused entry is an error in check_H and leaves nothing out, so a typo
  fails loud and does not hide a tree.

## Alternatives considered

- **Walkers list the files git tracks.** The walks would then agree with git
  by construction and need no key. Queued for the owner: it changes what every
  gate reads and how an untracked new file is judged before its first add.
- **Lint and type scope read the same list.** Mypy and ruff would then agree
  with the walks. Queued for the owner with the item above.
- **Add the tree's name to `IGNORE_DIRS`.** Rejected. It matches a name at any
  depth, so a tracked directory with the same name elsewhere would go
  unjudged, and nothing would check that git ignores it.

## Scope cuts

- No mypy or ruff setting is derived from the key.
- A tree declared inside a shipped package is not refused.
