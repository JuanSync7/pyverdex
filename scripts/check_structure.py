#!/usr/bin/env python3
"""
title: check_structure — the deterministic conventions gate
summary: Stdlib-only, 3.6-safe enforcement of CONVENTIONS.md — labeling, taxonomy, package boundaries, tool/agent governance, manifest and ruleset parity, twin parity and promised pyproject settings in both twins, the machine-readable module contract, Makefile help parity, cross-reference resolution, check-catalogue parity, rosters, practice mechanisms, policy reachability, writer rerun declarations, make-target effect labels, child-process environments, ADR number spaces, and work naming (checks A-Z), then the project's own checks: each top-level module in the directory config/project.json structure.project_checks names (a key the template never ships), whose check(root) findings, returned or reported through err()/warn(), are reported as project:<stem> and whose every failure, a module name that is not a readable file included, is an error naming it (docs/adr/keel/K-0014-project-owned-structure-checks.md). A finding checks A-Z build from configured text never shows a value, member, key name or path segment that holds an `@`: each passes through config_loader.shown. Shared Markdown scanning follows CommonMark containers, fence boundaries and HTML blocks of types 1 to 7; inline comments are blanked outside fences. Exit 1 on judged errors; warnings never fail the build. The CLI refuses loader-refused project or practices files with exit 2 for a conflict hunk and 14 otherwise, and practices section or numeric Python floor faults with exit 14. ADR widths are bounded by file-name byte limits before allocation; policy pattern faults are one key-naming FAILURE finding without pattern or exception text. Sections fully match [0-9]{1,4} before conversion; source rerun_proof section faults stay one FAILURE finding. An absent manifest keeps its finding.

check_structure.py - enforce the project conventions (see CONVENTIONS.md).

Checks:
  A. Frontmatter validity on README.md / AGENT.md / CLAUDE.md, docs/**,
     test-docs/** *.md, and agents/**/*.tool.md; a 'deprecated' or
     'superseded' document names its successor in superseded_by; every
     kind: doc Markdown source or twin carries form from FORMS, other kinds
     cannot carry form, and a docs/ tree must hold a judged kind: doc
  B. Closed taxonomy (ERR): every non-hidden top-level dir is in TAXONOMY or
     declared in config/project.json structure.extra_toplevel; a declaration
     exists and is not redundant; every top-level dir and every agents/<name>/
     has README.md + CLAUDE.md. An undeclared symlinked dir WARNs (no check
     reads through a link). structure.project_checks is absent, null or a
     declared name, and a declared project-checks dir holds at least one
     module
  C. Each src/ directory containing *.py is a package: __init__.py with __all__
  D. The __init__ boundary: no absolute import of another package's _private module,
     no `from pkg import _sub`, and no imported `pkg._sub` attribute chain of a
     private submodule from outside pkg. A .py file any check cannot parse is
     one ERR, unless this interpreter is
     older than layers.backend.python's floor: then the run prints one WARN
     counting the files `make check` judges instead
  E. Authored coverage (ERR): every __all__-exported symbol defined in-file
     has a docstring — the corpus's symbol summaries (WARN until ADR-K-0008)
  F. Tool specs governed (ERR) + accountability: config/project.json
     accountability.default_owner is judged on every run (a refused value is
     an ERR); a tool/agent doc's `TBD` owner, in any letter case, inherits it,
     and is an ERR when none is set; an owner outside the §12 grammar is an
     ERR, and a missing owner WARNs; a spec's body is the seven CONVENTIONS §10 sections in order, its
     Side effects opens with the word for its tool_effect, and its When to use
     carries a `- NOT` bullet (the negative-scope line)
  G. Tool<->agent binding (ERR): tools.md <-> '## Used by' agree; tool_command invokes public_api
  H. Project facts in config/project.json agree with the tree (ERR), and an
     absent manifest, an escaping layers.frontend.root or an unsafe
     tests.cache_dir shape is an ERR; path shape is judged without git and
     structural walks exclude the confined cache;
     an undeclared leftover stack/transport dir
     WARNs (CONVENTIONS section 15).
     An optional 'runtimes' block is validated the same way (section 16)
  I. Agent-rules symlink (ERR): every CLAUDE.md is a symlink to its sibling
     AGENT.md, and every AGENT.md has that sibling (CONVENTIONS section 5)
  J. No third-party exception leaks across a library boundary (ERR): a raise of
     an exception TYPE imported from a foreign (non-local, non-stdlib) module
     (coding-practices; owned-exception-boundary in config/practices.json)
  K. Frozen-config gate (ERR): a class carrying the DECLARED marker
     (tokens.config_marker, "# practice: frozen-config") must be provably
     immutable (frozen dataclass / NamedTuple / attrs-frozen); else wrap or waive
     with "# practice-ok". Keyed on the marker, never a *Config name suffix (§18)
  L. Naked-tensor domain gate (WARN): only when the cuda profile is enabled
     (project.json practices.profiles), a function parameter annotated with a
     bare tensor base type (tokens.tensor_base_types) and no shape comment WARNs.
     Advisory heuristic (a token may name a local class) — never an error
  M. Ruleset parity (ERR): pyproject.toml must not silently loosen the lint/type
     policy declared in config/practices.json rulesets — every ruff extend_select
     family is selected, every mypy flag is enforced, no 'deferred' family is
     selected, no ruff per-file-ignore or per-module mypy relaxation is
     undeclared (config/practices.json rulesets; CONVENTIONS section 15)
  N. Template twin parity (ERR): every `*.jinja` twin is declared in
     config/project.json template.twins and matches its declared kind — a parity
     twin carries no stale non-templated line, a divergence twin still diverges,
     a generated one has no committed plain file. Render-free (no jinja2 here),
     so it bounds what it proves; the byte-exact rendered comparison lives in
     tests/integration. template.required_settings protects promised pyproject
     keys in both siblings and refuses malformed promise lists with one named
     error. Silent without twins or promised settings.
  O. Module header contract (ERR): every CODE_ROOTS module docstring carries
     explicit, non-empty title:/summary: lines — the grammar build_corpus
     reads. Without them the corpus falls back to filename/first-prose-line
     and labels the result 'authored'; an undocumented module is silently
     DROPPED from the corpus entirely (ADR-K-0008). Every shell file under
     the same roots (scripts/shell_gate.py `kind`, minus shell.excluded_paths)
     opens with a comment block carrying the same two lines (CONVENTIONS §1)
  P. Makefile help parity (ERR): every `## `-annotated target is one the
     `help` recipe's own grep pattern lists. The pattern is read out of the
     recipe, not restated here, so the check cannot agree with a wrong one;
     a recipe it cannot read is a stated WARN ('unverified'), never a pass
  Q. Cross-references and changelog headings (ERR): every relative Markdown link (file,
     directory, #anchor) in prose names a real target, and every `§N`
     citation names a numbered section — of CONVENTIONS.md unless a document
     is named in front of it (`docs/guides/python-style.md §3`). Links inside
     fenced or inline code are illustrations and are not checked.
     CHANGELOG.md has one title, configured release and category headings,
     and no deeper headings; missing or headingless history is an error
  R. Check catalogue parity (ERR): docs/guides/deterministic-checks.md and
     the triggers agree on one membership — every catalogued script exists,
     an error-tier row is reachable from `make check-all`, a report row is
     run by some target, every script check-all reaches is catalogued, and
     the hooks table matches .pre-commit-config.yaml. A catalogue this
     check cannot read is a stated WARN
  S. Roster parity (ERR): a README config/project.json `rosters.readmes`
     lists carries `## What ships here`, which names every member of its
     directory exactly once and nothing else (Member column), and every row's
     `Not for` cell is filled; a README carrying the heading that the list
     does not name errors, so the protected list, not the heading, is the switch
  T. Practice mechanisms resolve (ERR): every config/practices.json entry's
     `enforced_by` names a check letter, script, test, make target or guide
     section that exists (a closed grammar; ruff/mypy codes are accepted)
  U. Policy documents are reachable (ERR): a practice enforced BY a document
     must sit within one hop of the root AGENT.md -- named there, or named in
     a document named there. A rule nobody reads is unenforceable in principle
  V. Writers declare their second run (ERR): a module that writes to the
     filesystem says `effect: writes` in its header and says what re-running
     it does (`rerun:` from a closed set); a `rerun: fixed-point` claim names
     a `rerun_proof:` in check_T's grammar. The detector resolves the base of
     each call (`os.replace`, never `str.replace`), so it under-reports rather
     than over-reports: a write behind subprocess is invisible to it, and a
     declared write it cannot see is a stated WARN ('unverified'), never a pass.
     A shell script under the same roots states `effect:` in its opening
     comment block every time, since no detector reads shell
  W. Make targets declare their effect (ERR): every `## `-annotated target
     opens its help with one bracketed label of EFFECT_LABELS words in
     canonical order (`local` alone), the same label on every rule that
     annotates the target; a composite covers what its prerequisites and
     `$(MAKE)` calls reach; a [write] target, or one whose name ends in a
     config/project.json `make_targets.write_shapes` suffix, opens its recipe
     with $(WRITE_GUARD) and no `-` prefix, unless `write_shape_exempt` names
     it with a reason (an entry naming no defined, shaped, labelled,
     non-[write] target is stale); a labelled recipe that calls the guard on
     any line is [write]; the guard, read as make stores it,
     tests exactly the `unattended_vars` names, has no `-` prefix and exits 1;
     with an `area_dir`, each <area>.mk there is included, opens with one
     `##@ <area>` header and prefixes its public targets `<area>-`. A
     recursion it cannot resolve is a stated WARN ('unverified'), never a pass
  X. A child process gets an allowlisted environment (ERR): every
     subprocess/asyncio spawn in a .py at the root or under any top-level
     directory but tests/ passes env= built by child_env.build_child_env
     (scripts/child_env.py), directly or through a name bound only to that
     call and afterwards only read; the environment argument of
     os.execve/execvpe/posix_spawn/posix_spawnp/spawnve/spawnvpe is judged
     as env= is, and a *args at or before it is an error; a **kwargs spawn,
     an os.system/popen/forkpty, an os.exec*/spawn* with no environment
     argument (execle and execlpe included: theirs is last), pty.spawn or
     subprocess.getoutput, a spawn API referenced without a call and a spawn
     name bound two ways in one scope are errors, as is a helper call whose
     arguments carry os.environ, directly or through a name within the
     module; every shell script (shell_gate's script kind) under a code
     home or a spawn root but the exit-code helper has
     scripts/child_exec.py `REEXEC_LINE` as its first command, so it
     re-runs itself under the allowlist (a shell file at the root is not
     walked); and config/project.json
     `child_env` (with `credentialed_values` naming only a variable the
     allowlist copies), `models.credential_env` and `models.allowed_hosts`
     are well-formed, as is `evidence.run_date` (scripts/run_date.py
     `policy`), whose variable `child_env.names` must list. Names resolve
     with Python's scope rules; a spawn through an unresolvable receiver
     (`self.runner(...)`, an alias of the module) or a parent value crossing a
     function parameter is under-reported, never over-reported
  Y. ADR number spaces (ERR): config/project.json `adr` is well-formed once
     the tree holds a `kind: adr` document; a project-space ADR is
     NNNN-<slug>.md without the template prefix, a template-space ADR is
     <prefix>NNNN-<slug>.md that `adr.template_adrs` lists (and every listed
     name is a file there), a `kind: adr` document lives directly in one of
     the two spaces, a number is unique within its space, and an ADR's kind
     is adr and its title begins ADR-<prefix?>NNNN: for its own file
     (CONVENTIONS §19). WARN when both spaces are empty
  Z. Work naming (ERR): config/project.json `work_naming` is well-formed once
     the tree holds a plan doc; each slice-table row of a plan doc is a
     slice id of the one campaign its heading names, numbered from S1 in
     document order with no duplicate or gap; a campaign is declared once and
     campaigns run from 1 with no gap; an id-shaped prose token in any
     Markdown file is well formed and names a declared campaign or slice
     (CONVENTIONS §20). WARN for a plan doc
     that declares no slice. Commit trailers are judged by
     tests/integration/test_work_trailers.py, because this file reads no git

Exit 0 = clean, 1 = errors. Warnings never fail the build. Stdlib only; 3.6+.

`--root PATH` judges another tree with this checkout's checks (default: this
checkout). `run_checks(root)` is the same run as a function: it resets the
module state a run accumulates and returns (letter, tier, message) per finding
without printing. scripts/audit_project.py is its caller, on the scratch copy a
real `copier update` leaves.
"""

import argparse
import ast
import collections
import importlib.util
import io
import os
import posixpath
import re
import shlex
import sys
import tokenize
from typing import Any, Dict, List, Optional, Pattern, Tuple, cast
from urllib.parse import unquote

# The allowlist's owner is scripts/child_env.py, beside this file; reading its
# policy from there keeps check_X and the helper one rule, not two.
_HERE = os.path.dirname(os.path.abspath(__file__))
if _HERE not in sys.path:
    sys.path.insert(0, _HERE)

# Mypy cannot resolve the runtime scripts/ path used by hook sibling imports.
import bounded_match  # type: ignore[import-not-found]  # noqa: E402
import changed_cache  # noqa: E402
import child_env  # noqa: E402
import child_env_copy  # noqa: E402
import child_exec  # noqa: E402
import config_loader  # noqa: E402
import corpus_level  # noqa: E402
import exit_codes  # noqa: E402
import git_tree  # noqa: E402
import markdown_html_data  # noqa: E402
import run_date  # noqa: E402
import shell_gate  # noqa: E402
from corpus_level import (  # noqa: E402,F401 - re-exported for check_A's readers
    UNREADABLE_README,
    UNREADABLE_VISIBILITY,
    frontmatter_keys,
    is_governed,
    read_readme,
    readme_chain,
    readmes_upward,
    split_frontmatter,
)

# Run as a script this module is `__main__`; a project check's `import
# check_structure` must get THIS module (its live ROOT and helpers), not load a
# second copy whose ROOT is the template checkout.
if __name__ == "__main__":
    sys.modules.setdefault("check_structure", sys.modules[__name__])

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
# The checkout this module ships in. ROOT is rebound by run_checks; main()'s
# default must stay the template whatever an earlier run judged.
_OWN_ROOT = ROOT

# The fixed project files the checks open by path, declared for
# scripts/jobs/conflict_guard.py: a copier job whose imports reach this module
# refuses, naming the file, when an update leaves one conflicted.
# tests/integration/test_copier_job_conflict_refusal.py holds every path
# literal here to this pair.
PROJECT_READS = (
    ".pre-commit-config.yaml",
    "CONVENTIONS.md",
    "Makefile",
    "config/practices.json",
    "config/project.json",
    "docs/guides/deterministic-checks.md",
    "pyproject.toml",
)
PROJECT_PATHS_NOT_READ = (
    ("AGENT.md", "looked up by name in the Markdown walk, never opened at the root"),
    ("CLAUDE.md", "a label-file basename every directory is checked for"),
    ("README.md", "a label-file basename every directory is checked for"),
    (
        "docs/adr/keel/K-0012-child-process-environment-allowlist.md",
        "cited in check_X's messages, never opened",
    ),
)

IGNORE_DIRS = {
    ".git",
    "__pycache__",
    "node_modules",
    ".venv",
    "venv",
    "dist",
    "build",
    ".astro",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
    ".nox",
    ".eggs",
    "htmlcov",
}

KINDS = {
    "readme",
    "rules",
    "package",
    "module",
    "tests",
    "test-doc",
    "doc",
    "spec",
    "design",
    "adr",
    "config",
    "script",
    "agent",
    "mcp",
    "api",
    "wiki",
    "demo",
    "model",
    "eval",
    "container",
    "ops",
    "tool",  # agents/tools/*.tool.md adapters
}
FORMS = {"guide", "reference", "index", "explanation", "runbook"}
LAYERS = {"frontend", "backend", "shared", "app", "cross-cutting", "n/a"}
STATUSES = {
    "draft",
    "stable",
    "deprecated",
    "template",  # general lifecycle
    "proposed",
    "accepted",
    "superseded",  # ADR lifecycle
}
# The frontmatter `visibility` vocabulary, least restrictive first: the order
# CONVENTIONS §1 lists it in, and the one build_corpus ranks a node's chain by.
VISIBILITY_ORDER = ("public", "internal", "confidential", "restricted")
VISIBILITIES = set(VISIBILITY_ORDER)

# The ranking is the loader's, so the corpus build and every reader that
# re-reads a file's level on disk rank by the one rule.
strictest_visibility = config_loader.strictest_visibility


REQUIRED_KEYS = (
    corpus_level.DOC_FORMAT_KEY,
    "title",
    "kind",
    "layer",
    "status",
    "summary",
    "id",
    "created",
    "updated",
    "visibility",
    "canonical",
)

# A set, not one number: a version moves only when the format's fields change,
# and a file moves to the new one when it is next edited, so two are known at
# once during a migration.
KNOWN_DOC_VERSIONS = corpus_level.DOC_FORMAT_VERSIONS

TAXONOMY = [
    "src",
    "tests",
    "test-docs",
    "docs",
    "agents",
    "mcp",
    "api",
    "wiki",
    "scripts",
    "config",
    "demo",
    "containers",
    "evals",
    "ops",
    "models",
    "runtimes",
    "playbooks",
]
REQUIRED_TOPLEVEL = ["src", "tests", "docs"]
CODE_ROOTS = [
    "src",
    "tests",
    "api",
    "models",
    "mcp",
    "agents",
    "demo",
    "scripts",
    "runtimes",
    "evals",
]

# check_V's scope: the code that runs AS the product. CODE_ROOTS minus `tests`,
# because a test writes a scratch tree by design -- holding every `tmp_path`
# fixture to a writer's declaration would make the rule noise, and a rule that is
# noise is a rule authors learn to skip. A test that writes into the REPO is a
# different defect, and not this one's to catch.
WRITER_ROOTS = [r for r in CODE_ROOTS if r != "tests"]

errors = []
warnings = []
GOVERNED = []  # (relpath, kind, owner) for frontmatter docs check_A validated
# The directory structure.project_checks names, once check_B has accepted it
# (None when off or invalid); reset by run_checks, read by _project_findings.
_PROJECT_CHECKS = None


def err(msg: str) -> None:
    errors.append(msg)


def warn(msg):
    warnings.append(msg)


def _shown(value):
    """Configured *value* as a message shows it inside the message's own
    quotes: as written, or hidden when it holds an `@` (config_loader.shown is
    the one rule). Every fragment of a message that comes from configured text,
    a value, a member, a key name or a path segment, passes through here or
    _listed."""
    return config_loader.shown(value, bare=True)


# Configured text in the place a `%r` would put it, and a list of it: the
# loader's own forms, shared with every script that builds a refusal.
_quoted = config_loader.quoted
_listed = config_loader.listed


def rel(p: str) -> str:
    return os.path.relpath(p, ROOT)


def walk(root):
    """os.walk of *root* that never enters an IGNORE_DIRS directory nor one of
    the directories the checkout leaves out (changed_cache.left_out_trees: the
    loop cache, and each structure.excluded_trees entry git ignores and does
    not track). Asked once per walk, never once per directory."""
    left_out = _left_out_dirs(_checkout_of(root))
    if os.path.realpath(root) in left_out:
        return
    names = {os.path.basename(path) for path in left_out}
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [
            d
            for d in dirnames
            if d not in IGNORE_DIRS
            and not (
                d in names and os.path.realpath(os.path.join(dirpath, d)) in left_out
            )
        ]
        yield dirpath, dirnames, filenames


def _checkout_of(root):
    """The checkout whose manifest names the cache a walk of *root* leaves
    out: ROOT for ROOT and every path under it, else *root* itself."""
    # audit_project walks its destination and build_corpus its own root while
    # ROOT still names the last tree judged; that tree's cache is not theirs.
    home = os.path.realpath(ROOT)
    real = os.path.realpath(root)
    # One conditional expression, not two returns: tests/root_config_cli.py
    # merges its branches, and two differing returns leave the loader read in
    # _left_out_dirs unresolved (test_exit_codes_cli fails at that line).
    return ROOT if real == home or real.startswith(home + os.sep) else root


def _left_out_dirs(checkout):
    """The absolute directories of *checkout* every walk leaves outside it, as
    changed_cache.left_out_trees names them; () for a manifest it cannot read
    (run_checks on that tree reports it)."""
    if checkout == ROOT:
        manifest = _read_json_config(os.path.join("config", "project.json"))
    else:
        try:
            manifest = config_loader.read(checkout)
        except config_loader.ConfigError:  # noqa: DROP001 -- a walk needs only what to leave out; run_checks on that tree reports its manifest
            return ()
    if not isinstance(manifest, dict):
        return ()
    return changed_cache.left_out_trees(checkout, manifest).dirs


def _entries(path):
    """os.listdir(*path*) without the entries that are a left-out directory of
    the checkout (_left_out_dirs): a listing that feeds a judgement of the
    tree's members must not name what its walk never enters."""
    names = os.listdir(path)
    left_out = _left_out_dirs(_checkout_of(path))
    if not left_out:
        return names
    return [
        name
        for name in names
        if os.path.realpath(os.path.join(path, name)) not in left_out
    ]


# --- reading the files the gate is KEYED ON -----------------------------------
#
# ABSENT and UNREADABLE are different facts and must not share a code path.
# A file that is not there is a legitimate shape: copier prunes what a generated
# project did not select, so "no config/practices.json" must degrade in silence.
# A file that IS there but cannot be decoded/parsed is a gate defect: every check
# keyed on it stops gating while the run still exits 0 (the silent-green gate).
# These two helpers make that split once, so no caller has to catch blind.

_CONFIG_READ = {}  # relpath -> parsed JSON, _NO_DATA or _REFUSED (read once)
_READ_REPORTED = set()  # absolute paths already reported unreadable (report once)
_CONFIG_REFUSALS: Dict[str, Tuple[bool, List[str]]] = {}
_PRACTICE_SECTION_FAULTS: Dict[Tuple[str, int, int], str] = {}

# Absence keeps the checks' historical defaults; refusal cannot stand for an
# empty declaration, because no conclusion about that declaration is provable.
_NO_DATA = object()
_REFUSED = object()

# The ways a file on disk can fail to become the thing the gate needs. Named so
# every reader states the SAME closed set: anything outside it is a bug in the
# gate, and a gate must fail loudly on its own bugs rather than warn and skip.
UNREADABLE = (OSError, ValueError)  # ValueError covers UnicodeDecodeError
UNPARSEABLE = UNREADABLE + (SyntaxError,)  # ...plus ast.parse (NUL -> ValueError)


def _read_text(path, report):
    """A UTF-8 file's text, or None: absent is silent, unreadable is reported.

    Still degrades to None after reporting, so one bad file never aborts the run.
    `report` is the caller's tier (err for a file whose loss disables a check,
    warn for one whose loss only costs an advisory). Reported at most once per
    path — several checks read the same registry.
    """
    path = os.path.abspath(path)
    relpath = rel(path)
    if relpath in JSON_CONFIGS:
        data = _read_json_config(relpath)
        if data is _NO_DATA or data is _REFUSED:
            return None
    elif not os.path.isfile(path):
        return None
    try:
        with open(path, encoding="utf-8") as fh:
            return fh.read()
    except UNREADABLE as e:
        if path not in _READ_REPORTED:
            _READ_REPORTED.add(path)
            report("%s: unreadable (%s)" % (rel(path), e))
        return None


def _read_json_config(relpath):
    """A JSON config under ROOT as data, _NO_DATA if absent, _REFUSED if broken.

    An absent file is no data and no finding (the checks that need it say so).
    A file the gate can see but cannot use, which is the case that silently
    disabled check_K/L/M, is read through scripts/config_loader.py `read`, the
    one reader every script shares, so a key written twice, a merge-conflict
    hunk, bytes that are not UTF-8 and a top level that is not an object are
    each one finding that names the file. Memoised per path so one broken
    registry yields one error, not one per consumer. A refused file never
    supplies an empty declaration or the defaults used for an absent one.
    Only the loader decides absence; a directory or an I/O failure is refused.
    """
    path = os.path.abspath(os.path.join(ROOT, relpath))
    relpath = rel(path)
    if relpath in _CONFIG_READ:
        return _CONFIG_READ[relpath]
    try:
        data = config_loader.read(ROOT, relpath)
    except config_loader.ConfigAbsent:
        data = _NO_DATA
    except config_loader.ConfigError as e:
        data = _REFUSED
        _CONFIG_REFUSALS[relpath] = (config_loader.is_conflict(e), e.lines)
        _READ_REPORTED.add(path)
        for line in e.lines:
            err(line)
    _CONFIG_READ[relpath] = data
    return data


# Python sources a check could not parse, reported once per path however many
# checks read them; and the ones a SyntaxError kept from judgement because this
# interpreter is older than the project's floor, which run_checks prints once.
_PARSE_REPORTED = set()
_PARSE_DEFERRED = set()
_FLOOR_OPERATORS = (">=", "~=", "==")


def _declared_python_floor():
    """(major, minor) from config/project.json layers.backend.python's lower
    bound (`>=`, `~=`, `==` or a bare version), None when none is declared,
    or _REFUSED when a config fault prevents deciding the floor."""
    proj = _read_json_config(os.path.join("config", "project.json"))
    if proj is _REFUSED:
        return _REFUSED
    layers = proj.get("layers") if isinstance(proj, dict) else None
    backend = layers.get("backend") if isinstance(layers, dict) else None
    spec = backend.get("python") if isinstance(backend, dict) else None
    if not isinstance(spec, str):
        return None
    for clause in spec.split(","):
        version = clause.strip()
        for op in _FLOOR_OPERATORS:
            if version.startswith(op):
                version = version[len(op) :].strip()
                break
        parts = version.split(".")
        if len(parts) >= 2 and parts[0].isdigit() and parts[1].isdigit():
            if _ASCII_NUMBER.fullmatch(parts[0]) and _ASCII_NUMBER.fullmatch(parts[1]):
                return int(parts[0]), int(parts[1])
            finding = (
                "config/project.json: layers.backend.python '%s' has a "
                "major or minor version that cannot be read as an integer "
                "-- use one to four ASCII digits per part" % _shown(spec)
            )
            _CONFIG_REFUSALS["config/project.json"] = (False, [finding])
            if finding not in errors:
                err(finding)
            return _REFUSED
    return None


def _parse_python(full):
    """(text, tree) for the .py file at *full*, else None once the failure is
    accounted for: an error naming the file, or, for a SyntaxError under an
    interpreter older than the declared floor, a deferral run_checks prints.

    An old interpreter cannot tell newer syntax from a broken file, and the
    pre-commit hook runs the host's python3, so only there is a SyntaxError not
    a finding; `make check-all`, and so `make verify`, reach check-python
    first, which refuses an interpreter below the floor, and judge the file.
    `make check` runs whatever `PY` is (host python3 with no .venv), so it can
    defer too.
    With no floor to compare against the file is the error (fail closed). A
    file that cannot be decoded is an error under any interpreter.
    """
    try:
        # utf-8-sig: a BOM file is valid importable Python (ADR-K-0008 review).
        with open(full, encoding="utf-8-sig") as fh:
            text = fh.read()
        return text, ast.parse(text, filename=full)
    except SyntaxError as e:
        floor = _declared_python_floor()
        if floor is _REFUSED:
            return None
        if floor is not None and sys.version_info[:2] < floor:
            _PARSE_DEFERRED.add(rel(full).replace(os.sep, "/"))
            return None
        failure = e
    except UNREADABLE as e:
        failure = e
    if full not in _PARSE_REPORTED:
        _PARSE_REPORTED.add(full)
        err(
            "%s: cannot be parsed under Python %d.%d (%s), so no check that reads "
            "Python judges it -- fix it until `%s -m py_compile %s` accepts it"
            % (
                rel(full),
                sys.version_info[0],
                sys.version_info[1],
                failure,
                sys.executable,
                rel(full),
            )
        )
    return None


def _parse_deferral_note():
    """The one warning a run prints for its deferred files, or None."""
    if not _PARSE_DEFERRED:
        return None
    names = sorted(_PARSE_DEFERRED)
    proj = _read_json_config(os.path.join("config", "project.json"))
    if proj is _REFUSED:
        return None
    spec = proj["layers"]["backend"]["python"]
    return (
        "%d Python file(s) were not judged: Python %d.%d cannot parse them, and "
        "config/project.json layers.backend.python asks for %s -- `make check-all` "
        "and `make verify` refuse this interpreter and judge them under one that "
        "meets it (%s)"
        % (
            len(names),
            sys.version_info[0],
            sys.version_info[1],
            _shown(spec),
            ", ".join(names),
        )
    )


def parse_frontmatter(path):
    try:
        with open(path, encoding="utf-8") as fh:
            text = fh.read()
    except UNREADABLE as e:
        err("%s: cannot read (%s)" % (rel(path), e))
        return {}
    return frontmatter_keys(text)


def _check_doc_stamp(path, fm):
    """Name a document-format stamp that is not `family/n` of a known family and version."""
    stamp = fm.get(corpus_level.DOC_FORMAT_KEY)
    if not stamp:
        return  # the REQUIRED_KEYS loop already said it is missing
    family, slash, version = stamp.partition("/")
    if not slash:
        err(
            "%s: %s '%s' is not of the form family/n (for example '%s')"
            % (rel(path), corpus_level.DOC_FORMAT_KEY, stamp, corpus_level.doc_stamp())
        )
    elif family != corpus_level.DOC_FORMAT_FAMILY:
        err(
            "%s: unknown document format family '%s' in %s '%s' (known: %s)"
            % (
                rel(path),
                family,
                corpus_level.DOC_FORMAT_KEY,
                stamp,
                corpus_level.DOC_FORMAT_FAMILY,
            )
        )
    elif version not in [str(v) for v in KNOWN_DOC_VERSIONS]:
        # Text against the known versions written out: equality is the whole
        # test (no sign, space, other digit script or leading zero equals one),
        # and no conversion of a document's text can fail on its length.
        err(
            "%s: unknown version '%s' of %s in %s '%s' (known: %s)"
            % (
                rel(path),
                version,
                family,
                corpus_level.DOC_FORMAT_KEY,
                stamp,
                ", ".join(str(v) for v in KNOWN_DOC_VERSIONS),
            )
        )


def _check_one_stamp_key(path):
    """Name a block that writes the stamp key more than once: the dict
    parse_frontmatter returns keeps the last, so _check_doc_stamp alone judges
    only one of them and which one depends on their order."""
    try:
        with open(path, encoding="utf-8") as fh:
            values = corpus_level.top_level_values(
                fh.read(), corpus_level.DOC_FORMAT_KEY
            )
    except UNREADABLE:  # noqa: DROP001 -- parse_frontmatter reported the unreadable file
        return
    if values is not None and len(values) > 1:
        err(
            "%s: more than one top-level '%s' key (%d); keep one"
            % (rel(path), corpus_level.DOC_FORMAT_KEY, len(values))
        )


def _check_quoted_stamp_key(path):
    """True, and one error naming the spellings, when the block writes the stamp
    key in quotes. A YAML reader reads `"schema":` as the key and this gate's
    line reader does not, so the spelling is refused whole: the stamp is neither
    reported missing nor judged from the one key the line reader sees."""
    try:
        with open(path, encoding="utf-8") as fh:
            quoted = corpus_level.quoted_top_level_keys(
                fh.read(), corpus_level.DOC_FORMAT_KEY
            )
    except UNREADABLE:  # noqa: DROP001 -- parse_frontmatter reported the unreadable file
        return False
    if quoted:
        err(
            "%s: the stamp key is written quoted (%s); write it bare, as '%s: %s'"
            % (
                rel(path),
                ", ".join(quoted),
                corpus_level.DOC_FORMAT_KEY,
                corpus_level.doc_stamp(),
            )
        )
    return bool(quoted)


def check_frontmatter(path, seen_ids):
    fm = parse_frontmatter(path)
    if fm is None:
        err("%s: missing or unterminated frontmatter block" % rel(path))
        return
    quoted_stamp = _check_quoted_stamp_key(path)
    for k in REQUIRED_KEYS:
        if k == corpus_level.DOC_FORMAT_KEY and quoted_stamp:
            continue  # named above as the quoted spelling it is
        if not fm.get(k):
            err("%s: frontmatter missing required key '%s'" % (rel(path), k))
    _check_doc_stamp(path, fm)
    _check_one_stamp_key(path)
    if fm.get("kind") and fm["kind"] not in KINDS:
        err("%s: invalid kind '%s'" % (rel(path), fm["kind"]))
    _check_form(path, fm)
    if fm.get("layer") and fm["layer"] not in LAYERS:
        err("%s: invalid layer '%s'" % (rel(path), fm["layer"]))
    if fm.get("status") and fm["status"] not in STATUSES:
        err("%s: invalid status '%s'" % (rel(path), fm["status"]))
    if fm.get("visibility") and fm["visibility"] not in VISIBILITIES:
        err("%s: invalid visibility '%s'" % (rel(path), fm["visibility"]))
    # Corpus: id must be unique across the corpus.
    fid = fm.get("id")
    if fid:
        if fid in seen_ids:
            err("%s: duplicate id '%s' (also in %s)" % (rel(path), fid, seen_ids[fid]))
        else:
            seen_ids[fid] = rel(path)
    # Corpus: a path-like canonical pointer must resolve to a real file.
    can = fm.get("canonical")
    if (
        can
        and can not in ("true", "false", "self")
        and ("/" in can or can.endswith(".md"))
        and not os.path.exists(os.path.join(ROOT, can))
    ):
        err("%s: canonical target '%s' does not exist" % (rel(path), can))
    # Corpus: replaced content must point at its successor, whichever word the
    # lifecycle uses for "replaced" (general: deprecated; ADRs: superseded).
    status = fm.get("status")
    if status in ("deprecated", "superseded") and not fm.get("superseded_by"):
        err("%s: status is '%s' but no 'superseded_by' is set" % (rel(path), status))
    if not fm.get("owner"):
        warn("%s: frontmatter missing 'owner'" % rel(path))


def _check_form(path: str, fm: Dict[str, str]) -> None:
    """Only kind: doc carries form, chosen from FORMS."""
    if fm.get("kind") == "doc":
        if fm.get("form") in FORMS:
            return
        problem = "kind: doc requires form from FORMS (got '%s')" % fm.get("form", "")
    elif "form" in fm:
        problem = "form is only valid on kind: doc (kind: %s)" % fm.get("kind", "")
    else:
        return
    key = "form" if "form" in fm else "kind"
    line_number = 1
    try:
        with open(path, encoding="utf-8") as fh:
            for number, line in enumerate(fh.read().splitlines()[1:], 2):
                if line.strip() == "---":
                    break
                if (
                    line[:1] not in (" ", "\t")
                    and line.partition(":")[0].strip() == key
                ):
                    line_number = number
                    break
    except UNREADABLE as exc:
        problem = "cannot read form (%s)" % exc
    err(
        "%s:%s: %s; allowed form values for kind: doc: %s"
        % (rel(path), line_number, problem, ", ".join(sorted(FORMS)))
    )


def sorted_walk(root):
    """os.walk of *root* outside IGNORE_DIRS, directories and file names
    sorted, so every reader that keeps the first path to a file keeps the
    same one on every host and filesystem."""
    for dirpath, dirnames, filenames in walk(root):
        dirnames.sort()
        yield dirpath, dirnames, sorted(filenames)


def walked_paths(root):
    """{real path: every path sorted_walk reaches it by, in walk order} for
    every file under *root*: the paths served_chain ranks one real file by."""
    walked = {}
    for dirpath, _, filenames in sorted_walk(root):
        for f in filenames:
            full = os.path.join(dirpath, f)
            walked.setdefault(os.path.realpath(full), []).append(full)
    return walked


def kept_markdown(walked):
    """{real path: the path build_corpus keeps} for every `.md` file in
    *walked*, walked_paths of the root: the first `.md` path to it in
    sorted_walk. A doc reached by a link and by its target is one corpus
    node, under this path, ranked by served_chain. Pure."""
    kept = {}
    for real, paths in walked.items():
        named = [p for p in paths if p.endswith(".md")]
        if named:
            kept[real] = named[0]
    return kept


def served_chain(path, root, walked):
    """The README.md paths a file at *path* is served by: readme_chain of
    every path in *walked* (walked_paths of *root*) to the same real file,
    and of *path* itself, in walk order, each once. Each readme_chain holds
    the real file's own chain too, so the strictest level on this chain is
    the strictest of every chain that reaches the file: no directory name,
    and so no sort order, decides which chain is left out. build_corpus
    ranks a node by it and check_A judges the file by it."""
    chain = []
    for reached in walked.get(os.path.realpath(path), []) + [path]:
        for readme in readme_chain(reached, root):
            if readme not in chain:
                chain.append(readme)
    return chain


def _relative_chain(path):
    """readmes_upward of *path*'s directory, for a *path* relative to the root."""
    return readmes_upward(os.path.dirname(path), "")


def _visibility_contradictions(stated, chain=None, unwalked=None):
    """One message per governed file that states a visibility less
    restrictive than a README.md on its chain, from *stated*: {path: stated
    visibility}. *chain* maps a path in *stated* to the README.md paths, as
    *stated* keys them, it takes its visibility from; by default the README
    of the file's own directory and of every directory up to the root (a
    README is never looser than itself, so it needs no exception).
    *unwalked* gives {path: stated visibility} for a README.md on a chain
    that *stated* does not hold; it is read, never judged. A value outside
    VISIBILITY_ORDER is left to the invalid-visibility error. Pure when
    *chain* is.

    The corpus gives a node the strictest visibility on its chain, so the
    looser level would be overridden in silence; the message names the
    README that wins and both ways to agree with it."""
    chain = chain or _relative_chain
    unwalked = unwalked or {}
    found = []
    for path in sorted(stated):
        own = stated[path]
        if own not in VISIBILITY_ORDER:
            continue
        strictest, where = None, None
        for readme in chain(path):
            above = stated.get(readme, unwalked.get(readme))
            if above in VISIBILITY_ORDER and (
                strictest is None
                or VISIBILITY_ORDER.index(above) > VISIBILITY_ORDER.index(strictest)
            ):
                strictest, where = above, readme
        if strictest and VISIBILITY_ORDER.index(own) < VISIBILITY_ORDER.index(
            strictest
        ):
            found.append(
                "%s: visibility '%s' is less restrictive than '%s' stated by %s, "
                "so the corpus serves it as '%s' -- state '%s' here, or lower %s "
                "to publish it (CONVENTIONS §1)"
                % (path, own, strictest, where, strictest, strictest, where)
            )
    return found


def check_A():
    seen_ids = {}
    seen_real = set()  # dedupe symlink + target (CLAUDE.md -> AGENT.md)
    doc_count = 0
    # A file is judged at the path build_corpus keeps for it, by served_chain:
    # the node and the chain the corpus serves.
    walked = walked_paths(ROOT)
    kept = kept_markdown(walked)

    def served(path):
        return rel(kept.get(os.path.realpath(path), path))

    judged = []  # the served path of every governed file, in walk order
    stated = {}  # the served path -> the visibility its frontmatter states
    for dirpath, _, filenames in sorted_walk(ROOT):
        top = rel(dirpath).split(os.sep)[0]
        for f in filenames:
            if not f.endswith((".md", ".md.jinja")):
                continue
            full = os.path.join(dirpath, f)
            real = os.path.realpath(full)
            if real in seen_real:
                continue
            fm = parse_frontmatter(full)
            if not is_governed(top, f, fm):
                continue
            seen_real.add(real)
            if fm and fm.get("kind") == "doc":
                doc_count += 1
            if f.endswith(".md.jinja"):
                # A twin shares its source's id; judge its facet without
                # adding a second corpus identity or visibility chain.
                _check_form(full, fm)
                # The stamp is the one required key a twin states in plain
                # text; the rest of its block may hold template expressions.
                quoted_stamp = _check_quoted_stamp_key(full)
                if not fm.get(corpus_level.DOC_FORMAT_KEY) and not quoted_stamp:
                    err(
                        "%s: frontmatter missing required key '%s'"
                        % (rel(full), corpus_level.DOC_FORMAT_KEY)
                    )
                _check_doc_stamp(full, fm)
                _check_one_stamp_key(full)
            else:
                judged.append(served(full))
                check_frontmatter(full, seen_ids)
                if fm:
                    GOVERNED.append((rel(full), fm.get("kind"), fm.get("owner")))
                    if fm.get("visibility"):
                        stated[served(full)] = fm["visibility"]

    # With no walked files there is no document population to judge; callers
    # such as audit_project report that empty scan separately.
    if walked and os.path.isdir(os.path.join(ROOT, "docs")) and doc_count == 0:
        err(
            "docs/:1: form check judged zero kind: doc documents; allowed form values: %s"
            % ", ".join(sorted(FORMS))
        )

    chains = {
        path: [served(r) for r in served_chain(os.path.join(ROOT, path), ROOT, walked)]
        for path in judged
    }
    # The walk never enters an IGNORE_DIRS directory, so a README.md there is
    # met only on the chain of a file linked in from it, and a directory named
    # README.md is never a walked file. build_corpus ranks a node by read_readme
    # of each, so check_A reads each by it too: it judges by the level the
    # corpus serves, and names a fault or a value outside the vocabulary as it
    # does for a walked README.md.
    unwalked = {}
    for readme in sorted({r for c in chains.values() for r in c}):
        full = os.path.join(ROOT, readme)
        if os.path.realpath(full) in kept:
            continue  # walked: check_frontmatter has judged it
        fm, fault = read_readme(full)
        if fault is not None:
            err("%s: cannot read (%s)" % (readme, fault))
            continue
        level = fm.get("visibility") if fm else None
        if level and level not in VISIBILITIES:
            err("%s: invalid visibility '%s'" % (readme, level))
        if level:
            unwalked[readme] = level
    for message in _visibility_contradictions(stated, chains.__getitem__, unwalked):
        err(message)


def _declared_toplevel():
    """The top-level names config/project.json declares beyond TAXONOMY.

    Reads `structure.extra_toplevel`, a plain list of names. An absent manifest
    or key declares nothing, silently: check_H already errs on a missing
    manifest, and a project that has not run `copier update` yet has no key.
    Every entry the rule would never consult is an ERROR rather than a skip, so
    a declaration cannot sit in the manifest looking like it does something.
    A refused manifest returns _REFUSED: the declarations cannot be judged.
    """
    manifest = _read_json_config(os.path.join("config", "project.json"))
    if manifest is _REFUSED:
        return _REFUSED
    if not isinstance(manifest, dict):
        return []  # absent is silent
    structure = _expect(manifest.get("structure"), dict, "structure", {})
    names = _expect(
        structure.get("extra_toplevel"), list, "structure.extra_toplevel", []
    )
    accepted = []
    for name in names:
        if (
            not isinstance(name, str)
            or not name
            or "/" in name
            or "\\" in name
            or name in (".", "..")
        ):
            err(
                "config/project.json: structure.extra_toplevel entry %s is not a "
                "top-level directory name" % _quoted(name)
            )
        elif name.startswith(".") or name in IGNORE_DIRS:
            err(
                "config/project.json: structure.extra_toplevel '%s' is outside the "
                "taxonomy rule (hidden or ignored by the gate); remove it"
                % _shown(name)
            )
        elif name in TAXONOMY:
            err(
                "config/project.json: structure.extra_toplevel '%s' is already in "
                "the taxonomy (CONVENTIONS section 2); remove the redundant "
                "declaration" % _shown(name)
            )
        elif name in accepted:
            err(
                "config/project.json: structure.extra_toplevel names '%s' twice"
                % _shown(name)
            )
        else:
            accepted.append(name)
    return accepted


def _project_check_files(dirname):
    """Sorted top-level `*.py` names in ROOT/dirname: what a project-checks
    directory runs. A dot-file, a subdirectory and anything that is not `.py`
    are not check modules, so a helper lives in a subdirectory a check imports
    by path. Any other `*.py` name is one, a dangling symlink included, so the
    run names it as an error instead of dropping that check without a word."""
    full = os.path.join(ROOT, dirname)
    return sorted(
        name
        for name in os.listdir(full)
        if name.endswith(".py")
        and not name.startswith(".")
        and not os.path.isdir(os.path.join(full, name))
    )


def _project_checks_dir(declared):
    """The directory config/project.json `structure.project_checks` names, or
    None: absent or null is off and silent. Any other value must be a name
    *declared* in `structure.extra_toplevel`, which reuses check_B's guarantees
    for it (top level, outside the taxonomy, labelled, so the template never
    ships a file there); an ERROR otherwise. A declared directory that holds no
    check module is an ERROR too: a pass over zero modules checks nothing. A
    declared directory that does not exist is check_B's own error, not
    repeated here."""
    manifest = _read_json_config(os.path.join("config", "project.json"))
    if not isinstance(manifest, dict):
        return None
    structure = manifest.get("structure")
    if not isinstance(structure, dict):
        return None
    value = structure.get("project_checks")
    if value is None:
        return None
    if not isinstance(value, str) or not value:
        err(
            "config/project.json: structure.project_checks %s is not a directory "
            "name; set it to null or to a name in structure.extra_toplevel "
            "(ADR-K-0014)" % _quoted(value)
        )
        return None
    if value not in declared:
        err(
            "config/project.json: structure.project_checks '%s' is not declared in "
            "structure.extra_toplevel; declare it there, with a README.md and "
            "CLAUDE.md, or set it to null (ADR-K-0014)" % _shown(value)
        )
        return None
    if not os.path.isdir(os.path.join(ROOT, value)):
        return None
    if not _project_check_files(value):
        err(
            "config/project.json: structure.project_checks '%s/' declares no check "
            "module; add one or set it to null" % _shown(value)
        )
        return None
    return value


def _require_labels(relpath, why="", shown=None):
    """ERROR for each of README.md / CLAUDE.md missing from ROOT/relpath, named
    as *shown* when the path is configured text (_shown), else as written."""
    for need in ("README.md", "CLAUDE.md"):
        if not os.path.isfile(os.path.join(ROOT, relpath, need)):
            err("%s/: missing %s%s" % (relpath if shown is None else shown, need, why))


def check_B():
    """The top level is a closed vocabulary, and what it admits is labelled.

    See CONVENTIONS section 2 ("The taxonomy is closed") and section 15.
    """
    for d in REQUIRED_TOPLEVEL:
        if not os.path.isdir(os.path.join(ROOT, d)):
            err("required top-level dir '%s/' is missing" % d)
    global _PROJECT_CHECKS
    declared = _declared_toplevel()
    _PROJECT_CHECKS = None
    for d in TAXONOMY:
        if os.path.isdir(os.path.join(ROOT, d)):
            _require_labels(d)
    # Agent and shared-tool labels do not depend on manifest declarations.
    for name in _subdirs("agents"):
        if not name.startswith("."):
            _require_labels(
                os.path.join("agents", name),
                " (every directory directly under agents/ is labelled, "
                "CONVENTIONS sections 10 and 13)",
            )
    if declared is _REFUSED:
        return
    _PROJECT_CHECKS = _project_checks_dir(declared)
    for d in declared:
        if not os.path.isdir(os.path.join(ROOT, d)):
            err(
                "config/project.json: structure.extra_toplevel declares '%s/' but "
                "it does not exist; delete the declaration" % _shown(d)
            )
        else:
            _require_labels(d, shown=_shown(d))
    for name in sorted(_entries(ROOT)):
        full = os.path.join(ROOT, name)
        if name.startswith(".") or name in IGNORE_DIRS or not os.path.isdir(full):
            continue  # hidden (section 5), tool dirs, files and dangling links
        if name in TAXONOMY or name in declared:
            continue
        # An undeclared symlinked directory WARNs; it is never an ERROR and never
        # silent. walk() is os.walk with followlinks=False, so no check (A, C, D,
        # I, O, V...) ever reads through the link: its contents are ungated, and
        # the WARN says so on every run. It is not an ERROR because git stores a
        # symlink as a path, not as project content, and this gate cannot ask git
        # whether the link is tracked (stdlib-only, no git: Alternatives in
        # docs/adr/keel/K-0009-release-identity-and-the-tag-ordering-rule.md). An
        # ERROR would turn keel's own local gate red over an untracked stray link
        # at the root, and every copier generation from a dirty tree with it,
        # since copier's dirty-HEAD clone runs `git add -A` and copies the link
        # into the project. It is not a loophole for a real directory: turning
        # `parked/` into `parked -> elsewhere` moves the content out of the
        # repository, and a real directory beside a link to it still errors.
        # The cost: a tracked link to an in-repo directory also only warns.
        if os.path.islink(full):
            warn(
                "%s/: symlinked directory outside the taxonomy; no check reads "
                "through a link, so its contents are ungated -- remove it, or "
                "declare it in config/project.json structure.extra_toplevel "
                "(CONVENTIONS section 2)" % name
            )
            continue
        err(
            "%s/: top-level directory is not in the taxonomy (CONVENTIONS section "
            "2) -- move it under an existing directory, or declare it in "
            "config/project.json structure.extra_toplevel and give it a README.md "
            "and CLAUDE.md" % name
        )


def check_C():
    srcroot = os.path.join(ROOT, "src")
    if not os.path.isdir(srcroot):
        return
    for dirpath, _, filenames in walk(srcroot):
        if not any(f.endswith(".py") for f in filenames):
            continue
        if "__init__.py" not in filenames:
            err(
                "%s/: has .py files but no __init__.py (package boundary)"
                % rel(dirpath)
            )
            continue
        init = os.path.join(dirpath, "__init__.py")
        try:
            with open(init, encoding="utf-8-sig") as fh:
                if "__all__" not in fh.read():
                    err(
                        "%s: __init__.py defines no __all__ (public API surface)"
                        % rel(init)
                    )
        except UNREADABLE as e:
            err("%s: cannot read (%s)" % (rel(init), e))


def _private_segment(dotted):
    if not dotted:
        return False
    for part in dotted.split("."):
        if part.startswith("_") and not part.startswith("__"):
            return True
    return False


def _private_name(name):
    return name.startswith("_") and not name.startswith("__")


def _absolute_package_dir(dotted):
    """The directory a dotted package names under ROOT or ROOT/src, else None."""
    if dotted:
        for base in (ROOT, os.path.join(ROOT, "src")):
            candidate = os.path.join(base, *dotted.split("."))
            if os.path.isdir(candidate):
                return candidate
    return None


def _from_package_dir(full, node):
    """The directory a `from ... import` names as its package: a dotted module
    under ROOT or ROOT/src for an absolute import, else the importer's own
    package climbed `level - 1` times. None when nothing on disk holds it."""
    parts = node.module.split(".") if node.module else []
    if node.level == 0:
        return _absolute_package_dir(node.module)
    package = os.path.dirname(full)
    for _ in range(node.level - 1):
        package = os.path.dirname(package)
    candidate = os.path.join(package, *parts) if parts else package
    return candidate if os.path.isdir(candidate) else None


def _dotted(directory):
    """*directory* as the dotted name it is imported by: relative to ROOT/src
    when it lies there, else to ROOT."""
    src = os.path.join(ROOT, "src")
    base = src if directory.startswith(src + os.sep) else ROOT
    return os.path.relpath(directory, base).replace(os.sep, ".")


def _private_submodule_findings(full, node):
    """Each alias of a `from ... import` that names a package's private
    submodule (`_sub.py` or `_sub/__init__.py`) from a file outside that
    package. A private function of a public module is not a submodule and is
    never judged here."""
    out = []
    package = _from_package_dir(full, node)
    if package is None:
        return out
    if full.startswith(package + os.sep):
        return out
    for alias in node.names:
        if not _private_name(alias.name):
            continue
        as_file = os.path.join(package, alias.name + ".py")
        as_package = os.path.join(package, alias.name, "__init__.py")
        if os.path.isfile(as_file) or os.path.isfile(as_package):
            out.append(
                "%s:%d: imports the private submodule %s.%s from outside its "
                "package; import the name the package's __init__.py exports"
                % (rel(full), node.lineno, _dotted(package), alias.name)
            )
    return out


def _private_attribute_finding(full, node, module):
    """A private submodule accessed through an imported package, else None."""
    dotted = module.dotted(node.value, except_fallbacks=True)
    package = _absolute_package_dir(dotted)
    if package is None or full.startswith(package + os.sep):
        return None
    as_file = os.path.join(package, node.attr + ".py")
    as_directory = os.path.join(package, node.attr)
    if os.path.isfile(as_file) or os.path.isdir(as_directory):
        return (
            "%s:%d: accesses the private submodule %s.%s from outside its "
            "package; import the name the package's __init__.py exports"
            % (rel(full), node.lineno, dotted, node.attr)
        )
    return None


def check_D():
    for croot in CODE_ROOTS:
        base = os.path.join(ROOT, croot)
        if not os.path.isdir(base):
            continue
        for dirpath, _, filenames in walk(base):
            for f in filenames:
                if not f.endswith(".py"):
                    continue
                full = os.path.join(dirpath, f)
                parsed = _parse_python(full)
                if parsed is None:
                    continue
                tree = parsed[1]
                module = None
                for node in ast.walk(tree):
                    if isinstance(node, ast.ImportFrom):
                        for finding in _private_submodule_findings(full, node):
                            err(finding)
                        if node.level == 0 and _private_segment(node.module):
                            err(
                                "%s:%d: absolute import of private module '%s' "
                                "crosses a package boundary - import from the "
                                "package public API instead"
                                % (rel(full), node.lineno, node.module)
                            )
                    elif isinstance(node, ast.Import):
                        for alias in node.names:
                            if _private_segment(alias.name):
                                err(
                                    "%s:%d: import of private module '%s' "
                                    "crosses a package boundary"
                                    % (rel(full), node.lineno, alias.name)
                                )
                    elif isinstance(node, ast.Attribute) and _private_name(node.attr):
                        if module is None:
                            module = _Module(tree)
                        finding = _private_attribute_finding(full, node, module)
                        if finding:
                            err(finding)


def _exported_names(tree):
    """Return the string elements of a top-level __all__ literal, or []."""
    out = []
    for node in tree.body:
        # An annotated `__all__: list[str] = [...]` is an AnnAssign, not an
        # Assign — matching only Assign made annotated exports invisible to
        # this reader (and identically to its twin), found by a mutation check
        # in the ADR-K-0008 pass. Both readers changed together; the parity is
        # pinned by tests/unit/scripts/test_check_corpus.py::
        # test_exported_names_parity_with_the_corpus_reader. Deliberately a
        # top-level LITERAL reader: `__all__ +=` / .extend / conditional forms
        # are invisible (zero occurrences in-tree; recorded as deferred in the
        # hardening plan).
        targets = []
        if isinstance(node, ast.Assign):
            targets = node.targets
        elif isinstance(node, ast.AnnAssign) and node.value is not None:
            targets = [node.target]
        for t in targets:
            if (
                isinstance(t, ast.Name)
                and t.id == "__all__"
                and isinstance(node.value, (ast.List, ast.Tuple))
            ):
                for elt in node.value.elts:
                    val = getattr(elt, "s", None)  # 3.6 ast.Str
                    if val is None and isinstance(elt, ast.Constant):
                        val = elt.value  # 3.8+ ast.Constant
                    if isinstance(val, str):
                        out.append(val)
    return out


def check_E():
    """ERROR when an __all__-exported symbol defined in-file has no docstring.
    Authored docstrings are the canonical corpus summaries — a gap is a symbol
    an agent can name but not explain. WARN until ADR-K-0008 promoted it (the
    tree measured zero findings, so promotion cost nothing)."""
    for croot in CODE_ROOTS:
        base = os.path.join(ROOT, croot)
        if not os.path.isdir(base):
            continue
        for dirpath, _, filenames in walk(base):
            for f in filenames:
                if not f.endswith(".py"):
                    continue
                full = os.path.join(dirpath, f)
                parsed = _parse_python(full)
                if parsed is None:
                    continue
                tree = parsed[1]
                exported = _exported_names(tree)
                if not exported:
                    continue
                defs = {}
                for node in tree.body:
                    if isinstance(
                        node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
                    ):
                        defs[node.name] = node
                for name in sorted(exported):
                    nd = defs.get(name)  # only names DEFINED here (skip re-exports)
                    if nd is not None and not ast.get_docstring(nd):
                        err(
                            "%s: exported symbol '%s' has no docstring "
                            "(authored summary missing; ADR-K-0008)" % (rel(full), name)
                        )


# The body of a `kind: tool` spec, as CONVENTIONS §10 names it: seven sections
# in this order. `## Side effects` opens with the word for the declared effect,
# and `## When to use` carries at least one `- NOT` bullet — the negative-scope
# line that says what the tool is NOT for and names the sibling that is. Six of
# seven specs carried it by discipline; the rule makes the seventh, and every
# later one, carry it too.
_TOOL_SECTIONS = (
    "Command",
    "Purpose",
    "When to use",
    "Args",
    "Output",
    "Side effects",
    "Used by",
)
# The word '## Side effects' opens with is the declared effect in upper case
# (READ-ONLY, WRITES, MODEL-CALL), derived so a value the owner file adds needs
# no second list.
_NOT_BULLET = re.compile(r"^\s*[-*]\s+NOT\b")


def _sections(text):
    """[(heading text, [body lines])] for every `## ` heading outside fenced code."""
    out = []
    for line in _unfenced_lines(text):
        if line.startswith("## "):
            out.append((line[3:].strip(), []))
        elif out:
            out[-1][1].append(line)
    return out


def _tool_spec_body_findings(relpath, text, tool_effect):
    """relpath: the spec; text: its full text; tool_effect: the frontmatter value.
    -> error strings. Pure; check_F does the reads."""
    errs = []
    sections = _sections(text)
    names = [name for name, _ in sections]
    missing = [name for name in _TOOL_SECTIONS if name not in names]
    if missing:
        errs.append(
            "%s: tool spec body lacks the section(s) %s -- CONVENTIONS §10 names "
            "seven: %s"
            % (
                relpath,
                ", ".join("'## %s'" % m for m in missing),
                ", ".join(_TOOL_SECTIONS),
            )
        )
    present = [name for name in names if name in _TOOL_SECTIONS]
    expected = [name for name in _TOOL_SECTIONS if name in present]
    if present != expected:
        errs.append(
            "%s: tool spec sections are out of order (%s) -- CONVENTIONS §10 "
            "fixes the order: %s"
            % (relpath, " > ".join(present), " > ".join(_TOOL_SECTIONS))
        )
    body = dict(sections)
    effects = [ln.strip() for ln in body.get("Side effects", []) if ln.strip()]
    want = tool_effect.upper() if isinstance(tool_effect, str) else None
    if want is not None and "Side effects" in body:
        first = effects[0].split()[0].rstrip(".,:;") if effects else ""
        if first != want:
            errs.append(
                "%s: '## Side effects' opens with '%s' but tool_effect is '%s', so "
                "it must open with %s -- the body and the frontmatter are read by "
                "different agents and must not disagree"
                % (relpath, first or "(nothing)", tool_effect, want)
            )
    if "When to use" in body and not any(
        _NOT_BULLET.match(ln) for ln in body["When to use"]
    ):
        errs.append(
            "%s: '## When to use' has no '- NOT ...' bullet -- say what this tool is "
            "NOT for and name the sibling that is (the discriminator between "
            "tools; CONVENTIONS §10)" % relpath
        )
    return errs


_TOOL_SPEC_KEY = ("tool_spec", "schema")
_TOOL_SPEC = ".".join(_TOOL_SPEC_KEY)


def _owner_file(manifest, key, noun):
    """config/project.json *key* (a KEYS row of type repo_path) -> (parsed owner
    file, its path, errs). The path is resolved through scripts/config_loader.py, whose
    KEYS row types it, and the file is read through the same loader. A manifest
    that is not usable, a key that is absent or refused, and a file that is
    missing, unreadable, not JSON or not an object at the top level are each
    one error naming the key and, where there is one, the file; the file is
    then None, so no caller judges against a guess. The path is the one the
    manifest names, for a caller's own message about the file's content. *noun* names whose owner
    file it is, for the message."""
    dotted = ".".join(key)
    if not isinstance(manifest, dict):
        return (
            None,
            "",
            [
                "%s: config/project.json is unreadable, so the %s "
                "owner file cannot be found" % (dotted, noun)
            ],
        )
    try:
        values = config_loader.resolve(
            manifest,
            config_loader.rows(key),
            "config/project.json",
            environ={},
            stream=io.StringIO(),
        )
    except config_loader.ConfigError as e:
        return None, "", list(e.lines)
    schema_rel = values[key]
    try:
        return config_loader.read(ROOT, schema_rel), schema_rel, []
    except config_loader.ConfigError as e:
        return (
            None,
            schema_rel,
            [
                "%s: %s cannot be used as the %s owner file: %s"
                % (dotted, _shown(schema_rel), noun, "; ".join(e.lines))
            ],
        )


def _tool_spec_policy(manifest):
    """config/project.json `tool_spec.schema` -> ((required, kind, effects), errs).

    The path is resolved through scripts/config_loader.py, whose KEYS row types
    it, and the file it names is read through the same loader: the owner of the
    tool spec's own frontmatter keys and of the tool_effect vocabulary. A key
    that is absent or refused, a file that is missing, unreadable or not JSON,
    and a file that states no required list, no `kind` const or no non-empty
    list of strings as `tool_effect`'s enum are each one error naming the key
    and the file, and the policy is None: a failed read never falls back to a
    built-in list, so no spec is judged against a guess."""
    schema, schema_rel, errs = _owner_file(manifest, _TOOL_SPEC_KEY, "tool spec")
    if schema is None:
        return None, errs
    problem = _tool_spec_schema_problem(schema)
    if problem:
        return None, [
            "%s: %s %s -- the tool spec owner file must state it"
            % (_TOOL_SPEC, _shown(schema_rel), problem)
        ]
    props = schema["properties"]
    return (
        (
            tuple(schema["required"]),
            props["kind"]["const"],
            tuple(props["tool_effect"]["enum"]),
        ),
        [],
    )


# The keys check_F refused in code, whatever any list said, before the owner file
# existed (commit b2209617^): a spec of another kind, with no `public_api`, with
# no `tool_command` (it had to invoke `public_api`) or with no `tool_effect`
# in the vocabulary. The owner file must require and describe each, or dropping
# one from its `required` would let a spec through that was always refused.
_TOOL_KEYS_REFUSED = ("kind", "public_api", "tool_command", "tool_effect")


def _tool_spec_schema_problem(schema):
    """What a loaded owner file lacks, as a phrase, or "" when it states what
    check_F reads: `required`, `properties.kind.const` and
    `properties.tool_effect.enum`, with every key in _TOOL_KEYS_REFUSED
    required and described."""

    def strings(value):
        return (
            isinstance(value, list)
            and bool(value)
            and all(isinstance(v, str) and v for v in value)
        )

    props = schema.get("properties")
    if not isinstance(props, dict):
        return "has no `properties` object"
    if not strings(schema.get("required")):
        return "has no non-empty `required` list of key names"
    for key in _TOOL_KEYS_REFUSED:
        if key not in schema["required"] or not isinstance(props.get(key), dict):
            return "does not require and describe `%s`" % key
    kind = props["kind"].get("const")
    if not (isinstance(kind, str) and kind):
        return "has no `properties.kind.const` word"
    if not strings(props["tool_effect"].get("enum")):
        return "has no non-empty `properties.tool_effect.enum` list of words"
    return ""


def check_F():
    """ERROR on malformed tool specs, on a refused
    accountability.default_owner, and on a tool/agent doc whose `TBD` owner has
    no default to inherit, whose owner is a written null, or whose owner is
    outside the §12 grammar; WARN on one with no owner. A tool spec is judged
    against the owner file config/project.json `tool_spec.schema` names, read
    once and only when the walk meets a spec."""
    agents_dir = os.path.join(ROOT, "agents")
    policy = _NO_DATA
    if os.path.isdir(agents_dir):
        # Validate EVERY *.tool.md under agents/ (not just agents/tools/), so a
        # misplaced/malformed spec cannot dodge governance.
        for dirpath, _, filenames in walk(agents_dir):
            for f in sorted(filenames):
                if not f.endswith(".tool.md"):
                    continue
                full = os.path.join(dirpath, f)
                fm = parse_frontmatter(full)
                if not fm:
                    continue  # check_A already errored on bad/missing frontmatter
                if policy is _NO_DATA:
                    manifest = _read_json_config(os.path.join("config", "project.json"))
                    if manifest is _REFUSED:
                        # the read already reported the refusal once
                        policy, owner_errs = None, []
                    else:
                        policy, owner_errs = _tool_spec_policy(
                            None if manifest is _NO_DATA else manifest
                        )
                    for m in owner_errs:
                        err(m)
                if policy is None:
                    continue  # the owner file's own error stands for every spec
                required, kind, effects = policy
                if fm.get("kind") != kind:
                    err("%s: tool spec must have kind '%s'" % (rel(full), kind))
                for key in required:
                    if not fm.get(key):
                        err("%s: tool spec missing '%s'" % (rel(full), key))
                inv = fm.get("public_api")
                if inv and inv == "none":
                    err(
                        "%s: tool spec 'public_api' is 'none' (a tool wraps a "
                        "script)" % rel(full)
                    )
                elif inv and not os.path.exists(os.path.join(ROOT, inv)):
                    err("%s: public_api target '%s' does not exist" % (rel(full), inv))
                eff = fm.get("tool_effect")
                if eff and eff not in effects:
                    err(
                        "%s: tool_effect must be one of %s"
                        % (rel(full), sorted(effects))
                    )
                cmd = fm.get("tool_command") or ""
                if cmd and inv and inv != "none" and inv not in cmd:
                    err(
                        "%s: tool_command does not invoke public_api '%s'"
                        % (rel(full), inv)
                    )
                text = _read_text(full, err)
                if text is not None:
                    for m in _tool_spec_body_findings(
                        rel(full), text, eff if eff in effects else None
                    ):
                        err(m)
    # accountability roll-up: tools/agents must answer to a real owner. The
    # key is judged on every run, so a refused value is red before any TBD
    # document needs it.
    default, cfg_errs = _default_owner(
        _read_json_config(os.path.join("config", "project.json"))
    )
    for m in cfg_errs:
        err(m)
    errs, warns = _owner_rollup(GOVERNED, default, refused=bool(cfg_errs))
    for m in errs:
        err(m)
    for m in warns:
        warn(m)


# The kinds the roll-up holds to an owner.
_OWNED_KINDS = ("tool", "agent")
_DEFAULT_OWNER_KEY = ("accountability", "default_owner")
_DEFAULT_OWNER = ".".join(_DEFAULT_OWNER_KEY)


def _effective_owner(owner, default):
    """The owner a document answers to: *default* when its own is the `TBD`
    placeholder in any letter case, else its own (None when it names none,
    a null spelling included)."""
    if owner and config_loader.is_unowned(owner):
        return default
    if config_loader.is_null_spelling(owner):
        return None
    return owner


def _default_owner(manifest):
    """config/project.json `accountability.default_owner` -> (value, errs).

    Resolved through scripts/config_loader.py, whose KEYS row gives the type,
    the owner-token bound and the null default, so an absent key is None, "no
    default". A refused value is one error per loader line and None. A
    refused manifest gives _REFUSED and no error here: the read reports it,
    and inheritance cannot be judged until it is readable."""
    if manifest is _REFUSED:
        return _REFUSED, []
    if not isinstance(manifest, dict):
        return None, []
    # The loader writes its lines to a stream; run_checks prints nothing, and
    # every line it would write is either in the raised error, reported here,
    # or the null default the roll-up's own error names.
    quiet = io.StringIO()
    try:
        values = config_loader.resolve(
            manifest,
            config_loader.rows(_DEFAULT_OWNER_KEY),
            "config/project.json",
            environ={},
            stream=quiet,
        )
    except config_loader.ConfigError as e:
        return None, list(e.lines)
    return values[_DEFAULT_OWNER_KEY], []


def _owner_rollup(governed, default, *, refused=False):
    """(errors, warnings) for *governed*, each a (relpath, kind, owner). Pure.

    An owner outside the §12 grammar, such as a quoted or commented
    placeholder, is an error naming the document and the grammar whatever the
    document's kind, because build_corpus reads it as no owner. Every other
    rule holds for the kind tool/agent rows only. A `TBD` owner, in any letter case, inherits *default* (CONVENTIONS §12);
    with no default it is an error naming the document and the key, at once,
    with no warning tier, and *refused* says the key held a value the loader
    refused rather than none. A written null (`null` in any letter case, or `~`) is an error
    the default does not cover. A missing or empty owner is a frontmatter
    fault the default does not cover, and stays a warning. A real owner is
    never judged further."""
    errs, warns = [], []
    for path, kind, owner in governed:
        if (
            owner
            and not config_loader.is_null_spelling(owner)
            and not config_loader.is_owner_token(owner)
        ):
            errs.append(
                "accountability: %s (%s) has owner '%s', which is not one owner "
                "token of the CONVENTIONS §12 grammar `%s`, so the corpus reads "
                "it as no owner -- write the owner bare, with no quotes or "
                "trailing comment, or `TBD` to inherit %s"
                % (path, kind, owner, config_loader.OWNER_GRAMMAR, _DEFAULT_OWNER)
            )
            continue
        if kind not in _OWNED_KINDS:
            continue
        if not owner:
            warns.append(
                "accountability: %s (%s) has no real owner (missing 'owner')"
                % (path, kind)
            )
        elif config_loader.is_null_spelling(owner):
            # Refused, not warned like an empty value: `null` passes the token
            # grammar by its letters alone, so it read as an owner called
            # "null", while `~`, the same YAML value, was a grammar error.
            errs.append(
                "accountability: %s (%s) has owner '%s', which YAML reads as "
                "null, so it names no owner -- write the real owner, or `TBD` "
                "to inherit %s (CONVENTIONS §12)" % (path, kind, owner, _DEFAULT_OWNER)
            )
        elif default is _REFUSED:
            continue  # Inheritance needs the manifest; explicit owners do not.
        elif _effective_owner(owner, default) is None and refused:
            errs.append(
                "accountability: %s (%s) has owner '%s' and config/project.json "
                "%s holds a value the loader refused, so there is nothing to "
                "inherit -- fix %s as its own error says, or give the document "
                "a real owner (CONVENTIONS §12)"
                % (path, kind, owner, _DEFAULT_OWNER, _DEFAULT_OWNER)
            )
        elif _effective_owner(owner, default) is None:
            errs.append(
                "accountability: %s (%s) has owner '%s' and config/project.json "
                "gives no %s for it to inherit -- set %s to the role that answers "
                "for unowned documents, or give the document a real owner "
                "(CONVENTIONS §12)"
                % (path, kind, owner, _DEFAULT_OWNER, _DEFAULT_OWNER)
            )
    return errs, warns


def _tool_used_by(path):
    """Agent dirs (agents/<name>) listed under a tool spec's '## Used by'."""
    out = []
    in_section = False
    text = _read_text(path, err)  # unreadable -> the cross-check below goes
    if text is None:  # vacuous, or names the OTHER side wrongly
        return out
    for line in text.splitlines():
        s = line.strip()
        if s.startswith("## "):
            in_section = s.lower() == "## used by"
            continue
        if in_section and s.startswith("- "):
            ref = s[2:].strip().rstrip("/")
            if ref.startswith("agents/"):
                out.append(ref)
    return out


def _manifest_specs(path):
    """Tool-spec basenames referenced in an agent's tools.md (../tools/X.tool.md)."""
    out = []
    text = _read_text(path, err)  # unreadable -> see _tool_used_by
    if text is None:
        return out
    marker, end = "../tools/", ".tool.md"
    i = 0
    while True:
        j = text.find(marker, i)
        if j < 0:
            break
        k = text.find(end, j)
        if k < 0:
            break
        out.append(text[j + len(marker) : k])
        i = k + 1
    return out


def check_G():
    """Enforce the bidirectional tool<->agent binding (CONVENTIONS §10)."""
    agents_dir = os.path.join(ROOT, "agents")
    tools_dir = os.path.join(agents_dir, "tools")
    if not os.path.isdir(agents_dir):
        return
    existing = set()
    if os.path.isdir(tools_dir):
        for f in os.listdir(tools_dir):
            if f.endswith(".tool.md"):
                existing.add(f[: -len(".tool.md")])
    spec_to_agents = {}
    for s in existing:
        spec_to_agents[s] = set(_tool_used_by(os.path.join(tools_dir, s + ".tool.md")))
    agent_to_specs = {}
    for name in sorted(_entries(agents_dir)):
        man = os.path.join(agents_dir, name, "tools.md")
        if name == "tools" or not os.path.isfile(man):
            continue
        agent_to_specs["agents/" + name] = set(_manifest_specs(man))
    for agent, specs in agent_to_specs.items():
        for s in specs:
            if s not in existing:
                err(
                    "%s/tools.md: references unknown tool spec "
                    "'../tools/%s.tool.md'" % (agent, s)
                )
            elif agent not in spec_to_agents.get(s, set()):
                err(
                    "%s/tools.md: uses '%s' but agents/tools/%s.tool.md "
                    "'## Used by' omits %s" % (agent, s, s, agent)
                )
    for s in sorted(spec_to_agents):
        for agent in spec_to_agents[s]:
            if s not in agent_to_specs.get(agent, set()):
                err(
                    "agents/tools/%s.tool.md: '## Used by' names %s but its "
                    "tools.md omits '%s'" % (s, agent, s)
                )


def _requires_python():
    """Return pyproject.toml's requires-python value, or None if absent."""
    text = _read_text(os.path.join(ROOT, "pyproject.toml"), err)
    if text is None:
        return None
    m = re.search(r'requires-python\s*=\s*(["\'])([^"\']+)\1', text)
    return m.group(2).strip() if m else None


def _subdirs(relpath):
    """Immediate sub-directory names under ROOT/relpath, minus IGNORE_DIRS and
    the directories the checkout leaves out (a declared tree can sit here)."""
    base = os.path.join(ROOT, relpath)
    if not os.path.isdir(base):
        return []
    return [
        name
        for name in sorted(_entries(base))
        if name not in IGNORE_DIRS and os.path.isdir(os.path.join(base, name))
    ]


def _expect(val, typ, label, default):
    """Return val if it is `typ` (None becomes default); else record an error.

    A malformed manifest gets a clean error, never a traceback or a silent
    pass (e.g. an 'available' written as an object instead of a list).
    """
    if val is None:
        return default
    if not isinstance(val, typ):
        want = "a list" if typ is list else "an object" if typ is dict else typ.__name__
        err("config/project.json: %s must be %s" % (label, want))
        return default
    return val


def composition_root(app, root):
    """config/project.json `layers.app` -> (problems, import_root).

    `app` is the declared value (not None: null means "no composition root" and
    is the caller's to handle). It must be an object with a string `path` --
    a package carrying `__main__.py`, or a `.py` file -- and a string `module`
    that is the dotted form of that path's trailing components; the leading
    components are the import root a runner puts on sys.path. Each problem
    names its key. scripts/run_app.py runs what this accepts, so the gate and
    the runner cannot disagree about what is runnable.
    """
    if not isinstance(app, dict):
        return (
            ['layers.app must be an object {"path", "module"} or null'],
            None,
        )
    problems = []
    path = app.get("path")
    module = app.get("module")
    if not isinstance(path, str) or not path.strip("/"):
        problems.append("layers.app.path must be a non-empty string")
    if not isinstance(module, str) or not module:
        problems.append("layers.app.module must be a non-empty dotted module name")
    if problems:
        return problems, None
    parts = [p for p in path.split("/") if p]
    full = os.path.join(root, *parts)
    if os.path.isdir(full):
        if not os.path.isfile(os.path.join(full, "__main__.py")):
            return (
                [
                    "layers.app.path '%s' is a package without __main__.py -- "
                    "nothing runs it as a program" % _shown(path)
                ],
                None,
            )
    elif os.path.isfile(full) and parts[-1].endswith(".py"):
        parts[-1] = parts[-1][: -len(".py")]
    else:
        return (
            [
                "layers.app.path '%s' does not exist as a package or a .py file "
                "-- a project with no composition root sets layers.app to null, "
                "with the two make_targets declarations CONVENTIONS.md section 15 "
                "names under layers.app" % _shown(path)
            ],
            None,
        )
    dotted = module.split(".")
    if len(dotted) > len(parts) or parts[len(parts) - len(dotted) :] != dotted:
        return (
            [
                "layers.app.module '%s' is not the dotted form of the end of "
                "layers.app.path '%s'" % (_shown(module), _shown(path))
            ],
            None,
        )
    return [], os.path.join(root, *parts[: len(parts) - len(dotted)])


def check_H():
    """Project facts in config/project.json agree with the tree.

    Declared facts are enforced (errors); a stack or transport present on
    disk but absent from the manifest is a WARN (an undeclared leftover).
    An absent manifest is an error: copier never prunes it, so a tree without
    it is one whose every declared fact goes unjudged.
    Frontend confinement judges the path when this check runs; a link swapped
    later is not caught.
    A declared tests.cache_dir must be checkout-relative and confined, with no
    empty, . or .. parts; structural walks exclude that cache without git.
    The changed-tests runner checks git's tracked and ignored state before writing.
    Stdlib JSON, so it runs under the old pre-commit interpreter (no tomllib).
    See CONVENTIONS section 15.
    """
    manifest = _read_json_config(os.path.join("config", "project.json"))
    if manifest is _REFUSED:
        return  # _read_json_config already reported it
    if manifest is _NO_DATA:
        err(
            "config/project.json: not found, so no project fact is judged -- "
            "restore it (`git checkout -- config/project.json`, or `copier "
            "update` in a generated project)"
        )
        return
    layers = _expect(manifest.get("layers"), dict, "layers", {})

    # A render has no repository yet; git write authorization belongs to the
    # changed-tests runner, while the gate judges only the declared path shape.
    if isinstance(manifest.get("tests"), dict) and "cache_dir" in manifest["tests"]:
        try:
            changed_cache.cache_shape(ROOT, manifest)
        except (config_loader.ConfigError, ValueError) as exc:
            err(
                "config/project.json: tests.cache_dir refused (%s) -- choose a confined checkout-relative directory"
                % _shown(str(exc))
            )
    # What every walk leaves out is one function's answer; a refused entry is
    # left out of nothing, so the tree it names is judged until the entry is
    # fixed or removed.
    for entry, why in changed_cache.left_out_trees(ROOT, manifest).refused:
        err(
            "config/project.json: structure.excluded_trees entry %s refused (%s) -- "
            "name a checkout-relative directory git ignores and tracks nothing "
            "under, with a reason, or remove the entry" % (_quoted(entry), _shown(why))
        )

    backend = _expect(layers.get("backend"), dict, "layers.backend", {})
    bpath = backend.get("path")
    if (
        isinstance(bpath, str)
        and bpath
        and not os.path.isdir(os.path.join(ROOT, bpath))
    ):
        err(
            "config/project.json: layers.backend.path '%s' does not exist"
            % _shown(bpath)
        )
    bpy = backend.get("python")
    if isinstance(bpy, str) and bpy:
        have = _requires_python()
        if have is not None and have != bpy:
            err(
                "config/project.json: layers.backend.python '%s' != pyproject "
                "requires-python '%s'" % (_shown(bpy), have)
            )

    # Absent stays silent: a project generated before the key gets it through
    # `copier update`. Null declares that the project has no composition root.
    if layers.get("app") is not None:
        for problem in composition_root(layers["app"], ROOT)[0]:
            err("config/project.json: " + problem)

    frontend = _expect(layers.get("frontend"), dict, "layers.frontend", {})
    froot = frontend.get("root")
    if isinstance(froot, str) and froot:
        try:
            git_tree.confined_path(ROOT, froot)
        except git_tree.PathEscape as exc:
            err(
                "config/project.json: layers.frontend.root '%s' is not confined "
                "to the project (%s) -- choose a root inside the project"
                % (_shown(froot), _shown(str(exc)))
            )
            froot = None
    if isinstance(froot, str) and froot:
        available = _expect(
            frontend.get("available"), list, "layers.frontend.available", []
        )
        stack = frontend.get("stack")
        if (
            isinstance(stack, str)
            and stack
            and not os.path.isdir(os.path.join(ROOT, froot, stack))
        ):
            err(
                "config/project.json: layers.frontend.stack '%s' has no dir "
                "under %s/" % (_shown(stack), _shown(froot))
            )
        for a in available:
            if isinstance(a, str) and not os.path.isdir(os.path.join(ROOT, froot, a)):
                warn(
                    "config/project.json: declared frontend stack '%s' is "
                    "missing (%s/%s)" % (_shown(a), _shown(froot), _shown(a))
                )
        for d in _subdirs(froot):
            if d not in available:
                warn(
                    "%s/%s: present but not in config/project.json "
                    "layers.frontend.available (undeclared stack)" % (_shown(froot), d)
                )

    transports = _expect(manifest.get("transports"), dict, "transports", {})
    enabled = _expect(transports.get("enabled"), list, "transports.enabled", [])
    avail = _expect(transports.get("available"), dict, "transports.available", {})
    for t in enabled:
        if not isinstance(t, str) or t not in avail:
            err(
                "config/project.json: transports.enabled '%s' not in "
                "transports.available" % _shown(t)
            )
        elif isinstance(avail[t], str) and not os.path.isdir(
            os.path.join(ROOT, avail[t])
        ):
            err(
                "config/project.json: enabled transport '%s' -> '%s' does not "
                "exist" % (_shown(t), _shown(avail[t]))
            )
    declared = {v for v in avail.values() if isinstance(v, str)}
    for d in _subdirs("api"):
        if os.path.join("api", d) not in declared:
            warn(
                "api/%s: present but not in config/project.json "
                "transports.available (undeclared transport)" % d
            )

    # Agent runtimes (optional block): the default must be an available engine
    # and each engine's dir must exist (CONVENTIONS section 16).
    runtimes = manifest.get("runtimes")
    if runtimes is not None:
        runtimes = _expect(runtimes, dict, "runtimes", {})
        r_avail = _expect(runtimes.get("available"), dict, "runtimes.available", {})
        r_default = runtimes.get("default")
        if r_default is not None and (
            not isinstance(r_default, str) or r_default not in r_avail
        ):
            err(
                "config/project.json: runtimes.default '%s' not in "
                "runtimes.available" % _shown(r_default)
            )
        for nm in sorted(r_avail):
            d = r_avail[nm]
            if isinstance(d, str) and not os.path.isdir(os.path.join(ROOT, d)):
                err(
                    "config/project.json: runtime '%s' -> '%s' does not exist"
                    % (_shown(nm), _shown(d))
                )

    # Model adapters (optional block): the default must be an available adapter
    # and each adapter's dir must exist. models/registry.py is the code source of
    # truth; this manifest is the project's curated list, surfaced by the showcase.
    models = manifest.get("models")
    if models is not None:
        models = _expect(models, dict, "models", {})
        m_avail = _expect(models.get("available"), dict, "models.available", {})
        m_default = models.get("default")
        if m_default is not None and (
            not isinstance(m_default, str) or m_default not in m_avail
        ):
            err(
                "config/project.json: models.default '%s' not in "
                "models.available" % _shown(m_default)
            )
        for nm in sorted(m_avail):
            d = m_avail[nm]
            if isinstance(d, str) and not os.path.isdir(os.path.join(ROOT, d)):
                err(
                    "config/project.json: model '%s' -> '%s' does not exist"
                    % (_shown(nm), _shown(d))
                )

    # Practice profiles (optional block): domain profiles are DEFINED in
    # config/practices.json and ENABLED here (CONVENTIONS section 15). A
    # non-boolean flag is a provable error; an enabled flag that names no
    # defined profile is inert (activates nothing) -> WARN, not err.
    practices_blk = manifest.get("practices")
    if practices_blk is not None:
        practices_blk = _expect(practices_blk, dict, "practices", {})
        profiles = practices_blk.get("profiles")
        if profiles is not None:
            profiles = _expect(profiles, dict, "practices.profiles", {})
            errs, warns_ = _profile_flag_findings(profiles, _defined_profile_names())
            for m in errs:
                err(m)
            for m in warns_:
                warn(m)


def _defined_profile_names():
    """The set of domain-profile names DEFINED in config/practices.json, or None
    when it cannot be authoritatively determined (file absent or not a dict,
    'profiles' missing or not a dict, or only '_'-prefixed keys). Returning None
    suppresses the enabled-but-undefined WARN, so a registry-side SHAPE typo never
    breaks a consuming repo's build (mirrors _stdlib_exc_modules' safe degrade).
    A present-but-unreadable registry is NOT such a typo — _read_json_config
    reports it — because it silently disables check_K/L/M as well as this WARN."""
    data = _read_json_config(os.path.join("config", "practices.json"))
    if not isinstance(data, dict):
        return None
    profs = data.get("profiles")
    if not isinstance(profs, dict):
        return None
    names = {k for k in profs if not str(k).startswith("_")}
    return names or None


def _profile_flag_findings(profiles, defined):
    """(errors, warnings) for a practices.profiles dict. A non-boolean value is a
    provable error; an enabled (True) flag whose name is not in `defined` (when
    known) is inert and only warns. `defined` is a name set or None (unknown)."""
    errs, warns_ = [], []
    for name in sorted(profiles):
        if str(name).startswith("_"):
            continue
        val = profiles[name]
        if not isinstance(val, bool):
            errs.append(
                "config/project.json: practices.profiles.%s must be true "
                "or false (a boolean), not %s" % (_shown(name), type(val).__name__)
            )
            continue
        if val is True and defined is not None and name not in defined:
            warns_.append(
                "config/project.json: practices.profiles.%s is enabled "
                "but names no profile defined in config/practices.json "
                "profiles %s; it will activate nothing"
                % (_shown(name), _listed(sorted(defined)))
            )
    return errs, warns_


def check_I():
    """ERROR when CLAUDE.md is not a symlink to its sibling AGENT.md.

    CONVENTIONS section 5: AGENT.md is the canonical, vendor-neutral agent-rules
    file; CLAUDE.md is a symlink to it so every agent tool reads one source. A
    regular-file CLAUDE.md is a copy that drifts silently -- require the link.
    Also flag an AGENT.md with no CLAUDE.md sibling (rules an agent can't find).
    """
    for dirpath, _, filenames in walk(ROOT):
        has_agent = "AGENT.md" in filenames
        if "CLAUDE.md" in filenames:
            claude = os.path.join(dirpath, "CLAUDE.md")
            if not os.path.islink(claude):
                err(
                    "%s: must be a symlink to the sibling AGENT.md, not a "
                    "regular file (CONVENTIONS section 5)" % rel(claude)
                )
            elif os.readlink(claude) != "AGENT.md":
                err(
                    "%s: symlink target '%s' must be exactly 'AGENT.md' "
                    "(a relative sibling link)" % (rel(claude), os.readlink(claude))
                )
            elif not os.path.isfile(os.path.join(dirpath, "AGENT.md")):
                err("%s: symlink target AGENT.md does not exist" % rel(claude))
        elif has_agent:
            err(
                "%s/AGENT.md: has no sibling CLAUDE.md symlink "
                "(CONVENTIONS section 5)" % rel(dirpath)
            )


# --- check_J: no third-party exception leaks across a library boundary --------

# Library/doer code where wrapping a foreign exception matters. Transport
# adapters (api/, mcp/) and tests/ are excluded: speaking a framework's own
# exception dialect there (e.g. FastAPI's HTTPException) is correct, not a leak.
J_ROOTS = ["src", "models", "runtimes", "agents"]

_PRACTICE_OK_RE = re.compile(r"^#\s*practice-ok\b")

# Fallback set of stdlib modules whose exceptions may be raised unwrapped. The
# real list is DATA in config/practices.json (tokens.stdlib_exception_modules);
# this is only used when that file is absent, so the gate degrades gracefully.
_STDLIB_EXC_FALLBACK = [
    "json",
    "urllib",
    "http",
    "socket",
    "ssl",
    "subprocess",
    "asyncio",
    "sqlite3",
    "struct",
    "pickle",
    "xml",
    "configparser",
    "argparse",
    "queue",
    "threading",
    "multiprocessing",
    "concurrent",
    "decimal",
    "os",
    "io",
    "re",
    "hashlib",
    "csv",
    "zlib",
    "gzip",
    "tarfile",
    "zipfile",
]


def _practice_ok_lines(text):
    """Line numbers carrying a `# practice-ok` suppression pragma (tokenize, so a
    `#` inside a string literal is never mistaken for a comment)."""
    out = set()
    try:
        for tok in tokenize.generate_tokens(io.StringIO(text).readline):
            if tok.type == tokenize.COMMENT and _PRACTICE_OK_RE.match(
                tok.string.strip()
            ):
                out.add(tok.start[0])
    except (tokenize.TokenError, IndentationError, SyntaxError, ValueError):  # noqa: DROP001 -- every caller passes text ast.parse accepted, and such text tokenizes
        pass
    return out


def _local_top_names():
    """Top-level import names that resolve to a local package (repo-root dirs +
    src/ subdirs). A relative import is always local and never listed here."""
    tops = set()
    for name in _entries(ROOT):
        if os.path.isdir(os.path.join(ROOT, name)):
            tops.add(name)
    srcdir = os.path.join(ROOT, "src")
    if os.path.isdir(srcdir):
        for name in _entries(srcdir):
            if os.path.isdir(os.path.join(srcdir, name)):
                tops.add(name)
    return tops


def _stdlib_exc_modules():
    """Declared stdlib modules whose exceptions may be raised unwrapped
    (config/practices.json tokens.stdlib_exception_modules), else the fallback;
    None when the registry is refused, so no exception boundary is judged."""
    data = _read_json_config(os.path.join("config", "practices.json"))
    if data is _REFUSED:
        return None
    tokens = data.get("tokens") if isinstance(data, dict) else None
    if isinstance(tokens, dict):
        mods = tokens.get("stdlib_exception_modules")
        if isinstance(mods, list) and mods:
            return set(mods)
    return set(_STDLIB_EXC_FALLBACK)


def _import_top_map(tree):
    """bound name -> top-level module segment, for ABSOLUTE imports only
    (relative imports are local, so their bound names are omitted by design)."""
    out = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            top = node.module.split(".")[0]
            for a in node.names:
                out[a.asname or a.name] = top
        elif isinstance(node, ast.Import):
            for a in node.names:
                top = a.name.split(".")[0]
                out[a.asname or top] = top
    return out


def _raised_root_name(exc):
    """Leftmost Name id of a raised exception (Name or attribute chain), or None
    for a bare `raise` or a raised local-variable expression."""
    if exc is None:
        return None
    target = exc.func if isinstance(exc, ast.Call) else exc
    while isinstance(target, ast.Attribute):
        target = target.value
    if isinstance(target, ast.Name):
        return target.id
    return None


def _foreign_exception_raises(tree, local_tops, stdlib_mods, pragma):
    """(lineno, name) for every `raise X(...)` whose X is an exception TYPE
    imported from a foreign module (neither a local package nor a declared
    stdlib module). Builtins (never imported), bare re-raises, raised local
    variables, and pragma-suppressed lines are all excluded — so the rule keys
    on 'foreign import', not on a name suffix (CONVENTIONS §18)."""
    imports = _import_top_map(tree)
    out = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Raise):
            continue
        name = _raised_root_name(node.exc)
        if name is None or name not in imports:
            continue
        top = imports[name]
        if top in local_tops or top in stdlib_mods:
            continue
        line = getattr(node, "lineno", 0)
        if line in pragma:
            continue
        out.append((line, name))
    return out


def check_J():
    """No third-party exception leaks across a library boundary (coding-practices
    gate; owned-exception-boundary in config/practices.json). Raising a foreign
    exception TYPE forces callers to import that vendor to catch it; wrap it in an
    owned error. Judgment-call smells (DI, isinstance chains) are advisory in
    check_practices.py; this GATE fires only on the provable case."""
    local_tops = _local_top_names()
    stdlib_mods = _stdlib_exc_modules()
    if stdlib_mods is None:
        return
    for croot in J_ROOTS:
        base = os.path.join(ROOT, croot)
        if not os.path.isdir(base):
            continue
        for dirpath, _, filenames in walk(base):
            for f in filenames:
                if not f.endswith(".py"):
                    continue
                full = os.path.join(dirpath, f)
                parsed = _parse_python(full)
                if parsed is None:
                    continue
                text, tree = parsed
                pragma = _practice_ok_lines(text)
                for line, name in _foreign_exception_raises(
                    tree, local_tops, stdlib_mods, pragma
                ):
                    err(
                        "%s:%d: raises third-party exception '%s' across a package "
                        "boundary - wrap it in an owned error "
                        "(or add `# practice-ok: <reason>`)" % (rel(full), line, name)
                    )


# --- shared registry readers (config/practices.json, config/project.json) -----


def _load_practices():
    """config/practices.json as a dict, {} if absent, None if refused.
    A refused registry is reported once; dependent checks cannot judge it.
    Read BY PATH, never imported (it is DATA — CONVENTIONS section 18)."""
    data = _read_json_config(os.path.join("config", "practices.json"))
    if data is _REFUSED:
        return None
    return data if isinstance(data, dict) else {}


def _profiles_on():
    """Domain profiles enabled in config/project.json practices.profiles. Mirrors
    check_practices.profiles_on() exactly (value is True, '_'-keys stripped).
    An unreadable manifest is reported by _read_json_config, never swallowed:
    it would otherwise silently return check_L before it does any work."""
    proj = _read_json_config(os.path.join("config", "project.json"))
    if proj is _REFUSED:
        return None
    practices = proj.get("practices") if isinstance(proj, dict) else None
    prof = practices.get("profiles") if isinstance(practices, dict) else None
    if not isinstance(prof, dict):
        return set()
    return {k for k in prof if prof[k] is True and not str(k).startswith("_")}


def _practice_tokens(
    practices: Optional[Dict[str, Any]],
) -> Optional[Dict[str, Any]]:
    """The declared token object, {} if absent, None if its file was refused.
    A non-object raises a named refusal before any consumer reads a token."""
    if practices is None:
        return None
    if "tokens" not in practices:
        return {}
    tokens = practices["tokens"]
    if not isinstance(tokens, dict):
        raise config_loader.WrongValue(
            config_loader.PRACTICES_FILE,
            [
                "config/practices.json: tokens is not an object; "
                "correct tokens to an object holding the declared practice tokens"
            ],
        )
    return tokens


# --- check_K: frozen-config gate ----------------------------------------------
#
# A class carrying the DECLARED marker (tokens.config_marker) must be provably
# immutable. Unlike check_J (which fires only on a proven leak, so recognizer
# gaps are safe misses), check_K is INVERTED: a marked class the recognizer
# cannot prove immutable is an ERROR. So recognition is broad and alias-resolving,
# and any residual gap (a frozen base class, a functional namedtuple()) is a
# documented WAIVER case (`# practice-ok: <reason>`), never a silent false error.


def _class_kw_line(node, lines):
    """The 1-based source line of the `class` keyword. On 3.8+ ClassDef.lineno is
    already the `class` line; on 3.6 it is the first DECORATOR line. A decorator
    call may span several physical lines (Black/ruff wrap long `@dataclass(...)`),
    so max(decorator lineno)+1 is NOT reliable — it can land inside the call. Scan
    the source forward from node.lineno for the first line whose text starts with
    `class` instead; decorators immediately precede their class, so the first such
    line is this class's keyword line on every interpreter."""
    start = getattr(node, "lineno", 0)
    n = len(lines)
    i = start
    while i <= n:
        if 1 <= i <= n:
            s = lines[i - 1].lstrip()
            if s.startswith(("class ", "class\t")):
                return i
        i += 1
    return start


def _exact_marker_lines(text, marker):
    """{lineno: column} for every comment whose body EQUALS `marker` exactly (not
    a substring — so `# NOTE: not practice: frozen-config` never marks a class).
    The column lets the caller reject a marker indented inside an earlier body."""
    out = {}
    try:
        for tok in tokenize.generate_tokens(io.StringIO(text).readline):
            if (
                tok.type == tokenize.COMMENT
                and tok.string.lstrip("#").strip() == marker
            ):
                out[tok.start[0]] = tok.start[1]
    except (tokenize.TokenError, IndentationError, SyntaxError, ValueError):  # noqa: DROP001 -- every caller passes text ast.parse accepted, and such text tokenizes
        pass
    return out


def _class_is_marked(node, marker_cols, lines):
    """True when a marker sits on this class's own header lines (decorators or the
    `class` line, any column), or on the line DIRECTLY above it at the SAME indent
    as the `class` keyword. The same-indent rule is what stops a marker written as
    an indented note inside an earlier class body from bleeding onto the class
    below it (its column would be deeper than this class's col_offset)."""
    kw = _class_kw_line(node, lines)
    decs = [getattr(d, "lineno", kw) for d in getattr(node, "decorator_list", [])]
    top = min([kw] + decs)  # first physical line of the header
    for ln in marker_cols:
        if top <= ln <= kw:
            return True
    above = top - 1
    return marker_cols.get(above) == getattr(node, "col_offset", 0)


def _binding_map(tree):
    """bound-name -> (module_top, original_attr) for absolute imports, so an alias
    like `from dataclasses import dataclass as dc` resolves to ('dataclasses',
    'dataclass'). Relative imports are local and intentionally omitted."""
    out = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.level == 0 and node.module:
            top = node.module.split(".")[0]
            for a in node.names:
                out[a.asname or a.name] = (top, a.name)
        elif isinstance(node, ast.Import):
            for a in node.names:
                top = a.name.split(".")[0]
                out[a.asname or top] = (top, a.name.split(".")[-1])
    return out


def _dotted_tail(node):
    """Last attribute/name segment of a decorator or base expression
    (attrs.frozen -> 'frozen', a bare Name -> its id)."""
    tgt = node.func if isinstance(node, ast.Call) else node
    if isinstance(tgt, ast.Attribute):
        return tgt.attr
    if isinstance(tgt, ast.Name):
        return tgt.id
    return None


def _resolves_to(name, binding, want_module, want_attrs):
    b = binding.get(name)
    if b is None:
        return False
    top, orig = b
    return top == want_module and orig in want_attrs


def _kw_true(node):
    """3.6-safe `is True` test: 3.8+ ast.Constant(value=True), 3.6 NameConstant."""
    cn = node.__class__.__name__
    if cn in ("Constant", "NameConstant"):
        return getattr(node, "value", None) is True
    return False


def _is_frozen_dataclass(node, binding):
    for dec in getattr(node, "decorator_list", []):
        base = dec.func if isinstance(dec, ast.Call) else dec
        tail = _dotted_tail(dec)
        is_dc = False
        if isinstance(base, ast.Name):
            is_dc = (tail == "dataclass") or _resolves_to(
                base.id, binding, "dataclasses", ("dataclass",)
            )
        elif isinstance(base, ast.Attribute):
            is_dc = tail == "dataclass"
        if is_dc and isinstance(dec, ast.Call):
            for kw in dec.keywords:
                if kw.arg == "frozen" and _kw_true(kw.value):
                    return True
    return False


def _is_namedtuple(node, binding):
    for b in getattr(node, "bases", []):
        tail = _dotted_tail(b)
        if isinstance(b, ast.Name):
            if tail == "NamedTuple" or _resolves_to(
                b.id, binding, "typing", ("NamedTuple",)
            ):
                return True
        elif isinstance(b, ast.Attribute) and tail == "NamedTuple":
            return True
    return False


def _is_attrs_frozen(node, binding):
    """@attr.frozen / @attrs.frozen / @frozen (always immutable), or
    @attr.s(frozen=True) / @define(frozen=True) (immutable only with frozen=True)."""
    for dec in getattr(node, "decorator_list", []):
        tail = _dotted_tail(dec)
        if tail == "frozen":
            return True
        if tail in ("s", "attrs", "define") and isinstance(dec, ast.Call):
            for kw in dec.keywords:
                if kw.arg == "frozen" and _kw_true(kw.value):
                    return True
    return False


def _is_immutable_config(node, binding):
    return (
        _is_frozen_dataclass(node, binding)
        or _is_namedtuple(node, binding)
        or _is_attrs_frozen(node, binding)
    )


def _span_pragma(lo, hi, pragma):
    return any(lo <= ln <= hi for ln in pragma)


def _frozen_config_violations(tree, text, marker, pragma):
    """(class_kw_line, class_name) for every class DECLARED frozen-config by the
    exact marker that is not provably immutable and not waived. Pure: no I/O."""
    marker_cols = _exact_marker_lines(text, marker)
    if not marker_cols:
        return []
    lines = text.split("\n")
    binding = _binding_map(tree)
    out = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.ClassDef):
            continue
        if not _class_is_marked(node, marker_cols, lines):
            continue
        kw = _class_kw_line(node, lines)
        decs = [getattr(d, "lineno", kw) for d in getattr(node, "decorator_list", [])]
        if _span_pragma(min([kw] + decs), kw, pragma):
            continue
        if _is_immutable_config(node, binding):
            continue
        out.append((kw, node.name))
    return out


def check_K():
    """Frozen-config gate: a class carrying `# <config_marker>` must be provably
    immutable (frozen dataclass / NamedTuple / attrs-frozen). Keyed on the
    author-written marker (declared intent), never a *Config name suffix (§18).
    A construct the recognizer can't prove (a frozen base class, a functional
    namedtuple) is waived with `# practice-ok: <reason>`."""
    tokens = _practice_tokens(_load_practices())
    if tokens is None:
        return
    marker = tokens.get("config_marker")
    if not isinstance(marker, str) or not marker:
        return  # no declared marker -> nothing to gate
    for croot in J_ROOTS:
        base = os.path.join(ROOT, croot)
        if not os.path.isdir(base):
            continue
        for dirpath, _, filenames in walk(base):
            for f in filenames:
                if not f.endswith(".py"):
                    continue
                full = os.path.join(dirpath, f)
                parsed = _parse_python(full)
                if parsed is None:
                    continue
                text, tree = parsed
                pragma = _practice_ok_lines(text)
                for line, name in _frozen_config_violations(tree, text, marker, pragma):
                    err(
                        "%s:%d: class '%s' declares `# %s` but is not provably "
                        "immutable - use a frozen dataclass / NamedTuple / attrs "
                        "frozen, or add `# practice-ok: <reason>`"
                        % (rel(full), line, name, _shown(marker))
                    )


# --- check_L: naked-tensor domain gate (WARN, cuda profile only) --------------

# A shape comment: a bracket pair holding >= 2 comma-separated dim atoms
# (identifiers / ints / '*' / '...' / dotted names). A single-atom paren like
# `(deprecated)` or `TODO(x)` is NOT a shape, so it can never silently waive.
_SHAPE_COMMENT_RE = re.compile(
    r"[\(\[]\s*[\w.*]+(?:\s*,\s*(?:[\w.*]+|\.\.\.))+\s*[\)\]]"
)

_STR_T = getattr(ast, "Str", ())


def _shape_comment_lines(text):
    """Line numbers carrying a shape comment (via tokenize, so a shape-looking
    substring inside a string literal never waives)."""
    out = set()
    try:
        for tok in tokenize.generate_tokens(io.StringIO(text).readline):
            if tok.type == tokenize.COMMENT and _SHAPE_COMMENT_RE.search(tok.string):
                out.add(tok.start[0])
    except (tokenize.TokenError, IndentationError, SyntaxError, ValueError):  # noqa: DROP001 -- every caller passes text ast.parse accepted, and such text tokenizes
        pass
    return out


def _func_header_span(fn):
    """(first_header_line, last_header_line) for a function: from its first
    decorator/def line down to the line before its first body statement, so a
    shape/waiver comment anywhere in a multi-line signature is honoured."""
    start = getattr(fn, "lineno", 0)
    decs = [getattr(d, "lineno", start) for d in getattr(fn, "decorator_list", [])]
    lo = min([start] + decs)
    body = getattr(fn, "body", [])
    hi = (getattr(body[0], "lineno", start) - 1) if body else start
    if hi < start:
        hi = start
    return (lo, hi)


def _annotation_base_name(ann, base_types):
    """The bare tensor type name of an annotation that is EXACTLY a member of
    base_types (a plain Name or a string annotation), else None. Exact membership,
    never a suffix/substring match."""
    if isinstance(ann, ast.Name) and ann.id in base_types:
        return ann.id
    if _STR_T and isinstance(ann, _STR_T):  # 3.6 string annotation: x: "Tensor"
        v = getattr(ann, "s", None)
        if isinstance(v, str) and v in base_types:
            return v
    if ann.__class__.__name__ == "Constant":  # 3.8+ string annotation
        v = getattr(ann, "value", None)
        if isinstance(v, str) and v in base_types:
            return v
    return None


def _naked_tensor_params(tree, text, base_types):
    """(lineno, param_name, type_name) for every parameter annotated with a bare
    tensor type and not covered by a shape comment or `# practice-ok` anywhere in
    its function's header span. Per-arg (so both of `a: Tensor, b: Tensor` show).
    Pure: no I/O."""
    if not base_types:
        return []
    shape_lines = _shape_comment_lines(text)
    pragma = _practice_ok_lines(text)
    out = []
    for fn in ast.walk(tree):
        if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
            continue
        lo, hi = _func_header_span(fn)
        lo -= 1  # also honour a leading comment line
        waived = any(lo <= ln <= hi for ln in shape_lines) or any(
            lo <= ln <= hi for ln in pragma
        )
        if waived:
            continue
        a = fn.args
        allargs = (
            list(getattr(a, "posonlyargs", [])) + list(a.args) + list(a.kwonlyargs)
        )
        for arg in allargs:
            ann = getattr(arg, "annotation", None)
            if ann is None:
                continue
            name = _annotation_base_name(ann, base_types)
            if name is not None:
                out.append(
                    (getattr(arg, "lineno", getattr(fn, "lineno", 0)), arg.arg, name)
                )
    return out


def check_L():
    """Naked-tensor domain gate (WARN): only when the cuda profile is enabled, a
    parameter annotated with a bare tensor base type (tokens.tensor_base_types)
    and no shape comment WARNs. Never errs: a token like `Array` may name a local
    non-tensor class, so this is an advisory heuristic, off by default.
    Malformed configured tokens raise a refusal before source is judged."""
    profiles = _profiles_on()
    if profiles is None or "cuda" not in profiles:
        return
    tokens = _practice_tokens(_load_practices())
    if tokens is None:
        return
    bt = tokens.get("tensor_base_types")
    if isinstance(bt, list) and not all(isinstance(member, str) for member in bt):
        raise config_loader.WrongValue(
            config_loader.PRACTICES_FILE,
            [
                "config/practices.json: tokens.tensor_base_types has a non-string "
                "member; correct tokens.tensor_base_types to a list of strings"
            ],
        )
    base_types = set(bt) if isinstance(bt, list) and bt else set()
    if not base_types:  # no declared tokens -> silence (no fallback)
        return
    for croot in J_ROOTS:
        base = os.path.join(ROOT, croot)
        if not os.path.isdir(base):
            continue
        for dirpath, _, filenames in walk(base):
            for f in filenames:
                if not f.endswith(".py"):
                    continue
                full = os.path.join(dirpath, f)
                parsed = _parse_python(full)
                if parsed is None:
                    continue
                text, tree = parsed
                for line, arg, name in _naked_tensor_params(tree, text, base_types):
                    warn(
                        "%s:%d: parameter '%s' is a naked %s (bare tensor type, "
                        "no shape); annotate a shape (jaxtyping/alias) or add "
                        "`# practice-ok: <reason>` [cuda profile; advisory]"
                        % (rel(full), line, arg, name)
                    )


# --- check_M: ruleset parity (config/practices.json <-> pyproject.toml) --------
#
# Prove pyproject.toml cannot silently LOOSEN the policy declared as DATA in
# practices.json rulesets: every declared ruff extend_select family must be
# selected, every declared mypy flag must be enforced (= true), and no 'deferred'
# family may be silently selected. Stdlib only, no tomllib (runs on 3.6), so it
# ships a small quote/comment/multi-line-aware TOML scanner rather than parsing.

_FLAG_RE = re.compile(r"^(true|false)\b")

# Triple-quote delimiters used by the check_M TOML scan below. _TRI3 (three
# single-quote chars) is BUILT rather than written as a literal so this file never
# itself contains a triple-single-quote sequence.
_TRI_D = '"""'
_TRI3 = "'" * 3


def _toml_scan(text):
    """Per line: (comment_col, instr, bdelta). comment_col[ln] is the column where
    the line's real comment starts (or None); instr[ln] is True when the whole line
    lies inside a multi-line string; bdelta[ln] is the net '['-minus-']' count that
    lies OUTSIDE any string or comment — so a bracket inside a string value (e.g.
    `description = "wip [beta"`) never unbalances a multi-line-array accumulation.
    A single state machine tracks basic/literal and triple-quoted strings across
    lines, so a '#' inside a string is never a comment and a quote inside a comment
    never opens a string."""
    lines = text.split("\n")
    comment_col, instr, bdelta = {}, {}, {}
    st = None
    for i in range(len(lines)):
        ln = i + 1
        line = lines[i]
        instr[ln] = st in (_TRI_D, _TRI3)
        j, ccol, n, bd = 0, None, len(line), 0
        while j < n:
            c = line[j]
            three = line[j : j + 3]
            if st in (_TRI_D, _TRI3):
                if three == st:
                    st = None
                    j += 3
                    continue
                j += 1
                continue
            if st == '"':
                if c == "\\":
                    j += 2
                    continue
                if c == '"':
                    st = None
                j += 1
                continue
            if st == "'":
                if c == "'":
                    st = None
                j += 1
                continue
            if three in (_TRI_D, _TRI3):
                st = three
                j += 3
                continue
            if c in ('"', "'"):
                st = c
                j += 1
                continue
            if c == "#":
                ccol = j
                break
            if c == "[":
                bd += 1
            elif c == "]":
                bd -= 1
            j += 1
        comment_col[ln] = ccol
        bdelta[ln] = bd
    return comment_col, instr, bdelta


def _toml_practice_ok_lines(text):
    """Line numbers carrying a `# practice-ok` comment (dedicated TOML scanner —
    the Python tokenizer bails on TOML; an in-string pragma never waives)."""
    comment_col, instr, _ = _toml_scan(text)
    lines = text.split("\n")
    out = set()
    for ln in comment_col:
        if instr.get(ln) or comment_col[ln] is None:
            continue
        body = lines[ln - 1][comment_col[ln] :].lstrip("#").strip()
        if body.startswith("practice-ok"):
            out.add(ln)
    return out


def _toml_targets(text):
    """{fully-qualified dotted key: [(start_lineno, rhs_text, span_lines)]}. The
    current table header is prepended to each key, so `[tool.ruff.lint]` + bare
    `extend-select` and root `tool.ruff.lint.extend-select` normalise to the same
    key. A bracketed array value that spans lines is accumulated whole (comments
    stripped), so a multi-line `extend-select = [ ... ]` is one rhs_text. Array
    depth is counted OUTSIDE strings (via bdelta), so a '[' inside a string value
    cannot runaway-swallow the rest of the file."""
    comment_col, instr, bdelta = _toml_scan(text)
    lines = text.split("\n")
    cur_table = ""
    assigns = {}
    n = len(lines)
    i = 0
    while i < n:
        ln = i + 1
        if instr.get(ln):
            i += 1
            continue
        raw = lines[i]
        col = comment_col.get(ln)
        if col is not None:
            raw = raw[:col]
        s = raw.strip()
        if not s:
            i += 1
            continue
        if s.startswith("[") and s.endswith("]") and "=" not in s:
            cur_table = (
                s[1:-1].strip().strip("[]").strip()
            )  # [[x]] array-of-tables -> x
            i += 1
            continue
        if "=" not in s:
            i += 1
            continue
        key, rhs = s.split("=", 1)
        key, rhs = key.strip(), rhs.strip()
        full = (cur_table + "." + key) if cur_table else key
        span = {ln}
        depth = bdelta.get(ln, 0)
        j = i
        while depth > 0 and j + 1 < n:
            j += 1
            ln2 = j + 1
            if instr.get(ln2):
                continue
            raw2 = lines[j]
            col2 = comment_col.get(ln2)
            if col2 is not None:
                raw2 = raw2[:col2]
            rhs += " " + raw2.strip()
            span.add(ln2)
            depth += bdelta.get(ln2, 0)
        assigns.setdefault(full, []).append((ln, rhs, span))
        i = j + 1
    return assigns


def _rhs_has_family(rhs_text, fam):
    """True if `fam` appears as a QUOTED whole token, so "I" never matches inside
    "SIM"."""
    return ('"%s"' % fam) in rhs_text or ("'%s'" % fam) in rhs_text


def _deferred_active(rhs_text, fam):
    """True if a DEFERRED family is effectively selected. ruff selects a rule via
    ANY prefix of its code (`RUF` or `RUF0` selects `RUF022`) and `ALL` selects
    everything, so check the family, each of its category-or-longer prefixes, and
    `ALL` — not just the exact token (else `extend-select = ["RUF"]` would smuggle
    a deferred `RUF022` past the gate)."""
    if _rhs_has_family(rhs_text, "ALL"):
        return True
    cat = ""
    for ch in fam:
        if ch.isalpha():
            cat += ch
        else:
            break
    for k in range(len(cat), len(fam) + 1):
        if _rhs_has_family(rhs_text, fam[:k]):
            return True
    return False


def _flag_state(entries):
    """'on' | 'off' | 'absent' for a mypy flag, last-writer-wins (so `flag = true`
    then `flag = false` reads as off — a real loosening)."""
    if not entries:
        return "absent"
    rhs = entries[-1][1].strip()
    m = _FLAG_RE.match(rhs)
    if not m:
        return "absent"
    return "on" if m.group(1) == "true" else "off"


def _line_waived(target_lines, pragma):
    """A finding anchored to specific lines is waived by a `# practice-ok` on any
    of those lines or the line directly above the first."""
    return any(ln in pragma or (ln - 1) in pragma for ln in target_lines)


def _span_lines(entries):
    out = set()
    for _, _, span in entries:
        out |= span
    return out


_QUOTED_RE = re.compile(r'"([^"]*)"' + r"|'([^']*)'")


def _quoted_tokens(rhs_text):
    """Every quoted string in a TOML rhs, in order: `["A", "B"]` -> ['A', 'B']."""
    out = []
    for dq, sq in _QUOTED_RE.findall(rhs_text or ""):
        out.append(dq or sq)
    return out


def _toml_unquote(key):
    """`"src/app/**"` -> `src/app/**`; a bare key is returned unchanged."""
    k = key.strip()
    if len(k) >= 2 and k[0] == k[-1] and k[0] in ('"', "'"):
        return k[1:-1]
    return k


def _toml_table_blocks(text, name):
    """One dict per `[[name]]` array-of-tables block: {key: (lineno, rhs, span)}.

    _toml_targets deliberately flattens these — it prepends the table header, so
    every `[[tool.mypy.overrides]]` block collapses onto the single dotted key
    `tool.mypy.overrides.<flag>` and the blocks alias onto one another (the last
    one wins). That is exactly why per-module mypy relaxations were invisible to
    check_M. Here the block boundaries are kept, so each is judged on its own.

    Single-line values only, which is all a per-module override block uses; a
    bracketed value is captured whole via the same bdelta accounting as
    _toml_targets so a multi-line `module = [...]` list still reads correctly.
    """
    comment_col, instr, bdelta = _toml_scan(text)
    lines = text.split("\n")
    header = "[[" + name + "]]"
    blocks = []
    cur = None
    n = len(lines)
    i = 0
    while i < n:
        ln = i + 1
        if instr.get(ln):
            i += 1
            continue
        raw = lines[i]
        col = comment_col.get(ln)
        if col is not None:
            raw = raw[:col]
        s = raw.strip()
        if not s:
            i += 1
            continue
        if s.startswith("["):
            # Any table header closes the current block; only ours opens one.
            cur = {} if s == header else None
            if cur is not None:
                blocks.append(cur)
            i += 1
            continue
        if cur is None or "=" not in s:
            i += 1
            continue
        key, rhs = s.split("=", 1)
        span = {ln}
        depth = bdelta.get(ln, 0)
        j = i
        while depth > 0 and j + 1 < n:
            j += 1
            ln2 = j + 1
            if instr.get(ln2):
                continue
            raw2 = lines[j]
            col2 = comment_col.get(ln2)
            if col2 is not None:
                raw2 = raw2[:col2]
            rhs += " " + raw2.strip()
            span.add(ln2)
            depth += bdelta.get(ln2, 0)
        cur[_toml_unquote(key)] = (ln, rhs.strip(), span)
        i = j + 1
    return blocks


def _ruleset_parity_findings(practices, text):
    """(errors, warnings) proving pyproject `text` doesn't loosen the declared
    policy in `practices`. Pure: no I/O, so it is unit-testable directly."""
    errs, warns_ = [], []
    rules = practices.get("rulesets")
    if not isinstance(rules, dict):
        return errs, warns_
    ruff = rules.get("ruff") if isinstance(rules.get("ruff"), dict) else {}
    mypy = rules.get("mypy") if isinstance(rules.get("mypy"), dict) else {}
    extend = ruff.get("extend_select")
    deferred = ruff.get("deferred")
    flags = mypy.get("flags")
    dkeys = []
    if isinstance(deferred, dict):
        dkeys = [k for k in deferred if not str(k).startswith("_")]
    elif isinstance(deferred, list):
        dkeys = [x for x in deferred if isinstance(x, str)]

    assigns = _toml_targets(text)
    pragma = _toml_practice_ok_lines(text)
    file_waived = bool(pragma)

    es = assigns.get("tool.ruff.lint.extend-select", [])
    es_text = " ".join(r for (_, r, _) in es)
    es_lines = _span_lines(es)

    if isinstance(extend, list) and extend:
        if not es:
            if not file_waived:
                errs.append(
                    "pyproject.toml: [tool.ruff.lint] extend-select is "
                    "absent; declared ruff policy is unenforced "
                    "(config/practices.json rulesets.ruff.extend_select). "
                    "Add it or `# practice-ok`."
                )
        else:
            # The two `errs.append` calls below are PERF401-suppressed. This is
            # check_M's own body, the gate proving pyproject cannot silently
            # loosen the declared policy. Each guard is a backslash-continued
            # multi-term `and`; folding it into an extend+genexp risks a
            # transcription slip that makes check_M UNDER-report — precisely the
            # failure it exists to prevent. A ~20-family loop has nothing to win.
            for fam in extend:
                if (
                    isinstance(fam, str)
                    and not _rhs_has_family(es_text, fam)
                    and not _line_waived(es_lines, pragma)
                ):
                    errs.append(  # noqa: PERF401 — check_M's body; see above
                        "pyproject.toml: ruff family '%s' declared in "
                        "practices.json is not in extend-select (silent "
                        "loosening)" % _shown(fam)
                    )
    for fam in dkeys:
        if es and _deferred_active(es_text, fam) and not _line_waived(es_lines, pragma):
            errs.append(  # noqa: PERF401 — check_M's body; see above
                "pyproject.toml: ruff family '%s' is DEFERRED in "
                "practices.json but selected in extend-select "
                "(directly or via a parent prefix / ALL)" % _shown(fam)
            )

    if isinstance(flags, list):
        for flag in flags:
            if not isinstance(flag, str):
                continue
            entries = assigns.get("tool.mypy." + flag, [])
            state = _flag_state(entries)
            if state == "off" and not _line_waived(_span_lines(entries), pragma):
                errs.append(
                    "pyproject.toml: mypy flag '%s' is set false (declared "
                    "enforced in practices.json) - a silent loosening" % _shown(flag)
                )
            elif state == "absent" and not file_waived:
                errs.append(
                    "pyproject.toml: mypy flag '%s' declared in "
                    "practices.json is not enforced (absent). Add "
                    "`%s = true` or `# practice-ok`." % (_shown(flag), _shown(flag))
                )

    errs.extend(_per_file_ignore_findings(ruff, assigns, pragma))
    errs.extend(_mypy_override_findings(mypy, flags, text, pragma))
    return errs, warns_


_PFI_PREFIX = "tool.ruff.lint.per-file-ignores."


def _declared_map(value):
    """A practices.json mapping with the `_comment` documentation keys dropped."""
    if not isinstance(value, dict):
        return None
    return {k: v for k, v in value.items() if not str(k).startswith("_")}


def _per_file_ignore_findings(ruff, assigns, pragma):
    """Every ruff per-file-ignore must be declared in practices.json.

    This closes the widest hole check_M had: `per_file_ignores` was declared as
    data and read by NOTHING (`grep -rn per_file_ignores scripts/` was empty), so
    a single `"**/*.py" = ["B904", "BLE001"]` line switched a family off across
    the whole corpus and the parity gate reported success. A carve-out is policy,
    so it lives in the same declaration as the rest of the policy; pyproject may
    only mirror it. Widening an EXISTING pattern's code list is the same
    loosening as inventing a pattern, so both are errors.
    """
    declared = _declared_map(ruff.get("per_file_ignores"))
    if declared is None:
        return []  # not declared at all -> nothing claimed, nothing proven
    out = []
    for full, entries in sorted(assigns.items()):
        if not full.startswith(_PFI_PREFIX):
            continue
        pattern = _toml_unquote(full[len(_PFI_PREFIX) :])
        for _, rhs, span in entries:
            if _line_waived(span, pragma):
                continue
            if pattern not in declared:
                out.append(
                    "pyproject.toml: per-file-ignore '%s' is not declared in "
                    "config/practices.json rulesets.ruff.per_file_ignores — an "
                    "undeclared carve-out silences the gate. Declare it or "
                    "`# practice-ok`." % pattern
                )
                continue
            allowed = set(declared[pattern] or [])
            extra = sorted(c for c in _quoted_tokens(rhs) if c not in allowed)
            if extra:
                out.append(
                    "pyproject.toml: per-file-ignore '%s' ignores %s, which "
                    "config/practices.json does not declare for it (declared: "
                    "%s)" % (_shown(pattern), extra, _listed(sorted(allowed)))
                )
    return out


# `ignore_errors` is not one of the declared `flags` but is stronger than any of
# them — it drops the module from type-checking entirely — so an override that
# turns it ON is judged with the same rule as one that turns a declared flag off.
_OVERRIDE_KILL_SWITCH = "ignore_errors"

# Declaring `strict` and then relaxing its COMPONENTS per module is the same
# loosening by another name: mypy's --strict is exactly this set, and a block that
# switches these off has un-stricted the module without ever writing
# `strict = false`. Named here because it is a fixed property of mypy, in the same
# spirit as KINDS/LAYERS above — a vocabulary, not a policy. Source: mypy's
# `--strict` flag list.
_MYPY_STRICT_COMPONENTS = (
    "disallow_untyped_defs",
    "disallow_incomplete_defs",
    "disallow_untyped_calls",
    "disallow_untyped_decorators",
    "disallow_any_generics",
    "disallow_subclassing_any",
    "check_untyped_defs",
    "no_implicit_reexport",
    "warn_redundant_casts",
    "warn_unused_ignores",
    "warn_return_any",
    "strict_equality",
)


def _mypy_override_findings(mypy, flags, text, pragma):
    """Per-module `[[tool.mypy.overrides]]` relaxations must be declared too.

    The second hole: check_M only ever read `tool.mypy.<flag>`, while
    `_toml_targets` normalises every override block to `tool.mypy.overrides.<flag>`
    — so a per-module `strict = false`, or an `ignore_errors = true`, was invisible
    AND the blocks aliased onto one dotted key so only the last would have been
    seen anyway. Relaxations are legitimate (the type ratchet is built on them),
    which is the point: legitimate means *declared*, per module, in
    config/practices.json rulesets.mypy.overrides.
    """
    declared = _declared_map(mypy.get("overrides"))
    if declared is None:
        return []
    relaxable = {f for f in (flags or []) if isinstance(f, str)}
    relaxable.add(_OVERRIDE_KILL_SWITCH)
    if "strict" in relaxable:
        relaxable.update(_MYPY_STRICT_COMPONENTS)
    out = []
    for block in _toml_table_blocks(text, "tool.mypy.overrides"):
        modules = _quoted_tokens(block.get("module", (0, "", set()))[1]) or [
            "<unscoped>"
        ]
        for key in sorted(block):
            if key == "module" or key not in relaxable:
                continue
            (ln, rhs, span) = block[key]
            state = _flag_state([(ln, rhs, span)])
            loosens = (
                (state == "on") if key == _OVERRIDE_KILL_SWITCH else (state == "off")
            )
            if not loosens or _line_waived(span, pragma):
                continue
            out.extend(
                "pyproject.toml: [[tool.mypy.overrides]] for '%s' relaxes '%s', "
                "which config/practices.json rulesets.mypy.overrides does not "
                "declare for it — a per-module loosening the gate cannot see. "
                "Declare it (with its removal condition) or `# practice-ok`."
                % (mod, _shown(key))
                for mod in modules
                if key not in set(declared.get(mod) or [])
            )
    return out


_TWIN_SUFFIX = ".jinja"
_TWIN_KINDS = ("parity", "divergence", "generated")


def _is_templated(line):
    """A line the twin is licensed to differ on — an expression or control flow."""
    return "{{" in line or "{%" in line


def _twin_parity_findings(files, declared, *, unreadable=()):
    """Errors proving keel's `*.jinja` twins have not silently drifted.

    `files` maps relpath -> text for the whole tree; `declared` is
    config/project.json `template.twins` (plain path -> kind). `unreadable`
    names files already reported whose pair cannot be judged. Pure, so it is
    unit-testable without a tree on disk.

    RENDER-FREE ON PURPOSE, and this bounds what it can claim. check_structure.py
    is stdlib-only and 3.6-safe because it runs in pre-commit on old hosts, so it
    cannot import jinja2 and cannot render a twin to byte-compare it. What it CAN
    prove, and does:

      * every twin is declared, so a sixth one cannot appear unnoticed — the drift
        class re-opening is the thing ADR-K-0005 was told to wait for;
      * the declaration matches reality (a parity/divergence twin has its plain
        sibling; a `generated` one must NOT, because keel is the template);
      * a `parity` twin carries no NON-TEMPLATED line the plain file has lost.
        That is the direction that actually bit: pass 3 widened the lint/type
        scope in `pyproject.toml` and the twin kept `files = ["src"]`, so every
        descendant inherited a weaker gate — silently, since a narrower mypy still
        exits 0;
      * a `divergence` twin actually diverges, so "restoring parity" to
        `.gitignore.jinja` (which would re-ignore `.copier-answers.yml` and kill
        every descendant's upgrade channel) fails loudly.

    The byte-exact rendered comparison stays in tests/integration, where jinja2
    exists. This is the half that runs everywhere, over every twin.
    """
    out = []
    twins = sorted(p for p in files if p.endswith(_TWIN_SUFFIX))
    if not twins:
        return out  # a generated project has none; it inherits the data only
    seen = set()
    for twin in twins:
        plain = twin[: -len(_TWIN_SUFFIX)]
        seen.add(plain)
        if plain in unreadable or twin in unreadable:
            continue
        kind = declared.get(plain)
        if kind is None:
            out.append(
                "%s: undeclared template twin — add it to config/project.json "
                "template.twins as one of %s, so it cannot drift unnoticed"
                % (twin, list(_TWIN_KINDS))
            )
            continue
        if kind not in _TWIN_KINDS:
            out.append(
                "%s: unknown twin kind %s in config/project.json "
                "template.twins (expected one of %s)"
                % (_shown(plain), _quoted(kind), list(_TWIN_KINDS))
            )
            continue
        has_plain = plain in files
        if kind == "generated":
            if has_plain:
                out.append(
                    "%s: declared `generated` (copier writes it into a NEW "
                    "project) but keel commits one of its own — keel is the "
                    "template, not a generated project" % _shown(plain)
                )
            continue
        if not has_plain:
            out.append(
                "%s: declared `%s` but the plain file is missing, so the twin "
                "has nothing to be a twin OF" % (_shown(plain), kind)
            )
            continue
        plain_lines = set(files[plain].split("\n"))
        if kind == "divergence":
            if files[plain] == files[twin]:
                out.append(
                    "%s: declared a DIVERGENCE twin but %s reproduces it "
                    "exactly. The divergence is deliberate; restoring parity "
                    "silently removes what the twin exists to change."
                    % (_shown(plain), _shown(twin))
                )
            continue
        stale = [
            ln
            for ln in files[twin].split("\n")
            if ln.strip() and not _is_templated(ln) and ln not in plain_lines
        ]
        out.extend(
            "%s: line is in the twin but not in %s, so a generated "
            "project would get a stale copy: %s"
            % (_shown(twin), _shown(plain), ln.strip())
            for ln in stale[:5]
        )
    for plain in sorted(declared):
        if (
            str(plain).startswith("_")
            or plain in seen
            or plain in unreadable
            or plain + _TWIN_SUFFIX in unreadable
        ):
            continue
        out.append(
            "config/project.json template.twins declares '%s' but no '%s%s' "
            "exists — delete the declaration or restore the twin"
            % (_shown(plain), _shown(plain), _TWIN_SUFFIX)
        )
    return out


def check_N():
    """Template twin parity — see _twin_parity_findings for what this can and
    cannot prove without a jinja renderer. Silent in a generated project (no
    twins). Waivable with `# practice-ok`? No: a twin has no line to hang a
    pragma on that copier would not then render. template.required_settings
    also protects promised pyproject keys on both sides, even if both lose one."""
    declared = _declared_twins()
    if declared is None:
        return
    required = _required_settings()
    if required is None:
        return
    files = {}
    # A directory at a config path is absent from the walk's filenames, but
    # its loader refusal still prevents judging the plain side of its twin.
    unreadable = {path for path in JSON_CONFIGS if _read_json_config(path) is _REFUSED}
    for dirpath, dirnames, filenames in walk(ROOT):
        del dirnames
        for name in filenames:
            full = os.path.join(dirpath, name)
            relp = rel(full).replace(os.sep, "/")
            # Only the twins and the plain files they are twins OF — the rest of
            # the tree is other checks' business and reading it all would be waste.
            if not (name.endswith(_TWIN_SUFFIX) or relp in declared):
                continue
            text = _read_text(full, err)
            if text is not None:
                files[relp] = text
            elif os.path.abspath(full) in _READ_REPORTED:
                unreadable.add(relp)
    for m in _twin_parity_findings(files, declared, unreadable=unreadable):
        err(m)
    for path in ("pyproject.toml", "pyproject.toml" + _TWIN_SUFFIX):
        if path in unreadable:
            continue
        present = _toml_targets(files.get(path, ""))
        for setting in sorted(set(required) - set(present)):
            err(
                "%s: missing setting %s promised by config/project.json "
                "template.required_settings; restore it" % (path, _shown(setting))
            )


def _declared_twins():
    """config/project.json `template.twins` (plain path -> kind), `_`-keys dropped;
    None when the manifest is refused, so twin declarations cannot be judged."""
    manifest = _read_json_config(os.path.join("config", "project.json"))
    if manifest is _REFUSED:
        return None
    template = manifest.get("template") if isinstance(manifest, dict) else None
    twins = template.get("twins") if isinstance(template, dict) else None
    if not isinstance(twins, dict):
        return {}
    return {k: v for k, v in twins.items() if not str(k).startswith("_")}


def _required_settings():
    """Template-only promises, empty when absent; None when refused or malformed."""
    manifest = _read_json_config(os.path.join("config", "project.json"))
    if manifest is _REFUSED:
        return None
    template = manifest.get("template") if isinstance(manifest, dict) else None
    if not isinstance(template, dict) or "required_settings" not in template:
        return []
    required = template["required_settings"]
    if not isinstance(required, list) or not all(
        isinstance(setting, str)
        and all(part and part.strip() == part for part in setting.split("."))
        for setting in required
    ):
        err(
            "config/project.json template.required_settings: expected a list of "
            "dotted TOML setting names with no blank parts; correct the declaration"
        )
        return None
    return required


def check_M():
    """Ruleset parity: pyproject.toml must not silently loosen the lint/type
    policy declared as DATA in config/practices.json rulesets. Errs on a declared
    ruff family missing from extend-select, a declared mypy flag off/absent, or a
    'deferred' family silently selected. A MISSING pyproject ERRs while rulesets
    are declared: copier never prunes it, so a declared policy with no file to
    hold it is one nobody enforces. A pyproject that is present but unreadable
    ERRs too, because that is this gate going dark on a file that is right
    there. Waivable with `# practice-ok`."""
    practices = _load_practices()
    if practices is None:
        return
    if not isinstance(practices.get("rulesets"), dict):
        return
    path = os.path.join(ROOT, "pyproject.toml")
    if not os.path.isfile(path):
        err(
            "pyproject.toml: not found, while config/practices.json declares "
            "rulesets, so no declared ruff or mypy rule is enforced -- restore it "
            "(`git checkout -- pyproject.toml`, or `copier update` in a generated "
            "project)"
        )
        return
    text = _read_text(path, err)  # present but unreadable -> parity unprovable
    if text is None:
        return
    errs, warns_ = _ruleset_parity_findings(practices, text)
    for m in errs:
        err(m)
    for m in warns_:
        warn(m)


_MODULE_HEADER_KEY = ("module_header", "schema")
_MODULE_HEADER = ".".join(_MODULE_HEADER_KEY)
# The header keys the checks read by name; the owner file must describe each, or
# a check would judge a key its own parser never extracts.
_HEADER_KEYS_READ = ("title", "summary", "effect", "rerun", "rerun_proof")
# What the owner file holds, as the checks take it: *keys* the parser reads from
# a header, and the *effects* and *reruns* words a header may state.
_HeaderPolicy = collections.namedtuple("_HeaderPolicy", "keys effects reruns")


def _header_schema_problem(schema):
    """What a loaded module header owner file lacks, as a phrase, or "" when it
    states what check_O and check_V read: a non-empty `properties` object that
    describes every key in _HEADER_KEYS_READ, with a non-empty list of words as
    the `enum` of `effect` and of `rerun`."""
    props = schema.get("properties")
    if not isinstance(props, dict) or not props:
        return "has no non-empty `properties` object naming the header keys"
    for key in _HEADER_KEYS_READ:
        if not isinstance(props.get(key), dict):
            return "does not describe `%s`" % key
    for key in ("effect", "rerun"):
        words = props[key].get("enum")
        if not (
            isinstance(words, list)
            and words
            and all(isinstance(w, str) and w for w in words)
        ):
            return "has no non-empty `properties.%s.enum` list of words" % key
    return ""


def _module_header_policy(manifest):
    """config/project.json `module_header.schema` -> (_HeaderPolicy, errs).

    The file it names owns the keys a module header may carry and the effect and
    rerun words, and is read through scripts/config_loader.py by _owner_file. A
    key that is absent or refused, a file that is missing, unreadable, not JSON
    or not an object, and a file that fails _header_schema_problem are each one
    error naming the key and the file, and the policy is None: a failed read
    never falls back to a built-in list, so no module is judged against a
    guess."""
    schema, schema_rel, errs = _owner_file(
        manifest, _MODULE_HEADER_KEY, "module header"
    )
    if schema is None:
        return None, errs
    problem = _header_schema_problem(schema)
    if problem:
        return None, [
            "%s: %s %s -- the module header owner file must state it"
            % (_MODULE_HEADER, _shown(schema_rel), problem)
        ]
    props = schema["properties"]
    return (
        _HeaderPolicy(
            tuple(props), tuple(props["effect"]["enum"]), tuple(props["rerun"]["enum"])
        ),
        [],
    )


# The cache key of the run's judged policy in _CONFIG_READ: not a relpath, so no
# config file can collide with it.
_HEADER_POLICY_RUN = "<module header policy>"


def _header_policy_for_check():
    """The module header policy of this run, or None after one error naming
    `module_header.schema` and the owner file, however many checks ask: the answer
    is kept for the run. A manifest the gate refused was already reported by its
    own read, so it is not reported again here."""
    if _HEADER_POLICY_RUN in _CONFIG_READ:
        return _CONFIG_READ[
            _HEADER_POLICY_RUN
        ]  # judged once; check_O and check_V share it
    manifest = _read_json_config(os.path.join("config", "project.json"))
    policy = None
    if manifest is not _REFUSED:
        policy, errs = _module_header_policy(None if manifest is _NO_DATA else manifest)
        for m in errs:
            err(m)
    _CONFIG_READ[_HEADER_POLICY_RUN] = policy
    return policy


def _module_meta(doc, policy):
    """The header lines of a module docstring, extracted with EXACTLY
    scripts/corpus_level.py docstring_meta's grammar: strip the line, match a
    known key before the first colon, strip the value, last occurrence wins. The
    known keys are *policy*'s, the module header owner file's. A copy of the
    grammar, not an import; the two are pinned to each other by
    tests/unit/scripts/test_check_o.py::test_grammar_matches_the_corpus_reader_exactly."""
    meta = {}
    for line in doc.splitlines():
        s = line.strip()
        if ":" in s and s.split(":", 1)[0] in policy.keys:
            k, _, v = s.partition(":")
            meta[k.strip()] = v.strip()
    return meta


def _module_header_findings(files, policy):
    """files: {relpath: source text} -> error strings, the header read with
    *policy*. Pure; the walk is check_O's.

    Unparseable sources are skipped: check_D reports each one over the same
    roots through _parse_python, an error or, on an interpreter older than the
    project's floor, the run's one deferral warning, so a second report here
    would be noise.
    """
    errs = []
    for relpath in sorted(files):
        try:
            tree = ast.parse(files[relpath], filename=relpath)
        except UNPARSEABLE:  # noqa: DROP001 -- check_D's _parse_python reports a parse failure over the same roots
            continue
        doc = ast.get_docstring(tree)
        if not doc:
            errs.append(
                "%s: module has no docstring -- build_corpus cannot index it, "
                "so it is invisible to every corpus query (ADR-K-0008; see "
                "docs/guides/python-style.md)" % relpath
            )
            continue
        meta = _module_meta(doc, policy)
        missing = [k for k in ("title", "summary") if not meta.get(k)]
        if missing:
            errs.append(
                "%s: module docstring lacks explicit %s -- the corpus falls "
                "back to the filename / first prose line and labels the result "
                "authored (ADR-K-0008; see docs/guides/python-style.md)"
                % (relpath, " and ".join(m + ":" for m in missing))
            )
    return errs


def _shell_header(text):
    """The header of a shell file: the comment block that opens it, after a
    `#!` first line when there is one, each line with its leading `#`
    removed, up to the first line that does not start with `#`. None when
    the file opens with no such block. The fields are then read with
    _module_meta, so a shell header and a module docstring share one
    grammar (CONVENTIONS §1)."""
    lines = text.splitlines()
    if lines and lines[0].startswith("#!"):
        lines = lines[1:]
    block = []
    for line in lines:
        if not line.startswith("#"):
            break
        block.append(line[1:])
    return "\n".join(block) if block else None


def _shell_header_findings(files, policy):
    """files: {relpath: shell source} -> error strings, each header read with
    *policy*. Pure; the walk is _shell_files'."""
    errs = []
    for relpath in sorted(files):
        block = _shell_header(files[relpath])
        if block is None:
            errs.append(
                "%s: has no header -- a shell file opens, after its `#!` line, "
                "with a comment block holding `# title:` and `# summary:` lines, "
                "so a reader learns what it does without running it "
                "(CONVENTIONS §1)" % relpath
            )
            continue
        meta = _module_meta(block, policy)
        missing = [k for k in ("title", "summary") if not meta.get(k)]
        if missing:
            errs.append(
                "%s: shell header lacks explicit %s -- the comment block that "
                "opens the file must carry each, non-empty (CONVENTIONS §1)"
                % (relpath, " and ".join(m + ":" for m in missing))
            )
    return errs


def _shell_files(roots):
    """({relpath: shell_gate.SCRIPT or shell_gate.TEST}, errs) for the shell
    files under the *roots* directories of ROOT, by scripts/shell_gate.py's
    rule (`kind`) and its `shell.excluded_paths`, so the gates agree on what
    a shell file is. A symlink is held at its target, which is walked in its
    own place. The rule holds whatever `shell.enabled` says: that setting
    switches the shell tools, not the header. An absent config/project.json
    gives the loader's defaults; a refused shell block is errs and no files,
    never a fall back to the defaults."""
    manifest = _read_json_config(os.path.join("config", "project.json"))
    if manifest is _REFUSED:
        return {}, []
    if not isinstance(manifest, dict):
        manifest = {}
    try:
        cfg = shell_gate.settings(ROOT, loaded=manifest, stream=io.StringIO())
    except config_loader.ConfigError as e:
        return {}, list(e.lines)
    excluded = sorted(cfg["excluded_paths"])
    found, errs = {}, []
    for croot in roots:
        base = os.path.join(ROOT, croot)
        if not os.path.isdir(base):
            continue
        for dirpath, _, filenames in walk(base):
            for f in filenames:
                full = os.path.join(dirpath, f)
                relpath = rel(full).replace(os.sep, "/")
                # Classification reads a shebang even on JSON files. The
                # loader owns any refusal, whichever check reaches it first.
                if relpath in JSON_CONFIGS:
                    data = _read_json_config(relpath)
                    if data is _NO_DATA or data is _REFUSED:
                        continue
                elif os.path.islink(full) or not os.path.isfile(full):
                    continue
                if shell_gate.excluded_by(relpath, excluded) is not None:
                    continue
                try:
                    judged_as = shell_gate.kind(relpath, full, cfg)
                except UNREADABLE as e:
                    full = os.path.abspath(full)
                    if full not in _READ_REPORTED:
                        _READ_REPORTED.add(full)
                        errs.append("%s: unreadable (%s)" % (relpath, e))
                    continue
                if judged_as is not None:
                    found[relpath] = judged_as
    return found, errs


def check_O():
    """ERROR when a CODE_ROOTS module lacks the machine-readable header the
    corpus reads (ADR-K-0008). A docstring that merely EXISTS is the trap this
    closes: build_corpus falls back to the filename and the first prose line
    and labels the result 'authored', and a module with no docstring at all is
    silently dropped from the corpus — an agent's map of the project is then
    confidently incomplete, at exit 0. A shell file is held to the same two
    lines in its opening comment block (_shell_header). The keys its parser
    reads come from the module header owner file, `module_header.schema`, read
    once and only when the walk meets a module; an unusable one is a single
    error and nothing is judged."""
    files = {}
    for croot in CODE_ROOTS:
        base = os.path.join(ROOT, croot)
        if not os.path.isdir(base):
            continue
        for dirpath, _, filenames in walk(base):
            for f in filenames:
                if not f.endswith(".py"):
                    continue
                full = os.path.join(dirpath, f)
                try:
                    # utf-8-sig, here and at every .py read that feeds ast (in
                    # build_corpus too): a BOM file is valid importable Python
                    # (the runtime strips the BOM), but read as plain utf-8 the
                    # U+FEFF makes ast.parse raise and the except-swallow turned
                    # exactly those files back into silent drops (ADR-K-0008
                    # review). utf-8-sig on a BOM-less file is byte-identical.
                    with open(full, encoding="utf-8-sig") as fh:
                        files[rel(full)] = fh.read()
                except UNREADABLE:  # noqa: DROP001 -- check_D's _parse_python reports an unreadable file over the same roots
                    continue
    shell, shell_errs = _shell_files(CODE_ROOTS)
    for e_ in shell_errs:
        err(e_)
    if not files and not shell:
        return  # no module to judge, so the owner file is not read
    policy = _header_policy_for_check()
    if policy is None:
        return
    for e_ in _module_header_findings(files, policy):
        err(e_)
    texts = {}
    for relpath in sorted(shell):
        text = _read_text(os.path.join(ROOT, relpath), err)
        if text is not None:
            texts[relpath] = text
    for e_ in _shell_header_findings(texts, policy):
        err(e_)


# --- check_P: Makefile help parity --------------------------------------------
#
# A `## ` annotation on a target line is a promise that `make help` lists it.
# The help recipe keeps that promise with a grep pattern, and the pattern is
# the only place the promise can quietly break: `e2e` was annotated from the
# day it existed and never once listed, because `[a-zA-Z_-]` has no digits.
# So this check does not restate what a listable target looks like — it reads
# the recipe's own pattern out of the Makefile and applies it, which is the one
# design under which the check cannot agree with a wrong pattern. What it
# cannot model it says so: a grep without -E (basic-regex semantics Python's
# re does not have), a pattern held in a variable it cannot expand, a second
# selecting grep in the pipeline, an include it cannot resolve — each is a
# WARN that says 'unverified', never a pass.

# A target line as the ANNOTATION convention defines it: a name, a colon that
# is not part of `:=`, anything, then `## `. Deliberately wider than any help
# recipe's pattern — the gap between the two IS the finding. Excludes what no
# help output could list by name: a `$(VAR)`-named target and the dotted
# special targets (`.PHONY`, `.SUFFIXES`, ...). One line naming two targets
# (`a b: ## x`) is outside both patterns and so outside this check.
_ANNOTATED_TARGET = re.compile(r"^(?!\.[A-Z_]+\s*:)([^\s:#=$]+)\s*:(?!=)[^#\n]*##\s")
_INCLUDE_LINE = re.compile(r"^\s*(-?include|sinclude)\s+(.+?)\s*$", re.MULTILINE)
_HELP_TARGET = re.compile(r"^help\s*:(?!=)", re.MULTILINE)
# One grep in a pipeline: the command, its flags, its quoted pattern, and the
# operands up to the next pipe.
_GREP_CALL = re.compile(
    r"""(?P<cmd>\b[ef]?grep)\s+(?P<flags>(?:-[A-Za-z]+\s+)*)"""
    r"""(?:'(?P<sq>[^']*)'|"(?P<dq>[^"]*)")(?P<rest>[^|]*)"""
)
_MAKE_VAR = re.compile(r"\$[({]([A-Za-z_][A-Za-z0-9_]*)[)}]")
_MAKE_ASSIGN = re.compile(
    r"^\s*([A-Za-z_][A-Za-z0-9_]*)\s*[:?+]?=\s*(.*?)\s*$", re.MULTILINE
)
_MAKE_CONDITIONAL = re.compile(r"^(ifeq|ifneq|ifdef|ifndef|else|endif)\b")
_UNFOLD = re.compile(r"\\\n[ \t]*")
_MAKEFILE_LIST = "$(MAKEFILE_LIST)"
# POSIX bracket classes grep -E accepts and Python's re does not — translated so
# the widening a user is most likely to write does not turn the check dark.
_POSIX_CLASSES = (
    ("[:alnum:]", "A-Za-z0-9"),
    ("[:alpha:]", "A-Za-z"),
    ("[:digit:]", "0-9"),
    ("[:lower:]", "a-z"),
    ("[:upper:]", "A-Z"),
    ("[:space:]", r"\s"),
)


def _recipe_command(line):
    """A recipe line as the shell sees it: the tab and any `@`/`-`/`+` prefix
    dropped, a line that is a shell comment reduced to nothing, and a trailing
    unquoted ` #comment` cut off."""
    cmd = line.lstrip("\t ").lstrip("@-+").lstrip()
    if cmd.startswith("#"):
        return ""
    quote = None
    for i, ch in enumerate(cmd):
        if quote:
            if ch == quote:
                quote = None
        elif ch in "'\"":
            quote = ch
        elif ch == "#" and i > 0 and cmd[i - 1] in " \t":
            return cmd[:i].rstrip()
    return cmd


def _help_recipe(text):
    """The `help` target's recipe as one string (continuations unfolded, blank
    and comment lines skipped as make skips them), or None without a `help:`."""
    m = _HELP_TARGET.search(text)
    if not m:
        return None
    recipe = []
    for line in _UNFOLD.sub(" ", text[m.end() :]).split("\n")[1:]:
        if not line.strip() or line.lstrip().startswith("#"):
            continue
        if not line.startswith("\t"):
            break
        recipe.append(line.strip())
    return " ".join(recipe)


def _expand_make_vars(pattern, makefiles):
    """`$(NAME)` / `${NAME}` replaced from a plain `NAME = value` assignment in
    any of the makefiles (one level, no functions). Unknown names stay put."""
    assigned = {}
    for _, text in makefiles:
        for name, value in _MAKE_ASSIGN.findall(text):
            assigned.setdefault(name, value)
    return _MAKE_VAR.sub(lambda m: assigned.get(m.group(1), m.group(0)), pattern)


def _compile_grep(pattern, flags, where):
    """A grep -E pattern as a Python regex, honouring -i; syntax mismatches escape
    as re.error, while the shared guard refuses compiler resource faults."""
    for posix, python in _POSIX_CLASSES:
        pattern = pattern.replace(posix, python)
    return config_loader.compile_pattern(
        pattern,
        "help recipe grep pattern",
        where,
        re.IGNORECASE if "i" in flags else 0,
        refuse_syntax=False,
    )


def _grep_matches(compiled: Pattern[str], lines: List[str], where: str) -> List[bool]:
    """Match one grep's whole batch under the shared child deadline."""
    pattern = compiled.pattern
    if compiled.flags & re.IGNORECASE:
        pattern = "(?i)" + pattern
    return cast(
        List[bool],
        bounded_match.match_values(
            pattern, "%s: help recipe grep pattern" % where, lines, "search"
        ),
    )


def _help_parity_findings(makefiles):
    """makefiles: ordered [(relpath, text)] — the root Makefile then its includes,
    i.e. what `$(MAKEFILE_LIST)` would hold. Returns (errs, warns); the walk
    and include resolution are check_P's. Each grep searches its batch in
    one deadline-bounded child; a child failure is an error, never parity,
    while an environment refusal warns that parity is unverified.

    Silent when no makefile declares a `help` target (nothing lists the
    annotations, so nothing can hide one). WARNs, never errs, for every shape
    it cannot model — parity is then unverified and says so, rather than
    reporting a green it did not earn. Python syntax mismatches warn; compiler
    resource faults raise ConfigError naming the makefile and repair without
    echoing the pattern.
    """
    errs, warns = [], []
    if not makefiles:
        return errs, warns
    recipe, help_in = None, None
    for relpath, text in makefiles:
        recipe = _help_recipe(text)
        if recipe is not None:
            help_in = relpath
            break
    if recipe is None:
        return errs, warns
    if help_in is None:
        raise RuntimeError("help recipe has no source makefile")
    unverified = "%s: help parity unverified -- " % help_in
    greps = [
        (
            m.group("cmd"),
            m.group("flags").replace("-", ""),
            m.group("sq") if m.group("sq") is not None else m.group("dq"),
            m.group("rest"),
        )
        for m in _GREP_CALL.finditer(recipe)
    ]
    if not greps:
        warns.append(
            unverified + "the 'help' recipe hands grep no quoted pattern this check "
            "can read, so an annotated target may be hidden from 'make help' "
            "without anything noticing"
        )
        return errs, warns
    cmd, flags, raw, rest = greps[0]
    if "F" in flags:
        warns.append(
            unverified
            + "the help recipe's grep -F matches fixed strings, which this check does not model"
        )
        return errs, warns
    if cmd != "egrep" and "E" not in flags and "P" not in flags:
        warns.append(
            unverified + "the help recipe's grep uses basic-regex semantics (no -E), "
            "under which '+' and '?' are literal and this check has no engine -- "
            "use grep -E"
        )
        return errs, warns
    if _MAKEFILE_LIST not in rest:
        warns.append(
            unverified + "the help recipe's grep reads '%s' rather than %s, so what "
            "it lists may not be what the makefiles annotate"
            % (rest.strip() or "(nothing)", _MAKEFILE_LIST)
        )
        return errs, warns
    pattern = _expand_make_vars(raw, makefiles)
    if _MAKE_VAR.search(pattern):
        warns.append(
            unverified + "the help recipe grep pattern holds a make variable this "
            "check cannot expand; correct the pattern to use a plain assignment"
        )
        return errs, warns
    excluded = []
    for later_cmd, later_flags, later_raw, _ in greps[1:]:
        if "v" not in later_flags:
            warns.append(
                unverified + "the help recipe pipes through a second selecting %s, "
                "a pipeline this check does not model; simplify the help recipe"
                % later_cmd
            )
            return errs, warns
        excluded.append((later_raw, later_flags))
    try:
        listed = _compile_grep(pattern, flags, help_in)
        hidden_on_purpose = [_compile_grep(p, f, help_in) for p, f in excluded]
    except re.error:
        # The recipe owns a grep dialect; Python rejecting it cannot prove a fault.
        warns.append(
            unverified + "the help recipe grep pattern cannot be compiled by Python; "
            "check the pattern with the recipe's grep dialect"
        )
        return errs, warns
    targets = []
    for relpath, text in makefiles:
        for lineno, line in enumerate(text.split("\n"), 1):
            m = _ANNOTATED_TARGET.match(line)
            if m:
                targets.append((relpath, lineno, line, m.group(1)))
    try:
        matches = _grep_matches(listed, [t[2] for t in targets], help_in)
        missed = [t for i, t in enumerate(targets) if not matches[i]]
        for exclusion in hidden_on_purpose:
            matches = _grep_matches(exclusion, [t[2] for t in missed], help_in)
            missed = [t for i, t in enumerate(missed) if not matches[i]]
    except child_env.ChildEnvError as exc:
        # The gate judges the tree; the doer refuses the caller's environment.
        warns.append(
            unverified + str(exc) + "; correct the child environment or its "
            "allowlist, then rerun to verify help parity"
        )
        return errs, warns
    except AssertionError as exc:
        # A child without a verdict cannot establish help parity.
        errs.append(str(exc))
        return errs, warns
    for relpath, lineno, _line, target in missed:
        where = "" if relpath == help_in else " (in %s)" % help_in
        errs.append(
            "%s:%d: target '%s' carries a '## ' help annotation but the help "
            "recipe's grep pattern%s does not match it, so 'make help' hides "
            "it -- widen the pattern%s (or drop the annotation)"
            % (relpath, lineno, target, where, where and " in " + help_in)
        )
    return errs, warns


def _includes(text):
    """[(directive, name)] for every include line, one entry per named file."""
    return [
        (directive, name)
        for directive, names in _INCLUDE_LINE.findall(text)
        for name in names.split()
    ]


def check_P():
    """ERROR when a `## `-annotated target is one the `help` recipe's own grep
    pattern cannot list. Reads `Makefile` and, recursively, every file an
    `include`/`-include`/`sinclude` line names (walk_makefiles: what
    `$(MAKEFILE_LIST)` holds), so an annotation in an included makefile is held
    to the same promise. An include named through a variable or a wildcard is
    not expanded here and is a WARN; an absent optional include is make's own
    'if present' and silent. Silent when there is no Makefile or no `help`
    target. check_W walks the same makefiles and leaves their reporting here."""
    makefiles = walk_makefiles(ROOT, warn, err)
    errs, warns_ = _help_parity_findings(makefiles)
    for m in errs:
        err(m)
    for m in warns_:
        warn(m)


# --- check_Q: cross-references resolve ----------------------------------------
#
# A document's outbound references are the edges of the knowledge graph the
# corpus is built from, and they rot silently: a renumbered CONVENTIONS section
# or a moved guide leaves every citation pointing at the wrong thing, at exit
# 0. Two reference forms are recognised, both closed:
#   - a relative Markdown link `[text](path#anchor)` in prose (fenced code,
#     inline code and HTML comments are illustrations, not references);
#   - a section citation `§N`, which cites CONVENTIONS.md unless a document is
#     named in front of it (`docs/guides/python-style.md §3`, the path in
#     backticks or not, a comma or a line break between them or not). Bare
#     `§N` never means "this document": that reading is ambiguous the moment a
#     guide numbers its own sections, so the house grammar names the document
#     instead. A `§N` inside code IS read (a quoted help string cites the same
#     section a sentence does); a link inside code is not.

_INLINE_CODE = re.compile(r"(`+)(.+?)\1")
_MD_LINK = re.compile(
    r"!?\[[^\]]*\]\(\s*(?:<([^>]*)>|([^)\s]+))(?:\s+(?:\"[^\"]*\"|'[^']*'))?\s*\)"
)
_URL_SCHEME = re.compile(r"^[A-Za-z][A-Za-z0-9+.-]*:")
_ATX_HEADING = re.compile(r"^#{1,6}\s+(.*?)\s*$")
# CommonMark's full ATX form: up to three spaces of indent and an empty
# heading. Only _markdown_headings reads it; check_Z and traceability.py
# count depth from column 0 through _ATX_HEADING, so widening that one
# would give an indented heading depth 0 there.
_ATX_HEADING_ANY = re.compile(r"^ {0,3}#{1,6}(?:[ \t]+(.*?))?[ \t]*$")
_SETEXT_UNDERLINE = re.compile(r"^ {0,3}(=+|-+)\s*$")
_HTML_ANCHOR = re.compile(r"""<a\s+(?:id|name)=["']([^"']+)["']""")
_NUMBERED_HEADING = re.compile(r"^#{1,6}\s+(\d+)\.")
_SECTION_CITE = re.compile(r"(?:`?([A-Za-z0-9_./-]+\.md)`?,?\s+)?§\s*(\d+)")
# Four digits bound integer conversion; int also accepts underscores and
# non-ASCII digits, neither of which belongs to section or Python floor numbers.
_ASCII_NUMBER = re.compile(r"[0-9]{1,4}")
_CONVENTIONS_DOC = "CONVENTIONS.md"
# Where a `§N` may appear: prose, and the code/config whose docstrings and help
# strings cite the conventions (check_structure's own header does).
_CITING_SUFFIXES = (".md", ".py", ".toml", ".yml", ".yaml", ".jinja", ".example")
_CITING_NAMES = ("Makefile",)


def _frontmatter_end(lines):
    """Index of the first body line: past a leading `---` block, else 0."""
    if lines and lines[0].strip() == "---":
        for i in range(1, len(lines)):
            if lines[i].strip() == "---":
                return i + 1
    return 0


# CommonMark 6.6 permits > inside quoted values; a whole tag ends type 7's start.
# Type-1 open names are excluded even when self-closing; closing names qualify.
HTML_BLOCK_TYPE_7 = re.compile(
    r"^ {0,3}(?:"
    r"<(?!(?:script|pre|style|textarea)(?:[ \t\f\r/>]))[a-z][a-z0-9-]*"
    r"(?:[ \t\f\r]+[a-z_:][a-z0-9_.:-]*"
    r"(?:[ \t\f\r]*=[ \t\f\r]*(?:[^ \t\f\r\"'=<>`]+|\"[^\"]*\"|'[^']*'))?)*"
    r"[ \t\f\r]*/?>|</[a-z][a-z0-9-]*[ \t\f\r]*>)[ \t]*$",
    re.IGNORECASE | re.ASCII,
)
HTML_BLOCK_TYPE_6_TAGS = markdown_html_data.HTML_BLOCK_TYPE_6_TAGS


def _fence_scan(text):
    """Return (lines, 1-based EOF opener or 0), blanking fences, HTML 1-7 and inline comments within one cmark-gfm paragraph. Does not model inline code spans hiding a comment opener."""

    def leading(line):
        """The number of leading spaces in a tab-expanded line."""
        return len(line) - len(line.lstrip(" "))

    def quote_prefix(line):
        """The width of a blockquote prefix, or zero."""
        indent = leading(line)
        if indent <= 3 and line[indent : indent + 1] == ">":
            end = indent + 1
            return end + (line[end : end + 1] == " ")
        return 0

    def list_prefix(line):
        """(content column, first number) for an item, or (0, None)."""
        indent = leading(line)
        if indent > 3 or not line[indent:]:
            return 0, None
        end, first = indent + 1, None
        if line[indent] not in "-+*":
            end = indent
            while end < len(line) and "0" <= line[end] <= "9":
                end += 1
            # CommonMark limits ordered markers to nine digits; treating a
            # longer number as a marker would give prose a false content column.
            if not 1 <= end - indent <= 9 or line[end : end + 1] not in (".", ")"):
                return 0, None
            first = int(line[indent:end])
            end += 1
        if line[end:] and line[end] != " ":
            return 0, None
        padding = leading(line[end:])
        if not line[end:].strip(" ") or padding > 4:
            padding = 1
        return end + padding, first

    def thematic(line):
        """Whether a line is a thematic break."""
        body = line.replace(" ", "")
        return len(body) >= 3 and body[0] in "-*_" and body == body[0] * len(body)

    def heading(line):
        """Whether a line starts an ATX heading."""
        end = 0
        while end < len(line) and line[end] == "#":
            end += 1
        return 1 <= end <= 6 and (end == len(line) or line[end] == " ")

    def fence_run(line):
        """A fence run and its suffix, or an empty run."""
        indent = leading(line)
        body = line[indent:]
        if indent > 3 or not body or body[0] not in "`~":
            return "", ""
        end = 0
        while end < len(body) and body[end] == body[0]:
            end += 1
        return (body[:end], body[end:]) if end >= 3 else ("", "")

    def html_end(line, *, interrupt=False):
        """HTML terminators, ("",) for blank-ended types 6/7, or ()."""
        if leading(line) > 3:
            return ()
        body = line.lstrip(" ")
        tags = ("script", "pre", "style", "textarea")
        lower = body.lower()
        for tag in tags:
            start = "<" + tag
            if lower.startswith(start) and (
                len(body) == len(start) or body[len(start)] in " >"
            ):
                return tuple("</" + name + ">" for name in tags)
        if body.startswith("<!--"):
            return ("-->",)
        if body.startswith("<?"):
            return ("?>",)
        if body.startswith("<![CDATA["):
            return ("]]>",)
        if body.startswith("<!") and (
            "A" <= body[2:3] <= "Z" or "a" <= body[2:3] <= "z"
        ):
            return (">",)
        tag_match = re.match(r"</?([A-Za-z][A-Za-z0-9-]*)(?=[ \t\f\r>]|/>|$)", body)
        if tag_match and tag_match.group(1).lower() in HTML_BLOCK_TYPE_6_TAGS:
            return ("",)
        if not interrupt and HTML_BLOCK_TYPE_7.fullmatch(line):
            return ("",)
        return ()

    def interrupts(line):
        """Whether a line can interrupt a paragraph in a missing container."""
        # Indented text continues a paragraph, even when its text resembles a
        # block start; otherwise a lazy line would wrongly end its container.
        if leading(line) > 3:
            return False
        body = line.lstrip(" ")
        run, suffix = fence_run(line)
        column, _first = list_prefix(line)
        # CommonMark's empty-item and start-at-one limits apply only when the
        # paragraph is the last open container. A missing item or quote ends
        # before a new list starts, whatever its first number or content.
        return bool(
            (run and (run[0] != "`" or "`" not in suffix))
            or heading(body)
            or thematic(body)
            or quote_prefix(line)
            or html_end(line, interrupt=True)
            or column
        )

    # Columns are relative to the parent: dropping a quote or item must also
    # drop its descendants, even when their absolute indentation still fits.
    containers = []
    boundaries = [0]
    out, fence, opened, paragraph = [], "", 0, False
    html: Tuple[str, ...] = ()
    for number, raw in enumerate(text.split("\n"), 1):
        line = raw.expandtabs(4).rstrip("\r")
        matched = 0
        for index, (kind, column, empty) in enumerate(containers):
            if empty and not line.strip(" "):
                break
            width = quote_prefix(line) if kind == "quote" else column
            if kind == "item" and not line.strip(" "):
                width = min(leading(line), column)
            # An item's full content column is required: accepting partial
            # indentation would attach an outside block to the wrong item.
            elif not width or (kind == "item" and leading(line) < column):
                break
            containers[index] = (kind, column, False)
            line = line[width:]
            matched += 1
        if matched < len(containers):
            # Only paragraph text can omit a container's prefix. In particular,
            # fence content and HTML never borrow paragraph laziness.
            if paragraph and line.strip(" ") and not interrupts(line):
                out.append(raw)
                continue
            boundaries.append(len(out))
            containers = containers[:matched]
            fence, opened, html, paragraph = "", 0, (), False

        if fence:
            boundaries.append(len(out))
            run, suffix = fence_run(line)
            if (
                run
                and run[0] == fence[0]
                and len(run) >= len(fence)
                and not suffix.strip(" ")
            ):
                fence, opened = "", 0
            out.append("")
            continue
        # A blank belongs to the following block, unlike a marker end line.
        if html == ("",) and not line.strip(" "):
            html = ()
        if html:
            boundaries.append(len(out))
            # Type-1 end tags are case-insensitive HTML, unlike the literal
            # terminators of types 2 to 5; each still hides its entire end line.
            if html != ("",) and any(
                end in line.lower() if end.startswith("</") else end in line
                for end in html
            ):
                html = ()
            out.append("")
            continue

        while True:
            width = quote_prefix(line)
            if width:
                containers.append(("quote", width, False))
            else:
                width, first = list_prefix(line)
                # Thematic breaks win over item markers; otherwise spaced
                # dashes would create containers and change later indentation.
                if thematic(line.lstrip(" ")) or (
                    paragraph
                    and (first not in (None, 1) or not line[width:].strip(" "))
                ):
                    width = 0
                if not width:
                    break
                containers.append(("item", width, not line[width:].strip(" ")))
            boundaries.append(len(out))
            line = line[width:]
            paragraph = False

        html = html_end(line, interrupt=paragraph)
        if html:
            boundaries.append(len(out))
            # HTML blocks can end on their start line, so a complete comment
            # must hide that line's trailing text without consuming later prose.
            if html != ("",) and any(
                end in line.lower() if end.startswith("</") else end in line
                for end in html
            ):
                html = ()
            out.append("")
            paragraph = False
            continue
        run, suffix = fence_run(line)
        if run and (run[0] != "`" or "`" not in suffix):
            boundaries.append(len(out))
            fence, opened, paragraph = run, number, False
            out.append("")
            continue
        body = line.lstrip(" ")
        continues = bool(body) and not (
            (leading(line) <= 3 and (heading(body) or thematic(body)))
            or (not paragraph and leading(line) >= 4)
            # Setext underlines end a paragraph, including the one- and
            # two-dash forms that cannot be thematic breaks or list items.
            or (paragraph and leading(line) <= 3 and re.fullmatch(r"(?:=+|-+) *", body))
        )
        if not paragraph or not continues:
            boundaries.append(len(out))
        paragraph = continues
        out.append(raw)
    # Block precedence keeps comment markers in code from consuming prose.
    # An inline comment must close within its paragraph: block and container
    # boundaries end that scope, while lazy continuation lines stay inside it.
    boundaries.append(len(out))
    prose = []
    for index, start in enumerate(boundaries[:-1]):
        end = boundaries[index + 1]
        if start == end:
            continue
        paragraph_text = re.sub(
            r"<!--.*?-->",
            lambda match: "\n" * match.group().count("\n"),
            "\n".join(out[start:end]),
            flags=re.DOTALL,
        )
        prose.extend(paragraph_text.split("\n"))
    return prose, opened


def _unfenced_lines(text):
    """The document's lines with container-aware fences, HTML blocks of types
    1 to 7 and closed inline comments blanked, numbering kept (_fence_scan)."""
    return _fence_scan(text)[0]


def _prose_lines(text):
    """_unfenced_lines with inline code spans blanked too — what a renderer
    would treat as prose, so a link written inside backticks is not a link."""
    lines = _unfenced_lines(text)
    out = []
    at = 0
    # A span may wrap onto the next line, so spans are read on the paragraph
    # (code_spans), then cut out of each of its lines; numbering is kept.
    for _rel, _first, paragraph, _starts in markdown_paragraphs(
        [("", i, line) for i, line in enumerate(lines, 1)]
    ):
        count = paragraph.count("\n") + 1
        joined = "\n".join(lines[at : at + count])
        gone = set()
        for start, end, _width in code_spans(joined):
            gone.update(range(start, end))
        kept = "".join(c for i, c in enumerate(joined) if i not in gone or c == "\n")
        out.extend(kept.split("\n"))
        at += count
    return out


# A list marker with its text, read at the start of a line's text: a heading,
# a table row or a break is judged by the patterns below, and the marker only
# when a space or the end of the line follows it. _item_column and
# _LIST_MARKER read the same marker.
_ITEM_START = re.compile(r"(?:[-*+]|(\d{1,9})[.)])(?: |$)")
# A heading or a table row is one line, and the line after it starts a new
# paragraph; a list item keeps its continuation lines.
_ONE_LINE_BLOCK = re.compile(r"(?:#{1,6}(?:\s|$)|\|)")
# A setext underline (_SETEXT_UNDERLINE, shared with the anchor check) closes
# the text lines above it as a heading; a thematic break is a block of its own
# either way.
_THEMATIC_BREAK = re.compile(r"(?:(?:\*\s*){3,}|(?:_\s*){3,}|(?:-\s*){3,})$")
# A `>` later in a line is text, not a quote mark: the helpers below read it
# only at the start of a line's text, 0 to 3 columns past the content column
# of the container the line sits in.
_QUOTE_MARK = re.compile(r"> ?")
_LIST_MARKER = re.compile(r"([-*+]|\d{1,9}[.)])( *)")
_BACKTICK_RUN = re.compile(r"`+")
# A block starts 0 to 3 columns past its container's content column; 4 or
# more is an indented continuation, or indented code where no paragraph with
# text is open (CommonMark).
_BLOCK_INDENT = 3
# markdown_paragraphs expands each line's tabs to this stop from the line's
# own start, so the column helpers below read spaces only.
_TAB_STOP = 4


def _block_start(line, column):
    """`(text, indent, inside)` of *line*: its text without the indent, the
    indent in columns, and whether it is 0 to 3 columns past *column*, the
    content column of its innermost container, so the text may open a block."""
    text = line.lstrip(" ")
    indent = len(line) - len(text)
    return text, indent, indent - column <= _BLOCK_INDENT


def _after_quote_mark(text):
    """*text* (a line without its indent, starting `>`) without the mark and
    the one space that may follow it."""
    mark = _QUOTE_MARK.match(text)
    assert mark is not None
    return text[mark.end() :]


def _continued(line, stack):
    """`(matched, rest, column)` for *line* against *stack*, the open
    containers `(is_quote, content column)` outermost first: how many it
    continues, from the outside in and stopping at the first it does not; the
    line without the quote marks it continued; and the content column of the
    innermost list item it continued in that quote (0 if none). A blank line
    continues a list item but not a quote, and a line needs a quote's mark
    0 to 3 columns past the item column it sits in."""
    column = 0
    for index, (is_quote, content) in enumerate(stack):
        text, indent, inside = _block_start(line, column)
        if is_quote:
            if not inside or not text.startswith(">"):
                return index, line, column
            line, column = _after_quote_mark(text), 0
        elif text and indent < content:
            return index, line, column
        else:
            column = content
    return len(stack), line, column


def _item_column(line, indent):
    """The content column of the list item *line* opens: where its text starts
    after the marker, or one past the marker when five or more spaces (or
    none) follow it, as in CommonMark."""
    text = line.lstrip(" ")
    marker = _LIST_MARKER.match(text)
    assert marker is not None
    after = indent + len(marker.group(1))
    gap = len(marker.group(2))
    if gap > 4 or not text[marker.end() :].strip():
        return after + 1
    return after + gap


def markdown_paragraphs(prose):
    """Prose lines `(relpath, line number, text)` joined into paragraphs:
    `(relpath, first line, text, line start offsets)`. A code span and a
    sentence may wrap, so the scans read a paragraph, not a line. A paragraph
    is a run of plain text lines, as in CommonMark: a blank line (a fence
    blanks to one), a heading, a table row, a setext underline or a thematic
    break ends it, so the next line starts a new one; a setext underline ends
    the paragraph it closes inside the containers that paragraph sits in (a
    line outside them is lazy text, never an underline); a list item starts
    one and keeps its continuation lines; a list item holding a heading, a
    table row or a break is closed after it. The open list items and quotes
    are a stack, each with its content column, and every marker on a line
    opens one:
    the rest of the line is judged again against the new content column, so
    `- - o` opens two items and `- # H` an item holding a heading. A marker
    takes the columns up to that column and the rest keeps its own: five or
    more spaces after it leave indented code, and a line is text only if its
    own content after the markers is not empty, so an empty item holds none.
    As in CommonMark, an item interrupts a paragraph with text only if it is not
    empty and, if ordered, starts at 1 (`10.` is text of the paragraph), and
    only where the paragraph is the open tip of the containers the line
    continued. A line continues the containers it
    sits in from the outside in and closes the rest, unless it is a lazy
    continuation: plain text under a paragraph that holds text, which keeps
    every container open (a blank line, even a quoted one, ends that
    paragraph). A line opens a block only 0 to 3 columns past the content
    column of its innermost container, so a break, item or heading nested 4
    or more columns in is judged against its own item, not column 0. A line 4
    or more columns past it, where no paragraph with text is open, is indented
    code: a paragraph of its own, so a span in it pairs with nothing outside
    it, though the scans still read its text; it ends at the first line under
    4 columns past its container (a blank line does not end it). A tab counts to the next multiple of 4 columns of its
    line, and the paragraph text holds it expanded. A quote mark is dropped
    from the start of each line; a quote that opens on a line, as a quote
    under a plain line or a deeper quote, starts a paragraph."""
    out = []
    current = None  # [relpath, first, lines, offsets, kind, last line has text]
    size = 0
    stack = []  # open containers: (is_quote, content column)
    for relpath, number, line in prose:
        line = line.expandtabs(_TAB_STOP)
        if current is None or current[0] != relpath:
            stack = []
        matched, line, column = _continued(line, stack)
        full = matched == len(stack)
        adjacent = (
            current is not None
            and current[0] == relpath
            and current[1] + len(current[2]) == number
        )
        # Whether a paragraph with text is the open tip of the containers this
        # line continued: only then may a marker interrupt it (CommonMark).
        tip = adjacent and current[4] in ("text", "item") and current[5] and full
        # Every marker on the line opens a container, and what follows it is
        # judged again against the new content column: the innermost one holds
        # the heading, the break or the text.
        fresh = []
        rest = line
        quotes_only = True  # the stored line drops quote marks, not item markers
        text, indent, inside = _block_start(rest, column)
        while inside:
            if text.startswith(">"):
                fresh.append((True, 0))
                rest, column = _after_quote_mark(text), 0
                if quotes_only:
                    line = rest
            elif _ONE_LINE_BLOCK.match(text) or _THEMATIC_BREAK.fullmatch(text):
                break
            else:
                item = _ITEM_START.match(text)
                if item is None:
                    break
                marker = _LIST_MARKER.match(text)
                assert marker is not None
                empty = not text[marker.end() :].strip()
                starts_one = item.group(1) is None or int(item.group(1)) == 1
                if tip and not fresh and (empty or not starts_one):
                    break
                column = _item_column(rest, indent)
                fresh.append((False, column))
                quotes_only = False
                # The marker takes the columns up to the content column and
                # the rest of the line keeps its own: five or more spaces after
                # the marker leave the line's text indented code (CommonMark).
                rest = " " * column + text[column - indent :]
            text, indent, inside = _block_start(rest, column)
        blank = not text
        breaks = inside and _THEMATIC_BREAK.fullmatch(text) is not None
        one_line = inside and _ONE_LINE_BLOCK.match(text) is not None
        para = adjacent and current[4] in ("text", "item") and not fresh
        holds = para and current[5]
        plain = not (blank or one_line or breaks)
        underline = (
            holds
            and current[4] in ("text", "item")
            and full
            and inside
            and _SETEXT_UNDERLINE.fullmatch(text) is not None
        )
        in_code = (
            adjacent
            and current[4] == "code"
            and not fresh
            and full
            and (blank or not inside)
        )
        # Plain text under a paragraph with text is its continuation, lazy
        # when a container it sits in is not continued. A blank line leaves
        # a blank-headed paragraph that the next line may continue, but the
        # text of 4 or more columns past it is indented code.
        continues = (
            underline or in_code or (para and plain and (holds or (inside and full)))
        )
        if not continues:
            if current is not None:
                out.append((current[0], current[1], "\n".join(current[2]), current[3]))
            if not blank and not inside:
                kind = "code"
            elif one_line or breaks:
                kind = "closed"
            elif fresh and not fresh[-1][0]:
                kind = "item"
            else:
                kind = "text"
            current, size = [relpath, number, [], [], kind, False], 0
        assert current is not None
        if not continues or full:
            stack = stack[:matched] + fresh
        current[3].append(size)
        current[2].append(line)
        current[5] = not blank
        if underline:
            current[4] = "closed"
        size += len(line) + 1
    if current is not None:
        out.append((current[0], current[1], "\n".join(current[2]), current[3]))
    return out


def code_spans(text):
    """The code spans of *text* as `(start, end, width)`, *end* past the
    closing run. A span opens at a backtick run and closes at the next run of
    exactly the same length, and may hold line breaks (CommonMark); an opener
    with no such closer is literal backticks. A backslash escapes the first
    backtick of an opener only: inside a span it is literal, so `C:\\` is a
    closed span (CommonMark: backslash escapes do not work in code spans)."""
    runs = [(run.start(), run.end()) for run in _BACKTICK_RUN.finditer(text)]
    spans = []
    index = 0
    while index < len(runs):
        start, end = runs[index]
        slashes = len(text[:start]) - len(text[:start].rstrip("\\"))
        if slashes % 2:
            start += 1
        if start == end:
            index += 1
            continue
        runs[index] = (start, end)
        width = end - start
        close = None
        for j in range(index + 1, len(runs)):
            if runs[j][1] - runs[j][0] == width:
                close = j
                break
        if close is None:
            index += 1
            continue
        spans.append((start, runs[close][1], width))
        index = close + 1
    return spans


def blank_code_spans(text):
    """*text* with every code span replaced by spaces, line breaks kept, so
    offsets are unchanged (`code_spans` says what a span is)."""
    blanked = list(text)
    for start, end, _width in code_spans(text):
        for at in range(start, end):
            if blanked[at] != "\n":
                blanked[at] = " "
    return "".join(blanked)


def _heading_slug(heading):
    """GitHub's anchor for a heading: the heading as RENDERED (code spans kept
    verbatim, link markup reduced to its text, emphasis markers dropped),
    lowercased, everything but word characters, spaces and hyphens removed,
    spaces to hyphens. Leading `#`s and optional closing `#`s are markup."""
    t = re.sub(r"^#{1,6}\s*", "", heading.strip())
    t = re.sub(r"\s*#+\s*$", "", t)
    spans = []

    def keep(m):
        spans.append(m.group(2))
        return "\x00%d\x00" % (len(spans) - 1)

    t = _INLINE_CODE.sub(keep, t)
    t = re.sub(r"!?\[([^\]]*)\]\([^)]*\)", r"\1", t)
    t = t.replace("*", "")
    t = re.sub(r"(?<!\w)_+(\S(?:.*?\S)?)_+(?!\w)", r"\1", t)
    t = re.sub(r"\x00(\d+)\x00", lambda m: spans[int(m.group(1))], t)
    t = re.sub(r"[^\w\- ]", "", t.lower())
    return t.replace(" ", "-")


def _markdown_headings(lines):
    """Yield (line, depth, text) from the shared scanner's visible Markdown lines."""
    start = _frontmatter_end(lines)
    body = lines[start:]
    for i, line in enumerate(body):
        m = _ATX_HEADING_ANY.fullmatch(line)
        if m:
            heading = re.sub(r"(?:^|[ \t]+)#+[ \t]*$", "", m.group(1) or "")
            marker = line.lstrip(" ")
            yield start + i + 1, len(marker) - len(marker.lstrip("#")), heading
        elif (
            line.strip()
            and not line.lstrip().startswith(("|", "#", "-", "=", ">", "*", "+"))
            and i + 1 < len(body)
            and _SETEXT_UNDERLINE.fullmatch(body[i + 1])
        ):
            depth = 1 if body[i + 1].lstrip().startswith("=") else 2
            yield start + i + 1, depth, line.strip()


def _anchors(text):
    """Every anchor a renderer would emit for `text`: ATX and setext headings
    (repeats numbered -1, -2) plus explicit `<a id=...>` / `<a name=...>`."""
    counts, anchors = {}, set()
    lines = _unfenced_lines(text)
    for _line, _depth, heading in _markdown_headings(lines):
        slug = _heading_slug(heading)
        n = counts.get(slug, 0)
        counts[slug] = n + 1
        anchors.add(slug if n == 0 else "%s-%d" % (slug, n))
    for line in lines[_frontmatter_end(lines) :]:
        anchors.update(_HTML_ANCHOR.findall(line))
    return anchors


def _numbered_sections(text, relpath="<document>"):
    """(section numbers, findings) for numbered headings outside fenced code."""
    found, findings = set(), []
    for lineno, line in enumerate(_unfenced_lines(text), 1):
        m = _NUMBERED_HEADING.match(line)
        if m:
            if _ASCII_NUMBER.fullmatch(m.group(1)):
                found.add(int(m.group(1)))
            else:
                findings.append(
                    "%s:%d: numbered section must match [0-9]{1,4} -- use one to four ASCII digits"
                    % (relpath, lineno)
                )
    return found, findings


def _sections_in_file(path):
    """Read section numbers and report each malformed heading once per run."""
    text = _read_text(os.path.join(ROOT, path), err)
    if text is None:
        return None
    sections, findings = _numbered_sections(text, path)
    for finding in findings:
        # Q may already have reported the heading before T or V reaches it.
        if finding not in errors:
            err(finding)
    return sections


def _resolve_link(base, path):
    """`path` as written in a doc under directory `base` -> a root-relative path
    ('' is the root), or None when it climbs above the repository."""
    joined = path.lstrip("/") if path.startswith("/") else posixpath.join(base, path)
    resolved = posixpath.normpath(joined)
    if resolved == ".." or resolved.startswith("../"):
        return None
    return "" if resolved == "." else resolved


def _link_findings(relpath, text, files, tree):
    errs = []
    base = posixpath.dirname(relpath)
    for lineno, line in enumerate(_prose_lines(text), 1):
        for m in _MD_LINK.finditer(line):
            target = m.group(1) if m.group(1) is not None else m.group(2)
            if _URL_SCHEME.match(target):
                continue
            path, _, fragment = target.partition("#")
            doc = relpath
            if path:
                doc = _resolve_link(base, unquote(path))
                if doc is None:
                    errs.append(
                        "%s:%d: link target '%s' escapes the repository -- point it "
                        "at a file that ships" % (relpath, lineno, target)
                    )
                    continue
                if doc and doc not in tree:
                    errs.append(
                        "%s:%d: link target '%s' does not exist (resolves to '%s') -- "
                        "fix the path, restore the file, or unlink the text"
                        % (relpath, lineno, target, doc)
                    )
                    continue
            if fragment and doc.endswith(".md") and doc in files:
                anchors = _anchors(files[doc])
                if fragment not in anchors:
                    shown = sorted(anchors)
                    listed = ", ".join(shown[:8]) + (", ..." if len(shown) > 8 else "")
                    errs.append(
                        "%s:%d: link anchor '#%s' matches no heading of %s (its "
                        "anchors: %s) -- fix the fragment or add the heading"
                        % (relpath, lineno, fragment, doc, listed or "none")
                    )
    return errs


def _citation_findings(relpath, text, files, tree, sections_of):
    errs = []
    base = posixpath.dirname(relpath)
    for m in _SECTION_CITE.finditer(text):
        lineno = text.count("\n", 0, m.start(2)) + 1
        if not _ASCII_NUMBER.fullmatch(m.group(2)):
            errs.append(
                "%s:%d: cited section must match [0-9]{1,4} -- use one to four ASCII digits"
                % (relpath, lineno)
            )
            continue
        named, number = m.group(1), int(m.group(2))
        cite = " ".join(m.group(0).split())
        doc = _CONVENTIONS_DOC
        if named:
            # Root-relative first (the house spelling), then as the citing
            # document's neighbour.
            doc = (
                named
                if named in tree
                else posixpath.normpath(posixpath.join(base, named))
            )
            if doc not in tree:
                errs.append(
                    "%s:%d: '%s' cites %s, which exists neither at the root nor "
                    "relative to %s/ -- name the document as it sits in the tree, "
                    "or restore it" % (relpath, lineno, cite, named, base or ".")
                )
                continue
        elif doc not in tree:
            errs.append(
                "%s:%d: bare '%s' cites %s (the default for an unnamed §), which "
                "does not exist -- name the document in front of the §, or "
                "restore %s" % (relpath, lineno, cite, doc, doc)
            )
            continue
        present = sections_of(doc)
        if present is None:
            errs.append(
                "%s:%d: '%s' cites %s, which this check could not read"
                % (relpath, lineno, cite, doc)
            )
        elif not present:
            errs.append(
                "%s:%d: '%s' cites %s, which has no numbered heading at all -- "
                "number its sections or drop the §" % (relpath, lineno, cite, doc)
            )
        elif number not in present:
            errs.append(
                "%s:%d: '%s' names no numbered section of %s (present: %s) -- "
                "renumber the citation"
                % (
                    relpath,
                    lineno,
                    cite,
                    doc,
                    ", ".join(str(n) for n in sorted(present)),
                )
            )
    return errs


def _crossref_findings(files, tree, scan=None):
    """files: {relpath: text} for every citing file, under EVERY name it has (a
    symlinked twin is registered twice so a link to either name resolves);
    tree: every path (file or directory, root-relative, '/'-separated) the
    walk saw; scan: the names to read references FROM, one per real file
    (default: all). -> error strings. Pure; the walk is check_Q's. Links are
    read from `.md` files only (a `.jinja` twin's rendered links are the
    generation tests' business); citations from every citing suffix."""
    errs = []
    cache = {}

    def sections_of(doc):
        if doc not in cache:
            text = files.get(doc)
            if text is None:
                cache[doc] = None
            else:
                cache[doc], findings = _numbered_sections(text, doc)
                errs.extend(findings)
        return cache[doc]

    for relpath in sorted(files if scan is None else scan):
        text = files[relpath]
        name = posixpath.basename(relpath)
        if name.endswith(".md"):
            errs.extend(_link_findings(relpath, text, files, tree))
        if name in _CITING_NAMES or name.endswith(_CITING_SUFFIXES):
            errs.extend(_citation_findings(relpath, text, files, tree, sections_of))
    return errs


def _changelog_heading_findings(files, manifest):
    """Refuse absent history and headings outside the configured depth grammar."""
    # The rule is owed where the project declares a heading grammar or keeps a
    # changelog, as check_Z is silent with neither a work_naming block nor a
    # plan doc: a refused manifest is already an error, and a tree with neither the block
    # nor the file (a test's toy tree) has no changelog to judge.
    if manifest is _REFUSED:
        return []
    declared = isinstance(manifest, dict) and "changelog" in manifest
    if not declared and "CHANGELOG.md" not in files:
        return []
    try:
        categories, unreleased, release = config_loader.changelog_headings(
            manifest, stream=io.StringIO()
        )
    except config_loader.ConfigError as exc:
        return list(exc.lines)
    if "CHANGELOG.md" not in files:
        return ["CHANGELOG.md:1: missing changelog -- restore its title and history"]
    findings = []
    headings = list(_markdown_headings(_unfenced_lines(files["CHANGELOG.md"])))
    titles = 0
    for line, depth, heading in headings:
        if depth == 1:
            titles += 1
            valid = titles == 1 and bool(heading)
        elif depth == 2:
            valid = heading == unreleased or release.fullmatch(heading) is not None
        elif depth == 3:
            valid = heading in categories
        else:
            valid = False
        if not valid:
            findings.append(
                "CHANGELOG.md:%d: invalid depth-%d heading %s -- use one title, "
                "configured releases and categories, and no deeper headings "
                "(changelog.headings)" % (line, depth, _quoted(heading))
            )
    if not titles:
        findings.append(
            "CHANGELOG.md:1: expected one depth-one title -- add the changelog title"
        )
    return findings


def check_Q():
    """ERROR on dead references or a changelog outside its configured heading grammar.
    Walks every citing file, registers its text under every name it has
    (CLAUDE.md and the AGENT.md it links to both resolve), reads references
    from each real file once (under its alphabetically first name), and
    records every path the walk saw so a link to a directory or a non-text
    file resolves without reading it."""
    files, tree, first_name = {}, set(), {}
    for dirpath, _, filenames in walk(ROOT):
        reldir = rel(dirpath).replace(os.sep, "/")
        if reldir != ".":
            tree.add(reldir)
        for f in filenames:
            full = os.path.join(dirpath, f)
            relp = f if reldir == "." else reldir + "/" + f
            tree.add(relp)
            if not (f in _CITING_NAMES or f.endswith(_CITING_SUFFIXES)):
                continue
            text = _read_text(full, err)  # present but undecodable: a gate defect
            if text is None:
                continue
            files[relp] = text
            real = os.path.realpath(full)
            if real not in first_name or relp < first_name[real]:
                first_name[real] = relp
    for m in _crossref_findings(files, tree, scan=set(first_name.values())):
        err(m)
    manifest = _read_json_config(os.path.join("config", "project.json"))
    if manifest is _NO_DATA:
        manifest = {}
    for finding in _changelog_heading_findings(files, manifest):
        err(finding)


# --- check_R: check catalogue parity ------------------------------------------
#
# docs/guides/deterministic-checks.md is the roster of every deterministic
# check: what runs, at which tier, wired how. A roster is only worth reading if
# it agrees with the triggers, and nothing held the two together: the catalogue
# listed `cdmon_sync.py --check` at the error tier for as long as it existed
# while `make check-all` never ran it. Six directions, one membership:
#   - every catalogued script exists;
#   - an error-tier row is reachable from `make check-all` (a gate nobody runs
#     is a claim);
#   - a report row is run by SOME make target (a report nobody runs is the
#     `make advise` precedent: documented, invoked by nothing);
#   - every script `check-all` reaches is catalogued;
#   - the hooks table and .pre-commit-config.yaml declare the same hook ids,
#     and neither exists without the other.
# Catalogued checks are `.py` paths; a check in another language is reached
# through a `.py` adapter, as CONVENTIONS §9 asks anyway.

_CATALOGUE_DOC = "docs/guides/deterministic-checks.md"
_PRECOMMIT_CONFIG = ".pre-commit-config.yaml"
_CHECK_ALL = "check-all"
_GATE_TIERS = ("error", "error*", "report")
_BACKTICKED = re.compile(r"`([^`]+)`")
_PY_SCRIPT = re.compile(r"(?<![\w./-])([\w./-]+\.py)\b")
_MAKE_RULE = re.compile(r"^([^\s:#=$]+)\s*:(?!=)([^#\n]*?)\s*(?:##.*)?$")
_MAKE_RECURSION = re.compile(
    r"\$[({]MAKE[)}]\s+(?:-\S+\s+)*([A-Za-z0-9_][A-Za-z0-9_.-]*)"
)
_TABLE_RULE = re.compile(r"^\|\s*:?-+")
_HOOK_ID = re.compile(r"^\s*-\s*id:\s*(\S+)", re.MULTILINE)


def _pipe_table(text, required_columns):
    """The first pipe table (outside fenced code) whose header carries every
    required column -> (header cells, lowercased; row cell lists), else None."""
    lines = _unfenced_lines(text)
    for i, line in enumerate(lines):
        if not line.startswith("|") or i + 1 >= len(lines):
            continue
        header = [c.strip().lower() for c in line.strip().strip("|").split("|")]
        if not all(col.lower() in header for col in required_columns):
            continue
        if not _TABLE_RULE.match(lines[i + 1]):
            continue
        rows = []
        for row in lines[i + 2 :]:
            if not row.startswith("|"):
                break
            rows.append([c.strip() for c in row.strip().strip("|").split("|")])
        return header, rows
    return None


def _make_rules(text):
    """{target: ([prerequisites], [recipe commands])} as make would read it:
    `\\`-continuations unfolded, blank and comment lines skipped, conditional
    directives transparent, `$(MAKE) target` in a recipe counted as an edge,
    `$(...)` prerequisites and the dotted special targets dropped. Recipe
    lines are kept as the shell sees them (see _recipe_command)."""
    rules, current = {}, None
    for line in _UNFOLD.sub(" ", text).split("\n"):
        if line.startswith("\t"):
            if current is not None:
                cmd = _recipe_command(line)
                if cmd:
                    rules[current][1].append(cmd)
                    rules[current][0].extend(_MAKE_RECURSION.findall(cmd))
            continue
        if (
            not line.strip()
            or line.lstrip().startswith("#")
            or _MAKE_CONDITIONAL.match(line)
        ):
            continue
        m = _MAKE_RULE.fullmatch(line)
        if not m or re.fullmatch(r"\.[A-Z_]+", m.group(1)):
            current = None
            continue
        current = m.group(1)
        prereqs = [x for x in m.group(2).split() if not x.startswith("$")]
        rules.setdefault(current, ([], []))[0].extend(prereqs)
    return rules


def _scripts_reachable_from(rules, target, unresolved=None):
    """Every `*.py` path a recipe command mentions, over `target`, its
    prerequisites and every goal of a `$(MAKE)` call in its recipe,
    transitively (a missing prerequisite is make's error, not this check's).
    A recipe can hold the goals a gate runs (`make verify` runs its goals
    through a driver's `$(MAKE)` line), so following prerequisites alone would
    shrink the set. A call this cannot follow is appended to *unresolved*
    when the caller passes a list."""
    seen, stack, scripts = set(), [target], set()
    while stack:
        t = stack.pop()
        if t in seen or t not in rules:
            continue
        seen.add(t)
        prereqs, recipe = rules[t]
        stack.extend(prereqs)
        for cmd in recipe:
            scripts.update(_PY_SCRIPT.findall(cmd))
            goals, cannot = _recursions(cmd)
            stack.extend(goals)
            if unresolved is not None:
                unresolved.extend(cannot)
    return scripts


def _catalogue_parity_findings(catalogue, makefile, precommit, tree):
    """catalogue / makefile / precommit: file text, or None when absent. tree:
    every file path (root-relative, '/'-separated). -> (errs, warns). Pure;
    the reads are check_R's. No catalogue is silent; a catalogue whose checks
    table cannot be read, no Makefile, or a Makefile with no `check-all`, is
    a stated WARN."""
    errs, warns = [], []
    if catalogue is None:
        return errs, warns
    table = _pipe_table(catalogue, ("Script", "Gate?"))
    if table is None:
        warns.append(
            "%s: catalogue parity unverified -- no checks table with 'Script' and "
            "'Gate?' columns this check can read" % _CATALOGUE_DOC
        )
        return errs, warns
    header, rows = table
    script_col, tier_col = header.index("script"), header.index("gate?")
    catalogued = {}
    for row in rows:
        if len(row) < len(header):
            errs.append(
                "%s: a checks-table row has %d cell(s) but the header has %d (row: "
                "%s) -- complete the row"
                % (_CATALOGUE_DOC, len(row), len(header), " | ".join(row))
            )
            continue
        m = _BACKTICKED.search(row[script_col])
        if not m:
            errs.append(
                "%s: a checks-table row names no script in backticks in its Script "
                "column (row: %s) -- name the script it catalogues"
                % (_CATALOGUE_DOC, " | ".join(row))
            )
            continue
        script, tier = m.group(1).split()[0], row[tier_col]
        if tier not in _GATE_TIERS:
            errs.append(
                "%s: the Gate? cell for %s is '%s', not one of %s -- pick the tier "
                "it actually runs at"
                % (_CATALOGUE_DOC, script, tier, ", ".join(_GATE_TIERS))
            )
        if script not in tree:
            errs.append(
                "%s: catalogue names %s, which does not exist -- drop the row or "
                "restore the script" % (_CATALOGUE_DOC, script)
            )
        catalogued[script] = tier
    if makefile is None:
        warns.append(
            "%s: catalogue parity unverified -- no Makefile, so which catalogued "
            "checks actually run cannot be known" % _CATALOGUE_DOC
        )
    else:
        rules = _make_rules(makefile)
        if _CHECK_ALL not in rules:
            warns.append(
                "Makefile: catalogue parity unverified -- no '%s' target, so which "
                "error-tier rows of %s run, and which scripts run uncatalogued, "
                "cannot be known" % (_CHECK_ALL, _CATALOGUE_DOC)
            )
        else:
            gated = _scripts_reachable_from(rules, _CHECK_ALL)
            anywhere = set()
            for target in rules:
                anywhere.update(_scripts_reachable_from(rules, target))
            for script in sorted(catalogued):
                tier = catalogued[script]
                if tier.startswith("error") and script not in gated:
                    errs.append(
                        "%s: catalogue claims %s gates at tier '%s' but 'make %s' "
                        "never runs it -- reach it from %s or change the row"
                        % (_CATALOGUE_DOC, script, tier, _CHECK_ALL, _CHECK_ALL)
                    )
                elif tier == "report" and script not in anywhere:
                    errs.append(
                        "%s: catalogue lists %s as a report but no make target runs "
                        "it -- wire it into a target or drop the row"
                        % (_CATALOGUE_DOC, script)
                    )
            errs.extend(
                "Makefile: 'make %s' runs %s, which the catalogue (%s) does not list "
                "-- add a row for it, or stop running it from %s"
                % (_CHECK_ALL, script, _CATALOGUE_DOC, _CHECK_ALL)
                for script in sorted(gated - set(catalogued))
            )
    hooks = _pipe_table(catalogue, ("Hook id", "Calls"))
    declared = set(_HOOK_ID.findall(precommit)) if precommit is not None else set()
    if hooks is None:
        if declared:
            errs.append(
                "%s: %s declares hook(s) %s but the catalogue has no hooks table "
                "('Hook id' / 'Calls') -- add one, so every trigger is catalogued"
                % (_CATALOGUE_DOC, _PRECOMMIT_CONFIG, ", ".join(sorted(declared)))
            )
        return errs, warns
    id_col = hooks[0].index("hook id")
    listed = set()
    for row in hooks[1]:
        if len(row) > id_col:
            listed.update(_BACKTICKED.findall(row[id_col]))
    if precommit is None:
        if listed:
            errs.append(
                "%s: the hooks table names %s but there is no %s -- restore the "
                "config or delete the table"
                % (
                    _CATALOGUE_DOC,
                    ", ".join("'%s'" % h for h in sorted(listed)),
                    _PRECOMMIT_CONFIG,
                )
            )
        return errs, warns
    errs.extend(
        "%s: hook '%s' is declared in %s but the hooks table omits it -- add a row for it"
        % (_CATALOGUE_DOC, hook, _PRECOMMIT_CONFIG)
        for hook in sorted(declared - listed)
    )
    errs.extend(
        "%s: the hooks table names '%s' but %s declares no such hook -- drop the "
        "row or declare the hook" % (_CATALOGUE_DOC, hook, _PRECOMMIT_CONFIG)
        for hook in sorted(listed - declared)
    )
    return errs, warns


def _optional_text(relpath):
    """A root file's text, None when absent; present-but-unreadable is an error
    (the check keyed on it would otherwise go dark)."""
    full = os.path.join(ROOT, relpath)
    return _read_text(full, err)


def check_R():
    """ERROR when the catalogue of deterministic checks and the triggers that
    run them (Makefile, .pre-commit-config.yaml) disagree on one membership.
    Silent when there is no catalogue; the shapes it cannot read are WARNs."""
    catalogue = _optional_text(_CATALOGUE_DOC)
    if catalogue is None:
        return
    tree = set()
    for dirpath, _, filenames in walk(ROOT):
        reldir = rel(dirpath).replace(os.sep, "/")
        for f in filenames:
            tree.add(f if reldir == "." else reldir + "/" + f)
    errs, warns_ = _catalogue_parity_findings(
        catalogue, _optional_text("Makefile"), _optional_text(_PRECOMMIT_CONFIG), tree
    )
    for m in errs:
        err(m)
    for m in warns_:
        warn(m)


# --- check_S: roster parity ---------------------------------------------------
#
# A README that says "## What ships here" is making a claim about its
# directory, and the claim rots the day a file is added or removed. Which
# READMEs are rosters is config/project.json `rosters.readmes`, a protected
# file an agent cannot edit: the heading is the roster's content, never its
# switch, so an edit that drops or renames the heading fails instead of
# silencing the check. A roster is held to the tree both ways, and every row
# must carry a `Not for` cell — what a reader must NOT reach for the member to
# do, naming the sibling that does. That cell is the discriminator a bare
# listing never states: the answer to "why are these two separate things?"

_ROSTER_HEADING = "What ships here"
_ROSTER_BOILERPLATE = {
    "README.md",
    "AGENT.md",
    "CLAUDE.md",
    "__init__.py",
    "__pycache__",
}
_EMPTY_CELLS = {"", "-", "—", "n/a", "none"}


def _roster_members(listing, isdir):
    """The members of a directory from its listing: everything but the labels,
    packaging, hidden entries, ignored dirs and `.jinja` template twins (keel-as-
    a-template metadata, check_N's business); a directory carries a slash."""
    members = set()
    for name in listing:
        if name in _ROSTER_BOILERPLATE or name in IGNORE_DIRS or name.startswith("."):
            continue
        if name.endswith((".pyc", _TWIN_SUFFIX)):
            continue
        members.add(name + "/" if isdir(name) else name)
    return members


def _roster_table(text):
    """The first pipe table under '## What ships here' and before the next
    `## ` heading -> (header, rows), or None when the heading is absent, or
    ([], []) when it is present with no table."""
    section = None
    for name, body in _sections(text):
        if name == _ROSTER_HEADING:
            section = body
            break
    if section is None:
        return None
    table = _pipe_table("\n".join(section), ())
    return table if table is not None else ([], [])


def _roster_findings(relpath, text, members):
    """relpath: the README; text: its text; members: the directory's members
    (dirs with a trailing slash). -> error strings. Silent without the heading."""
    table = _roster_table(text)
    if table is None:
        return []
    header, rows = table
    if not header:
        return [
            "%s: declares '## %s' but no table follows it -- list every member "
            "(CONVENTIONS §2)" % (relpath, _ROSTER_HEADING)
        ]
    errs = []
    if header[0] != "member":
        raw_header = [ln for ln in _sections(text) if ln[0] == _ROSTER_HEADING][0][1]
        raw_first = [ln for ln in raw_header if ln.startswith("|")][0]
        errs.append(
            "%s: the '## %s' table's first column must be 'Member' (got '%s') -- "
            "the roster reader keys on that name"
            % (
                relpath,
                _ROSTER_HEADING,
                raw_first.strip().strip("|").split("|")[0].strip(),
            )
        )
    not_for = header.index("not for") if "not for" in header else None
    if not_for is None:
        errs.append(
            "%s: the '## %s' table has no 'Not for' column -- every row must say "
            "what a reader must NOT reach for that member to do, naming the "
            "sibling that does" % (relpath, _ROSTER_HEADING)
        )
    named = {}
    plain = {m.rstrip("/") for m in members}
    for row in rows:
        if not row:
            continue
        m = _BACKTICKED.search(row[0])
        name = (m.group(1) if m else row[0]).strip().rstrip("/")
        if name in named:
            shown = name + "/" if name + "/" in members else name
            errs.append(
                "%s: '## %s' names '%s' twice -- one row per member"
                % (relpath, _ROSTER_HEADING, shown)
            )
            continue
        named[name] = row
        if name not in plain:
            errs.append(
                "%s: '## %s' names '%s', which is not a member of this directory "
                "-- drop the row, or check the spelling against the listing"
                % (relpath, _ROSTER_HEADING, (m.group(1) if m else row[0]).strip())
            )
        if not_for is not None:
            cell = row[not_for].strip() if len(row) > not_for else ""
            if cell.lower() in _EMPTY_CELLS:
                errs.append(
                    "%s: roster row '%s' has an empty 'Not for' cell -- say what a "
                    "reader must NOT reach for it to do, naming the sibling that "
                    "does" % (relpath, name)
                )
    for member in sorted(plain - set(named)):
        shown = member + "/" if member + "/" in members else member
        errs.append(
            "%s: '## %s' does not name %s -- add a row, or remove the member"
            % (relpath, _ROSTER_HEADING, shown)
        )
    return errs


def _roster_registry_findings(declared, headed, exists):
    """declared: the `rosters.readmes` list as read; headed: the set of
    ROOT-relative README paths whose text carries the roster heading; exists:
    path -> bool. -> error strings, one per entry that is not a README path,
    is listed twice or names no file, per listed README without the heading,
    and per headed README the list does not name."""
    errs = []
    listed = set()
    for entry in declared:
        if (
            not isinstance(entry, str)
            or not entry
            or entry.startswith("/")
            or "\\" in entry
            or ".." in entry.split("/")
            or entry.split("/")[-1] != "README.md"
        ):
            errs.append(
                "config/project.json: rosters.readmes entry %s is not a "
                "repo-relative path to a README.md" % _quoted(entry)
            )
            continue
        if entry in listed:
            errs.append(
                "config/project.json: rosters.readmes lists '%s' twice -- "
                "drop one" % _shown(entry)
            )
            continue
        listed.add(entry)
        if not exists(entry):
            errs.append(
                "config/project.json: rosters.readmes lists '%s', but there is "
                "no such file -- drop the entry, or restore the README" % _shown(entry)
            )
        elif entry not in headed:
            errs.append(
                "%s: rosters.readmes (config/project.json) lists it as a roster, "
                "but it has no '## %s' table -- restore the heading and its table; "
                "a roster stops being one only by a config edit"
                % (_shown(entry), _ROSTER_HEADING)
            )
    errs.extend(
        "%s: declares '## %s' but is not listed in config/project.json "
        "rosters.readmes -- add it there so the roster cannot be switched "
        "off by a README edit" % (path, _ROSTER_HEADING)
        for path in sorted(headed - listed)
    )
    return errs


def _declared_rosters():
    """config/project.json `rosters.readmes`, a list of README paths. An
    absent manifest, block or key lists nothing, so every headed README errors
    as unlisted: the check fails closed rather than going quiet. The block sits
    apart from `structure`, so copier update brings it without meeting a
    project's own `structure.extra_toplevel` edit. A refused manifest returns
    None because the registry cannot be judged."""
    manifest = _read_json_config(os.path.join("config", "project.json"))
    if manifest is _REFUSED:
        return None
    if not isinstance(manifest, dict):
        return []  # absent is silent here; headed READMEs still need listing
    block = _expect(manifest.get("rosters"), dict, "rosters", {})
    return _expect(block.get("readmes"), list, "rosters.readmes", [])


def check_S():
    """ERROR when a README config/project.json `rosters.readmes` lists
    disagrees with its directory or lacks the '## What ships here' table, when a
    row lacks its 'Not for' discriminator, or when a README carrying the heading
    is not listed."""
    headed = set()
    for dirpath, _, filenames in walk(ROOT):
        if "README.md" not in filenames:
            continue
        full = os.path.join(dirpath, "README.md")
        text = _read_text(full, err)
        if text is None or ("## " + _ROSTER_HEADING) not in text:
            continue
        headed.add(rel(full))
        members = _roster_members(
            _entries(dirpath), lambda n, d=dirpath: os.path.isdir(os.path.join(d, n))
        )
        for m in _roster_findings(rel(full), text, members):
            err(m)
    declared = _declared_rosters()
    if declared is None:
        return
    for m in _roster_registry_findings(
        declared,
        headed,
        lambda p: os.path.isfile(os.path.join(ROOT, p)),
    ):
        err(m)


# --- check_T: practice mechanisms resolve --------------------------------------
#
# config/practices.json says how each practice is enforced. `mechanism` is prose
# for a reader; `enforced_by` is the same claim in a closed grammar a check can
# resolve, so a practice cannot name a check id, script, test, make target
# or guide section that does not exist — the cdmon lesson, applied to the
# practices registry. ruff and mypy references are external tools' vocabularies
# and are accepted as written (the tools themselves reject an unknown code).

_MECHANISM_RE = re.compile(r"^(check|script|test|make|doc|ruff|mypy):(.+)$")
_MECHANISM_FORMS = "check:CHECK-<LETTER> | script:<path> | test:<path> | make:<target> | doc:<path>[ §N] | ruff:<CODE> | mypy:<flag>"


def _registered_check_ids(path=None):
    """Read the adjacent literal registry without importing the scripts package.

    An absent, unparsable or malformed registry is one error naming the file,
    reported once however many checks read it, and yields no ids, so every
    `check:` reference is then refused rather than passed."""
    if path is None:
        path = os.path.join(
            os.path.dirname(os.path.abspath(__file__)), "checks_data.py"
        )
    path = os.path.abspath(path)

    def refuse(why):
        if path not in _READ_REPORTED:
            _READ_REPORTED.add(path)
            err(
                "%s: %s; it must declare CHECKS as a literal list of rows "
                "that each carry an `id`" % (rel(path), why)
            )
        return set()

    if not os.path.isfile(path):
        return refuse("the check-id registry is missing")
    source = _read_text(path, err)
    if source is None:
        return set()  # The read failure is already an error, never a silent pass.
    try:
        for node in ast.parse(source, filename=path).body:
            if isinstance(node, ast.Assign) and any(
                isinstance(target, ast.Name) and target.id == "CHECKS"
                for target in node.targets
            ):
                return {row["id"] for row in ast.literal_eval(node.value)}
    except (SyntaxError, ValueError, TypeError, KeyError) as e:
        return refuse("the check-id registry is malformed (%s)" % e.__class__.__name__)
    return refuse("the check-id registry declares no literal CHECKS")


def _mechanism_parts(ref: object) -> Optional[Tuple[str, str]]:
    """A mechanism's form and whitespace-trimmed value, or None outside its grammar."""
    match = _MECHANISM_RE.fullmatch(ref) if isinstance(ref, str) else None
    return (match.group(1), match.group(2).strip()) if match else None


def _doc_target(value: str) -> Tuple[str, Optional[str]]:
    """A trimmed `doc:` value's path and section (None when it names no section)."""
    path, separator, section = value.partition(" §")
    return path, section if separator else None


def _doc_mechanism_parts(ref: object) -> Optional[Tuple[str, Optional[str]]]:
    """Return a doc mechanism's path and section (None if absent), or None for non-docs."""
    if not isinstance(ref, str) or not ref.startswith("doc:"):
        return None
    parts = _mechanism_parts(ref)
    # An invalid outer grammar must not hide a malformed section's CONFIG exit.
    return _doc_target(parts[1] if parts is not None else ref[len("doc:") :])


def _section_reason(ref: object) -> Optional[str]:
    """The section grammar fault using the mechanism reader's whitespace rule."""
    parts = _doc_mechanism_parts(ref)
    if parts is None:
        return None
    path, section = parts
    if section is not None and not _ASCII_NUMBER.fullmatch(section):
        return "claims %s §%s, which names no numbered section -- use [0-9]{1,4}" % (
            _shown(path),
            _shown(section),
        )
    return None


def _mechanism_grammar_reason(ref: object) -> str:
    """A grammar finding rendered without converting a raw practices member."""
    return "names '%s', which is not in the mechanism grammar (%s)" % (
        _shown(ref),
        _MECHANISM_FORMS,
    )


def _practice_id_reason(pid: object) -> Optional[str]:
    """Refuse a non-string practice id with one FAILURE finding, even if displayable."""
    if not isinstance(pid, str):
        return (
            "config/practices.json: practice id '%s' is not in the string grammar "
            "-- write a string id" % _shown(pid)
        )
    return None


def _practice_mechanism_finding(pid: str, reason: str) -> str:
    """The shared finding for a practice's malformed mechanism."""
    return "config/practices.json: practice '%s' enforced_by %s" % (
        _shown(pid),
        reason,
    )


def _mechanism_reason(ref, check_ids, tree, make_targets, sections_of):
    """Why `ref` does not name a real mechanism, as the clause that follows the
    claimant -- or None when it resolves. Shared with check_V so that "name the
    thing that proves this" has ONE grammar wherever the claim is made: a
    practice's `enforced_by`, a writer's `rerun_proof:`. Split out of
    _mechanism_findings rather than duplicated, because two graders of the same
    grammar drift and the drift is invisible until one of them is wrong."""
    section_reason = _section_reason(ref)
    if section_reason:
        return section_reason
    parts = _mechanism_parts(ref)
    if parts is None:
        return _mechanism_grammar_reason(ref)
    form, value = parts
    if form == "check":
        if re.fullmatch(r"[A-Z]", value):
            return "names '%s'; write check:CHECK-%s to cite its registry id" % (
                _shown(ref),
                value,
            )
        if value not in check_ids:
            return (
                "claims '%s', which scripts/checks_data.py CHECKS does not register"
                % _shown(ref)
            )
    elif form in ("script", "test"):
        if value not in tree:
            return "claims %s '%s', which does not exist" % (form, _shown(value))
    elif form == "make":
        if value not in make_targets:
            return "claims `make %s`, and the Makefile has no such target" % _shown(
                value
            )
    elif form == "doc":
        path, section = _doc_target(value)
        if path not in tree:
            return "claims doc '%s', which does not exist" % _shown(path)
        if section is not None:
            # _section_reason matched the same trimmed value before any read.
            present = sections_of(path)
            if present is None:
                return None  # A failed read cannot prove a section is absent.
            if int(section) not in present:
                return "claims %s §%s, and that document has no numbered section %s" % (
                    _shown(path),
                    _shown(section),
                    _shown(section),
                )
    return None


def _mechanism_findings(practices, check_ids, tree, make_targets, sections_of):
    """practices: the registry dict; check_ids: ids in scripts/checks_data.py
    CHECKS; tree: every file path; make_targets: the Makefile's rule names;
    sections_of(path) -> set of numbered sections or None. -> error strings."""
    errs = []
    entries = practices.get("practices") if isinstance(practices, dict) else None
    if not isinstance(entries, list):
        return errs
    for practice_index, entry in enumerate(entries):
        if not isinstance(entry, dict):
            continue
        pid = entry.get("id", "?")
        id_reason = _practice_id_reason(pid)
        if id_reason:
            errs.append(id_reason)
            continue
        refs = entry.get("enforced_by")
        if not isinstance(refs, list) or not refs:
            errs.append(
                "config/practices.json: practice '%s' has no `enforced_by` list -- name "
                "the mechanism(s) that enforce it (%s)"
                % (_shown(pid), _MECHANISM_FORMS)
            )
            continue
        for ref_index, ref in enumerate(refs):
            reason = _mechanism_reason(ref, check_ids, tree, make_targets, sections_of)
            if reason:
                finding = _practice_mechanism_finding(pid, reason)
                errs.append(finding)
                if _section_reason(ref):
                    _PRACTICE_SECTION_FAULTS[
                        ("config/practices.json", practice_index, ref_index)
                    ] = finding
    return errs


def check_T():
    """ERROR when a practice's `enforced_by` names a mechanism that does not exist.
    Non-string practice ids are refused with one FAILURE finding.
    Silent when there is no practices registry (a generated project may drop it)."""
    practices = _load_practices()
    if not practices:
        return
    check_ids = _registered_check_ids()
    tree = set()
    for dirpath, _, filenames in walk(ROOT):
        reldir = rel(dirpath).replace(os.sep, "/")
        for f in filenames:
            tree.add(f if reldir == "." else reldir + "/" + f)
    # A refused config cannot prove a reference's target or section absent.
    tree.update(path for path in JSON_CONFIGS if _read_json_config(path) is _REFUSED)
    makefile = _optional_text("Makefile")
    targets = set(_make_rules(makefile)) if makefile else set()

    for m in _mechanism_findings(
        practices, check_ids, tree, targets, _sections_in_file
    ):
        err(m)


# --- check_U: policy documents are reachable -----------------------------------
#
# A practice whose enforcement IS a document is only as real as the chance that
# somebody reads it. config/practices.json can name `doc:<path>` as a mechanism,
# and check_T proves that path exists -- but existing is not the same as being
# found. docs/guides/doc-style.md shipped as the canonical statement of how
# documentation is written here, cited by four practices, and was reachable from
# nothing an agent reads by default: not the root AGENT.md, not a document
# AGENT.md names, not a gate message. The rule was unenforceable in principle.
#
# So: every `doc:` mechanism must sit within ONE HOP of the root AGENT.md, the
# file always in an agent's context. Named there, or named in a document named
# there. One hop rather than direct, because AGENT.md is a rules file and not an
# index -- an agent told to open python-style.md is handed whatever it points at.
# Two hops is not discoverability, it is a treasure hunt.

_AGENT_RULES = "AGENT.md"
# A repository-relative markdown path as the house writes one, usually inside
# backticks. Bounded so `see foo.md.` and `a/b.md)` still yield the path.
_POLICY_PATH = re.compile(r"(?<![\w./-])([A-Za-z0-9_][\w./-]*\.md)(?![\w/])")


def _document_references(relpath, text, known):
    """Every path in `known` that this document names, by markdown link or by
    literal path, root-relative or relative to the document's own directory.

    Fenced code is an illustration and is not read. Inline code IS read: a
    backticked path is exactly how this repository names a document, so
    excluding it (as check_Q does for links) would miss every real reference.
    """
    base = posixpath.dirname(relpath)
    found = set()
    for line in _unfenced_lines(text):
        candidates = [
            m.group(1) if m.group(1) is not None else m.group(2)
            for m in _MD_LINK.finditer(line)
        ]
        candidates.extend(_POLICY_PATH.findall(line))
        for cand in candidates:
            if not cand or _URL_SCHEME.match(cand):
                continue
            path = cand.partition("#")[0]
            if not path:
                continue
            for resolved in (path.lstrip("/"), _resolve_link(base, path)):
                if resolved in known:
                    found.add(resolved)
    return found


def _policy_reachability_findings(practices, docs):
    """practices: the registry dict; docs: {relpath: text} for every markdown file.
    -> error strings, one per unreachable document (not one per citing practice:
    the fix is a single edit). Silent without a registry, without any `doc:`
    mechanism, or without a root AGENT.md to measure from. A `doc:` path that is
    not in the tree is check_T's finding, never reported twice here."""
    entries = practices.get("practices") if isinstance(practices, dict) else None
    if not isinstance(entries, list) or _AGENT_RULES not in docs:
        return []
    cited = {}
    errs = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        pid = entry.get("id", "?")
        id_reason = _practice_id_reason(pid)
        if id_reason:
            errs.append(id_reason)
            continue
        refs = entry.get("enforced_by")
        if not isinstance(refs, list):
            continue  # check_T reports the malformed mechanism list.
        for ref in refs:
            if not isinstance(ref, str):
                errs.append(
                    _practice_mechanism_finding(pid, _mechanism_grammar_reason(ref))
                )
                continue
            parts = _doc_mechanism_parts(ref)
            if parts is None or _section_reason(ref):
                # check_T owns a section fault; it cannot also prove reachability.
                continue
            path, _section = parts
            if path in docs:
                cited.setdefault(path, []).append(_shown(pid))
    if not cited:
        return errs
    known = set(docs)
    hop0 = _document_references(_AGENT_RULES, docs[_AGENT_RULES], known)
    reachable = set(hop0)
    for doc in sorted(hop0):
        reachable |= _document_references(doc, docs[doc], known)
    for path in sorted(cited):
        if path in reachable:
            continue
        errs.append(
            "config/practices.json: %s name%s %s as their mechanism, but no agent "
            "reads it -- %s does not name it, nor does any document %s names. Name "
            "it in %s, or in one it already names, or the practice cannot reach the "
            "agent it governs"
            % (
                ", ".join(sorted(cited[path])),
                "" if len(cited[path]) > 1 else "s",
                _shown(path),
                _AGENT_RULES,
                _AGENT_RULES,
                _AGENT_RULES,
            )
        )
    return errs


def check_U():
    """ERROR when a practice's `doc:` mechanism is more than one hop from the
    root AGENT.md. Silent without a practices registry or without AGENT.md."""
    practices = _load_practices()
    if not practices:
        return
    docs = {}
    for dirpath, _, filenames in walk(ROOT):
        reldir = rel(dirpath).replace(os.sep, "/")
        for f in filenames:
            if not f.endswith(".md"):
                continue
            text = _read_text(os.path.join(dirpath, f), err)
            if text is not None:
                docs[f if reldir == "." else reldir + "/" + f] = text
    for m in _policy_reachability_findings(practices, docs):
        if m not in errors:
            # Both readers reject non-string members; check_T already named it.
            err(m)


# --- check_V: a writer says what a second run does -----------------------------
#
# Every doer in this repository reaches a fixed point today -- generation, the
# corpus, the schemas, the static snapshot were each measured running twice and
# landing byte-identical. Nothing held them there. The property was a habit, and
# a habit is exactly what a generated project does not inherit: the tenth writer
# somebody adds downstream, six months from now, appends instead of rewrites, and
# the first anyone knows is a corpus that grows every CI run.
#
# So the obligation is placed where the author already is -- in the module's own
# gated header, next to `title:` and `summary:`. A module that writes says
# `effect: writes` (the CONVENTIONS §10 tool_effect vocabulary, reused rather
# than re-invented), says what a second run does (`rerun:`), and, if it claims
# the strong property, names the proof in the SAME closed grammar check_T holds
# `enforced_by` to.
#
# This is a gate rather than an advisory because the detection is exact, which it
# only became once the call's BASE was resolved: a detector keyed on the method
# name alone reads `text.replace(...)` as `os.replace(...)` and flags a third of
# the tree, and a check that cries wolf gets waived, not obeyed. Measured on this
# repo: 10 writers found, 0 false positives.
#
# What it cannot see, it says so about: a module that shells out to write is
# invisible to an AST, so `effect: writes` with no visible write is a WARN that
# reads 'unverified' -- never a quiet pass, and never an error either, because
# the honest declaration must not be the one that fails the build.

# The effect words and the rerun words are the module header owner file's
# (config/module_header/module-header.schema.json, `module_header.schema`),
# read into a _HeaderPolicy; this file holds neither list. The split that
# matters between the rerun words is between the claim and the two admissions:
# `fixed-point` asserts something provable and must name its proof; `append-only`
# and `unsafe` assert nothing, so demanding a proof of them would only push an
# honest author toward the flattering word. Which word needs the proof is this
# check's rule, not the file's.
_RERUN_NEEDING_PROOF = "fixed-point"
# Filesystem mutation reached through a module: `os.rename`, never `str.replace`.
_OS_WRITES = frozenset(
    (
        "makedirs",
        "mkdir",
        "remove",
        "removedirs",
        "rmdir",
        "rename",
        "renames",
        "replace",
        "symlink",
        "link",
        "unlink",
        "truncate",
        "chmod",
        "mknod",
    )
)
_SHUTIL_WRITES = frozenset(
    (
        "rmtree",
        "copy",
        "copy2",
        "copyfile",
        "copytree",
        "copymode",
        "move",
        "make_archive",
    )
)
# Methods that exist on pathlib.Path and mutate. Counted only on a literal
# `Path(...)` receiver: `out.write_text(...)` could be anything, and a guess
# there is the same false positive the qualified rule exists to avoid.
_PATH_WRITES = frozenset(
    (
        "write_text",
        "write_bytes",
        "touch",
        "mkdir",
        "unlink",
        "rmdir",
        "rename",
        "replace",
        "symlink_to",
        "hardlink_to",
        "chmod",
    )
)
_QUALIFIED_WRITES = {"os": _OS_WRITES, "shutil": _SHUTIL_WRITES}


def _literal_str(node):
    """The str a literal node holds, else None. Handles BOTH ast.Str (the 3.6
    pre-commit interpreter, where this file must still run) and ast.Constant
    (3.8+); reading only one of them is how a detector silently finds nothing on
    the very interpreter the gate runs under."""
    if node.__class__.__name__ == "Str":  # 3.6/3.7; removed as a name in 3.12
        return node.s
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return node.value
    return None


def _is_scalar_literal(node):
    """True for a literal constant node: a string, bytes, number, bool, None or
    `...`. Tested by class name because 3.6 spells these Str/Bytes/Num/
    NameConstant/Ellipsis, 3.8+ spells them Constant, and the old names stop
    existing as ast attributes in 3.14."""
    return node.__class__.__name__ in (
        "Constant",
        "Str",
        "Bytes",
        "Num",
        "NameConstant",
        "Ellipsis",
    )


def _call_base(func):
    """Dotted receiver of an attribute call: `os.path.join` -> 'os.path'. Empty
    when the receiver is not a plain dotted name (a call, a subscript, self)."""
    parts = []
    node = func.value
    while isinstance(node, ast.Attribute):
        parts.append(node.attr)
        node = node.value
    if isinstance(node, ast.Name):
        parts.append(node.id)
        parts.reverse()
        return ".".join(parts)
    return ""


def _write_sites(tree):
    """Every filesystem write an AST proves, as sorted (lineno, what) pairs.

    Exact by construction: a call counts only when the thing being called is
    resolvable to a writing API -- builtin `open` in a mutating mode, a call on
    the `os`/`shutil` module, or a method on a literal `Path(...)`. An
    unresolvable receiver counts as nothing, which is the deliberate trade: this
    UNDER-reports (a write behind `subprocess`, or through an aliased import) and
    never over-reports, because a gate that fires on correct code is a gate that
    gets turned off.
    """
    sites = []
    for node in ast.walk(tree):
        if not isinstance(node, ast.Call):
            continue
        func = node.func
        if isinstance(func, ast.Name) and func.id == "open":
            mode, given = "", False
            if len(node.args) > 1:
                given = True
                mode = _literal_str(node.args[1]) or ""
                if _literal_str(node.args[1]) is None:
                    sites.append((node.lineno, "open(<computed>)"))
                    continue
            for kw in node.keywords:
                if kw.arg != "mode":
                    continue
                given = True
                lit = _literal_str(kw.value)
                if lit is None:
                    sites.append((node.lineno, "open(<computed>)"))
                    mode = ""
                    break
                mode = lit
            else:
                if given and any(c in mode for c in "wax+"):
                    sites.append((node.lineno, "open(%r)" % mode))
            continue
        if not isinstance(func, ast.Attribute):
            continue
        base = _call_base(func)
        if base in _QUALIFIED_WRITES and func.attr in _QUALIFIED_WRITES[base]:
            sites.append((node.lineno, "%s.%s" % (base, func.attr)))
        elif (
            func.attr in _PATH_WRITES
            and isinstance(func.value, ast.Call)
            and isinstance(func.value.func, ast.Name)
            and func.value.func.id == "Path"
        ):
            sites.append((node.lineno, "Path().%s" % func.attr))
    sites.sort()
    return sites


def _declaration_findings(relpath, meta, sites, mechanism_reason, policy):
    """(errors, warnings) for one file's `effect:`/`rerun:`/`rerun_proof:`
    fields *meta*. *sites* is the sorted (lineno, what) writes a detector
    proved, or None for a language no detector reads: there an unstated
    effect is an error, because silence would pass a write nobody can see,
    and a declared write is never warned unverified, because nothing could
    verify it. *mechanism_reason* maps a proof to why it does not resolve,
    or to "" when it does. *policy* holds the effect and rerun words."""
    errs, warns_ = [], []
    effect = meta.get("effect", "")
    rerun = meta.get("rerun", "")
    proof = meta.get("rerun_proof", "")
    if effect and effect not in policy.effects:
        errs.append(
            "%s: `effect: %s` is not one of %s -- the CONVENTIONS §10 "
            "tool_effect vocabulary, one word for what a unit does to the world"
            % (relpath, effect, "/".join(policy.effects))
        )
        return errs, warns_
    if sites is None and not effect:
        errs.append(
            "%s: states no `effect:` -- no detector reads shell, so its header "
            "is the one place a reader learns whether it writes: add `# effect:` "
            "(%s), and for `writes` a `# rerun:` (docs/guides/idempotency.md)"
            % (relpath, "/".join(policy.effects))
        )
        return errs, warns_
    if effect != "writes":
        if sites:
            lineno, what = sites[0]
            errs.append(
                "%s:%d: writes to the filesystem (%s) but its header %s -- add "
                "`effect: writes` and a `rerun:` saying what a second run does, "
                "so nobody has to read the body to find out "
                "(docs/guides/idempotency.md)"
                % (
                    relpath,
                    lineno,
                    what,
                    "says `effect: %s`" % effect if effect else "does not say so",
                )
            )
        elif rerun or proof:
            errs.append(
                "%s: declares `rerun:`/`rerun_proof:` without `effect: writes` "
                "-- a statement about a second run of something that never "
                "claims to write the first time" % relpath
            )
        return errs, warns_
    if sites is not None and not sites:
        warns_.append(
            "%s: declares `effect: writes`, and no write is visible in its "
            "source -- unverified, not disproven (a write behind subprocess "
            "reads this way; so does a header left behind by a removed write)" % relpath
        )
    if not rerun:
        errs.append(
            "%s: declares `effect: writes` with no `rerun:` -- say what a "
            "second run does (%s); an unstated one is the assumption every "
            "caller makes and nobody checked (docs/guides/idempotency.md)"
            % (relpath, "/".join(policy.reruns))
        )
        return errs, warns_
    if rerun not in policy.reruns:
        errs.append(
            "%s: `rerun: %s` is not one of %s"
            % (relpath, rerun, "/".join(policy.reruns))
        )
        return errs, warns_
    if rerun != _RERUN_NEEDING_PROOF:
        return errs, warns_
    if not proof:
        errs.append(
            "%s: claims `rerun: %s` and names no `rerun_proof:` -- the strong "
            "claim is the one that needs evidence (%s)"
            % (relpath, _RERUN_NEEDING_PROOF, _MECHANISM_FORMS)
        )
        return errs, warns_
    reason = mechanism_reason(proof)
    if reason:
        errs.append("%s: its `rerun_proof:` %s" % (relpath, reason))
    return errs, warns_


def _effect_declaration_findings(
    modules, check_ids, tree, make_targets, sections_of, policy
):
    """modules: {relpath: source}; the rest as _mechanism_reason takes them, and
    *policy* the module header owner file's. -> (errors, warnings). Pure; the walk is check_V's.

    Unparseable sources and modules with no docstring are skipped -- check_D
    (through _parse_python) and check_O respectively already own those, and a
    second report is noise.
    """

    def reason(proof):
        return _mechanism_reason(proof, check_ids, tree, make_targets, sections_of)

    errs, warns_ = [], []
    for relpath in sorted(modules):
        try:
            parsed = ast.parse(modules[relpath], filename=relpath)
        except UNPARSEABLE:  # noqa: DROP001 -- check_D's _parse_python reports a parse failure over the same roots
            continue
        doc = ast.get_docstring(parsed)
        if not doc:
            continue
        e_, w_ = _declaration_findings(
            relpath, _module_meta(doc, policy), _write_sites(parsed), reason, policy
        )
        errs += e_
        warns_ += w_
    return errs, warns_


def _shell_effect_findings(scripts, check_ids, tree, make_targets, sections_of, policy):
    """scripts: {relpath: shell source} -> (errors, warnings), the module
    rules read from the header _shell_header finds, with no write detector
    (_declaration_findings' sites None). Pure; the walk is check_V's. A
    file with no header is check_O's to report."""

    def reason(proof):
        return _mechanism_reason(proof, check_ids, tree, make_targets, sections_of)

    errs, warns_ = [], []
    for relpath in sorted(scripts):
        block = _shell_header(scripts[relpath])
        if block is None:
            continue
        e_, w_ = _declaration_findings(
            relpath, _module_meta(block, policy), None, reason, policy
        )
        errs += e_
        warns_ += w_
    return errs, warns_


def check_V():
    """ERROR when a module that writes to the filesystem does not declare it
    (`effect: writes`), does not say what a second run does (`rerun:`), or claims
    `rerun: fixed-point` without naming a proof that resolves. WARN when a module
    declares a write this check cannot see. A shell script (scripts/shell_gate.py
    `kind`) is held to the same fields in its opening comment block, and must
    state its `effect:`, because no detector reads shell. Silent over `tests/`
    and over shell tests. The effect and rerun words come from the module header
    owner file, `module_header.schema`, read once and only when the walk meets a
    module; an unusable one is a single error and nothing is judged."""
    modules = {}
    for wroot in WRITER_ROOTS:
        base = os.path.join(ROOT, wroot)
        if not os.path.isdir(base):
            continue
        for dirpath, _, filenames in walk(base):
            for f in filenames:
                if not f.endswith(".py"):
                    continue
                try:
                    with open(os.path.join(dirpath, f), encoding="utf-8-sig") as fh:
                        modules[rel(os.path.join(dirpath, f))] = fh.read()
                except UNREADABLE:  # noqa: DROP001 -- check_D's _parse_python reports an unreadable file over the same roots
                    continue
    check_ids = _registered_check_ids()
    tree = set()
    for dirpath, _, filenames in walk(ROOT):
        reldir = rel(dirpath).replace(os.sep, "/")
        for f in filenames:
            tree.add(f if reldir == "." else reldir + "/" + f)
    # A refused config cannot prove a reference's target or section absent.
    tree.update(path for path in JSON_CONFIGS if _read_json_config(path) is _REFUSED)
    makefile = _optional_text("Makefile")
    targets = set(_make_rules(makefile)) if makefile else set()
    # A refused shell block is check_O's error; here it leaves no file to read.
    shell, _ = _shell_files(WRITER_ROOTS)
    if not modules and not any(k == shell_gate.SCRIPT for k in shell.values()):
        return  # no module to judge, so the owner file is not read
    policy = _header_policy_for_check()
    if policy is None:
        return

    errs, warns_ = _effect_declaration_findings(
        modules, check_ids, tree, targets, _sections_in_file, policy
    )
    scripts = {}
    for relpath in sorted(shell):
        if shell[relpath] != shell_gate.SCRIPT:
            continue
        text = _read_text(os.path.join(ROOT, relpath), err)
        if text is not None:
            scripts[relpath] = text
    sh_errs, sh_warns = _shell_effect_findings(
        scripts, check_ids, tree, targets, _sections_in_file, policy
    )
    for m in errs + sh_errs:
        err(m)
    for m in warns_ + sh_warns:
        warn(m)


# --- check_W: every make target declares its effect ----------------------------
#
# A make target is a doer an agent runs by name, and nothing about the name says
# whether it reads, rewrites the tree, spends money or changes shared state. The
# label is that statement, written where `make help` shows it, in a closed
# vocabulary ordered by reach (docs/adr/keel/K-0011-make-target-effect-labels.md):
#   [local]  this machine only; writes nothing git would list
#   [tree]   rewrites files in the working tree
#   [read]   reads a remote service
#   [cost]   spends money
#   [write]  changes shared remote state; refused under CI and gate runs
# check_W holds the static half: the grammar, a composite's cover of what it
# reaches, the write guard, the policy, and (opt-in) area makefiles. The runtime
# half -- a label is a claim only running the target can test -- is
# tests/integration/test_make_target_effects.py, through scripts/run_make_target.py.

EFFECT_MEANINGS = (
    ("local", "this machine only; writes nothing git would list"),
    ("tree", "rewrites files in the working tree"),
    ("read", "reads a remote service"),
    ("cost", "spends money"),
    ("write", "changes shared remote state; refused under CI and gate runs"),
)
EFFECT_LABELS = tuple(word for word, _ in EFFECT_MEANINGS)

_POLICY_BLOCK = "make_targets"
_POLICY_KEYS = (
    "unattended_vars",
    "gate_runner_var",
    "gate_effects",
    "write_shapes",
    "area_dir",
    "effect_proof_skip",
    "effect_proof_kept_dirs",
    "write_shape_exempt",
    "empty_test_selections",
    "gate_vars",
)
# The gate runner's limits: optional, since scripts/config_loader.py KEYS gives
# each its type and default, but known, so a typo is still an unknown key.
_POLICY_OPTIONAL_KEYS = ("gate_timeout_seconds", "gate_stop_grace_seconds")
# make's own control variables and the guard: a gate run that let a caller set
# one could load a makefile nobody labelled (MAKEFILES), pass flags (MAKEFLAGS,
# MFLAGS), swap the shell or make itself, or empty the guard, so gate_vars may
# never name one. These are GNU make's names, not a project fact.
_RESERVED_MAKE_VARS = (
    "GNUMAKEFLAGS",
    "MAKE",
    "MAKECMDGOALS",
    "MAKEFILES",
    "MAKEFILE_LIST",
    "MAKEFLAGS",
    "MAKELEVEL",
    "MAKEOVERRIDES",
    "MAKESHELL",
    "MAKE_RESTARTS",
    "MFLAGS",
    "SHELL",
    "VPATH",
)
# A gate run proves read-only-ness, so it may never run what rewrites the tree or
# shared state, and it must be able to run a target that only reads locally.
_GATE_MUST_HOLD = "local"
_GATE_MUST_NOT_HOLD = ("tree", "write")
_MAKE_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
# A pytest marker a test tier selects with `-m`: one bare identifier. An
# expression (`smoke and not slow`) is a selection too, but never a declarable one.
_MARKER_NAME = re.compile(r"^[A-Za-z_][A-Za-z0-9_]*$")
_WRITE_SHAPE = re.compile(r"^-[a-z0-9][a-z0-9-]*$")
_AREA_DIR_NAME = re.compile(r"^[A-Za-z0-9_][A-Za-z0-9_.-]*$")
# An environment variable the effect sweep keeps beside its sandbox HOME: an
# upper-case name, as the XDG base-dir variables are.
_KEPT_DIR_NAME = re.compile(r"^[A-Z_][A-Z0-9_]*$")
# The variable the sweep replaces with a fresh empty directory: keeping it would
# undo the sandbox. POSIX's name for the home directory, not a project fact.
_SANDBOXED_HOME = "HOME"
_KEBAB = re.compile(r"^[a-z0-9]+(?:-[a-z0-9]+)*$")
AREA_HEADER = re.compile(r"^##@\s+(\S+)(?:\s+(.*?))?\s*$")
# The guard's name is the contract between the Makefile and this check, as
# `help` is check_P's: the ADR names it, the Makefile defines it.
_GUARD_NAME = "WRITE_GUARD"
_GUARD_CALLS = ("$(WRITE_GUARD)", "${WRITE_GUARD}")
# A guard reference anywhere in a recipe command: make expands it wherever it
# sits, so `$(WRITE_GUARD) && cmd` or a trailing blank still runs the guard
# (measured: `make look RALPH=1` -> `refusing look`, rc 2). The `$$` pairs in
# front are make's escape for a literal `$`, so `$$(WRITE_GUARD)` is text.
_GUARD_REF = re.compile(r"(?:^|[^$])(?:\$\$)*\$(?:\(WRITE_GUARD\)|\{WRITE_GUARD\})")
_GUARD_DEF = re.compile(
    r"^\s*(?:override\s+)?WRITE_GUARD\s*[:?]?=\s*(.*?)\s*$", re.MULTILINE
)
_GUARD_EXIT = re.compile(r"\bexit\s+1\b")
# make strips `@`, `-`, `+` and blanks from the front of a recipe line, after
# expansion; `-` makes it carry on past a failure, so a guard behind one refuses
# and the recipe runs anyway (measured: `Error 1 (ignored)`, rc 0).
_RECIPE_PREFIX = re.compile(r"^[@+\- \t]*")
# A variable reference in a shell condition: $(X), ${X}, $$X, $${X}.
_VAR_REF = re.compile(
    r"\$(?:\(([A-Za-z_][A-Za-z0-9_]*)\)|\{([A-Za-z_][A-Za-z0-9_]*)\}"
    r"|\$\{([A-Za-z_][A-Za-z0-9_]*)\}|\$([A-Za-z_][A-Za-z0-9_]*))"
)
_GUARD_THEN = re.compile(r"\bthen\b")
_RULE_HEAD = re.compile(r"^([^:#=\t][^:#=]*?)\s*(::?)(?!=)(.*)$")
_TARGET_VAR = re.compile(
    r"^\s*(?:(?:export|override|private)\s+)*[A-Za-z_][A-Za-z0-9_.-]*\s*[:?+!]?="
)
_SPECIAL_TARGET = re.compile(r"^\.[A-Z_]+$")
# The make-level clause a guard definition opens with. Under -i, --ignore-errors,
# MAKEFLAGS=i or a bare `.IGNORE:` make ignores the shell's `exit 1` and runs the
# write (measured: `Error 1 (ignored)`, rc 0); each puts `i` in the first word of
# MAKEFLAGS, and `$(error)` stops make whatever its flags, because make expands
# the recipe before its first line runs. The `-` in front of MAKEFLAGS is the GNU
# make manual's "Testing Flags" idiom: without it a long option such as
# --no-print-directory would read as the i flag. The message is the project's.
_GUARD_IGNORE_CLAUSE = "$(if $(findstring i,$(firstword -$(MAKEFLAGS))),$(error "
# The special target that ignores recipe errors. `.IGNORE: <target>` does so
# without touching MAKEFLAGS (measured: the write ran, rc 0), so the clause above
# cannot see it and check_W refuses the rule itself.
_IGNORE_TARGET = ".IGNORE"
_RECURSE = re.compile(r"\$[({]MAKE[)}]")
# make flags that consume the next word, and those that point make somewhere
# this check cannot follow (another directory or another makefile).
_FLAGS_WITH_ARG = ("-I", "-o", "-W", "--include-dir", "--old-file", "--what-if")
_FLAGS_ELSEWHERE = ("-C", "-f", "--file", "--directory", "--makefile")
_SHELL_STOP = re.compile(r";|&&|\|\||\|")

MakeRule = collections.namedtuple(
    "MakeRule",
    "target help prereqs recursions unresolved recipe first_recipe lineno first_prefix",
)


def parse_effect_labels(help_):
    """A `## ` help string -> (labels, text, None), or (None, help, problem).

    labels is the tuple of words in the opening `[...]`, text what follows it.
    The problem is one sentence fragment naming what is wrong, worded to follow
    a target name ("`check` has no effect label ...")."""
    vocab = ", ".join(EFFECT_LABELS)
    help_ = (help_ or "").strip()
    if not help_.startswith("["):
        return (
            None,
            help_,
            "has no effect label -- open its `## ` help with one of [%s] "
            "(comma-separated, in that order; docs/adr/keel/K-0011-make-target-effect-labels.md)"
            % vocab.replace(", ", "], ["),
        )
    close = help_.find("]")
    if close < 0:
        return (
            None,
            help_,
            "has no effect label -- the `[` opening its help is never closed",
        )
    inner, rest = help_[1:close], help_[close + 1 :].strip()
    if not inner:
        return (
            None,
            help_,
            "has an empty effect label `[]` -- name its effect from %s" % vocab,
        )
    words = inner.split(",")
    for word in words:
        if word not in EFFECT_LABELS:
            return (
                None,
                help_,
                "'%s' is not an effect label (the vocabulary is %s, comma-separated "
                "with no spaces)" % (word, vocab),
            )
    for word in words:
        if words.count(word) > 1:
            return None, help_, "effect label [%s] names `%s` twice" % (inner, word)
    if "local" in words and len(words) > 1:
        return (
            None,
            help_,
            "effect label [%s]: `local` stands alone -- it says nothing leaves this "
            "machine, so drop it beside a wider word" % inner,
        )
    ordered = sorted(words, key=EFFECT_LABELS.index)
    if words != ordered:
        return (
            None,
            help_,
            "effect label [%s] is not in canonical order -- write [%s]"
            % (inner, ",".join(ordered)),
        )
    if rest.startswith("["):
        end = rest.find("]")
        second = rest[1:end] if end > 0 else ""
        if second and all(w.strip() in EFFECT_LABELS for w in second.split(",")):
            return (
                None,
                help_,
                "carries a second effect label `[%s]` -- write one label holding "
                "every word, [%s]" % (second, ",".join(words + [second])),
            )
    return tuple(words), rest, None


def _make_words(text):
    """Whitespace-separated words, a `$(...)`/`${...}` reference kept whole."""
    words, cur, depth = [], "", 0
    i = 0
    while i < len(text):
        ch = text[i]
        if ch == "$" and i + 1 < len(text) and text[i + 1] in "({":
            depth += 1
            cur += text[i : i + 2]
            i += 2
            continue
        if depth and ch in ")}":
            depth -= 1
        if ch.isspace() and not depth:
            if cur:
                words.append(cur)
            cur = ""
        else:
            cur += ch
        i += 1
    if cur:
        words.append(cur)
    return words


def _recursions(cmd):
    """([targets], [unresolved]) for every `$(MAKE)` call in one recipe command.

    A flag or NAME=VALUE is skipped; a call that changes directory or makefile,
    or names its goal through a variable, is unresolved -- this check cannot see
    what it runs, so it says so rather than assume nothing."""
    targets, unresolved = [], []
    for m in _RECURSE.finditer(cmd):
        call = _SHELL_STOP.split(cmd[m.end() :], 1)[0]
        goals, skip_next, elsewhere = [], False, False
        for word in _make_words(call):
            word = word.strip("'\"")
            if "$(" not in word and "${" not in word:
                word = word.rstrip(")")
            if not word or word.isdigit():
                continue  # a `-j 4` count, or a subshell's closing parenthesis
            if skip_next:
                skip_next = False
                continue
            if word.startswith("-"):
                flag = word.split("=", 1)[0]
                if flag in _FLAGS_ELSEWHERE or (
                    word[:2] in ("-C", "-f") and not word.startswith("--")
                ):
                    elsewhere = True
                    break
                if flag in _FLAGS_WITH_ARG and "=" not in word:
                    skip_next = True
                continue
            if "=" in word.split("$", 1)[0]:
                continue
            goals.append(word)
        if elsewhere:
            unresolved.append((m.group(0) + call).strip())
            continue
        if not goals:
            unresolved.append("%s (its default goal)" % m.group(0))
        for goal in goals:
            (unresolved if goal.startswith("$") else targets).append(goal)
    return targets, unresolved


def make_target_rules(text, specials=None):
    """Every explicit rule in one makefile's text, as MakeRule records in order.

    Reads what make reads: `\\`-continuations joined (lineno is the rule's first
    physical line), `define`...`endef` bodies, assignments, target-specific
    variables, pattern rules, `$`-named and dotted special targets skipped, one
    record per target on a multi-target line. help is the text after `## `
    (None without one); prereqs drops order-only `|` and moves `$`-references to
    unresolved; recursions are the goals of `$(MAKE)` calls in the recipe.
    A list passed as specials receives (name, lineno) for each dotted special
    target the records skip."""
    lines = text.split("\n")
    rules, current, define_depth, i = [], [], 0, 0
    while i < len(lines):
        start = i
        line = lines[i]
        while line.endswith("\\") and i + 1 < len(lines):
            i += 1
            line = line[:-1].rstrip(" \t") + " " + lines[i].lstrip(" \t")
        i += 1
        stripped = line.strip()
        if define_depth:
            if re.match(r"^\s*(?:override\s+|export\s+)?define\b", line):
                define_depth += 1
            elif re.match(r"^\s*endef\b", line):
                define_depth -= 1
            continue
        if line.startswith("\t"):
            if not current:
                continue
            cmd = _recipe_command(line)
            if not cmd:
                continue
            found, opaque = _recursions(cmd)
            prefix = _RECIPE_PREFIX.match(line.lstrip("\t ")).group(0)
            for rec in current:
                if not rec["recipe"]:
                    rec["first_prefix"] = prefix.replace(" ", "").replace("\t", "")
                rec["recipe"].append(cmd)
                rec["recursions"].extend(found)
                rec["unresolved"].extend(opaque)
            continue
        if (
            not stripped
            or stripped.startswith("#")
            or _MAKE_CONDITIONAL.match(stripped)
        ):
            continue
        if re.match(r"^\s*(?:override\s+|export\s+)?define\b", line):
            define_depth, current = 1, []
            continue
        m = _RULE_HEAD.fullmatch(line)
        if not m:
            current = []
            continue
        names, rest = _make_words(m.group(1)), m.group(3)
        hash_at = rest.find("#")
        body = rest if hash_at < 0 else rest[:hash_at]
        help_ = None
        if hash_at >= 0:
            hm = re.match(r"##(?:\s+(.*)|\s*$)", rest[hash_at:])
            if hm:
                help_ = (hm.group(1) or "").strip()
        if (
            _TARGET_VAR.match(body)
            or "%" in m.group(1)
            or ("%" in body and ":" in body)
        ):
            current = []
            continue
        prereqs, unresolved = [], []
        for word in _make_words(body):
            if word == "|":
                continue
            (unresolved if word.startswith("$") else prereqs).append(word)
        current = []
        for name in names:
            if _SPECIAL_TARGET.fullmatch(name) and specials is not None:
                specials.append((name, start + 1))
            if name.startswith("$") or _SPECIAL_TARGET.fullmatch(name):
                continue
            rec = {
                "target": name,
                "help": help_,
                "prereqs": list(prereqs),
                "recursions": [],
                "unresolved": list(unresolved),
                "recipe": [],
                "lineno": start + 1,
                "first_prefix": "",
            }
            current.append(rec)
            rules.append(rec)
    return [
        MakeRule(
            r["target"],
            r["help"],
            r["prereqs"],
            r["recursions"],
            r["unresolved"],
            r["recipe"],
            r["recipe"][0] if r["recipe"] else None,
            r["lineno"],
            r["first_prefix"],
        )
        for r in rules
    ]


def walk_makefiles(root, warn_, err_=None):
    """[(relpath, text)]: `Makefile` under root, then every makefile an
    `include`/`-include`/`sinclude` line names, depth-first in the order make
    reads them (what `$(MAKEFILE_LIST)` holds). An include named through a
    variable or wildcard, and a required include naming no file, go to warn_;
    an unreadable makefile goes to err_ (default warn_). An absent optional
    include is make's own 'if present' and is silent. [] without a Makefile."""
    err_ = err_ or warn_
    out, seen = [], set()

    def visit(relpath):
        text = _read_text(os.path.join(root, relpath), err_)
        if text is None:
            return
        out.append((relpath, text))
        for directive, name in _includes(text):
            if _MAKE_VAR.search(name) or any(ch in name for ch in "*?["):
                warn_(
                    "%s: `%s %s` names its makefile through a variable or wildcard "
                    "this gate does not expand, so that makefile is unverified -- "
                    "its targets go unchecked" % (relpath, directive, name)
                )
                continue
            inc_rel = posixpath.normpath(name)
            if inc_rel in seen:
                continue
            seen.add(inc_rel)
            if not os.path.isfile(os.path.join(root, inc_rel)):
                if directive == "include":
                    warn_(
                        "%s: `include %s` names no file -- make itself would stop "
                        "here, and that makefile is unverified" % (relpath, name)
                    )
                continue
            visit(inc_rel)

    if not os.path.isfile(os.path.join(root, "Makefile")):
        return out
    seen.add("Makefile")
    visit("Makefile")
    return out


def _is_name_list(value):
    return isinstance(value, list) and all(isinstance(v, str) for v in value)


def _shown_all(values):
    """Each configured member of *values* as config_loader.shown gives it (hidden
    when it holds an `@`), joined for one refusal line."""
    return ", ".join(config_loader.shown(v) for v in values)


def _kept_dirs_errors(kept, where):
    """make_targets.effect_proof_kept_dirs -> errs. Each key is an upper-case
    variable name other than HOME; each value the directory's path under HOME,
    used when the caller leaves the variable unset: relative, strictly inside
    HOME (not HOME itself, which `.` or `a/..` would name and so undo the
    sandbox as keeping HOME would), and literal (no `~` or `$`, which nothing
    here expands)."""
    key_path = where + "effect_proof_kept_dirs"
    if not isinstance(kept, dict):
        return [
            key_path + " must be an object of environment variable -> its path "
            "under HOME"
        ]
    errs = []
    for key in sorted(kept):
        value = kept[key]
        name = "%s.%s" % (key_path, config_loader.shown(key, bare=True))
        if not _KEPT_DIR_NAME.fullmatch(key):
            errs.append(name + " is not an upper-case environment variable name")
        elif key == _SANDBOXED_HOME:
            errs.append(
                name + " keeps HOME itself, which the sweep replaces with a fresh "
                "empty directory -- keeping it would undo the sandbox"
            )
        elif not isinstance(value, str) or not value.strip():
            errs.append(name + " must be a non-empty path under HOME")
        elif (
            value.startswith("/")
            or "~" in value
            or "$" in value
            or posixpath.normpath(value).split("/")[0] in ("..", ".")
        ):
            errs.append(
                name + " must be a literal relative path strictly inside HOME (no "
                "leading `/`, no `~` or `$`, no `..` leaving it, not HOME itself), "
                "got %s" % config_loader.shown(value)
            )
    return errs


def make_targets_policy(manifest):
    """config/project.json's make_targets block -> (policy, errs). Pure.

    Every key is required except the gate runner's two limits
    (_POLICY_OPTIONAL_KEYS, defaulted by scripts/config_loader.py KEYS), and a
    key outside them is an error (`_comment` aside), so a typo cannot silently
    fall back to a default; each bad value is one
    error naming the key and what is wrong. policy is None when errs is not
    empty -- a consumer refuses rather than half-trusting it."""
    if not isinstance(manifest, dict) or _POLICY_BLOCK not in manifest:
        return None, [
            "%s is missing -- a project with a Makefile declares its make-target "
            "effect policy there (CONVENTIONS §15)" % _POLICY_BLOCK
        ]
    block = manifest[_POLICY_BLOCK]
    if not isinstance(block, dict):
        return None, [
            "%s must be an object, got %s" % (_POLICY_BLOCK, type(block).__name__)
        ]
    errs = [
        "%s is missing `%s`" % (_POLICY_BLOCK, key)
        for key in _POLICY_KEYS
        if key not in block
    ]
    known = _POLICY_KEYS + _POLICY_OPTIONAL_KEYS
    errs.extend(
        "%s has an unknown key %s (the keys are %s)"
        % (_POLICY_BLOCK, config_loader.shown(key), ", ".join(known))
        for key in sorted(block)
        if key not in known and key != "_comment"
    )
    where = _POLICY_BLOCK + "."
    for row in config_loader.rows(
        *((_POLICY_BLOCK, key) for key in _POLICY_OPTIONAL_KEYS)
    ):
        key = row.path[-1]
        if key not in block:
            continue
        check, text = config_loader.TYPES[row.type]
        if row.accepts is not None:
            # Type and bound together, as config_loader words a bad value, and
            # the value shown by its rule.
            bound, bound_text = row.accepts
            text = "%s with %s" % (text, bound_text)
        else:
            bound = check
        if not (check(block[key]) and bound(block[key])):
            errs.append(
                where
                + "%s is %s; accepted: %s"
                % (key, config_loader.shown(block[key]), text)
            )
    unattended = block.get("unattended_vars")
    unattended_ok = False
    if "unattended_vars" in block:
        if not _is_name_list(unattended) or not unattended:
            errs.append(
                where + "unattended_vars must be a non-empty list of make variable "
                "names (the variables CI and gate runs set)"
            )
        else:
            bad = [v for v in unattended if not _MAKE_NAME.fullmatch(v)]
            dup = sorted({v for v in unattended if unattended.count(v) > 1})
            if bad:
                errs.append(
                    where
                    + "unattended_vars: %s is not a make variable name"
                    % _shown_all(bad)
                )
            elif dup:
                errs.append(where + "unattended_vars names %s twice" % _shown_all(dup))
            else:
                unattended_ok = True
    if "gate_runner_var" in block:
        runner = block["gate_runner_var"]
        if not isinstance(runner, str) or not _MAKE_NAME.fullmatch(runner):
            errs.append(where + "gate_runner_var must be a make variable name")
        elif unattended_ok and runner not in unattended:
            errs.append(
                where + "gate_runner_var %s is not in unattended_vars (%s), so a "
                "gate run would not trip WRITE_GUARD"
                % (config_loader.shown(runner), _shown_all(unattended))
            )
    if "gate_effects" in block:
        gate = block["gate_effects"]
        if not _is_name_list(gate):
            errs.append(where + "gate_effects must be a list of effect labels")
        else:
            unknown = [g for g in gate if g not in EFFECT_LABELS]
            wide = [g for g in _GATE_MUST_NOT_HOLD if g in gate]
            if unknown:
                errs.append(
                    where
                    + "gate_effects: %s is not an effect label (%s)"
                    % (_shown_all(unknown), ", ".join(EFFECT_LABELS))
                )
            elif _GATE_MUST_HOLD not in gate:
                errs.append(
                    where + "gate_effects must include `%s` -- a gate that cannot run "
                    "a local target runs nothing" % _GATE_MUST_HOLD
                )
            elif wide:
                errs.append(
                    where + "gate_effects may not hold %s -- a gate run proves the "
                    "tree and shared state unchanged"
                    % ", ".join("`%s`" % g for g in wide)
                )
    if "write_shapes" in block:
        shapes = block["write_shapes"]
        if not _is_name_list(shapes):
            errs.append(where + "write_shapes must be a list of name suffixes")
        else:
            bad = [s for s in shapes if not _WRITE_SHAPE.fullmatch(s)]
            if bad:
                errs.append(
                    where
                    + "write_shapes: %s is not a `-word` target-name suffix"
                    % _shown_all(bad)
                )
    if "area_dir" in block:
        area_dir = block["area_dir"]
        if area_dir is not None and not (
            isinstance(area_dir, str)
            and _AREA_DIR_NAME.fullmatch(area_dir)
            and area_dir not in (".", "..")
        ):
            errs.append(
                where + "area_dir must be null or one directory name at the root, "
                "got %s" % config_loader.shown(area_dir)
            )
    if "effect_proof_skip" in block:
        skip = block["effect_proof_skip"]
        if not isinstance(skip, dict):
            errs.append(
                where + "effect_proof_skip must be an object of target -> reason"
            )
        else:
            bad = sorted(
                k for k, v in skip.items() if not isinstance(v, str) or not v.strip()
            )
            if bad:
                errs.append(
                    where + "effect_proof_skip: %s carries no reason -- a skip says "
                    "why the target cannot run unattended" % _shown_all(bad)
                )
    if "effect_proof_kept_dirs" in block:
        errs.extend(_kept_dirs_errors(block["effect_proof_kept_dirs"], where))
    if "write_shape_exempt" in block:
        exempt = block["write_shape_exempt"]
        if not isinstance(exempt, dict):
            errs.append(
                where + "write_shape_exempt must be an object of target -> "
                "non-empty reason"
            )
        else:
            bad = sorted(
                k for k, v in exempt.items() if not isinstance(v, str) or not v.strip()
            )
            if bad:
                errs.append(
                    where + "write_shape_exempt: %s carries no reason -- an "
                    "exemption says why a write-shaped name is not a write"
                    % _shown_all(bad)
                )
    if "empty_test_selections" in block:
        empty = block["empty_test_selections"]
        if not isinstance(empty, dict):
            errs.append(
                where + "empty_test_selections must be an object of pytest marker "
                "-> the reason that selection may run zero tests"
            )
        else:
            for key in sorted(empty):
                if not _MARKER_NAME.fullmatch(key):
                    errs.append(
                        where + "empty_test_selections.%s is not a bare pytest "
                        "marker name -- only a `-m <marker>` selection can be "
                        "declared empty" % config_loader.shown(key, bare=True)
                    )
                elif not isinstance(empty[key], str) or not empty[key].strip():
                    errs.append(
                        where + "empty_test_selections.%s carries no reason -- a "
                        "declaration says why the selection may run zero tests"
                        % config_loader.shown(key, bare=True)
                    )
    if "gate_vars" in block:
        gate_vars = block["gate_vars"]
        if not _is_name_list(gate_vars):
            errs.append(
                where + "gate_vars must be a list of make variable names (the "
                "NAME=VALUE variables a gate run may set, e.g. PY)"
            )
        else:
            bad = [v for v in gate_vars if not _MAKE_NAME.fullmatch(v)]
            owned = [
                v
                for v in gate_vars
                if v in _RESERVED_MAKE_VARS
                or v == _GUARD_NAME
                or (_is_name_list(unattended) and v in unattended)
            ]
            if bad:
                errs.append(
                    where
                    + "gate_vars: %s is not a make variable name" % _shown_all(bad)
                )
            elif owned:
                errs.append(
                    where + "gate_vars may not name %s -- a caller who sets make's "
                    "control variables, the guard or an unattended variable can run "
                    "what no label declares" % _shown_all(owned)
                )
    if errs:
        return None, errs
    return {k: block[k] for k in known if k in block}, []


def _pytest_selection(command):
    """One recipe command -> (True, the `-m` expression or None) when it runs
    pytest, else (False, None). Only a `-m` after the pytest word counts:
    `$(PY) -m pytest` is itself a `-m`."""
    try:
        words = shlex.split(command)
    except ValueError:
        words = command.split()
    at = None
    for i, word in enumerate(words):
        if word == "pytest" or word.endswith("/pytest"):
            at = i
            break
    if at is None:
        return False, None
    rest = words[at + 1 :]
    for i, word in enumerate(rest):
        if word == "-m" and i + 1 < len(rest):
            return True, rest[i + 1]
        if word.startswith("-m") and len(word) > 2 and not word.startswith("--"):
            return True, word[2:].lstrip("=")
    return True, None


def pytest_selections(makefiles):
    """{target: `-m` expression or None} for every rule over [(relpath, text)]
    whose recipe runs pytest; None means the whole suite. The first pytest line
    of a recipe is its selection. Read from the recipes, so a project's own
    tier is found without a list of tier names."""
    out = {}
    for _, text in makefiles:
        for rule in make_target_rules(text):
            if rule.target in out:
                continue
            for command in rule.recipe:
                runs, marker = _pytest_selection(command)
                if runs:
                    out[rule.target] = marker
                    break
    return out


def _rule_index(makefiles):
    """{target: MakeRule} over every makefile, a target's rules merged as make
    merges them: prerequisites, recursions and unresolved items unioned, the
    help and recipe from the first rule carrying one."""
    index = {}
    for _, text in makefiles:
        for r in make_target_rules(text):
            have = index.get(r.target)
            if have is None:
                index[r.target] = r
                continue
            index[r.target] = have._replace(
                help=have.help if have.help is not None else r.help,
                prereqs=have.prereqs + r.prereqs,
                recursions=have.recursions + r.recursions,
                unresolved=have.unresolved + r.unresolved,
                recipe=have.recipe or r.recipe,
                first_recipe=have.first_recipe or r.first_recipe,
                first_prefix=have.first_prefix if have.recipe else r.first_prefix,
            )
    return index


def _label_conflicts(makefiles):
    """{target: ((relpath, lineno, labels), (relpath, lineno, labels))} for each
    target whose `## ` annotations carry two different well-formed labels: the
    first annotation and the first that disagrees with it. make merges the rules
    into one target, so keeping either label alone would hide the other's
    effect; a malformed label is reported on its own and skipped here."""
    seen, out = {}, {}
    for relpath, text in makefiles:
        for rule in make_target_rules(text):
            if rule.help is None:
                continue
            labels, _, why = parse_effect_labels(rule.help)
            if why is not None:
                continue
            here = (relpath, rule.lineno, labels)
            first = seen.setdefault(rule.target, here)
            if first[2] != labels and rule.target not in out:
                out[rule.target] = (first, here)
    return out


def _conflict_text(name, pair):
    (path_a, line_a, labels_a), (path_b, line_b, labels_b) = pair
    return (
        "`%s` is annotated twice with different labels, [%s] at %s:%d and [%s] at "
        "%s:%d -- make merges the rules into one target, so annotate it once"
        % (
            name,
            ",".join(labels_a),
            path_a,
            line_a,
            ",".join(labels_b),
            path_b,
            line_b,
        )
    )


def _children(rule):
    return rule.prereqs + rule.recursions


def _normalise(words):
    """A set of effect words as a canonical label: `local` only when alone."""
    wider = [w for w in EFFECT_LABELS if w in words and w != "local"]
    return tuple(wider) if wider else ("local",)


def target_effects(root):
    """{target: (labels, None) or (None, reason)} for every rule under root.

    labels is the target's declared label closed over everything it reaches
    (prerequisites and `$(MAKE)` recursions, transitively), canonicalised. A
    target is unprovable -- None with the reason -- when it is unlabelled, its
    label is malformed, or what it reaches includes an unlabelled rule with a
    recipe, a malformed label, or a recursion this module cannot follow. A name
    no rule defines is a file prerequisite and reaches nothing."""
    makefiles = walk_makefiles(root, lambda _m: None)
    index = _rule_index(makefiles)
    conflicts = _label_conflicts(makefiles)
    parsed = {}
    for name, rule in index.items():
        if rule.help is None:
            parsed[name] = (None, "`%s` has no effect label" % name)
        elif name in conflicts:
            parsed[name] = (None, _conflict_text(name, conflicts[name]))
        else:
            labels, _, why = parse_effect_labels(rule.help)
            parsed[name] = (labels, None if why is None else "`%s` %s" % (name, why))
    out = {}
    for name in sorted(index):
        labels, why = parsed[name]
        if labels is None:
            out[name] = (None, why)
            continue
        words, stack, seen, problem = set(labels), [name], {name}, None
        while stack and problem is None:
            rule = index[stack.pop()]
            if rule.unresolved:
                problem = "`%s` runs `%s`, which this gate cannot follow" % (
                    rule.target,
                    rule.unresolved[0],
                )
                break
            for child in _children(rule):
                if child in seen or child not in index:
                    continue
                seen.add(child)
                child_labels, child_why = parsed[child]
                if child_labels is not None:
                    words.update(child_labels)
                elif index[child].help is not None:
                    problem = child_why
                    break
                elif index[child].recipe:
                    problem = (
                        "`%s` reaches `%s`, which has a recipe but no effect label"
                        % (name, child)
                    )
                    break
                stack.append(child)
        out[name] = (None, problem) if problem else (_normalise(words), None)
    return out


def _strip_make_comment(value):
    """An assignment's value as make stores it: an unescaped `#` starts a make
    comment there, even inside shell quotes."""
    m = re.search(r"(?<!\\)#", value)
    return value if m is None else value[: m.start()].rstrip()


def _guard_findings(makefiles, unattended):
    """(defined_in or None, errs) for the WRITE_GUARD definition.

    The guard must open with _GUARD_IGNORE_CLAUSE, closed, so it refuses when
    make ignores recipe errors; after that it must test every configured
    unattended variable and `exit 1`, must not carry a `-` before or after the
    clause (make strips the prefix after expansion and would ignore its
    failure), and its condition -- the text before `then`, or before `exit 1`
    without one -- may test no variable the config omits, so the Makefile and
    config/project.json name the same set in both directions."""
    for relpath, text in makefiles:
        m = _GUARD_DEF.search(_UNFOLD.sub(" ", text))
        if not m:
            continue
        at = _GUARD_DEF.search(text)
        where = "%s:%d" % (relpath, text.count("\n", 0, at.start(1)) + 1)
        defined = _strip_make_comment(m.group(1))
        lead = _RECIPE_PREFIX.match(defined).group(0)
        rest = defined[len(lead) :]
        if not rest.startswith(_GUARD_IGNORE_CLAUSE):
            return relpath, [
                "%s: %s does not refuse when make ignores recipe errors (-i, "
                "--ignore-errors or .IGNORE), where the shell's `exit 1` is ignored "
                "and the [write] recipe runs; open its definition with "
                "%s...) as the root Makefile does"
                % (where, _GUARD_NAME, _GUARD_IGNORE_CLAUSE)
            ]
        depth, close = 0, None
        for i, ch in enumerate(rest):
            if ch == "(":
                depth += 1
            elif ch == ")":
                depth -= 1
                if depth == 0:
                    close = i
                    break
        if close is None:
            return relpath, [
                "%s: %s opens its make-errors clause with `$(if` but the clause "
                "never closes, so make reads the whole guard as its argument -- "
                "balance its parentheses" % (where, _GUARD_NAME)
            ]
        after = rest[close + 1 :]
        body = lead + after
        # The clause expands to nothing, so make sees `lead` and `after` as one
        # recipe-line prefix: a `-` on either side lands on the `exit 1`.
        if "-" in _RECIPE_PREFIX.match(body).group(0):
            return relpath, [
                "%s: `%s` opens with a `-` prefix, so make ignores its `exit 1` and "
                "a [write] recipe runs under CI and gate runs anyway -- drop the `-`"
                % (relpath, _GUARD_NAME)
            ]
        cut = _GUARD_THEN.search(body) or _GUARD_EXIT.search(body)
        condition = body if cut is None else body[: cut.start()]
        tested = sorted(
            {next(g for g in ref.groups() if g) for ref in _VAR_REF.finditer(condition)}
        )
        extra = [v for v in tested if v not in unattended]
        if extra:
            return relpath, [
                "%s: `%s` tests %s, which make_targets.unattended_vars omits, so no "
                "gate run or test exercises it -- add it to config/project.json or "
                "drop it from the guard"
                % (relpath, _GUARD_NAME, ", ".join("`%s`" % v for v in extra))
            ]
        missing = []
        for var in unattended:
            # Escape here so callers need no identifier precondition to keep
            # a configured name from changing the regex's meaning.
            literal = re.escape(var)
            spellings = (
                r"\$\(%s\)" % literal,
                r"\$\{%s\}" % literal,
                r"\$\$%s(?![A-Za-z0-9_])" % literal,
                r"\$\$\{%s\}" % literal,
            )
            if not any(re.search(s, body) for s in spellings):
                missing.append(var)
        if not _GUARD_EXIT.search(body):
            missing.append("exit 1")
        if missing:
            return relpath, [
                "%s: `%s` must test every make_targets.unattended_vars entry and "
                "`exit 1`, so a [write] target refuses under CI and gate runs; it "
                "misses %s" % (relpath, _GUARD_NAME, ", ".join(missing))
            ]
        return relpath, []
    return None, []


def _ignore_findings(makefiles):
    """errs for each `.IGNORE` rule in any makefile make reads: it makes make
    ignore recipe errors, so no guard's `exit 1` stops the recipe, and the
    form with prerequisites leaves MAKEFLAGS alone, out of the guard's sight."""
    errs = []
    for relpath, text in makefiles:
        found = []
        make_target_rules(text, found)
        for name, lineno in found:
            if name == _IGNORE_TARGET:
                errs.append(
                    "%s:%d: %s makes make ignore recipe errors, so no [write] "
                    "guard's `exit 1` can stop its target and a failing gate "
                    "recipe passes; delete the %s rule"
                    % (relpath, lineno, _IGNORE_TARGET, _IGNORE_TARGET)
                )
    return errs


def _area_findings(makefiles, by_file, area_dir):
    """errs for the area-makefile rules; area_dir None means areas are off, and
    then a `##@` header is itself the error (it promises a grouping nothing
    checks)."""
    errs = []
    headers = {}
    for relpath, text in makefiles:
        for lineno, line in enumerate(text.split("\n"), 1):
            m = AREA_HEADER.fullmatch(line)
            if m:
                headers.setdefault(relpath, []).append((lineno, m.group(1)))
    if area_dir is None:
        for relpath, _ in makefiles:
            for lineno, name in headers.get(relpath, []):
                errs.append(
                    "%s:%d: `##@ %s` declares an area, but make_targets.area_dir "
                    "is null -- name the directory of <area>.mk files in "
                    "config/project.json, or drop the header" % (relpath, lineno, name)
                )
        return errs
    for relpath, _ in makefiles:
        found = headers.get(relpath, [])
        if len(found) > 1:
            errs.append(
                "%s: holds %d `##@` headers (%s) -- one makefile is one area"
                % (relpath, len(found), ", ".join(n for _, n in found))
            )
    base = os.path.join(ROOT, area_dir)
    if not os.path.isdir(base):
        errs.append(
            "config/project.json: make_targets.area_dir names `%s`, which is not a "
            "directory -- the declaration is stale" % area_dir
        )
        return errs
    walked = {relpath for relpath, _ in makefiles}
    for fname in sorted(os.listdir(base)):
        if not fname.endswith(".mk"):
            continue
        relpath, area = area_dir + "/" + fname, fname[: -len(".mk")]
        if not _KEBAB.fullmatch(area):
            errs.append(
                "%s: `%s` is not a kebab-case area name -- an area makefile is "
                "<area>.mk with a lower-case, hyphenated name" % (relpath, area)
            )
            continue
        if relpath not in walked:
            errs.append(
                "%s: an area makefile nothing includes, so make never reads it -- "
                "add `include %s` to the Makefile" % (relpath, relpath)
            )
            continue
        found = headers.get(relpath, [])
        if len(found) <= 1 and [n for _, n in found] != [area]:
            errs.append(
                "%s: an area makefile opens its targets with exactly one `##@ %s` "
                "header (found %s)"
                % (relpath, area, ", ".join("`##@ %s`" % n for _, n in found) or "none")
            )
        for rule in by_file.get(relpath, []):
            if rule.target.startswith("_"):
                continue
            if not rule.target.startswith(area + "-"):
                errs.append(
                    "%s:%d: `%s` is not prefixed `%s-` -- a public area target "
                    "carries its area's name (prefix a private helper with `_`)"
                    % (relpath, rule.lineno, rule.target, area)
                )
            elif rule.help is None:
                errs.append(
                    "%s:%d: `%s` carries no `## ` annotation -- a public area "
                    "target is listed by `make help` with its effect label"
                    % (relpath, rule.lineno, rule.target)
                )
    return errs


def _effect_findings(makefiles, policy):
    """(errs, warns) for check_W over [(relpath, text)] under one valid policy."""
    errs, warns, run_once = [], [], set()
    by_file, first = {}, {}
    for relpath, text in makefiles:
        for rule in make_target_rules(text):
            by_file.setdefault(relpath, []).append(rule)
            first.setdefault(rule.target, (relpath, rule))
    index = _rule_index(makefiles)
    labels_of = {}
    for relpath, _ in makefiles:
        for rule in by_file.get(relpath, []):
            if rule.help is None:
                continue
            labels, _, why = parse_effect_labels(rule.help)
            if why is not None:
                errs.append("%s:%d: `%s` %s" % (relpath, rule.lineno, rule.target, why))
            elif rule.target not in labels_of:
                labels_of[rule.target] = labels
    conflicts = _label_conflicts(makefiles)
    for name in sorted(conflicts):
        relpath, lineno, _ = conflicts[name][1]
        errs.append(
            "%s:%d: %s" % (relpath, lineno, _conflict_text(name, conflicts[name]))
        )
    # A composite's label covers what it reaches. A labelled child answers for
    # its own subtree (its label is checked in turn); an unlabelled one is
    # transparent, and with a recipe it is an effect nobody declared.
    for name in sorted(labels_of):
        relpath, rule = first[name]
        declared = set(labels_of[name])
        short = {}
        stack, seen = [name], {name}
        while stack:
            node = index[stack.pop()]
            for item in node.unresolved:
                msg = (
                    "%s:%d: `%s` runs `%s`, which this gate cannot follow, so its "
                    "effect label is unverified past it"
                    % (
                        first[node.target][0],
                        first[node.target][1].lineno,
                        node.target,
                        item,
                    )
                    if node.target == name
                    else "%s:%d: `%s` reaches `%s`, which runs `%s` this gate cannot "
                    "follow" % (relpath, rule.lineno, name, node.target, item)
                )
                if msg not in run_once:
                    run_once.add(msg)
                    warns.append(msg)
            for child in _children(node):
                if child in seen or child not in index:
                    continue
                seen.add(child)
                if child in labels_of:
                    gap = [
                        w
                        for w in labels_of[child]
                        if w != "local" and w not in declared
                    ]
                    if gap:
                        short[child] = gap
                    continue
                if index[child].help is not None:
                    continue  # malformed label: reported above
                if index[child].recipe:
                    warns.append(
                        "%s:%d: `%s` reaches `%s`, which has a recipe but no effect "
                        "label, so `%s`'s label cannot account for it -- annotate it"
                        % (relpath, rule.lineno, name, child, name)
                    )
                stack.append(child)
        if short:
            errs.append(
                "%s:%d: `%s` is labelled [%s] but reaches %s -- its label must cover "
                "what its prerequisites and `$(MAKE)` calls do"
                % (
                    relpath,
                    rule.lineno,
                    name,
                    ",".join(labels_of[name]),
                    ", ".join(
                        "`%s` [%s]" % (c, ",".join(short[c])) for c in sorted(short)
                    ),
                )
            )
    # The write guard: what changes shared state refuses to run unattended.
    shapes = policy["write_shapes"]
    guard_in, guard_errs = _guard_findings(makefiles, policy["unattended_vars"])
    errs.extend(guard_errs)
    errs.extend(_ignore_findings(makefiles))
    exempt = policy["write_shape_exempt"]
    stale_exempt = {}
    for name in sorted(exempt):
        labels = labels_of.get(name)
        if name not in first:
            stale_exempt[name] = "which no makefile defines"
        elif not any(name.endswith(s) for s in shapes):
            stale_exempt[name] = "which no write_shapes suffix matches"
        elif labels is None:
            stale_exempt[name] = "which carries no effect label"
        elif "write" in labels:
            stale_exempt[name] = "which is already [write]"
    needs_guard = []
    for name in sorted(first):
        relpath, at = first[name]
        rule = index[name]
        labels = labels_of.get(name)
        is_write = labels is not None and "write" in labels
        shaped = [s for s in shapes if name.endswith(s)]
        if name in exempt and name not in stale_exempt:
            # A named, reasoned exemption: the name is a write's, the target
            # is not one, and its label stands (K-0015).
            shaped = []
        where = "%s:%d: `%s`" % (relpath, at.lineno, name)
        if (
            labels is not None
            and not is_write
            and not shaped
            and any(_GUARD_REF.search(cmd) for cmd in rule.recipe)
        ):
            errs.append(
                "%s runs $(%s) but is labelled [%s] -- a guarded recipe is a "
                "write: label it [write] or drop the guard"
                % (where, _GUARD_NAME, ",".join(labels))
            )
        if shaped and not is_write and (rule.help is None or labels is not None):
            errs.append(
                "%s is named like a write (`%s`) but %s -- label it [write]"
                % (
                    where,
                    shaped[0],
                    "carries no effect label"
                    if rule.help is None
                    else "is labelled [%s]" % ",".join(labels),
                )
            )
        if is_write and shapes and not shaped:
            errs.append(
                "%s is labelled [write] but its name ends in none of the "
                "make_targets.write_shapes (%s)" % (where, ", ".join(shapes))
            )
        if (is_write or shaped) and rule.recipe:
            needs_guard.append(name)
            if rule.first_recipe not in _GUARD_CALLS:
                errs.append(
                    "%s: a [write] target opens its recipe with `$(%s)`, so CI and "
                    "gate runs refuse it before it acts (its recipe opens with `%s`)"
                    % (where, _GUARD_NAME, rule.first_recipe)
                )
            elif "-" in rule.first_prefix:
                errs.append(
                    "%s: its `$(%s)` line carries a `-` prefix, so make ignores the "
                    "guard's `exit 1` and runs the recipe under CI and gate runs "
                    "anyway -- drop the `-`" % (where, _GUARD_NAME)
                )
    if needs_guard and guard_in is None:
        errs.append(
            "Makefile: `%s` is never defined, but %s open their recipes with it -- "
            "define it (docs/adr/keel/K-0011-make-target-effect-labels.md)"
            % (_GUARD_NAME, ", ".join("`%s`" % n for n in needs_guard))
        )
    errs.extend(
        "config/project.json: make_targets.write_shape_exempt names `%s`, %s -- "
        "drop the stale entry" % (_shown(name), stale_exempt[name])
        for name in sorted(stale_exempt)
    )
    errs.extend(
        "config/project.json: make_targets.effect_proof_skip names `%s`, "
        "which no make target defines -- drop the stale entry" % _shown(key)
        for key in sorted(policy["effect_proof_skip"])
        if key not in index
    )
    markers = {m for m in pytest_selections(makefiles).values() if m}
    errs.extend(
        "config/project.json: stale: make_targets.empty_test_selections.%s names "
        "no pytest -m recipe -- no make target selects that marker, so drop the "
        "entry" % key
        for key in sorted(policy["empty_test_selections"])
        if key not in markers
    )
    errs.extend(_area_findings(makefiles, by_file, policy["area_dir"]))
    return errs, warns


def check_W():
    """ERROR when an annotated make target has no well-formed effect label or
    two different ones, a composite's label misses what it reaches, a [write] or
    write-shaped target that config does not exempt does not open with
    `$(WRITE_GUARD)` or opens with it behind a `-`, a labelled non-[write]
    recipe calls the guard, an exemption is stale, the guard misses a configured unattended variable, tests one
    the config omits, ignores its own failure, or does not open with the clause
    that refuses under -i, any makefile holds a `.IGNORE` rule, the
    make_targets policy is malformed or stale, or (with
    areas on) an area makefile breaks its header, prefix or include. WARN where
    a recursion or an unlabelled recipe hides an effect. Silent without a
    Makefile; include problems are check_P's to report."""
    if not os.path.isfile(os.path.join(ROOT, "Makefile")):
        return
    manifest = _read_json_config("config/project.json")
    if manifest is _REFUSED:
        return
    if manifest is _NO_DATA:
        manifest = None
    policy, perrs = make_targets_policy(manifest)
    for m in perrs:
        err("config/project.json: " + m)
    if policy is None:
        return
    makefiles = walk_makefiles(ROOT, lambda _m: None, lambda _m: None)
    errs, warns_ = _effect_findings(makefiles, policy)
    for m in errs:
        err(m)
    for m in warns_:
        warn(m)


# --- check_X: a child process gets an allowlisted environment --------------------
#
# A process keel's code starts inherits the environment it is given, and a bare
# subprocess call gives it every credential the parent holds: a model CLI, a hook
# tool or a nested make would see the cloud keys, the forge token and the API keys
# of whoever ran the gate. scripts/child_env.py builds the allowlisted environment
# from config/project.json; this check holds every spawn to it, statically
# (docs/adr/keel/K-0012-child-process-environment-allowlist.md). It resolves each call's
# base through the import that binds it in the scope Python would look in, so a
# receiver it cannot resolve (`self.runner(...)`, `sp = subprocess; sp.run`) is
# not seen, and it follows the parent's environment through names in one module
# but not across a parameter: it under-reports and never fires on correct code. There is no waiver -- a spawn that truly needs another variable
# declares it in config/project.json, where review sees it.

# module -> the calls on it that start a process and take env=.
_SPAWN_NEEDS_ENV = {
    "asyncio": ("create_subprocess_exec", "create_subprocess_shell"),
    "subprocess": ("Popen", "call", "check_call", "check_output", "run"),
}
# module -> {call: index}: the calls that start a process and take the
# environment as a positional argument at that index (or as env=), which this
# check reads as it reads env=. A re-exec under the allowlist is one
# (scripts/child_exec.py).
_SPAWN_ENV_POSITION = {
    "os": {
        "execve": 2,
        "execvpe": 2,
        "posix_spawn": 2,
        "posix_spawnp": 2,
        "spawnve": 3,
        "spawnvpe": 3,
    },
}
# module -> the calls that start a process the helper cannot reach: they take no
# environment at all, or one this check could not tell from os.environ (a
# variadic os.execle/os.execlpe puts it last, after any number of arguments).
_SPAWN_NO_ENV = {
    "os": ("forkpty", "popen", "system"),
    "pty": ("spawn",),
    "subprocess": ("getoutput", "getstatusoutput"),
}
_SPAWN_NO_ENV_PREFIXES = {"os": ("exec", "spawn")}
_HELPER = "build_child_env"
# The two names the helper is imported under (child_env_copy holds them, and
# refuses a packaged copy declared under either, so copy_modules never holds one).
_HELPER_MODULES = child_env_copy.HELPER_MODULES
# What a use of the bound dict may do besides being a spawn's env=: read it. Any
# other use (a call argument, an alias, a mutating method) lets a value the check
# cannot follow reach the child, so it fails closed.
_READS = ("copy", "get", "items", "keys", "values")
_PARENT_ENV = ("os.environ", "os.environb", "os.getenv", "os.getenvb")
_ADR_0012 = "docs/adr/keel/K-0012-child-process-environment-allowlist.md"
_ADR_0031 = "docs/adr/keel/K-0031-a-packaged-copy-of-the-child-environment-helper.md"
# build_child_env(credentials_for, extra, root, *, repo_context): the index of root.
_ROOT_POSITION = 2

# The nodes Python gives their own names: a def, a lambda, a class body and (in
# Python 3) a comprehension, whose loop variable does not leak.
_FUNCTION_SCOPES = (ast.FunctionDef, ast.AsyncFunctionDef, ast.Lambda)
_COMPREHENSIONS = (ast.ListComp, ast.SetComp, ast.DictComp, ast.GeneratorExp)
_SCOPES = _FUNCTION_SCOPES + (ast.ClassDef,) + _COMPREHENSIONS
# `x := v` is 3.8+; the gate also parses under 3.6, where no such node exists.
_NAMED_EXPR = tuple(t for t in [getattr(ast, "NamedExpr", None)] if t)
# Pattern captures (3.10+) bind a plain-string name; read by type name for 3.6.
_MATCH_NAME = ("MatchAs", "MatchStar")


def _scope_nodes(scope):
    """Every node in scope's own body, not inside a nested scope (a def, lambda,
    class or comprehension); the nested scope's own node is included."""
    out = []
    todo = list(ast.iter_child_nodes(scope))
    while todo:
        node = todo.pop()
        out.append(node)
        if isinstance(node, _SCOPES):
            continue
        todo.extend(ast.iter_child_nodes(node))
    return out


class _Scope(object):
    """One Python scope: its node, the scope it nests in, its own nodes, and
    every name bound in it with the import origin of each binding ("" for a
    binding that is not an import: a def, an assignment, a parameter)."""

    def __init__(self, node, parent):
        self.node = node
        self.parent = parent
        self.nodes = _scope_nodes(node)
        self.declared_global = set()
        self.declared_nonlocal = set()
        self.origins = {}
        self.binds = {}


class _Module(object):
    """A parsed module whose names checks D and X resolve per scope, as Python does:
    a name bound anywhere in a function is that function's, a class body is
    skipped by the scopes nested in it, and `global`/`nonlocal` redirect a
    binding. A name bound by an import AND another way in one scope is
    ambiguous: the check cannot know which a call means."""

    def __init__(self, tree, helper_modules=()):
        self.tree = tree
        # The names the helper is imported under: the two fixed ones, and a packaged
        # copy's derived names when check_X has verified that copy.
        self.helper_modules = _HELPER_MODULES + tuple(helper_modules)
        # Only the copy's derived names: a call through one is judged for `root`.
        self.copy_modules = tuple(m for m in helper_modules if m not in _HELPER_MODULES)
        self.scopes = []
        self.owner = {}  # id(node) -> its innermost _Scope
        self.parents = {}  # id(node) -> the node that holds it
        for node in ast.walk(tree):
            for child in ast.iter_child_nodes(node):
                self.parents[id(child)] = node
        self.top = self._visit(tree, None)
        for scope in self.scopes:
            for node in scope.nodes:
                if isinstance(node, ast.Global):
                    scope.declared_global.update(node.names)
                elif isinstance(node, ast.Nonlocal):
                    scope.declared_nonlocal.update(node.names)
        for scope in self.scopes:
            self._collect(scope)
        self.tainted = set()  # (id(home scope), name) holding the parent's env
        self._taint()

    def _visit(self, node, parent):
        scope = _Scope(node, parent)
        self.scopes.append(scope)
        for child in scope.nodes:
            self.owner[id(child)] = scope
        for child in scope.nodes:
            if isinstance(child, _SCOPES):
                self._visit(child, scope)
        return scope

    def scope_of(self, node):
        return self.owner.get(id(node), self.top)

    def _enclosing(self, scope):
        """Where a nested scope's free names resolve: class bodies are skipped."""
        up = scope.parent
        while up is not None and isinstance(up.node, ast.ClassDef):
            up = up.parent
        return up

    @staticmethod
    def _binds_here(scope, name):
        for node in scope.nodes:
            if isinstance(node, ast.Name) and node.id == name:
                if not isinstance(node.ctx, ast.Load):
                    return True
            elif (isinstance(node, ast.arg) and node.arg == name) or (
                isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef))
                and node.name == name
            ):
                return True
        return False

    def _bind(self, scope, name, origin, node):
        if name in scope.declared_global:
            scope = self.top
        elif name in scope.declared_nonlocal:
            home = self._enclosing(scope)
            up = home
            while up is not None and isinstance(up.node, _FUNCTION_SCOPES):
                if name not in up.declared_nonlocal and self._binds_here(up, name):
                    home = up
                    break
                up = self._enclosing(up)
            scope = home or self.top
        scope.origins.setdefault(name, set()).add(origin)
        scope.binds.setdefault(name, []).append(node)

    def _collect(self, scope):
        loop_vars = set()
        if isinstance(scope.node, _COMPREHENSIONS):
            for gen in scope.node.generators:
                loop_vars.update(id(n) for n in ast.walk(gen.target))
        for node in scope.nodes:
            if isinstance(node, ast.Import):
                for a in node.names:
                    head = a.name.split(".")[0]
                    origin = a.name if a.asname else head
                    self._bind(scope, a.asname or head, origin, node)
            elif isinstance(node, ast.ImportFrom):
                for a in node.names:
                    if a.name == "*":
                        continue
                    origin = ""  # a relative import is this project's own code
                    if node.module and not node.level:
                        origin = node.module + "." + a.name
                    self._bind(scope, a.asname or a.name, origin, node)
            elif isinstance(
                node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)
            ):
                self._bind(scope, node.name, "", node)
            elif isinstance(node, ast.arg):
                self._bind(scope, node.arg, "", node)
            elif isinstance(node, ast.Name) and not isinstance(node.ctx, ast.Load):
                home = scope
                if (
                    isinstance(scope.node, _COMPREHENSIONS)
                    and id(node) not in loop_vars
                ):
                    # `x := v` inside a comprehension binds in the enclosing scope.
                    while isinstance(home.node, _COMPREHENSIONS):
                        home = home.parent
                self._bind(home, node.id, "", node)
            elif (isinstance(node, ast.ExceptHandler) and node.name) or (
                type(node).__name__ in _MATCH_NAME and getattr(node, "name", None)
            ):
                self._bind(scope, node.name, "", node)
            elif type(node).__name__ == "MatchMapping" and getattr(node, "rest", None):
                self._bind(scope, node.rest, "", node)

    def home(self, name, scope):
        """The scope whose binding of `name` a use in `scope` reads, else None."""
        s = scope
        while s is not None:
            if name in s.declared_global:
                return self.top if name in self.top.origins else None
            if name in s.origins:
                return s
            s = self._enclosing(s)
        return None

    def lookup(self, name, scope):
        """('origin', dotted) / ('ambiguous', (dotted, ...)) / (None, None)."""
        home = self.home(name, scope)
        if home is None:
            return None, None
        origins = home.origins[name]
        imports = tuple(sorted(o for o in origins if o))
        if not imports:
            return None, None
        if len(imports) == 1 and "" not in origins:
            return "origin", imports[0]
        return "ambiguous", imports

    def _only_except_fallbacks(self, name, scope):
        """Non-import bindings are scalar literal assignments in except bodies.

        Used only by D; X keeps treating mixed bindings as ambiguous.
        """
        home = self.home(name, scope)
        for event in home.binds[name]:
            if isinstance(event, ast.Import) or (
                isinstance(event, ast.ImportFrom) and not event.level
            ):
                continue
            if not isinstance(event, ast.Name) or not isinstance(event.ctx, ast.Store):
                return False
            assignment = self.parents.get(id(event))
            if not isinstance(assignment, (ast.Assign, ast.AnnAssign)):
                return False
            if not _is_scalar_literal(assignment.value):
                return False
            ancestor = self.parents.get(id(assignment))
            while ancestor is not None and not isinstance(
                ancestor, (ast.ExceptHandler,) + _SCOPES
            ):
                ancestor = self.parents.get(id(ancestor))
            if not isinstance(ancestor, ast.ExceptHandler):
                return False
        return True

    def _chain(self, node, *, except_fallbacks=False):
        parts = []
        while isinstance(node, ast.Attribute):
            parts.append(node.attr)
            node = node.value
        if not isinstance(node, ast.Name):
            return None, None, ""
        scope = self.scope_of(node)
        kind, value = self.lookup(node.id, scope)
        if (
            except_fallbacks
            and kind == "ambiguous"
            and len(value) == 1
            and self._only_except_fallbacks(node.id, scope)
        ):
            kind, value = "origin", value[0]
        return kind, value, "".join("." + p for p in reversed(parts))

    def dotted(self, node, *, except_fallbacks=False):
        """The dotted origin of a Name/Attribute chain through the imports, else None."""
        kind, value, rest = self._chain(node, except_fallbacks=except_fallbacks)
        return value + rest if kind == "origin" else None

    def candidates(self, node):
        """Every dotted origin an ambiguous Name/Attribute chain may mean, else []."""
        kind, value, rest = self._chain(node)
        return [v + rest for v in value] if kind == "ambiguous" else []

    def spawn_api(self, call):
        origin = self.dotted(call.func)
        kind = _spawn_kind(origin)
        return (kind, origin) if kind else None

    def is_helper_call(self, node):
        """True when node is a call of build_child_env imported from the helper."""
        return isinstance(node, ast.Call) and self.dotted(node.func) in [
            m + "." + _HELPER for m in self.helper_modules
        ]

    def is_copy_call(self, node):
        """True when node is a call of build_child_env through a packaged copy's
        derived name, never through the live names."""
        return isinstance(node, ast.Call) and self.dotted(node.func) in [
            m + "." + _HELPER for m in self.copy_modules
        ]

    # --- the parent's environment, followed through names -------------------------

    def _key(self, node):
        """(id(home), name) for a Name that is not an import, else None."""
        if not isinstance(node, ast.Name):
            return None
        scope = self.scope_of(node)
        home = self.home(node.id, scope)
        if home is None or any(home.origins[node.id]):
            return None  # unbound here, or a module/import: never data
        return id(home), node.id

    def parent_env_in(self, expr):
        """Sorted descriptions of every read of the parent's environment in expr:
        a direct os.environ/os.getenv, or a name bound from one."""
        found = set()
        for sub in ast.walk(expr):
            d = self.dotted(sub)
            if d in _PARENT_ENV:
                found.add(d)
            elif (
                isinstance(sub, ast.Name)
                and isinstance(sub.ctx, ast.Load)
                and self._key(sub) in self.tainted
            ):
                found.add("`%s` (bound from the parent's environment)" % sub.id)
        return sorted(found)

    def _fed(self, node):
        """The targets a node writes a parent-environment value into."""
        pairs = []
        if isinstance(node, ast.Assign):
            pairs = [(t, node.value) for t in node.targets]
        elif isinstance(node, (ast.AugAssign, ast.AnnAssign) + _NAMED_EXPR):
            if node.value is not None:
                pairs = [(node.target, node.value)]
        elif isinstance(node, (ast.For, ast.AsyncFor, ast.comprehension)):
            pairs = [(node.target, node.iter)]
        elif isinstance(node, ast.withitem) and node.optional_vars is not None:
            pairs = [(node.optional_vars, node.context_expr)]
        elif isinstance(node, ast.Call) and not self.is_helper_call(node):
            # A call handed the parent's environment may copy it into any name it
            # is also handed, or into its receiver (`d.update(os.environ)`,
            # `dict.update(d, os.environ)`).
            args = list(node.args) + [k.value for k in node.keywords]
            if any(self.parent_env_in(a) for a in args):
                outs = [a for a in args if isinstance(a, ast.Name)]
                if isinstance(node.func, ast.Attribute):
                    outs.append(node.func.value)
                return outs
        return [t for t, v in pairs if self.parent_env_in(v)]

    def _taint(self):
        grew = True
        while grew:
            grew = False
            for scope in self.scopes:
                for node in scope.nodes:
                    for target in self._fed(node):
                        for sub in _written_names(target):
                            key = self._key(sub)
                            if key is not None and key not in self.tainted:
                                self.tainted.add(key)
                                grew = True

    # --- a name bound to the helper's result -----------------------------------

    def _reads_only(self, node):
        """True when a Load of the bound name is a spawn's env= or a read."""
        up = self.parents.get(id(node))
        if isinstance(up, ast.keyword) and up.arg == "env":
            call = self.parents.get(id(up))
            api = self.spawn_api(call) if isinstance(call, ast.Call) else None
            return bool(api) and api[0] == "env"
        if isinstance(up, ast.Call) and up.func is not node:
            api = self.spawn_api(up)
            pos = _env_position(api[1]) if api and api[0] == "env" else None
            return pos is not None and pos < len(up.args) and up.args[pos] is node
        if isinstance(up, ast.Subscript) and up.value is node:
            return isinstance(up.ctx, ast.Load)
        if isinstance(up, ast.Attribute) and up.value is node:
            return up.attr in _READS
        return isinstance(up, ast.Compare)

    def name_is_helper_built(self, name, scope):
        """True when every binding of `name` in scope is `name = <helper call>`
        (a sole target, never a parameter, a loop variable or a `nonlocal`
        rebinding from a nested def) and every use of it, in scope and in the
        defs nested in it, is a spawn's env= or a read (`_READS`, `[k]`, `in`)."""
        if self.home(name, scope) is not scope:
            return False  # a free, global or unbound name: not built here
        for event in scope.binds.get(name, []):
            stmt = self.parents.get(id(event))
            if not (
                isinstance(event, ast.Name)
                and isinstance(event.ctx, ast.Store)
                and (
                    (isinstance(stmt, ast.Assign) and stmt.targets == [event])
                    or (isinstance(stmt, ast.AnnAssign) and stmt.target is event)
                )
                and self.is_helper_call(stmt.value)
            ):
                return False
        for other in self.scopes:
            for node in other.nodes:
                if (
                    isinstance(node, ast.Name)
                    and node.id == name
                    and isinstance(node.ctx, ast.Load)
                    and self.home(name, other) is scope
                    and not self._reads_only(node)
                ):
                    return False
        return True

    # --- a spawn API used as a value --------------------------------------------

    def _type_positions(self):
        """ids of every node in an annotation or an isinstance/issubclass call,
        where naming subprocess.Popen is a type, not a spawn."""
        out = set()
        roots = []
        for node in ast.walk(self.tree):
            if isinstance(node, ast.arg) and node.annotation is not None:
                roots.append(node.annotation)
            elif isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef)):
                if node.returns is not None:
                    roots.append(node.returns)
            elif isinstance(node, ast.AnnAssign):
                roots.append(node.annotation)
            elif (
                isinstance(node, ast.Call)
                and isinstance(node.func, ast.Name)
                and node.func.id in ("isinstance", "issubclass")
            ):
                roots.extend(node.args[1:])
        for root in roots:
            out.update(id(n) for n in ast.walk(root))
        return out

    def references(self):
        """[(lineno, origin)] for every spawn API named without being called."""
        typed = self._type_positions()
        out = []
        for node in ast.walk(self.tree):
            if not isinstance(node, (ast.Name, ast.Attribute)):
                continue
            if not isinstance(node.ctx, ast.Load) or id(node) in typed:
                continue
            up = self.parents.get(id(node))
            if isinstance(up, ast.Call) and up.func is node:
                continue
            if isinstance(up, ast.Attribute):
                continue  # the middle of a longer chain (`subprocess.run.__doc__`)
            origin = self.dotted(node)
            if _spawn_kind(origin):
                out.append((node.lineno, origin))
        return out


def _written_names(target):
    """The Names an assignment target writes into: each element of a tuple or
    list target, and the container of `d[k] = v` or `d.x = v` (never `k`)."""
    out = []
    todo = [target]
    while todo:
        node = todo.pop()
        if isinstance(node, ast.Name):
            out.append(node)
        elif isinstance(node, (ast.Tuple, ast.List)):
            todo.extend(node.elts)
        elif isinstance(node, (ast.Starred, ast.Subscript, ast.Attribute)):
            todo.append(node.value)
    return out


def _env_position(origin):
    """The index of the positional environment argument of the spawn *origin*,
    or None when it takes the environment only as env=."""
    module, _, name = origin.rpartition(".")
    return _SPAWN_ENV_POSITION.get(module, {}).get(name)


def _spawn_kind(origin):
    """'env' / 'no-env' for a dotted origin that starts a process, else None."""
    if not origin or "." not in origin:
        return None
    module, name = origin.rsplit(".", 1)
    if name in _SPAWN_NEEDS_ENV.get(module, ()) or name in _SPAWN_ENV_POSITION.get(
        module, {}
    ):
        return "env"
    if name in _SPAWN_NO_ENV.get(module, ()) or any(
        name.startswith(p) for p in _SPAWN_NO_ENV_PREFIXES.get(module, ())
    ):
        return "no-env"
    return None


def _parse_module(source, helper_modules=()):
    try:
        return _Module(ast.parse(source), helper_modules)
    except (SyntaxError, ValueError):  # noqa: DROP001 -- a file that does not parse is ruff's finding; this check judges what parses
        return None


def spawn_sites(source, helper_modules=()):
    """Sorted (lineno, origin) for every call in source that starts a process
    through an API check_X resolves. [] when the source does not parse."""
    mod = _parse_module(source, helper_modules)
    if mod is None:
        return []
    sites = []
    for node in ast.walk(mod.tree):
        if isinstance(node, ast.Call):
            api = mod.spawn_api(node)
            if api:
                sites.append((node.lineno, api[1]))
    return sorted(sites)


def _can_pass_root(call):
    """True when a build_child_env call can hand it `root`: the keyword, a third
    positional argument, or a * or ** splat that may carry either."""
    return (
        any(kw.arg in (None, "root") for kw in call.keywords)
        or len(call.args) > _ROOT_POSITION
        or any(isinstance(a, ast.Starred) for a in call.args)
    )


def spawn_findings(source, relpath, helper_modules=()):
    """check_X's errors for one module, sorted by line. Pure.

    *helper_modules* are the extra names the helper may be imported under, those
    of a packaged copy that verified clean. A source that does not parse yields
    [] -- a syntax error is another check's to report."""
    mod = _parse_module(source, helper_modules)
    if mod is None:
        return []
    found = []
    for lineno, origin in mod.references():
        found.append(
            (
                lineno,
                "%s:%d: `%s` is referenced, not called, so the env= the child is "
                "eventually started with cannot be read -- call it directly with "
                "env=build_child_env() from scripts/child_env.py (%s)"
                % (relpath, lineno, origin, _ADR_0012),
            )
        )
    for node in ast.walk(mod.tree):
        if not isinstance(node, ast.Call):
            continue
        where = "%s:%d: " % (relpath, node.lineno)
        if mod.is_copy_call(node) and _can_pass_root(node):
            found.append(
                (
                    node.lineno,
                    where + "build_child_env is called through the packaged copy "
                    "with an argument that can be `root` (root=, a third "
                    "positional argument, *args or **kwargs): without root the "
                    "copy reads the frozen file beside it, which verification "
                    "holds equal to the live policy, but a call that passes root "
                    "makes it read the config/project.json at that root, an "
                    "allowlist nothing verified -- remove the argument (%s)"
                    % _ADR_0031,
                )
            )
        if mod.is_helper_call(node):
            leaks = sorted(
                {d for a in node.args + node.keywords for d in mod.parent_env_in(a)}
            )
            if leaks:
                found.append(
                    (
                        node.lineno,
                        where + "build_child_env is handed %s, which copies the "
                        "parent's environment past the allowlist -- declare the name "
                        "in config/project.json child_env.names, or an adapter's "
                        "credential in models.credential_env (%s)"
                        % (", ".join(leaks), _ADR_0012),
                    )
                )
            continue
        api = mod.spawn_api(node)
        if api is None:
            spawns = [c for c in mod.candidates(node.func) if _spawn_kind(c)]
            if spawns:
                found.append(
                    (
                        node.lineno,
                        where + "the name called here is bound both by an import "
                        "of `%s` and another way in one scope, so this check cannot "
                        "tell whether it starts a process -- rename one binding (%s)"
                        % ("`, `".join(spawns), _ADR_0012),
                    )
                )
            continue
        kind, origin = api
        if kind == "no-env":
            found.append(
                (
                    node.lineno,
                    where + "`%s` cannot take an allowlisted environment the gate "
                    "can verify -- start the child with subprocess.run(..., "
                    "env=build_child_env()) from scripts/child_env.py (%s)"
                    % (origin, _ADR_0012),
                )
            )
            continue
        if any(kw.arg is None for kw in node.keywords):
            found.append(
                (
                    node.lineno,
                    where + "`%s` is passed **kwargs, so the env= it starts the "
                    "child with cannot be read -- pass env=build_child_env() "
                    "explicitly (%s)" % (origin, _ADR_0012),
                )
            )
            continue
        pos = _env_position(origin)
        if pos is not None and any(
            isinstance(a, ast.Starred) for a in node.args[: pos + 1]
        ):
            found.append(
                (
                    node.lineno,
                    where + "`%s` is passed *args, so the environment it starts the "
                    "child with cannot be read -- pass build_child_env() as its "
                    "argument %d explicitly (%s)" % (origin, pos + 1, _ADR_0012),
                )
            )
            continue
        env = [kw.value for kw in node.keywords if kw.arg == "env"]
        if pos is not None and pos < len(node.args):
            env.append(node.args[pos])
        if not env:
            found.append(
                (
                    node.lineno,
                    where + "`%s` passes no env=, so the child inherits every "
                    "credential this process holds -- pass env=build_child_env() "
                    "from scripts/child_env.py (%s)" % (origin, _ADR_0012),
                )
            )
            continue
        # Both spellings at once is a TypeError at run time; each is judged.
        ok = all(
            mod.is_helper_call(value)
            or (
                isinstance(value, ast.Name)
                and mod.name_is_helper_built(value.id, mod.scope_of(node))
            )
            for value in env
        )
        if not ok:
            found.append(
                (
                    node.lineno,
                    where + "`%s` passes an environment (env=) that is not built by "
                    "scripts/child_env.py build_child_env (directly, or through a "
                    "name every assignment in this function binds to it and that "
                    "is only ever read, never mutated, aliased or handed on) -- the "
                    "child may inherit what the allowlist leaves out (%s)"
                    % (origin, _ADR_0012),
                )
            )
    return [m for _, m in sorted(found)]


# A shell script cannot pass env=, so it re-runs itself under the allowlist
# instead: its first command hands it to scripts/child_exec.py, which execs it
# under build_child_env's environment. The line is child_exec.REEXEC_LINE but for
# the helper's path, which may be `$(dirname "$0")` or nothing, then a literal
# path: no quote, expansion, backquote or backslash, so the path runs no other
# command. A comment may follow; anything else on the line is a command.
_REEXEC_SAME_DIR = re.escape('"$(dirname "$0")/child_exec.py"')
_REEXEC_PATH = r'"(?:\$\(dirname "\$0"\))?[^"$`\\]*/child_exec\.py"'
_REEXEC = re.compile(
    r"[ \t]*"
    + re.escape(child_exec.REEXEC_LINE).replace(_REEXEC_SAME_DIR, _REEXEC_PATH)
    + r"(?:[ \t]+#.*)?"
)


def reexec_findings(text, relpath):
    """The check_X findings for the shell script *text* at *relpath*: its first
    line that is neither blank nor a comment (the shebang included) must be the
    child environment re-exec line, or the script and every command it starts
    inherit the caller's whole environment. Pure."""
    for lineno, line in enumerate(text.split("\n"), 1):
        stripped = line.strip()
        if not stripped or stripped.startswith("#"):
            continue
        if _REEXEC.fullmatch(line):
            return []
        return [
            "%s:%d: the first command must be `%s`, so the script runs under the "
            "child environment allowlist (scripts/child_exec.py) and never inherits "
            "every credential its caller holds; any path ending in /child_exec.py "
            "may stand for the helper's (%s)"
            % (relpath, lineno, child_exec.REEXEC_LINE, _ADR_0012)
        ]
    return [
        "%s: has no command, so it never opens with `%s` -- add that line first "
        "(scripts/child_exec.py, %s)" % (relpath, child_exec.REEXEC_LINE, _ADR_0012)
    ]


def spawn_left_out_folder(relpath):
    """The folder on *relpath* (a root-relative path with "/" separators) that
    keeps check_X's walk from reaching the file, or None when the walk does.

    check_X (check_X below) reads a file only when _spawn_roots lists its
    top-level folder and walk() enters every folder under it, so two rules decide:
    the top-level folder must not start with ".", be named in IGNORE_DIRS or be
    "tests", and no deeper folder may be named in IGNORE_DIRS (a hidden folder
    below the top level is entered). Pure: it neither looks at the disk, which
    is where _spawn_roots also refuses a link or a non-directory, nor at the
    left-out directories walk() skips, which the manifest declares (a declared
    tree is a path, so this name rule never names one)."""
    for index, part in enumerate(relpath.split("/")[:-1]):
        if part in IGNORE_DIRS or (
            index == 0 and (part.startswith(".") or part == "tests")
        ):
            return part
    return None


def _spawn_roots():
    """check_X's scope: every top-level directory but tests/ -- the taxonomy's
    code homes, evals/ (the model and agent harness) and ops/ among them, a
    declared extra_toplevel name, and an undeclared one (check_B reds the gate
    over it too, and the author sees both at once). A hidden or ignored
    directory (CONVENTIONS section 5) and a symlinked one, which no check reads
    through (check_B warns), are skipped."""
    roots = []
    for name in sorted(os.listdir(ROOT)):
        full = os.path.join(ROOT, name)
        # A file name under it stands for the folder, so the top-level rule is the
        # predicate's, not a second copy of it.
        if spawn_left_out_folder(name + "/-") is not None:
            continue
        if os.path.isdir(full) and not os.path.islink(full):
            roots.append(name)
    return roots


def check_X():
    """ERROR when a module at the top level or under a spawn root
    (`_spawn_roots`: every code home but tests/) starts a process
    without env= (or the os.exec*e/spawn*e/posix_spawn* environment argument)
    built by scripts/child_env.py build_child_env, through an API that cannot
    take one, passes **kwargs to a spawn or *args over its environment
    argument, or hands the helper the parent's environment; when a shell
    script under a code home or a spawn root, the exit-code helper aside,
    does not open with scripts/child_exec.py `REEXEC_LINE`; and when
    config/project.json `child_env` (or the
    `make_targets` and `models.credential_env` names it reads) is malformed while
    a spawn exists or the block does, including a `credentialed_values` entry
    that no allowlist source copies. Silent when nothing spawns and no block
    exists; an unreadable manifest is reported once, by the reader. A packaged
    copy of the helper that config/project.json `packaged_child_env.path` declares
    is accepted by its derived import name when `child_env_copy.inspect` finds it
    current, and its refusal or fault is an error here; a relative import of it
    stays a finding, and so does a call through it that can pass `root`: without
    it the copy reads the frozen file beside it, which verification holds equal to
    the live policy, and with it the copy reads the config/project.json at that
    root, an allowlist nothing verified (the live names are not judged so)."""
    modules = {}
    paths = [
        os.path.join(ROOT, name)
        for name in sorted(os.listdir(ROOT))
        if name.endswith(".py") and os.path.isfile(os.path.join(ROOT, name))
    ]
    for root in _spawn_roots():
        for dirpath, _, filenames in walk(os.path.join(ROOT, root)):
            paths.extend(
                os.path.join(dirpath, f) for f in filenames if f.endswith(".py")
            )
    # Its scope is wider than check_D's, so a file only it reads would go
    # unjudged in silence if it skipped a parse failure instead of reporting it.
    for full in paths:
        parsed = _parse_python(full)
        if parsed is not None:
            modules[rel(full).replace(os.sep, "/")] = parsed[0]
    manifest = _read_json_config("config/project.json")
    if manifest is _REFUSED:
        manifest = None
    elif manifest is _NO_DATA:
        manifest = {}
    # A packaged copy of the helper is accepted by its derived import name only
    # when its verification is clean; a refusal or a fault is an error of its own.
    names = ()
    if isinstance(manifest, dict):
        copy = child_env_copy.inspect(ROOT, manifest)
        for m in child_env_copy.messages(copy):
            err(m)
        names = child_env_copy.derived_names(copy)
    findings = []
    spawns = False
    for path in sorted(modules):
        spawns = spawns or bool(spawn_sites(modules[path], names))
        findings.extend(spawn_findings(modules[path], path, names))
    # check_O walks CODE_ROOTS for the shell header and reports that walk's
    # faults; this walk also reaches every spawn root, so a fault only it meets
    # is reported here, once.
    shell, shell_errs = _shell_files(sorted(set(CODE_ROOTS) | set(_spawn_roots())))
    for m in shell_errs:
        if m not in errors:
            err(m)
    for path in sorted(shell):
        if shell[path] != shell_gate.SCRIPT or path == shell_gate.HELPER_SH:
            continue
        text = _read_text(os.path.join(ROOT, path), err)
        if text is not None:
            findings.extend(reexec_findings(text, path))
    has_block = isinstance(manifest, dict) and "child_env" in manifest
    if manifest is not None and (spawns or has_block):
        _, perrs = child_env.child_env_policy(manifest)
        for m in perrs:
            err(
                m
                if m.startswith("config/project.json")
                else "config/project.json: " + m
            )
    if manifest is not None:
        # The gate run's date reaches each goal through the allowlist, so a
        # variable `child_env.names` drops is an allowlist fault; the driver
        # refuses it too, but only once a run has started.
        try:
            run_date.policy(manifest)
        except run_date.RunDateError as exc:
            err(str(exc))
    for m in findings:
        err(m)


# --- check_Y: ADR number spaces --------------------------------------------------
#
# A template ships its own ADRs into every project it generates, and a project
# writes its own. In one numbered directory the two collide: bedrock-platform's
# own 0010 sat beside keel's 0010-0012, and project-jarvis's 0005-0011 beside
# keel's 0005-0012 (measured; docs/adr/keel/K-0013-template-and-project-adr-number-spaces.md).
# config/project.json `adr` names two spaces: the project's (plain numbers) and
# the template's (numbers behind a prefix), each numbered on its own. check_Y
# holds every ADR file to the space it sits in, and every `kind: adr` document
# to one of the two directories. Which names the template owns is a fact the
# template ships with the block (`template_adrs`): a project's own decision
# written into the template space under a free K- number would meet the
# template's next ADR of that number on update, the original collision moved.
# Whether a project edited a template ADR is not decidable from one tree, so it
# is not judged here: scripts/jobs/keep_edited_retired.py guards it on update
# and scripts/audit_project.py's `retired` group reports it.
_ADR_BLOCK = "adr"
_ADR_KEYS = (
    "project_dir",
    "template_dir",
    "template_prefix",
    "number_digits",
    "template_adrs",
)
# The label files a directory carries (check_B's pair plus the README): never
# an ADR, whatever directory they label.
_ADR_LABELS = ("README.md", "AGENT.md", "CLAUDE.md")
# A slug is lower-case words joined by single hyphens: the grammar every ADR
# file name keel and its two measured downstream projects use already has.
_ADR_SLUG = r"[a-z0-9]+(?:-[a-z0-9]+)*"
_ADR_KIND = re.compile(r"^kind:[ \t]*['\"]?adr['\"]?[ \t]*$", re.MULTILINE)


# 255 bytes is the common NAME_MAX when the platform supplies no known limit.
_COMMON_NAME_MAX = 255
_CONFIG_PATTERN_ERRORS = (re.error, RecursionError, OverflowError)


class _PolicyPatternRefused(ValueError):
    """A configured pattern could not compile; its message contains only keys."""


def _compile_policy_pattern(pattern, key):
    """Compile configured text or refuse by key without compiler diagnostics."""
    try:
        return re.compile(pattern)
    except _CONFIG_PATTERN_ERRORS:
        raise _PolicyPatternRefused(
            "%s is not a usable regular expression" % key
        ) from None


def _name_max_or_common(limit):
    """A known positive filename limit, or the common platform fallback."""
    return limit if isinstance(limit, int) and limit > 0 else _COMMON_NAME_MAX


def _adr_name_max(directory):
    """The nearest existing ancestor's filename limit for an ADR directory."""
    if (
        not isinstance(directory, str)
        or directory.startswith("/")
        or {"", ".", ".."} & set(directory.rstrip("/").split("/"))
    ):
        # adr_policy owns malformed directory findings, before any filesystem read.
        return _COMMON_NAME_MAX
    ancestor = os.path.join(ROOT, directory)
    while not os.path.isdir(ancestor):
        parent = os.path.dirname(ancestor)
        if parent == ancestor:
            return _COMMON_NAME_MAX
        ancestor = parent
    try:
        limit = os.pathconf(ancestor, "PC_NAME_MAX")
    except (AttributeError, OSError, ValueError):  # noqa: DROP001 -- an unavailable filename limit uses the common NAME_MAX
        limit = None
    return _name_max_or_common(limit)


def adr_policy(
    manifest, *, project_name_max=_COMMON_NAME_MAX, template_name_max=_COMMON_NAME_MAX
):
    """config/project.json's `adr` block -> (policy, errs). Pure.

    policy is a dict of _ADR_KEYS (the directories as given, without a trailing
    slash) or None when errs is not empty. Filename limits are measured by
    the caller; an unknown limit uses the common NAME_MAX. A consumer refuses
    rather than half-trusting it. Every key is required and an unknown key is an error
    (`_comment` aside), so a typo cannot fall back to a default."""
    if not isinstance(manifest, dict) or _ADR_BLOCK not in manifest:
        return None, [
            "%s is missing -- a project with ADRs (kind: adr) declares its ADR "
            "number spaces there (CONVENTIONS §19)" % _ADR_BLOCK
        ]
    block = manifest[_ADR_BLOCK]
    if not isinstance(block, dict):
        return None, [
            "%s must be an object, got %s" % (_ADR_BLOCK, type(block).__name__)
        ]
    errs = [
        "%s is missing `%s`" % (_ADR_BLOCK, key)
        for key in _ADR_KEYS
        if key not in block
    ]
    errs.extend(
        "%s has an unknown key `%s`" % (_ADR_BLOCK, _shown(key))
        for key in sorted(block)
        if key not in _ADR_KEYS and key != "_comment"
    )
    if errs:
        return None, errs
    policy = {}
    for key in ("project_dir", "template_dir", "template_prefix"):
        value = block[key]
        if not isinstance(value, str) or not value.strip():
            errs.append("%s.%s must be a non-empty string" % (_ADR_BLOCK, key))
            continue
        policy[key] = value.rstrip("/") if key.endswith("_dir") else value
    for key in ("project_dir", "template_dir"):
        value = policy.get(key)
        if value is None:
            continue
        parts = value.split("/")
        # A `.` segment spells the same directory a second way, and check_Y
        # matches a space by its spelling: `./docs/adr` would put every ADR
        # outside its own space and print the directory past `_adr_shown`.
        if value.startswith("/") or {"..", ".", ""} & set(parts):
            errs.append(
                "%s.%s must be a relative path inside the project, with no "
                "`.`, `..` or empty segment, got %s"
                % (_ADR_BLOCK, key, _quoted(block[key]))
            )
    project_dir = policy.get("project_dir")
    if project_dir is not None and project_dir == policy.get("template_dir"):
        errs.append(
            "%s.template_dir must differ from %s.project_dir: the two number "
            "spaces are two directories" % (_ADR_BLOCK, _ADR_BLOCK)
        )
    prefix = policy.get("template_prefix")
    if prefix is not None and prefix[:1].isdigit():
        errs.append(
            "%s.template_prefix must not start with a digit, or a template ADR's "
            "name would read as a project number" % _ADR_BLOCK
        )
    digits = block["number_digits"]
    if isinstance(digits, bool) or not isinstance(digits, int) or digits < 1:
        errs.append("%s.number_digits must be an integer >= 1" % _ADR_BLOCK)
    elif prefix is not None:
        try:
            prefix_bytes = len(os.fsencode(prefix))
        except UnicodeError:
            errs.append(
                "%s.template_prefix cannot be encoded as a file name" % _ADR_BLOCK
            )
        else:
            # A one-character slug makes -a.md the shortest legal suffix.
            width_max = min(
                _name_max_or_common(project_name_max) - len(b"-a.md"),
                _name_max_or_common(template_name_max) - prefix_bytes - len(b"-a.md"),
            )
            if digits > width_max:
                errs.append(
                    "%s.number_digits exceeds the file-name byte limit of an ADR space"
                    % _ADR_BLOCK
                )
            else:
                policy["number_digits"] = digits
    owned = block["template_adrs"]
    if not isinstance(owned, list) or not all(isinstance(n, str) for n in owned):
        errs.append(
            "%s.template_adrs must be a list of the file names the template "
            "ships in template_dir" % _ADR_BLOCK
        )
    elif not errs:
        try:
            template_re = _adr_grammars(policy)[1]
        except _PolicyPatternRefused as exc:
            return None, [str(exc)]
        shape = _shown(policy["template_prefix"]) + "N" * policy["number_digits"]
        errs.extend(
            "%s.template_adrs names %s, not a %s-<slug>.md file name"
            % (_ADR_BLOCK, _quoted(name), shape)
            for name in owned
            if not template_re.fullmatch(name)
        )
        errs.extend(
            "%s.template_adrs names %s twice" % (_ADR_BLOCK, _quoted(name))
            for name in sorted({n for n in owned if owned.count(n) > 1})
        )
        policy["template_adrs"] = list(owned)
    return (None, errs) if errs else (policy, [])


def _adr_grammars(policy):
    """(project pattern, template pattern), each capturing the number."""
    number = r"([0-9]{%d})" % policy["number_digits"]
    tail = "-" + _ADR_SLUG + r"\.md"
    return (
        _compile_policy_pattern(number + tail + "$", "adr.number_digits"),
        _compile_policy_pattern(
            re.escape(policy["template_prefix"]) + number + tail + "$",
            "adr.template_prefix",
        ),
    )


def adr_inventory(policy):
    """{"project": [...], "template": [...]}: every ADR candidate directly in
    each space -- a Markdown file (`.md` in any case) that is not a label -- as
    (number, relpath), number None when the name is outside the space's
    grammar. Sorted by path. An absent directory is an empty space."""
    project_re, template_re = _adr_grammars(policy)
    out = {}
    for space, key, grammar in (
        ("project", "project_dir", project_re),
        ("template", "template_dir", template_re),
    ):
        base = os.path.join(ROOT, *policy[key].split("/"))
        names = []
        if os.path.isdir(base):
            names = sorted(
                n
                for n in os.listdir(base)
                if n.lower().endswith(".md")
                and n not in _ADR_LABELS
                and os.path.isfile(os.path.join(base, n))
            )
        found = []
        for name in names:
            m = grammar.fullmatch(name)
            found.append((m.group(1) if m else None, policy[key] + "/" + name))
        out[space] = found
    return out


def _adr_shown(policy, path):
    """An ADR's path as a message shows it. Only its configured text passes
    through _shown: the number space it lies under, the longer one first since
    one space may hold the other, and the template prefix its name begins with.
    The rest is the tree's own directory and name and shows as written, so the
    reader can tell which file to rename."""
    head, rest = "", path
    spaces = sorted((policy["project_dir"], policy["template_dir"]), key=len)
    for space in reversed(spaces):
        if path.startswith(space + "/"):
            head, rest = _shown(space) + "/", path[len(space) + 1 :]
            break
    folder, _, name = rest.rpartition("/")
    prefix = policy["template_prefix"]
    if name.startswith(prefix):
        name = _shown(prefix) + name[len(prefix) :]
    return head + (folder + "/" if folder else "") + name


def adr_documents():
    """Every Markdown document under ROOT whose frontmatter declares
    `kind: adr`, as sorted relpaths with `/` separators. A tree with one has
    ADRs, so it must say where they live; one outside both spaces is judged
    by check_Y."""
    found = []
    for dirpath, _, filenames in walk(ROOT):
        for f in filenames:
            if not f.lower().endswith(".md"):
                continue
            full = os.path.join(dirpath, f)
            try:
                with open(full, encoding="utf-8") as fh:
                    text = fh.read()
            except UNREADABLE:  # noqa: DROP001 -- check_A reports an unreadable document
                continue
            if not text.startswith("---"):
                continue
            end = text.find("\n---", 3)
            if end > 0 and _ADR_KIND.search(text, 3, end):
                found.append(rel(full).replace(os.sep, "/"))
    return sorted(found)


def _unquote(value):
    value = value.strip()
    if len(value) >= 2 and value[0] == value[-1] and value[0] in ("'", '"'):
        return value[1:-1]
    return value


def check_Y():
    """ERROR when config/project.json `adr` is missing (in a tree with a
    `kind: adr` document) or malformed; when a project-space ADR carries the
    template prefix or is not NNNN-<slug>.md; when a template-space ADR is not
    <prefix>NNNN-<slug>.md (it names the project space as where an unprefixed
    one belongs) or is not a name `adr.template_adrs` lists, and when a listed
    name is not a file there; when a `kind: adr` document lives anywhere but
    directly in one of the two spaces; when two ADRs share a number within one space (the same
    number once in each space is the point); and when an ADR's frontmatter
    kind is not adr or its title does not begin ADR-<prefix?>NNNN: for its own
    file. WARN when both spaces hold no ADR. Silent with neither a block nor
    an ADR; an unreadable manifest is reported once, by the reader. A kept
    copy of a template ADR the project edited shares its id with the template's
    file, and check_A's duplicate-id error already names both."""
    manifest = _read_json_config(os.path.join("config", "project.json"))
    if manifest is _REFUSED:
        return
    if manifest is _NO_DATA:
        manifest = {}
    documents = adr_documents()
    if isinstance(manifest, dict) and _ADR_BLOCK not in manifest and not documents:
        return
    block = manifest.get(_ADR_BLOCK)
    limits = (
        {key: _adr_name_max(block.get(key)) for key in ("project_dir", "template_dir")}
        if isinstance(block, dict)
        else {}
    )
    policy, perrs = adr_policy(
        manifest,
        project_name_max=limits.get("project_dir"),
        template_name_max=limits.get("template_dir"),
    )
    for m in perrs:
        err("config/project.json: " + m)
    if policy is None:
        return
    spaces = adr_inventory(policy)
    prefix = policy["template_prefix"]
    shape = "N" * policy["number_digits"]
    # What a message shows of the configured text: the spaces' directories,
    # the prefix, and the configured part of an ADR's path (_adr_shown).
    project_dir = _shown(policy["project_dir"])
    template_dir = _shown(policy["template_dir"])
    project_re, template_re = _adr_grammars(policy)
    for number, path in spaces["project"]:
        name = path.rsplit("/", 1)[1]
        if template_re.fullmatch(name) or name.startswith(prefix):
            err(
                "%s: an ADR named with the template prefix '%s' is a template "
                "ADR; it belongs in %s, not in the project space %s"
                % (_adr_shown(policy, path), _shown(prefix), template_dir, project_dir)
            )
        elif number is None:
            err(
                "%s: an ADR in %s is named %s-<slug>.md (a lower-case "
                "hyphenated slug)" % (_adr_shown(policy, path), project_dir, shape)
            )
    owned = policy["template_adrs"]
    for number, path in spaces["template"]:
        if number is None:
            err(
                "%s: the template space %s holds only %s%s-<slug>.md; a project "
                "ADR belongs in %s"
                % (
                    _adr_shown(policy, path),
                    template_dir,
                    _shown(prefix),
                    shape,
                    project_dir,
                )
            )
        elif path.rsplit("/", 1)[1] not in owned:
            err(
                "%s: the template does not ship this ADR (config/project.json "
                "adr.template_adrs), so the template's own next ADR of that "
                "number would meet it on update; a project's decision belongs in "
                "%s as %s-<slug>.md, and a template lists each ADR it ships"
                % (_adr_shown(policy, path), project_dir, shape)
            )
    present = {path.rsplit("/", 1)[1] for _n, path in spaces["template"]}
    for name in owned:
        if name not in present:
            err(
                "config/project.json: adr.template_adrs names %s, which %s "
                "lacks; the list names exactly the ADRs the template ships"
                % (_shown(name), template_dir)
            )
    homes = (policy["project_dir"], policy["template_dir"])
    for path in documents:
        parent = path.rsplit("/", 1)[0] if "/" in path else ""
        if parent not in homes:
            err(
                "%s: an ADR (kind: adr) lives directly in %s or %s, where it is "
                "numbered against the others in its space"
                % (_adr_shown(policy, path), project_dir, template_dir)
            )
    for space, label in (("project", ""), ("template", prefix)):
        by_number = {}
        for number, path in spaces[space]:
            if number is not None:
                by_number.setdefault(number, []).append(path)
        for number in sorted(by_number):
            paths = by_number[number]
            if len(paths) > 1:
                err(
                    "%s: ADR number %s%s is also taken by %s (a number is unique "
                    "within its space)"
                    % (
                        _adr_shown(policy, paths[0]),
                        _shown(label),
                        number,
                        ", ".join(_adr_shown(policy, p) for p in paths[1:]),
                    )
                )
        for number in sorted(by_number):
            for path in by_number[number]:
                full = os.path.join(ROOT, *path.split("/"))
                try:
                    with open(full, encoding="utf-8"):
                        pass
                except UNREADABLE:  # noqa: DROP001 -- check_A reports an unreadable document
                    continue
                fm = parse_frontmatter(full) or {}
                kind = _unquote(fm.get("kind", ""))
                if kind != "adr":
                    err(
                        "%s: an ADR has frontmatter kind: adr, not '%s'"
                        % (_adr_shown(policy, path), kind)
                    )
                want = "ADR-%s%s:" % (label, number)
                title = _unquote(fm.get("title", ""))
                if not title.startswith(want):
                    err(
                        "%s: an ADR's title begins '%s', naming its own file (got "
                        "'%s')"
                        % (
                            _adr_shown(policy, path),
                            "ADR-%s%s:" % (_shown(label), number),
                            title,
                        )
                    )
    if not spaces["project"] and not spaces["template"]:
        warn(
            "ADR number spaces: %s and %s hold no ADR (config/project.json adr)"
            % (project_dir, template_dir)
        )


# --- check_Z: campaigns and slices carry one checked name ---------------------
#
# A campaign and a slice each have one id, built from config/project.json
# `work_naming` (CONVENTIONS §20), so a plan row, a commit trailer and another
# repository's ledger name the same unit of work. This check judges the tree:
# plan-doc tables, campaign headings and prose mentions. The commit half reads
# git, so it is tests/integration/test_work_trailers.py, not a letter here
# (ADR-K-0009: check_structure.py does not shell to git).

_WORK_BLOCK = "work_naming"
_WORK_KEYS = (
    "plan_kinds",
    "slice_column",
    "campaign_id",
    "slice_id",
    "backlog_id",
    "slice_trailer",
    "backlog_trailer",
    "adoption_boundary",
)
# What finds a plan doc when the block itself is missing, so that error can
# name the document that needs the block. They are the template's shipped
# default, and tests/unit/scripts/test_check_z.py pins them to it: check_Y's
# _ADR_KIND makes the same move for the same reason.
_WORK_PLAN_KINDS_FALLBACK = ("design",)
_WORK_SLICE_COLUMN_FALLBACK = "Slice"
# A number in an id is a positive integer without a leading zero, so CMP-01
# and CMP-1 cannot both name campaign 1.
# Four digits cover 9999 campaigns/slices while bounding conversion and gap scans.
_WORK_NUMBER = "[1-9][0-9]{0,3}"
# What prose reads as a number when it looks for an id: any run that starts
# with a digit, so CMP-1.S02 or CMP-1.S9a is read whole and judged malformed
# instead of being read as the campaign CMP-1 it starts with.
_WORK_NUMBER_LOOSE = "[0-9][A-Za-z0-9_]*"
_WORK_PLACEHOLDER = re.compile(r"<([^<>]*)>")
# git(1) interpret-trailers: a key is letters, digits and hyphens.
_TRAILER_KEY = re.compile(r"^[A-Za-z0-9][A-Za-z0-9-]*$")
_FRONTMATTER_KIND = re.compile(r"^kind:[ \t]*(.*?)[ \t]*$", re.MULTILINE)


def _id_template_error(key, template, placeholder):
    """Why *template* is not an id template with exactly one <placeholder>
    after a literal, else None."""
    names = _WORK_PLACEHOLDER.findall(template)
    unknown = sorted({n for n in names if n not in ("n", "m")})
    if unknown:
        return (
            "%s.%s has an unknown placeholder <%s>; the placeholders are <n> and <m>"
            % (
                _WORK_BLOCK,
                key,
                unknown[0],
            )
        )
    if "<" in _WORK_PLACEHOLDER.sub("", template) or ">" in _WORK_PLACEHOLDER.sub(
        "", template
    ):
        return "%s.%s has an unclosed placeholder" % (_WORK_BLOCK, key)
    other = "m" if placeholder == "n" else "n"
    if names.count(placeholder) != 1 or other in names:
        return "%s.%s must hold exactly one <%s>%s, got %s" % (
            _WORK_BLOCK,
            key,
            placeholder,
            "" if placeholder == "n" else " after the campaign id",
            _quoted(template),
        )
    if template.startswith("<"):
        return (
            "%s.%s must open with a literal before <%s>, or any number in prose "
            "would read as an id, got %s"
            % (_WORK_BLOCK, key, placeholder, _quoted(template))
        )
    return None


def work_naming_policy(manifest):
    """config/project.json's `work_naming` block -> (policy, errs). Pure.

    policy is a dict of _WORK_KEYS, or None when errs is not empty: a consumer
    refuses rather than half-trusting it. Every key is required and an unknown
    key is an error (`_comment` aside), so a typo cannot fall back to a
    default."""
    if not isinstance(manifest, dict) or _WORK_BLOCK not in manifest:
        return None, [
            "%s is missing -- it declares how campaigns and slices are named "
            "and which commit trailers name them (CONVENTIONS §20)" % _WORK_BLOCK
        ]
    block = manifest[_WORK_BLOCK]
    if not isinstance(block, dict):
        return None, [
            "%s must be an object, got %s" % (_WORK_BLOCK, type(block).__name__)
        ]
    errs = [
        "%s is missing `%s`" % (_WORK_BLOCK, key)
        for key in _WORK_KEYS
        if key not in block
    ]
    errs.extend(
        "%s has an unknown key `%s`" % (_WORK_BLOCK, _shown(key))
        for key in sorted(block)
        if key not in _WORK_KEYS and key != "_comment"
    )
    if errs:
        return None, errs
    kinds = block["plan_kinds"]
    if (
        not isinstance(kinds, list)
        or not kinds
        or not all(isinstance(k, str) and k.strip() for k in kinds)
    ):
        errs.append(
            "%s.plan_kinds must be a non-empty list of frontmatter kinds" % _WORK_BLOCK
        )
    for key in ("slice_column", "slice_trailer", "backlog_trailer"):
        value = block[key]
        if not isinstance(value, str) or not value.strip():
            errs.append("%s.%s must be a non-empty string" % (_WORK_BLOCK, key))
        elif key != "slice_column" and not _TRAILER_KEY.fullmatch(value):
            errs.append(
                "%s.%s must be a git trailer key (letters, digits and hyphens), "
                "got %s" % (_WORK_BLOCK, key, _quoted(value))
            )
    slice_key, backlog_key = block["slice_trailer"], block["backlog_trailer"]
    if (
        isinstance(slice_key, str)
        and isinstance(backlog_key, str)
        and _TRAILER_KEY.fullmatch(slice_key)
        and slice_key.lower() == backlog_key.lower()
    ):
        errs.append(
            "%s.backlog_trailer must differ from %s.slice_trailer, case aside: git "
            "reads trailer keys without case" % (_WORK_BLOCK, _WORK_BLOCK)
        )
    campaign, slice_ = block["campaign_id"], block["slice_id"]
    problem = None
    if not isinstance(campaign, str):
        problem = "%s.campaign_id must be a string" % _WORK_BLOCK
    else:
        problem = _id_template_error("campaign_id", campaign, "n")
    if problem:
        errs.append(problem)
    elif not isinstance(slice_, str) or not slice_.startswith(campaign):
        errs.append(
            "%s.slice_id must start with campaign_id %s, so a slice id names its "
            "campaign, got %s" % (_WORK_BLOCK, _quoted(campaign), _quoted(slice_))
        )
    else:
        suffix = slice_[len(campaign) :]
        problem = _id_template_error("slice_id", suffix, "m")
        if problem:
            errs.append(problem.replace(_quoted(suffix), _quoted(slice_)))
    pattern = block["backlog_id"]
    if not isinstance(pattern, str) or not pattern:
        errs.append(
            "%s.backlog_id must be a non-empty regular expression" % _WORK_BLOCK
        )
    else:
        try:
            _compile_policy_pattern(pattern, "work_naming.backlog_id")
        except _PolicyPatternRefused as exc:
            errs.append(str(exc))
    boundary = block["adoption_boundary"]
    if boundary is not None and (not isinstance(boundary, str) or not boundary.strip()):
        errs.append(
            "%s.adoption_boundary must be null or a commit (a non-empty string), "
            "got %s" % (_WORK_BLOCK, _quoted(boundary))
        )
    if errs:
        return None, errs
    policy = {key: block[key] for key in _WORK_KEYS}
    policy["plan_kinds"] = list(kinds)
    try:
        id_grammar(policy)
    except _PolicyPatternRefused as exc:
        return None, [str(exc)]
    return policy, []


def _template_regex(template, groups, number=_WORK_NUMBER):
    """*template* as a regex: each placeholder a named group matching
    *number*, the rest literal."""
    out, pos = [], 0
    for m in _WORK_PLACEHOLDER.finditer(template):
        out.append(re.escape(template[pos : m.start()]))
        out.append("(?P<%s>%s)" % (groups[m.group(1)], number))
        pos = m.end()
    out.append(re.escape(template[pos:]))
    return "".join(out)


def id_grammar(policy):
    """The compiled id grammar of a valid policy: `campaign` and `slice` match
    a whole id (groups n, and n and m); `mention` finds an id-shaped token in
    prose, with an optional `<project>:` prefix in group `prefix`. A mention's
    numbers are read loosely (any run from a digit), so a token is judged
    whole: `campaign` or `slice` decides whether it is well formed."""
    campaign = _template_regex(policy["campaign_id"], {"n": "n"})
    suffix = _template_regex(
        policy["slice_id"][len(policy["campaign_id"]) :], {"m": "m"}
    )
    loose_campaign = _template_regex(
        policy["campaign_id"], {"n": "n"}, _WORK_NUMBER_LOOSE
    )
    loose_suffix = _template_regex(
        policy["slice_id"][len(policy["campaign_id"]) :],
        {"m": "m"},
        _WORK_NUMBER_LOOSE,
    )
    return {
        "campaign": _compile_policy_pattern(
            "^%s\\Z" % campaign, "work_naming.campaign_id"
        ),
        "slice": _compile_policy_pattern(
            "^%s%s\\Z" % (campaign, suffix), "work_naming.slice_id"
        ),
        # A word character on either side makes the id part of another word.
        "mention": _compile_policy_pattern(
            "(?<![A-Za-z0-9_])(?:(?P<prefix>[A-Za-z0-9_][A-Za-z0-9_.-]*):)?"
            "%s(?:%s)?(?![A-Za-z0-9_])" % (loose_campaign, loose_suffix),
            "work_naming.campaign_id and work_naming.slice_id",
        ),
    }


def _work_id(policy, n, m=None):
    if m is None:
        return policy["campaign_id"].replace("<n>", str(n))
    return policy["slice_id"].replace("<n>", str(n)).replace("<m>", str(m))


def _work_shown(policy, n, m=None):
    """_work_id as a message shows it. The template is configured text and the
    numbers are the document's: when _shown hides the template, the numbers
    follow it as `<n>=N <m>=M`, so the reader can tell which id is meant."""
    key = "campaign_id" if m is None else "slice_id"
    template = _shown(policy[key])
    if template == policy[key]:
        return _work_id(policy, n, m)
    if m is None:
        return "%s <n>=%d" % (template, n)
    return "%s <n>=%d <m>=%d" % (template, n, m)


def _cells(line):
    return [c.strip() for c in line.strip().strip("|").split("|")]


def _slice_tables(lines, column):
    """[(header index, [row indexes])] for every pipe table in *lines* whose
    first header cell is *column*."""
    found, i = [], 0
    while i < len(lines):
        line = lines[i]
        if (
            line.startswith("|")
            and i + 1 < len(lines)
            and _TABLE_RULE.match(lines[i + 1])
        ):
            rows, j = [], i + 2
            while j < len(lines) and lines[j].startswith("|"):
                rows.append(j)
                j += 1
            if _cells(line)[0] == column:
                found.append((i, rows))
            i = j
            continue
        i += 1
    return found


def _mentions(lines, grammar, own_name):
    """[(line number, token, n, m)] for every id-shaped token in *lines* that
    is this repository's: bare or prefixed with its own name. m is None for a
    campaign; n and m are both None for a token outside the grammar. A foreign
    prefix is another repository's id and not judged here."""
    out = []
    for i, line in enumerate(lines):
        for m in grammar["mention"].finditer(line):
            prefix = m.group("prefix")
            if prefix is not None and prefix != own_name:
                continue
            bare = m.group(0)[len(prefix) + 1 :] if prefix is not None else m.group(0)
            whole = grammar["slice"].match(bare) or grammar["campaign"].match(bare)
            if whole is None:
                out.append((i + 1, m.group(0), None, None))
                continue
            parts = whole.groupdict()
            out.append(
                (
                    i + 1,
                    m.group(0),
                    int(parts["n"]),
                    int(parts["m"]) if parts.get("m") is not None else None,
                )
            )
    return out


def parse_plan(text, policy, own_name):
    """A plan doc's slice tables and mentions. Pure.

    Returns {"tables": [{"line", "scope", "rows"}], "mentions": [...]}. A
    table's scope is the nearest enclosing heading that names at least one
    campaign ({"line", "campaigns": [n, ...]}), or None; a row is {"line",
    "cell" (raw), "n", "m"} with n and m None for a cell that is not a slice
    id. The first cell of a slice row is its declaration, so it is not also a
    mention."""
    grammar = id_grammar(policy)
    lines = _unfenced_lines(text)
    prose = _prose_lines(text)
    tables = _slice_tables(lines, policy["slice_column"])
    declaring = set()
    for _header, rows in tables:
        declaring.update(rows)
    for i in declaring:
        first = prose[i].find("|")
        second = prose[i].find("|", first + 1)
        if first >= 0 and second > first:
            prose[i] = (
                prose[i][: first + 1] + " " * (second - first - 1) + prose[i][second:]
            )
    headings = {}
    for i, line in enumerate(lines):
        if _ATX_HEADING.fullmatch(line):
            level = len(line) - len(line.lstrip("#"))
            campaigns = sorted(
                {
                    n
                    for _l, _t, n, m in _mentions([prose[i]], grammar, own_name)
                    if n is not None and m is None
                }
            )
            headings[i] = (level, campaigns)
    out_tables = []
    stack = []
    heading_lines = sorted(headings)
    hpos = 0
    for header, rows in tables:
        while hpos < len(heading_lines) and heading_lines[hpos] < header:
            idx = heading_lines[hpos]
            level, campaigns = headings[idx]
            while stack and stack[-1][0] >= level:
                stack.pop()
            stack.append((level, idx, campaigns))
            hpos += 1
        scope = None
        for _level, idx, campaigns in reversed(stack):
            if campaigns:
                scope = {"line": idx + 1, "campaigns": campaigns}
                break
        out_rows = []
        for r in rows:
            cell = _cells(lines[r])[0]
            m = grammar["slice"].match(cell)
            out_rows.append(
                {
                    "line": r + 1,
                    "cell": cell,
                    "n": int(m.group("n")) if m else None,
                    "m": int(m.group("m")) if m else None,
                }
            )
        out_tables.append({"line": header + 1, "scope": scope, "rows": out_rows})
    return {"tables": out_tables, "mentions": _mentions(prose, grammar, own_name)}


def _frontmatter_kind(text):
    if not text.startswith("---"):
        return None
    end = text.find("\n---", 3)
    if end < 0:
        return None
    m = _FRONTMATTER_KIND.search(text, 3, end)
    return _unquote(m.group(1)) if m else None


def _markdown_texts(root):
    """[(relpath, text)] for every Markdown file under *root*, sorted. A
    symlink is skipped (its target is read under its own name) and so is an
    unreadable file (check_A reports it)."""
    out = []
    for dirpath, _, filenames in walk(root):
        for f in filenames:
            full = os.path.join(dirpath, f)
            if not f.lower().endswith(".md") or os.path.islink(full):
                continue
            try:
                with open(full, encoding="utf-8") as fh:
                    text = fh.read()
            except UNREADABLE:  # noqa: DROP001 -- check_A reports an unreadable governed document
                continue
            out.append((os.path.relpath(full, root).replace(os.sep, "/"), text))
    return sorted(out)


def _inventory(texts, policy, own_name):
    docs = []
    for path, text in texts:
        if _frontmatter_kind(text) not in policy["plan_kinds"]:
            continue
        parsed = parse_plan(text, policy, own_name)
        if parsed["tables"]:
            docs.append((path, parsed))
    campaigns, slices = {}, {}
    for path, parsed in docs:
        for table in parsed["tables"]:
            scope = table["scope"]
            if scope is None or len(scope["campaigns"]) != 1:
                continue
            n = scope["campaigns"][0]
            campaigns.setdefault(_work_id(policy, n), (path, scope["line"]))
            for row in table["rows"]:
                if row["n"] == n:
                    slices.setdefault(
                        _work_id(policy, n, row["m"]), (path, row["line"])
                    )
    return {"docs": docs, "campaigns": campaigns, "slices": slices}


def work_owner(manifest):
    """This repository's own `<project>:` prefix: config/project.json `name`
    when it is a non-empty string, else None (no prefixed id is then this
    repository's). check_Z and the trailer test read it here, so both read a
    plan doc the same way."""
    own = manifest.get("name") if isinstance(manifest, dict) else None
    return own if isinstance(own, str) and own else None


def plan_inventory(root, policy, own_name=None):
    """Every plan doc under *root* and what it declares: {"docs": [(relpath,
    parse_plan result)], "campaigns": {id: (relpath, line)}, "slices": {id:
    (relpath, line)}}. A plan doc has a frontmatter kind in plan_kinds and a
    slice_column table; a campaign is declared by the heading that scopes its
    table, and a slice by a well-formed row of that campaign under it."""
    return _inventory(_markdown_texts(root), policy, own_name)


def _judge_plan(path, parsed, policy):
    """Emit the findings one plan doc carries on its own."""
    column, shape = _shown(policy["slice_column"]), _shown(policy["slice_id"])
    sequences = {}
    for table in parsed["tables"]:
        scope = table["scope"]
        if scope is None:
            err(
                "%s:%d: a %s table sits under no campaign heading; put it under a "
                "heading that names one %s (CONVENTIONS §20)"
                % (path, table["line"], column, _shown(policy["campaign_id"]))
            )
        elif len(scope["campaigns"]) > 1:
            err(
                "%s:%d: the heading at line %d scoping this %s table names %d "
                "campaigns (%s); it names exactly one"
                % (
                    path,
                    table["line"],
                    scope["line"],
                    column,
                    len(scope["campaigns"]),
                    ", ".join(_work_shown(policy, n) for n in scope["campaigns"]),
                )
            )
        for row in table["rows"]:
            if row["n"] is None:
                err(
                    "%s:%d: %s cell %r is not a %s id (config/project.json "
                    "work_naming.slice_id, CONVENTIONS §20)"
                    % (path, row["line"], column, row["cell"], shape)
                )
            elif scope is not None and len(scope["campaigns"]) == 1:
                n = scope["campaigns"][0]
                if row["n"] != n:
                    err(
                        "%s:%d: %s sits under the heading of %s (line %d); a row "
                        "names the campaign it is listed under"
                        % (
                            path,
                            row["line"],
                            row["cell"],
                            _work_shown(policy, n),
                            scope["line"],
                        )
                    )
                else:
                    sequences.setdefault((scope["line"], n), []).append(
                        (row["line"], row["m"])
                    )
    for (heading, n), rows in sorted(sequences.items()):
        seen, top = {}, 0
        for line, m in rows:
            here = _work_shown(policy, n, m)
            if m in seen:
                err(
                    "%s:%d: %s is also declared at line %d"
                    % (path, line, here, seen[m])
                )
                continue
            if m < top:
                err(
                    "%s:%d: %s comes after %s; rows run S1..Sk in document order"
                    % (path, line, here, _work_shown(policy, n, top))
                )
            seen[m] = line
            top = max(top, m)
        missing = [k for k in range(1, top + 1) if k not in seen]
        if missing:
            err(
                "%s:%d: %s skips %s; rows run S1..Sk in document order with no gap"
                % (
                    path,
                    heading,
                    _work_shown(policy, n),
                    ", ".join(_work_shown(policy, n, k) for k in missing),
                )
            )
    if not sequences:
        warn(
            "%s: a plan doc (a %s table) declares no slice yet (CONVENTIONS §20)"
            % (path, column)
        )


def check_Z():
    """ERROR when config/project.json `work_naming` is missing (in a tree with
    a plan doc) or malformed; when a plan doc's slice cell is not a slice id;
    when a slice table sits under no campaign heading, or under one naming two
    or more; when a row names another campaign than its heading's; when a
    campaign's rows repeat, run out of order or skip a slice; when a campaign
    is declared twice across the plan docs or the declared campaigns skip a
    number; and when a Markdown document mentions, bare or with the project's
    own `name:` prefix, an id no plan doc declares or an id-shaped token the
    grammar does not accept (CMP-1.S02 is malformed, not campaign CMP-1).
    The own name is `work_owner`'s. WARN on a plan doc that
    declares no slice. Silent with neither a block nor a plan doc; an
    unreadable manifest is reported once, by the reader. Commit trailers are
    tests/integration/test_work_trailers.py's to judge (ADR-K-0009)."""
    manifest = _read_json_config(os.path.join("config", "project.json"))
    if manifest is _REFUSED:
        return
    if manifest is _NO_DATA:
        manifest = {}
    texts = _markdown_texts(ROOT)
    if isinstance(manifest, dict) and _WORK_BLOCK not in manifest:
        plans = [
            path
            for path, text in texts
            if _frontmatter_kind(text) in _WORK_PLAN_KINDS_FALLBACK
            and _slice_tables(_unfenced_lines(text), _WORK_SLICE_COLUMN_FALLBACK)
        ]
        if plans:
            err(
                "config/project.json: %s is missing -- %s is a plan doc, so the "
                "project declares how its campaigns and slices are named "
                "(CONVENTIONS §20)" % (_WORK_BLOCK, ", ".join(plans))
            )
        return
    policy, perrs = work_naming_policy(manifest)
    for m in perrs:
        err("config/project.json: " + m)
    if policy is None:
        return
    own = work_owner(manifest)
    inventory = _inventory(texts, policy, own)
    first = {}
    for path, parsed in inventory["docs"]:
        _judge_plan(path, parsed, policy)
        heads = sorted(
            {
                (t["scope"]["line"], t["scope"]["campaigns"][0])
                for t in parsed["tables"]
                if t["scope"] is not None and len(t["scope"]["campaigns"]) == 1
            }
        )
        for line, n in heads:
            if n in first:
                err(
                    "%s:%d: campaign %s is also declared at %s:%d; a campaign is "
                    "declared by one heading"
                    % (path, line, _work_shown(policy, n), first[n][0], first[n][1])
                )
            else:
                first[n] = (path, line)
    for n in sorted(first):
        missing = [k for k in range(1, n) if k not in first]
        if missing:
            err(
                "%s:%d: %s is declared but %s is not; campaigns run from %s with "
                "no gap"
                % (
                    first[n][0],
                    first[n][1],
                    _work_shown(policy, n),
                    ", ".join(_work_shown(policy, k) for k in missing),
                    _work_shown(policy, 1),
                )
            )
            break
    plan_paths = dict(inventory["docs"])
    grammar = id_grammar(policy)
    for path, text in texts:
        parsed = plan_paths.get(path)
        found = (
            parsed["mentions"]
            if parsed is not None
            else _mentions(_prose_lines(text), grammar, own)
        )
        for line, token, n, m in found:
            if n is None:
                err(
                    "%s:%d: %s is not a %s or %s id (config/project.json "
                    "work_naming, CONVENTIONS §20)"
                    % (
                        path,
                        line,
                        token,
                        _shown(policy["campaign_id"]),
                        _shown(policy["slice_id"]),
                    )
                )
            elif m is None:
                if _work_id(policy, n) not in inventory["campaigns"]:
                    err(
                        "%s:%d: %s names no campaign a plan doc declares"
                        % (path, line, token)
                    )
            elif _work_id(policy, n, m) not in inventory["slices"]:
                err(
                    "%s:%d: %s names no slice a plan doc declares" % (path, line, token)
                )


# Every check, in the order a run makes them. tests/unit/scripts/
# test_check_structure_root.py fails a check_<LETTER> defined but not listed.
CHECKS = (
    ("A", check_A),
    ("B", check_B),
    ("C", check_C),
    ("D", check_D),
    ("E", check_E),
    ("F", check_F),
    ("G", check_G),
    ("H", check_H),
    ("I", check_I),
    ("J", check_J),
    ("K", check_K),
    ("L", check_L),
    ("M", check_M),
    ("N", check_N),
    ("O", check_O),
    ("P", check_P),
    ("Q", check_Q),
    ("R", check_R),
    ("S", check_S),
    ("T", check_T),
    ("U", check_U),
    ("V", check_V),
    ("W", check_W),
    ("X", check_X),
    ("Y", check_Y),
    ("Z", check_Z),
)

# The JSON configs the checks read through _read_json_config, so a caller that
# reports on them (scripts/audit_project.py's config group) derives the set
# instead of re-typing it; the mirror test fails a third config read but not
# listed here.
JSON_CONFIGS = (
    os.path.join("config", "project.json"),
    os.path.join("config", "practices.json"),
)


# --- the project's own checks (structure.project_checks, ADR-K-0014) ----------
#
# A generated project adds a check as a module in a directory it owns, never as
# an edit to this file, which `copier update` would then conflict on in the very
# module the update's restamp imports. The modules are project code run in this
# process, with the same trust as its Makefile: not a sandbox. They can only
# add findings: run_checks has built the template's findings before the first
# one loads, each runs against fresh errors/warnings lists whose entries are its
# own findings, and no knob here waives a template check.

_PROJECT_TIERS = ("warning", "error")


def _conflict_line(text):
    """The line of the first complete merge-conflict hunk in *text*, or None.
    scripts/jobs/conflict_guard.py's grammar, restated because this gate
    imports nothing from scripts/jobs/: an opening marker line, then a
    separator line, then a closing marker line (labels allowed on the outer
    two). Spelled as repetitions so this file holds no marker text."""
    opening, split, closing = "<" * 7, "=" * 7, ">" * 7
    opened, seen_split = None, False
    for lineno, line in enumerate(text.splitlines(), 1):
        body = line.rstrip("\r\n")
        if body == opening or body.startswith(opening + " "):
            opened, seen_split = lineno, False
        elif opened is not None and not seen_split and body == split:
            seen_split = True
        elif seen_split and (body == closing or body.startswith(closing + " ")):
            return opened
    return None


def _short(value):
    text = repr(value)
    return text if len(text) <= 80 else text[:77] + "..."


def _project_pairs(result):
    """(warnings, errors): the messages a check's return value carries, sorted
    within each tier, a malformed value or item turned into an error message.
    The contract is an iterable of (tier, message) pairs, tier in
    _PROJECT_TIERS and message a non-empty str; iterating may raise, and the
    caller treats that as the check raising."""
    if isinstance(result, (str, bytes)) or not hasattr(result, "__iter__"):
        return [], [
            "check returned %s, want an iterable of (tier, message) pairs"
            % _short(result)
        ]
    found = {"warning": [], "error": []}
    for item in result:
        if (
            isinstance(item, (tuple, list))
            and len(item) == 2
            and item[0] in _PROJECT_TIERS
            and isinstance(item[1], str)
            and item[1]
        ):
            found[item[0]].append(item[1])
        else:
            found["error"].append(
                "check returned the item %s, want (tier, message) with tier one of "
                "%s and a non-empty str message" % (_short(item), _PROJECT_TIERS)
            )
    return sorted(found["warning"]), sorted(found["error"])


def _run_project_check(path, modname):
    """(warnings, errors) from one project check module at *path*, every
    failure an error: the file cannot be read or decoded, holds a conflict hunk
    (never executed), does not compile, raises or exits while loading, has no
    callable `check`, or `check(ROOT)` raises, exits or returns a malformed
    value. The module runs from the bytes read here (no second read, no
    __pycache__ written into the project) under *modname*, and is never put in
    sys.modules, so each run loads it afresh. A name that is not a regular
    file (a dangling symlink, a device) is an error, never opened."""
    if not os.path.isfile(path):
        if os.path.islink(path):
            return [], ["is a symlink whose target is missing (%s)" % os.readlink(path)]
        return [], ["is not a regular file"]
    try:
        with open(path, "rb") as fh:
            raw = fh.read()
    except OSError as exc:
        return [], ["cannot read (%s)" % (exc.strerror or exc)]
    try:
        text = raw.decode("utf-8")
    except UnicodeDecodeError as exc:
        return [], ["is not UTF-8 (%s)" % exc]
    line = _conflict_line(text)
    if line is not None:
        return [], [
            "conflict markers at line %d; resolve before the check can load" % line
        ]
    try:
        code = compile(text, path, "exec", dont_inherit=True)
    except SyntaxError as exc:
        return [], ["SyntaxError at line %s: %s" % (exc.lineno, exc.msg)]
    except ValueError as exc:  # source with a NUL byte
        return [], ["does not compile (%s)" % exc]
    spec = importlib.util.spec_from_file_location(modname, path)
    module = importlib.util.module_from_spec(spec)
    stage = "loading the module"
    try:
        exec(code, module.__dict__)
        check = getattr(module, "check", None)
        if not callable(check):
            return [], [
                "has no callable check(root); define one returning (tier, message) "
                "pairs"
            ]
        stage = "check(root)"
        return _project_pairs(check(ROOT))
    # SystemExit too: a check calling sys.exit(0) must not end the gate green.
    except (Exception, SystemExit) as exc:  # noqa: BLE001 — any raise is an ERROR naming it
        return [], ["%s raised %s: %s" % (stage, type(exc).__name__, exc)]


def _reported(name, value):
    """(messages, errors): what a project module left in the gate's *name* list
    (`errors` or `warnings`) through err()/warn(), or an error when it left
    something that is not a list there."""
    if isinstance(value, list):
        return ["%s" % (m,) for m in value], []
    return [], [
        "left check_structure.%s as %s, want a list; report through err()/warn() "
        "or the return value" % (name, _short(value))
    ]


def _run_reporting_project_check(path, modname):
    """_run_project_check's (warnings, errors), plus what the module reported
    through the gate's own err()/warn(), each tier sorted. The module runs
    against fresh `errors`/`warnings` lists, so each of its appends is its own
    finding and nothing it does to the lists reaches the template's, which are
    put back afterwards."""
    global errors, warnings
    kept_errors, kept_warnings = errors, warnings
    errors, warnings = [], []
    try:
        warns, errs = _run_project_check(path, modname)
    finally:
        left_errors, left_warnings = errors, warnings
        errors, warnings = kept_errors, kept_warnings
    more_warns, bad_warns = _reported("warnings", left_warnings)
    more_errs, bad_errs = _reported("errors", left_errors)
    return (
        sorted(warns + more_warns),
        sorted(errs + more_errs + bad_warns + bad_errs),
    )


def _project_findings():
    """(letter, tier, message) for each finding of each module in the directory
    check_B accepted, modules in sorted filename order, each module's warnings
    before its errors. A finding is what the module returns or reports through
    err()/warn(). The letter is `project:<stem>` and each message opens with
    the module's root-relative path."""
    dirname = _PROJECT_CHECKS
    if dirname is None or not os.path.isdir(os.path.join(ROOT, dirname)):
        return []
    found = []
    for n, name in enumerate(_project_check_files(dirname)):
        stem = name[: -len(".py")]
        relpath = "%s/%s" % (_shown(dirname), name)
        modname = "keel_project_check_%d_%s" % (n, re.sub(r"\W", "_", stem))
        warns, errs = _run_reporting_project_check(
            os.path.join(ROOT, dirname, name), modname
        )
        letter = "project:" + stem
        found.extend((letter, "warning", "%s: %s" % (relpath, m)) for m in warns)
        found.extend((letter, "error", "%s: %s" % (relpath, m)) for m in errs)
    return found


def run_checks(root, *, project_checks=True):
    """Every check in CHECKS against the tree at *root*, as a list of
    (letter, "error" | "warning", message) in emission order, then, unless
    *project_checks* is False, the findings of the project's own checks
    (letter `project:<stem>`). Prints nothing.

    Resets the state a run accumulates (errors, warnings, GOVERNED, the config
    memo, the reported-unreadable and reported-unparseable sets, the deferred
    sources and the accepted project-checks directory), so two runs in one
    process share nothing. A source an older interpreter deferred is printed
    once, after every check, as one warning (_parse_python says why). The template's
    findings are complete before the first project module loads, and each
    module runs against fresh `errors`/`warnings` lists, so a project check that
    empties them hides nothing and what it reports through err()/warn() is its
    own finding. scripts/audit_project.py passes
    False: a project check is the audited project's code."""
    global ROOT, errors, warnings, GOVERNED, _CONFIG_READ, _READ_REPORTED
    global _PROJECT_CHECKS, _PARSE_REPORTED, _PARSE_DEFERRED
    global _CONFIG_REFUSALS, _PRACTICE_SECTION_FAULTS
    ROOT = os.path.abspath(root)
    errors = []
    warnings = []
    GOVERNED = []
    _CONFIG_READ = {}
    _READ_REPORTED = set()
    _CONFIG_REFUSALS = {}
    _PRACTICE_SECTION_FAULTS = {}
    _PARSE_REPORTED = set()
    _PARSE_DEFERRED = set()
    _PROJECT_CHECKS = None
    found = []
    for letter, check in CHECKS:
        n_err, n_warn = len(errors), len(warnings)
        check()
        # Warnings first within a letter: a check emits both kinds interleaved,
        # but no consumer reads the order across tiers, only within one.
        found.extend((letter, "warning", m) for m in warnings[n_warn:])
        found.extend((letter, "error", m) for m in errors[n_err:])
    # After every check, so a file several checks deferred is counted once.
    note = _parse_deferral_note()
    if note is not None:
        found.append(("D", "warning", note))
    if project_checks:
        found.extend(_project_findings())
    return found


def main(argv=None):
    """The gate's CLI. *argv* None means no arguments, never sys.argv: an
    importer calling main() gets the template's own judgement."""
    ap = argparse.ArgumentParser(
        description="Enforce the project conventions (checks A-Z); exit 1 on error."
    )
    ap.add_argument(
        "--root",
        default=_OWN_ROOT,
        help="the tree to judge (default: this checkout)",
    )
    args = ap.parse_args([] if argv is None else argv)
    if not os.path.isdir(args.root):
        return exit_codes.report(
            exit_codes.ExitCode.USAGE,
            "check_structure: --root is not a directory",
            config_loader.checkout_name(args.root),
            "name the directory of the tree to judge",
        )
    try:
        config_loader.read(args.root)
    except config_loader.ConfigAbsent:  # noqa: DROP001 -- the existing missing-manifest finding belongs to run_checks
        pass
    except config_loader.ConfigError as exc:
        return exit_codes.report(
            exit_codes.ExitCode.USAGE
            if config_loader.is_conflict(exc)
            else exit_codes.ExitCode.CONFIG,
            "check_structure: the manifest cannot be used",
            "; ".join(exc.lines),
            "repair config/project.json, resolving any hunk, then rerun",
        )
    try:
        found = run_checks(args.root)
    except config_loader.ConfigError as exc:
        return exit_codes.report(
            exit_codes.ExitCode.USAGE
            if config_loader.is_conflict(exc)
            else exit_codes.ExitCode.CONFIG,
            "check_structure: configured input cannot be used",
            "; ".join(exc.lines),
            "repair the named input and key, then rerun",
        )
    if _CONFIG_REFUSALS:
        return exit_codes.report(
            exit_codes.ExitCode.USAGE
            if any(conflict for conflict, _lines in _CONFIG_REFUSALS.values())
            else exit_codes.ExitCode.CONFIG,
            "check_structure: configured input cannot be used",
            "; ".join(
                line for _conflict, lines in _CONFIG_REFUSALS.values() for line in lines
            ),
            "repair the named config file, resolving any hunk, then rerun",
        )
    if _PRACTICE_SECTION_FAULTS:
        return exit_codes.report(
            exit_codes.ExitCode.CONFIG,
            "check_structure: practices section cannot be used",
            "; ".join(_PRACTICE_SECTION_FAULTS.values()),
            "write each section as one to four ASCII digits, then rerun",
        )
    for _letter, tier, m in found:
        if tier == "warning":
            print("WARN  " + m)
    for _letter, tier, m in found:
        if tier == "error":
            print("ERROR " + m)
    n_err = sum(1 for f in found if f[1] == "error")
    print()
    print("check_structure: %d error(s), %d warning(s)" % (n_err, len(found) - n_err))
    # The nudge, on the line everyone already reads: what this gate does not fail
    # on has its own doers, and they are one command away.
    print(
        "next: `make advise` reports what this gate does not fail on; "
        "`make doc-review` runs the doc reviewer (dry-run)"
    )
    if not n_err:
        return exit_codes.ExitCode.SUCCESS
    return exit_codes.report(
        exit_codes.ExitCode.FAILURE,
        "check_structure: the tree breaks the conventions",
        "%d error(s) in %s" % (n_err, args.root),
        "fix each ERROR line above and run it again",
    )


if __name__ == "__main__":
    exit_codes.finish(main(sys.argv[1:]))
