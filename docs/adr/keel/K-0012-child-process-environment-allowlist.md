---
schema: keel-doc/1
title: "ADR-K-0012: A child process gets an allowlisted environment, not every credential the parent holds"
kind: adr
layer: n/a
status: accepted
owner: TBD
tags: [adr, environment, credentials, subprocess, check-x]
summary: "Every process keel's code starts gets `env=build_child_env(...)` from scripts/child_env.py, which starts from an empty dict and copies only the variable names config/project.json `child_env` declares, plus the `make_targets` unattended and gate variables and, for a model adapter, that adapter's `models.credential_env` names. A missing or malformed manifest is an error, never a fall-back to the parent's environment. check_X in scripts/check_structure.py holds every spawn under the code roots to the helper, with no waiver. It is defence-in-depth, not a sandbox."
id: docs-adr-0012-child-process-environment-allowlist
created: 2026-10-06
updated: 2026-12-08
visibility: internal
canonical: true
---

# ADR-K-0012: A child process gets an allowlisted environment

**Status:** accepted 2026-10-06 by the maintainer.

## Context

No spawn in keel passed `env=`, so every child inherited the whole environment
of the process that started it. On a developer's shell or a CI runner that
environment holds a cloud provider's keys, a forge token and a model API key.
`models/claude_code_headless.py` handed all of them to the `claude` CLI, which
needs one of them at most.

These are the spawn calls this decision converts, 11 calls in 10 modules:

- `models/claude_code_headless.py` (`run`), the model CLI;
- `agents/doc_reviewer/_brain.py`, `agents/index_enforcer/_brain.py`,
  `agents/practice_refactor/_brain.py` and `agents/wiki_navigator/_brain.py`
  (`_run` in each), which call `scripts/` doers through their CLI;
- `mcp/action_server.py` (`_run_doer`);
- `scripts/run_make_target.py` (`_default_runner`, which runs make, and `_git`);
- `scripts/jobs/review_docs.py` (`_git`) and `scripts/jobs/restamp_docs.py`
  (`_git`);
- `scripts/cdmon_sync.py` (`main`), which runs the external `cdmon` binary.

The count is the one check_X reports over the tree. A spawn through an
unresolvable receiver would not be in it (see Consequences).

## Decision

1. **One helper builds every child's environment.** `build_child_env` in
   `scripts/child_env.py` starts from an empty dict and copies, from the
   parent, only a variable that is present and is:
   - named in `config/project.json` `child_env.names` (`PATH`, `HOME`, the
     locale, the proxy and CA-bundle names, the `GIT_` names that select a
     repository (moved to `child_env.repo_context_names`), `VIRTUAL_ENV`, the temp and XDG
     directories);
   - under a `child_env.prefixes` entry (`LC_`);
   - a `make_targets.unattended_vars` name (`CI`, `RALPH`): the write guard
     must still see one across a Python hop between two makes, because make
     hands its command-line variables to a child through `MAKEFLAGS`, which
     the allowlist never carries;
   - a `make_targets.gate_vars` name (`PY`), so the interpreter a caller chose
     survives the same hop;
   - with `credentials_for=<adapter>`, a name in that adapter's
     `models.credential_env` entry.

   A caller adds anything else with `extra=`, the only in-code addition. A
   missing, unreadable or malformed manifest raises `ChildEnvError`, never a
   fall-back to the parent's environment. The helper is stdlib-only and runs
   under the 3.6 pre-commit interpreter, because `check_structure.py` and
   `cdmon_sync.py` import it.
2. **The names live in config, not code.** `child_env` and
   `models.credential_env` are names only; the values stay in the
   environment (a copied value that carries user information is refused
   unless `child_env.credentialed_values` names it). make's own control names (`MAKEFLAGS`, `MAKEFILES`,
   `MAKELEVEL`, `MAKEOVERRIDES`, `MFLAGS`) are refused in any list
   (the config-injection family and value patterns: CONVENTIONS §15 `child_env`).
3. **check_X holds every spawn to the helper, with no waiver.** Every
   `subprocess` or `asyncio` spawn in a `.py` at the root or under any
   top-level directory except `tests/` passes `env=` built by the helper,
   directly or through a name bound only to that call and afterwards only
   read. The environment argument of `os.execve`, `os.execvpe`,
   `os.posix_spawn`, `os.posix_spawnp`, `os.spawnve` and `os.spawnvpe` is
   judged as `env=` is, and a `*args` at or before it is an error. A
   `**kwargs` spawn, `os.system`, `os.popen`, `os.forkpty`, an `os.exec*` or
   `os.spawn*` with no environment argument (`os.execle` and `os.execlpe`
   included, whose environment is last), `pty.spawn` and
   `subprocess.getoutput` are errors. So is a spawn API referenced without a
   call, a spawn name bound both by an import and another way in one scope,
   and a helper call whose arguments carry `os.environ` or `os.getenv`,
   directly or through a name a value from them reached within the module.
   Names resolve with Python's scope rules. check_X also validates both
   config blocks.
