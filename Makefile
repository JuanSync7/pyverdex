# Task runner. `make help` lists targets.
.DEFAULT_GOAL := help
# The project's own venv when it exists, else the host python3: a host whose
# python3 is older than requires-python (3.6 on the shared hosts) still runs the
# 3.6-safe gate, and every target that needs more checks the floor first
# (check-python), so it stops on a message naming requires-python, never a
# SyntaxError. Override with PY=... as before.
PY ?= $(if $(wildcard .venv/bin/python),.venv/bin/python,python3)
# Make src/ importable as top-level packages for ad-hoc runs (tests set their own
# sys.path too; this just means `PY -c 'import backend'` works from the repo root).
PYTHONPATH ?= src:.

# Frontend apps = any src/frontend/* that has a package.json. The FE
# gates iterate over whatever exists, so they are framework-agnostic and
# a no-op on backend-only repos.
FE_APPS := $(sort $(dir $(wildcard src/frontend/*/package.json)))

# Every Python root the gate must see. MUST equal CODE_ROOTS in
# scripts/check_structure.py — that list is the repo's single declaration of
# "where Python lives", and the structural checks already walk it. Keeping the
# lint/format scope narrower than it is how `make verify` came to report green
# over most of the repo; tests/integration/test_gate_scope.py imports the list
# from check_structure.py and fails if these two drift apart.
CODE_ROOTS := src tests api models mcp agents demo scripts runtimes evals
# ...filtered to what actually exists: ruff exits 1 with `E902 No such file or
# directory` on a missing path, and copier prunes directories from a generated
# project (frontend stack, add-on transports), so a literal list would hard-fail
# downstream instead of linting what shipped.
PY_ROOTS := $(wildcard $(CODE_ROOTS))

# Every annotated target opens its `## ` help with an effect label -- [local] [tree]
# [read] [cost] [write], comma-joined in that order -- and check_W holds it
# (docs/adr/keel/K-0011-make-target-effect-labels.md). A [write] target changes shared
# remote state, so its recipe opens with $(WRITE_GUARD): under CI, or under a gate
# runner (scripts/run_make_target.py sets RALPH=1), it refuses before it acts. The
# variables tested here are config/project.json make_targets.unattended_vars, and
# check_W fails the gate if the two sets differ in either direction. Call it as
# a recipe's first line with no `-` prefix: `-` would make make ignore its exit 1.
# The `$(if ...)` clause in front covers the other way make ignores an exit 1:
# under `-i`, `--ignore-errors`, MAKEFLAGS=i or a bare `.IGNORE:` (all four put
# `i` in the first word of MAKEFLAGS) make prints "Error 1 (ignored)" and runs
# the write anyway, exit 0 (measured on GNU make 4.2.1). `$(error)` is expanded
# before the recipe's first line runs, so it stops make whatever the flags; it
# refuses an attended run under those flags too, because a guard make ignores
# protects nothing. `-` is prepended so a flag-less MAKEFLAGS ("k", "s") never
# reads as a flag word, the GNU make manual's "Testing Flags" idiom. A
# `.IGNORE: <target>` rule ignores that target's errors WITHOUT touching
# MAKEFLAGS (measured: the write ran, exit 0), so no clause can see it, and
# check_W refuses any .IGNORE rule instead.
# `override` keeps `make -e` and MAKEFLAGS=e from letting an environment
# WRITE_GUARD replace the guard (tests/integration/test_write_guard.py).
# Keel's one [write] target is gate-baseline; a project that adds one inherits
# the guard.
override WRITE_GUARD = $(if $(findstring i,$(firstword -$(MAKEFLAGS))),$(error refusing '$@': make is ignoring recipe errors (-i, --ignore-errors or .IGNORE), so a failing guard could not stop this [write] target; run it without that flag (docs/adr/keel/K-0011-make-target-effect-labels.md)))@if [ -n "$(CI)$(RALPH)" ]; then echo "refusing '$@': a [write] target never runs under CI or a Ralph loop (docs/adr/keel/K-0011-make-target-effect-labels.md)" >&2; exit 1; fi

.PHONY: help setup doctor fe-installed new audit-project canary check-python check-venv check check-all check-corpus check-openapi check-aad check-cdmon check-exit-codes exit-codes exit-codes-sh check-child-env-copy child-env-copy advise check-generic long-scripts preflight verify test test-fast test-ship test-changed trace eval eval-live unit integration e2e smoke \
        lint lint-py lint-fe fmt fmt-check typecheck typecheck-py typecheck-fe \
        test-fe test-fe-unit test-fe-e2e lint-sh fmt-sh fmt-check-sh test-sh \
        fe-install fe-browsers fe-audit secrets-install secret-scan run run-api run-web site-data site-static demo openapi agent-surface-schema check-docs restamp-docs doc-review doc-review-apply

# `make help EFFECT=tree` lists only what rewrites the tree; `AREA=` filters by a
# `##@` area header once config/project.json make_targets.area_dir names one.
# scripts/make_help.py renders the label column and the legend, and exits 2 on a
# value outside the vocabulary rather than listing nothing.
help: ## [local] List tasks with their effect labels (filter: EFFECT=<word>, AREA=<area>)
	@grep -HE '^[a-zA-Z0-9_-]+:.*?## ' $(MAKEFILE_LIST) | \
		$(PY) scripts/make_help.py --effect '$(EFFECT)' --area '$(AREA)' $(MAKEFILE_LIST)

# From a generated and committed project to a clean doctor. The doer checks the
# floor itself, so an old PY is answered with this target's own command, and it
# runs the install targets below through make, so [tree,read] is what they reach.
setup: ## [tree,read] Install what this machine is missing for the gate, then run doctor; a second run changes nothing
	@$(PY) scripts/setup_machine.py $(FE_APPS)

# No check-python first: an old interpreter is one of the items it reports.
doctor: ## [local] Say what this machine is missing, one line per item with its fix; installs nothing
	@$(PY) scripts/doctor.py $(FE_APPS)

check-python: ## [local] Fail early with a clear message if PY is older than pyproject requires
	$(PY) scripts/check_python_version.py

# The venv's packages against pyproject.toml: the core dependencies, the extras
# config/project.json venv.extras names and each enabled transport's extra. It is
# check-all's first prerequisite, and preflight checks it before verify's goals (and CI's
# own step), so a venv older than pyproject.toml stops the gate with the pip
# command that fixes it instead of an import error, or a skipped suite, several
# goals in. [local]: it reads installed metadata and never the network.
check-venv: check-python ## [local] Fail early, naming the pip command, when the venv lacks a requirement pyproject.toml declares for the gate
	$(PY) scripts/check_venv.py

# Which template revision `make new` generates from. Explicit ON PURPOSE: given no
# --vcs-ref copier resolves `self.ref or get_latest_tag(...)`, i.e. the newest TAG —
# so the day keel is tagged, `make new` would silently stop generating from the
# checkout the user is looking at. Override to smoke-test a release: VCS_REF=v0.1.0.
VCS_REF ?= HEAD

# Three ways `make new` can hand back a project that can never `copier update`, all
# refused below and all pinned by tests/integration/test_copier_generator_contract.py:
#   1. a RELATIVE template path — copier stores the argument verbatim as `_src_path`,
#      and a relative one is re-resolved against the *project* on update: copier
#      clones the project as if it were the template and git dies on
#      `pathspec ... did not match`. Hence $(abspath .).
#   2. NOT A GIT CHECKOUT (a ZIP download, an `rsync --exclude=.git` copy) — copier
#      records no `_commit` at all. ALLOW_DIRTY deliberately does not override this:
#      it is an escape hatch for uncommitted work, and no amount of it makes a
#      non-repo resolvable.
#   3. a DIRTY tree — with ref=HEAD copier stages the working tree into its throwaway
#      clone and commits it (copier/_vcs.py), so `_commit` names a sha no clone of
#      keel has ever seen. ALLOW_DIRTY=1 overrides, for template authors iterating.
# DEST must resolve outside the checkout so this [local] target cannot write
# into the template, including through a symlink or a not-yet-created path.
# --trust: copier.yml's `_tasks` stamp the new project's documents, and copier
# refuses a template that runs tasks without it
# (docs/adr/keel/K-0010-generation-needs-trust-to-stamp-docs.md).
define TEMPLATE_CHECKOUT_HINT
read _src_path in .copier-answers.yml; for a local template folder run make -C <template-folder> $(1); for a remote source (including gh:), clone it first and run make -C <clone-folder> $(1)
endef

new: ## [local] Generate a NEW project from this template into DEST (interactive Q&A); refuses a generated project. Needs the 'template' extra.
	@[ -f scripts/audit_project.py ] || { . scripts/exit_codes.sh; exit_fail "$$EXIT_USAGE" "new runs from the template checkout" "this generated project" "$(call TEMPLATE_CHECKOUT_HINT,new DEST=../my-new-project); DEST is relative to the template folder"; }
	@test -n "$(DEST)" || { echo "usage: make new DEST=../my-new-project"; exit 2; }
	$(PY) scripts/check_python_version.py
	@dest="$$($(PY) -c 'from pathlib import Path; import sys; print(Path(sys.argv[1]).resolve())' "$(DEST)")" || exit 2; \
	case "$$dest/" in "$$(pwd -P)/"*) echo "refusing: DEST must be outside the template checkout" >&2; exit 2;; esac
	@git rev-parse --git-dir >/dev/null 2>&1 || { \
		echo "refusing: this keel is not a git checkout, so copier records no _commit"; \
		echo "and '$(DEST)' could never run 'copier update'. Clone the repo instead of"; \
		echo "downloading/copying it without .git."; exit 2; }
	@test -n "$(ALLOW_DIRTY)" || test -z "$$(git status --porcelain)" || { \
		echo "refusing: keel's tree is dirty, so copier would record a WIP commit that"; \
		echo "exists only in its throwaway clone and '$(DEST)' could never update from"; \
		echo "it. Commit or stash first, or re-run with ALLOW_DIRTY=1."; exit 2; }
	$(PY) -m copier copy --trust --vcs-ref "$(VCS_REF)" "$(abspath .)" "$(DEST)"

.PHONY: new-test
new-test: check-python ## [tree] Create a failing mirror test for SOURCE=src/<pkg>/<mod>.py; refuses overwrites and colliding pytest import names
	$(PY) scripts/new_test.py "$(SOURCE)"

# DEST is never written: the update is predicted in a scratch copy removed on
# exit, and DEST's files are data, never imported, made or hooked. Keel-only
# doer (copier.yml `_exclude`); in a generated project this target only says
# where the template checkout is.
# The floor is a recipe line after the stub and usage lines, not a
# prerequisite: a prerequisite would run first, so a generated project's stub,
# or a call without DEST, would answer with the interpreter's version instead.
audit-project: ## [local] Report what DEST, another keel project, would fail under this template's current gates after `copier update`, judged on a real update of a scratch copy; never writes DEST
	@[ -f scripts/audit_project.py ] || { . scripts/exit_codes.sh; exit_fail "$$EXIT_USAGE" "audit-project runs from the template checkout" "this generated project" "$(call TEMPLATE_CHECKOUT_HINT,audit-project DEST=$(abspath $(or $(DEST),$(CURDIR))))"; }
	@test -n "$(DEST)" || { echo "usage: make audit-project DEST=../my-project"; exit 2; }
	$(PY) scripts/check_python_version.py
	$(PY) scripts/audit_project.py "$(DEST)"

# The release canary renders each config/project.json `canary.answer_sets` set
# fresh and as an update from the previous release tag, and runs that project's
# own make verify. [read] because npm and the browser download reach the
# network; it writes only under the git-ignored `canary.scratch_root`. Keel-only
# doer (copier.yml `_exclude`), so a generated project keeps the stub, as
# audit-project does. CANARY_FLAGS passes `--set NAME` and `--path` through.
CANARY_FLAGS =
canary: ## [read] Render each configured answer set fresh and as an update from the previous tag, and run its make verify (keel checkout only)
	@[ -f scripts/canary.py ] || { . scripts/exit_codes.sh; exit_fail "$$EXIT_USAGE" "canary runs from the template checkout" "this generated project" "$(call TEMPLATE_CHECKOUT_HINT,canary)"; }
	$(PY) scripts/check_python_version.py
	$(PY) scripts/canary.py $(CANARY_FLAGS)

check: ## [local] Validate structure + frontmatter (3.6-safe)
	$(PY) scripts/check_structure.py

check-all: check-venv check check-corpus check-openapi check-aad check-cdmon check-exit-codes check-child-env-copy check-fragments ## [local] All deterministic checks (project interpreter; see docs/guides/deterministic-checks.md)
check-corpus: check-python ## [local] Corpus integrity + build determinism (needs the project interpreter)
	$(PY) scripts/jobs/check_corpus.py
check-openapi: check-python ## [local] Committed openapi.json in sync with the app (fails naming the extra if FastAPI is absent)
	$(PY) api/rest_fastapi/export_openapi.py --check
check-aad: check-python ## [local] Committed AAD schema in sync with the model (fails naming the extra if pydantic is absent)
	$(PY) scripts/agent_surface/generate_aad_schema.py --check
check-cdmon: ## [local] cdmon code-doc drift (no config/cdmon/cdmon.yaml: a stated skip; refuses a configured project without cdmon, or an unreadable config)
	$(PY) scripts/cdmon_sync.py --check
check-exit-codes: check-python ## [local] The exit-code table in the limits guide, and the shell helper scripts/exit_codes.sh, are what scripts/exit_codes.py and the gate's scripts say (needs the project interpreter)
	$(PY) scripts/exit_code_table.py --check
	$(PY) scripts/exit_code_table.py --shell --check
check-child-env-copy: check-python ## [local] The packaged copy of the child-environment helper, if config/project.json packaged_child_env.path declares one, is what scripts/child_env_copy.py writes (needs the project interpreter)
	$(PY) scripts/child_env_copy.py --check
.PHONY: assemble-fragments check-fragments
assemble-fragments: check-python ## [tree] Assemble reference tables and Unreleased from entry files
	$(PY) scripts/assemble_fragments.py
check-fragments: check-python ## [local] Fail stale reference tables or Unreleased without writing
	$(PY) scripts/assemble_fragments.py --check
check-docs: check check-fragments ## [local] The structure gate + strict doc freshness: what every doc-review edit is gated on
	$(PY) scripts/jobs/review_docs.py --strict

restamp-docs: ## [tree] Set a stale `updated:` to today on every changed, new or committed-stale doc (the fix check-docs names)
	$(PY) scripts/jobs/restamp_docs.py

doc-review: check-python ## [local] Review the docs (dry-run: findings, rules, baseline; no model, writes nothing)
	$(PY) scripts/doc_review.py
doc-review-apply: check-python ## [tree,cost] Review the docs and APPLY one gated edit per finding (model from models/; refused unless agents.max_model_calls covers --max-chunks; rolled back if check-docs goes red)
	$(PY) scripts/doc_review.py --execute
advise: check-python ## [local] Advisory: overfitting / answer-key + coding-practice smells, unowned corpus nodes, stale doc stamps (CONVENTIONS §18; never fails the build)
	-$(PY) scripts/check_generic.py
	-$(PY) scripts/check_practices.py
	-$(PY) scripts/accountability_report.py
	-$(PY) scripts/jobs/review_docs.py
check-generic: advise ## [local] Alias for `advise` (the generic-solution + practice advisor)

# Reads the run records scripts/launch.py writes and edits no config, so a person
# decides from its proposals. Not in check-all or verify: its exit 1 is "propose"
# or "nothing recorded yet", advice about this host's history, not a broken tree.
long-scripts: ## [local] Propose the scripts whose last run recorded by scripts/launch.py took longer than config/project.json launcher.long_after_seconds and that launcher.long_scripts does not list
	$(PY) scripts/long_scripts.py

# The goals sit on the driver's `$(MAKE)` line, not on the prerequisite list: make
# stops at a failed prerequisite and never runs the recipe, so a red gate would
# leave an earlier green record standing. scripts/gate_evidence.py runs each goal,
# passes the first failing code through and writes the record to config/project.json
# evidence.dir (an ignored path, so [local] stays true). check_W reads the goals of
# this `$(MAKE)` line, so the label still closes over all ten. make runs a
# `$(MAKE)` line even under -n; the driver reads -n/-q/-t from MAKEFLAGS and writes
# nothing then. It runs the goals in sequence, so -j does not parallelise them.
verify: ## [local] Check local installs first, then run all gates (all checks + secret scan + lint + types + tests + traceability + evals + frontend tests + shell tests) and write their evidence record to config/project.json evidence.dir
	$(PY) scripts/gate_evidence.py --gate $@ -- $(MAKE) preflight check-all secret-scan lint typecheck test trace eval test-fe test-sh

# JUNIT_XML is empty unless scripts/gate_evidence.py sets it per goal: pytest then
# writes its own junit report, the only source of the evidence record's test
# counts (never the terminal). A make variable, not PYTEST_ADDOPTS: pytest never
# reads it, so the nested pytest runs under tests/ write no report of their own.
# `-n auto --dist worksteal` lets idle pytest-xdist workers take queued tests
# from a busy worker, so consecutive heavy modules do not leave workers idle.
# The suite runs on as many workers as
# config/project.json tests.workers says (tests/conftest.py answers xdist's
# count with it; 0 keeps one process). `make test`, `make test-fast` and `make test-ship` ask
# for workers. The ship set is the heaviest part of the suite, so test-ship
# uses workers too. A tier target and a direct pytest invocation stay in one
# process.
# The preflight refuses malformed PYTEST_ADDOPTS before pytest parses it;
# the CLI flag also checks the actual invocation, without leaking to children.
test: check-python ## [local] Run the whole test suite on config/project.json tests.workers parallel workers
	$(PY) tests/selection_guard.py
	@durations="$$($(PY) scripts/config_get.py tests.durations)" && \
	PYTHONPATH="$(PYTHONPATH)" $(PY) -m pytest -p no:cacheprovider --keel-full-gate -n auto --dist worksteal --durations "$$durations" $(if $(JUNIT_XML),--junitxml=$(JUNIT_XML))

# Paths come only from the loader. An empty downstream declaration refuses
# instead of letting pytest's default selection run the whole suite.
test-ship: check-python ## [local] Run exactly config/project.json tests.ship_set before full verify
	@ship_set="$$($(PY) scripts/config_get.py tests.ship_set)" && \
	ship_paths="$$(printf '%s\n' "$$ship_set" | $(PY) -c 'import json, sys; print(" ".join(json.load(sys.stdin)))')" && \
	{ test -n "$$ship_paths" || { echo "test-ship: tests.ship_set is empty; configure renderer test modules" >&2; exit 2; }; } && \
	PYTHONPATH="$(PYTHONPATH)" $(PY) -m pytest -p no:cacheprovider -n auto --dist worksteal $$ship_paths

test-fast: check-python ## [local] Run the collected Python suite minus tests.ship_set before test-ship
	PYTHONPATH="$(PYTHONPATH)" $(PY) scripts/fast_tests.py -p no:cacheprovider -n auto --dist worksteal

test-changed: check-python ## [local] Rerun only recorded failures (--lf keeps the loop small; cold cache runs all); never the gate
	PYTHONPATH="$(PYTHONPATH)" $(PY) scripts/changed_tests.py

# The traceability gate reads specs and test files and runs no test, so it is
# [local]. Its matrix lands on a git-ignored path, which is why it is not [tree].
trace: check-python ## [local] Judge every requirement under config/project.json traceability.specs_root as covered by a test, a documented gap or uncovered, and write the matrix to traceability.matrix_path
	$(PY) scripts/trace_requirements.py

# The eval gate replays recorded responses through the real doers: no network,
# no credential, so it is [local] and sits in verify. eval-live is the paid path,
# refused before any call unless config/project.json evals.live.max_calls covers
# every case; neither is [write], so neither opens with WRITE_GUARD, and both
# write only under evals.report_dir, which scripts/run_evals.py refuses unless
# git ignores it.
eval: check-python ## [local] Replay every eval suite in config/project.json evals.dataset_dir against its recorded responses and gate on evals.threshold (no network, no credential)
	PYTHONPATH="$(PYTHONPATH)" $(PY) scripts/run_evals.py --mode replay
eval-live: check-python ## [read,cost] Run every eval case through the model named in config/project.json evals.live.model, refusing before any call when the cases exceed evals.live.max_calls
	PYTHONPATH="$(PYTHONPATH)" $(PY) scripts/run_evals.py --mode live

unit: check-python ## [local] Run unit tests except slow (never the gate)
	PYTHONPATH="$(PYTHONPATH)" $(PY) -m pytest -p no:cacheprovider -m "unit and not slow"
integration: check-python ## [local] Run integration tests
	PYTHONPATH="$(PYTHONPATH)" $(PY) -m pytest -p no:cacheprovider -m integration
e2e: check-python ## [local] Run end-to-end tests
	PYTHONPATH="$(PYTHONPATH)" $(PY) -m pytest -p no:cacheprovider -m e2e
smoke: check-python ## [local] Run smoke tests
	PYTHONPATH="$(PYTHONPATH)" $(PY) -m pytest -p no:cacheprovider -m smoke

lint: lint-py fmt-check lint-fe lint-sh fmt-check-sh ## [local] Lint everything (Python + frontend + shell + formatting)
lint-py: check-python ## [local] Lint Python (ruff, via the selected interpreter)
	$(PY) -m ruff check $(PY_ROOTS)
# Each recipe LINE is its own shell, so a bare `... || exit 0` guard on its own line
# ends only that shell and make happily runs the loop below it — the guard printed
# "skipping" and the target then died on `npm: command not found`. Guard and loop are
# therefore ONE logical line. FE_APPS is tested first so a backend-only project (copier
# prunes src/frontend for `frontend_stack: none`) is silent rather than told about npm.
# Missing tools/installs are stated hook skips on stderr: verify preflight
# refuses them before reaching lint-fe or typecheck-fe.
# tests/integration/test_gate_scope.py pins all four cells, including that a genuinely
# failing FE script still fails the target.
lint-fe: ## [local] Lint frontend apps (ESLint) — generic to any FE framework
	@test -n "$(strip $(FE_APPS))" || exit 0; \
	command -v npm >/dev/null 2>&1 || { echo "npm not found; skipping frontend lint (verify preflight refuses missing installs)" >&2; exit 0; }; \
	for app in $(FE_APPS); do \
		if [ -d "$$app/node_modules" ]; then echo "eslint: $$app"; (cd $$app && npm run --silent lint) || exit 1; \
		else echo "skip $$app (no node_modules — run 'make fe-install'; verify preflight refuses missing installs)" >&2; fi; \
	done

fmt: check-python ## [tree] Format Python (ruff, via the selected interpreter)
	$(PY) -m ruff format $(PY_ROOTS)
# The gate half of `fmt`. Formatting is the one readability rule a machine can
# decide with no judgment at all, so it belongs in `lint` rather than in review;
# a fix-it command nobody is required to run is decorative (measured: 109 files
# had drifted while `make verify` stayed green). Read-only ON PURPOSE — a check
# that writes is not a check, and CI must report drift, not silently repair it.
fmt-check: check-python ## [local] Check Python formatting without writing (rides `make lint`)
	$(PY) -m ruff format --check $(PY_ROOTS)

# Shell scripts. One adapter, scripts/shell_gate.py, maps each role to the tool
# config/project.json shell names, so these targets name a role and never a
# vendor. A missing tool is exit 11 and shell.enabled false (the copier answer
# `shell`) is a stated pass that runs no tool; a project with no shell script
# says so and passes, while scripts with no test file make test-sh exit 13.
lint-sh: check-python ## [local] Lint the shell scripts with the linter config/project.json shell.linter names
	$(PY) scripts/shell_gate.py lint
fmt-sh: check-python ## [tree] Format the shell scripts in place with the formatter config/project.json shell.formatter names
	$(PY) scripts/shell_gate.py format
fmt-check-sh: check-python ## [local] Check shell script formatting without writing (rides `make lint`)
	$(PY) scripts/shell_gate.py format-check
test-sh: check-python ## [local] Run the shell tests (config/project.json shell.test_suffixes) with the runner shell.test_runner names
	$(PY) scripts/shell_gate.py test

typecheck: typecheck-py typecheck-fe ## [local] Type-check everything (Python + frontend)
# No paths on the command line ON PURPOSE: an explicit path argument OVERRIDES
# `[tool.mypy] files`, so passing `src` here would silently re-narrow the gate to
# `src` no matter how wide the config's scope (and its ratchet) got.
typecheck-py: check-python ## [local] Type-check Python (mypy, scope from pyproject [tool.mypy] files)
	$(PY) -m mypy
# Same one-logical-line guard as lint-fe above; verify preflight refuses a
# missing install before either skippable hook check can run.
typecheck-fe: ## [local] Type-check frontend apps (tsc / astro check)
	@test -n "$(strip $(FE_APPS))" || exit 0; \
	command -v npm >/dev/null 2>&1 || { echo "npm not found; skipping frontend typecheck (verify preflight refuses missing installs)" >&2; exit 0; }; \
	for app in $(FE_APPS); do \
		if [ -d "$$app/node_modules" ]; then echo "typecheck: $$app"; (cd $$app && npm run --silent typecheck) || exit 1; \
		else echo "skip $$app (no node_modules — run 'make fe-install'; verify preflight refuses missing installs)" >&2; fi; \
	done

# The frontend suites: a unit runner over each app's own modules and a browser
# journey against its BUILT site, each app's npm scripts test:unit and test:e2e.
# Guard and loop are one logical line, as in lint-fe above. Unlike lint-fe they
# never skip: a suite that ran nothing must not pass, so with a frontend app
# present a missing npm/node, or a missing or incomplete app install, ends
# the target with make's exit 2, naming the app and `make fe-install`.
# Every app is checked before any runs, so the message names the first bare
# app rather than half a run. A backend-only project (no FE_APPS) stays
# silent and exits 0. A verify goal of their own, never under `test`:
# JUNIT_XML is pytest's report alone, so the evidence record lists test-fe
# with `tests: null`. The journey's browser
# lives in a per-user cache that `make fe-install` does not fill; `make
# fe-browsers` downloads it, and CI runs it (with FE_BROWSER_FLAGS=--with-deps
# for the system libraries) before `make test-fe`. Zero tests, a missing
# script, a browser missing from the cache and a busy journey port each fail;
# the host, port, timeout and browser come from config/project.json
# layers.frontend.journey, read by each app's runner config.
test-fe: test-fe-unit test-fe-e2e ## [local] Run every frontend test suite (unit runner + browser journey)
# All refusing FE targets share this guard so their advice cannot drift from
# preflight. Keep it in the same shell as the loop: exit ends that shell only.
# npm writes its hidden lockfile last, so a directory alone can be interrupted.
define REQUIRE_FE_INSTALLS
test -n "$(strip $(FE_APPS))" || exit 0; \
for tool in npm node; do command -v "$$tool" >/dev/null 2>&1 || { echo "$@: $$tool is not on PATH, so no $(1) for $(strip $(FE_APPS)); install Node.js and run 'make fe-install', then run it again" >&2; exit 2; }; done; \
for app in $(FE_APPS); do [ -f "$$app/node_modules/.package-lock.json" ] || { echo "$@: $$app install is missing or incomplete (no node_modules/.package-lock.json), so its $(2); run 'make fe-install', then run it again" >&2; exit 2; }; done;
endef

# The guard alone, for scripts/doctor.py, which asks it one app at a time through
# FE_APPS.
fe-installed: ## [local] Refuse a frontend app whose npm install is missing or incomplete, naming the remedy
	@$(call REQUIRE_FE_INSTALLS,frontend gate can run,frontend gates cannot run)

# No prerequisites: even make -j must finish every install check before any
# gate starts. The evidence driver sequences this first goal before the rest.
preflight: ## [local] Refuse missing local installs before any verify gate runs, naming the remedy
	@$(if $(strip $(FE_APPS)),$(call REQUIRE_FE_INSTALLS,frontend gate can run,frontend gates cannot run),:)
	@{ $(PY) scripts/check_python_version.py; } >/dev/null
	@$(PY) scripts/preflight.py $(FE_APPS)

test-fe-unit: ## [local] Run each frontend app's unit tests (npm script test:unit)
	@$(call REQUIRE_FE_INSTALLS,frontend unit test ran,unit tests did not run) \
	for app in $(FE_APPS); do echo "unit tests: $$app"; (cd $$app && npm run --silent test:unit) || exit 1; done
test-fe-e2e: ## [local] Run each frontend app's browser journey headless against its built site (npm script test:e2e)
	@$(call REQUIRE_FE_INSTALLS,frontend browser journey ran,browser journey did not run) \
	for app in $(FE_APPS); do echo "browser journey: $$app"; (cd $$app && npm run --silent test:e2e) || exit 1; done

# Each lockfile is resolved under one Node major, config/project.json
# toolchain.node_major; npm under another resolves a different tree, so the
# check runs before any install, and only when there is an app to install.
# config/project.json install_sources.npm_registry, when set, is passed as
# --registry; null passes nothing, so the user's own .npmrc holds. Extra flags
# go through FE_INSTALL_FLAGS: make setup passes --no-save, without which npm may
# rewrite the committed lockfile with nothing new to install (npm 10.9.9 dropped
# every `libc` field from the shipped one).
fe-install: ## [tree,read] Install frontend deps for all FE apps, after checking the Node major, from install_sources.npm_registry when set
	@if [ -n "$(strip $(FE_APPS))" ]; then $(PY) scripts/check_toolchain.py node; fi
	@test -n "$(strip $(FE_APPS))" || exit 0; \
	registry=$$($(PY) scripts/install_sources.py npm_registry) || exit $$?; \
	for app in $(FE_APPS); do echo "npm install: $$app"; (cd $$app && npm install $(FE_INSTALL_FLAGS) $${registry:+--registry "$$registry"}) || exit 1; done
# Downloads into the browser runner's per-user cache, outside the tree, so the
# label is [read]. Extra flags for the runner's install command go through
# FE_BROWSER_FLAGS (CI passes --with-deps for the system libraries). The same
# refusal as test-fe-unit: with a frontend app present it never skips.
# config/project.json install_sources.browser_download_host, when set, is
# exported as PLAYWRIGHT_DOWNLOAD_HOST; null leaves the caller's own. It is
# read after the refusals, so a host with no npm is refused before any Python runs.
FE_BROWSER_FLAGS =
fe-browsers: ## [read] Download the browser each frontend app's journey drives (npm script test:e2e:browsers), from install_sources.browser_download_host when set
	@$(call REQUIRE_FE_INSTALLS,journey browser was downloaded,journey browser was not downloaded) \
	host=$$($(PY) scripts/install_sources.py browser_download_host) || exit $$?; \
	if [ -n "$$host" ]; then PLAYWRIGHT_DOWNLOAD_HOST=$$host; export PLAYWRIGHT_DOWNLOAD_HOST; fi; \
	for app in $(FE_APPS); do echo "journey browser: $$app"; (cd $$app && npm run --silent test:e2e:browsers -- $(FE_BROWSER_FLAGS)) || exit 1; done

# npm audit sends each lockfile to the registry and writes nothing in the tree;
# npm writes its own per-user log and cache, so the label is [read]. It runs with no app too: an accepted row for an app that is gone is
# stale, and only the script can say so.
fe-audit: check-python ## [read] Judge each frontend app's npm audit against config/project.json dependency_audit.accepted (scripts/audit_dependencies.py)
	$(PY) scripts/audit_dependencies.py $(FE_APPS)

# Fetches the release archive config/project.json secrets.scanner.release_assets
# pins for this platform from secrets.scanner.release_url, with no Go toolchain
# and no build, and installs it only when its sha256 matches. The program lands
# under secrets.scanner.install_root, a per-user directory outside the checkout,
# and its record in the git-ignored secrets.scanner.record_file, so the label is
# [read]: nothing git lists changes. A second run with the same pins fetches
# nothing. The commit hook, make secret-scan and CI all run that one record.
secrets-install: check-python ## [read] Fetch the pinned secret scanner release, check its sha256, install it per user and record it (scripts/install_scanner.py)
	$(PY) scripts/install_scanner.py

# The history scan runs the recorded build only: with no record, or one naming
# another rev or a program whose digest changed, it exits BACKEND_ABSENT (11) and
# names `make secrets-install`, never a skip. The scanner's JSON report goes to a
# temporary directory outside the tree, so [local] stays true.
secret-scan: check-python ## [local] Scan every commit config/project.json secrets.scanner.history_log_opts reaches with the recorded secret scanner (scripts/scan_secrets.py)
	$(PY) scripts/scan_secrets.py --history

run: check-python ## [local] Run the composition root config/project.json layers.app declares
	PYTHONPATH="$(PYTHONPATH)" $(PY) scripts/run_app.py
# The corpus is NOT showcase-owned — mcp/qa_server.py, scripts/query_corpus.py and
# three of the four agents read it — so it is built in every project. llms.txt renders
# the showcase READ MODEL, so its renderer is pruned along with the showcase
# (copier.yml `showcase`), and this says so instead of dying on a missing script.
site-data: check-python ## [local] Rebuild the corpus (+ agent llms.txt where the showcase ships)
	$(PY) scripts/jobs/build_corpus.py
	$(PY) scripts/jobs/link_corpus.py
	@if [ -f scripts/jobs/build_llms_txt.py ]; then $(PY) scripts/jobs/build_llms_txt.py; \
	else echo "skip llms.txt (this project declined the showcase)"; fi
# --out-dir comes from the SAME discovery as run-web/lint-fe (FE_APPS), so the
# snapshot lands in whichever frontend actually shipped. Keel declares no single
# `layers.frontend.stack` (it carries both reference stacks for the showcase), so the
# script's own manifest-derived default cannot resolve here — supplying it from the
# wildcard keeps one discovery rule for the whole Makefile. Empty FE_APPS (a
# backend-only project) passes no flag at all and the script skips itself.
site-static: site-data ## [local] Snapshot the showcase to static files (no backend) for a static/GitHub Pages build
	@if [ -f scripts/jobs/export_showcase_static.py ]; then \
		$(PY) scripts/jobs/export_showcase_static.py --base-url "$(BASE_URL)" \
			$(if $(strip $(FE_APPS)),--out-dir "$(firstword $(FE_APPS))public"); \
	else echo "skip static snapshot (this project declined the showcase)"; fi
run-api: check-python ## [local] Serve the showcase REST API on config/project.json transports.rest.port (needs the project interpreter)
	@port="$$($(PY) scripts/config_get.py transports.rest.port)" || exit $$?; \
	$(PY) api/rest_fastapi/serve.py --reload --port "$$port"
# The frontend directory is DISCOVERED (FE_APPS), never named: copier prunes the
# un-chosen stack, so a literal `src/frontend/astro` here was ENOENT in every
# project that did not answer "astro" — including the default one. Pinned by
# tests/integration/test_copier_generation.py.
run-web: ## [local] Serve the showcase frontend (dev server); proxies /api to the backend
	@test -n "$(strip $(FE_APPS))" || { echo "no frontend app under src/frontend (backend-only project)"; exit 2; }
	@port="$$($(PY) scripts/config_get.py transports.rest.port)" || exit $$?; \
	cd $(firstword $(FE_APPS)) && API_PROXY_TARGET=$${API_PROXY_TARGET:-http://localhost:$$port} npm run dev
demo: check-python ## [local] Run the demo
	$(PY) demo/run_demo.py
openapi: check-python ## [tree] Regenerate the committed OpenAPI contract from the live app; make check-openapi is the gate
	$(PY) api/rest_fastapi/export_openapi.py
agent-surface-schema: check-python ## [tree] Regenerate the committed AAD JSON Schema from the model
	$(PY) scripts/agent_surface/generate_aad_schema.py
exit-codes: check-python ## [tree] Regenerate the exit-code table in the limits guide from scripts/exit_codes.py and the gate's scripts, and the shell helper scripts/exit_codes.sh, so make check-exit-codes is green after it
	$(PY) scripts/exit_code_table.py
	$(PY) scripts/exit_code_table.py --shell
child-env-copy: check-python ## [tree] Write the packaged copy of the child-environment helper under the directory config/project.json packaged_child_env.path declares, so make check-child-env-copy is green after it
	$(PY) scripts/child_env_copy.py
exit-codes-sh: check-python ## [tree] Regenerate the shell helper scripts/exit_codes.sh from scripts/exit_codes.py
	$(PY) scripts/exit_code_table.py --shell
# [tree,write], not [tree] alone: the file it rewrites is the record of what a
# generated project's gate lets warn, so WRITE_GUARD keeps a CI job or a Ralph
# loop from growing it unattended (docs/adr/keel/K-0027-a-project-s-own-code-warns-until-a-hard-date.md).
gate-baseline: check-python ## [tree,write] Record a generated project's own gate findings in expiring_tier.baseline; run once after `copier update`
	$(WRITE_GUARD)
	$(PY) scripts/record_gate_baseline.py