4. **The gate runner forwards a gate variable it was given through the
   environment.** An agent calls `scripts/run_make_target.py` without
   `--make-arg`, so the `PY` its own make set arrives only in the environment.
   The runner forwards each `make_targets.gate_vars` name it finds there onto
   make's command line under the same one-word path-like rule as
   `--make-arg`; an explicit `--make-arg` wins, and a value that is not one
   word is refused before make runs.
5. **A shell script re-runs itself under the helper.** A shell script's
   first command is `REEXEC_LINE` from `scripts/child_exec.py`. Unless
   `KEEL_CHILD_ENV` already holds the script's own pid, that line execs
   `child_exec.py` with the script and its arguments, and `child_exec.py`
   execs the script again under `build_child_env(...)` plus
   `KEEL_CHILD_ENV` set to its own pid. It starts the file the shell ran,
   by its path and never by a PATH search, under the interpreter its `#!`
   line names (or `/bin/sh` when it has none), so the execute bit does not
   matter. exec keeps the pid, so the second run passes the test and the
   body runs once, under the allowlist, and every command the body starts
   inherits that environment. A `KEEL_CHILD_ENV` a parent exported equals
   the new script's pid only when that parent exec'd the script in place.
   check_X holds every script that `scripts/shell_gate.py` classes as a
   script, under a code home or a spawn root, to the line, whole and alone
   but for a trailing comment; the exit-code helper `exit_codes.sh`, which
   is sourced rather than run, is the one file it skips.

## What this is not

It is not a sandbox. A child running as the same user can still:

- read credential files: `~/.aws`, `~/.netrc`, the model CLI's own auth file
  under `HOME`;
- use the network;
- read the parent's environment from `/proc/$PPID/environ`. This was measured
  on the development host, where `kernel.yama.ptrace_scope` is 0: a child
  started with only `PATH` read a planted variable from its parent's
  `/proc/<pid>/environ`.

What the allowlist removes is the default: a tool that logs, uploads or
forwards its own environment no longer carries every credential with it.

## Consequences

- A project that needs another variable in its children adds the name to
  `child_env.names`; a model CLI that authenticates through other variables
  adds them to `models.credential_env.<adapter>`. Neither is a code change.
- A project's own spawn without `env=build_child_env(...)` fails `make check`.
- A proxy URL that embeds credentials (`https://user:pass@proxy`) is still
  passed, because the proxy names are allowlisted. That is a residual risk
  (narrowed since: a credentialed proxy value is refused unless
  `child_env.credentialed_values` names it, CONVENTIONS §7).
- check_X resolves a call through the import that binds its name in the
  scope Python would look it up in, so a spawn through an unresolvable
  receiver (`self.runner(...)`, `loop.subprocess_exec`,
  `sp = subprocess; sp.run`) is under-reported, never over-reported. It
  follows a parent-environment value through names within one module, not
  across a function parameter. Both are the trade check_V makes.
- A shell file directly at the repo root is not walked for the re-exec
  line, because check_X walks shell files only under the code homes and
  the spawn roots. A root-level script therefore runs with its caller's
  environment.
- The re-exec costs one Python start per script run. A script that
  cannot be read (absent, or a directory) or whose `#!` interpreter cannot
  be started is a usage error, and an allowlist that cannot be built is a
  config error; neither runs the body under the parent's environment.
- The re-run uses the interpreter the script's `#!` line names, not the
  shell that first ran it: `bash x.sh` of a `#!/bin/sh` script runs its
  body under sh.
- `src/` cannot import `scripts.child_env`, so the first spawn site under
  `src/` must move the helper first.
- Environment Modules' exported shell functions (`BASH_FUNC_*`) and
  `PYTHONPATH` are not passed. A caller that needs one passes it with `extra=`.

## Alternatives considered

- **A denylist of secret names.** Rejected. It fails open on every secret
  name nobody listed yet.
- **A list per call site in code.** Rejected. The lists are hardcoded and
  drift from each other.
- **`config/environment.json` from
  [docs/adr/keel/K-0005-external-environment-manifest.md](K-0005-external-environment-manifest.md).**
  Deferred, not rejected. ADR-K-0005 is proposed and not built. If it is built,
  its environment-variable records can subsume `child_env.names`.
- **A required-credential flag per adapter that fails when the name is
  absent.** Rejected. The CLI authenticates by a file under `HOME` or by one
  of several environment alternatives, so an absent name is not an error.
